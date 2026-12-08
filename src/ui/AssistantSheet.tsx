// Preguntar a Mistral: vista previa exacta de lo que sale del dispositivo, consentimiento por consulta y
// verificación humana de la respuesta antes de que nada entre en la memoria.
import {useEffect, useMemo, useState} from 'preact/hooks';
import {Sheet, type VideoRef} from './Sheets.tsx';
import {still, open, toast, captureGroup, online} from '../app/state.ts';
import {settings} from '../app/settings.ts';
import {focus, tracks, embedRegion, enhanceForNight} from '../perception/live.ts';
import {draw, dataUrl} from '../camera/camera.ts';
import {recentScene} from '../perception/depth.ts';
import {stripJpeg, buildContext, conversation, busy, send, resetConversation} from '../cloud/assistant.ts';
import {cloudConfigured, currentUser, assistantStatus, formatMicroUsd, effectiveRemainingMicroUsd, mistralAvailability, type AssistantStatus, CloudError} from '../cloud/client.ts';
import {teach, addFact, findConcept} from '../memory/knowledge.ts';
import {journal} from '../memory/db.ts';
import {relationKinds, type AssistantAnswer, type ConceptKind, type RelationKind} from '../core/types.ts';
import {IconSend, IconCheck} from './icons.tsx';

const relationText: Record<RelationKind, string> = {es_un: 'es un/a', parte_de: 'es parte de', tiene_parte: 'tiene', se_usa_para: 'se usa para',
  material: 'está hecho de', relacionado_con: 'se relaciona con', se_confunde_con: 'se confunde con'};

