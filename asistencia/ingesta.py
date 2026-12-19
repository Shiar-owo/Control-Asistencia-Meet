"""Ingesta de informes de Meet y reprocesamiento de reportes diarios."""

import os
import tempfile

from . import archivos
from .archivos import (
    _filas_a_csv_bytes,
    _resolver_columnas,
    escribir_reporte_csv,
    leer_filas_bytes,
)
from .constantes import MARGEN_CASI_MINUTOS, MINUTOS_MINIMOS
from .evaluacion import (
    _calcular_fuera_de_lista,
    _cargar_participantes_con_estado,
    _es_fila_activa,
    cargar_informe_detallado,
    evaluar_asistencia,
)
from .reportes import (
    _contar_estados,
    _extraer_registros_reporte,
    _filtrar_reportes_rango,
    _leer_reporte_con_meta,
)
from .rutas import (
    _eliminar_huerfanos_fecha,
    _indexar_csv_por_fecha,
    buscar_raw_por_fecha,
    buscar_reporte_por_fecha,
    nombre_archivo_fecha,
    ruta_lista,
)
from .texto_fechas import (
    fecha_de_nombre,
    fmt,
    formatear_minimo_considerado,
    nombre_dia_semana,
    norm,
    parse_fecha_str,
)

def ingestar_informe(
    nombre_archivo,
    contenido_bytes,
    minimo=MINUTOS_MINIMOS,
    fecha_str=None,
    sobrescribir=False,
    base_dir=".",
    margen_casi=MARGEN_CASI_MINUTOS,
):
    """Valida, guarda raw/DD-MM-YYYY.csv y genera reportes/DD-MM-YYYY.csv de forma atómica."""
    if fecha_str:
        fecha = parse_fecha_str(fecha_str)
    else:
        fecha = fecha_de_nombre(nombre_archivo)
        if fecha is None:
            raise ValueError("NO_DATE")

    archivo = nombre_archivo_fecha(fecha)
    raw_ruta = os.path.join(base_dir, "raw", archivo)
    reporte_ruta = os.path.join(base_dir, "reportes", archivo)
    raw_existe = buscar_raw_por_fecha(fecha, base_dir=base_dir) is not None
    ruta_rep_previo = buscar_reporte_por_fecha(fecha, base_dir=base_dir)
    reporte_existe = ruta_rep_previo is not None

    if not sobrescribir and (raw_existe or reporte_existe):
        justificados_existentes = 0
        if ruta_rep_previo:
            try:
                _, datos_prev, cols_prev, _ = _leer_reporte_con_meta(ruta_rep_previo)
                asis_i = cols_prev.get("asis")
                if asis_i is not None:
                    justificados_existentes = sum(
                        1 for f in datos_prev
                        if asis_i < len(f) and f[asis_i].strip().upper() == "J"
                    )
            except ValueError:
                pass
        return {
            "conflicto": True,
            "fecha": f"{fecha:%d-%m-%Y}",
            "dia_semana": nombre_dia_semana(fecha),
            "archivo": archivo,
            "raw_existe": raw_existe,
            "reporte_existe": reporte_existe,
            "justificados_existentes": justificados_existentes,
        }

    lista_ruta = ruta_lista(base_dir=base_dir)
    ext = os.path.splitext((nombre_archivo or "").strip())[1].lower()
    if ext == ".xls":
        raise ValueError("El formato .xls (Excel 97-2003) no es compatible; guárdalo como .xlsx, .ods o .csv.")
    if ext in (".xlsx", ".xlsm", ".ods"):
        filas_excel = leer_filas_bytes(contenido_bytes, ext)
        data = _filas_a_csv_bytes(filas_excel)
    else:
        data = contenido_bytes.encode("utf-8-sig") if isinstance(contenido_bytes, str) else contenido_bytes

    preservados_inactivos = 0
    preservados_justificados = 0
    tmp_valid = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", suffix=".csv", delete=False) as tmp:
            tmp_valid = tmp.name
            tmp.write(data)
            tmp.flush()
        eval_res = evaluar_asistencia(lista_ruta, tmp_valid, minimo=minimo, margen_casi=margen_casi)
        if sobrescribir and ruta_rep_previo:
            _, datos_lista, _, _, cor_i, est_i = _cargar_participantes_con_estado(lista_ruta)
            correos_inactivos = {
                norm(f[cor_i]) for f in datos_lista
                if not _es_fila_activa(f, est_i) and norm(f[cor_i])
            }
            preservados_inactivos = _preservar_filas_inactivos_en_reproceso(
                eval_res,
                ruta_rep_previo,
                correos_inactivos,
                tmp_valid,
                minimo,
                margen_casi,
            )
            preservados_justificados = _preservar_justificados_en_reproceso(
                eval_res,
                ruta_rep_previo,
                tmp_valid,
                minimo,
            )
    finally:
        if tmp_valid and os.path.exists(tmp_valid):
            try:
                os.unlink(tmp_valid)
            except OSError:
                pass

    previo = None
    if os.path.isfile(reporte_ruta):
        with open(reporte_ruta, "rb") as f:
            previo = f.read()
    escribir_reporte_csv(reporte_ruta, eval_res["encabezado_salida"], eval_res["filas_csv"], minimo)
    try:
        archivos._escribir_bytes_atomico(raw_ruta, data)
    except Exception:
        # Revertir el reporte para no dejar reporte sin raw o datos mezclados.
        try:
            if previo is not None:
                archivos._escribir_bytes_atomico(reporte_ruta, previo)
            elif os.path.exists(reporte_ruta):
                os.unlink(reporte_ruta)
        except OSError:
            pass
        raise
    _eliminar_huerfanos_fecha(os.path.join(base_dir, "raw"), fecha)
    _eliminar_huerfanos_fecha(os.path.join(base_dir, "reportes"), fecha)

    return {
        "conflicto": False,
        "fecha": f"{fecha:%d-%m-%Y}",
        "dia_semana": nombre_dia_semana(fecha),
        "archivo": archivo,
        "raw_ruta": raw_ruta,
        "reporte_ruta": reporte_ruta,
        "minimo_considerado": int(minimo),
        "minimo_considerado_fmt": formatear_minimo_considerado(minimo),
        "minimo_estimado": False,
        "resumen": eval_res["resumen"],
        "registros": eval_res["registros"],
        "fuera_de_lista": eval_res["fuera_de_lista"],
        "preservados_inactivos": preservados_inactivos,
        "preservados_justificados": preservados_justificados,
    }


