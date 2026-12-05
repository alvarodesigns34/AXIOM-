#!/usr/bin/env bash
# Obtiene y verifica las fuentes fijadas para la exportación de DINOv2-B.
set -euo pipefail

base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$base/../.."
mkdir -p "$base/local"
bash "$base/paridad/obtener.sh"

ficha=./coordinacion/registro/modelos/codex-dinov2b-oficial-1.0.0.json
read -r destino bytes digest url < <(
  node -p 'const a = require(process.argv[1]).artefactos[0]; [a.ruta, a.bytes, a.sha256, a.url].join(" ")' "$ficha"
)

verificar() {
  test "$(wc -c < "$1")" -eq "$bytes"
  printf '%s  %s\n' "$digest" "$1" | sha256sum --check
}

if [[ ! -f "$destino" ]]; then
  parcial=$(mktemp "$base/local/dinov2-base.XXXXXX")
  trap 'rm -f -- "$parcial"' EXIT
  curl --fail --silent --show-error --location --max-redirs 3 --proto '=https' --proto-redir '=https' \
    --max-time 600 --max-filesize "$bytes" --output "$parcial" "$url"
  verificar "$parcial"
  mv -- "$parcial" "$destino"
fi
verificar "$destino"
