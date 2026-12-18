#!/usr/bin/env python3
"""
Núcleo de datos para el sistema de control de asistencia de reuniones de Google Meet.

Provee utilidades de normalización, lectura/escritura atómica de CSV,
evaluación de informes de Google Meet, ingesta y reproceso, consultas
históricas sobre reportes, gestión de lista.csv y escaneo de Descargas.
"""
import csv
import datetime
import io
import os
import posixpath
import re
import shutil
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

MINUTOS_MINIMOS = 155  # 2 h 35 min
MARGEN_CASI_MINUTOS = 10
ESTADOS_VALIDOS = ("A", "F", "J")
ETIQUETA_TIEMPO_MINIMO = "Tiempo mínimo considerado:"
COLUMNA_ESTADO_LISTA = "Estado"
ESTADO_LISTA_ACTIVO = "Activo"
ESTADO_LISTA_INACTIVO = "Inactivo"
_VALORES_ESTADO_INACTIVO = frozenset({
    "inactivo", "inactiva", "retirado", "retirada", "baja", "no", "false", "0",
})
DIAS_SEMANA = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")
DIAS_SEMANA_CORTOS = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")
EXTENSIONES_INFORME_SOPORTADAS = (".csv", ".xlsx", ".xlsm", ".ods")
_MAX_XML_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
_BUILTIN_TIME_FMTS = frozenset({18, 19, 20, 21, 45, 46, 47})

_CONECTORES_NOMBRE = frozenset({
    "del", "las", "los", "con", "sin", "por", "para", "san", "santa", "una", "uno",
})


# ---------------------------------------------------------------------------
# Helpers generales
# ---------------------------------------------------------------------------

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

    Soporta '02:15:00', '2 h 3 min', '1 hr 5 min 30 s', '45 min', decimales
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


def _contar_delimitador_fuera_comillas(linea, delimitador):
    """Cuenta apariciones de un delimitador fuera de comillas dobles."""
    en_comillas = False
    conteo = 0
    i = 0
    n = len(linea)
    while i < n:
        ch = linea[i]
        if ch == '"':
            if en_comillas and i + 1 < n and linea[i + 1] == '"':
                i += 2
                continue
            en_comillas = not en_comillas
        elif ch == delimitador and not en_comillas:
            conteo += 1
        i += 1
    return conteo


