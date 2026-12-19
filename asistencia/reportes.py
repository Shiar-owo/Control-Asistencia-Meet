"""Consultas históricas sobre reportes, edición puntual, matriz y exportación consolidada."""

from collections import OrderedDict
import os
import re
import threading

from .archivos import (
    _resolver_columnas,
    escribir_csv_atomico,
    leer_csv,
)
from .constantes import (
    ESTADOS_VALIDOS,
    MARGEN_CASI_MINUTOS,
    MINUTOS_MINIMOS,
)
from .evaluacion import (
    _calcular_fuera_de_lista,
    _cargar_participantes_con_estado,
    _es_casi_llego,
    _es_fila_activa,
    cargar_informe_detallado,
)
from .rutas import _indexar_csv_por_fecha, buscar_raw_por_fecha, buscar_reporte_por_fecha, ruta_lista
from .texto_fechas import (
    _coincide_busqueda,
    fmt,
    formatear_minimo_considerado,
    nombre_dia_corto,
    nombre_dia_semana,
    norm,
    parse_duracion,
    parse_fecha_str,
)

_CACHE_REPORTES_MAX = 512
_CACHE_REPORTES_LOCK = threading.RLock()
_CACHE_REPORTES = OrderedDict()


def limpiar_cache_reportes():
    """Limpia la caché en memoria de lectura de reportes."""
    with _CACHE_REPORTES_LOCK:
        _CACHE_REPORTES.clear()


def _clonar_lectura_reporte(valor):
    enc, datos, cols, meta = valor
    meta_copia = dict(meta)
    meta_copia["prefijo_filas"] = [list(fila) for fila in meta.get("prefijo_filas", [])]
    return (
        list(enc),
        [list(fila) for fila in datos],
        dict(cols),
        meta_copia,
    )


def _descubrir_reportes(base_dir="."):
    """Lista reportes válidos en reportes/ ordenados cronológicamente (prioriza DD-MM-YYYY.csv)."""
    por_fecha = _indexar_csv_por_fecha(os.path.join(base_dir, "reportes"))
    return [(fecha, info[1], info[2]) for fecha, info in sorted(por_fecha.items(), key=lambda kv: kv[0])]


def _parse_minimo_de_celda(texto):
    """Extrae los minutos mínimos desde '2 h 35 min (155 min)' o similar."""
    if not texto:
        return None
    m = re.search(r"\((\d+)\s*min\)", str(texto), re.IGNORECASE)
    if m:
        val = int(m.group(1))
        return val if val > 0 else None
    dur = parse_duracion(texto)
    if dur > 0:
        return int(round(dur))
    return None


