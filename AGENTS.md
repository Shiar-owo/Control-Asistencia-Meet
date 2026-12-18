# AGENTS.md

Guía de referencia para agentes y colaboradores que trabajen en este repositorio.

## 1. Propósito del proyecto

Sistema local en Python para evaluar y gestionar la asistencia a reuniones de Google Meet (`Control-Asistencia-Meet`).

Combina una lista base de participantes (`lista.csv`) con los informes diarios de asistencia de Google Meet (`raw/DD-MM-YYYY.csv`) y genera reportes CSV en `reportes/DD-MM-YYYY.csv` marcando cada registro con **`A`** (asistencia), **`F`** (falta) o **`J`** (justificado en ediciones posteriores), según un tiempo mínimo de permanencia por defecto de **`155` minutos (`2 h 35 min`)**.

El sistema ofrece dos interfaces sobre el mismo núcleo (`asistencia.py`):
- **Interfaz web local** (`app.py` + `web/` + `iniciar.sh`): servidor HTTP en `127.0.0.1:8000` con API REST JSON, carga de archivos (individual, por lotes o desde Descargas), consultas por día/estudiante/matriz, gráfica SVG, auditoría de correos fuera de lista, edición/justificaciones, reprocesamiento, exportación consolidada y gestión de `lista.csv` con respaldos.
- **CLI** (`script_asistencia.py`): ejecuta la evaluación puntual de un informe desde terminal delegando en `asistencia.py`.

## 2. Entorno y dependencias

- **Python**: 3.7 o superior.
- **Dependencias**: cero dependencias externas. Solo biblioteca estándar de Python (`argparse`, `base64`, `binascii`, `csv`, `datetime`, `errno`, `http.server`, `json`, `os`, `platform`, `re`, `shutil`, `signal`, `subprocess`, `sys`, `tempfile`, `threading`, `unicodedata`, `unittest`, `urllib.parse`, `webbrowser`) y HTML/CSS/JS vanilla en `web/`.
- Mantener cero dependencias externas salvo petición explícita del usuario.

## 3. Estructura del proyecto

```text
.
├── asistencia/            # Paquete núcleo: constantes, texto_fechas, archivos, rutas, evaluacion, ingesta, reportes, participantes y descargas
├── servidor/              # Paquete del servidor HTTP local: seguridad, sistema, estaticos, http_server y rutas/
├── script_asistencia.py   # CLI que delega en asistencia/
├── app.py                 # Entrypoint delgado del servidor web local (delega en servidor/)
├── iniciar.sh             # Lanzador rápido en Linux/macOS (ejecuta python3 app.py reenviando "$@"; sin cd, usa su carpeta como --base-dir por defecto)
├── iniciar.bat            # Lanzador por doble clic en Windows (pushd, prueba py -3/python/python3, reenvía argumentos; mantener CRLF)
├── scripts/               # Scripts de servicio en segundo plano (Linux systemd --user y Windows Startup)
│   ├── instalar_servicio.sh
│   ├── desinstalar_servicio.sh
│   ├── instalar_servicio_windows.ps1
│   └── desinstalar_servicio_windows.ps1
├── web/                   # Interfaz web estática modular sin dependencias (css/ y ES Modules en js/)
│   ├── index.html
│   ├── css/
│   ├── js/
│   ├── logo.svg
│   ├── favicon.png
│   └── favicon.ico
├── tests/                 # Suite de pruebas automatizadas (unittest) por dominio y API
├── lista.csv              # Lista base REAL (raíz o raw/); ignorada por git (PII)
├── lista.ejemplo.csv      # Plantilla ficticia versionada; copiar como lista.csv
├── raw/                   # Informes de entrada de Google Meet (DD-MM-YYYY.csv)
├── reportes/              # Reportes generados (DD-MM-YYYY.csv y consolidado_*.csv); se crea automáticamente si no existe
├── .backups/              # Respaldos automáticos de lista.csv generados al editarla; ignorada por git
├── command.txt            # Comando de referencia rápida
├── README.md              # Documentación para uso diario
└── AGENTS.md              # Esta guía técnica
```

