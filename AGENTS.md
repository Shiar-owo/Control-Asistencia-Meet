# AGENTS.md

Guía de referencia técnica para agentes y colaboradores que trabajen en este repositorio.

## 1. Propósito del proyecto

Sistema local en Python para evaluar y gestionar la asistencia a reuniones de Google Meet (`Control-Asistencia-Meet`).

Combina una lista base de participantes (`lista.csv`) con los informes diarios de asistencia de Google Meet (`raw/DD-MM-YYYY.csv`, aceptando `.csv`, `.xlsx`, `.xlsm` y `.ods`) y genera reportes CSV en `reportes/DD-MM-YYYY.csv` marcando cada registro con **`A`** (asistencia), **`F`** (falta) o **`J`** (justificado), según un tiempo mínimo de permanencia por defecto de **`155` minutos (`2 h 35 min`)**.

Ofrece dos interfaces sobre el paquete núcleo `asistencia/`:
- **Interfaz web local** (`app.py` → `servidor/` + `web/`): servidor HTTP en `127.0.0.1:8000` con API REST JSON y frontend modular sin build step.
- **CLI** (`script_asistencia.py`): evalúa puntualmente un informe desde terminal delegando en `asistencia/`.

## 2. Entorno y dependencias

- **Python**: 3.7 o superior.
- **Cero dependencias externas**: solo biblioteca estándar de Python y HTML/CSS/JS vanilla (ES Modules nativos en `web/js/`). No añadir dependencias externas salvo petición explícita.

## 3. Estructura del proyecto

```text
.
├── asistencia/            # Paquete núcleo: constantes, texto_fechas, archivos, rutas, evaluacion, ingesta, reportes, participantes, descargas
├── servidor/              # Servidor HTTP local: seguridad, sistema, estaticos, http_server y rutas/{ingesta,reportes,lista,sistema}
├── script_asistencia.py   # CLI que delega en asistencia/
├── app.py                 # Entrypoint delgado del servidor web local (delega en servidor/)
├── iniciar.sh / .bat      # Lanzadores Linux/macOS y Windows (reenvían argumentos a app.py; iniciar.bat en CRLF)
├── scripts/               # Servicios en segundo plano (Linux systemd --user y Windows Startup)
├── web/                   # Interfaz web modular: index.html, css/{tokens,base,vistas,modales,responsive}.css, js/ (ES Modules)
├── tests/                 # Suite unittest modular: helpers*, test_{archivos,ingesta_reproceso,reportes_consultas,participantes,descargas,api_*}.py
├── lista.ejemplo.csv      # Plantilla ficticia versionada (lista.csv real se ignora por PII)
├── raw/                   # Informes Meet canonizados (DD-MM-YYYY.csv)
├── reportes/              # Reportes diarios (DD-MM-YYYY.csv) y consolidado_*.csv
└── .backups/              # Respaldos automáticos de lista.csv (ignorada por git)
```

Nota de rutas: `ruta_entrada()` busca en ruta absoluta, `raw/<nombre>`, `raw/<nombre>.csv` o `<nombre>` relativo a `base_dir`. `ruta_lista()` busca `lista.csv` en `base_dir` o `base_dir/raw/`.

## 4. Cómo ejecutar y probar

```bash
# Interfaz web local (http://127.0.0.1:8000)
./iniciar.sh
python3 app.py --host 127.0.0.1 --puerto 8080 --no-browser

# CLI (mínimo por defecto: 155 min / 2 h 35 min)
python3 script_asistencia.py lista.csv 01-12-2026.csv --minimo 150

# Suite de pruebas completa + verificación sintaxis ESM
python3 -m unittest discover -s tests -v
find web/js -name '*.js' -print0 | xargs -0 -n1 node --experimental-default-type=module --check
```

Flags de `app.py`: `--host`, `--puerto`, `--no-browser`, `--base-dir` y `--downloads-dir`.

## 5. Reglas de negocio y contrato de datos (invariantes)

