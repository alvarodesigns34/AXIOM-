"""Relaciones espaciales por geometría de cajas frente a las relaciones visuales anotadas de Open Images V7 (validación).

Clases: encima_de (on), contiene (contain), dentro_de (inside_of), debajo_de (under) y otra (resto de relaciones entre
objetos). Se excluyen los pares con personas. Mitad A (sha256 del id par) para ajustar umbrales, mitad B para informar.
Uso: python3 -I evaluar.py <validation-annotations-vrd.csv> <class-descriptions-boxable.csv> <salida.json>
"""
import csv, hashlib, json, sys, itertools, random

vrd, clases, salida = sys.argv[1:4]
nombres = {r[0]: r[1] for r in csv.reader(open(clases))}
humano = lambda m: nombres.get(m, '') in ('Person', 'Man', 'Woman', 'Boy', 'Girl') or nombres.get(m, '').startswith('Human ')
mapa = {'on': 'encima_de', 'contain': 'contiene', 'inside_of': 'dentro_de', 'under': 'debajo_de'}
filas = []
for r in csv.DictReader(open(vrd)):
    if r['RelationshipLabel'] == 'is' or humano(r['LabelName1']) or humano(r['LabelName2']):
        continue
    a = [float(r[k]) for k in ('XMin1', 'YMin1', 'XMax1', 'YMax1')]
    b = [float(r[k]) for k in ('XMin2', 'YMin2', 'XMax2', 'YMax2')]
    mitad = 'A' if int(hashlib.sha256(r['ImageID'].encode()).hexdigest(), 16) % 2 == 0 else 'B'
    filas.append({'id': r['ImageID'], 'a': a, 'b': b, 'y': mapa.get(r['RelationshipLabel'], 'otra'), 'mitad': mitad,
                  'pareja': nombres.get(r['LabelName1'], '?') + ' / ' + nombres.get(r['LabelName2'], '?')})


def area(x): return max(0, x[2] - x[0]) * max(0, x[3] - x[1])
def inter(x, y): return area([max(x[0], y[0]), max(x[1], y[1]), min(x[2], y[2]), min(x[3], y[3])])


CONTENEDOR = {'Flowerpot', 'Coffee cup', 'Wine glass', 'Mug', 'Bowl', 'Vase', 'Box', 'Bottle', 'Jug', 'Car', 'Bus', 'Van', 'Truck',
              'Basket', 'Handbag', 'Backpack', 'Suitcase', 'Drinking straw', 'Glass', 'Cocktail shaker', 'Kettle', 'Teapot', 'Pitcher (Container)',
              'Golf cart', 'Taxi', 'Boat', 'Aquarium', 'Bathtub', 'Sink', 'Refrigerator', 'Oven', 'Waste container', 'Shopping cart', 'Bucket'}
SUPERFICIE = {'Table', 'Desk', 'Coffee table', 'Kitchen & dining room table', 'Cake', 'Plate', 'Platter', 'Bed', 'Shelf', 'Bench',
              'Couch', 'Tray', 'Countertop', 'Cutting board', 'Pizza', 'Chair', 'Sofa bed', 'Stool', 'Bookcase', 'Cabinetry', 'Bicycle', 'Horse'}


