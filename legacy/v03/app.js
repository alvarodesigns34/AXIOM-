import {dimension} from './learning.js';
import {metadata} from './memory.js';
import {attachMemory,attachFacts} from './memory-ui.js';
import {attachCloud} from './cloud-ui.js';
import {Lab} from './lab.js';
import {LiveLearning} from './live-learning.js';
import {chooseForeground,paintMask} from './mask.js';
import {describeRelations} from './geometry.js';
import {exportDiagnostics,record} from './diagnostics.js';
import {attachNavigation,byId as $,text} from './ui.js';
import {readText} from './ocr.js';
import {Tracker} from './tracking.js';
import {infer,releaseVision} from './vision.js';
import {estimateDepth,paintDepth} from './depth.js';

const video = $('video');
const still = $('still');
const overlay = $('overlay');
const input = document.createElement('canvas');
const tracker = new Tracker();
const format = new Intl.NumberFormat('es', {maximumFractionDigits:0});
const lab=new Lab(draw);
const liveLearning=new LiveLearning();
const crop=document.createElement('canvas');
let route='vision';
let allowCloud=false;
let duration=120;
const extent=768;
let cameraExtent=extent;
let group=crypto.randomUUID();
let observedLabel;
let maskSurface;
let segmentArmed=false;
let memory;
let cloud;
let stream;
let cameraPlaying = false;
let revision = 0;
let imageMode = 'empty';
let requestFrame;
let processing = false;
let drag;
let selected;
let detections = [];
let cameraWatchdog;
const idle = new Set();


function size(width, height) {
  const scale = Math.min(1, extent / Math.max(width,height));
  return [Math.max(1, Math.round(width * scale)), Math.max(1, Math.round(height * scale))];
}

function copy(source, target, region, limit = extent) {
  const {originX:x, originY:y, width, height} = region;
  const scale = Math.min(1, limit / Math.max(width,height));
  const w=Math.max(1,Math.round(width*scale));
  const h=Math.max(1,Math.round(height*scale));
  if (target.width!==w) target.width=w;
  if (target.height!==h) target.height=h;
  target.getContext('2d').drawImage(source, x, y, width, height, 0, 0, target.width, target.height);
}

function whole() {
  return {originX:0, originY:0, width:still.width, height:still.height};
}

function controls() {
  const fixed = imageMode === 'still';
  $('recognize').disabled = !fixed || processing;
  $('whole').disabled = !fixed || processing;
  $('save').disabled = !fixed || processing || !memory?.ready();
  $('ocr').disabled = !fixed || processing;
  $('depth').disabled = !fixed || processing;
  $('segment').disabled = !fixed || processing;
  $('ask').disabled = !fixed || processing || !allowCloud;
  lab.availability(cameraPlaying && route==='laboratorio');
  $('capture').disabled = imageMode !== 'live' || !cameraPlaying;
}

function renderView(mode) {
  imageMode = mode;
  $('mode').textContent = {empty:'En espera', live:'En directo', still:'Imagen fija'}[mode];
  $('empty').hidden = mode !== 'empty';
  video.hidden = mode !== 'live';
  still.hidden = mode !== 'still';
  overlay.hidden = mode === 'empty';
  overlay.style.touchAction = mode === 'still' ? 'none' : 'auto';
  controls();
}

function stopCamera() {
  revision++;
  const active = stream;
  stream = undefined;
  cameraPlaying = false;
  liveLearning.reset();
  active?.getTracks().forEach(track => track.stop());
  video.srcObject = null;
  if (requestFrame !== undefined) {
    if ('cancelVideoFrameCallback' in video) video.cancelVideoFrameCallback(requestFrame);
    else cancelAnimationFrame(requestFrame);
    requestFrame = undefined;
  }
  clearInterval(cameraWatchdog);
  tracker.tracks = [];
  $('camera').textContent = 'Abrir cámara';
  $('camera').disabled = false;
}

