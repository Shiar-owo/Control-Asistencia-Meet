"""Pruebas de ingesta, evaluación, huérfanos, reproceso e inactivos/justificados."""

import datetime
import os
import tempfile
import unittest
import unittest.mock

import asistencia
from tests.helpers import BaseWorkspaceTest, _bytes_csv, _escribir_csv, _leer_csv

class TestIngestaYEvaluacion(BaseWorkspaceTest):
    """Pruebas de ingesta, evaluación, casos límite, auditoría y reproceso."""

    def test_ingestar_informe_por_defecto_reconexiones_y_archivos(self):
        enc_meet = ["Nombre", "Apellido", "Correo electrónico", "Duración"]
        filas_meet = [
            # Exacto en el límite 155 min -> A
            ["José", "Pérez", "JPEREZ@EJEMPLO.TEST", "2 h 35 min"],
            # Reconexiones sumadas: 1 h 20 min + 1 h 15 min = 155 min -> A
            ["Lucía", "Quispe", "lquispe@ejemplo.test", "1 h 20 min"],
            ["Lucía", "Quispe", "lquispe@ejemplo.test", "01:15:00"],
            # 150 min (< 155, >= 145) -> F con casi_llego=True
            ["Carlos", "Ramírez", "cramirez@ejemplo.test", "2 h 30 min"],
            # Ana María no aparece -> F "No aparece en la lista de Meet"
        ]
        contenido = _bytes_csv(enc_meet, filas_meet)
        res = asistencia.ingestar_informe(
            "Informe de asistencia a ano-bzrt-fpf (2026-12-08 15:39).csv",
            contenido,
            base_dir=self.base_dir,
        )

        self.assertFalse(res["conflicto"])
        self.assertEqual(res["fecha"], "08-12-2026")
        self.assertEqual(res["archivo"], "08-12-2026.csv")

        raw_esperado = os.path.join(self.base_dir, "raw", "08-12-2026.csv")
        rep_esperado = os.path.join(self.base_dir, "reportes", "08-12-2026.csv")
        self.assertTrue(os.path.isfile(raw_esperado))
        self.assertTrue(os.path.isfile(rep_esperado))
        self.assertEqual(res["raw_ruta"], raw_esperado)
        self.assertEqual(res["reporte_ruta"], rep_esperado)

        resumen = res["resumen"]
        self.assertEqual(resumen["total"], 4)
        self.assertEqual(resumen["asistencias"], 2)
        self.assertEqual(resumen["faltas"], 2)
        self.assertEqual(resumen["casi_llego"], 1)
        self.assertEqual(resumen["minimo"], 155)

        por_correo = {r["correo"]: r for r in res["registros"]}
        self.assertEqual(por_correo["jperez@ejemplo.test"]["asistencia"], "A")
        self.assertEqual(por_correo["jperez@ejemplo.test"]["observaciones"], "")
        self.assertEqual(por_correo["lquispe@ejemplo.test"]["asistencia"], "A")
        self.assertAlmostEqual(por_correo["lquispe@ejemplo.test"]["minutos"], 155.0)
        self.assertEqual(por_correo["cramirez@ejemplo.test"]["asistencia"], "F")
        self.assertTrue(por_correo["cramirez@ejemplo.test"]["casi_llego"])
        self.assertIn("menos de 2 h 35 min", por_correo["cramirez@ejemplo.test"]["observaciones"])
        self.assertEqual(por_correo["atorres@ejemplo.test"]["asistencia"], "F")
        self.assertFalse(por_correo["atorres@ejemplo.test"]["casi_llego"])
        self.assertEqual(por_correo["atorres@ejemplo.test"]["observaciones"], "No aparece en la lista de Meet")

        # Verificar metadato de tiempo mínimo, columnas y ordenamiento en reportes/08-12-2026.csv
        filas_rep = _leer_csv(rep_esperado)
        self.assertEqual(
            filas_rep[0],
            ["Tiempo mínimo considerado:", "2 h 35 min (155 min)"],
        )
        self.assertEqual(
            filas_rep[1],
            ["Apellido", "Nombre", "Dirección de correo electrónico", "Permanencia", "Asistencia", "Observaciones"],
        )
        # Ordenado por columna "Nombre" (apellidos): Pérez, Quispe, Ramírez, Torres
        self.assertEqual([f[1] for f in filas_rep[2:]], ["Pérez Gómez", "Quispe Mamani", "Ramírez Díaz", "Torres Vega"])
        self.assertEqual(res["dia_semana"], "Martes")
        self.assertEqual(res["minimo_considerado"], 155)
        self.assertEqual(res["minimo_considerado_fmt"], "2 h 35 min (155 min)")

    def test_ingestar_umbral_personalizado_conflicto_sobrescribir_y_no_date(self):
        enc_meet = ["Nombre", "Apellido", "Correo electrónico", "Duración"]
        contenido = _bytes_csv(
            enc_meet,
            [["José", "Pérez", "jperez@ejemplo.test", "2 h 00 min"]],
        )

        # Error NO_DATE si el nombre no tiene fecha y no hay fecha_str
        with self.assertRaises(ValueError) as ctx:
            asistencia.ingestar_informe("asistencia_hoy.csv", contenido, base_dir=self.base_dir)
        self.assertEqual(str(ctx.exception), "NO_DATE")

        # Con fecha_str manual y minimo personalizado = 120 -> A
        res = asistencia.ingestar_informe(
            "asistencia_hoy.csv",
            contenido,
            minimo=120,
            fecha_str="09-12-2026",
            base_dir=self.base_dir,
        )
        self.assertFalse(res["conflicto"])
        self.assertEqual(res["resumen"]["asistencias"], 1)
        self.assertTrue(os.path.isfile(os.path.join(self.base_dir, "raw", "09-12-2026.csv")))
        self.assertTrue(os.path.isfile(os.path.join(self.base_dir, "reportes", "09-12-2026.csv")))

        # Conflicto sin sobrescribir
        conflicto = asistencia.ingestar_informe(
            "09-12-2026.csv",
            contenido,
            minimo=155,
            sobrescribir=False,
            base_dir=self.base_dir,
        )
        self.assertTrue(conflicto["conflicto"])
        self.assertTrue(conflicto["raw_existe"])
        self.assertTrue(conflicto["reporte_existe"])

        # Con sobrescribir=True reemplaza y re-evalúa con el nuevo mínimo
        nuevo = asistencia.ingestar_informe(
            "09-12-2026.csv",
            contenido,
            minimo=155,
            sobrescribir=True,
            base_dir=self.base_dir,
        )
        self.assertFalse(nuevo["conflicto"])
        self.assertEqual(nuevo["resumen"]["asistencias"], 0)
        self.assertEqual(nuevo["resumen"]["faltas"], 4)

    def test_casi_llego_y_fuera_de_lista_con_monitor_y_coincidencias(self):
        enc_meet = ["Nombre", "Apellido", "Correo electrónico", "Duración"]
        filas_meet = [
            # Presente (no debe aparecer en posibles_coincidencias)
            ["José", "Pérez", "jperez@ejemplo.test", "2 h 40 min"],
            # En borde inferior de casi_llego (145 min) -> casi_llego=True
            ["Carlos", "Ramírez", "cramirez@ejemplo.test", "2 h 25 min"],
            # Debajo del margen (144 min) -> casi_llego=False
            ["Lucía", "Quispe", "lquispe@ejemplo.test", "2 h 24 min"],
            # Ausente en correo institucional (Ana María Torres Vega), entró con correo personal
            ["Ana María", "Torres Vega", "ana.personal@ejemplo.test", "2 h 50 min"],
            # Monitor fuera de lista
            ["Monitor", "Aula 01", "monitor.aula@ejemplo.test", "3 h 00 min"],
        ]
        res = asistencia.ingestar_informe(
            "10-12-2026.csv",
            _bytes_csv(enc_meet, filas_meet),
            base_dir=self.base_dir,
        )

        por_correo = {r["correo"]: r for r in res["registros"]}
        self.assertTrue(por_correo["cramirez@ejemplo.test"]["casi_llego"])
        self.assertFalse(por_correo["lquispe@ejemplo.test"]["casi_llego"])
        self.assertFalse(por_correo["jperez@ejemplo.test"]["casi_llego"])

        fuera = {f["correo"]: f for f in res["fuera_de_lista"]}
        self.assertIn("monitor.aula@ejemplo.test", fuera)
        self.assertTrue(fuera["monitor.aula@ejemplo.test"]["es_monitor"])

        self.assertIn("ana.personal@ejemplo.test", fuera)
        ana_fuera = fuera["ana.personal@ejemplo.test"]
        self.assertFalse(ana_fuera["es_monitor"])
        coinc = ana_fuera["posibles_coincidencias"]
        self.assertTrue(len(coinc) >= 1)
        self.assertEqual(coinc[0]["correo"], "atorres@ejemplo.test")
        self.assertGreaterEqual(coinc[0]["puntaje"], 3)
        # El presente jperez nunca debe ser sugerido como coincidencia ausente
        self.assertNotIn("jperez@ejemplo.test", [c["correo"] for c in coinc])

    def test_reprocesar_dia_con_nuevo_minimo(self):
        enc_meet = ["Nombre", "Apellido", "Correo electrónico", "Duración"]
        filas_meet = [
            ["José", "Pérez", "jperez@ejemplo.test", "2 h 10 min"],  # 130 min
            ["Lucía", "Quispe", "lquispe@ejemplo.test", "2 h 40 min"],  # 160 min
        ]
        res1 = asistencia.ingestar_informe(
            "11-12-2026.csv",
            _bytes_csv(enc_meet, filas_meet),
            minimo=155,
            base_dir=self.base_dir,
        )
        self.assertEqual(res1["resumen"]["asistencias"], 1)

        res2 = asistencia.reprocesar_dia("11-12-2026", minimo=125, base_dir=self.base_dir)
        self.assertEqual(res2["resumen"]["asistencias"], 2)
        self.assertEqual(res2["resumen"]["faltas"], 2)
        rep = asistencia.obtener_reporte("11-12-2026", base_dir=self.base_dir)
        self.assertEqual(rep["resumen"]["asistencias"], 2)

    def test_csv_punto_y_coma_tab_filas_incompletas_y_comillas_tardias(self):
        # Delimitador ';' con filas incompletas y comillas escapadas "" después de los primeros 8192 bytes
        for delim in (";", "\t"):
            lineas = [f"Nombre{delim}Apellido{delim}Correo electrónico{delim}Duración"]
            # Relleno > 9 KB sin comillas "" para que Sniffer no vea "" en la muestra inicial
            for idx in range(180):
                if idx % 2 == 0:
                    lineas.append(f"Invitado{idx}{delim}Apellido{idx}")  # fila incompleta (2 cols)
                else:
                    lineas.append(f"Invitado{idx}{delim}Apellido{idx}{delim}inv{idx}@ejemplo.test{delim}10 min")
            lineas.append(f'"José ""Pepe"""{delim}Pérez{delim}jperez@ejemplo.test{delim}2 h 40 min')
            ruta_meet = os.path.join(self.base_dir, f"meet_{'sc' if delim == ';' else 'tab'}.csv")
            with open(ruta_meet, "w", encoding="utf-8-sig", newline="") as f:
                f.write("\n".join(lineas) + "\n")

            det = asistencia.cargar_informe_detallado(ruta_meet)
            self.assertIn("jperez@ejemplo.test", det)
            self.assertAlmostEqual(det["jperez@ejemplo.test"]["minutos"], 160.0)
            self.assertEqual(det["jperez@ejemplo.test"]["nombre"], 'José "Pepe"')

    def test_colision_indices_de_columna_lanza_value_error(self):
        # Informe de Meet con encabezado ambiguo en una sola columna
        ruta_meet = os.path.join(self.base_dir, "meet_colision.csv")
        _escribir_csv(ruta_meet, ["Correo y Duración"], [["jperez@ejemplo.test 2 h 40 min"]])
        with self.assertRaises(ValueError):
            asistencia.cargar_informe_detallado(ruta_meet)
        self.assertFalse(asistencia._es_csv_meet_compatible(ruta_meet))

        # lista.csv con encabezado que colisiona Nombre y Apellido en la misma columna
        ruta_lista_mala = os.path.join(self.base_dir, "lista_mala.csv")
        _escribir_csv(ruta_lista_mala, ["Nombre y Apellido", "Correo"], [["Pérez, José", "jperez@ejemplo.test"]])
        with self.assertRaises(ValueError):
            asistencia.cargar_participantes(ruta_lista_mala)

        # Reporte con encabezado que colisiona Correo y Asistencia
        ruta_rep_malo = os.path.join(self.base_dir, "reportes", "15-12-2026.csv")
        _escribir_csv(ruta_rep_malo, ["Correo y Asistencia"], [["jperez@ejemplo.test A"]])
        with self.assertRaises(ValueError):
            asistencia.obtener_reporte("15-12-2026", base_dir=self.base_dir)

    def test_ingestar_conflicto_con_historico_dd_mm_yy(self):
        enc_meet = ["Nombre", "Apellido", "Correo electrónico", "Duración"]
        contenido = _bytes_csv(enc_meet, [["José", "Pérez", "jperez@ejemplo.test", "2 h 40 min"]])

        # Simular historial previo en formato corto DD-MM-YY.csv
        _escribir_csv(
            os.path.join(self.base_dir, "raw", "05-12-26.csv"),
            enc_meet,
            [["José", "Pérez", "jperez@ejemplo.test", "2 h 40 min"]],
        )
        res = asistencia.ingestar_informe(
            "05-12-2026.csv",
            contenido,
            sobrescribir=False,
            base_dir=self.base_dir,
        )
        self.assertTrue(res["conflicto"])
        self.assertTrue(res["raw_existe"])
        self.assertFalse(res["reporte_existe"])
        self.assertFalse(os.path.isfile(os.path.join(self.base_dir, "raw", "05-12-2026.csv")))




