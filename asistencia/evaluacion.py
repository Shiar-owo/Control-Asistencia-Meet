"""Carga de informes de Meet y lista base, evaluación de asistencia y auditoría."""

from .archivos import (
    _indice_encabezado_meet,
    _resolver_columnas,
    leer_csv,
    leer_filas_archivo,
)
from .constantes import _VALORES_ESTADO_INACTIVO, MARGEN_CASI_MINUTOS, MINUTOS_MINIMOS
from .texto_fechas import _tokens_nombre, fmt, norm, parse_duracion

def cargar_informe_detallado(ruta):
    """Carga un informe de Meet sumando reconexiones por correo normalizado."""
    filas = [f for f in leer_filas_archivo(ruta) if any(c.strip() for c in f)]
    if not filas:
        raise ValueError("El informe de Meet está vacío o no tiene encabezados.")
    idx_enc = _indice_encabezado_meet(filas)
    if idx_enc is None:
        raise ValueError("El informe de Meet debe tener columnas de correo y de duración.")
    enc = filas[idx_enc]
    cols = _resolver_columnas(enc, [
        ("correo", ["correo", "email", "e-mail"]),
        ("dur", ["duracion", "duration", "tiempo"]),
        ("nombre", ["nombre", "first name"]),
        ("apellido", ["apellido", "last name"]),
    ])
    correo_i = cols["correo"]
    dur_i = cols["dur"]
    nombre_i = cols["nombre"]
    apellido_i = cols["apellido"]

    por_correo = {}
    for fila in filas[idx_enc + 1:]:
        if len(fila) <= max(correo_i, dur_i):
            continue
        correo = norm(fila[correo_i])
        if not correo:
            continue
        minutos = parse_duracion(fila[dur_i])
        nom = fila[nombre_i].strip() if nombre_i is not None and nombre_i < len(fila) else ""
        ape = fila[apellido_i].strip() if apellido_i is not None and apellido_i < len(fila) else ""
        if correo not in por_correo:
            por_correo[correo] = {
                "correo": correo,
                "nombre": nom,
                "apellido": ape,
                "minutos": minutos,
                "conexiones": 1,
            }
        else:
            por_correo[correo]["minutos"] += minutos
            por_correo[correo]["conexiones"] += 1
            if not por_correo[correo]["nombre"] and nom:
                por_correo[correo]["nombre"] = nom
            if not por_correo[correo]["apellido"] and ape:
                por_correo[correo]["apellido"] = ape
    return por_correo


def cargar_informe(ruta):
    """Devuelve {correo_norm: minutos_totales} del informe de Meet."""
    detallado = cargar_informe_detallado(ruta)
    return {correo: info["minutos"] for correo, info in detallado.items()}


def cargar_participantes(ruta):
    """Devuelve (encabezado, datos, nom_i, ape_i, cor_i) del CSV de participantes."""
    filas = [f for f in leer_csv(ruta) if any(c.strip() for c in f)]
    if not filas:
        raise ValueError("lista.csv está vacío o no tiene encabezados.")
    enc = filas[0]
    cols = _resolver_columnas(enc, [
        ("nom", ["nombre"]),
        ("ape", ["apellido"]),
        ("cor", ["correo", "email", "e-mail"]),
    ])
    nom_i, ape_i, cor_i = cols["nom"], cols["ape"], cols["cor"]
    if nom_i is None or ape_i is None or cor_i is None:
        raise ValueError(
            'lista.csv debe tener encabezado con las columnas '
            '"Nombre", "Apellido" y una de correo (p. ej. "Dirección de correo electrónico").'
        )
    ancho = len(enc)
    datos = [(f + [""] * ancho)[:ancho] for f in filas[1:]]
    return enc, datos, nom_i, ape_i, cor_i


def _es_participante_activo(valor):
    """True si el valor de la columna Estado corresponde a un participante activo."""
    v = norm(valor)
    if not v:
        return True
    return v not in _VALORES_ESTADO_INACTIVO


def _indice_columna_estado(encabezados, excluir=None):
    """Retorna el índice de la columna Estado en lista.csv, o None si no existe."""
    excl = excluir or set()
    for i, h in enumerate(encabezados):
        if i in excl:
            continue
        if norm(h) in ("estado", "estado_lista", "estado lista"):
            return i
    return None


def _es_fila_activa(fila, est_i):
    """True si la fila de lista.csv representa un participante activo."""
    if est_i is None or est_i >= len(fila):
        return True
    return _es_participante_activo(fila[est_i])


def _cargar_participantes_con_estado(ruta):
    """Igual que cargar_participantes, añadiendo el índice de la columna Estado (o None)."""
    enc, datos, nom_i, ape_i, cor_i = cargar_participantes(ruta)
    est_i = _indice_columna_estado(enc, excluir={nom_i, ape_i, cor_i})
    return enc, datos, nom_i, ape_i, cor_i, est_i