function clearObservation() {
  detections = [];
  observedLabel=undefined;
  maskSurface=undefined;
  segmentArmed=false;
  text('segment-status','');
  $('ocr-result').hidden=true;
  $('depth-result').hidden=true;
  text('depth-status','');
  text('relations','');
  selected = undefined;
  drag = undefined;
  $('prediction').textContent = 'Selecciona una imagen fija para empezar.';
  $('latency').textContent = 'Sin inferencias';
  $('detector-status').textContent = 'Esperando una imagen para detectar objetos.';
  draw();
  renderDetections();
}

function draw() {
  const ctx = overlay.getContext('2d');
  ctx.clearRect(0,0,overlay.width,overlay.height);
  if (maskSurface) ctx.drawImage(maskSurface,0,0,overlay.width,overlay.height);
  ctx.lineWidth=Math.max(1.5,overlay.width/360);
  const font=Math.max(12,overlay.width/44);
  ctx.font='600 '+font+'px system-ui';
  for (const detection of detections) {
    const {originX:x,originY:y,width,height}=detection.boundingBox;
    ctx.strokeStyle=detection.learned?'#d1f58a':'#dce7dc';
    ctx.strokeRect(x,y,width,height);
    const name=detection.learned?.label ?? (route==='laboratorio'?'Pista '+detection.id:detection.categories[0].categoryName.replaceAll('_',' '));
    const safeX=Math.max(0,Math.min(x,overlay.width-25));
    const safeY=Math.max(0,y-font-5);
    const available=Math.max(0,overlay.width-safeX-8);
    ctx.fillStyle='#101715e8';
    ctx.fillRect(safeX,safeY,Math.min(available+8,ctx.measureText(name).width+11),font+5);
    ctx.fillStyle=detection.learned?'#d1f58a':'#f1f5ee';
    if (available) ctx.fillText(name,safeX+5,safeY+font,available);
  }
  if (imageMode==='live' && route==='vision' && $('center-guide').checked) {
    ctx.strokeStyle='#8edaff';
    ctx.setLineDash([6,5]);
    ctx.strokeRect(overlay.width*0.25,overlay.height*0.25,overlay.width*0.5,overlay.height*0.5);
    ctx.setLineDash([]);
  }
  if (route==='laboratorio') lab.paint(ctx,overlay.width,overlay.height);
  if (selected) {
    ctx.strokeStyle = '#8edaff';
    ctx.strokeRect(selected.originX,selected.originY,selected.width,selected.height);
  }
}

function renderDetections() {
  $('detections').replaceChildren(...detections.map(detection => {
    const li = document.createElement('li');
    const category = detection.categories[0];
    const label = category.categoryName.replaceAll('_',' ');
    const title = detection.learned ? detection.learned.label+' · aprendido' : label;
    if (imageMode === 'still') {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = title;
      button.addEventListener('click', () => select(clip(detection.boundingBox)));
      li.append(button);
    } else {
      li.append(title);
    }
    const score = document.createElement('span');
    score.textContent = 'Puntuación ' + format.format(category.score * 100) + '/100';
    li.append(score);
    return li;
  }));
}

