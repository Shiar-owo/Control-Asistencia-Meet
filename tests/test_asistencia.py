"""Pruebas unitarias e integración para asistencia.py y script_asistencia.py."""

import csv
import datetime
import os
import subprocess
import sys
import tempfile
import time
import unittest

import asistencia

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT_PATH = os.path.join(REPO_ROOT, "script_asistencia.py")


def _escribir_csv(ruta, encabezados, filas, delimitador=","):
    os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    with open(ruta, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=delimitador)
        writer.writerow(encabezados)
        writer.writerows(filas)


def _bytes_csv(encabezados, filas, delimitador=","):
    import io

    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=delimitador)
    writer.writerow(encabezados)
    writer.writerows(filas)
    return buf.getvalue().encode("utf-8-sig")


def _leer_csv(ruta):
    with open(ruta, newline="", encoding="utf-8-sig") as f:
        return list(csv.reader(f))


class TestFechasYDuraciones(unittest.TestCase):
    """Pruebas unitarias de extracción de fechas, parse_duracion y fmt."""

    def test_fecha_de_nombre_formatos(self):
        self.assertEqual(
            asistencia.fecha_de_nombre("Informe de asistencia a ano-bzrt-fpf (2026-12-08 15:39).csv"),
            datetime.date(2026, 12, 8),
        )
        self.assertEqual(
            asistencia.fecha_de_nombre("08-12-2026.csv"),
            datetime.date(2026, 12, 8),
        )
        self.assertEqual(
            asistencia.fecha_de_nombre("reporte_08-12-26.csv"),
            datetime.date(2026, 12, 8),
        )
        self.assertEqual(
            asistencia.fecha_de_nombre("/ruta/cualquiera/01-05-25.csv"),
            datetime.date(2025, 5, 1),
        )
        self.assertIsNone(asistencia.fecha_de_nombre("informe_sin_fecha.csv"))
        self.assertIsNone(asistencia.fecha_de_nombre("31-02-2026.csv"))

    def test_parse_duracion_y_fmt(self):
        self.assertAlmostEqual(asistencia.parse_duracion("02:15:00"), 135.0)
        self.assertAlmostEqual(asistencia.parse_duracion("02:34:30"), 154.5)
        self.assertAlmostEqual(asistencia.parse_duracion("2 h 40 min"), 160.0)
        self.assertAlmostEqual(asistencia.parse_duracion("1 hr 5 min 30 s"), 65.5)
        self.assertAlmostEqual(asistencia.parse_duracion("45 min"), 45.0)
        self.assertAlmostEqual(asistencia.parse_duracion(""), 0.0)

        self.assertEqual(asistencia.fmt(0), "0 h 00 min")
        self.assertEqual(asistencia.fmt(155), "2 h 35 min")
        self.assertEqual(asistencia.fmt(154.8), "2 h 35 min")
        self.assertEqual(asistencia.fmt(65.5), "1 h 06 min")


