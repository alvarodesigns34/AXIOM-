#!/usr/bin/env bash
# Entrada única de T1. La comprobación de fase y prerregistro precede a la lectura de vectores.
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.."
if [[ $# != 3 && $# != 4 ]]; then
  printf '%s\n' 'Uso: ejecutar-f2.sh PAQUETE RECEPCION DIRECTORIO_NUEVO [RECORTES_LOCALES]' >&2
  exit 2
fi
base=fabrica/entrenamiento
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0
node scripts/axiom3/validar.mjs
argumentos=(--paquete "$1" --recepcion "$2" --salida "$3")
if [[ $# == 4 ]]; then
  argumentos+=(--recortes "$4")
fi
exec "$base/local/venv/bin/python" "$base/laboratorio/ejecutar.py" "${argumentos[@]}"
