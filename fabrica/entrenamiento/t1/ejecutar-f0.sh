#!/usr/bin/env bash
# Ejecuta ajuste o humo, validación ONNX y medida comparativa en Chromium.
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.."
base=fabrica/entrenamiento
if [[ $# == 2 && $1 == --humo ]]; then
  comando=("$base/t1/humo.py" "$2")
elif [[ $# == 3 && $1 == --paquete ]]; then
  if [[ ! -f "$2/entrega.json" ]]; then
    printf 'Paquete CORe50 pendiente: no se encuentra %s/entrega.json\n' "$2" >&2
    exit 2
  fi
  comando=("$base/t1/entrenar.py" "$2" "$3")
else
  printf '%s\n' 'Uso: ejecutar-f0.sh --humo SALIDA | --paquete PAQUETE SALIDA' >&2
  exit 2
fi
salida=${!#}
if [[ -e "$salida" || -L "$salida" ]]; then
  printf 'Usa una nueva carpeta de salida para conservar la ejecución anterior: %s\n' "$salida" >&2
  exit 2
fi

export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
node scripts/axiom3/validar.mjs
"$base/local/venv/bin/python" "${comando[@]}"
temporal=$(mktemp "$salida/latencia.XXXXXX")
trap 'rm -f -- "$temporal"' EXIT
node "$base/latencia/medir.mjs" --chromium "${CHROMIUM_AXIOM:-/usr/bin/chromium}" \
  --cabeza "$salida/cabeza.onnx" --politica "$salida/politica.json" > "$temporal"
mv -- "$temporal" "$salida/latencia.json"
printf 'Ejecución completa: %s/resultado.json y %s/latencia.json\n' "$salida" "$salida"
