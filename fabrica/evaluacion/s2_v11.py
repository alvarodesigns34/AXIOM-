"""S2 v1.1: corrección semántica del conjunto de desconocidos de s2-final v1.0, sin usar resultados de modelos.

Defecto de v1.0 (auditoría del integrador, 2026-12-03, a raíz de la revisión estática del supervisor): en
s2_openimages.py los desconocidos son las hojas de la jerarquía que no figuran en el mapeo y no están vetadas, pero
no se excluyen los **descendientes de una clase mapeada**. Por eso «Wall clock» entra como desconocido aunque
reloj ← «Clock». Además, el mapeo de entrenamiento A4 de antigravity asigna otras subclases oficiales a clases de la
taxonomía, como «Mixer» → batidora o «Stool» → silla. Evaluar como desconocido un objeto que el entrenamiento
etiqueta como conocido sería contradictorio.

Regla de v1.1, fijada antes de evaluar ningún candidato:

- Se retira del conjunto de desconocidos todo recorte cuya clase OI sea (a) descendiente, en la jerarquía oficial,
  de una clase OI mapeada en `s2/openimages-taxonomia.json`, o (b) una clase OI asignada a una clase de la
  taxonomía en el mapeo de entrenamiento A4 (antigravity, commit ab232fb), congelado en `EXCLUIDAS_A4`.
- Esos recortes **no se reetiquetan como conocidos**. Hacerlo cambiaría el muestreo de los conocidos, que tiene un
  cupo de 40 por clase, y algunos casos son ambiguos («Studio couch» → cama, «Hamburger» → sandwich). Lo ambiguo
  queda fuera de la evaluación.
- Los conocidos no cambian. La lista sellada de imágenes tampoco cambia: toda la partición test sigue prohibida
  para entrenar.

Uso:
    python3 fabrica/evaluacion/s2_v11.py <dir_metadatos_oi>              # escribe s2/recortes-v1.1.jsonl y s2/correccion-v1.1.json
    python3 fabrica/evaluacion/s2_v11.py <dir_metadatos_oi> --comprobar  # regenera y compara con lo publicado
El directorio de metadatos debe contener oidv7-class-descriptions-boxable.csv y bbox_labels_600_hierarchy.json
(SHA-256 en s2_openimages.FUENTES).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import s2_openimages as s2  # noqa: E402

# Clases OI que el mapeo A4 (fabrica/datos/openimages-v7/taxonomia.json en ab232fb) asigna a clases de la taxonomía
# y que el mapeo del evaluador no incluye. Congeladas aquí para que v1.1 no dependa de cambios posteriores de A4.
EXCLUIDAS_A4 = {
    'Alarm clock': 'reloj', 'Digital clock': 'reloj', 'Wall clock': 'reloj', 'Bookcase': 'estanteria',
    'Boot': 'zapato', 'High heels': 'zapato', 'Sandal': 'zapato', 'Briefcase': 'bolso', 'Ceiling fan': 'ventilador',
    'Coffee table': 'mesa', 'Desk': 'mesa', 'Kitchen & dining room table': 'mesa', 'Cricket ball': 'pelota',
    'Football': 'pelota', 'Golf ball': 'pelota', 'Rugby ball': 'pelota', 'Tennis ball': 'pelota',
    'Volleyball (Ball)': 'pelota', 'Flying disc': 'frisbi', 'Mixer': 'batidora', 'Mixing bowl': 'cuenco',
    'Pitcher (Container)': 'jarra', 'Racket': 'raqueta', 'Table tennis racket': 'raqueta', 'Saucer': 'plato',
    'Stool': 'silla', 'Sunglasses': 'gafas', 'Wok': 'sarten',
}


def sha(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def corregir(dir_meta: Path) -> tuple[list[dict], dict]:
    for nombre, esperado in s2.FUENTES.items():
        ruta = dir_meta / nombre
        if ruta.exists() and sha(ruta) != esperado:
            raise ValueError(f'{nombre}: SHA-256 distinto del registrado')
    nombres = {r[0]: r[1] for r in csv.reader((dir_meta / 'oidv7-class-descriptions-boxable.csv').open(encoding='utf-8'))}
    mid = {v: k for k, v in nombres.items()}
    jerarquia = json.loads((dir_meta / 'bbox_labels_600_hierarchy.json').read_text(encoding='utf-8'))
    mapeo = json.loads((AQUI / 's2' / 'openimages-taxonomia.json').read_text(encoding='utf-8'))
    descendientes: dict[str, set[str]] = {}
    for clase, oi in mapeo['clases'].items():
        for n in oi:
            for d in s2.subarbol(jerarquia, {mid[n]}) - {mid[n]}:
                descendientes.setdefault(nombres[d], set()).add(clase)
    motivo = {}
    for n, clases in descendientes.items():
        motivo[n] = {'regla': 'descendiente_de_clase_mapeada', 'clases': sorted(clases)}
    for n, clase in EXCLUIDAS_A4.items():
        if n not in nombres.values():
            raise ValueError(f'{n} no es una clase oficial de OI V7')
        motivo.setdefault(n, {'regla': 'mapeo_entrenamiento_a4', 'clases': [clase]})
        if motivo[n]['regla'] != 'mapeo_entrenamiento_a4':
            motivo[n] = {'regla': 'ambas', 'clases': sorted(set(motivo[n]['clases']) | {clase})}

    v10 = AQUI / 's2' / 'recortes.jsonl'
    recortes = [json.loads(l) for l in v10.read_text(encoding='utf-8').splitlines() if l.strip()]
    retirados = [r for r in recortes if r['clase'] == 'desconocido' and r['oi'] in motivo]
    quedan = [r for r in recortes if not (r['clase'] == 'desconocido' and r['oi'] in motivo)]
    por_oi: dict[str, int] = {}
    for r in retirados:
        por_oi[r['oi']] = por_oi.get(r['oi'], 0) + 1
    informe = {
        'protocolo': 's2-final', 'version': '1.1', 'base': {'version': '1.0', 'recortes': 'fabrica/evaluacion/s2/recortes.jsonl',
                                                           'sha256': sha(v10), 'n': len(recortes)},
        'regla': 'Se retiran de los desconocidos los recortes cuya clase OI desciende de una clase mapeada o está asignada '
                 'a una clase de la taxonomía por el mapeo de entrenamiento A4. No se reetiquetan ni se reponen.',
        'clases_oi_excluidas_de_desconocidos': dict(sorted(motivo.items())),
        'retirados': {'n': len(retirados), 'por_clase_oi': dict(sorted(por_oi.items())),
                      'detalle': [{k: r[k] for k in ('imagen', 'oi', 'caja')} for r in retirados]},
        'recuentos': {'conocidos': sum(r['clase'] != 'desconocido' for r in quedan),
                      'desconocidos': sum(r['clase'] == 'desconocido' for r in quedan), 'total': len(quedan)},
        'sin_resultados_de_modelos': True,
    }
    return quedan, informe


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('metadatos', type=Path); p.add_argument('--comprobar', action='store_true')
    a = p.parse_args()
    quedan, informe = corregir(a.metadatos)
    texto = ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in quedan)
    salida = AQUI / 's2' / 'recortes-v1.1.jsonl'
    informe['recortes_sha256'] = hashlib.sha256(texto.encode('utf-8')).hexdigest()
    if a.comprobar:
        publicado = json.loads((AQUI / 's2' / 'correccion-v1.1.json').read_text(encoding='utf-8'))
        ok = publicado == informe and salida.read_text(encoding='utf-8') == texto
        print('v1.1 reproducida' if ok else 'v1.1 NO coincide'); sys.exit(0 if ok else 1)
    salida.write_text(texto, encoding='utf-8')
    (AQUI / 's2' / 'correccion-v1.1.json').write_text(json.dumps(informe, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'retirados': informe['retirados']['n'], **informe['recuentos']}, ensure_ascii=False))
