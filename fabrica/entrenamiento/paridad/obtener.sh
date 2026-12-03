#!/usr/bin/env bash
# Obtiene únicamente la revisión y, si se pide, el checkpoint oficial registrado.
set -euo pipefail

directorio=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../local" && pwd)
revision=7764ea0f912e53c92e82eb78a2a1631e92725fc8
fuente="$directorio/dinov2-$revision.tar.gz"
pesos="$directorio/dinov2_vits14_pretrain.pth"
ficha="$directorio/../../../coordinacion/registro/modelos/codex-dinov2s-oficial-1.0.0.json"
parcial=$(mktemp "$directorio/descarga.XXXXXX")
trap 'rm -f -- "$parcial"' EXIT

descargar() {
  curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --max-time 120 --max-filesize "$1" --output "$parcial" "$2"
}

if [[ ! -f "$fuente" ]]; then
  descargar 30000000 "https://codeload.github.com/facebookresearch/dinov2/tar.gz/$revision"
  printf '%s  %s\n' c27dcdaf50e9fb5bbdf2bb529da357716372e19c6afab17d5350f3f0094aed4b "$parcial" | sha256sum --check
  mv -- "$parcial" "$fuente"
fi
printf '%s  %s\n' c27dcdaf50e9fb5bbdf2bb529da357716372e19c6afab17d5350f3f0094aed4b "$fuente" | sha256sum --check

case "${1:-}" in
  "") ;;
  --pesos)
    digest=$(node -p 'require(process.argv[1]).artefactos[0].sha256' "$ficha")
    if [[ ! -f "$pesos" ]]; then
      descargar 120000000 https://dl.fbaipublicfiles.com/dinov2/dinov2_vits14/dinov2_vits14_pretrain.pth
      printf '%s  %s\n' "$digest" "$parcial" | sha256sum --check
      mv -- "$parcial" "$pesos"
    fi
    printf '%s  %s\n' "$digest" "$pesos" | sha256sum --check
    sha256sum "$pesos" > "$pesos.sha256"
    cat "$pesos.sha256"
    ;;
  *)
    printf '%s\n' 'Uso: obtener.sh [--pesos]' >&2
    exit 2
    ;;
esac
