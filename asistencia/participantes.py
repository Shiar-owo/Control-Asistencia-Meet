"""Gestión CRUD de lista.csv, respaldos automáticos e importación CSV."""

import datetime
import os
import re
import shutil
import tempfile

from .archivos import escribir_csv_atomico
from .constantes import COLUMNA_ESTADO_LISTA, ESTADO_LISTA_ACTIVO, ESTADO_LISTA_INACTIVO
from .evaluacion import _cargar_participantes_con_estado, _es_fila_activa, cargar_participantes
from .rutas import ruta_lista
from .texto_fechas import _coincide_busqueda, norm

def listar_participantes(q=None, base_dir="."):
    """Lista los participantes de lista.csv respetando Nombre->apellidos y Apellido->nombres."""
    ruta = ruta_lista(base_dir=base_dir)
    _, datos, nom_i, ape_i, cor_i, est_i = _cargar_participantes_con_estado(ruta)
    participantes = []
    for fila in datos:
        activo = _es_fila_activa(fila, est_i)
        participantes.append({
            "apellidos": fila[nom_i],
            "nombres": fila[ape_i],
            "correo": fila[cor_i],
            "activo": activo,
            "estado": ESTADO_LISTA_ACTIVO if activo else ESTADO_LISTA_INACTIVO,
        })
    if q and q.strip():
        participantes = [
            p for p in participantes
            if _coincide_busqueda(q, p["apellidos"], p["nombres"], p["correo"])
        ]
    participantes.sort(key=lambda p: (norm(p["apellidos"]), norm(p["nombres"])))
    return participantes


