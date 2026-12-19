"""Pruebas unitarias de fechas, duraciones, dialectos CSV y formatos XLSX/ODS."""

import datetime
import os
import tempfile
import unittest

import asistencia
from tests.helpers import BaseWorkspaceTest, _bytes_csv, _crear_ods_bytes, _crear_xlsx_bytes, _escribir_csv

class TestFechasYDuraciones(unittest.TestCase):
    """Pruebas unitarias de extracción de fechas, parse_duracion y fmt."""

    def test_fecha_de_nombre_formatos(self):
        self.assertEqual(
            asistencia.fecha_de_nombre("Informe de asistencia a ano-bzrt-fpf (2026-12-08 15:39).csv"),
            datetime.date(2026, 12, 8),
        )
        self.assertEqual(
            asistencia.fecha_de_nombre("08-12-2026.csv"),
            datetime.date(2026, 12, 8),
        )
        self.assertEqual(
            asistencia.fecha_de_nombre("reporte_08-12-26.csv"),
            datetime.date(2026, 12, 8),
        )
        self.assertEqual(
            asistencia.fecha_de_nombre("/ruta/cualquiera/01-05-25.csv"),
            datetime.date(2025, 5, 1),
        )
        self.assertIsNone(asistencia.fecha_de_nombre("informe_sin_fecha.csv"))
        self.assertIsNone(asistencia.fecha_de_nombre("31-02-2026.csv"))

    def test_parse_duracion_y_fmt(self):
        self.assertAlmostEqual(asistencia.parse_duracion("02:15:00"), 135.0)
        self.assertAlmostEqual(asistencia.parse_duracion("02:34:30"), 154.5)
        self.assertAlmostEqual(asistencia.parse_duracion("2 h 40 min"), 160.0)
        self.assertAlmostEqual(asistencia.parse_duracion("1 hr 5 min 30 s"), 65.5)
        self.assertAlmostEqual(asistencia.parse_duracion("45 min"), 45.0)
        self.assertAlmostEqual(asistencia.parse_duracion(""), 0.0)

        self.assertEqual(asistencia.fmt(0), "0 h 00 min")
        self.assertEqual(asistencia.fmt(155), "2 h 35 min")
        self.assertEqual(asistencia.fmt(154.8), "2 h 35 min")
        self.assertEqual(asistencia.fmt(65.5), "1 h 06 min")



