// Evolución: cómo aprende AXIOM, medido. Separa lo que es USO (respuestas del usuario, no independientes entre
// sí) de lo que es EVALUACIÓN (vistas de sesiones que el modelo no vio al decidir), y enseña cada cambio de
// política con sus cifras, los rechazados incluidos.
import {useEffect, useState} from 'preact/hooks';
import {ContrastAdvice} from './ContrastAdvice.tsx';
import {Sheet} from './Sheets.tsx';
import {open, close, toast} from '../app/state.ts';
import {experiences, evaluations, policyEvents, policy, maybeImprove, restorePolicy, measurePolicy, improving, pendingContradictions, pendingProposal, answerProposal,
  resolveContradiction, conceptName, liveConcepts, liveExamples} from '../memory/knowledge.ts';
import {defaultConfig, type EngineConfig} from '../learning/engine.ts';
import {needs, capabilityOf} from '../memory/insight.ts';
import {perf} from '../perception/live.ts';
import {timingSummary} from '../core/diagnostics.ts';
import {currentUser, assistantStatus, type AssistantStatus} from '../cloud/client.ts';
import type {PolicyEvent} from '../core/types.ts';

const pct = (x: number | null | undefined) => x === null || x === undefined ? '—' : Math.round(x * 100) + ' %';
const policyText = (c: EngineConfig | PolicyEvent['config']) =>
  `${c.method === 'proto' ? 'un prototipo' : 'varios prototipos'} por concepto · acepta ${Math.round(c.accept.category * 100)} % en tipos y ${Math.round(c.accept.instance * 100)} % en objetos` +
  ((c.negativeMargin ?? 0) ? ` · «no es» ${c.negativeMargin! < 0 ? 'reforzado' : 'suavizado'}` : '');
const eventText: Record<PolicyEvent['kind'], string> = {adopted: 'Adoptada', rejected: 'Sin cambios', rollback: 'Vuelta atrás', restored: 'Restaurada', proposed: 'Propuesta'};