def _preservar_filas_inactivos_en_reproceso(
    eval_res,
    ruta_rep_previo,
    correos_inactivos,
    raw_ruta,
    minimo,
    margen_casi,
):
    """Preserva registros históricos de participantes inactivos al reprocesar un reporte previo."""
    if not ruta_rep_previo or not correos_inactivos:
        return 0
    try:
        enc_prev, datos_prev, cols_prev, _ = _leer_reporte_con_meta(ruta_rep_previo)
    except ValueError:
        return 0
    if not enc_prev or not datos_prev or cols_prev.get("cor") is None:
        return 0

    enc_salida = eval_res["encabezado_salida"]
    cols_dest = _resolver_columnas(enc_salida, [
        ("cor", ["correo", "email", "e-mail"]),
        ("asis", ["asistencia"]),
        ("perm", ["permanencia"]),
        ("obs", ["observacion", "observaciones"]),
        ("nom", ["nombre"]),
        ("ape", ["apellido"]),
    ])
    dest_por_norm = {}
    for idx_d, h_d in enumerate(enc_salida):
        dest_por_norm.setdefault(norm(h_d), idx_d)

    correos_activos = {norm(r["correo"]) for r in eval_res["registros"] if norm(r["correo"])}
    vistos_inactivos = set()
    combinados = []
    for fila_csv, reg in zip(eval_res["filas_csv"], eval_res["registros"]):
        combinados.append(((norm(reg["apellidos"]), norm(reg["nombres"])), fila_csv, reg))

    preservados = 0
    for fila_prev in datos_prev:
        c_norm = norm(fila_prev[cols_prev["cor"]])
        if not c_norm or c_norm not in correos_inactivos:
            continue
        if c_norm in correos_activos or c_norm in vistos_inactivos:
            continue
        vistos_inactivos.add(c_norm)

        nueva_fila = [""] * len(enc_salida)
        for idx_p, h_p in enumerate(enc_prev):
            idx_d = dest_por_norm.get(norm(h_p))
            if idx_d is not None and idx_p < len(fila_prev):
                nueva_fila[idx_d] = fila_prev[idx_p]
        for campo in ("nom", "ape", "cor", "perm", "asis", "obs"):
            idx_p = cols_prev.get(campo)
            idx_d = cols_dest.get(campo)
            if idx_p is not None and idx_d is not None and idx_p < len(fila_prev):
                nueva_fila[idx_d] = fila_prev[idx_p]

        reg_prev = _extraer_registros_reporte(
            [fila_prev],
            cols_prev,
            margen_casi=margen_casi,
            minimo_ref=minimo,
        )[0]
        combinados.append(((norm(reg_prev["apellidos"]), norm(reg_prev["nombres"])), nueva_fila, reg_prev))
        preservados += 1

    if preservados > 0:
        combinados.sort(key=lambda item: item[0])
        eval_res["filas_csv"] = [item[1] for item in combinados]
        eval_res["registros"] = [item[2] for item in combinados]
        registros = eval_res["registros"]
        total, asistencias, faltas, justificados, porcentaje = _contar_estados(registros)
        casi_cnt = sum(1 for r in registros if r["casi_llego"])
        eval_res["resumen"] = {
            "total": total,
            "asistencias": asistencias,
            "faltas": faltas,
            "justificados": justificados,
            "porcentaje": porcentaje,
            "casi_llego": casi_cnt,
            "minimo": minimo,
            "minimo_fmt": fmt(minimo),
        }
        correos_todos = {norm(r["correo"]) for r in registros if norm(r["correo"])}
        detallado = cargar_informe_detallado(raw_ruta)
        eval_res["fuera_de_lista"] = _calcular_fuera_de_lista(detallado, correos_todos, registros)

    return preservados


