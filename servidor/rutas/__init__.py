"""Tabla declarativa de rutas HTTP de la API JSON."""

from . import ingesta, lista, reportes, sistema

RUTAS_GET = {
    "/api/config": sistema._get_config,
    "/api/descargas": ingesta._get_descargas,
    "/api/dias": reportes._get_dias,
    "/api/reporte": reportes._get_reporte,
    "/api/estudiantes": reportes._get_estudiantes,
    "/api/estudiante": reportes._get_estudiante,
    "/api/matriz": reportes._get_matriz,
    "/api/lista": lista._get_lista,
}

RUTAS_POST = {
    "/api/procesar": ingesta._post_procesar,
    "/api/reprocesar": ingesta._post_reprocesar,
    "/api/reprocesar/lote": ingesta._post_reprocesar_lote,
    "/api/consolidado/abrir": reportes._post_consolidado_abrir,
    "/api/lista": lista._post_lista,
    "/api/lista/previsualizar": lista._post_lista_previsualizar,
    "/api/lista/importar": lista._post_lista_importar,
    "/api/abrir": sistema._post_abrir,
    "/api/apagar": sistema._post_apagar,
}

RUTAS_PUT = {
    "/api/lista": lista._put_lista,
}

RUTAS_PATCH = {
    "/api/reporte/registro": reportes._patch_reporte_registro,
}

RUTAS_DELETE = {
    "/api/lista": lista._delete_lista,
}
