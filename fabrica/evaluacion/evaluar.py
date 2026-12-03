"""Evaluador independiente de AXIOM 3.0 (carril claude).

    python3 -I fabrica/evaluacion/evaluar.py --modelo <id@version> --protocolo s1-core50-k5 \
        --imagenes <dir CORe50> (--artefacto <onnx> | --vectores <dir con original.json y espejo.json>) \
        [--referencia <id@version>] [--publicar <id-resultado>]

1. Obtiene los vectores: los recalcula desde el artefacto (SHA-256 comprobado contra la ficha) o, si se pasan,
   comprueba que sus paquetes declaran el espacio de la ficha.
2. Ejecuta el protocolo y guarda el resultado de cada elemento en fabrica/evaluacion/local/ (fuera de git).
3. Con --referencia, compara de forma EMPAREJADA con el resultado guardado de la referencia (bootstrap por grupos).
4. Con --publicar, escribe coordinacion/registro/resultados/<id>.json (contrato resultado) y, si el protocolo es
   sellado, anota la consulta en consultas.jsonl tras comprobar el racionamiento.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import platform
import subprocess
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI)); sys.path.insert(0, str(AQUI.parent / 'comun'))
import axiom3  # noqa: E402
import estadistica as est  # noqa: E402
import s1  # noqa: E402
import vectorizar  # noqa: E402

LOCAL = AQUI / 'local'
CONSULTAS = AQUI / 'consultas.jsonl'


def protocolo(nombre: str) -> dict:
    p = json.loads((AQUI / 'protocolos.json').read_text(encoding='utf-8'))['protocolos'][nombre]
    if p['tipo'] == 'pendiente':
        raise SystemExit(f'El protocolo {nombre} no está disponible: {p["estado"]}')
    return p


def cache(modelo: str) -> Path:
    return LOCAL / modelo.replace('@', '_')


def vectores(modelo: str, prot: dict, imagenes: Path, artefacto: Path | None, dir_vectores: Path | None):
    ficha = vectorizar.ficha(modelo)
    espacio = ficha['interfaz']['espacio']
    origen = dir_vectores or cache(modelo) / 'vectores'
    if dir_vectores is None:
        if artefacto is None:
            raise SystemExit('Hace falta --artefacto o --vectores.')
        vectorizar.comprobar_artefacto(ficha, artefacto)
        if not (origen / 'original.json').exists():
            vectorizar.vectorizar(modelo, artefacto, imagenes, origen, prot.get('interpolacion', 'bicubica'))
    a, ids, cab = axiom3.leer_vectores(origen / 'original.json', espacio)
    b, ids2, _ = axiom3.leer_vectores(origen / 'espejo.json', espacio)
    if ids != ids2:
        raise ValueError('Los paquetes original y espejo no tienen los mismos elementos.')
    if cab['modelo'] != modelo:
        raise ValueError(f'Los vectores son de {cab["modelo"]}, no de {modelo}.')
    return a, b, ids


def racionar(prot_id: str, prot: dict, modelo: str) -> None:
    """Un candidato consulta cada protocolo sellado una sola vez; como máximo 10 consultas por fase."""
    if not prot['sellado']:
        return
    pres = json.loads((axiom3.COORD / 'presupuesto.json').read_text(encoding='utf-8'))
    lineas = [json.loads(l) for l in CONSULTAS.read_text(encoding='utf-8').splitlines() if l.strip()] if CONSULTAS.exists() else []
    fase = pres['fase_actual']
    if any(l['modelo'] == modelo and l['protocolo'] == prot_id for l in lineas):
        raise SystemExit(f'{modelo} ya consultó {prot_id}: cada candidato tiene una sola consulta al conjunto sellado.')
    if sum(l['fase'] == fase for l in lineas) >= pres['conjunto_final']['evaluaciones_por_fase']:
        raise SystemExit(f'Agotadas las consultas selladas de la fase {fase}.')


def entorno() -> str:
    import onnxruntime
    return f'Python {platform.python_version()}, numpy {np.__version__}, onnxruntime {onnxruntime.__version__}, {platform.machine()}'


def commit() -> str:
    try:
        return subprocess.run(['git', 'rev-parse', '--short=12', 'HEAD'], cwd=AQUI, capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return ''


def comparar_k5(r: dict, ref: dict, prot: dict) -> dict:
    b = prot['bootstrap']
    out = {}
    for t in r:
        x, y = r[t], ref[t]
        if not np.array_equal(x['grupos_k'], y['grupos_k']):
            raise ValueError('Candidato y referencia no se evaluaron sobre los mismos elementos.')
        d = est.bootstrap_emparejado(x['aciertos'], y['aciertos'], x['rechazos'], y['rechazos'], x['grupos_k'], x['grupos_u'],
                                     b['remuestreos'], b['semilla'])
        out[f'dif_k5_{t}_exactitud_equilibrada'] = {'valor': d['delta'], 'ic95': d['ic95'], 'n': int(x['aciertos'].shape[1] + x['rechazos'].shape[1])}
        dr = est.bootstrap_tasa(x['rechazos'], y['rechazos'], x['grupos_u'], b['remuestreos'], b['semilla'])
        out[f'dif_k5_{t}_rechazo_desconocidos'] = {'valor': dr['delta'], 'ic95': dr['ic95']}
        caidas = [float(x['aciertos'][:, x['clase_k'] == c].mean() - y['aciertos'][:, y['clase_k'] == c].mean()) for c in np.unique(x['clase_k'])]
        out[f'dif_k5_{t}_peor_caida_clase'] = {'valor': min(caidas)}
    return out


def comparar_bucle(r: dict, ref: dict) -> dict:
    out = {}
    for clave in r:
        if r[clave]['semillas'] != ref[clave]['semillas']:
            raise ValueError('El bucle debe compararse con las mismas semillas.')
        tarea, estrategia = clave.split('/')
        d = np.array(r[clave]['equilibrada']) - np.array(ref[clave]['equilibrada'])
        dr = np.array(r[clave]['rechazo']) - np.array(ref[clave]['rechazo'])
        out[f'dif_bucle_{tarea}_{estrategia}_equilibrada'] = {'valor': float(d.mean()), 'ic95': [float(d.min()), float(d.max())], 'n': len(d)}
        out[f'dif_bucle_{tarea}_{estrategia}_rechazo'] = {'valor': float(dr.mean()), 'ic95': [float(dr.min()), float(dr.max())]}
    return out


def evaluar(modelo: str, prot_id: str, imagenes: Path, artefacto: Path | None = None, dir_vectores: Path | None = None,
            referencia: str | None = None, publicar: str | None = None) -> dict:
    prot = protocolo(prot_id)
    if publicar:
        racionar(prot_id, prot, modelo)
    a, b, ids = vectores(modelo, prot, imagenes, artefacto, dir_vectores)
    destino = cache(modelo); destino.mkdir(parents=True, exist_ok=True)
    if prot['tipo'] == 'core50_k5':
        r = s1.k5(a, b, ids, prot); s1.guardar(r, destino / f'{prot_id}.npz')
        metricas = s1.metricas_k5(r)
        if referencia:
            metricas |= comparar_k5(r, s1.cargar(cache(referencia) / f'{prot_id}.npz'), prot)
    elif prot['tipo'] == 'core50_bucle':
        r = s1.bucle(a, b, ids, prot); (destino / f'{prot_id}.json').write_text(json.dumps(r))
        metricas = s1.metricas_bucle(r)
        if referencia:
            metricas |= comparar_bucle(r, json.loads((cache(referencia) / f'{prot_id}.json').read_text()))
    else:
        raise SystemExit(f'Tipo de protocolo no implementado: {prot["tipo"]}')
    resultado = {
        '$schema': '../../contratos/resultado.schema.json',
        'id': publicar or f'local-{modelo.replace("@", "-")}-{prot_id}',
        'modelo': modelo, **({'referencia': referencia} if referencia else {}),
        'protocolo': f'{prot_id} v{prot["version"]}', 'conjuntos': [prot['conjunto']], 'carril': 'claude',
        'sellado': prot['sellado'], 'origen_vectores': 'paquete' if dir_vectores else 'artefacto', 'semillas': prot['semillas'], 'fecha': dt.date.today().isoformat(),
        'commit': commit(), 'entorno': entorno(), 'metricas': metricas,
        'detalle': f'fabrica/evaluacion/local/{destino.name}/{prot_id}.* (por elemento; fuera de git, reproducible)',
        'notas': 'Generado por fabrica/evaluacion/evaluar.py. Las diferencias «dif_» son candidato − referencia con IC 95 % por bootstrap emparejado de grupos objeto×sesión (en el bucle: mínimo y máximo entre semillas).'}
    if publicar:
        ruta = axiom3.COORD / 'registro' / 'resultados' / f'{publicar}.json'
        ruta.write_text(json.dumps(resultado, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        if prot['sellado']:
            fase = json.loads((axiom3.COORD / 'presupuesto.json').read_text(encoding='utf-8'))['fase_actual']
            with open(CONSULTAS, 'a', encoding='utf-8') as f:
                f.write(json.dumps({'fecha': resultado['fecha'], 'fase': fase, 'modelo': modelo, 'protocolo': prot_id, 'resultado': publicar}, ensure_ascii=False) + '\n')
    return resultado


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--modelo', required=True); p.add_argument('--protocolo', required=True); p.add_argument('--imagenes', type=Path, required=True)
    p.add_argument('--artefacto', type=Path); p.add_argument('--vectores', type=Path); p.add_argument('--referencia'); p.add_argument('--publicar')
    a = p.parse_args()
    r = evaluar(a.modelo, a.protocolo, a.imagenes, a.artefacto, a.vectores, a.referencia, a.publicar)
    for k, v in r['metricas'].items():
        print(f'{k:48s} {v["valor"]:.4f}' + (f'  IC95 [{v["ic95"][0]:+.4f}, {v["ic95"][1]:+.4f}]' if 'ic95' in v else ''))