Nota sobre rutas de entrada: `ruta_entrada()` busca cada archivo en ruta absoluta (si aplica), `raw/<nombre>`, `raw/<nombre>.csv` y `<nombre>` relativo a `base_dir`. `ruta_lista()` busca `lista.csv` en `base_dir` o en `base_dir/raw/`.

## 4. Cómo ejecutar y probar

Desde la raíz del repositorio:

```bash
# Iniciar la interfaz web local (por defecto http://127.0.0.1:8000)
./iniciar.sh
# o directamente:
python3 app.py
python3 app.py --host 127.0.0.1 --puerto 8080 --no-browser

# Ejecutar el CLI (mínimo por defecto: 155 min / 2 h 35 min)
python3 script_asistencia.py lista.csv 01-12-2026.csv
python3 script_asistencia.py lista.csv 01-12-2026 --minimo 150

# Ejecutar la suite de pruebas automatizadas
python3 -m unittest discover -s tests -v
```

Flags de `app.py`: `--host` (defecto `127.0.0.1`), `--puerto` (defecto `8000`), `--no-browser`, `--base-dir` (defecto `.`) y `--downloads-dir` (carpeta de descargas personalizada). `iniciar.sh`/`iniciar.bat` reenvían estos argumentos. Los instaladores de servicio aceptan `--host`/`--puerto` (Linux) o `-ListenHost`/`-Puerto` (Windows) y verifican que el servidor quede activo.

`lista.csv` real no se versiona (`.gitignore`); el repo incluye `lista.ejemplo.csv` ficticia. `alerta_faltas` (backend) coincide con la UI: racha actual de `F` >= 2 o 3+ faltas.

## 5. Reglas de negocio y contrato de datos (invariantes)

- **Cruce solo por correo**: la comparación se hace únicamente por correo electrónico normalizado con `norm()` (normalización NFKD sin diacríticos, espacios colapsados y minúsculas). Nunca cruzar por nombre.
- **Suma de reconexiones**: si un correo aparece múltiples veces en el informe de Meet, `cargar_informe_detallado()` / `cargar_informe()` suma todas sus duraciones y cuenta las conexiones.
- **Universo cerrado y estado `Activo`/`Inactivo`**: solo se evalúan las personas activas presentes en `lista.csv` (columna opcional `Estado`, valores `Activo`/`Inactivo`; si no existe la columna, todos se consideran activos). Al combinar una nueva lista (`importar_lista_csv(..., modo="combinar")`), los participantes nuevos se agregan como `Activo`, los que regresan se reactivan y quienes ya no aparecen en la nueva lista pasan a `Inactivo` (permanecen registrados en `lista.csv`, **Por estudiante** y **Resumen y Matriz**, pero no se incluyen en nuevos reportes diarios). Al reprocesar días previos (`reprocesar_dia()`, `reprocesar_dias()`), los estudiantes inactivos conservan las asistencias que ya tenían en esos reportes (y no se añaden a días donde no tenían registro), sin aparecer como `fuera_de_lista`. La columna `Estado` no se copia a `reportes/DD-MM-YYYY.csv`. Los correos del informe de Meet que no estén en la lista (ni preservados como inactivos en reprocesamiento) no entran en `reportes/DD-MM-YYYY.csv`; se reportan aparte en `fuera_de_lista` (con detección heurística de `"monitor"` y hasta 3 posibles coincidencias por tokens de nombre/apellido contra los ausentes `F`).
- **Clasificación y estados válidos (`ESTADOS_VALIDOS = ("A", "F", "J")`)**:
  - No aparece en el informe de Meet → `F`, permanencia `0 h 00 min`, observación `"No aparece en la lista de Meet"`.
  - Aparece con `minutos < minimo` → `F`, observación `"Estuvo <permanencia>, menos de <minimo>"`.
  - Aparece con `minutos >= minimo` → `A`, observación vacía `""`.
  - Edición puntual desde la UI/API (`actualizar_registro()`): permite fijar `A`, `F` o `J` (justificado) y su observación asociada sobre un reporte ya generado. Al reprocesar días previos (`reprocesar_dia()`, `reprocesar_dias()`), los registros justificados (`J`) y sus `Observaciones` se conservan sin modificar (reportando `preservados_justificados` y `preservados_justificados_total`).
  - Umbral por defecto: `MINUTOS_MINIMOS = 155` (`2 h 35 min`).
  - Casos límite ("casi llegó"): `MARGEN_CASI_MINUTOS = 10`; marca `F` con `(minimo - margen_casi) <= minutos < minimo` (excluyendo ausentes que no aparecen en Meet).
