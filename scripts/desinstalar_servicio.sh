#!/usr/bin/env bash
set -euo pipefail

if ! command -v systemctl >/dev/null 2>&1; then
  echo "Error: systemctl no está disponible en este sistema." >&2
  exit 1
fi

SERVICE_NAME="asistencia-meet.service"
SERVICE_PATH="${HOME}/.config/systemd/user/${SERVICE_NAME}"

systemctl --user disable --now "${SERVICE_NAME}" 2>/dev/null || true

if [[ -f "${SERVICE_PATH}" ]]; then
  rm -f "${SERVICE_PATH}"
fi

systemctl --user daemon-reload
systemctl --user reset-failed "${SERVICE_NAME}" 2>/dev/null || true
echo "Servicio ${SERVICE_NAME} detenido y desinstalado."
