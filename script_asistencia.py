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
        -> lee raw/lista.csv y raw/01-12-2026.csv
        -> genera reportes/01-12-26.csv, ordenado por la columna "Nombre"

Los archivos de entrada se leen desde la carpeta raw/. El informe de Meet se
llama DD-MM-YYYY.csv. El resultado siempre se guarda en reportes/ (se crea si
no existe) con el nombre DD-MM-YY.csv, usando la fecha del archivo de entrada.

Encabezados esperados (se buscan por nombre, el orden de las columnas da igual):
  archivo de Meet  : Nombre, Apellido, Correo electrónico, Duración
  lista.csv        : Apellido, Nombre, Dirección de correo electrónico
    (la columna "Nombre" tiene los apellidos y "Apellido" tiene los nombres;
     se ordena por "Nombre"). El resultado conserva las columnas originales
     y agrega Permanencia, Asistencia y Observaciones.
"""
import argparse
import csv
import datetime
import os
import re
import sys
import unicodedata

MINUTOS_MINIMOS = 2 * 60 + 35  # 155


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().lower()


def parse_duracion(texto):
    """Convierte '2 h 3 min', '1 hr 5 min 30 s', '45 min' o '02:15:00' a minutos."""
    t = norm(texto)
    m = re.fullmatch(r"(\d+):(\d{1,2}):(\d{1,2})", t)
    if m:
        h, mi, s = map(int, m.groups())
        return h * 60 + mi + s / 60
    h = re.search(r"(\d+)\s*(?:horas?|hrs?|h)\b", t)
    mi = re.search(r"(\d+)\s*(?:minutos?|mins?|m)\b", t)
    s = re.search(r"(\d+)\s*(?:segundos?|segs?|s)\b", t)
    total = 0.0
    if h:
        total += int(h.group(1)) * 60
    if mi:
        total += int(mi.group(1))
    if s:
        total += int(s.group(1)) / 60
    return total


def leer_csv(ruta):
    with open(ruta, newline="", encoding="utf-8-sig") as f:
        muestra = f.read(4096)
        f.seek(0)
        try:
            dialecto = csv.Sniffer().sniff(muestra, delimiters=",;\t")
        except csv.Error:
            dialecto = csv.excel
        return list(csv.reader(f, dialecto))


def primera_columna(encabezados, claves):
    for i, h in enumerate(encabezados):
        if any(k in norm(h) for k in claves):
            return i
    return None


def cargar_informe(ruta):
    """Devuelve {correo: minutos totales} del informe de Meet."""
    filas = leer_csv(ruta)
    correo_i = primera_columna(filas[0], ["correo", "email", "e-mail"])
    dur_i = primera_columna(filas[0], ["duracion", "duration", "tiempo"])
    if correo_i is None or dur_i is None:
        sys.exit("El informe de Meet debe tener columnas de correo y de duración.")
    por_correo = {}
    for fila in filas[1:]:
        if len(fila) <= max(correo_i, dur_i):
            continue
        correo = norm(fila[correo_i])
        if not correo:
            continue
        por_correo[correo] = por_correo.get(correo, 0) + parse_duracion(fila[dur_i])
    return por_correo


def cargar_participantes(ruta):
    """Devuelve (encabezado, filas, nom_i, ape_i, cor_i) del CSV de participantes."""
    filas = [f for f in leer_csv(ruta) if any(c.strip() for c in f)]
    enc = filas[0]
    nom_i = primera_columna(enc, ["nombre"])
    ape_i = primera_columna(enc, ["apellido"])
    cor_i = primera_columna(enc, ["correo", "email", "e-mail"])
    if nom_i is None or ape_i is None or cor_i is None:
        sys.exit('lista.csv debe tener encabezado con las columnas '
                 '"Nombre", "Apellido" y una de correo (p. ej. "Dirección de correo electrónico").')
    ancho = len(enc)
    datos = [(f + [""] * ancho)[:ancho] for f in filas[1:]]
    return enc, datos, nom_i, ape_i, cor_i


def fecha_de_nombre(nombre):
    """Extrae la fecha del nombre del archivo: DD-MM-YYYY (o YYYY-MM-DD como respaldo)."""
    m = re.search(r"(?<!\d)(\d{2})-(\d{2})-(\d{4})(?!\d)", nombre)
    try:
        if m:
            d, mes, a = map(int, m.groups())
            return datetime.date(a, mes, d)
        m = re.search(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", nombre)
        if m:
            a, mes, d = map(int, m.groups())
            return datetime.date(a, mes, d)
    except ValueError:
        pass
    return None


def ruta_salida(ruta_informe):
    """reportes/DD-MM-YY.csv, con la fecha tomada del nombre del archivo de entrada.

    Ej.: 'raw/01-12-2026.csv' -> reportes/01-12-26.csv
    """
    nombre = os.path.basename(ruta_informe)
    fecha = fecha_de_nombre(nombre)
    if fecha is None:
        fecha = datetime.date.today()
        print(f"Aviso: no encontré una fecha en '{nombre}'; uso la de hoy ({fecha:%d-%m-%y}).")
    os.makedirs("reportes", exist_ok=True)
    return os.path.join("reportes", f"{fecha:%d-%m-%y}.csv")


def ruta_entrada(nombre):
    """Busca el archivo en raw/ (si no está ahí, prueba la ruta tal cual)."""
    for candidato in (os.path.join("raw", nombre), os.path.join("raw", nombre + ".csv"), nombre):
        if os.path.isfile(candidato):
            return candidato
    disponibles = sorted(os.listdir("raw")) if os.path.isdir("raw") else []
    sys.exit(f"No encontré '{nombre}' en la carpeta raw/."
             + (f" Archivos en raw/: {', '.join(disponibles)}" if disponibles else " La carpeta raw/ no existe o está vacía."))


def fmt(minutos):
    m = int(round(minutos))
    return f"{m // 60} h {m % 60:02d} min"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lista", help="CSV con la lista de participantes, p. ej. lista.csv (se busca en raw/)")
    ap.add_argument("informe", help="Informe de Meet, p. ej. 01-12-2026.csv (se busca en raw/)")
    ap.add_argument("--minimo", type=int, default=MINUTOS_MINIMOS,
                    help=f"Minutos mínimos para asistencia (por defecto {MINUTOS_MINIMOS})")
    args = ap.parse_args()

    ruta_informe = ruta_entrada(args.informe)
    por_correo = cargar_informe(ruta_informe)
    enc, filas, nom_i, ape_i, cor_i = cargar_participantes(ruta_entrada(args.lista))

    resultado = []
    for fila in filas:
        minutos = por_correo.get(norm(fila[cor_i]))  # None si el correo no está en el informe
        estado = "A" if minutos is not None and minutos >= args.minimo else "F"
        if minutos is None:
            obs = "No aparece en la lista de Meet"
        elif estado == "F":
            obs = f"Estuvo {fmt(minutos)}, menos de {fmt(args.minimo)}"
        else:
            obs = ""
        resultado.append(fila + [fmt(minutos or 0), estado, obs])

    # Orden alfabético por la columna "Nombre" (apellidos), luego por "Apellido" (nombres)
    resultado.sort(key=lambda r: (norm(r[nom_i]), norm(r[ape_i])))

    salida = ruta_salida(ruta_informe)
    with open(salida, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow([c.strip() for c in enc] + ["Permanencia", "Asistencia", "Observaciones"])
        w.writerows(resultado)

    a = sum(1 for r in resultado if r[-2] == "A")
    print(f"{len(resultado)} participantes: {a} con A, {len(resultado) - a} con F")
    print(f"Resultado guardado en {salida}")


if __name__ == "__main__":
    main()
