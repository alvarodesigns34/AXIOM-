"""Registro certificado de T1d (F2-T1d): registro T1b certificado + desconocidos T1d, K3 con huellas.

Entradas integradas:

- Registro T1b certificado: `fabrica/evaluacion/registro-t1b/` (manifiesto 2c9bcad9…, atribuciones c7d8eb12…).
- Desconocidos de antigravity (`0b38a16`, corregidos en `97ffe7f`): `fabrica/datos/t1d-desconocidos/manifiesto-t1d-desconocidos.jsonl`
  (47b3e393…, 4800 filas; corrección de recortes 97ffe7f) y `atribuciones-t1d-desconocidos.jsonl` (39923eaf…).

Exclusiones (solo ids del carril; nunca qué elemento sellado coincidió):

- `exclusiones-topes.json`: al juntar con T1b, tres clases de origen superan 25 en calibración. Se quitan los
  sobrantes de T1d de forma determinista (los últimos por id), para cumplir `docs/axiom3/plan-t1d.md` §2.1.
- `exclusiones-k3.json`: coincidencias exactas o por dHash con material sellado, si las hay.

    python3 -I fabrica/evaluacion/registro_t1d.py
"""
from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
sys.path.insert(0, str(AQUI))
import auditar_f1  # noqa: E402

T1B = AQUI / 'registro-t1b'
NUE = RAIZ / 'fabrica/datos/t1d-desconocidos'
ESPERADO = {T1B / 'manifiesto.jsonl': '2c9bcad9', T1B / 'atribuciones-t1b.jsonl': 'c7d8eb12',
            NUE / 'manifiesto-t1d-desconocidos.jsonl': '47b3e393', NUE / 'atribuciones-t1d-desconocidos.jsonl': '39923eaf'}
SALIDA = AQUI / 'registro-t1d'
ATRIB = 'atribuciones-t1d.jsonl'
DESC = auditar_f1.DESCONOCIDO


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def jsonl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]


def sobrantes(base: list[dict], nuevas: list[dict]) -> list[str]:
    """Ids de T1d que hacen superar el tope por clase de origen del rol al juntar con T1b."""
    previas = Counter((f['particion'], f['clase_origen']) for f in base if f['clase'] == DESC)
    grupos = defaultdict(list)
    for f in sorted(nuevas, key=lambda f: f['id']):
        grupos[(f['particion'], f['clase_origen'])].append(f['id'])
    fuera = []
    for (rol, origen), ids in grupos.items():
        libre = max(auditar_f1.MAX_POR_DESCONOCIDA[rol] - previas[(rol, origen)], 0)
        fuera += ids[libre:]
    return sorted(fuera)


def main() -> None:
    for p, pref in ESPERADO.items():
        if not sha(p).startswith(pref):
            sys.exit(f'{p.name}: no es la entrada certificada')
    base = jsonl(T1B / 'manifiesto.jsonl')
    nuevas = jsonl(NUE / 'manifiesto-t1d-desconocidos.jsonl')
    SALIDA.mkdir(exist_ok=True)
    topes = sobrantes(base, nuevas)
    (SALIDA / 'exclusiones-topes.json').write_text(json.dumps(
        {'fecha': '2026-12-05', 'motivo': 'tope de 25 por clase de origen en calibración y desarrollo al juntar con T1b',
         'n': len(topes), 'ids': topes}, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    k3 = SALIDA / 'exclusiones-k3.json'
    excluir = set(topes) | (set(json.loads(k3.read_text(encoding='utf-8'))['ids']) if k3.exists() else set())
    filas = base + [f for f in nuevas if f['id'] not in excluir]
    if max(Counter(f['id'] for f in filas).values()) > 1:
        sys.exit('ids repetidos entre T1b y T1d')
    for f in filas:
        if f['conjunto'] == 'openimages-v7':
            f['atribucion'] = ATRIB
    imagenes = {f['imagen'] for f in filas if f['conjunto'] == 'openimages-v7'}
    atrib = [a for a in jsonl(T1B / 'atribuciones-t1b.jsonl') + jsonl(NUE / 'atribuciones-t1d-desconocidos.jsonl')
             if a['imagen'] in imagenes]
    if len({a['imagen'] for a in atrib}) != len(atrib) or {a['imagen'] for a in atrib} != imagenes:
        sys.exit('las atribuciones no cubren exactamente las imágenes del registro')
    man = SALIDA / 'manifiesto.jsonl'
    man.write_text(''.join(json.dumps(f, ensure_ascii=False) + '\n' for f in filas), encoding='utf-8')
    informe = auditar_f1.auditar(filas, con_huellas=True)
    informe['manifiesto_sha256'] = sha(man)
    nuevas_k3 = sorted(set(informe['exclusiones']['excluir']))
    if nuevas_k3:
        if not all(i in {f['id'] for f in nuevas} for i in nuevas_k3):
            sys.exit('K3 marca filas ya certificadas de T1b: revisar a mano')
        previo = set(json.loads(k3.read_text(encoding='utf-8'))['ids']) if k3.exists() else set()
        ids = sorted(previo | set(nuevas_k3))
        k3.write_text(json.dumps({'fecha': '2026-12-05', 'n': len(ids), 'ids': ids,
                                  'capas': informe['exclusiones'].get('coincidencias_por_capa'),
                                  'nota': 'Solo ids del carril (desconocidos T1d). No se revela qué elemento sellado '
                                          'coincidió ni a qué distancia.'}, ensure_ascii=False, indent=1) + '\n',
                      encoding='utf-8')
        sys.exit(f'K3: {len(nuevas_k3)} coincidencias nuevas guardadas en exclusiones-k3.json; vuelve a ejecutar')
    if not informe['ok']:
        sys.exit('K3 con huellas no está en verde: ' + json.dumps(informe['errores'], ensure_ascii=False))
    (SALIDA / 'auditoria.json').write_text(json.dumps(informe, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    (SALIDA / ATRIB).write_text(''.join(json.dumps(a, ensure_ascii=False) + '\n' for a in atrib), encoding='utf-8')
    print(json.dumps({'filas': len(filas), 'excluidas_topes': len(topes),
                      'excluidas_k3': len(excluir) - len(topes), 'por_rol': informe['por_rol'],
                      'imagenes_openimages': len(imagenes),
                      'digests': {n: sha(SALIDA / n) for n in ('manifiesto.jsonl', 'auditoria.json', ATRIB)}},
                     ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
