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
import {loadVocab, vocabTags, type VocabFile, type VocabHead, type VocabTag} from './vocab.ts';

/** Cabeza T4 v3 (90 categorías cotidianas, curada con Mistral + consenso SigLIP 2) junto a `dinov2s-t3-q8.onnx`. */
export const PUBLISHED: {url: string; names: string; id: string} | null = {
  url: 'models/cabezas/t4-cabeza-v3-3.0.0.json',
  names: 'models/t4-clases-es.json',
  id: 't4-cabeza-v3@3.0.0',
};
/** Cabeza SigLIP 2 ViT-B/16 Q4 (alta precisión en escenas reales, 63 MB bajo demanda con SHA-256). */
export const PUBLISHED_PRECISION: {url: string; names: string; id: string} = {
  url: 'models/cabezas/t5-siglip2-cabeza-1.0.0.json',
  names: 'models/t4-clases-es.json',
  id: 't5-siglip2-cabeza@1.0.0',
};
/** Vocabulario abierto T6 (1449 conceptos, multietiqueta) sobre el mismo pooler de SigLIP 2: «también veo…». */
export const PUBLISHED_VOCAB = {url: 'models/cabezas/t6-vocab-siglip2-1.2.0.json', id: 't6-vocab-siglip2@1.2.0'};
const TAXONOMY = '1.0.0';
/** Espacios que la app sabe calcular: CLS/media del extractor base, media de T3 y pooler 768D de SigLIP 2 Q4. */
const ESPACIOS = ['dinov2s-q8-cls-v1', 'dinov2s-q8-media-v1', 't3-dinov2s-q8-media-v1', 'siglip2-b16-q4-pooler-v1'] as const;

export type VisionEngine = 'fast' | 'precision';
export type PriorState = 'apagado' | 'no_disponible' | 'cargando' | 'listo' | 'error';
export const priorState = signal<{state: PriorState; message: string}>({state: 'apagado', message: ''});

import {runtimePolicy} from '../intelligence/runtime.ts';

let head: PriorHead | null = null;
let names: Record<string, string> = {};
let loading: Promise<void> | null = null;
let loadingId: string | null = null;
let generation = 0;
let vocab: VocabHead | null = null;
let activeEngine: VisionEngine = 'fast';

export function publishedForEngine(engine: VisionEngine) {
  return engine === 'precision' ? PUBLISHED_PRECISION : PUBLISHED;
}

export function setPriorEngine(engine: VisionEngine, enabled = true) {
  activeEngine = engine;
  return setPriorEnabled(enabled, publishedForEngine(engine));
}

/** Activa o desactiva el conocimiento previo. La descarga ocurre solo al activarlo o al entrar al visor. */
export function setPriorEnabled(
  enabled: boolean,
  published = publishedForEngine(activeEngine),
  fetcher: typeof fetch = fetch,
  prepareDedicated?: (espacio: string) => Promise<void>,
) {
  const prep = prepareDedicated ?? ((espacio: string) => (
    typeof Worker !== 'undefined'
      ? preparePriorExtractor(espacio === 'siglip2-b16-q4-pooler-v1' ? 'precision' : 'fast')
      : Promise.resolve()
  ));
  if (!enabled) {
    generation++;
    head = null;
    vocab = null;
    loading = null;
    loadingId = null;
    releasePriorExtractor();
    priorState.value = {state: 'apagado', message: ''};
    return Promise.resolve();
  }
  if (!published) { priorState.value = {state: 'no_disponible', message: 'Todavía no hay ningún modelo experimental aprobado.'}; return Promise.resolve(); }
  if (head && (head.id === published.id || `${head.id}@${head.version}` === published.id)) return Promise.resolve();
  // Si ya hay una carga en curso para este mismo modelo, reutilizamos la promesa sin invalidar su generación.
  if (loading && loadingId === published.id) return loading;
  const myGen = ++generation;
  loadingId = published.id;
  priorState.value = {state: 'cargando', message: published.id.includes('siglip2') ? 'Descargando SigLIP 2 (alta precisión)…' : 'Descargando reconocimiento visual…'};
  const job = (async () => {
    try {
      const [file, labels] = await Promise.all([
        fetcher(published.url).then(r => { if (!r.ok) throw new Error('No se pudo descargar el modelo.'); return r.json() as Promise<HeadFile>; }),
        fetcher(published.names).then(r => r.ok ? r.json() as Promise<Record<string, string>> : {}).catch(() => ({})),
      ]);
      if (myGen !== generation) return;
      if (!(ESPACIOS as readonly string[]).includes(file.espacio)) throw new Error('El modelo usa un espacio que esta app no calcula.');
      const loaded = await loadHead(file, {espacio: file.espacio, taxonomia: TAXONOMY});
      if (myGen !== generation) return;
      if (loaded.espacio === 't3-dinov2s-q8-media-v1' || loaded.espacio === 'siglip2-b16-q4-pooler-v1') await prep(loaded.espacio);
      if (myGen !== generation) { releasePriorExtractor(); return; }
      head = loaded;
      names = labels;
      if (loaded.espacio !== 'siglip2-b16-q4-pooler-v1') vocab = null;
      priorState.value = {state: 'listo', message: `${head.classes.length} categorías · ${head.id} ${head.version}`};
      // El vocabulario abierto es un añadido: si falta o está dañado, el motor de precisión sigue funcionando sin él.
      if (loaded.espacio === 'siglip2-b16-q4-pooler-v1' && !vocab) {
        void fetcher(PUBLISHED_VOCAB.url)
          .then(r => { if (!r.ok) throw new Error('sin vocabulario'); return r.json() as Promise<VocabFile>; })
          .then(loadVocab)
          .then(v => {
            if (myGen !== generation) return;
            vocab = v;
            priorState.value = {state: 'listo', message: `${loaded.classes.length} categorías + ${v.concepts.length} conceptos abiertos · ${loaded.id} ${loaded.version}`};
          })
          .catch(() => { if (myGen === generation) vocab = null; });
      }
    } catch (error) {
      if (myGen !== generation) return;
      head = null;
      releasePriorExtractor();
      priorState.value = {state: 'error', message: (error as Error).message};
    } finally {
      if (myGen === generation) {
        loading = null;
        loadingId = null;
      }
    }
  })();
  loading = job;
  return job;
}

