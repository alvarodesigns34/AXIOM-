// Pantalla principal: captura directa en iPhone 13 y puerta editorial en iPad 11" horizontal.
// Acciones principales etiquetadas (Observar, Medir, Investigar) y recuperación inmediata de sesiones interrumpidas.
import {useEffect, useRef, useState} from 'preact/hooks';
import {computed} from '@preact/signals';
import type {Box} from '../core/types.ts';
import {cameraState, cameraMessage, still, sheet, open, toast, online, newCaptureGroup, toasts, captureMode} from '../app/state.ts';
import {settings} from '../app/settings.ts';
import {openCamera, closeCamera, loadImageFile} from '../camera/camera.ts';
import * as live from '../perception/live.ts';
import {liveConcepts} from '../memory/knowledge.ts';
import {modelStates, probe} from '../perception/models.ts';
import {currentUser} from '../cloud/client.ts';
import {syncState} from './sync.ts';
import {IconAsk, IconMemory, IconSettings, IconTeach, IconImage, IconCamera, IconCube, IconPulse, IconRadar, IconShield, IconMoon, IconBack, IconVideo, AxiomMark} from './icons.tsx';
import {Sheets} from './Sheets.tsx';
import {lab, tap as labTap} from '../lab/lab.ts';
import {priorVisual, setPriorEnabled, priorActive} from '../perception/experimental.ts';
import {
  discardInterruptedObservation, interruptedDraft, observerState,
  recoverInterruptedObservation, setObserverZones, startObserving, stopObserving, addExternalProvisional,
} from '../intelligence/observer.ts';
import {keyframeFrom, liveCheck, resetLiveCheck, runLiveCheck} from '../intelligence/livecheck.ts';
import {extensionFor, recordingState, startRecording, stopRecording} from '../intelligence/recorder.ts';
import {persistSessionVideo} from '../intelligence/video.ts';
import {liveSessions, savedInvestigations, updateSessionRecord} from '../intelligence/store.ts';
import {runtimePolicy} from '../intelligence/runtime.ts';
import {num} from '../intelligence/es.ts';

/** Geometría de "object-fit: cover": convierte entre coordenadas normalizadas del fotograma y píxeles de pantalla. */
export function coverMap(W: number, H: number, vw: number, vh: number) {
  const s = Math.max(W / vw, H / vh);
  const dw = vw * s, dh = vh * s, ox = (W - dw) / 2, oy = (H - dh) / 2;
  return {
    toScreen: (b: Box) => ({x: ox + b.x * dw, y: oy + b.y * dh, w: b.w * dw, h: b.h * dh}),
    toFrame: (b: Box): Box => ({x: (b.x - ox) / dw, y: (b.y - oy) / dh, w: b.w / dw, h: b.h / dh}),
    point: (px: number, py: number) => ({x: (px - ox) / dw, y: (py - oy) / dh})
  };
}

const learnedCount = computed(() => liveConcepts.value.length);

function sourceSize(video: HTMLVideoElement | null) {
  const c = still.value;
  if (c) return {vw: c.width, vh: c.height};
  return {vw: video?.videoWidth || 3, vh: video?.videoHeight || 4};
}

