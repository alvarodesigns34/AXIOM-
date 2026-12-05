"""Aplica los criterios de promoción G1–G10 a un candidato y escribe la decisión del integrador.

    python3 -I fabrica/evaluacion/decidir.py <candidato id@version> <referencia id@version> \
        [--g9 si|no] [--autorizacion <referencia del propietario>] [--publicar <id-decision>]

Lee la ficha del candidato, los conjuntos que declara y TODOS los resultados del registro que lo comparan con la
referencia. Un criterio sin evidencia queda «sin evaluar» (null): la decisión es entonces «pedir_evidencia», nunca
una aprobación. Cualquier criterio incumplido da «rechazar».
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI)); sys.path.insert(0, str(AQUI.parent / 'comun'))
import axiom3  # noqa: E402

REG = axiom3.COORD / 'registro'


def _todos(sub: str) -> list[dict]:
    return [json.loads(p.read_text(encoding='utf-8')) for p in sorted((REG / sub).glob('*.json'))]


def _ficha(clave: str) -> dict:
    i, v = clave.split('@')
    for f in _todos('modelos'):
        if f['id'] == i and f['version'] == v:
            return f
    raise KeyError(clave)


def _condiciones_verificadas(ruta: str | None) -> bool:
    """Un conjunto «condicionado» solo vale con una recepción integrada que certifique sus condiciones."""
    if not isinstance(ruta, str) or not ruta.startswith('coordinacion/solicitudes/'):
        return False
    try:
        return json.loads((axiom3.RAIZ / ruta).read_text(encoding='utf-8')).get('openimages_entrenamiento_condicionado_verificado') is True
    except (OSError, ValueError):
        return False


def criterio(nombre, cumple, valor=None, umbral=None, nota=''):
    c = {'criterio': nombre, 'cumple': cumple, 'valor': valor, 'umbral': umbral}
    if nota:
        c['nota'] = nota
    return c


def evaluar_criterios(candidato: str, referencia: str, g9: bool | None = None, autorizacion: str | None = None,
                      umbrales: dict | None = None, tarea: str | None = None) -> tuple[list[dict], list[str]]:
    u = umbrales or json.loads((AQUI / 'criterios.json').read_text(encoding='utf-8'))
    f, ref = _ficha(candidato), _ficha(referencia)
    conjuntos = {c['id']: c for c in _todos('datos')}
    resultados = [r for r in _todos('resultados') if r['modelo'] == candidato and r.get('referencia') == referencia]
    metricas = {k: v for r in resultados for k, v in r['metricas'].items()}
    out = []

    # G1 · licencias de pesos, código y datos
    problemas = []
    if f['estado'] in ('bloqueado_licencia', 'rechazado'):
        problemas.append(f'estado «{f["estado"]}»')
    if not f['licencias']['pesos']['verificada']:
        problemas.append('licencia de pesos sin verificar')
    for d in f['licencias'].get('datos', []):
        c = conjuntos.get(d)
        if not c or not c['licencia']['verificada'] or not (
                c['usos']['entrenamiento'] == 'permitido'
                or (c['usos']['entrenamiento'] == 'condicionado' and _condiciones_verificadas(f['licencias'].get('recepcion')))):
            problemas.append(f'conjunto «{d}» sin licencia verificada o sin permiso de entrenamiento')
    out.append(criterio('G1', not problemas, '; '.join(problemas) or 'ok'))

    # G2 · integridad y reproducibilidad: artefactos con SHA-256 y al menos un resultado recalculado desde el artefacto
    desde_artefacto = any(r.get('origen_vectores') == 'artefacto' for r in resultados)
    if not f['artefactos']:
        out.append(criterio('G2', False, 'sin artefactos registrados'))
    else:
        out.append(criterio('G2', True if desde_artefacto else None, 'artefacto verificado' if desde_artefacto else 'solo vectores ya calculados',
                            nota='' if desde_artefacto else 'Falta evaluar desde el artefacto con su SHA-256.'))

    # G3 · sin regresión en S1
    eq = {k: v['valor'] for k, v in metricas.items() if k.startswith('dif_') and k.endswith('_equilibrada')}
    rj = {k: v['valor'] for k, v in metricas.items() if k.startswith('dif_') and (k.endswith('_rechazo') or k.endswith('_rechazo_desconocidos'))}
    if not eq:
        out.append(criterio('G3', None, nota='No hay resultados S1 emparejados con la referencia.'))
    else:
        peor_eq, peor_rj = min(eq.values()), min(rj.values()) if rj else 0.0
        ok = peor_eq >= u['G3']['min_dif_equilibrada'] and peor_rj >= u['G3']['min_dif_rechazo']
        out.append(criterio('G3', ok, f'peor Δ equilibrada {peor_eq:+.4f}; peor Δ rechazo {peor_rj:+.4f}',
                            f'≥ {u["G3"]["min_dif_equilibrada"]} y ≥ {u["G3"]["min_dif_rechazo"]}',
                            nota=f'{len(eq)} comparaciones'))

    # G4 · mejora demostrada en el conjunto final sellado
    sellados = [r for r in resultados if r['sellado'] and any(p in r['protocolo'] for p in u['G4']['protocolos'])]
    if not sellados:
        out.append(criterio('G4', None, nota='Sin evaluación en el conjunto final sellado (S2).'))
    else:
        lims = [v['ic95'][0] for r in sellados for k, v in r['metricas'].items() if k.startswith('dif_') and k.endswith('_equilibrada') and 'ic95' in v]
        ok = bool(lims) and min(lims) > u['G4']['exigir_limite_inferior_mayor_que']
        out.append(criterio('G4', ok, f'límite inferior IC95 {min(lims):+.4f}' if lims else 'sin IC', '> 0'))

    # G5 · ninguna clase cae demasiado
    caidas = [v['valor'] for k, v in metricas.items() if k.endswith('_peor_caida_clase')]
    out.append(criterio('G5', None, nota='Sin medidas por clase.') if not caidas else
               criterio('G5', min(caidas) >= u['G5']['min_caida_clase'], f'{min(caidas):+.4f}', f'≥ {u["G5"]["min_caida_clase"]}'))

    # G6 · calibración: ECE si el modelo da probabilidades; si no, que la abstención no empeore
    ece = {k: v['valor'] for k, v in metricas.items() if k.startswith('dif_') and k.endswith('_ece')}
    if ece:
        out.append(criterio('G6', max(ece.values()) <= u['G6']['max_ece_extra'], f'peor Δ ECE {max(ece.values()):+.4f}', f'≤ {u["G6"]["max_ece_extra"]}'))
    elif rj:
        out.append(criterio('G6', min(rj.values()) >= u['G6']['min_dif_rechazo'], f'peor Δ rechazo {min(rj.values()):+.4f}', f'≥ {u["G6"]["min_dif_rechazo"]}',
                            nota='Puntuaciones no probabilísticas: se exige que la abstención no empeore.'))
    else:
        out.append(criterio('G6', None, nota='Sin medidas de calibración ni de rechazo.'))

    # G7 · coste de descarga y latencia en la misma medida que la referencia
    mb = min((a['bytes'] for a in f['artefactos']), default=None)
    cf, cr = f.get('coste', {}), ref.get('coste', {})
    misma = cf.get('entorno_latencia') and cf.get('entorno_latencia') == cr.get('entorno_latencia')
    if mb is None:
        out.append(criterio('G7', None, nota='Sin artefactos.'))
    elif not (misma and cf.get('latencia_ms_p90') and cr.get('latencia_ms_p90')):
        out.append(criterio('G7', False if mb / 1e6 > u['G7']['max_mb_descarga'] else None, f'{mb / 1e6:.1f} MB',
                            nota='Latencia sin medir en la misma sesión que la referencia.'))
    else:
        rel = cf['latencia_ms_p90'] / cr['latencia_ms_p90']
        out.append(criterio('G7', mb / 1e6 <= u['G7']['max_mb_descarga'] and rel <= u['G7']['max_latencia_relativa_p90'],
                            f'{mb / 1e6:.1f} MB; p90 ×{rel:.2f}', f'≤ {u["G7"]["max_mb_descarga"]} MB; ≤ ×{u["G7"]["max_latencia_relativa_p90"]}'))

    # G8 · privacidad de los datos de entrenamiento
    datos = f['licencias'].get('datos', [])
    con_personas = [d for d in datos if conjuntos.get(d, {}).get('contenido', {}).get('personas') != 'ninguna']
    sin_filtro = [d for d in con_personas if not conjuntos.get(d, {}).get('contenido', {}).get('filtros_privacidad')]
    if not datos:
        out.append(criterio('G8', True, 'sin datos de entrenamiento propios de la fábrica'))
    else:
        out.append(criterio('G8', False if sin_filtro else None, ', '.join(sin_filtro) or f'{len(con_personas)} conjuntos con personas filtradas',
                            nota='' if sin_filtro else 'Falta el informe de descartes de privacidad de los manifiestos usados.'))

    # G9 · compatibilidad con la app (e2e y memoria del usuario); lo comprueba el integrador al integrar
    out.append(criterio('G9', g9, nota='' if g9 is not None else 'Se comprueba al integrar en axiom3/claude (e2e y migración de la memoria).'))

    # T1 · criterios propios (plan §3.1): sustituyen a G4 y G6 con métricas de una evaluación S2 sellada
    if tarea == 't1':
        import t1
        # La evaluación T1 de una cabeza no es emparejada (evaluar.py no admite --referencia en T1): se busca por modelo.
        s2 = [r for r in _todos('resultados') if r['modelo'] == candidato and r['sellado']
              and any(p in r['protocolo'] for p in u['T1']['protocolos'])]
        resultados = resultados + [r for r in s2 if r not in resultados]
        out = [c for c in out if c['criterio'] not in ('G4', 'G6')]
        # Excepción del propietario para un candidato concreto (criterios.json T1.excepciones), declarada y fechada.
        umbrales_t1 = dict(u['T1'], **{k: v for k, v in u['T1'].get('excepciones', {}).get(candidato, {}).items()
                                      if k.startswith(('min_', 'max_'))})
        out += t1.criterios(s2[-1]['metricas'] if s2 else {}, umbrales_t1)

    # G10 · autorización del propietario (solo para producción)
    out.append(criterio('G10', True if autorizacion else None, autorizacion, nota='' if autorizacion else 'Necesaria solo para pasar a producción.'))
    return out, [r['id'] for r in resultados]


def decidir(candidato: str, referencia: str, **kw) -> dict:
    crit, ids = evaluar_criterios(candidato, referencia, kw.get('g9'), kw.get('autorizacion'), tarea=kw.get('tarea'))
    g1_9 = [c['cumple'] for c in crit if c['criterio'] != 'G10']
    if any(c is False for c in g1_9):
        decision = 'rechazar'
    elif all(c is True for c in g1_9):
        decision = 'proponer_produccion' if kw.get('autorizacion') else 'integrar_en_pruebas'
    else:
        decision = 'pedir_evidencia'
    return {'$schema': '../../contratos/decision.schema.json', 'id': kw.get('publicar') or f'local-{candidato}',
            'modelo': candidato, 'decision': decision, 'resultados': ids, 'criterios': crit, 'fecha': dt.date.today().isoformat(),
            'autorizacion_propietario': {'necesaria': True, 'concedida': True if kw.get('autorizacion') else None,
                                         **({'referencia': kw['autorizacion']} if kw.get('autorizacion') else {})},
            'notas': f'Referencia: {referencia}. Generado por fabrica/evaluacion/decidir.py con criterios.json v1.'}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('candidato'); p.add_argument('referencia')
    p.add_argument('--g9', choices=['si', 'no']); p.add_argument('--autorizacion'); p.add_argument('--publicar')
    p.add_argument('--tarea', choices=['t1'], help='aplica los criterios propios de la tarea en lugar de G4 y G6')
    a = p.parse_args()
    d = decidir(a.candidato, a.referencia, g9={'si': True, 'no': False}.get(a.g9), autorizacion=a.autorizacion, publicar=a.publicar,
                tarea=a.tarea)
    for c in d['criterios']:
        estado = {True: 'cumple', False: 'NO cumple', None: 'sin evaluar'}[c['cumple']]
        print(f"{c['criterio']:4s} {estado:12s} {c.get('valor') or ''} {('· ' + c['nota']) if c.get('nota') else ''}")
    print('Decisión:', d['decision'])
    if a.publicar:
        (REG / 'decisiones' / f'{a.publicar}.json').write_text(json.dumps(d, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
