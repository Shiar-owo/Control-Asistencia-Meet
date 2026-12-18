"""Pruebas de integración HTTP para /api/dias, /api/reporte, estudiantes, matriz y apertura."""

import os
import urllib.parse
from unittest.mock import patch

from tests.helpers import _leer_csv
from tests.helpers_api import BaseApiTest


class TestApiReportes(BaseApiTest):
    """Pruebas de consultas por día, estudiante, matriz, edición y consolidado."""

    def test_dias_reporte_filtros_y_justificar_registro(self):
        self._ingestar_dia_via_api(
            "meet_08-12-2026.csv",
            [
                ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 45 min"],  # A (165)
                ["Mateo", "Benítez Rojas", "mbenitez@ejemplo.test", "2 h 30 min"],   # F casi_llego (150)
                ["Camila", "Castillo Paredes", "ccastillo@ejemplo.test", "0 h 40 min"],  # F (40)
                # Diego no aparece -> F
            ],
        )
        self._ingestar_dia_via_api(
            "meet_09-12-2026.csv",
            [
                ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 45 min"],
            ],
        )

        # GET /api/dias
        status, _, dias_res = self._request_json("GET", "/api/dias")
        self.assertEqual(status, 200)
        self.assertEqual([d["fecha"] for d in dias_res["dias"]], ["08-12-2026", "09-12-2026"])
        self.assertEqual([d["dia_semana"] for d in dias_res["dias"]], ["Martes", "Miércoles"])
        self.assertEqual([d["mes_clave"] for d in dias_res["dias"]], ["2026-12", "2026-12"])
        self.assertTrue(all(d["tiene_raw"] for d in dias_res["dias"]))

        # GET /api/reporte filtro estado=CASI y metadatos
        status, _, rep_casi = self._request_json("GET", "/api/reporte?fecha=08-12-2026&estado=CASI")
        self.assertEqual(status, 200)
        self.assertEqual(rep_casi["dia_semana"], "Martes")
        self.assertEqual(rep_casi["minimo_considerado"], 155)
        self.assertEqual(rep_casi["minimo_considerado_fmt"], "2 h 35 min (155 min)")
        self.assertFalse(rep_casi["minimo_estimado"])
        self.assertEqual(len(rep_casi["registros"]), 1)
        self.assertEqual(rep_casi["registros"][0]["correo"], "mbenitez@ejemplo.test")

        # GET /api/reporte filtro estado=F y q=castillo
        status, _, rep_q = self._request_json("GET", "/api/reporte?fecha=08-12-2026&estado=F&q=castillo")
        self.assertEqual(status, 200)
        self.assertEqual(len(rep_q["registros"]), 1)
        self.assertEqual(rep_q["registros"][0]["correo"], "ccastillo@ejemplo.test")

        # PATCH /api/reporte/registro -> justificar J
        status, _, patch_res = self._request_json(
            "PATCH",
            "/api/reporte/registro",
            {
                "fecha": "08-12-2026",
                "correo": "ccastillo@ejemplo.test",
                "estado": "J",
                "observacion": "Permiso médico presentado",
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(patch_res["ok"])
        self.assertEqual(patch_res["registro"]["asistencia"], "J")
        self.assertEqual(patch_res["registro"]["observaciones"], "Permiso médico presentado")

        # Verificar filtro estado=J en /api/reporte y conteo en /api/dias
        status, _, rep_j = self._request_json("GET", "/api/reporte?fecha=08-12-2026&estado=J")
        self.assertEqual(status, 200)
        self.assertEqual(rep_j["resumen"]["justificados"], 1)
        self.assertEqual(len(rep_j["registros"]), 1)
        self.assertEqual(rep_j["registros"][0]["correo"], "ccastillo@ejemplo.test")

        status, _, dias_post = self._request_json("GET", "/api/dias")
        self.assertEqual(status, 200)
        self.assertEqual(dias_post["dias"][0]["justificados"], 1)

    # 6. /api/estudiantes, /api/estudiante y /api/matriz
    def test_estudiantes_estudiante_y_matriz(self):
        # Día 1: Lucía A, Mateo F, Camila F, Diego F
        self._ingestar_dia_via_api(
            "meet_08-12-2026.csv",
            [["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 40 min"]],
        )
        # Día 2: Lucía A, Mateo A, Camila F, Diego F
        self._ingestar_dia_via_api(
            "meet_09-12-2026.csv",
            [
                ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 40 min"],
                ["Mateo", "Benítez Rojas", "mbenitez@ejemplo.test", "2 h 45 min"],
            ],
        )
        # Justificar a Camila en Día 2
        status, _, _ = self._request_json(
            "PATCH",
            "/api/reporte/registro",
            {
                "fecha": "09-12-2026",
                "correo": "ccastillo@ejemplo.test",
                "estado": "J",
                "observacion": "Justificado",
            },
        )
        self.assertEqual(status, 200)

        # GET /api/estudiantes general y con filtros
        status, _, est_all = self._request_json("GET", "/api/estudiantes")
        self.assertEqual(status, 200)
        self.assertEqual(est_all["dias_analizados"], 2)
        self.assertEqual(len(est_all["estudiantes"]), 4)
        por_correo = {e["correo"]: e for e in est_all["estudiantes"]}
        self.assertEqual(por_correo["ddominguez@ejemplo.test"]["racha_faltas_actual"], 2)
        self.assertTrue(por_correo["ddominguez@ejemplo.test"]["alerta_faltas"])
        self.assertEqual(por_correo["ccastillo@ejemplo.test"]["justificados"], 1)

        status, _, est_filt = self._request_json("GET", "/api/estudiantes?min_consecutivas=2&q=dominguez")
        self.assertEqual(status, 200)
        self.assertEqual(len(est_filt["estudiantes"]), 1)
        self.assertEqual(est_filt["estudiantes"][0]["correo"], "ddominguez@ejemplo.test")

        # GET /api/estudiante (ordenado de más reciente a más antigua + resumen)
        correo_q = urllib.parse.quote("mbenitez@ejemplo.test")
        status, _, hist = self._request_json("GET", f"/api/estudiante?correo={correo_q}")
        self.assertEqual(status, 200)
        self.assertEqual(hist["estudiante"]["correo"], "mbenitez@ejemplo.test")
        self.assertEqual([h["fecha"] for h in hist["historial"]], ["09-12-2026", "08-12-2026"])
        self.assertEqual([h["asistencia"] for h in hist["historial"]], ["A", "F"])
        self.assertEqual(hist["resumen"]["dias_totales"], 2)
        self.assertEqual(hist["resumen"]["asistencias"], 1)
        self.assertEqual(hist["resumen"]["faltas"], 1)
        self.assertFalse(hist["resumen"]["alerta_faltas"])

        # Estudiante inexistente -> 404
        status, _, _ = self._request_json("GET", "/api/estudiante?correo=noexiste@ejemplo.test")
        self.assertEqual(status, 404)

        # GET /api/matriz
        status, _, matriz = self._request_json("GET", "/api/matriz")
        self.assertEqual(status, 200)
        self.assertEqual(matriz["fechas"], ["08-12-2026", "09-12-2026"])
        self.assertEqual(len(matriz["tendencia"]), 2)
        self.assertEqual(len(matriz["filas"]), 4)
        fila_camila = next(f for f in matriz["filas"] if f["correo"] == "ccastillo@ejemplo.test")
        self.assertEqual(fila_camila["celdas"]["08-12-2026"]["asistencia"], "F")
        self.assertEqual(fila_camila["celdas"]["09-12-2026"]["asistencia"], "J")

    # 7. CRUD /api/lista y creación de respaldos

    def test_abrir_y_consolidado_mockeando_sistema(self):
        self._ingestar_dia_via_api(
            "meet_08-12-2026.csv",
            [["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 40 min"]],
        )

        with patch("servidor.sistema.abrir_en_sistema") as mock_abrir:
            # Abrir reporte del día
            status, _, res_rep = self._request_json(
                "POST",
                "/api/abrir",
                {"tipo": "reporte", "fecha": "08-12-2026"},
            )
            self.assertEqual(status, 200)
            esperado_rep = os.path.realpath(os.path.join(self.base_dir, "reportes", "08-12-2026.csv"))
            self.assertEqual(res_rep["ruta"], esperado_rep)
            mock_abrir.assert_called_with(esperado_rep)

            # Abrir raw del día
            status, _, res_raw = self._request_json(
                "POST",
                "/api/abrir",
                {"tipo": "raw", "fecha": "08-12-2026"},
            )
            self.assertEqual(status, 200)
            esperado_raw = os.path.realpath(os.path.join(self.base_dir, "raw", "08-12-2026.csv"))
            self.assertEqual(res_raw["ruta"], esperado_raw)
            mock_abrir.assert_called_with(esperado_raw)

            # Abrir carpeta de reportes
            status, _, res_carp = self._request_json(
                "POST",
                "/api/abrir",
                {"tipo": "carpeta_reportes"},
            )
            self.assertEqual(status, 200)
            esperado_carp = os.path.realpath(os.path.join(self.base_dir, "reportes"))
            self.assertEqual(res_carp["ruta"], esperado_carp)
            mock_abrir.assert_called_with(esperado_carp)

            # Consolidado + abrir
            status, _, res_cons = self._request_json("POST", "/api/consolidado/abrir", {})
            self.assertEqual(status, 200)
            self.assertTrue(res_cons["ok"])
            self.assertEqual(res_cons["archivo"], "consolidado_08-12-2026_a_08-12-2026.csv")
            self.assertTrue(os.path.isfile(res_cons["ruta"]))
            mock_abrir.assert_called_with(res_cons["ruta"])
            self.assertEqual(mock_abrir.call_count, 4)

            filas_cons = _leer_csv(res_cons["ruta"])
            self.assertIn("08-12-2026", filas_cons[0])

    # 9. Seguridad: path traversal y tipos inválidos