class TestCombinarInactivosYReprocesarLote(BaseWorkspaceTest):
    """Pruebas de vista previa al combinar, estado Inactivo y reprocesamiento por lote."""

    ENC_MEET = ["Nombre", "Apellido", "Correo electrónico", "Duración"]

    def _meet(self, filas):
        return _bytes_csv(self.ENC_MEET, filas)

    def _ingestar(self, fecha, filas, **kw):
        return asistencia.ingestar_informe(
            f"{fecha}.csv", self._meet(filas), base_dir=self.base_dir, **kw
        )

    def test_previsualizar_importar_lista_csv_no_modifica_disco(self):
        nueva = _bytes_csv(
            self.enc_lista,
            [
                ["José Luis", "Pérez Gómez", "jperez@ejemplo.test"],
                ["Lucía Sofía", "Quispe Mamani", "lquispe@ejemplo.test"],
                ["Elena", "Vargas Solís", "evargas@ejemplo.test"],
            ],
        )
        prev = asistencia.previsualizar_importar_lista_csv(nueva, modo="combinar", base_dir=self.base_dir)
        self.assertTrue(prev["ok"])
        self.assertEqual([p["correo"] for p in prev["nuevos"]], ["evargas@ejemplo.test"])
        self.assertEqual(
            sorted(p["correo"] for p in prev["desactivados"]),
            ["atorres@ejemplo.test", "cramirez@ejemplo.test"],
        )
        self.assertEqual(prev["reactivados"], [])
        self.assertEqual(prev["mantenidos_count"], 2)
        self.assertEqual(prev["total_resultante"], 5)
        self.assertEqual(prev["activos_resultante"], 3)
        # No debe crear respaldos ni modificar lista.csv
        self.assertFalse(os.path.exists(os.path.join(self.base_dir, ".backups")))
        self.assertEqual(len(asistencia.listar_participantes(base_dir=self.base_dir)), 4)

        # Cuando lista.csv no existe aún
        with tempfile.TemporaryDirectory() as vacio:
            prev_nuevo = asistencia.previsualizar_importar_lista_csv(nueva, modo="combinar", base_dir=vacio)
            self.assertFalse(prev_nuevo["lista_existe"])
            self.assertEqual(len(prev_nuevo["nuevos"]), 3)
            self.assertEqual(prev_nuevo["desactivados"], [])

    def test_combinar_sin_bajas_no_agrega_columna_estado_y_reactivacion_funciona(self):
        # Si todos los actuales siguen en la nueva lista, no añade columna Estado
        mismos_mas_uno = _bytes_csv(
            self.enc_lista,
            self.participantes_base + [["Elena", "Vargas Solís", "evargas@ejemplo.test"]],
        )
        res1 = asistencia.importar_lista_csv(mismos_mas_uno, modo="combinar", base_dir=self.base_dir)
        self.assertEqual(res1["agregados"], 1)
        self.assertEqual(res1["desactivados"], 0)
        enc1 = _leer_csv(os.path.join(self.base_dir, "lista.csv"))[0]
        self.assertNotIn("Estado", enc1)

        # Ahora falta atorres@ejemplo.test -> pasa a Inactivo
        sin_ana = _bytes_csv(
            self.enc_lista,
            [p for p in self.participantes_base if p[2] != "atorres@ejemplo.test"]
            + [["Elena", "Vargas Solís", "evargas@ejemplo.test"]],
        )
        res2 = asistencia.importar_lista_csv(sin_ana, modo="combinar", base_dir=self.base_dir)
        self.assertEqual(res2["desactivados"], 1)
        por_correo = {p["correo"]: p for p in asistencia.listar_participantes(base_dir=self.base_dir)}
        self.assertFalse(por_correo["atorres@ejemplo.test"]["activo"])
        self.assertEqual(por_correo["atorres@ejemplo.test"]["estado"], "Inactivo")

        # Si Ana vuelve en una nueva combinación -> se reactiva
        prev_react = asistencia.previsualizar_importar_lista_csv(mismos_mas_uno, modo="combinar", base_dir=self.base_dir)
        self.assertEqual([p["correo"] for p in prev_react["reactivados"]], ["atorres@ejemplo.test"])
        res3 = asistencia.importar_lista_csv(mismos_mas_uno, modo="combinar", base_dir=self.base_dir)
        self.assertEqual(res3["reactivados"], 1)
        por_correo3 = {p["correo"]: p for p in asistencia.listar_participantes(base_dir=self.base_dir)}
        self.assertTrue(por_correo3["atorres@ejemplo.test"]["activo"])

        # editar_participante puede cambiar activo manualmente
        editado = asistencia.editar_participante(
            "atorres@ejemplo.test",
            "Torres Vega",
            "Ana María",
            "atorres@ejemplo.test",
            base_dir=self.base_dir,
            activo=False,
        )
        self.assertFalse(editado["activo"])
        self.assertEqual(editado["estado"], "Inactivo")

    def test_inactivos_excluidos_de_nuevos_reportes_y_preservados_al_reprocesar(self):
        # Día 1 y Día 2 con lista original (4 estudiantes)
        self._ingestar("01-12-2026", [
            ["José", "Pérez", "jperez@ejemplo.test", "2 h 40 min"],
            ["Ana", "Torres", "atorres@ejemplo.test", "2 h 45 min"],
        ])
        self._ingestar("02-12-2026", [
            ["José", "Pérez", "jperez@ejemplo.test", "2 h 40 min"],
            ["Elena", "Vargas", "evargas@ejemplo.test", "2 h 50 min"],  # aún no estaba en lista
        ])
        # Justificar a Ana en Día 2
        asistencia.actualizar_registro(
            "02-12-2026", "atorres@ejemplo.test", "J", "Permiso médico", base_dir=self.base_dir
        )

        # Combinar nueva lista: agrega Elena (evargas), quita Ana (atorres -> Inactivo)
        nueva_lista = _bytes_csv(
            self.enc_lista,
            [
                ["José Luis", "Pérez Gómez", "jperez@ejemplo.test"],
                ["Lucía Sofía", "Quispe Mamani", "lquispe@ejemplo.test"],
                ["Carlos Eduardo", "Ramírez Díaz", "cramirez@ejemplo.test"],
                ["Elena", "Vargas Solís", "evargas@ejemplo.test"],
            ],
        )
        asistencia.importar_lista_csv(nueva_lista, modo="combinar", base_dir=self.base_dir)

        # Día 3 (nuevo): Ana NO aparece en el reporte diario ni se llena su asistencia; Estado no se filtra al CSV
        res_d3 = self._ingestar("03-12-2026", [
            ["José", "Pérez", "jperez@ejemplo.test", "2 h 40 min"],
            ["Elena", "Vargas", "evargas@ejemplo.test", "2 h 40 min"],
        ])
        correos_d3 = {r["correo"] for r in res_d3["registros"]}
        self.assertNotIn("atorres@ejemplo.test", correos_d3)
        self.assertIn("evargas@ejemplo.test", correos_d3)
        enc_d3 = _leer_csv(os.path.join(self.base_dir, "reportes", "03-12-2026.csv"))[1]
        self.assertNotIn("Estado", enc_d3)

        # Reprocesar Día 2: Elena ahora se evalúa (A), Ana conserva su "J" y observación, y NO aparece en fuera_de_lista
        reproc_d2 = asistencia.reprocesar_dia("02-12-2026", minimo=155, base_dir=self.base_dir)
        self.assertEqual(reproc_d2["preservados_inactivos"], 1)
        por_c_d2 = {r["correo"]: r for r in reproc_d2["registros"]}
        self.assertEqual(por_c_d2["evargas@ejemplo.test"]["asistencia"], "A")
        self.assertEqual(por_c_d2["atorres@ejemplo.test"]["asistencia"], "J")
        self.assertEqual(por_c_d2["atorres@ejemplo.test"]["observaciones"], "Permiso médico")
        self.assertNotIn("atorres@ejemplo.test", {f["correo"] for f in reproc_d2["fuera_de_lista"]})

        # Reprocesar Día 1: Ana conserva su "A" previa y NO aparece en fuera_de_lista aunque estuvo en Meet
        reproc_d1 = asistencia.reprocesar_dia("01-12-2026", minimo=155, base_dir=self.base_dir)
        por_c_d1 = {r["correo"]: r for r in reproc_d1["registros"]}
        self.assertEqual(por_c_d1["atorres@ejemplo.test"]["asistencia"], "A")
        self.assertNotIn("atorres@ejemplo.test", {f["correo"] for f in reproc_d1["fuera_de_lista"]})

        # Consultas globales: Ana sigue registrada como activo=False, con 2 días (A, J) y '—' en Día 3
        cons = asistencia.consultar_estudiantes(base_dir=self.base_dir)
        est_map = {e["correo"]: e for e in cons["estudiantes"]}
        self.assertFalse(est_map["atorres@ejemplo.test"]["activo"])
        self.assertEqual(est_map["atorres@ejemplo.test"]["dias_totales"], 2)

        hist_ana = asistencia.historial_estudiante("atorres@ejemplo.test", base_dir=self.base_dir)
        self.assertFalse(hist_ana["estudiante"]["activo"])
        self.assertEqual([h["fecha"] for h in hist_ana["historial"]], ["02-12-2026", "01-12-2026"])
        self.assertEqual([h["asistencia"] for h in hist_ana["historial"]], ["J", "A"])

        matriz = asistencia.obtener_matriz(base_dir=self.base_dir)
        fila_ana = next(f for f in matriz["filas"] if f["correo"] == "atorres@ejemplo.test")
        self.assertFalse(fila_ana["activo"])
        self.assertIn("01-12-2026", fila_ana["celdas"])
        self.assertIn("02-12-2026", fila_ana["celdas"])
        self.assertNotIn("03-12-2026", fila_ana["celdas"])

    def test_listar_raws_y_reprocesar_dias_todos_y_rango(self):
        self._ingestar("01-12-2026", [["José", "Pérez", "jperez@ejemplo.test", "2 h 10 min"]])  # 130 min
        self._ingestar("02-12-2026", [["José", "Pérez", "jperez@ejemplo.test", "2 h 10 min"]])  # 130 min
        self._ingestar("03-12-2026", [["José", "Pérez", "jperez@ejemplo.test", "2 h 40 min"]])  # 160 min
        # Reporte sin raw en 04-12-2026
        _escribir_csv(
            os.path.join(self.base_dir, "reportes", "04-12-2026.csv"),
            ["Apellido", "Nombre", "Correo", "Permanencia", "Asistencia", "Observaciones"],
            [["José Luis", "Pérez Gómez", "jperez@ejemplo.test", "2 h 40 min", "A", ""]],
        )
        asistencia.actualizar_registro("01-12-2026", "lquispe@ejemplo.test", "J", "Permiso", base_dir=self.base_dir)

        raws = asistencia.listar_raws(base_dir=self.base_dir)
        self.assertEqual([r["fecha"] for r in raws], ["01-12-2026", "02-12-2026", "03-12-2026"])
        self.assertEqual(raws[0]["justificados"], 1)
        self.assertTrue(all(r["tiene_reporte"] for r in raws))

        # Reprocesar por rango 02-12 a 04-12 con mínimo 125 min -> procesa 02 y 03, omite 04 sin raw
        res_rango = asistencia.reprocesar_dias(
            minimo=125, desde="02-12-2026", hasta="04-12-2026", base_dir=self.base_dir
        )
        self.assertTrue(res_rango["ok"])
        self.assertEqual(res_rango["procesados"], 2)
        self.assertEqual(res_rango["omitidos_sin_raw"], ["04-12-2026"])
        rep_d2 = asistencia.obtener_reporte("02-12-2026", base_dir=self.base_dir)
        self.assertEqual(rep_d2["minimo_considerado"], 125)
        self.assertEqual(rep_d2["resumen"]["asistencias"], 1)
        # Día 1 no fue tocado por el rango
        rep_d1 = asistencia.obtener_reporte("01-12-2026", base_dir=self.base_dir)
        self.assertEqual(rep_d1["minimo_considerado"], 155)
        self.assertEqual(rep_d1["resumen"]["justificados"], 1)

        # Reprocesar todos con mínimo 155 -> Día 2 vuelve a 0 asistencias y Día 1 conserva el justificado
        res_todos = asistencia.reprocesar_dias(minimo=155, base_dir=self.base_dir)
        self.assertEqual(res_todos["procesados"], 3)
        self.assertEqual(res_todos["preservados_justificados_total"], 1)
        self.assertEqual(asistencia.obtener_reporte("02-12-2026", base_dir=self.base_dir)["resumen"]["asistencias"], 0)
        rep_d1_post = asistencia.obtener_reporte("01-12-2026", base_dir=self.base_dir)
        por_c_d1_post = {r["correo"]: r for r in rep_d1_post["registros"]}
        self.assertEqual(por_c_d1_post["lquispe@ejemplo.test"]["asistencia"], "J")
        self.assertEqual(por_c_d1_post["lquispe@ejemplo.test"]["observaciones"], "Permiso")

        # Errores de validación
        with self.assertRaises(ValueError):
            asistencia.reprocesar_dias(minimo=0, base_dir=self.base_dir)
        with self.assertRaises(ValueError):
            asistencia.reprocesar_dias(desde="10-12-2026", hasta="01-12-2026", base_dir=self.base_dir)
        with self.assertRaises(ValueError):
            asistencia.reprocesar_dias(desde="20-12-2026", hasta="25-12-2026", base_dir=self.base_dir)

    def test_reprocesar_dia_y_lote_preserva_justificados_y_observaciones(self):
        # Día 1: José 130 min, Lucía 150 min (casi llegó), Ana ausente, Carlos 160 min
        self._ingestar("01-12-2026", [
            ["José", "Pérez", "jperez@ejemplo.test", "2 h 10 min"],
            ["Lucía", "Quispe", "lquispe@ejemplo.test", "2 h 30 min"],
            ["Carlos", "Ramírez", "cramirez@ejemplo.test", "2 h 40 min"],
        ])
        # Día 2: José 130 min, Ana ausente
        self._ingestar("02-12-2026", [
            ["José", "Pérez", "jperez@ejemplo.test", "2 h 10 min"],
        ])

        # Justificar en Día 1:
        # - Ana (ausente) con observación
        # - José (130 min) con observación (no debe pasar a A al bajar mínimo a 120)
        # - Lucía (150 min) con observación vacía "" (no debe pasar a A ni marcar casi_llego)
        asistencia.actualizar_registro("01-12-2026", "atorres@ejemplo.test", "J", "Justificación médica", base_dir=self.base_dir)
        asistencia.actualizar_registro("01-12-2026", "jperez@ejemplo.test", "J", "Permiso autorizado", base_dir=self.base_dir)
        asistencia.actualizar_registro("01-12-2026", "lquispe@ejemplo.test", "J", "", base_dir=self.base_dir)

        # Justificar en Día 2 a Ana
        asistencia.actualizar_registro("02-12-2026", "atorres@ejemplo.test", "J", "Cita médica", base_dir=self.base_dir)

        # Reprocesar Día 1 con mínimo 120: José/Lucía/Ana deben seguir en J con sus observaciones exactas
        res_d1 = asistencia.reprocesar_dia("01-12-2026", minimo=120, base_dir=self.base_dir)
        self.assertEqual(res_d1["preservados_justificados"], 3)
        self.assertEqual(res_d1["resumen"]["justificados"], 3)
        self.assertEqual(res_d1["resumen"]["asistencias"], 1)
        self.assertEqual(res_d1["resumen"]["faltas"], 0)
        self.assertEqual(res_d1["resumen"]["casi_llego"], 0)

        por_c_d1 = {r["correo"]: r for r in res_d1["registros"]}
        self.assertEqual(por_c_d1["atorres@ejemplo.test"]["asistencia"], "J")
        self.assertEqual(por_c_d1["atorres@ejemplo.test"]["observaciones"], "Justificación médica")
        self.assertEqual(por_c_d1["jperez@ejemplo.test"]["asistencia"], "J")
        self.assertEqual(por_c_d1["jperez@ejemplo.test"]["observaciones"], "Permiso autorizado")
        self.assertEqual(por_c_d1["lquispe@ejemplo.test"]["asistencia"], "J")
        self.assertEqual(por_c_d1["lquispe@ejemplo.test"]["observaciones"], "")
        self.assertFalse(por_c_d1["lquispe@ejemplo.test"]["casi_llego"])

        # Verificar persistencia en disco
        rep_d1 = asistencia.obtener_reporte("01-12-2026", base_dir=self.base_dir)
        por_c_rep1 = {r["correo"]: r for r in rep_d1["registros"]}
        self.assertEqual(por_c_rep1["jperez@ejemplo.test"]["asistencia"], "J")
        self.assertEqual(por_c_rep1["jperez@ejemplo.test"]["observaciones"], "Permiso autorizado")
        self.assertEqual(por_c_rep1["lquispe@ejemplo.test"]["observaciones"], "")

        # Reprocesar por rango (solo Día 2) con mínimo 120: José (F no justificado) pasa a A, Ana conserva J y observación
        res_rango = asistencia.reprocesar_dias(
            minimo=120, desde="02-12-2026", hasta="02-12-2026", base_dir=self.base_dir
        )
        self.assertEqual(res_rango["procesados"], 1)
        self.assertEqual(res_rango["preservados_justificados_total"], 1)
        rep_d2 = asistencia.obtener_reporte("02-12-2026", base_dir=self.base_dir)
        por_c_rep2 = {r["correo"]: r for r in rep_d2["registros"]}
        self.assertEqual(por_c_rep2["jperez@ejemplo.test"]["asistencia"], "A")
        self.assertEqual(por_c_rep2["atorres@ejemplo.test"]["asistencia"], "J")
        self.assertEqual(por_c_rep2["atorres@ejemplo.test"]["observaciones"], "Cita médica")

        # Reprocesar todos los días con mínimo 155: conserva los 4 justificados totales (3 en Día 1 + 1 en Día 2)
        res_todos = asistencia.reprocesar_dias(minimo=155, base_dir=self.base_dir)
        self.assertEqual(res_todos["procesados"], 2)
        self.assertEqual(res_todos["preservados_justificados_total"], 4)
        rep_d1_final = asistencia.obtener_reporte("01-12-2026", base_dir=self.base_dir)
        por_c_final = {r["correo"]: r for r in rep_d1_final["registros"]}
        self.assertEqual(por_c_final["atorres@ejemplo.test"]["observaciones"], "Justificación médica")
        self.assertEqual(por_c_final["jperez@ejemplo.test"]["observaciones"], "Permiso autorizado")


