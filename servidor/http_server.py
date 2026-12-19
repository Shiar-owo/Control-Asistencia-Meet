"""Servidor HTTP local, despacho de rutas y ciclo de vida del proceso."""

import argparse
import errno
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import signal
import sys
import threading
import urllib.parse
import webbrowser

from . import seguridad
from .estaticos import WEB_DIR, resolver_estatico
from .rutas import RUTAS_DELETE, RUTAS_GET, RUTAS_PATCH, RUTAS_POST, RUTAS_PUT
from .seguridad import (
    _HOSTS_COMODIN,
    _HOSTS_LOCALES,
    _HttpError,
    _host_para_url,
    _separar_host_puerto,
)
from .sistema import ErrorAbrirSistema


class ServidorAsistencia(ThreadingHTTPServer):
    """Servidor HTTP multihilo con configuración de directorios para la app."""

    daemon_threads = True
    # En Windows SO_REUSEADDR permite que varios procesos compartan el puerto; se desactiva.
    allow_reuse_address = os.name != "nt"

    def __init__(self, server_address, RequestHandlerClass, base_dir=".", downloads_dir=None, web_dir=None):
        self.base_dir = os.path.abspath(base_dir)
        self.downloads_dir = os.path.abspath(downloads_dir) if downloads_dir is not None else None
        self.web_dir = os.path.abspath(web_dir) if web_dir is not None else WEB_DIR
        # Serializa las mutaciones de archivos (procesar, reprocesar, edición, lista).
        self.lock = threading.RLock()
        super().__init__(server_address, RequestHandlerClass)
        host_cfg = str(server_address[0]).strip().lower()
        permitidos = set(_HOSTS_LOCALES)
        if host_cfg not in _HOSTS_COMODIN:
            permitidos.add(f"[{host_cfg}]" if ":" in host_cfg else host_cfg)
        self.hosts_permitidos = permitidos
        self.puerto_real = self.server_address[1]



