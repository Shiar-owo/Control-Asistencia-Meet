"""Clase base y utilidades HTTP para las pruebas de integración del servidor."""

import base64
import csv
import http.client
import json
import os
import tempfile
import threading
import unittest

import app


def _escribir_csv(ruta, encabezados, filas):
    os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    with open(ruta, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(encabezados)
        writer.writerows(filas)


def _b64_csv(encabezados, filas, con_data_url=False):
    import io

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(encabezados)
    writer.writerows(filas)
    b64 = base64.b64encode(buf.getvalue().encode("utf-8-sig")).decode("ascii")
    return f"data:text/csv;base64,{b64}" if con_data_url else b64


class BaseApiTest(unittest.TestCase):
    """Levanta un servidor HTTP aislado sobre un directorio temporal para cada test."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base_dir = self._tmp.name
        self.downloads_dir = os.path.join(self.base_dir, "descargas_sim")
        os.makedirs(self.downloads_dir, exist_ok=True)

        self.enc_lista = ["Apellido", "Nombre", "Dirección de correo electrónico"]
        self.participantes = [
            ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test"],
            ["Mateo", "Benítez Rojas", "mbenitez@ejemplo.test"],
            ["Camila", "Castillo Paredes", "ccastillo@ejemplo.test"],
            ["Diego", "Domínguez Flores", "ddominguez@ejemplo.test"],
        ]
        _escribir_csv(os.path.join(self.base_dir, "lista.csv"), self.enc_lista, self.participantes)

        self.srv = app.crear_servidor(
            host="127.0.0.1",
            puerto=0,
            base_dir=self.base_dir,
            downloads_dir=self.downloads_dir,
        )
        self.puerto = self.srv.server_address[1]
        self.hilo = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.hilo.start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.hilo.join(timeout=2)
        self._tmp.cleanup()

    def _request(self, metodo, ruta, body_bytes=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=5)
        try:
            conn.request(metodo, ruta, body=body_bytes, headers=headers or {})
            resp = conn.getresponse()
            cuerpo = resp.read()
            return resp.status, dict(resp.getheaders()), cuerpo
        finally:
            conn.close()

    def _request_json(self, metodo, ruta, payload=None):
        headers = {}
        body_bytes = None
        if payload is not None:
            body_bytes = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        status, resp_headers, cuerpo = self._request(metodo, ruta, body_bytes=body_bytes, headers=headers)
        data = json.loads(cuerpo.decode("utf-8")) if cuerpo else {}
        return status, resp_headers, data

    def _enc_meet(self):
        return ["Nombre", "Apellido", "Correo electrónico", "Duración"]

    def _ingestar_dia_via_api(self, nombre_archivo, filas_meet, minimo=None, sobrescribir=False):
        item = {
            "nombre": nombre_archivo,
            "contenido_b64": _b64_csv(self._enc_meet(), filas_meet),
        }
        body = {"archivos": [item], "sobrescribir": sobrescribir}
        if minimo is not None:
            body["minimo"] = minimo
        status, _, data = self._request_json("POST", "/api/procesar", body)
        self.assertEqual(status, 200)
        return data
