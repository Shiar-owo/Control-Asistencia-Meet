#!/usr/bin/env bash
set -euo pipefail

HOST="127.0.0.1"
PUERTO="8000"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --puerto)
      PUERTO="${2:?Falta el valor de --puerto}"
      shift 2
      ;;
    --host)
      HOST="${2:?Falta el valor de --host}"
      shift 2
      ;;
    *)
      echo "Uso: $0 [--host 127.0.0.1] [--puerto 8000]" >&2
      exit 1
      ;;
  esac
done

if [[ ! "${PUERTO}" =~ ^[0-9]+$ ]] || (( 10#${PUERTO} < 1 || 10#${PUERTO} > 65535 )); then
  echo "Error: --puerto debe ser un entero entre 1 y 65535." >&2
  exit 1
fi
PUERTO="$((10#${PUERTO}))"
if [[ ! "${HOST}" =~ ^[A-Za-z0-9._:-]+$ ]]; then
  echo "Error: --host contiene caracteres no válidos." >&2
  exit 1
fi

if ! command -v systemctl >/dev/null 2>&1; then
  echo "Error: systemctl no está disponible en este sistema." >&2
  exit 1
fi

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON_BIN="$(command -v python3 || true)"
if [[ -z "${PYTHON_BIN}" ]]; then
  echo "Error: no se encontró python3 en PATH." >&2
  exit 1
fi

SERVICE_NAME="asistencia-meet.service"
SERVICE_DIR="${HOME}/.config/systemd/user"
SERVICE_PATH="${SERVICE_DIR}/${SERVICE_NAME}"

mkdir -p "${SERVICE_DIR}"

# Escapa un argumento para ExecStart de systemd: \ -> \\, " -> \", % -> %% y lo encierra en comillas.
q() {
  local v="$1"
  v="${v//\\/\\\\}"
  v="${v//\"/\\\"}"
  v="${v//%/%%}"
  printf '"%s"' "$v"
}
WD_ESC="${REPO_DIR//%/%%}"
EXEC_LINE="$(q "${PYTHON_BIN}") $(q "${REPO_DIR}/app.py") --host $(q "${HOST}") --puerto ${PUERTO} --no-browser --base-dir $(q "${REPO_DIR}")"

cat > "${SERVICE_PATH}" <<EOF
[Unit]
Description=Control de Asistencia — Google Meet (servidor web local)
After=network.target graphical-session.target

[Service]
Type=simple
WorkingDirectory=${WD_ESC}
ExecStart=${EXEC_LINE}
Restart=on-failure
RestartSec=2

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable "${SERVICE_NAME}"
systemctl --user restart "${SERVICE_NAME}"

sleep 3
if ! systemctl --user is-active --quiet "${SERVICE_NAME}"; then
  echo "Error: el servicio ${SERVICE_NAME} no quedó activo. Últimos registros:" >&2
  journalctl --user -u "${SERVICE_NAME}" -n 30 --no-pager >&2 || true
  exit 1
fi

echo "Servicio ${SERVICE_NAME} instalado y activo en http://${HOST}:${PUERTO}"
echo "Comandos útiles:"
echo "  systemctl --user status ${SERVICE_NAME}"
echo "  systemctl --user restart ${SERVICE_NAME}"
echo "  systemctl --user stop ${SERVICE_NAME}"
echo "  journalctl --user -u ${SERVICE_NAME} -n 30"
