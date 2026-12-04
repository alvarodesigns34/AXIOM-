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

**Limitación de este nivel:** la referencia publicada en git solo trae la norma y los 4 primeros componentes de cada
fila. Un paquete puede caer dentro de la envolvente y aun así tener vectores distintos en las otras 380 dimensiones.

**Paridad completa (F1/F2, `--vectores-referencia`).** Cuando existe un paquete de referencia completo (autorizado y
transportado según la decisión D1, o regenerado por el integrador), se compara fila a fila:
  - coseno por fila: mínimo ≥ 0,95 y mediana ≥ 0,985 (medido en F0 entre CPU y lotes: mínimo 0,969, mediana 0,992);
  - con `--cabeza`, estabilidad de predicción de una cabeza congelada: cambios de decisión (clase mostrada o
    abstención) entre ambos paquetes. Se informa siempre. Con `--max-cambios` se exige un máximo.
Los umbrales de coseno se fijan el 2026-12-03, antes de usarse para aceptar ningún paquete de F1. No se relajan a
la vista de un resultado.

Uso: python3 fabrica/evaluacion/paridad_paquete.py <paquete> [--referencia fabrica/datos/core50]
         [--vectores-referencia <paquete completo>] [--cabeza <cabeza.json>] [--max-cambios <fracción>]
Sale con 0 si los datos son idénticos y los vectores caen dentro de la envolvente (y, en modo completo, dentro de
los umbrales de coseno y de cambios).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'comun'))  # axiom3 y cabeza
import axiom3  # noqa: E402

RAIZ = Path(__file__).resolve().parents[2]
ENVOLVENTE = {'norma_max': 1.5, 'componente_max': 1.5, 'componente_mediana': 0.6}
COSENO = {'minimo': 0.95, 'mediana': 0.985}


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


def comparar_completo(paquete: Path, referencia: Path, cabeza_ruta: Path | None = None,
                      max_cambios: float | None = None) -> dict:
    """Coseno fila a fila entre dos paquetes completos del mismo espacio y, opcionalmente, estabilidad de decisiones."""
    espacio = 'dinov2s-q8-cls-v1'
    a, ids_a, ca = axiom3.leer_vectores(paquete / 'vectores.json', espacio)
    b, ids_b, cb = axiom3.leer_vectores(referencia / 'vectores.json', espacio)
    fallos = []
    if ca['modelo'] != cb['modelo']:
        fallos.append(f'extractores distintos: {ca["modelo"]} frente a {cb["modelo"]}')
    if sorted(ids_a) != sorted(ids_b):
        fallos.append('los paquetes no contienen los mismos ids')
    comunes = sorted(set(ids_a) & set(ids_b))
    pa = {i: k for k, i in enumerate(ids_a)}; pb = {i: k for k, i in enumerate(ids_b)}
    va = a[[pa[i] for i in comunes]].astype(np.float64); vb = b[[pb[i] for i in comunes]].astype(np.float64)
    cos = np.sum(va * vb, axis=1) / (np.linalg.norm(va, axis=1) * np.linalg.norm(vb, axis=1))
    r = {'filas': len(comunes), 'identicas': int(np.all(va == vb, axis=1).sum()),
         'coseno_minimo': round(float(cos.min()), 6), 'coseno_mediana': round(float(np.median(cos)), 6),
         'peores': [{'id': comunes[k], 'coseno': round(float(cos[k]), 6)} for k in np.argsort(cos)[:5]],
         'umbrales': COSENO}
    if cos.min() < COSENO['minimo'] or np.median(cos) < COSENO['mediana']:
        fallos.append('coseno por fila por debajo de los umbrales de paridad completa')
    if cabeza_ruta is not None:
        import cabeza as cab
        c = cab.cargar(json.loads(cabeza_ruta.read_text(encoding='utf-8')))
        da = [cab.aplicar(c, v)['clase'] for v in va]; db = [cab.aplicar(c, v)['clase'] for v in vb]
        cambios = sum(x != y for x, y in zip(da, db))
        r['decisiones'] = {'cabeza_sha256': axiom3.sha256_archivo(cabeza_ruta), 'cambios': cambios,
                           'fraccion': round(cambios / len(comunes), 6) if comunes else 0.0,
                           'cambios_abstencion': sum((x is None) != (y is None) for x, y in zip(da, db))}
        if max_cambios is not None and comunes and cambios / len(comunes) > max_cambios:
            fallos.append(f'{cambios} cambios de decisión superan el máximo de {max_cambios:.2%}')
    r['fallos'] = fallos; r['ok'] = not fallos
    return r


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('paquete', type=Path)
    p.add_argument('--referencia', type=Path, default=RAIZ / 'fabrica/datos/core50')
    p.add_argument('--vectores-referencia', type=Path, help='paquete completo de referencia (paridad fila a fila)')
    p.add_argument('--cabeza', type=Path, help='cabeza T1 congelada para medir la estabilidad de las decisiones')
    p.add_argument('--max-cambios', type=float, help='fracción máxima de cambios de decisión admitida')
    a = p.parse_args()
    r = comparar(a.paquete, a.referencia)
    if a.vectores_referencia:
        r['completa'] = comparar_completo(a.paquete, a.vectores_referencia, a.cabeza, a.max_cambios)
        r['ok'] = r['ok'] and r['completa']['ok']
    print(json.dumps(r, ensure_ascii=False, indent=2))
    sys.exit(0 if r['ok'] else 1)
