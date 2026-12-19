"""Utilidades de normalización de texto, duraciones, fechas y búsqueda."""

import datetime
import os
import re
import unicodedata

from .constantes import _CONECTORES_NOMBRE, DIAS_SEMANA, DIAS_SEMANA_CORTOS

def norm(s):
    """Normaliza texto en NFKD sin diacríticos, colapsa espacios y pasa a minúsculas."""
    texto = unicodedata.normalize("NFKD", str(s) if s is not None else "")
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).strip().lower()


def fmt(minutos):
    """Formatea minutos numéricos como 'H h MM min'."""
    m = int(round(minutos))
    return f"{m // 60} h {m % 60:02d} min"


def formatear_minimo_considerado(minimo):
    """Formatea el tiempo mínimo considerado como 'H h MM min (N min)'."""
    m = int(round(minimo))
    return f"{fmt(m)} ({m} min)"


def nombre_dia_semana(fecha):
    """Devuelve el nombre del día de la semana en español según el calendario."""
    return DIAS_SEMANA[fecha.weekday()]


def nombre_dia_corto(fecha):
    """Devuelve la abreviatura de 3 letras del día de la semana en español."""
    return DIAS_SEMANA_CORTOS[fecha.weekday()]


def fmt_fecha_con_dia(fecha):
    """Formatea una fecha como 'DD-MM-YYYY (Día)'."""
    return f"{fecha:%d-%m-%Y} ({nombre_dia_semana(fecha)})"


def parse_duracion(texto):
    """Convierte duraciones a minutos (float).

    Soporta '02:15:00', '02:40', '2 h 3 min', '1 hr 5 min 30 s', '45 min', decimales
    ('1.5 h', '1,5 h', '45,5 min'), unidades en inglés (hour/minute/second/sec)
    y formato compacto ('1h30m').
    """
    t = norm(texto)
    if not t:
        return 0.0
    m = re.fullmatch(r"(\d+):(\d{1,2}):(\d{1,2})", t)
    if m:
        h, mi, s = map(int, m.groups())
        return float(h * 60 + mi + s / 60.0)
    m_hm = re.fullmatch(r"(\d+):(\d{1,2})", t)
    if m_hm:
        h, mi = map(int, m_hm.groups())
        if mi < 60:
            return float(h * 60 + mi)
    t = re.sub(r"(?<=\d),(?=\d)", ".", t)
    num = r"(?<![\d.])(\d+(?:\.\d+)?)\s*"
    fin = r"(?![a-z])"
    h = re.search(num + r"(?:horas?|hours?|hrs?|h)" + fin, t)
    mi = re.search(num + r"(?:minutos?|minutes?|mins?|m)" + fin, t)
    s = re.search(num + r"(?:segundos?|seconds?|segs?|secs?|s)" + fin, t)
    total = 0.0
    if h:
        total += float(h.group(1)) * 60
    if mi:
        total += float(mi.group(1))
    if s:
        total += float(s.group(1)) / 60.0
    return total


def fecha_de_nombre(nombre):
    """Extrae datetime.date desde DD-MM-YYYY, YYYY-MM-DD o DD-MM-YY en un nombre de archivo."""
    base = os.path.basename(nombre or "")
    patrones = (
        (r"(?<!\d)(\d{2})-(\d{2})-(\d{4})(?!\d)", lambda g: (int(g[2]), int(g[1]), int(g[0]))),
        (r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", lambda g: (int(g[0]), int(g[1]), int(g[2]))),
        (r"(?<!\d)(\d{2})-(\d{2})-(\d{2})(?!\d)", lambda g: (2000 + int(g[2]), int(g[1]), int(g[0]))),
    )
    for patron, extractor in patrones:
        for match in re.finditer(patron, base):
            try:
                anio, mes, dia = extractor(match.groups())
                return datetime.date(anio, mes, dia)
            except ValueError:
                continue
    return None


def parse_fecha_str(texto):
    """Convierte DD-MM-YYYY, YYYY-MM-DD, DD-MM-YY (o date/datetime) a datetime.date o lanza ValueError."""
    if isinstance(texto, datetime.datetime):
        return texto.date()
    if isinstance(texto, datetime.date):
        return texto
    s = (texto or "").strip()
    m = re.fullmatch(r"(\d{2})-(\d{2})-(\d{4})", s)
    if m:
        d, mes, a = map(int, m.groups())
        return datetime.date(a, mes, d)
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        a, mes, d = map(int, m.groups())
        return datetime.date(a, mes, d)
    m = re.fullmatch(r"(\d{2})-(\d{2})-(\d{2})", s)
    if m:
        d, mes, y = map(int, m.groups())
        return datetime.date(2000 + y, mes, d)
    raise ValueError(f"Formato de fecha inválido: '{texto}'. Use DD-MM-YYYY, YYYY-MM-DD o DD-MM-YY.")


def nombre_archivo_fecha(fecha):
    """Devuelve el nombre canónico DD-MM-YYYY.csv para una fecha."""
    return f"{fecha:%d-%m-%Y}.csv"


def _coincide_busqueda(q, *campos):
    """True si todos los tokens de q aparecen (en cualquier orden) en el texto de los campos.

    Permite buscar por nombre completo ('apellidos nombres' o 'nombres apellidos').
    """
    tokens = norm(q).split()
    if not tokens:
        return True
    texto = " ".join(norm(c) for c in campos)
    return all(tk in texto for tk in tokens)


def _tokens_nombre(texto):
    return {
        t for t in re.findall(r"[a-z0-9]+", norm(texto))
        if len(t) >= 3 and t not in _CONECTORES_NOMBRE
    }