export function App() {
  const stageRef = useRef<HTMLDivElement>(null);
  const dockRef = useRef<HTMLDivElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const stillRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [size, setSize] = useState({W: innerWidth, H: innerHeight});
  const [, setFrameTick] = useState(0);

  useEffect(() => {
    const el = stageRef.current!;
    const observer = new ResizeObserver(() => setSize({W: el.clientWidth, H: el.clientHeight}));
    observer.observe(el);
    void probe('dinov2s');
    return () => observer.disconnect();
  }, []);

  // Pinta la imagen fija dentro del escenario.
  useEffect(() => {
    const host = stillRef.current;
    if (!host) return;
    host.replaceChildren();
    if (still.value) { still.value.className = 'still'; host.append(still.value); }
  }, [still.value]);

  const state = cameraState.value;
  const {vw, vh} = sourceSize(videoRef.current);
  const map = coverMap(size.W, size.H, vw, vh);

  // Visor por defecto: cuadrado centrado algo por encima del centro (zona cómoda de encuadre).
  const side = Math.min(size.W * 0.66, size.H * 0.42);
  const defaultScreen = {x: (size.W - side) / 2, y: size.H * 0.43 - side / 2, w: side, h: side};
  useEffect(() => { live.setReticle(clampBox(map.toFrame(defaultScreen))); }, [size.W, size.H, vw, vh]);

  function ensurePriorReady() {
    if (settings.value.experimentalModels && !priorActive()) {
      void setPriorEnabled(true).then(() => { if (still.value) void live.refreshStill().catch(() => {}); });
    }
  }

  async function startCamera() {
    const video = videoRef.current!;
    cameraState.value = 'starting';
    cameraMessage.value = '';
    still.value = null;
    live.clearStill();
    ensurePriorReady();
    try {
      const stream = await openCamera(video);
      stream.getVideoTracks()[0]?.addEventListener('ended', () => {
        live.stop(); cameraState.value = 'off'; cameraMessage.value = 'La cámara se detuvo. Vuelve a abrirla.';
      });
      video.addEventListener('loadedmetadata', () => setFrameTick(t => t + 1), {once: true});
      setFrameTick(t => t + 1);
      newCaptureGroup();
      cameraState.value = 'on';
      live.select(null);
      live.start(video);
    } catch (error) {
      cameraState.value = 'error';
      cameraMessage.value = (error as Error).message;
    }
  }

  /** Cierra la grabación: guarda la sesión, enlaza el vídeo local (modo personal) y abre el análisis. */
  async function finishRecording(openAfter: boolean) {
    const video = await stopRecording();
    const saved = await stopObserving();
    if (!saved) return;
    let session = saved;
    if (video && saved.privacyMode !== 'aggregate' && video.blob.size > 0) {
      const stamp = new Date(saved.startedAt).toISOString().slice(0, 19).replace(/[:T]/g, '-');
      const name = `grabacion-${stamp}.${extensionFor(video.mimeType)}`;
      const stored = await persistSessionVideo(saved.id, video.blob, name);
      session = {...saved, videoName: name, updatedAt: Date.now(), videoMeta: {
        sizeBytes: video.blob.size, mimeType: video.mimeType, totalDurationSec: saved.durationSec, persistedLocally: stored.persisted}};
      await updateSessionRecord(session);
      if (!stored.persisted && stored.reason) toast(stored.reason, 'info', 6000);
      // Cronología, inventario y tramos de la grabación, en segundo plano y en el dispositivo (0 USD).
      if (stored.persisted) void import('../intelligence/videoscan.ts').then(m => m.ensureVideoScan(session)).catch(() => {});
    }
    if (openAfter) {
      toast(`Grabación analizada: ${session.summary.headline}`, 'success');
      open('investigate', session.id + '|briefing');
    }
  }

  async function toggleRecord() {
    if (observerState.value.active) { await finishRecording(true); return; }
    const tag = runtimePolicy.value.activeSceneTag || 'escena';
    startObserving(tag);
    const agg = observerState.value.privacyMode === 'aggregate';
    const stream = videoRef.current?.srcObject as MediaStream | null;
    const recording = !agg && settings.value.recordVideo && stream ? startRecording(stream) : false;
    toast(agg
      ? 'Grabando en Calle agregada: solo recuentos, sin vídeo, miniaturas ni trayectorias individuales.'
      : recording ? 'Grabando. Al detener, AXIOM analiza la grabación y te lleva a los hallazgos.'
        : 'Grabando hallazgos (este navegador no permite guardar el vídeo).', 'info');
  }

  function togglePrivacy() {
    const next = observerState.value.privacyMode === 'aggregate' ? 'personal' : 'aggregate';
    setObserverZones(observerState.value.zones, runtimePolicy.value.activeSceneTag || 'escena', next);
    toast(next === 'aggregate'
      ? 'Calle agregada: solo recuentos agregados, nunca vídeo, miniaturas ni trayectorias individuales.'
      : 'Modo personal: se guarda el vídeo en este dispositivo para revisar cada evento.', 'info');
  }

  const mode = captureMode.value;
  const recState = recordingState.value;

  async function onRecoverDraft() {
    const recovered = await recoverInterruptedObservation();
    if (recovered) {
      toast(`Sesión recuperada (${num(recovered.durationSec, 0)} s) con hueco anotado.`, 'success');
      open('investigate', recovered.id);
    }
  }

  /** Vuelve a la portada: cierra la cámara (guardando una grabación en curso) o descarta la foto. */
  function goHome() {
    if (cameraState.value === 'on') stopCamera();
    still.value = null;
    live.clearStill();
    live.select(null);
  }

  function stopCamera() {
    if (observerState.value.active) void finishRecording(false);
    live.stop();
    closeCamera(videoRef.current!);
    cameraState.value = 'off';
  }

  async function pickPhoto(file: File | undefined) {
    if (!file) return;
    try {
      if (cameraState.value === 'on') stopCamera();
      ensurePriorReady();
      const canvas = await loadImageFile(file);
      still.value = canvas;
      newCaptureGroup();
      live.select(null);
      setFrameTick(t => t + 1);
      await live.analyzeStill(canvas);
    } catch (error) {
      toast((error as Error).message, 'error');
    }
  }

  // Tocar: un objeto detectado lo enfoca; tocar fuera enfoca esa zona; tocar el foco actual vuelve al visor.
  function onTap(event: PointerEvent) {
    if (state !== 'on' && !still.value) return;
    const rect = stageRef.current!.getBoundingClientRect();
    const px = event.clientX - rect.left, py = event.clientY - rect.top;
    const hit = live.tracks.value.find(t => { const b = map.toScreen(t.box); return px >= b.x && px <= b.x + b.w && py >= b.y && py <= b.y + b.h; });
    if (sheet.value === 'lab' && labTap(map.point(px, py), hit?.id ?? null)) return;
    const f = live.focus.value;
    if (f) { const b = map.toScreen(f.box); if (px >= b.x && px <= b.x + b.w && py >= b.y && py <= b.y + b.h && (f.trackId === hit?.id || !hit)) { live.select(null); void live.refreshStill(); return; } }
    if (hit) live.select(hit.id, hit.box);
    else {
      const s = Math.min(size.W, size.H) * 0.42;
      live.select(null, clampBox(map.toFrame({x: px - s / 2, y: py - s / 2, w: s, h: s})));
    }
    void live.refreshStill();
  }

  const focus = live.focus.value;
  const focusScreen = focus ? map.toScreen(focus.box) : defaultScreen;
  const rec = focus?.recognition ?? null;
  const locked = Boolean(rec?.conceptId && rec.stable);
  const active = state === 'on' || Boolean(still.value);
  const caption = captionFor(active, rec, focus?.label ?? null);
  const user = currentUser();
  const sync = syncState.value;
  const model = modelStates.value['dinov2s'];
  const priorModel = modelStates.value[settings.value.visionEngine === 'precision' ? 'siglip2' : 'dinov2sT3'];
  const obs = observerState.value;
  const draft = interruptedDraft.value;

  // Lectura opcional de Mistral durante la grabación: se reinicia al empezar y se evalúa cada ~5 s.
  useEffect(() => { if (obs.active) resetLiveCheck(); }, [obs.active, obs.startedAt]);
  const liveTick = Math.floor(obs.elapsedSec / 5);
  useEffect(() => {
    if (!obs.active || !settings.value.liveMistral) return;
    const cur = observerState.value;
    void runLiveCheck({
      enabled: true,
      elapsedSec: cur.elapsedSec,
      context: {privacyMode: cur.privacyMode, provisional: cur.provisional ?? [], recent: cur.recent ?? [], cameraMotion: cur.cameraMotion},
      frame: () => keyframeFrom(live.latestFrame),
      budgetOk: async () => {
        if (!currentUser()) return {ok: false, reason: 'Inicia sesión para usar Mistral durante la grabación.'};
        const {assistantStatus, mistralAvailability} = await import('../cloud/client.ts');
        return mistralAvailability(await assistantStatus());
      },
      call: async (question, context, images) => (await import('../cloud/client.ts')).agentStepRemote(question, context, images),
      audit: (res, bytes, withImage) => void import('../intelligence/runtime.ts').then(m => m.recordOutboundAudit({
        mode: 'agent_step', model: res.model ?? 'mistral', bytesSent: bytes, costMicroUsd: res.cost, cached: Boolean(res.cached),
        summary: `Lectura durante la grabación${withImage ? ' (1 fotograma)' : ' (sin imagen)'}`,
      })).catch(() => {}),
    }).then(addExternalProvisional);
  }, [obs.active, liveTick]);

  return (
    <div class="app">
      <div class="stage" ref={stageRef} onPointerUp={onTap}>
        <video ref={videoRef} playsInline muted hidden={state !== 'on'} aria-label="Vista de la cámara"
          style={live.lowLight.value.active ? {filter: `brightness(${(1 + live.lowLight.value.darkness * 1.6).toFixed(2)}) contrast(1.06) saturate(0.92)`} : undefined} />
        <div ref={stillRef} hidden={!still.value} />
        {active && <svg class="overlay" width={size.W} height={size.H} aria-hidden="true">
          {obs.active && obs.zones.map(z => {
            const b = map.toScreen(z.box);
            return <g key={z.id}>
              {z.kind === 'line'
                ? <line x1={b.x} y1={b.y + b.h / 2} x2={b.x + b.w} y2={b.y + b.h / 2} stroke="rgba(10,132,255,.9)" stroke-dasharray="6 4" stroke-width="2.2" />
                : <rect x={b.x} y={b.y} width={b.w} height={b.h} rx="12" fill="rgba(10,132,255,.10)" stroke="rgba(10,132,255,.65)" stroke-dasharray="6 4" stroke-width="1.6" />}
              <text class="box-label" x={b.x + 10} y={b.y + 20}>{z.name}</text>
            </g>;
          })}
          {live.tracks.value.filter(t => t.id !== focus?.trackId).map(t => {
            const b = map.toScreen(t.box);
            return <g key={t.id}><rect class="box" x={b.x} y={b.y} width={b.w} height={b.h} rx="12" />
              {t.name && <text class="box-label" x={b.x + 8} y={b.y + 18}>{t.name}</text>}</g>;
          })}
          {sheet.value === 'lab' && lab.value.marks.map((m, i) => {
            const p = map.toScreen({x: m.x, y: m.y, w: 0, h: 0});
            return <g key={'m' + i}><circle cx={p.x} cy={p.y} r="7" fill="none" stroke="#0a84ff" stroke-width="2.2" />
              <text class="box-label" x={p.x + 11} y={p.y + 4}>{(lab.value.mode === 'marking' ? i < 8 : i < 4) ? (i % 4) + 1 : 'centro'}</text></g>;
          })}
          {sheet.value === 'lab' && lab.value.marks.length >= 4 && <polygon points={lab.value.marks.slice(0, 4).map(m => { const p = map.toScreen({x: m.x, y: m.y, w: 0, h: 0}); return p.x + ',' + p.y; }).join(' ')}
            fill="rgba(10,132,255,.10)" stroke="#0a84ff" stroke-width="1.6" />}
        </svg>}
        {active && sheet.value !== 'lab' && !(mode === 'record' && state === 'on') && <div class={'reticle' + (locked ? ' locked' : '') + ' tag-' + tagPlacement(focusScreen, dockRef.current?.offsetTop ?? size.H - 240)} style={{left: focusScreen.x + 'px', top: focusScreen.y + 'px', width: focusScreen.w + 'px', height: focusScreen.h + 'px'}}>
          <i /><i /><i /><i />
          <Tag rec={rec} label={focus?.label ?? null} />
        </div>}
      </div>

      {!active && (
        <Intro
          state={state}
          hasDraft={Boolean(draft)}
          draftSec={draft ? Math.max(0, (draft.lastSavedAt - draft.startedAt) / 1000) : 0}
          onRecover={() => void onRecoverDraft()}
          onDiscardDraft={() => void discardInterruptedObservation()}
          onCamera={startCamera}
          onPhoto={() => fileRef.current?.click()}
          onInvestigate={id => open('investigate', id)}
        />
      )}
      <input ref={fileRef} type="file" accept="image/*" hidden onChange={e => { void pickPhoto((e.target as HTMLInputElement).files?.[0]); (e.target as HTMLInputElement).value = ''; }} />

      {active && <div class="topbar">
        <button class="home-btn" onClick={goHome} aria-label="Volver al inicio"><IconBack /><span>Inicio</span></button>
        <div class="chips">
          {!online.value && <span class="chip"><span class="dot warn" />Sin conexión</span>}
          {live.lowLight.value.active && <span class="chip night" title="Realce nocturno activo"><IconMoon />Poca luz</span>}
          {model?.status === 'downloading' && <span class="chip num">Motor {Math.round(model.progress * 100)} %</span>}
          {priorModel?.status === 'downloading' && <span class="chip num">Visual {Math.round(priorModel.progress * 100)} %</span>}
          {user && sync.pending > 0 && <span class="chip"><span class="dot warn" />{sync.pending}</span>}
          <div class="tool-pill">
            <button class="icon-btn" title="Escena" aria-label="Escena" onClick={() => open('scene')}><IconCube /></button>
            <button class="icon-btn" title="Investigar" aria-label="Investigar" onClick={() => open('investigate')}><IconRadar /></button>
            <button class="icon-btn" title={still.value ? 'Abrir cámara' : 'Elegir una foto'} aria-label={still.value ? 'Abrir cámara' : 'Elegir una foto'} onClick={() => still.value ? void startCamera() : fileRef.current?.click()}>{still.value ? <IconCamera /> : <IconImage />}</button>
            <button class="icon-btn" title="Ajustes" aria-label="Ajustes" onClick={() => open('settings')}><IconSettings /></button>
          </div>
        </div>
      </div>}
      {!active && (model?.status === 'downloading' || priorModel?.status === 'downloading') && (
        <div class="home-progress num" role="status">Preparando el reconocimiento · {Math.round(((priorModel?.status === 'downloading' ? priorModel.progress : model?.progress) ?? 0) * 100)} %</div>
      )}

      {/* Estado de grabación en curso, como el contador de la Cámara de iOS */}
      {active && obs.active && (
        <div class="rec-status" role="status" aria-live="polite">
          <span class="rec-pill num"><span class="dot live" aria-hidden="true" />{formatClock(obs.elapsedSec)}</span>
          <span class="rec-meta">
            {obs.eventCount} {obs.eventCount === 1 ? 'evento' : 'eventos'}
            {obs.privacyMode === 'aggregate' ? ' · sin vídeo' : recState.active ? ' · vídeo local' : recState.capped ? ' · vídeo al tope' : ''}
            {obs.cameraMotion ? ` · ${obs.cameraMotion}` : !obs.referenceReliable ? ' · cámara movida' : ''}
            {obs.peopleNow ? ` · ${obs.peopleNow} ${obs.peopleNow === 1 ? 'persona' : 'personas'} (anónimo)` : ''}
          </span>
          {liveCheck.value.running && <span class="rec-meta">Consultando a Mistral…</span>}
          {(obs.provisional?.some(o => o.kind !== 'camara') ?? false) && (
            <ul class="rec-notes" aria-label="Observaciones provisionales">
              {obs.provisional!.filter(o => o.kind !== 'camara').slice(0, 3).map(o => (
                <li key={o.key} class={o.kind === 'mistral' ? 'is-remote' : undefined}>
                  <span class="rec-tag">{o.kind === 'mistral' ? 'Mistral · provisional' : 'Provisional'}</span>
                  <span class="rec-name">{o.text.replace(/^Se ve: /, '')}</span>
                  <span class="num rec-since">{formatClock(o.startSec)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {settings.value.showPerf && active && <Perf />}

      {active && sheet.value !== 'lab' && <div ref={dockRef} class={'dock' + (mode === 'record' ? ' is-record' : '') + (obs.active ? ' is-recording' : '')}>
        <p class="dock-caption" role="status" aria-live="polite">{caption}</p>
        {!obs.active && (
          <div class="mode-switch" role="group" aria-label="Modo de captura">
            <button type="button" aria-pressed={mode === 'identify'} onClick={() => { captureMode.value = 'identify'; }}>Identificar</button>
            {state === 'on' && <button type="button" aria-pressed={mode === 'record'} onClick={() => { captureMode.value = 'record'; }}>Grabar</button>}
            <button type="button" aria-label="Medir movimiento" aria-pressed={false} onClick={() => open('lab')}>Medir</button>
          </div>
        )}
        {mode === 'record' && state === 'on' ? <>
          <button class="side" disabled={obs.active} aria-pressed={obs.privacyMode === 'aggregate'} onClick={togglePrivacy}>
            <span class="glyph"><IconShield /></span>
            {obs.privacyMode === 'aggregate' ? 'Agregado' : 'Personal'}
          </button>
          <button class={'shutter record' + (obs.active ? ' on' : '')} aria-label={obs.active ? 'Detener grabación y analizar' : 'Iniciar grabación'} onClick={() => void toggleRecord()}><span /></button>
          <button class="side" disabled={obs.active} onClick={() => open('investigate')}>
            <span class="glyph"><IconRadar /></span>
            Investigar
          </button>
        </> : <>
          <button class="side" onClick={() => open('memory')}>
            <span class="glyph"><IconMemory />{learnedCount.value > 0 && <span class="badge" aria-hidden="true">{learnedCount.value}</span>}</span>
            Memoria
          </button>
          <button class="shutter" aria-label="Enseñar lo que hay en el visor" onClick={() => open('teach')}><span><IconTeach /></span></button>
          <button class="side" onClick={() => open('assistant')}>
            <span class="glyph"><IconAsk />{user && online.value && <span class="badge ok" aria-hidden="true" />}</span>
            Preguntar
          </button>
        </>}
      </div>}

      {sheet.value && <Sheets videoRef={videoRef} />}
      <div class="toasts" aria-live="polite">{toasts.value.map(t => <div key={t.id} class={'toast ' + t.tone}>{t.text}</div>)}</div>
      {cameraState.value === 'on' && <VisibilityGuard onHidden={stopCamera} />}
    </div>
  );
}

/**
 * Dónde va la etiqueta del visor para que nunca quede bajo la barra inferior ni bajo la barra superior:
 * debajo del recuadro si cabe, si no encima, y si tampoco, dentro (abajo).
 */
export function tagPlacement(box: {y: number; h: number}, dockTop: number, topBarBottom = 128, tagSpace = 56): 'below' | 'above' | 'inside' {
  if (box.y + box.h + tagSpace <= dockTop - 8) return 'below';
  if (box.y - tagSpace >= topBarBottom) return 'above';
  return 'inside';
}

function clampBox(b: Box): Box {
  const w = Math.min(1, Math.max(0.05, b.w)), h = Math.min(1, Math.max(0.05, b.h));
  return {x: Math.min(1 - w, Math.max(0, b.x)), y: Math.min(1 - h, Math.max(0, b.y)), w, h};
}

function confidenceWord(rec: live.Recognition) {
  const over = rec.score - rec.threshold;
  return over > 0.12 && rec.margin > 0.08 ? 'seguro' : 'probable';
}

function Tag({rec, label}: {rec: live.Recognition | null; label: string | null}) {
  const interactive = (main: string, hint: string | null, action: string) => <button class="tag" aria-label={[main, hint].filter(Boolean).join(' ') + ', ' + action}
    onPointerUp={e => e.stopPropagation()} onClick={e => { e.stopPropagation(); open('focus'); }}>{main}{hint && <> <small>{hint}</small></>}</button>;
  if (rec?.conceptId) return interactive(rec.stable ? rec.name! : '¿' + rec.name + '?', confidenceWord(rec), 'confirmar o corregir');
  const visual = priorVisual(rec?.prior, null);
  if (visual) {
    const tagSmall = visual.tier === 'strong' ? 'sugerencia' : 'posible';
    if (rec?.reason === 'prior-only') {
      return <button class="tag hypothesis" aria-label={visual.text + ' ' + tagSmall + ', enseñar'} onPointerUp={e => e.stopPropagation()} onClick={e => { e.stopPropagation(); open('teach', visual.name); }}>
        {visual.text} <small>{tagSmall}</small>
      </button>;
    }
    return <button class="tag hypothesis" aria-label={visual.text + ' ' + tagSmall + ', confirmar o corregir'} onPointerUp={e => e.stopPropagation()} onClick={e => { e.stopPropagation(); open('focus'); }}>
      {visual.text} <small>{tagSmall}</small>
    </button>;
  }
  if (rec?.reason === 'prior-only') return label ? <span class="tag">{label}</span> : null;
  if (rec?.reason === 'negative-match') return interactive('No es ' + rec.bestName, null, 'responder');
  if (rec && rec.bestName && rec.score > rec.threshold - 0.08) return interactive('No lo conozco', '¿' + rec.bestName + '?', 'responder');
  if (rec) return interactive('No lo conozco', null, 'enseñarle qué es');
  if (label) return <span class="tag">{label}</span>;
  return null;
}

/** Reloj mm:ss de la grabación. */
export function formatClock(sec: number) {
  const s = Math.max(0, Math.floor(sec));
  return String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0');
}

function captionFor(active: boolean, rec: live.Recognition | null, label: string | null) {
  if (!active) return '';
  if (observerState.value.active) {
    return observerState.value.referenceReliable
      ? 'Mantén el teléfono quieto. Pulsa el botón rojo para detener y analizar.'
      : 'Cámara movida: la referencia de zonas puede haberse desplazado.';
  }
  if (captureMode.value === 'record' && cameraState.value === 'on') {
    return observerState.value.privacyMode === 'aggregate'
      ? 'Calle agregada: cuenta pasos sin guardar vídeo ni personas individuales.'
      : 'Apoya el teléfono y pulsa Grabar: AXIOM registra y analiza cada evento.';
  }
  const visual = !rec?.conceptId ? priorVisual(rec?.prior, null) : null;
  if (visual) return visual.tier === 'strong' ? 'Sugerencia visual: tócala para guardarla en tu memoria o corregir.' : 'Posible coincidencia visual: tócala para confirmar o pregunta a Mistral.';
  if (!learnedCount.value) return 'Encuadra un objeto y pulsa + para enseñarlo, o elige Grabar o Medir.';
  if (rec?.conceptId && rec.stable) return 'Reconocido. Toca la etiqueta para confirmar o corregir.';
  if (rec && !rec.conceptId) return label ? 'Objeto nuevo: pulsa + para recordarlo o Preguntar.' : 'No reconocido: pulsa + para enseñarlo o pregunta a Mistral.';
  return 'Apunta a un objeto, o elige Grabar o Medir.';
}

/** Fecha relativa breve en español: «hoy, 14:05», «ayer», «hace 3 días» o la fecha. */
export function relativeDay(ts: number, now = Date.now()) {
  const d = new Date(ts), today = new Date(now);
  const startOf = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((startOf(today) - startOf(d)) / 86_400_000);
  const hm = d.toLocaleTimeString('es-ES', {hour: '2-digit', minute: '2-digit'});
  if (days <= 0) return 'Hoy, ' + hm;
  if (days === 1) return 'Ayer, ' + hm;
  if (days < 7) return `Hace ${days} días`;
  return d.toLocaleDateString('es-ES', {day: 'numeric', month: 'short', year: d.getFullYear() === today.getFullYear() ? undefined : 'numeric'});
}

/** Duración legible: «48 s», «3 min 12 s», «1 h 05 min». */
export function humanDuration(sec: number) {
  const s = Math.max(0, Math.round(sec));
  if (s < 60) return s + ' s';
  if (s < 3600) return `${Math.floor(s / 60)} min${s % 60 ? ' ' + (s % 60) + ' s' : ''}`;
  return `${Math.floor(s / 3600)} h ${String(Math.floor((s % 3600) / 60)).padStart(2, '0')} min`;
}

/**
 * Portada: tu archivo de observaciones. Un visor oscuro (la única superficie oscura de la página) abre la cámara;
 * debajo, las grabaciones recientes llevan directamente a su informe y la memoria resume lo aprendido.
 */
function Intro({
  state, hasDraft, draftSec, onRecover, onDiscardDraft, onCamera, onPhoto, onInvestigate,
}: {
  state: string;
  hasDraft: boolean;
  draftSec: number;
  onRecover: () => void;
  onDiscardDraft: () => void;
  onCamera: () => void;
  onPhoto: () => void;
  onInvestigate: (sessionId?: string) => void;
}) {
  // Las sesiones de ejemplo nunca se mezclan con las reales en las cifras de la portada.
  const allSessions = liveSessions.value.filter(s => !s.id.startsWith('demo-'));
  const demoCount = liveSessions.value.length - allSessions.length;
  const sessionCount = allSessions.length;
  const recent = allSessions.slice(0, 5);
  const updatedSaved = savedInvestigations.value.filter(x => x.changedSinceSave).length;
  const totalSec = allSessions.reduce((a, s) => a + s.durationSec, 0);
  const totalEvents = allSessions.reduce((a, s) => a + s.summary.eventCount, 0);
  const anomalyTotal = allSessions.reduce((a, s) => a + s.summary.anomalyCount, 0);
  const concepts = learnedCount.value;

  return (
    <section class="home">
      <header class="home-bar">
        <div class="wordmark"><AxiomMark /><span>AXIOM</span></div>
        <div class="row">
          {!online.value && <span class="status"><span class="dot warn" aria-hidden="true" />Sin conexión</span>}
          <button class="settings-btn" onClick={() => open('settings')}><IconSettings />Ajustes</button>
        </div>
      </header>

      <div class="home-grid">
        <div class="home-lead">
          <p class="eyebrow-mono">Observatorio · {sessionCount ? `${sessionCount} ${sessionCount === 1 ? 'grabación' : 'grabaciones'}` : 'listo'}</p>
          <h1>{sessionCount ? 'Tus observaciones' : '¿Qué quieres observar?'}</h1>
          <p class="home-sub">
            {sessionCount
              ? `${sessionCount} ${sessionCount === 1 ? 'grabación' : 'grabaciones'} · ${humanDuration(totalSec)} observados · ${totalEvents} ${totalEvents === 1 ? 'evento' : 'eventos'}${anomalyTotal ? ` · ${anomalyTotal} ${anomalyTotal === 1 ? 'anomalía' : 'anomalías'}` : ''}`
              : 'Apunta la cámara: AXIOM reconoce lo que ve, graba lo que ocurre y redacta un informe con cada prueba enlazada.'}
          </p>

          {hasDraft && (
            <div class="recovery-banner" role="alert">
              <div>
                <strong>Grabación interrumpida ({num(draftSec, 0)} s)</strong>
                <p class="faint">
                  Se detuvo de forma inesperada
                  {interruptedDraft.value?.objectCount ? ` con ${interruptedDraft.value.objectCount} elemento(s)` : ''}
                  {interruptedDraft.value?.privacyMode === 'aggregate' ? ' en modo agregado (Calle agregada)' : ''}.
                  Puedes guardarla; el hueco quedará anotado.
                </p>
              </div>
              <div class="row">
                <button type="button" class="btn small primary" onClick={onRecover}>Recuperar</button>
                <button type="button" class="btn small ghost" onClick={onDiscardDraft}>Descartar</button>
              </div>
            </div>
          )}

          {cameraMessage.value && <p role="alert" class="home-alert">{cameraMessage.value}</p>}

          <button class="viewfinder" onClick={onCamera} disabled={state === 'starting'}>
            <i /><i /><i /><i />
            <span class="viewfinder-label"><IconCamera />{state === 'starting' ? 'Abriendo cámara…' : 'Abrir cámara'}</span>
            <span class="viewfinder-modes" aria-hidden="true">Identificar · Grabar · Medir</span>
          </button>

          <div class="home-actions">
            <button class="btn" onClick={onPhoto}><IconImage />Usar una foto</button>
            <button class="btn" onClick={() => onInvestigate()}><IconRadar />{sessionCount ? `Investigar (${sessionCount})` : 'Investigar'}</button>
          </div>

          <ol class="flow-steps" aria-label="Cómo funciona">
            <li><span class="flow-n num">1</span><div><strong>Observa</strong><span>Reconoce objetos en el dispositivo, sin conexión. Las personas solo se cuentan, de forma anónima.</span></div></li>
            <li><span class="flow-n num">2</span><div><strong>Graba</strong><span>Al detener, AXIOM mide la grabación segundo a segundo y Mistral puede revisarla entera, tramo a tramo.</span></div></li>
            <li><span class="flow-n num">3</span><div><strong>Investiga</strong><span>Informe con cada afirmación enlazada a su instante, preguntas sobre el vídeo y relaciones entre grabaciones.</span></div></li>
          </ol>
        </div>

        <div class="home-side">
          <section class="home-section" aria-labelledby="home-recent">
            <div class="row-between">
              <h2 id="home-recent">Recientes</h2>
              {sessionCount > recent.length && <button type="button" class="link-inline" onClick={() => onInvestigate()}>Ver todas</button>}
            </div>
            {recent.length ? (
              <ul class="session-list">
                {recent.map(s => (
                  <li key={s.id}>
                    <button type="button" class="session-row" onClick={() => onInvestigate(s.id + '|briefing')}>
                      <span class={'session-glyph' + (s.summary.anomalyCount ? ' alert' : '')} aria-hidden="true">
                        {s.mode === 'video' || s.videoName ? <IconVideo /> : <IconPulse />}
                      </span>
                      <span class="session-text">
                        <strong>{s.title}</strong>
                        <span class="num">{relativeDay(s.startedAt)} · {humanDuration(s.durationSec)} · {s.summary.eventCount} {s.summary.eventCount === 1 ? 'evento' : 'eventos'}</span>
                      </span>
                      {s.summary.anomalyCount > 0
                        ? <span class="status bad num">{s.summary.anomalyCount} {s.summary.anomalyCount === 1 ? 'anomalía' : 'anomalías'}</span>
                        : <span class="chev" aria-hidden="true">›</span>}
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <div class="home-empty">
                <p>Aún no hay grabaciones. En la cámara elige <strong>Grabar</strong>: al detener, AXIOM analiza cada segundo y Mistral redacta el informe.</p>
                <button type="button" class="link-inline" onClick={() => onInvestigate()}>Ver un ejemplo completo</button>
              </div>
            )}
          </section>

          <section class="home-section" aria-labelledby="home-memory">
            <h2 id="home-memory">Memoria</h2>
            <div class="memory-row">
              <div>
                <strong class="num">{concepts ? concepts + (concepts === 1 ? ' concepto' : ' conceptos') + ' en tu memoria' : 'Memoria vacía'}</strong>
                <span>{concepts ? 'Reconoce lo que le enseñaste, en este dispositivo y sin conexión.' : 'Enséñale tus objetos con el botón + de la cámara.'}</span>
              </div>
              <div class="row">
                <button type="button" class="btn small ghost" onClick={() => open('memory')}><IconMemory />Ver</button>
                <button type="button" class="btn small ghost" onClick={() => open('evolution')}><IconPulse />Evolución</button>
              </div>
            </div>
            {demoCount > 0 && <p class="faint">El ejemplo interactivo ({demoCount} sesiones) está cargado aparte: no cuenta en tus cifras y puedes quitarlo en Investigar.</p>}
            {updatedSaved > 0 && <p class="faint">{updatedSaved} {updatedSaved === 1 ? 'investigación guardada tiene' : 'investigaciones guardadas tienen'} datos nuevos.</p>}
          </section>

          <p class="home-meta num">Procesa en este dispositivo · Mistral solo si lo pides · v{import.meta.env.VITE_APP_VERSION ?? 'dev'}</p>
        </div>
      </div>
    </section>
  );
}

function Perf() {
  const p = live.perf.value;
  return <div class="perf" aria-hidden="true">det {p.detectMs} ms · vec {p.embedMs} ms<br />cada {p.interval} ms · {p.mode}{p.error ? ' · ' + p.error : ''}</div>;
}

/** iOS corta la cámara en segundo plano: se libera explícitamente para no dejar el indicador encendido. */
function VisibilityGuard({onHidden}: {onHidden: () => void}) {
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const handler = () => {
      clearTimeout(timer);
      if (document.hidden) timer = setTimeout(() => { onHidden(); cameraMessage.value = 'Cámara cerrada al salir de la app.'; }, 1500);
    };
    document.addEventListener('visibilitychange', handler);
    return () => { clearTimeout(timer); document.removeEventListener('visibilitychange', handler); };
  }, []);
  return null;
}
