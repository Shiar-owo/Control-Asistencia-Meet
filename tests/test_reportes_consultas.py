"""Pruebas de consultas históricas, reportes diarios, matriz y consolidado."""

import datetime
import os

import asistencia
from tests.helpers import BaseWorkspaceTest, _bytes_csv, _escribir_csv, _leer_csv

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




class TestAuditoriaConsultas(BaseWorkspaceTest):
    """Pruebas de auditoría para búsqueda, deduplicación y rangos de fechas."""


    ENC_MEET = ["Nombre", "Apellido", "Correo electrónico", "Duración"]

    def _meet(self, filas):
        return _bytes_csv(self.ENC_MEET, filas)

    def _ingestar(self, fecha, filas, **kw):
        return asistencia.ingestar_informe(
            fecha + ".csv", self._meet(filas), base_dir=self.base_dir, **kw
        )

    def test_busqueda_por_nombre_completo(self):
        self._ingestar("01-12-2026", [["a", "b", "jperez@ejemplo.test", "3 h"]])
        for q in ("Pérez Gómez José", "jose luis perez", "perez jose"):
            self.assertEqual(len(asistencia.listar_participantes(q=q, base_dir=self.base_dir)), 1, q)
            self.assertEqual(len(asistencia.consultar_estudiantes(q=q, base_dir=self.base_dir)["estudiantes"]), 1, q)
            self.assertEqual(len(asistencia.obtener_matriz(q=q, base_dir=self.base_dir)["filas"]), 1, q)
            self.assertEqual(len(asistencia.obtener_reporte("01-12-2026", q=q, base_dir=self.base_dir)["registros"]), 1, q)
        self.assertEqual(len(asistencia.listar_participantes(q="perez quispe", base_dir=self.base_dir)), 0)

    def test_consultar_estudiantes_deduplica_correo_en_reporte(self):
        rep = os.path.join(self.base_dir, "reportes")
        enc = ["Nombre", "Apellido", "Correo", "Permanencia", "Asistencia", "Observaciones"]
        _escribir_csv(os.path.join(rep, "01-12-2026.csv"), enc, [
            ["Uno", "X", "u@ejemplo.test", "0 h 00 min", "F", ""],
            ["Uno", "X", "U@ejemplo.test", "3 h 00 min", "A", ""],
        ])
        est = asistencia.consultar_estudiantes(base_dir=self.base_dir)["estudiantes"]
        u = [e for e in est if asistencia.norm(e["correo"]) == "u@ejemplo.test"][0]
        self.assertEqual(u["dias_totales"], 1)
        mat = asistencia.obtener_matriz(base_dir=self.base_dir)["filas"]
        m = [f for f in mat if asistencia.norm(f["correo"]) == "u@ejemplo.test"][0]
        self.assertEqual(u["asistencias"], m["asistencias"])

    def test_rango_invertido_y_fechas_datetime(self):
        with self.assertRaises(ValueError) as cm:
            asistencia.consultar_estudiantes(desde="10-12-2026", hasta="01-12-2026", base_dir=self.base_dir)
        self.assertIn("posterior", str(cm.exception))
        self.assertEqual(asistencia.parse_fecha_str(datetime.datetime(2026, 12, 8, 15, 39)), datetime.date(2026, 12, 8))
        self.assertEqual(asistencia.parse_fecha_str(datetime.date(2026, 12, 8)), datetime.date(2026, 12, 8))

    def test_historial_estudiante_resumen_y_cache_reportes(self):
        asistencia.limpiar_cache_reportes()
        self._ingestar("01-12-2026", [["José", "Pérez", "jperez@ejemplo.test", "2 h 40 min"]])
        self._ingestar("02-12-2026", [])  # Carlos falta
        self._ingestar("03-12-2026", [])  # Carlos falta

        hist_carlos = asistencia.historial_estudiante("cramirez@ejemplo.test", base_dir=self.base_dir)
        res_c = hist_carlos["resumen"]
        self.assertEqual(res_c["dias_totales"], 3)
        self.assertEqual(res_c["asistencias"], 0)
        self.assertEqual(res_c["faltas"], 3)
        self.assertEqual(res_c["racha_faltas_actual"], 3)
        self.assertEqual(res_c["racha_faltas_max"], 3)
        self.assertTrue(res_c["alerta_faltas"])

        # Caché por mtime: mutar copia devuelta no corrompe lecturas posteriores
        ruta_rep = asistencia.buscar_reporte_por_fecha("02-12-2026", base_dir=self.base_dir)
        enc1, datos1, _, _ = asistencia._leer_reporte_con_meta(ruta_rep)
        enc1.append("Mutada")
        datos1[0][0] = "MUTADO"
        enc2, datos2, _, _ = asistencia._leer_reporte_con_meta(ruta_rep)
        self.assertNotIn("Mutada", enc2)
        self.assertNotEqual(datos2[0][0], "MUTADO")

        # Al actualizar el reporte, el cambio de mtime/tamaño invalida la caché automáticamente
        asistencia.actualizar_registro("02-12-2026", "cramirez@ejemplo.test", "J", "Permiso", base_dir=self.base_dir)
        hist_carlos_post = asistencia.historial_estudiante("cramirez@ejemplo.test", base_dir=self.base_dir)
        self.assertEqual(hist_carlos_post["resumen"]["justificados"], 1)
        self.assertEqual(hist_carlos_post["resumen"]["racha_faltas_actual"], 1)

    def test_consolidado_columnas_completas_y_sanitizacion_formulas(self):
        asistencia.agregar_participante("=CMD()", "Malicioso", "evil@ejemplo.test", base_dir=self.base_dir)
        self._ingestar("01-12-2026", [["Malicioso", "=CMD()", "evil@ejemplo.test", "3 h"]])
        ruta_cons = asistencia.exportar_consolidado(base_dir=self.base_dir)
        filas = _leer_csv(ruta_cons)
        enc = filas[0]
        self.assertIn("Estado", enc)
        self.assertIn("% c/ Justificados", enc)
        self.assertIn("Permanencia promedio", enc)
        idx_ape = enc.index("Apellidos")
        idx_est = enc.index("Estado")
        fila_evil = next(f for f in filas[1:] if "evil@ejemplo.test" in f[enc.index("Correo")])
        self.assertEqual(fila_evil[idx_ape], "'=CMD()")
        self.assertEqual(fila_evil[idx_est], "Activo")

    def test_duplicados_en_reporte_toman_primera_ocurrencia_consistentemente(self):
        rep = os.path.join(self.base_dir, "reportes")
        enc = ["Nombre", "Apellido", "Correo", "Permanencia", "Asistencia", "Observaciones"]
        _escribir_csv(os.path.join(rep, "01-12-2026.csv"), enc, [
            ["Uno", "X", "u@ejemplo.test", "0 h 00 min", "F", "primera"],
            ["Uno", "X", "U@ejemplo.test", "3 h 00 min", "A", "segunda"],
        ])
        est = [e for e in asistencia.consultar_estudiantes(base_dir=self.base_dir)["estudiantes"]
               if asistencia.norm(e["correo"]) == "u@ejemplo.test"][0]
        mat = [f for f in asistencia.obtener_matriz(base_dir=self.base_dir)["filas"]
               if asistencia.norm(f["correo"]) == "u@ejemplo.test"][0]
        hist = asistencia.historial_estudiante("u@ejemplo.test", base_dir=self.base_dir)["historial"][0]
        self.assertEqual(est["faltas"], 1)
        self.assertEqual(mat["faltas"], 1)
        self.assertEqual(hist["asistencia"], "F")
        self.assertEqual(hist["observaciones"], "primera")
