"""F1-K3: reproducción independiente de paquetes de antigravity desde sus recetas, en el entorno del evaluador.

Separa tres cosas que no deben mezclarse:

1. **Exactitud de los datos.** Bytes de los fotogramas y de las imágenes originales, recortes y dHash: deben
   coincidir bit a bit con los declarados en el manifiesto.
2. **Reproducibilidad del extractor.** Los vectores que obtiene el evaluador frente a los resúmenes que publica el
   carril (norma y 4 primeras componentes). Una CPU distinta (AVX2 frente a AVX-512 VNNI) cambia los vectores del
   extractor int8 (auditoría de F0), así que aquí solo se mide la magnitud.
3. **Estabilidad funcional.** En el entorno del evaluador, si las decisiones (1-NN por clase) cambian entre lote 1 y
   lote 8 y entre dos ejecuciones.

No guarda originales: los fotogramas y las imágenes viven en memoria. Los recortes y vectores se quedan en
`local/` (fuera de git). Todo con `red_segura` y los hosts de F1 del carril claude.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import io
import json
import random
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import huellas  # noqa: E402
import huellas_k5 as k5  # noqa: E402
import red_segura as red  # noqa: E402
import vectorizar  # noqa: E402

EXTRACTOR = 'dinov2s-q8@1.0.0'
ARTEFACTO = AQUI.parents[1] / 'public' / 'models' / 'dinov2s-q8.onnx'
S3 = 'https://open-images-dataset.s3.amazonaws.com'
LOCAL = AQUI / 'local' / 'reproduccion'


def leer_jsonl(ruta: Path) -> list[dict]:
    return [json.loads(l) for l in ruta.read_text(encoding='utf-8').splitlines() if l.strip()]


class Extractor:
    def __init__(self, hilos: int = 1, clave: str = EXTRACTOR):
        import onnxruntime as ort
        self.f = vectorizar.ficha(clave)
        # El artefacto sale de la ficha (T2: DINOv2-B fuera de public/); el de producción, si la ficha es la de S.
        raiz = AQUI.parents[1]
        declarados = [raiz / a['ruta'] for a in self.f.get('artefactos', []) if a.get('ruta')]
        art = next((r for r in declarados if r.exists()), None)
        if art is None:
            art = ARTEFACTO if ARTEFACTO.exists() else next(raiz.glob('public/models/*.onnx'))
        vectorizar.comprobar_artefacto(self.f, art)
        op = ort.SessionOptions(); op.intra_op_num_threads = hilos; op.inter_op_num_threads = 1
        self.s = ort.InferenceSession(str(art), op, providers=['CPUExecutionProvider'])
        self.entrada = self.f['interfaz']['entrada']['nombre']
        self.cargar = vectorizar.preprocesador(self.f, 'bicubica')

    def __call__(self, rutas: list[Path], lote: int = 1) -> np.ndarray:
        out = []
        for i in range(0, len(rutas), lote):
            x = np.stack([self.cargar(r)[0] for r in rutas[i:i + lote]]).astype(np.float32)
            out.append(vectorizar.extraer(self.f, self.s.run(None, {self.entrada: x})))
        return np.concatenate(out).astype('<f4')


def coseno_filas(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return (a * b).sum(1) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1))


def estadisticos(x: np.ndarray) -> dict:
    return {'min': round(float(x.min()), 6), 'p05': round(float(np.percentile(x, 5)), 6),
            'mediana': round(float(np.median(x)), 6), 'max': round(float(x.max()), 6)}


def decisiones_1nn(v: np.ndarray, clases: list[str], ref: np.ndarray, clases_ref: list[str]) -> list[str]:
    a = v / np.linalg.norm(v, axis=1, keepdims=True); b = ref / np.linalg.norm(ref, axis=1, keepdims=True)
    return [clases_ref[i] for i in (a @ b.T).argmax(1)]


def frente_a_resumen(v: np.ndarray, filas: list[dict], campo: str) -> dict:
    """Diferencias con el resumen publicado (norma y 4 primeras componentes, redondeados a 1e-4)."""
    dn = np.array([abs(float(np.linalg.norm(x)) - f[campo]['norma_l2']) for x, f in zip(v, filas)])
    dc = np.array([np.abs(x[:4] - np.array(f[campo]['primeros_4'])).max() for x, f in zip(v, filas)])
    return {'filas': len(filas), 'identicas_al_redondeo': int(((dn <= 5e-5) & (dc <= 5e-5)).sum()),
            'delta_norma': estadisticos(dn), 'delta_componente_max': estadisticos(dc)}


def core50(manifiesto: Path, hilos_red: int = 8, guardar: Path | None = None) -> dict:
    filas = leer_jsonl(manifiesto)
    fij = {f['id']: f for f in leer_jsonl(AQUI.parents[1] / 'fabrica/comun/core50/fotogramas.jsonl')}
    hosts, tope = red.limites_fase('F1')
    cliente = red.Cliente({'bias.csr.unibo.it'} & hosts, max_total=120 * 1024 * 1024, max_respuesta=2 * 1024 * 1024,
                          tope_fase=tope, esquemas=('http',))
    remoto = red.ArchivoRemoto(cliente, k5.URL_CORE50, bloque=1024 * 1024)
    infos = {i.filename.split('core50_128x128/', 1)[-1]: i for i in zipfile.ZipFile(remoto).infolist()}
    dir_ = LOCAL / 'core50'; dir_.mkdir(parents=True, exist_ok=True)

    def uno(f):
        datos = k5.leer_entrada(cliente, k5.URL_CORE50, infos[f['id']], remoto.tam)
        sha = hashlib.sha256(datos).hexdigest()
        from PIL import Image
        dh = huellas.a_hex(huellas.dhash(Image.open(io.BytesIO(datos))))
        ruta = dir_ / f['id'].replace('/', '__')
        ruta.write_bytes(datos)
        return ruta, sha, dh
    t0 = time.process_time(); r0 = time.time()
    with ThreadPoolExecutor(hilos_red) as ex:
        res = list(ex.map(uno, filas))
    exact = {'sha256_manifiesto': sum(s == f['sha256'] for (_, s, _), f in zip(res, filas)),
             'sha256_fijado_repositorio': sum(s == fij[f['id']]['sha256'] for (_, s, _), f in zip(res, filas)),
             'dhash': sum(d == f['dhash'] for (_, _, d), f in zip(res, filas)), 'filas': len(filas)}
    rutas = [r for r, _, _ in res]
    ext = Extractor()
    v1 = ext(rutas, 1); v1b = ext(rutas, 1); v8 = ext(rutas, 8)
    clases = [f['clase'] for f in filas]
    ent = [i for i, f in enumerate(filas) if f['particion'] == 'entrenamiento']
    pan = [i for i, f in enumerate(filas) if f['particion'] != 'entrenamiento']
    d = {}
    for nombre, v in (('lote1', v1), ('lote1_repetido', v1b), ('lote8', v8)):
        d[nombre] = decisiones_1nn(v[pan], [clases[i] for i in pan], v[ent], [clases[i] for i in ent])
    for f in rutas:
        f.unlink()
    if guardar is not None:                       # solo en local/ (fuera de git): E1/E5 del evaluador
        guardar.mkdir(parents=True, exist_ok=True)
        np.save(guardar / 'lote1.npy', v1); np.save(guardar / 'lote8.npy', v8)
        (guardar / 'ids.json').write_text(json.dumps([f['id'] for f in filas]))
    return {
        'exactitud_datos': exact,
        'bytes_red': cliente.total, 'cpu_s': round(time.process_time() - t0, 1), 'reloj_s': round(time.time() - r0, 1),
        'reproducibilidad_extractor': {
            'lote1_frente_resumen_carril': frente_a_resumen(v1, filas, 'resumen_vector'),
            'lote8_frente_resumen_carril': frente_a_resumen(v8, filas, 'resumen_vector_lote8'),
            'lote1_dos_ejecuciones_identicas': bool(np.array_equal(v1, v1b)),
            'coseno_lote1_lote8_evaluador': estadisticos(coseno_filas(v1, v8)),
        },
        'estabilidad_funcional': {
            'panel_1nn_frente_a_ajuste': len(pan),
            'decisiones_distintas_lote1_vs_lote8': sum(a != b for a, b in zip(d['lote1'], d['lote8'])),
            'decisiones_distintas_entre_ejecuciones': sum(a != b for a, b in zip(d['lote1'], d['lote1_repetido'])),
            'aciertos_lote1': sum(a == clases[i] for a, i in zip(d['lote1'], pan)),
            'aciertos_lote8': sum(a == clases[i] for a, i in zip(d['lote8'], pan)),
            'nota': 'Panel diagnóstico frente al ajuste con 1-NN: mide estabilidad, no selecciona ningún candidato.'},
        'vectores_sha256_lote1': hashlib.sha256(v1.tobytes()).hexdigest(),
    }


def caja_xywh(img_w: int, img_h: int, caja: list[float]) -> tuple[int, int, int, int]:
    """Receta de antigravity (descargar.py): caja [x, y, w, h] normalizada → píxeles."""
    x, y, w, h = caja
    x0 = max(0, int(round(x * img_w))); y0 = max(0, int(round(y * img_h)))
    x1 = min(img_w, max(x0 + 1, int(round((x + w) * img_w)))); y1 = min(img_h, max(y0 + 1, int(round((y + h) * img_h))))
    return x0, y0, x1, y1


def es_fila_f1(f: dict) -> bool:
    return 'particiones_version' in f


def subconjunto(f: dict) -> str:
    """train o validation: en fila-f1 sale de «fuente» (openimages-v7-<subset>); los lotes antiguos solo usan train."""
    return f['fuente'].rsplit('-', 1)[1] if es_fila_f1(f) else 'train'


def caja_px(img_w: int, img_h: int, f: dict) -> tuple[int, int, int, int]:
    """Píxeles del recorte con la misma regla de redondeo en los dos formatos de caja."""
    if not es_fila_f1(f):
        return caja_xywh(img_w, img_h, f['caja'])
    xm, xM, ym, yM = f['caja']                    # contrato fila-f1: [XMin, XMax, YMin, YMax]
    return caja_xywh(img_w, img_h, [xm, ym, xM - xm, yM - ym])


def caja_oi(f: dict) -> tuple[float, float, float, float]:
    """(XMin, XMax, YMin, YMax) normalizados."""
    if es_fila_f1(f):
        return tuple(f['caja'])
    x, y, w, h = f['caja']
    return x, x + w, y, y + h


def openimages(manifiesto: Path, n_imagenes: int, semilla: int, guardar: Path | None = None) -> dict:
    """Con `guardar`: todas las imágenes, solo lote 1 y vectores en local/ (K2 vectorial y estabilidad entre entornos)."""
    from PIL import Image
    filas = leer_jsonl(manifiesto)
    por_img: dict[str, list[dict]] = {}
    for f in filas:
        por_img.setdefault(f['imagen'], []).append(f)
    elegidas = sorted(por_img) if guardar else sorted(random.Random(semilla).sample(sorted(por_img), min(n_imagenes, len(por_img))))
    hosts, tope = red.limites_fase('F1')
    cliente = red.Cliente({'open-images-dataset.s3.amazonaws.com'} & hosts,
                          max_total=(8 * 1024 ** 3) if guardar else 200 * 1024 * 1024,
                          max_respuesta=8 * 1024 * 1024, tope_fase=tope)
    dir_ = LOCAL / 'openimages'; dir_.mkdir(parents=True, exist_ok=True)
    t0 = time.process_time(); r0 = time.time()

    def una(img):
        f0 = por_img[img][0]
        esperado = f0.get('sha256_original')
        for intento in range(5):                  # cuerpos cortados o cortes del servidor: reintento con espera
            try:
                datos = cliente.obtener(f'{S3}/{subconjunto(f0)}/{img}.jpg')
                if esperado and hashlib.sha256(datos).hexdigest() != esperado:
                    raise OSError('SHA-256 del original distinto del manifiesto (descarga incompleta)')
                im = Image.open(io.BytesIO(datos)); im.load()
                break
            except (OSError, http.client.HTTPException):
                if intento == 4:
                    raise
                time.sleep(2 ** intento)
        out = {'imagen': img, 'sha256_original': hashlib.sha256(datos).hexdigest(),
               'dhash_original': huellas.a_hex(huellas.dhash(im)), 'recortes': []}
        for f in por_img[img]:
            rec = im.crop(caja_px(*im.size, f)).convert('RGB')
            b = io.BytesIO()
            if es_fila_f1(f):                     # contrato: PNG sin perfil ICC (receta fabricar_v2_f1.py)
                rec.save(b, format='PNG', icc_profile=None, optimize=False)
            else:                                 # lote antiguo: JPEG de calidad 92 (receta descargar.py)
                rec.save(b, format='JPEG', quality=92)
            ruta = dir_ / f'{f["id"].replace("#", "_")}.{"png" if es_fila_f1(f) else "jpg"}'
            ruta.write_bytes(b.getvalue())
            out['recortes'].append({'id': f['id'], 'sha256': hashlib.sha256(b.getvalue()).hexdigest(),
                                    'dhash': huellas.a_hex(huellas.dhash(rec)), 'ruta': ruta,
                                    'tam': [rec.width, rec.height]})
        return out
    with ThreadPoolExecutor(8 if guardar else 4) as ex:
        res = list(ex.map(una, elegidas))
    idx = {f['id']: f for f in filas}
    if guardar:                                   # orden del manifiesto, solo lote 1, vectores fuera de git
        por_id = {r['id']: r for o in res for r in o['recortes']}
        rutas = [por_id[f['id']]['ruta'] for f in filas]
        v1 = Extractor()(rutas, 1)
        for q in rutas:
            q.unlink()
        guardar.mkdir(parents=True, exist_ok=True)
        np.save(guardar / 'lote1.npy', v1)
        (guardar / 'ids.json').write_text(json.dumps([f['id'] for f in filas]))
        distintos = sorted(f['id'] for f in filas if por_id[f['id']]['sha256'] != f['sha256'])
        return {'modo': 'completo_lote1', 'filas': len(filas), 'imagenes': len(res),
                'sha256_original': sum(o['sha256_original'] == por_img[o['imagen']][0]['sha256_original'] for o in res),
                'dhash_original': sum(o['dhash_original'] == por_img[o['imagen']][0]['dhash'] for o in res),
                'sha256_recorte': len(filas) - len(distintos), 'recortes_distintos': distintos[:50],
                'vectores_sha256': hashlib.sha256(v1.tobytes()).hexdigest(), 'bytes_red': cliente.total,
                'cpu_s': round(time.process_time() - t0, 1), 'reloj_s': round(time.time() - r0, 1)}
    rec = [r for o in res for r in o['recortes']]
    exact = {'imagenes': len(res), 'recortes': len(rec),
             'sha256_original': sum(o['sha256_original'] == por_img[o['imagen']][0]['sha256_original'] for o in res),
             'dhash_original': sum(o['dhash_original'] == por_img[o['imagen']][0]['dhash' if es_fila_f1(por_img[o['imagen']][0])
                                   else 'dhash_original'] for o in res),
             'sha256_recorte': sum(r['sha256'] == idx[r['id']]['sha256'] for r in rec),
             }
    if es_fila_f1(filas[0]):                      # fila-f1 no publica dhash ni tamaño del recorte
        exact['nota'] = 'fila-f1: dhash es el del original; el recorte se comprueba por SHA-256 del PNG.'
    else:
        exact['dhash_recorte'] = sum(r['dhash'] == idx[r['id']]['dhash'] for r in rec)
        exact['tamano_recorte'] = sum(r['tam'] == [idx[r['id']]['ancho'], idx[r['id']]['alto']] for r in rec)
    ext = Extractor()
    rutas = [r['ruta'] for r in rec]
    v1 = ext(rutas, 1); v1b = ext(rutas, 1); v8 = ext(rutas, 8)
    normas = np.linalg.norm(v1, axis=1)
    for p in rutas:
        p.unlink()
    return {'semilla': semilla, 'exactitud_datos': exact, 'bytes_red': cliente.total,
            'cpu_s': round(time.process_time() - t0, 1), 'reloj_s': round(time.time() - r0, 1),
            'reproducibilidad_extractor': {
                'lote1_dos_ejecuciones_identicas': bool(np.array_equal(v1, v1b)),
                'coseno_lote1_lote8_evaluador': estadisticos(coseno_filas(v1, v8)),
                'normas_lote1': estadisticos(normas),
                'nota': 'El manifiesto de Open Images no publica resumen_vector por fila: sin el .npy del carril no hay '
                        'coseno por fila frente a su paquete.'}}


CAJAS = {'train': 'https://storage.googleapis.com/openimages/v6/oidv6-train-annotations-bbox.csv',
         'validation': 'https://storage.googleapis.com/openimages/v5/validation-annotations-bbox.csv'}
SENSIBLES = ('Person', 'Human body', 'Human face', 'Human head', 'Human arm', 'Human hand', 'Human leg', 'Human foot',
             'Human ear', 'Human eye', 'Human hair', 'Human mouth', 'Human nose', 'Beard', 'Vehicle registration plate')
INTERSECCION_CERO = ('Human face', 'Human head', 'Vehicle registration plate')


def mids_sensibles(jerarquia: dict, nombres: dict[str, str]) -> tuple[set[str], set[str]]:
    """Expande cada subárbol sensible con la jerarquía oficial (Man, Woman, Boy y Girl cuelgan de Person)."""
    inv = {v: k for k, v in nombres.items()}

    def nodos(n, dentro=False):
        dentro = dentro or n.get('LabelName') in objetivo
        if dentro:
            yield n['LabelName']
        for h in n.get('Subcategory', []):
            yield from nodos(h, dentro)
    objetivo = {inv[s] for s in SENSIBLES if s in inv}
    todos = set(nodos(jerarquia)) | objetivo
    objetivo = {inv[s] for s in INTERSECCION_CERO if s in inv}
    cero = set(nodos(jerarquia)) | objetivo
    return todos, cero


def cajas_de_imagenes(cliente, ids: list[str], subset: str = 'train', hilos: int = 8) -> dict[str, list[list[str]]]:
    """Filas del CSV oficial de cajas del subconjunto para cada ImageID, por bisección con rangos de 4 KB y lectura
    en ventanas de 16 KB (los CSV están ordenados por ImageID; comprobado en cinco puntos)."""
    url = CAJAS[subset]
    tam = cliente.longitud(url)

    def leer(off, n):
        off = max(0, min(off, tam - n))
        lineas = cliente.obtener(url, (off, off + n - 1)).decode('utf-8').split('\n')
        return lineas[1:-1]          # sin la primera línea (cabecera o parcial) ni la última (parcial)

    def una(img):
        lo, hi = 0, tam          # invariante: la primera fila de img empieza después de lo
        while hi - lo > 4096:
            mid = (lo + hi) // 2
            lineas = leer(mid, 4096)
            if lineas and lineas[0].split(',', 1)[0] < img:
                lo = mid
            else:
                hi = mid
        filas, off = [], lo
        while off < tam:
            lineas = leer(off, 16384)
            filas += [l.split(',') for l in lineas if l.split(',', 1)[0] == img]
            if lineas and lineas[-1].split(',', 1)[0] > img:
                break
            off += 8192
        out, vistas = [], set()
        for f in filas:
            if tuple(f) not in vistas:
                vistas.add(tuple(f)); out.append(f)
        return img, out
    with ThreadPoolExecutor(hilos) as ex:
        return dict(ex.map(una, ids))


def auditar_cajas(manifiesto: Path, jerarquia: Path, nombres_csv: Path | None = None) -> dict:
    """Privacidad A5 (recalculada con las cajas oficiales) y origen de cada caja (xclick o activemil)."""
    filas = leer_jsonl(manifiesto)
    hosts, tope = red.limites_fase('F1')
    cliente = red.Cliente({'storage.googleapis.com'} & hosts, max_total=3 * 1024 ** 3, max_respuesta=64 * 1024,
                          tope_fase=tope)
    nombres = {}
    datos = cliente.obtener('https://storage.googleapis.com/openimages/v7/oidv7-class-descriptions-boxable.csv') \
        if nombres_csv is None else nombres_csv.read_bytes()
    for l in datos.decode('utf-8').splitlines()[1:]:
        mid, nombre = l.split(',', 1)
        nombres[mid] = nombre.strip('"')
    todos, cero = mids_sensibles(json.loads(jerarquia.read_text()), nombres)
    t0 = time.time()
    cajas = {}
    for sub in sorted({subconjunto(f) for f in filas}):
        cajas.update(cajas_de_imagenes(cliente, sorted({f['imagen'] for f in filas if subconjunto(f) == sub}), sub))
    res = {'recortes': len(filas), 'imagenes': len(cajas), 'imagenes_sin_cajas': sum(not v for v in cajas.values()),
           'interseccion_cero_violada': [], 'solape_persona_ge_0_1': [], 'caja_objeto_no_encontrada': [],
           'origen': {}, 'grupo_o_dibujo': [], 'confianza_no_1': [], 'no_xclick_en_evaluacion': [],
           'solape_persona_max': 0.0}
    for f in filas:
        X0, X1, Y0, Y1 = caja_oi(f)
        area = max((X1 - X0) * (Y1 - Y0), 1e-12)
        mid_objeto = f.get('mid_oi') or f.get('clase_origen')
        sol = 0.0; fuente = None
        for c in cajas[f['imagen']]:
            mid, xm, xM, ym, yM = c[2], float(c[4]), float(c[5]), float(c[6]), float(c[7])
            ix = max(0.0, min(X1, xM) - max(X0, xm)); iy = max(0.0, min(Y1, yM) - max(Y0, ym))
            if mid in cero and ix * iy > 0:
                res['interseccion_cero_violada'].append(f['id'])
            if mid in todos:
                sol = max(sol, ix * iy / area)
            if mid == mid_objeto and max(abs(xm - X0), abs(xM - X1), abs(ym - Y0), abs(yM - Y1)) < 5e-6:
                fuente = c[1]
                if c[10] != '0' or c[11] != '0':
                    res['grupo_o_dibujo'].append(f['id'])
                if c[3] != '1':
                    res['confianza_no_1'].append(f['id'])
                if f.get('particion', 'entrenamiento') != 'entrenamiento' and c[1] != 'xclick':
                    res['no_xclick_en_evaluacion'].append(f['id'])
        res['solape_persona_max'] = max(res['solape_persona_max'], round(sol, 6))
        if sol >= 0.1:
            res['solape_persona_ge_0_1'].append(f['id'])
        if fuente is None:
            res['caja_objeto_no_encontrada'].append(f['id'])
        res['origen'][f['id']] = fuente
    res['interseccion_cero_violada'] = sorted(set(res['interseccion_cero_violada']))
    from collections import Counter
    res['origen_recuento'] = dict(Counter(res['origen'].values()))
    res['bytes_red'] = cliente.total; res['reloj_s'] = round(time.time() - t0, 1)
    res['mids_sensibles_expandidos'] = len(todos)
    return res


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('conjunto', choices=['core50', 'openimages', 'cajas'])
    p.add_argument('--jerarquia', type=Path, default=AQUI / 'local/auditorias/bbox_labels_600_hierarchy.json')
    p.add_argument('manifiesto', type=Path)
    p.add_argument('--imagenes', type=int, default=60)
    p.add_argument('--semilla', type=int, default=20261205)
    p.add_argument('--salida', type=Path)
    p.add_argument('--guardar-vectores', type=Path, help='carpeta local (fuera de git) para lote1.npy y lote8.npy')
    a = p.parse_args()
    if a.guardar_vectores and LOCAL.resolve() not in a.guardar_vectores.resolve().parents:
        p.error('--guardar-vectores debe quedar dentro de local/ (fuera de git)')
    if a.conjunto == 'cajas':
        r = auditar_cajas(a.manifiesto, a.jerarquia)
    else:
        r = core50(a.manifiesto, guardar=a.guardar_vectores) if a.conjunto == 'core50' else \
            openimages(a.manifiesto, a.imagenes, a.semilla, guardar=a.guardar_vectores)
    r['manifiesto_sha256'] = hashlib.sha256(a.manifiesto.read_bytes()).hexdigest()
    texto = json.dumps(r, ensure_ascii=False, indent=1)
    if a.salida:
        a.salida.parent.mkdir(parents=True, exist_ok=True); a.salida.write_text(texto + '\n')
    print(texto)
