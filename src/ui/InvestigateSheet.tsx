// Centro de investigación experimental de AXIOM:
// 1) Explorar: mapa espacial de trayectorias/zonas + línea de tiempo interactiva con evidencia clicable.
// 2) Preguntar: investigación retroactiva local (0 USD) + profundización opcional con Mistral citando sesiones.
// 3) Mediciones: reglas en español natural sin código, dictado por voz opcional y ejecución retroactiva.
// 4) Datos: fusión con tablas CSV, hipótesis/predicciones comprobables y ciclo de aprendizaje recurrente con vuelta atrás.
import {useEffect, useMemo, useRef, useState} from 'preact/hooks';
import {Sheet} from './Sheets.tsx';
import {sheetArg, toast, online} from '../app/state.ts';
import {
  liveSessions, liveRules, liveHypotheses, liveSources, liveLearnings, hardCases,
  addNaturalRule, toggleRule, removeRule, addCsvSource, removeSource,
  addHypothesis, updateHypothesisStatus, runPatternDiscovery,
  runLearningCycle, adoptLearningCycle, revertLearningCycle,
  loadDemoData, clearDemoData, removeSession,
} from '../intelligence/store.ts';
import type {EvidenceRef, InvestigationResult, SessionEvent, SessionRecord, WatchRule} from '../intelligence/types.ts';
import {investigateLocally, buildInvestigationDigest} from '../intelligence/query.ts';
import {compileNaturalRule, evaluateRuleOnSession, type RuleEvalHit} from '../intelligence/rules.ts';
import {correlateSourcesWithSessions} from '../intelligence/sources.ts';
import {clusterHardCases} from '../intelligence/learning.ts';
import {currentUser, formatMicroUsd, investigateRemote, type InvestigateAnswer} from '../cloud/client.ts';
import {IconMic, IconSend} from './icons.tsx';

type Tab = 'explore' | 'ask' | 'rules' | 'data';

const QUICK_QUESTIONS = [
  '¿Se desviaba el coche antes de llegar al final?',
  '¿Qué cambió y en qué orden ocurrió?',
  '¿Qué relación hay con los datos CSV?',
  '¿Cómo se comporta el péndulo?',
  '¿Hubo anomalías entre sesiones?',
];

const QUICK_RULES = [
  'Cada vez que un coche cruce la zona A, mide cuánto tarda en llegar al final y avísame si se sale de lo habitual',
  'Avísame si un objeto permanece quieto más de 5 s',
  'Mide si la velocidad supera 1,2 m/s',
];

