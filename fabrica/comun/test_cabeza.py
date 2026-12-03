import json
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cabeza  # noqa: E402
import paridad_cabeza  # noqa: E402


class Cabeza(unittest.TestCase):
    def test_fixture_de_paridad_al_dia(self):
        """La referencia, aplicada a las cabezas y entradas guardadas, da las salidas guardadas.

        Se compara con tolerancia: el último bit de un float varía entre versiones de NumPy y BLAS.
        """
        guardado = json.loads((paridad_cabeza.RAIZ / 'test/fixtures/cabeza-paridad.json').read_text(encoding='utf-8'))
        cabezas = {c['id']: cabeza.cargar(c) for c in guardado['cabezas']}
        self.assertEqual(len(guardado['casos']), 21)
        for caso in guardado['casos']:
            r = cabeza.aplicar(cabezas[caso['cabeza']], cabeza.decodificar(caso['cls']))
            self.assertEqual((r['clase'], r['mejor']), (caso['clase'], caso['mejor']))
            self.assertAlmostEqual(r['puntuacion'], caso['puntuacion'], delta=1e-9)
            self.assertAlmostEqual(r['confianza'], caso['confianza'], delta=1e-9)
        nuevo = paridad_cabeza.generar()
        self.assertEqual([(c['clase'], c['mejor']) for c in nuevo['casos']],
                         [(c['clase'], c['mejor']) for c in guardado['casos']])

    def test_integridad_y_abstencion(self):
        p = np.eye(3, 8, dtype=np.float32)
        c = cabeza.construir(id='x', version='0.0.1', clases=['taza', 'lata', 'vaso'], pesos=p, umbral=0.5, a=0, b=1,
                             procedencia={'ficha': 'codex-x@0.0.1', 'receta': 'r', 'commit': 'abcdef0'})
        cargada = cabeza.cargar(c)
        self.assertEqual(cabeza.aplicar(cargada, np.eye(8)[1] * 3)['clase'], 'lata')
        self.assertIsNone(cabeza.aplicar(cargada, np.ones(8))['clase'])  # 1/√8 < 0,5
        c['pesos']['sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            cabeza.cargar(c)
        with self.assertRaises(ValueError):
            cabeza.construir(id='x', version='0.0.1', clases=['taza'], pesos=p, umbral=None, a=0, b=1, procedencia={})


if __name__ == '__main__':
    unittest.main()
