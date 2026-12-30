<p align="center">
  <img src="web/logo.svg" alt="Logo Control de Asistencia — Google Meet" width="72" height="72">
</p>

# Control de Asistencia — Google Meet

Aplicación web local y herramienta CLI en Python para evaluar, consultar y gestionar la asistencia a reuniones de Google Meet a partir de una lista base de participantes (`lista.csv`) y los informes diarios de asistencia de Meet.

## Requisitos

- **Python 3.7 o superior**
- **Cero dependencias externas**: utiliza únicamente la biblioteca estándar de Python y archivos estáticos HTML/CSS/JS locales.

## Regla de asistencia

La comparación se hace **únicamente por correo electrónico** normalizado (sin distinguir mayúsculas, tildes ni espacios extra):

| Situación | Estado | Observaciones |
|---|---|---|
| El correo no aparece en el informe de Meet | **F** | `No aparece en la lista de Meet` |
| Aparece, pero con menos del mínimo (por defecto **2 h 35 min** / `155` min) | **F** | `Estuvo <permanencia>, menos de <minimo>` |
| Aparece con el mínimo o más | **A** | *(vacía)* |
| Modificado o justificado manualmente desde la interfaz web | **A**, **F** o **J** | Según la observación registrada (los registros `J` y sus observaciones se conservan intactos al reprocesar) |

- Si una persona entró y salió varias veces durante la reunión, se **suman** todas sus conexiones.
- Solo se evalúan las personas presentes en `lista.csv`. Los correos del informe de Meet que no estén en la lista (monitores, invitados o estudiantes con otro correo) se muestran aparte en la sección de auditoría (*fuera de lista*), sin alterar la lista oficial.
- El tiempo mínimo es configurable tanto en la interfaz web (horas y minutos) como en el CLI (`--minimo`), manteniendo **`155` minutos (`2 h 35 min`)** por defecto.

## Estructura del proyecto

```text
.
├── app.py                 # Entrypoint del servidor web local (127.0.0.1:8000); delega en servidor/
├── asistencia/            # Paquete núcleo: constantes, texto_fechas, archivos, rutas, evaluacion, ingesta, reportes, participantes y descargas
├── servidor/              # Servidor HTTP local, seguridad, estáticos, apertura en SO y rutas API REST JSON
├── script_asistencia.py   # Interfaz de línea de comandos (CLI) que delega en asistencia/
├── iniciar.sh             # Lanzador rápido en Linux/macOS (reenvía sus argumentos a app.py)
├── iniciar.bat            # Lanzador por doble clic en Windows (prueba py -3, python y python3; reenvía argumentos)
├── scripts/               # Scripts de servicio en segundo plano (Linux y Windows)
│   ├── instalar_servicio.sh
│   ├── desinstalar_servicio.sh
│   ├── instalar_servicio_windows.ps1
│   └── desinstalar_servicio_windows.ps1
├── web/                   # Interfaz web local modular (HTML, CSS en css/ y ES Modules en js/)
│   ├── index.html
│   ├── css/
│   ├── js/
│   ├── logo.svg
│   ├── favicon.png
│   └── favicon.ico
├── tests/                 # Suite de pruebas automatizadas (unittest) por módulo y endpoint
├── lista.csv              # Lista base REAL de participantes (en la raíz o en raw/); NO se versiona (ignorada por git)
├── lista.ejemplo.csv      # Plantilla con datos ficticios: cópiala como lista.csv
├── raw/                   # Informes de entrada de Google Meet en formato DD-MM-YYYY.csv
├── reportes/              # Reportes generados en formato DD-MM-YYYY.csv (y consolidados exportados)
├── .backups/              # Respaldos automáticos de lista.csv (generada al editarla; ignorada por git)
├── command.txt            # Comando de referencia rápida
├── AGENTS.md              # Guía técnica para agentes y colaboradores
└── README.md              # Documentación de uso
```

## Interfaz web local

### Cómo iniciar

Desde la raíz del repositorio puedes usar el lanzador rápido o ejecutar `app.py` directamente:

```bash
# Linux / macOS: lanzador rápido (abre el navegador en http://127.0.0.1:8000)
./iniciar.sh

# Windows: haz doble clic en iniciar.bat o ejecuta desde terminal:
iniciar.bat
py app.py

# Cualquier sistema operativo con Python
python3 app.py
```

Opciones disponibles (válidas tanto para `python3 app.py` como para `./iniciar.sh`):

