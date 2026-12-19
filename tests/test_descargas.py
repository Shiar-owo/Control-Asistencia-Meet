"""Pruebas de escaneo de Descargas y CLI script_asistencia.py."""

import os
import subprocess
import sys
import tempfile
import time

import asistencia
from tests.helpers import (
    REPO_ROOT,
    SCRIPT_PATH,
    BaseWorkspaceTest,
    _bytes_csv,
    _escribir_csv,
    _leer_csv,
)

class TestDescargasYCLI(BaseWorkspaceTest):
    """Pruebas de escanear_descargas() y ejecución CLI de script_asistencia.py."""

    def test_escanear_descargas_simulada(self):
        # Simular un reporte ya procesado para 08-12-2026
        _escribir_csv(
            os.path.join(self.base_dir, "reportes", "08-12-2026.csv"),
            ["Apellido", "Nombre", "Correo", "Permanencia", "Asistencia", "Observaciones"],
            [["José", "Pérez", "jperez@ejemplo.test", "2 h 40 min", "A", ""]],
        )

        with tempfile.TemporaryDirectory() as dl_dir:
            f_procesado = os.path.join(dl_dir, "Informe de asistencia (2026-12-08 10:00).csv")
            f_pendiente = os.path.join(dl_dir, "12-12-2026.csv")
            f_sin_fecha = os.path.join(dl_dir, "meet_export.csv")
            f_invalido = os.path.join(dl_dir, "otro_sin_fecha.csv")
            f_oculto = os.path.join(dl_dir, ".oculto.csv")

            _escribir_csv(f_procesado, ["Correo electrónico", "Duración"], [["jperez@ejemplo.test", "2 h 40 min"]])
            _escribir_csv(f_pendiente, ["Email", "Duration"], [["lquispe@ejemplo.test", "2 h 40 min"]])
            _escribir_csv(f_sin_fecha, ["Correo", "Tiempo"], [["cramirez@ejemplo.test", "2 h 40 min"]])
            _escribir_csv(f_invalido, ["ColA", "ColB"], [["1", "2"]])
            _escribir_csv(f_oculto, ["Correo", "Duración"], [["a@ejemplo.test", "1 h"]])

            # Ajustar mtimes para orden determinista (pendiente más reciente)
            ahora = time.time()
            os.utime(f_sin_fecha, (ahora - 30, ahora - 30))
            os.utime(f_procesado, (ahora - 20, ahora - 20))
            os.utime(f_pendiente, (ahora - 10, ahora - 10))

            res = asistencia.escanear_descargas(base_dir=self.base_dir, downloads_dir=dl_dir)
            nombres = [a["nombre"] for a in res["archivos"]]
            self.assertEqual(
                nombres,
                ["12-12-2026.csv", "Informe de asistencia (2026-12-08 10:00).csv", "meet_export.csv"],
            )
            por_nombre = {a["nombre"]: a for a in res["archivos"]}
            self.assertFalse(por_nombre["12-12-2026.csv"]["ya_procesado"])
            self.assertEqual(por_nombre["12-12-2026.csv"]["fecha_detectada"], "12-12-2026")
            self.assertTrue(por_nombre["Informe de asistencia (2026-12-08 10:00).csv"]["ya_procesado"])
            self.assertIsNone(por_nombre["meet_export.csv"]["fecha_detectada"])

    def test_cli_script_asistencia_subprocess(self):
        raw_informe = os.path.join(self.base_dir, "raw", "14-12-2026.csv")
        _escribir_csv(
            raw_informe,
            ["Nombre", "Apellido", "Correo electrónico", "Duración"],
            [
                ["José", "Pérez", "jperez@ejemplo.test", "2 h 40 min"],
                ["Lucía", "Quispe", "lquispe@ejemplo.test", "2 h 10 min"],
            ],
        )

        proc = subprocess.run(
            [sys.executable, SCRIPT_PATH, "lista.csv", "14-12-2026.csv"],
            cwd=self.base_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertIn("4 participantes: 1 con A, 3 con F", proc.stdout)

        salida = os.path.join(self.base_dir, "reportes", "14-12-2026.csv")
        self.assertTrue(os.path.isfile(salida))
        filas = _leer_csv(salida)
        self.assertEqual(len(filas), 6)  # metadato tiempo mínimo + encabezado + 4 participantes
        self.assertEqual(filas[0], ["Tiempo mínimo considerado:", "2 h 35 min (155 min)"])
        estados = {f[2]: f[4] for f in filas[2:]}
        self.assertEqual(estados["jperez@ejemplo.test"], "A")
        self.assertEqual(estados["lquispe@ejemplo.test"], "F")

    def test_dias_semana_calendario_y_minimo_considerado_en_reportes(self):
        import datetime

        self.assertEqual(asistencia.nombre_dia_semana(datetime.date(2026, 12, 1)), "Martes")
        self.assertEqual(asistencia.nombre_dia_semana(datetime.date(2026, 12, 6)), "Domingo")
        self.assertEqual(asistencia.nombre_dia_semana(datetime.date(2026, 12, 7)), "Lunes")
        self.assertEqual(asistencia.nombre_dia_semana(datetime.date(2026, 12, 8)), "Martes")
        self.assertEqual(asistencia.nombre_dia_semana(datetime.date(2026, 12, 14)), "Lunes")

        # Reporte con mínimo personalizado = 120 min y verificación tras actualizar_registro()
        contenido = _bytes_csv(
            ["Nombre", "Apellido", "Correo electrónico", "Duración"],
            [["José", "Pérez", "jperez@ejemplo.test", "2 h 05 min"]],
        )
        asistencia.ingestar_informe(
            "meet_09-12-2026.csv",
            contenido,
            minimo=120,
            base_dir=self.base_dir,
        )
        rep = asistencia.obtener_reporte("09-12-2026", base_dir=self.base_dir)
        self.assertEqual(rep["dia_semana"], "Miércoles")
        self.assertEqual(rep["minimo_considerado"], 120)
        self.assertEqual(rep["minimo_considerado_fmt"], "2 h 00 min (120 min)")
        self.assertFalse(rep["minimo_estimado"])

        asistencia.actualizar_registro("09-12-2026", "lquispe@ejemplo.test", "J", "Justificado", base_dir=self.base_dir)
        rep_post = asistencia.obtener_reporte("09-12-2026", base_dir=self.base_dir)
        self.assertEqual(rep_post["minimo_considerado"], 120)
        self.assertFalse(rep_post["minimo_estimado"])

        # Reporte histórico sin fila de metadatos infiere mínimo desde Observaciones
        _escribir_csv(
            os.path.join(self.base_dir, "reportes", "02-12-2026.csv"),
            ["Apellido", "Nombre", "Correo", "Permanencia", "Asistencia", "Observaciones"],
            [["José", "Pérez", "jperez@ejemplo.test", "2 h 20 min", "F", "Estuvo 2 h 20 min, menos de 2 h 30 min"]],
        )
        rep_hist = asistencia.obtener_reporte("02-12-2026", base_dir=self.base_dir)
        self.assertEqual(rep_hist["dia_semana"], "Miércoles")
        self.assertEqual(rep_hist["minimo_considerado"], 150)
        self.assertTrue(rep_hist["minimo_estimado"])





class TestAuditoriaDescargasYCLI(BaseWorkspaceTest):
    """Pruebas de auditoría para escaneo de Descargas y CLI."""

    ENC_MEET = ["Nombre", "Apellido", "Correo electrónico", "Duración"]

    def test_escanear_descargas_ignora_csv_ajenos(self):
        with tempfile.TemporaryDirectory() as dl:
            _escribir_csv(os.path.join(dl, "ventas 2026-12-08.csv"), ["Producto", "Precio"], [["x", "1"]])
            _escribir_csv(os.path.join(dl, "meet 09-12-2026.csv"), self.ENC_MEET, [["a", "b", "c@ejemplo.test", "1 h"]])
            res = asistencia.escanear_descargas(base_dir=self.base_dir, downloads_dir=dl)
            self.assertEqual([a["nombre"] for a in res["archivos"]], ["meet 09-12-2026.csv"])

    def test_escanear_descargas_sin_limite_cp1252_y_titulo_previo(self):
        with tempfile.TemporaryDirectory() as dl:
            # 18 archivos compatibles para verificar que no se trunca en 15 por defecto
            for dia in range(1, 19):
                _escribir_csv(
                    os.path.join(dl, f"meet_{dia:02d}-12-2026.csv"),
                    self.ENC_MEET,
                    [["José", "Pérez", "jperez@ejemplo.test", "2 h 40 min"]],
                )
            # Archivo CSV en CP1252 (Latin-1) con tildes en encabezados
            ruta_cp = os.path.join(dl, "meet_cp1252_19-12-2026.csv")
            with open(ruta_cp, "wb") as f:
                f.write("Nombre;Apellido;Correo electrónico;Duración\nJosé;Pérez;jperez@ejemplo.test;2 h 45 min\n".encode("cp1252"))
            # Archivo CSV con fila de título previa sin delimitadores
            ruta_titulo = os.path.join(dl, "meet_titulo_20-12-2026.csv")
            with open(ruta_titulo, "w", encoding="utf-8-sig", newline="") as f:
                f.write("Informe exportado de Google Meet\n")
                f.write("Fecha: 20-12-2026\n")
                f.write("Nombre,Apellido,Correo electrónico,Duración\n")
                f.write("José,Pérez,jperez@ejemplo.test,2 h 50 min\n")

            res = asistencia.escanear_descargas(base_dir=self.base_dir, downloads_dir=dl)
            self.assertEqual(len(res["archivos"]), 20)
            nombres = {a["nombre"] for a in res["archivos"]}
            self.assertIn("meet_cp1252_19-12-2026.csv", nombres)
            self.assertIn("meet_titulo_20-12-2026.csv", nombres)

            # Límite explícito sigue funcionando
            res_lim = asistencia.escanear_descargas(base_dir=self.base_dir, downloads_dir=dl, limite=5)
            self.assertEqual(len(res_lim["archivos"]), 5)

            # Ingesta real de los CSV en CP1252 y con título previo
            with open(ruta_cp, "rb") as f:
                ing_cp = asistencia.ingestar_informe("meet_cp1252_19-12-2026.csv", f.read(), base_dir=self.base_dir)
            self.assertEqual(ing_cp["resumen"]["asistencias"], 1)
            with open(ruta_titulo, "rb") as f:
                ing_tit = asistencia.ingestar_informe("meet_titulo_20-12-2026.csv", f.read(), base_dir=self.base_dir)
            self.assertEqual(ing_tit["resumen"]["asistencias"], 1)

    # 7
    def test_cli_minimo_invalido_y_metadato(self):
        _escribir_csv(os.path.join(self.base_dir, "raw", "01-12-2026.csv"), self.ENC_MEET,
                      [["a", "b", "jperez@ejemplo.test", "3 h"]])
        malo = subprocess.run(
            [sys.executable, SCRIPT_PATH, "lista.csv", "01-12-2026", "--minimo", "0"],
            cwd=self.base_dir, capture_output=True, text=True,
            env=dict(os.environ, PYTHONPATH=REPO_ROOT),
        )
        self.assertNotEqual(malo.returncode, 0)
        self.assertIn("mayor que 0", malo.stderr)
        ok = subprocess.run(
            [sys.executable, SCRIPT_PATH, "lista.csv", "01-12-2026", "--minimo", "150"],
            cwd=self.base_dir, capture_output=True, text=True,
            env=dict(os.environ, PYTHONPATH=REPO_ROOT),
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)
        filas = _leer_csv(os.path.join(self.base_dir, "reportes", "01-12-2026.csv"))
        self.assertEqual(filas[0][0], asistencia.ETIQUETA_TIEMPO_MINIMO)
        self.assertIn("150 min", filas[0][1])

    def test_cli_lista_en_raw(self):
        os.makedirs(os.path.join(self.base_dir, "raw"))
        os.replace(os.path.join(self.base_dir, "lista.csv"), os.path.join(self.base_dir, "raw", "lista.csv"))
        _escribir_csv(os.path.join(self.base_dir, "raw", "01-12-2026.csv"), self.ENC_MEET,
                      [["a", "b", "jperez@ejemplo.test", "3 h"]])
        r = subprocess.run(
            [sys.executable, SCRIPT_PATH, "lista.csv", "01-12-2026"],
            cwd=self.base_dir, capture_output=True, text=True,
            env=dict(os.environ, PYTHONPATH=REPO_ROOT),
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_ruta_entrada_multiformato_y_resolver_lista_con_subcarpeta(self):
        import script_asistencia
        from tests.helpers import _crear_xlsx_bytes

        ruta_xlsx = os.path.join(self.base_dir, "raw", "08-12-2026.xlsx")
        os.makedirs(os.path.dirname(ruta_xlsx), exist_ok=True)
        with open(ruta_xlsx, "wb") as f:
            f.write(_crear_xlsx_bytes([self.ENC_MEET]))
        self.assertEqual(asistencia.ruta_entrada("08-12-2026", base_dir=self.base_dir), ruta_xlsx)

        sub_lista = os.path.join(self.base_dir, "sub", "lista.csv")
        os.makedirs(os.path.dirname(sub_lista), exist_ok=True)
        _escribir_csv(sub_lista, ["Nombre", "Apellido", "Correo"], [["A", "B", "a@ejemplo.test"]])
        cwd_prev = os.getcwd()
        try:
            os.chdir(self.base_dir)
            self.assertEqual(os.path.abspath(script_asistencia._resolver_lista("sub/lista.csv")), sub_lista)
        finally:
            os.chdir(cwd_prev)
