"""Pruebas de auditar_f1.py con manifiestos sintéticos (sin red ni huellas privadas)."""
import hashlib
import sys
import unittest
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI)); sys.path.insert(0, str(AQUI.parent / 'comun'))
import auditar_f1 as au  # noqa: E402
import particiones_f1 as part  # noqa: E402


def autor_con_rol(rol, subset='train', desde=0):
    """Primera clave de autor sintética (a partir de «desde») cuyo rol es el pedido."""
    i = desde
    while True:
        c = f'https://flickr.com/people/sint{i}'
        if part.rol(c, subset, set()) == rol:
            return c, i
        i += 1


def fila_oi(rol, n, clase='taza', subset='train', autor=None, origen=None):
    clave = autor or autor_con_rol(rol, subset, n * 37)[0]
    img = hashlib.sha256(f'img{rol}{n}{clase}'.encode()).hexdigest()[:16]
    return {'conjunto': 'openimages-v7', 'id': f'{img}#0', 'fuente': f'openimages-v7-{subset}', 'particion': rol,
            'particiones_version': '2.0', 'grupo': 'autor:' + part.resumen(clave), 'instancia_fisica': f'oi:{img}',
            'imagen': img, 'clase': clase, 'caja': [0.1, 0.6, 0.2, 0.7],
            'sha256': hashlib.sha256(img.encode()).hexdigest(), 'dhash': '0123456789abcdef',
            'licencia': 'https://creativecommons.org/licenses/by/2.0/',
            'origen_etiqueta': origen or 'humana-xclick',
            'privacidad': {'apta': True, 'metodo': 'A5+efficientdet', 'solape_persona': 0.0, 'interseccion_sensible': 0}}


def fila_core50(sesion, objeto=1, k=0, rol=None):
    rid = f's{sesion}/o{objeto}/C_{sesion:02d}_{objeto:02d}_{k:03d}.png'
    return {'conjunto': 'core50', 'id': rid, 'fuente': 'core50', 'particion': rol or au.CORE50_ROL.get(sesion, 'entrenamiento'),
            'particiones_version': '2.0', 'grupo': f'core50:o{objeto}', 'instancia_fisica': f'core50:o{objeto}',
            'sesion': sesion, 'objeto': objeto, 'clase': 'adaptador_enchufe', 'caja': [0, 1, 0, 1],
            'sha256': hashlib.sha256(rid.encode()).hexdigest(), 'dhash': 'fedcba9876543210', 'licencia': 'CC-BY-4.0',
            'origen_etiqueta': 'humana-core50', 'uso': 'ajuste' if (rol or au.CORE50_ROL.get(sesion)) == 'entrenamiento' else 'panel_diagnostico',
            'privacidad': {'apta': True, 'metodo': 'ficha_conjunto', 'solape_persona': 0.0, 'interseccion_sensible': 0}}


def auditar(filas, excluidos=frozenset(), **kw):
    return au.auditar(filas, excluidos=set(excluidos), con_huellas=False, **kw)


