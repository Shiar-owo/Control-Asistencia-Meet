"""Utilidades y clase base compartida para las pruebas del núcleo."""

import csv
import io
import os
import tempfile
import unittest

import asistencia

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT_PATH = os.path.join(REPO_ROOT, "script_asistencia.py")


def _escribir_csv(ruta, encabezados, filas, delimitador=","):
    os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    with open(ruta, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=delimitador)
        writer.writerow(encabezados)
        writer.writerows(filas)


def _bytes_csv(encabezados, filas, delimitador=","):
    import io

    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=delimitador)
    writer.writerow(encabezados)
    writer.writerows(filas)
    return buf.getvalue().encode("utf-8-sig")


def _leer_csv(ruta):
    with open(ruta, newline="", encoding="utf-8-sig") as f:
        return list(csv.reader(f))


class BaseWorkspaceTest(unittest.TestCase):
    """Clase base que prepara un directorio temporal aislado por prueba."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base_dir = self._tmp.name
        self.enc_lista = ["Apellido", "Nombre", "Dirección de correo electrónico"]
        # Nota: en lista.csv la columna "Nombre" tiene apellidos y "Apellido" tiene nombres.
        self.participantes_base = [
            ["José Luis", "Pérez Gómez", "jperez@ejemplo.test"],
            ["Lucía Sofía", "Quispe Mamani", "lquispe@ejemplo.test"],
            ["Carlos Eduardo", "Ramírez Díaz", "cramirez@ejemplo.test"],
            ["Ana María", "Torres Vega", "atorres@ejemplo.test"],
        ]
        _escribir_csv(
            os.path.join(self.base_dir, "lista.csv"),
            self.enc_lista,
            self.participantes_base,
        )

    def tearDown(self):
        self._tmp.cleanup()


def _col_letra(idx):
    s = ""
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        s = chr(ord("A") + rem) + s
    return s


def _crear_xlsx_bytes(filas, time_cells=None):
    """Construye un .xlsx mínimo válido en memoria con sharedStrings y styles opcionales."""
    import io
    import zipfile
    from xml.sax.saxutils import escape

    time_cells = time_cells or set()
    strings = []
    str_idx = {}

    def _get_si(texto):
        if texto not in str_idx:
            str_idx[texto] = len(strings)
            strings.append(texto)
        return str_idx[texto]

    rows_xml = []
    for r_i, fila in enumerate(filas, start=1):
        cells_xml = []
        for c_i, val in enumerate(fila):
            ref = f"{_col_letra(c_i)}{r_i}"
            if (r_i - 1, c_i) in time_cells:
                cells_xml.append(f'<c r="{ref}" s="1"><v>{val}</v></c>')
            else:
                si = _get_si(str(val))
                cells_xml.append(f'<c r="{ref}" t="s"><v>{si}</v></c>')
        rows_xml.append(f'<row r="{r_i}">{"".join(cells_xml)}</row>')

    si_xml = "".join(f"<si><t>{escape(s)}</t></si>" for s in strings)
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Asistencia" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>'
    )
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<numFmts count="1"><numFmt numFmtId="164" formatCode="[h]:mm:ss"/></numFmts>'
        '<cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="164"/></cellXfs></styleSheet>'
    )
    ss_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(strings)}" uniqueCount="{len(strings)}">'
        f"{si_xml}</sst>"
    )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(rows_xml)}</sheetData></worksheet>'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/sharedStrings.xml", ss_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def _crear_ods_bytes(filas, time_cells=None):
    """Construye un .ods mínimo válido en memoria."""
    import io
    import zipfile
    from xml.sax.saxutils import escape

    time_cells = time_cells or set()
    rows_xml = []
    for r_i, fila in enumerate(filas):
        cells_xml = []
        for c_i, val in enumerate(fila):
            if (r_i, c_i) in time_cells:
                cells_xml.append(
                    f'<table:table-cell office:value-type="time" office:time-value="{escape(str(val))}"/>'
                )
            else:
                cells_xml.append(
                    f'<table:table-cell office:value-type="string"><text:p>{escape(str(val))}</text:p></table:table-cell>'
                )
        cells_xml.append('<table:table-cell table:number-columns-repeated="500"/>')
        rows_xml.append(f'<table:table-row>{"".join(cells_xml)}</table:table-row>')

    content_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<office:document-content '
        'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
        '<office:body><office:spreadsheet>'
        f'<table:table table:name="Meet">{"".join(rows_xml)}</table:table>'
        '</office:spreadsheet></office:body></office:document-content>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("content.xml", content_xml)
    return buf.getvalue()