def _leer_reporte_con_meta(ruta):
    """Lee un CSV de reporte soportando metadato inicial de tiempo mínimo y reportes históricos."""
    clave_cache = None
    try:
        st = os.stat(ruta)
        clave_cache = (os.path.realpath(ruta), st.st_ino, st.st_mtime_ns, st.st_size)
    except OSError:
        pass

    if clave_cache is not None:
        with _CACHE_REPORTES_LOCK:
            cached = _CACHE_REPORTES.get(clave_cache)
            if cached is not None:
                _CACHE_REPORTES.move_to_end(clave_cache)
                return _clonar_lectura_reporte(cached)

    filas = [f for f in leer_csv(ruta) if any(c.strip() for c in f)]
    if not filas:
        res = ([], [], {}, {"prefijo_filas": [], "minimo_minutos": None})
        if clave_cache is not None:
            with _CACHE_REPORTES_LOCK:
                _CACHE_REPORTES[clave_cache] = _clonar_lectura_reporte(res)
                if len(_CACHE_REPORTES) > _CACHE_REPORTES_MAX:
                    _CACHE_REPORTES.popitem(last=False)
        return _clonar_lectura_reporte(res)

    prefijo_filas = []
    minimo_minutos = None
    minimo_explicito = False
    inicio_enc = 0

    primera_celda = norm(filas[0][0]) if filas[0] else ""
    if primera_celda.startswith("tiempo minimo considerado"):
        prefijo_filas = [filas[0]]
        if len(filas[0]) > 1:
            minimo_minutos = _parse_minimo_de_celda(filas[0][1])
            minimo_explicito = minimo_minutos is not None
        inicio_enc = 1

    if len(filas) <= inicio_enc:
        res = (
            [],
            [],
            {},
            {
                "prefijo_filas": prefijo_filas,
                "minimo_minutos": minimo_minutos,
                "minimo_explicito": minimo_explicito,
            },
        )
        if clave_cache is not None:
            with _CACHE_REPORTES_LOCK:
                _CACHE_REPORTES[clave_cache] = _clonar_lectura_reporte(res)
                if len(_CACHE_REPORTES) > _CACHE_REPORTES_MAX:
                    _CACHE_REPORTES.popitem(last=False)
        return _clonar_lectura_reporte(res)

    enc = filas[inicio_enc]
    ancho = len(enc)
    datos = [(f + [""] * ancho)[:ancho] for f in filas[inicio_enc + 1:]]
    cols = _resolver_columnas(enc, [
        ("cor", ["correo", "email", "e-mail"]),
        ("asis", ["asistencia"]),
        ("perm", ["permanencia"]),
        ("obs", ["observacion", "observaciones"]),
        ("nom", ["nombre"]),
        ("ape", ["apellido"]),
    ])
    if cols["cor"] is None or cols["asis"] is None:
        raise ValueError(f"El reporte '{ruta}' no tiene columnas de correo o asistencia.")

    if minimo_minutos is None and cols["obs"] is not None:
        # Solo observaciones automáticas de filas F: 'Estuvo H h MM min, menos de H h MM min'.
        for fila in datos:
            if fila[cols["asis"]].strip().upper() != "F":
                continue
            obs_txt = norm(fila[cols["obs"]])
            m_obs = re.fullmatch(
                r"estuvo \d+ h \d{2} min, menos de (\d+) h (\d{2}) min", obs_txt
            )
            if m_obs:
                dur = int(m_obs.group(1)) * 60 + int(m_obs.group(2))
                if dur > 0:
                    minimo_minutos = dur
                    break

    res = (
        enc,
        datos,
        cols,
        {
            "prefijo_filas": prefijo_filas,
            "minimo_minutos": minimo_minutos,
            "minimo_explicito": minimo_explicito,
        },
    )
    if clave_cache is not None:
        with _CACHE_REPORTES_LOCK:
            _CACHE_REPORTES[clave_cache] = _clonar_lectura_reporte(res)
            if len(_CACHE_REPORTES) > _CACHE_REPORTES_MAX:
                _CACHE_REPORTES.popitem(last=False)
    return _clonar_lectura_reporte(res)


def _leer_reporte_csv(ruta):
    """Lee un CSV de reporte y detecta sus índices de columnas."""
    enc, datos, cols, _ = _leer_reporte_con_meta(ruta)
    return enc, datos, cols


def _extraer_registros_reporte(datos, cols, margen_casi=MARGEN_CASI_MINUTOS, minimo_ref=MINUTOS_MINIMOS):
    registros = []
    for fila in datos:
        apellidos = fila[cols["nom"]] if cols["nom"] is not None else ""
        nombres = fila[cols["ape"]] if cols["ape"] is not None else ""
        correo = fila[cols["cor"]]
        perm_str = fila[cols["perm"]].strip() if cols["perm"] is not None else "0 h 00 min"
        minutos = round(parse_duracion(perm_str), 2)
        asistencia = fila[cols["asis"]].strip().upper()
        obs = fila[cols["obs"]].strip() if cols["obs"] is not None else ""
        casi_llego = _es_casi_llego(asistencia, minutos, minimo_ref, margen_casi, obs)
        registros.append({
            "apellidos": apellidos,
            "nombres": nombres,
            "correo": correo,
            "permanencia": perm_str,
            "minutos": minutos,
            "asistencia": asistencia,
            "observaciones": obs,
            "casi_llego": casi_llego,
        })
    return registros


def _contar_estados(registros):
    total = len(registros)
    asistencias = sum(1 for r in registros if r["asistencia"] == "A")
    faltas = sum(1 for r in registros if r["asistencia"] == "F")
    justificados = sum(1 for r in registros if r["asistencia"] == "J")
    porcentaje = round(asistencias / total * 100, 1) if total else 0.0
    return total, asistencias, faltas, justificados, porcentaje