class AuditarF1(unittest.TestCase):
    def test_manifiesto_valido(self):
        filas = [fila_oi(r, i) for r in ('entrenamiento', 'calibracion', 'desarrollo', 'piloto_maestros') for i in range(3)]
        filas += [fila_oi('desarrollo', 9, subset='validation'), fila_core50(1), fila_core50(8), fila_core50(9)]
        r = auditar(filas)
        self.assertTrue(r['ok'], r['errores'])
        self.assertEqual(r['solapes_entre_roles'], {'imagen': 0, 'grupo': 0, 'sha256': 0})

    def test_rol_que_no_corresponde_a_la_cubeta(self):
        f = fila_oi('desarrollo', 1); f['particion'] = 'calibracion'
        self.assertIn('filas', auditar([f])['errores'])

    def test_validation_no_entrena(self):
        clave, _ = autor_con_rol('sin_uso', 'validation')
        f = fila_oi('entrenamiento', 1, subset='validation', autor=clave)
        self.assertFalse(auditar([f])['ok'])

    def test_autor_de_s2_y_etiqueta_no_humana(self):
        f = fila_oi('desarrollo', 2)
        r = auditar([f], excluidos={f['grupo'][6:]})
        self.assertTrue(any('S2' in e for e in r['errores']['filas']))
        r = auditar([fila_oi('desarrollo', 3, origen='humana-activemil')])
        self.assertTrue(any('xclick' in e for e in r['errores']['filas']))
        self.assertTrue(auditar([fila_oi('entrenamiento', 3, origen='humana-activemil')])['ok'])

    def test_core50_sellado_y_reparto_por_sesiones(self):
        self.assertFalse(auditar([fila_core50(3, rol='entrenamiento')])['ok'])
        self.assertFalse(auditar([fila_core50(9, rol='calibracion')])['ok'])

    def test_panel_diagnostico_de_core50_marcado_y_fuera_del_volumen(self):
        f = fila_core50(9); self.assertEqual(f['uso'], 'panel_diagnostico')
        self.assertTrue(auditar([f])['ok'])
        self.assertEqual(auditar([f])['volumen']['por_clase'], {})
        self.assertFalse(auditar([dict(f, uso='ajuste')])['ok'])
        sin_uso = auditar([{k: v for k, v in fila_core50(9).items() if k != 'uso'}])
        self.assertNotIn('filas', sin_uso['errores'])          # opcional: se deriva del rol
        self.assertEqual(sin_uso['volumen']['por_clase'], {})  # y el panel derivado tampoco cuenta para A-F1-4

    def test_desconocidos_de_open_images_e_independientes(self):
        d = dict(fila_oi('desarrollo', 20), clase='desconocido', clase_origen='/m/0zzz')
        self.assertTrue(auditar([d])['ok'], auditar([d])['errores'])
        # Plan 0.7.0 (T1d): también en entrenamiento, como negativos del lineal.
        e = dict(fila_oi('entrenamiento', 21), clase='desconocido', clase_origen='/m/0zzz')
        self.assertTrue(auditar([e])['ok'], auditar([e])['errores'])
        self.assertFalse(auditar([dict(d, conjunto='core50')])['ok'])
        self.assertFalse(auditar([dict(d, clase_origen='')])['ok'])
        clave, _ = autor_con_rol('desarrollo')
        dos = [dict(fila_oi('desarrollo', i, autor=clave), clase='desconocido', clase_origen=f'/m/{i}') for i in (30, 31)]
        self.assertIn('topes', auditar(dos)['errores'])         # un desconocido por autor y rol
        # T1d: hasta 25 por clase de origen en desarrollo; 26 superan el tope.
        muchos = [dict(fila_oi('desarrollo', i, autor=autor_con_rol('desarrollo', desde=i * 50)[0]), clase='desconocido',
                       clase_origen='/m/igual') for i in range(26)]
        self.assertTrue(any('clase de origen' in t for t in auditar(muchos)['errores'].get('topes', [])))
        self.assertFalse(any('clase de origen' in t for t in auditar(muchos[:25])['errores'].get('topes', [])))

    def test_filas_fuera_de_contrato_no_rompen_la_auditoria(self):
        r = auditar([{'conjunto': 'openimages-v7', 'id': 'x', 'particion': 'desarrollo_i5'}])
        self.assertFalse(r['ok']); self.assertEqual(r['filas_conformes_al_contrato'], 0)

    def test_privacidad_y_contrato(self):
        f = fila_oi('entrenamiento', 4); f['privacidad'] = dict(f['privacidad'], interseccion_sensible=1)
        self.assertFalse(auditar([f])['ok'])
        f = fila_oi('entrenamiento', 5); f['extra'] = 1
        self.assertFalse(auditar([f])['ok'])
        f = fila_oi('entrenamiento', 6); f['clase'] = 'persona'
        self.assertFalse(auditar([f])['ok'])

    def test_topes_por_autor_y_solapes(self):
        clave, _ = autor_con_rol('desarrollo')
        filas = [fila_oi('desarrollo', i, autor=clave) for i in range(2)]   # 2 del mismo autor y clase
        self.assertIn('topes', auditar(filas)['errores'])
        a, b = fila_oi('entrenamiento', 7), fila_oi('calibracion', 7)
        b['sha256'] = a['sha256']
        self.assertEqual(auditar([a, b])['errores']['solapes_entre_roles']['sha256'], 1)

    def test_volumen_cuenta_instancias_independientes(self):
        filas = [fila_oi('entrenamiento', i, autor=autor_con_rol('entrenamiento', desde=i * 3)[0]) for i in range(200)]
        filas += [fila_oi('desarrollo', i) for i in range(30)]
        v = auditar(filas)['volumen']
        self.assertEqual(v['por_clase']['taza'], {'entrenamiento': 200, 'desarrollo': 30})
        self.assertEqual(v['clases_que_cumplen'], 1)
        self.assertFalse(v['cumple_A_F1_4'])

    def test_wilson_del_piloto(self):
        inf = {'clases': {'taza': {'aceptadas': 100, 'correctas': 96}, 'lata': {'aceptadas': 100, 'correctas': 95},
                          'vaso': {'aceptadas': 50, 'correctas': 50}}, 'umbral_congelado': {'commit': 'abc'}}
        r = auditar([fila_oi('piloto_maestros', 1)], informe_piloto=inf)
        self.assertEqual(r['piloto']['pasan'], ['taza'])
        self.assertTrue(r['ok'])
        self.assertFalse(auditar([fila_oi('piloto_maestros', 1)], informe_piloto={'clases': {}})['ok'])


if __name__ == '__main__':
    unittest.main()
