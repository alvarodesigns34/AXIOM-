"""Genera test/fixtures/cabeza-paridad.json: cabezas sintéticas y las salidas de referencia de cabeza.py.

    python3 fabrica/comun/paridad_cabeza.py

La prueba de la app (test/unit/prior.test.ts) comprueba que src/perception/prior.ts da lo mismo.
"""
import json
from pathlib import Path

import numpy as np

import cabeza

RAIZ = Path(__file__).resolve().parents[2]
PROCEDENCIA = {'ficha': 'codex-sintetica@0.0.0', 'receta': 'fabrica/comun/paridad_cabeza.py', 'commit': '0000000'}


def generar() -> dict:
    g = np.random.default_rng(20261203)
    d = 384
    proto = g.standard_normal((4, d)).astype(np.float32)
    proto /= np.linalg.norm(proto, axis=1, keepdims=True)
    cabezas = [
        cabeza.construir(id='sintetica-prototipos', version='0.0.1', clases=['taza', 'lata', 'botella', 'tijeras'],
                         pesos=proto, umbral=0.30, a=-2.0, b=6.0, procedencia=PROCEDENCIA),
        cabeza.construir(id='sintetica-lineal', version='0.0.1', clases=['taza', 'lata', 'botella'], tipo='lineal',
                         pesos=g.standard_normal((3, d)) * 0.05, sesgo=np.array([0.1, -0.2, 0.0]),
                         centrado=g.standard_normal(d) * 0.01, umbral=0.05, a=0.5, b=3.0, procedencia=PROCEDENCIA),
        cabeza.construir(id='sintetica-sin-umbral', version='0.0.1', clases=['taza', 'lata'], pesos=proto[:2],
                         umbral=None, a=0.0, b=1.0, procedencia=PROCEDENCIA),
    ]
    entradas = [(proto[0] * 7 + g.standard_normal(d) * 0.3).astype(np.float32) for _ in range(3)]
    entradas += [g.standard_normal(d).astype(np.float32) * s for s in (0.1, 1, 50)]
    entradas.append(((proto[0] + proto[1]) / 2).astype(np.float32))  # mezcla de taza y lata
    casos = []
    for c in cabezas:
        cargada = cabeza.cargar(c)
        for x in entradas:
            r = cabeza.aplicar(cargada, x)
            casos.append({'cabeza': c['id'], 'cls': cabeza.codificar(x), 'clase': r['clase'], 'mejor': r['mejor'],
                          'puntuacion': r['puntuacion'], 'confianza': r['confianza']})
    return {'descripcion': 'Paridad Python (fabrica/comun/cabeza.py) ↔ TypeScript (src/perception/prior.ts).',
            'cabezas': cabezas, 'casos': casos}


if __name__ == '__main__':
    salida = RAIZ / 'test' / 'fixtures' / 'cabeza-paridad.json'
    salida.write_text(json.dumps(generar(), ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(f'Escrito {salida.relative_to(RAIZ)}')