def _preservar_justificados_en_reproceso(eval_res, ruta_rep_previo, raw_ruta, minimo):
    """Preserva registros justificados (J) y sus observaciones al reprocesar un reporte previo."""
    if not ruta_rep_previo:
        return 0
    try:
        enc_prev, datos_prev, cols_prev, _ = _leer_reporte_con_meta(ruta_rep_previo)
    except ValueError:
        return 0
    if not enc_prev or not datos_prev or cols_prev.get("cor") is None or cols_prev.get("asis") is None:
        return 0

    obs_p = cols_prev.get("obs")
    justificados_prev = {}
    for fila_prev in datos_prev:
        cor_i = cols_prev["cor"]
        asis_i = cols_prev["asis"]
        if cor_i >= len(fila_prev) or asis_i >= len(fila_prev):
            continue
        c_norm = norm(fila_prev[cor_i])
        if not c_norm:
            continue
        if fila_prev[asis_i].strip().upper() == "J":
            obs_prev = fila_prev[obs_p].strip() if obs_p is not None and obs_p < len(fila_prev) else ""
            justificados_prev[c_norm] = obs_prev

    if not justificados_prev:
        return 0

    enc_salida = eval_res["encabezado_salida"]
    cols_dest = _resolver_columnas(enc_salida, [
        ("asis", ["asistencia"]),
        ("obs", ["observacion", "observaciones"]),
    ])
    asis_d = cols_dest["asis"]
    obs_d = cols_dest["obs"]
    if asis_d is None:
        return 0

    preservados = 0
    hubo_cambios = False
    for fila_csv, reg in zip(eval_res["filas_csv"], eval_res["registros"]):
        c_norm = norm(reg["correo"])
        if c_norm not in justificados_prev:
            continue
        obs_prev = justificados_prev[c_norm]
        preservados += 1
        if (
            reg["asistencia"] != "J"
            or reg["observaciones"] != obs_prev
            or reg.get("casi_llego", False)
        ):
            fila_csv[asis_d] = "J"
            if obs_d is not None:
                fila_csv[obs_d] = obs_prev
            reg["asistencia"] = "J"
            reg["observaciones"] = obs_prev
            reg["casi_llego"] = False
            hubo_cambios = True

    if hubo_cambios:
        registros = eval_res["registros"]
        total, asistencias, faltas, justificados, porcentaje = _contar_estados(registros)
        casi_cnt = sum(1 for r in registros if r["casi_llego"])
        eval_res["resumen"] = {
            "total": total,
            "asistencias": asistencias,
            "faltas": faltas,
            "justificados": justificados,
            "porcentaje": porcentaje,
            "casi_llego": casi_cnt,
            "minimo": minimo,
            "minimo_fmt": fmt(minimo),
        }
        correos_todos = {norm(r["correo"]) for r in registros if norm(r["correo"])}
        detallado = cargar_informe_detallado(raw_ruta)
        eval_res["fuera_de_lista"] = _calcular_fuera_de_lista(detallado, correos_todos, registros)

    return preservados


