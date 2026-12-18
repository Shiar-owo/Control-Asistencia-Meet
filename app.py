#!/usr/bin/env python3
"""
Servidor HTTP local para la aplicación web de control de asistencia de reuniones de Google Meet.

Expone los archivos estáticos de `web/` y una API JSON sobre `asistencia.py`
utilizando únicamente la biblioteca estándar de Python.
"""
import argparse
import base64
import binascii
import errno
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import platform
import re
import signal
import subprocess
import sys
import threading
import urllib.parse
import webbrowser

import asistencia

MAX_BODY_BYTES = 20 * 1024 * 1024  # 20 MB

_ESTATICOS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/logo.svg": ("logo.svg", "image/svg+xml; charset=utf-8"),
    "/favicon.png": ("favicon.png", "image/png"),
    "/favicon.ico": ("favicon.ico", "image/x-icon"),
}

_DATA_URL_PREFIX_RE = re.compile(r"^data:[^;]*;base64,", re.IGNORECASE)

_HOSTS_LOCALES = ("127.0.0.1", "localhost", "[::1]")
_HOSTS_COMODIN = ("0.0.0.0", "::", "")


def _separar_host_puerto(valor):
    """Separa 'host:puerto' (admite IPv6 entre corchetes). Devuelve (host_minusculas, puerto|None)."""
    valor = (valor or "").strip().lower()
    if valor.startswith("["):
        fin = valor.find("]")
        if fin == -1:
            return None, None
        host = valor[:fin + 1]
        resto = valor[fin + 1:]
        if not resto:
            return host, None
        if not resto.startswith(":"):
            return None, None
        puerto = resto[1:]
    elif ":" in valor:
        host, _, puerto = valor.partition(":")
    else:
        return valor, None
    if not puerto.isdigit():
        return None, None
    return host, int(puerto)


def _host_para_url(host):
    """Devuelve el host apto para URL local (0.0.0.0 -> 127.0.0.1, :: -> [::1], IPv6 con corchetes)."""
    if host in ("0.0.0.0", ""):
        return "127.0.0.1"
    if host == "::":
        return "[::1]"
    if ":" in host and not host.startswith("["):
        return f"[{host}]"
    return host


class ErrorAbrirSistema(Exception):
    """No fue posible abrir un archivo o carpeta con el programa del sistema."""


class _HttpError(Exception):
    """Error controlado con código HTTP y mensaje en español."""

    def __init__(self, status, mensaje):
        super().__init__(mensaje)
        self.status = status
        self.mensaje = mensaje


class ServidorAsistencia(ThreadingHTTPServer):
    """Servidor HTTP multihilo con configuración de directorios para la app."""

    daemon_threads = True
    # En Windows SO_REUSEADDR permite que varios procesos compartan el puerto; se desactiva.
    allow_reuse_address = os.name != "nt"

    def __init__(self, server_address, RequestHandlerClass, base_dir=".", downloads_dir=None, web_dir=None):
        self.base_dir = os.path.abspath(base_dir)
        self.downloads_dir = os.path.abspath(downloads_dir) if downloads_dir is not None else None
        self.web_dir = web_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
        # Serializa las mutaciones de archivos (procesar, reprocesar, edición, lista).
        self.lock = threading.RLock()
        super().__init__(server_address, RequestHandlerClass)
        host_cfg = str(server_address[0]).strip().lower()
        permitidos = set(_HOSTS_LOCALES)
        if host_cfg not in _HOSTS_COMODIN:
            permitidos.add(f"[{host_cfg}]" if ":" in host_cfg else host_cfg)
        self.hosts_permitidos = permitidos
        self.puerto_real = self.server_address[1]


