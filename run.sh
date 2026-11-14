#!/bin/bash
# Roda um script do projeto no container, com o volume de trabalho. Uso: ./run.sh <script> [args]
# CHEEVOS_DIR=<pasta rcheevos de emuflow-link-cores> monta a ponte das conquistas em /cheevos (link.sh ... cheevos).
SCRIPT=$1; shift
export MSYS_NO_PATHCONV=1
# Caminho que o Docker do Windows entende; em Linux e macOS, `pwd -W` não existe e vale o normal.
HERE=$(cd "$(dirname "$0")" && (pwd -W 2>/dev/null || pwd))
CHEEVOS_MOUNT=()
[ -n "${CHEEVOS_DIR:-}" ] && CHEEVOS_MOUNT=(-v "$CHEEVOS_DIR:/cheevos:ro")
exec docker run --rm --name "emuflow-ppsspp-${SCRIPT%.sh}" \
  -v emuflow-ppsspp-work:/work \
  -v "$HERE:/src:ro" \
  -v "$HERE/out:/out" \
  "${CHEEVOS_MOUNT[@]}" \
  emuflow-ppsspp-build bash -c "tr -d '\r' < /src/$SCRIPT > /tmp/s.sh && bash /tmp/s.sh \"\$@\"" -- "$@"
