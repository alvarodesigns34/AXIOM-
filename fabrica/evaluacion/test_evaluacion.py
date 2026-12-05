"""Pruebas del evaluador independiente. Sin datos externos: usan datos sintéticos y el registro del repositorio."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI)); sys.path.insert(0, str(AQUI.parent / 'comun'))
import auditar  # noqa: E402
import decidir  # noqa: E402
import estadistica as est  # noqa: E402
import evaluar  # noqa: E402
import paridad_paquete  # noqa: E402
import t1  # noqa: E402
import s1  # noqa: E402
import s2_openimages as s2  # noqa: E402
import sellado  # noqa: E402


class Estadistica(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(0)
        self.g_k, self.g_u = np.repeat(np.arange(20), 10), np.repeat(np.arange(10), 10)
        self.ref_k = (rng.random((5, 200)) < 0.6).astype(np.int8)
        self.ref_u = (rng.random((5, 100)) < 0.8).astype(np.int8)

    def test_modelos_identicos_dan_diferencia_nula(self):
        d = est.bootstrap_emparejado(self.ref_k, self.ref_k, self.ref_u, self.ref_u, self.g_k, self.g_u, 2000)
        self.assertEqual(d['delta'], 0.0)
        self.assertEqual(d['ic95'], [0.0, 0.0])

    def test_una_mejora_clara_tiene_ic_positivo(self):
        mejor = np.maximum(self.ref_k, (np.random.default_rng(1).random(self.ref_k.shape) < 0.5).astype(np.int8))
        d = est.bootstrap_emparejado(mejor, self.ref_k, self.ref_u, self.ref_u, self.g_k, self.g_u, 2000)
        self.assertGreater(d['ic95'][0], 0)
        self.assertAlmostEqual(d['delta'], float((mejor.mean() - self.ref_k.mean()) / 2), places=12)

    def test_agrupar_ensancha_el_intervalo_cuando_los_grupos_estan_correlados(self):
        # Diferencias idénticas dentro de cada grupo: el bootstrap por grupos debe ser más ancho que por elemento.
        rng = np.random.default_rng(2)
        efecto = np.repeat(rng.choice([0, 1], 20), 10)
        cand = np.tile(efecto, (5, 1)).astype(np.int8); ref = np.zeros_like(cand)
        u = np.zeros((5, 100), np.int8)
        agrupado = est.bootstrap_emparejado(cand, ref, u, u, self.g_k, self.g_u, 4000)
        suelto = est.bootstrap_emparejado(cand, ref, u, u, np.arange(200), np.arange(100), 4000)
        self.assertGreater(agrupado['ic95'][1] - agrupado['ic95'][0], 2 * (suelto['ic95'][1] - suelto['ic95'][0]))

    def test_distintas_formas_se_rechazan(self):
        with self.assertRaises(ValueError):
            est.bootstrap_emparejado(self.ref_k[:, :10], self.ref_k, self.ref_u, self.ref_u, self.g_k, self.g_u)

    def test_wilson_auroc_ece(self):
        lo, hi = est.wilson(95, 100)
        self.assertAlmostEqual(lo, 0.8882, places=3); self.assertAlmostEqual(hi, 0.9785, places=3)
        self.assertEqual(est.auroc(np.array([2, 3]), np.array([0, 1])), 1.0)
        self.assertEqual(est.auroc(np.array([1, 1]), np.array([1, 1])), 0.5)
        conf = np.full(10000, 0.7); acierto = (np.random.default_rng(3).random(10000) < 0.7)
        self.assertLess(est.ece(conf, acierto), 0.02)
        self.assertAlmostEqual(est.ece(np.full(100, 0.9), np.zeros(100)), 0.9)


def core50_sintetico(ruido: float, semilla: int = 0):
    """Estructura de CORe50 (11 sesiones × 50 objetos, 2 fotogramas) con vectores sintéticos con señal de clase."""
    rng = np.random.default_rng(semilla)
    base_cat, base_obj = rng.normal(size=(10, 32)), rng.normal(size=(50, 32))
    nombres, X = [], []
    for s in range(1, 12):
        for o in range(1, 51):
            for f in range(2):
                nombres.append(f's{s}/o{o}/C_{s:02d}_{o:02d}_{f:03d}.png')
                X.append(base_cat[(o - 1) // 5] + 0.6 * base_obj[o - 1] + ruido * rng.normal(size=32))
    X = np.array(X, np.float32)
    return X, X[:, ::-1].copy(), nombres


class ProtocoloS1(unittest.TestCase):
    prot = {'tareas': {'categoria': {'metodo': 'proto-call-q70'}, 'instancia': {'metodo': 'proto-call-q50'}}, 'vistas': 5,
            'semillas': [0, 1], 'bootstrap': {'remuestreos': 500, 'semilla': 1}}

    def test_k5_por_elemento_y_comparacion_emparejada(self):
        a, b, n = core50_sintetico(0.5)
        r = s1.k5(a, b, n, self.prot)
        m = s1.metricas_k5(r)
        self.assertGreater(m['k5_categoria_exactitud_equilibrada']['valor'], 0.5)
        self.assertEqual(r['instancia']['aciertos'].shape[0], 2)
        dif = evaluar.comparar_k5(r, r, self.prot)
        self.assertEqual(dif['dif_k5_categoria_exactitud_equilibrada']['valor'], 0.0)
        with tempfile.TemporaryDirectory() as d:
            s1.guardar(r, Path(d) / 'x.npz')
            r2 = s1.cargar(Path(d) / 'x.npz')
            self.assertTrue(np.array_equal(r2['categoria']['aciertos'], r['categoria']['aciertos']))

    def test_un_extractor_peor_se_detecta(self):
        bueno, peor = s1.k5(*core50_sintetico(0.4), self.prot), s1.k5(*core50_sintetico(3.0), self.prot)
        dif = evaluar.comparar_k5(peor, bueno, self.prot)
        self.assertLess(dif['dif_k5_instancia_exactitud_equilibrada']['ic95'][1], 0)


class Criterios(unittest.TestCase):
    def test_dinov3_se_rechaza_por_licencia_y_regresion(self):
        d = decidir.decidir('dinov3-s-q4@0.1.0', 'dinov2s-q8@1.0.0')
        c = {x['criterio']: x['cumple'] for x in d['criterios']}
        self.assertEqual(d['decision'], 'rechazar')
        self.assertIs(c['G1'], False); self.assertIs(c['G3'], False)
        self.assertIsNone(c['G4'])

    def test_sin_evidencia_nunca_se_aprueba(self):
        d = decidir.decidir('dinov2s-q8@1.0.0', 'efficientdet-lite0@1.0.0', g9=True)
        self.assertNotIn(d['decision'], ('integrar_en_pruebas', 'proponer_produccion'))


class Sellado(unittest.TestCase):
    def test_seleccion_reproducible_y_fugas(self):
        with tempfile.TemporaryDirectory() as d:
            ids = [f'img{i:04d}' for i in range(500)]
            c1 = sellado.sellar('s9', 'demo', ids, 50, 7, 'prueba', Path(d))
            l1 = (Path(d) / 's9.jsonl').read_text()
            c2 = sellado.sellar('s9', 'demo', list(reversed(ids)), 50, 7, 'prueba', Path(d))
            self.assertEqual(l1, (Path(d) / 's9.jsonl').read_text())
            self.assertEqual(c1['sha256_candidatos'], c2['sha256_candidatos'])
            sel = sellado.entradas(Path(d))
            elegido = sel[0]['id']
        man = [{'conjunto': 'demo', 'id': elegido}, {'conjunto': 'demo', 'id': 'otra'},
               {'conjunto': 'core50', 'id': 's10/o1/x.png'}, {'conjunto': 'core50', 'id': 's1/o1/x.png'}]
        problemas = sellado.fugas(man, sel + sellado.entradas())
        self.assertEqual(len(problemas), 2)
        v = np.eye(4, 8, dtype=np.float32)
        self.assertEqual([(i, j) for i, j, _ in sellado.casi_duplicados(v, v[[2]] * 3)], [(2, 0)])

    def test_s1_sella_las_sesiones_de_prueba_de_core50(self):
        prefijos = {e['prefijo'] for e in sellado.entradas() if e['conjunto'] == 'core50'}
        self.assertTrue({'s3/', 's7/', 's10/', 's11/'} <= prefijos)


class Racionamiento(unittest.TestCase):
    def test_una_consulta_sellada_por_candidato(self):
        with tempfile.TemporaryDirectory() as d:
            original = evaluar.CONSULTAS
            evaluar.CONSULTAS = Path(d) / 'consultas.jsonl'
            try:
                prot = {'sellado': True}
                evaluar.racionar('s2-final', prot, 'x@1.0.0')
                evaluar.CONSULTAS.write_text(json.dumps({'fase': 'F0', 'modelo': 'x@1.0.0', 'protocolo': 's2-final'}) + '\n')
                with self.assertRaises(SystemExit):
                    evaluar.racionar('s2-final', prot, 'x@1.0.0')
                evaluar.racionar('s2-final', {'sellado': False}, 'x@1.0.0')
            finally:
                evaluar.CONSULTAS = original



class Auditoria(unittest.TestCase):
    def test_requisitos_fijados(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'base.txt').write_text('numpy==2.2.6\nonnx>=1.0\n')
            (Path(d) / 'r.txt').write_text('# comentario\n--extra-index-url https://x\n-r base.txt\ntorch==2.7.1+cpu\nscipy\n')
            self.assertEqual(auditar.requisitos_sin_fijar(Path(d) / 'r.txt'), ['onnx>=1.0', 'scipy'])

    def test_comparar_metricas(self):
        filas = auditar.comparar_metricas({'a': 0.5, 'b': 0.7, 'c': 1.0}, {'a': 0.504, 'b': 0.71}, 0.005)
        self.assertEqual([f['cumple'] for f in filas], [True, False, False])

    def test_receta_humo(self):
        with tempfile.TemporaryDirectory() as d:
            raiz = Path(d)
            dir_r = raiz / 'fabrica' / 'entrenamiento' / 'x'
            dir_r.mkdir(parents=True)
            (dir_r / 'requirements.txt').write_text('numpy==2.2.6\n')
            (dir_r / 'humo.py').write_text(
                'import json\njson.dump({"metricas": {"exactitud": 0.75}}, open("m.json", "w"))\n')
            receta = {'id': 'x', 'carril': 'codex', 'descripcion': 'receta de prueba', 'python': '3.12',
                      'requisitos': 'requirements.txt', 'datos': [],
                      'produce': [{'tipo': 'manifiesto', 'ruta': 'man.jsonl'}],
                      'humo': {'comando': ['python', 'humo.py'], 'tiempo_max_s': 60, 'salida': 'm.json',
                               'metricas': {'exactitud': 0.75}}}
            (dir_r / 'receta.json').write_text(json.dumps(receta))
            (dir_r / 'man.jsonl').write_text('{"conjunto": "core50", "id": "s1/o1/a.png"}\n')
            inf = auditar.auditar_receta(dir_r / 'receta.json', raiz, raiz, None, instalar=False)
            self.assertEqual(inf['fallos'], [])
            self.assertTrue(inf['metricas'][0]['cumple'])
            (dir_r / 'man.jsonl').write_text('{"conjunto": "core50", "id": "s7/o1/a.png"}\n')
            inf = auditar.auditar_receta(dir_r / 'receta.json', raiz, raiz, None, instalar=False)
            self.assertTrue(any('selladas' in f for f in inf['fallos']))

    def test_carpetas_sin_receta(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'fabrica/entrenamiento/t1').mkdir(parents=True)
            (Path(d) / 'fabrica/entrenamiento/ok').mkdir(parents=True)
            (Path(d) / 'fabrica/entrenamiento/ok/receta.json').write_text('{}')
            cambiados = ['fabrica/entrenamiento/t1/a.py', 'fabrica/entrenamiento/ok/b.py',
                         'fabrica/entrenamiento/t1/README.md', 'docs/x.py']
            self.assertEqual(auditar.carpetas_sin_receta(Path(d), cambiados), ['fabrica/entrenamiento/t1'])


class S2OpenImages(unittest.TestCase):
    def test_seleccion_respeta_privacidad_licencia_y_desconocidos(self):
        nombres = {'/m/t': 'Mug', '/m/p': 'Person', '/m/x': 'Accordion', '/m/r': 'Root', '/m/c': 'Car'}
        jer = {'LabelName': '/m/r', 'Subcategory': [{'LabelName': '/m/t'}, {'LabelName': '/m/p'},
                                                    {'LabelName': '/m/x'}, {'LabelName': '/m/c'}]}
        mapeo = {'clases': {'taza': ['Mug']}, 'sensibles': {'subarboles': ['Person']},
                 'fuera_de_desconocidos': {'subarboles': ['Car']}}
        def caja(img, mid, x0, x1, y0=0.0, y1=0.5, grupo='0'):
            return {'ImageID': img, 'LabelName': mid, 'Confidence': '1', 'XMin': x0, 'XMax': x1, 'YMin': y0, 'YMax': y1,
                    'IsGroupOf': grupo, 'IsDepiction': '0'}
        cajas = [caja('a', '/m/t', 0.0, 0.3), caja('a', '/m/x', 0.6, 0.9),          # válidos
                 caja('b', '/m/t', 0.0, 0.3), caja('b', '/m/p', 0.1, 0.5),          # privacidad
                 caja('c', '/m/t', 0.0, 0.3),                                        # sin licencia
                 caja('d', '/m/x', 0.0, 0.3), caja('d', '/m/t', 0.05, 0.3),          # desconocido sobre conocido
                 caja('e', '/m/c', 0.0, 0.5), caja('f', '/m/t', 0.0, 0.3, grupo='1')]
        lic = {k: s2.LICENCIA for k in 'abdef'}
        lic['c'] = 'https://creativecommons.org/licenses/by-nc/2.0/'
        recortes, rec = s2.seleccionar(cajas, lic, nombres, jer, mapeo)
        self.assertEqual(sorted((r['imagen'], r['clase']) for r in recortes),
                         [('a', 'desconocido'), ('a', 'taza'), ('d', 'taza')])
        self.assertEqual(rec['descartes_privacidad'], 1)
        self.assertEqual(rec['imagenes_sin_cc_by_2'], 1)
        self.assertEqual(rec['descartes_desconocido_con_conocido'], 1)
        self.assertEqual(rec['descartes_grupo_o_dibujo'], 1)

    def test_s2_publicado_es_coherente(self):
        cab = json.loads((Path(s2.__file__).parent / 's2' / 'seleccion.json').read_text())
        texto = (Path(s2.__file__).parent / 's2' / 'recortes.jsonl').read_text()
        import hashlib
        self.assertEqual(hashlib.sha256(texto.encode()).hexdigest(), cab['sha256_recortes'])
        imagenes = {json.loads(l)['imagen'] for l in texto.splitlines()}
        sellados = {json.loads(l)['id'] for l in (Path(s2.__file__).parent / 'sellado' / 's2-openimages.jsonl').read_text().splitlines()}
        self.assertEqual(imagenes, sellados)

class ParidadPaquete(unittest.TestCase):
    """Paridad exacta de datos y envolvente numérica de vectores frente a la referencia A0."""

    def paquete(self, d: Path, desplazamiento=0.0, alterar_sha=False):
        import axiom3
        ref = paridad_paquete.leer_manifiesto(paridad_paquete.RAIZ / 'fabrica/datos/core50/manifiesto.jsonl')
        filas, vec = [], []
        for f in ref:
            r = f['resumen_vector']; c = np.array(r['primeros_4']) + desplazamiento
            v = np.zeros(384); v[:4] = c; v[4] = np.sqrt(max(r['norma_l2'] ** 2 - (c ** 2).sum(), 0.0))
            vec.append(v); filas.append(dict(f))
        if alterar_sha:
            filas[0]['sha256'] = '0' * 64
        (d / 'manifiesto.jsonl').write_text(''.join(json.dumps(f, ensure_ascii=False) + '\n' for f in filas))
        axiom3.escribir_vectores(d / 'vectores', np.array(vec, np.float32), [f['id'] for f in filas],
                                 espacio='dinov2s-q8-cls-v1', modelo='dinov2s-q8@1.0.0', normalizada_l2=False,
                                 conjuntos=['core50'], aumento='ninguno')
        registro = json.loads((paridad_paquete.RAIZ / 'coordinacion/registro/modelos/base-dinov2s-q8.json').read_text())
        (d / 'entrega.json').write_text(json.dumps({
            'extractor_sha256': registro['artefactos'][0]['sha256'],
            'manifiesto_sha256': axiom3.sha256_archivo(d / 'manifiesto.jsonl'),
            'cabecera_sha256': axiom3.sha256_archivo(d / 'vectores.json')}))
        return paridad_paquete.comparar(d, paridad_paquete.RAIZ / 'fabrica/datos/core50')

    def test_paquete_coherente(self):
        with tempfile.TemporaryDirectory() as t:
            r = self.paquete(Path(t))
        self.assertTrue(r['ok'], r['fallos']); self.assertTrue(r['datos_identicos'])
        self.assertLess(r['vectores']['componente_max'], 1e-3)

    def test_datos_alterados(self):
        with tempfile.TemporaryDirectory() as t:
            r = self.paquete(Path(t), alterar_sha=True)
        self.assertFalse(r['ok']); self.assertFalse(r['datos_identicos'])

    def test_vectores_fuera_de_envolvente(self):
        with tempfile.TemporaryDirectory() as t:
            r = self.paquete(Path(t), desplazamiento=2.0)
        self.assertFalse(r['ok']); self.assertTrue(r['datos_identicos'])

    def test_paridad_completa_detecta_lo_que_la_envolvente_no_ve(self):
        # Mismas normas y mismos 4 primeros componentes, pero el resto del vector apunta a otro sitio.
        import axiom3
        rng = np.random.default_rng(0)
        base = rng.normal(size=(20, 384)); ids = [f'i{k}' for k in range(20)]
        otro = base.copy(); otro[:, 4:] = rng.normal(size=(20, 380))
        otro[:, 4:] *= (np.linalg.norm(base[:, 4:], axis=1) / np.linalg.norm(otro[:, 4:], axis=1))[:, None]
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            for nombre, v in (('a', base), ('b', base), ('c', otro)):
                (d / nombre).mkdir()
                axiom3.escribir_vectores(d / nombre / 'vectores', v, ids, espacio='dinov2s-q8-cls-v1',
                                         modelo='dinov2s-q8@1.0.0', normalizada_l2=False)
            igual = paridad_paquete.comparar_completo(d / 'a', d / 'b')
            distinto = paridad_paquete.comparar_completo(d / 'a', d / 'c')
        self.assertTrue(igual['ok']); self.assertEqual(igual['identicas'], 20)
        self.assertFalse(distinto['ok']); self.assertLess(distinto['coseno_mediana'], 0.5)
        self.assertTrue(np.allclose(np.linalg.norm(base, axis=1), np.linalg.norm(otro, axis=1)))


class CriteriosT1(unittest.TestCase):
    """Métricas y criterios prerregistrados de T1 (cobertura, precisión, AUROC y ECE)."""
    U = json.loads((AQUI / 'criterios.json').read_text())['T1']

    def caso(self, mostrar_desconocidos=False, abstener=False):
        sug, et, gr = [], [], []
        for i in range(200):
            e = ['taza', 'lata'][i % 2]
            sug.append({'clase': None if abstener else e, 'mejor': e, 'puntuacion': 0.9, 'confianza': 0.97})
            et.append(e); gr.append(f'img{i // 2}')
        for i in range(100):
            sug.append({'clase': 'taza' if mostrar_desconocidos else None, 'mejor': 'taza', 'puntuacion': 0.2,
                        'confianza': 0.03 if not mostrar_desconocidos else 0.97})
            et.append('desconocido'); gr.append(f'u{i}')
        return t1.metricas(sug, et, gr, ['taza', 'lata'], remuestreos=500)

    def test_cabeza_perfecta(self):
        m = self.caso()
        self.assertEqual(m['t1_cobertura']['valor'], 1.0); self.assertEqual(m['t1_precision']['valor'], 1.0)
        self.assertEqual(m['t1_auroc']['valor'], 1.0); self.assertLess(m['t1_ece']['valor'], 0.05)
        self.assertTrue(all(c['cumple'] for c in t1.criterios(m, self.U)))

    def test_nombrar_desconocidos_penaliza_precision(self):
        m = self.caso(mostrar_desconocidos=True)
        self.assertAlmostEqual(m['t1_precision']['valor'], 200 / 300)
        self.assertEqual(m['t1_mostrados_desconocidos']['valor'], 100)
        crit = {c['criterio']: c['cumple'] for c in t1.criterios(m, self.U)}
        self.assertFalse(crit['T1-precision']); self.assertFalse(crit['T1-ece'])

    def test_abstencion_total_no_aprueba(self):
        crit = {c['criterio']: c['cumple'] for c in t1.criterios(self.caso(abstener=True), self.U)}
        self.assertFalse(crit['T1-cobertura']); self.assertFalse(crit['T1-precision'])

    def test_sin_evidencia(self):
        self.assertTrue(all(c['cumple'] is None for c in t1.criterios({}, self.U)))

    def test_v2_precision_agrupada_mas_estricta_que_wilson(self):
        # 10 grupos de 20 recortes: 9 grupos aciertan todo y 1 falla todo. Wilson ve 200 observaciones
        # independientes; el bootstrap por grupos ve 10.
        sug, et, gr = [], [], []
        for g in range(10):
            for _ in range(20):
                sug.append({'clase': 'taza', 'mejor': 'taza', 'puntuacion': 0.9, 'confianza': 0.9})
                et.append('taza' if g else 'lata'); gr.append(f'g{g}')
        m = t1.metricas(sug, et, gr, ['taza', 'lata'], remuestreos=2000)
        self.assertEqual(m['t1_precision_grupos']['grupos'], 10)
        self.assertLess(m['t1_precision_grupos']['ic95'][0], m['t1_precision_wilson_li']['valor'])
        self.assertEqual(self.U['version'], 2)
        crit = {c['criterio']: c for c in t1.criterios(m, self.U)}
        self.assertIn('bootstrap por grupos', crit['T1-precision']['umbral'])
        with self.assertRaises(ValueError):
            t1.criterios({k: v for k, v in m.items() if k != 't1_precision_grupos'}, self.U)


class FlujoT1(unittest.TestCase):
    """La cabeza T1 se evalúa por evaluar.py: registro, SHA-256, protocolo, vectores y métricas prerregistradas."""

    def montar(self, d: Path, alterar_sha=False):
        import axiom3
        import cabeza
        clases = ['taza', 'lata']
        rng = np.random.default_rng(3)
        protos = rng.normal(size=(3, 16)); protos /= np.linalg.norm(protos, axis=1, keepdims=True)
        cab = cabeza.construir(id='t1-prueba', version='0.0.1', clases=clases, pesos=protos[:2], umbral=0.8,
                               a=-5.0, b=10.0, procedencia={'prueba': True})
        (d / 'cabeza.json').write_text(json.dumps(cab))
        coord = d / 'coord'; (coord / 'registro' / 'modelos').mkdir(parents=True)
        sha = 'f' * 64 if alterar_sha else axiom3.sha256_archivo(d / 'cabeza.json')
        (coord / 'registro' / 'modelos' / 'x.json').write_text(json.dumps(
            {'id': 't1-prueba', 'version': '0.0.1', 'artefactos': [{'ruta': 'salida/cabeza.json', 'sha256': sha}]}))
        filas, vec = [], []
        for i in range(30):  # 3 instancias por clase (taza, lata, pelota), 5 fotogramas cada una
            k = i % 3; obj = i // 15
            filas.append({'id': f'f{i}', 'clase': ['taza', 'lata', 'pelota'][k], 'objeto': obj, 'particion': 'desarrollo'})
            vec.append(protos[k] + rng.normal(scale=0.01, size=16))
        filas.append({'id': 'x', 'clase': 'taza', 'objeto': 9, 'particion': 'ajuste'})
        (d / 'man.jsonl').write_text(''.join(json.dumps(f) + '\n' for f in filas))
        (d / 'p').mkdir()
        axiom3.escribir_vectores(d / 'p' / 'vectores', np.array(vec), [f['id'] for f in filas[:-1]],
                                 espacio='dinov2s-q8-cls-v1', modelo='dinov2s-q8@1.0.0', normalizada_l2=False)
        prot = {'version': '1.0', 'tipo': 'core50_a0_t1', 'conjunto': 'core50', 'sellado': False,
                'manifiesto': str(d / 'man.jsonl'), 'particion': 'desarrollo', 'desconocidas': ['pelota']}
        return coord, prot

    def test_cabeza_registrada_y_metricas(self):
        import axiom3
        with tempfile.TemporaryDirectory() as t:
            d = Path(t); coord, prot = self.montar(d)
            antes = axiom3.COORD; axiom3.COORD = coord
            try:
                m, modelo, det = evaluar.evaluar_cabeza(prot, d / 'cabeza.json', d / 'p')
            finally:
                axiom3.COORD = antes
            self.assertEqual(modelo, 't1-prueba@0.0.1')
            self.assertEqual(len(det['ids']), 30)
            self.assertEqual(det['etiquetas'].count('desconocido'), 10)
            self.assertEqual(m['t1_precision']['valor'], 1.0); self.assertEqual(m['t1_cobertura']['valor'], 1.0)
            self.assertEqual(m['t1_mostrados_desconocidos']['valor'], 0)
            self.assertEqual(m['t1_precision_grupos']['grupos'], 6)  # instancias físicas, no fotogramas

    def test_diagnostico_por_evaluar_cabeza(self):
        import axiom3
        with tempfile.TemporaryDirectory() as t:
            d = Path(t); coord, prot = self.montar(d)
            antes = axiom3.COORD; axiom3.COORD = coord
            try:
                _, _, det = evaluar.evaluar_cabeza(prot, d / 'cabeza.json', d / 'p', diagnostico=True)
            finally:
                axiom3.COORD = antes
            g = det['diagnostico']
            self.assertTrue(g['publicable'])
            self.assertEqual(g['global']['cobertura'], 1.0)
            self.assertEqual(set(g['por_estrato']['instancia']), {'taza#o0', 'taza#o1', 'lata#o0', 'lata#o1', 'pelota#o0', 'pelota#o1'})
            self.assertEqual(g['representacion']['acierto_1nn_otro_grupo'], 1.0)   # 2 instancias por clase
            self.assertIn('cabeza.json', g['coste']['bytes'])
            prot['sellado'] = True; axiom3.COORD = coord
            try:
                _, _, det = evaluar.evaluar_cabeza(prot, d / 'cabeza.json', d / 'p', diagnostico=True)
            finally:
                axiom3.COORD = antes
            self.assertFalse(det['diagnostico']['publicable'])

    def test_sha_distinto_se_rechaza(self):
        import axiom3
        with tempfile.TemporaryDirectory() as t:
            d = Path(t); coord, prot = self.montar(d, alterar_sha=True)
            antes = axiom3.COORD; axiom3.COORD = coord
            try:
                with self.assertRaises(SystemExit):
                    evaluar.evaluar_cabeza(prot, d / 'cabeza.json', d / 'p')
            finally:
                axiom3.COORD = antes

    def test_protocolos_t1_declarados(self):
        p = json.loads((AQUI / 'protocolos.json').read_text())['protocolos']
        self.assertEqual(p['s2-final']['tipo'], 'recortes_abiertos')
        self.assertIn(p['s2-final']['tipo'], evaluar.TIPOS_CABEZA)
        self.assertFalse(p['t1-core50-a0-desarrollo']['sellado'])
        self.assertIn('core50_a0_t1', evaluar.TIPOS_CABEZA)

    def test_s3_objectnet_t1_sin_desconocidos(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            m = Path(t) / 'manifiesto.jsonl'
            m.write_text(''.join(json.dumps({'id': f'objectnet-1.0/images/mug/{i}.png', 'clase': 'taza',
                                             'ruta': f'imagenes/{i:016x}.png'}) + '\n' for i in range(3)))
            p = {'tipo': 'objectnet_t1', 'manifiesto_local': str(m), 'sellado': True}
            ids, etiquetas, grupos = evaluar.elementos_t1(p, ['taza'])
            self.assertEqual(ids, [f'{i:016x}' for i in range(3)])
            self.assertEqual(etiquetas, ['taza'] * 3); self.assertEqual(grupos, ids)
            self.assertIn('objectnet_t1', evaluar.TIPOS_CABEZA)
        reg = json.loads((AQUI / 'protocolos.json').read_text())['protocolos']['s3-objectnet']
        self.assertEqual((reg['tipo'], reg['sellado'], reg['uso']), ('objectnet_t1', True, 'robustez'))

    def test_s2_v12_excluye_sin_renumerar(self):
        p = json.loads((AQUI / 'protocolos.json').read_text())['protocolos']['s2-final']
        fuera = json.loads((evaluar.axiom3.RAIZ / p['excluidos']).read_text())
        ids, etiquetas, grupos = evaluar.elementos_t1(p, [])
        base = len((evaluar.axiom3.RAIZ / p['recortes']).read_text().splitlines())
        self.assertEqual(len(ids), base - len(fuera['ids']))
        self.assertFalse(set(ids) & set(fuera['ids']))
        self.assertTrue(set(ids) | set(fuera['ids']) == {f's2-{i:05d}' for i in range(base)})   # ids estables
        self.assertEqual(len(evaluar.filas_t1(p)), len(ids))
        malo = dict(p, excluidos='fabrica/evaluacion/s2/exclusiones-v1.2.json')
        self.assertEqual(evaluar.elementos_t1(malo, [])[0], ids)


class DiagnosticoT1(unittest.TestCase):
    """El diagnóstico encuentra defectos que la media oculta, sin cambiar ninguna decisión."""

    @staticmethod
    def sug(clase, mejor, p):
        return {'clase': clase, 'mejor': mejor, 'puntuacion': p, 'confianza': p}

    def test_confusiones_alertas_y_estratos(self):
        import t1_diagnostico as dg
        s, e, g, esc = [], [], [], []
        for i in range(20):   # «taza» correcta, en 4 imágenes
            s.append(self.sug('taza', 'taza', 0.9)); e.append('taza'); g.append(f'i{i % 4}'); esc.append('grande')
        for i in range(12):   # «lata» real mostrada como «taza»: la precisión de «taza» cae
            s.append(self.sug('taza', 'taza', 0.8)); e.append('lata'); g.append(f'j{i % 4}'); esc.append('pequeña')
        for i in range(8):    # «lata» correcta pero pequeña: estrato de escala hundido
            s.append(self.sug('lata', 'lata', 0.7)); e.append('lata'); g.append(f'j{i % 4}'); esc.append('pequeña')
        for i in range(10):   # desconocidos: 5 rechazados, 5 aceptados como «lata»
            s.append(self.sug(None if i < 5 else 'lata', 'lata', 0.3 if i < 5 else 0.75)); e.append('desconocido')
            g.append(f'k{i}'); esc.append('mediana')
        d = dg.diagnosticar(s, e, g, ['taza', 'lata'], {'escala': esc}, umbral=0.5)
        self.assertEqual(d['confusiones_principales'][0], {'n': 12, 'real': 'lata', 'sugerida': 'taza'})
        self.assertEqual(d['matriz']['desconocido'], {dg.ABSTIENE: 5, 'lata': 5})
        self.assertAlmostEqual(d['por_clase']['taza']['precision_como_esta'], 20 / 32)
        self.assertEqual(d['por_clase']['desconocido']['rechazo_desconocidos'], 0.5)
        self.assertAlmostEqual(d['por_estrato']['escala']['pequeña']['cobertura'], 8 / 20)
        self.assertTrue(any('escala=pequeña' in a for a in d['alertas']))
        self.assertAlmostEqual(d['estabilidad']['escala']['diferencia_maxima_cobertura'], 1 - 8 / 20)
        # La curva riesgo-cobertura es monótona en la emisión y llega a emitirlo todo.
        em = [p['emision'] for p in d['riesgo_cobertura']]
        self.assertEqual(em, sorted(em, reverse=True)); self.assertEqual(em[0], 1.0)
        self.assertEqual(sum(b['n'] for b in d['fiabilidad']), len(s))

    def test_clase_pequena_y_precision_baja(self):
        import t1_diagnostico as dg
        s = [self.sug('taza', 'taza', 0.9)] * 4 + [self.sug('taza', 'taza', 0.9)] * 8
        e = ['taza'] * 4 + ['lata'] * 8
        d = dg.diagnosticar(s, e, ['a'] * 12, ['taza', 'lata'])
        al = '\n'.join(d['alertas'])
        self.assertIn('«taza» se muestra 12 veces con precisión 0.33', al)
        self.assertIn('«taza»: 4 recortes en 1 grupos; no evaluable', al)

    def test_representacion_sin_segundo_grupo_no_es_cero(self):
        import t1_diagnostico as dg
        v = np.eye(4)
        r = dg.representacion(v, ['taza', 'taza', 'lata', 'lata'], ['a', 'a', 'b', 'b'], ['taza', 'lata'])
        self.assertIsNone(r['acierto_1nn_otro_grupo']); self.assertEqual(r['excluidos_clase_con_un_grupo'], 4)
        v = np.array([[1, 0], [1, .1], [0, 1], [.1, 1]], float)
        r = dg.representacion(v, ['taza', 'taza', 'lata', 'lata'], ['a', 'b', 'c', 'd'], ['taza', 'lata'])
        self.assertEqual(r['acierto_1nn_otro_grupo'], 1.0)

    def test_tramos_de_escala_prerregistrados(self):
        import t1_diagnostico as dg
        self.assertEqual([dg.tramo_escala(a) for a in (0.05, 0.1, 0.39, 0.4, 1.0)],
                         ['pequeña', 'mediana', 'mediana', 'grande', 'grande'])
        e = dg.estratos_de_filas([{'caja': [0, 0.2, 0, 0.2]}, {'caja': [0, 1, 0, 1]}], 'recortes_abiertos')
        self.assertEqual(e['escala'], ['pequeña', 'grande'])


class S2V11(unittest.TestCase):
    """v1.1 = v1.0 menos los desconocidos retirados; ninguno de los que quedan pertenece a una clase excluida."""

    def test_coherencia(self):
        import s2_v11
        d = AQUI / 's2'
        v10 = [json.loads(l) for l in (d / 'recortes.jsonl').read_text().splitlines()]
        v11 = [json.loads(l) for l in (d / 'recortes-v1.1.jsonl').read_text().splitlines()]
        cor = json.loads((d / 'correccion-v1.1.json').read_text())
        retirados = {(r['imagen'], r['oi'], tuple(r['caja'])) for r in cor['retirados']['detalle']}
        esperado = [r for r in v10 if not (r['clase'] == 'desconocido' and (r['imagen'], r['oi'], tuple(r['caja'])) in retirados)]
        self.assertEqual(v11, esperado)
        self.assertEqual(len(v10) - len(v11), cor['retirados']['n'])
        excluidas = set(cor['clases_oi_excluidas_de_desconocidos'])
        self.assertFalse([r for r in v11 if r['clase'] == 'desconocido' and r['oi'] in excluidas])
        self.assertTrue(set(s2_v11.EXCLUIDAS_A4) <= excluidas)
        # v1.2 conserva v1.1 como base y solo añade una lista de exclusiones (test_s2_v12_excluye_sin_renumerar).
        self.assertEqual(json.loads((AQUI / 'protocolos.json').read_text())['protocolos']['s2-final']['recortes'],
                         'fabrica/evaluacion/s2/recortes-v1.1.jsonl')


if __name__ == '__main__':
    unittest.main()


class CondicionesVerificadas(unittest.TestCase):
    """Un conjunto con entrenamiento «condicionado» solo vale con una recepción integrada que lo certifique."""

    def test_recepcion_t1_certifica(self):
        self.assertTrue(decidir._condiciones_verificadas('coordinacion/solicitudes/claude-20261204-recepcion-t1.json'))

    def test_sin_recepcion_o_fuera_de_solicitudes(self):
        self.assertFalse(decidir._condiciones_verificadas(None))
        self.assertFalse(decidir._condiciones_verificadas('coordinacion/solicitudes/no-existe.json'))
        self.assertFalse(decidir._condiciones_verificadas('fabrica/evaluacion/criterios.json'))
        self.assertFalse(decidir._condiciones_verificadas('coordinacion/solicitudes/claude-20261205-decision-t1-claude.md'))