export function AssistantSheet({videoRef}: {videoRef: VideoRef}) {
  const user = currentUser();
  const f = focus.value;
  const [scope, setScope] = useState<'object' | 'scene'>(() => f ? 'object' : 'scene');
  const [question, setQuestion] = useState('¿Qué es esto y en qué se diferencia de objetos parecidos?');
  const [image, setImage] = useState<{url: string; bytes: number; w: number; h: number; native: number; canvas: HTMLCanvasElement} | null>(null);
  const [status, setStatus] = useState<AssistantStatus | null>(null);
  const [error, setError] = useState('');
  const [followUp, setFollowUp] = useState('');
  const rec = f?.recognition ?? null;

  useEffect(() => { resetConversation(); }, []);
  useEffect(() => { if (user) assistantStatus().then(setStatus, () => {}); }, [conversation.value.length]);

  // La imagen se prepara una sola vez al abrir (o al cambiar de alcance): lo que se ve es exactamente lo que se envía.
  useEffect(() => {
    const source = still.value ?? videoRef.current;
    if (!source || (source instanceof HTMLVideoElement && !source.videoWidth)) { setImage(null); return; }
    // Para Mistral, más contexto alrededor del objeto (1,6×) que para el extractor local: ayuda a interpretarlo.
    const crop = scope === 'object' && f ? draw(source, f.box, 512, true, 1.6) : draw(source, null, 768);
    // De noche Mistral recibe la imagen realzada (la misma que ve el modelo local), no la casi negra de la cámara.
    enhanceForNight(crop);
    // draw() nunca amplía: el lado del recorte es la resolución real disponible. Los modelos de visión leen mal
    // imágenes diminutas, así que se amplían hasta 336 px (no añade detalle) y se avisa de la baja resolución.
    const native = Math.max(crop.width, crop.height);
    const canvas = native < 336 ? upscale(crop, 336 / native) : crop;
    dataUrl(canvas, 0.85).then(url => {
      const clean = stripJpeg(url);
      setImage({url: clean, bytes: Math.round((clean.length - 23) * 3 / 4), w: canvas.width, h: canvas.height, native, canvas: crop});
    }, e => setError((e as Error).message));
  }, [scope]);

  const scene = recentScene();
  const context = useMemo(() => buildContext({conceptId: rec?.conceptId ?? null, bestName: rec?.bestName ?? null, score: rec?.score ?? 0,
    accepted: Boolean(rec?.conceptId), detector: tracks.value.map(t => t.name), includeMemory: settings.value.shareMemoryContext,
    // Lo que el usuario calculó en Escena hace menos de 2 minutos (profundidad y texto leído en el dispositivo).
    ocr: scene?.text || undefined, spatial: scope === 'scene' && scene ? [...(settings.value.shareMemoryContext ? scene.known ?? [] : []), ...scene.relations] : undefined}),
  [rec?.at, settings.value.shareMemoryContext, scope, scene?.at]);

  const payload = {mode: scope === 'object' ? 'identify' as const : 'scene' as const, question, context};
  const preview = JSON.stringify({...payload, image: image ? `JPEG ${image.w}×${image.h}, ${Math.round(image.bytes / 1024)} KB, sin metadatos (la imagen de arriba)${image.native < 336 ? `, ampliada desde ${image.native} px` : ''}` : null}, null, 2);

  async function ask() {
    if (!image) return;
    setError('');
    try { await send({...payload, image: image.url}); }
    catch (e) { setError(explain(e)); }
  }

  async function chat() {
    const text = followUp.trim();
    if (!text) return;
    setError('');
    try {
      const last = conversation.value.filter(t => t.answer).at(-1)?.answer;
      await send({mode: 'chat', question: text, context: {...context, ...(last?.label ? {identified: last.label} : {})}});
      setFollowUp('');
    } catch (e) { setError(explain(e)); }
  }

  if (!cloudConfigured || !user) return (
    <Sheet title="Preguntar">
      <div class="card">
        <p>El asistente externo (Mistral) solo funciona con tu cuenta privada de AXIOM, que protege tus créditos.</p>
        <p class="faint">El reconocimiento y el aprendizaje funcionan sin cuenta y sin conexión.</p>
        <button class="btn primary" onClick={() => open('settings')}>Iniciar sesión</button>
      </div>
    </Sheet>
  );

  const avail = status ? mistralAvailability(status) : null;
  const remaining = status ? effectiveRemainingMicroUsd(status) : null;
  const unavailableReason = !online.value ? 'Sin conexión: Mistral necesita internet para responder.' : (avail && !avail.ok ? avail.reason : null);
  const turns = conversation.value;

  const quickQuestions = scope === 'object'
    ? ['¿Qué es esto?', '¿Para qué sirve?', '¿Qué lo distingue de objetos parecidos?']
    : ['¿Qué objetos ves en la escena?', '¿Qué texto o detalle destaca aquí?', 'Resume esta escena brevemente'];

  return (
    <Sheet title="Preguntar">
      {!turns.length && <>
        <div class="segmented" role="group" aria-label="Qué enviar">
          <button type="button" aria-pressed={scope === 'object'} onClick={() => setScope('object')} disabled={!f}>Objeto enfocado</button>
          <button type="button" aria-pressed={scope === 'scene'} onClick={() => setScope('scene')}>Escena completa</button>
        </div>
        <div class="field">
          <label for="question">Tu pregunta</label>
          <textarea id="question" class="input" maxLength={600} value={question} onInput={e => setQuestion((e.target as HTMLTextAreaElement).value)} />
          <div class="quick-chips" role="group" aria-label="Preguntas rápidas">
            {quickQuestions.map(q => <button key={q} type="button" class="quick-chip" aria-pressed={question.trim() === q} onClick={() => setQuestion(q)}>{q}</button>)}
          </div>
        </div>
        <div class="card">
          <div class="preview">
            {image ? <img src={image.url} alt="Imagen que se enviará" /> : <div class="thumb" style={{width: '84px', height: '84px'}} />}
            <div class="section" style={{gap: '4px'}}>
              <b>Se enviará solo esta imagen</b>
              <span class="faint">Recodificada sin EXIF ni ubicación. Nunca vídeo.</span>
            </div>
          </div>
          {image && image.native < 200 && <p class="warn">Poca resolución ({image.native} px): acércate al objeto para mejorar la respuesta.</p>}
          <label class="check"><input type="checkbox" checked={settings.value.shareMemoryContext}
            onChange={e => { settings.value = {...settings.value, shareMemoryContext: (e.target as HTMLInputElement).checked}; }} />
            <span>Incluir hechos confirmados de tu memoria</span></label>
          <details><summary>Ver datos de la petición</summary><pre class="payload">{preview}</pre></details>
        </div>
        {unavailableReason
          ? <p class="warn" role="status">{unavailableReason}</p>
          : <p class="faint num">{remaining !== null ? 'Mistral listo · disponible ' + formatMicroUsd(remaining) : 'Mistral listo'} · ~0,001 $ por consulta</p>}
        <button class="btn primary" disabled={!image || busy.value || !question.trim() || Boolean(unavailableReason)} onClick={ask}><IconSend />{busy.value ? 'Consultando…' : 'Enviar a Mistral'}</button>
      </>}

      {turns.map((t, i) => t.role === 'user' ? <div key={i} class="bubble user">{t.text}</div>
        : <div key={i} class="bubble assistant">
            {t.answer ? <Answer answer={t.answer} canLearn={i === 1 && Boolean(image)} image={image?.canvas ?? null} /> : t.text}
            {t.meta && <p class="faint num">{t.meta.cached ? 'Respuesta repetida, sin coste' : t.meta.cost !== null ? 'Coste ' + formatMicroUsd(t.meta.cost) : ''} · {t.meta.model}</p>}
          </div>)}

      {turns.length > 0 && <div class="row">
        <input class="input grow" placeholder="Pregunta algo más…" value={followUp} maxLength={600}
          onInput={e => setFollowUp((e.target as HTMLInputElement).value)} onKeyDown={e => { if (e.key === 'Enter') void chat(); }} />
        <button class="btn" aria-label="Enviar" disabled={busy.value || !followUp.trim()} onClick={chat}><IconSend /></button>
      </div>}
      {busy.value && turns.length > 0 && <p class="faint">Pensando…</p>}
      {error && <p role="alert" style={{color: 'var(--danger)'}}>{error}</p>}
    </Sheet>
  );
}

