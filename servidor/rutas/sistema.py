"""Endpoints de configuración del sistema, apertura en SO y apagado."""

import os
import threading

import asistencia
from .. import sistema
from ..seguridad import _HttpError, _esta_dentro, _validar_sin_traversal_nombre
from ..sistema import ErrorAbrirSistema, _carpeta_descargas_actual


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
        sistema.abrir_en_sistema(destino_real)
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

    sistema.abrir_en_sistema(destino_real)
    self._enviar_json(200, {"ok": True, "ruta": destino_real})

def _post_apagar(self):
    self._drenar_cuerpo()
    self._enviar_json(200, {"ok": True})
    temporizador = threading.Timer(0.15, self.server.shutdown)
    temporizador.daemon = True
    temporizador.start()