def abrir_en_sistema(ruta):
    """Abre un archivo o carpeta en el sistema operativo sin bloquear el hilo actual."""
    sistema = platform.system()
    if sistema == "Windows":
        try:
            os.startfile(ruta)
        except OSError as exc:
            raise ErrorAbrirSistema("No se pudo abrir el archivo con el programa predeterminado de Windows.") from exc
        return
    comando = "open" if sistema == "Darwin" else "xdg-open"
    kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name != "nt":
        kwargs["start_new_session"] = True
    try:
        subprocess.Popen([comando, ruta], **kwargs)
    except FileNotFoundError as exc:
        raise ErrorAbrirSistema(
            f"No se encontró '{comando}' en el sistema; abre el archivo manualmente desde su carpeta."
        ) from exc
    except OSError as exc:
        raise ErrorAbrirSistema(f"No se pudo ejecutar '{comando}' para abrir el archivo.") from exc


def _esta_dentro(base_real, destino_real, estricto=True):
    """Comprueba que destino_real resida dentro de base_real sin escape por traversal o symlinks."""
    try:
        comun = os.path.commonpath([base_real, destino_real])
    except ValueError:
        return False
    if comun != base_real:
        return False
    if estricto and destino_real == base_real:
        return False
    return True


def _parse_int(valor, nombre, minimo=None, default=None):
    """Convierte valor a int validando que no sea booleano y cumpla el mínimo."""
    if valor is None or valor == "":
        return default
    if isinstance(valor, bool):
        raise _HttpError(400, f"El parámetro '{nombre}' debe ser un número entero.")
    if isinstance(valor, float):
        if not valor.is_integer():
            raise _HttpError(400, f"El parámetro '{nombre}' debe ser un número entero.")
        valor = int(valor)
    try:
        numero = int(valor)
    except (TypeError, ValueError) as exc:
        raise _HttpError(400, f"El parámetro '{nombre}' debe ser un número entero.") from exc
    if minimo is not None and numero < minimo:
        raise _HttpError(400, f"El parámetro '{nombre}' debe ser mayor o igual a {minimo}.")
    return numero


