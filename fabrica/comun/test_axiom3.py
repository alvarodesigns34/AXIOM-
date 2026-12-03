import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import axiom3  # noqa: E402


class Taxonomia(unittest.TestCase):
    def test_correspondencias(self):
        self.assertEqual(axiom3.clase_de('coco', 'cup'), 'taza')
        self.assertEqual(axiom3.clase_de('core50', 'plug adapters'), 'adaptador_enchufe')
        self.assertIsNone(axiom3.clase_de('coco', 'person'))
        self.assertTrue(axiom3.excluida('coco', 'person'))
        self.assertTrue(axiom3.excluida('coco', 'car'))

    def test_licencias(self):
        axiom3.exigir_uso('core50', 'entrenamiento')
        with self.assertRaises(KeyError):
            axiom3.exigir_uso('no-existe', 'entrenamiento')


@unittest.skipUnless(__import__('importlib').util.find_spec('numpy'), 'numpy no instalado')
class Vectores(unittest.TestCase):
    def test_ida_y_vuelta_con_hashes(self):
        import numpy as np
        with tempfile.TemporaryDirectory() as d:
            v = np.random.default_rng(0).normal(size=(3, 4)).astype('float32')
            axiom3.escribir_vectores(Path(d) / 'p', v, ['a', 'b', 'c'], espacio='prueba-v1', modelo='x@1.0.0', normalizada_l2=False)
            w, ids, c = axiom3.leer_vectores(Path(d) / 'p.json', espacio='prueba-v1')
            self.assertTrue((v == w).all())
            self.assertEqual(ids, ['a', 'b', 'c'])
            with self.assertRaises(ValueError):
                axiom3.leer_vectores(Path(d) / 'p.json', espacio='otro-v1')



class Sellados(unittest.TestCase):
    def test_sesiones_selladas_de_core50(self):
        self.assertTrue(axiom3.esta_sellado('core50', 's3/o1/C_03_01_000.png'))
        self.assertTrue(axiom3.esta_sellado('core50', 's11/o50/C_11_50_299.png'))
        self.assertFalse(axiom3.esta_sellado('core50', 's1/o1/C_01_01_000.png'))
        self.assertFalse(axiom3.esta_sellado('otro', 's3/o1/C_03_01_000.png'))
        self.assertIn(('core50', 's7/'), axiom3.prefijos_sellados())
        self.assertIsInstance(axiom3.sellados(), set)

if __name__ == '__main__':
    unittest.main()