async function detect(source, token, mediaTime) {
  if (processing) return 0;
  processing = true;
  controls();
  const width = source.videoWidth ?? source.width;
  const height = source.videoHeight ?? source.height;
  try {
    const limit=mediaTime!==undefined ? cameraExtent : extent;
    copy(source,input,{originX:0,originY:0,width,height},limit);
    const start=performance.now();
    const {result, ms, backend} = await infer('detect',input);
    if (token !== revision) return 0;
    if (overlay.width !== input.width || overlay.height !== input.height) {
      overlay.width = input.width;
      overlay.height = input.height;
      tracker.tracks = [];
    }
    detections = mediaTime === undefined ? result : tracker.update(result,mediaTime);
    if (mediaTime!==undefined && route==='laboratorio') lab.observe(input,detections,mediaTime);
    if (mediaTime!==undefined && route==='vision') {
      const learner=memory?.learner();
      if (learner?.classes) {
        const guide=$('center-guide').checked;
        const candidate=liveLearning.target(detections,mediaTime,guide,input.width,input.height,Math.max(0.7,duration/300));
        if (candidate) {
          const box=clipTo(candidate.boundingBox,input.width,input.height);
          if (box.width>=12 && box.height>=12) {
            copy(input,crop,box,320);
            const embedding=await infer('embed',crop);
            if (token!==revision) return 0;
            liveLearning.observe(candidate.id,learner.predict(embedding.result),mediaTime);
            record('live-embed',{duration:Math.round(embedding.ms),backend:embedding.backend});
          }
        }
        for (const detection of detections) detection.learned=liveLearning.get(detection.id);
        const centered=guide ? liveLearning.get('center') : null;
        text('prediction',centered ? 'Recuadro central · '+centered.label :
          guide ? 'Buscando un objeto aprendido dentro del recuadro.' : 'Captura un fotograma para explorar un objeto.');
      }
    }
    const total=performance.now()-start;
    duration=duration*0.75+total*0.25;
    record('detect',{duration:Math.round(total),inference:Math.round(ms),backend,width:input.width,height:input.height});
    text('relations',describeRelations(detections,input.width));
    $('latency').textContent = backend + ' · ' + format.format(ms) + ' ms';
    $('detector-status').textContent = detections.length ? 'Objetos del detector preentrenado' : 'Sin detecciones sobre el umbral.';
    draw();
    renderDetections();
    return total;
  } catch (error) {
    record('detect-error',{name:error.name});
    if (token === revision) $('detector-status').textContent = 'Error de inferencia. ' + error.message;
    return NaN;
  } finally {
    processing = false;
    for (const resolve of idle) resolve();
    idle.clear();
    controls();
  }
}

function waitForIdle() {
  return processing ? new Promise(resolve => idle.add(resolve)) : Promise.resolve();
}

async function analyzeStill(source, width, height) {
  copy(source,still,{originX:0,originY:0,width,height});
  stopCamera();
  const token = revision;
  overlay.width = still.width;
  overlay.height = still.height;
  renderView('still');
  clearObservation();
  $('camera-status').textContent = 'Imagen fija local. Puedes seleccionar un recorte.';
  $('prediction').textContent = 'Selección actual · imagen completa.';
  await waitForIdle();
  if (token === revision) await detect(still,token);
}

function cameraLoop(token) {
  let lastFrame = -1;
  let nextTime = 0;
  let lastAdvance = performance.now();
  let observedTime = -1;
  cameraWatchdog = setInterval(() => {
    if (!processing && performance.now() - lastAdvance > 5000 && token === revision) {
      suspend('La cámara dejó de entregar fotogramas. Vuelve a abrirla.');
    }
  },1000);
  const step = async (now, metadata) => {
    if (token !== revision) return;
    const time = metadata?.mediaTime ?? video.currentTime;
    if (time !== observedTime) {
      observedTime = time;
      lastAdvance = now;
    }
    if (time !== lastFrame && now >= nextTime && video.readyState >= 2 && !processing) {
      lastFrame = time;
      const [width,height] = size(video.videoWidth,video.videoHeight);
      video.style.setProperty('--ratio',width + ' / ' + height);
      const ms = await detect(video,token,time);
      nextTime = performance.now() + (Number.isFinite(ms) ? Math.max(route==='laboratorio'?30:95,ms*(route==='laboratorio'?0.45:1.55)) : 1300);
    }
    if (token === revision) schedule();
  };
  const schedule = () => {
    requestFrame = 'requestVideoFrameCallback' in video ?
      video.requestVideoFrameCallback(step) : requestAnimationFrame(step);
  };
  schedule();
}

function suspend(message) {
  stopCamera();
  renderView('empty');
  clearObservation();
  $('camera-status').textContent = message;
}