class BaseWorkspaceTest(unittest.TestCase):
    """Clase base que prepara un directorio temporal aislado por prueba."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base_dir = self._tmp.name
        self.enc_lista = ["Apellido", "Nombre", "Dirección de correo electrónico"]
        # Nota: en lista.csv la columna "Nombre" tiene apellidos y "Apellido" tiene nombres.
        self.participantes_base = [
            ["José Luis", "Pérez Gómez", "jperez@ejemplo.test"],
            ["Lucía Sofía", "Quispe Mamani", "lquispe@ejemplo.test"],
            ["Carlos Eduardo", "Ramírez Díaz", "cramirez@ejemplo.test"],
            ["Ana María", "Torres Vega", "atorres@ejemplo.test"],
        ]
        _escribir_csv(
            os.path.join(self.base_dir, "lista.csv"),
            self.enc_lista,
            self.participantes_base,
        )

    def tearDown(self):
        self._tmp.cleanup()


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


class TestConsultasYReportes(BaseWorkspaceTest):
    """Pruebas de listar_dias, obtener_reporte, actualizar_registro, historial, matriz y consolidado."""

    def _poblar_tres_dias(self):
        enc_rep = ["Apellido", "Nombre", "Dirección de correo electrónico", "Permanencia", "Asistencia", "Observaciones"]
        # Día 1: formato DD-MM-YY.csv (01-12-26.csv)
        _escribir_csv(
            os.path.join(self.base_dir, "reportes", "01-12-26.csv"),
            enc_rep,
            [
                ["José Luis", "Pérez Gómez", "jperez@ejemplo.test", "2 h 40 min", "A", ""],
                ["Lucía Sofía", "Quispe Mamani", "lquispe@ejemplo.test", "2 h 30 min", "F", "Estuvo 2 h 30 min, menos de 2 h 35 min"],
                ["Carlos Eduardo", "Ramírez Díaz", "cramirez@ejemplo.test", "0 h 00 min", "F", "No aparece en la lista de Meet"],
                ["Ana María", "Torres Vega", "atorres@ejemplo.test", "2 h 50 min", "A", ""],
            ],
        )
        # Día 2: formato DD-MM-YYYY.csv (02-12-2026.csv)
        _escribir_csv(
            os.path.join(self.base_dir, "reportes", "02-12-2026.csv"),
            enc_rep,
            [
                ["José Luis", "Pérez Gómez", "jperez@ejemplo.test", "2 h 45 min", "A", ""],
                ["Lucía Sofía", "Quispe Mamani", "lquispe@ejemplo.test", "0 h 00 min", "F", "No aparece en la lista de Meet"],
                ["Carlos Eduardo", "Ramírez Díaz", "cramirez@ejemplo.test", "0 h 00 min", "F", "No aparece en la lista de Meet"],
                ["Ana María", "Torres Vega", "atorres@ejemplo.test", "2 h 40 min", "A", ""],
            ],
        )
        # Día 3: formato DD-MM-YYYY.csv (03-12-2026.csv)
        _escribir_csv(
            os.path.join(self.base_dir, "reportes", "03-12-2026.csv"),
            enc_rep,
            [
                ["José Luis", "Pérez Gómez", "jperez@ejemplo.test", "2 h 35 min", "A", ""],
                ["Lucía Sofía", "Quispe Mamani", "lquispe@ejemplo.test", "2 h 40 min", "A", ""],
                ["Carlos Eduardo", "Ramírez Díaz", "cramirez@ejemplo.test", "0 h 00 min", "F", "No aparece en la lista de Meet"],
                ["Ana María", "Torres Vega", "atorres@ejemplo.test", "0 h 00 min", "J", "Justificación médica"],
            ],
        )
        # Archivos que listar_dias debe ignorar
        _escribir_csv(os.path.join(self.base_dir, "reportes", ".~lock.02-12-2026.csv#"), ["x"], [["y"]])
        _escribir_csv(os.path.join(self.base_dir, "reportes", "consolidado_01-12-2026_a_03-12-2026.csv"), ["x"], [["y"]])

    def test_listar_dias_ignora_lock_y_consolidado(self):
        self._poblar_tres_dias()
        dias = asistencia.listar_dias(base_dir=self.base_dir)
        self.assertEqual([d["fecha"] for d in dias], ["01-12-2026", "02-12-2026", "03-12-2026"])
        self.assertEqual(dias[0]["archivo"], "01-12-26.csv")
        self.assertEqual(dias[1]["archivo"], "02-12-2026.csv")
        self.assertEqual(dias[2]["justificados"], 1)

    def test_obtener_reporte_filtros_y_actualizar_registro(self):
        self._poblar_tres_dias()

        # Filtro estado CASI en día 1 (Lucía con 2 h 30 min)
        rep_casi = asistencia.obtener_reporte("01-12-2026", estado="CASI", base_dir=self.base_dir)
        self.assertEqual(len(rep_casi["registros"]), 1)
        self.assertEqual(rep_casi["registros"][0]["correo"], "lquispe@ejemplo.test")

        # Filtro estado J en día 3 + búsqueda q sin tildes
        rep_j = asistencia.obtener_reporte("03-12-2026", estado="J", q="medica", base_dir=self.base_dir)
        self.assertEqual(len(rep_j["registros"]), 1)
        self.assertEqual(rep_j["registros"][0]["correo"], "atorres@ejemplo.test")

        # Búsqueda q sin tildes sobre nombre ("jose" -> "José Luis")
        rep_q = asistencia.obtener_reporte("03-12-2026", q="jose", base_dir=self.base_dir)
        self.assertEqual(len(rep_q["registros"]), 1)
        self.assertEqual(rep_q["registros"][0]["correo"], "jperez@ejemplo.test")

        # Filtros A y F
        self.assertEqual(len(asistencia.obtener_reporte("03-12-2026", estado="A", base_dir=self.base_dir)["registros"]), 2)
        self.assertEqual(len(asistencia.obtener_reporte("03-12-2026", estado="F", base_dir=self.base_dir)["registros"]), 1)

        # Actualizar registro de Lucía en día 2 a J
        actualizado = asistencia.actualizar_registro(
            "02-12-2026",
            "lquispe@ejemplo.test",
            "J",
            "Permiso académico",
            base_dir=self.base_dir,
        )
        self.assertEqual(actualizado["asistencia"], "J")
        self.assertEqual(actualizado["observaciones"], "Permiso académico")

        rep_dia2 = asistencia.obtener_reporte("02-12-2026", estado="J", base_dir=self.base_dir)
        self.assertEqual(len(rep_dia2["registros"]), 1)
        self.assertEqual(rep_dia2["resumen"]["justificados"], 1)

    def test_actualizar_registro_reporte_vacio_lanza_value_error(self):
        ruta_vacio = os.path.join(self.base_dir, "reportes", "16-12-2026.csv")
        os.makedirs(os.path.dirname(ruta_vacio), exist_ok=True)
        with open(ruta_vacio, "w", encoding="utf-8-sig") as f:
            f.write("\n  \n")

        with self.assertRaises(ValueError):
            asistencia.actualizar_registro(
                "16-12-2026",
                "jperez@ejemplo.test",
                "J",
                "Permiso",
                base_dir=self.base_dir,
            )

    def test_consultar_estudiantes_historial_matriz_y_consolidado(self):
        self._poblar_tres_dias()

        cons = asistencia.consultar_estudiantes(base_dir=self.base_dir)
        self.assertEqual(cons["dias_analizados"], 3)
        por_correo = {e["correo"]: e for e in cons["estudiantes"]}

        # Carlos faltó los 3 días seguidos
        carlos = por_correo["cramirez@ejemplo.test"]
        self.assertEqual(carlos["faltas"], 3)
        self.assertEqual(carlos["racha_faltas_actual"], 3)
        self.assertEqual(carlos["racha_faltas_max"], 3)
        self.assertTrue(carlos["alerta_faltas"])

        # Lucía faltó día 1 y 2, asistió día 3 -> racha_actual=0, racha_max=2
        lucia = por_correo["lquispe@ejemplo.test"]
        self.assertEqual(lucia["faltas"], 2)
        self.assertEqual(lucia["racha_faltas_actual"], 0)
        self.assertEqual(lucia["racha_faltas_max"], 2)

        # Filtro min_consecutivas=3 devuelve solo a Carlos
        filtrados = asistencia.consultar_estudiantes(min_consecutivas=3, base_dir=self.base_dir)
        self.assertEqual([e["correo"] for e in filtrados["estudiantes"]], ["cramirez@ejemplo.test"])

        # Historial de Ana María (de más reciente a más antigua)
        hist = asistencia.historial_estudiante("atorres@ejemplo.test", base_dir=self.base_dir)
        self.assertEqual([h["fecha"] for h in hist["historial"]], ["03-12-2026", "02-12-2026", "01-12-2026"])
        self.assertEqual([h["asistencia"] for h in hist["historial"]], ["J", "A", "A"])

        # Matriz
        matriz = asistencia.obtener_matriz(base_dir=self.base_dir)
        self.assertEqual(matriz["fechas"], ["01-12-2026", "02-12-2026", "03-12-2026"])
        self.assertEqual(len(matriz["tendencia"]), 3)
        self.assertEqual(len(matriz["filas"]), 4)

        # Exportar consolidado
        ruta_cons = asistencia.exportar_consolidado(base_dir=self.base_dir)
        self.assertTrue(os.path.isfile(ruta_cons))
        self.assertTrue(os.path.basename(ruta_cons).startswith("consolidado_01-12-2026_a_03-12-2026"))
        filas_cons = _leer_csv(ruta_cons)
        self.assertIn("Racha Faltas Max", filas_cons[0])
        self.assertEqual(len(filas_cons), 5)  # encabezado + 4 estudiantes

        # listar_dias sigue ignorando el consolidado recién creado
        self.assertEqual(len(asistencia.listar_dias(base_dir=self.base_dir)), 3)


class TestListaParticipantes(BaseWorkspaceTest):
    """Pruebas CRUD sobre lista.csv con respaldos en .backups/ y validaciones."""

    def test_agregar_editar_eliminar_y_respaldos(self):
        # Agregar participante nuevo
        agregado = asistencia.agregar_participante(
            "Fernández Cruz",
            "Mateo",
            "mfernandez@ejemplo.test",
            base_dir=self.base_dir,
        )
        self.assertEqual(agregado["correo"], "mfernandez@ejemplo.test")
        backups_dir = os.path.join(self.base_dir, ".backups")
        self.assertTrue(os.path.isdir(backups_dir))
        self.assertEqual(len(os.listdir(backups_dir)), 1)

        # Duplicado (case/whitespace insensitive) -> ValueError
        with self.assertRaises(ValueError):
            asistencia.agregar_participante(
                "Fernández Cruz",
                "Mateo",
                "MFERNANDEZ@EJEMPLO.TEST",
                base_dir=self.base_dir,
            )

        # Editar participante cambiando correo
        editado = asistencia.editar_participante(
            "mfernandez@ejemplo.test",
            "Fernández Vega",
            "Mateo Andrés",
            "mfernandez.nuevo@ejemplo.test",
            base_dir=self.base_dir,
        )
        self.assertEqual(editado["correo"], "mfernandez.nuevo@ejemplo.test")
        self.assertEqual(len(os.listdir(backups_dir)), 2)

        # No permitir editar al correo de otro participante existente
        with self.assertRaises(ValueError):
            asistencia.editar_participante(
                "mfernandez.nuevo@ejemplo.test",
                "Fernández Vega",
                "Mateo Andrés",
                "jperez@ejemplo.test",
                base_dir=self.base_dir,
            )

        # Eliminar participante
        eliminado = asistencia.eliminar_participante("mfernandez.nuevo@ejemplo.test", base_dir=self.base_dir)
        self.assertEqual(eliminado["apellidos"], "Fernández Vega")
        self.assertEqual(len(os.listdir(backups_dir)), 3)

        # Verificar que ya no está en lista.csv
        correos = [p["correo"] for p in asistencia.listar_participantes(base_dir=self.base_dir)]
        self.assertNotIn("mfernandez.nuevo@ejemplo.test", correos)

    def test_importar_lista_csv_reemplazar_combinar_y_validacion(self):
        # 1. Crear lista.csv desde cero en un directorio vacío
        with tempfile.TemporaryDirectory() as nuevo_dir:
            csv_ini = _bytes_csv(
                ["Apellido", "Nombre", "Correo electrónico"],
                [
                    ["Ana", "Zapata Cruz", "azapata@ejemplo.test"],
                    ["Ana", "Zapata Cruz", "AZAPATA@EJEMPLO.TEST"],  # duplicado
                    ["Luis", "Campos Vega", "lcampos@ejemplo.test"],
                ],
            )
            res_nuevo = asistencia.importar_lista_csv(csv_ini, modo="reemplazar", base_dir=nuevo_dir)
            self.assertTrue(res_nuevo["ok"])
            self.assertEqual(res_nuevo["total"], 2)
            self.assertEqual(res_nuevo["omitidos_duplicados"], 1)
            self.assertIsNone(res_nuevo["respaldo"])
            self.assertTrue(os.path.isfile(os.path.join(nuevo_dir, "lista.csv")))

        # 2. Reemplazar lista existente (debe crear respaldo y respetar orden)
        csv_reemplazo = _bytes_csv(
            ["Nombre", "Apellido", "Email"],
            [
                ["Zúñiga Rojas", "Sofía", "szuniga@ejemplo.test"],
                ["Benítez Quispe", "Mario", "mbenitez@ejemplo.test"],
            ],
        )
        res_rep = asistencia.importar_lista_csv(csv_reemplazo, modo="reemplazar", base_dir=self.base_dir)
        self.assertEqual(res_rep["total"], 2)
        self.assertIsNotNone(res_rep["respaldo"])
        backups_dir = os.path.join(self.base_dir, ".backups")
        self.assertIn(res_rep["respaldo"], os.listdir(backups_dir))
        self.assertEqual(
            [p["apellidos"] for p in res_rep["participantes"]],
            ["Benítez Quispe", "Zúñiga Rojas"],
        )

        # 3. Combinar agregando solo nuevos correos
        csv_comb = _bytes_csv(
            ["Apellido", "Nombre", "Correo"],
            [
                ["Mario", "Benítez Quispe", "MBENITEZ@ejemplo.test"],  # ya existe
                ["Carla", "Alarcón Díaz", "calarcon@ejemplo.test"],     # nuevo
            ],
        )
        res_comb = asistencia.importar_lista_csv(csv_comb, modo="combinar", base_dir=self.base_dir)
        self.assertEqual(res_comb["total"], 3)
        self.assertEqual(res_comb["agregados"], 1)
        self.assertEqual(res_comb["omitidos_duplicados"], 1)

        # 4. CSV inválido no modifica la lista actual
        csv_malo = _bytes_csv(["Col1", "Col2"], [["a", "b"]])
        with self.assertRaises(ValueError):
            asistencia.importar_lista_csv(csv_malo, modo="reemplazar", base_dir=self.base_dir)
        self.assertEqual(len(asistencia.listar_participantes(base_dir=self.base_dir)), 3)


class TestDescargasYCLI(BaseWorkspaceTest):
    """Pruebas de escanear_descargas() y ejecución CLI de script_asistencia.py."""

    def test_escanear_descargas_simulada(self):
        # Simular un reporte ya procesado para 08-12-2026
        _escribir_csv(
            os.path.join(self.base_dir, "reportes", "08-12-2026.csv"),
            ["Apellido", "Nombre", "Correo", "Permanencia", "Asistencia", "Observaciones"],
            [["José", "Pérez", "jperez@ejemplo.test", "2 h 40 min", "A", ""]],
        )

        with tempfile.TemporaryDirectory() as dl_dir:
            f_procesado = os.path.join(dl_dir, "Informe de asistencia (2026-12-08 10:00).csv")
            f_pendiente = os.path.join(dl_dir, "12-12-2026.csv")
            f_sin_fecha = os.path.join(dl_dir, "meet_export.csv")
            f_invalido = os.path.join(dl_dir, "otro_sin_fecha.csv")
            f_oculto = os.path.join(dl_dir, ".oculto.csv")

            _escribir_csv(f_procesado, ["Correo electrónico", "Duración"], [["jperez@ejemplo.test", "2 h 40 min"]])
            _escribir_csv(f_pendiente, ["Email", "Duration"], [["lquispe@ejemplo.test", "2 h 40 min"]])
            _escribir_csv(f_sin_fecha, ["Correo", "Tiempo"], [["cramirez@ejemplo.test", "2 h 40 min"]])
            _escribir_csv(f_invalido, ["ColA", "ColB"], [["1", "2"]])
            _escribir_csv(f_oculto, ["Correo", "Duración"], [["a@ejemplo.test", "1 h"]])

            # Ajustar mtimes para orden determinista (pendiente más reciente)
            ahora = time.time()
            os.utime(f_sin_fecha, (ahora - 30, ahora - 30))
            os.utime(f_procesado, (ahora - 20, ahora - 20))
            os.utime(f_pendiente, (ahora - 10, ahora - 10))

            res = asistencia.escanear_descargas(base_dir=self.base_dir, downloads_dir=dl_dir)
            nombres = [a["nombre"] for a in res["archivos"]]
            self.assertEqual(
                nombres,
                ["12-12-2026.csv", "Informe de asistencia (2026-12-08 10:00).csv", "meet_export.csv"],
            )
            por_nombre = {a["nombre"]: a for a in res["archivos"]}
            self.assertFalse(por_nombre["12-12-2026.csv"]["ya_procesado"])
            self.assertEqual(por_nombre["12-12-2026.csv"]["fecha_detectada"], "12-12-2026")
            self.assertTrue(por_nombre["Informe de asistencia (2026-12-08 10:00).csv"]["ya_procesado"])
            self.assertIsNone(por_nombre["meet_export.csv"]["fecha_detectada"])

    def test_cli_script_asistencia_subprocess(self):
        raw_informe = os.path.join(self.base_dir, "raw", "14-12-2026.csv")
        _escribir_csv(
            raw_informe,
            ["Nombre", "Apellido", "Correo electrónico", "Duración"],
            [
                ["José", "Pérez", "jperez@ejemplo.test", "2 h 40 min"],
                ["Lucía", "Quispe", "lquispe@ejemplo.test", "2 h 10 min"],
            ],
        )

        proc = subprocess.run(
            [sys.executable, SCRIPT_PATH, "lista.csv", "14-12-2026.csv"],
            cwd=self.base_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertIn("4 participantes: 1 con A, 3 con F", proc.stdout)

        salida = os.path.join(self.base_dir, "reportes", "14-12-2026.csv")
        self.assertTrue(os.path.isfile(salida))
        filas = _leer_csv(salida)
        self.assertEqual(len(filas), 6)  # metadato tiempo mínimo + encabezado + 4 participantes
        self.assertEqual(filas[0], ["Tiempo mínimo considerado:", "2 h 35 min (155 min)"])
        estados = {f[2]: f[4] for f in filas[2:]}
        self.assertEqual(estados["jperez@ejemplo.test"], "A")
        self.assertEqual(estados["lquispe@ejemplo.test"], "F")

    def test_dias_semana_calendario_y_minimo_considerado_en_reportes(self):
        import datetime

        self.assertEqual(asistencia.nombre_dia_semana(datetime.date(2026, 12, 1)), "Martes")
        self.assertEqual(asistencia.nombre_dia_semana(datetime.date(2026, 12, 6)), "Domingo")
        self.assertEqual(asistencia.nombre_dia_semana(datetime.date(2026, 12, 7)), "Lunes")
        self.assertEqual(asistencia.nombre_dia_semana(datetime.date(2026, 12, 8)), "Martes")
        self.assertEqual(asistencia.nombre_dia_semana(datetime.date(2026, 12, 14)), "Lunes")

        # Reporte con mínimo personalizado = 120 min y verificación tras actualizar_registro()
        contenido = _bytes_csv(
            ["Nombre", "Apellido", "Correo electrónico", "Duración"],
            [["José", "Pérez", "jperez@ejemplo.test", "2 h 05 min"]],
        )
        asistencia.ingestar_informe(
            "meet_09-12-2026.csv",
            contenido,
            minimo=120,
            base_dir=self.base_dir,
        )
        rep = asistencia.obtener_reporte("09-12-2026", base_dir=self.base_dir)
        self.assertEqual(rep["dia_semana"], "Miércoles")
        self.assertEqual(rep["minimo_considerado"], 120)
        self.assertEqual(rep["minimo_considerado_fmt"], "2 h 00 min (120 min)")
        self.assertFalse(rep["minimo_estimado"])

        asistencia.actualizar_registro("09-12-2026", "lquispe@ejemplo.test", "J", "Justificado", base_dir=self.base_dir)
        rep_post = asistencia.obtener_reporte("09-12-2026", base_dir=self.base_dir)
        self.assertEqual(rep_post["minimo_considerado"], 120)
        self.assertFalse(rep_post["minimo_estimado"])

        # Reporte histórico sin fila de metadatos infiere mínimo desde Observaciones
        _escribir_csv(
            os.path.join(self.base_dir, "reportes", "02-12-2026.csv"),
            ["Apellido", "Nombre", "Correo", "Permanencia", "Asistencia", "Observaciones"],
            [["José", "Pérez", "jperez@ejemplo.test", "2 h 20 min", "F", "Estuvo 2 h 20 min, menos de 2 h 30 min"]],
        )
        rep_hist = asistencia.obtener_reporte("02-12-2026", base_dir=self.base_dir)
        self.assertEqual(rep_hist["dia_semana"], "Miércoles")
        self.assertEqual(rep_hist["minimo_considerado"], 150)
        self.assertTrue(rep_hist["minimo_estimado"])


class TestAuditoriaNucleo(BaseWorkspaceTest):
    """Pruebas de la auditoría del núcleo (PR 2). Solo datos ficticios."""

    ENC_MEET = ["Nombre", "Apellido", "Correo electrónico", "Duración"]

    def _meet(self, filas):
        return _bytes_csv(self.ENC_MEET, filas)

    def _ingestar(self, fecha, filas, **kw):
        return asistencia.ingestar_informe(
            fecha + ".csv", self._meet(filas), base_dir=self.base_dir, **kw
        )

    # 1
    def test_dialecto_fuerza_comillas_dobles(self):
        d = asistencia._detectar_dialecto("a;b'c;d\n1;2'x;3\n")
        self.assertEqual(d.quotechar, '"')
        self.assertEqual(d.delimiter, ";")

    # 2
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

    # 3
    def test_parse_duracion_extendido(self):
        casos = {
            "1.5 h": 90.0, "1,5 h": 90.0, "45,5 min": 45.5,
            "1 hour 5 minutes 30 seconds": 65.5, "2 hours": 120.0,
            "10 sec": 10 / 60, "3 secs": 3 / 60, "1h30m": 90.0,
            "2h5m30s": 125.5, "2 h 40 min": 160.0, "02:15:00": 135.0,
        }
        for texto, esperado in casos.items():
            self.assertAlmostEqual(asistencia.parse_duracion(texto), esperado, msg=texto)

    # 4
    def test_agregar_participante_crea_lista(self):
        with tempfile.TemporaryDirectory() as d:
            asistencia.agregar_participante("Soto Rey", "Ana", "ana@ejemplo.test", base_dir=d)
            filas = _leer_csv(os.path.join(d, "lista.csv"))
            self.assertEqual(filas[0], ["Nombre", "Apellido", "Correo"])
            self.assertEqual(filas[1], ["Soto Rey", "Ana", "ana@ejemplo.test"])
            self.assertEqual(len(asistencia.listar_participantes(base_dir=d)), 1)

    # 5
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

    # 6
    def test_escanear_descargas_ignora_csv_ajenos(self):
        with tempfile.TemporaryDirectory() as dl:
            _escribir_csv(os.path.join(dl, "ventas 2026-12-08.csv"), ["Producto", "Precio"], [["x", "1"]])
            _escribir_csv(os.path.join(dl, "meet 09-12-2026.csv"), self.ENC_MEET, [["a", "b", "c@ejemplo.test", "1 h"]])
            res = asistencia.escanear_descargas(base_dir=self.base_dir, downloads_dir=dl)
            self.assertEqual([a["nombre"] for a in res["archivos"]], ["meet 09-12-2026.csv"])

    def test_escanear_descargas_sin_limite_cp1252_y_titulo_previo(self):
        with tempfile.TemporaryDirectory() as dl:
            # 18 archivos compatibles para verificar que no se trunca en 15 por defecto
            for dia in range(1, 19):
                _escribir_csv(
                    os.path.join(dl, f"meet_{dia:02d}-12-2026.csv"),
                    self.ENC_MEET,
                    [["José", "Pérez", "jperez@ejemplo.test", "2 h 40 min"]],
                )
            # Archivo CSV en CP1252 (Latin-1) con tildes en encabezados
            ruta_cp = os.path.join(dl, "meet_cp1252_19-12-2026.csv")
            with open(ruta_cp, "wb") as f:
                f.write("Nombre;Apellido;Correo electrónico;Duración\nJosé;Pérez;jperez@ejemplo.test;2 h 45 min\n".encode("cp1252"))
            # Archivo CSV con fila de título previa sin delimitadores
            ruta_titulo = os.path.join(dl, "meet_titulo_20-12-2026.csv")
            with open(ruta_titulo, "w", encoding="utf-8-sig", newline="") as f:
                f.write("Informe exportado de Google Meet\n")
                f.write("Fecha: 20-12-2026\n")
                f.write("Nombre,Apellido,Correo electrónico,Duración\n")
                f.write("José,Pérez,jperez@ejemplo.test,2 h 50 min\n")

            res = asistencia.escanear_descargas(base_dir=self.base_dir, downloads_dir=dl)
            self.assertEqual(len(res["archivos"]), 20)
            nombres = {a["nombre"] for a in res["archivos"]}
            self.assertIn("meet_cp1252_19-12-2026.csv", nombres)
            self.assertIn("meet_titulo_20-12-2026.csv", nombres)

            # Límite explícito sigue funcionando
            res_lim = asistencia.escanear_descargas(base_dir=self.base_dir, downloads_dir=dl, limite=5)
            self.assertEqual(len(res_lim["archivos"]), 5)

            # Ingesta real de los CSV en CP1252 y con título previo
            with open(ruta_cp, "rb") as f:
                ing_cp = asistencia.ingestar_informe("meet_cp1252_19-12-2026.csv", f.read(), base_dir=self.base_dir)
            self.assertEqual(ing_cp["resumen"]["asistencias"], 1)
            with open(ruta_titulo, "rb") as f:
                ing_tit = asistencia.ingestar_informe("meet_titulo_20-12-2026.csv", f.read(), base_dir=self.base_dir)
            self.assertEqual(ing_tit["resumen"]["asistencias"], 1)

    # 7
    def test_cli_minimo_invalido_y_metadato(self):
        _escribir_csv(os.path.join(self.base_dir, "raw", "01-12-2026.csv"), self.ENC_MEET,
                      [["a", "b", "jperez@ejemplo.test", "3 h"]])
        malo = subprocess.run(
            [sys.executable, SCRIPT_PATH, "lista.csv", "01-12-2026", "--minimo", "0"],
            cwd=self.base_dir, capture_output=True, text=True,
            env=dict(os.environ, PYTHONPATH=REPO_ROOT),
        )
        self.assertNotEqual(malo.returncode, 0)
        self.assertIn("mayor que 0", malo.stderr)
        ok = subprocess.run(
            [sys.executable, SCRIPT_PATH, "lista.csv", "01-12-2026", "--minimo", "150"],
            cwd=self.base_dir, capture_output=True, text=True,
            env=dict(os.environ, PYTHONPATH=REPO_ROOT),
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)
        filas = _leer_csv(os.path.join(self.base_dir, "reportes", "01-12-2026.csv"))
        self.assertEqual(filas[0][0], asistencia.ETIQUETA_TIEMPO_MINIMO)
        self.assertIn("150 min", filas[0][1])

    def test_cli_lista_en_raw(self):
        os.makedirs(os.path.join(self.base_dir, "raw"))
        os.replace(os.path.join(self.base_dir, "lista.csv"), os.path.join(self.base_dir, "raw", "lista.csv"))
        _escribir_csv(os.path.join(self.base_dir, "raw", "01-12-2026.csv"), self.ENC_MEET,
                      [["a", "b", "jperez@ejemplo.test", "3 h"]])
        r = subprocess.run(
            [sys.executable, SCRIPT_PATH, "lista.csv", "01-12-2026"],
            cwd=self.base_dir, capture_output=True, text=True,
            env=dict(os.environ, PYTHONPATH=REPO_ROOT),
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    # 8
    def test_busqueda_por_nombre_completo(self):
        self._ingestar("01-12-2026", [["a", "b", "jperez@ejemplo.test", "3 h"]])
        for q in ("Pérez Gómez José", "jose luis perez", "perez jose"):
            self.assertEqual(len(asistencia.listar_participantes(q=q, base_dir=self.base_dir)), 1, q)
            self.assertEqual(len(asistencia.consultar_estudiantes(q=q, base_dir=self.base_dir)["estudiantes"]), 1, q)
            self.assertEqual(len(asistencia.obtener_matriz(q=q, base_dir=self.base_dir)["filas"]), 1, q)
            self.assertEqual(len(asistencia.obtener_reporte("01-12-2026", q=q, base_dir=self.base_dir)["registros"]), 1, q)
        self.assertEqual(len(asistencia.listar_participantes(q="perez quispe", base_dir=self.base_dir)), 0)

    # 9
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
        original = asistencia._escribir_bytes_atomico

        def falla(ruta, data):
            raise OSError("disco lleno")

        asistencia._escribir_bytes_atomico = falla
        try:
            with self.assertRaises(OSError):
                self._ingestar("01-12-2026", [["a", "b", "jperez@ejemplo.test", "3 h"]])
        finally:
            asistencia._escribir_bytes_atomico = original
        self.assertFalse(os.path.exists(os.path.join(self.base_dir, "reportes", "01-12-2026.csv")))
        self.assertFalse(os.path.exists(os.path.join(self.base_dir, "raw", "01-12-2026.csv")))

    # 11
    def test_importar_combinar_preserva_columnas_extra_y_cuenta_sin_correo(self):
        enc = ["Apellido", "Nombre", "Correo", "Grupo"]
        _escribir_csv(os.path.join(self.base_dir, "lista.csv"), enc, [["Ana", "Soto", "ana@ejemplo.test", "G1"]])
        entrada = _bytes_csv(enc, [
            ["  Luis ", " Vega ", " luis@ejemplo.test ", " G2 "],
            ["Sin", "Correo", "  ", "G3"],
        ])
        res = asistencia.importar_lista_csv(entrada, modo="combinar", base_dir=self.base_dir)
        self.assertEqual(res["agregados"], 1)
        self.assertEqual(res["desactivados"], 1)
        self.assertEqual(res["omitidos_sin_correo"], 1)
        filas = _leer_csv(os.path.join(self.base_dir, "lista.csv"))
        self.assertEqual(filas[0], enc + ["Estado"])
        ana = [f for f in filas[1:] if f[2] == "ana@ejemplo.test"][0]
        luis = [f for f in filas[1:] if f[2] == "luis@ejemplo.test"][0]
        self.assertEqual(ana, ["Ana", "Soto", "ana@ejemplo.test", "G1", "Inactivo"])
        self.assertEqual(luis, ["Luis", "Vega", "luis@ejemplo.test", "G2", "Activo"])

    # 12
    def test_consultar_estudiantes_deduplica_correo_en_reporte(self):
        rep = os.path.join(self.base_dir, "reportes")
        enc = ["Nombre", "Apellido", "Correo", "Permanencia", "Asistencia", "Observaciones"]
        _escribir_csv(os.path.join(rep, "01-12-2026.csv"), enc, [
            ["Uno", "X", "u@ejemplo.test", "0 h 00 min", "F", ""],
            ["Uno", "X", "U@ejemplo.test", "3 h 00 min", "A", ""],
        ])
        est = asistencia.consultar_estudiantes(base_dir=self.base_dir)["estudiantes"]
        u = [e for e in est if norm_c(e["correo"]) == "u@ejemplo.test"][0]
        self.assertEqual(u["dias_totales"], 1)
        mat = asistencia.obtener_matriz(base_dir=self.base_dir)["filas"]
        m = [f for f in mat if norm_c(f["correo"]) == "u@ejemplo.test"][0]
        self.assertEqual(u["asistencias"], m["asistencias"])

    def test_rango_invertido_y_fechas_datetime(self):
        with self.assertRaises(ValueError) as cm:
            asistencia.consultar_estudiantes(desde="10-12-2026", hasta="01-12-2026", base_dir=self.base_dir)
        self.assertIn("posterior", str(cm.exception))
        self.assertEqual(asistencia.parse_fecha_str(datetime.datetime(2026, 12, 8, 15, 39)), datetime.date(2026, 12, 8))
        self.assertEqual(asistencia.parse_fecha_str(datetime.date(2026, 12, 8)), datetime.date(2026, 12, 8))


def norm_c(s):
    return asistencia.norm(s)


def _col_letra(idx):
    s = ""
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        s = chr(ord("A") + rem) + s
    return s


def _crear_xlsx_bytes(filas, time_cells=None):
    """Construye un .xlsx mínimo válido en memoria con sharedStrings y styles opcionales."""
    import io
    import zipfile
    from xml.sax.saxutils import escape

    time_cells = time_cells or set()
    strings = []
    str_idx = {}

    def _get_si(texto):
        if texto not in str_idx:
            str_idx[texto] = len(strings)
            strings.append(texto)
        return str_idx[texto]

    rows_xml = []
    for r_i, fila in enumerate(filas, start=1):
        cells_xml = []
        for c_i, val in enumerate(fila):
            ref = f"{_col_letra(c_i)}{r_i}"
            if (r_i - 1, c_i) in time_cells:
                cells_xml.append(f'<c r="{ref}" s="1"><v>{val}</v></c>')
            else:
                si = _get_si(str(val))
                cells_xml.append(f'<c r="{ref}" t="s"><v>{si}</v></c>')
        rows_xml.append(f'<row r="{r_i}">{"".join(cells_xml)}</row>')

    si_xml = "".join(f"<si><t>{escape(s)}</t></si>" for s in strings)
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Asistencia" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>'
    )
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<numFmts count="1"><numFmt numFmtId="164" formatCode="[h]:mm:ss"/></numFmts>'
        '<cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="164"/></cellXfs></styleSheet>'
    )
    ss_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(strings)}" uniqueCount="{len(strings)}">'
        f"{si_xml}</sst>"
    )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(rows_xml)}</sheetData></worksheet>'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/sharedStrings.xml", ss_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def _crear_ods_bytes(filas, time_cells=None):
    """Construye un .ods mínimo válido en memoria."""
    import io
    import zipfile
    from xml.sax.saxutils import escape

    time_cells = time_cells or set()
    rows_xml = []
    for r_i, fila in enumerate(filas):
        cells_xml = []
        for c_i, val in enumerate(fila):
            if (r_i, c_i) in time_cells:
                cells_xml.append(
                    f'<table:table-cell office:value-type="time" office:time-value="{escape(str(val))}"/>'
                )
            else:
                cells_xml.append(
                    f'<table:table-cell office:value-type="string"><text:p>{escape(str(val))}</text:p></table:table-cell>'
                )
        cells_xml.append('<table:table-cell table:number-columns-repeated="500"/>')
        rows_xml.append(f'<table:table-row>{"".join(cells_xml)}</table:table-row>')

    content_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<office:document-content '
        'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
        '<office:body><office:spreadsheet>'
        f'<table:table table:name="Meet">{"".join(rows_xml)}</table:table>'
        '</office:spreadsheet></office:body></office:document-content>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("content.xml", content_xml)
    return buf.getvalue()


class TestFormatosExcelYOds(unittest.TestCase):
    ENC_MEET = ["Nombre", "Apellido", "Correo electrónico", "Duración"]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base_dir = self.tmp.name
        os.makedirs(os.path.join(self.base_dir, "raw"), exist_ok=True)
        _escribir_csv(
            os.path.join(self.base_dir, "lista.csv"),
            ["Nombre", "Apellido", "Dirección de correo electrónico"],
            [
                ["Pérez Gómez", "José Luis", "jperez@ejemplo.test"],
                ["Quispe Mamani", "Lucía Sofía", "lquispe@ejemplo.test"],
            ],
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_ingestar_xlsx_con_serial_tiempo_y_reprocesar(self):
        # 2 h 40 min = 9600 s / 86400 s = 0.111111111111
        xlsx_bytes = _crear_xlsx_bytes(
            [
                self.ENC_MEET,
                ["José Luis", "Pérez Gómez", "jperez@ejemplo.test", 9600 / 86400.0],
                ["Lucía Sofía", "Quispe Mamani", "lquispe@ejemplo.test", "1 h 10 min"],
            ],
            time_cells={(1, 3)},
        )
        res = asistencia.ingestar_informe("Informe (2026-12-08).xlsx", xlsx_bytes, base_dir=self.base_dir)
        self.assertFalse(res["conflicto"])
        self.assertEqual(res["fecha"], "08-12-2026")
        self.assertEqual(res["resumen"]["asistencias"], 1)
        self.assertEqual(res["resumen"]["faltas"], 1)
        self.assertTrue(os.path.isfile(os.path.join(self.base_dir, "raw", "08-12-2026.csv")))
        reproc = asistencia.reprocesar_dia("08-12-2026", minimo=60, base_dir=self.base_dir)
        self.assertEqual(reproc["resumen"]["asistencias"], 2)

    def test_ingestar_ods_y_escanear_descargas_multiformato(self):
        ods_bytes = _crear_ods_bytes(
            [
                self.ENC_MEET,
                ["José Luis", "Pérez Gómez", "jperez@ejemplo.test", "PT02H40M00S"],
            ],
            time_cells={(1, 3)},
        )
        xlsx_bytes = _crear_xlsx_bytes([
            self.ENC_MEET,
            ["Lucía Sofía", "Quispe Mamani", "lquispe@ejemplo.test", "3 h"],
        ])
        xlsx_ajeno = _crear_xlsx_bytes([["Producto", "Precio"], ["Cuaderno", "10"]])

        with tempfile.TemporaryDirectory() as dl:
            with open(os.path.join(dl, "meet 09-12-2026.ods"), "wb") as f:
                f.write(ods_bytes)
            with open(os.path.join(dl, "meet 10-12-2026.xlsx"), "wb") as f:
                f.write(xlsx_bytes)
            with open(os.path.join(dl, "~$meet 10-12-2026.xlsx"), "wb") as f:
                f.write(xlsx_bytes)
            with open(os.path.join(dl, "ventas 10-12-2026.xlsx"), "wb") as f:
                f.write(xlsx_ajeno)

            desc = asistencia.escanear_descargas(base_dir=self.base_dir, downloads_dir=dl)
            nombres = sorted(a["nombre"] for a in desc["archivos"])
            self.assertEqual(nombres, ["meet 09-12-2026.ods", "meet 10-12-2026.xlsx"])

        res_ods = asistencia.ingestar_informe("meet 09-12-2026.ods", ods_bytes, base_dir=self.base_dir)
        self.assertEqual(res_ods["resumen"]["asistencias"], 1)

    def test_xlsx_con_fila_titulo_previa_detectado_y_procesado(self):
        xlsx_con_titulo = _crear_xlsx_bytes([
            ["Informe de reunión - CEPRE"],
            ["Fecha: 16-12-2026"],
            self.ENC_MEET,
            ["José Luis", "Pérez Gómez", "jperez@ejemplo.test", "2 h 40 min"],
        ])
        with tempfile.TemporaryDirectory() as dl:
            ruta = os.path.join(dl, "clase_16-12-2026.xlsx")
            with open(ruta, "wb") as f:
                f.write(xlsx_con_titulo)
            desc = asistencia.escanear_descargas(base_dir=self.base_dir, downloads_dir=dl)
            self.assertEqual([a["nombre"] for a in desc["archivos"]], ["clase_16-12-2026.xlsx"])
        res = asistencia.ingestar_informe("clase_16-12-2026.xlsx", xlsx_con_titulo, base_dir=self.base_dir)
        self.assertEqual(res["resumen"]["asistencias"], 1)

    def test_rechaza_xls_legado_con_mensaje_claro(self):
        with self.assertRaises(ValueError) as cm:
            asistencia.ingestar_informe("08-12-2026.xls", b"dummy", base_dir=self.base_dir)
        self.assertIn(".xls", str(cm.exception))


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


if __name__ == "__main__":
    unittest.main()
