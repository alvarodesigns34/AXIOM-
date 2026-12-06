"""F1-K3: auditoría de los manifiestos y paquetes de F1-D1 a D4 frente a los contratos.

Contratos: `coordinacion/contratos/fila-f1.schema.json` y `particiones-f1.json` (implementación en
`fabrica/comun/particiones_f1.py`). Complementa a `auditar.py`, que reproduce la receta en un entorno limpio, y a
`paridad_paquete.py`, que regenera los vectores.

Qué comprueba, sin red y sin ver imágenes:

- cada fila frente al contrato (campos, enumeraciones, privacidad y licencias);
- particiones: la cubeta y el rol se recalculan desde `grupo`; fuente compatible con el rol; ningún autor de S2;
  CORe50 sin sesiones selladas y con su reparto por sesiones;
- etiquetas humanas `xclick` (o CORe50) en calibración, desarrollo y piloto;
- topes por clase y por autor y clase, y una instancia por imagen y clase;
- cero solapes de imagen, instancia física, grupo o SHA-256 entre roles;
- A-F1-4: clases con ≥ 200 instancias independientes de entrenamiento y ≥ 30 de desarrollo (sin el panel
  diagnóstico de CORe50, que comparte objetos con el ajuste);
- con las huellas privadas del evaluador, las exclusiones frente a S1 sellado, S2 y S3 (solo ids del carril);
- F1-D4: Wilson LI ≥ 0,90 y n ≥ 100 por clase, recalculados con los recuentos del informe.

    python3 -I auditar_f1.py <manifiesto.jsonl> [--piloto informe.json] [--sin-huellas]

Escribe el informe en `local/auditorias/f1-<sha12 del manifiesto>.json` y devuelve 1 si algo falla.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
sys.path.insert(0, str(AQUI)); sys.path.insert(0, str(RAIZ / 'fabrica' / 'comun'))
import particiones_f1 as part  # noqa: E402

CONTRATO = json.loads((RAIZ / 'coordinacion/contratos/fila-f1.schema.json').read_text(encoding='utf-8'))
CLASES = {c['id'] for c in json.loads((RAIZ / 'coordinacion/taxonomia/objetos.json').read_text(encoding='utf-8'))['clases']}
CORE50_ROL = {s: r for r, ss in (('entrenamiento', (1, 2, 4, 5, 6)), ('calibracion', (8,)), ('desarrollo', (9,))) for s in ss}
CORE50_SELLADAS = {3, 7, 10, 11}
MIN_ENTRENAMIENTO, MIN_DESARROLLO, MIN_CLASES = 200, 30, 50
DESCONOCIDO = 'desconocido'
# Desde T1d (docs/axiom3/plan-t1d.md §2.1): topes propios de los desconocidos, por clase de origen y en total por rol.
MAX_POR_DESCONOCIDA = {'entrenamiento': 50, 'calibracion': 25, 'desarrollo': 25}
MAX_DESCONOCIDOS_ROL = {'entrenamiento': 4000, 'calibracion': 900, 'desarrollo': 900}


def wilson_li(k: int, n: int, z: float = 1.959963984540054) -> float:
    if n == 0:
        return 0.0
    p = k / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - r) / (1 + z * z / n)


def fila(f: dict) -> list[str]:
    """Errores de una fila frente a fila-f1.schema.json (comprobación propia, sin dependencias)."""
    e, props = [], CONTRATO['properties']
    for k in CONTRATO['required']:
        if k not in f:
            e.append(f'falta {k}')
    for k in f:
        if k not in props:
            e.append(f'campo no admitido {k}')
    for k, v in f.items():
        d = props.get(k, {})
        if 'enum' in d and v not in d['enum']:
            e.append(f'{k}={v!r} fuera de {d["enum"]}')
        if 'const' in d and v != d['const']:
            e.append(f'{k}={v!r} debe ser {d["const"]!r}')
        if 'pattern' in d and not (isinstance(v, str) and re.fullmatch(d['pattern'], v)):
            e.append(f'{k} no cumple su patrón')
    caja = f.get('caja')
    if not (isinstance(caja, list) and len(caja) == 4 and all(0 <= x <= 1 for x in caja) and caja[0] < caja[1] and caja[2] < caja[3]):
        e.append('caja inválida')
    pv = f.get('privacidad') or {}
    if pv.get('apta') is not True or pv.get('interseccion_sensible') != 0 or not (0 <= pv.get('solape_persona', 1) < 0.1):
        e.append('privacidad no apta')
    if f.get('clase') == DESCONOCIDO:
        # Desde T1d (plan 0.7.0) también en entrenamiento, como negativos del lineal; nunca como clase.
        # T2-X: también en la partición de búsqueda (campo piloto_maestros).
        if f.get('conjunto') != 'openimages-v7' or f.get('particion') not in ('entrenamiento', 'calibracion', 'desarrollo', 'piloto_maestros'):
            e.append('desconocido solo en Open Images')
        if not f.get('clase_origen'):
            e.append('desconocido sin clase_origen')
    elif f.get('clase') not in CLASES:
        e.append(f'clase {f.get("clase")!r} fuera de la taxonomía')
    oi = f.get('conjunto') == 'openimages-v7'
    if oi != (f.get('licencia') == 'https://creativecommons.org/licenses/by/2.0/'):
        e.append('licencia incompatible con el conjunto')
    if oi != str(f.get('fuente', '')).startswith('openimages'):
        e.append('fuente incompatible con el conjunto')
    return e


def particion(f: dict, excluidos: set[str]) -> list[str]:
    e, rol = [], f.get('particion')
    if f.get('conjunto') == 'openimages-v7':
        g = f.get('grupo', '')
        resumen = g[len('autor:'):] if g.startswith('autor:') else ''
        if resumen in excluidos:
            e.append('autor de S2')
        subset = 'train' if f.get('fuente') == 'openimages-v7-train' else 'validation'
        b = part.cubeta_de_resumen(resumen)
        esperado = part.rol_de_cubeta(b, subset)
        if f.get('cubeta') not in (None, b):
            e.append(f'cubeta declarada {f.get("cubeta")} ≠ {b}')
        if rol != esperado:
            e.append(f'rol {rol} ≠ {esperado} (cubeta {b}, {subset})')
        if f.get('instancia_fisica') != f'oi:{str(f.get("imagen", "")).lower()}':
            e.append('instancia_fisica no es la imagen')
        if rol in part.ROLES_EVALUACION and f.get('origen_etiqueta') != 'humana-xclick':
            e.append('etiqueta no humana (xclick) en un rol de evaluación')
    else:
        s = f.get('sesion')
        if s in CORE50_SELLADAS:
            e.append(f'sesión sellada {s}')
        elif CORE50_ROL.get(s) != rol:
            e.append(f'CORe50 s{s} no corresponde a {rol}')
        if f.get('grupo') != f'core50:o{f.get("objeto")}' or f.get('instancia_fisica') != f.get('grupo'):
            e.append('grupo o instancia de CORe50 no es el objeto')
        if rol in part.ROLES_EVALUACION and f.get('origen_etiqueta') != 'humana-core50':
            e.append('etiqueta no humana en un rol de evaluación')
        if 'uso' in f and f['uso'] != uso_de(f):
            e.append(f'CORe50 en {rol} solo admite uso={uso_de(f)}')
    return e


def uso_de(f: dict) -> str | None:
    """«uso» es opcional en fila-f1/1 (cambio compatible): si falta, se deriva del rol. En CORe50 solo el entrenamiento
    es ajuste; calibración y desarrollo son panel diagnóstico (grupos repetidos, nunca selector independiente)."""
    if f.get('conjunto') != 'core50':
        return f.get('uso')
    return 'ajuste' if f.get('particion') == 'entrenamiento' else 'panel_diagnostico'


def topes_y_solapes(filas: list[dict]) -> dict:
    out = {'topes': [], 'solapes': {}}
    por = defaultdict(list)
    for f in filas:
        if f.get('conjunto') == 'openimages-v7':
            por[(f['particion'], f['clase'])].append(f)
    for (rol, clase), fs in sorted(por.items()):
        lim = part.LIMITES[rol]
        tope = MAX_DESCONOCIDOS_ROL[rol] if clase == DESCONOCIDO else lim['por_clase']
        if len(fs) > tope:
            out['topes'].append(f'{rol}/{clase}: {len(fs)} > {tope}')
        autores = Counter(f['grupo'] for f in fs)
        if autores and max(autores.values()) > lim['por_autor_y_clase']:
            out['topes'].append(f'{rol}/{clase}: {max(autores.values())} por autor > {lim["por_autor_y_clase"]}')
        if clase == DESCONOCIDO:
            origen = Counter(f.get('clase_origen') for f in fs)
            if max(origen.values()) > MAX_POR_DESCONOCIDA[rol]:
                out['topes'].append(f'{rol}/desconocido: más de {MAX_POR_DESCONOCIDA[rol]} de una misma clase de origen')
        imgs = Counter(f['instancia_fisica'] for f in fs)
        if imgs and max(imgs.values()) > 1:
            out['topes'].append(f'{rol}/{clase}: varias instancias de la misma imagen')
    # Solapes entre roles. En CORe50 el mismo objeto aparece en ajuste, calibración y desarrollo por diseño (otras
    # sesiones), así que grupo e instancia solo cuentan para Open Images; el SHA-256 cuenta siempre.
    for campo in ('imagen', 'grupo', 'sha256'):
        roles = defaultdict(set)
        for f in filas:
            if f.get(campo) and (campo == 'sha256' or f.get('conjunto') == 'openimages-v7'):
                roles[f[campo]].add(f['particion'])
        out['solapes'][campo] = sum(1 for r in roles.values() if len(r) > 1)
    return out


def volumen(filas: list[dict]) -> dict:
    """A-F1-4 con instancias físicas independientes (imagen en Open Images, objeto en CORe50)."""
    ent, dev = defaultdict(set), defaultdict(set)
    for f in filas:
        if uso_de(f) == 'panel_diagnostico':
            continue                    # el panel de CORe50 no es evaluación independiente
        destino = {'entrenamiento': ent, 'desarrollo': dev}.get(f.get('particion'))
        if destino is not None:
            destino[f['clase']].add(f['instancia_fisica'])
    clases = sorted(c for c in CLASES if len(ent.get(c, ())) >= MIN_ENTRENAMIENTO and len(dev.get(c, ())) >= MIN_DESARROLLO)
    return {'clases_que_cumplen': len(clases), 'minimo': MIN_CLASES, 'cumple_A_F1_4': len(clases) >= MIN_CLASES,
            'por_clase': {c: {'entrenamiento': len(ent.get(c, ())), 'desarrollo': len(dev.get(c, ()))} for c in sorted(CLASES)
                          if c in ent or c in dev}}


def piloto(informe: dict) -> dict:
    """Informe de F1-D4: {"clases": {clase: {"aceptadas": n, "correctas": k}}, "umbral_congelado": {"sha256", "commit"}}."""
    out = {}
    for c, d in sorted(informe.get('clases', {}).items()):
        n, k = int(d['aceptadas']), int(d['correctas'])
        li = wilson_li(k, n)
        out[c] = {'n': n, 'k': k, 'wilson_li': round(li, 4), 'pasa': n >= 100 and li >= 0.90}
    return {'clases': out, 'pasan': sorted(c for c, d in out.items() if d['pasa']),
            'umbral_congelado': bool(informe.get('umbral_congelado', {}).get('commit'))}


def auditar(filas: list[dict], excluidos: set[str] | None = None, con_huellas: bool = True, informe_piloto: dict | None = None) -> dict:
    excluidos = part.autores_s2() if excluidos is None else excluidos
    errores = {}
    ids = Counter(f.get('id') for f in filas)
    if ids and max(ids.values()) > 1:
        errores['ids_repetidos'] = sorted(i for i, n in ids.items() if n > 1)[:20]
    malas = defaultdict(list)
    conformes = []
    for f in filas:
        de_contrato = fila(f)
        for e in de_contrato + (particion(f, excluidos) if not de_contrato else []):
            malas[e].append(f.get('id'))
        if not de_contrato:
            conformes.append(f)
    if malas:
        errores['filas'] = {e: {'n': len(v), 'ejemplos': v[:5]} for e, v in sorted(malas.items())}
    # Las comprobaciones agregadas solo usan filas que cumplen el contrato; las demás ya son un error.
    ts = topes_y_solapes(conformes)
    if ts['topes']:
        errores['topes'] = ts['topes'][:50]
    if any(ts['solapes'].values()):
        errores['solapes_entre_roles'] = ts['solapes']
    r = {'filas': len(filas), 'filas_conformes_al_contrato': len(conformes),
         'por_rol': dict(Counter(f.get('particion') for f in filas)), 'solapes_entre_roles': ts['solapes'],
         'volumen': volumen(conformes), 'errores': errores}
    if con_huellas:
        import huellas_k5
        r['exclusiones'] = huellas_k5.excluir(filas)
        if r['exclusiones']['excluir']:
            errores['coinciden_con_lo_sellado'] = len(r['exclusiones']['excluir'])
    if informe_piloto is not None:
        r['piloto'] = piloto(informe_piloto)
        if not r['piloto']['umbral_congelado']:
            errores['piloto'] = 'el umbral del maestro no está congelado en un commit anterior al piloto'
    r['ok'] = not errores
    return r


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('manifiesto', type=Path); p.add_argument('--piloto', type=Path)
    p.add_argument('--sin-huellas', action='store_true', help='sin las huellas privadas (p. ej., en la CI)')
    a = p.parse_args()
    datos = a.manifiesto.read_bytes()
    filas = [json.loads(l) for l in datos.decode('utf-8').splitlines() if l.strip()]
    inf = json.loads(a.piloto.read_text(encoding='utf-8')) if a.piloto else None
    r = auditar(filas, con_huellas=not a.sin_huellas, informe_piloto=inf)
    r['manifiesto_sha256'] = hashlib.sha256(datos).hexdigest()
    destino = AQUI / 'local' / 'auditorias' / f'f1-{r["manifiesto_sha256"][:12]}.json'
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'ok': r['ok'], 'filas': r['filas'], 'por_rol': r['por_rol'], 'A_F1_4': r['volumen']['clases_que_cumplen'],
                      'errores': list(r['errores']), 'informe': str(destino)}, ensure_ascii=False))
    raise SystemExit(0 if r['ok'] else 1)