- **Cruce solo por correo**: comparación únicamente por correo normalizado con `norm()` (NFKD sin diacríticos, espacios colapsados, minúsculas). Nunca cruzar por nombre.
- **Suma de reconexiones**: `cargar_informe_detallado()` suma todas las duraciones por correo y cuenta conexiones.
- **Universo cerrado y estado `Activo`/`Inactivo`**: solo se evalúan personas activas en `lista.csv` (columna opcional `Estado`). Al combinar (`importar_lista_csv(..., modo="combinar")`), los nuevos entran como `Activo`, los que regresan se reactivan y los ausentes en la nueva lista pasan a `Inactivo` (permanecen en `lista.csv`, **Por estudiante** y **Resumen y Matriz**, pero no en nuevos reportes diarios). Al reprocesar, los `Inactivo` conservan sus asistencias previas donde ya tenían registro sin aparecer como `fuera_de_lista`. La columna `Estado` no se copia a `reportes/`. Los correos fuera de lista se reportan aparte en `fuera_de_lista` (detectando `"monitor"` y hasta 3 coincidencias contra ausentes `F`).
- **Clasificación (`ESTADOS_VALIDOS = ("A", "F", "J")`, `MINUTOS_MINIMOS = 155`, `MARGEN_CASI_MINUTOS = 10`)**:
  - No aparece en Meet → `F`, `0 h 00 min`, `"No aparece en la lista de Meet"`.
  - `minutos < minimo` → `F`, `"Estuvo <permanencia>, menos de <minimo>"`. Casi llegó: `(minimo - margen_casi) <= round(minutos) < minimo`.
  - `minutos >= minimo` → `A`, `""`.
  - `actualizar_registro()` permite fijar `A`, `F` o `J` y observación. Al reprocesar (`reprocesar_dia()`, `reprocesar_dias()`) o sobrescribir al subir (`ingestar_informe(..., sobrescribir=True)`), los registros **`J` y sus `Observaciones` (así como los registros históricos de `Inactivo`) se conservan sin modificar** (reportando `preservados_justificados` y `preservados_justificados_total`).
- **Columnas `Nombre`/`Apellido` invertidas en `lista.csv`**: `Nombre` contiene apellidos y `Apellido` contiene nombres. El reporte conserva las columnas originales en orden, añade `Permanencia`, `Asistencia`, `Observaciones` y ordena por `(norm(Nombre), norm(Apellido))`.
- **Archivos, metadatos, historial y caché**:
  - Nuevos archivos en `raw/` y `reportes/` usan nombre canónico `DD-MM-YYYY.csv`; en lectura se soportan `DD-MM-YY.csv` históricos priorizando `DD-MM-YYYY.csv`. `_descubrir_reportes()` ignora `.` ocultos, `.~lock.*` y `consolidado_*.csv`.
  - Todo reporte nuevo incluye `Tiempo mínimo considerado:,<H h MM min (N min)>` en la fila 1 (`_leer_reporte_con_meta()` infiere el mínimo en históricos sin esa fila).
  - `_leer_reporte_con_meta()` usa caché acotado (512 entradas) con `threading.RLock` indexado por `(realpath, st_ino, st_mtime_ns, st_size)` devolviendo copias defensivas (`limpiar_cache_reportes()`).
  - `historial_estudiante()` / `GET /api/estudiante` devuelve `historial` ordenado de **más reciente a más antigua** junto con `resumen` (`dias_totales`, `asistencias`, `faltas`, `justificados`, porcentajes, promedio, rachas y `alerta_faltas`).