def respaldar_lista(base_dir="."):
    """Copia lista.csv a .backups/lista_YYYYMMDD_HHMMSS.csv (con sufijo si ya existe)."""
    origen = ruta_lista(base_dir=base_dir)
    backups_dir = os.path.join(base_dir, ".backups")
    os.makedirs(backups_dir, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    destino = os.path.join(backups_dir, f"lista_{stamp}.csv")
    idx = 1
    while os.path.exists(destino):
        destino = os.path.join(backups_dir, f"lista_{stamp}_{idx}.csv")
        idx += 1
    shutil.copy2(origen, destino)
    return destino


_EMAIL_BASICO_RE = re.compile(r"^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$")


def _es_correo_valido(correo):
    return bool(_EMAIL_BASICO_RE.fullmatch((correo or "").strip()))


def _validar_datos_participante(apellidos, nombres, correo):
    ape = (apellidos or "").strip()
    nom = (nombres or "").strip()
    cor = (correo or "").strip()
    if not ape or not nom or not cor:
        raise ValueError("Apellidos, nombres y correo son obligatorios.")
    if not _es_correo_valido(cor):
        raise ValueError(f"El correo '{cor}' no tiene un formato válido.")
    return ape, nom, cor


def agregar_participante(apellidos, nombres, correo, base_dir="."):
    """Agrega un participante único a lista.csv previo respaldo y escritura atómica."""
    ape, nom, cor = _validar_datos_participante(apellidos, nombres, correo)
    try:
        ruta = ruta_lista(base_dir=base_dir)
    except FileNotFoundError:
        # Primera vez: crear lista.csv con el encabezado estándar.
        ruta = os.path.join(base_dir, "lista.csv")
        escribir_csv_atomico(ruta, ["Nombre", "Apellido", "Correo"], [[ape, nom, cor]])
        return {"apellidos": ape, "nombres": nom, "correo": cor, "activo": True, "estado": ESTADO_LISTA_ACTIVO}
    enc, datos, nom_i, ape_i, cor_i, est_i = _cargar_participantes_con_estado(ruta)
    cor_norm = norm(cor)
    if any(norm(fila[cor_i]) == cor_norm for fila in datos):
        raise ValueError(f"Ya existe un participante con el correo '{cor}'.")

    respaldar_lista(base_dir=base_dir)
    nueva = [""] * len(enc)
    nueva[nom_i] = ape
    nueva[ape_i] = nom
    nueva[cor_i] = cor
    if est_i is not None:
        nueva[est_i] = ESTADO_LISTA_ACTIVO
    datos.append(nueva)
    datos.sort(key=lambda r: (norm(r[nom_i]), norm(r[ape_i])))
    escribir_csv_atomico(ruta, [c.strip() for c in enc], datos)
    return {"apellidos": ape, "nombres": nom, "correo": cor, "activo": True, "estado": ESTADO_LISTA_ACTIVO}


def editar_participante(correo_original, apellidos, nombres, correo_nuevo, base_dir=".", activo=None):
    """Actualiza un participante en lista.csv identificado por correo_original previo respaldo."""
    ape, nom, cor_nuevo = _validar_datos_participante(apellidos, nombres, correo_nuevo)
    orig_norm = norm(correo_original)
    if not orig_norm:
        raise ValueError("Debe indicar el correo original del participante.")

    ruta = ruta_lista(base_dir=base_dir)
    enc, datos, nom_i, ape_i, cor_i, est_i = _cargar_participantes_con_estado(ruta)

    objetivo = None
    for fila in datos:
        if norm(fila[cor_i]) == orig_norm:
            objetivo = fila
            break
    if objetivo is None:
        raise ValueError(f"No se encontró participante con correo '{correo_original}'.")

    nuevo_norm = norm(cor_nuevo)
    if nuevo_norm != orig_norm:
        if any(norm(fila[cor_i]) == nuevo_norm for fila in datos):
            raise ValueError(f"Ya existe otro participante con el correo '{cor_nuevo}'.")

    respaldar_lista(base_dir=base_dir)
    objetivo[nom_i] = ape
    objetivo[ape_i] = nom
    objetivo[cor_i] = cor_nuevo

    if activo is not None:
        es_activo = bool(activo)
        if not es_activo and est_i is None:
            enc = list(enc) + [COLUMNA_ESTADO_LISTA]
            est_i = len(enc) - 1
            for fila in datos:
                fila.append(ESTADO_LISTA_ACTIVO)
        if est_i is not None:
            objetivo[est_i] = ESTADO_LISTA_ACTIVO if es_activo else ESTADO_LISTA_INACTIVO
    else:
        es_activo = _es_fila_activa(objetivo, est_i)

    datos.sort(key=lambda r: (norm(r[nom_i]), norm(r[ape_i])))
    escribir_csv_atomico(ruta, [c.strip() for c in enc], datos)
    return {
        "apellidos": ape,
        "nombres": nom,
        "correo": cor_nuevo,
        "activo": es_activo,
        "estado": ESTADO_LISTA_ACTIVO if es_activo else ESTADO_LISTA_INACTIVO,
    }


def eliminar_participante(correo, base_dir="."):
    """Elimina un participante de lista.csv por correo normalizado previo respaldo."""
    cor_norm = norm(correo)
    if not cor_norm:
        raise ValueError("Debe indicar el correo del participante a eliminar.")

    ruta = ruta_lista(base_dir=base_dir)
    enc, datos, nom_i, ape_i, cor_i = cargar_participantes(ruta)

    eliminado = None
    restantes = []
    for fila in datos:
        if norm(fila[cor_i]) == cor_norm and eliminado is None:
            eliminado = {
                "apellidos": fila[nom_i],
                "nombres": fila[ape_i],
                "correo": fila[cor_i],
            }
        else:
            restantes.append(fila)

    if eliminado is None:
        raise ValueError(f"No se encontró participante con correo '{correo}'.")

    respaldar_lista(base_dir=base_dir)
    escribir_csv_atomico(ruta, [c.strip() for c in enc], restantes)
    return eliminado


def _parsear_lista_csv_bytes(contenido_bytes):
    """Valida y normaliza bytes de un CSV de lista base sin tocar disco permanente."""
    data = contenido_bytes.encode("utf-8-sig") if isinstance(contenido_bytes, str) else contenido_bytes
    if not data or not data.strip():
        raise ValueError("El archivo CSV de lista está vacío.")

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", suffix=".csv", delete=False) as tmp:
            tmp_path = tmp.name
            tmp.write(data)
            tmp.flush()
        enc_in, datos_in, nom_in, ape_in, cor_in, est_in = _cargar_participantes_con_estado(tmp_path)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    filas_validas = []
    vistos_in = set()
    omitidos_dup_archivo = 0
    sin_correo = 0
    for fila in datos_in:
        fila = [(c or "").strip() for c in fila]
        cor_norm = norm(fila[cor_in])
        if not cor_norm or not _es_correo_valido(fila[cor_in]):
            sin_correo += 1
            continue
        if cor_norm in vistos_in:
            omitidos_dup_archivo += 1
            continue
        vistos_in.add(cor_norm)
        filas_validas.append(fila)

    if not filas_validas:
        raise ValueError("El archivo CSV no contiene participantes con correo válido.")

    return enc_in, filas_validas, nom_in, ape_in, cor_in, est_in, omitidos_dup_archivo, sin_correo


def previsualizar_importar_lista_csv(contenido_bytes, modo="combinar", base_dir="."):
    """Calcula quiénes se agregarán, desactivarán o reactivarán al importar un CSV sin modificar disco."""
    modo_norm = (modo or "combinar").strip().lower()
    if modo_norm not in ("reemplazar", "combinar"):
        raise ValueError("El modo de importación debe ser 'reemplazar' o 'combinar'.")

    _, filas_validas, nom_in, ape_in, cor_in, est_in, omitidos_dup_archivo, sin_correo = _parsear_lista_csv_bytes(
        contenido_bytes
    )
    activos_in = sum(1 for f in filas_validas if _es_fila_activa(f, est_in))

    try:
        ruta_existente = ruta_lista(base_dir=base_dir)
    except FileNotFoundError:
        ruta_existente = None

    if ruta_existente is None:
        nuevos = [
            {"apellidos": f[nom_in], "nombres": f[ape_in], "correo": f[cor_in]}
            for f in filas_validas
        ]
        nuevos.sort(key=lambda p: (norm(p["apellidos"]), norm(p["nombres"])))
        return {
            "ok": True,
            "modo": modo_norm,
            "lista_existe": False,
            "total_actual": 0,
            "activos_actual": 0,
            "inactivos_actual": 0,
            "total_archivo": len(filas_validas),
            "nuevos": nuevos,
            "desactivados": [],
            "reactivados": [],
            "ya_inactivos": [],
            "mantenidos_count": 0,
            "omitidos_duplicados": omitidos_dup_archivo,
            "omitidos_sin_correo": sin_correo,
            "total_resultante": len(nuevos),
            "activos_resultante": activos_in,
        }

    _, datos_ex, nom_ex, ape_ex, cor_ex, est_ex = _cargar_participantes_con_estado(ruta_existente)
    existentes_por_correo = {}
    activos_actual = 0
    inactivos_actual = 0
    for fila in datos_ex:
        c_norm = norm(fila[cor_ex])
        if not c_norm:
            continue
        activo = _es_fila_activa(fila, est_ex)
        if activo:
            activos_actual += 1
        else:
            inactivos_actual += 1
        existentes_por_correo[c_norm] = {
            "apellidos": (fila[nom_ex] or "").strip(),
            "nombres": (fila[ape_ex] or "").strip(),
            "correo": (fila[cor_ex] or "").strip(),
            "activo": activo,
        }

    correos_in = {norm(f[cor_in]) for f in filas_validas}
    nuevos = []
    reactivados = []
    mantenidos_count = 0
    omitidos_duplicados = omitidos_dup_archivo
    for fila in filas_validas:
        c_norm = norm(fila[cor_in])
        ex = existentes_por_correo.get(c_norm)
        if ex is None:
            nuevos.append({
                "apellidos": fila[nom_in],
                "nombres": fila[ape_in],
                "correo": fila[cor_in],
            })
        else:
            omitidos_duplicados += 1
            if not ex["activo"]:
                reactivados.append({
                    "apellidos": ex["apellidos"],
                    "nombres": ex["nombres"],
                    "correo": ex["correo"],
                })
            else:
                mantenidos_count += 1

    desactivados = []
    ya_inactivos = []
    for c_norm, ex in existentes_por_correo.items():
        if c_norm not in correos_in:
            item = {
                "apellidos": ex["apellidos"],
                "nombres": ex["nombres"],
                "correo": ex["correo"],
            }
            if ex["activo"]:
                desactivados.append(item)
            else:
                ya_inactivos.append(item)

    clave_orden = lambda p: (norm(p["apellidos"]), norm(p["nombres"]))
    nuevos.sort(key=clave_orden)
    desactivados.sort(key=clave_orden)
    reactivados.sort(key=clave_orden)
    ya_inactivos.sort(key=clave_orden)

    total_actual = len(datos_ex)
    if modo_norm == "combinar":
        total_resultante = total_actual + len(nuevos)
        activos_resultante = mantenidos_count + len(reactivados) + len(nuevos)
    else:
        total_resultante = len(filas_validas)
        activos_resultante = activos_in

    return {
        "ok": True,
        "modo": modo_norm,
        "lista_existe": True,
        "total_actual": total_actual,
        "activos_actual": activos_actual,
        "inactivos_actual": inactivos_actual,
        "total_archivo": len(filas_validas),
        "nuevos": nuevos,
        "desactivados": desactivados,
        "reactivados": reactivados,
        "ya_inactivos": ya_inactivos,
        "mantenidos_count": mantenidos_count,
        "omitidos_duplicados": omitidos_duplicados,
        "omitidos_sin_correo": sin_correo,
        "total_resultante": total_resultante,
        "activos_resultante": activos_resultante,
    }


def importar_lista_csv(contenido_bytes, modo="reemplazar", base_dir="."):
    """Importa participantes a lista.csv desde bytes CSV en modo 'reemplazar' o 'combinar'."""
    modo_norm = (modo or "reemplazar").strip().lower()
    if modo_norm not in ("reemplazar", "combinar"):
        raise ValueError("El modo de importación debe ser 'reemplazar' o 'combinar'.")

    enc_in, filas_validas, nom_in, ape_in, cor_in, est_in, omitidos, sin_correo = _parsear_lista_csv_bytes(
        contenido_bytes
    )

    try:
        ruta_existente = ruta_lista(base_dir=base_dir)
    except FileNotFoundError:
        ruta_existente = None

    respaldo_nombre = None
    if ruta_existente:
        respaldo_ruta = respaldar_lista(base_dir=base_dir)
        respaldo_nombre = os.path.basename(respaldo_ruta)
        destino = ruta_existente
    else:
        destino = os.path.join(base_dir, "lista.csv")

    desactivados = 0
    reactivados = 0

    if modo_norm == "combinar" and ruta_existente:
        enc_ex, datos_ex, nom_ex, ape_ex, cor_ex, est_ex = _cargar_participantes_con_estado(ruta_existente)
        enc_ex = [c.strip() for c in enc_ex]
        final_rows = [[(c or "").strip() for c in f] for f in datos_ex]

        correos_in = {norm(f[cor_in]) for f in filas_validas}
        habra_inactivos = any(
            norm(f[cor_ex]) not in correos_in
            for f in final_rows
            if norm(f[cor_ex])
        )
        if est_ex is None and habra_inactivos:
            enc_ex.append(COLUMNA_ESTADO_LISTA)
            est_ex = len(enc_ex) - 1
            for f in final_rows:
                f.append(ESTADO_LISTA_ACTIVO)

        correos_ex = set()
        for f in final_rows:
            c_norm = norm(f[cor_ex])
            if not c_norm:
                continue
            correos_ex.add(c_norm)
            estaba_activo = _es_fila_activa(f, est_ex)
            if c_norm in correos_in:
                if est_ex is not None:
                    f[est_ex] = ESTADO_LISTA_ACTIVO
                if not estaba_activo:
                    reactivados += 1
            else:
                if est_ex is not None:
                    f[est_ex] = ESTADO_LISTA_INACTIVO
                if estaba_activo:
                    desactivados += 1

        idx_in = {}
        for j, h in enumerate(enc_in):
            idx_in.setdefault(norm(h), j)
        claves_in = {nom_in, ape_in, cor_in}
        if est_in is not None:
            claves_in.add(est_in)
        claves_ex = {nom_ex, ape_ex, cor_ex}
        if est_ex is not None:
            claves_ex.add(est_ex)

        agregados = 0
        for fila in filas_validas:
            cor_norm = norm(fila[cor_in])
            if cor_norm in correos_ex:
                omitidos += 1
                continue
            correos_ex.add(cor_norm)
            nueva = [""] * len(enc_ex)
            nueva[nom_ex] = fila[nom_in]
            nueva[ape_ex] = fila[ape_in]
            nueva[cor_ex] = fila[cor_in]
            if est_ex is not None:
                nueva[est_ex] = ESTADO_LISTA_ACTIVO
            for j, h in enumerate(enc_ex):
                if j in claves_ex:
                    continue
                k = idx_in.get(norm(h))
                if k is not None and k not in claves_in:
                    nueva[j] = fila[k]
            final_rows.append(nueva)
            agregados += 1
        final_rows.sort(key=lambda r: (norm(r[nom_ex]), norm(r[ape_ex])))
        escribir_csv_atomico(destino, enc_ex, final_rows)
    else:
        final_rows = sorted(filas_validas, key=lambda r: (norm(r[nom_in]), norm(r[ape_in])))
        agregados = len(final_rows)
        escribir_csv_atomico(destino, [c.strip() for c in enc_in], final_rows)

    participantes_res = listar_participantes(base_dir=base_dir)
    activos_res = sum(1 for p in participantes_res if p["activo"])
    inactivos_res = len(participantes_res) - activos_res

    return {
        "ok": True,
        "modo": modo_norm,
        "total": len(final_rows),
        "agregados": agregados,
        "desactivados": desactivados,
        "reactivados": reactivados,
        "activos": activos_res,
        "inactivos": inactivos_res,
        "omitidos_duplicados": omitidos,
        "omitidos_sin_correo": sin_correo,
        "respaldo": respaldo_nombre,
        "ruta": destino,
        "participantes": participantes_res,
    }