$('camera').addEventListener('click', async () => {
  if (stream) {
    suspend('Cámara detenida.');
    return;
  }
  let timeout;
  let acquisition;
  const token = ++revision;
  $('camera').disabled = true;
  $('camera-status').textContent = 'Esperando permiso de cámara…';
  try {
    if (!navigator.mediaDevices?.getUserMedia) throw Error('Se requiere HTTPS y acceso a la cámara.');
    acquisition = navigator.mediaDevices.getUserMedia({audio:false,video:{
      facingMode:{ideal:'environment'}, width:{ideal:960}, height:{ideal:720}, frameRate:{ideal:24}
    }});
    const deadline = new Promise((_,reject) => {
      timeout = setTimeout(() => reject(Error('La cámara no respondió a tiempo.')),12000);
    });
    const incoming = await Promise.race([acquisition,deadline]);
    if (token !== revision) {
      incoming.getTracks().forEach(track => track.stop());
      return;
    }
    cameraExtent=route!=='laboratorio' && duration>210 ? 576 : extent;
    record('camera-open',{width:incoming.getVideoTracks()[0].getSettings().width??null});
    group=crypto.randomUUID();
    stream = incoming;
    video.srcObject = stream;
    clearObservation();
    renderView('live');
    await Promise.race([video.play(),deadline]);
    if (token !== revision) return;
    cameraPlaying = true;
    controls();
    $('camera').textContent = 'Cerrar cámara';
    $('camera-status').textContent = 'Cámara activa. Los identificadores de pista duran solo esta sesión.';
    stream.getVideoTracks()[0].addEventListener('ended', () => {
      if (token === revision) suspend('La cámara se interrumpió. Puedes volver a abrirla.');
    });
    cameraLoop(token);
  } catch (error) {
    if (token === revision) {
      const message = 'Cámara no disponible. ' + error.message;
      if (imageMode !== 'still') suspend(message);
      else {
        stopCamera();
        $('camera-status').textContent = message;
      }
    }
    acquisition?.then(incoming => incoming.getTracks().forEach(track => track.stop()), () => {});
  } finally {
    clearTimeout(timeout);
    if (token === revision) $('camera').disabled = false;
  }
});
$('capture').addEventListener('click', () => {
  if (cameraPlaying && video.readyState >= 2) {
    void analyzeStill(video,video.videoWidth,video.videoHeight);
  } else {
    $('camera-status').textContent = 'Esperando un fotograma disponible.';
  }
});
document.addEventListener('visibilitychange', () => {
  if (document.hidden && (stream || $('camera').disabled)) {
    if (imageMode === 'still') stopCamera();
    else suspend('Cámara detenida al salir. Vuelve a abrirla para continuar.');
  }
});
window.addEventListener('pagehide', () => {
  if (imageMode === 'live') suspend('Vuelve a abrir la cámara para continuar.');
  else stopCamera();
});

$('upload-button').onclick=()=>$('upload').click();
$('center-guide').onchange=()=>{liveLearning.reset();draw();};
$('upload').addEventListener('change', async event => {
  const [file] = event.target.files;
  event.target.value = '';
  if (!file) return;
  if (file.size > 25_000_000) {
    $('camera-status').textContent = 'Elige una imagen de hasta 25 MB.';
    return;
  }
  const url = URL.createObjectURL(file);
  const image = new Image();
  revision++;
  if (stream || $('camera').disabled) {
    stopCamera();
    renderView('empty');
    clearObservation();
  }
  const uploadRevision = revision;
  try {
    image.src = url;
    await image.decode();
    if (uploadRevision === revision) {
      group=crypto.randomUUID();
      await analyzeStill(image,image.naturalWidth,image.naturalHeight);
    }
  } catch {
    if (uploadRevision === revision) $('camera-status').textContent = 'Safari no pudo abrir el archivo. Prueba con JPEG o PNG.';
  } finally {
    URL.revokeObjectURL(url);
  }
});

function select(region) {
  selected = region;
  observedLabel=undefined;
  maskSurface=undefined;
  segmentArmed=false;
  text('segment-status','');
  $('ocr-result').hidden=true;
  $('depth-result').hidden=true;
  text('depth-status','');
  draw();
  $('prediction').textContent = region ? 'Recorte seleccionado.' : 'Selección actual · imagen completa.';
}

function clipTo(box,maxWidth,maxHeight) {
  const originX = Math.max(0,box.originX);
  const originY = Math.max(0,box.originY);
  return {originX,originY,width:Math.min(maxWidth,box.originX + box.width) - originX,
    height:Math.min(maxHeight,box.originY + box.height) - originY};
}
const clip=box=>clipTo(box,still.width,still.height);

