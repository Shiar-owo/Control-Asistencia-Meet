"""Pruebas de integración HTTP para /api/config, /api/descargas, /api/procesar y /api/reprocesar."""

import base64
import os

import asistencia
from tests.helpers import _crear_ods_bytes, _crear_xlsx_bytes
from tests.helpers_api import BaseApiTest, _b64_csv, _escribir_csv


class TestApiIngesta(BaseApiTest):
    """Pruebas de configuración, Descargas, ingesta multi-formato y reprocesamiento."""

    def test_config_y_descargas(self):
        status, _, cfg = self._request_json("GET", "/api/config")
        self.assertEqual(status, 200)
        self.assertEqual(cfg["minimo_defecto"], 155)
        self.assertEqual(cfg["margen_casi_defecto"], asistencia.MARGEN_CASI_MINUTOS)
        self.assertEqual(os.path.realpath(cfg["carpeta_descargas"]), os.path.realpath(self.downloads_dir))
        self.assertTrue(cfg["lista_existe"])

        # Colocar archivos en la carpeta de descargas aislada
        nombre_meet = "Informe de asistencia a ano-bzrt-fpf (2026-12-08 15:39).csv"
        _escribir_csv(
            os.path.join(self.downloads_dir, nombre_meet),
            self._enc_meet(),
            [["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 40 min"]],
        )
        _escribir_csv(
            os.path.join(self.downloads_dir, "reporte_sin_fecha.csv"),
            self._enc_meet(),
            [["Mateo", "Benítez Rojas", "mbenitez@ejemplo.test", "1 h 00 min"]],
        )
        # CSV no compatible y sin fecha debe ignorarse
        _escribir_csv(
            os.path.join(self.downloads_dir, "notas_varias.csv"),
            ["ColA", "ColB"],
            [["1", "2"]],
        )

        status, _, desc = self._request_json("GET", "/api/descargas")
        self.assertEqual(status, 200)
        self.assertEqual(os.path.realpath(desc["carpeta"]), os.path.realpath(self.downloads_dir))
        nombres = {a["nombre"]: a for a in desc["archivos"]}
        self.assertIn(nombre_meet, nombres)
        self.assertIn("reporte_sin_fecha.csv", nombres)
        self.assertNotIn("notas_varias.csv", nombres)
        self.assertEqual(nombres[nombre_meet]["fecha_detectada"], "08-12-2026")
        self.assertFalse(nombres[nombre_meet]["ya_procesado"])
        self.assertIsNone(nombres["reporte_sin_fecha.csv"]["fecha_detectada"])

        # Verificar que /api/descargas no trunca en 15 cuando hay >15 informes compatibles
        for dia in range(1, 19):
            _escribir_csv(
                os.path.join(self.downloads_dir, f"lote_{dia:02d}-11-2026.csv"),
                self._enc_meet(),
                [["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 40 min"]],
            )
        status, _, desc_mas = self._request_json("GET", "/api/descargas")
        self.assertEqual(status, 200)
        self.assertEqual(len(desc_mas["archivos"]), 20)

    # 3. /api/procesar: base64, lote múltiple, NO_DATE + manual, conflicto/sobrescribir y desde_descargas
    def test_procesar_b64_lote_conflictos_y_descargas(self):
        nombre_meet = "Informe de asistencia a ano-bzrt-fpf (2026-12-08 15:39).csv"
        filas_dia1 = [
            ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 40 min"],
            ["Mateo", "Benítez Rojas", "mbenitez@ejemplo.test", "2 h 30 min"],  # 150 min -> casi_llego (F)
            ["Monitor", "Sala 01", "monitor01@ejemplo.test", "3 h 00 min"],  # fuera de lista
        ]

        # 3a. Ingesta por contenido_b64 (incluyendo prefijo data URL)
        status, _, res1 = self._request_json(
            "POST",
            "/api/procesar",
            {
                "archivos": [
                    {
                        "nombre": nombre_meet,
                        "contenido_b64": _b64_csv(self._enc_meet(), filas_dia1, con_data_url=True),
                    }
                ]
            },
        )
        self.assertEqual(status, 200)
        r0 = res1["resultados"][0]
        self.assertTrue(r0["ok"])
        self.assertFalse(r0["conflicto"])
        self.assertEqual(r0["fecha"], "08-12-2026")
        self.assertEqual(r0["archivo"], "08-12-2026.csv")
        self.assertEqual(r0["resumen"]["asistencias"], 1)
        self.assertEqual(r0["resumen"]["faltas"], 3)
        self.assertEqual(r0["resumen"]["casi_llego"], 1)
        self.assertEqual(len(r0["fuera_de_lista"]), 1)
        self.assertTrue(os.path.isfile(os.path.join(self.base_dir, "raw", "08-12-2026.csv")))
        self.assertTrue(os.path.isfile(os.path.join(self.base_dir, "reportes", "08-12-2026.csv")))

        # 3b. Conflicto sin sobrescribir
        status, _, res_conf = self._request_json(
            "POST",
            "/api/procesar",
            {
                "archivos": [{"nombre": nombre_meet, "contenido_b64": _b64_csv(self._enc_meet(), filas_dia1)}],
                "sobrescribir": False,
            },
        )
        self.assertEqual(status, 200)
        rc = res_conf["resultados"][0]
        self.assertFalse(rc["ok"])
        self.assertTrue(rc["conflicto"])
        self.assertEqual(rc["fecha"], "08-12-2026")
        self.assertTrue(rc["raw_existe"])
        self.assertTrue(rc["reporte_existe"])

        # 3c. Conflicto con sobrescribir=True (con nuevo mínimo)
        filas_dia1_act = [
            ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 40 min"],
            ["Mateo", "Benítez Rojas", "mbenitez@ejemplo.test", "2 h 30 min"],
            ["Camila", "Castillo Paredes", "ccastillo@ejemplo.test", "2 h 45 min"],
        ]
        status, _, res_sob = self._request_json(
            "POST",
            "/api/procesar",
            {
                "archivos": [{"nombre": nombre_meet, "contenido_b64": _b64_csv(self._enc_meet(), filas_dia1_act)}],
                "minimo": 150,
                "sobrescribir": True,
            },
        )
        self.assertEqual(status, 200)
        rs = res_sob["resultados"][0]
        self.assertTrue(rs["ok"])
        self.assertFalse(rs["conflicto"])
        self.assertEqual(rs["resumen"]["asistencias"], 3)

        # 3d. Lote múltiple: un archivo válido (09-12-2026) + un archivo sin fecha (NO_DATE)
        filas_dia2 = [
            ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "3 h 00 min"],
            ["Camila", "Castillo Paredes", "ccastillo@ejemplo.test", "2 h 50 min"],
        ]
        status, _, res_lote = self._request_json(
            "POST",
            "/api/procesar",
            {
                "archivos": [
                    {
                        "nombre": "asistencia_09-12-2026.csv",
                        "contenido_b64": _b64_csv(self._enc_meet(), filas_dia2),
                    },
                    {
                        "nombre": "informe_sin_fecha.csv",
                        "contenido_b64": _b64_csv(self._enc_meet(), filas_dia2),
                    },
                ]
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(res_lote["resultados"]), 2)
        self.assertTrue(res_lote["resultados"][0]["ok"])
        self.assertEqual(res_lote["resultados"][0]["fecha"], "09-12-2026")
        self.assertFalse(res_lote["resultados"][1]["ok"])
        self.assertEqual(res_lote["resultados"][1]["error_codigo"], "NO_DATE")

        # 3e. Reenvío del archivo NO_DATE indicando fecha manual
        status, _, res_manual = self._request_json(
            "POST",
            "/api/procesar",
            {
                "archivos": [
                    {
                        "nombre": "informe_sin_fecha.csv",
                        "contenido_b64": _b64_csv(self._enc_meet(), filas_dia2),
                        "fecha": "10-12-2026",
                    }
                ]
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(res_manual["resultados"][0]["ok"])
        self.assertEqual(res_manual["resultados"][0]["fecha"], "10-12-2026")

        # 3f. Procesar desde_descargas (con fecha en nombre y con fechas_manuales)
        nombre_dl_1 = "meet_11-12-2026.csv"
        nombre_dl_2 = "meet_manual.csv"
        _escribir_csv(os.path.join(self.downloads_dir, nombre_dl_1), self._enc_meet(), filas_dia1)
        _escribir_csv(os.path.join(self.downloads_dir, nombre_dl_2), self._enc_meet(), filas_dia2)

        status, _, res_dl = self._request_json(
            "POST",
            "/api/procesar",
            {
                "desde_descargas": [nombre_dl_1, nombre_dl_2],
                "fechas_manuales": {nombre_dl_2: "12-12-2026"},
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual([r["fecha"] for r in res_dl["resultados"]], ["11-12-2026", "12-12-2026"])
        self.assertTrue(all(r["ok"] for r in res_dl["resultados"]))

    # 4. /api/reprocesar
    def test_reprocesar_cambiando_minimo(self):
        self._ingestar_dia_via_api(
            "Informe de asistencia a ano-bzrt-fpf (2026-12-08 15:39).csv",
            [
                ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 40 min"],  # 160 min
                ["Mateo", "Benítez Rojas", "mbenitez@ejemplo.test", "2 h 05 min"],   # 125 min
            ],
            minimo=155,
        )
        # Con mínimo 155 solo Lucía asiste (1)
        status, _, rep_antes = self._request_json("GET", "/api/reporte?fecha=08-12-2026")
        self.assertEqual(status, 200)
        self.assertEqual(rep_antes["resumen"]["asistencias"], 1)

        # Reprocesar con mínimo 120 -> Mateo también pasa a "A"
        status, _, reproc = self._request_json(
            "POST",
            "/api/reprocesar",
            {"fecha": "08-12-2026", "minimo": 120},
        )
        self.assertEqual(status, 200)
        self.assertEqual(reproc["fecha"], "08-12-2026")
        self.assertEqual(reproc["dia_semana"], "Martes")
        self.assertEqual(reproc["minimo_considerado"], 120)
        self.assertEqual(reproc["minimo_considerado_fmt"], "2 h 00 min (120 min)")
        self.assertEqual(reproc["resumen"]["asistencias"], 2)
        self.assertEqual(reproc["resumen"]["minimo"], 120)

        # Verificar que el reporte guardado refleje el cambio
        status, _, rep_despues = self._request_json("GET", "/api/reporte?fecha=08-12-2026")
        self.assertEqual(status, 200)
        self.assertEqual(rep_despues["resumen"]["asistencias"], 2)

    # 5. /api/dias, /api/reporte (filtros) y PATCH /api/reporte/registro (justificar J)

    def test_descargas_y_procesar_xlsx_y_ods(self):
        
        enc_meet = ["Nombre", "Apellido", "Correo", "Duración"]
        xlsx_bytes = _crear_xlsx_bytes([
            enc_meet,
            ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 45 min"],
        ])
        ods_bytes = _crear_ods_bytes([
            enc_meet,
            ["Mateo", "Benítez Rojas", "mbenitez@ejemplo.test", "3 h 00 min"],
        ])
        with open(os.path.join(self.downloads_dir, "asistencia 11-12-2026.xlsx"), "wb") as f:
            f.write(xlsx_bytes)
        with open(os.path.join(self.downloads_dir, "asistencia 12-12-2026.ods"), "wb") as f:
            f.write(ods_bytes)
        with open(os.path.join(self.downloads_dir, "~$asistencia 11-12-2026.xlsx"), "wb") as f:
            f.write(xlsx_bytes)
        with open(os.path.join(self.downloads_dir, "legado 13-12-2026.xls"), "wb") as f:
            f.write(b"dummy")

        status, _, desc = self._request_json("GET", "/api/descargas")
        self.assertEqual(status, 200)
        nombres = {a["nombre"] for a in desc["archivos"]}
        self.assertIn("asistencia 11-12-2026.xlsx", nombres)
        self.assertIn("asistencia 12-12-2026.ods", nombres)
        self.assertNotIn("~$asistencia 11-12-2026.xlsx", nombres)
        self.assertNotIn("legado 13-12-2026.xls", nombres)

        status, _, res_b64 = self._request_json("POST", "/api/procesar", {
            "archivos": [{
                "nombre": "manual_11-12-2026.xlsx",
                "contenido_b64": base64.b64encode(xlsx_bytes).decode("ascii"),
            }],
        })
        self.assertEqual(status, 200)
        self.assertTrue(res_b64["resultados"][0]["ok"])
        self.assertEqual(res_b64["resultados"][0]["resumen"]["asistencias"], 1)

        status, _, res_dl = self._request_json("POST", "/api/procesar", {
            "desde_descargas": ["asistencia 12-12-2026.ods"],
        })
        self.assertEqual(status, 200)
        self.assertTrue(res_dl["resultados"][0]["ok"])
        self.assertEqual(res_dl["resultados"][0]["resumen"]["asistencias"], 1)

        status, _, res_xls = self._request_json("POST", "/api/procesar", {
            "desde_descargas": ["legado 13-12-2026.xls"],
        })
        self.assertEqual(status, 400)
        self.assertIn(".xls", res_xls["error"])

    # 13. Vista previa combinar, inactivos y reprocesamiento por lote (todos o rango)

    def test_reprocesar_dia_y_lote_preserva_justificados_via_api(self):
        self._ingestar_dia_via_api(
            "meet_08-12-2026.csv",
            [
                ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 40 min"],
                ["Mateo", "Benítez Rojas", "mbenitez@ejemplo.test", "2 h 05 min"],  # 125 min
            ],
            minimo=155,
        )
        self._ingestar_dia_via_api(
            "meet_09-12-2026.csv",
            [
                ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 40 min"],
            ],
            minimo=155,
        )

        # Justificar a Mateo (125 min) en Día 1 y a Camila (ausente) en Día 2
        st1, _, _ = self._request_json(
            "PATCH",
            "/api/reporte/registro",
            {
                "fecha": "08-12-2026",
                "correo": "mbenitez@ejemplo.test",
                "estado": "J",
                "observacion": "Problema de conexión",
            },
        )
        self.assertEqual(st1, 200)
        st2, _, _ = self._request_json(
            "PATCH",
            "/api/reporte/registro",
            {
                "fecha": "09-12-2026",
                "correo": "ccastillo@ejemplo.test",
                "estado": "J",
                "observacion": "Permiso autorizado",
            },
        )
        self.assertEqual(st2, 200)

        # Reprocesar Día 1 con mínimo 120: Mateo debe conservar J y su observación
        st_rep, _, res_dia = self._request_json(
            "POST",
            "/api/reprocesar",
            {"fecha": "08-12-2026", "minimo": 120},
        )
        self.assertEqual(st_rep, 200)
        self.assertEqual(res_dia["preservados_justificados"], 1)
        por_c_d1 = {r["correo"]: r for r in res_dia["registros"]}
        self.assertEqual(por_c_d1["mbenitez@ejemplo.test"]["asistencia"], "J")
        self.assertEqual(por_c_d1["mbenitez@ejemplo.test"]["observaciones"], "Problema de conexión")

        # Reprocesar por rango (Día 2)
        st_rng, _, res_rng = self._request_json(
            "POST",
            "/api/reprocesar/lote",
            {"modo": "rango", "desde": "09-12-2026", "hasta": "09-12-2026", "minimo": 120},
        )
        self.assertEqual(st_rng, 200)
        self.assertEqual(res_rng["preservados_justificados_total"], 1)

        # Reprocesar todos los días
        st_all, _, res_all = self._request_json(
            "POST",
            "/api/reprocesar/lote",
            {"modo": "todos", "minimo": 155},
        )
        self.assertEqual(st_all, 200)
        self.assertEqual(res_all["preservados_justificados_total"], 2)

        _, _, rep_d1 = self._request_json("GET", "/api/reporte?fecha=08-12-2026")
        _, _, rep_d2 = self._request_json("GET", "/api/reporte?fecha=09-12-2026")
        mateo_d1 = next(r for r in rep_d1["registros"] if r["correo"] == "mbenitez@ejemplo.test")
        camila_d2 = next(r for r in rep_d2["registros"] if r["correo"] == "ccastillo@ejemplo.test")
        self.assertEqual(mateo_d1["asistencia"], "J")
        self.assertEqual(mateo_d1["observaciones"], "Problema de conexión")
        self.assertEqual(camila_d2["asistencia"], "J")
        self.assertEqual(camila_d2["observaciones"], "Permiso autorizado")

    def test_procesar_incluye_indice_y_preserva_justificados_al_sobrescribir(self):
        enc_meet = ["Nombre", "Apellido", "Correo", "Duración"]
        filas = [["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "1 h 00 min"]]
        self._ingestar_dia_via_api("meet_15-12-2026.csv", filas)
        self._request_json(
            "PATCH",
            "/api/reporte/registro",
            {"fecha": "15-12-2026", "correo": "lalarcon@ejemplo.test", "estado": "J", "observacion": "Permiso"},
        )

        # Conflicto con sobrescribir=False devuelve indice y justificados_existentes
        st_c, _, res_c = self._request_json(
            "POST",
            "/api/procesar",
            {
                "archivos": [{"nombre": "meet_15-12-2026.csv", "contenido_b64": _b64_csv(enc_meet, filas)}],
                "sobrescribir": False,
            },
        )
        self.assertEqual(st_c, 200)
        rc = res_c["resultados"][0]
        self.assertTrue(rc["conflicto"])
        self.assertEqual(rc["indice"], 0)
        self.assertEqual(rc["justificados_existentes"], 1)

        # Sobrescribir conserva J y observación
        st_s, _, res_s = self._request_json(
            "POST",
            "/api/procesar",
            {
                "archivos": [{"nombre": "meet_15-12-2026.csv", "contenido_b64": _b64_csv(enc_meet, filas)}],
                "sobrescribir": True,
            },
        )
        self.assertEqual(st_s, 200)
        rs = res_s["resultados"][0]
        self.assertTrue(rs["ok"])
        self.assertEqual(rs["indice"], 0)
        self.assertEqual(rs["preservados_justificados"], 1)
        lucia = next(r for r in rs["registros"] if r["correo"] == "lalarcon@ejemplo.test")
        self.assertEqual(lucia["asistencia"], "J")
        self.assertEqual(lucia["observaciones"], "Permiso")


if __name__ == "__main__":
    unittest.main()
