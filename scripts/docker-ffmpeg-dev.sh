#!/bin/sh
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
REPO_DIR="$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)"

"$SCRIPT_DIR/detect-lan-host.sh" --write-env
cd "$REPO_DIR"
set -- --project-directory . -f compose/docker-compose.dev.yml

if command -v nvidia-smi >/dev/null 2>&1 || command -v nvidia-smi.exe >/dev/null 2>&1; then
  echo "NVIDIA GPU detected; requesting Docker GPU passthrough."
  set -- "$@" -f docker-compose.gpu.yml
else
  echo "No NVIDIA command detected; starting without GPU passthrough so CPU fallback can be tested."
fi

docker compose "$@" up -d --build --force-recreate
docker compose "$@" ps

printf '\nFFmpeg experiment is ready at http://localhost:9998\n'
