"""Constantes de dominio y configuración para el sistema de asistencia."""

MINUTOS_MINIMOS = 155  # 2 h 35 min
MARGEN_CASI_MINUTOS = 10
ESTADOS_VALIDOS = ("A", "F", "J")
ETIQUETA_TIEMPO_MINIMO = "Tiempo mínimo considerado:"
COLUMNA_ESTADO_LISTA = "Estado"
ESTADO_LISTA_ACTIVO = "Activo"
ESTADO_LISTA_INACTIVO = "Inactivo"
_VALORES_ESTADO_INACTIVO = frozenset({
    "inactivo", "inactiva", "retirado", "retirada", "baja", "no", "false", "0",
})
DIAS_SEMANA = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")
DIAS_SEMANA_CORTOS = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")
EXTENSIONES_INFORME_SOPORTADAS = (".csv", ".xlsx", ".xlsm", ".ods")
_MAX_XML_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
_BUILTIN_TIME_FMTS = frozenset({18, 19, 20, 21, 45, 46, 47})

_CONECTORES_NOMBRE = frozenset({
    "del", "las", "los", "con", "sin", "por", "para", "san", "santa", "una", "uno",
})
