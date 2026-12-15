# AGENTS.md

Guía de referencia para agentes y colaboradores que trabajen en este repositorio.

## 1. Propósito del proyecto

Mini-sistema CLI en Python (`script_asistencia.py`) para evaluar la asistencia a reuniones de Google Meet (CEPRUNSA).

Recibe una lista base de participantes (`lista.csv`) y el informe diario de asistencia de Google Meet (`raw/DD-MM-YYYY.csv`), y genera un reporte CSV en `reportes/DD-MM-YY.csv` marcando a cada persona con **`A`** (asistencia) o **`F`** (falta) según un tiempo mínimo de permanencia (`--minimo`, por defecto `155` minutos = `2 h 35 min`).

## 2. Entorno y dependencias

- **Python**: 3.7 o superior.
- **Dependencias**: solo biblioteca estándar (`argparse`, `csv`, `datetime`, `os`, `re`, `sys`, `unicodedata`).
- Mantener cero dependencias externas salvo petición explícita del usuario.

## 3. Estructura del proyecto

```text
.
├── script_asistencia.py   # Lógica completa (normalización, CSV, duraciones, evaluación y salida)
├── lista.csv              # Lista base de participantes (puede estar en raíz o en raw/)
├── raw/                   # Informes de entrada de Google Meet (DD-MM-YYYY.csv)
├── reportes/              # Reportes generados (DD-MM-YY.csv); se crea automáticamente si no existe
├── command.txt            # Comando de referencia rápida
└── README.md              # Documentación para uso diario
```

Nota sobre rutas de entrada: `ruta_entrada()` busca cada archivo primero en `raw/<nombre>`, luego en `raw/<nombre>.csv` y finalmente en `<nombre>` tal cual (por eso `lista.csv` funciona tanto en la raíz como dentro de `raw/`).

## 4. Cómo ejecutar

Desde la raíz del repositorio:

```bash
# Uso estándar (mínimo por defecto: 155 min / 2 h 35 min)
python3 script_asistencia.py lista.csv 01-12-2026.csv

# También acepta el nombre sin extensión .csv o ruta explícita (p. ej. raw/01-12-2026.csv)
python3 script_asistencia.py lista.csv 01-12-2026

# Umbral personalizado en minutos
python3 script_asistencia.py lista.csv 01-12-2026.csv --minimo 150
```

## 5. Reglas de negocio y contrato de datos (invariantes)

- **Cruce solo por correo**: la comparación se hace únicamente por correo electrónico normalizado con `norm()` (normalización NFKD sin diacríticos, espacios colapsados y minúsculas). Nunca cruzar por nombre.
- **Suma de reconexiones**: si un correo aparece múltiples veces en el informe de Meet, `cargar_informe()` suma todas sus duraciones.
- **Universo cerrado**: solo se evalúan las personas presentes en `lista.csv`. Los correos del informe de Meet que no estén en la lista (monitores, invitados, etc.) se ignoran.
- **Clasificación**:
  - No aparece en el informe de Meet → `F`, permanencia `0 h 00 min`, observación `"No aparece en la lista de Meet"`.
  - Aparece con `minutos < --minimo` → `F`, observación `"Estuvo <permanencia>, menos de <minimo>"`.
  - Aparece con `minutos >= --minimo` → `A`, observación vacía `""`.
- **Columnas `Nombre` y `Apellido` invertidas en `lista.csv`**: en los datos de entrada, la columna `Nombre` contiene los apellidos y `Apellido` contiene los nombres. El reporte de salida conserva exactamente las columnas de `lista.csv` en su orden original, agrega `Permanencia`, `Asistencia` y `Observaciones` al final, y ordena las filas por `(norm(Nombre), norm(Apellido))`.
- **Parsing flexible de CSV y duraciones**:
  - Lectura y escritura con codificación `utf-8-sig` (BOM para compatibilidad con Excel y LibreOffice).
  - Delimitador autodetectado entre `,`, `;` y `\t` mediante `csv.Sniffer` (con respaldo `csv.excel`).
  - Columnas detectadas por palabras clave normalizadas (`primera_columna()`), sin importar el orden:
    - Informe de Meet: correo (`correo`, `email`, `e-mail`) y duración (`duracion`, `duration`, `tiempo`).
    - Lista base: `nombre`, `apellido` y correo (`correo`, `email`, `e-mail`).
  - `parse_duracion()` soporta formato `HH:MM:SS` (ej. `02:15:00`) y texto (ej. `2 h 40 min`, `1 hr 5 min 30 s`, `45 min`).
- **Nombrado del archivo de salida**: `ruta_salida()` extrae la fecha `DD-MM-YYYY` (o `YYYY-MM-DD` como respaldo) del nombre del archivo de Meet y guarda en `reportes/DD-MM-YY.csv` (sobrescribiendo si ya existe). Si no detecta fecha, imprime un aviso y usa la fecha actual.

## 6. Convenciones de código y mantenimiento

- Código, comentarios, mensajes CLI, encabezados CSV y documentación en **español**.
- Mantener la arquitectura simple y autocontenida en `script_asistencia.py`, salvo que un crecimiento futuro justifique modularizar.
- Si se modifican argumentos CLI, formato de columnas o reglas de asistencia, actualizar en conjunto `README.md` y el docstring de `script_asistencia.py`.

## 7. Privacidad (PII) y pruebas seguras

- `lista.csv`, `raw/*.csv` y `reportes/*.csv` contienen nombres y correos electrónicos reales de estudiantes.
- **Nunca** copiar nombres ni correos reales en código, tests, documentación, ejemplos ni mensajes de commit; usar siempre datos ficticios.
- No modificar `.gitignore` para exponer archivos reales de `raw/` o `reportes/`.
- No existe una suite de tests automatizada por ahora. Al probar cambios sobre `script_asistencia.py`, **no sobrescribir reportes reales en `reportes/`**: ejecutar las pruebas desde un directorio temporal (p. ej. `/tmp/...`) con CSVs ficticios, ya que `ruta_entrada()` y `ruta_salida()` operan sobre `raw/` y `reportes/` relativos al directorio de trabajo actual (`cwd`).
- No eliminar archivos de bloqueo de LibreOffice (`.~lock.*.csv#`) si el usuario tiene reportes abiertos.

## 8. Puntos de atención técnicos

- `parse_duracion()` devuelve `float` (los segundos suman `s / 60`), mientras que `fmt()` redondea al minuto más cercano (`int(round(minutos))`). Un valor como `154.8` min se evalúa como `F` (`< 155`) pero se muestra como `2 h 35 min`; tener en cuenta este caso borde si se modifica la comparación o el formateo.
- `ruta_entrada()` y `ruta_salida()` dependen del `cwd`: el script debe ejecutarse desde el directorio raíz del proyecto (o desde la carpeta temporal donde existan `raw/` y `reportes/`).