- **Parsing y escritura atómica**: `utf-8-sig`, delimitador autodetectado (`,`, `;`, `\t`), columnas por palabras clave sin colisión de índices, soporte multi-hoja de `.csv`/`.xlsx`/`.xlsm`/`.ods` (`.xls` legado rechazado con mensaje claro), `parse_duracion()` flexible (`HH:MM:SS`, `HH:MM`, texto ES/EN, decimales, compacto) y escritura atómica vía archivo temporal + `os.replace()`.
- **Alertas, consolidado y respaldos**: `alerta_faltas = racha_faltas_actual >= 2 or faltas >= 3`. `exportar_consolidado()` escribe `reportes/consolidado_<desde>_a_<hasta>.csv` (incluyendo `Estado`, `% c/ Justificados`, `Permanencia promedio` y sanitización de prefijos de fórmula). Toda edición/importación de `lista.csv` respalda antes en `.backups/lista_YYYYMMDD_HHMMSS.csv`.

## 6. Arquitectura del servidor web (`servidor/` y `web/`)

- `servidor/http_server.py` (`ThreadingHTTPServer`):
  - Estáticos (`servidor/estaticos.py`): sirve `web/` (incluyendo `/css/*` y `/js/*`) con `Cache-Control: no-store`, lista blanca de extensiones (`.html`, `.css`, `.js`, `.svg`, `.png`, `.ico`) y bloqueo de traversal, ocultos y symlinks externos.
  - Ciclo de vida: maneja `EADDRINUSE` (salida `1`), `PermissionError` (`409` legible si Excel bloquea un CSV) y `SIGTERM`.
  - Endpoints `GET`: `/api/config`, `/api/descargas`, `/api/dias`, `/api/reporte`, `/api/estudiantes`, `/api/estudiante`, `/api/matriz`, `/api/lista`.
  - Endpoints `POST` / `PUT` / `PATCH` / `DELETE`: `/api/procesar` (base64 o `desde_descargas` en `.csv`/`.xlsx`/`.xlsm`/`.ods`), `/api/reprocesar`, `/api/reprocesar/lote`, `/api/consolidado/abrir`, `/api/lista` (`POST`/`PUT`/`DELETE`), `/api/lista/previsualizar`, `/api/lista/importar`, `/api/reporte/registro` (`PATCH`), `/api/abrir`, `/api/apagar`.
- **Seguridad**:
  - `MAX_BODY_BYTES = 20 * 1024 * 1024` (exceso → `413`).
  - Anti-CSRF/DNS rebinding: valida `Host` (locales y puerto real → `403`), `Origin`/`Referer` en mutaciones (`403`) y `Content-Type: application/json` (`415`); cabeceras `X-Content-Type-Options: nosniff` y `X-Frame-Options: DENY`.
  - Mutaciones serializadas con `threading.RLock`; `log_message()` silenciado (no expone PII). `abrir_en_sistema()` lanza `ErrorAbrirSistema` (`501`) si falta utilidad del SO.

## 7. Convenciones, flujo Git y privacidad (PII)

- Código, mensajes, CSV, UI y documentación en **español**.
- **Flujo Git/GitHub obligatorio**: trabajar siempre en ramas descriptivas (nunca directo sobre `main`) y entregar mediante Pull Requests con `gh`.
- Si cambian CLI, endpoints, columnas o reglas, actualizar `README.md`, `AGENTS.md`, docstring de `script_asistencia.py` y `tests/`.
- **Privacidad (PII)**: `lista.csv`, `raw/*.csv`, `reportes/*.csv` y `.backups/*.csv` contienen datos reales. Nunca leer ni copiar datos reales en código, tests o docs; probar siempre en `tempfile.TemporaryDirectory()` o `--base-dir` aislado. No borrar archivos `.~lock.*.csv#`.

## 8. Puntos de atención técnicos

- `parse_duracion()` devuelve `float` (`s / 60`) mientras `fmt()` redondea al minuto (`int(round(minutos))`): `154.8` min se evalúa como `F` (`< 155`) pero se muestra `2 h 35 min`.
- Búsqueda `q`: todos los tokens deben aparecer (en cualquier orden) en apellidos, nombres o correo (y observaciones en reportes).
- `ingestar_informe()` escribe primero el reporte y lo revierte si falla la escritura del `raw`. `desde > hasta` lanza `ValueError`; `--minimo` del CLI debe ser `> 0`.