def reprocesar_dia(fecha_str, minimo=MINUTOS_MINIMOS, base_dir=".", margen_casi=MARGEN_CASI_MINUTOS):
    """Re-evalúa el raw de una fecha y escribe reportes/DD-MM-YYYY.csv atómicamente."""
    fecha = parse_fecha_str(fecha_str)
    raw_ruta = buscar_raw_por_fecha(fecha, base_dir=base_dir)
    if not raw_ruta:
        raise FileNotFoundError(f"No existe informe raw para la fecha {fecha:%d-%m-%Y}.")
    lista_ruta = ruta_lista(base_dir=base_dir)
    eval_res = evaluar_asistencia(lista_ruta, raw_ruta, minimo=minimo, margen_casi=margen_casi)

    _, datos_lista, _, _, cor_i, est_i = _cargar_participantes_con_estado(lista_ruta)
    correos_inactivos = {
        norm(f[cor_i]) for f in datos_lista
        if not _es_fila_activa(f, est_i) and norm(f[cor_i])
    }
    ruta_rep_previo = buscar_reporte_por_fecha(fecha, base_dir=base_dir)
    preservados_inactivos = _preservar_filas_inactivos_en_reproceso(
        eval_res,
        ruta_rep_previo,
        correos_inactivos,
        raw_ruta,
        minimo,
        margen_casi,
    )
    preservados_justificados = _preservar_justificados_en_reproceso(
        eval_res,
        ruta_rep_previo,
        raw_ruta,
        minimo,
    )

    archivo = nombre_archivo_fecha(fecha)
    reporte_ruta = os.path.join(base_dir, "reportes", archivo)
    escribir_reporte_csv(reporte_ruta, eval_res["encabezado_salida"], eval_res["filas_csv"], minimo)
    _eliminar_huerfanos_fecha(os.path.join(base_dir, "reportes"), fecha)
    return {
        "conflicto": False,
        "fecha": f"{fecha:%d-%m-%Y}",
        "dia_semana": nombre_dia_semana(fecha),
        "archivo": archivo,
        "raw_ruta": raw_ruta,
        "reporte_ruta": reporte_ruta,
        "minimo_considerado": int(minimo),
        "minimo_considerado_fmt": formatear_minimo_considerado(minimo),
        "minimo_estimado": False,
        "preservados_inactivos": preservados_inactivos,
        "preservados_justificados": preservados_justificados,
        "resumen": eval_res["resumen"],
        "registros": eval_res["registros"],
        "fuera_de_lista": eval_res["fuera_de_lista"],
        "preservados_inactivos": preservados_inactivos,
        "preservados_justificados": preservados_justificados,
    }