def listar_dias(base_dir="."):
    """Devuelve el resumen de cada día con reporte en orden cronológico ascendente."""
    dias = []
    for fecha, nombre, ruta in _descubrir_reportes(base_dir=base_dir):
        _, datos, cols, meta = _leer_reporte_con_meta(ruta)
        minimo_dia = meta["minimo_minutos"] if meta["minimo_minutos"] is not None else MINUTOS_MINIMOS
        minimo_estimado = not meta.get("minimo_explicito", False)
        registros = _extraer_registros_reporte(datos, cols, minimo_ref=minimo_dia)
        total, asistencias, faltas, justificados, porcentaje = _contar_estados(registros)
        dias.append({
            "fecha": f"{fecha:%d-%m-%Y}",
            "fecha_iso": f"{fecha:%Y-%m-%d}",
            "mes_clave": f"{fecha:%Y-%m}",
            "dia_semana": nombre_dia_semana(fecha),
            "archivo": nombre,
            "total": total,
            "asistencias": asistencias,
            "faltas": faltas,
            "justificados": justificados,
            "porcentaje": porcentaje,
            "minimo_considerado": minimo_dia,
            "minimo_considerado_fmt": formatear_minimo_considerado(minimo_dia),
            "minimo_estimado": minimo_estimado,
            "tiene_raw": buscar_raw_por_fecha(fecha, base_dir=base_dir) is not None,
        })
    return dias


def obtener_reporte(
    fecha_str,
    estado=None,
    q=None,
    margen_casi=MARGEN_CASI_MINUTOS,
    minimo_ref=MINUTOS_MINIMOS,
    base_dir=".",
):
    """Obtiene el reporte de un día con filtros por estado/búsqueda y asistentes fuera de lista."""
    fecha = parse_fecha_str(fecha_str)
    ruta_rep = buscar_reporte_por_fecha(fecha, base_dir=base_dir)
    if not ruta_rep:
        raise FileNotFoundError(f"No existe reporte para la fecha {fecha:%d-%m-%Y}.")

    _, datos, cols, meta = _leer_reporte_con_meta(ruta_rep)
    minimo_efectivo = meta["minimo_minutos"] if meta["minimo_minutos"] is not None else int(minimo_ref)
    minimo_estimado = not meta.get("minimo_explicito", False)
    todos = _extraer_registros_reporte(
        datos,
        cols,
        margen_casi=margen_casi,
        minimo_ref=minimo_efectivo,
    )

    total, asistencias, faltas, justificados, porcentaje = _contar_estados(todos)
    casi_cnt = sum(1 for r in todos if r["casi_llego"])

    filtrados = todos
    if estado is not None and str(estado).strip():
        est = str(estado).strip().upper()
        if est == "CASI":
            filtrados = [r for r in filtrados if r["casi_llego"]]
        elif est in ESTADOS_VALIDOS:
            filtrados = [r for r in filtrados if r["asistencia"] == est]
        else:
            raise ValueError(f"Estado de filtro inválido: '{estado}'.")

    if q and q.strip():
        filtrados = [
            r for r in filtrados
            if _coincide_busqueda(q, r["apellidos"], r["nombres"], r["correo"], r["observaciones"])
        ]

    ruta_raw = buscar_raw_por_fecha(fecha, base_dir=base_dir)
    if ruta_raw:
        detallado = cargar_informe_detallado(ruta_raw)
        correos_rep = {norm(r["correo"]) for r in todos if norm(r["correo"])}
        fuera_de_lista = _calcular_fuera_de_lista(detallado, correos_rep, todos)
    else:
        fuera_de_lista = []

    minimo_fmt = formatear_minimo_considerado(minimo_efectivo)
    return {
        "fecha": f"{fecha:%d-%m-%Y}",
        "fecha_iso": f"{fecha:%Y-%m-%d}",
        "dia_semana": nombre_dia_semana(fecha),
        "minimo_considerado": minimo_efectivo,
        "minimo_considerado_fmt": minimo_fmt,
        "minimo_estimado": minimo_estimado,
        "resumen": {
            "total": total,
            "asistencias": asistencias,
            "faltas": faltas,
            "justificados": justificados,
            "porcentaje": porcentaje,
            "casi_llego": casi_cnt,
            "filtrados": len(filtrados),
            "minimo_considerado": minimo_efectivo,
            "minimo_considerado_fmt": minimo_fmt,
            "minimo_estimado": minimo_estimado,
        },
        "registros": filtrados,
        "tiene_raw": ruta_raw is not None,
        "archivo_reporte": os.path.basename(ruta_rep),
        "archivo_raw": os.path.basename(ruta_raw) if ruta_raw else None,
        "fuera_de_lista": fuera_de_lista,
    }


