"""Pruebas CRUD sobre lista.csv, respaldos e importación."""

import os
import tempfile

import asistencia
from tests.helpers import BaseWorkspaceTest, _bytes_csv, _escribir_csv, _leer_csv

class TestListaParticipantes(BaseWorkspaceTest):
    """Pruebas CRUD sobre lista.csv con respaldos en .backups/ y validaciones."""

    def test_agregar_editar_eliminar_y_respaldos(self):
        # Agregar participante nuevo
        agregado = asistencia.agregar_participante(
            "Fernández Cruz",
            "Mateo",
            "mfernandez@ejemplo.test",
            base_dir=self.base_dir,
        )
        self.assertEqual(agregado["correo"], "mfernandez@ejemplo.test")
        backups_dir = os.path.join(self.base_dir, ".backups")
        self.assertTrue(os.path.isdir(backups_dir))
        self.assertEqual(len(os.listdir(backups_dir)), 1)

        # Duplicado (case/whitespace insensitive) -> ValueError
        with self.assertRaises(ValueError):
            asistencia.agregar_participante(
                "Fernández Cruz",
                "Mateo",
                "MFERNANDEZ@EJEMPLO.TEST",
                base_dir=self.base_dir,
            )

        # Editar participante cambiando correo
        editado = asistencia.editar_participante(
            "mfernandez@ejemplo.test",
            "Fernández Vega",
            "Mateo Andrés",
            "mfernandez.nuevo@ejemplo.test",
            base_dir=self.base_dir,
        )
        self.assertEqual(editado["correo"], "mfernandez.nuevo@ejemplo.test")
        self.assertEqual(len(os.listdir(backups_dir)), 2)

        # No permitir editar al correo de otro participante existente
        with self.assertRaises(ValueError):
            asistencia.editar_participante(
                "mfernandez.nuevo@ejemplo.test",
                "Fernández Vega",
                "Mateo Andrés",
                "jperez@ejemplo.test",
                base_dir=self.base_dir,
            )

        # Eliminar participante
        eliminado = asistencia.eliminar_participante("mfernandez.nuevo@ejemplo.test", base_dir=self.base_dir)
        self.assertEqual(eliminado["apellidos"], "Fernández Vega")
        self.assertEqual(len(os.listdir(backups_dir)), 3)

        # Verificar que ya no está en lista.csv
        correos = [p["correo"] for p in asistencia.listar_participantes(base_dir=self.base_dir)]
        self.assertNotIn("mfernandez.nuevo@ejemplo.test", correos)

    def test_importar_lista_csv_reemplazar_combinar_y_validacion(self):
        # 1. Crear lista.csv desde cero en un directorio vacío
        with tempfile.TemporaryDirectory() as nuevo_dir:
            csv_ini = _bytes_csv(
                ["Apellido", "Nombre", "Correo electrónico"],
                [
                    ["Ana", "Zapata Cruz", "azapata@ejemplo.test"],
                    ["Ana", "Zapata Cruz", "AZAPATA@EJEMPLO.TEST"],  # duplicado
                    ["Luis", "Campos Vega", "lcampos@ejemplo.test"],
                ],
            )
            res_nuevo = asistencia.importar_lista_csv(csv_ini, modo="reemplazar", base_dir=nuevo_dir)
            self.assertTrue(res_nuevo["ok"])
            self.assertEqual(res_nuevo["total"], 2)
            self.assertEqual(res_nuevo["omitidos_duplicados"], 1)
            self.assertIsNone(res_nuevo["respaldo"])
            self.assertTrue(os.path.isfile(os.path.join(nuevo_dir, "lista.csv")))

        # 2. Reemplazar lista existente (debe crear respaldo y respetar orden)
        csv_reemplazo = _bytes_csv(
            ["Nombre", "Apellido", "Email"],
            [
                ["Zúñiga Rojas", "Sofía", "szuniga@ejemplo.test"],
                ["Benítez Quispe", "Mario", "mbenitez@ejemplo.test"],
            ],
        )
        res_rep = asistencia.importar_lista_csv(csv_reemplazo, modo="reemplazar", base_dir=self.base_dir)
        self.assertEqual(res_rep["total"], 2)
        self.assertIsNotNone(res_rep["respaldo"])
        backups_dir = os.path.join(self.base_dir, ".backups")
        self.assertIn(res_rep["respaldo"], os.listdir(backups_dir))
        self.assertEqual(
            [p["apellidos"] for p in res_rep["participantes"]],
            ["Benítez Quispe", "Zúñiga Rojas"],
        )

        # 3. Combinar agregando solo nuevos correos
        csv_comb = _bytes_csv(
            ["Apellido", "Nombre", "Correo"],
            [
                ["Mario", "Benítez Quispe", "MBENITEZ@ejemplo.test"],  # ya existe
                ["Carla", "Alarcón Díaz", "calarcon@ejemplo.test"],     # nuevo
            ],
        )
        res_comb = asistencia.importar_lista_csv(csv_comb, modo="combinar", base_dir=self.base_dir)
        self.assertEqual(res_comb["total"], 3)
        self.assertEqual(res_comb["agregados"], 1)
        self.assertEqual(res_comb["omitidos_duplicados"], 1)

        # 4. CSV inválido no modifica la lista actual
        csv_malo = _bytes_csv(["Col1", "Col2"], [["a", "b"]])
        with self.assertRaises(ValueError):
            asistencia.importar_lista_csv(csv_malo, modo="reemplazar", base_dir=self.base_dir)
        self.assertEqual(len(asistencia.listar_participantes(base_dir=self.base_dir)), 3)





