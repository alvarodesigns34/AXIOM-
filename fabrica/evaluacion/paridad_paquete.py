"""Paridad de un paquete CORe50 regenerado frente a la referencia A0 publicada en git (carril antigravity).

Separa dos niveles, porque no significan lo mismo:

- **Datos (exacta).** IDs, rutas, SHA-256 de imagen, sesión, instancia, objeto, clase, partición, licencia y
  privacidad deben coincidir byte a byte con `fabrica/datos/core50/manifiesto.jsonl`. Además, los hashes de
  `entrega.json` deben corresponder al manifiesto y a la cabecera del propio paquete, y el extractor debe ser el
  del registro.
- **Vectores (numérica).** El extractor q8 cuantiza dinámicamente por tensor, así que el CLS depende de la CPU,
  de la versión de ONNX Runtime y del lote. Una coincidencia a 1e-3 entre máquinas distintas no es alcanzable:
  en la auditoría de A0 ninguna de las 400 filas la cumplió, ni con las versiones fijadas por la receta. Aquí se
  comprueba que la desviación de la norma L2 y de los 4 primeros componentes queda dentro de la envolvente
  observada entre CPU y lotes distintos, con margen. Medido el 2026-12-03:
  - norma: |Δ| máximo 1,06, mediana 0,14;
  - componentes: |Δ| máximo 1,15, mediana 0,40;
  - coseno entre entornos: mínimo 0,969, mediana 0,992.

  Superar la envolvente no prueba un error, pero obliga a revisar el entorno antes de entrenar.

Uso: python3 fabrica/evaluacion/paridad_paquete.py <paquete> [--referencia fabrica/datos/core50]
Sale con 0 si los datos son idénticos y los vectores caen dentro de la envolvente.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'comun'))
import axiom3  # noqa: E402

RAIZ = Path(__file__).resolve().parents[2]
ENVOLVENTE = {'norma_max': 1.5, 'componente_max': 1.5, 'componente_mediana': 0.6}


def leer_manifiesto(ruta: Path) -> list[dict]:
    return [json.loads(l) for l in ruta.read_text(encoding='utf-8').splitlines() if l.strip()]


def sin_resumen(fila: dict) -> dict:
    return {k: v for k, v in fila.items() if k != 'resumen_vector'}


def comparar(paquete: Path, referencia: Path) -> dict:
    ref = leer_manifiesto(referencia / 'manifiesto.jsonl')
    nuevo = leer_manifiesto(paquete / 'manifiesto.jsonl')
    entrega = json.loads((paquete / 'entrega.json').read_text(encoding='utf-8'))
    registro = json.loads((RAIZ / 'coordinacion/registro/modelos/base-dinov2s-q8.json').read_text(encoding='utf-8'))
    fallos = []
    if [sin_resumen(f) for f in nuevo] != [sin_resumen(f) for f in ref]:
        fallos.append('el manifiesto regenerado no coincide con la referencia fuera de resumen_vector')
    if entrega.get('manifiesto_sha256') != axiom3.sha256_archivo(paquete / 'manifiesto.jsonl'):
        fallos.append('manifiesto_sha256 no corresponde al manifiesto del paquete')
    if entrega.get('cabecera_sha256') != axiom3.sha256_archivo(paquete / 'vectores.json'):
        fallos.append('cabecera_sha256 no corresponde a vectores.json del paquete')
    if entrega.get('extractor_sha256') != registro['artefactos'][0]['sha256']:
        fallos.append('extractor_sha256 distinto del registro')

    vectores, ids, _ = axiom3.leer_vectores(paquete / 'vectores.json', 'dinov2s-q8-cls-v1')
    por_id = {i: v.astype(np.float64) for i, v in zip(ids, vectores)}
    dn, dc = [], []
    for f in ref:
        v = por_id.get(f['id'])
        if v is None:
            fallos.append(f'{f["id"]}: falta su vector')
            continue
        r = f['resumen_vector']
        dn.append(abs(float(np.linalg.norm(v)) - r['norma_l2']))
        dc.append(float(np.max(np.abs(v[:4] - np.array(r['primeros_4'])))))
    dn, dc = np.array(dn), np.array(dc)
    vec = {
        'filas': int(len(dn)),
        'filas_exactas_1e-3': int(((dn <= 1e-3) & (dc <= 1e-3)).sum()),
        'norma_max': round(float(dn.max()), 4), 'norma_mediana': round(float(np.median(dn)), 4),
        'componente_max': round(float(dc.max()), 4), 'componente_mediana': round(float(np.median(dc)), 4),
    }
    fuera = [k for k, lim in ENVOLVENTE.items() if vec[k] > lim]
    if fuera:
        fallos.append(f'vectores fuera de la envolvente entre entornos: {fuera}')
    return {'datos_identicos': not any('manifiesto regenerado' in f for f in fallos),
            'vectores': vec, 'envolvente': ENVOLVENTE, 'fallos': fallos, 'ok': not fallos}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('paquete', type=Path)
    p.add_argument('--referencia', type=Path, default=RAIZ / 'fabrica/datos/core50')
    a = p.parse_args()
    r = comparar(a.paquete, a.referencia)
    print(json.dumps(r, ensure_ascii=False, indent=2))
    sys.exit(0 if r['ok'] else 1)