def actualizar_registro(fecha_str, correo, estado, observacion, base_dir="."):
    """Actualiza el estado (A/F/J) y la observación de un estudiante en el reporte del día."""
    est = (estado or "").strip().upper()
    if est not in ESTADOS_VALIDOS:
        raise ValueError(f"Estado inválido: '{estado}'. Debe ser uno de {', '.join(ESTADOS_VALIDOS)}.")

    fecha = parse_fecha_str(fecha_str)
    ruta_rep = buscar_reporte_por_fecha(fecha, base_dir=base_dir)
    if not ruta_rep:
        raise FileNotFoundError(f"No existe reporte para la fecha {fecha:%d-%m-%Y}.")

    enc, datos, cols, meta = _leer_reporte_con_meta(ruta_rep)
    if not enc or not cols:
        raise ValueError(f"El reporte '{ruta_rep}' está vacío o no tiene encabezados.")
    correo_obj = norm(correo)
    if not correo_obj:
        raise ValueError("El correo no puede estar vacío.")

    obs_limpia = (observacion or "").strip()
    if cols["obs"] is None:
        enc = list(enc) + ["Observaciones"]
        datos = [f + [""] for f in datos]
        cols["obs"] = len(enc) - 1

    fila_encontrada = None
    for fila in datos:
        if norm(fila[cols["cor"]]) == correo_obj:
            fila[cols["asis"]] = est
            fila[cols["obs"]] = obs_limpia
            fila_encontrada = fila
            break

    if fila_encontrada is None:
        raise ValueError(f"No se encontró el correo '{correo}' en el reporte del {fecha:%d-%m-%Y}.")

    escribir_csv_atomico(
        ruta_rep,
        [c.strip() for c in enc],
        datos,
        prefijo_filas=meta["prefijo_filas"],
    )
    minimo_ref = meta["minimo_minutos"] if meta["minimo_minutos"] is not None else MINUTOS_MINIMOS
    return _extraer_registros_reporte([fila_encontrada], cols, minimo_ref=minimo_ref)[0]


def _filtrar_reportes_rango(desde=None, hasta=None, base_dir="."):
    d_desde = parse_fecha_str(desde) if desde else None
    d_hasta = parse_fecha_str(hasta) if hasta else None
    if d_desde is not None and d_hasta is not None and d_desde > d_hasta:
        raise ValueError(
            f"Rango de fechas inválido: 'desde' ({d_desde:%d-%m-%Y}) es posterior a 'hasta' ({d_hasta:%d-%m-%Y})."
        )
    reportes = _descubrir_reportes(base_dir=base_dir)
    resultado = []
    for fecha, nombre, ruta in reportes:
        if d_desde is not None and fecha < d_desde:
            continue
        if d_hasta is not None and fecha > d_hasta:
            continue
        resultado.append((fecha, nombre, ruta))
    return resultado, d_desde, d_hasta


def _sembrar_estudiantes_desde_lista(base_dir="."):
    """Carga participantes actuales de lista.csv si existe; si no, retorna dict vacío."""
    estudiantes = {}
    try:
        ruta = ruta_lista(base_dir=base_dir)
    except FileNotFoundError:
        return estudiantes
    _, datos, nom_i, ape_i, cor_i, est_i = _cargar_participantes_con_estado(ruta)
    for fila in datos:
        correo_n = norm(fila[cor_i])
        if not correo_n:
            continue
        estudiantes[correo_n] = {
            "apellidos": fila[nom_i],
            "nombres": fila[ape_i],
            "correo": fila[cor_i],
            "activo": _es_fila_activa(fila, est_i),
            "historial": [],
        }
    return estudiantes


