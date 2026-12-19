"""Lectura y escritura atómica de archivos CSV, XLSX y ODS."""

import csv
import io
import os
import posixpath
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile

from .constantes import (
    _BUILTIN_TIME_FMTS,
    _MAX_XML_UNCOMPRESSED_BYTES,
    ETIQUETA_TIEMPO_MINIMO,
    EXTENSIONES_INFORME_SOPORTADAS,
)
from .texto_fechas import formatear_minimo_considerado, norm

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


def _leer_tabla_ods(tabla, max_filas=None):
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

            vtype = _attr_local(cell, "value-type")
            tval = _attr_local(cell, "time-value") if vtype == "time" else None
            if vtype == "time" and tval:
                val = _formatear_tiempo_ods(tval)
            else:
                p_elems = [ch for ch in cell if _local_tag(ch.tag) == "p"]
                if p_elems:
                    val = "\n".join("".join(p.itertext()) for p in p_elems)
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


def _leer_ods_desde_zip(zf, max_filas=None):
    if _buscar_entrada_zip(zf, "content.xml") is None:
        raise ValueError("El archivo ODS no contiene content.xml.")
    root = ET.fromstring(_leer_entrada_zip(zf, "content.xml"))
    tablas = [elem for elem in root.iter() if _local_tag(elem.tag) == "table"]
    if not tablas:
        raise ValueError("El archivo ODS no contiene hojas de cálculo.")

    primera_no_vacia = None
    for tabla in tablas:
        filas = _leer_tabla_ods(tabla, max_filas=max_filas)
        if not filas:
            continue
        if primera_no_vacia is None:
            primera_no_vacia = filas
        if _indice_encabezado_meet(filas) is not None:
            return filas
    return primera_no_vacia or []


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
