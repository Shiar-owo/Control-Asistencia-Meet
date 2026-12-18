"""Resolución y validación segura de archivos estáticos dentro de web/."""

import os

from .seguridad import _esta_dentro

WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")

EXTENSIONES_ESTATICAS = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml; charset=utf-8",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


def resolver_estatico(ruta_url, web_dir=WEB_DIR):
    """Resuelve una ruta URL a (ruta_real, content_type) dentro de web_dir o devuelve None."""
    if not isinstance(ruta_url, str):
        return None
    if ruta_url == "/":
        segmentos = ["index.html"]
    else:
        rel = ruta_url.lstrip("/")
        if not rel or "\\" in rel or "\x00" in rel:
            return None
        segmentos = rel.split("/")
        if any(seg in ("", ".", "..") or seg.startswith(".") for seg in segmentos):
            return None

    ext = os.path.splitext(segmentos[-1])[1].lower()
    content_type = EXTENSIONES_ESTATICAS.get(ext)
    if content_type is None:
        return None

    web_real = os.path.realpath(web_dir)
    destino_real = os.path.realpath(os.path.join(web_real, *segmentos))
    if not _esta_dentro(web_real, destino_real, estricto=True):
        return None
    if not os.path.isfile(destino_real):
        return None
    return destino_real, content_type
