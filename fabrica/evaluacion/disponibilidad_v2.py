"""F1-K3: disponibilidad por rol y clase con las particiones v2.0 exactas, solo con metadatos oficiales.

Recalcula, de forma independiente del carril, cuántas instancias admite cada (rol, clase) de Open Images V7 train y
validation (nunca test), aplicando en este orden:

1. Imagen: licencia CC BY 2.0, Author y AuthorProfileURL no vacíos (atribución), Rotation = 0.
2. Rol: `particiones_f1.rol(clave_autor, subset, autores_s2)`; se quedan los cuatro roles (fuera «sin_uso» y
   «excluida_autor_s2»).
3. Caja: clase de la taxonomía, Confidence = 1, `particiones_f1.admite_caja` (IsGroupOf = 0 e IsDepiction = 0, y
   Source = xclick en evaluación), lado ≥ 0,08 y área ≥ 0,01.
4. Privacidad A5 con `fabrica/datos/privacidad.py` (integrado y auditado en A3.2): una caja sensible inválida descarta
   la imagen; cara, cabeza y matrícula descartan ante cualquier intersección; el resto del subárbol humano, con
   solape ≥ 0,1.
5. Una instancia por imagen y clase, y `particiones_f1.seleccionar` (topes por autor y clase y por clase).

Solo publica recuentos agregados por rol y clase: ni URL de autores ni ImageID.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
sys.path.insert(0, str(AQUI)); sys.path.insert(0, str(RAIZ / 'fabrica' / 'comun')); sys.path.insert(0, str(RAIZ / 'fabrica' / 'datos'))
import particiones_f1 as part  # noqa: E402
import privacidad  # noqa: E402  (fabrica/datos/privacidad.py, integrado)
import red_segura as red  # noqa: E402

GCS = 'https://storage.googleapis.com/openimages'
URLS = {
    'clases': f'{GCS}/v7/oidv7-class-descriptions-boxable.csv',
    'jerarquia': f'{GCS}/2018_04/bbox_labels_600_hierarchy.json',
    'train_imagenes': f'{GCS}/2018_04/train/train-images-boxable-with-rotation.csv',
    'train_cajas': f'{GCS}/v6/oidv6-train-annotations-bbox.csv',
    'validation_imagenes': f'{GCS}/2018_04/validation/validation-images-with-rotation.csv',
    'validation_cajas': f'{GCS}/v5/validation-annotations-bbox.csv',
}
LICENCIA = 'https://creativecommons.org/licenses/by/2.0/'
LADO_MIN, AREA_MIN = 0.08, 0.01
TAXONOMIA = RAIZ / 'fabrica' / 'datos' / 'openimages-v7' / 'taxonomia.json'


class Rangos(io.RawIOBase):
    """Lectura secuencial de un archivo remoto por rangos (sin guardarlo en disco) con SHA-256 de lo leído."""

    def __init__(self, cliente, url: str, bloque: int = 32 * 1024 * 1024):
        self.c, self.url, self.bloque, self.pos, self.buf = cliente, url, bloque, 0, b''
        self.h = hashlib.sha256(); self.fin = False
        self.tam = cliente.longitud(url)

    def readable(self):
        return True

    def readinto(self, b):
        if not self.buf and not self.fin:
            if self.pos >= self.tam:
                self.fin = True
                return 0
            self.buf = self.c.obtener(self.url, (self.pos, min(self.pos + self.bloque, self.tam) - 1))
            self.pos += len(self.buf); self.h.update(self.buf)
        n = min(len(b), len(self.buf))
        b[:n] = self.buf[:n]; self.buf = self.buf[n:]
        return n


def filas_csv(cliente, url: str):
    raw = Rangos(cliente, url)
    texto = io.TextIOWrapper(io.BufferedReader(raw, 1 << 20), encoding='utf-8', newline='')
    lector = csv.reader(texto)
    cab = next(lector)
    yield {n: i for i, n in enumerate(cab)}
    yield from lector
    yield {'sha256': raw.h.hexdigest(), 'bytes': raw.pos}


def rotacion_cero(v: str) -> bool:
    v = v.strip()
    try:
        return v != '' and float(v) == 0.0
    except ValueError:
        return False


def expandir(jerarquia: dict, raices: set[str]) -> set[str]:
    out = set(raices)

    def rec(n, dentro):
        dentro = dentro or n.get('LabelName') in raices
        if dentro:
            out.add(n['LabelName'])
        for h in n.get('Subcategory', []):
            rec(h, dentro)
    rec(jerarquia, False)
    return out


def calcular(max_bytes: int = 3_200_000_000) -> dict:
    t0, c0 = time.time(), time.process_time()
    hosts, tope = red.limites_fase('F1')
    cliente = red.Cliente({'storage.googleapis.com'} & hosts, max_total=max_bytes, max_respuesta=33 * 1024 * 1024,
                          tope_fase=tope)
    tax = json.loads(TAXONOMIA.read_text(encoding='utf-8'))
    mid_a_clase = {e['mid']: c for c, lista in tax['clases_detalle'].items() for e in lista}
    jer = json.loads(cliente.obtener(URLS['jerarquia']))
    sm = tax['sensibles']['mids']
    tipo_de = {}
    for nombre, tipo in (('Vehicle registration plate', 'matricula'), ('Human face', 'rostro'), ('Human head', 'cabeza')):
        for m in expandir(jer, {sm[nombre]}):
            tipo_de.setdefault(m, tipo)
    for m in expandir(jer, set(sm.values())):
        tipo_de.setdefault(m, 'persona')
    excl_s2 = part.autores_s2()
    activas = set(mid_a_clase.values())
    evidencia = {}

    # 1-2. Imágenes válidas y su rol
    imagenes: dict[str, tuple[str, str]] = {}
    est_img = Counter()
    rol_cache: dict[tuple[str, str], str] = {}
    for subset in ('train', 'validation'):
        it = filas_csv(cliente, URLS[f'{subset}_imagenes'])
        idx = next(it)
        for fila in it:
            if isinstance(fila, dict):
                evidencia[f'{subset}_imagenes'] = fila; break
            est_img[f'{subset}_filas'] += 1
            if fila[idx['License']].strip() != LICENCIA:
                est_img[f'{subset}_licencia'] += 1; continue
            autor, perfil = fila[idx['Author']].strip(), fila[idx['AuthorProfileURL']].strip()
            if not autor or not perfil:
                est_img[f'{subset}_sin_autor'] += 1; continue
            if not rotacion_cero(fila[idx['Rotation']]):
                est_img[f'{subset}_rotacion'] += 1; continue
            img = fila[idx['ImageID']].strip()
            clave = part.clave_autor(img, perfil)
            k = (clave, subset)
            if k not in rol_cache:
                rol_cache[k] = part.rol(clave, subset, excl_s2)
            r = rol_cache[k]
            est_img[f'{subset}_{r}'] += 1
            if r in part.LIMITES:
                imagenes[img] = (r, clave)

    # 3-5. Cajas, privacidad e instancias por (rol, clase)
    candidatos: dict[tuple[str, str], list[dict]] = defaultdict(list)
    est_cajas = Counter()
    reg = privacidad.RegistroDescartes() if hasattr(privacidad, 'RegistroDescartes') else None
    for subset in ('train', 'validation'):
        it = filas_csv(cliente, URLS[f'{subset}_cajas'])
        idx = next(it)
        actual, obj, sens, invalida = None, [], [], False

        def cerrar():
            if actual is None or not obj or invalida:
                if invalida and obj:
                    est_cajas['imagen_caja_sensible_invalida'] += 1
                return
            r, clave = imagenes[actual]
            clases = set()
            for clase, caja in obj:
                res = privacidad.evaluar_recorte(caja, sens, clase=clase, registro=reg, clases_activas=activas,
                                                 clases_excluidas=set())
                if res['descartada']:
                    est_cajas['privacidad:' + str(res.get('motivo', '')).split(':')[0]] += 1
                    continue
                clases.add(clase)
            for clase in clases:
                candidatos[(r, clase)].append({'imagen': actual, 'clave_autor': clave})
        for fila in it:
            if isinstance(fila, dict):
                evidencia[f'{subset}_cajas'] = fila; break
            img = fila[idx['ImageID']]
            if img != actual:
                cerrar()
                actual, obj, sens, invalida = (img if img in imagenes else None), [], [], False
            if actual is None:
                continue
            mid = fila[idx['LabelName']]
            if mid not in mid_a_clase and mid not in tipo_de:
                continue
            try:
                x0, x1, y0, y1 = (float(fila[idx[k]]) for k in ('XMin', 'XMax', 'YMin', 'YMax'))
                ok = 0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0
            except ValueError:
                ok = False
            if mid in tipo_de:
                if not ok:
                    invalida = True
                else:
                    try:
                        sens.append(privacidad.CajaSensible((x0, y0, x1 - x0, y1 - y0), tipo=tipo_de[mid]))
                    except ValueError:
                        invalida = True
                if mid not in mid_a_clase:
                    continue
            r = imagenes[actual][0]
            f = {'Source': fila[idx['Source']], 'IsGroupOf': fila[idx['IsGroupOf']], 'IsDepiction': fila[idx['IsDepiction']]}
            if fila[idx['Confidence']] != '1':
                est_cajas['confianza'] += 1; continue
            if not part.admite_caja(f, r):
                est_cajas['grupo_dibujo_o_fuente'] += 1; continue
            if not ok:
                est_cajas['coordenadas'] += 1; continue
            w, h = x1 - x0, y1 - y0
            if min(w, h) < LADO_MIN or w * h < AREA_MIN:
                est_cajas['pequena'] += 1; continue
            obj.append((mid_a_clase[mid], (x0, y0, w, h)))
        cerrar()

    por_clase: dict[str, dict] = defaultdict(dict)
    for (r, clase), cand in candidatos.items():
        por_clase[clase][r] = len(part.seleccionar(cand, r))
        por_clase[clase][f'{r}_disponibles'] = len(cand)
    clases = sorted(activas)
    tabla = {c: {r: por_clase[c].get(r, 0) for r in part.LIMITES} for c in clases}
    cumple4 = [c for c in clases if tabla[c]['entrenamiento'] >= 200 and tabla[c]['desarrollo'] >= 30]
    piloto100 = [c for c in clases if tabla[c]['piloto_maestros'] >= 100]
    return {
        'particiones_version': part.VERSION, 'implementacion_sha256': hashlib.sha256(Path(part.__file__).read_bytes()).hexdigest(),
        'clases_taxonomia_mapeadas': len(clases),
        'por_clase_seleccionadas': tabla,
        'por_clase_disponibles_antes_de_topes': {c: {r: por_clase[c].get(f'{r}_disponibles', 0) for r in part.LIMITES} for c in clases},
        'A_F1_4': {'regla': '≥ 200 entrenamiento y ≥ 30 desarrollo (instancias = imágenes distintas)',
                   'clases_que_cumplen': len(cumple4), 'clases': cumple4, 'cumple': len(cumple4) >= 50},
        'A_F1_5_viabilidad': {'regla': '≥ 100 en piloto_maestros', 'clases': len(piloto100), 'lista': piloto100},
        'calibracion_ge_30': sum(tabla[c]['calibracion'] >= 30 for c in clases),
        'imagenes': dict(est_img), 'cajas_descartes': dict(est_cajas),
        'privacidad_descartes': reg.resumen() if reg is not None else None,
        'evidencia_metadatos': evidencia, 'bytes_red': cliente.total,
        'cpu_s': round(time.process_time() - c0, 1), 'reloj_s': round(time.time() - t0, 1),
    }


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--salida', type=Path, default=AQUI / 'disponibilidad-v2.json')
    a = p.parse_args()
    r = calcular()
    a.salida.write_text(json.dumps(r, ensure_ascii=False, indent=1) + '\n')
    print(json.dumps({k: r[k] for k in ('A_F1_4', 'A_F1_5_viabilidad', 'calibracion_ge_30', 'bytes_red', 'cpu_s')},
                     ensure_ascii=False)[:3000])