function point(event) {
  const rect = overlay.getBoundingClientRect();
  return {
    x:Math.min(still.width,Math.max(0,(event.clientX - rect.left) * still.width / rect.width)),
    y:Math.min(still.height,Math.max(0,(event.clientY - rect.top) * still.height / rect.height))
  };
}
overlay.addEventListener('pointerdown', event => {
  if (!event.isPrimary || event.button!==0) return;
  if (route==='laboratorio' && imageMode==='live') {
    const rect=overlay.getBoundingClientRect();
    const mark={x:(event.clientX-rect.left)/rect.width,y:(event.clientY-rect.top)/rect.height};
    if (lab.click(mark,input)) return;
    const hit=detections.find(({boundingBox:b})=>mark.x*overlay.width>=b.originX && mark.x*overlay.width<=b.originX+b.width &&
      mark.y*overlay.height>=b.originY && mark.y*overlay.height<=b.originY+b.height);
    if (hit) lab.choose(hit.id);
    return;
  }
  if (imageMode !== 'still' || processing) return;
  if (segmentArmed) {
    const {x,y}=point(event);
    void isolate({x:x/still.width,y:y/still.height});
    return;
  }
  drag = point(event);
  overlay.setPointerCapture(event.pointerId);
});
function dragRegion(event) {
  const {x,y} = point(event);
  return {originX:Math.min(x,drag.x),originY:Math.min(y,drag.y),
    width:Math.abs(x - drag.x),height:Math.abs(y - drag.y)};
}
overlay.addEventListener('pointermove', event => {
  if (!drag || !event.isPrimary) return;
  selected = dragRegion(event);
  draw();
});
overlay.addEventListener('pointerup', event => {
  if (!drag || !event.isPrimary) return;
  const region = dragRegion(event);
  const {x,y} = point(event);
  drag = undefined;
  if (region.width >= 12 && region.height >= 12) {
    select(region);
    return;
  }
  const hit = detections.filter(({boundingBox:b}) =>
    x >= b.originX && x <= b.originX + b.width && y >= b.originY && y <= b.originY + b.height)
    .sort((a,b) => a.boundingBox.width * a.boundingBox.height - b.boundingBox.width * b.boundingBox.height)[0];
  select(hit ? clip(hit.boundingBox) : undefined);
});
overlay.addEventListener('pointercancel', () => { drag = undefined; select(undefined); });
$('whole').addEventListener('click', () => select(undefined));
$('segment').onclick=()=>{
  segmentArmed=!segmentArmed;
  text('segment-status',segmentArmed?'Toca el interior del objeto en el visor.':'Selección de máscara cancelada.');
};
async function isolate(point) {
  const token=revision;
  processing=true;
  segmentArmed=false;
  maskSurface=undefined;
  draw();
  controls();
  text('segment-status','Preparando máscara local…');
  try {
    const {result,modelError,ms,backend}=await infer('segment',still,point);
    if (modelError) throw Error(modelError);
    if (token!==revision) return;
    const mask=chooseForeground(result,point);
    if (!mask) return text('segment-status','No se delimitó un objeto. Toca otra parte o dibuja el recorte.');
    const {x,y,w,h}=mask.region;
    select({originX:x*still.width,originY:y*still.height,width:w*still.width,height:h*still.height});
    maskSurface=paintMask(mask);
    draw();
    record('segment',{duration:Math.round(ms),backend});
    text('segment-status','Objeto delimitado. El reconocimiento usará el recorte resultante.');
  } catch {
    if (token===revision) text('segment-status',navigator.onLine?
      'No se pudo aislar el objeto con este motor. Puedes seleccionar un recorte.' :
      'Descarga el modelo de segmentación una vez con conexión.');
  } finally {
    processing=false;
    for (const resolve of idle) resolve();
    idle.clear();
    controls();
  }
}

async function withEmbedding(action, onError) {
  if (processing || imageMode !== 'still') return;
  processing = true;
  controls();
  const token = revision;
  try {
    copy(still,input, selected ?? whole(), 384);
    const {result} = await infer('embed',input);
    if (result.length !== dimension) throw Error('La dimensión del modelo cambió.');
    if (token === revision) await action(result,token);
  } catch (error) {
    if (token === revision) onError(error.message);
  } finally {
    processing = false;
    for (const resolve of idle) resolve();
    idle.clear();
    controls();
  }
}

