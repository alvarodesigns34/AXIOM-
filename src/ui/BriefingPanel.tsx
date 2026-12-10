// Panel de Informes de Inteligencia y Grafo Ontológico de AXIOM.
// Convierte una grabación y las fuentes del dossier en un informe instantáneo en local (cronología, capítulos e
// inventario calculados en el dispositivo) ampliable con Mistral Large 4, que «ve» el vídeo mediante hojas de contacto
// con la marca de tiempo impresa y fotogramas clave (nunca en Calle agregada). Citas tocables al segundo exacto,
// grafo de relaciones y exportación HTML/PDF o Markdown. El último informe de Mistral se guarda por sesión.
import {useEffect, useMemo, useState} from 'preact/hooks';
import type {DataSourceRecord, EvidenceRef, HypothesisRecord, SessionRecord, WatchRule} from '../intelligence/types.ts';
import {
  buildLocalBriefing, exportBriefingHtml, exportBriefingMarkdown, generateFrontierBriefing,
  selectCleanKeyframes, type IntelligenceBriefing, CLAIM_LABEL, VERDICT_LABEL, intervalText,
} from '../intelligence/briefing.ts';
import {buildKnowledgeGraph} from '../intelligence/ontology.ts';
import {extractVideoKeyframes, pickKeyframeTimes} from '../intelligence/video.ts';
import {ensureVideoScan} from '../intelligence/videoscan.ts';
import {OntologyGraph} from './OntologyGraph.tsx';
import {ScanLanes} from './ScanLanes.tsx';
import {AskRecording} from './AskRecording.tsx';
import {ReviewPanel} from './ReviewPanel.tsx';
import type {ReviewState} from '../intelligence/review.ts';
import {currentUser, formatMicroUsd} from '../cloud/client.ts';
import {online, toast} from '../app/state.ts';
import {IconCheck, IconDownload, IconGraph, IconReport} from './icons.tsx';

interface Props {
  sessions: SessionRecord[];
  activeSession: SessionRecord | null;
  sources: DataSourceRecord[];
  rules: WatchRule[];
  hypotheses: HypothesisRecord[];
  onJump: (ref: EvidenceRef) => void;
  onSelectSession: (sessionId: string) => void;
  onLoadDemo: () => Promise<void>;
}

const STORE_PREFIX = 'axiom.informe.';

/** Último informe de Mistral de una sesión (guardado en este dispositivo). */
export function storedBriefing(sessionId: string | null | undefined): IntelligenceBriefing | null {
  if (!sessionId || typeof localStorage === 'undefined') return null;
  try { return JSON.parse(localStorage.getItem(STORE_PREFIX + sessionId) ?? 'null') as IntelligenceBriefing | null; } catch { return null; }
}
function storeBriefing(b: IntelligenceBriefing) {
  if (!b.sessionId || typeof localStorage === 'undefined') return;
  try { localStorage.setItem(STORE_PREFIX + b.sessionId, JSON.stringify(b)); } catch { /* cuota llena: el informe sigue en pantalla */ }
}

const fmtSec = (s?: number) => s === undefined ? '' : s >= 60 ? `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, '0').replace('.', ',')}` : `${s.toFixed(1).replace('.', ',')} s`;

