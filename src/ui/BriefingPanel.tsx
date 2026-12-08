// Panel de Informes de Inteligencia y Grafo Ontológico de AXIOM.
// Convierte un vídeo (calle agregada, experimento o seguimiento) y las fuentes del dossier en un informe ejecutivo
// instantáneo en local, ampliable con Mistral Large 4 (con hasta 2 fotogramas limpios si el usuario lo autoriza),
// con citas tocables al segundo exacto, grafo interactivo de relaciones y exportación HTML/PDF o Markdown.
import {useMemo, useState} from 'preact/hooks';
import type {DataSourceRecord, EvidenceRef, HypothesisRecord, SessionRecord, WatchRule} from '../intelligence/types.ts';
import {
  buildLocalBriefing, exportBriefingHtml, exportBriefingMarkdown, generateFrontierBriefing,
  selectCleanKeyframes, type IntelligenceBriefing,
} from '../intelligence/briefing.ts';
import {buildKnowledgeGraph} from '../intelligence/ontology.ts';
import {extractVideoKeyframes, pickKeyframeTimes} from '../intelligence/video.ts';
import {OntologyGraph} from './OntologyGraph.tsx';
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
  const [remoteBrief, setRemoteBrief] = useState<IntelligenceBriefing | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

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

  async function onGenerateMistral() {
    if (!sessions.length) return;
    setBusy(true);
    setError('');
    try {
      // Con vídeo grabado en el dispositivo (modo personal), Mistral ve fotogramas nítidos de los momentos clave.
      let keyframes: string[] | undefined;
      if (includeKeyframes && activeSession && activeSession.privacyMode !== 'aggregate' && activeSession.videoName) {
        keyframes = await extractVideoKeyframes(activeSession.id, pickKeyframeTimes(activeSession)).catch(() => undefined);
      }
      const res = await generateFrontierBriefing({
        sessions,
        sources,
        rules,
        hypotheses,
        focusSessionId: activeSession?.id ?? null,
        customFocus: customFocus.trim() || undefined,
        includeKeyframes,
        keyframes,
      });
      setRemoteBrief(res);
      toast(`Informe generado con ${res.model ?? 'Mistral Large 4'}.`, 'success');
    } catch (err) {
      setError((err as Error).message || 'No se pudo generar el informe con Mistral Large 4.');
    } finally {
      setBusy(false);
    }
  }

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
            Informe IA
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
          {/* Barra de generación con Mistral Large 4 (frontera) */}
          <div class="card briefing-hero">
            <div class="row-between">
              <div>
                <span class="eyebrow"><IconReport /> {activeBrief.source === 'mistral_frontier' ? `Mistral Large 4 · Frontera` : 'Síntesis local instantánea'}</span>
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
                <label htmlFor="briefing-focus">Enfoque opcional para el informe IA (Mistral Large 4)</label>
                <input
                  id="briefing-focus"
                  class="input"
                  value={customFocus}
                  onInput={e => setCustomFocus((e.target as HTMLInputElement).value)}
                  placeholder="Ej.: Analiza flujo de calle, picos de actividad, reflejos y anomalías…"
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
                        ? 'Adjuntar 2 fotogramas nítidos del vídeo grabado (momentos clave, sin EXIF, realzados si había poca luz).'
                        : `Adjuntar hasta ${availableKeyframes.length} fotograma(s) clave sin EXIF para contexto visual.`}
                  </span>
                </label>
                <button
                  type="button"
                  class="btn primary small"
                  disabled={busy || !canUseCloud}
                  onClick={() => void onGenerateMistral()}
                >
                  {busy ? 'Generando con Mistral Large 4…' : 'Elaborar informe con Mistral Large 4'}
                </button>
              </div>
              {!canUseCloud && (
                <p class="faint">Inicia sesión con conexión en Ajustes para elevar este informe con Mistral Large 4 (el informe local ya está listo sin conexión).</p>
              )}
              {error && <p style={{color: 'var(--danger)', fontSize: '13px'}}>{error}</p>}
            </div>
          </div>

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
          <div class="uncertainty-box">
            <strong style={{fontSize: '12.5px'}}>Incertidumbre y alcance</strong>
            <p class="faint">{activeBrief.uncertainty}</p>
          </div>
        </>
      )}
    </div>
  );
}
