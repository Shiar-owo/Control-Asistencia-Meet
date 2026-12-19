"""Pruebas de seguridad HTTP, archivos estáticos, límites y errores del servidor."""

import contextlib
import http.client
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from unittest.mock import patch

import app
from servidor import estaticos, seguridad
from tests.helpers_api import BaseApiTest


class TestApiSeguridad(BaseApiTest):
    """Pruebas de estáticos, cabeceras Host/Origin, límites, traversal y manejo de errores."""

    def test_archivos_estaticos(self):
        esperados = [
            ("/", "text/html; charset=utf-8"),
            ("/css/tokens.css", "text/css; charset=utf-8"),
            ("/css/base.css", "text/css; charset=utf-8"),
            ("/css/vistas.css", "text/css; charset=utf-8"),
            ("/css/modales.css", "text/css; charset=utf-8"),
            ("/css/responsive.css", "text/css; charset=utf-8"),
            ("/js/main.js", "application/javascript; charset=utf-8"),
            ("/js/state.js", "application/javascript; charset=utf-8"),
            ("/js/api.js", "application/javascript; charset=utf-8"),
            ("/js/router.js", "application/javascript; charset=utf-8"),
            ("/js/tabs/subir.js", "application/javascript; charset=utf-8"),
            ("/js/tabs/dia.js", "application/javascript; charset=utf-8"),
            ("/js/tabs/estudiante.js", "application/javascript; charset=utf-8"),
            ("/js/tabs/matriz.js", "application/javascript; charset=utf-8"),
            ("/js/tabs/lista.js", "application/javascript; charset=utf-8"),
            ("/js/ui/tabla-asistencia.js", "application/javascript; charset=utf-8"),
            ("/js/ui/modales.js", "application/javascript; charset=utf-8"),
            ("/js/ui/modal-justificar.js", "application/javascript; charset=utf-8"),
            ("/js/ui/modal-reprocesar.js", "application/javascript; charset=utf-8"),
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

        # Todos los <link rel="stylesheet"> y <script type="module"> de index.html deben servir 200 OK
        _, _, html_bytes = self._request("GET", "/")
        html_txt = html_bytes.decode("utf-8")
        for ref in re.findall(r'(?:href|src)="(/[^"?]+)', html_txt):
            with self.subTest(html_asset=ref):
                status, _, cuerpo = self._request("GET", ref)
                self.assertEqual(status, 200)
                self.assertGreater(len(cuerpo), 0)

    def test_sintaxis_esm_frontend(self):
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node no está disponible en PATH")
        js_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js")
        js_files = []
        for root, _, files in os.walk(js_dir):
            for fname in sorted(files):
                if fname.endswith(".js"):
                    js_files.append(os.path.join(root, fname))
        self.assertGreater(len(js_files), 0)
        for ruta in js_files:
            with self.subTest(js=os.path.relpath(ruta, js_dir)):
                proc = subprocess.run(
                    [node_bin, "--experimental-default-type=module", "--check", ruta],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)


    def test_estaticos_subcarpetas_y_rechazo_traversal(self):
        with tempfile.TemporaryDirectory() as web_tmp:
            sub = os.path.join(web_tmp, "js", "tabs")
            os.makedirs(sub, exist_ok=True)
            with open(os.path.join(web_tmp, "index.html"), "w", encoding="utf-8") as f:
                f.write("<html></html>")
            with open(os.path.join(sub, "dia.js"), "w", encoding="utf-8") as f:
                f.write("export const x = 1;")
            with open(os.path.join(web_tmp, ".secreto.js"), "w", encoding="utf-8") as f:
                f.write("secret")
            with open(os.path.join(web_tmp, "script.py"), "w", encoding="utf-8") as f:
                f.write("print(1)")

            ok_js = estaticos.resolver_estatico("/js/tabs/dia.js", web_dir=web_tmp)
            self.assertIsNotNone(ok_js)
            self.assertEqual(ok_js[1], "application/javascript; charset=utf-8")

            for bad in ("/../../etc/passwd", "/js/../.secreto.js", "/.secreto.js", "/script.py", "/js\\tabs\\dia.js"):
                self.assertIsNone(estaticos.resolver_estatico(bad, web_dir=web_tmp), bad)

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
        conn = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=5)
        try:
            conn.putrequest(metodo, ruta, skip_host=True, skip_accept_encoding=True)
            hdrs = {"Host": f"127.0.0.1:{self.puerto}"}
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
        status, _, _ = self._raw_http("GET", "/api/config", {"Host": f"127.0.0.1:{self.puerto + 1}"})
        self.assertEqual(status, 403)
        for host in (f"localhost:{self.puerto}", f"127.0.0.1:{self.puerto}"):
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
            "POST", "/api/lista", {**json_ct, "Origin": f"http://127.0.0.1:{self.puerto}"}, cuerpo
        )
        self.assertEqual(status, 201)
        # /api/apagar sin cuerpo también valida Origin
        status, _, _ = self._raw_http("POST", "/api/apagar", {"Origin": "http://evil.example.com"}, b"")
        self.assertEqual(status, 403)

    def test_cuerpo_excesivo_413_y_descarga_no_csv(self):
        with patch.object(seguridad, "MAX_BODY_BYTES", 100):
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
        with patch.object(seguridad, "MAX_BODY_BYTES", 100):
            status, _, res = self._request_json("POST", "/api/procesar", {"desde_descargas": ["grande.csv"]})
        self.assertEqual(status, 413)

    def test_apagar_drena_cuerpo_y_parse_int(self):
        with self.assertRaises(app._HttpError):
            app._parse_int(1.5, "x")
        self.assertEqual(app._parse_int(2.0, "x"), 2)
        status, _, res = self._request_json("POST", "/api/apagar", {})
        self.assertEqual(status, 200)


    def test_abrir_sin_xdg_open_da_501_y_session_nueva(self):
        with patch("servidor.sistema.platform.system", return_value="Linux"), \
                patch("servidor.sistema.subprocess.Popen", side_effect=FileNotFoundError()):
            with self.assertRaises(app.ErrorAbrirSistema):
                app.abrir_en_sistema("/tmp")
        with patch("servidor.sistema.platform.system", return_value="Linux"), patch("servidor.sistema.subprocess.Popen") as popen:
            app.abrir_en_sistema("/tmp")
        self.assertTrue(popen.call_args.kwargs.get("start_new_session"))
        with patch("servidor.sistema.abrir_en_sistema", side_effect=app.ErrorAbrirSistema("sin xdg-open")):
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

    def test_web_dir_personalizado_y_host_puerto_80(self):
        from servidor.estaticos import WEB_DIR
        self.assertEqual(self.srv.web_dir, WEB_DIR)

        with tempfile.TemporaryDirectory() as custom_web:
            with open(os.path.join(custom_web, "index.html"), "w", encoding="utf-8") as f:
                f.write("<h1>Custom Web</h1>")
            srv_custom = app.ServidorAsistencia(
                ("127.0.0.1", 0),
                app.ManejadorAsistencia,
                base_dir=self.base_dir,
                web_dir=custom_web,
            )
            t = threading.Thread(target=srv_custom.serve_forever, daemon=True)
            t.start()
            try:
                import http.client
                conn = http.client.HTTPConnection("127.0.0.1", srv_custom.server_address[1], timeout=5)
                conn.request("GET", "/")
                resp = conn.getresponse()
                body = resp.read().decode("utf-8")
                conn.close()
                self.assertEqual(resp.status, 200)
                self.assertIn("Custom Web", body)
            finally:
                srv_custom.shutdown()
                srv_custom.server_close()

        # Simular servidor escuchando en puerto 80: Host sin :80 debe aceptarse
        prev_puerto = self.srv.puerto_real
        self.srv.puerto_real = 80
        try:
            status, _, _ = self._raw_http("GET", "/api/config", {"Host": "localhost"})
            self.assertEqual(status, 200)
        finally:
            self.srv.puerto_real = prev_puerto