```bash
# Cambiar puerto o dirección local
python3 app.py --puerto 8080 --host 127.0.0.1

# Iniciar sin abrir automáticamente el navegador
python3 app.py --no-browser

# Usar otra carpeta de datos (lista.csv, raw/, reportes/) y otra carpeta de descargas
python3 app.py --base-dir /ruta/datos --downloads-dir /ruta/descargas
```

`iniciar.sh` e `iniciar.bat` reenvían todos sus argumentos a `app.py`. `iniciar.sh` no cambia de directorio (las rutas relativas se interpretan desde donde lo invocas) y usa su propia carpeta como `--base-dir` si no indicas uno. `iniciar.bat` usa `pushd` a su carpeta y muestra "Python no encontrado" si no hay un Python 3 funcional.

> **`lista.csv` no se versiona** (contiene datos personales). Para empezar, copia `lista.ejemplo.csv` a `lista.csv` y reemplaza su contenido.

Desde la barra superior de la interfaz también puedes abrir directamente la carpeta `reportes/` o detener el servidor de forma segura con **Apagar servidor**.

#### Dejar el servidor siempre activo en Linux (`systemd --user`)

Si no quieres abrir la terminal ni crear pestañas nuevas cada vez, puedes instalar el servidor como servicio de usuario en tu sesión de escritorio:

```bash
./scripts/instalar_servicio.sh
# Opcional: ./scripts/instalar_servicio.sh --host 127.0.0.1 --puerto 8000
```

El script valida `--host`/`--puerto`, escapa rutas con espacios en `ExecStart`, arranca el servicio una sola vez y verifica que quede activo (si falla muestra `journalctl` y sale con código 1).

- Corre en segundo plano con `--no-browser` en `http://127.0.0.1:8000` (solo guárdalo en tus marcadores).
- Al correr en tu sesión de usuario, conserva el acceso directo a la hoja de cálculo predeterminada (`xdg-open`, LibreOffice Calc), la carpeta `reportes/` y tu carpeta de Descargas.
- Comandos útiles:
  - Estado y logs: `systemctl --user status asistencia-meet` / `journalctl --user -u asistencia-meet -n 30`
  - Reiniciar / detener: `systemctl --user restart asistencia-meet` / `systemctl --user stop asistencia-meet`
  - Desinstalar el servicio: `./scripts/desinstalar_servicio.sh`

#### Dejar el servidor siempre activo en Windows (inicio automático)

