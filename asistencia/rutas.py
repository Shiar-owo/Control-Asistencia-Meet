"""Resolución de rutas e indexación determinista de archivos por fecha."""

import datetime
import os
import re

from .texto_fechas import fecha_de_nombre, nombre_archivo_fecha, parse_fecha_str

def ruta_lista(base_dir="."):
    """Busca lista.csv en base_dir o en base_dir/raw/."""
    for candidato in (os.path.join(base_dir, "lista.csv"), os.path.join(base_dir, "raw", "lista.csv")):
        if os.path.isfile(candidato):
            return candidato
    raise FileNotFoundError(
        f"No se encontró 'lista.csv' en '{base_dir}' ni en '{os.path.join(base_dir, 'raw')}'."
    )


def ruta_entrada(nombre, base_dir="."):
    """Busca un archivo de entrada en raw/, raw/<nombre>.csv, base_dir/ o ruta absoluta."""
    if os.path.isabs(nombre) and os.path.isfile(nombre):
        return nombre
    raw_dir = os.path.join(base_dir, "raw")
    candidatos = [
        os.path.join(raw_dir, nombre),
        *(os.path.join(raw_dir, nombre + ext) for ext in (".csv", ".xlsx", ".xlsm", ".ods")),
        os.path.join(base_dir, nombre),
    ]
    for candidato in candidatos:
        if os.path.isfile(candidato):
            return candidato
    disponibles = sorted(os.listdir(raw_dir)) if os.path.isdir(raw_dir) else []
    raise FileNotFoundError(
        f"No encontré '{nombre}' en la carpeta raw/."
        + (f" Archivos en raw/: {', '.join(disponibles)}" if disponibles else " La carpeta raw/ no existe o está vacía.")
    )


def ruta_salida(ruta_informe, base_dir="."):
    """Calcula reportes/DD-MM-YYYY.csv a partir del nombre del informe y crea reportes/ si falta."""
    nombre = os.path.basename(ruta_informe)
    fecha = fecha_de_nombre(nombre)
    if fecha is None:
        fecha = datetime.date.today()
        print(f"Aviso: no encontré una fecha en '{nombre}'; uso la de hoy ({fecha:%d-%m-%Y}).")
    reportes_dir = os.path.join(base_dir, "reportes")
    os.makedirs(reportes_dir, exist_ok=True)
    return os.path.join(reportes_dir, nombre_archivo_fecha(fecha))


def _indexar_csv_por_fecha(carpeta):
    """Indexa los CSV de una carpeta por fecha deducida del nombre.

    Criterio único para raw/ y reportes/: ignora ocultos, bloqueos y consolidados,
    extensión insensible a mayúsculas y desempate determinista
    (DD-MM-YYYY.csv, luego DD-MM-YY.csv, luego otros nombres en orden alfabético).
    Devuelve {fecha: (prioridad, nombre, ruta)}.
    """
    if not os.path.isdir(carpeta):
        return {}
    por_fecha = {}
    for nombre in sorted(os.listdir(carpeta)):
        bajo = nombre.lower()
        if nombre.startswith(".") or bajo.startswith("consolidado_"):
            continue
        if not bajo.endswith(".csv"):
            continue
        ruta = os.path.join(carpeta, nombre)
        if not os.path.isfile(ruta):
            continue
        fecha = fecha_de_nombre(nombre)
        if fecha is None:
            continue
        if re.fullmatch(r"\d{2}-\d{2}-\d{4}\.csv", bajo):
            prioridad = 0
        elif re.fullmatch(r"\d{2}-\d{2}-\d{2}\.csv", bajo):
            prioridad = 1
        else:
            prioridad = 2
        actual = por_fecha.get(fecha)
        if actual is None or (prioridad, nombre) < (actual[0], actual[1]):
            por_fecha[fecha] = (prioridad, nombre, ruta)
    return por_fecha


def _buscar_por_fecha_en_carpeta(carpeta, fecha):
    f = parse_fecha_str(fecha)
    info = _indexar_csv_por_fecha(carpeta).get(f)
    return info[2] if info else None


def _eliminar_huerfanos_fecha(carpeta, fecha):
    """Elimina archivos históricos DD-MM-YY.csv equivalentes al canónico DD-MM-YYYY.csv."""
    if not os.path.isdir(carpeta):
        return
    for nombre in os.listdir(carpeta):
        if nombre.startswith("."):
            continue
        if not re.fullmatch(r"\d{2}-\d{2}-\d{2}\.csv", nombre.lower()):
            continue
        if fecha_de_nombre(nombre) != fecha:
            continue
        try:
            os.unlink(os.path.join(carpeta, nombre))
        except OSError:
            pass


def buscar_raw_por_fecha(fecha, base_dir="."):
    """Busca el informe raw de una fecha (prioriza DD-MM-YYYY.csv sobre DD-MM-YY.csv)."""
    return _buscar_por_fecha_en_carpeta(os.path.join(base_dir, "raw"), fecha)


def buscar_reporte_por_fecha(fecha, base_dir="."):
    """Busca el reporte de una fecha (prioriza DD-MM-YYYY.csv sobre DD-MM-YY.csv)."""
    return _buscar_por_fecha_en_carpeta(os.path.join(base_dir, "reportes"), fecha)