const fmt = (v: number, d = 2) => v.toLocaleString('es', {maximumFractionDigits: d, minimumFractionDigits: d});
const fmtDate = (ts: number) => new Date(ts).toLocaleString('es', {day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit'});

export function InvestigateSheet() {
  const sessions = liveSessions.value;
  const rules = liveRules.value;
  const hypotheses = liveHypotheses.value;
  const sources = liveSources.value;
  const learnings = liveLearnings.value;
  const cases = hardCases.value;

  const [tab, setTab] = useState<Tab>('explore');
  const [selectedSessionId, setSelectedSessionId] = useState<string | null>(sheetArg.value ?? sessions[0]?.id ?? null);
  const [selectedEventId, setSelectedEventId] = useState<string | null>(null);
  const [highlightSec, setHighlightSec] = useState<number | null>(null);

  useEffect(() => {
    if (sheetArg.value && sessions.some(s => s.id === sheetArg.value)) {
      setSelectedSessionId(sheetArg.value);
      setTab('explore');
    } else if (!selectedSessionId && sessions[0]) {
      setSelectedSessionId(sessions[0].id);
    } else if (selectedSessionId && !sessions.some(s => s.id === selectedSessionId)) {
      setSelectedSessionId(sessions[0]?.id ?? null);
    }
  }, [sessions.length, sheetArg.value]);

  const activeSession = sessions.find(s => s.id === selectedSessionId) ?? sessions[0] ?? null;
  const hasDemo = sessions.some(s => s.id.startsWith('demo-')) || sources.some(s => s.id.startsWith('demo-'));

  function jumpToEvidence(ref: EvidenceRef) {
    const target = sessions.find(s => s.id === ref.sessionId);
    if (!target) {
      toast('Esa sesión ya no está en el historial.', 'info');
      return;
    }
    setSelectedSessionId(target.id);
    setHighlightSec(ref.atSec ?? null);
    const closestEvent = ref.eventId
      ? target.events.find(e => e.id === ref.eventId)
      : (ref.atSec !== undefined
        ? [...target.events].sort((a, b) => Math.abs(a.atSec - ref.atSec!) - Math.abs(b.atSec - ref.atSec!))[0]
        : target.events[0]);
    setSelectedEventId(closestEvent?.id ?? null);
    setTab('explore');
  }

  async function onLoadDemo() {
    const res = await loadDemoData();
    setSelectedSessionId('demo-rampa-4');
    setSelectedEventId('demo-rampa-4-e3');
    setHighlightSec(2.8);
    toast(`Ejemplo interactivo cargado: ${res.sessions} sesiones, ${res.sources} tabla CSV y ${res.rules} regla.`, 'success');
  }

  async function onClearDemo() {
    await clearDemoData();
    setSelectedEventId(null);
    setHighlightSec(null);
    toast('Ejemplo interactivo retirado.', 'info');
  }

  return (
    <Sheet title="Investigar">
      <div class="segmented" role="group" aria-label="Secciones de investigación">
        <button type="button" aria-pressed={tab === 'explore'} onClick={() => setTab('explore')}>Explorar</button>
        <button type="button" aria-pressed={tab === 'ask'} onClick={() => setTab('ask')}>Preguntar</button>
        <button type="button" aria-pressed={tab === 'rules'} onClick={() => setTab('rules')}>Mediciones</button>
        <button type="button" aria-pressed={tab === 'data'} onClick={() => setTab('data')}>Datos</button>
      </div>

      {tab === 'explore' && (
        <ExploreTab
          sessions={sessions}
          active={activeSession}
          selectedEventId={selectedEventId}
          highlightSec={highlightSec}
          hasDemo={hasDemo}
          onSelectSession={id => { setSelectedSessionId(id); setSelectedEventId(null); setHighlightSec(null); }}
          onSelectEvent={ev => { setSelectedEventId(ev.id); setHighlightSec(ev.atSec); }}
          onLoadDemo={onLoadDemo}
          onClearDemo={onClearDemo}
          onDeleteSession={async id => { await removeSession(id); toast('Sesión eliminada.', 'info'); }}
          onQuickAsk={() => setTab('ask')}
        />
      )}

      {tab === 'ask' && (
        <AskTab
          sessions={sessions}
          rules={rules}
          sources={sources}
          hypotheses={hypotheses}
          onJump={jumpToEvidence}
          onLoadDemo={onLoadDemo}
        />
      )}

      {tab === 'rules' && (
        <RulesTab
          sessions={sessions}
          rules={rules}
          activeZones={activeSession?.zones ?? []}
          onJump={jumpToEvidence}
        />
      )}

      {tab === 'data' && (
        <DataTab
          sessions={sessions}
          sources={sources}
          hypotheses={hypotheses}
          learnings={learnings}
          hardCasesCount={cases.length}
          hardCasesList={cases}
          onJump={jumpToEvidence}
        />
      )}
    </Sheet>
  );
}

/* ============================ 1. EXPLORAR ============================ */

function ExploreTab({
  sessions, active, selectedEventId, highlightSec, hasDemo,
  onSelectSession, onSelectEvent, onLoadDemo, onClearDemo, onDeleteSession, onQuickAsk,
}: {
  sessions: SessionRecord[];
  active: SessionRecord | null;
  selectedEventId: string | null;
  highlightSec: number | null;
  hasDemo: boolean;
  onSelectSession: (id: string) => void;
  onSelectEvent: (ev: SessionEvent) => void;
  onLoadDemo: () => Promise<void>;
  onClearDemo: () => Promise<void>;
  onDeleteSession: (id: string) => Promise<void>;
  onQuickAsk: () => void;
}) {
  if (!sessions.length) {
    return (
      <div class="section">
        <div class="card">
          <p class="answer-title">Tu mesa de investigación está lista</p>
          <p class="muted">
            Deja la cámara observando una escena (botón Observar) o mide una rampa o un péndulo en Medir física.
            AXIOM guarda las trayectorias completas para que puedas explorar cambios, anomalías y hacer preguntas días después.
          </p>
          <div class="row">
            <button type="button" class="btn primary grow" onClick={() => void onLoadDemo()}>Cargar ejemplo interactivo</button>
          </div>
          <p class="faint">El ejemplo incluye 4 ensayos de rampa (con desvío lateral y un freno anómalo), 1 péndulo, una tabla CSV y una regla sin código. Puedes quitarlo con un toque.</p>
        </div>
      </div>
    );
  }

  const peers = active ? sessions.filter(s => s.sceneTag === active.sceneTag && s.id !== active.id) : [];
  const mainTraj = active?.trajectories[0] ?? null;
  const activeEvent = active?.events.find(e => e.id === selectedEventId) ?? active?.events.find(e => e.severity === 'anomaly') ?? active?.events[0] ?? null;
  const markerSec = highlightSec ?? activeEvent?.atSec ?? null;

  return (
    <div class="section">
      <div class="row" style={{justifyContent: 'space-between'}}>
        <h3>Sesiones ({sessions.length})</h3>
        <div class="row">
          {hasDemo
            ? <button type="button" class="btn ghost small" onClick={() => void onClearDemo()}>Quitar ejemplo</button>
            : <button type="button" class="btn ghost small" onClick={() => void onLoadDemo()}>Cargar ejemplo</button>}
        </div>
      </div>

      <div class="quick-chips" role="group" aria-label="Elegir sesión">
        {sessions.map(s => (
          <button key={s.id} type="button" class="quick-chip" aria-pressed={active?.id === s.id} onClick={() => onSelectSession(s.id)}>
            {s.title}
            {s.summary.anomalyCount > 0 && <span class="chip-alert" aria-label="con anomalía"> · !</span>}
          </button>
        ))}
      </div>

      {active && <>
        <div class="card">
          <div class="row" style={{justifyContent: 'space-between', alignItems: 'flex-start'}}>
            <div>
              <p class="answer-title">{active.title}</p>
              <p class="faint num">{fmtDate(active.startedAt)} · escena «{active.sceneTag}»{active.sensor?.tiltDeg !== undefined ? ` · inclinación ${active.sensor.tiltDeg}°` : ''}</p>
            </div>
            <span class={'status ' + (active.summary.anomalyCount > 0 ? 'bad' : 'good')}>
              {active.summary.anomalyCount > 0 ? `${active.summary.anomalyCount} anomalía(s)` : 'normal'}
            </span>
          </div>

          {mainTraj?.ramp?.valid ? (
            <div class="stats">
              <div><strong class="num">{fmt(mainTraj.ramp.speedOls, 2)}</strong><span>m/s (OLS)</span></div>
              <div><strong class="num">{fmt(mainTraj.ramp.speedRobust, 2)}</strong><span>m/s (Theil-Sen)</span></div>
              <div><strong class="num">{mainTraj.ramp.driftedBeforeEnd ? fmt(mainTraj.ramp.lateralEndMax * 100, 1) + ' cm' : 'recto'}</strong><span>desvío final</span></div>
            </div>
          ) : mainTraj?.pendulum?.valid ? (
            <div class="stats">
              <div><strong class="num">{fmt(mainTraj.pendulum.periodZeroCross, 3)}</strong><span>período T (s)</span></div>
              <div><strong class="num">{fmt(mainTraj.pendulum.frequencyHz, 2)}</strong><span>frecuencia (Hz)</span></div>
              <div><strong class="num">{mainTraj.pendulum.equivalentLengthM ? fmt(mainTraj.pendulum.equivalentLengthM * 100, 0) + ' cm' : '—'}</strong><span>L equivalente</span></div>
            </div>
          ) : (
            <div class="stats">
              <div><strong class="num">{fmt(active.durationSec, 1)} s</strong><span>duración</span></div>
              <div><strong class="num">{active.summary.objectCount}</strong><span>objetos</span></div>
              <div><strong class="num">{Math.round(active.summary.changeScore * 100)} %</strong><span>cambio máx.</span></div>
            </div>
          )}

          <SpatialMap session={active} markerSec={markerSec} />

          {peers.length > 0 && (
            <p class="muted num">
              Comparativa con {peers.length} {peers.length === 1 ? 'otra sesión' : 'otras sesiones'} de «{active.sceneTag}»:
              {' '}duración media {fmt(peers.reduce((a, p) => a + p.durationSec, 0) / peers.length, 2)} s frente a {fmt(active.durationSec, 2)} s en esta sesión.
            </p>
          )}
        </div>

        <div class="section">
          <h3>Línea de tiempo y hallazgos ({active.events.length})</h3>
          {active.events.length === 0 ? (
            <p class="muted">No se registraron eventos relevantes en esta sesión.</p>
          ) : (
            <div class="list">
              {active.events.map(ev => (
                <button
                  key={ev.id}
                  type="button"
                  class={'timeline-item' + (activeEvent?.id === ev.id ? ' active' : '')}
                  onClick={() => onSelectEvent(ev)}
                >
                  <span class={'tl-dot ' + ev.severity} aria-hidden="true" />
                  <div>
                    <div class="title">{ev.title}</div>
                    <div class="sub num">{fmt(ev.atSec, 2)} s · {ev.detail}</div>
                  </div>
                  <span class={'status ' + (ev.severity === 'anomaly' ? 'bad' : ev.severity === 'notable' ? 'weak' : '')}>
                    {ev.severity === 'anomaly' ? 'anomalía' : ev.severity === 'notable' ? 'destacado' : 'evento'}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        {activeEvent && (
          <div class="card" aria-live="polite">
            <h3>Evidencia del instante ({fmt(activeEvent.atSec, 2)} s)</h3>
            <div class={activeEvent.thumb ? 'preview' : ''}>
              {activeEvent.thumb && <img src={activeEvent.thumb} alt={'Evidencia visual en ' + fmt(activeEvent.atSec, 2) + ' s'} />}
              <div class="section" style={{gap: '6px'}}>
                <p><strong>{activeEvent.title}</strong></p>
                <p class="muted">{activeEvent.detail}</p>
                {activeEvent.metricValue !== undefined && (
                  <p class="faint num">Medida: {fmt(activeEvent.metricValue, 3)} {activeEvent.metricUnit ?? ''}{activeEvent.zScore !== undefined ? ` · desviación z = ${activeEvent.zScore > 0 ? '+' : ''}${activeEvent.zScore.toFixed(1)}` : ''}</p>
                )}
              </div>
            </div>
            <div class="row">
              <button type="button" class="btn primary grow" onClick={onQuickAsk}>Hacer una pregunta sobre esto</button>
              {!active.id.startsWith('demo-') && (
                <button type="button" class="btn ghost small" onClick={() => void onDeleteSession(active.id)}>Borrar</button>
              )}
            </div>
          </div>
        )}
      </>}
    </div>
  );
}

/** Mapa espacial interactivo (zonas, trayectorias, rumbo inicial y marcador temporal del hallazgo activo). */
function SpatialMap({session, markerSec}: {session: SessionRecord; markerSec: number | null}) {
  const W = 320, H = 186;
  const pad = 12;
  const sx = (x: number) => pad + Math.max(0, Math.min(1, x)) * (W - pad * 2);
  const sy = (y: number) => pad + Math.max(0, Math.min(1, y)) * (H - pad * 2);

  // Punto más cercano al instante seleccionado
  let marker: {x: number; y: number; label: string} | null = null;
  if (markerSec !== null) {
    let bestDist = Infinity;
    for (const tr of session.trajectories) {
      for (const p of tr.points) {
        const d = Math.abs(p.t - markerSec);
        if (d < bestDist) { bestDist = d; marker = {x: sx(p.x), y: sy(p.y), label: `${fmt(p.t, 2)} s`}; }
      }
    }
  }

  return (
    <svg viewBox={`0 0 ${W} ${H}`} class="spatial-map" role="img" aria-label={`Mapa espacial de trayectorias y zonas de ${session.title}`}>
      <rect x={pad} y={pad} width={W - pad * 2} height={H - pad * 2} rx="8" fill="none" stroke="var(--hairline-strong)" stroke-dasharray="4 4" />
      {session.zones.map(z => (
        <g key={z.id}>
          <rect
            x={sx(z.box.x)} y={sy(z.box.y)}
            width={Math.max(8, z.box.w * (W - pad * 2))} height={Math.max(8, z.box.h * (H - pad * 2))}
            rx="6" fill="rgba(242,178,74,0.08)" stroke="rgba(242,178,74,0.45)" stroke-width="1.2"
          />
          <text x={sx(z.box.x) + 6} y={sy(z.box.y) + 14} class="map-label">{z.name}</text>
        </g>
      ))}
      {session.trajectories.map((tr, idx) => {
        if (!tr.points.length) return null;
        const poly = tr.points.map(p => `${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`).join(' ');
        const first = tr.points[0]!;
        const last = tr.points.at(-1)!;
        const stroke = idx === 0 ? 'var(--accent)' : 'var(--ok)';
        return (
          <g key={tr.id}>
            <polyline points={poly} fill="none" stroke={stroke} stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" />
            <circle cx={sx(first.x)} cy={sy(first.y)} r="3.5" fill="var(--ok)" />
            <circle cx={sx(last.x)} cy={sy(last.y)} r="3.5" fill={tr.ramp?.driftedBeforeEnd ? 'var(--danger)' : stroke} />
          </g>
        );
      })}
      {marker && (
        <g>
          <circle cx={marker.x} cy={marker.y} r="9" fill="rgba(242,178,74,0.2)" stroke="var(--accent)" stroke-width="1.8" />
          <circle cx={marker.x} cy={marker.y} r="3" fill="var(--ink)" />
          <text x={Math.min(W - 56, marker.x + 11)} y={Math.max(24, marker.y - 6)} class="map-label strong">{marker.label}</text>
        </g>
      )}
    </svg>
  );
}

/* ============================ 2. PREGUNTAR ============================ */

function AskTab({
  sessions, rules, sources, hypotheses, onJump, onLoadDemo,
}: {
  sessions: SessionRecord[];
  rules: WatchRule[];
  sources: ReturnType<typeof liveSources.peek>;
  hypotheses: ReturnType<typeof liveHypotheses.peek>;
  onJump: (ref: EvidenceRef) => void;
  onLoadDemo: () => Promise<void>;
}) {
  const [question, setQuestion] = useState('');
  const [localRes, setLocalRes] = useState<InvestigationResult | null>(null);
  const [remoteRes, setRemoteRes] = useState<{answer: InvestigateAnswer; model: string; cost: number | null; cached: boolean} | null>(null);
  const [askingRemote, setAskingRemote] = useState(false);
  const [remoteError, setRemoteError] = useState('');

  const digest = useMemo(() => buildInvestigationDigest(question || 'Resumen general', sessions, sources, rules, hypotheses), [question, sessions, sources, rules, hypotheses]);
  const signedIn = Boolean(currentUser());

  function runLocal(qText: string) {
    const cleanQ = qText.trim();
    if (!cleanQ) return;
    setQuestion(cleanQ);
    setRemoteRes(null);
    setRemoteError('');
    const result = investigateLocally(cleanQ, sessions, sources, rules, hypotheses);
    setLocalRes(result);
  }

  async function runMistral() {
    const cleanQ = question.trim();
    if (!cleanQ) return;
    setAskingRemote(true);
    setRemoteError('');
    try {
      const resp = await investigateRemote(cleanQ, digest);
      setRemoteRes({answer: resp.answer, model: resp.model, cost: resp.cost, cached: resp.cached});
    } catch (err) {
      setRemoteError((err as Error).message);
    } finally {
      setAskingRemote(false);
    }
  }

  async function saveSuggestedHyp(title: string, statement: string, source: 'axiom' | 'mistral') {
    await addHypothesis({title, statement, source, status: 'open', evidenceSessionIds: sessions.slice(0, 3).map(s => s.id)});
    toast('Hipótesis guardada en Datos.', 'success');
  }

  return (
    <div class="section">
      {!sessions.length && (
        <div class="card">
          <p class="muted">Aún no hay sesiones guardadas para investigar. Carga el ejemplo interactivo para probar preguntas retroactivas ahora mismo.</p>
          <button type="button" class="btn primary" onClick={() => void onLoadDemo()}>Cargar ejemplo interactivo</button>
        </div>
      )}

      <div class="field">
        <label for="inv-q">Pregunta sobre tus sesiones, trayectorias o tablas CSV</label>
        <div class="row">
          <input
            id="inv-q"
            class="input grow"
            value={question}
            placeholder="Ej.: ¿Se desviaba el coche antes de llegar al final?"
            onInput={e => setQuestion((e.target as HTMLInputElement).value)}
            onKeyDown={e => { if (e.key === 'Enter') runLocal(question); }}
          />
          <button type="button" class="btn primary" aria-label="Investigar pregunta" onClick={() => runLocal(question)}><IconSend /></button>
        </div>
      </div>

      <div class="quick-chips" role="group" aria-label="Preguntas rápidas">
        {QUICK_QUESTIONS.map(q => (
          <button key={q} type="button" class="quick-chip" onClick={() => runLocal(q)}>{q}</button>
        ))}
      </div>

      {localRes && (
        <div class="card" aria-live="polite">
          <div class="row" style={{justifyContent: 'space-between'}}>
            <span class="status good">Cálculo local · 0,00 USD</span>
            <span class="faint num">{localRes.evidence.length} cita(s)</span>
          </div>
          <p class="answer-title">{localRes.answer}</p>
          {localRes.findings.length > 0 && (
            <ul class="bullets">
              {localRes.findings.map((f, i) => <li key={i}>{f}</li>)}
            </ul>
          )}
          {localRes.evidence.length > 0 && (
            <div class="section" style={{gap: '8px'}}>
              <h3>Evidencia que lo sostiene (toca para abrir)</h3>
              <div class="evidence-list">
                {localRes.evidence.map((ev, i) => (
                  <button key={i} type="button" class="evidence-btn" onClick={() => onJump(ev)}>
                    <strong>{ev.sessionTitle}{ev.atSec !== undefined ? ` · ${fmt(ev.atSec, 2)} s` : ''}</strong>
                    <span class="faint">{ev.note}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
          {localRes.suggestedHypothesis && (
            <div class="row">
              <button type="button" class="btn small" onClick={() => void saveSuggestedHyp(localRes.suggestedHypothesis!.title, localRes.suggestedHypothesis!.statement, 'axiom')}>
                Guardar hipótesis: {localRes.suggestedHypothesis.title}
              </button>
            </div>
          )}
          {localRes.nextObservation && <p class="faint">Siguiente observación sugerida: {localRes.nextObservation}</p>}

          <details class="panel">
            <summary>Profundizar con Mistral (vista previa de datos)</summary>
            <div class="panel-body">
              <p class="muted">Solo se envía este resumen estructurado de mediciones (sin fotos ni metadatos personales). Usa `ministral-14b-2512` dentro del tope de 1,00 USD.</p>
              <pre class="payload">{(() => { try { return JSON.stringify(JSON.parse(digest), null, 2); } catch { return digest; } })()}</pre>
              {remoteError && <p style={{color: 'var(--danger)'}}>{remoteError}</p>}
              <button
                type="button"
                class="btn primary"
                disabled={!signedIn || !online.value || askingRemote || !question.trim()}
                onClick={() => void runMistral()}
              >
                {askingRemote ? 'Consultando a Mistral…' : !signedIn ? 'Inicia sesión en Ajustes para usar Mistral' : !online.value ? 'Sin conexión' : 'Enviar resumen a Mistral'}
              </button>
            </div>
          </details>
        </div>
      )}

      {remoteRes && (
        <div class="card" aria-live="polite">
          <div class="row" style={{justifyContent: 'space-between'}}>
            <span class="status hypothesis">Mistral ({remoteRes.model})</span>
            <span class="faint num">{remoteRes.cached ? 'caché · 0 USD' : remoteRes.cost !== null ? formatMicroUsd(remoteRes.cost) : ''}</span>
          </div>
          {remoteRes.answer.refusal ? (
            <p class="warn">{remoteRes.answer.refusal}</p>
          ) : <>
            <p>{remoteRes.answer.answer}</p>
            {remoteRes.answer.findings.length > 0 && (
              <ul class="bullets">{remoteRes.answer.findings.map((f, i) => <li key={i}>{f}</li>)}</ul>
            )}
            {remoteRes.answer.evidence_refs.length > 0 && (
              <div class="evidence-list">
                {remoteRes.answer.evidence_refs.map((r, i) => {
                  const sec = Number(String(r.at_sec).replace(',', '.'));
                  return (
                    <button key={i} type="button" class="evidence-btn" onClick={() => onJump({
                      sessionId: r.session_id,
                      sessionTitle: sessions.find(s => s.id === r.session_id)?.title ?? r.session_id,
                      atSec: Number.isFinite(sec) ? sec : undefined,
                      metric: r.metric,
                      note: r.note,
                    })}>
                      <strong>{r.session_id}{r.at_sec ? ` · ${r.at_sec} s` : ''}</strong>
                      <span class="faint">{r.metric ? `${r.metric}: ` : ''}{r.note}</span>
                    </button>
                  );
                })}
              </div>
            )}
            {remoteRes.answer.hypotheses.map((h, i) => (
              <div key={i} class="row" style={{justifyContent: 'space-between'}}>
                <span class="muted"><strong>Hipótesis:</strong> {h.title} — {h.statement}</span>
                <button type="button" class="btn small" onClick={() => void saveSuggestedHyp(h.title, h.statement, 'mistral')}>Guardar</button>
              </div>
            ))}
            {remoteRes.answer.next_observation && <p class="faint">Próxima prueba sugerida: {remoteRes.answer.next_observation}</p>}
          </>}
        </div>
      )}
    </div>
  );
}

/* ============================ 3. MEDICIONES SIN CÓDIGO ============================ */

function RulesTab({
  sessions, rules, activeZones, onJump,
}: {
  sessions: SessionRecord[];
  rules: WatchRule[];
  activeZones: SessionRecord['zones'];
  onJump: (ref: EvidenceRef) => void;
}) {
  const [text, setText] = useState('');
  const [listening, setListening] = useState(false);
  const [replay, setReplay] = useState<{ruleName: string; hits: {session: SessionRecord; hit: RuleEvalHit}[]} | null>(null);

  const preview = useMemo(() => text.trim().length >= 6 ? compileNaturalRule(text, activeZones) : null, [text, activeZones]);
  const SpeechCtor = typeof window !== 'undefined'
    ? ((window as unknown as {SpeechRecognition?: new () => SpeechRec; webkitSpeechRecognition?: new () => SpeechRec}).SpeechRecognition
      ?? (window as unknown as {webkitSpeechRecognition?: new () => SpeechRec}).webkitSpeechRecognition)
    : undefined;

  function dictate() {
    if (!SpeechCtor || listening) return;
    try {
      const rec = new SpeechCtor();
      rec.lang = 'es-ES';
      rec.interimResults = false;
      rec.maxAlternatives = 1;
      setListening(true);
      rec.onresult = ev => {
        const spoken = ev.results?.[0]?.[0]?.transcript ?? '';
        if (spoken) setText(spoken);
      };
      rec.onerror = () => setListening(false);
      rec.onend = () => setListening(false);
      rec.start();
    } catch {
      setListening(false);
    }
  }

  async function saveNewRule() {
    if (!text.trim()) return;
    const rule = await addNaturalRule(text, activeZones);
    setText('');
    toast(`Regla «${rule.name}» guardada.`, 'success');
  }

  function runRetroactive(rule: WatchRule) {
    const baseline: number[] = [];
    const ordered = [...sessions].sort((a, b) => a.startedAt - b.startedAt);
    const hits: {session: SessionRecord; hit: RuleEvalHit}[] = [];
    for (const s of ordered) {
      const res = evaluateRuleOnSession(rule, s, baseline);
      for (const h of res) {
        hits.push({session: s, hit: h});
        if (Number.isFinite(h.value)) baseline.push(h.value);
      }
    }
    setReplay({ruleName: rule.name, hits});
  }

  return (
    <div class="section">
      <div class="card">
        <div class="field">
          <label for="rule-text">Describe una medición en tus palabras (sin programar)</label>
          <textarea
            id="rule-text"
            class="input"
            value={text}
            placeholder="Ej.: Cada vez que una pieza cruce la zona A, mide cuánto tarda en llegar al final y avísame si se sale de lo habitual"
            onInput={e => setText((e.target as HTMLTextAreaElement).value)}
          />
        </div>

        <div class="quick-chips" role="group" aria-label="Ejemplos de reglas">
          {QUICK_RULES.map(r => (
            <button key={r} type="button" class="quick-chip" onClick={() => setText(r)}>{r.slice(0, 52)}…</button>
          ))}
        </div>

        {preview && (
          <div class="rule-preview">
            <strong>Regla compilada: {preview.name}</strong>
            <span class="faint">
              Disparador: {preview.trigger} · Mide: {preview.measure} · Alerta: {preview.condition === 'anomaly_zscore' ? `fuera de lo habitual (|z| ≥ ${preview.threshold})` : `${preview.condition} ${preview.threshold}`}
              {preview.objectFilter ? ` · Filtro: «${preview.objectFilter}»` : ''}
            </span>
          </div>
        )}

        <div class="row">
          <button type="button" class="btn primary grow" disabled={!text.trim()} onClick={() => void saveNewRule()}>Guardar medición</button>
          {SpeechCtor && (
            <button type="button" class="btn small" title="Dictar medición por voz" onClick={dictate}>
              <IconMic />{listening ? 'Escuchando…' : 'Hablar'}
            </button>
          )}
        </div>
      </div>

      <div class="section">
        <h3>Reglas guardadas ({rules.length})</h3>
        {rules.length === 0 ? (
          <p class="muted">Todavía no has creado reglas. Las reglas guardadas funcionan en directo al observar y también sobre sesiones pasadas.</p>
        ) : (
          <div class="list">
            {rules.map(r => (
              <div key={r.id} class="card-row">
                <div class="section" style={{gap: '4px'}}>
                  <div class="row" style={{justifyContent: 'space-between'}}>
                    <strong>{r.name}</strong>
                    <span class={'status ' + (r.enabled ? 'good' : '')}>{r.enabled ? 'activa' : 'pausada'}</span>
                  </div>
                  <p class="muted">{r.naturalText}</p>
                  <p class="faint num">Histórico habitual: {r.baselineValues.length} medición(es) · {r.measure} ({r.condition})</p>
                  <div class="row" style={{marginTop: '4px'}}>
                    <button type="button" class="btn small" onClick={() => runRetroactive(r)}>Probar en sesiones pasadas</button>
                    <button type="button" class="btn ghost small" onClick={() => void toggleRule(r.id)}>{r.enabled ? 'Pausar' : 'Activar'}</button>
                    <button type="button" class="btn ghost small" onClick={() => void removeRule(r.id)}>Borrar</button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {replay && (
        <div class="card" aria-live="polite">
          <h3>Resultado retroactivo · {replay.ruleName}</h3>
          {replay.hits.length === 0 ? (
            <p class="muted">No hubo coincidencias de esta regla en las sesiones guardadas.</p>
          ) : (
            <div class="evidence-list">
              {replay.hits.map(({session, hit}, idx) => (
                <button key={idx} type="button" class="evidence-btn" onClick={() => onJump({
                  sessionId: session.id, sessionTitle: session.title, atSec: hit.atSec, note: hit.summary,
                })}>
                  <div class="row" style={{justifyContent: 'space-between', width: '100%'}}>
                    <strong>{session.title} · {fmt(hit.atSec, 2)} s</strong>
                    <span class={'status ' + (hit.alert ? 'bad' : 'good')}>{hit.alert ? 'alerta' : 'habitual'}</span>
                  </div>
                  <span class="faint">{hit.summary}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* ============================ 4. DATOS, HIPÓTESIS Y APRENDIZAJE ============================ */

function DataTab({
  sessions, sources, hypotheses, learnings, hardCasesCount, hardCasesList, onJump,
}: {
  sessions: SessionRecord[];
  sources: ReturnType<typeof liveSources.peek>;
  hypotheses: ReturnType<typeof liveHypotheses.peek>;
  learnings: ReturnType<typeof liveLearnings.peek>;
  hardCasesCount: number;
  hardCasesList: ReturnType<typeof hardCases.peek>;
  onJump: (ref: EvidenceRef) => void;
}) {
  const [csvName, setCsvName] = useState('medidas.csv');
  const [csvText, setCsvText] = useState('');
  const [sceneLink, setSceneLink] = useState('');
  const [hypTitle, setHypTitle] = useState('');
  const [hypStmt, setHypStmt] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);

  const correlations = useMemo(() => correlateSourcesWithSessions(sources, sessions), [sources, sessions]);
  const clusters = useMemo(() => clusterHardCases(hardCasesList), [hardCasesList]);

  async function onImportCsv() {
    try {
      const rec = await addCsvSource(csvName, csvText, sceneLink || undefined);
      setCsvText('');
      toast(`Tabla «${rec.name}» importada (${rec.rows.length} filas).`, 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function onPickCsvFile(file: File | undefined) {
    if (!file) return;
    const text = await file.text();
    setCsvName(file.name);
    setCsvText(text);
  }

  async function onDiscover() {
    const added = await runPatternDiscovery();
    toast(added.length ? `${added.length} patrón(es) nuevo(s) propuesto(s) como hipótesis.` : 'No hay patrones nuevos pendientes con los datos actuales.', 'info');
  }

  async function onCreateHypothesis() {
    if (!hypTitle.trim() || !hypStmt.trim()) return;
    await addHypothesis({
      title: hypTitle.trim(),
      statement: hypStmt.trim(),
      source: 'user',
      status: 'open',
      evidenceSessionIds: sessions.slice(0, 3).map(s => s.id),
    });
    setHypTitle('');
    setHypStmt('');
    toast('Hipótesis registrada.', 'success');
  }

  async function onProposeCycle() {
    const cycle = await runLearningCycle();
    if (!cycle) {
      toast('Aún no hay casos repetidos ni hallazgos retroactivos nuevos que proponer.', 'info');
      return;
    }
    toast(`Propuesta generada: ${cycle.title}`, 'success');
  }

  return (
    <div class="section">
      {/* Fuentes CSV y correlaciones */}
      <div class="card">
        <h3>Fuentes externas (CSV / hojas de cálculo)</h3>
        <p class="muted">Cruza tus sesiones de cámara con variables externas (ángulo, masa, temperatura, horario). AXIOM calcula la correlación de Pearson automáticamente.</p>
        <div class="row">
          <input aria-label="Nombre de la tabla CSV" class="input grow" value={csvName} onInput={e => setCsvName((e.target as HTMLInputElement).value)} placeholder="nombre.csv" />
          <button type="button" class="btn small" onClick={() => fileRef.current?.click()}>Elegir archivo</button>
          <input ref={fileRef} type="file" accept=".csv,.tsv,.txt" hidden onChange={e => { void onPickCsvFile((e.target as HTMLInputElement).files?.[0]); (e.target as HTMLInputElement).value = ''; }} />
        </div>
        <textarea
          aria-label="Contenido CSV"
          class="input"
          value={csvText}
          placeholder="session_id,inclinacion_deg&#10;demo-rampa-1,10&#10;demo-rampa-2,15"
          onInput={e => setCsvText((e.target as HTMLTextAreaElement).value)}
        />
        <div class="row">
          <input aria-label="Etiqueta de escena opcional" class="input grow" value={sceneLink} onInput={e => setSceneLink((e.target as HTMLInputElement).value)} placeholder="Etiqueta de escena (opcional)" />
          <button type="button" class="btn primary" disabled={!csvText.trim()} onClick={() => void onImportCsv()}>Importar CSV</button>
        </div>

        {sources.length > 0 && (
          <div class="list">
            {sources.map(src => (
              <div key={src.id} class="card-row">
                <div class="row" style={{justifyContent: 'space-between'}}>
                  <div>
                    <strong>{src.name}</strong>
                    <div class="sub num">{src.rows.length} filas · columnas: {src.columns.join(', ')}</div>
                  </div>
                  <button type="button" class="btn ghost small" onClick={() => void removeSource(src.id)}>Borrar</button>
                </div>
              </div>
            ))}
          </div>
        )}

        {correlations.length > 0 && (
          <div class="section" style={{gap: '6px'}}>
            <h3>Correlaciones detectadas ({correlations.length})</h3>
            {correlations.map((c, i) => (
              <div key={i} class="rule-preview">
                <div class="row" style={{justifyContent: 'space-between'}}>
                  <strong>{c.column} ↔ {c.metric}</strong>
                  <span class={'status ' + (c.strength === 'fuerte' ? 'good' : 'weak')}>r = {c.r >= 0 ? '+' : ''}{c.r.toFixed(2)} ({c.strength})</span>
                </div>
                <span class="faint num">{c.sourceName} · {c.n} sesiones emparejadas · {c.summary}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Hipótesis y predicciones */}
      <div class="card">
        <div class="row" style={{justifyContent: 'space-between'}}>
          <h3>Hipótesis y predicciones ({hypotheses.length})</h3>
          <button type="button" class="btn small" onClick={() => void onDiscover()}>Buscar patrones</button>
        </div>

        {hypotheses.length === 0 ? (
          <p class="muted">Cuando AXIOM detecte patrones entre sesiones o fuentes, aparecerán aquí como hipótesis contrastables.</p>
        ) : (
          <div class="list">
            {hypotheses.map(h => (
              <div key={h.id} class="card-row">
                <div class="section" style={{gap: '6px'}}>
                  <div class="row" style={{justifyContent: 'space-between'}}>
                    <strong>{h.title}</strong>
                    <span class={'status ' + (h.status === 'supported' ? 'good' : h.status === 'refuted' ? 'bad' : 'weak')}>
                      {h.status === 'supported' ? 'apoyada' : h.status === 'refuted' ? 'refutada' : h.status === 'inconclusive' ? 'dudosa' : 'abierta'}
                    </span>
                  </div>
                  <p class="muted">{h.statement}</p>
                  {h.prediction && (
                    <p class="faint num">
                      Predicción: {h.prediction.metric} en [{h.prediction.expectedRange[0]}, {h.prediction.expectedRange[1]}] {h.prediction.unit}
                      {h.prediction.actualValue !== undefined && ` · Medido: ${fmt(h.prediction.actualValue, 2)} ${h.prediction.unit} (${h.prediction.matched ? 'coincide' : 'no coincide'})`}
                    </p>
                  )}
                  <div class="row">
                    <button type="button" class="btn ghost small" onClick={() => void updateHypothesisStatus(h.id, 'supported')}>Apoyar</button>
                    <button type="button" class="btn ghost small" onClick={() => void updateHypothesisStatus(h.id, 'refuted')}>Refutar</button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}

        <details class="panel">
          <summary>Añadir hipótesis manual</summary>
          <div class="panel-body">
            <input aria-label="Título de la hipótesis" class="input" value={hypTitle} onInput={e => setHypTitle((e.target as HTMLInputElement).value)} placeholder="Título breve" />
            <textarea aria-label="Enunciado de la hipótesis" class="input" value={hypStmt} onInput={e => setHypStmt((e.target as HTMLTextAreaElement).value)} placeholder="¿Qué esperas comprobar en las próximas sesiones?" />
            <button type="button" class="btn primary" disabled={!hypTitle.trim() || !hypStmt.trim()} onClick={() => void onCreateHypothesis()}>Guardar hipótesis</button>
          </div>
        </details>
      </div>

      {/* Aprendizaje recurrente sin convertir al usuario en entrenador */}
      <div class="card">
        <div class="row" style={{justifyContent: 'space-between'}}>
          <h3>Aprendizaje recurrente auditado</h3>
          <span class="faint num">{hardCasesCount} caso(s) dudoso(s)</span>
        </div>
        <p class="muted">
          AXIOM recopila en silencio observaciones ambiguas y re-analiza sesiones antiguas cuando mejora. Cada propuesta muestra antes/después y permite volver atrás con un toque.
        </p>
        {clusters.length > 0 && (
          <p class="faint">Familias ambiguas detectadas: {clusters.slice(0, 3).map(c => `${c.label} (${c.count})`).join(', ')}.</p>
        )}
        <button type="button" class="btn primary" onClick={() => void onProposeCycle()}>Analizar y re-escanear sesiones</button>

        {learnings.length > 0 && (
          <div class="list">
            {learnings.map(c => (
              <div key={c.id} class="card-row">
                <div class="section" style={{gap: '6px'}}>
                  <div class="row" style={{justifyContent: 'space-between'}}>
                    <strong>{c.title}</strong>
                    <span class={'status ' + (c.status === 'adopted' ? 'good' : c.status === 'reverted' ? 'bad' : 'weak')}>
                      {c.status === 'adopted' ? 'adoptada' : c.status === 'reverted' ? 'revertida' : 'propuesta'}
                    </span>
                  </div>
                  <p class="muted">{c.explanation}</p>
                  <p class="faint num">Antes: {c.beforeMetric} · Después: {c.afterMetric}</p>
                  {c.retroactiveFindings.length > 0 && (
                    <div class="evidence-list">
                      {c.retroactiveFindings.slice(0, 3).map((rf, idx) => (
                        <button key={idx} type="button" class="evidence-btn" onClick={() => onJump({
                          sessionId: rf.sessionId, sessionTitle: rf.sessionTitle, atSec: rf.atSec, note: rf.note,
                        })}>
                          <strong>{rf.sessionTitle} · {fmt(rf.atSec, 2)} s</strong>
                          <span class="faint">{rf.note}</span>
                        </button>
                      ))}
                    </div>
                  )}
                  <div class="row">
                    {c.status !== 'adopted' && (
                      <button type="button" class="btn primary small" onClick={() => void adoptLearningCycle(c.id)}>Adoptar mejora</button>
                    )}
                    {c.status === 'adopted' && (
                      <button type="button" class="btn ghost small" onClick={() => void revertLearningCycle(c.id)}>Volver atrás</button>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

interface SpeechRec {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((ev: {results?: ArrayLike<ArrayLike<{transcript?: string}>>}) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
}