def predecir(a, b, p, na='', nb=''):
    """Misma lógica que src/perception/relations.ts (relationBetween): geometría + tipo de objeto."""
    aa, ab, i = area(a), area(b), inter(a, b)
    if aa <= 0 or ab <= 0: return 'otra'
    if p.get('semantica'):
        if i / aa >= p['dentro'] and aa <= p['ratio'] * ab:
            if nb in CONTENEDOR: return 'dentro_de'
            if nb in SUPERFICIE and (a[1] + a[3]) / 2 <= b[1] + p['alto'] * (b[3] - b[1]): return 'encima_de'
            return 'otra'
        if i / ab >= p['dentro'] and ab <= p['ratio'] * aa:
            return 'contiene' if na in CONTENEDOR else 'otra'
    else:
        if i / aa >= p['dentro'] and aa <= p['ratio'] * ab: return 'dentro_de'
        if i / ab >= p['dentro'] and ab <= p['ratio'] * aa: return 'contiene'
    solape_x = max(0, min(a[2], b[2]) - max(a[0], b[0])) / max(1e-6, min(a[2] - a[0], b[2] - b[0]))
    hb, ha = b[3] - b[1], a[3] - a[1]
    if solape_x >= p['solape'] and (a[1] + a[3]) / 2 < (b[1] + b[3]) / 2 and b[1] - p['hueco'] * hb <= a[3] <= b[1] + p['penetra'] * hb:
        return 'encima_de'
    if solape_x >= p['solape'] and (a[1] + a[3]) / 2 > (b[1] + b[3]) / 2 and a[1] - p['hueco'] * ha <= b[3] <= a[1] + p['penetra'] * ha:
        return 'debajo_de'
    return 'otra'


def metricas(datos, p):
    clases_ = ['encima_de', 'contiene', 'dentro_de', 'debajo_de', 'otra']
    conf = {y: {z: 0 for z in clases_} for y in clases_}
    for f in datos: conf[f['y']][predecir(f['a'], f['b'], p, *f['pareja'].split(' / '))] += 1
    out = {}
    for c in clases_[:-1]:
        tp = conf[c][c]; fp = sum(conf[y][c] for y in clases_ if y != c); fn = sum(conf[c][z] for z in clases_ if z != c)
        prec = tp / (tp + fp) if tp + fp else None; rec = tp / (tp + fn) if tp + fn else None
        f1 = 2 * prec * rec / (prec + rec) if prec and rec else 0.0
        out[c] = {'n': tp + fn, 'precision': prec and round(prec, 3), 'recall': rec and round(rec, 3), 'f1': round(f1, 3)}
    return out, conf


def boot(datos, p, clase, n=500):
    rnd = random.Random(7); vals = []
    for _ in range(n):
        m, _ = metricas([datos[rnd.randrange(len(datos))] for _ in datos], p)
        if m[clase]['precision'] is not None: vals.append(m[clase]['precision'])
    vals.sort()
    return [round(vals[int(len(vals) * .025)], 3), round(vals[int(len(vals) * .975)], 3)] if vals else None


A = [f for f in filas if f['mitad'] == 'A']; B = [f for f in filas if f['mitad'] == 'B']
def ajustar(semantica):
  mejor, puntos = None, -1
  for dentro, ratio, solape, hueco, penetra, alto in itertools.product([0.8, 0.9, 0.95], [0.5, 0.7], [0.3, 0.5, 0.7], [0.05, 0.15], [0.3, 0.5, 0.7], [0.5, 0.7] if semantica else [0.5]):
    p = dict(dentro=dentro, ratio=ratio, solape=solape, hueco=hueco, penetra=penetra, alto=alto, semantica=semantica)
    m, _ = metricas(A, p)
    s = m['encima_de']['f1'] + m['contiene']['f1'] + m['dentro_de']['f1']
    if s > puntos: mejor, puntos = p, s
  return mejor
base = ajustar(False)
mejor = ajustar(True)
mB, confB = metricas(B, mejor)
mBase, _ = metricas(B, base)
res = {'banco': f'Open Images V7 validación, relaciones visuales sin personas: {len(A)} pares para ajustar (A), {len(B)} para informar (B)',
       'parametros_elegidos_en_A': mejor, 'resultados_B': mB, 'solo_geometria_B': mBase, 'ic95_precision_B': {c: boot(B, mejor, c) for c in ('encima_de', 'contiene', 'dentro_de')},
       'confusion_B': confB, 'nota': 'Solo geometría 2D de cajas verdaderas; con cajas del detector el resultado será peor. «otra» agrupa relaciones no espaciales (at, hang, plays…).'}
json.dump(res, open(salida, 'w'), ensure_ascii=False, indent=1)
print(json.dumps({k: res[k] for k in ('parametros_elegidos_en_A', 'resultados_B', 'solo_geometria_B', 'ic95_precision_B')}, ensure_ascii=False))