export const priorActive = () => head !== null;
export const priorNeedsDedicatedExtractor = () =>
  head?.espacio === 't3-dinov2s-q8-media-v1' || head?.espacio === 'siglip2-b16-q4-pooler-v1';

/** Sugerencia de la cabeza a partir de la salida del extractor (CLS crudo y media de parches o pooler SigLIP 2). */
export function priorFor(cls: Float32Array, media?: Float32Array): PriorSuggestion | null {
  if (!head) return null;
  const raw = (head.espacio === 'dinov2s-q8-media-v1' || head.espacio === 't3-dinov2s-q8-media-v1' || head.espacio === 'siglip2-b16-q4-pooler-v1')
    ? (media ? suggest(head, media) : null)
    : suggest(head, cls);
  if (!raw) return null;
  const penalty = runtimePolicy.value.priorClassPenalty[raw.best] ?? 0;
  if (penalty === 0) return raw;
  const adjScore = raw.score + penalty;
  const z = Math.max(-40, Math.min(40, head.a + head.b * adjScore));
  const abstain = head.threshold === null || adjScore < head.threshold;
  return {
    ...raw,
    classId: abstain ? null : raw.best,
    score: adjScore,
    confidence: 1 / (1 + Math.exp(-z)),
    margin: raw.margin,
  };
}

export const priorName = (classId: string) => names[classId] ?? classId;

export const vocabActive = () => vocab !== null;

/** Etiquetas del vocabulario abierto para el pooler de SigLIP 2 (vacío si no está cargado o el vector es de otro espacio). */
export function vocabFor(media: Float32Array | undefined, exclude: ReadonlySet<string> = new Set(), max = 6): VocabTag[] {
  if (!vocab || !media || head?.espacio !== 'siglip2-b16-q4-pooler-v1') return [];
  return vocabTags(vocab, media, max, exclude);
}

/**
 * Candidatos para que Mistral los verifique: lo que T6 afirma y lo que casi afirma (logit a menos de `band` de su umbral).
 * Medido en Open Images validación (experiments/resultados/hibrido-*.json): que Mistral confirme estos candidatos sube el
 * recall de 0,13 a 0,27 con precisión 0,95 (T6 solo: 0,97) con una banda de 3 y 15 candidatos.
 */
export function vocabCandidates(media: Float32Array | undefined, band = 1.5, max = 10): {name: string; sure: boolean}[] {
  if (!vocab || !media || head?.espacio !== 'siglip2-b16-q4-pooler-v1' || media.length !== vocab.dimension) return [];
  let norm = 0;
  for (let i = 0; i < media.length; i++) norm += media[i]! * media[i]!;
  norm = Math.sqrt(norm) || 1;
  const out: {name: string; sure: boolean; m: number}[] = [];
  for (let c = 0; c < vocab.concepts.length; c++) {
    let z = 0;
    const o = c * vocab.dimension;
    for (let i = 0; i < vocab.dimension; i++) z += vocab.weights[o + i]! * media[i]!;
    const m = z / norm + vocab.bias[c]! - vocab.thresholds[c]!;
    if (m >= -band && vocab.concepts[c]!.es) out.push({name: vocab.concepts[c]!.es, sure: m >= 0, m});
  }
  const seen = new Set<string>();
  return out.sort((a, b) => b.m - a.m).filter(x => !seen.has(x.name) && seen.add(x.name)).slice(0, max).map(({name, sure}) => ({name, sure}));
}

/** Solo para pruebas: instala un vocabulario ya validado. */
export function _setVocabForTest(v: VocabHead | null) { vocab = v; }

/** Texto de la hipótesis («parece «taza»»), o null: lo enseñado gana y sin el ajuste no se muestra nada. */
export function priorText(prior: PriorSuggestion | null | undefined, userConcept: string | null) {
  return priorHint(head !== null, {conceptId: userConcept}, prior ?? null, id => '«' + priorName(id) + '»');
}

/** Presentación en dos niveles (fuerte o sugerencia posible), respetando la prioridad de lo enseñado y la política aprendida activa. */
export function priorVisual(prior: PriorSuggestion | null | undefined, userConcept: string | null): PriorDisplay | null {
  const pol = runtimePolicy.value;
  const classPenalty = prior ? (pol.priorClassPenalty[prior.best] ?? 0) : 0;
  return priorDisplay(head !== null, {conceptId: userConcept}, prior ?? null, priorName, {
    softConfidence: pol.priorSoftConfidence,
    softMargin: pol.priorSoftMargin - Math.min(0, classPenalty),
  });
}

/** Solo para pruebas: carga una cabeza ya validada sin pasar por la red. */
export async function _setHeadForTest(file: HeadFile | null, labels: Record<string, string> = {}) {
  head = file ? await loadHead(file, {espacio: file.espacio, taxonomia: TAXONOMY}) : null;
  names = labels;
}
