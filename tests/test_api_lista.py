"""Pruebas de integración HTTP para CRUD de /api/lista, previsualizar, importar y combinar."""

import base64
import os

from tests.helpers import _bytes_csv
from tests.helpers_api import BaseApiTest, _b64_csv


class TestApiLista(BaseApiTest):
    """Pruebas de gestión de lista.csv, respaldos, inactivos y reproceso en lote."""

    def test_crud_lista_y_respaldos(self):
        backups_dir = os.path.join(self.base_dir, ".backups")

        # GET /api/lista
        status, _, lista_ini = self._request_json("GET", "/api/lista")
        self.assertEqual(status, 200)
        self.assertEqual(len(lista_ini["participantes"]), 4)

        # POST /api/lista
        status, _, creado = self._request_json(
            "POST",
            "/api/lista",
            {
                "apellidos": "Espinoza Vargas",
                "nombres": "Valeria",
                "correo": "vespinoza@ejemplo.test",
            },
        )
        self.assertEqual(status, 201)
        self.assertTrue(creado["ok"])
        self.assertEqual(creado["participante"]["correo"], "vespinoza@ejemplo.test")
        respaldos_1 = os.listdir(backups_dir)
        self.assertEqual(len(respaldos_1), 1)
        self.assertTrue(respaldos_1[0].startswith("lista_"))

        # Duplicado -> 409
        status, _, _ = self._request_json(
            "POST",
            "/api/lista",
            {
                "apellidos": "Espinoza Vargas",
                "nombres": "Valeria",
                "correo": "vespinoza@ejemplo.test",
            },
        )
        self.assertEqual(status, 409)

        # PUT /api/lista
        status, _, editado = self._request_json(
            "PUT",
            "/api/lista",
            {
                "correo_original": "vespinoza@ejemplo.test",
                "apellidos": "Espinoza Salas",
                "nombres": "Valeria Sofía",
                "correo": "vsalas@ejemplo.test",
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(editado["ok"])
        self.assertEqual(editado["participante"]["correo"], "vsalas@ejemplo.test")
        self.assertEqual(len(os.listdir(backups_dir)), 2)

        # DELETE /api/lista
        status, _, borrado = self._request_json(
            "DELETE",
            "/api/lista",
            {"correo": "vsalas@ejemplo.test"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(borrado["ok"])
        self.assertEqual(len(os.listdir(backups_dir)), 3)

        status, _, lista_fin = self._request_json("GET", "/api/lista")
        self.assertEqual(status, 200)
        self.assertTrue(lista_fin["lista_existe"])
        correos_fin = [p["correo"] for p in lista_fin["participantes"]]
        self.assertNotIn("vsalas@ejemplo.test", correos_fin)
        self.assertEqual(len(correos_fin), 4)

    def test_importar_lista_csv_via_api(self):
        # 1. GET /api/lista cuando aún no existe lista.csv devuelve lista vacía y lista_existe=False
        os.remove(os.path.join(self.base_dir, "lista.csv"))
        status, _, vacia = self._request_json("GET", "/api/lista")
        self.assertEqual(status, 200)
        self.assertFalse(vacia["lista_existe"])
        self.assertEqual(vacia["participantes"], [])

        # 2. POST /api/lista/importar modo reemplazar crea lista.csv
        csv_1 = _bytes_csv(
            ["Apellido", "Nombre", "Dirección de correo electrónico"],
            [
                ["Elena", "Rojas Vega", "erojas@ejemplo.test"],
                ["Carlos", "Mendoza Paz", "cmendoza@ejemplo.test"],
            ],
        )
        b64_1 = base64.b64encode(csv_1).decode("ascii")
        status, _, res1 = self._request_json(
            "POST",
            "/api/lista/importar",
            {"contenido_b64": b64_1, "modo": "reemplazar"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(res1["ok"])
        self.assertEqual(res1["total"], 2)

        # 3. POST /api/lista/importar modo combinar añade nuevos y omite duplicados
        csv_2 = _bytes_csv(
            ["Apellido", "Nombre", "Correo"],
            [
                ["Elena", "Rojas Vega", "EROJAS@ejemplo.test"],
                ["Diego", "Salazar Cruz", "dsalazar@ejemplo.test"],
            ],
        )
        b64_2 = base64.b64encode(csv_2).decode("ascii")
        status, _, res2 = self._request_json(
            "POST",
            "/api/lista/importar",
            {"contenido_b64": b64_2, "modo": "combinar"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(res2["total"], 3)
        self.assertEqual(res2["agregados"], 1)
        self.assertEqual(res2["omitidos_duplicados"], 1)
        self.assertIsNotNone(res2["respaldo"])

        # 4. CSV inválido devuelve 400
        b64_bad = base64.b64encode(_bytes_csv(["X", "Y"], [["1", "2"]])).decode("ascii")
        status_bad, _, _ = self._request_json(
            "POST",
            "/api/lista/importar",
            {"contenido_b64": b64_bad, "modo": "reemplazar"},
        )
        self.assertEqual(status_bad, 400)

    # 8. POST /api/abrir y POST /api/consolidado/abrir con mock de app.abrir_en_sistema

    def test_previsualizar_combinar_inactivos_y_reprocesar_lote(self):
        # Ingestar Día 1 y Día 2 (Elena aún no está en lista; Diego sí)
        self._ingestar_dia_via_api(
            "meet_08-12-2026.csv",
            [
                ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 40 min"],
                ["Diego", "Domínguez Flores", "ddominguez@ejemplo.test", "2 h 45 min"],
                ["Elena", "Salazar Cruz", "esalazar@ejemplo.test", "2 h 50 min"],
            ],
        )
        self._ingestar_dia_via_api(
            "meet_09-12-2026.csv",
            [
                ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 10 min"],  # 130 min
                ["Elena", "Salazar Cruz", "esalazar@ejemplo.test", "2 h 10 min"],     # 130 min
            ],
        )

        # GET /api/dias incluye raws
        status, _, dias_res = self._request_json("GET", "/api/dias")
        self.assertEqual(status, 200)
        self.assertEqual([r["fecha"] for r in dias_res["raws"]], ["08-12-2026", "09-12-2026"])
        self.assertTrue(all(r["tiene_reporte"] for r in dias_res["raws"]))

        # Previsualizar combinación: agrega Elena, quita Diego (Inactivo)
        nueva_lista = _bytes_csv(
            self.enc_lista,
            [
                ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test"],
                ["Mateo", "Benítez Rojas", "mbenitez@ejemplo.test"],
                ["Camila", "Castillo Paredes", "ccastillo@ejemplo.test"],
                ["Elena", "Salazar Cruz", "esalazar@ejemplo.test"],
            ],
        )
        b64_nueva = base64.b64encode(nueva_lista).decode("ascii")
        status, _, prev = self._request_json(
            "POST",
            "/api/lista/previsualizar",
            {"contenido_b64": b64_nueva, "modo": "combinar"},
        )
        self.assertEqual(status, 200)
        self.assertEqual([p["correo"] for p in prev["nuevos"]], ["esalazar@ejemplo.test"])
        self.assertEqual([p["correo"] for p in prev["desactivados"]], ["ddominguez@ejemplo.test"])
        # No debe crear respaldo en previsualización
        self.assertFalse(os.path.exists(os.path.join(self.base_dir, ".backups")))

        # Aplicar combinación
        status, _, comb = self._request_json(
            "POST",
            "/api/lista/importar",
            {"contenido_b64": b64_nueva, "modo": "combinar"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(comb["agregados"], 1)
        self.assertEqual(comb["desactivados"], 1)

        # Ingestar Día 3: Diego (Inactivo) no entra en el reporte diario, Elena sí
        res_d3 = self._ingestar_dia_via_api(
            "meet_10-12-2026.csv",
            [
                ["Lucía", "Alarcón Mendoza", "lalarcon@ejemplo.test", "2 h 45 min"],
                ["Elena", "Salazar Cruz", "esalazar@ejemplo.test", "2 h 45 min"],
            ],
        )
        correos_d3 = {r["correo"] for r in res_d3["resultados"][0]["registros"]}
        self.assertNotIn("ddominguez@ejemplo.test", correos_d3)
        self.assertIn("esalazar@ejemplo.test", correos_d3)

        # Reprocesar por rango (09-12-2026) con mínimo 120 min -> Lucía y Elena pasan a A
        status, _, lote_rango = self._request_json(
            "POST",
            "/api/reprocesar/lote",
            {"modo": "rango", "desde": "09-12-2026", "hasta": "09-12-2026", "minimo": 120},
        )
        self.assertEqual(status, 200)
        self.assertEqual(lote_rango["procesados"], 1)
        status, _, rep_d2 = self._request_json("GET", "/api/reporte?fecha=09-12-2026")
        self.assertEqual(status, 200)
        por_c_d2 = {r["correo"]: r for r in rep_d2["registros"]}
        self.assertEqual(por_c_d2["esalazar@ejemplo.test"]["asistencia"], "A")
        self.assertEqual(por_c_d2["ddominguez@ejemplo.test"]["asistencia"], "F")

        # Reprocesar todos los días con mínimo 155 min -> Elena A en Día 1 (2 h 50 min), Diego conserva A en Día 1 y F en Día 2, sigue ausente en Día 3
        status, _, lote_todos = self._request_json(
            "POST",
            "/api/reprocesar/lote",
            {"modo": "todos", "minimo": 155},
        )
        self.assertEqual(status, 200)
        self.assertEqual(lote_todos["procesados"], 3)

        status, _, rep_d1 = self._request_json("GET", "/api/reporte?fecha=08-12-2026")
        por_c_d1 = {r["correo"]: r for r in rep_d1["registros"]}
        self.assertEqual(por_c_d1["esalazar@ejemplo.test"]["asistencia"], "A")
        self.assertEqual(por_c_d1["ddominguez@ejemplo.test"]["asistencia"], "A")

        status, _, rep_d3_post = self._request_json("GET", "/api/reporte?fecha=10-12-2026")
        self.assertNotIn("ddominguez@ejemplo.test", {r["correo"] for r in rep_d3_post["registros"]})

        # Diego permanece registrado en /api/estudiantes y /api/matriz con activo=False
        status, _, ests = self._request_json("GET", "/api/estudiantes")
        diego = next(e for e in ests["estudiantes"] if e["correo"] == "ddominguez@ejemplo.test")
        self.assertFalse(diego["activo"])
        self.assertEqual(diego["dias_totales"], 2)

        # PUT /api/lista permite reactivar o desactivar manualmente y valida booleano
        status, _, put_ok = self._request_json(
            "PUT",
            "/api/lista",
            {
                "correo_original": "ddominguez@ejemplo.test",
                "apellidos": "Domínguez Flores",
                "nombres": "Diego",
                "correo": "ddominguez@ejemplo.test",
                "activo": True,
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(put_ok["participante"]["activo"])

        status, _, _ = self._request_json(
            "PUT",
            "/api/lista",
            {
                "correo_original": "ddominguez@ejemplo.test",
                "apellidos": "Domínguez Flores",
                "nombres": "Diego",
                "correo": "ddominguez@ejemplo.test",
                "activo": "si",
            },
        )
        self.assertEqual(status, 400)

        # Validaciones de /api/reprocesar/lote
        for bad_body in (
            {"modo": "invalido"},
            {"modo": "rango"},
            {"modo": "rango", "desde": "10-12-2026", "hasta": "08-12-2026"},
            {"modo": "rango", "desde": "20-12-2026", "hasta": "25-12-2026"},
        ):
            st_bad, _, _ = self._request_json("POST", "/api/reprocesar/lote", bad_body)
            self.assertEqual(st_bad, 400)

        # Validaciones de /api/lista/previsualizar
        st_prev_bad, _, _ = self._request_json(
            "POST",
            "/api/lista/previsualizar",
            {"contenido_b64": b64_nueva, "modo": "otro"},
        )
        self.assertEqual(st_prev_bad, 400)

