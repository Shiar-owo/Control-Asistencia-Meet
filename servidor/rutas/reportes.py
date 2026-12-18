"""Endpoints de consulta de días, reportes, estudiantes, matriz y consolidado."""

import os

import asistencia
from .. import sistema
from ..seguridad import _HttpError, _esta_dentro, _parse_int
from ..sistema import ErrorAbrirSistema


def _get_dias(self):
    dias = asistencia.listar_dias(base_dir=self.server.base_dir)
    raws = asistencia.listar_raws(base_dir=self.server.base_dir)
    self._enviar_json(200, {"dias": dias, "raws": raws})

def _get_reporte(self):
    params = self._query_params()
    fecha = (params.get("fecha") or "").strip()
    if not fecha:
        raise _HttpError(400, "Debe especificar el parámetro 'fecha'.")
    estado = params.get("estado") or None
    q = params.get("q") or None
    margen_casi = _parse_int(
        params.get("margen_casi"),
        "margen_casi",
        minimo=0,
        default=asistencia.MARGEN_CASI_MINUTOS,
    )
    minimo_ref = _parse_int(
        params.get("minimo_ref"),
        "minimo_ref",
        minimo=1,
        default=asistencia.MINUTOS_MINIMOS,
    )
    res = asistencia.obtener_reporte(
        fecha,
        estado=estado,
        q=q,
        margen_casi=margen_casi,
        minimo_ref=minimo_ref,
        base_dir=self.server.base_dir,
    )
    self._enviar_json(200, res)

def _get_estudiantes(self):
    params = self._query_params()
    q = params.get("q") or None
    desde = params.get("desde") or None
    hasta = params.get("hasta") or None
    min_faltas = _parse_int(params.get("min_faltas"), "min_faltas", minimo=0, default=None)
    min_consecutivas = _parse_int(
        params.get("min_consecutivas"),
        "min_consecutivas",
        minimo=0,
        default=None,
    )
    res = asistencia.consultar_estudiantes(
        q=q,
        desde=desde,
        hasta=hasta,
        min_faltas=min_faltas,
        min_consecutivas=min_consecutivas,
        base_dir=self.server.base_dir,
    )
    self._enviar_json(200, res)

def _get_estudiante(self):
    params = self._query_params()
    correo = (params.get("correo") or "").strip()
    if not correo:
        raise _HttpError(400, "Debe especificar el parámetro 'correo'.")
    desde = params.get("desde") or None
    hasta = params.get("hasta") or None
    try:
        res = asistencia.historial_estudiante(
            correo,
            desde=desde,
            hasta=hasta,
            base_dir=self.server.base_dir,
        )
    except ValueError as exc:
        if "No se encontró" in str(exc):
            raise _HttpError(404, str(exc)) from exc
        raise
    self._enviar_json(200, res)

def _get_matriz(self):
    params = self._query_params()
    res = asistencia.obtener_matriz(
        desde=params.get("desde") or None,
        hasta=params.get("hasta") or None,
        q=params.get("q") or None,
        base_dir=self.server.base_dir,
    )
    self._enviar_json(200, res)

def _patch_reporte_registro(self):
    datos = self._leer_json_body()
    fecha = datos.get("fecha")
    correo = datos.get("correo")
    estado = datos.get("estado")
    observacion = datos.get("observacion", "")

    if not isinstance(fecha, str) or not fecha.strip():
        raise _HttpError(400, "Debe especificar 'fecha'.")
    if not isinstance(correo, str) or not correo.strip():
        raise _HttpError(400, "Debe especificar 'correo'.")
    if not isinstance(estado, str) or not estado.strip():
        raise _HttpError(400, "Debe especificar 'estado'.")
    if observacion is not None and not isinstance(observacion, str):
        raise _HttpError(400, "El campo 'observacion' debe ser una cadena.")

    try:
        with self.server.lock:
            reg = asistencia.actualizar_registro(
                fecha,
                correo,
                estado,
                observacion or "",
                base_dir=self.server.base_dir,
            )
    except ValueError as exc:
        if "No se encontró" in str(exc):
            raise _HttpError(404, str(exc)) from exc
        raise
    self._enviar_json(200, {"ok": True, "registro": reg})

def _post_consolidado_abrir(self):
    datos = self._leer_json_body(permitir_vacio=True)
    desde = datos.get("desde")
    hasta = datos.get("hasta")
    if desde is not None and not isinstance(desde, str):
        raise _HttpError(400, "El campo 'desde' debe ser una cadena o null.")
    if hasta is not None and not isinstance(hasta, str):
        raise _HttpError(400, "El campo 'hasta' debe ser una cadena o null.")
    desde = desde or None
    hasta = hasta or None
    with self.server.lock:
        ruta = asistencia.exportar_consolidado(desde=desde, hasta=hasta, base_dir=self.server.base_dir)
    ruta_real = os.path.realpath(ruta)
    base_real = os.path.realpath(self.server.base_dir)
    if not _esta_dentro(base_real, ruta_real, estricto=True):
        raise _HttpError(403, "Acceso denegado: el consolidado está fuera del directorio base.")
    sistema.abrir_en_sistema(ruta_real)
    self._enviar_json(200, {
        "ok": True,
        "archivo": os.path.basename(ruta_real),
        "ruta": ruta_real,
    })