class TestAuditoriaParticipantes(BaseWorkspaceTest):
    """Pruebas de auditoría para creación de lista y preservación de columnas."""

    def test_agregar_participante_crea_lista(self):
        with tempfile.TemporaryDirectory() as d:
            asistencia.agregar_participante("Soto Rey", "Ana", "ana@ejemplo.test", base_dir=d)
            filas = _leer_csv(os.path.join(d, "lista.csv"))
            self.assertEqual(filas[0], ["Nombre", "Apellido", "Correo"])
            self.assertEqual(filas[1], ["Soto Rey", "Ana", "ana@ejemplo.test"])
            self.assertEqual(len(asistencia.listar_participantes(base_dir=d)), 1)

    def test_importar_combinar_preserva_columnas_extra_y_cuenta_sin_correo(self):
        enc = ["Apellido", "Nombre", "Correo", "Grupo"]
        _escribir_csv(os.path.join(self.base_dir, "lista.csv"), enc, [["Ana", "Soto", "ana@ejemplo.test", "G1"]])
        entrada = _bytes_csv(enc, [
            ["  Luis ", " Vega ", " luis@ejemplo.test ", " G2 "],
            ["Sin", "Correo", "  ", "G3"],
        ])
        res = asistencia.importar_lista_csv(entrada, modo="combinar", base_dir=self.base_dir)
        self.assertEqual(res["agregados"], 1)
        self.assertEqual(res["desactivados"], 1)
        self.assertEqual(res["omitidos_sin_correo"], 1)
        filas = _leer_csv(os.path.join(self.base_dir, "lista.csv"))
        self.assertEqual(filas[0], enc + ["Estado"])
        ana = [f for f in filas[1:] if f[2] == "ana@ejemplo.test"][0]
        luis = [f for f in filas[1:] if f[2] == "luis@ejemplo.test"][0]
        self.assertEqual(ana, ["Ana", "Soto", "ana@ejemplo.test", "G1", "Inactivo"])
        self.assertEqual(luis, ["Luis", "Vega", "luis@ejemplo.test", "G2", "Activo"])

    def test_validacion_correo_busqueda_sin_estado_y_preview_reemplazar_inactivos(self):
        # Correo malformado rechazado en agregar/editar
        with self.assertRaises(ValueError):
            asistencia.agregar_participante("Díaz", "Ana", "correo_sin_arroba", base_dir=self.base_dir)
        with self.assertRaises(ValueError):
            asistencia.editar_participante("jperez@ejemplo.test", "Pérez", "José", "sin-dominio@abc", base_dir=self.base_dir)

        # Búsqueda q="ina" no debe coincidir por el estado "Inactivo"
        asistencia.editar_participante("lquispe@ejemplo.test", "Quispe Mamani", "Lucía Sofía", "lquispe@ejemplo.test", base_dir=self.base_dir, activo=False)
        self.assertEqual(asistencia.listar_participantes(q="ina", base_dir=self.base_dir), [])

        # Preview en modo reemplazar respeta columna Estado y omite correos malformados
        csv_rep = _bytes_csv(
            ["Nombre", "Apellido", "Correo", "Estado"],
            [
                ["Uno", "Ana", "uno@ejemplo.test", "Activo"],
                ["Dos", "Luis", "dos@ejemplo.test", "Inactivo"],
                ["Malo", "Pepe", "no_es_correo", "Activo"],
            ],
        )
        prev = asistencia.previsualizar_importar_lista_csv(csv_rep, modo="reemplazar", base_dir=self.base_dir)
        self.assertEqual(prev["total_resultante"], 2)
        self.assertEqual(prev["activos_resultante"], 1)
        self.assertEqual(prev["omitidos_sin_correo"], 1)