class TestFormatosExcelYOds(unittest.TestCase):
    ENC_MEET = ["Nombre", "Apellido", "Correo electrónico", "Duración"]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base_dir = self.tmp.name
        os.makedirs(os.path.join(self.base_dir, "raw"), exist_ok=True)
        _escribir_csv(
            os.path.join(self.base_dir, "lista.csv"),
            ["Nombre", "Apellido", "Dirección de correo electrónico"],
            [
                ["Pérez Gómez", "José Luis", "jperez@ejemplo.test"],
                ["Quispe Mamani", "Lucía Sofía", "lquispe@ejemplo.test"],
            ],
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_ingestar_xlsx_con_serial_tiempo_y_reprocesar(self):
        # 2 h 40 min = 9600 s / 86400 s = 0.111111111111
        xlsx_bytes = _crear_xlsx_bytes(
            [
                self.ENC_MEET,
                ["José Luis", "Pérez Gómez", "jperez@ejemplo.test", 9600 / 86400.0],
                ["Lucía Sofía", "Quispe Mamani", "lquispe@ejemplo.test", "1 h 10 min"],
            ],
            time_cells={(1, 3)},
        )
        res = asistencia.ingestar_informe("Informe (2026-12-08).xlsx", xlsx_bytes, base_dir=self.base_dir)
        self.assertFalse(res["conflicto"])
        self.assertEqual(res["fecha"], "08-12-2026")
        self.assertEqual(res["resumen"]["asistencias"], 1)
        self.assertEqual(res["resumen"]["faltas"], 1)
        self.assertTrue(os.path.isfile(os.path.join(self.base_dir, "raw", "08-12-2026.csv")))
        reproc = asistencia.reprocesar_dia("08-12-2026", minimo=60, base_dir=self.base_dir)
        self.assertEqual(reproc["resumen"]["asistencias"], 2)

    def test_ingestar_ods_y_escanear_descargas_multiformato(self):
        ods_bytes = _crear_ods_bytes(
            [
                self.ENC_MEET,
                ["José Luis", "Pérez Gómez", "jperez@ejemplo.test", "PT02H40M00S"],
            ],
            time_cells={(1, 3)},
        )
        xlsx_bytes = _crear_xlsx_bytes([
            self.ENC_MEET,
            ["Lucía Sofía", "Quispe Mamani", "lquispe@ejemplo.test", "3 h"],
        ])
        xlsx_ajeno = _crear_xlsx_bytes([["Producto", "Precio"], ["Cuaderno", "10"]])

        with tempfile.TemporaryDirectory() as dl:
            with open(os.path.join(dl, "meet 09-12-2026.ods"), "wb") as f:
                f.write(ods_bytes)
            with open(os.path.join(dl, "meet 10-12-2026.xlsx"), "wb") as f:
                f.write(xlsx_bytes)
            with open(os.path.join(dl, "~$meet 10-12-2026.xlsx"), "wb") as f:
                f.write(xlsx_bytes)
            with open(os.path.join(dl, "ventas 10-12-2026.xlsx"), "wb") as f:
                f.write(xlsx_ajeno)

            desc = asistencia.escanear_descargas(base_dir=self.base_dir, downloads_dir=dl)
            nombres = sorted(a["nombre"] for a in desc["archivos"])
            self.assertEqual(nombres, ["meet 09-12-2026.ods", "meet 10-12-2026.xlsx"])

        res_ods = asistencia.ingestar_informe("meet 09-12-2026.ods", ods_bytes, base_dir=self.base_dir)
        self.assertEqual(res_ods["resumen"]["asistencias"], 1)

    def test_xlsx_con_fila_titulo_previa_detectado_y_procesado(self):
        xlsx_con_titulo = _crear_xlsx_bytes([
            ["Informe de reunión - CEPRE"],
            ["Fecha: 16-12-2026"],
            self.ENC_MEET,
            ["José Luis", "Pérez Gómez", "jperez@ejemplo.test", "2 h 40 min"],
        ])
        with tempfile.TemporaryDirectory() as dl:
            ruta = os.path.join(dl, "clase_16-12-2026.xlsx")
            with open(ruta, "wb") as f:
                f.write(xlsx_con_titulo)
            desc = asistencia.escanear_descargas(base_dir=self.base_dir, downloads_dir=dl)
            self.assertEqual([a["nombre"] for a in desc["archivos"]], ["clase_16-12-2026.xlsx"])
        res = asistencia.ingestar_informe("clase_16-12-2026.xlsx", xlsx_con_titulo, base_dir=self.base_dir)
        self.assertEqual(res["resumen"]["asistencias"], 1)

    def test_rechaza_xls_legado_con_mensaje_claro(self):
        with self.assertRaises(ValueError) as cm:
            asistencia.ingestar_informe("08-12-2026.xls", b"dummy", base_dir=self.base_dir)
        self.assertIn(".xls", str(cm.exception))




class TestAuditoriaArchivos(BaseWorkspaceTest):
    """Pruebas de dialecto CSV y parseo extendido de duraciones."""

    def test_dialecto_fuerza_comillas_dobles(self):
        d = asistencia._detectar_dialecto("a;b'c;d\n1;2'x;3\n")
        self.assertEqual(d.quotechar, '"')
        self.assertEqual(d.delimiter, ";")

    def test_parse_duracion_extendido(self):
        casos = {
            "1.5 h": 90.0, "1,5 h": 90.0, "45,5 min": 45.5,
            "1 hour 5 minutes 30 seconds": 65.5, "2 hours": 120.0,
            "10 sec": 10 / 60, "3 secs": 3 / 60, "1h30m": 90.0,
            "2h5m30s": 125.5, "2 h 40 min": 160.0, "02:15:00": 135.0,
            "02:40": 160.0, "02:75": 0.0,
        }
        for texto, esperado in casos.items():
            self.assertAlmostEqual(asistencia.parse_duracion(texto), esperado, msg=texto)

    def test_ods_tiempo_con_text_p_hh_mm_y_multihoja(self):
        import io
        import zipfile

        content_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<office:document-content '
            'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
            'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
            'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
            '<office:body><office:spreadsheet>'
            '<table:table table:name="Resumen">'
            '<table:table-row><table:table-cell office:value-type="string"><text:p>Portada</text:p></table:table-cell></table:table-row>'
            '</table:table>'
            '<table:table table:name="Asistencia">'
            '<table:table-row>'
            '<table:table-cell office:value-type="string"><text:p>Nombre</text:p></table:table-cell>'
            '<table:table-cell office:value-type="string"><text:p>Apellido</text:p></table:table-cell>'
            '<table:table-cell office:value-type="string"><text:p>Correo electrónico</text:p></table:table-cell>'
            '<table:table-cell office:value-type="string"><text:p>Duración</text:p></table:table-cell>'
            '</table:table-row>'
            '<table:table-row>'
            '<table:table-cell office:value-type="string"><text:p>José Luis</text:p></table:table-cell>'
            '<table:table-cell office:value-type="string"><text:p>Pérez Gómez</text:p></table:table-cell>'
            '<table:table-cell office:value-type="string"><text:p>jperez@ejemplo.test</text:p></table:table-cell>'
            '<table:table-cell office:value-type="time" office:time-value="PT02H40M00S"><text:p>02:40</text:p></table:table-cell>'
            '</table:table-row>'
            '</table:table>'
            '</office:spreadsheet></office:body></office:document-content>'
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("content.xml", content_xml)

        res = asistencia.ingestar_informe("meet 18-12-2026.ods", buf.getvalue(), base_dir=self.base_dir)
        self.assertEqual(res["resumen"]["asistencias"], 1)
        por_c = {r["correo"]: r for r in res["registros"]}
        self.assertAlmostEqual(por_c["jperez@ejemplo.test"]["minutos"], 160.0)
