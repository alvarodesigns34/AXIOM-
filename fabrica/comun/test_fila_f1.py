"""Pruebas de los conversores de referencia a fila-f1/1, validados con el auditor K3 (sin red)."""
import sys
import unittest
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI)); sys.path.insert(0, str(AQUI.parent / 'evaluacion'))
import fila_f1  # noqa: E402
import particiones_f1 as part  # noqa: E402
import auditar_f1 as au  # noqa: E402


def autor(rol, subset='train'):
    i = 0
    while part.rol(part.clave_autor('x', f'http://www.flickr.com/people/p{i}/'), subset, set()) != rol:
        i += 1
    return f'http://www.flickr.com/people/p{i}/'


def oi(rol, fuente='xclick', **kw):
    args = dict(image_id='00AB12cd34ef5678', n_caja=0, subset='train', author_profile_url=autor(rol), clase='taza',
                label_name='/m/02p5f1q', caja=fila_f1.caja_desde_xywh([0.1, 0.2, 0.3, 0.4]),
                csv={'Source': fuente, 'IsGroupOf': '0', 'IsDepiction': '0', 'Confidence': '1'},
                sha256_png='a' * 64, dhash_original='0123456789abcdef', solape_persona=0.0, excluidos=set())
    args.update(kw)
    return fila_f1.desde_openimages(**args)


class FilaF1(unittest.TestCase):
    def test_openimages_pasa_el_auditor_en_cada_rol(self):
        for rol in part.LIMITES:
            f, motivo = oi(rol)
            self.assertIsNone(motivo)
            self.assertEqual(f['caja'], [0.1, 0.4, 0.2, 0.6])
            self.assertEqual(au.fila(f) + au.particion(f, set()), [], rol)

    def test_rechazos(self):
        self.assertEqual(oi('desarrollo', fuente='activemil')[1], 'caja_no_admitida_en_rol')
        self.assertIsNone(oi('entrenamiento', fuente='activemil')[1])
        self.assertEqual(oi('entrenamiento', csv={'Source': 'xclick', 'IsGroupOf': '-1', 'IsDepiction': '0'})[1],
                         'caja_no_admitida_en_rol')
        url = autor('entrenamiento')
        self.assertEqual(oi('entrenamiento', excluidos={part.resumen(part.clave_autor('x', url))})[1], 'excluida_autor_s2')
        self.assertEqual(oi('entrenamiento', solape_persona=0.1)[1], 'privacidad')

    def test_core50_ajuste_y_panel(self):
        a = fila_f1.desde_core50(ruta='s1/o1/C_01_01_018.png', sesion=1, objeto=1, clase='adaptador_enchufe',
                                 categoria='plug adapters', sha256='b' * 64, dhash='fedcba9876543210')
        p = dict(a, id='s9/o1/x.png', sesion=9, particion='desarrollo', uso='panel_diagnostico', sha256='c' * 64)
        self.assertEqual(a['uso'], 'ajuste')
        self.assertTrue(au.auditar([a, p], excluidos=set(), con_huellas=False)['ok'])
        self.assertEqual(fila_f1.desde_core50(ruta='s9/o1/x.png', sesion=9, objeto=1, clase='adaptador_enchufe',
                                              categoria='', sha256='b' * 64, dhash='0' * 16)['uso'], 'panel_diagnostico')
        with self.assertRaises(ValueError):
            fila_f1.desde_core50(ruta='s3/o1/x.png', sesion=3, objeto=1, clase='adaptador_enchufe', categoria='',
                                 sha256='b' * 64, dhash='0' * 16)


if __name__ == '__main__':
    unittest.main()
