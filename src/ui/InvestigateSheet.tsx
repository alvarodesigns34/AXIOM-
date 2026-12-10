// Mesa de trabajo de investigación experimental de AXIOM:
// - En iPad 11" horizontal (>= 960 px): espacio completo de 3 paneles (Navegación/Sesiones | Lienzo de Evidencia | Analista).
// - En iPhone 13 y Split View estrecho: flujo vertical limpio sin desbordamiento, conservando foco y selección al girar o abrir el teclado.
// - Sincroniza al instante la gráfica de tendencia, el mapa/vídeo, la línea de tiempo y la tarjeta de evidencia.
import {useEffect, useMemo, useRef, useState} from 'preact/hooks';
import {Sheet} from './Sheets.tsx';
import {sheetArg, toast, online} from '../app/state.ts';
import {
  liveSessions, liveRules, liveHypotheses, liveSources, liveLearnings, hardCases,
  savedInvestigations, investigateFocus, updateInvestigateFocus,
  addNaturalRule, toggleRule, removeRule, addCsvSource, removeSource,
  addHypothesis, updateHypothesisStatus, runPatternDiscovery,
  runLearningCycle, adoptLearningCycle, revertLearningCycle,
  loadDemoData, clearDemoData, removeSession, saveSession,
  saveInvestigation, acknowledgeSavedInvestigation, removeSavedInvestigation,
  importBackupJson, updateSessionRecord, updateSessionVideoMeta,
} from '../intelligence/store.ts';
import type {EvidenceRef, InvestigationResult, SessionEvent, SessionRecord, WatchRule, ZoneDef} from '../intelligence/types.ts';
import {investigateLocally} from '../intelligence/query.ts';
import {buildAgentOverview, runTool} from '../intelligence/tools.ts';
import {runMistralAgent, type AgentRunResult} from '../intelligence/agent.ts';
import {buildKnowledgeGraph} from '../intelligence/ontology.ts';
import {compileNaturalRule, evaluateRuleOnSession, type RuleEvalHit} from '../intelligence/rules.ts';
import {correlateSourcesWithSessions, sessionPrimaryMetric} from '../intelligence/sources.ts';
import {clusterHardCases} from '../intelligence/learning.ts';
import {detectChangePoint} from '../lab/physics.ts';
import {
  getSceneSetup, outboundLog, runtimePolicy, saveSceneSetup,
} from '../intelligence/runtime.ts';
import {ZONE_PRESETS, setObserverZones, type ZonePresetId} from '../intelligence/observer.ts';
import {
  analyzeImportedVideo, getSessionVideoFile, getSessionVideoUrl,
  hydrateSessionVideo, persistSessionVideo, reanalyzeSessionTrajectories, releaseSessionVideo,
} from '../intelligence/video.ts';
import {currentUser, formatMicroUsd} from '../cloud/client.ts';
import {exportAll} from '../memory/db.ts';
import {load as loadMemory} from '../memory/knowledge.ts';
import {download} from '../core/diagnostics.ts';
import {ZoneCanvas} from './ZoneCanvas.tsx';
import {BriefingPanel} from './BriefingPanel.tsx';
import {num} from '../intelligence/es.ts';
import {
  IconAsk, IconBookmark, IconCheck, IconCompare, IconDownload, IconEdit, IconMic, IconReport, IconSend, IconShield, IconUpload, IconVideo,
} from './icons.tsx';

type StudioTab = 'explore' | 'briefing' | 'compare' | 'ask' | 'rules' | 'data';

const QUICK_QUESTIONS = [
  '¿Se desviaba el coche antes de llegar al final?',
  '¿Empezó a caer el recuento al bajar la luz o cuando cambió el encuadre?',
  '¿Cuándo empezó a fallar el recuento o cambió el patrón?',
  '¿Qué situaciones se repiten?',
  '¿Qué observación permitiría distinguir estas dos explicaciones?',
  '¿Qué relación hay con los datos CSV?',
];

const QUICK_RULES = [
  'Cada vez que un coche cruce la zona A, mide cuánto tarda en llegar al final y avísame si se sale de lo habitual',
  'Cuenta cruces por la línea central y avísame si se salen de lo habitual',
  'Avísame si un objeto permanece quieto más de 5 s',
  'Mide si la velocidad supera 1,2 m/s',
];

