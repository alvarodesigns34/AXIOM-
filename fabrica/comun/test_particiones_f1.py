"""Pruebas de las particiones de F1 v2 (sin red)."""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import particiones_f1 as p  # noqa: E402


class Particiones(unittest.TestCase):
    def test_clave_normalizada_y_respaldo_por_imagen(self):
        a = p.clave_autor('X1', 'http://www.flickr.com/people/abc@N00/ ')
        self.assertEqual(a, p.clave_autor('X2', 'https://WWW.flickr.com/people/abc@N00'))
        self.assertEqual(p.clave_autor('AbC', ''), 'imagen:abc')
        self.assertEqual(p.clave_autor('AbC', None), 'imagen:abc')

    def test_un_autor_un_solo_rol_en_train_y_validation(self):
        for i in range(500):
            c = p.clave_autor(f'i{i}', f'https://flickr.com/people/{i}')
            rt, rv = p.rol(c, 'train', set()), p.rol(c, 'validation', set())
            if rt == 'entrenamiento':
                self.assertEqual(rv, 'sin_uso')       # validation nunca entrena
            else:
                self.assertEqual(rt, rv)              # mismo rol de evaluación venga de donde venga

    def test_proporciones_de_las_cubetas(self):
        rng = random.Random(7)
        cuenta = {}
        for _ in range(20000):
            r = p.rol(f'https://flickr.com/people/{rng.getrandbits(64)}', 'train', set())
            cuenta[r] = cuenta.get(r, 0) + 1
        self.assertAlmostEqual(cuenta['entrenamiento'] / 20000, 0.70, delta=0.015)
        for r in p.ROLES_EVALUACION:
            self.assertAlmostEqual(cuenta[r] / 20000, 0.10, delta=0.01)

    def test_cubeta_auditable_desde_el_resumen(self):
        c = p.clave_autor('i', 'https://flickr.com/people/z')
        self.assertEqual(p.cubeta(c), p.cubeta_de_resumen(p.resumen(c)))

    def test_autores_de_s2_excluidos_y_test_prohibido(self):
        c = 'https://flickr.com/people/s2'
        self.assertEqual(p.rol(c, 'train', {p.resumen(c)}), 'excluida_autor_s2')
        with self.assertRaises(ValueError):
            p.rol(c, 'test', set())
        s2 = p.autores_s2()
        self.assertEqual(len(s2), 2723)

    def test_solo_cajas_humanas_en_evaluacion(self):
        f = {'Source': 'activemil', 'IsGroupOf': '0', 'IsDepiction': '0'}
        self.assertTrue(p.admite_caja(f, 'entrenamiento'))
        for r in p.ROLES_EVALUACION:
            self.assertFalse(p.admite_caja(f, r))
            self.assertTrue(p.admite_caja(dict(f, Source='xclick'), r))
        self.assertFalse(p.admite_caja(dict(f, Source='xclick', IsGroupOf='1'), 'desarrollo'))
        self.assertFalse(p.admite_caja(dict(f, Source='xclick', IsDepiction='1'), 'entrenamiento'))

    def test_seleccion_determinista_con_topes(self):
        cand = [{'imagen': f'img{i}', 'clave_autor': f'a{i % 7}', 'caja_id': '0'} for i in range(400)]
        cand += [{'imagen': 'img3', 'clave_autor': 'a3', 'caja_id': '1'}]          # segunda caja de la misma imagen
        sel = p.seleccionar(cand, 'desarrollo')
        self.assertEqual(sel, p.seleccionar(list(reversed(cand)), 'desarrollo'))
        self.assertEqual(len(sel), 7)                                                  # una por autor y clase
        self.assertEqual(len({s['imagen'] for s in sel}), len(sel))
        ent = p.seleccionar(cand, 'entrenamiento')
        self.assertEqual(len(ent), 21)                                                 # 3 por autor
        muchos = [{'imagen': f'i{i}', 'clave_autor': f'a{i}'} for i in range(1000)]
        self.assertEqual(len(p.seleccionar(muchos, 'entrenamiento')), 300)

    def test_prerregistro_congelado(self):
        """El contrato fija el SHA-256 del módulo: cambiar las reglas exige nueva versión del contrato."""
        import hashlib, json
        raiz = Path(__file__).resolve().parents[2]
        c = json.loads((raiz / 'coordinacion/contratos/particiones-f1.json').read_text())
        self.assertEqual(c['version'], p.VERSION)
        self.assertEqual(c['implementacion']['sha256'], hashlib.sha256(Path(p.__file__).read_bytes()).hexdigest())
        self.assertEqual(c['open_images']['sal'], p.SAL)
        self.assertEqual(c['open_images']['topes'], {k: v for k, v in p.LIMITES.items()})


if __name__ == '__main__':
    unittest.main()
