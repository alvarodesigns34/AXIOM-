// Pantalla principal: la cámara ocupa todo; el visor nombra lo que AXIOM reconoce y las acciones quedan al alcance del pulgar.
import {useEffect, useRef, useState} from 'preact/hooks';
import {computed} from '@preact/signals';
import type {Box} from '../core/types.ts';
import {cameraState, cameraMessage, still, sheet, open, toast, online, newCaptureGroup, toasts} from '../app/state.ts';
import {settings} from '../app/settings.ts';
import {openCamera, closeCamera, loadImageFile} from '../camera/camera.ts';
import * as live from '../perception/live.ts';
import {liveConcepts} from '../memory/knowledge.ts';
import {modelStates, probe} from '../perception/models.ts';
import {currentUser} from '../cloud/client.ts';
import {syncState} from './sync.ts';
import {IconAsk, IconMemory, IconSettings, IconTeach, IconImage, IconCamera, IconRuler, IconCube, IconPulse, IconRadar, IconRecord, Lens} from './icons.tsx';
import {Sheets} from './Sheets.tsx';
import {lab, tap as labTap} from '../lab/lab.ts';
import {priorVisual, setPriorEnabled, priorActive} from '../perception/experimental.ts';
import {observerState, startObserving, stopObserving} from '../intelligence/observer.ts';
import {liveSessions} from '../intelligence/store.ts';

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

  async function toggleObserve() {
    if (observerState.value.active) {
      const saved = await stopObserving();
      if (saved) {
        toast(`Sesión guardada: ${saved.summary.headline}`, 'success');
        open('investigate', saved.id);
      }
      return;
    }
    startObserving('escena');
    toast('Observando escena. Toca Detener para revisar cambios y anomalías.', 'info');
  }

  function stopCamera() {
    if (observerState.value.active) void stopObserving();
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
  const priorModel = modelStates.value['dinov2sT3'];
  const obs = observerState.value;

  return (
    <div class="app">
      <div class="stage" ref={stageRef} onPointerUp={onTap}>
        <video ref={videoRef} playsInline muted hidden={state !== 'on'} aria-label="Vista de la cámara" />
        <div ref={stillRef} hidden={!still.value} />
        {active && <svg class="overlay" width={size.W} height={size.H} aria-hidden="true">
          {obs.active && obs.zones.map(z => {
            const b = map.toScreen(z.box);
            return <g key={z.id}>
              <rect x={b.x} y={b.y} width={b.w} height={b.h} rx="10" fill="rgba(242,178,74,.07)" stroke="rgba(242,178,74,.55)" stroke-dasharray="6 4" stroke-width="1.5" />
              <text class="box-label" x={b.x + 10} y={b.y + 20}>{z.name}</text>
            </g>;
          })}
          {live.tracks.value.filter(t => t.id !== focus?.trackId).map(t => {
            const b = map.toScreen(t.box);
            return <g key={t.id}><rect class="box" x={b.x} y={b.y} width={b.w} height={b.h} rx="10" />
              {t.name && <text class="box-label" x={b.x + 8} y={b.y + 18}>{t.name}</text>}</g>;
          })}
          {sheet.value === 'lab' && lab.value.marks.map((m, i) => {
            const p = map.toScreen({x: m.x, y: m.y, w: 0, h: 0});
            return <g key={'m' + i}><circle cx={p.x} cy={p.y} r="7" fill="none" stroke="var(--accent)" stroke-width="2" />
              <text class="box-label" x={p.x + 11} y={p.y + 4}>{(lab.value.mode === 'marking' ? i < 8 : i < 4) ? (i % 4) + 1 : 'centro'}</text></g>;
          })}
          {sheet.value === 'lab' && lab.value.marks.length >= 4 && <polygon points={lab.value.marks.slice(0, 4).map(m => { const p = map.toScreen({x: m.x, y: m.y, w: 0, h: 0}); return p.x + ',' + p.y; }).join(' ')}
            fill="rgba(242,178,74,.08)" stroke="var(--accent)" stroke-width="1.5" />}
        </svg>}
        {active && sheet.value !== 'lab' && <div class={'reticle' + (locked ? ' locked' : '')} style={{left: focusScreen.x + 'px', top: focusScreen.y + 'px', width: focusScreen.w + 'px', height: focusScreen.h + 'px'}}>
          <i /><i /><i /><i />
          <Tag rec={rec} label={focus?.label ?? null} />
        </div>}
      </div>

      {!active && <Intro state={state} onCamera={startCamera} onPhoto={() => fileRef.current?.click()} onInvestigate={() => open('investigate')} />}
      <input ref={fileRef} type="file" accept="image/*" hidden onChange={e => { void pickPhoto((e.target as HTMLInputElement).files?.[0]); (e.target as HTMLInputElement).value = ''; }} />

      <div class="topbar">
        <div class="wordmark"><b />AXIOM</div>
        <div class="chips">
          {!online.value && <span class="chip"><span class="dot warn" />Sin conexión</span>}
          {obs.active && (
            <button type="button" class="chip obs-live num" onClick={() => void toggleObserve()} aria-label="Detener observación y revisar hallazgos">
              <span class="dot live" />{obs.elapsedSec.toFixed(0)} s · {obs.eventCount} ev.
            </button>
          )}
          {model?.status === 'downloading' && <span class="chip num">Motor {Math.round(model.progress * 100)} %</span>}
          {priorModel?.status === 'downloading' && <span class="chip num">Visual {Math.round(priorModel.progress * 100)} %</span>}
          {user && sync.pending > 0 && <span class="chip"><span class="dot warn" />{sync.pending}</span>}
          <div class="tool-pill">
            {state === 'on' && (
              <button class={'icon-btn' + (obs.active ? ' recording' : '')} title={obs.active ? 'Detener observación' : 'Observar escena'}
                aria-label={obs.active ? 'Detener observación' : 'Observar escena'} onClick={() => void toggleObserve()}><IconRecord /></button>
            )}
            <button class="icon-btn" title="Investigar" aria-label="Investigar" onClick={() => open('investigate')}><IconRadar /></button>
            {active && <button class="icon-btn" title="Escena" aria-label="Escena" onClick={() => open('scene')}><IconCube /></button>}
            <button class="icon-btn" title="Evolución" aria-label="Evolución" onClick={() => open('evolution')}><IconPulse /></button>
            {active && <button class="icon-btn" title="Medir movimiento" aria-label="Medir movimiento" onClick={() => open('lab')}><IconRuler /></button>}
            {active && <button class="icon-btn" title={still.value ? 'Abrir cámara' : 'Elegir una foto'} aria-label={still.value ? 'Abrir cámara' : 'Elegir una foto'} onClick={() => still.value ? void startCamera() : fileRef.current?.click()}>{still.value ? <IconCamera /> : <IconImage />}</button>}
            <button class="icon-btn" title="Ajustes" aria-label="Ajustes" onClick={() => open('settings')}><IconSettings /></button>
          </div>
        </div>
      </div>

      {settings.value.showPerf && active && <Perf />}

      {active && <div class="dock">
        <p class="dock-caption" role="status" aria-live="polite">{caption}</p>
        <button class="side" onClick={() => open('memory')}>
          <span class="glyph"><IconMemory />{learnedCount.value > 0 && <span class="badge" aria-hidden="true">{learnedCount.value}</span>}</span>
          Memoria
        </button>
        <button class="shutter" aria-label="Enseñar lo que hay en el visor" onClick={() => open('teach')}><span><IconTeach /></span></button>
        <button class="side" onClick={() => open('assistant')}>
          <span class="glyph"><IconAsk />{user && online.value && <span class="badge ok" aria-hidden="true" />}</span>
          Preguntar
        </button>
      </div>}

      {sheet.value && <Sheets videoRef={videoRef} />}
      <div class="toasts" aria-live="polite">{toasts.value.map(t => <div key={t.id} class={'toast ' + t.tone}>{t.text}</div>)}</div>
      {cameraState.value === 'on' && <VisibilityGuard onHidden={stopCamera} />}
    </div>
  );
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
  // Con una interpretación, la etiqueta es un botón: abre «qué cree, por qué» y permite confirmar o corregir al momento.
  // El nombre accesible empieza por el texto visible (WCAG 2.5.3) y añade la acción.
  const interactive = (main: string, hint: string | null, action: string) => <button class="tag" aria-label={[main, hint].filter(Boolean).join(' ') + ', ' + action}
    onPointerUp={e => e.stopPropagation()} onClick={e => { e.stopPropagation(); open('focus'); }}>{main}{hint && <> <small>{hint}</small></>}</button>;
  if (rec?.conceptId) return interactive(rec.stable ? rec.name! : '¿' + rec.name + '?', confidenceWord(rec), 'confirmar o corregir');
  // Hipótesis del conocimiento previo visual (90 categorías): si ya hay memoria personal abre Interpretación; si está vacía enseña en un toque.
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

function captionFor(active: boolean, rec: live.Recognition | null, label: string | null) {
  if (!active) return '';
  if (observerState.value.active) return 'Observando en segundo plano: pulsa el indicador superior para detener y revisar hallazgos.';
  const visual = !rec?.conceptId ? priorVisual(rec?.prior, null) : null;
  if (visual) return visual.tier === 'strong' ? 'Sugerencia visual: tócala para guardarla en tu memoria o corregir.' : 'Posible coincidencia visual: tócala para confirmar o pregunta a Mistral.';
  if (!learnedCount.value) return 'Encuadra un objeto y pulsa + para enseñarlo.';
  if (rec?.conceptId && rec.stable) return 'Reconocido. Toca la etiqueta para confirmar o corregir.';
  if (rec && !rec.conceptId) return label ? 'Objeto nuevo: pulsa + para recordarlo o Preguntar.' : 'No reconocido: pulsa + para enseñarlo o pregunta a Mistral.';
  return 'Apunta a un objeto o tócalo en pantalla.';
}

function Intro({state, onCamera, onPhoto, onInvestigate}: {state: string; onCamera: () => void; onPhoto: () => void; onInvestigate: () => void}) {
  const sessionCount = liveSessions.value.length;
  return (
    <section class="intro">
      <Lens />
      <h1>Observa, mide e investiga.</h1>
      <p>Convierte la cámara en una mesa experimental: observa escenas, mide movimiento con rigor e interroga sesiones pasadas en tu dispositivo.</p>
      <div class="pill-row" aria-hidden="true">
        <span class="pill">En el dispositivo</span>
        <span class="pill">Sin conexión</span>
        <span class="pill">Privado</span>
      </div>
      {cameraMessage.value && <p role="alert" style={{color: 'var(--danger)'}}>{cameraMessage.value}</p>}
      <div class="actions">
        <button class="btn primary" onClick={onCamera} disabled={state === 'starting'}><IconCamera />{state === 'starting' ? 'Abriendo cámara…' : 'Abrir cámara'}</button>
        <div class="row">
          <button class="btn ghost grow" onClick={onPhoto}><IconImage />Usar una foto</button>
          <button class="btn ghost grow" onClick={onInvestigate}><IconRadar />{sessionCount ? `Investigar (${sessionCount})` : 'Investigar'}</button>
        </div>
      </div>
      <p class="meta num">{learnedCount.value ? learnedCount.value + (learnedCount.value === 1 ? ' concepto' : ' conceptos') + ' en tu memoria' : 'Memoria vacía'}{sessionCount ? ` · ${sessionCount} ${sessionCount === 1 ? 'sesión' : 'sesiones'}` : ''} · v{import.meta.env.VITE_APP_VERSION ?? 'dev'}</p>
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
