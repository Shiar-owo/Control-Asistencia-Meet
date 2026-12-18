"""Detección de la carpeta de Descargas y escaneo de informes compatibles."""

import csv
import datetime
import io
import os
import re

from .archivos import (
    _decodificar_texto_csv,
    _detectar_dialecto,
    _indice_encabezado_meet,
    _resolver_columnas,
    extension_informe_soportada,
    leer_filas_archivo,
)
from .rutas import buscar_raw_por_fecha, buscar_reporte_por_fecha
from .texto_fechas import fecha_de_nombre, nombre_dia_semana, norm

def detectar_carpeta_descargas():
    """Detecta la carpeta de descargas vía XDG user-dirs.dirs, ~/Downloads o ~/Descargas."""
    user_dirs = os.path.expanduser("~/.config/user-dirs.dirs")
    home = os.path.expanduser("~")
    if os.path.isfile(user_dirs):
        try:
            with open(user_dirs, encoding="utf-8") as f:
                for linea in f:
                    linea = linea.strip()
                    if not linea or linea.startswith("#"):
                        continue
                    m = re.match(r'^XDG_DOWNLOAD_DIR\s*=\s*"?([^"\n]+)"?$', linea)
                    if m:
                        ruta = m.group(1).replace("${HOME}", home).replace("$HOME", home)
                        ruta = os.path.expanduser(ruta)
                        if os.path.isdir(ruta):
                            return ruta
        except OSError:
            pass

    for candidato in (os.path.join(home, "Downloads"), os.path.join(home, "Descargas")):
        if os.path.isdir(candidato):
            return candidato
    return os.path.join(home, "Downloads")


def _es_informe_meet_compatible(ruta):
    """Comprueba rápidamente las primeras filas (.csv, .xlsx, .xlsm, .ods) para ver si tiene columnas de Meet."""
    try:
        ext = os.path.splitext((ruta or "").strip())[1].lower()
        if ext in (".xlsx", ".xlsm", ".ods"):
            filas = leer_filas_archivo(ruta, max_filas=20)
        else:
            filas = []
            with open(ruta, "rb") as f:
                raw_muestra = f.read(16384)
            muestra = _decodificar_texto_csv(raw_muestra)
            if not muestra.strip():
                return False
            dialecto = _detectar_dialecto(muestra)
            lector = csv.reader(io.StringIO(muestra), dialecto)
            for fila in lector:
                if any(c.strip() for c in fila):
                    filas.append(fila)
                    if len(filas) >= 20:
                        break
        if not filas:
            return False
        return _indice_encabezado_meet(filas) is not None
    except (OSError, UnicodeDecodeError, csv.Error, ValueError):
        return False


_es_csv_meet_compatible = _es_informe_meet_compatible


def escanear_descargas(base_dir=".", downloads_dir=None, limite=None):
    """Lista los informes de Descargas (.csv, .xlsx, .xlsm, .ods) con formato Meet o nombre típico."""
    carpeta = downloads_dir or detectar_carpeta_descargas()
    if not carpeta or not os.path.isdir(carpeta):
        return {"carpeta": carpeta or "", "archivos": []}

    candidatos = []
    try:
        nombres = os.listdir(carpeta)
    except OSError:
        return {"carpeta": carpeta, "archivos": []}

    for nombre in nombres:
        if nombre.startswith(".") or nombre.startswith("~$") or not extension_informe_soportada(nombre):
            continue
        ruta = os.path.join(carpeta, nombre)
        if not os.path.isfile(ruta):
            continue
        try:
            st = os.stat(ruta)
        except OSError:
            continue
        candidatos.append((st.st_mtime, st.st_size, nombre, ruta))

    candidatos.sort(key=lambda item: item[0], reverse=True)

    archivos = []
    for mtime, tamano, nombre, ruta in candidatos:
        fecha = fecha_de_nombre(nombre)
        compatible = _es_informe_meet_compatible(ruta)
        tipico = norm(nombre).startswith(("informe de asistencia", "attendance report"))
        if not compatible and not tipico:
            continue
        ya_procesado = False
        if fecha is not None:
            ya_procesado = (
                buscar_raw_por_fecha(fecha, base_dir=base_dir) is not None
                or buscar_reporte_por_fecha(fecha, base_dir=base_dir) is not None
            )
        archivos.append({
            "nombre": nombre,
            "fecha_detectada": f"{fecha:%d-%m-%Y}" if fecha else None,
            "dia_semana_detectado": nombre_dia_semana(fecha) if fecha else None,
            "modificado": datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S"),
            "tamano": tamano,
            "ya_procesado": ya_procesado,
        })
        if limite is not None and len(archivos) >= limite:
            break

    return {"carpeta": carpeta, "archivos": archivos}
