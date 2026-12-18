#!/usr/bin/env python3
"""
Entrypoint del servidor HTTP local para la aplicación web de control de asistencia.

Delega la implementación en el paquete `servidor/` manteniendo compatibilidad
con los lanzadores (`iniciar.sh`, `iniciar.bat`, `scripts/`) y pruebas.
"""

from servidor import (
    MAX_BODY_BYTES,
    ErrorAbrirSistema,
    ManejadorAsistencia,
    ServidorAsistencia,
    _HttpError,
    _host_para_url,
    _parse_int,
    _separar_host_puerto,
    abrir_en_sistema,
    crear_servidor,
    main,
)

if __name__ == "__main__":
    main()
