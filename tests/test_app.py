"""Pruebas de integración HTTP end-to-end para app.py."""

import base64
import contextlib
import csv
import io
import json
import os
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.parse
import urllib.request

import app
import asistencia


def _escribir_csv(ruta, encabezados, filas, delimitador=","):
    os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    with open(ruta, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=delimitador)
        writer.writerow(encabezados)
        writer.writerows(filas)


def _bytes_csv(encabezados, filas, delimitador=","):
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=delimitador)
    writer.writerow(encabezados)
    writer.writerows(filas)
    return buf.getvalue().encode("utf-8-sig")


def _b64_csv(encabezados, filas, delimitador=",", con_data_url=False):
    crudo = base64.b64encode(_bytes_csv(encabezados, filas, delimitador=delimitador)).decode("ascii")
    if con_data_url:
        return f"data:text/csv;base64,{crudo}"
    return crudo


def _leer_csv(ruta):
    with open(ruta, newline="", encoding="utf-8-sig") as f:
        return list(csv.reader(f))


class TestAppIntegracion(unittest.TestCase):
    """Pruebas de integración sobre el servidor HTTP real de app.py."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._dl_tmp = tempfile.TemporaryDirectory()
        self.base_dir = self._tmp.name
        self.downloads_dir = self._dl_tmp.name

        # Nota: en lista.csv la columna "Nombre" almacena apellidos y "Apellido" almacena nombres.
        self.enc_lista = ["Apellido", "Nombre", "Dirección de correo electrónico"]
        self.participantes = [
            ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test"],
            ["Mateo", "Benítez Rojas", "mbenitez@ejemplo.test"],
            ["Camila", "Castillo Paredes", "ccastillo@ejemplo.test"],
            ["Diego", "Domínguez Flores", "ddominguez@ejemplo.test"],
        ]
        _escribir_csv(
            os.path.join(self.base_dir, "lista.csv"),
            self.enc_lista,
            self.participantes,
        )

        self.server = app.crear_servidor(
            host="127.0.0.1",
            puerto=0,
            base_dir=self.base_dir,
            downloads_dir=self.downloads_dir,
        )
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=5)
        self._dl_tmp.cleanup()
        self._tmp.cleanup()

    def _request(self, method, path, payload=None):
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, dict(resp.headers.items()), resp.read()
        except urllib.error.HTTPError as err:
            cuerpo = err.read()
            headers_err = dict(err.headers.items()) if err.headers else {}
            err.close()
            return err.code, headers_err, cuerpo

    def _request_json(self, method, path, payload=None):
        status, headers, raw = self._request(method, path, payload=payload)
        parsed = json.loads(raw.decode("utf-8")) if raw else None
        return status, headers, parsed

    def _enc_meet(self):
        return ["Nombre", "Apellido", "Correo electrónico", "Duración"]

    def _ingestar_dia_via_api(self, nombre_archivo, filas_meet, minimo=None, fecha=None, sobrescribir=False):
        item = {
            "nombre": nombre_archivo,
            "contenido_b64": _b64_csv(self._enc_meet(), filas_meet),
        }
        if fecha is not None:
            item["fecha"] = fecha
        body = {"archivos": [item], "sobrescribir": sobrescribir}
        if minimo is not None:
            body["minimo"] = minimo
        status, _, data = self._request_json("POST", "/api/procesar", body)
        self.assertEqual(status, 200)
        return data

    # 1. Archivos estáticos
    def test_archivos_estaticos(self):
        esperados = [
            ("/", "text/html; charset=utf-8"),
            ("/styles.css", "text/css; charset=utf-8"),
            ("/app.js", "application/javascript; charset=utf-8"),
            ("/logo.svg", "image/svg+xml; charset=utf-8"),
            ("/favicon.png", "image/png"),
            ("/favicon.ico", "image/x-icon"),
        ]
        for ruta, content_type_esperado in esperados:
            with self.subTest(ruta=ruta):
                status, headers, cuerpo = self._request("GET", ruta)
                self.assertEqual(status, 200)
                self.assertEqual(headers.get("Content-Type"), content_type_esperado)
                self.assertGreater(len(cuerpo), 0)

    # 2. /api/config y /api/descargas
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

        # GET /api/estudiante (ordenado de más reciente a más antigua)
        correo_q = urllib.parse.quote("mbenitez@ejemplo.test")
        status, _, hist = self._request_json("GET", f"/api/estudiante?correo={correo_q}")
        self.assertEqual(status, 200)
        self.assertEqual(hist["estudiante"]["correo"], "mbenitez@ejemplo.test")
        self.assertEqual([h["fecha"] for h in hist["historial"]], ["09-12-2026", "08-12-2026"])
        self.assertEqual([h["asistencia"] for h in hist["historial"]], ["A", "F"])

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
    def test_crud_lista_y_respaldos(self):
        backups_dir = os.path.join(self.base_dir, ".backups")

        # GET /api/lista
        status, _, lista_ini = self._request_json("GET", "/api/lista")
        self.assertEqual(status, 200)
        self.assertEqual(len(lista_ini["participantes"]), 4)

        # POST /api/lista
        status, _, creado = self._request_json(
            "POST",
            "/api/lista",
            {
                "apellidos": "Espinoza Vargas",
                "nombres": "Valeria",
                "correo": "vespinoza@ejemplo.test",
            },
        )
        self.assertEqual(status, 201)
        self.assertTrue(creado["ok"])
        self.assertEqual(creado["participante"]["correo"], "vespinoza@ejemplo.test")
        respaldos_1 = os.listdir(backups_dir)
        self.assertEqual(len(respaldos_1), 1)
        self.assertTrue(respaldos_1[0].startswith("lista_"))

        # Duplicado -> 409
        status, _, _ = self._request_json(
            "POST",
            "/api/lista",
            {
                "apellidos": "Espinoza Vargas",
                "nombres": "Valeria",
                "correo": "vespinoza@ejemplo.test",
            },
        )
        self.assertEqual(status, 409)

        # PUT /api/lista
        status, _, editado = self._request_json(
            "PUT",
            "/api/lista",
            {
                "correo_original": "vespinoza@ejemplo.test",
                "apellidos": "Espinoza Salas",
                "nombres": "Valeria Sofía",
                "correo": "vsalas@ejemplo.test",
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(editado["ok"])
        self.assertEqual(editado["participante"]["correo"], "vsalas@ejemplo.test")
        self.assertEqual(len(os.listdir(backups_dir)), 2)

        # DELETE /api/lista
        status, _, borrado = self._request_json(
            "DELETE",
            "/api/lista",
            {"correo": "vsalas@ejemplo.test"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(borrado["ok"])
        self.assertEqual(len(os.listdir(backups_dir)), 3)

        status, _, lista_fin = self._request_json("GET", "/api/lista")
        self.assertEqual(status, 200)
        self.assertTrue(lista_fin["lista_existe"])
        correos_fin = [p["correo"] for p in lista_fin["participantes"]]
        self.assertNotIn("vsalas@ejemplo.test", correos_fin)
        self.assertEqual(len(correos_fin), 4)

    def test_importar_lista_csv_via_api(self):
        # 1. GET /api/lista cuando aún no existe lista.csv devuelve lista vacía y lista_existe=False
        os.remove(os.path.join(self.base_dir, "lista.csv"))
        status, _, vacia = self._request_json("GET", "/api/lista")
        self.assertEqual(status, 200)
        self.assertFalse(vacia["lista_existe"])
        self.assertEqual(vacia["participantes"], [])

        # 2. POST /api/lista/importar modo reemplazar crea lista.csv
        csv_1 = _bytes_csv(
            ["Apellido", "Nombre", "Dirección de correo electrónico"],
            [
                ["Elena", "Rojas Vega", "erojas@ejemplo.test"],
                ["Carlos", "Mendoza Paz", "cmendoza@ejemplo.test"],
            ],
        )
        b64_1 = base64.b64encode(csv_1).decode("ascii")
        status, _, res1 = self._request_json(
            "POST",
            "/api/lista/importar",
            {"contenido_b64": b64_1, "modo": "reemplazar"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(res1["ok"])
        self.assertEqual(res1["total"], 2)

        # 3. POST /api/lista/importar modo combinar añade nuevos y omite duplicados
        csv_2 = _bytes_csv(
            ["Apellido", "Nombre", "Correo"],
            [
                ["Elena", "Rojas Vega", "EROJAS@ejemplo.test"],
                ["Diego", "Salazar Cruz", "dsalazar@ejemplo.test"],
            ],
        )
        b64_2 = base64.b64encode(csv_2).decode("ascii")
        status, _, res2 = self._request_json(
            "POST",
            "/api/lista/importar",
            {"contenido_b64": b64_2, "modo": "combinar"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(res2["total"], 3)
        self.assertEqual(res2["agregados"], 1)
        self.assertEqual(res2["omitidos_duplicados"], 1)
        self.assertIsNotNone(res2["respaldo"])

        # 4. CSV inválido devuelve 400
        b64_bad = base64.b64encode(_bytes_csv(["X", "Y"], [["1", "2"]])).decode("ascii")
        status_bad, _, _ = self._request_json(
            "POST",
            "/api/lista/importar",
            {"contenido_b64": b64_bad, "modo": "reemplazar"},
        )
        self.assertEqual(status_bad, 400)

    # 8. POST /api/abrir y POST /api/consolidado/abrir con mock de app.abrir_en_sistema
    def test_abrir_y_consolidado_mockeando_sistema(self):
        self._ingestar_dia_via_api(
            "meet_08-12-2026.csv",
            [["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 40 min"]],
        )

        with patch("app.abrir_en_sistema") as mock_abrir:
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
    def test_seguridad_path_traversal_y_validaciones(self):
        # Traversal en POST /api/abrir (fecha)
        status, _, err_trav = self._request_json(
            "POST",
            "/api/abrir",
            {"tipo": "reporte", "fecha": "../../etc/passwd"},
        )
        self.assertEqual(status, 403)
        self.assertIn("error", err_trav)

        # Tipo inválido en POST /api/abrir
        status, _, err_tipo = self._request_json(
            "POST",
            "/api/abrir",
            {"tipo": "secreto", "fecha": "08-12-2026"},
        )
        self.assertEqual(status, 400)
        self.assertIn("error", err_tipo)

        # Traversal en desde_descargas
        status, _, err_dl = self._request_json(
            "POST",
            "/api/procesar",
            {"desde_descargas": ["../lista.csv"]},
        )
        self.assertEqual(status, 403)
        self.assertIn("error", err_dl)

        # Symlink en descargas apuntando fuera de downloads_dir -> 403
        symlink_malo = os.path.join(self.downloads_dir, "escape_08-12-2026.csv")
        os.symlink(os.path.join(self.base_dir, "lista.csv"), symlink_malo)
        status, _, err_sym = self._request_json(
            "POST",
            "/api/procesar",
            {"desde_descargas": ["escape_08-12-2026.csv"]},
        )
        self.assertEqual(status, 403)
        self.assertIn("error", err_sym)

        # Archivo inexistente en descargas -> 404
        status, _, err_404 = self._request_json(
            "POST",
            "/api/procesar",
            {"desde_descargas": ["no_existe_08-12-2026.csv"]},
        )
        self.assertEqual(status, 404)
        self.assertIn("error", err_404)

    # 10. Puerto ocupado en app.main()
    def test_main_puerto_ocupado_sale_limpiamente(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("127.0.0.1", 0))
            sock.listen(1)
            puerto_ocupado = sock.getsockname()[1]

            stderr_buf = io.StringIO()
            with contextlib.redirect_stderr(stderr_buf):
                with self.assertRaises(SystemExit) as ctx:
                    app.main([
                        "--host", "127.0.0.1",
                        "--puerto", str(puerto_ocupado),
                        "--no-browser",
                        "--base-dir", self.base_dir,
                    ])
            self.assertEqual(ctx.exception.code, 1)
            self.assertIn("ya está en uso", stderr_buf.getvalue())
        finally:
            sock.close()

    # 11. PermissionError (p. ej. archivo bloqueado por Excel en Windows) -> 409 legible
    def test_permission_error_devuelve_409_legible(self):
        with patch("asistencia.actualizar_registro", side_effect=PermissionError("locked")):
            status, _, res = self._request_json(
                "PATCH",
                "/api/reporte/registro",
                {
                    "fecha": "08-12-2026",
                    "correo": "lalarcon@ejemplo.test",
                    "estado": "J",
                    "observacion": "Prueba bloqueo",
                },
            )
        self.assertEqual(status, 409)
        self.assertIn("error", res)
        self.assertIn("abierto", res["error"])
        self.assertIn("Excel", res["error"])

    # 12. Seguridad: Host, Origin, Content-Type y cabeceras
    def _raw_http(self, metodo, ruta, headers=None, cuerpo=None):
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.putrequest(metodo, ruta, skip_host=True, skip_accept_encoding=True)
            hdrs = {"Host": f"127.0.0.1:{self.port}"}
            hdrs.update(headers or {})
            for k, v in hdrs.items():
                if v is not None:
                    conn.putheader(k, v)
            if cuerpo is not None:
                conn.putheader("Content-Length", str(len(cuerpo)))
            conn.endheaders(cuerpo)
            resp = conn.getresponse()
            return resp.status, dict(resp.getheaders()), resp.read()
        finally:
            conn.close()

    def test_host_invalido_403_y_hosts_locales_ok(self):
        status, _, _ = self._raw_http("GET", "/api/config", {"Host": "evil.example.com"})
        self.assertEqual(status, 403)
        status, _, _ = self._raw_http("GET", "/api/config", {"Host": f"127.0.0.1:{self.port + 1}"})
        self.assertEqual(status, 403)
        for host in (f"localhost:{self.port}", f"127.0.0.1:{self.port}"):
            status, hdrs, _ = self._raw_http("GET", "/api/config", {"Host": host})
            self.assertEqual(status, 200)
            self.assertEqual(hdrs.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(hdrs.get("X-Frame-Options"), "DENY")

    def test_origin_ajeno_y_content_type_en_mutaciones(self):
        cuerpo = json.dumps({"apellidos": "Prueba Uno", "nombres": "Ana", "correo": "ana@ejemplo.test"}).encode()
        json_ct = {"Content-Type": "application/json"}
        status, _, _ = self._raw_http("POST", "/api/lista", {**json_ct, "Origin": "http://evil.example.com"}, cuerpo)
        self.assertEqual(status, 403)
        status, _, _ = self._raw_http("POST", "/api/lista", {**json_ct, "Origin": "null"}, cuerpo)
        self.assertEqual(status, 403)
        status, _, _ = self._raw_http("POST", "/api/lista", {**json_ct, "Referer": "http://evil.example.com/x"}, cuerpo)
        self.assertEqual(status, 403)
        status, _, _ = self._raw_http("POST", "/api/lista", {"Content-Type": "text/plain"}, cuerpo)
        self.assertEqual(status, 415)
        status, _, _ = self._raw_http(
            "POST", "/api/lista", {**json_ct, "Origin": f"http://127.0.0.1:{self.port}"}, cuerpo
        )
        self.assertEqual(status, 201)
        # /api/apagar sin cuerpo también valida Origin
        status, _, _ = self._raw_http("POST", "/api/apagar", {"Origin": "http://evil.example.com"}, b"")
        self.assertEqual(status, 403)

    def test_cuerpo_excesivo_413_y_descarga_no_csv(self):
        with patch.object(app, "MAX_BODY_BYTES", 100):
            status, hdrs, _ = self._raw_http(
                "POST", "/api/lista", {"Content-Type": "application/json"}, b"{" + b" " * 500 + b"}"
            )
        self.assertEqual(status, 413)
        self.assertEqual(hdrs.get("Connection"), "close")
        with open(os.path.join(self.downloads_dir, "notas.txt"), "w", encoding="utf-8") as f:
            f.write("x")
        status, _, res = self._request_json("POST", "/api/procesar", {"desde_descargas": ["notas.txt"]})
        self.assertEqual(status, 400)
        with open(os.path.join(self.downloads_dir, "grande.csv"), "w", encoding="utf-8") as f:
            f.write("a" * 200)
        with patch.object(app, "MAX_BODY_BYTES", 100):
            status, _, res = self._request_json("POST", "/api/procesar", {"desde_descargas": ["grande.csv"]})
        self.assertEqual(status, 413)

    def test_apagar_drena_cuerpo_y_parse_int(self):
        with self.assertRaises(app._HttpError):
            app._parse_int(1.5, "x")
        self.assertEqual(app._parse_int(2.0, "x"), 2)
        status, _, res = self._request_json("POST", "/api/apagar", {})
        self.assertEqual(status, 200)

    def test_abrir_sin_xdg_open_da_501_y_session_nueva(self):
        with patch("app.platform.system", return_value="Linux"), \
                patch("app.subprocess.Popen", side_effect=FileNotFoundError()):
            with self.assertRaises(app.ErrorAbrirSistema):
                app.abrir_en_sistema("/tmp")
        with patch("app.platform.system", return_value="Linux"), patch("app.subprocess.Popen") as popen:
            app.abrir_en_sistema("/tmp")
        self.assertTrue(popen.call_args.kwargs.get("start_new_session"))
        with patch("app.abrir_en_sistema", side_effect=app.ErrorAbrirSistema("sin xdg-open")):
            status, _, res = self._request_json("POST", "/api/abrir", {"tipo": "carpeta_raw"})
        self.assertEqual(status, 501)

    def test_permission_error_en_get_mensaje_generico(self):
        with patch("asistencia.listar_dias", side_effect=PermissionError("locked")):
            status, _, res = self._request_json("GET", "/api/dias")
        self.assertEqual(status, 409)
        self.assertNotIn("Excel", res["error"])

    def test_helpers_host_y_url(self):
        self.assertEqual(app._separar_host_puerto("[::1]:8000"), ("[::1]", 8000))
        self.assertEqual(app._separar_host_puerto("LocalHost:80"), ("localhost", 80))
        self.assertEqual(app._host_para_url("0.0.0.0"), "127.0.0.1")
        self.assertFalse(app.ServidorAsistencia.allow_reuse_address and os.name == "nt")

    def test_descargas_y_procesar_xlsx_y_ods(self):
        from test_asistencia import _crear_ods_bytes, _crear_xlsx_bytes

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
    def test_previsualizar_combinar_inactivos_y_reprocesar_lote(self):
        # Ingestar Día 1 y Día 2 (Elena aún no está en lista; Diego sí)
        self._ingestar_dia_via_api(
            "meet_08-12-2026.csv",
            [
                ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 40 min"],
                ["Diego", "Domínguez Flores", "ddominguez@ejemplo.test", "2 h 45 min"],
                ["Elena", "Salazar Cruz", "esalazar@ejemplo.test", "2 h 50 min"],
            ],
        )
        self._ingestar_dia_via_api(
            "meet_09-12-2026.csv",
            [
                ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 10 min"],  # 130 min
                ["Elena", "Salazar Cruz", "esalazar@ejemplo.test", "2 h 10 min"],     # 130 min
            ],
        )

        # GET /api/dias incluye raws
        status, _, dias_res = self._request_json("GET", "/api/dias")
        self.assertEqual(status, 200)
        self.assertEqual([r["fecha"] for r in dias_res["raws"]], ["08-12-2026", "09-12-2026"])
        self.assertTrue(all(r["tiene_reporte"] for r in dias_res["raws"]))

        # Previsualizar combinación: agrega Elena, quita Diego (Inactivo)
        nueva_lista = _bytes_csv(
            self.enc_lista,
            [
                ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test"],
                ["Mateo", "Benítez Rojas", "mbenitez@ejemplo.test"],
                ["Camila", "Castillo Paredes", "ccastillo@ejemplo.test"],
                ["Elena", "Salazar Cruz", "esalazar@ejemplo.test"],
            ],
        )
        b64_nueva = base64.b64encode(nueva_lista).decode("ascii")
        status, _, prev = self._request_json(
            "POST",
            "/api/lista/previsualizar",
            {"contenido_b64": b64_nueva, "modo": "combinar"},
        )
        self.assertEqual(status, 200)
        self.assertEqual([p["correo"] for p in prev["nuevos"]], ["esalazar@ejemplo.test"])
        self.assertEqual([p["correo"] for p in prev["desactivados"]], ["ddominguez@ejemplo.test"])
        # No debe crear respaldo en previsualización
        self.assertFalse(os.path.exists(os.path.join(self.base_dir, ".backups")))

        # Aplicar combinación
        status, _, comb = self._request_json(
            "POST",
            "/api/lista/importar",
            {"contenido_b64": b64_nueva, "modo": "combinar"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(comb["agregados"], 1)
        self.assertEqual(comb["desactivados"], 1)

        # Ingestar Día 3: Diego (Inactivo) no entra en el reporte diario, Elena sí
        res_d3 = self._ingestar_dia_via_api(
            "meet_10-12-2026.csv",
            [
                ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 45 min"],
                ["Elena", "Salazar Cruz", "esalazar@ejemplo.test", "2 h 45 min"],
            ],
        )
        correos_d3 = {r["correo"] for r in res_d3["resultados"][0]["registros"]}
        self.assertNotIn("ddominguez@ejemplo.test", correos_d3)
        self.assertIn("esalazar@ejemplo.test", correos_d3)

        # Reprocesar por rango (09-12-2026) con mínimo 120 min -> Lucía y Elena pasan a A
        status, _, lote_rango = self._request_json(
            "POST",
            "/api/reprocesar/lote",
            {"modo": "rango", "desde": "09-12-2026", "hasta": "09-12-2026", "minimo": 120},
        )
        self.assertEqual(status, 200)
        self.assertEqual(lote_rango["procesados"], 1)
        status, _, rep_d2 = self._request_json("GET", "/api/reporte?fecha=09-12-2026")
        self.assertEqual(status, 200)
        por_c_d2 = {r["correo"]: r for r in rep_d2["registros"]}
        self.assertEqual(por_c_d2["esalazar@ejemplo.test"]["asistencia"], "A")
        self.assertEqual(por_c_d2["ddominguez@ejemplo.test"]["asistencia"], "F")

        # Reprocesar todos los días con mínimo 155 min -> Elena A en Día 1 (2 h 50 min), Diego conserva A en Día 1 y F en Día 2, sigue ausente en Día 3
        status, _, lote_todos = self._request_json(
            "POST",
            "/api/reprocesar/lote",
            {"modo": "todos", "minimo": 155},
        )
        self.assertEqual(status, 200)
        self.assertEqual(lote_todos["procesados"], 3)

        status, _, rep_d1 = self._request_json("GET", "/api/reporte?fecha=08-12-2026")
        por_c_d1 = {r["correo"]: r for r in rep_d1["registros"]}
        self.assertEqual(por_c_d1["esalazar@ejemplo.test"]["asistencia"], "A")
        self.assertEqual(por_c_d1["ddominguez@ejemplo.test"]["asistencia"], "A")

        status, _, rep_d3_post = self._request_json("GET", "/api/reporte?fecha=10-12-2026")
        self.assertNotIn("ddominguez@ejemplo.test", {r["correo"] for r in rep_d3_post["registros"]})

        # Diego permanece registrado en /api/estudiantes y /api/matriz con activo=False
        status, _, ests = self._request_json("GET", "/api/estudiantes")
        diego = next(e for e in ests["estudiantes"] if e["correo"] == "ddominguez@ejemplo.test")
        self.assertFalse(diego["activo"])
        self.assertEqual(diego["dias_totales"], 2)

        # PUT /api/lista permite reactivar o desactivar manualmente y valida booleano
        status, _, put_ok = self._request_json(
            "PUT",
            "/api/lista",
            {
                "correo_original": "ddominguez@ejemplo.test",
                "apellidos": "Domínguez Flores",
                "nombres": "Diego",
                "correo": "ddominguez@ejemplo.test",
                "activo": True,
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(put_ok["participante"]["activo"])

        status, _, _ = self._request_json(
            "PUT",
            "/api/lista",
            {
                "correo_original": "ddominguez@ejemplo.test",
                "apellidos": "Domínguez Flores",
                "nombres": "Diego",
                "correo": "ddominguez@ejemplo.test",
                "activo": "si",
            },
        )
        self.assertEqual(status, 400)

        # Validaciones de /api/reprocesar/lote
        for bad_body in (
            {"modo": "invalido"},
            {"modo": "rango"},
            {"modo": "rango", "desde": "10-12-2026", "hasta": "08-12-2026"},
            {"modo": "rango", "desde": "20-12-2026", "hasta": "25-12-2026"},
        ):
            st_bad, _, _ = self._request_json("POST", "/api/reprocesar/lote", bad_body)
            self.assertEqual(st_bad, 400)

        # Validaciones de /api/lista/previsualizar
        st_prev_bad, _, _ = self._request_json(
            "POST",
            "/api/lista/previsualizar",
            {"contenido_b64": b64_nueva, "modo": "otro"},
        )
        self.assertEqual(st_prev_bad, 400)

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


if __name__ == "__main__":
    unittest.main()