- **Columnas `Nombre` y `Apellido` invertidas en `lista.csv`**: en los datos de entrada, la columna `Nombre` contiene los apellidos y `Apellido` contiene los nombres. El reporte de salida conserva exactamente las columnas de `lista.csv` en su orden original, agrega `Permanencia`, `Asistencia` y `Observaciones` al final, y ordena las filas por `(norm(Nombre), norm(Apellido))`.
- **Formato unificado de archivos, metadatos y compatibilidad histórica**:
  - Los nuevos archivos guardados por ingesta, reprocesamiento o CLI usan el nombre canónico `DD-MM-YYYY.csv` tanto en `raw/` como en `reportes/`.
  - Todo nuevo reporte generado en `reportes/DD-MM-YYYY.csv` incluye en la primera fila el metadato `Tiempo mínimo considerado:,<H h MM min (N min)>` antes del encabezado de columnas (`escribir_reporte_csv()`), y `actualizar_registro()` preserva dicha fila. `_leer_reporte_con_meta()` mantiene compatibilidad con reportes históricos sin esa fila (infiriendo el mínimo desde `Observaciones` cuando existe `"menos de ..."`).
  - Toda fecha expuesta por `asistencia.py` y mostrada en la interfaz web incluye el día de la semana (`Lunes`, `Martes`, ...) calculado según el calendario (`nombre_dia_semana()`), y `listar_dias()` incluye `mes_clave` (`YYYY-MM`) para agrupar selectores de fecha.
  - `fecha_de_nombre()` y `parse_fecha_str()` soportan `DD-MM-YYYY`, `YYYY-MM-DD` (incluyendo nombres exportados por Meet como `"Informe de asistencia a ... (2026-12-08 15:39).csv"`) y `DD-MM-YY`.
  - En lectura (`_descubrir_reportes()`, `buscar_raw_por_fecha()`, `buscar_reporte_por_fecha()`), se soportan reportes históricos `DD-MM-YY.csv` dando prioridad a `DD-MM-YYYY.csv` cuando ambos existen para la misma fecha.
  - `_descubrir_reportes()` ignora archivos ocultos (`.`), archivos de bloqueo de LibreOffice (`.~lock.*`), `.gitkeep` y exportaciones consolidadas (`consolidado_*.csv`).
- **Parsing flexible y escritura atómica de CSV**:
  - Lectura y escritura con codificación `utf-8-sig` (BOM para compatibilidad con Excel y LibreOffice).
  - Delimitador autodetectado entre `,`, `;` y `\t` mediante `_detectar_dialecto()` (`csv.Sniffer` con conteo de respaldo fuera de comillas).
  - Columnas detectadas por palabras clave normalizadas (`_resolver_columnas()` / `primera_columna()` sin reutilizar índices), sin importar el orden:
    - Informe de Meet: `correo` (`correo`, `email`, `e-mail`), `duracion`/`duration`/`tiempo`, y opcionalmente `nombre`/`first name` y `apellido`/`last name`.
    - Lista base: `nombre`, `apellido` y correo (`correo`, `email`, `e-mail`).
  - `parse_duracion()` soporta formato `HH:MM:SS` (ej. `02:15:00`) y texto (ej. `2 h 40 min`, `1 hr 5 min 30 s`, `45 min`), además de decimales (`1.5 h`, `1,5 h`), unidades en inglés (`hour`, `minute`, `sec`) y formato compacto (`1h30m`).
  - Toda escritura a disco (`escribir_csv_atomico()`, `_escribir_bytes_atomico()`) usa archivos temporales en el mismo directorio y `os.replace()`.
