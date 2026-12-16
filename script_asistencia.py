#!/usr/bin/env python3
"""
Evalúa la asistencia a partir del informe de Google Meet.

Reglas (se compara SOLO por correo):
  - El correo no aparece en el informe de Meet           -> F
  - Aparece, pero permaneció menos de 2 h 35 min (155)   -> F
  - Aparece y permaneció 2 h 35 min o más                -> A
  - Si el correo aparece varias veces (entró y salió), se suman los tiempos.
  - Solo se consideran los de la lista de participantes; los correos del
    informe que no estén en la lista se ignoran.

Uso:
    python3 script_asistencia.py lista.csv 01-12-2026.csv
    python3 script_asistencia.py lista.csv 01-12-2026 --minimo 150
        -> lee lista.csv (o raw/lista.csv) y raw/01-12-2026.csv
        -> genera reportes/01-12-2026.csv, ordenado por la columna "Nombre"

Opciones:
  --minimo N   Minutos mínimos de permanencia para marcar A (entero > 0; por
               defecto 155 = 2 h 35 min). El reporte guarda en su primera fila
               el metadato "Tiempo mínimo considerado:,<H h MM min (N min)>"
               antes del encabezado de columnas.

Los archivos de entrada se leen desde la carpeta raw/. El informe de Meet se
llama DD-MM-YYYY.csv. El resultado siempre se guarda en reportes/ (se crea si
no existe) con el nombre DD-MM-YYYY.csv, usando la fecha del archivo de entrada.

Encabezados esperados (se buscan por nombre, el orden de las columnas da igual):
  archivo de Meet  : Nombre, Apellido, Correo electrónico, Duración
  lista.csv        : Apellido, Nombre, Dirección de correo electrónico
    (la columna "Nombre" tiene los apellidos y "Apellido" tiene los nombres;
     se ordena por "Nombre"). El resultado conserva las columnas originales
     y agrega Permanencia, Asistencia y Observaciones.
"""
import argparse
import os
import sys

from asistencia import (
    MINUTOS_MINIMOS,
    escribir_reporte_csv,
    evaluar_asistencia,
    ruta_entrada,
    ruta_lista,
    ruta_salida,
)


def _minimo_positivo(valor):
    try:
        n = int(valor)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{valor}' no es un entero válido.")
    if n <= 0:
        raise argparse.ArgumentTypeError("--minimo debe ser mayor que 0.")
    return n


def _resolver_lista(nombre):
    """Usa ruta_lista() (raíz o raw/) para 'lista.csv'; en otro caso busca en raw/."""
    if os.path.basename(nombre).lower() == "lista.csv" and not os.path.isabs(nombre):
        return ruta_lista()
    return ruta_entrada(nombre)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lista", help="CSV con la lista de participantes, p. ej. lista.csv (se busca en raw/)")
    ap.add_argument("informe", help="Informe de Meet, p. ej. 01-12-2026.csv (se busca en raw/)")
    ap.add_argument(
        "--minimo",
        type=_minimo_positivo,
        default=MINUTOS_MINIMOS,
        help=f"Minutos mínimos para asistencia (por defecto {MINUTOS_MINIMOS})",
    )
    args = ap.parse_args()

    try:
        ruta_lista_csv = _resolver_lista(args.lista)
        ruta_informe = ruta_entrada(args.informe)
        resultado = evaluar_asistencia(ruta_lista_csv, ruta_informe, minimo=args.minimo)
        salida = ruta_salida(ruta_informe)
        escribir_reporte_csv(salida, resultado["encabezado_salida"], resultado["filas_csv"], args.minimo)
    except PermissionError as exc:
        sys.exit(f"Sin permiso o archivo bloqueado (¿abierto en Excel/LibreOffice?): {exc}")
    except (FileNotFoundError, ValueError) as exc:
        sys.exit(str(exc))
    except OSError as exc:
        sys.exit(f"Error de entrada/salida: {exc}")

    resumen = resultado["resumen"]
    print(f"{resumen['total']} participantes: {resumen['asistencias']} con A, {resumen['faltas']} con F")
    print(f"Resultado guardado en {salida}")


if __name__ == "__main__":
    main()