function selection(limit) {
  const output=document.createElement('canvas');
  copy(still,output,selected??whole(),limit);
  return output;
}
memory=attachMemory({
  embed:async(action,onError)=>withEmbedding(async(vector,token)=>{
    const guess=memory.learner().predict(vector);
    if (token===revision) observedLabel=guess.label;
    await action(vector,token);
  },onError),
  selection,sessionId:()=>group,change:()=>{
    liveLearning.reset();
    controls();
    void cloud?.schedule();
  }
});
attachFacts();
cloud=attachCloud({selection,detections:()=>detections.slice(0,4).map(row=>row.categories[0].categoryName),
  prediction:()=>observedLabel,onSync:items=>memory.refresh(items),
  onSession:enabled=>{allowCloud=enabled;controls();}
});
attachNavigation(next=>{
  if (route!==next && (imageMode==='live' || $('camera').disabled)) suspend('Abre la cámara para continuar.');
  route=next;
  controls();
  draw();
});
$('recognize').addEventListener('click',()=>{
  if (!memory.learner().classes) return;
  const token=revision;
  void waitForIdle().then(()=>{
    if (token===revision && observedLabel) return metadata('local-answers',value=>(value??0)+1);
  }).catch(()=>{});
});
$('ocr').onclick=async()=>{
  if (processing || imageMode!=='still') return;
  const token=revision;
  processing=true;
  controls();
  $('ocr-result').hidden=false;
  text('ocr-result','Preparando OCR local…');
  const start=performance.now();
  try {
    const content=await readText(selection(1200));
    if (token===revision) text('ocr-result',content || 'No se encontró texto legible en la selección.');
    record('ocr',{duration:Math.round(performance.now()-start)});
  } catch {
    if (token===revision) text('ocr-result',navigator.onLine?'No se pudo leer el texto.':'Ejecuta el OCR una vez con conexión para descargarlo.');
    record('ocr-error',{online:navigator.onLine});
  } finally {
    processing=false;
    for (const resolve of idle) resolve();
    idle.clear();
    controls();
  }
};
$('depth').onclick=async()=>{
  if (processing || imageMode!=='still') return;
  const token=revision;
  processing=true;
  controls();
  $('depth-result').hidden=true;
  text('depth-status','Preparando profundidad. La primera descarga es de unos 42 MB.');
  try {
    await releaseVision();
    if (token!==revision) return;
    const result=await estimateDepth(selection(384));
    if (token!==revision) return;
    if (!paintDepth($('depth-map'),result)) throw Error('El mapa carece de contraste útil.');
    $('depth-result').hidden=false;
    text('depth-status','Estimación relativa de esta selección. Los colores no expresan metros.');
    record('depth',{duration:Math.round(result.elapsed),startup:Math.round(result.initialization),width:result.width,height:result.height});
  } catch (error) {
    if (token===revision) text('depth-status',navigator.onLine?error.message:'Ejecuta la profundidad una vez con conexión.');
    record('depth-error',{name:error.name});
  } finally {
    processing=false;
    for (const resolve of idle) resolve();
    idle.clear();
    controls();
  }
};
$('diagnostics').onclick=exportDiagnostics;
$('persist').onclick=async()=>{
  try {
    if (!navigator.storage?.persist) return text('storage-status','El navegador no ofrece persistencia explícita.');
    const allowed=await navigator.storage.persist();
    text('storage-status',allowed?'Almacenamiento persistente concedido.':'El navegador todavía puede liberar el almacenamiento local.');
  } catch {text('storage-status','El navegador no pudo cambiar la persistencia.');}
};

if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('./sw.js').then(registration => {
    const ready = () => $('offline').textContent = 'Disponible sin conexión';
    if (registration.active) ready();
    else if (registration.installing) {
      const pending = registration.installing;
      const updateState = () => {
        if (['installed','activating','activated'].includes(pending.state)) ready();
        if (pending.state === 'redundant') $('offline').textContent = 'Caché sin conexión no disponible';
      };
      pending.addEventListener('statechange',updateState);
      updateState();
    }
  }).catch(() => $('offline').textContent = 'Caché sin conexión no disponible');
} else {
  $('offline').textContent = 'Caché sin conexión no disponible';
}