def _decodificar_base64(contenido_b64):
    """Decodifica contenido base64 (opcionalmente con prefijo data URL) a bytes."""
    if not isinstance(contenido_b64, str):
        raise _HttpError(400, "El campo 'contenido_b64' debe ser una cadena.")
    limpio = _DATA_URL_PREFIX_RE.sub("", contenido_b64.strip(), count=1)
    try:
        return base64.b64decode(limpio, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise _HttpError(400, "Contenido base64 inválido.") from exc


def _carpeta_descargas_actual(server):
    return server.downloads_dir or asistencia.detectar_carpeta_descargas()


def _validar_sin_traversal_nombre(texto):
    """Rechaza cadenas con separadores o '..' antes de resolver fechas o rutas."""
    if "/" in texto or "\\" in texto or ".." in texto:
        raise _HttpError(403, "Acceso denegado: ruta inválida.")


class ManejadorAsistencia(BaseHTTPRequestHandler):
    """Manejador HTTP para archivos estáticos y endpoints JSON de asistencia."""

    protocol_version = "HTTP/1.1"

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
        if longitud > MAX_BODY_BYTES:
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

    def _servir_estatico(self, ruta_url):
        nombre, mime = _ESTATICOS[ruta_url]
        ruta_archivo = os.path.realpath(os.path.join(self.server.web_dir, nombre))
        web_real = os.path.realpath(self.server.web_dir)
        if not _esta_dentro(web_real, ruta_archivo, estricto=True) or not os.path.isfile(ruta_archivo):
            self._enviar_error_json(404, f"Archivo estático '{nombre}' no encontrado.")
            return
        with open(ruta_archivo, "rb") as f:
            self._enviar_bytes(200, mime, f.read())

    def _validar_peticion(self, mutante):
        """Valida Host (anti DNS rebinding) y Origin/Referer en métodos mutantes. Devuelve True si procede."""
        try:
            host_hdr = self.headers.get("Host") or ""
            host, puerto = _separar_host_puerto(host_hdr)
            if host is None or host not in self.server.hosts_permitidos or puerto != self.server.puerto_real:
                raise _HttpError(403, "Acceso denegado: cabecera Host no permitida.")
            if mutante:
                origen = self.headers.get("Origin")
                if origen is None:
                    referer = self.headers.get("Referer")
                    origen = referer if referer else None
                if origen is not None:
                    netloc = urllib.parse.urlsplit(origen.strip()).netloc.lower()
                    if netloc != host_hdr.strip().lower():
                        raise _HttpError(403, "Acceso denegado: origen no permitido.")
        except _HttpError as err:
            self.close_connection = True
            self._enviar_error_json(err.status, err.mensaje)
            return False
        return True

    # --- Despacho HTTP ---

    def do_GET(self):
        if not self._validar_peticion(False):
            return
        ruta = urllib.parse.urlsplit(self.path).path
        if ruta in _ESTATICOS:
            self._ejecutar_seguro(lambda: self._servir_estatico(ruta))
            return

        rutas_get = {
            "/api/config": self._get_config,
            "/api/descargas": self._get_descargas,
            "/api/dias": self._get_dias,
            "/api/reporte": self._get_reporte,
            "/api/estudiantes": self._get_estudiantes,
            "/api/estudiante": self._get_estudiante,
            "/api/matriz": self._get_matriz,
            "/api/lista": self._get_lista,
        }
        handler = rutas_get.get(ruta)
        if handler is None:
            self.close_connection = self.command != "GET" or self.close_connection
            self._enviar_error_json(404, f"Ruta no encontrada: {ruta}")
            return
        self._ejecutar_seguro(handler)

    def do_POST(self):
        if not self._validar_peticion(True):
            return
        ruta = urllib.parse.urlsplit(self.path).path
        rutas_post = {
            "/api/procesar": self._post_procesar,
            "/api/reprocesar": self._post_reprocesar,
            "/api/reprocesar/lote": self._post_reprocesar_lote,
            "/api/consolidado/abrir": self._post_consolidado_abrir,
            "/api/lista": self._post_lista,
            "/api/lista/previsualizar": self._post_lista_previsualizar,
            "/api/lista/importar": self._post_lista_importar,
            "/api/abrir": self._post_abrir,
            "/api/apagar": self._post_apagar,
        }
        handler = rutas_post.get(ruta)
        if handler is None:
            self.close_connection = self.command != "GET" or self.close_connection
            self._enviar_error_json(404, f"Ruta no encontrada: {ruta}")
            return
        self._ejecutar_seguro(handler)

    def do_PUT(self):
        if not self._validar_peticion(True):
            return
        ruta = urllib.parse.urlsplit(self.path).path
        if ruta == "/api/lista":
            self._ejecutar_seguro(self._put_lista)
            return
        self.close_connection = self.command != "GET" or self.close_connection
        self._enviar_error_json(404, f"Ruta no encontrada: {ruta}")

    def do_PATCH(self):
        if not self._validar_peticion(True):
            return
        ruta = urllib.parse.urlsplit(self.path).path
        if ruta == "/api/reporte/registro":
            self._ejecutar_seguro(self._patch_reporte_registro)
            return
        self.close_connection = self.command != "GET" or self.close_connection
        self._enviar_error_json(404, f"Ruta no encontrada: {ruta}")

    def do_DELETE(self):
        if not self._validar_peticion(True):
            return
        ruta = urllib.parse.urlsplit(self.path).path
        if ruta == "/api/lista":
            self._ejecutar_seguro(self._delete_lista)
            return
        self.close_connection = self.command != "GET" or self.close_connection
        self._enviar_error_json(404, f"Ruta no encontrada: {ruta}")

    # --- Handlers GET ---

    def _get_config(self):
        try:
            asistencia.ruta_lista(base_dir=self.server.base_dir)
            lista_existe = True
        except FileNotFoundError:
            lista_existe = False

        self._enviar_json(200, {
            "minimo_defecto": asistencia.MINUTOS_MINIMOS,
            "margen_casi_defecto": asistencia.MARGEN_CASI_MINUTOS,
            "carpeta_descargas": _carpeta_descargas_actual(self.server),
            "lista_existe": lista_existe,
        })

    def _get_descargas(self):
        res = asistencia.escanear_descargas(
            base_dir=self.server.base_dir,
            downloads_dir=self.server.downloads_dir,
        )
        self._enviar_json(200, res)

    def _get_dias(self):
        dias = asistencia.listar_dias(base_dir=self.server.base_dir)
        raws = asistencia.listar_raws(base_dir=self.server.base_dir)
        self._enviar_json(200, {"dias": dias, "raws": raws})

    def _get_reporte(self):
        params = self._query_params()
        fecha = (params.get("fecha") or "").strip()
        if not fecha:
            raise _HttpError(400, "Debe especificar el parámetro 'fecha'.")
        estado = params.get("estado") or None
        q = params.get("q") or None
        margen_casi = _parse_int(
            params.get("margen_casi"),
            "margen_casi",
            minimo=0,
            default=asistencia.MARGEN_CASI_MINUTOS,
        )
        minimo_ref = _parse_int(
            params.get("minimo_ref"),
            "minimo_ref",
            minimo=1,
            default=asistencia.MINUTOS_MINIMOS,
        )
        res = asistencia.obtener_reporte(
            fecha,
            estado=estado,
            q=q,
            margen_casi=margen_casi,
            minimo_ref=minimo_ref,
            base_dir=self.server.base_dir,
        )
        self._enviar_json(200, res)

    def _get_estudiantes(self):
        params = self._query_params()
        q = params.get("q") or None
        desde = params.get("desde") or None
        hasta = params.get("hasta") or None
        min_faltas = _parse_int(params.get("min_faltas"), "min_faltas", minimo=0, default=None)
        min_consecutivas = _parse_int(
            params.get("min_consecutivas"),
            "min_consecutivas",
            minimo=0,
            default=None,
        )
        res = asistencia.consultar_estudiantes(
            q=q,
            desde=desde,
            hasta=hasta,
            min_faltas=min_faltas,
            min_consecutivas=min_consecutivas,
            base_dir=self.server.base_dir,
        )
        self._enviar_json(200, res)

    def _get_estudiante(self):
        params = self._query_params()
        correo = (params.get("correo") or "").strip()
        if not correo:
            raise _HttpError(400, "Debe especificar el parámetro 'correo'.")
        desde = params.get("desde") or None
        hasta = params.get("hasta") or None
        try:
            res = asistencia.historial_estudiante(
                correo,
                desde=desde,
                hasta=hasta,
                base_dir=self.server.base_dir,
            )
        except ValueError as exc:
            if "No se encontró" in str(exc):
                raise _HttpError(404, str(exc)) from exc
            raise
        self._enviar_json(200, res)

    def _get_matriz(self):
        params = self._query_params()
        res = asistencia.obtener_matriz(
            desde=params.get("desde") or None,
            hasta=params.get("hasta") or None,
            q=params.get("q") or None,
            base_dir=self.server.base_dir,
        )
        self._enviar_json(200, res)

    def _get_lista(self):
        params = self._query_params()
        try:
            participantes = asistencia.listar_participantes(
                q=params.get("q") or None,
                base_dir=self.server.base_dir,
            )
            lista_existe = True
        except FileNotFoundError:
            participantes = []
            lista_existe = False
        self._enviar_json(200, {"participantes": participantes, "lista_existe": lista_existe})

    # --- Handlers POST / PUT / PATCH / DELETE ---

    def _preparar_lote_procesar(self, datos):
        """Valida la entrada de /api/procesar y devuelve lista de (nombre, bytes, fecha_str)."""
        tiene_archivos = "archivos" in datos and datos["archivos"] is not None
        tiene_descargas = "desde_descargas" in datos and datos["desde_descargas"] is not None

        if not tiene_archivos and not tiene_descargas:
            raise _HttpError(400, "Debe enviar 'archivos' o 'desde_descargas'.")

        lote = []
        if tiene_archivos:
            archivos = datos["archivos"]
            if not isinstance(archivos, list):
                raise _HttpError(400, "El campo 'archivos' debe ser una lista.")
            for item in archivos:
                if not isinstance(item, dict):
                    raise _HttpError(400, "Cada elemento de 'archivos' debe ser un objeto.")
                nombre = item.get("nombre")
                if not isinstance(nombre, str) or not nombre.strip():
                    raise _HttpError(400, "Cada archivo debe incluir un 'nombre' válido.")
                contenido = _decodificar_base64(item.get("contenido_b64"))
                fecha_str = item.get("fecha")
                if fecha_str is not None and not isinstance(fecha_str, str):
                    raise _HttpError(400, "El campo 'fecha' debe ser una cadena o null.")
                lote.append((nombre, contenido, fecha_str))
            return lote

        desde_descargas = datos["desde_descargas"]
        if not isinstance(desde_descargas, list):
            raise _HttpError(400, "El campo 'desde_descargas' debe ser una lista.")
        fechas_manuales = datos.get("fechas_manuales")
        if fechas_manuales is None:
            fechas_manuales = {}
        if not isinstance(fechas_manuales, dict):
            raise _HttpError(400, "El campo 'fechas_manuales' debe ser un objeto.")

        carpeta_descargas = _carpeta_descargas_actual(self.server)
        downloads_real = os.path.realpath(carpeta_descargas)

        rutas_validadas = []
        total_bytes = 0
        for nombre in desde_descargas:
            if not isinstance(nombre, str) or not nombre.strip():
                raise _HttpError(400, "Cada nombre en 'desde_descargas' debe ser una cadena válida.")
            _validar_sin_traversal_nombre(nombre)
            candidato_real = os.path.realpath(os.path.join(downloads_real, nombre))
            if not _esta_dentro(downloads_real, candidato_real, estricto=True):
                raise _HttpError(403, f"Acceso denegado: '{nombre}' está fuera de la carpeta de descargas.")
            if not asistencia.extension_informe_soportada(nombre):
                if nombre.lower().endswith(".xls"):
                    raise _HttpError(
                        400,
                        f"El formato .xls de '{nombre}' no es compatible; guárdalo como .xlsx, .ods o .csv.",
                    )
                raise _HttpError(400, f"Solo se admiten archivos .csv, .xlsx, .xlsm u .ods: '{nombre}'.")
            if not os.path.isfile(candidato_real):
                raise _HttpError(404, f"No se encontró '{nombre}' en la carpeta de descargas.")
            tamano = os.path.getsize(candidato_real)
            total_bytes += tamano
            if tamano > MAX_BODY_BYTES or total_bytes > MAX_BODY_BYTES:
                self.close_connection = True
                raise _HttpError(413, f"'{nombre}' excede el límite permitido de 20 MB.")
            fecha_str = fechas_manuales.get(nombre)
            if fecha_str is not None and not isinstance(fecha_str, str):
                raise _HttpError(400, f"La fecha manual de '{nombre}' debe ser una cadena.")
            rutas_validadas.append((nombre, candidato_real, fecha_str))

        for nombre, ruta_real, fecha_str in rutas_validadas:
            with open(ruta_real, "rb") as f:
                lote.append((nombre, f.read(), fecha_str))
        return lote

    def _post_procesar(self):
        datos = self._leer_json_body()
        minimo = _parse_int(datos.get("minimo"), "minimo", minimo=1, default=asistencia.MINUTOS_MINIMOS)
        sobrescribir_raw = datos.get("sobrescribir", False)
        if not isinstance(sobrescribir_raw, bool):
            raise _HttpError(400, "El campo 'sobrescribir' debe ser booleano.")
        sobrescribir = sobrescribir_raw

        with self.server.lock:
            self._procesar_lote(datos, minimo, sobrescribir)

    def _procesar_lote(self, datos, minimo, sobrescribir):
        lote = self._preparar_lote_procesar(datos)
        resultados = []

        for nombre, contenido_bytes, fecha_str in lote:
            try:
                res = asistencia.ingestar_informe(
                    nombre,
                    contenido_bytes,
                    minimo=minimo,
                    fecha_str=fecha_str,
                    sobrescribir=sobrescribir,
                    base_dir=self.server.base_dir,
                )
            except ValueError as exc:
                if str(exc) == "NO_DATE":
                    resultados.append({
                        "nombre": nombre,
                        "ok": False,
                        "error_codigo": "NO_DATE",
                        "error": "No se detectó fecha en el nombre del archivo",
                    })
                else:
                    resultados.append({
                        "nombre": nombre,
                        "ok": False,
                        "error": str(exc),
                    })
                continue

            if res.get("conflicto"):
                resultados.append({
                    "nombre": nombre,
                    "ok": False,
                    "conflicto": True,
                    "fecha": res["fecha"],
                    "dia_semana": res["dia_semana"],
                    "archivo": res["archivo"],
                    "raw_existe": res["raw_existe"],
                    "reporte_existe": res["reporte_existe"],
                })
            else:
                resultados.append({
                    "nombre": nombre,
                    "ok": True,
                    "conflicto": False,
                    "fecha": res["fecha"],
                    "dia_semana": res["dia_semana"],
                    "archivo": res["archivo"],
                    "minimo_considerado": res["minimo_considerado"],
                    "minimo_considerado_fmt": res["minimo_considerado_fmt"],
                    "minimo_estimado": res["minimo_estimado"],
                    "resumen": res["resumen"],
                    "registros": res["registros"],
                    "fuera_de_lista": res["fuera_de_lista"],
                })

        self._enviar_json(200, {"resultados": resultados})

    def _post_reprocesar(self):
        datos = self._leer_json_body()
        fecha = datos.get("fecha")
        if not isinstance(fecha, str) or not fecha.strip():
            raise _HttpError(400, "Debe especificar 'fecha' en formato DD-MM-YYYY.")
        minimo = _parse_int(datos.get("minimo"), "minimo", minimo=1, default=asistencia.MINUTOS_MINIMOS)
        with self.server.lock:
            res = asistencia.reprocesar_dia(fecha, minimo=minimo, base_dir=self.server.base_dir)
        self._enviar_json(200, res)

    def _post_reprocesar_lote(self):
        datos = self._leer_json_body()
        modo = datos.get("modo", "todos")
        if not isinstance(modo, str) or modo.strip().lower() not in ("todos", "rango"):
            raise _HttpError(400, "El campo 'modo' debe ser 'todos' o 'rango'.")
        modo_norm = modo.strip().lower()
        minimo = _parse_int(datos.get("minimo"), "minimo", minimo=1, default=asistencia.MINUTOS_MINIMOS)

        desde = datos.get("desde")
        hasta = datos.get("hasta")
        if desde is not None and not isinstance(desde, str):
            raise _HttpError(400, "El campo 'desde' debe ser una cadena o null.")
        if hasta is not None and not isinstance(hasta, str):
            raise _HttpError(400, "El campo 'hasta' debe ser una cadena o null.")
        desde = (desde or "").strip() or None
        hasta = (hasta or "").strip() or None

        if modo_norm == "rango":
            if desde is None and hasta is None:
                raise _HttpError(400, "Debe especificar al menos 'desde' o 'hasta' para reprocesar por rango.")
        else:
            desde = None
            hasta = None

        with self.server.lock:
            res = asistencia.reprocesar_dias(
                minimo=minimo,
                desde=desde,
                hasta=hasta,
                base_dir=self.server.base_dir,
            )
        self._enviar_json(200, res)

    def _patch_reporte_registro(self):
        datos = self._leer_json_body()
        fecha = datos.get("fecha")
        correo = datos.get("correo")
        estado = datos.get("estado")
        observacion = datos.get("observacion", "")

        if not isinstance(fecha, str) or not fecha.strip():
            raise _HttpError(400, "Debe especificar 'fecha'.")
        if not isinstance(correo, str) or not correo.strip():
            raise _HttpError(400, "Debe especificar 'correo'.")
        if not isinstance(estado, str) or not estado.strip():
            raise _HttpError(400, "Debe especificar 'estado'.")
        if observacion is not None and not isinstance(observacion, str):
            raise _HttpError(400, "El campo 'observacion' debe ser una cadena.")

        try:
            with self.server.lock:
                reg = asistencia.actualizar_registro(
                    fecha,
                    correo,
                    estado,
                    observacion or "",
                    base_dir=self.server.base_dir,
                )
        except ValueError as exc:
            if "No se encontró" in str(exc):
                raise _HttpError(404, str(exc)) from exc
            raise
        self._enviar_json(200, {"ok": True, "registro": reg})

    def _post_consolidado_abrir(self):
        datos = self._leer_json_body(permitir_vacio=True)
        desde = datos.get("desde")
        hasta = datos.get("hasta")
        if desde is not None and not isinstance(desde, str):
            raise _HttpError(400, "El campo 'desde' debe ser una cadena o null.")
        if hasta is not None and not isinstance(hasta, str):
            raise _HttpError(400, "El campo 'hasta' debe ser una cadena o null.")
        desde = desde or None
        hasta = hasta or None
        with self.server.lock:
            ruta = asistencia.exportar_consolidado(desde=desde, hasta=hasta, base_dir=self.server.base_dir)
        ruta_real = os.path.realpath(ruta)
        base_real = os.path.realpath(self.server.base_dir)
        if not _esta_dentro(base_real, ruta_real, estricto=True):
            raise _HttpError(403, "Acceso denegado: el consolidado está fuera del directorio base.")
        abrir_en_sistema(ruta_real)
        self._enviar_json(200, {
            "ok": True,
            "archivo": os.path.basename(ruta_real),
            "ruta": ruta_real,
        })

    def _campo_str_opcional(self, datos, campo):
        val = datos.get(campo)
        if val is None:
            return ""
        if not isinstance(val, str):
            raise _HttpError(400, f"El campo '{campo}' debe ser una cadena.")
        return val

    def _post_lista(self):
        datos = self._leer_json_body()
        apellidos = self._campo_str_opcional(datos, "apellidos")
        nombres = self._campo_str_opcional(datos, "nombres")
        correo = self._campo_str_opcional(datos, "correo")
        try:
            with self.server.lock:
                participante = asistencia.agregar_participante(
                    apellidos,
                    nombres,
                    correo,
                    base_dir=self.server.base_dir,
                )
        except ValueError as exc:
            if "Ya existe" in str(exc):
                raise _HttpError(409, str(exc)) from exc
            raise
        self._enviar_json(201, {"ok": True, "participante": participante})

    def _post_lista_previsualizar(self):
        datos = self._leer_json_body()
        contenido = _decodificar_base64(datos.get("contenido_b64"))
        modo_raw = datos.get("modo", "combinar")
        if not isinstance(modo_raw, str):
            raise _HttpError(400, "El campo 'modo' debe ser una cadena.")
        res = asistencia.previsualizar_importar_lista_csv(
            contenido,
            modo=modo_raw,
            base_dir=self.server.base_dir,
        )
        self._enviar_json(200, res)

    def _post_lista_importar(self):
        datos = self._leer_json_body()
        contenido = _decodificar_base64(datos.get("contenido_b64"))
        modo_raw = datos.get("modo", "reemplazar")
        if not isinstance(modo_raw, str):
            raise _HttpError(400, "El campo 'modo' debe ser una cadena.")
        with self.server.lock:
            res = asistencia.importar_lista_csv(
                contenido,
                modo=modo_raw,
                base_dir=self.server.base_dir,
            )
        self._enviar_json(200, res)

    def _put_lista(self):
        datos = self._leer_json_body()
        correo_original = self._campo_str_opcional(datos, "correo_original")
        apellidos = self._campo_str_opcional(datos, "apellidos")
        nombres = self._campo_str_opcional(datos, "nombres")
        correo = self._campo_str_opcional(datos, "correo")
        activo = datos.get("activo")
        if activo is not None and not isinstance(activo, bool):
            raise _HttpError(400, "El campo 'activo' debe ser booleano.")
        try:
            with self.server.lock:
                participante = asistencia.editar_participante(
                    correo_original,
                    apellidos,
                    nombres,
                    correo,
                    base_dir=self.server.base_dir,
                    activo=activo,
                )
        except ValueError as exc:
            msg = str(exc)
            if "Ya existe" in msg:
                raise _HttpError(409, msg) from exc
            if "No se encontró" in msg:
                raise _HttpError(404, msg) from exc
            raise
        self._enviar_json(200, {"ok": True, "participante": participante})

    def _delete_lista(self):
        params = self._query_params()
        datos = self._leer_json_body(permitir_vacio=True)
        if "correo" in datos and datos["correo"] is not None:
            correo = self._campo_str_opcional(datos, "correo")
        else:
            correo = params.get("correo") or ""
        try:
            with self.server.lock:
                asistencia.eliminar_participante(correo, base_dir=self.server.base_dir)
        except ValueError as exc:
            if "No se encontró" in str(exc):
                raise _HttpError(404, str(exc)) from exc
            raise
        self._enviar_json(200, {"ok": True})

    def _post_abrir(self):
        datos = self._leer_json_body()
        tipo = datos.get("tipo")
        fecha = datos.get("fecha")

        base_real = os.path.realpath(self.server.base_dir)
        carpetas = {
            "carpeta_reportes": "reportes",
            "carpeta_raw": "raw",
        }
        if tipo in carpetas:
            sub = carpetas[tipo]
            destino_sin_crear = os.path.join(base_real, sub)
            # Validar antes si existe un symlink que apunte fuera de base_dir.
            if os.path.lexists(destino_sin_crear):
                destino_real = os.path.realpath(destino_sin_crear)
                if not _esta_dentro(base_real, destino_real, estricto=True):
                    raise _HttpError(403, f"Acceso denegado: la carpeta '{sub}' apunta fuera del directorio base.")
            os.makedirs(destino_sin_crear, exist_ok=True)
            destino_real = os.path.realpath(destino_sin_crear)
            if not _esta_dentro(base_real, destino_real, estricto=True):
                raise _HttpError(403, f"Acceso denegado: la carpeta '{sub}' está fuera del directorio base.")
            abrir_en_sistema(destino_real)
            self._enviar_json(200, {"ok": True, "ruta": destino_real})
            return

        if tipo not in ("reporte", "raw"):
            raise _HttpError(400, "Tipo inválido. Use 'reporte', 'raw', 'carpeta_reportes' o 'carpeta_raw'.")

        if not isinstance(fecha, str) or not fecha.strip():
            raise _HttpError(400, "Debe especificar la fecha del archivo a abrir.")
        _validar_sin_traversal_nombre(fecha)

        fecha_obj = asistencia.parse_fecha_str(fecha)
        if tipo == "reporte":
            sub = "reportes"
            ruta_encontrada = asistencia.buscar_reporte_por_fecha(fecha_obj, base_dir=self.server.base_dir)
        else:
            sub = "raw"
            ruta_encontrada = asistencia.buscar_raw_por_fecha(fecha_obj, base_dir=self.server.base_dir)

        if not ruta_encontrada:
            raise _HttpError(404, f"No existe archivo {tipo} para la fecha {fecha_obj:%d-%m-%Y}.")

        carpeta_real = os.path.realpath(os.path.join(base_real, sub))
        destino_real = os.path.realpath(ruta_encontrada)
        if not _esta_dentro(base_real, carpeta_real, estricto=True) or not _esta_dentro(carpeta_real, destino_real, estricto=True):
            raise _HttpError(403, f"Acceso denegado: el archivo está fuera de '{sub}/'.")

        abrir_en_sistema(destino_real)
        self._enviar_json(200, {"ok": True, "ruta": destino_real})

    def _post_apagar(self):
        self._drenar_cuerpo()
        self._enviar_json(200, {"ok": True})
        temporizador = threading.Timer(0.15, self.server.shutdown)
        temporizador.daemon = True
        temporizador.start()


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


if __name__ == "__main__":
    main()
