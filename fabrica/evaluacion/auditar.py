"""Auditoría de entregas de los carriles (carril claude, encargo K5).

Reproduce una entrega antes de integrarla:

1. crea un worktree de la rama entregada (nunca toca el checkout de trabajo);
2. ejecuta el validador con la comprobación de carril frente a la integración;
3. busca las recetas (`receta.json`) cambiadas y avisa de las carpetas de la fábrica que no tienen;
4. para cada receta, instala sus requisitos fijados en un entorno virtual limpio, ejecuta la prueba de humo con
   su límite de tiempo, mide la CPU y compara las métricas obtenidas con las declaradas;
5. busca fugas de imágenes selladas en los manifiestos que produce;
6. escribe un informe JSON y Markdown en `fabrica/evaluacion/local/auditorias/` (ignorada por git).

Uso:
    python3 fabrica/evaluacion/auditar.py origin/axiom3/codex [--datos DIR] [--sin-instalar] [--conservar]

La salida es 0 si la entrega es reproducible y 1 si hay algún fallo. No hace push ni fusiona nada.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import resource
import shutil
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sellado  # noqa: E402

TOLERANCIA_G2 = 0.005
LOCAL = RAIZ / 'fabrica' / 'evaluacion' / 'local' / 'auditorias'
REQUISITO_FIJADO = re.compile(r'^[A-Za-z0-9_.\[\],-]+==[^=\s]+(\s*;.*)?$')


def ejecutar(argv, cwd, tiempo=None, env=None):
    """Ejecuta argv y devuelve (código, salida, segundos de reloj, segundos de CPU de los hijos)."""
    antes = resource.getrusage(resource.RUSAGE_CHILDREN)
    t0 = time.monotonic()
    try:
        r = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=tiempo)
        codigo, salida = r.returncode, (r.stdout + r.stderr)
    except subprocess.TimeoutExpired as e:
        codigo, salida = 'tiempo_agotado', f'{e.stdout or ""}{e.stderr or ""}'
    despues = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = (despues.ru_utime - antes.ru_utime) + (despues.ru_stime - antes.ru_stime)
    return codigo, salida[-4000:], round(time.monotonic() - t0, 2), round(cpu, 2)


def requisitos_sin_fijar(ruta: Path) -> list[str]:
    """Líneas de un requirements.txt que no fijan versión con ==. Sigue los -r relativos."""
    malas = []
    for linea in ruta.read_text(encoding='utf-8').splitlines():
        linea = linea.split(' #')[0].strip()
        if not linea or linea.startswith('#') or linea.startswith('--extra-index-url') or linea.startswith('--index-url'):
            continue
        if linea.startswith('-r '):
            incluido = (ruta.parent / linea[3:].strip()).resolve()
            malas += requisitos_sin_fijar(incluido) if incluido.exists() else [f'{linea} (no existe)']
        elif not REQUISITO_FIJADO.match(linea):
            malas.append(linea)
    return malas


def comparar_metricas(declaradas: dict, obtenidas: dict, tolerancia: float) -> list[dict]:
    """Una fila por métrica declarada: valor declarado, obtenido, diferencia y si cumple la tolerancia."""
    filas = []
    for nombre, valor in sorted(declaradas.items()):
        obtenido = obtenidas.get(nombre)
        ok = isinstance(obtenido, (int, float)) and abs(obtenido - valor) <= tolerancia + 1e-12
        filas.append({'metrica': nombre, 'declarada': valor, 'obtenida': obtenido,
                      'diferencia': None if obtenido is None else round(obtenido - valor, 6), 'cumple': bool(ok)})
    return filas


def python_de_entorno(dir_receta: Path, receta: dict, carpeta: Path, instalar: bool) -> tuple[str, dict]:
    """Crea un entorno virtual limpio con los requisitos de la receta. Devuelve el intérprete y el registro."""
    if not instalar:
        return sys.executable, {'entorno': 'intérprete actual (--sin-instalar)'}
    venv = carpeta / f'venv-{receta["id"]}'
    if venv.exists():
        shutil.rmtree(venv)
    codigo, salida, reloj, _ = ejecutar([sys.executable, '-m', 'venv', str(venv)], cwd=dir_receta)
    if codigo != 0:
        return '', {'error': 'no se pudo crear el entorno', 'salida': salida}
    py = str(venv / 'bin' / 'python')
    codigo, salida, reloj, _ = ejecutar([py, '-m', 'pip', 'install', '--quiet', '-r', receta['requisitos']],
                                        cwd=dir_receta, tiempo=1800)
    if codigo != 0:
        return '', {'error': 'falló la instalación de requisitos', 'salida': salida}
    _, congelado, _, _ = ejecutar([py, '-m', 'pip', 'freeze'], cwd=dir_receta)
    return py, {'entorno': str(venv), 'instalacion_s': reloj, 'paquetes': congelado.split()}


def auditar_receta(ruta: Path, raiz: Path, carpeta: Path, datos: Path | None, instalar: bool) -> dict:
    receta = json.loads(ruta.read_text(encoding='utf-8'))
    dir_receta = ruta.parent
    inf = {'receta': str(ruta.relative_to(raiz)), 'id': receta.get('id'), 'fallos': [], 'avisos': []}
    req = dir_receta / receta['requisitos']
    if not req.exists():
        inf['fallos'].append(f'no existe {receta["requisitos"]}')
        return inf
    sin_fijar = requisitos_sin_fijar(req)
    if sin_fijar:
        inf['fallos'].append(f'requisitos sin fijar: {sin_fijar}')
    if receta.get('red'):
        inf['avisos'].append(f'necesita red: {receta["red"]}')
    humo = receta['humo']
    if '{datos}' in ' '.join(humo['comando']) and datos is None:
        inf['fallos'].append('la prueba de humo necesita --datos')
        return inf
    py, inf['instalacion'] = python_de_entorno(dir_receta, receta, carpeta, instalar)
    if not py:
        inf['fallos'].append(inf['instalacion']['error'])
        return inf
    argv = [py if a in ('python', 'python3') else a.replace('{datos}', str(datos)) for a in humo['comando']]
    env = {**os.environ, 'OPENBLAS_NUM_THREADS': '1', 'OMP_NUM_THREADS': '1', 'PYTHONHASHSEED': '0'}
    codigo, salida, reloj, cpu = ejecutar(argv, cwd=dir_receta, tiempo=humo['tiempo_max_s'], env=env)
    inf['humo'] = {'comando': argv, 'codigo': codigo, 'reloj_s': reloj, 'cpu_s': cpu, 'salida': salida[-1500:]}
    if codigo != 0:
        inf['fallos'].append(f'la prueba de humo terminó con {codigo}')
        return inf
    if cpu > 900:
        inf['fallos'].append(f'la prueba de humo usó {cpu} s de CPU (límite F0: 900)')
    archivo = dir_receta / humo['salida']
    if not archivo.exists():
        inf['fallos'].append(f'la prueba de humo no escribió {humo["salida"]}')
        return inf
    obtenidas = json.loads(archivo.read_text(encoding='utf-8')).get('metricas', {})
    tol = min(humo.get('tolerancia', TOLERANCIA_G2), 0.05)
    inf['metricas'] = comparar_metricas(humo['metricas'], obtenidas, tol)
    inf['tolerancia'] = tol
    malas = [f['metrica'] for f in inf['metricas'] if not f['cumple']]
    if malas:
        inf['fallos'].append(f'métricas fuera de tolerancia: {malas}')
    for p in receta.get('produce', []):
        destino = dir_receta / p['ruta']
        if p['tipo'] == 'manifiesto' and destino.exists():
            filas = [json.loads(l) for l in destino.read_text(encoding='utf-8').splitlines() if l.strip()]
            fugas = sellado.fugas(filas)
            if fugas:
                inf['fallos'].append(f'{len(fugas)} imágenes selladas en {p["ruta"]}: {fugas[:5]}')
    return inf


def carpetas_sin_receta(raiz: Path, cambiados: list[str]) -> list[str]:
    """Subcarpetas de fabrica/datos y fabrica/entrenamiento con código cambiado y sin receta.json."""
    faltan = set()
    for ruta in cambiados:
        partes = Path(ruta).parts
        if len(partes) >= 4 and partes[0] == 'fabrica' and partes[1] in ('datos', 'entrenamiento') \
                and ruta.endswith(('.py', '.mjs', '.sh')):
            carpeta = Path(*partes[:3])
            if not (raiz / carpeta / 'receta.json').exists():
                faltan.add(str(carpeta))
    return sorted(faltan)


def informe_markdown(inf: dict) -> str:
    lineas = [f'# Auditoría de `{inf["rama"]}` ({inf["commit"][:7]})', '',
              f'- Fecha: {inf["fecha"]}', f'- Base: `{inf["base"]}`',
              f'- Veredicto: **{"reproducible" if inf["ok"] else "con fallos"}**',
              f'- Validador y carril: {"correcto" if inf["validador"]["codigo"] == 0 else "FALLA"}',
              f'- Archivos cambiados: {len(inf["cambiados"])}']
    if inf['sin_receta']:
        lineas.append(f'- Carpetas con código y sin `receta.json`: {", ".join(inf["sin_receta"])}')
    for r in inf['recetas']:
        lineas += ['', f'## Receta `{r["id"]}`', '']
        if 'humo' in r:
            lineas.append(f'- Humo: código {r["humo"]["codigo"]}, {r["humo"]["reloj_s"]} s de reloj, '
                          f'{r["humo"]["cpu_s"]} s de CPU')
        for f in r.get('metricas', []):
            lineas.append(f'- {f["metrica"]}: declarada {f["declarada"]}, obtenida {f["obtenida"]} '
                          f'({"cumple" if f["cumple"] else "NO cumple"})')
        lineas += [f'- Fallo: {x}' for x in r['fallos']] + [f'- Aviso: {x}' for x in r['avisos']]
    return '\n'.join(lineas) + '\n'


def auditar(rama: str, base: str, datos: Path | None, instalar: bool, conservar: bool) -> dict:
    commit = subprocess.check_output(['git', 'rev-parse', rama], cwd=RAIZ, text=True).strip()
    nombre = re.sub(r'[^A-Za-z0-9_-]', '_', rama.removeprefix('origin/'))
    carpeta = LOCAL / f'{nombre}-{commit[:7]}'
    arbol = carpeta / 'arbol'
    if arbol.exists():
        subprocess.run(['git', 'worktree', 'remove', '--force', str(arbol)], cwd=RAIZ, capture_output=True)
    carpeta.mkdir(parents=True, exist_ok=True)
    subprocess.check_call(['git', 'worktree', 'add', '--quiet', '--detach', str(arbol), commit], cwd=RAIZ)
    # Con el mismo package-lock.json, reutiliza las dependencias de Node del integrador en lugar de descargarlas.
    lock = 'package-lock.json'
    if (RAIZ / 'node_modules').is_dir() and (arbol / lock).exists() \
            and (arbol / lock).read_bytes() == (RAIZ / lock).read_bytes():
        (arbol / 'node_modules').symlink_to(RAIZ / 'node_modules', target_is_directory=True)
    try:
        cambiados = subprocess.check_output(['git', 'diff', '--name-only', f'{base}...{commit}'],
                                            cwd=RAIZ, text=True).split()
        carril = rama.removeprefix('origin/')
        codigo, salida, _, _ = ejecutar(['node', 'scripts/axiom3/validar.mjs', '--carril', carril, '--base', base],
                                        cwd=arbol)
        recetas = sorted({arbol / Path(c).parent / 'receta.json' for c in cambiados
                          if (arbol / Path(c).parent / 'receta.json').exists()})
        inf = {'rama': rama, 'commit': commit, 'base': base, 'fecha': dt.datetime.now(dt.UTC).isoformat(timespec='seconds'),
               'cambiados': cambiados, 'validador': {'codigo': codigo, 'salida': salida[-2000:]},
               'sin_receta': carpetas_sin_receta(arbol, cambiados),
               'recetas': [auditar_receta(r, arbol, carpeta, datos, instalar) for r in recetas]}
        inf['ok'] = codigo == 0 and not inf['sin_receta'] and all(not r['fallos'] for r in inf['recetas'])
    finally:
        if not conservar:
            subprocess.run(['git', 'worktree', 'remove', '--force', str(arbol)], cwd=RAIZ, capture_output=True)
    (carpeta / 'informe.json').write_text(json.dumps(inf, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (carpeta / 'informe.md').write_text(informe_markdown(inf), encoding='utf-8')
    return inf


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('rama', help='Rama o commit entregado, p. ej. origin/axiom3/codex')
    ap.add_argument('--base', default='origin/axiom3/integracion')
    ap.add_argument('--datos', type=Path, help='Directorio local de datos que sustituye {datos} en las recetas')
    ap.add_argument('--sin-instalar', action='store_true', help='Usa el intérprete actual en lugar de un entorno limpio')
    ap.add_argument('--conservar', action='store_true', help='No borra el worktree al terminar')
    a = ap.parse_args()
    inf = auditar(a.rama, a.base, a.datos, not a.sin_instalar, a.conservar)
    print(informe_markdown(inf))
    sys.exit(0 if inf['ok'] else 1)


if __name__ == '__main__':
    main()