function downloadText(filename: string, content: string, mime: string) {
  const blob = new Blob([content], {type: mime});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function BriefingPanel({sessions, activeSession, sources, rules, hypotheses, onJump, onSelectSession, onLoadDemo}: Props) {
  const [view, setView] = useState<'briefing' | 'graph'>('briefing');
  const [customFocus, setCustomFocus] = useState('');
  const [includeKeyframes, setIncludeKeyframes] = useState(true);
  const [remoteBrief, setRemoteBrief] = useState<IntelligenceBriefing | null>(() => storedBriefing(activeSession?.id));
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState('');
  const [error, setError] = useState('');
  const [sheetsSeen, setSheetsSeen] = useState<string[]>([]);

  // Al cambiar de sesión se recupera su último informe de Mistral (si existe) y se olvidan las hojas mostradas.
  useEffect(() => { setRemoteBrief(storedBriefing(activeSession?.id)); setSheetsSeen([]); }, [activeSession?.id]);

  const localBrief = useMemo(
    () => buildLocalBriefing(sessions, sources, rules, hypotheses, activeSession?.id ?? null),
    [sessions, sources, rules, hypotheses, activeSession?.id],
  );
  const graph = useMemo(
    () => buildKnowledgeGraph(sessions, sources, rules, hypotheses),
    [sessions, sources, rules, hypotheses],
  );

  const activeBrief = remoteBrief ?? localBrief;
  const availableKeyframes = selectCleanKeyframes(activeSession, includeKeyframes);
  const canUseCloud = Boolean(currentUser() && online.value);
  const hasVideo = Boolean(activeSession && activeSession.privacyMode !== 'aggregate' && activeSession.videoName);

  async function onScan() {
    if (!activeSession) return;
    setBusy(true); setError('');
    try {
      const next = await ensureVideoScan(activeSession, (_, label) => setProgress(label));
      toast(next.videoScan ? `Grabación analizada: ${next.videoScan.samples.length} instantes y ${next.videoScan.inventory.length} tipo(s) de objeto.` : 'El vídeo no está en este dispositivo.', next.videoScan ? 'success' : 'info');
    } catch (err) {
      setError((err as Error).message || 'No se pudo analizar la grabación.');
    } finally { setBusy(false); setProgress(''); }
  }

  async function onGenerateMistral() {
    if (!sessions.length) return;
    setBusy(true);
    setError('');
    try {
      // Con vídeo en el dispositivo (modo personal): cronología local + hojas de contacto + 2 fotogramas clave.
      let keyframes: string[] | undefined;
      let contactSheets: string[] | undefined;
      let focusSessions = sessions;
      if (includeKeyframes && activeSession && hasVideo) {
        const scanned = await ensureVideoScan(activeSession, (_, label) => setProgress(label)).catch(() => activeSession);
        focusSessions = sessions.map(x => x.id === scanned.id ? scanned : x);
        setProgress('Preparando hojas de contacto…');
        const {buildContactSheets} = await import('../intelligence/videoscan.ts');
        const sheets = await buildContactSheets(scanned, {scan: scanned.videoScan, sheets: 3, onProgress: f => setProgress(`Preparando hojas de contacto ${Math.round(f * 100)} %`)}).catch(() => []);
        contactSheets = sheets.map(x => x.dataUrl);
        setSheetsSeen(contactSheets);
        keyframes = await extractVideoKeyframes(activeSession.id, pickKeyframeTimes(activeSession)).catch(() => undefined);
      }
      setProgress(`Mistral Large 4 está viendo la grabación${contactSheets?.length ? ` (${contactSheets.length} hojas de contacto)` : ''}…`);
      const res = await generateFrontierBriefing({
        sessions: focusSessions,
        sources,
        rules,
        hypotheses,
        focusSessionId: activeSession?.id ?? null,
        customFocus: customFocus.trim() || undefined,
        includeKeyframes,
        keyframes,
        contactSheets,
      });
      setRemoteBrief(res);
      storeBriefing(res);
      toast(`Informe elaborado por ${res.model ?? 'Mistral Large 4'}.`, 'success');
    } catch (err) {
      setError((err as Error).message || 'No se pudo generar el informe con Mistral Large 4.');
    } finally {
      setBusy(false);
      setProgress('');
    }
  }

  /** Informe final a partir de la revisión completa por tramos (sin volver a enviar imágenes: ya las vio tramo a tramo). */
  async function onSynthesize(review: ReviewState) {
    setError('');
    try {
      const res = await generateFrontierBriefing({
        sessions, sources, rules, hypotheses, focusSessionId: activeSession?.id ?? null,
        customFocus: customFocus.trim() || undefined, includeKeyframes: false, review,
      });
      setRemoteBrief(res);
      storeBriefing(res);
      toast(`Informe final elaborado con el ${Math.round((res.coverage?.fraction ?? 0) * 100)} % de la grabación revisado.`, 'success');
    } catch (err) {
      setError((err as Error).message || 'No se pudo redactar el informe final.');
    }
  }

  const jump = (atSec: number | undefined, note: string) => activeSession && onJump({sessionId: activeSession.id, sessionTitle: activeSession.title, atSec, note});

  if (!sessions.length) {
    return (
      <div class="card hero-card">
        <span class="eyebrow">Inteligencia y síntesis</span>
        <p class="answer-title">Informes automáticos y grafo de relaciones</p>
        <p class="muted">
          Importa un vídeo de calle o experimento, o carga las sesiones de ejemplo para generar un informe ejecutivo con métricas de flujo, anomalías citables al segundo y grafo ontológico interactivo.
        </p>
        <div class="row">
          <button type="button" class="btn primary" onClick={() => void onLoadDemo()}>Cargar ejemplo interactivo</button>
        </div>
      </div>
    );
  }

  return (
    <div class="section">
      <div class="row-between">
        <div class="segmented" role="group" aria-label="Vista de inteligencia" style={{minWidth: '240px'}}>
          <button type="button" aria-pressed={view === 'briefing'} onClick={() => setView('briefing')}>
            Informe
          </button>
          <button type="button" aria-pressed={view === 'graph'} onClick={() => setView('graph')}>
            Grafo ({graph.nodes.length})
          </button>
        </div>
        <div class="row">
          <button
            type="button"
            class="btn small ghost"
            onClick={() => {
              downloadText(`axiom-informe-${new Date().toISOString().slice(0, 10)}.html`, exportBriefingHtml(activeBrief), 'text/html;charset=utf-8');
              toast('Informe HTML/PDF descargado.', 'success');
            }}
          >
            <IconDownload />Exportar HTML / PDF
          </button>
          <button
            type="button"
            class="btn small ghost"
            onClick={() => {
              const md = exportBriefingMarkdown(activeBrief);
              if (navigator.clipboard?.writeText) {
                void navigator.clipboard.writeText(md).then(() => toast('Informe Markdown copiado.', 'success'));
              } else {
                downloadText(`axiom-informe-${new Date().toISOString().slice(0, 10)}.md`, md, 'text/markdown;charset=utf-8');
                toast('Informe Markdown descargado.', 'success');
              }
            }}
          >
            Markdown
          </button>
        </div>
      </div>

      {view === 'graph' ? (
        <div class="card">
          <div class="row-between">
            <div>
              <span class="eyebrow"><IconGraph /> Grafo ontológico vivo</span>
              <p class="answer-title">Entidades, medidas y procedencia</p>
            </div>
            <span class="status num">{graph.nodes.length} nodos · {graph.summary.edges} vínculos</span>
          </div>
          <p class="faint">Toca cualquier entidad para inspeccionar sus relaciones derivadas y saltar a la evidencia que la respalda.</p>
          <OntologyGraph
            graph={graph}
            selectedSessionId={activeSession?.id ?? null}
            onSelectSession={id => {
              onSelectSession(id);
              onJump({sessionId: id, sessionTitle: sessions.find(s => s.id === id)?.title ?? 'Sesión', note: 'Abierta desde el grafo ontológico'});
            }}
          />
        </div>
      ) : (
        <>
          {hasVideo && activeSession && (
            <ReviewPanel session={activeSession} canUseCloud={canUseCloud} onJump={(t, note) => jump(t, note)} onSaved={() => {}} onSynthesize={onSynthesize} />
          )}
          {/* Barra de generación con Mistral Large 4 (frontera) */}
          <div class="card briefing-hero">
            <div class="row-between">
              <div>
                <span class="eyebrow"><IconReport /> {activeBrief.source === 'mistral_frontier'
                  ? `Informe de Mistral · ${new Date(activeBrief.createdAt).toLocaleString('es-ES', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'})}`
                  : 'Informe de inteligencia local'}</span>
                <p class="answer-title">{activeBrief.title}</p>
              </div>
              <div class="row">
                <span class={`status ${activeBrief.confidence === 'alta' ? 'good' : activeBrief.confidence === 'media' ? 'hypothesis' : ''}`}>
                  Confianza {activeBrief.confidence}
                </span>
                {activeBrief.source === 'mistral_frontier' && (
                  <span class="faint num">
                    {activeBrief.model ?? 'mistral-large-4-0'}
                    {activeBrief.cached ? ' · caché 0 $' : activeBrief.costMicroUsd != null ? ' · ' + formatMicroUsd(activeBrief.costMicroUsd) : ''}
                  </span>
                )}
              </div>
            </div>

            {activeBrief.coverage && (
              <p class="cov-badge num" role="note">
                Basado en la revisión de Mistral del {Math.round(activeBrief.coverage.fraction * 100)} % de la grabación
                ({activeBrief.coverage.framesSent} fotogramas, {activeBrief.coverage.segmentsDone} tramos{activeBrief.coverage.gaps.length ? `, ${activeBrief.coverage.gaps.length} intervalo(s) sin evidencia` : ''}).
              </p>
            )}
            <p style={{fontSize: '15.5px', lineHeight: '1.55'}}>{activeBrief.executiveSummary}</p>
            <p class="muted" style={{fontSize: '14px'}}>{activeBrief.situationPicture}</p>

            {/* KPIs */}
            <div class="briefing-kpis">
              {activeBrief.keyMetrics.map((m, i) => (
                <div key={i} class="kpi-tile">
                  <span class="kpi-label">{m.label}</span>
                  <strong class="kpi-value num">{m.value}</strong>
                  <span class="kpi-sub">{m.context}</span>
                </div>
              ))}
            </div>

            {/* Elevar con Mistral Large 4 */}
            <div class="frontier-bar">
              <div class="field">
                <label htmlFor="briefing-focus">¿En qué quieres que se fije Mistral? (opcional)</label>
                <input
                  id="briefing-focus"
                  class="input"
                  value={customFocus}
                  onInput={e => setCustomFocus((e.target as HTMLInputElement).value)}
                  placeholder="Ej.: ¿qué objetos cambian de sitio y cuándo?"
                />
              </div>
              <div class="row" style={{justifyContent: 'space-between', width: '100%'}}>
                <label class="check" style={{fontSize: '13px'}}>
                  <input
                    type="checkbox"
                    checked={includeKeyframes}
                    disabled={activeSession?.privacyMode === 'aggregate'}
                    onChange={e => setIncludeKeyframes((e.target as HTMLInputElement).checked)}
                  />
                  <span>
                    {activeSession?.privacyMode === 'aggregate'
                      ? 'Modo Calle agregada: 0 fotogramas enviados (solo métricas agregadas).'
                      : activeSession?.videoName
                        ? 'Dejar que Mistral vea la grabación: 3 hojas de contacto con el segundo impreso y 2 fotogramas clave (sin EXIF, realzados si había poca luz).'
                        : `Adjuntar hasta ${availableKeyframes.length} fotograma(s) clave sin EXIF para contexto visual.`}
                  </span>
                </label>
                <button
                  type="button"
                  class="btn primary small"
                  disabled={busy || !canUseCloud}
                  onClick={() => void onGenerateMistral()}
                >
                  {busy ? 'Trabajando…' : remoteBrief ? 'Rehacer informe con Mistral' : 'Elaborar informe con Mistral'}
                </button>
              </div>
              {hasVideo && !activeSession?.videoScan && !busy && (
                <button type="button" class="btn small ghost" onClick={() => void onScan()}>Analizar la grabación en el dispositivo (gratis)</button>
              )}
              {remoteBrief && !busy && <button type="button" class="link-inline" onClick={() => setRemoteBrief(null)}>Ver el informe local</button>}
              {progress && <p class="faint num" role="status">{progress}</p>}
              {!canUseCloud && (
                <p class="faint">Inicia sesión con conexión en Ajustes para elevar este informe con Mistral Large 4 (el informe local ya está listo sin conexión).</p>
              )}
              {error && <p style={{color: 'var(--danger)', fontSize: '13px'}}>{error}</p>}
            </div>
          </div>

          {(activeBrief.sceneDescription || sheetsSeen.length > 0) && (
            <div class="card">
              <h3>Lo que se ve</h3>
              {activeBrief.sceneDescription && <p style={{lineHeight: '1.55'}}>{activeBrief.sceneDescription}</p>}
              {sheetsSeen.length > 0 && (
                <div class="contact-strip" aria-label="Hojas de contacto que vio Mistral">
                  {sheetsSeen.map((src, i) => <img key={i} src={src} alt={`Hoja de contacto ${i + 1} con la marca de tiempo en cada viñeta`} />)}
                </div>
              )}
            </div>
          )}

          {activeSession?.videoScan && activeSession.videoScan.samples.length > 0 && (
            <div class="card">
              <h3>Carriles de la grabación</h3>
              <ScanLanes scan={activeSession.videoScan} onJump={jump} />
            </div>
          )}

          {(activeBrief.chapters?.length ?? 0) > 0 && (
            <div class="card">
              <h3>Capítulos ({activeBrief.chapters!.length})</h3>
              <ol class="chapter-list">
                {activeBrief.chapters!.map((c, i) => (
                  <li key={i}>
                    <button type="button" class="chapter-btn" onClick={() => jump(c.startSec, `${c.title}: ${c.summary}`)}>
                      <span class="chapter-time num">{fmtSec(c.startSec)}{c.endSec !== undefined ? ` – ${fmtSec(c.endSec)}` : ''}</span>
                      <span><strong>{c.title}</strong><span class="muted"> · {c.summary}</span></span>
                    </button>
                  </li>
                ))}
              </ol>
            </div>
          )}

          {(activeBrief.objectInventory?.length ?? 0) > 0 && (
            <div class="card">
              <h3>Objetos en la grabación ({activeBrief.objectInventory!.length})</h3>
              <div class="inventory">
                {activeBrief.objectInventory!.map((o, i) => (
                  <button key={i} type="button" class="inventory-row" onClick={() => jump(o.firstSec, `Aparece ${o.name}`)}>
                    <strong>{o.name}</strong>
                    <span class="faint num">{o.firstSec !== undefined ? fmtSec(o.firstSec) : '—'}{o.lastSec !== undefined && o.lastSec !== o.firstSec ? ` – ${fmtSec(o.lastSec)}` : ''}</span>
                    <span class="muted">{[o.presence, o.note].filter(Boolean).join(' · ')}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {(activeBrief.visualObservations?.length ?? 0) > 0 && (
            <div class="card">
              <h3>Observaciones visuales</h3>
              <div class="evidence-list">
                {activeBrief.visualObservations!.map((v, i) => (
                  <button key={i} type="button" class="evidence-btn" onClick={() => jump(v.atSec, v.observation)}>
                    <div class="row-between">
                      <span class="faint num">{v.atSec !== undefined ? fmtSec(v.atSec) : 'sin instante'}</span>
                      <span class="status">{v.source === 'fotograma' ? 'visto en el vídeo' : v.source === 'datos' ? 'según los datos' : 'vídeo y datos'}</span>
                    </div>
                    <span style={{fontSize: '14px'}}>{v.observation}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {(activeBrief.claims?.length ?? 0) > 0 && (
            <div class="card">
              <h3>Afirmaciones y su respaldo ({activeBrief.claims!.length})</h3>
              <p class="faint" style={{marginTop: 0}}>Cada afirmación lleva su tipo: lo visto, lo deducido, lo posible y lo esperable no pesan igual.</p>
              <div class="evidence-list">
                {activeBrief.claims!.map((c, i) => (
                  <button key={i} type="button" class="evidence-btn claim" data-kind={c.kind} onClick={() => jump(c.startSec, c.statement)}>
                    <div class="row-between">
                      <span class="claim-kind">{CLAIM_LABEL[c.kind]}</span>
                      <span class="faint num">{intervalText(c.startSec, c.endSec)}</span>
                    </div>
                    <span style={{fontSize: '14px'}}>{c.statement}</span>
                    <span class="faint" style={{fontSize: '12.5px'}}>Evidencia: {c.evidence || '—'}{c.checked ? '' : ' · sin comprobar localmente'}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {(activeBrief.provisionalReview?.length ?? 0) > 0 && (
            <div class="card">
              <h3>Revisión de lo anotado en directo</h3>
              <div class="evidence-list">
                {activeBrief.provisionalReview!.map((r, i) => (
                  <button key={i} type="button" class="evidence-btn" onClick={() => jump(r.atSec, `${r.text}: ${r.reason}`)}>
                    <div class="row-between">
                      <strong>{r.text}</strong>
                      <span class="status" data-verdict={r.verdict}>{VERDICT_LABEL[r.verdict]}</span>
                    </div>
                    <span class="muted" style={{fontSize: '13.5px'}}>{r.reason}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {activeSession && <AskRecording session={activeSession} brief={activeBrief} onJump={jump} />}

          {/* Hitos citables que saltan al fotograma exacto */}
          {activeBrief.timelineHighlights.length > 0 && (
            <div class="card">
              <h3>Hitos temporales citables ({activeBrief.timelineHighlights.length})</h3>
              <div class="evidence-list">
                {activeBrief.timelineHighlights.map((h, i) => (
                  <button
                    key={i}
                    type="button"
                    class="evidence-btn"
                    onClick={() => onJump({sessionId: h.sessionId, sessionTitle: h.sessionTitle, atSec: h.atSec, note: `${h.title}: ${h.detail}`})}
                  >
                    <div class="row-between">
                      <strong>{h.title}</strong>
                      <span class="faint num">{h.sessionTitle}{h.atSec !== undefined ? ` · ${h.atSec} s` : ''}</span>
                    </div>
                    <span class="muted" style={{fontSize: '13px'}}>{h.detail}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Anomalías + Hipótesis rivales */}
          <div class="compare-grid">
            <div class="card">
              <h3>Anomalías y cambios ({activeBrief.anomalies.length})</h3>
              {activeBrief.anomalies.length === 0 ? (
                <p class="faint">No se registraron anomalías relevantes en este tramo.</p>
              ) : (
                <div class="evidence-list">
                  {activeBrief.anomalies.map((an, i) => (
                    <button
                      key={i}
                      type="button"
                      class="evidence-btn"
                      onClick={() => onJump({sessionId: an.sessionId, sessionTitle: an.sessionTitle, atSec: an.atSec, note: an.explanation})}
                    >
                      <strong style={{color: 'var(--danger)'}}>{an.title}</strong>
                      <span class="muted" style={{fontSize: '13px'}}>{an.explanation}</span>
                      <span class="faint num">{an.sessionTitle}{an.atSec !== undefined ? ` · ${an.atSec} s` : ''}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div class="card">
              <h3>Hipótesis rivales y próximos pasos</h3>
              <ul class="bullets">
                {activeBrief.causalHypotheses.map((h, i) => (
                  <li key={i}>
                    <strong>[{h.status}] {h.title}:</strong> {h.statement}
                  </li>
                ))}
              </ul>
              {activeBrief.recommendedActions.length > 0 && (
                <>
                  <h3 style={{marginTop: '6px'}}>Qué comprobar después</h3>
                  <ul class="bullets">
                    {activeBrief.recommendedActions.map((act, i) => <li key={i}>{act}</li>)}
                  </ul>
                </>
              )}
            </div>
          </div>

          {activeBrief.verification && (
            <p class={'verify-line ' + (activeBrief.verification.score >= 0.85 ? 'good' : activeBrief.verification.score >= 0.6 ? 'weak' : 'bad')}>
              <IconCheck />
              <span><strong>Verificado en tus datos: {Math.round(activeBrief.verification.score * 100)} %</strong> · {activeBrief.verification.label}{activeBrief.keyframeSource === 'video' ? ' · fotogramas del vídeo grabado' : ''}</span>
            </p>
          )}
          {(activeBrief.dataGaps?.length ?? 0) > 0 && (
            <div class="card">
              <h3>Qué falta para concluir</h3>
              <ul class="bullets">{activeBrief.dataGaps!.map((g, i) => <li key={i}>{g}</li>)}</ul>
            </div>
          )}
          <div class="uncertainty-box">
            <strong style={{fontSize: '12.5px'}}>Incertidumbre y alcance</strong>
            <p class="faint">{activeBrief.uncertainty}</p>
          </div>
        </>
      )}
    </div>
  );
}
