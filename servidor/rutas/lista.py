"""Endpoints CRUD e importación de lista.csv."""

import asistencia
from ..seguridad import _HttpError, _decodificar_base64


def _get_lista(self):
    params = self._query_params()
    try:
        participantes = asistencia.listar_participantes(
            q=params.get("q") or None,
            base_dir=self.server.base_dir,
        )
        lista_existe = True
    except FileNotFoundError:
        participantes = []
        lista_existe = False
    self._enviar_json(200, {"participantes": participantes, "lista_existe": lista_existe})

def _campo_str_opcional(self, datos, campo):
    val = datos.get(campo)
    if val is None:
        return ""
    if not isinstance(val, str):
        raise _HttpError(400, f"El campo '{campo}' debe ser una cadena.")
    return val

def _post_lista(self):
    datos = self._leer_json_body()
    apellidos = _campo_str_opcional(self, datos, "apellidos")
    nombres = _campo_str_opcional(self, datos, "nombres")
    correo = _campo_str_opcional(self, datos, "correo")
    try:
        with self.server.lock:
            participante = asistencia.agregar_participante(
                apellidos,
                nombres,
                correo,
                base_dir=self.server.base_dir,
            )
    except ValueError as exc:
        if "Ya existe" in str(exc):
            raise _HttpError(409, str(exc)) from exc
        raise
    self._enviar_json(201, {"ok": True, "participante": participante})

def _post_lista_previsualizar(self):
    datos = self._leer_json_body()
    contenido = _decodificar_base64(datos.get("contenido_b64"))
    modo_raw = datos.get("modo", "combinar")
    if not isinstance(modo_raw, str):
        raise _HttpError(400, "El campo 'modo' debe ser una cadena.")
    res = asistencia.previsualizar_importar_lista_csv(
        contenido,
        modo=modo_raw,
        base_dir=self.server.base_dir,
    )
    self._enviar_json(200, res)

def _post_lista_importar(self):
    datos = self._leer_json_body()
    contenido = _decodificar_base64(datos.get("contenido_b64"))
    modo_raw = datos.get("modo", "reemplazar")
    if not isinstance(modo_raw, str):
        raise _HttpError(400, "El campo 'modo' debe ser una cadena.")
    with self.server.lock:
        res = asistencia.importar_lista_csv(
            contenido,
            modo=modo_raw,
            base_dir=self.server.base_dir,
        )
    self._enviar_json(200, res)

def _put_lista(self):
    datos = self._leer_json_body()
    correo_original = _campo_str_opcional(self, datos, "correo_original")
    apellidos = _campo_str_opcional(self, datos, "apellidos")
    nombres = _campo_str_opcional(self, datos, "nombres")
    correo = _campo_str_opcional(self, datos, "correo")
    activo = datos.get("activo")
    if activo is not None and not isinstance(activo, bool):
        raise _HttpError(400, "El campo 'activo' debe ser booleano.")
    try:
        with self.server.lock:
            participante = asistencia.editar_participante(
                correo_original,
                apellidos,
                nombres,
                correo,
                base_dir=self.server.base_dir,
                activo=activo,
            )
    except ValueError as exc:
        msg = str(exc)
        if "Ya existe" in msg:
            raise _HttpError(409, msg) from exc
        if "No se encontró" in msg:
            raise _HttpError(404, msg) from exc
        raise
    self._enviar_json(200, {"ok": True, "participante": participante})

def _delete_lista(self):
    params = self._query_params()
    datos = self._leer_json_body(permitir_vacio=True)
    if "correo" in datos and datos["correo"] is not None:
        correo = _campo_str_opcional(self, datos, "correo")
    else:
        correo = params.get("correo") or ""
    try:
        with self.server.lock:
            asistencia.eliminar_participante(correo, base_dir=self.server.base_dir)
    except ValueError as exc:
        if "No se encontró" in str(exc):
            raise _HttpError(404, str(exc)) from exc
        raise
    self._enviar_json(200, {"ok": True})