class ManejadorAsistencia(BaseHTTPRequestHandler):
    """Manejador HTTP para archivos estáticos y endpoints JSON de asistencia."""

    def log_message(self, format, *args):
        """Silencia el log de acceso estándar para evitar exponer correos en query strings."""

    def _enviar_bytes(self, status, content_type, contenido):
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(contenido)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            if self.close_connection:
                self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(contenido)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _enviar_json(self, status, payload):
        cuerpo = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._enviar_bytes(status, "application/json; charset=utf-8", cuerpo)

    def _enviar_error_json(self, status, mensaje):
        self._enviar_json(status, {"error": mensaje})

    def _validar_content_type_json(self):
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            self.close_connection = True
            raise _HttpError(415, "Content-Type debe ser application/json.")

    def _longitud_cuerpo(self):
        """Devuelve Content-Length como entero (None si no viene) validando límites."""
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            return None
        try:
            longitud = int(raw_len)
        except ValueError as exc:
            self.close_connection = True
            raise _HttpError(400, "Encabezado Content-Length inválido.") from exc
        if longitud < 0:
            self.close_connection = True
            raise _HttpError(400, "Encabezado Content-Length inválido.")
        if longitud > seguridad.MAX_BODY_BYTES:
            self.close_connection = True
            raise _HttpError(413, "El cuerpo de la petición excede el límite permitido de 20 MB.")
        return longitud

    def _drenar_cuerpo(self):
        """Descarta el cuerpo de la petición (si es razonable) para no desincronizar keep-alive."""
        try:
            longitud = self._longitud_cuerpo()
        except _HttpError:
            return
        restante = longitud or 0
        while restante > 0:
            trozo = self.rfile.read(min(restante, 65536))
            if not trozo:
                self.close_connection = True
                break
            restante -= len(trozo)

    def _leer_json_body(self, permitir_vacio=False):
        longitud = self._longitud_cuerpo()
        if longitud is None or longitud == 0:
            if permitir_vacio:
                return {}
            raise _HttpError(400, "El cuerpo JSON no puede estar vacío.")
        self._validar_content_type_json()

        datos_bytes = self.rfile.read(longitud)
        if not datos_bytes.strip():
            if permitir_vacio:
                return {}
            raise _HttpError(400, "El cuerpo JSON no puede estar vacío.")

        try:
            datos = json.loads(datos_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise _HttpError(400, "JSON malformado en el cuerpo de la petición.") from exc
        if not isinstance(datos, dict):
            raise _HttpError(400, "El cuerpo JSON debe ser un objeto.")
        return datos

    def _query_params(self):
        parsed = urllib.parse.urlsplit(self.path)
        raw_qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        return {k: v[-1] for k, v in raw_qs.items()}

    def _ejecutar_seguro(self, fn):
        try:
            fn()
        except _HttpError as err:
            self._enviar_error_json(err.status, err.mensaje)
        except ErrorAbrirSistema as err:
            self._enviar_error_json(501, str(err))
        except FileNotFoundError as err:
            self._enviar_error_json(404, str(err))
        except PermissionError:
            if self.command == "GET":
                self._enviar_error_json(
                    409,
                    "No se pudo leer el archivo: permiso denegado o bloqueado por otro programa. Inténtalo de nuevo.",
                )
            else:
                self._enviar_error_json(
                    409,
                    "No se pudo guardar el archivo porque está abierto o bloqueado por otro programa (por ejemplo Excel). Ciérralo e inténtalo de nuevo.",
                )
        except ValueError as err:
            self._enviar_error_json(400, str(err))
        except Exception:
            self._enviar_error_json(500, "Error interno del servidor.")

    def _servir_estatico_resuelto(self, resuelto):
        archivo_real, content_type = resuelto
        with open(archivo_real, "rb") as f:
            self._enviar_bytes(200, content_type, f.read())

    def _servir_estatico(self, ruta):
        resuelto = resolver_estatico(ruta, web_dir=self.server.web_dir)
        if resuelto is None:
            self._enviar_error_json(404, f"Archivo estático no encontrado: {ruta}")
            return
        self._servir_estatico_resuelto(resuelto)

    def _validar_peticion(self, mutante):
        """Valida Host (anti DNS rebinding) y Origin/Referer en métodos mutantes. Devuelve True si procede."""
        try:
            host_hdr = self.headers.get("Host") or ""
            host, puerto = _separar_host_puerto(host_hdr)
            puerto_hdr = 80 if puerto is None else puerto
            if host is None or host not in self.server.hosts_permitidos or puerto_hdr != self.server.puerto_real:
                raise _HttpError(403, "Acceso denegado: cabecera Host no permitida.")
            if mutante:
                origen = self.headers.get("Origin")
                if origen is None:
                    referer = self.headers.get("Referer")
                    origen = referer if referer else None
                if origen is not None:
                    netloc = urllib.parse.urlsplit(origen.strip()).netloc.lower()
                    o_host, o_puerto = _separar_host_puerto(netloc)
                    o_puerto_eff = 80 if o_puerto is None else o_puerto
                    if o_host != host or o_puerto_eff != puerto_hdr:
                        raise _HttpError(403, "Acceso denegado: origen no permitido.")
        except _HttpError as err:
            self.close_connection = True
            self._enviar_error_json(err.status, err.mensaje)
            return False
        return True

    def _despachar(self, tabla, mutante):
        if not self._validar_peticion(mutante):
            return
        ruta = urllib.parse.urlsplit(self.path).path
        if not mutante:
            resuelto = resolver_estatico(ruta, web_dir=self.server.web_dir)
            if resuelto is not None:
                self._ejecutar_seguro(lambda: self._servir_estatico_resuelto(resuelto))
                return
        handler = tabla.get(ruta)
        if handler is None:
            self.close_connection = self.command != "GET" or self.close_connection
            self._enviar_error_json(404, f"Ruta no encontrada: {ruta}")
            return
        self._ejecutar_seguro(lambda: handler(self))

    def do_GET(self):
        self._despachar(RUTAS_GET, False)

    def do_POST(self):
        self._despachar(RUTAS_POST, True)

    def do_PUT(self):
        self._despachar(RUTAS_PUT, True)

    def do_PATCH(self):
        self._despachar(RUTAS_PATCH, True)

    def do_DELETE(self):
        self._despachar(RUTAS_DELETE, True)


def crear_servidor(host="127.0.0.1", puerto=8000, base_dir=".", downloads_dir=None):
    """Crea y devuelve una instancia configurada de ServidorAsistencia."""
    return ServidorAsistencia(
        (host, puerto),
        ManejadorAsistencia,
        base_dir=base_dir,
        downloads_dir=downloads_dir,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description="Servidor web local para control de asistencia en Google Meet.")
    parser.add_argument("--host", default="127.0.0.1", help="Dirección local de escucha (por defecto 127.0.0.1)")
    parser.add_argument("--puerto", type=int, default=8000, help="Puerto HTTP (por defecto 8000)")
    parser.add_argument("--no-browser", action="store_true", help="No abrir automáticamente el navegador")
    parser.add_argument("--base-dir", default=".", help="Directorio raíz con lista.csv, raw/ y reportes/")
    parser.add_argument("--downloads-dir", default=None, help="Carpeta de descargas personalizada")
    args = parser.parse_args(argv)

    try:
        servidor = crear_servidor(
            host=args.host,
            puerto=args.puerto,
            base_dir=args.base_dir,
            downloads_dir=args.downloads_dir,
        )
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE:
            print(
                f"El puerto {args.puerto} en {args.host} ya está en uso. "
                f"Es probable que el servidor ya esté corriendo en http://{args.host}:{args.puerto}",
                file=sys.stderr,
            )
            sys.exit(1)
        raise

    puerto_real = servidor.server_address[1]
    url = f"http://{_host_para_url(args.host)}:{puerto_real}"
    print(f"Control de Asistencia — Google Meet disponible en {url} (Ctrl+C para detener)", flush=True)

    if not args.no_browser:
        temporizador = threading.Timer(0.3, lambda: webbrowser.open(url))
        temporizador.daemon = True
        temporizador.start()

    es_hilo_principal = threading.current_thread() is threading.main_thread()
    prev_sigterm = None
    if es_hilo_principal and hasattr(signal, "SIGTERM"):
        def _apagar_por_senal(_signum, _frame):
            t = threading.Thread(target=servidor.shutdown, daemon=True)
            t.start()

        prev_sigterm = signal.signal(signal.SIGTERM, _apagar_por_senal)

    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if es_hilo_principal and prev_sigterm is not None and hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, prev_sigterm)
        servidor.server_close()
