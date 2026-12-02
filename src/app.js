import {classify, dimension, evaluate, model, similarity, validateExamples} from './learning.js';
import {read, update} from './memory.js';
import {Tracker} from './tracking.js';
import {infer} from './vision.js';

const $ = id => document.getElementById(id);
const video = $('video');
const still = $('still');
const overlay = $('overlay');
const input = document.createElement('canvas');
const tracker = new Tracker();
const format = new Intl.NumberFormat('es', {maximumFractionDigits:0});
const canonical = text => text.trim().normalize('NFC').toLocaleLowerCase('es');
const extent = 768;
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
let memoryReady = false;

function size(width, height) {
  const scale = Math.min(1, extent / Math.max(width,height));
  return [Math.max(1, Math.round(width * scale)), Math.max(1, Math.round(height * scale))];
}

function copy(source, target, region, limit = extent) {
  const {originX:x, originY:y, width, height} = region;
  const scale = Math.min(1, limit / Math.max(width,height));
  target.width = Math.max(1, Math.round(width * scale));
  target.height = Math.max(1, Math.round(height * scale));
  target.getContext('2d').drawImage(source, x, y, width, height, 0, 0, target.width, target.height);
}

function whole() {
  return {originX:0, originY:0, width:still.width, height:still.height};
}

function controls() {
  const fixed = imageMode === 'still';
  $('recognize').disabled = !fixed || processing;
  $('whole').disabled = !fixed || processing;
  $('save').disabled = !fixed || processing || !memoryReady;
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
  ctx.lineWidth = Math.max(2,overlay.width / 280);
  for (const detection of detections) {
    const {originX, originY, width, height} = detection.boundingBox;
    ctx.strokeStyle = '#d1f58a';
    ctx.strokeRect(originX,originY,width,height);
  }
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
    const title = detection.id ? label + ' · pista ' + detection.id : label;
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
    copy(source,input,{originX:0,originY:0,width,height});
    const {result, ms, backend} = await infer('detect',input);
    if (token !== revision) return 0;
    if (overlay.width !== input.width || overlay.height !== input.height) {
      overlay.width = input.width;
      overlay.height = input.height;
      tracker.tracks = [];
    }
    detections = mediaTime === undefined ? result : tracker.update(result,mediaTime);
    $('latency').textContent = backend + ' · ' + format.format(ms) + ' ms';
    $('detector-status').textContent = detections.length ? 'Objetos del detector preentrenado' : 'Sin detecciones sobre el umbral.';
    draw();
    renderDetections();
    return ms;
  } catch (error) {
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
      nextTime = performance.now() + (Number.isFinite(ms) ? Math.max(150,ms * 3) : 1500);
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
    if (uploadRevision === revision) await analyzeStill(image,image.naturalWidth,image.naturalHeight);
  } catch {
    if (uploadRevision === revision) $('camera-status').textContent = 'Safari no pudo abrir el archivo. Prueba con JPEG o PNG.';
  } finally {
    URL.revokeObjectURL(url);
  }
});

function select(region) {
  selected = region;
  draw();
  $('prediction').textContent = region ? 'Recorte seleccionado.' : 'Selección actual · imagen completa.';
}

