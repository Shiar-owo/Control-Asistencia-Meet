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

cat > "${SERVICE_PATH}" <<EOF
[Unit]
Description=Control de Asistencia — Google Meet (servidor web local)
After=network.target graphical-session.target

[Service]
Type=simple
WorkingDirectory=${REPO_DIR}
ExecStart=${PYTHON_BIN} ${REPO_DIR}/app.py --host ${HOST} --puerto ${PUERTO} --no-browser --base-dir ${REPO_DIR}
Restart=on-failure
RestartSec=2

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now "${SERVICE_NAME}"
systemctl --user restart "${SERVICE_NAME}"

echo "Servicio ${SERVICE_NAME} instalado y activo en http://${HOST}:${PUERTO}"
echo "Comandos útiles:"
echo "  systemctl --user status ${SERVICE_NAME}"
echo "  systemctl --user restart ${SERVICE_NAME}"
echo "  systemctl --user stop ${SERVICE_NAME}"
echo "  journalctl --user -u ${SERVICE_NAME} -n 30"
