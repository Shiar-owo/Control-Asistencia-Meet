"""Núcleo de datos para el sistema de control de asistencia de reuniones de Google Meet.

Re-exporta la API pública de los submódulos para mantener compatibilidad directa.
"""

from . import archivos, constantes, descargas, evaluacion, ingesta, participantes, reportes, rutas, texto_fechas
from .archivos import (
    _detectar_dialecto,
    _escribir_bytes_atomico,
    escribir_csv_atomico,
    escribir_reporte_csv,
    extension_informe_soportada,
    leer_csv,
    leer_filas_archivo,
    leer_filas_bytes,
    primera_columna,
)
from .constantes import (
    COLUMNA_ESTADO_LISTA,
    DIAS_SEMANA,
    DIAS_SEMANA_CORTOS,
    ESTADOS_VALIDOS,
    ESTADO_LISTA_ACTIVO,
    ESTADO_LISTA_INACTIVO,
    ETIQUETA_TIEMPO_MINIMO,
    EXTENSIONES_INFORME_SOPORTADAS,
    MARGEN_CASI_MINUTOS,
    MINUTOS_MINIMOS,
)
from .descargas import (
    _es_csv_meet_compatible,
    _es_informe_meet_compatible,
    detectar_carpeta_descargas,
    escanear_descargas,
)
from .evaluacion import (
    cargar_informe,
    cargar_informe_detallado,
    cargar_participantes,
    evaluar_asistencia,
)
from .ingesta import (
    ingestar_informe,
    listar_raws,
    reprocesar_dia,
    reprocesar_dias,
)
from .participantes import (
    agregar_participante,
    editar_participante,
    eliminar_participante,
    importar_lista_csv,
    listar_participantes,
    previsualizar_importar_lista_csv,
    respaldar_lista,
)
from .reportes import (
    _descubrir_reportes,
    _leer_reporte_con_meta,
    _leer_reporte_csv,
    actualizar_registro,
    consultar_estudiantes,
    exportar_consolidado,
    historial_estudiante,
    limpiar_cache_reportes,
    listar_dias,
    obtener_matriz,
    obtener_reporte,
)
from .rutas import (
    buscar_raw_por_fecha,
    buscar_reporte_por_fecha,
    nombre_archivo_fecha,
    ruta_entrada,
    ruta_lista,
    ruta_salida,
)
from .texto_fechas import (
    fecha_de_nombre,
    fmt,
    fmt_fecha_con_dia,
    formatear_minimo_considerado,
    nombre_dia_corto,
    nombre_dia_semana,
    norm,
    parse_duracion,
    parse_fecha_str,
)