def listar_raws(base_dir="."):
    """Lista los informes raw/ disponibles ordenados cronológicamente con conteo de justificados previos."""
    por_fecha = _indexar_csv_por_fecha(os.path.join(base_dir, "raw"))
    raws = []
    for fecha, (_, nombre_raw, _) in sorted(por_fecha.items(), key=lambda kv: kv[0]):
        ruta_rep = buscar_reporte_por_fecha(fecha, base_dir=base_dir)
        justificados = 0
        if ruta_rep:
            try:
                _, datos, cols, _ = _leer_reporte_con_meta(ruta_rep)
                if cols.get("asis") is not None:
                    asis_i = cols["asis"]
                    justificados = sum(
                        1 for fila in datos
                        if asis_i < len(fila) and fila[asis_i].strip().upper() == "J"
                    )
            except ValueError:
                justificados = 0
        raws.append({
            "fecha": f"{fecha:%d-%m-%Y}",
            "fecha_iso": f"{fecha:%Y-%m-%d}",
            "dia_semana": nombre_dia_semana(fecha),
            "archivo_raw": nombre_raw,
            "tiene_reporte": ruta_rep is not None,
            "justificados": justificados,
        })
    return raws


def reprocesar_dias(
    minimo=MINUTOS_MINIMOS,
    desde=None,
    hasta=None,
    base_dir=".",
    margen_casi=MARGEN_CASI_MINUTOS,
):
    """Reprocesa todos los informes raw/ disponibles (o los comprendidos en un rango de fechas)."""
    if int(minimo) < 1:
        raise ValueError("El tiempo mínimo debe ser mayor o igual a 1 minuto.")
    d_desde = parse_fecha_str(desde) if desde else None
    d_hasta = parse_fecha_str(hasta) if hasta else None
    if d_desde is not None and d_hasta is not None and d_desde > d_hasta:
        raise ValueError(
            f"Rango de fechas inválido: 'desde' ({d_desde:%d-%m-%Y}) es posterior a 'hasta' ({d_hasta:%d-%m-%Y})."
        )

    ruta_lista(base_dir=base_dir)
    por_fecha_raw = _indexar_csv_por_fecha(os.path.join(base_dir, "raw"))
    fechas_raw = []
    for fecha in sorted(por_fecha_raw.keys()):
        if d_desde is not None and fecha < d_desde:
            continue
        if d_hasta is not None and fecha > d_hasta:
            continue
        fechas_raw.append(fecha)

    reportes_en_rango, _, _ = _filtrar_reportes_rango(desde=desde, hasta=hasta, base_dir=base_dir)
    omitidos_sin_raw = [
        f"{fecha:%d-%m-%Y}"
        for fecha, _, _ in reportes_en_rango
        if fecha not in por_fecha_raw
    ]

    if not fechas_raw:
        raise ValueError(
            "No se encontraron informes de Meet cargados (raw/) para reprocesar en el rango seleccionado."
        )

    resultados = []
    errores = []
    for fecha in fechas_raw:
        try:
            res = reprocesar_dia(
                fecha,
                minimo=int(minimo),
                base_dir=base_dir,
                margen_casi=margen_casi,
            )
            resultados.append({
                "fecha": res["fecha"],
                "dia_semana": res["dia_semana"],
                "archivo": res["archivo"],
                "preservados_inactivos": res["preservados_inactivos"],
                "preservados_justificados": res["preservados_justificados"],
                "resumen": res["resumen"],
            })
        except ValueError as exc:
            errores.append({
                "fecha": f"{fecha:%d-%m-%Y}",
                "dia_semana": nombre_dia_semana(fecha),
                "error": str(exc),
            })

    return {
        "ok": len(errores) == 0,
        "minimo_considerado": int(minimo),
        "minimo_considerado_fmt": formatear_minimo_considerado(minimo),
        "desde": f"{d_desde:%d-%m-%Y}" if d_desde else None,
        "hasta": f"{d_hasta:%d-%m-%Y}" if d_hasta else None,
        "total_encontrados": len(fechas_raw),
        "procesados": len(resultados),
        "errores_count": len(errores),
        "omitidos_sin_raw": omitidos_sin_raw,
        "preservados_inactivos_total": sum(r["preservados_inactivos"] for r in resultados),
        "preservados_justificados_total": sum(r["preservados_justificados"] for r in resultados),
        "resultados": resultados,
        "errores": errores,
    }
