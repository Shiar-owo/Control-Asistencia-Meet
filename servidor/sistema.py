"""Integración con el sistema operativo para abrir archivos/carpetas y rutas de Descargas."""

import os
import platform
import subprocess

import asistencia

class ErrorAbrirSistema(Exception):
    """No fue posible abrir un archivo o carpeta con el programa del sistema."""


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


def _carpeta_descargas_actual(server):
    return server.downloads_dir or asistencia.detectar_carpeta_descargas()