- **Alertas, consolidado y respaldos**:
  - `consultar_estudiantes()` marca `alerta_faltas = True` cuando `racha_faltas_actual >= 2` o `faltas >= 3`.
  - `exportar_consolidado()` escribe `reportes/consolidado_<desde>_a_<hasta>.csv` con totales, rachas y matriz por fecha.
  - Toda modificación o importación de `lista.csv` (`importar_lista_csv()`, `agregar_participante()`, `editar_participante()`, `eliminar_participante()`) llama primero a `respaldar_lista()`, guardando una copia en `.backups/lista_YYYYMMDD_HHMMSS.csv` (cuando `lista.csv` ya existe).

## 6. Arquitectura del servidor web (`app.py` y `web/`)

- `app.py` usa `ThreadingHTTPServer` (`ServidorAsistencia`) y `ManejadorAsistencia`:
  - Estáticos: `GET /`, `GET /styles.css`, `GET /app.js`, `GET /logo.svg`, `GET /favicon.png`, `GET /favicon.ico` (servidos desde `web/` con `Cache-Control: no-store`).
  - Ciclo de vida: maneja limpiamente `EADDRINUSE` (mensaje legible sin traceback y salida `1`), `PermissionError` (HTTP `409` legible si Excel u otro programa bloquea un CSV) y la señal `SIGTERM` para apagados ordenados bajo `systemd --user`.
  - Endpoints `GET`: `/api/config`, `/api/descargas`, `/api/dias` (incluye `dias` y `raws` con `listar_raws()`), `/api/reporte`, `/api/estudiantes`, `/api/estudiante`, `/api/matriz`, `/api/lista`.
  - Endpoints `POST`: `/api/procesar` (acepta archivos en base64 o nombres en `desde_descargas`), `/api/reprocesar`, `/api/reprocesar/lote` (reprocesa todos los `raw/` o un rango `desde`/`hasta` con `reprocesar_dias()`), `/api/consolidado/abrir`, `/api/lista`, `/api/lista/previsualizar` (`previsualizar_importar_lista_csv()` sin modificar disco), `/api/lista/importar` (modos `reemplazar` y `combinar`), `/api/abrir` (`reporte`, `raw`, `carpeta_reportes`, `carpeta_raw`), `/api/apagar`.
  - Endpoints `PUT` / `PATCH` / `DELETE`: `PUT /api/lista` (admite `activo` booleano opcional), `PATCH /api/reporte/registro`, `DELETE /api/lista`.
- **Seguridad y apertura local**:
  - Límite de cuerpo JSON: `MAX_BODY_BYTES = 20 * 1024 * 1024` (20 MB). Exceso → HTTP 413 con cierre de conexión; `desde_descargas` solo admite `.csv` y aplica el mismo límite.
  - Anti CSRF/DNS rebinding: se valida `Host` (127.0.0.1, localhost, [::1] y el host configurado, con el puerto real → 403); en POST/PUT/PATCH/DELETE se valida `Origin`/`Referer` (mismo host → 403) y `Content-Type: application/json` cuando hay cuerpo (415). Respuestas con `X-Content-Type-Options: nosniff` y `X-Frame-Options: DENY`.
  - Las mutaciones se serializan con un `threading.RLock` del servidor; `abrir_en_sistema()` lanza `ErrorAbrirSistema` (HTTP 501) si falta `xdg-open`/`open`.
  - Validación estricta contra path traversal y escapes por symlinks (`_validar_sin_traversal_nombre()`, `_esta_dentro()` con `os.path.realpath()` y `os.path.commonpath()`).
  - `log_message()` silenciado para no exponer correos electrónicos en logs HTTP.
  - `abrir_en_sistema()` usa `os.startfile` (Windows), `open` (macOS) o `xdg-open` (Linux) sin descargar copias duplicadas.