Para iniciar el servidor en segundo plano (`pythonw.exe --no-browser`, sin ventana negra) cada vez que inicias sesión en Windows, ejecuta una vez en PowerShell desde la raíz del proyecto:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\instalar_servicio_windows.ps1
# Opcional: -ListenHost 127.0.0.1 -Puerto 8000
```

Tras iniciar el servidor, el script comprueba que responda en `/api/config`.

- Deja el servidor escuchando en `http://127.0.0.1:8000` (solo guárdalo en tus marcadores) y conserva la apertura directa de reportes en Excel y el escaneo de `Downloads`.
- Para quitar el inicio automático y detener el servidor:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\desinstalar_servicio_windows.ps1
# Si usaste otro host/puerto: -ListenHost 127.0.0.1 -Puerto 8000
```

> **Nota en Windows (Excel)**: si tienes un archivo CSV de `reportes/` abierto en Excel e intentas editarlo o reprocesarlo desde la web, Excel bloquea la escritura; ciérralo antes de guardar cambios.

### Funciones principales de la interfaz web

1. **Subir informes**
   - **Tiempo mínimo configurable**: selector de **Horas** y **Minutos** (por defecto `2 h 35 min` = `155` min), con botón para restaurar el valor predeterminado.
   - **Escaneo automático de Descargas**: detecta todos los informes compatibles con Meet (`.csv`, `.xlsx`, `.xlsm`, `.ods`) o con nombre típico dentro de tu carpeta de Descargas (`XDG_DOWNLOAD_DIR`, `~/Downloads` o `~/Descargas`), indicando si la fecha ya fue procesada, con buscador, filtro **Solo pendientes**, lista paginada y tablas de resultados con paginación configurable.
   - **Subida manual y por lotes**: arrastra o selecciona uno o varios CSV a la vez, incluidos los nombres originales descargados desde Google Meet (por ejemplo, `"Informe de asistencia a ano-bzrt-fpf (2026-12-08 15:39).csv"`).
   - **Detección de fecha, día y conflictos**: extrae automáticamente fechas `YYYY-MM-DD`, `DD-MM-YYYY` o `DD-MM-YY` del nombre del archivo (si no encuentra fecha, permite indicarla manualmente), muestra el día de la semana (`Lunes`, `Martes`, ...) según el calendario, normaliza el guardado en `raw/DD-MM-YYYY.csv` y genera `reportes/DD-MM-YYYY.csv` registrando `Tiempo mínimo considerado:`. Si la fecha ya existe, solicita confirmación antes de sobrescribir y conserva sin modificar las asistencias justificadas (`J`), sus observaciones y los registros históricos de inactivos.
   - **Modo oscuro**: botón en la barra superior para alternar entre tema claro y oscuro con persistencia local.

2. **Por día**
   - Al entrar a la pestaña siempre se abre el **último día procesado** (fecha más reciente en `reportes/`).
   - Barra superior fija (*sticky*) al desplazarse por el listado, con la **fecha del reporte destacada** (tarjeta tipo calendario con día de la semana, posición `Día N de M`, distintivo *Más reciente* o atajo *Ir al más reciente*) y flechas día anterior/siguiente; selectores compactos de **Mes** y **Día** (sin repetir porcentajes, que se muestran solo en el resumen) y salto directo por calendario (`Ir a fecha`).
   - Botón de acceso directo **Fuera de lista** (con contador) que abre y desplaza suavemente hacia la sección de auditoría `En Meet pero fuera de lista.csv`.
   - Paginación configurable (`10`, `25`, `50`, `100` o `Todos`) sobre la tabla diaria, combinable con búsqueda y filtros por estado.
   - Muestra explícitamente el **`Tiempo mínimo considerado:`** en cada reporte (leyéndolo del propio CSV o desde reportes históricos compatibles).
   - **Casos límite (*Casi llegó*)**: identifica y filtra a quienes quedaron cerca del mínimo configurado (por defecto dentro de los 10 minutos previos).
   - **Auditoría de correos fuera de `lista.csv`**: lista los correos presentes en el informe de Meet que no figuran en `lista.csv`, marcando posibles monitores y sugiriendo coincidencias por nombre/apellido entre los ausentes.
   - **Edición puntual y justificaciones**: permite cambiar el estado de cualquier estudiante a **`A`**, **`F`** o **`J`** (Justificado) y añadir observaciones (con botones rápidos como *Justificación médica*, *Problema de conexión* o *Permiso autorizado*).
   - **Reprocesamiento desde `raw/`**: permite recalcular el reporte de un día o **reprocesar en lote** todos los días con `raw/` cargado (o un rango de fechas) fijando el tiempo mínimo (por defecto `2 h 35 min`), con confirmación previa que avisa que se sobrescribirán los reportes actuales conservando sin modificar las asistencias justificadas (`J`) y sus observaciones. Si al reprocesar por rango faltan informes de Meet para ciertos días, muestra una advertencia listándolos (`Día, DD-MM-YYYY`) para aceptar reprocesar los disponibles o rechazar e ir guiado a **Subir informes**.
   - **Apertura directa y portapapeles**: abre el reporte o el archivo `raw` directamente en la hoja de cálculo predeterminada del sistema (Excel, LibreOffice Calc, etc., usando `xdg-open` en Linux, `open` en macOS, `os.startfile` en Windows) sin descargar copias duplicadas, y ofrece botones para copiar al portapapeles la **columna `A`/`F`** o la **lista de ausentes**.

3. **Por estudiante**
   - Buscador por apellidos, nombres o correo con filtro **Solo con faltas** y paginación en la lista de estudiantes.
   - Ficha individual con estadísticas acumuladas e historial día por día ordenado de más reciente a más antigua (con día de la semana, filtro **Solo faltas** / `A` / `J`, paginación configurable y acceso directo para editar/justificar).

4. **Resumen y Matriz**
   - **Gráfica SVG interactiva** con la tendencia diaria de asistencia.
   - **Tabla resumen** y **Matriz visual (`Estudiante × Días`)** con paginación configurable (`10`, `25`, `50`, `100` o `Todos`), filtros por rango de fechas, búsqueda, faltas totales mínimas, faltas consecutivas mínimas y ordenamiento (alfabético, más faltas o menor porcentaje).
   - **Consolidado en hoja de cálculo**: exporta `reportes/consolidado_<desde>_a_<hasta>.csv` (con `Estado`, `Asistencias`, `Faltas`, `Justificados`, `Porcentaje (%)`, `% c/ Justificados`, `Permanencia promedio`, rachas y columnas por fecha) y lo abre directamente en la aplicación predeterminada del sistema (Excel, LibreOffice Calc, etc.).

5. **Lista base**
   - Permite **importar un CSV** (arrastrar o seleccionar) para crear, **reemplazar** o **combinar** `lista.csv` deduplicando correos automáticamente.
   - En el modo **Combinar (agregar nuevos)**, muestra primero un pop-up de confirmación con los estudiantes nuevos que serán agregados y los estudiantes que ya no están en la nueva lista. Quienes ya no aparecen permanecen registrados en `lista.csv` con estado **`Inactivo`** (conservando sus asistencias anteriores, pero sin llenar nuevas asistencias en reportes posteriores), y se ofrece acceso directo para **reprocesar reportes** y evaluar a los nuevos estudiantes en días previos.
   - Permite buscar, filtrar por estado (`Todos`, `Activos`, `Inactivos`), paginar (`10`, `25`, `50`, `100` o `Todos`), agregar, editar (incluyendo estado `Activo`/`Inactivo`) y eliminar participantes de `lista.csv`.
   - Antes de aplicar cualquier importación o modificación sobre `lista.csv`, se crea automáticamente una copia de respaldo con marca de tiempo en `.backups/lista_YYYYMMDD_HHMMSS.csv`.

## Uso por línea de comandos (CLI)

El script CLI sigue disponible para automatización o ejecuciones puntuales desde la raíz del proyecto:

```bash
# Uso estándar (mínimo por defecto: 155 min / 2 h 35 min)
python3 script_asistencia.py lista.csv 01-12-2026.csv

