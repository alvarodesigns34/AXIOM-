// Cámara: apertura con límite de tiempo, errores explicados y extracción de fotogramas y recortes.
// Las imágenes que salen de aquí se recodifican desde un canvas: nunca llevan EXIF ni ubicación.
import type {Box} from '../core/types.ts';
import {record} from '../core/diagnostics.ts';

export class CameraError extends Error {}

function explain(error: unknown): string {
  const name = (error as DOMException)?.name;
  if (name === 'NotAllowedError' || name === 'SecurityError') return 'Permiso de cámara denegado. En iPhone: Ajustes › Safari › Cámara, o el permiso de la web en el botón «aA».';
  if (name === 'NotFoundError' || name === 'OverconstrainedError') return 'No se encontró una cámara compatible.';
  if (name === 'NotReadableError' || name === 'AbortError') return 'La cámara está ocupada por otra app o pestaña. Ciérrala y vuelve a intentarlo.';
  return (error as Error)?.message || 'No se pudo abrir la cámara.';
}

export async function openCamera(video: HTMLVideoElement, facing: 'environment' | 'user' = 'environment'): Promise<MediaStream> {
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) throw new CameraError('La cámara requiere HTTPS y un navegador compatible.');
  let timer: ReturnType<typeof setTimeout> | undefined;
  const request = navigator.mediaDevices.getUserMedia({audio: false, video: {
    facingMode: {ideal: facing}, width: {ideal: 1280}, height: {ideal: 960}, frameRate: {ideal: 30, max: 30}}});
  try {
    const stream = await Promise.race([request, new Promise<never>((_, reject) => {
      timer = setTimeout(() => reject(new CameraError('La cámara no respondió a tiempo.')), 12000);
    })]);
    video.srcObject = stream;
    video.muted = true;
    video.playsInline = true;
    await video.play();
    const settings = stream.getVideoTracks()[0]?.getSettings();
    record('camera-open', {width: settings?.width ?? null, height: settings?.height ?? null, fps: settings?.frameRate ?? null});
    return stream;
  } catch (error) {
    // Si el límite venció pero la cámara llega después, se libera para no dejar el indicador encendido.
    request.then(s => { if (video.srcObject !== s) s.getTracks().forEach(t => t.stop()); }).catch(() => {});
    throw new CameraError(explain(error));
  } finally {
    clearTimeout(timer);
  }
}

export function closeCamera(video: HTMLVideoElement) {
  const stream = video.srcObject as MediaStream | null;
  stream?.getTracks().forEach(t => t.stop());
  video.srcObject = null;
}

type Source = HTMLVideoElement | HTMLCanvasElement | ImageBitmap | HTMLImageElement;
const sizeOf = (s: Source) => s instanceof HTMLVideoElement ? {w: s.videoWidth, h: s.videoHeight}
  : s instanceof HTMLImageElement ? {w: s.naturalWidth, h: s.naturalHeight} : {w: s.width, h: s.height};

/** Dibuja la fuente (o una región normalizada) en un canvas de lado máximo `max`. */
export function draw(source: Source, box: Box | null = null, max = 640, square = false, context = 1.12): HTMLCanvasElement {
  const {w, h} = sizeOf(source);
  let sx = 0, sy = 0, sw = w, sh = h;
  if (box) {
    sx = Math.max(0, box.x * w); sy = Math.max(0, box.y * h);
    sw = Math.min(w - sx, box.w * w); sh = Math.min(h - sy, box.h * h);
    if (square) {
      // Recorte cuadrado con algo de contexto: así lo vio el extractor en el benchmark (redimensionado directo).
      const side = Math.min(Math.max(sw, sh) * context, w, h);
      sx = Math.min(Math.max(0, sx + sw / 2 - side / 2), w - side); sy = Math.min(Math.max(0, sy + sh / 2 - side / 2), h - side);
      sw = sh = side;
    }
  }
  const scale = Math.min(1, max / Math.max(sw, sh));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(sw * scale));
  canvas.height = Math.max(1, Math.round(sh * scale));
  const ctx = canvas.getContext('2d')!;
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(source as CanvasImageSource, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);
  return canvas;
}

export function bitmap(canvas: HTMLCanvasElement) { return createImageBitmap(canvas); }

export function jpeg(canvas: HTMLCanvasElement, quality = 0.82): Promise<Blob> {
  return new Promise((resolve, reject) => canvas.toBlob(b => b ? resolve(b) : reject(new Error('No se pudo codificar la imagen.')), 'image/jpeg', quality));
}

export async function dataUrl(canvas: HTMLCanvasElement, quality = 0.8): Promise<string> {
  const blob = await jpeg(canvas, quality);
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

/** Fotograma "nítido": rechaza imágenes muy movidas (varianza del laplaciano sobre una miniatura). */
export function sharpness(canvas: HTMLCanvasElement) {
  const size = 96;
  const c = document.createElement('canvas'); c.width = c.height = size;
  const ctx = c.getContext('2d', {willReadFrequently: true})!;
  ctx.drawImage(canvas, 0, 0, size, size);
  const p = ctx.getImageData(0, 0, size, size).data;
  const g = new Float32Array(size * size);
  for (let i = 0; i < g.length; i++) g[i] = 0.299 * p[i * 4]! + 0.587 * p[i * 4 + 1]! + 0.114 * p[i * 4 + 2]!;
  let sum = 0, sq = 0, n = 0;
  for (let y = 1; y < size - 1; y++) for (let x = 1; x < size - 1; x++) {
    const i = y * size + x;
    const l = 4 * g[i]! - g[i - 1]! - g[i + 1]! - g[i - size]! - g[i + size]!;
    sum += l; sq += l * l; n++;
  }
  return sq / n - (sum / n) ** 2;
}

export async function loadImageFile(file: File): Promise<HTMLCanvasElement> {
  if (!file.type.startsWith('image/')) throw new Error('El archivo no es una imagen.');
  const image = await createImageBitmap(file, {imageOrientation: 'from-image'} as ImageBitmapOptions).catch(() => null);
  if (!image) throw new Error('No se pudo leer la imagen.');
  const canvas = draw(image, null, 1280);
  image.close();
  return canvas;
}

/** Data URL → Blob sin fetch (la CSP no permite connect-src data:). */
export function dataUrlToBlob(url: string): Blob {
  const [head, body = ''] = url.split(',');
  const type = /data:([^;]+)/.exec(head ?? '')?.[1] ?? 'application/octet-stream';
  const bin = atob(body);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return new Blob([bytes], {type});
}
