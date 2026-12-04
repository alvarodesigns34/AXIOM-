"""F1-E1 y F1-E5 en el entorno del evaluador, sin transportar vectores de ningún carril.

Aplica `medir_panel` de codex (`fabrica/entrenamiento/laboratorio/diagnosticos_f1.py`, importado sin modificarlo) a los
vectores que el evaluador regenera con `reproducir_f1.py core50 --guardar-vectores` sobre los bytes de F1-D2 ya
verificados (SHA-256 y dHash 1440/1440). La cabeza C3 congelada y el manifiesto A0 se comprueban por SHA-256 frente a
su ficha y su entrega. Nada de esto selecciona ni ajusta modelos: E1 y E5 son descriptivos (plan §2.5).

Uso:
  python e1e5_f1.py --manifiesto M.jsonl --vectores local/reproduccion/e1e5 --cabeza-c3 cabeza.json \
      --manifiesto-c3 a0.jsonl --excluir s5/o12/C_05_12_170.png s5/o17/C_05_17_208.png --salida informe.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import resource
import sys
import time
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
LAB = RAIZ / 'fabrica/entrenamiento/laboratorio'
FICHA_C3 = RAIZ / 'coordinacion/registro/modelos/codex-t1-core50-prototipos-0.1.0.json'
ENTREGA_C3 = RAIZ / 'fabrica/entrenamiento/t1/resultados-a0-f0/entrega.json'


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--manifiesto', type=Path, required=True)
    p.add_argument('--vectores', type=Path, required=True)
    p.add_argument('--cabeza-c3', type=Path, required=True)
    p.add_argument('--manifiesto-c3', type=Path, required=True)
    p.add_argument('--excluir', nargs='*', default=[], help='ids de K5 que no entran en ninguna medida')
    p.add_argument('--remuestreos', type=int, default=10000)
    p.add_argument('--salida', type=Path, required=True)
    a = p.parse_args()
    t0, r0 = time.process_time(), time.time()

    esperado = next(x['sha256'] for x in json.loads(FICHA_C3.read_text())['artefactos']
                    if x['ruta'].endswith('/cabeza.json'))
    if sha(a.cabeza_c3) != esperado:
        sys.exit('La cabeza no es la C3 registrada')
    if sha(a.manifiesto_c3) != json.loads(ENTREGA_C3.read_text())['manifiesto_sha256']:
        sys.exit('El manifiesto no es el A0 exacto de C3')

    filas = [json.loads(l) for l in a.manifiesto.read_text().splitlines() if l.strip()]
    ids = json.loads((a.vectores / 'ids.json').read_text())
    if ids != [f['id'] for f in filas]:
        sys.exit('Los vectores no siguen el orden del manifiesto')
    x1, x8 = np.load(a.vectores / 'lote1.npy'), np.load(a.vectores / 'lote8.npy')
    quedan = np.array([f['id'] not in set(a.excluir) for f in filas])
    filas = [f for f, q in zip(filas, quedan) if q]
    x1, x8 = x1[quedan], x8[quedan]

    sys.path.insert(0, str(LAB))
    import diagnosticos_f1 as d  # noqa: E402  (codex, solo lectura)

    c3 = [json.loads(l) for l in a.manifiesto_c3.read_text().splitlines() if l.strip()]
    ids_c3, hashes_c3 = {f['id'] for f in c3}, {f['sha256'] for f in c3}
    repetidas = {f['id'] for f in filas if f['id'] in ids_c3 or f['sha256'] in hashes_c3}
    informe = d.medir_panel(json.loads(a.cabeza_c3.read_text()), filas, x1, x8,
                            remuestreos=a.remuestreos, historicas=repetidas)
    informe.update({
        'fase': 'F1', 'ejecutor': 'evaluador (claude)', 'seleccion_o_ajuste': False,
        'vectores': 'regenerados por el evaluador (reproducir_f1.py core50), no transportados del carril',
        'manifiesto_sha256': sha(a.manifiesto), 'cabeza_c3_sha256': esperado,
        'manifiesto_c3_sha256': sha(a.manifiesto_c3),
        'vectores_sha256': [hashlib.sha256(x1.tobytes()).hexdigest(), hashlib.sha256(x8.tobytes()).hexdigest()],
        'diagnosticos_f1_sha256': sha(LAB / 'diagnosticos_f1.py'),
        'excluidos_k5': sorted(a.excluir), 'filas': len(filas),
        'cpu_s': round(time.process_time() - t0, 1), 'reloj_s': round(time.time() - r0, 1),
        'rss_max_kib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'limitacion': 'C3 se ajustó en CORe50. E1 son contrastes descriptivos con grupos repetidos y vistas ya '
                      'observadas en C3; las sesiones e instancias representan solo este panel. E5 mide el entorno '
                      'del evaluador (lote 1 frente a lote 8), no la paridad frente a los vectores del carril.',
    })
    a.salida.parent.mkdir(parents=True, exist_ok=True)
    a.salida.write_text(json.dumps(informe, ensure_ascii=False, indent=1, allow_nan=False) + '\n')
    print(json.dumps(informe, ensure_ascii=False)[:3000])


if __name__ == '__main__':
    main()
