"""Endpoints de descargas, procesamiento de informes y reproceso."""

import os

import asistencia
from .. import seguridad
from ..seguridad import _HttpError, _decodificar_base64, _esta_dentro, _parse_int, _validar_sin_traversal_nombre
from ..sistema import _carpeta_descargas_actual


def _get_descargas(self):
    res = asistencia.escanear_descargas(
        base_dir=self.server.base_dir,
        downloads_dir=self.server.downloads_dir,
    )
    self._enviar_json(200, res)

def _preparar_lote_procesar(self, datos):
    """Valida la entrada de /api/procesar y devuelve lista de (nombre, bytes, fecha_str)."""
    tiene_archivos = "archivos" in datos and datos["archivos"] is not None
    tiene_descargas = "desde_descargas" in datos and datos["desde_descargas"] is not None

    if not tiene_archivos and not tiene_descargas:
        raise _HttpError(400, "Debe enviar 'archivos' o 'desde_descargas'.")

    lote = []
    if tiene_archivos:
        archivos = datos["archivos"]
        if not isinstance(archivos, list):
            raise _HttpError(400, "El campo 'archivos' debe ser una lista.")
        for item in archivos:
            if not isinstance(item, dict):
                raise _HttpError(400, "Cada elemento de 'archivos' debe ser un objeto.")
            nombre = item.get("nombre")
            if not isinstance(nombre, str) or not nombre.strip():
                raise _HttpError(400, "Cada archivo debe incluir un 'nombre' válido.")
            contenido = _decodificar_base64(item.get("contenido_b64"))
            fecha_str = item.get("fecha")
            if fecha_str is not None and not isinstance(fecha_str, str):
                raise _HttpError(400, "El campo 'fecha' debe ser una cadena o null.")
            lote.append((nombre, contenido, fecha_str))
        return lote

    desde_descargas = datos["desde_descargas"]
    if not isinstance(desde_descargas, list):
        raise _HttpError(400, "El campo 'desde_descargas' debe ser una lista.")
    fechas_manuales = datos.get("fechas_manuales")
    if fechas_manuales is None:
        fechas_manuales = {}
    if not isinstance(fechas_manuales, dict):
        raise _HttpError(400, "El campo 'fechas_manuales' debe ser un objeto.")

    carpeta_descargas = _carpeta_descargas_actual(self.server)
    downloads_real = os.path.realpath(carpeta_descargas)

    rutas_validadas = []
    total_bytes = 0
    for nombre in desde_descargas:
        if not isinstance(nombre, str) or not nombre.strip():
            raise _HttpError(400, "Cada nombre en 'desde_descargas' debe ser una cadena válida.")
        _validar_sin_traversal_nombre(nombre)
        candidato_real = os.path.realpath(os.path.join(downloads_real, nombre))
        if not _esta_dentro(downloads_real, candidato_real, estricto=True):
            raise _HttpError(403, f"Acceso denegado: '{nombre}' está fuera de la carpeta de descargas.")
        if not asistencia.extension_informe_soportada(nombre):
            if nombre.lower().endswith(".xls"):
                raise _HttpError(
                    400,
                    f"El formato .xls de '{nombre}' no es compatible; guárdalo como .xlsx, .ods o .csv.",
                )
            raise _HttpError(400, f"Solo se admiten archivos .csv, .xlsx, .xlsm u .ods: '{nombre}'.")
        if not os.path.isfile(candidato_real):
            raise _HttpError(404, f"No se encontró '{nombre}' en la carpeta de descargas.")
        tamano = os.path.getsize(candidato_real)
        total_bytes += tamano
        if tamano > seguridad.MAX_BODY_BYTES or total_bytes > seguridad.MAX_BODY_BYTES:
            self.close_connection = True
            raise _HttpError(413, f"'{nombre}' excede el límite permitido de 20 MB.")
        fecha_str = fechas_manuales.get(nombre)
        if fecha_str is not None and not isinstance(fecha_str, str):
            raise _HttpError(400, f"La fecha manual de '{nombre}' debe ser una cadena.")
        rutas_validadas.append((nombre, candidato_real, fecha_str))

    for nombre, ruta_real, fecha_str in rutas_validadas:
        with open(ruta_real, "rb") as f:
            lote.append((nombre, f.read(), fecha_str))
    return lote