class TestAuditoriaIngestaReproceso(BaseWorkspaceTest):
    """Pruebas de auditoría para ingesta, desempate, huérfanos y reversión."""


    ENC_MEET = ["Nombre", "Apellido", "Correo electrónico", "Duración"]

    def _meet(self, filas):
        return _bytes_csv(self.ENC_MEET, filas)

    def _ingestar(self, fecha, filas, **kw):
        return asistencia.ingestar_informe(
            fecha + ".csv", self._meet(filas), base_dir=self.base_dir, **kw
        )

    def test_busqueda_por_fecha_consistente_con_descubrir(self):
        rep = os.path.join(self.base_dir, "reportes")
        os.makedirs(rep)
        for nombre in ("2026-12-08.CSV", "05-12-26.csv", ".~lock.06-12-2026.csv#", "consolidado_a.csv"):
            open(os.path.join(rep, nombre), "w").close()
        descubiertos = {f: n for f, n, _ in asistencia._descubrir_reportes(self.base_dir)}
        self.assertEqual(set(descubiertos), {datetime.date(2026, 12, 8), datetime.date(2026, 12, 5)})
        for fecha, nombre in descubiertos.items():
            ruta = asistencia.buscar_reporte_por_fecha(fecha, base_dir=self.base_dir)
            self.assertEqual(os.path.basename(ruta), nombre)

    def test_desempate_determinista_y_canonico_primero(self):
        rep = os.path.join(self.base_dir, "reportes")
        os.makedirs(rep)
        for nombre in ("b 2026-12-08.csv", "a 2026-12-08.csv"):
            open(os.path.join(rep, nombre), "w").close()
        r = asistencia.buscar_reporte_por_fecha("08-12-2026", base_dir=self.base_dir)
        self.assertEqual(os.path.basename(r), "a 2026-12-08.csv")
        open(os.path.join(rep, "08-12-26.csv"), "w").close()
        r = asistencia.buscar_reporte_por_fecha("08-12-2026", base_dir=self.base_dir)
        self.assertEqual(os.path.basename(r), "08-12-26.csv")
        open(os.path.join(rep, "08-12-2026.csv"), "w").close()
        r = asistencia.buscar_reporte_por_fecha("08-12-2026", base_dir=self.base_dir)
        self.assertEqual(os.path.basename(r), "08-12-2026.csv")

    def test_casi_llego_consistente_evaluar_y_reporte(self):
        res = self._ingestar("01-12-2026", [
            ["José Luis", "Pérez Gómez", "jperez@ejemplo.test", "2 h 34 min 50 s"],
            ["Lucía Sofía", "Quispe Mamani", "lquispe@ejemplo.test", "2 h 30 min"],
            ["Carlos", "Ramírez", "cramirez@ejemplo.test", "2 h 24 min"],
        ])
        por_correo = {r["correo"]: r["casi_llego"] for r in res["registros"]}
        rep = asistencia.obtener_reporte("01-12-2026", base_dir=self.base_dir)
        por_correo_rep = {r["correo"]: r["casi_llego"] for r in rep["registros"]}
        self.assertEqual(por_correo, por_correo_rep)
        self.assertTrue(por_correo["lquispe@ejemplo.test"])
        self.assertFalse(por_correo["cramirez@ejemplo.test"])
        self.assertEqual(res["resumen"]["casi_llego"], rep["resumen"]["casi_llego"])

    def test_minimo_inferido_solo_de_obs_automaticas_de_f(self):
        rep = os.path.join(self.base_dir, "reportes")
        os.makedirs(rep)
        enc = ["Nombre", "Apellido", "Correo", "Permanencia", "Asistencia", "Observaciones"]
        _escribir_csv(os.path.join(rep, "01-12-2026.csv"), enc, [
            ["A", "B", "a@ejemplo.test", "3 h 00 min", "J", "Estuvo 1 h 00 min, menos de 1 h 00 min"],
            ["C", "D", "c@ejemplo.test", "1 h 00 min", "F", "Faltó, menos de 5 min"],
            ["E", "F", "e@ejemplo.test", "2 h 00 min", "F", "Estuvo 2 h 00 min, menos de 2 h 30 min"],
        ])
        _, _, _, meta = asistencia._leer_reporte_con_meta(os.path.join(rep, "01-12-2026.csv"))
        self.assertEqual(meta["minimo_minutos"], 150)
        self.assertFalse(meta["minimo_explicito"])

    # 10
    def test_sobrescribir_elimina_huerfano_corto(self):
        self._ingestar("01-12-2026", [["a", "b", "jperez@ejemplo.test", "3 h"]])
        rep = os.path.join(self.base_dir, "reportes")
        raw = os.path.join(self.base_dir, "raw")
        os.replace(os.path.join(rep, "01-12-2026.csv"), os.path.join(rep, "01-12-26.csv"))
        os.replace(os.path.join(raw, "01-12-2026.csv"), os.path.join(raw, "01-12-26.csv"))
        lock = os.path.join(rep, ".~lock.01-12-26.csv#")
        open(lock, "w").close()
        self._ingestar("01-12-2026", [["a", "b", "jperez@ejemplo.test", "1 h"]], sobrescribir=True)
        self.assertFalse(os.path.exists(os.path.join(rep, "01-12-26.csv")))
        self.assertFalse(os.path.exists(os.path.join(raw, "01-12-26.csv")))
        self.assertTrue(os.path.exists(os.path.join(rep, "01-12-2026.csv")))
        self.assertTrue(os.path.exists(lock))
        # reprocesar
        os.replace(os.path.join(rep, "01-12-2026.csv"), os.path.join(rep, "01-12-26.csv"))
        asistencia.reprocesar_dia("01-12-2026", base_dir=self.base_dir)
        self.assertFalse(os.path.exists(os.path.join(rep, "01-12-26.csv")))

    def test_ingesta_revierte_reporte_si_falla_raw(self):
        with unittest.mock.patch("asistencia.archivos._escribir_bytes_atomico", side_effect=OSError("disco lleno")):
            with self.assertRaises(OSError):
                self._ingestar("01-12-2026", [["a", "b", "jperez@ejemplo.test", "3 h"]])
        self.assertFalse(os.path.exists(os.path.join(self.base_dir, "reportes", "01-12-2026.csv")))
        self.assertFalse(os.path.exists(os.path.join(self.base_dir, "raw", "01-12-2026.csv")))

    def test_ingestar_sobrescribir_preserva_justificados_e_inactivos(self):
        # Día 1 inicial con Carlos ausente y Lucía asistiendo
        self._ingestar("01-12-2026", [["Lucía", "Quispe", "lquispe@ejemplo.test", "3 h"]])
        asistencia.actualizar_registro(
            "01-12-2026",
            "cramirez@ejemplo.test",
            "J",
            "Justificación médica",
            base_dir=self.base_dir,
        )
        # Pasar a Lucía a Inactivo
        asistencia.editar_participante(
            "lquispe@ejemplo.test",
            "Quispe Mamani",
            "Lucía Sofía",
            "lquispe@ejemplo.test",
            base_dir=self.base_dir,
            activo=False,
        )

        # Conflicto sin sobrescribir informa justificados_existentes
        conf = self._ingestar("01-12-2026", [["José", "Pérez", "jperez@ejemplo.test", "3 h"]], sobrescribir=False)
        self.assertTrue(conf["conflicto"])
        self.assertEqual(conf["justificados_existentes"], 1)

        # Sobrescribir conserva J + observación de Carlos y fila histórica de Lucía Inactivo
        sob = self._ingestar("01-12-2026", [["José", "Pérez", "jperez@ejemplo.test", "3 h"]], sobrescribir=True)
        self.assertFalse(sob["conflicto"])
        self.assertEqual(sob["preservados_justificados"], 1)
        self.assertEqual(sob["preservados_inactivos"], 1)
        por_c = {r["correo"]: r for r in sob["registros"]}
        self.assertEqual(por_c["cramirez@ejemplo.test"]["asistencia"], "J")
        self.assertEqual(por_c["cramirez@ejemplo.test"]["observaciones"], "Justificación médica")
        self.assertEqual(por_c["lquispe@ejemplo.test"]["asistencia"], "A")
        self.assertEqual(por_c["jperez@ejemplo.test"]["asistencia"], "A")
