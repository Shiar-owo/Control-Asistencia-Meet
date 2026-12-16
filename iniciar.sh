#!/usr/bin/env bash
set -euo pipefail
# No se hace cd: las rutas relativas de los argumentos se resuelven desde el directorio actual.
# Si no se indica --base-dir, se usa la carpeta del repositorio.
DIR="$(cd "$(dirname "$0")" && pwd)"
EXTRA=()
tiene_base=0
for a in "$@"; do
  case "$a" in --base-dir|--base-dir=*) tiene_base=1 ;; esac
done
if [[ $tiene_base -eq 0 ]]; then
  EXTRA=(--base-dir "$DIR")
fi
exec python3 "$DIR/app.py" ${EXTRA[@]+"${EXTRA[@]}"} "$@"