def _calcular_fuera_de_lista(detallado_raw, correos_lista, registros):
    """Identifica asistentes de Meet que no están en lista.csv y sugiere posibles coincidencias."""
    ausentes = [r for r in registros if r["asistencia"] == "F"]
    fuera = []
    for correo_norm, info in detallado_raw.items():
        if correo_norm in correos_lista:
            continue
        texto_meet = f"{info['nombre']} {info['apellido']} {info['correo']}"
        es_monitor = "monitor" in norm(texto_meet)
        tokens_meet = _tokens_nombre(f"{info['nombre']} {info['apellido']}")
        coincidencias = []
        if tokens_meet:
            for aus in ausentes:
                tokens_aus = _tokens_nombre(f"{aus['apellidos']} {aus['nombres']}")
                comunes = tokens_meet & tokens_aus
                if comunes:
                    coincidencias.append({
                        "apellidos": aus["apellidos"],
                        "nombres": aus["nombres"],
                        "correo": aus["correo"],
                        "puntaje": len(comunes),
                    })
            coincidencias.sort(key=lambda c: (-c["puntaje"], norm(c["apellidos"]), norm(c["nombres"])))
        fuera.append({
            "nombre": info["nombre"],
            "apellido": info["apellido"],
            "correo": info["correo"],
            "minutos": round(info["minutos"], 2),
            "permanencia": fmt(info["minutos"]),
            "es_monitor": es_monitor,
            "posibles_coincidencias": coincidencias[:3],
        })
    fuera.sort(key=lambda x: (x["es_monitor"], -x["minutos"], x["correo"]))
    return fuera


def _es_casi_llego(estado, minutos, minimo, margen_casi, obs=""):
    """Regla única de 'casi llegó': F con permanencia (redondeada al minuto) en [minimo-margen, minimo).

    Se usa el minuto redondeado porque es lo que queda guardado en el reporte
    ('Permanencia'), de modo que evaluar y releer el reporte den el mismo resultado.
    """
    if estado != "F" or minutos is None or norm(obs).startswith("no aparece"):
        return False
    redondeado = int(round(minutos))
    return (minimo - margen_casi) <= redondeado < minimo


def evaluar_asistencia(ruta_lista_csv, ruta_informe_csv, minimo=MINUTOS_MINIMOS, margen_casi=MARGEN_CASI_MINUTOS):
    """Evalúa la asistencia cruzando lista.csv con el informe de Meet solo por correo normalizado."""
    detallado = cargar_informe_detallado(ruta_informe_csv)
    enc, filas, nom_i, ape_i, cor_i, est_i = _cargar_participantes_con_estado(ruta_lista_csv)
    indices_salida = [i for i in range(len(enc)) if i != est_i]

    evaluados = []
    correos_lista = set()
    for fila in filas:
        if not _es_fila_activa(fila, est_i):
            continue
        correo_norm = norm(fila[cor_i])
        if correo_norm:
            correos_lista.add(correo_norm)
        info = detallado.get(correo_norm)
        minutos = info["minutos"] if info is not None else None
        estado = "A" if minutos is not None and minutos >= minimo else "F"
        if minutos is None:
            obs = "No aparece en la lista de Meet"
        elif estado == "F":
            obs = f"Estuvo {fmt(minutos)}, menos de {fmt(minimo)}"
        else:
            obs = ""
        casi_llego = _es_casi_llego(estado, minutos, minimo, margen_casi, obs)
        perm_str = fmt(minutos or 0)
        fila_csv = [fila[i] for i in indices_salida] + [perm_str, estado, obs]
        reg = {
            "apellidos": fila[nom_i],
            "nombres": fila[ape_i],
            "correo": fila[cor_i],
            "permanencia": perm_str,
            "minutos": round(minutos or 0.0, 2),
            "asistencia": estado,
            "observaciones": obs,
            "casi_llego": casi_llego,
        }
        evaluados.append(((norm(fila[nom_i]), norm(fila[ape_i])), fila_csv, reg))

    evaluados.sort(key=lambda item: item[0])
    filas_csv = [item[1] for item in evaluados]
    registros = [item[2] for item in evaluados]

    total = len(registros)
    asistencias = sum(1 for r in registros if r["asistencia"] == "A")
    faltas = total - asistencias
    casi_cnt = sum(1 for r in registros if r["casi_llego"])

    resumen = {
        "total": total,
        "asistencias": asistencias,
        "faltas": faltas,
        "justificados": 0,
        "porcentaje": round(asistencias / total * 100, 1) if total else 0.0,
        "casi_llego": casi_cnt,
        "minimo": minimo,
        "minimo_fmt": fmt(minimo),
    }

    fuera_de_lista = _calcular_fuera_de_lista(detallado, correos_lista, registros)

    return {
        "encabezado_salida": [enc[i].strip() for i in indices_salida] + ["Permanencia", "Asistencia", "Observaciones"],
        "filas_csv": filas_csv,
        "registros": registros,
        "resumen": resumen,
        "fuera_de_lista": fuera_de_lista,
    }