def _post_procesar(self):
    datos = self._leer_json_body()
    minimo = _parse_int(datos.get("minimo"), "minimo", minimo=1, default=asistencia.MINUTOS_MINIMOS)
    sobrescribir_raw = datos.get("sobrescribir", False)
    if not isinstance(sobrescribir_raw, bool):
        raise _HttpError(400, "El campo 'sobrescribir' debe ser booleano.")
    sobrescribir = sobrescribir_raw

    with self.server.lock:
        _procesar_lote(self, datos, minimo, sobrescribir)

def _procesar_lote(self, datos, minimo, sobrescribir):
    lote = _preparar_lote_procesar(self, datos)
    resultados = []

    for idx, (nombre, contenido_bytes, fecha_str) in enumerate(lote):
        try:
            res = asistencia.ingestar_informe(
                nombre,
                contenido_bytes,
                minimo=minimo,
                fecha_str=fecha_str,
                sobrescribir=sobrescribir,
                base_dir=self.server.base_dir,
            )
        except ValueError as exc:
            if str(exc) == "NO_DATE":
                resultados.append({
                    "indice": idx,
                    "nombre": nombre,
                    "ok": False,
                    "error_codigo": "NO_DATE",
                    "error": "No se detectó fecha en el nombre del archivo",
                })
            else:
                resultados.append({
                    "indice": idx,
                    "nombre": nombre,
                    "ok": False,
                    "error": str(exc),
                })
            continue

        if res.get("conflicto"):
            resultados.append({
                "indice": idx,
                "nombre": nombre,
                "ok": False,
                "conflicto": True,
                "fecha": res["fecha"],
                "dia_semana": res["dia_semana"],
                "archivo": res["archivo"],
                "raw_existe": res["raw_existe"],
                "reporte_existe": res["reporte_existe"],
                "justificados_existentes": res.get("justificados_existentes", 0),
            })
        else:
            resultados.append({
                "indice": idx,
                "nombre": nombre,
                "ok": True,
                "conflicto": False,
                "fecha": res["fecha"],
                "dia_semana": res["dia_semana"],
                "archivo": res["archivo"],
                "minimo_considerado": res["minimo_considerado"],
                "minimo_considerado_fmt": res["minimo_considerado_fmt"],
                "minimo_estimado": res["minimo_estimado"],
                "resumen": res["resumen"],
                "registros": res["registros"],
                "fuera_de_lista": res["fuera_de_lista"],
                "preservados_inactivos": res.get("preservados_inactivos", 0),
                "preservados_justificados": res.get("preservados_justificados", 0),
            })

    self._enviar_json(200, {"resultados": resultados})

def _post_reprocesar(self):
    datos = self._leer_json_body()
    fecha = datos.get("fecha")
    if not isinstance(fecha, str) or not fecha.strip():
        raise _HttpError(400, "Debe especificar 'fecha' en formato DD-MM-YYYY.")
    minimo = _parse_int(datos.get("minimo"), "minimo", minimo=1, default=asistencia.MINUTOS_MINIMOS)
    with self.server.lock:
        res = asistencia.reprocesar_dia(fecha, minimo=minimo, base_dir=self.server.base_dir)
    self._enviar_json(200, res)

def _post_reprocesar_lote(self):
    datos = self._leer_json_body()
    modo = datos.get("modo", "todos")
    if not isinstance(modo, str) or modo.strip().lower() not in ("todos", "rango"):
        raise _HttpError(400, "El campo 'modo' debe ser 'todos' o 'rango'.")
    modo_norm = modo.strip().lower()
    minimo = _parse_int(datos.get("minimo"), "minimo", minimo=1, default=asistencia.MINUTOS_MINIMOS)

    desde = datos.get("desde")
    hasta = datos.get("hasta")
    if desde is not None and not isinstance(desde, str):
        raise _HttpError(400, "El campo 'desde' debe ser una cadena o null.")
    if hasta is not None and not isinstance(hasta, str):
        raise _HttpError(400, "El campo 'hasta' debe ser una cadena o null.")
    desde = (desde or "").strip() or None
    hasta = (hasta or "").strip() or None

    if modo_norm == "rango":
        if desde is None and hasta is None:
            raise _HttpError(400, "Debe especificar al menos 'desde' o 'hasta' para reprocesar por rango.")
    else:
        desde = None
        hasta = None

    with self.server.lock:
        res = asistencia.reprocesar_dias(
            minimo=minimo,
            desde=desde,
            hasta=hasta,
            base_dir=self.server.base_dir,
        )
    self._enviar_json(200, res)