export function EvolutionSheet() {
  const [measure, setMeasure] = useState<ReturnType<typeof measurePolicy> | null>(null);
  const [status, setStatus] = useState<AssistantStatus | null>(null);
  const xs = experiences.value.filter(e => !e.deleted);
  const count = (pred: (e: typeof xs[number]) => boolean) => xs.filter(pred).length;
  const answered = xs.filter(e => e.verdict !== 'unsure');
  // Tendencia de uso: aciertos cuando afirmó algo, primera mitad frente a segunda (no es una prueba independiente).
  const claims = answered.filter(e => e.predicted.conceptId);
  const half = Math.floor(claims.length / 2);
  const rate = (list: typeof claims) => list.length ? list.filter(e => e.outcome === 'hit').length / list.length : null;
  const events = policyEvents.value.filter(e => !e.deleted).slice().reverse();
  const lastEval = evaluations.value.at(-1);
  const user = currentUser();

  useEffect(() => { if (user) assistantStatus().then(setStatus, () => {}); }, []);

  async function runMeasure() {
    await new Promise(r => setTimeout(r, 30));
    setMeasure(measurePolicy());
  }

  return (
    <Sheet title="Evolución">
      <div class="stats">
        <div><strong>{liveConcepts.value.length}</strong><span>conceptos</span></div>
        <div><strong>{liveConcepts.value.filter(c => capabilityOf(c.id).level === 'fiable').length}</strong><span>medidos y fiables</span></div>
        <div><strong>{count(e => e.learned.length > 0)}</strong><span>experiencias útiles</span></div>
      </div>

      {needs.value.length > 0 && <div class="section">
        <h3>Qué necesito aprender</h3>
        <ul class="needs">{needs.value.slice(0, 6).map((n, i) => <li key={i}>
          <span>{n.text}</span>
          {n.action === 'teach' && n.conceptId && <button class="btn small" onClick={() => { close(); open('teach', conceptName(n.conceptId)); }}>Enseñar</button>}
          {n.action === 'negatives' && n.conceptId && <button class="btn small" onClick={() => open('concept', n.conceptId!)}>Ver</button>}
          {n.action === 'negatives' && n.conceptId && n.other && <ContrastAdvice conceptId={n.conceptId} otherId={n.other} />}
          {n.action === 'evaluate' && <button class="btn small" onClick={() => open('memory')}>Evaluar</button>}
        </li>)}</ul>
      </div>}

      {pendingContradictions.value.length > 0 && <div class="section">
        <h3>Contradicciones</h3>
        {pendingContradictions.value.map(x => <div key={x.id} class="card">
          <div class="row">{x.thumb && <img class="thumb" src={x.thumb} alt="" />}
            <p class="grow">Dijiste que esto {x.truth ? <>es <b>{conceptName(x.truth)}</b></> : 'no es lo que AXIOM creía'}, pero hay una vista casi idéntica etiquetada al revés.</p></div>
          <div class="row"><button class="btn small" onClick={() => resolveContradiction(x.id, 'new')}>Mi respuesta nueva es la buena</button>
            <button class="btn ghost small" onClick={() => resolveContradiction(x.id, 'old')}>La anterior era correcta</button></div>
        </div>)}
      </div>}

      <div class="section">
        <h3>Uso <span class="faint">(tus respuestas; no son pruebas independientes)</span></h3>
        <dl class="kv num">
          <dt>Interpretaciones respondidas</dt><dd>{answered.length}</dd>
          <dt>Correctas confirmadas</dt><dd>{count(e => e.outcome === 'hit')}</dd>
          <dt>Corregidas (confusiones)</dt><dd>{count(e => e.outcome === 'confusion')}</dd>
          <dt>No reconocidas siendo conocidas</dt><dd>{count(e => e.outcome === 'false-unknown')}</dd>
          <dt>Desconocidos aceptados por error</dt><dd>{count(e => e.outcome === 'false-positive')}</dd>
          <dt>Desconocidos rechazados bien</dt><dd>{count(e => e.outcome === 'true-reject')}</dd>
          <dt>Casos dudosos</dt><dd>{count(e => e.outcome === 'ambiguous')}</dd>
          <dt>Confirmaciones sin guardar (no aportaban)</dt><dd>{count(e => e.verdict === 'correct' && !e.learned.length)}</dd>
          <dt>Ejemplos aprendidos de respuestas</dt><dd>{xs.reduce((n, e) => n + e.learned.length, 0)} de {liveExamples.value.length}</dd>
          {claims.length >= 10 && <><dt>Aciertos al afirmar: antes → después</dt><dd>{pct(rate(claims.slice(0, half)))} → {pct(rate(claims.slice(half)))}</dd></>}
        </dl>
      </div>

      <div class="section">
        <h3>Evaluación independiente</h3>
        <p class="faint">Cada sesión de captura se reconoce con lo aprendido en las demás, y cada respuesta tuya se repite con lo que sabía antes. Una de cada cuatro sesiones se reserva para auditoría y nunca decide nada.</p>
        {lastEval && <p class="num">Última evaluación por sesiones ({new Date(lastEval.at).toLocaleDateString('es')}): {lastEval.heldOutCorrect} de {lastEval.heldOutTotal} vistas nuevas ({pct(lastEval.heldOutTotal ? lastEval.heldOutCorrect / lastEval.heldOutTotal : null)}).</p>}
        {measure && <dl class="kv num">
          <dt>Selección: reconoce lo conocido</dt><dd>{pct(measure.select.knownAcc)} <span class="faint">({measure.select.known})</span></dd>
          <dt>Selección: rechaza lo ajeno</dt><dd>{pct(measure.select.unknownRej)} <span class="faint">({measure.select.unknown})</span></dd>
          <dt>Auditoría: reconoce lo conocido</dt><dd>{pct(measure.audit.knownAcc)} <span class="faint">({measure.audit.known})</span></dd>
          <dt>Auditoría: rechaza lo ajeno</dt><dd>{pct(measure.audit.unknownRej)} <span class="faint">({measure.audit.unknown})</span></dd>
        </dl>}
        <button class="btn small" onClick={runMeasure}>Medir ahora</button>
      </div>

      <div class="section">
        <h3>Mejora controlada</h3>
        <p>Política actual: {policyText(policy.value)}.</p>
        <p class="faint">AXIOM solo puede ajustar estos parámetros, dentro de un rango fijo. Un cambio solo se propone si mejora en datos que no ha visto, sin olvidar conceptos ni aceptar más objetos ajenos; tú decides si se adopta, y vuelve atrás solo si los datos posteriores lo contradicen.</p>
        {pendingProposal.value && (p => <div class="card" role="status">
          <p><strong>Propuesta:</strong> {p.reason}.</p>
          {p.select && <p class="faint num">Selección {pct(p.select[0])} → {pct(p.select[1])}{p.audit ? ` · auditoría ${pct(p.audit[0])} → ${pct(p.audit[1])}` : ''}</p>}
          <p class="faint">Nueva política: {policyText(p.config)}.</p>
          <div class="row">
            <button class="btn primary small" onClick={() => answerProposal(p.id, true).then(() => toast('Política adoptada. Puedes volver atrás cuando quieras.', 'success'), e => toast((e as Error).message, 'error'))}>Adoptar</button>
            <button class="btn ghost small" onClick={() => answerProposal(p.id, false).catch(e => toast((e as Error).message, 'error'))}>Descartar</button>
          </div>
        </div>)(pendingProposal.value)}
        <dl class="kv num">
          <dt>Versiones adoptadas</dt><dd>{events.filter(e => e.kind === 'adopted').length}</dd>
          <dt>Intentos rechazados</dt><dd>{events.filter(e => e.kind === 'rejected').length}</dd>
          <dt>Regresiones detectadas (vuelta atrás)</dt><dd>{events.filter(e => e.kind === 'rollback').length}</dd>
        </dl>
        {events.slice(0, 6).map(e => <details key={e.id} class="event">
          <summary><span class={'status ' + (e.kind === 'adopted' ? 'good' : e.kind === 'rollback' ? 'weak' : '')}>{eventText[e.kind]}</span> <span class="faint num">{new Date(e.at).toLocaleString('es')}</span></summary>
          <p>{e.reason}</p>
          {e.select && <p class="faint num">Selección {pct(e.select[0])} → {pct(e.select[1])}{e.audit ? ` · auditoría ${pct(e.audit[0])} → ${pct(e.audit[1])}` : ''}{e.candidates !== undefined ? ` · ${e.candidates} candidatos` : ''}</p>}
          {e.rejectedReasons?.map((r, i) => <p key={i} class="faint">{r}</p>)}
          {e.previous && e.kind !== 'rejected' && e.kind !== 'proposed' && <button class="btn ghost small" onClick={async () => { await restorePolicy(e.previous!); toast('Política anterior restaurada.', 'success'); }}>Volver a la anterior</button>}
        </details>)}
        <div class="row">
          <button class="btn small" disabled={improving.value} onClick={async () => { const r = await maybeImprove(true); toast(r ? eventText[r.kind] + ': ' + r.reason : 'Nada que evaluar todavía.', r?.kind === 'adopted' ? 'success' : 'info', 6000); }}>{improving.value ? 'Evaluando…' : 'Intentar mejorar ahora'}</button>
          {JSON.stringify(policy.value) !== JSON.stringify(defaultConfig) && <button class="btn ghost small" onClick={() => restorePolicy(defaultConfig, 'Vuelta a la política de fábrica')}>Política de fábrica</button>}
        </div>
      </div>

      <div class="section">
        <h3>Recursos</h3>
        <dl class="kv num">
          <dt>Detector / reconocimiento (media)</dt><dd>{perf.value.detectMs || '—'} ms / {perf.value.embedMs || '—'} ms</dd>
          <dt>Reconocimiento p90</dt><dd>{timingSummary()['embed']?.p90 ?? '—'} ms</dd>
          <dt>Gasto en Mistral</dt><dd>{status ? `${(status.member.spent_microusd / 1e6).toFixed(4)} de ${(status.member.budget_microusd / 1e6).toFixed(2)} USD` : user ? '…' : 'sin cuenta'}</dd>
          <dt>Confirmaciones resueltas sin conexión</dt><dd>{count(e => e.outcome === 'hit')}</dd>
        </dl>
      </div>
    </Sheet>
  );
}