const fmt = (v: number, d = 2) => v.toLocaleString('es', {maximumFractionDigits: d, minimumFractionDigits: d});
const fmtDate = (ts: number) => new Date(ts).toLocaleString('es', {day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit'});
const fmtMb = (bytes: number) => bytes < 100_000
  ? `${Math.max(1, Math.round(bytes / 1000))} KB`
  : (bytes / 1e6).toLocaleString('es', {maximumFractionDigits: 1, minimumFractionDigits: 1}) + ' MB';


/** Naturaleza de cada hipótesis: predicción, correlación y causa no son lo mismo y se presentan distinto. */
const HYPOTHESIS_KIND = {
  prediccion: {label: 'Predicción estadística', hint: 'Rango esperado a partir de lo medido; no explica por qué.'},
  correlacion: {label: 'Correlación', hint: 'Dos variables cambian juntas; no demuestra que una cause la otra.'},
  causal: {label: 'Causa por comprobar', hint: 'Explicación posible; solo un ensayo que cambie una sola variable la confirmaría.'},
} as const;

/** Tipo de entidad del grafo en singular y en español (los identificadores internos están en inglés). */
const NODE_KIND_ES: Record<string, string> = {
  scene: 'escena', session: 'sesión', object: 'objeto', source: 'fuente', rule: 'regla', hypothesis: 'hipótesis',
};

const PREDICTION_METRIC: Record<string, string> = {
  speed: 'velocidad', period: 'período', transit_time: 'tiempo de paso', anomaly_count: 'anomalías', lateral_drift: 'desviación lateral',
};

export function InvestigateSheet() {
  const sessions = liveSessions.value;
  const rules = liveRules.value;
  const hypotheses = liveHypotheses.value;
  const sources = liveSources.value;
  const learnings = liveLearnings.value;
  const cases = hardCases.value;
  const savedInvs = savedInvestigations.value;
  const focus = investigateFocus.value;

  const tab: StudioTab = focus.tab;
  const setTab = (next: StudioTab) => updateInvestigateFocus({tab: next});

  const [highlightSec, setHighlightSec] = useState<number | null>(null);
  const [importingVideo, setImportingVideo] = useState<number | null>(null);
  const [quickResult, setQuickResult] = useState<InvestigationResult | null>(null);
  const [quickQuestion, setQuickQuestion] = useState('');
  const videoInputRef = useRef<HTMLInputElement>(null);
  const jsonInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    // El argumento puede llevar la pestaña inicial: «id|briefing» abre directamente el informe (p. ej. tras grabar).
    const [argId, argTab] = (sheetArg.value ?? '').split('|');
    if (argId && sessions.some(s => s.id === argId)) {
      const same = sessions.find(s => s.id !== argId && s.sceneTag === sessions.find(x => x.id === argId)?.sceneTag) ?? sessions.find(s => s.id !== argId);
      updateInvestigateFocus({sessionId: argId, compareSessionId: same?.id ?? null, tab: argTab === 'briefing' ? 'briefing' : 'explore'});
    } else if (!focus.sessionId && sessions[0]) {
      const same = sessions.find(s => s.id !== sessions[0]!.id && s.sceneTag === sessions[0]!.sceneTag) ?? sessions[1];
      updateInvestigateFocus({sessionId: sessions[0].id, compareSessionId: same?.id ?? null});
    } else if (focus.sessionId && !sessions.some(s => s.id === focus.sessionId)) {
      updateInvestigateFocus({sessionId: sessions[0]?.id ?? null});
    }
  }, [sessions.length, sheetArg.value]);

  const distinctScenes = useMemo(() => [...new Set(sessions.map(s => s.sceneTag))], [sessions]);
  const filteredSessions = useMemo(
    () => focus.sceneFilter === 'all' ? sessions : sessions.filter(s => s.sceneTag === focus.sceneFilter),
    [sessions, focus.sceneFilter],
  );
  const activeSession = filteredSessions.find(s => s.id === focus.sessionId) ?? filteredSessions[0] ?? sessions[0] ?? null;
  const compareSession = sessions.find(s => s.id === focus.compareSessionId && s.id !== activeSession?.id)
    ?? sessions.find(s => s.id !== activeSession?.id) ?? null;
  const activeEvent = activeSession?.events.find(e => e.id === focus.eventId)
    ?? activeSession?.events.find(e => e.severity === 'anomaly')
    ?? activeSession?.events[0] ?? null;
  const markerSec = highlightSec ?? activeEvent?.atSec ?? null;
  const hasDemo = sessions.some(s => s.id.startsWith('demo-')) || sources.some(s => s.id.startsWith('demo-'));

  function selectSession(id: string) {
    updateInvestigateFocus({sessionId: id, eventId: null});
    setHighlightSec(null);
  }

  function selectEvent(ev: SessionEvent) {
    updateInvestigateFocus({eventId: ev.id});
    setHighlightSec(ev.atSec);
  }

  function jumpToEvidence(ref: EvidenceRef) {
    const target = sessions.find(s => s.id === ref.sessionId);
    if (!target) {
      toast('Esa sesión ya no está en el historial.', 'info');
      return;
    }
    const closestEvent = ref.eventId
      ? target.events.find(e => e.id === ref.eventId)
      : (ref.atSec !== undefined
        ? [...target.events].sort((a, b) => Math.abs(a.atSec - ref.atSec!) - Math.abs(b.atSec - ref.atSec!))[0]
        : target.events[0]);
    updateInvestigateFocus({
      sessionId: target.id,
      eventId: closestEvent?.id ?? null,
      sceneFilter: 'all',
      tab: 'explore',
    });
    setHighlightSec(ref.atSec ?? closestEvent?.atSec ?? null);
  }

  async function onLoadDemo() {
    const res = await loadDemoData();
    updateInvestigateFocus({
      sessionId: 'demo-rampa-4',
      compareSessionId: 'demo-rampa-1',
      eventId: 'demo-rampa-4-e3',
      sceneFilter: 'all',
      tab: 'explore',
    });
    setHighlightSec(2.8);
    toast(`Ejemplo interactivo cargado: ${res.sessions} sesiones, ${res.sources} tabla CSV y ${res.rules} regla.`, 'success');
  }

  async function onClearDemo() {
    await clearDemoData();
    updateInvestigateFocus({eventId: null});
    setHighlightSec(null);
    toast('Ejemplo interactivo retirado.', 'info');
  }

  async function onImportVideoFile(file: File | undefined) {
    if (!file) return;
    setImportingVideo(0.05);
    try {
      const setup = getSceneSetup(runtimePolicy.value.activeSceneTag || 'video');
      const analyzed = await analyzeImportedVideo(file, {
        sceneTag: setup?.sceneTag ?? 'video',
        zones: setup?.zones ?? ZONE_PRESETS.ab.zones,
        method: setup?.privacyMode === 'aggregate' ? 'aggregate' : 'observe',
        onProgress: p => setImportingVideo(p),
      });
      const saved = await saveSession(analyzed);
      updateInvestigateFocus({sessionId: saved.session.id, eventId: saved.session.events[0]?.id ?? null, tab: 'explore'});
      const persNote = saved.session.videoMeta?.persistedLocally
        ? `Vídeo guardado en este dispositivo (${fmtMb(file.size)}).`
        : 'Trayectorias y eventos guardados (el vídeo original no cupo en caché local y podrás revincularlo).';
      toast(`Vídeo analizado (${num(saved.session.durationSec, 1)} s · ${saved.session.events.length} eventos). ${persNote}`, 'success', 6000);
    } catch (err) {
      toast((err as Error).message || 'No se pudo analizar el vídeo.', 'error');
    } finally {
      setImportingVideo(null);
    }
  }

  async function onExportBackup() {
    const data = await exportAll();
    download(`axiom-copia-${new Date().toISOString().slice(0, 10)}.json`, data);
    toast('Copia portátil descargada (sesiones, trayectorias, zonas, reglas, CSV y memoria; los vídeos pesados quedan en el dispositivo de origen).', 'success', 6000);
  }

  async function onImportBackup(file: File | undefined) {
    if (!file) return;
    try {
      const parsed = JSON.parse(await file.text());
      const rep = await importBackupJson(parsed);
      await loadMemory();
      const extra = rep.excludedVideos > 0
        ? ` (${rep.excludedVideos} vídeo(s) originales siguen en el otro dispositivo y puedes revincularlos en Explorar).`
        : '.';
      toast(`Importados ${rep.imported} registros sin borrar tu memoria previa${extra}`, 'success', 6000);
    } catch (err) {
      toast((err as Error).message || 'El archivo JSON no es válido.', 'error');
    }
  }

  function runRightPaneQuickAsk(q: string) {
    const clean = q.trim();
    if (!clean) return;
    setQuickQuestion(clean);
    setQuickResult(investigateLocally(clean, sessions, sources, rules, hypotheses));
  }

  async function onSaveLivingQuestion(q: string) {
    const clean = q.trim();
    if (!clean) return;
    await saveInvestigation(clean);
    toast('Investigación guardada: se actualizará al añadir nuevas sesiones.', 'success');
  }

  const headerActions = (
    <div class="row studio-header-actions">
      <button type="button" class="btn ghost small" onClick={() => videoInputRef.current?.click()} disabled={importingVideo !== null}>
        <IconVideo />{importingVideo !== null ? `Analizando ${Math.round(importingVideo * 100)} %` : 'Importar vídeo'}
      </button>
      {hasDemo
        ? <button type="button" class="btn ghost small" onClick={() => void onClearDemo()}>Quitar ejemplo</button>
        : <button type="button" class="btn ghost small" onClick={() => void onLoadDemo()}>Cargar ejemplo</button>}
    </div>
  );

  return (
    <Sheet title="Investigar" studio actions={headerActions}>
      <input
        ref={videoInputRef}
        type="file"
        accept="video/*"
        hidden
        onChange={e => { void onImportVideoFile((e.target as HTMLInputElement).files?.[0]); (e.target as HTMLInputElement).value = ''; }}
      />
      <input
        ref={jsonInputRef}
        type="file"
        accept=".json,application/json"
        hidden
        onChange={e => { void onImportBackup((e.target as HTMLInputElement).files?.[0]); (e.target as HTMLInputElement).value = ''; }}
      />

      {/* Navegación compacta para iPhone y Split View estrecho (< 960px) */}
      <div class="segmented studio-mobile-nav" role="group" aria-label="Secciones de investigación">
        <button type="button" aria-pressed={tab === 'explore'} onClick={() => setTab('explore')}>Explorar</button>
        <button type="button" aria-pressed={tab === 'briefing'} onClick={() => setTab('briefing')}>Informe</button>
        <button type="button" aria-pressed={tab === 'compare'} onClick={() => setTab('compare')}>Comparar</button>
        <button type="button" aria-pressed={tab === 'ask'} onClick={() => setTab('ask')}>Preguntar</button>
        <button type="button" aria-pressed={tab === 'rules'} onClick={() => setTab('rules')}>Mediciones</button>
        <button type="button" aria-pressed={tab === 'data'} onClick={() => setTab('data')}>Datos</button>
      </div>

      {/* Rejilla de 3 paneles en iPad 11" horizontal (>= 960px) */}
      <div class="studio-grid">
        {/* PANEL IZQUIERDO: Navegación, filtro de escenas, lista de sesiones e investigaciones vivas */}
        <aside class="studio-rail" aria-label="Navegación y sesiones">
          <nav class="studio-nav" aria-label="Espacio de trabajo">
            <button type="button" class="studio-nav-btn" aria-pressed={tab === 'explore'} onClick={() => setTab('explore')}>
              <span>Explorar</span><span class="faint num">{sessions.length}</span>
            </button>
            <button type="button" class="studio-nav-btn" aria-pressed={tab === 'briefing'} onClick={() => setTab('briefing')}>
              <span>Informe</span><IconReport />
            </button>
            <button type="button" class="studio-nav-btn" aria-pressed={tab === 'compare'} onClick={() => setTab('compare')}>
              <span>Comparar</span><IconCompare />
            </button>
            <button type="button" class="studio-nav-btn" aria-pressed={tab === 'ask'} onClick={() => setTab('ask')}>
              <span>Preguntar</span><IconAsk />
            </button>
            <button type="button" class="studio-nav-btn" aria-pressed={tab === 'rules'} onClick={() => setTab('rules')}>
              <span>Mediciones</span><span class="faint num">{rules.length}</span>
            </button>
            <button type="button" class="studio-nav-btn" aria-pressed={tab === 'data'} onClick={() => setTab('data')}>
              <span>Datos</span><span class="faint num">{sources.length + hypotheses.length}</span>
            </button>
          </nav>

          {distinctScenes.length > 1 && (
            <div class="section" style={{gap: '6px'}}>
              <h3>Escenas</h3>
              <div class="quick-chips">
                <button
                  type="button"
                  class="quick-chip"
                  aria-pressed={focus.sceneFilter === 'all'}
                  onClick={() => updateInvestigateFocus({sceneFilter: 'all'})}
                >
                  Todas ({sessions.length})
                </button>
                {distinctScenes.map(tag => (
                  <button
                    key={tag}
                    type="button"
                    class="quick-chip"
                    aria-pressed={focus.sceneFilter === tag}
                    onClick={() => updateInvestigateFocus({sceneFilter: tag})}
                  >
                    {tag}
                  </button>
                ))}
              </div>
            </div>
          )}

          <div class="section" style={{gap: '6px'}}>
            <h3>Sesiones ({filteredSessions.length})</h3>
            {filteredSessions.length === 0 ? (
              <p class="faint">Sin sesiones aún. Carga el ejemplo o importa un vídeo.</p>
            ) : (
              <div class="rail-session-list">
                {filteredSessions.map(s => {
                  const isSel = activeSession?.id === s.id;
                  return (
                    <button
                      key={s.id}
                      type="button"
                      class={'rail-session-item' + (isSel ? ' active' : '')}
                      aria-pressed={isSel}
                      onClick={() => { selectSession(s.id); if (tab !== 'explore' && tab !== 'compare' && tab !== 'briefing') setTab('explore'); }}
                    >
                      <div class="row" style={{justifyContent: 'space-between', flexWrap: 'nowrap'}}>
                        <strong class="rail-title">{s.title}</strong>
                        {s.id.startsWith('demo-') && <span class="pill-tag demo-tag">Ejemplo</span>}
                        {s.summary.anomalyCount > 0 && <span class="tl-dot anomaly" aria-label="Con anomalía" />}
                      </div>
                      <span class="faint num">
                        {s.sceneTag} · {fmt(s.durationSec, 1)} s
                        {s.privacyMode === 'aggregate' ? ' · agregado' : ''}
                        {s.mode === 'video' ? ' · vídeo' : ''}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {savedInvs.length > 0 && (
            <div class="section" style={{gap: '6px'}}>
              <h3>Investigaciones vivas ({savedInvs.length})</h3>
              <div class="rail-session-list">
                {savedInvs.map(inv => (
                  <div key={inv.id} class="saved-inv-item">
                    <button
                      type="button"
                      class="saved-inv-btn"
                      onClick={() => {
                        void acknowledgeSavedInvestigation(inv.id);
                        runRightPaneQuickAsk(inv.question);
                      }}
                    >
                      <div class="row" style={{justifyContent: 'space-between', flexWrap: 'nowrap'}}>
                        <strong>{inv.question}</strong>
                        {inv.changedSinceSave && <span class="status weak">actualizada</span>}
                      </div>
                      <span class="faint">{inv.lastAnswer.slice(0, 74)}…</span>
                    </button>
                    <button type="button" class="btn ghost small" aria-label="Quitar investigación guardada" onClick={() => void removeSavedInvestigation(inv.id)}>×</button>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div class="rail-footer">
            <button type="button" class="btn ghost small grow" onClick={() => void onExportBackup()}>
              <IconDownload />Exportar
            </button>
            <button type="button" class="btn ghost small grow" onClick={() => jsonInputRef.current?.click()}>
              <IconUpload />Importar
            </button>
          </div>
        </aside>

        {/* PANEL CENTRAL: Evidencia, vídeo, mapa editable, gráfica, línea de tiempo, informe IA o comparación */}
        <main class="studio-main">
          {tab === 'explore' && (
            <ExploreCenter
              sessions={filteredSessions}
              allSessions={sessions}
              active={activeSession}
              activeEvent={activeEvent}
              markerSec={markerSec}
              hasDemo={hasDemo}
              importingVideo={importingVideo}
              onSelectSession={selectSession}
              onSelectEvent={selectEvent}
              onLoadDemo={onLoadDemo}
              onClearDemo={onClearDemo}
              onImportVideo={() => videoInputRef.current?.click()}
              onDeleteSession={async id => { await removeSession(id); toast('Sesión eliminada.', 'info'); }}
              onCompareWith={() => {
                if (activeSession) {
                  const other = sessions.find(s => s.id !== activeSession.id && s.sceneTag === activeSession.sceneTag)
                    ?? sessions.find(s => s.id !== activeSession.id);
                  updateInvestigateFocus({compareSessionId: other?.id ?? null, tab: 'compare'});
                }
              }}
              onQuickAsk={() => setTab('ask')}
              onOpenBriefing={() => setTab('briefing')}
            />
          )}

          {tab === 'briefing' && (
            <BriefingPanel
              sessions={sessions}
              activeSession={activeSession}
              sources={sources}
              rules={rules}
              hypotheses={hypotheses}
              onJump={jumpToEvidence}
              onSelectSession={selectSession}
              onLoadDemo={onLoadDemo}
            />
          )}

          {tab === 'compare' && (
            <CompareCenter
              sessions={sessions}
              sessionA={activeSession}
              sessionB={compareSession}
              sources={sources}
              rules={rules}
              hypotheses={hypotheses}
              onChangeA={id => updateInvestigateFocus({sessionId: id})}
              onChangeB={id => updateInvestigateFocus({compareSessionId: id})}
              onLoadDemo={onLoadDemo}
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
              onSaveLiving={onSaveLivingQuestion}
            />
          )}

          {tab === 'rules' && (
            <RulesTab
              sessions={sessions}
              rules={rules}
              activeSession={activeSession}
              onJump={jumpToEvidence}
            />
          )}

          {tab === 'data' && (
            <DataTab
              sessions={sessions}
              sources={sources}
              rules={rules}
              hypotheses={hypotheses}
              learnings={learnings}
              hardCasesList={cases}
              onJump={jumpToEvidence}
            />
          )}
        </main>

        {/* PANEL DERECHO (visible junto al lienzo en iPad 11" horizontal >= 960 px): Evidencia sincronizada + Analista rápido */}
        <aside class="studio-inspector" aria-label="Inspector de evidencia y análisis">
          <div class="card">
            <div class="row" style={{justifyContent: 'space-between'}}>
              <span class="eyebrow">Evidencia sincronizada</span>
              {activeEvent && <span class="faint num">{fmt(activeEvent.atSec, 2)} s</span>}
            </div>
            {activeSession && activeEvent ? (
              <>
                <div class={activeEvent.thumb ? 'preview' : ''}>
                  {activeEvent.thumb && (
                    <img src={activeEvent.thumb} alt={'Evidencia visual en ' + fmt(activeEvent.atSec, 2) + ' s'} />
                  )}
                  <div class="section" style={{gap: '5px'}}>
                    <p><strong>{activeEvent.title}</strong></p>
                    <p class="muted">{activeEvent.detail}</p>
                    {activeEvent.metricValue !== undefined && (
                      <p class="faint num">
                        Medida: {fmt(activeEvent.metricValue, 3)} {activeEvent.metricUnit ?? ''}
                        {activeEvent.zScore !== undefined ? ` · z = ${activeEvent.zScore > 0 ? '+' : ''}${num(activeEvent.zScore, 1)}` : ''}
                      </p>
                    )}
                    {activeSession.privacyMode === 'aggregate' && (
                      <p class="faint"><IconShield /> Modo agregado privado: sin miniaturas ni trayectorias individuales.</p>
                    )}
                  </div>
                </div>
              </>
            ) : (
              <p class="muted">Toca cualquier punto de la gráfica o evento de la línea de tiempo para inspeccionar su medida y evidencia exacta aquí.</p>
            )}
          </div>

          <div class="card">
            <span class="eyebrow">Pregunta rápida sobre tus datos</span>
            <div class="row">
              <input
                class="input grow"
                aria-label="Pregunta rápida en el panel de análisis"
                value={quickQuestion}
                placeholder="Ej.: ¿luz o encuadre? ¿desvío?"
                onInput={e => setQuickQuestion((e.target as HTMLInputElement).value)}
                onKeyDown={e => { if (e.key === 'Enter') runRightPaneQuickAsk(quickQuestion); }}
              />
              <button type="button" class="btn primary small" aria-label="Ejecutar pregunta rápida" onClick={() => runRightPaneQuickAsk(quickQuestion)}>
                <IconSend />
              </button>
            </div>
            <div class="quick-chips">
              {[
                {label: '¿Se desvió el coche?', full: '¿Se desviaba el coche antes de llegar al final?'},
                {label: '¿Luz o encuadre?', full: '¿Empezó a caer el recuento al bajar la luz o cuando cambió el encuadre?'},
                {label: '¿Cuándo cambió?', full: '¿Cuándo empezó a fallar el recuento o cambió el patrón?'},
              ].map(item => (
                <button key={item.label} type="button" class="quick-chip" onClick={() => runRightPaneQuickAsk(item.full)}>
                  {item.label}
                </button>
              ))}
            </div>
            {quickResult && (
              <div class="section" style={{gap: '8px'}} aria-live="polite">
                <p><strong>{quickResult.answer}</strong></p>
                {quickResult.missingData && <p class="warn">{quickResult.missingData}</p>}
                {quickResult.uncertainty && <p class="faint">{quickResult.uncertainty}</p>}
                {quickResult.evidence.slice(0, 3).map((ev, i) => (
                  <button key={i} type="button" class="evidence-btn" onClick={() => jumpToEvidence(ev)}>
                    <strong>{ev.sessionTitle}{ev.atSec !== undefined ? ` · ${fmt(ev.atSec, 2)} s` : ''}</strong>
                    <span class="faint">{ev.note}</span>
                  </button>
                ))}
                <div class="row">
                  <button type="button" class="btn ghost small grow" onClick={() => void onSaveLivingQuestion(quickResult.question)}>
                    <IconBookmark />Guardar viva
                  </button>
                  <button type="button" class="btn small grow" onClick={() => setTab('ask')}>Abrir en Preguntar</button>
                </div>
              </div>
            )}
          </div>

          <details class="panel">
            <summary>Ajustes del análisis</summary>
            <div class="panel-body">
              <p class="faint num">
                Política v{runtimePolicy.value.version} · margen de sugerencia {num(runtimePolicy.value.priorSoftMargin, 2)} ·
                seguimiento hasta {num(runtimePolicy.value.trackMaxAgeSec, 1)} s sin ver el objeto ·
                cambio de escena al {Math.round(runtimePolicy.value.sceneChangeThreshold * 100)} %
              </p>
              <p class="faint num">Envíos a Mistral registrados: {outboundLog.value.length}</p>
            </div>
          </details>
        </aside>
      </div>
    </Sheet>
  );
}

/* ============================ 1. EXPLORAR (LIENZO CENTRAL) ============================ */

function ExploreCenter({
  sessions, allSessions, active, activeEvent, markerSec, hasDemo, importingVideo,
  onSelectSession, onSelectEvent, onLoadDemo, onClearDemo, onImportVideo, onDeleteSession, onCompareWith, onQuickAsk, onOpenBriefing,
}: {
  sessions: SessionRecord[];
  allSessions: SessionRecord[];
  active: SessionRecord | null;
  activeEvent: SessionEvent | null;
  markerSec: number | null;
  hasDemo: boolean;
  importingVideo: number | null;
  onSelectSession: (id: string) => void;
  onSelectEvent: (ev: SessionEvent) => void;
  onLoadDemo: () => Promise<void>;
  onClearDemo: () => Promise<void>;
  onImportVideo: () => void;
  onDeleteSession: (id: string) => Promise<void>;
  onCompareWith: () => void;
  onQuickAsk: () => void;
  onOpenBriefing: () => void;
}) {
  const [editingZones, setEditingZones] = useState(false);
  const [drawKind, setDrawKind] = useState<'zone' | 'line'>('zone');
  const [draftZones, setDraftZones] = useState<ZoneDef[]>([]);
  const [trimStart, setTrimStart] = useState(0);
  const [trimEnd, setTrimEnd] = useState(0);
  const [reanalyzeMethod, setReanalyzeMethod] = useState<'observe' | 'ramp' | 'pendulum' | 'aggregate'>('observe');
  const [reanalyzing, setReanalyzing] = useState(false);
  const [videoUrl, setVideoUrl] = useState<string | null>(active ? getSessionVideoUrl(active.id) : null);
  const [videoSizeBytes, setVideoSizeBytes] = useState<number | null>(active?.videoMeta?.sizeBytes ?? null);
  const [hydratingVideo, setHydratingVideo] = useState(false);
  const videoElRef = useRef<HTMLVideoElement>(null);
  const relinkInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let cancelled = false;
    if (active) {
      setDraftZones(active.zones);
      setTrimStart(active.trimRange?.[0] ?? 0);
      setTrimEnd(active.trimRange?.[1] ?? active.durationSec);
      setReanalyzeMethod(active.privacyMode === 'aggregate' ? 'aggregate' : active.mode === 'pendulum' ? 'pendulum' : active.mode === 'ramp' ? 'ramp' : 'observe');
      setVideoSizeBytes(active.videoMeta?.sizeBytes ?? null);

      const immediate = getSessionVideoUrl(active.id);
      setVideoUrl(immediate);
      if (!immediate && (active.mode === 'video' || active.videoName)) {
        setHydratingVideo(true);
        void hydrateSessionVideo(active.id).then(res => {
          if (cancelled) return;
          setVideoUrl(res.url);
          if (res.sizeBytes !== null) setVideoSizeBytes(res.sizeBytes);
        }).finally(() => {
          if (!cancelled) setHydratingVideo(false);
        });
      } else {
        setHydratingVideo(false);
      }
    } else {
      setVideoUrl(null);
      setVideoSizeBytes(null);
      setHydratingVideo(false);
    }
    setEditingZones(false);
    return () => { cancelled = true; };
  }, [active?.id]);

  // Sincroniza el reproductor de vídeo local cuando se toca una anomalía o evento
  useEffect(() => {
    if (videoElRef.current && markerSec !== null && Number.isFinite(markerSec)) {
      try { videoElRef.current.currentTime = Math.min(videoElRef.current.duration || markerSec, Math.max(0, markerSec)); } catch { /* noop */ }
    }
  }, [markerSec, videoUrl]);

  if (!allSessions.length) {
    return (
      <div class="section">
        <div class="card hero-card">
          <p class="answer-title">Empieza con una escena real, un vídeo o el ejemplo interactivo</p>
          <p class="muted">
            Graba desde la cámara o importa un vídeo: AXIOM detecta cada evento, lo sitúa en la línea de tiempo y
            Mistral redacta un informe con cada afirmación enlazada a su prueba.
          </p>
          <div class="row">
            <button type="button" class="btn primary grow" onClick={() => void onLoadDemo()}>Cargar ejemplo interactivo</button>
            <button type="button" class="btn grow" onClick={onImportVideo} disabled={importingVideo !== null}>
              <IconVideo />Importar vídeo local
            </button>
          </div>
          <p class="faint">El ejemplo incluye 4 ensayos de rampa (con desvío lateral y un freno anómalo), 1 péndulo, una tabla CSV y una regla sin código.</p>
        </div>
      </div>
    );
  }

  const sameSceneChrono = active
    ? allSessions.filter(s => s.sceneTag === active.sceneTag).sort((a, b) => a.startedAt - b.startedAt)
    : [];
  const mainTraj = active?.trajectories[0] ?? null;
  const isVideoSession = Boolean(active && (active.mode === 'video' || active.videoName));

  async function saveEditedZones(recomputeNow = false) {
    if (!active) return;
    await saveSceneSetup({
      sceneTag: active.sceneTag,
      name: `Escena ${active.sceneTag}`,
      zones: draftZones,
      privacyMode: active.privacyMode ?? 'personal',
    });
    setObserverZones(draftZones, active.sceneTag, active.privacyMode ?? 'personal');
    if (recomputeNow && active.trajectories.length > 0) {
      const updated = reanalyzeSessionTrajectories(active, draftZones);
      await updateSessionRecord(updated);
      toast(`Zonas guardadas y re-análisis aplicado (${updated.events.length} eventos en la grabación).`, 'success');
    } else {
      toast(`Guardadas ${draftZones.length} zona(s) en la configuración reutilizable de «${active.sceneTag}».`, 'success');
    }
    setEditingZones(false);
  }

  async function onRelinkVideo(file: File | undefined) {
    if (!active || !file) return;
    const saved = await persistSessionVideo(active.id, file, file.name);
    setVideoUrl(saved.url);
    setVideoSizeBytes(saved.sizeBytes);
    await updateSessionVideoMeta(active.id, {
      sizeBytes: saved.sizeBytes,
      mimeType: file.type || 'video/mp4',
      totalDurationSec: active.videoMeta?.totalDurationSec ?? active.durationSec,
      persistedLocally: saved.persisted,
    });
    toast(saved.persisted
      ? `Vídeo «${file.name}» revinculado y guardado en este dispositivo (${fmtMb(saved.sizeBytes)}).`
      : `Vídeo revinculado para esta sesión (${saved.reason ?? 'solo memoria'}).`, 'success');
  }

  async function onReleaseVideo() {
    if (!active) return;
    await releaseSessionVideo(active.id);
    setVideoUrl(null);
    if (active.videoMeta) {
      await updateSessionVideoMeta(active.id, {...active.videoMeta, persistedLocally: false});
    }
    toast('Copia local del vídeo liberada. Se conservan trayectorias, zonas, eventos y medidas.', 'info');
  }

  async function reanalyzeTrim() {
    if (!active) return;
    let file = getSessionVideoFile(active.id);
    if (!file) {
      await hydrateSessionVideo(active.id);
      file = getSessionVideoFile(active.id);
    }
    if (!file) {
      toast('Este dispositivo no tiene el archivo de vídeo original: usa «Volver a vincular vídeo original» para recortar o re-analizar otro tramo.', 'info', 5500);
      return;
    }
    setReanalyzing(true);
    try {
      const analyzed = await analyzeImportedVideo(file, {
        sceneTag: active.sceneTag,
        zones: draftZones.length ? draftZones : active.zones,
        method: reanalyzeMethod,
        startSec: Math.max(0, trimStart),
        endSec: Math.max(trimStart + 0.5, trimEnd),
      });
      const rec: SessionRecord = {
        ...analyzed,
        mode: reanalyzeMethod === 'ramp' ? 'ramp' : reanalyzeMethod === 'pendulum' ? 'pendulum' : 'video',
        title: `${active.title.replace(/\s*\([^)]*s\)$/, '')} (${fmt(trimStart, 1)}–${fmt(trimEnd, 1)} s)`,
      };
      const saved = await saveSession(rec);
      onSelectSession(saved.session.id);
      toast('Tramo re-analizado y guardado como sesión nueva con copia local del vídeo.', 'success');
    } catch (err) {
      toast((err as Error).message, 'error');
    } finally {
      setReanalyzing(false);
    }
  }

  function stepVideo(deltaSec: number) {
    const v = videoElRef.current;
    if (!v) return;
    v.pause();
    v.currentTime = Math.max(0, Math.min(v.duration || 0, v.currentTime + deltaSec));
  }

  return (
    <div class="section">
      <input
        ref={relinkInputRef}
        type="file"
        accept="video/*"
        hidden
        onChange={e => { void onRelinkVideo((e.target as HTMLInputElement).files?.[0]); (e.target as HTMLInputElement).value = ''; }}
      />

      {/* Selector horizontal rápido solo visible en pantallas < 960 px (en iPad está en el rail izquierdo) */}
      <div class="mobile-session-bar">
        <div class="row" style={{justifyContent: 'space-between', marginBottom: '8px'}}>
          <span class="eyebrow">Sesiones ({sessions.length})</span>
          <div class="row">
            <button type="button" class="btn ghost small" onClick={onImportVideo} disabled={importingVideo !== null}>
              <IconVideo />Vídeo
            </button>
            {hasDemo && (
              <button type="button" class="btn ghost small" onClick={() => void onClearDemo()}>Quitar ejemplo</button>
            )}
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
      </div>

      {active && (
        <>
          <div class="card">
            <div class="row" style={{justifyContent: 'space-between', alignItems: 'flex-start'}}>
              <div>
                <p class="answer-title">{active.title}</p>
                <p class="faint num">
                  {fmtDate(active.startedAt)} · escena «{active.sceneTag}»
                  {active.sensor?.tiltDeg !== undefined ? ` · inclinación ${active.sensor.tiltDeg}°` : ''}
                  {active.privacyMode === 'aggregate' ? ' · agregado privado' : ''}
                  {active.videoName ? ` · vídeo ${active.videoName}` : ''}
                </p>
              </div>
              <div class="row">
                {active.captureQuality && (
                  <span
                    class={'status ' + (active.captureQuality.grade === 'alta' ? 'good' : active.captureQuality.grade === 'baja' ? 'bad' : 'weak')}
                    title={active.captureQuality.note}
                  >
                    calidad {active.captureQuality.grade}
                  </span>
                )}
                <span class={'status ' + (active.summary.anomalyCount > 0 ? 'bad' : 'good')}>
                  {active.summary.anomalyCount > 0 ? `${active.summary.anomalyCount} anomalía(s)` : 'normal'}
                </span>
                <button type="button" class="btn small primary" onClick={onOpenBriefing}>
                  <IconReport />Informe
                </button>
                {allSessions.length >= 2 && (
                  <button type="button" class="btn ghost small" onClick={onCompareWith}>
                    <IconCompare />Comparar
                  </button>
                )}
              </div>
            </div>

            {active.captureQuality && active.captureQuality.grade !== 'alta' && (
              <p class="faint">Calidad de captura: {active.captureQuality.note}</p>
            )}

            {mainTraj?.ramp?.valid ? (
              <div class="stats">
                <div><strong class="num">{fmt(mainTraj.ramp.speedOls, 2)}</strong><span>{mainTraj.ramp.unit === 'm' ? 'm/s' : 'u/s'} (OLS)</span></div>
                <div><strong class="num">{fmt(mainTraj.ramp.speedRobust, 2)}</strong><span>{mainTraj.ramp.unit === 'm' ? 'm/s' : 'u/s'} (Theil-Sen)</span></div>
                <div><strong class="num">{mainTraj.ramp.driftedBeforeEnd ? fmt(mainTraj.ramp.lateralEndMax * (mainTraj.ramp.unit === 'm' ? 100 : 1), mainTraj.ramp.unit === 'm' ? 1 : 2) + (mainTraj.ramp.unit === 'm' ? ' cm' : ' u') : 'recto'}</strong><span>desvío final</span></div>
              </div>
            ) : mainTraj?.pendulum?.valid ? (
              <div class="stats">
                <div><strong class="num">{fmt(mainTraj.pendulum.periodZeroCross, 3)}</strong><span>período T (s)</span></div>
                <div><strong class="num">{fmt(mainTraj.pendulum.frequencyHz, 2)}</strong><span>frecuencia (Hz)</span></div>
                <div><strong class="num">{mainTraj.pendulum.equivalentLengthM ? fmt(mainTraj.pendulum.equivalentLengthM * 100, 0) + ' cm' : '—'}</strong><span>L equivalente</span></div>
              </div>
            ) : active.privacyMode === 'aggregate' && active.aggregate ? (
              <div class="stats">
                <div><strong class="num">{active.summary.objectCount}</strong><span>elementos (agregado)</span></div>
                <div><strong class="num">{Object.values(active.aggregate.lineCrossings).reduce((a, b) => a + b, 0)}</strong><span>cruces agregados</span></div>
                <div><strong class="num">{fmt(active.aggregate.meanDwellSec, 1)} s</strong><span>permanencia media</span></div>
              </div>
            ) : (
              <div class="stats">
                <div><strong class="num">{fmt(active.durationSec, 1)} s</strong><span>duración</span></div>
                <div><strong class="num">{active.summary.objectCount}</strong><span>elementos</span></div>
                <div><strong class="num">{Math.round(active.summary.changeScore * 100)} %</strong><span>cambio máx.</span></div>
              </div>
            )}

            {/* Panel persistente de vídeo y evidencia disponible */}
            {isVideoSession && (
              <div class="video-workspace">
                {videoUrl ? (
                  <>
                    <video ref={videoElRef} src={videoUrl} controls playsInline class="session-video" />
                    <div class="row" style={{justifyContent: 'space-between'}}>
                      <div class="row">
                        <button type="button" class="btn ghost small num" onClick={() => stepVideo(-0.1)}>−0,1 s</button>
                        <button type="button" class="btn ghost small num" onClick={() => stepVideo(0.1)}>+0,1 s</button>
                        <span class="faint num">
                          En este dispositivo{videoSizeBytes ? ` · ${fmtMb(videoSizeBytes)}` : ''}
                        </span>
                      </div>
                      <button type="button" class="btn ghost small" onClick={() => void onReleaseVideo()}>Liberar vídeo</button>
                    </div>
                    <div class="row" style={{justifyContent: 'space-between'}}>
                      <div class="row">
                        <span class="faint num" style={{display: 'inline-flex', alignItems: 'center', gap: '4px'}}>Tramo
                          <input type="number" aria-label="Inicio del tramo en segundos" class="trim-input num" min={0} max={active.videoMeta?.totalDurationSec ?? active.durationSec} step={0.5} value={trimStart} onInput={e => setTrimStart(Number((e.target as HTMLInputElement).value))} />–
                          <input type="number" aria-label="Fin del tramo en segundos" class="trim-input num" min={0.5} max={active.videoMeta?.totalDurationSec ?? active.durationSec} step={0.5} value={trimEnd} onInput={e => setTrimEnd(Number((e.target as HTMLInputElement).value))} /> s
                        </span>
                        <select class="trim-select" aria-label="Método de re-análisis" value={reanalyzeMethod} onChange={e => setReanalyzeMethod((e.target as HTMLSelectElement).value as typeof reanalyzeMethod)}>
                          <option value="observe">Observar</option>
                          <option value="ramp">Rampa</option>
                          <option value="pendulum">Péndulo</option>
                          <option value="aggregate">Agregado</option>
                        </select>
                      </div>
                      <button type="button" class="btn small primary" disabled={reanalyzing} onClick={() => void reanalyzeTrim()}>
                        {reanalyzing ? 'Analizando…' : 'Re-analizar tramo'}
                      </button>
                    </div>
                  </>
                ) : (
                  <div class="uncertainty-box" role="status">
                    <span class="eyebrow">{hydratingVideo ? 'Recuperando vídeo local…' : 'Evidencia guardada · vídeo original ausente en este dispositivo'}</span>
                    <p class="muted">
                      {hydratingVideo
                        ? 'Cargando copia local del vídeo desde IndexedDB…'
                        : `Conservas intactas las trayectorias, zonas, eventos y medidas de «${active.videoName ?? 'vídeo'}»${videoSizeBytes ? ` (${fmtMb(videoSizeBytes)})` : ''}. Los archivos de vídeo no se transfieren por nube ni copia JSON; vuelve a vincular el archivo original para ver fotograma a fotograma o re-analizar otro tramo.`}
                    </p>
                    {!hydratingVideo && (
                      <div class="row">
                        <button type="button" class="btn small primary" onClick={() => relinkInputRef.current?.click()}>
                          <IconVideo />Volver a vincular vídeo original
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* Mapa espacial + editor táctil de zonas/líneas */}
            <div class="section" style={{gap: '8px'}}>
              <div class="row" style={{justifyContent: 'space-between'}}>
                <span class="eyebrow">{editingZones ? 'Arrastra con el dedo para dibujar una zona o línea' : 'Mapa espacial y trayectorias'}</span>
                <div class="row">
                  {editingZones && (
                    <>
                      <button type="button" class="quick-chip" aria-pressed={drawKind === 'zone'} onClick={() => setDrawKind('zone')}>Zona</button>
                      <button type="button" class="quick-chip" aria-pressed={drawKind === 'line'} onClick={() => setDrawKind('line')}>Línea</button>
                      <button type="button" class="btn small primary" onClick={() => void saveEditedZones(false)}>Guardar zonas</button>
                      {active.trajectories.length > 0 && (
                        <button type="button" class="btn small" onClick={() => void saveEditedZones(true)}>Re-analizar con zonas</button>
                      )}
                    </>
                  )}
                  <button type="button" class="btn ghost small" onClick={() => setEditingZones(!editingZones)}>
                    <IconEdit />{editingZones ? 'Cerrar editor' : 'Editar zonas'}
                  </button>
                </div>
              </div>

              <ZoneCanvas
                session={active}
                zones={editingZones ? draftZones : active.zones}
                markerSec={markerSec}
                editable={editingZones}
                drawKind={drawKind}
                onZonesChange={setDraftZones}
              />

              {editingZones && draftZones.length > 0 && (
                <div class="quick-chips">
                  {draftZones.map(z => (
                    <button
                      key={z.id}
                      type="button"
                      class="quick-chip"
                      title="Quitar zona"
                      onClick={() => setDraftZones(draftZones.filter(x => x.id !== z.id))}
                    >
                      {z.name} ({z.kind === 'line' ? 'línea' : 'zona'}) ×
                    </button>
                  ))}
                </div>
              )}
            </div>

            {sameSceneChrono.length >= 2 && (
              <TrendSparkline sessions={sameSceneChrono} activeId={active.id} onSelect={onSelectSession} />
            )}
          </div>

          {/* Línea de tiempo sincronizada */}
          <div class="section">
            <div class="row" style={{justifyContent: 'space-between'}}>
              <h3>Línea de tiempo y hallazgos ({active.events.length})</h3>
              {!active.id.startsWith('demo-') && (
                <button type="button" class="btn ghost small" onClick={() => void onDeleteSession(active.id)}>Borrar sesión</button>
              )}
            </div>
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

          {/* Tarjeta móvil de evidencia (en iPad horizontal ya está fija en el panel derecho) */}
          {activeEvent && (
            <div class="card mobile-evidence-card" aria-live="polite">
              <h3>Evidencia del instante ({fmt(activeEvent.atSec, 2)} s)</h3>
              <div class={activeEvent.thumb ? 'preview' : ''}>
                {activeEvent.thumb && <img src={activeEvent.thumb} alt={'Evidencia visual en ' + fmt(activeEvent.atSec, 2) + ' s'} />}
                <div class="section" style={{gap: '6px'}}>
                  <p><strong>{activeEvent.title}</strong></p>
                  <p class="muted">{activeEvent.detail}</p>
                  {activeEvent.metricValue !== undefined && (
                    <p class="faint num">Medida: {fmt(activeEvent.metricValue, 3)} {activeEvent.metricUnit ?? ''}{activeEvent.zScore !== undefined ? ` · z = ${activeEvent.zScore > 0 ? '+' : ''}${num(activeEvent.zScore, 1)}` : ''}</p>
                  )}
                </div>
              </div>
              <button type="button" class="btn primary" onClick={onQuickAsk}>Investigar este hallazgo</button>
            </div>
          )}
        </>
      )}
      {!hasDemo && !active && <p class="faint">Carga un ejemplo o graba una sesión para comenzar.</p>}
    </div>
  );
}

/* ============================ 2. COMPARAR 2 SESIONES LADO A LADO ============================ */

function CompareCenter({
  sessions, sessionA, sessionB, sources, rules, hypotheses, onChangeA, onChangeB, onLoadDemo,
}: {
  sessions: SessionRecord[];
  sessionA: SessionRecord | null;
  sessionB: SessionRecord | null;
  sources: ReturnType<typeof liveSources.peek>;
  rules: WatchRule[];
  hypotheses: ReturnType<typeof liveHypotheses.peek>;
  onChangeA: (id: string) => void;
  onChangeB: (id: string) => void;
  onLoadDemo: () => Promise<void>;
}) {
  const [syncByEvent, setSyncByEvent] = useState(true);

  if (sessions.length < 2) {
    return (
      <div class="card hero-card">
        <span class="eyebrow">Comparación sincronizada</span>
        <p class="answer-title">Necesitas al menos dos sesiones para comparar</p>
        <p class="muted">Graba dos ensayos, importa dos vídeos o carga el ejemplo interactivo para comparar velocidad, recuento, cambio visual e inclinación lado a lado.</p>
        <button type="button" class="btn primary" onClick={() => void onLoadDemo()}>Cargar ejemplo interactivo</button>
      </div>
    );
  }

  const a = sessionA ?? sessions[0]!;
  const b = sessionB ?? sessions.find(s => s.id !== a.id) ?? sessions[1]!;
  const cmp = useMemo(() => runTool('compare_two_sessions', {sessionA: a.id, sessionB: b.id}, {sessions, sources, rules, hypotheses}), [a.id, b.id, sessions, sources, rules, hypotheses]);
  const pmA = sessionPrimaryMetric(a);
  const pmB = sessionPrimaryMetric(b);
  const syncEvent = cmp.data['syncEvent'] as {
    kind: string; label: string; atSecA: number; atSecB: number; offsetSec: number;
    alignedA: {relSec: number; title: string; severity: string}[];
    alignedB: {relSec: number; title: string; severity: string}[];
  } | null | undefined;

  return (
    <div class="section">
      <div class="card">
        <div class="row" style={{justifyContent: 'space-between'}}>
          <span class="eyebrow">Comparación lado a lado</span>
          {syncEvent && (
            <button type="button" class="quick-chip" aria-pressed={syncByEvent} onClick={() => setSyncByEvent(!syncByEvent)}>
              Sincronizada por evento común ({syncEvent.offsetSec >= 0 ? '+' : ''}{fmt(syncEvent.offsetSec, 2)} s)
            </button>
          )}
        </div>
        <p class="answer-title">{cmp.summary}</p>
        <div class="compare-selectors">
          <div class="field">
            <label for="cmp-a">Sesión A</label>
            <select id="cmp-a" class="input" value={a.id} onChange={e => onChangeA((e.target as HTMLSelectElement).value)}>
              {sessions.map(s => <option key={s.id} value={s.id}>{s.title} ({s.sceneTag})</option>)}
            </select>
          </div>
          <div class="field">
            <label for="cmp-b">Sesión B</label>
            <select id="cmp-b" class="input" value={b.id} onChange={e => onChangeB((e.target as HTMLSelectElement).value)}>
              {sessions.map(s => <option key={s.id} value={s.id}>{s.title} ({s.sceneTag})</option>)}
            </select>
          </div>
        </div>
      </div>

      <div class="compare-grid">
        <div class="card">
          <div class="row" style={{justifyContent: 'space-between'}}>
            <strong>{a.title}</strong>
            <span class="faint num">{a.sceneTag}</span>
          </div>
          <ZoneCanvas session={a} zones={a.zones} markerSec={syncByEvent && syncEvent ? syncEvent.atSecA : null} />
          <dl class="kv">
            <dt>Métrica principal</dt><dd class="num">{pmA ? `${fmt(pmA.value, 2)} ${pmA.unit}` : '—'}</dd>
            <dt>Duración</dt><dd class="num">{fmt(a.durationSec, 2)} s</dd>
            <dt>Elementos</dt><dd class="num">{a.summary.objectCount}</dd>
            <dt>Cambio visual / luz</dt><dd class="num">{Math.round(a.summary.changeScore * 100)} %</dd>
            <dt>Inclinación sensor</dt><dd class="num">{a.sensor?.tiltDeg !== undefined ? `${a.sensor.tiltDeg}°` : '—'}</dd>
            <dt>Calidad de captura</dt><dd>{a.captureQuality?.grade ?? 'alta'}</dd>
            <dt>Anomalías</dt><dd class="num">{a.summary.anomalyCount}</dd>
          </dl>
          {syncByEvent && syncEvent && (
            <div class="section" style={{gap: '4px'}}>
              <span class="eyebrow">Eventos alineados (t = 0 en {syncEvent.label})</span>
              {syncEvent.alignedA.slice(0, 4).map((ev, i) => (
                <div key={i} class="faint num">{ev.relSec >= 0 ? '+' : ''}{fmt(ev.relSec, 2)} s · {ev.title}</div>
              ))}
            </div>
          )}
        </div>

        <div class="card">
          <div class="row" style={{justifyContent: 'space-between'}}>
            <strong>{b.title}</strong>
            <span class="faint num">{b.sceneTag}</span>
          </div>
          <ZoneCanvas session={b} zones={b.zones} markerSec={syncByEvent && syncEvent ? syncEvent.atSecB : null} />
          <dl class="kv">
            <dt>Métrica principal</dt><dd class="num">{pmB ? `${fmt(pmB.value, 2)} ${pmB.unit}` : '—'}</dd>
            <dt>Duración</dt><dd class="num">{fmt(b.durationSec, 2)} s</dd>
            <dt>Elementos</dt><dd class="num">{b.summary.objectCount}</dd>
            <dt>Cambio visual / luz</dt><dd class="num">{Math.round(b.summary.changeScore * 100)} %</dd>
            <dt>Inclinación sensor</dt><dd class="num">{b.sensor?.tiltDeg !== undefined ? `${b.sensor.tiltDeg}°` : '—'}</dd>
            <dt>Calidad de captura</dt><dd>{b.captureQuality?.grade ?? 'alta'}</dd>
            <dt>Anomalías</dt><dd class="num">{b.summary.anomalyCount}</dd>
          </dl>
          {syncByEvent && syncEvent && (
            <div class="section" style={{gap: '4px'}}>
              <span class="eyebrow">Eventos alineados (desfase {syncEvent.offsetSec >= 0 ? '+' : ''}{fmt(syncEvent.offsetSec, 2)} s)</span>
              {syncEvent.alignedB.slice(0, 4).map((ev, i) => (
                <div key={i} class="faint num">{ev.relSec >= 0 ? '+' : ''}{fmt(ev.relSec, 2)} s · {ev.title}</div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/** Gráfica de tendencia entre sesiones con marcador automático de punto de cambio (regime shift). */
function TrendSparkline({sessions, activeId, onSelect}: {sessions: SessionRecord[]; activeId: string; onSelect: (id: string) => void}) {
  const pts = sessions.map(s => {
    const pm = sessionPrimaryMetric(s);
    return {id: s.id, title: s.title, value: pm ? pm.value : s.summary.objectCount, unit: pm ? pm.unit : 'elem.', anomaly: s.summary.anomalyCount > 0};
  });
  const vals = pts.map(p => p.value);
  const cp = detectChangePoint(vals);
  const minV = Math.min(...vals);
  const maxV = Math.max(...vals);
  const span = Math.max(1e-3, maxV - minV);
  const W = 420, H = 84, padX = 20, padY = 16;
  const xAt = (i: number) => pts.length === 1 ? W / 2 : padX + (i / (pts.length - 1)) * (W - padX * 2);
  const yAt = (v: number) => H - padY - ((v - minV) / span) * (H - padY * 2);
  const poly = pts.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.value).toFixed(1)}`).join(' ');

  return (
    <div class="spark-wrap">
      <div class="row" style={{justifyContent: 'space-between'}}>
        <span class="eyebrow">Evolución en «{sessions[0]!.sceneTag}» ({pts[0]!.unit})</span>
        {cp.found && <span class="faint num">Cambio en #{cp.index + 1} ({cp.deltaPct >= 0 ? '+' : ''}{num(cp.deltaPct, 0)} %)</span>}
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} class="spark-svg" role="img" aria-label={`Tendencia entre ${pts.length} sesiones`}>
        {cp.found && (
          <line x1={xAt(cp.index)} y1="6" x2={xAt(cp.index)} y2={H - 6} stroke="var(--danger)" stroke-dasharray="3 3" stroke-width="1.3" />
        )}
        <polyline points={poly} fill="none" stroke="var(--accent)" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
        {pts.map((p, i) => {
          const isAct = p.id === activeId;
          return (
            <g key={p.id} style={{cursor: 'pointer'}} onClick={() => onSelect(p.id)}>
              {isAct && <circle cx={xAt(i)} cy={yAt(p.value)} r="8" fill="rgba(0,102,204,0.20)" />}
              <circle cx={xAt(i)} cy={yAt(p.value)} r={isAct ? '4.5' : '3.5'} fill={p.anomaly ? 'var(--danger)' : isAct ? 'var(--ink)' : 'var(--accent)'} />
              <title>{`${p.title}: ${fmt(p.value, 2)} ${p.unit}`}</title>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/* ============================ 3. PREGUNTAR ============================ */

function AskTab({
  sessions, rules, sources, hypotheses, onJump, onLoadDemo, onSaveLiving,
}: {
  sessions: SessionRecord[];
  rules: WatchRule[];
  sources: ReturnType<typeof liveSources.peek>;
  hypotheses: ReturnType<typeof liveHypotheses.peek>;
  onJump: (ref: EvidenceRef) => void;
  onLoadDemo: () => Promise<void>;
  onSaveLiving: (q: string) => Promise<void>;
}) {
  const [question, setQuestion] = useState('');
  const [localRes, setLocalRes] = useState<InvestigationResult | null>(null);
  const [agentRes, setAgentRes] = useState<AgentRunResult | null>(null);
  const [agentProgress, setAgentProgress] = useState('');
  const [askingRemote, setAskingRemote] = useState(false);
  const [remoteError, setRemoteError] = useState('');

  const ctx = useMemo(() => ({sessions, sources, rules, hypotheses}), [sessions, sources, rules, hypotheses]);
  const overview = useMemo(() => buildAgentOverview(ctx), [ctx]);
  const signedIn = Boolean(currentUser());
  // Anticipación: preguntas de localización con lo que de verdad aparece en las grabaciones analizadas.
  const quick = useMemo(() => {
    const seen = new Map<string, number>();
    for (const ses of sessions) if (!ses.deleted) for (const it of ses.videoScan?.inventory ?? []) seen.set(it.label, (seen.get(it.label) ?? 0) + it.frames);
    const top = [...seen.entries()].sort((a, b) => b[1] - a[1]).slice(0, 2).map(([label]) => `¿Dónde aparece «${label}»?`);
    return [...top, ...QUICK_QUESTIONS].slice(0, 7);
  }, [sessions]);

  function runLocal(qText: string) {
    const cleanQ = qText.trim();
    if (!cleanQ) return;
    setQuestion(cleanQ);
    setAgentRes(null);
    setRemoteError('');
    const result = investigateLocally(cleanQ, sessions, sources, rules, hypotheses);
    setLocalRes(result);
  }

  async function runAgent() {
    const cleanQ = question.trim();
    if (!cleanQ) return;
    setAskingRemote(true);
    setRemoteError('');
    setAgentProgress('Iniciando agente investigador…');
    try {
      const out = await runMistralAgent(cleanQ, ctx, {
        maxSteps: 4,
        onProgress: msg => setAgentProgress(msg),
        frames: async (sessionId, seconds) => {
          const ses = ctx.sessions.find(x => x.id === sessionId);
          if (!ses || ses.privacyMode === 'aggregate') return [];
          const {framesAt} = await import('../intelligence/videoscan.ts');
          return framesAt(ses, seconds);
        },
      });
      setAgentRes(out);
    } catch (err) {
      setRemoteError((err as Error).message);
    } finally {
      setAskingRemote(false);
      setAgentProgress('');
    }
  }

  async function saveSuggestedHyp(title: string, statement: string, source: 'axiom' | 'mistral') {
    // Las hipótesis de Mistral son explicaciones causales por comprobar (así se le pide en el servidor).
    await addHypothesis({title, statement, source, status: 'open', ...(source === 'mistral' ? {kind: 'causal' as const} : {}),
      evidenceSessionIds: sessions.slice(0, 3).map(s => s.id)});
    toast('Hipótesis guardada en Datos.', 'success');
  }

  return (
    <div class="section">
      {!sessions.length && (
        <div class="card">
          <p class="muted">Aún no hay sesiones guardadas para investigar. Carga el ejemplo interactivo para probar preguntas retroactivas y herramientas ahora mismo.</p>
          <button type="button" class="btn primary" onClick={() => void onLoadDemo()}>Cargar ejemplo interactivo</button>
        </div>
      )}

      <div class="card">
        <div class="field">
          <label for="inv-q">Pregunta sobre tus sesiones, causas rivales, recuentos o tablas CSV</label>
          <div class="row">
            <input
              id="inv-q"
              class="input grow"
              value={question}
              placeholder="Ej.: ¿Empezó a caer el recuento al bajar la luz o cuando cambió el encuadre?"
              onInput={e => setQuestion((e.target as HTMLInputElement).value)}
              onKeyDown={e => { if (e.key === 'Enter') runLocal(question); }}
            />
            <button type="button" class="btn primary" aria-label="Investigar pregunta" onClick={() => runLocal(question)}><IconSend /></button>
          </div>
        </div>

        <div class="quick-chips" role="group" aria-label="Preguntas rápidas">
          {quick.map(q => (
            <button key={q} type="button" class="quick-chip" onClick={() => runLocal(q)}>{q}</button>
          ))}
        </div>
      </div>

      {localRes && (
        <div class="card" aria-live="polite">
          <div class="row" style={{justifyContent: 'space-between'}}>
            <span class="status good">Cálculo local · 0,00 USD</span>
            <div class="row">
              <span class="faint num">{localRes.evidence.length} cita(s)</span>
              <button type="button" class="btn ghost small" onClick={() => void onSaveLiving(localRes.question)}>
                <IconBookmark />Guardar investigación
              </button>
            </div>
          </div>
          <p class="answer-title">{localRes.answer}</p>

          {localRes.missingData && localRes.missingData !== localRes.answer && (
            <div class="uncertainty-box" role="status">
              <span class="eyebrow">Datos que faltan</span>
              <p class="warn">{localRes.missingData}</p>
            </div>
          )}

          {localRes.toolsUsed && localRes.toolsUsed.length > 0 && (
            <div class="tool-trace" aria-label="Herramientas ejecutadas">
              {localRes.toolsUsed.map((t, i) => (
                <span key={i} class="tool-pill-sm num">{t.name}</span>
              ))}
            </div>
          )}

          {localRes.findings.length > 0 && (
            <ul class="bullets">
              {localRes.findings.map((f, i) => <li key={i}>{f}</li>)}
            </ul>
          )}

          {localRes.uncertainty && (
            <div class="uncertainty-box">
              <span class="eyebrow">Qué sigue siendo incierto</span>
              <p class="muted">{localRes.uncertainty}</p>
            </div>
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
            <summary>Investigar con Mistral Large 4 (14 herramientas · vista previa auditable)</summary>
            <div class="panel-body">
              <p class="muted">
                Mistral Large 4 (`mistral-large-4-0`) recibe únicamente este índice de escenas y el catálogo de 14 herramientas locales (sin fotos ni EXIF), parte de la evidencia que AXIOM ya calculó gratis en el dispositivo, elige qué más comprobar (hasta 4 pasos), y AXIOM verifica cada cifra y cada cita contra tus datos antes de mostrarla. Cada envío queda en el registro auditable.
              </p>
              <pre class="payload">{JSON.stringify({escenas: overview['escenas'], fuentes_csv: overview['fuentes_csv'], herramientas: 14}, null, 2)}</pre>
              {agentProgress && <p class="faint num">{agentProgress}</p>}
              {remoteError && <p style={{color: 'var(--danger)'}}>{remoteError}</p>}
              <button
                type="button"
                class="btn primary"
                disabled={!signedIn || !online.value || askingRemote || !question.trim()}
                onClick={() => void runAgent()}
              >
                {askingRemote ? (agentProgress || 'Investigando con Mistral Large 4…') : !signedIn ? 'Inicia sesión en Ajustes para usar Mistral Large 4' : !online.value ? 'Sin conexión' : 'Lanzar investigación con Mistral Large 4'}
              </button>
            </div>
          </details>
        </div>
      )}

      {agentRes && (
        <div class="card" aria-live="polite">
          <div class="row" style={{justifyContent: 'space-between'}}>
            <span class="status hypothesis">Mistral Agente · {agentRes.result.steps ?? 1} paso(s)</span>
            <span class="faint num">{agentRes.totalCostMicroUsd === 0 ? 'caché · 0 USD' : formatMicroUsd(agentRes.totalCostMicroUsd)}</span>
          </div>
          {agentRes.refusal ? (
            <p class="warn">{agentRes.refusal}</p>
          ) : <>
            <p class="answer-title">{agentRes.result.answer}</p>
            {agentRes.result.verification && (
              <p class={'verify-line ' + (agentRes.result.verification.score >= 0.85 ? 'good' : agentRes.result.verification.score >= 0.6 ? 'weak' : 'bad')}>
                <IconCheck />
                <span><strong>Verificado en tus datos: {Math.round(agentRes.result.verification.score * 100)} %</strong> · {agentRes.result.verification.label}{agentRes.result.verification.corrected ? ' · corregido tras la comprobación' : ''}</span>
              </p>
            )}
            {agentRes.result.toolsUsed && agentRes.result.toolsUsed.length > 0 && (
              <div class="tool-trace">
                {agentRes.result.toolsUsed.map((t, i) => <span key={i} class="tool-pill-sm num">{t.name}</span>)}
              </div>
            )}
            {agentRes.result.findings.length > 0 && (
              <ul class="bullets">{agentRes.result.findings.map((f, i) => <li key={i}>{f}</li>)}</ul>
            )}
            {agentRes.result.uncertainty && (
              <div class="uncertainty-box">
                <span class="eyebrow">Incertidumbre declarada</span>
                <p class="muted">{agentRes.result.uncertainty}</p>
              </div>
            )}
            {agentRes.result.evidence.length > 0 && (
              <div class="evidence-list">
                {agentRes.result.evidence.map((ev, i) => (
                  <button key={i} type="button" class="evidence-btn" onClick={() => onJump(ev)}>
                    <strong>{ev.sessionTitle}{ev.atSec !== undefined ? ` · ${fmt(ev.atSec, 2)} s` : ''}</strong>
                    <span class="faint">{ev.note}</span>
                  </button>
                ))}
              </div>
            )}
            {agentRes.hypotheses.map((h, i) => (
              <div key={i} class="row" style={{justifyContent: 'space-between'}}>
                <span class="muted"><strong>Hipótesis:</strong> {h.title} — {h.statement}</span>
                <button type="button" class="btn small" onClick={() => void saveSuggestedHyp(h.title, h.statement, 'mistral')}>Guardar</button>
              </div>
            ))}
            {agentRes.result.nextObservation && <p class="faint">Próxima observación sugerida: {agentRes.result.nextObservation}</p>}
          </>}
        </div>
      )}
    </div>
  );
}

/* ============================ 4. MEDICIONES SIN CÓDIGO Y ZONAS ============================ */

function RulesTab({
  sessions, rules, activeSession, onJump,
}: {
  sessions: SessionRecord[];
  rules: WatchRule[];
  activeSession: SessionRecord | null;
  onJump: (ref: EvidenceRef) => void;
}) {
  const [text, setText] = useState('');
  const [listening, setListening] = useState(false);
  const [selectedPreset, setSelectedPreset] = useState<ZonePresetId>('ab');
  const [sceneName, setSceneName] = useState(runtimePolicy.value.activeSceneTag || activeSession?.sceneTag || 'escena');
  const [privacyMode, setPrivacyMode] = useState<'personal' | 'aggregate'>('personal');
  const [customZones, setCustomZones] = useState<ZoneDef[]>(ZONE_PRESETS.ab.zones);
  const [drawKind, setDrawKind] = useState<'zone' | 'line'>('zone');
  const [replay, setReplay] = useState<{ruleName: string; hits: {session: SessionRecord; hit: RuleEvalHit}[]} | null>(null);

  const preview = useMemo(() => text.trim().length >= 6 ? compileNaturalRule(text, customZones) : null, [text, customZones]);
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
    const rule = await addNaturalRule(text, customZones);
    setText('');
    toast(`Regla «${rule.name}» guardada.`, 'success');
  }

  async function applyZonePreset(id: ZonePresetId) {
    setSelectedPreset(id);
    const preset = ZONE_PRESETS[id];
    const nextPrivacy: 'personal' | 'aggregate' = id === 'street' ? 'aggregate' : 'personal';
    setPrivacyMode(nextPrivacy);
    setCustomZones(preset.zones);
    const tag = sceneName.trim() || 'escena';
    await saveSceneSetup({sceneTag: tag, name: preset.label, zones: preset.zones, privacyMode: nextPrivacy});
    setObserverZones(preset.zones, tag, nextPrivacy);
    toast(nextPrivacy === 'aggregate'
      ? `Activado «${preset.label}»: solo recuentos y cruces agregados (sin miniaturas ni trayectorias individuales).`
      : `Zonas activas para «${tag}»: ${preset.label}.`, 'info');
  }

  async function saveReusableSetup() {
    const tag = sceneName.trim() || 'escena';
    await saveSceneSetup({
      sceneTag: tag,
      name: `Escena ${tag}`,
      zones: customZones,
      privacyMode,
    });
    setObserverZones(customZones, tag, privacyMode);
    toast(`Configuración reutilizable de «${tag}» guardada (${customZones.length} zonas · ${privacyMode === 'aggregate' ? 'agregado privado' : 'personal'}).`, 'success');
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

  const setupsList = Object.values(runtimePolicy.value.sceneSetups);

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

      {/* Configuración reutilizable de escena + lienzo dibujable */}
      <div class="card">
        <span class="eyebrow">Configuración reutilizable de escena y zonas</span>
        <div class="row">
          <input
            class="input grow"
            aria-label="Nombre de escena"
            value={sceneName}
            placeholder="p. ej. rampa-1 o calle-norte"
            onInput={e => setSceneName((e.target as HTMLInputElement).value)}
          />
          <button
            type="button"
            class="quick-chip"
            aria-pressed={privacyMode === 'aggregate'}
            onClick={() => setPrivacyMode(privacyMode === 'aggregate' ? 'personal' : 'aggregate')}
          >
            <IconShield />{privacyMode === 'aggregate' ? 'Agregado privado activo' : 'Modo personal'}
          </button>
        </div>

        <div class="quick-chips" role="group" aria-label="Disposición de zonas">
          {(Object.entries(ZONE_PRESETS) as [ZonePresetId, typeof ZONE_PRESETS[ZonePresetId]][]).map(([id, preset]) => (
            <button key={id} type="button" class="quick-chip" aria-pressed={selectedPreset === id} onClick={() => void applyZonePreset(id)}>
              {preset.label}
            </button>
          ))}
        </div>

        <div class="row" style={{justifyContent: 'space-between'}}>
          <span class="faint">Arrastra sobre el mapa para dibujar nuevas zonas o líneas de cruce geométrico:</span>
          <div class="row">
            <button type="button" class="quick-chip" aria-pressed={drawKind === 'zone'} onClick={() => setDrawKind('zone')}>Dibujar zona</button>
            <button type="button" class="quick-chip" aria-pressed={drawKind === 'line'} onClick={() => setDrawKind('line')}>Dibujar línea</button>
          </div>
        </div>

        <ZoneCanvas
          session={activeSession}
          zones={customZones}
          editable
          drawKind={drawKind}
          onZonesChange={setCustomZones}
        />

        {customZones.length > 0 && (
          <div class="quick-chips">
            {customZones.map(z => (
              <button key={z.id} type="button" class="quick-chip" onClick={() => setCustomZones(customZones.filter(x => x.id !== z.id))}>
                {z.name} ({z.kind === 'line' ? 'línea' : 'zona'}) ×
              </button>
            ))}
          </div>
        )}

        <div class="row">
          <button type="button" class="btn primary small" onClick={() => void saveReusableSetup()}>
            Guardar escena «{sceneName.trim() || 'escena'}» para reutilizar
          </button>
          {setupsList.length > 0 && (
            <span class="faint num">{setupsList.length} escena(s) guardada(s)</span>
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
              {replay.hits.map((item, i) => (
                <button
                  key={i}
                  type="button"
                  class="evidence-btn"
                  onClick={() => onJump({sessionId: item.session.id, sessionTitle: item.session.title, atSec: item.hit.atSec, note: item.hit.summary})}
                >
                  <div class="row" style={{justifyContent: 'space-between'}}>
                    <strong>{item.session.title} · {fmt(item.hit.atSec, 2)} s</strong>
                    <span class={'status ' + (item.hit.alert ? 'bad' : 'good')}>{item.hit.alert ? 'fuera de lo habitual' : 'habitual'}</span>
                  </div>
                  <span class="faint">{item.hit.summary}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* ============================ 5. DATOS, GRAFO, AUDITORÍA Y APRENDIZAJE ============================ */

function DataTab({
  sessions, sources, rules, hypotheses, learnings, hardCasesList, onJump,
}: {
  sessions: SessionRecord[];
  sources: ReturnType<typeof liveSources.peek>;
  rules: WatchRule[];
  hypotheses: ReturnType<typeof liveHypotheses.peek>;
  learnings: ReturnType<typeof liveLearnings.peek>;
  hardCasesList: ReturnType<typeof hardCases.peek>;
  onJump: (ref: EvidenceRef) => void;
}) {
  const [csvName, setCsvName] = useState('');
  const [csvText, setCsvText] = useState('');
  const [linkedScene, setLinkedScene] = useState('');
  const [discovering, setDiscovering] = useState(false);
  const [learningBusy, setLearningBusy] = useState(false);

  const correlations = useMemo(() => correlateSourcesWithSessions(sources, sessions), [sources, sessions]);
  const graph = useMemo(() => buildKnowledgeGraph(sessions, sources, rules, hypotheses), [sessions, sources, rules, hypotheses]);
  const clusters = useMemo(() => clusterHardCases(hardCasesList), [hardCasesList]);
  const policy = runtimePolicy.value;
  const auditEntries = outboundLog.value;

  async function importCsvText() {
    try {
      await addCsvSource(csvName || 'datos.csv', csvText, linkedScene || undefined);
      setCsvName('');
      setCsvText('');
      toast('Fuente CSV importada y cruzada con las sesiones.', 'success');
    } catch (err) {
      toast((err as Error).message, 'error');
    }
  }

  async function onPickCsvFile(file: File | undefined) {
    if (!file) return;
    const content = await file.text();
    try {
      await addCsvSource(file.name, content, linkedScene || undefined);
      toast(`Tabla «${file.name}» importada.`, 'success');
    } catch (err) {
      toast((err as Error).message, 'error');
    }
  }

  async function onDiscover() {
    setDiscovering(true);
    try {
      const found = await runPatternDiscovery();
      toast(found.length ? `AXIOM detectó ${found.length} patrón(es) nuevo(s).` : 'Sin patrones nuevos respecto a las hipótesis ya abiertas.', 'info');
    } finally {
      setDiscovering(false);
    }
  }

  async function onRunLearning() {
    setLearningBusy(true);
    try {
      const cycle = await runLearningCycle();
      if (cycle) toast(`Ciclo auditado listo: ${cycle.title}`, 'success');
      else toast('No hay casos dudosos repetidos ni nuevos hallazgos retroactivos pendientes.', 'info');
    } finally {
      setLearningBusy(false);
    }
  }

  return (
    <div class="section">
      {/* 1. Grafo de conocimiento */}
      <div class="card">
        <div class="row" style={{justifyContent: 'space-between'}}>
          <div>
            <span class="eyebrow">Ontología y procedencia</span>
            <p class="answer-title">Grafo local ({graph.nodes.length} entidades · {graph.summary.edges} relaciones)</p>
          </div>
          <span class="faint num">{graph.summary.scenes} escena(s)</span>
        </div>
        {graph.nodes.length === 0 ? (
          <p class="muted">El grafo se construye automáticamente al grabar sesiones, importar tablas CSV o crear reglas e hipótesis.</p>
        ) : (
          <div class="quick-chips">
            {graph.nodes.slice(0, 12).map(e => (
              <span key={e.id} class="pill">
                <strong style={{color: 'var(--accent)'}}>{NODE_KIND_ES[e.kind] ?? e.kind}</strong> {e.label}
              </span>
            ))}
          </div>
        )}
      </div>

      {/* 2. Fuentes externas CSV */}
      <div class="card">
        <h3>Fuentes externas (CSV / sensores) · {sources.length}</h3>
        <p class="muted">Sube una hoja CSV (p. ej. inclinación, luz, peso, superficie) para que AXIOM la cruce automáticamente con tus sesiones usando Pearson y Spearman.</p>
        <div class="row">
          <label class="btn small" style={{cursor: 'pointer'}}>
            Elegir archivo CSV
            <input type="file" accept=".csv,.tsv,text/csv,text/plain" hidden onChange={e => { void onPickCsvFile((e.target as HTMLInputElement).files?.[0]); (e.target as HTMLInputElement).value = ''; }} />
          </label>
          <input class="input grow" placeholder="Escena vinculada (opcional)" value={linkedScene} onInput={e => setLinkedScene((e.target as HTMLInputElement).value)} />
        </div>
        <details class="panel">
          <summary>Pegar tabla CSV manualmente</summary>
          <div class="panel-body">
            <input class="input" placeholder="Nombre (p. ej. experimentos-rampa.csv)" value={csvName} onInput={e => setCsvName((e.target as HTMLInputElement).value)} />
            <textarea class="input" placeholder="sesion,inclinacion_deg,luz_lux&#10;Rampa 1,10,400&#10;Rampa 2,14,220" value={csvText} onInput={e => setCsvText((e.target as HTMLTextAreaElement).value)} />
            <button type="button" class="btn primary small" disabled={!csvText.trim()} onClick={() => void importCsvText()}>Importar tabla</button>
          </div>
        </details>

        {sources.length > 0 && (
          <div class="list">
            {sources.map(s => (
              <div key={s.id} class="card-row">
                <div class="row" style={{justifyContent: 'space-between'}}>
                  <div>
                    <strong>{s.name}</strong>
                    <div class="faint num">{s.rows.length} filas · columnas: {s.columns.join(', ')}</div>
                  </div>
                  <button type="button" class="btn ghost small" onClick={() => void removeSource(s.id)}>Borrar</button>
                </div>
              </div>
            ))}
          </div>
        )}

        {correlations.length > 0 && (
          <div class="section" style={{gap: '6px'}}>
            <h3>Relaciones detectadas automáticamente</h3>
            <ul class="bullets">
              {correlations.slice(0, 4).map((c, i) => <li key={i}>{c.summary}</li>)}
            </ul>
          </div>
        )}
      </div>

      {/* 3. Hipótesis y predicciones */}
      <div class="card">
        <div class="row" style={{justifyContent: 'space-between'}}>
          <h3>Hipótesis y predicciones ({hypotheses.length})</h3>
          <button type="button" class="btn small" disabled={discovering || !sessions.length} onClick={() => void onDiscover()}>
            {discovering ? 'Buscando…' : 'Buscar patrones'}
          </button>
        </div>
        {hypotheses.length === 0 ? (
          <p class="muted">Cuando acumules sesiones o cruces una tabla CSV, AXIOM propondrá patrones e hipótesis contrastables.</p>
        ) : (
          <div class="list">
            {hypotheses.map(h => (
              <div key={h.id} class="card-row">
                <div class="section" style={{gap: '5px'}}>
                  <div class="row" style={{justifyContent: 'space-between'}}>
                    <strong>{h.title}</strong>
                    <span class={'status ' + (h.status === 'supported' ? 'good' : h.status === 'refuted' ? 'bad' : 'weak')}>
                      {h.status === 'supported' ? 'confirmada' : h.status === 'refuted' ? 'refutada' : h.status === 'inconclusive' ? 'sin concluir' : 'abierta'}
                    </span>
                  </div>
                  {h.kind && <span class="pill-tag demo-tag" title={HYPOTHESIS_KIND[h.kind].hint}>{HYPOTHESIS_KIND[h.kind].label}</span>}
                  <p class="muted">{h.statement}</p>
                  {h.kind && <p class="faint">{HYPOTHESIS_KIND[h.kind].hint}</p>}
                  {h.prediction && (
                    <p class="faint num">
                      Predicción: {PREDICTION_METRIC[h.prediction.metric]} en [{fmt(h.prediction.expectedRange[0], 2)}, {fmt(h.prediction.expectedRange[1], 2)}] {h.prediction.unit}
                      {h.prediction.actualValue !== undefined ? ` → medido ${fmt(h.prediction.actualValue, 2)} ${h.prediction.unit}` : ' (pendiente de próxima sesión)'}
                    </p>
                  )}
                  <div class="row">
                    {h.status !== 'supported' && <button type="button" class="btn ghost small" onClick={() => void updateHypothesisStatus(h.id, 'supported')}>Confirmar</button>}
                    {h.status !== 'refuted' && <button type="button" class="btn ghost small" onClick={() => void updateHypothesisStatus(h.id, 'refuted')}>Descartar</button>}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* 4. Auditoría saliente de Mistral */}
      <div class="card">
        <div class="row" style={{justifyContent: 'space-between'}}>
          <h3>Auditoría de envíos a Mistral ({auditEntries.length})</h3>
          <span class="faint">Solo metadatos y texto autorizado</span>
        </div>
        {auditEntries.length === 0 ? (
          <p class="muted">Cero consultas salientes enviadas a Mistral. Todo lo que ves se ha calculado localmente a 0,00 USD.</p>
        ) : (
          <div class="list">
            {auditEntries.slice(0, 8).map(e => (
              <div key={e.id} class="card-row">
                <div class="row" style={{justifyContent: 'space-between'}}>
                  <strong class="num">{e.mode} · {e.model}</strong>
                  <span class="faint num">{fmtDate(e.at)} · {fmt(e.bytesSent / 1024, 1)} KB · {e.cached ? 'caché' : e.costMicroUsd != null ? formatMicroUsd(e.costMicroUsd) : '—'}</span>
                </div>
                <p class="faint">{e.summary}</p>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* 5. Aprendizaje auditado con rollback no destructivo */}
      <div class="card">
        <div class="row" style={{justifyContent: 'space-between'}}>
          <div>
            <h3>Aprendizaje auditado y vuelta atrás</h3>
            <p class="faint num">
              Política v{policy.version} · margen suave T4 {num(policy.priorSoftMargin, 2)} · reenganche {num(policy.trackMaxAgeSec, 1)} s · {policy.activeCycleIds.length} ciclo(s) activos
            </p>
          </div>
          <button type="button" class="btn small primary" disabled={learningBusy} onClick={() => void onRunLearning()}>
            {learningBusy ? 'Evaluando…' : 'Evaluar mejora'}
          </button>
        </div>
        <p class="muted">
          Adoptar un ciclo modifica el comportamiento real de AXIOM. Revertir un ciclo recalcula la política desde cero preservando el resto de mejoras que sigan adoptadas.
        </p>

        {clusters.length > 0 && (
          <div class="section" style={{gap: '6px'}}>
            <h3>Dudas agrupadas ({clusters.length})</h3>
            <div class="quick-chips">
              {clusters.slice(0, 4).map(c => (
                <span key={c.key} class="pill num">«{c.label}» · {c.count}× (margen {num(c.meanMargin, 2)})</span>
              ))}
            </div>
          </div>
        )}

        {learnings.length > 0 && (
          <div class="list">
            {learnings.map(l => (
              <div key={l.id} class="card-row">
                <div class="section" style={{gap: '6px'}}>
                  <div class="row" style={{justifyContent: 'space-between'}}>
                    <strong>{l.title}</strong>
                    <div class="row">
                      <span class="status">{l.scope === 'general' ? 'capacidad general' : 'escena'}</span>
                      <span class={'status ' + (l.status === 'adopted' ? 'good' : l.status === 'reverted' ? 'bad' : 'weak')}>
                        {l.status === 'adopted' ? 'adoptado' : l.status === 'reverted' ? 'revertido' : 'propuesto'}
                      </span>
                    </div>
                  </div>
                  <p class="muted">{l.explanation}</p>
                  <p class="faint num">Antes: {l.beforeMetric} → Después: {l.afterMetric}</p>
                  {l.validationReport && (
                    <div class="uncertainty-box">
                      <span class="eyebrow">
                        {l.validationReport.kind === 'measured_holdout' ? 'Prueba medida en hold-out' : 'Proyección local (sin hold-out distinto)'}
                      </span>
                      <p class="faint num">
                        {l.validationReport.evaluatedOn}: {l.validationReport.beforeScore} → {l.validationReport.afterScore} · regresión: {l.validationReport.regressionCheck}
                      </p>
                      {l.validationReport.tradeoff && <p class="faint">Compromiso: {l.validationReport.tradeoff}</p>}
                    </div>
                  )}
                  {l.retroactiveFindings.length > 0 && (
                    <div class="evidence-list">
                      {l.retroactiveFindings.slice(0, 3).map((rf, i) => (
                        <button key={i} type="button" class="evidence-btn" onClick={() => onJump({sessionId: rf.sessionId, sessionTitle: rf.sessionTitle, atSec: rf.atSec, note: rf.note})}>
                          <strong>{rf.sessionTitle} · {fmt(rf.atSec, 2)} s</strong>
                          <span class="faint">{rf.note}</span>
                        </button>
                      ))}
                    </div>
                  )}
                  <div class="row">
                    {l.status !== 'adopted' && (
                      <button
                        type="button"
                        class="btn small primary"
                        onClick={async () => {
                          await adoptLearningCycle(l.id);
                          toast('Mejora adoptada en el motor en vivo.', 'success');
                        }}
                      >
                        Adoptar mejora
                      </button>
                    )}
                    {l.status === 'adopted' && (
                      <button
                        type="button"
                        class="btn ghost small"
                        onClick={async () => {
                          await revertLearningCycle(l.id);
                          toast('Mejora revertida preservando los demás ciclos adoptados.', 'info');
                        }}
                      >
                        Revertir
                      </button>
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
  onresult: ((ev: {results?: {0?: {0?: {transcript?: string}}}}) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start(): void;
}