def _detectar_dialecto(muestra):
    texto = muestra or ""
    if len(texto) >= 4096 and not texto.endswith("\n") and "\n" in texto:
        texto = texto[:texto.rfind("\n")]
    lineas = [ln for ln in texto.splitlines() if ln.strip()]
    if not lineas:
        return csv.excel

    candidatos = (",", ";", "\t")
    muestra_lineas = lineas[:20]
    conteos_header = {d: _contar_delimitador_fuera_comillas(muestra_lineas[0], d) for d in candidatos}
    lineas_con_delim = {
        d: sum(1 for ln in muestra_lineas if _contar_delimitador_fuera_comillas(ln, d) > 0)
        for d in candidatos
    }
    conteos_totales = {
        d: sum(_contar_delimitador_fuera_comillas(ln, d) for ln in muestra_lineas)
        for d in candidatos
    }

    sniffed = None
    try:
        sniffed = csv.Sniffer().sniff("\n".join(muestra_lineas), delimiters=",;\t")
    except csv.Error:
        sniffed = None

    delim = sniffed.delimiter if sniffed is not None else None
    umbral_mayoria = max(1, (len(muestra_lineas) + 1) // 2)
    sniffed_pobre = (
        delim not in candidatos
        or (conteos_header.get(delim, 0) == 0 and max(conteos_header.values()) > 0)
        or (lineas_con_delim.get(delim, 0) < umbral_mayoria and max(lineas_con_delim.values()) > lineas_con_delim.get(delim, 0))
    )
    if sniffed_pobre:
        mejor = max(
            candidatos,
            key=lambda d: (lineas_con_delim[d], conteos_totales[d], conteos_header[d]),
        )
        if lineas_con_delim[mejor] > 0 or conteos_totales[mejor] > 0:
            delim = mejor
        else:
            delim = ","

    qchar = '"'
    skip_ws = getattr(sniffed, "skipinitialspace", False) if sniffed is not None else False

    class _DialectoCSV(csv.excel):
        delimiter = delim
        quotechar = qchar
        doublequote = True
        skipinitialspace = skip_ws

    return _DialectoCSV


def _decodificar_texto_csv(data):
    """Decodifica bytes de CSV soportando BOM UTF-16, UTF-8 (con o sin BOM), CP1252 y Latin-1."""
    if not data:
        return ""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def leer_csv(ruta):
    """Lee un CSV en UTF-8/CP1252/UTF-16 autodetectando el delimitador."""
    try:
        with open(ruta, "rb") as f:
            raw = f.read()
    except OSError as exc:
        raise ValueError(f"No se pudo leer el archivo '{ruta}': {exc}") from exc
    texto = _decodificar_texto_csv(raw)
    if not texto.strip():
        return []
    dialecto = _detectar_dialecto(texto[:8192])
    return list(csv.reader(io.StringIO(texto), dialecto))


def extension_informe_soportada(nombre):
    """Retorna la extensión en minúsculas si el nombre corresponde a un formato soportado, o None."""
    ext = os.path.splitext((nombre or "").strip())[1].lower()
    return ext if ext in EXTENSIONES_INFORME_SOPORTADAS else None


def _local_tag(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _attr_local(elem, nombre_local):
    if nombre_local in elem.attrib:
        return elem.attrib[nombre_local]
    sufijo = "}" + nombre_local
    for k, v in elem.attrib.items():
        if k.endswith(sufijo):
            return v
    return None


def _buscar_entrada_zip(zf, nombre):
    nombres = zf.namelist()
    if nombre in nombres:
        return nombre
    objetivo = nombre.replace("\\", "/").lstrip("/").lower()
    for n in nombres:
        if n.replace("\\", "/").lstrip("/").lower() == objetivo:
            return n
    return None


def _leer_entrada_zip(zf, nombre):
    real = _buscar_entrada_zip(zf, nombre)
    if real is None:
        raise KeyError(nombre)
    info = zf.getinfo(real)
    if info.file_size > _MAX_XML_UNCOMPRESSED_BYTES:
        raise ValueError("El archivo de hoja de cálculo excede el tamaño XML permitido.")
    with zf.open(info, "r") as f:
        data = f.read(_MAX_XML_UNCOMPRESSED_BYTES + 1)
    if len(data) > _MAX_XML_UNCOMPRESSED_BYTES:
        raise ValueError("El archivo de hoja de cálculo excede el tamaño XML permitido.")
    return data


def _texto_si_xlsx(elem):
    runs = [ch for ch in elem if _local_tag(ch.tag) == "r"]
    if runs:
        partes = []
        for r in runs:
            for ch in r:
                if _local_tag(ch.tag) == "t" and ch.text:
                    partes.append(ch.text)
        return "".join(partes)
    return "".join(ch.text for ch in elem if _local_tag(ch.tag) == "t" and ch.text)


def _es_formato_tiempo_excel(fmt_code):
    limpio = re.sub(r'"[^"]*"', "", fmt_code or "")
    limpio = re.sub(r"\[(?![hmsHMS]+\])[^\]]*\]", "", limpio).lower()
    if "y" in limpio or "d" in limpio:
        return False
    return "h" in limpio or "s" in limpio or "[m]" in limpio


def _formatear_tiempo_excel(valor_str):
    try:
        dias = float(valor_str)
    except ValueError:
        return valor_str
    if dias < 0:
        return valor_str
    total_seg = int(round(dias * 86400))
    horas, resto = divmod(total_seg, 3600)
    minutos, segundos = divmod(resto, 60)
    return f"{horas:02d}:{minutos:02d}:{segundos:02d}"


def _col_ref_a_indice(ref):
    letras = []
    for ch in ref:
        if ch.isalpha():
            letras.append(ch.upper())
        else:
            break
    if not letras:
        return -1
    idx = 0
    for ch in letras:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _resolver_hojas_xlsx(zf):
    hojas = []
    if _buscar_entrada_zip(zf, "xl/workbook.xml") and _buscar_entrada_zip(zf, "xl/_rels/workbook.xml.rels"):
        try:
            wb_root = ET.fromstring(_leer_entrada_zip(zf, "xl/workbook.xml"))
            rels_root = ET.fromstring(_leer_entrada_zip(zf, "xl/_rels/workbook.xml.rels"))
            rels_map = {}
            for rel in rels_root.iter():
                if _local_tag(rel.tag) == "Relationship":
                    rid_rel = rel.attrib.get("Id")
                    target = (rel.attrib.get("Target") or "").replace("\\", "/").lstrip("/")
                    if rid_rel and target:
                        if not target.lower().startswith("xl/"):
                            target = posixpath.normpath(posixpath.join("xl", target))
                        else:
                            target = posixpath.normpath(target)
                        rels_map[rid_rel] = target
            for elem in wb_root.iter():
                if _local_tag(elem.tag) == "sheet":
                    rid = _attr_local(elem, "id")
                    if rid and rid in rels_map:
                        real = _buscar_entrada_zip(zf, rels_map[rid])
                        if real and real not in hojas:
                            hojas.append(real)
        except (ET.ParseError, KeyError, ValueError):
            pass

    if not hojas:
        primera = _buscar_entrada_zip(zf, "xl/worksheets/sheet1.xml")
        if primera:
            hojas.append(primera)
        for n in sorted(zf.namelist()):
            nl = n.replace("\\", "/").lower()
            if nl.startswith("xl/worksheets/") and nl.endswith(".xml") and "/_rels/" not in nl and n not in hojas:
                hojas.append(n)
    if not hojas:
        raise ValueError("El archivo Excel (.xlsx) no contiene hojas de cálculo.")
    return hojas


def _leer_estilos_tiempo_xlsx(zf):
    if _buscar_entrada_zip(zf, "xl/styles.xml") is None:
        return []
    try:
        root = ET.fromstring(_leer_entrada_zip(zf, "xl/styles.xml"))
    except (ET.ParseError, KeyError, ValueError):
        return []
    custom_fmts = {}
    for elem in root.iter():
        if _local_tag(elem.tag) == "numFmt":
            fid = elem.attrib.get("numFmtId")
            code = elem.attrib.get("formatCode", "")
            if fid and fid.isdigit():
                custom_fmts[int(fid)] = code
    estilos = []
    for elem in root.iter():
        if _local_tag(elem.tag) == "cellXfs":
            for xf in elem:
                if _local_tag(xf.tag) == "xf":
                    fid_s = xf.attrib.get("numFmtId", "0")
                    fid = int(fid_s) if fid_s.isdigit() else 0
                    es_tiempo = fid in _BUILTIN_TIME_FMTS or _es_formato_tiempo_excel(custom_fmts.get(fid, ""))
                    estilos.append(es_tiempo)
            break
    return estilos


def _leer_hoja_xlsx(sheet_root, shared, estilos_tiempo, max_filas=None):
    filas = []
    for row in sheet_root.iter():
        if _local_tag(row.tag) != "row":
            continue
        fila = []
        col_actual = 0
        for c in row:
            if _local_tag(c.tag) != "c":
                continue
            ref = c.attrib.get("r", "")
            col_idx = _col_ref_a_indice(ref) if ref else -1
            if col_idx < 0:
                col_idx = col_actual
            col_actual = col_idx + 1

            t = c.attrib.get("t", "n")
            v_el = None
            is_el = None
            for ch in c:
                tag = _local_tag(ch.tag)
                if tag == "v":
                    v_el = ch
                elif tag == "is":
                    is_el = ch

            valor = ""
            if t == "s":
                if v_el is not None and v_el.text and v_el.text.strip().isdigit():
                    idx = int(v_el.text.strip())
                    if 0 <= idx < len(shared):
                        valor = shared[idx]
            elif t == "inlineStr":
                if is_el is not None:
                    valor = _texto_si_xlsx(is_el)
            elif t in ("str", "e"):
                valor = v_el.text if v_el is not None and v_el.text is not None else ""
            elif t == "b":
                if v_el is not None and v_el.text is not None:
                    valor = "TRUE" if v_el.text.strip() == "1" else "FALSE"
            else:
                raw_val = v_el.text.strip() if v_el is not None and v_el.text is not None else ""
                if raw_val and estilos_tiempo:
                    s_attr = c.attrib.get("s", "")
                    if s_attr.isdigit():
                        s_idx = int(s_attr)
                        if 0 <= s_idx < len(estilos_tiempo) and estilos_tiempo[s_idx]:
                            raw_val = _formatear_tiempo_excel(raw_val)
                valor = raw_val

            if col_idx >= len(fila):
                fila.extend([""] * (col_idx - len(fila) + 1))
            fila[col_idx] = valor

        while fila and not fila[-1]:
            fila.pop()
        if any(celda.strip() for celda in fila):
            filas.append(fila)
            if max_filas is not None and len(filas) >= max_filas:
                return filas
    return filas


def _leer_xlsx_desde_zip(zf, max_filas=None):
    hojas = _resolver_hojas_xlsx(zf)
    shared = []
    if _buscar_entrada_zip(zf, "xl/sharedStrings.xml") is not None:
        ss_root = ET.fromstring(_leer_entrada_zip(zf, "xl/sharedStrings.xml"))
        for elem in ss_root:
            if _local_tag(elem.tag) == "si":
                shared.append(_texto_si_xlsx(elem))

    estilos_tiempo = [] if max_filas is not None else _leer_estilos_tiempo_xlsx(zf)
    primera_no_vacia = None
    for hoja_path in hojas:
        sheet_root = ET.fromstring(_leer_entrada_zip(zf, hoja_path))
        filas = _leer_hoja_xlsx(sheet_root, shared, estilos_tiempo, max_filas=max_filas)
        if not filas:
            continue
        if primera_no_vacia is None:
            primera_no_vacia = filas
        if _indice_encabezado_meet(filas) is not None:
            return filas
    return primera_no_vacia or []


def _formatear_tiempo_ods(iso_dur):
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?", (iso_dur or "").strip())
    if not m:
        return iso_dur or ""
    h = int(m.group(1) or 0)
    mi = int(m.group(2) or 0)
    s = int(round(float(m.group(3) or 0)))
    return f"{h:02d}:{mi:02d}:{s:02d}"


def _leer_ods_desde_zip(zf, max_filas=None):
    if _buscar_entrada_zip(zf, "content.xml") is None:
        raise ValueError("El archivo ODS no contiene content.xml.")
    root = ET.fromstring(_leer_entrada_zip(zf, "content.xml"))
    tabla = None
    for elem in root.iter():
        if _local_tag(elem.tag) == "table":
            tabla = elem
            break
    if tabla is None:
        raise ValueError("El archivo ODS no contiene hojas de cálculo.")

    filas = []
    for row in tabla:
        if _local_tag(row.tag) != "table-row":
            continue
        fila = []
        pendientes_vacios = 0
        for cell in row:
            tag = _local_tag(cell.tag)
            if tag not in ("table-cell", "covered-table-cell"):
                continue
            rep_s = _attr_local(cell, "number-columns-repeated")
            rep = int(rep_s) if rep_s and rep_s.isdigit() else 1

            p_elems = [ch for ch in cell if _local_tag(ch.tag) == "p"]
            if p_elems:
                val = "\n".join("".join(p.itertext()) for p in p_elems)
            else:
                vtype = _attr_local(cell, "value-type")
                if vtype == "time":
                    tval = _attr_local(cell, "time-value")
                    val = _formatear_tiempo_ods(tval) if tval else ""
                else:
                    oval = _attr_local(cell, "value")
                    val = oval if oval is not None else ""

            if not val:
                pendientes_vacios += rep
            else:
                if pendientes_vacios:
                    fila.extend([""] * pendientes_vacios)
                    pendientes_vacios = 0
                fila.extend([val] * min(rep, 1000))

        if any(celda.strip() for celda in fila):
            rep_r_s = _attr_local(row, "number-rows-repeated")
            rep_r = min(int(rep_r_s) if rep_r_s and rep_r_s.isdigit() else 1, 1000)
            for _ in range(rep_r):
                filas.append(list(fila))
                if max_filas is not None and len(filas) >= max_filas:
                    return filas
    return filas


def _indice_encabezado_meet(filas, max_busqueda=20):
    """Retorna el índice de la primera fila (entre las primeras max_busqueda) con columnas correo y duración."""
    for idx, fila in enumerate(filas[:max_busqueda]):
        cols = _resolver_columnas(fila, [
            ("correo", ["correo", "email", "e-mail"]),
            ("dur", ["duracion", "duration", "tiempo"]),
        ])
        if cols["correo"] is not None and cols["dur"] is not None:
            return idx
    return None


def leer_filas_archivo(ruta, max_filas=None):
    """Lee un informe tabular (.csv, .xlsx, .xlsm, .ods) y devuelve filas de cadenas."""
    ext = os.path.splitext((ruta or "").strip())[1].lower()
    if ext == ".xls":
        raise ValueError("El formato .xls (Excel 97-2003) no es compatible; guárdalo como .xlsx, .ods o .csv.")
    if ext in (".xlsx", ".xlsm"):
        try:
            with zipfile.ZipFile(ruta, "r") as zf:
                return _leer_xlsx_desde_zip(zf, max_filas=max_filas)
        except (zipfile.BadZipFile, ET.ParseError) as exc:
            raise ValueError(f"El archivo Excel '{os.path.basename(ruta)}' está dañado o no es válido.") from exc
    if ext == ".ods":
        try:
            with zipfile.ZipFile(ruta, "r") as zf:
                return _leer_ods_desde_zip(zf, max_filas=max_filas)
        except (zipfile.BadZipFile, ET.ParseError) as exc:
            raise ValueError(f"El archivo ODS '{os.path.basename(ruta)}' está dañado o no es válido.") from exc
    return leer_csv(ruta)


def leer_filas_bytes(contenido_bytes, extension):
    """Lee filas desde bytes en memoria según la extensión (.xlsx, .xlsm, .ods)."""
    ext = (extension or "").strip().lower()
    if ext == ".xls":
        raise ValueError("El formato .xls (Excel 97-2003) no es compatible; guárdalo como .xlsx, .ods o .csv.")
    if ext not in (".xlsx", ".xlsm", ".ods"):
        raise ValueError(f"Formato no soportado para conversión tabular: '{ext}'.")
    try:
        with zipfile.ZipFile(io.BytesIO(contenido_bytes), "r") as zf:
            if ext in (".xlsx", ".xlsm"):
                return _leer_xlsx_desde_zip(zf)
            return _leer_ods_desde_zip(zf)
    except (zipfile.BadZipFile, ET.ParseError) as exc:
        raise ValueError(f"El archivo '{ext}' está dañado o no tiene un formato válido.") from exc


def _filas_a_csv_bytes(filas):
    """Serializa filas de texto a bytes CSV UTF-8 con BOM."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerows(filas)
    return buf.getvalue().encode("utf-8-sig")


def escribir_csv_atomico(ruta, encabezados, filas, prefijo_filas=None):
    """Escribe un CSV en utf-8-sig de forma atómica usando un archivo temporal y os.replace."""
    ruta_abs = os.path.abspath(ruta)
    directorio = os.path.dirname(ruta_abs)
    os.makedirs(directorio, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            newline="",
            encoding="utf-8-sig",
            dir=directorio,
            prefix=".tmp_",
            suffix=".csv",
            delete=False,
        ) as tmp:
            tmp_path = tmp.name
            writer = csv.writer(tmp)
            if prefijo_filas:
                writer.writerows(prefijo_filas)
            writer.writerow(encabezados)
            writer.writerows(filas)
            tmp.flush()
            try:
                os.fsync(tmp.fileno())
            except OSError:
                pass
        os.replace(tmp_path, ruta)
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise


def escribir_reporte_csv(ruta, encabezados, filas, minimo):
    """Escribe un reporte diario incluyendo en la cabecera el tiempo mínimo considerado."""
    prefijo = [[ETIQUETA_TIEMPO_MINIMO, formatear_minimo_considerado(minimo)]]
    escribir_csv_atomico(ruta, encabezados, filas, prefijo_filas=prefijo)


def _escribir_bytes_atomico(ruta, contenido_bytes):
    """Escribe bytes en disco de forma atómica usando un archivo temporal y os.replace."""
    ruta_abs = os.path.abspath(ruta)
    directorio = os.path.dirname(ruta_abs)
    os.makedirs(directorio, exist_ok=True)
    data = contenido_bytes.encode("utf-8-sig") if isinstance(contenido_bytes, str) else contenido_bytes
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=directorio,
            prefix=".tmp_",
            suffix=".csv",
            delete=False,
        ) as tmp:
            tmp_path = tmp.name
            tmp.write(data)
            tmp.flush()
            try:
                os.fsync(tmp.fileno())
            except OSError:
                pass
        os.replace(tmp_path, ruta)
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise


def primera_columna(encabezados, claves, excluir=None):
    """Retorna el índice de la primera columna cuyo encabezado normalizado contenga alguna clave."""
    excl = excluir or set()
    for i, h in enumerate(encabezados):
        if i in excl:
            continue
        nh = norm(h)
        if any(k in nh for k in claves):
            return i
    return None


def _resolver_columnas(encabezados, specs):
    """Asigna índices únicos por orden de prioridad en specs=[(campo, claves), ...]."""
    usados = set()
    cols = {}
    for campo, claves in specs:
        idx = primera_columna(encabezados, claves, excluir=usados)
        cols[campo] = idx
        if idx is not None:
            usados.add(idx)
    return cols


# ---------------------------------------------------------------------------
# Fechas y rutas
# ---------------------------------------------------------------------------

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
    candidatos = (
        os.path.join(raw_dir, nombre),
        os.path.join(raw_dir, nombre + ".csv"),
        os.path.join(base_dir, nombre),
    )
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


# ---------------------------------------------------------------------------
# Carga y evaluación
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Ingesta y reproceso
# ---------------------------------------------------------------------------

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
    reporte_existe = buscar_reporte_por_fecha(fecha, base_dir=base_dir) is not None

    if not sobrescribir and (raw_existe or reporte_existe):
        return {
            "conflicto": True,
            "fecha": f"{fecha:%d-%m-%Y}",
            "dia_semana": nombre_dia_semana(fecha),
            "archivo": archivo,
            "raw_existe": raw_existe,
            "reporte_existe": reporte_existe,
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

    tmp_valid = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", suffix=".csv", delete=False) as tmp:
            tmp_valid = tmp.name
            tmp.write(data)
            tmp.flush()
        eval_res = evaluar_asistencia(lista_ruta, tmp_valid, minimo=minimo, margen_casi=margen_casi)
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
        _escribir_bytes_atomico(raw_ruta, data)
    except Exception:
        # Revertir el reporte para no dejar reporte sin raw o datos mezclados.
        try:
            if previo is not None:
                _escribir_bytes_atomico(reporte_ruta, previo)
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


# ---------------------------------------------------------------------------
# Consultas sobre reportes/
# ---------------------------------------------------------------------------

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
    filas = [f for f in leer_csv(ruta) if any(c.strip() for c in f)]
    if not filas:
        return [], [], {}, {"prefijo_filas": [], "minimo_minutos": None}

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
        return [], [], {}, {
            "prefijo_filas": prefijo_filas,
            "minimo_minutos": minimo_minutos,
            "minimo_explicito": minimo_explicito,
        }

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

    return enc, datos, cols, {
        "prefijo_filas": prefijo_filas,
        "minimo_minutos": minimo_minutos,
        "minimo_explicito": minimo_explicito,
    }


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
            if c_norm:
                por_correo[c_norm] = reg  # un registro por correo y día (como obtener_matriz)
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

    return {
        "estudiante": {
            "apellidos": info["apellidos"],
            "nombres": info["nombres"],
            "correo": info["correo"],
            "activo": info.get("activo", True),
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


def exportar_consolidado(desde=None, hasta=None, base_dir="."):
    """Exporta un consolidado CSV en reportes/consolidado_<desde>_a_<hasta>.csv y devuelve su ruta."""
    matriz = obtener_matriz(desde=desde, hasta=hasta, base_dir=base_dir)
    resumen_est = consultar_estudiantes(desde=desde, hasta=hasta, base_dir=base_dir)
    rachas_por_correo = {
        norm(e["correo"]): (e["racha_faltas_actual"], e["racha_faltas_max"])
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
        "Asistencias",
        "Faltas",
        "Justificados",
        "Porcentaje (%)",
        "Racha Faltas Actual",
        "Racha Faltas Max",
    ] + fechas

    filas_csv = []
    for fila in matriz["filas"]:
        racha_act, racha_max = rachas_por_correo.get(norm(fila["correo"]), (0, 0))
        row = [
            fila["apellidos"],
            fila["nombres"],
            fila["correo"],
            fila["asistencias"],
            fila["faltas"],
            fila["justificados"],
            fila["porcentaje"],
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


# ---------------------------------------------------------------------------
# Gestión de lista.csv
# ---------------------------------------------------------------------------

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
            if _coincide_busqueda(q, p["apellidos"], p["nombres"], p["correo"], p["estado"])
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


def _validar_datos_participante(apellidos, nombres, correo):
    ape = (apellidos or "").strip()
    nom = (nombres or "").strip()
    cor = (correo or "").strip()
    if not ape or not nom or not cor:
        raise ValueError("Apellidos, nombres y correo son obligatorios.")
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
        if not cor_norm:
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

    _, filas_validas, nom_in, ape_in, cor_in, _, omitidos_dup_archivo, sin_correo = _parsear_lista_csv_bytes(
        contenido_bytes
    )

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
            "activos_resultante": len(nuevos),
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
        activos_resultante = len(filas_validas)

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


# ---------------------------------------------------------------------------
# Escaneo de Descargas
# ---------------------------------------------------------------------------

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