function clip(box) {
  const originX = Math.max(0,box.originX);
  const originY = Math.max(0,box.originY);
  return {originX,originY,width:Math.min(still.width,box.originX + box.width) - originX,
    height:Math.min(still.height,box.originY + box.height) - originY};
}
function point(event) {
  const rect = overlay.getBoundingClientRect();
  return {
    x:Math.min(still.width,Math.max(0,(event.clientX - rect.left) * still.width / rect.width)),
    y:Math.min(still.height,Math.max(0,(event.clientY - rect.top) * still.height / rect.height))
  };
}
overlay.addEventListener('pointerdown', event => {
  if (imageMode !== 'still' || processing || !event.isPrimary || event.button !== 0) return;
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

$('recognize').addEventListener('click', async () => {
  $('prediction').textContent = 'Comparando con la memoria…';
  await withEmbedding(async (vector,token) => {
    const train = (await read()).filter(example => example.split === 'train');
    if (token !== revision) return;
    const guess = classify(vector,train);
    $('prediction').textContent = train.some(example => !example.negative) ?
      (guess.label ?? 'Desconocido') + ' · similitud ' + guess.score.toFixed(2) :
      'Guarda un ejemplo de entrenamiento primero.';
  }, message => $('prediction').textContent = message);
});

function refresh(current) {
  $('count').textContent = current.length + (current.length === 1 ? ' ejemplo' : ' ejemplos');
  $('evaluate').disabled = !current.some(example => example.split === 'test') ||
    !current.some(example => example.split === 'train' && !example.negative);
  $('export').disabled = !current.length;
  $('report').textContent = '';
  $('evaluation').replaceChildren();
  $('examples').replaceChildren(...current.map(example => {
    const li = document.createElement('li');
    const actions = document.createElement('div');
    actions.className = 'actions compact';
    const correct = document.createElement('button');
    correct.type = 'button';
    correct.textContent = 'Corregir';
    correct.setAttribute('aria-label','Corregir etiqueta de ' + example.label);
    correct.addEventListener('click', async () => {
      const answer = prompt('Categoría verificada',example.label);
      if (answer === null || canonical(answer) === example.label) return;
      await changeMemory(all => {
        if (!all.some(item => item.id === example.id)) throw Error('El ejemplo ya no está en la memoria.');
        return all.map(item => item.id === example.id ? {...item,label:canonical(answer)} : item);
      },'Etiqueta corregida.');
    });
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.textContent = 'Eliminar';
    remove.setAttribute('aria-label','Eliminar ejemplo de ' + example.label + ' de ' + example.session);
    remove.addEventListener('click', async () => {
      if (!confirm('¿Eliminar este ejemplo de la memoria?')) return;
      await changeMemory(all => all.filter(item => item.id !== example.id), 'Ejemplo eliminado.');
    });
    actions.append(correct,remove);
    li.append(example.label + ' · ' + example.session + (example.split === 'test' ? ' · evaluación' : '') + (example.negative ? ' · negativo' : ''),actions);
    return li;
  }));
}
async function changeMemory(transform, message) {
  try {
    refresh(await update(transform));
    $('memory-status').textContent = message;
  } catch (error) {
    $('memory-status').textContent = error.message;
  }
}
$('teach').addEventListener('submit', event => {
  event.preventDefault();
  const label = canonical($('label').value);
  const session = canonical($('session').value);
  const split = $('split').value;
  const negative = $('negative').checked;
  if (!label || !session) {
    $('memory-status').textContent = 'Escribe una categoría y una sesión.';
    return;
  }
  $('memory-status').textContent = 'Extrayendo características…';
  void withEmbedding(vector => changeMemory(all => {
    const similar = all.find(example => similarity(example.vector,vector) >= 0.995);
    if (similar) throw Error(similar.label === label && Boolean(similar.negative) === negative ?
      'La imagen es casi idéntica a un ejemplo guardado.' :
      'Hay un ejemplo casi idéntico con otra categoría. Revisa la etiqueta en la memoria.');
    return [...all,{id:crypto.randomUUID(),label,session,split,negative,vector}];
  }, 'Ejemplo guardado en este dispositivo.'), message => $('memory-status').textContent = message);
});
$('evaluate').addEventListener('click', async () => {
  try {
    const current = await read();
    if (!current.some(example => example.split === 'train' && !example.negative) ||
        !current.some(example => example.split === 'test')) throw Error('Se requieren ejemplos de entrenamiento y evaluación.');
    const rows = evaluate(current);
    const total = rows.reduce((sum,row) => sum + row.total,0);
    const correct = rows.reduce((sum,row) => sum + row.correct,0);
    $('report').textContent = correct + ' de ' + total + ' ejemplos acertados (' + format.format(100 * correct / total) + ' %).';
    const table = document.createElement('table');
    const header = table.createTHead().insertRow();
    for (const title of ['Categoría','Aciertos / ejemplos','Precisión']) {
      const cell = document.createElement('th');
      cell.scope = 'col';
      cell.textContent = title;
      header.append(cell);
    }
    const body = table.createTBody();
    for (const row of rows) {
      const tr = body.insertRow();
      const precision = row.predicted ? format.format(100 * row.correct / row.predicted) + ' %' : '—';
      for (const text of [row.label ?? 'Desconocidos', row.correct + ' / ' + row.total, precision]) {
        tr.insertCell().textContent = text;
      }
    }
    const unknown = rows.find(row => row.label === null);
    const definition = document.createElement('p');
    definition.textContent = 'Precisión: aciertos entre las predicciones de cada categoría.';
    if (unknown?.total) {
      definition.textContent += ' Desconocidos aceptados: ' + (unknown.total - unknown.correct) + ' de ' + unknown.total + '.';
    }
    $('evaluation').replaceChildren(table,definition);
  } catch (error) {
    $('report').textContent = error.message;
  }
});
$('export').addEventListener('click', async () => {
  try {
    const blob = new Blob([JSON.stringify({schema:1,model,examples:await read()})],{type:'application/json'});
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'axiom-memoria.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url),2000);
  } catch (error) {
    $('memory-status').textContent = error.message;
  }
});
$('import').addEventListener('change', async event => {
  const [file] = event.target.files;
  event.target.value = '';
  if (!file) return;
  try {
    if (file.size > 26_000_000) throw Error('La copia supera el límite de 26 MB.');
    const backup = JSON.parse(await file.text());
    if (backup.schema !== 1 || backup.model !== model) throw Error('Modelo o esquema de copia incompatible.');
    validateExamples(backup.examples);
    if (confirm('¿Reemplazar la memoria local por esta copia?')) {
      await changeMemory(() => backup.examples,'Copia restaurada.');
    }
  } catch (error) {
    $('memory-status').textContent = error.message;
  }
});
read().then(current => {
  memoryReady = true;
  refresh(current);
  controls();
  $('memory-status').textContent = current.length ? 'Memoria disponible.' : 'Todavía no hay ejemplos guardados.';
}).catch(error => $('memory-status').textContent = 'Memoria no disponible. ' + error.message);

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