## 7. Convenciones de código, flujo Git y mantenimiento

- Código, comentarios, mensajes CLI/HTTP, encabezados CSV, UI y documentación en **español**.
- **Flujo obligatorio en Git/GitHub**: trabajar siempre en ramas descriptivas (nunca directo sobre `main`) y entregar los cambios mediante Pull Requests creados y fusionados con `gh`.
- Mantener la separación actual: lógica de dominio en `asistencia.py`, servidor HTTP en `app.py`, CLI delgado en `script_asistencia.py` y frontend vanilla en `web/` (incluyendo modo claro/oscuro persistente y paginación en todas las listas y tablas de la interfaz).
- Si se modifican argumentos CLI, endpoints HTTP, formato de columnas o reglas de asistencia, actualizar en conjunto `README.md`, `AGENTS.md`, el docstring de `script_asistencia.py` y las pruebas en `tests/`.

## 8. Privacidad (PII) y pruebas seguras

- `lista.csv`, `raw/*.csv`, `reportes/*.csv` y `.backups/*.csv` contienen nombres y correos electrónicos reales de estudiantes.
- **Nunca** leer ni copiar nombres o correos reales en código, tests, documentación, ejemplos ni mensajes de commit; usar siempre datos ficticios.
- No modificar `.gitignore` para exponer archivos reales de `raw/`, `reportes/` o `.backups/` (solo permanecen en el repo los archivos de ejemplo ficticios permitidos explícitamente).
- Al probar cambios manualmente o mediante la suite automatizada, **no sobrescribir datos reales**: `tests/test_asistencia.py` y `tests/test_app.py` operan sobre `tempfile.TemporaryDirectory()` y mocks de sistema (`abrir_en_sistema`). Cualquier prueba manual adicional con CLI o `app.py` debe usar un `--base-dir` o directorio temporal aislado.
- No eliminar archivos de bloqueo de LibreOffice (`.~lock.*.csv#`) si el usuario tiene reportes abiertos.

## 9. Puntos de atención técnicos

- `parse_duracion()` devuelve `float` (los segundos suman `s / 60`), mientras que `fmt()` redondea al minuto más cercano (`int(round(minutos))`). Un valor como `154.8` min se evalúa como `F` (`< 155`) pero se muestra como `2 h 35 min`; tener en cuenta este caso borde si se modifica la comparación o el formateo.
- En el CLI (`script_asistencia.py`), `ruta_entrada()` y `ruta_salida()` operan por defecto sobre `base_dir="."` (el `cwd`), mientras que en `app.py` puede especificarse con `--base-dir`.

## 10. Notas de la auditoría del núcleo

- Búsqueda `q`: todos los tokens deben aparecer (en cualquier orden) en apellidos, nombres o correo (y observaciones en reportes).
- "Casi llegó" usa la permanencia redondeada al minuto, igual en `evaluar_asistencia()` y `obtener_reporte()`.
- `raw/` y `reportes/` se indexan con el mismo criterio (`_indexar_csv_por_fecha()`); al sobrescribir/reprocesar se elimina el huérfano `DD-MM-YY.csv`. La ingesta escribe primero el reporte y lo revierte si falla el raw.
- `importar_lista_csv()` devuelve además `omitidos_sin_correo`; en modo `combinar` conserva columnas extra por encabezado.
- `agregar_participante()` crea `lista.csv` (`Nombre,Apellido,Correo`) si no existe. `--minimo` del CLI debe ser > 0. `desde > hasta` lanza `ValueError`.
