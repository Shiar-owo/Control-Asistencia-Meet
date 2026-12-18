"""Utilidades de seguridad HTTP, validación de cabeceras, límites y parsing seguro."""

import base64
import binascii
import os
import re

MAX_BODY_BYTES = 20 * 1024 * 1024  # 20 MB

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


class _HttpError(Exception):
    """Error controlado con código HTTP y mensaje en español."""

    def __init__(self, status, mensaje):
        super().__init__(mensaje)
        self.status = status
        self.mensaje = mensaje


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


def _validar_sin_traversal_nombre(texto):
    """Rechaza cadenas con separadores o '..' antes de resolver fechas o rutas."""
    if "/" in texto or "\\" in texto or ".." in texto:
        raise _HttpError(403, "Acceso denegado: ruta inválida.")