# También acepta el nombre sin extensión .csv o ruta explícita (p. ej. raw/01-12-2026.csv)
python3 script_asistencia.py lista.csv 01-12-2026

# Umbral personalizado en minutos
python3 script_asistencia.py lista.csv 01-12-2026.csv --minimo 150
```

1. Primer argumento: archivo de lista base (`lista.csv` en raíz o en `raw/`).
2. Segundo argumento: informe de Meet (en `raw/` o ruta explícita).
3. El resultado se guarda en `reportes/DD-MM-YYYY.csv` usando la fecha detectada en el nombre del informe (o la fecha actual si no contiene fecha).

## Formato de los archivos CSV

**`lista.csv`** (con encabezado; el orden de las columnas no importa):

```csv
Apellido,Nombre,Dirección de correo electrónico
Marta,Díaz Ñaupa,marta@correo.com
Ana,Torres Pérez,ana@correo.com
```

> En este formato, la columna **`Nombre`** contiene los apellidos y la columna **`Apellido`** contiene los nombres. El reporte conserva las columnas originales y se ordena alfabéticamente por `(Nombre, Apellido)` sin distinguir tildes ni mayúsculas.

**`raw/DD-MM-YYYY.csv`** (informe descargado de Google Meet):

```csv
Nombre,Apellido,Correo electrónico,Duración
```

- Del informe se detectan automáticamente las columnas de correo y duración (más nombre y apellido para auditoría).
- La duración soporta texto (`2 h 40 min`, `1 hr 5 min 30 s`, `45 min`, `1.5 h`, `1,5 h`, `1h30m`, unidades en inglés) y `HH:MM:SS` (`02:15:00`). `--minimo` debe ser mayor que 0.
- Los CSV pueden estar delimitados por coma (`,`), punto y coma (`;`) o tabulación (`\t`) y se leen/escriben en `utf-8-sig` para compatibilidad directa con LibreOffice y Excel.

**`reportes/DD-MM-YYYY.csv`** (ejemplo de salida):

```csv
Tiempo mínimo considerado:,2 h 35 min (155 min)
Apellido,Nombre,Dirección de correo electrónico,Permanencia,Asistencia,Observaciones
Pedro,Álvarez Soto,pedro@correo.com,0 h 00 min,F,No aparece en la lista de Meet
Marta,Díaz Ñaupa,marta@correo.com,2 h 34 min,F,"Estuvo 2 h 34 min, menos de 2 h 35 min"
Luis,Gómez Ruiz,luis@correo.com,2 h 40 min,A,
Ana,Torres Pérez,ana@correo.com,2 h 40 min,A,
```

## Pruebas automatizadas

El proyecto incluye pruebas unitarias y de integración en `tests/` usando únicamente `unittest` y datos ficticios en directorios temporales (sin tocar archivos reales):

```bash
python3 -m unittest discover -s tests -v
```