def _calcular_rachas(estados):
    racha_actual = 0
    racha_max = 0
    for est in estados:
        if est == "F":
            racha_actual += 1
            if racha_actual > racha_max:
                racha_max = racha_actual
        else:
            racha_actual = 0
    return racha_actual, racha_max


def consultar_estudiantes(
    q=None,
    desde=None,
    hasta=None,
    min_faltas=None,
    min_consecutivas=None,
    base_dir=".",
):
    """Agrega estadísticas de asistencia por estudiante en un rango de fechas."""
    reportes, d_desde, d_hasta = _filtrar_reportes_rango(desde=desde, hasta=hasta, base_dir=base_dir)
    acum = _sembrar_estudiantes_desde_lista(base_dir=base_dir)

    for fecha, _, ruta in reportes:
        _, datos, cols = _leer_reporte_csv(ruta)
        por_correo = {}
        for reg in _extraer_registros_reporte(datos, cols):
            c_norm = norm(reg["correo"])
            if c_norm and c_norm not in por_correo:
                por_correo[c_norm] = reg  # primera ocurrencia por correo y día
        for c_norm, reg in por_correo.items():
            if c_norm not in acum:
                acum[c_norm] = {
                    "apellidos": reg["apellidos"],
                    "nombres": reg["nombres"],
                    "correo": reg["correo"],
                    "activo": True,
                    "historial": [],
                }
            acum[c_norm]["historial"].append((fecha, reg))

    estudiantes = []
    for info in acum.values():
        hist = info["historial"]
        dias_totales = len(hist)
        asistencias = sum(1 for _, r in hist if r["asistencia"] == "A")
        faltas = sum(1 for _, r in hist if r["asistencia"] == "F")
        justificados = sum(1 for _, r in hist if r["asistencia"] == "J")
        porcentaje = round(asistencias / dias_totales * 100, 1) if dias_totales else 0.0
        porcentaje_just = round((asistencias + justificados) / dias_totales * 100, 1) if dias_totales else 0.0
        prom_min = round(sum(r["minutos"] for _, r in hist) / dias_totales, 2) if dias_totales else 0.0
        racha_actual, racha_max = _calcular_rachas([r["asistencia"] for _, r in hist])
        alerta_faltas = racha_actual >= 2 or faltas >= 3

        estudiantes.append({
            "apellidos": info["apellidos"],
            "nombres": info["nombres"],
            "correo": info["correo"],
            "activo": info.get("activo", True),
            "dias_totales": dias_totales,
            "asistencias": asistencias,
            "faltas": faltas,
            "justificados": justificados,
            "porcentaje": porcentaje,
            "porcentaje_con_justificados": porcentaje_just,
            "promedio_minutos": prom_min,
            "promedio_fmt": fmt(prom_min),
            "racha_faltas_actual": racha_actual,
            "racha_faltas_max": racha_max,
            "alerta_faltas": alerta_faltas,
        })

    if q and q.strip():
        estudiantes = [
            e for e in estudiantes
            if _coincide_busqueda(q, e["apellidos"], e["nombres"], e["correo"])
        ]
    if min_faltas is not None:
        mf = int(min_faltas)
        estudiantes = [e for e in estudiantes if e["faltas"] >= mf]
    if min_consecutivas is not None:
        mc = int(min_consecutivas)
        estudiantes = [e for e in estudiantes if e["racha_faltas_max"] >= mc]

    estudiantes.sort(key=lambda e: (norm(e["apellidos"]), norm(e["nombres"])))

    return {
        "dias_analizados": len(reportes),
        "desde": f"{reportes[0][0]:%d-%m-%Y}" if reportes else (f"{d_desde:%d-%m-%Y}" if d_desde else None),
        "hasta": f"{reportes[-1][0]:%d-%m-%Y}" if reportes else (f"{d_hasta:%d-%m-%Y}" if d_hasta else None),
        "estudiantes": estudiantes,
    }