function explain(e: unknown) {
  if (e instanceof CloudError) {
    if (e.status === 402 || e.code === 'budget') return 'Se ha agotado el presupuesto autorizado para Mistral.';
    if (e.status === 429) return 'Hay otra consulta igual en curso o demasiadas seguidas. Espera un momento.';
    if (e.status === 503) return 'El asistente está desactivado en el servidor.';
  }
  return (e as Error).message;
}

const confidenceLabel = {baja: 'confianza baja', media: 'confianza media', alta: 'confianza alta'};

function Answer({answer, canLearn, image}: {answer: AssistantAnswer; canLearn: boolean; image: HTMLCanvasElement | null}) {
  const [mode, setMode] = useState<'idle' | 'confirm' | 'done' | 'rejected'>('idle');
  const [name, setName] = useState(answer.label ?? '');
  const [kind, setKind] = useState<ConceptKind>('category');
  const [keep, setKeep] = useState<boolean[]>(answer.relations.map(() => true));
  const [busyLearn, setBusyLearn] = useState(false);

  if (answer.refusal && !answer.label && !answer.answer) return <p>{answer.refusal}</p>;

  async function learn() {
    if (!image) return;
    setBusyLearn(true);
    try {
      const {vector, flipped, crop} = await embedRegion(image, {x: 0, y: 0, w: 1, h: 1});
      const thumb = settings.value.saveThumbs ? await dataUrl(draw(crop, null, 160), 0.78) : undefined;
      const result = await teach(name, findConcept(name)?.kind ?? kind, [{vector, flipped, ...(thumb ? {thumb} : {})}],
        {group: captureGroup.value, source: 'assistant'});
      // Las relaciones propuestas por Mistral entran como hipótesis (no como hechos) hasta que el usuario las confirme.
      for (const [i, r] of answer.relations.entries()) {
        if (keep[i] && (relationKinds as readonly string[]).includes(r.relation)) await addFact(result.concept.id, r.relation, r.object, 'hypothesis', 'assistant', answer.summary);
      }
      await journal({kind: 'correction', conceptId: result.concept.id, detail: {assistantLabel: answer.label ?? null, userLabel: name, verdict: name === answer.label ? 'confirmed' : 'corrected'}});
      toast('Guardado «' + result.concept.name + '». Enséñale más vistas para reconocerlo bien.', 'success');
      setMode('done');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally { setBusyLearn(false); }
  }

  return <>
    {answer.label && <div><div class="answer-title">{answer.label}</div>
      <div class="row" style={{marginTop: '6px'}}>{answer.category && <span class="status">{answer.category}</span>}<span class="status hypothesis">{confidenceLabel[answer.confidence]}</span></div></div>}
    {(answer.summary || answer.answer) && <p>{answer.summary || answer.answer}</p>}
    {!!answer.evidence?.length && <div class="section"><h3>Por qué</h3><ul class="bullets">{answer.evidence.map((e, i) => <li key={i}>{e}</li>)}</ul></div>}
    {!!answer.distinguishing?.length && <div class="section"><h3>Cómo distinguirlo</h3><ul class="bullets">{answer.distinguishing.map((e, i) => <li key={i}>{e}</li>)}</ul></div>}
    {!!answer.alternatives?.length && <div class="section"><h3>También podría ser</h3><ul class="bullets">{answer.alternatives.map((a, i) => <li key={i}><b>{a.label}</b>: {a.reason}</li>)}</ul></div>}
    {answer.follow_up && <p class="faint">{answer.follow_up}</p>}

    {canLearn && answer.label && mode === 'idle' && <div class="row">
      <button class="btn primary small" onClick={() => setMode('confirm')}><IconCheck />Es correcto</button>
      <button class="btn small" onClick={() => { setName(''); setMode('confirm'); }}>Es otra cosa</button>
      <button class="btn ghost small" onClick={() => { setMode('rejected'); void journal({kind: 'correction', detail: {assistantLabel: answer.label ?? null, verdict: 'rejected'}}); }}>No sé / descartar</button>
    </div>}
    {mode === 'confirm' && <div class="card">
      <div class="field"><label for="learn-name">Nombre en tu memoria</label>
        <input id="learn-name" class="input" value={name} maxLength={60} onInput={e => setName((e.target as HTMLInputElement).value)} /></div>
      {!findConcept(name) && <div class="segmented" role="group" aria-label="Tipo">
        <button aria-pressed={kind === 'instance'} onClick={() => setKind('instance')}>Este objeto</button>
        <button aria-pressed={kind === 'category'} onClick={() => setKind('category')}>Su tipo</button></div>}
      {answer.relations.length > 0 && <div class="section"><h3>Guardar como hipótesis</h3>
        {answer.relations.map((r, i) => <label key={i} class="check"><input type="checkbox" checked={keep[i]} onChange={e => setKeep(keep.map((k, j) => j === i ? (e.target as HTMLInputElement).checked : k))} />
          <span>{relationText[r.relation] ?? r.relation} {r.object}</span></label>)}
        <p class="faint">Las hipótesis no cuentan como conocimiento verificado hasta que las confirmes en Memoria.</p></div>}
      <button class="btn primary" disabled={!name.trim() || busyLearn} onClick={learn}>Aprender esta vista</button>
    </div>}
    {mode === 'done' && <p class="status good">Aprendido y verificado por ti</p>}
    {mode === 'rejected' && <p class="faint">Descartado: no se ha guardado nada.</p>}
  </>;
}

function upscale(source: HTMLCanvasElement, factor: number) {
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(source.width * factor);
  canvas.height = Math.round(source.height * factor);
  const ctx = canvas.getContext('2d')!;
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
  return canvas;
}
