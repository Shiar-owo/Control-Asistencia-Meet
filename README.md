# Control de asistencia con Google Meet

Script que toma el informe de asistencia de Google Meet y una lista de participantes, y marca a cada persona con **A** (asistencia) o **F** (falta) según el tiempo que permaneció en la reunión.

## Regla de asistencia

La comparación se hace **solo por correo electrónico** (sin distinguir mayúsculas):

| Situación | Resultado |
|---|---|
| El correo no aparece en el informe de Meet | **F** |
| Aparece, pero con menos de 2 h 35 min | **F** |
| Aparece con 2 h 35 min o más | **A** |

- Si una persona entró y salió varias veces, se **suman** todos sus tiempos.
- Solo se consideran los participantes de la lista. Los correos del informe de Meet que no estén en la lista se ignoran.

## Requisitos

- Python 3.7 o superior
- No necesita instalar librerías externas

## Estructura de carpetas

```
.
├── script_asistencia.py
├── raw/
│   ├── lista.csv          ← lista de participantes
│   └── 01-12-2026.csv     ← informe de Meet (DD-MM-YYYY.csv)
└── reportes/
    └── 01-12-26.csv       ← resultado (se genera solo)
```

- Los archivos de entrada se leen siempre desde `raw/`.
- El resultado se guarda siempre en `reportes/`, que se crea si no existe.

## Formato de los archivos de entrada

**`raw/lista.csv`** (con encabezado; el orden de las columnas no importa):

```
Apellido,Nombre,Dirección de correo electrónico
Marta,Díaz Ñaupa,marta@correo.com
Ana,Torres Pérez,ana@correo.com
```

> La columna **Nombre** contiene los apellidos y la columna **Apellido** contiene los nombres. El resultado se ordena por la columna **Nombre**.

**`raw/DD-MM-YYYY.csv`** (informe descargado de Meet):

```
Nombre,Apellido,Correo electrónico,Duración
```

Del informe solo se usan las columnas de correo y duración. La duración puede venir como `2 h 40 min`, `1 hr 5 min 30 s`, `45 min` o `02:15:00`.

Los CSV pueden estar separados por comas, punto y coma o tabulaciones.

## Uso

```
python3 script_asistencia.py lista.csv 01-12-2026.csv
```

1. Primer parámetro: la lista de participantes (en `raw/`).
2. Segundo parámetro: el informe de Meet (en `raw/`), con o sin la extensión `.csv`.

Opción para cambiar el mínimo de minutos (por defecto 155, es decir 2 h 35 min):

```
python3 script_asistencia.py lista.csv 01-12-2026.csv --minimo 150
```

## Resultado

Se genera `reportes/DD-MM-YY.csv`, donde la fecha se toma del nombre del archivo de Meet (`01-12-2026.csv` → `reportes/01-12-26.csv`).

El archivo conserva las columnas de `lista.csv` en el mismo orden y agrega tres al final:

```
Apellido,Nombre,Dirección de correo electrónico,Permanencia,Asistencia,Observaciones
Pedro,Álvarez Soto,pedro@correo.com,0 h 00 min,F,No aparece en la lista de Meet
Marta,Díaz Ñaupa,marta@correo.com,2 h 34 min,F,"Estuvo 2 h 34 min, menos de 2 h 35 min"
Luis,Gómez Ruiz,luis@correo.com,2 h 40 min,A,
Ana,Torres Pérez,ana@correo.com,2 h 40 min,A,
```

- **Permanencia**: tiempo total que estuvo en la reunión.
- **Asistencia**: `A` o `F`.
- **Observaciones**: solo se llena en las `F`. Indica si no aparece en la lista de Meet o cuánto tiempo estuvo.
- Las filas salen ordenadas alfabéticamente por la columna **Nombre** (sin tener en cuenta tildes ni la ñ).

## Notas

- Si dos reuniones tienen la misma fecha, la segunda sobrescribe el resultado de la primera.
- Si el nombre del archivo de Meet no contiene una fecha, el script avisa y usa la fecha de hoy.
- Una persona que entre a Meet sin que su correo quede registrado en el informe aparecerá con **F**, aunque haya estado toda la reunión.
- Si no encuentra un archivo de entrada, el script muestra qué archivos hay en `raw/`.
# Asistencia-Checker-CEPRUNSA