def historial_estudiante(correo, desde=None, hasta=None, base_dir="."):
    """Devuelve la ficha y el historial de un estudiante por correo (de más reciente a más antigua)."""
    correo_obj = norm(correo)
    if not correo_obj:
        raise ValueError("Debe especificar un correo.")

    reportes, _, _ = _filtrar_reportes_rango(desde=desde, hasta=hasta, base_dir=base_dir)
    base_est = _sembrar_estudiantes_desde_lista(base_dir=base_dir)
    info = base_est.get(correo_obj)

    historial = []
    for fecha, _, ruta in reversed(reportes):
        _, datos, cols = _leer_reporte_csv(ruta)
        for reg in _extraer_registros_reporte(datos, cols):
            if norm(reg["correo"]) == correo_obj:
                if info is None:
                    info = {
                        "apellidos": reg["apellidos"],
                        "nombres": reg["nombres"],
                        "correo": reg["correo"],
                        "activo": True,
                    }
                historial.append({
                    "fecha": f"{fecha:%d-%m-%Y}",
                    "fecha_iso": f"{fecha:%Y-%m-%d}",
                    "dia_semana": nombre_dia_semana(fecha),
                    "permanencia": reg["permanencia"],
                    "minutos": reg["minutos"],
                    "asistencia": reg["asistencia"],
                    "observaciones": reg["observaciones"],
                })
                break

    if info is None:
        raise ValueError(f"No se encontró al estudiante '{correo}'.")

    dias_totales = len(historial)
    asistencias = sum(1 for h in historial if h["asistencia"] == "A")
    faltas = sum(1 for h in historial if h["asistencia"] == "F")
    justificados = sum(1 for h in historial if h["asistencia"] == "J")
    porcentaje = round(asistencias / dias_totales * 100, 1) if dias_totales else 0.0
    porcentaje_just = round((asistencias + justificados) / dias_totales * 100, 1) if dias_totales else 0.0
    prom_min = round(sum(h["minutos"] for h in historial) / dias_totales, 2) if dias_totales else 0.0
    racha_actual, racha_max = _calcular_rachas([h["asistencia"] for h in reversed(historial)])

    return {
        "estudiante": {
            "apellidos": info["apellidos"],
            "nombres": info["nombres"],
            "correo": info["correo"],
            "activo": info.get("activo", True),
        },
        "resumen": {
            "dias_totales": dias_totales,
            "asistencias": asistencias,
            "faltas": faltas,
            "justificados": justificados,
            "porcentaje": porcentaje,
            "porcentaje_con_justificados": porcentaje_just,
            "promedio_minutos": prom_min,
            "promedio_fmt": fmt(prom_min),
            "racha_faltas_actual": racha_actual,
            "racha_faltas_max": racha_max,
            "alerta_faltas": racha_actual >= 2 or faltas >= 3,
        },
        "historial": historial,
    }


def obtener_matriz(desde=None, hasta=None, q=None, base_dir="."):
    """Construye la matriz de asistencia estudiante x fecha y la tendencia diaria."""
    reportes, _, _ = _filtrar_reportes_rango(desde=desde, hasta=hasta, base_dir=base_dir)
    acum = _sembrar_estudiantes_desde_lista(base_dir=base_dir)
    for info in acum.values():
        info["celdas"] = {}

    fechas = []
    tendencia = []

    for fecha, _, ruta in reportes:
        fecha_str = f"{fecha:%d-%m-%Y}"
        fechas.append(fecha_str)
        _, datos, cols = _leer_reporte_csv(ruta)
        registros = _extraer_registros_reporte(datos, cols)
        total, asistencias, faltas, justificados, porcentaje = _contar_estados(registros)
        tendencia.append({
            "fecha": fecha_str,
            "dia_semana": nombre_dia_semana(fecha),
            "dia_corto": nombre_dia_corto(fecha),
            "porcentaje": porcentaje,
            "asistencias": asistencias,
            "faltas": faltas,
            "justificados": justificados,
            "total": total,
        })
        for reg in registros:
            c_norm = norm(reg["correo"])
            if not c_norm:
                continue
            if c_norm not in acum:
                acum[c_norm] = {
                    "apellidos": reg["apellidos"],
                    "nombres": reg["nombres"],
                    "correo": reg["correo"],
                    "activo": True,
                    "celdas": {},
                }
            if fecha_str not in acum[c_norm]["celdas"]:
                acum[c_norm]["celdas"][fecha_str] = {
                    "asistencia": reg["asistencia"],
                    "permanencia": reg["permanencia"],
                    "observaciones": reg["observaciones"],
                }

    filas = []
    for info in acum.values():
        celdas = info["celdas"]
        a = sum(1 for c in celdas.values() if c["asistencia"] == "A")
        f = sum(1 for c in celdas.values() if c["asistencia"] == "F")
        j = sum(1 for c in celdas.values() if c["asistencia"] == "J")
        total_est = len(celdas)
        filas.append({
            "apellidos": info["apellidos"],
            "nombres": info["nombres"],
            "correo": info["correo"],
            "activo": info.get("activo", True),
            "asistencias": a,
            "faltas": f,
            "justificados": j,
            "porcentaje": round(a / total_est * 100, 1) if total_est else 0.0,
            "celdas": celdas,
        })

    if q and q.strip():
        filas = [
            fila for fila in filas
            if _coincide_busqueda(q, fila["apellidos"], fila["nombres"], fila["correo"])
        ]

    filas.sort(key=lambda r: (norm(r["apellidos"]), norm(r["nombres"])))

    return {
        "fechas": fechas,
        "tendencia": tendencia,
        "filas": filas,
    }


