// «Modelos experimentales» (AXIOM 3.0): la cabeza T1 de conocimiento previo, cargada solo si el usuario activa el
// ajuste. Reglas de docs/axiom3/integracion.md §2.1:
// - nunca se carga al arrancar;
// - una cabeza dañada no se usa;
// - su respuesta es una hipótesis;
// - lo enseñado gana siempre;
// - no guarda nada en la memoria.
import {signal} from '@preact/signals';
import {loadHead, suggest, priorHint, priorDisplay, type HeadFile, type PriorHead, type PriorSuggestion, type PriorDisplay} from './prior.ts';
import {preparePriorExtractor, releasePriorExtractor} from './workers.ts';

/** Cabeza T4 v2 (90 categorías cotidianas) publicada junto con su extractor dedicado `dinov2s-t3-q8.onnx`. */
export const PUBLISHED: {url: string; names: string; id: string} | null = {
  url: 'models/cabezas/t4-cabeza-v2-2.0.0.json',
  names: 'models/t4-clases-es.json',
  id: 't4-cabeza-v2@2.0.0',
};
const TAXONOMY = '1.0.0';
/** Espacios que la app sabe calcular: CLS y media de parches del extractor base, y media de parches del extractor T3. */
const ESPACIOS = ['dinov2s-q8-cls-v1', 'dinov2s-q8-media-v1', 't3-dinov2s-q8-media-v1'] as const;

export type PriorState = 'apagado' | 'no_disponible' | 'cargando' | 'listo' | 'error';
export const priorState = signal<{state: PriorState; message: string}>({state: 'apagado', message: ''});

let head: PriorHead | null = null;
let names: Record<string, string> = {};
let loading: Promise<void> | null = null;
let generation = 0;

/** Activa o desactiva el conocimiento previo. La descarga ocurre solo al activarlo o al entrar al visor. */
export function setPriorEnabled(
  enabled: boolean,
  published = PUBLISHED,
  fetcher: typeof fetch = fetch,
  prepareDedicated: () => Promise<void> = () => (typeof Worker !== 'undefined' ? preparePriorExtractor() : Promise.resolve()),
) {
  if (!enabled) {
    generation++;
    head = null;
    loading = null;
    releasePriorExtractor();
    priorState.value = {state: 'apagado', message: ''};
    return Promise.resolve();
  }
  if (!published) { priorState.value = {state: 'no_disponible', message: 'Todavía no hay ningún modelo experimental aprobado.'}; return Promise.resolve(); }
  if (head) return Promise.resolve();
  const myGen = ++generation;
  priorState.value = {state: 'cargando', message: 'Descargando reconocimiento visual…'};
  loading ??= (async () => {
    try {
      const [file, labels] = await Promise.all([
        fetcher(published.url).then(r => { if (!r.ok) throw new Error('No se pudo descargar el modelo.'); return r.json() as Promise<HeadFile>; }),
        fetcher(published.names).then(r => r.ok ? r.json() as Promise<Record<string, string>> : {}).catch(() => ({})),
      ]);
      if (myGen !== generation) return;
      if (!(ESPACIOS as readonly string[]).includes(file.espacio)) throw new Error('El modelo usa un espacio que esta app no calcula.');
      const loaded = await loadHead(file, {espacio: file.espacio, taxonomia: TAXONOMY});
      if (myGen !== generation) return;
      if (loaded.espacio === 't3-dinov2s-q8-media-v1') await prepareDedicated();
      if (myGen !== generation) { releasePriorExtractor(); return; }
      head = loaded;
      names = labels;
      priorState.value = {state: 'listo', message: `${head.classes.length} categorías · ${head.id} ${head.version}`};
    } catch (error) {
      if (myGen !== generation) return;
      head = null;
      releasePriorExtractor();
      priorState.value = {state: 'error', message: (error as Error).message};
    } finally { if (myGen === generation) loading = null; }
  })();
  return loading;
}

export const priorActive = () => head !== null;
export const priorNeedsDedicatedExtractor = () => head?.espacio === 't3-dinov2s-q8-media-v1';

/** Sugerencia de la cabeza a partir de la salida del extractor (CLS crudo y media de parches de la misma imagen),
 *  usando el vector del espacio que declara la cabeza; null si no hay cabeza cargada. */
export function priorFor(cls: Float32Array, media?: Float32Array): PriorSuggestion | null {
  if (!head) return null;
  if (head.espacio === 'dinov2s-q8-media-v1' || head.espacio === 't3-dinov2s-q8-media-v1') return media ? suggest(head, media) : null;
  return suggest(head, cls);
}

export const priorName = (classId: string) => names[classId] ?? classId;

/** Texto de la hipótesis («parece «taza»»), o null: lo enseñado gana y sin el ajuste no se muestra nada. */
export function priorText(prior: PriorSuggestion | null | undefined, userConcept: string | null) {
  return priorHint(head !== null, {conceptId: userConcept}, prior ?? null, id => '«' + priorName(id) + '»');
}

/** Presentación en dos niveles (fuerte o sugerencia posible), siempre respetando la prioridad de lo enseñado. */
export function priorVisual(prior: PriorSuggestion | null | undefined, userConcept: string | null): PriorDisplay | null {
  return priorDisplay(head !== null, {conceptId: userConcept}, prior ?? null, priorName);
}

/** Solo para pruebas: carga una cabeza ya validada sin pasar por la red. */
export async function _setHeadForTest(file: HeadFile | null, labels: Record<string, string> = {}) {
  head = file ? await loadHead(file, {espacio: file.espacio, taxonomia: TAXONOMY}) : null;
  names = labels;
}
