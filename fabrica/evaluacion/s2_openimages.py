"""Protocolo S2 · conjunto final sellado de AXIOM 3.0 sobre la partición de prueba de Open Images V7 (K2).

Selección determinista a partir de los metadatos oficiales (verificados por SHA-256), la correspondencia del
evaluador (s2/openimages-taxonomia.json) y una semilla publicada. No descarga ninguna imagen: produce

- sellado/s2-openimages.jsonl: los ImageID sellados (ningún carril puede entrenar, calibrar ni elegir con ellos);
- s2/recortes.jsonl: los recortes de evaluación (imagen, caja, clase o «desconocido»), regenerables;
- s2/seleccion.json: cabecera con hashes de las fuentes, parámetros, recuentos y hash de los recortes.

Reglas (§7.2 de la especificación):
- solo cajas humanas de la partición de prueba (Confidence 1), sin grupos ni representaciones (IsGroupOf, IsDepiction);
- recortes con lado relativo ≥ LADO_MIN y área relativa ≥ AREA_MIN;
- privacidad: se descarta un recorte si una caja sensible (personas, partes del cuerpo, matrículas) cubre ≥ 0,1 de su área;
- licencia: solo imágenes listadas como CC BY 2.0;
- conocidos: hasta N_CONOCIDOS recortes por clase de la taxonomía, como mucho uno por imagen y clase;
- desconocidos: recortes de clases hoja sin correspondencia y fuera de vehículos, armas, ropa y personas, que no
  solapen ≥ 0,1 con ninguna caja de clase conocida; hasta N_POR_DESCONOCIDA por clase y N_DESCONOCIDOS en total.

    python3 -I fabrica/evaluacion/s2_openimages.py <dir_csv> [--comprobar]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent / 'comun'))
import axiom3  # noqa: E402

FUENTES = {
    'oidv7-class-descriptions-boxable.csv': '1839e0e7e84130ae281f7f67413768601b031581c0c42e7fc17527b8e2a99aa9',
    'test-annotations-bbox.csv': 'fe22e579b9453875601576859d14ef3304058165de139c66b725e599202bd7b1',
    'test-images-with-rotation.csv': 'de55c6b8cbda32a79f4a20f28572d54e9c49d527a4006725675764074a51a36d',
    'bbox_labels_600_hierarchy.json': 'a28f06e83c8378c4285d92d768ceda7568a48cac3c02994b6c346df804e7d612',
}
URLS = {
    'oidv7-class-descriptions-boxable.csv': 'https://storage.googleapis.com/openimages/v7/oidv7-class-descriptions-boxable.csv',
    'test-annotations-bbox.csv': 'https://storage.googleapis.com/openimages/v5/test-annotations-bbox.csv',
    'test-images-with-rotation.csv': 'https://storage.googleapis.com/openimages/2018_04/test/test-images-with-rotation.csv',
    'bbox_labels_600_hierarchy.json': 'https://storage.googleapis.com/openimages/2018_04/bbox_labels_600_hierarchy.json',
}
CONJUNTO = 'openimages-v7'
SEMILLA = 20261203
N_CONOCIDOS = 40
N_POR_DESCONOCIDA = 8
N_DESCONOCIDOS = 600
LADO_MIN = 0.08
AREA_MIN = 0.01
SOLAPE_MAX = 0.1
LICENCIA = 'https://creativecommons.org/licenses/by/2.0/'


def solape(a, b) -> float:
    """Fracción del área de a cubierta por b (cajas x0, x1, y0, y1 relativas)."""
    w = max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
    h = max(0.0, min(a[3], b[3]) - max(a[2], b[2]))
    area = (a[1] - a[0]) * (a[3] - a[2])
    return w * h / area if area > 0 else 0.0


def subarbol(jerarquia: dict, mids: set[str]) -> set[str]:
    """Todos los MID descendientes (incluidos) de los MID dados."""
    out = set()

    def visitar(nodo, dentro):
        dentro = dentro or nodo['LabelName'] in mids
        if dentro:
            out.add(nodo['LabelName'])
        for hijo in nodo.get('Subcategory', []):
            visitar(hijo, dentro)
    visitar(jerarquia, False)
    return out


def hojas(jerarquia: dict) -> set[str]:
    out = set()

    def visitar(nodo):
        if not nodo.get('Subcategory'):
            out.add(nodo['LabelName'])
        for hijo in nodo.get('Subcategory', []):
            visitar(hijo)
    visitar(jerarquia)
    return out


def seleccionar(cajas: list[dict], licencias: dict[str, str], nombres: dict[str, str], jerarquia: dict,
                mapeo: dict, semilla: int = SEMILLA) -> tuple[list[dict], dict]:
    """Devuelve (recortes, recuentos). cajas: filas de test-annotations-bbox; nombres: MID → nombre visible."""
    mid = {v: k for k, v in nombres.items()}
    clase_de = {mid[n]: c for c, ns in mapeo['clases'].items() for n in ns}
    sensibles = subarbol(jerarquia, {mid[n] for n in mapeo['sensibles']['subarboles']})
    vetadas = subarbol(jerarquia, {mid[n] for n in mapeo['fuera_de_desconocidos']['subarboles']}) | sensibles
    desconocidas = (hojas(jerarquia) & set(nombres)) - set(clase_de) - vetadas
    por_imagen = defaultdict(list)
    for c in cajas:
        por_imagen[c['ImageID']].append(c)
    rec = defaultdict(int)
    candidatos = defaultdict(list)  # clave (tipo, clase) → recortes
    for imagen in sorted(por_imagen):
        filas = por_imagen[imagen]
        if licencias.get(imagen) != LICENCIA:
            rec['imagenes_sin_cc_by_2'] += 1
            continue
        caja = lambda f: (float(f['XMin']), float(f['XMax']), float(f['YMin']), float(f['YMax']))  # noqa: E731
        sens = [caja(f) for f in filas if f['LabelName'] in sensibles]
        conocidas = [caja(f) for f in filas if f['LabelName'] in clase_de]
        vistos = set()
        for f in filas:
            m = f['LabelName']
            if m not in clase_de and m not in desconocidas:
                continue
            if f['Confidence'] != '1' or f['IsGroupOf'] == '1' or f['IsDepiction'] == '1':
                rec['descartes_grupo_o_dibujo'] += 1
                continue
            b = caja(f)
            if min(b[1] - b[0], b[3] - b[2]) < LADO_MIN or (b[1] - b[0]) * (b[3] - b[2]) < AREA_MIN:
                rec['descartes_pequenos'] += 1
                continue
            if any(solape(b, s) >= SOLAPE_MAX for s in sens):
                rec['descartes_privacidad'] += 1
                continue
            if m in clase_de:
                clave = ('conocido', clase_de[m])
            else:
                if any(solape(b, k) >= SOLAPE_MAX for k in conocidas):
                    rec['descartes_desconocido_con_conocido'] += 1
                    continue
                clave = ('desconocido', nombres[m])
            if (imagen, clave) in vistos:
                continue
            vistos.add((imagen, clave))
            candidatos[clave].append({'imagen': imagen, 'caja': [round(x, 6) for x in b], 'oi': nombres[m],
                                      'clase': clave[1] if clave[0] == 'conocido' else 'desconocido'})
    rng = np.random.default_rng(semilla)
    elegidos = []
    for clave in sorted(c for c in candidatos if c[0] == 'conocido'):
        lista = candidatos[clave]
        elegidos += [lista[i] for i in sorted(rng.permutation(len(lista))[:N_CONOCIDOS])]
    reserva = []
    for clave in sorted(c for c in candidatos if c[0] == 'desconocido'):
        lista = candidatos[clave]
        reserva += [lista[i] for i in sorted(rng.permutation(len(lista))[:N_POR_DESCONOCIDA])]
    elegidos += [reserva[i] for i in sorted(rng.permutation(len(reserva))[:N_DESCONOCIDOS])]
    elegidos.sort(key=lambda r: (r['clase'], r['imagen'], r['oi'], r['caja']))
    rec['clases_conocidas'] = len({r['clase'] for r in elegidos if r['clase'] != 'desconocido'})
    rec['recortes_conocidos'] = sum(r['clase'] != 'desconocido' for r in elegidos)
    rec['recortes_desconocidos'] = sum(r['clase'] == 'desconocido' for r in elegidos)
    rec['clases_desconocidas'] = len({r['oi'] for r in elegidos if r['clase'] == 'desconocido'})
    rec['imagenes'] = len({r['imagen'] for r in elegidos})
    pocas = {c[1]: len(v) for c, v in candidatos.items() if c[0] == 'conocido' and len(v) < N_CONOCIDOS}
    rec['clases_con_menos_de_n'] = dict(sorted(pocas.items()))
    rec['clases_sin_recortes'] = sorted(set(mapeo['clases']) - {r['clase'] for r in elegidos})
    return elegidos, dict(rec)


def cargar(directorio: Path, comprobar: bool = True):
    for nombre, esperado in FUENTES.items():
        ruta = directorio / nombre
        if not ruta.exists():
            raise FileNotFoundError(f'Falta {nombre}: descárgalo de {URLS[nombre]}')
        if comprobar and axiom3.sha256_archivo(ruta) != esperado:
            raise ValueError(f'{nombre} no coincide con el SHA-256 publicado')
    nombres = {r[0]: r[1] for r in csv.reader(open(directorio / 'oidv7-class-descriptions-boxable.csv', encoding='utf-8'))}
    with open(directorio / 'test-annotations-bbox.csv', encoding='utf-8') as f:
        cajas = list(csv.DictReader(f))
    with open(directorio / 'test-images-with-rotation.csv', encoding='utf-8') as f:
        licencias = {r['ImageID']: r['License'] for r in csv.DictReader(f)}
    jerarquia = json.loads((directorio / 'bbox_labels_600_hierarchy.json').read_text(encoding='utf-8'))
    return cajas, licencias, nombres, jerarquia


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('directorio', type=Path, help='Carpeta con los cuatro archivos oficiales')
    ap.add_argument('--comprobar', action='store_true', help='Solo comprueba que la selección publicada se reproduce')
    a = ap.parse_args()
    mapeo = json.loads((AQUI / 's2' / 'openimages-taxonomia.json').read_text(encoding='utf-8'))
    recortes, recuentos = seleccionar(*cargar(a.directorio), mapeo)
    texto = ''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in recortes)
    huella = hashlib.sha256(texto.encode()).hexdigest()
    if a.comprobar:
        publicado = json.loads((AQUI / 's2' / 'seleccion.json').read_text(encoding='utf-8'))
        ok = publicado['sha256_recortes'] == huella
        print('La selección publicada se reproduce.' if ok else 'La selección NO coincide con la publicada.')
        sys.exit(0 if ok else 1)
    (AQUI / 's2' / 'recortes.jsonl').write_text(texto, encoding='utf-8')
    imagenes = sorted({r['imagen'] for r in recortes})
    (AQUI / 'sellado' / 's2-openimages.jsonl').write_text(''.join(
        json.dumps({'conjunto': CONJUNTO, 'id': i, 'motivo': 'S2 final 3.0'}) + '\n' for i in imagenes), encoding='utf-8')
    cabecera = {'protocolo': 's2-final', 'conjunto': CONJUNTO, 'particion': 'test', 'semilla': SEMILLA,
                'parametros': {'n_conocidos': N_CONOCIDOS, 'n_por_desconocida': N_POR_DESCONOCIDA,
                               'n_desconocidos': N_DESCONOCIDOS, 'lado_min': LADO_MIN, 'area_min': AREA_MIN,
                               'solape_max': SOLAPE_MAX, 'licencia': LICENCIA},
                'fuentes': {n: {'url': URLS[n], 'sha256': s} for n, s in FUENTES.items()},
                'mapeo_sha256': axiom3.sha256_archivo(AQUI / 's2' / 'openimages-taxonomia.json'),
                'sha256_recortes': huella,
                'sha256_sellado': axiom3.sha256_archivo(AQUI / 'sellado' / 's2-openimages.jsonl'),
                'recuentos': recuentos}
    (AQUI / 's2' / 'seleccion.json').write_text(json.dumps(cabecera, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(recuentos, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