def _sanitizar_celda_csv_export(valor):
    """Neutraliza prefijos de fórmula (=, +, -, @, tab, CR) en exportaciones CSV externas."""
    if isinstance(valor, str) and valor.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + valor
    return valor


def exportar_consolidado(desde=None, hasta=None, base_dir="."):
    """Exporta un consolidado CSV en reportes/consolidado_<desde>_a_<hasta>.csv y devuelve su ruta."""
    matriz = obtener_matriz(desde=desde, hasta=hasta, base_dir=base_dir)
    resumen_est = consultar_estudiantes(desde=desde, hasta=hasta, base_dir=base_dir)
    stats_por_correo = {
        norm(e["correo"]): e
        for e in resumen_est["estudiantes"]
    }

    fechas = matriz["fechas"]
    if fechas:
        etiqueta_desde = fechas[0]
        etiqueta_hasta = fechas[-1]
    else:
        etiqueta_desde = f"{parse_fecha_str(desde):%d-%m-%Y}" if desde else "inicio"
        etiqueta_hasta = f"{parse_fecha_str(hasta):%d-%m-%Y}" if hasta else "fin"

    encabezados = [
        "Apellidos",
        "Nombres",
        "Correo",
        "Estado",
        "Asistencias",
        "Faltas",
        "Justificados",
        "Porcentaje (%)",
        "% c/ Justificados",
        "Permanencia promedio",
        "Racha Faltas Actual",
        "Racha Faltas Max",
    ] + fechas

    filas_csv = []
    for fila in matriz["filas"]:
        est_stats = stats_por_correo.get(norm(fila["correo"])) or {}
        racha_act = est_stats.get("racha_faltas_actual", 0)
        racha_max = est_stats.get("racha_faltas_max", 0)
        estado_txt = "Activo" if fila.get("activo", True) else "Inactivo"
        row = [
            _sanitizar_celda_csv_export(fila["apellidos"]),
            _sanitizar_celda_csv_export(fila["nombres"]),
            _sanitizar_celda_csv_export(fila["correo"]),
            estado_txt,
            fila["asistencias"],
            fila["faltas"],
            fila["justificados"],
            fila["porcentaje"],
            est_stats.get("porcentaje_con_justificados", fila["porcentaje"]),
            est_stats.get("promedio_fmt", "0 h 00 min"),
            racha_act,
            racha_max,
        ]
        for f_str in fechas:
            celda = fila["celdas"].get(f_str)
            row.append(celda["asistencia"] if celda else "")
        filas_csv.append(row)

    nombre_archivo = f"consolidado_{etiqueta_desde}_a_{etiqueta_hasta}.csv"
    ruta_salida_csv = os.path.join(base_dir, "reportes", nombre_archivo)
    escribir_csv_atomico(ruta_salida_csv, encabezados, filas_csv)
    return ruta_salida_csv
