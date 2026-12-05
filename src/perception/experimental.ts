// «Modelos experimentales» (AXIOM 3.0): la cabeza T1 de conocimiento previo, cargada solo si el usuario activa el
// ajuste. Reglas de docs/axiom3/integracion.md §2.1:
// - nunca se carga al arrancar;
// - una cabeza dañada no se usa;
// - su respuesta es una hipótesis;
// - lo enseñado gana siempre;
// - no guarda nada en la memoria.
import {signal} from '@preact/signals';
import {loadHead, suggest, priorHint, type HeadFile, type PriorHead, type PriorSuggestion} from './prior.ts';

/** Cabeza publicada en `public/models/cabezas/`; null mientras no haya ningún candidato con decisión favorable. */
export const PUBLISHED: {url: string; names: string; id: string} | null = null;
const TAXONOMY = '1.0.0';
/** Espacios que la app sabe calcular con el extractor de producción: el CLS (el de la memoria, igual que
 *  `extractorId` en workers.ts) y la media de parches de la misma pasada. La cabeza declara el suyo. */
const ESPACIOS = ['dinov2s-q8-cls-v1', 'dinov2s-q8-media-v1'] as const;

export type PriorState = 'apagado' | 'no_disponible' | 'cargando' | 'listo' | 'error';
export const priorState = signal<{state: PriorState; message: string}>({state: 'apagado', message: ''});

let head: PriorHead | null = null;
let names: Record<string, string> = {};
let loading: Promise<void> | null = null;

/** Activa o desactiva el conocimiento previo. La descarga ocurre solo al activarlo. */
export function setPriorEnabled(enabled: boolean, published = PUBLISHED, fetcher: typeof fetch = fetch) {
  if (!enabled) { head = null; priorState.value = {state: 'apagado', message: ''}; return Promise.resolve(); }
  if (!published) { priorState.value = {state: 'no_disponible', message: 'Todavía no hay ningún modelo experimental aprobado.'}; return Promise.resolve(); }
  if (head) return Promise.resolve();
  priorState.value = {state: 'cargando', message: ''};
  loading ??= (async () => {
    try {
      const [file, labels] = await Promise.all([
        fetcher(published.url).then(r => { if (!r.ok) throw new Error('No se pudo descargar el modelo.'); return r.json() as Promise<HeadFile>; }),
        fetcher(published.names).then(r => r.ok ? r.json() as Promise<Record<string, string>> : {}).catch(() => ({})),
      ]);
      if (!(ESPACIOS as readonly string[]).includes(file.espacio)) throw new Error('El modelo usa un espacio que esta app no calcula.');
      head = await loadHead(file, {espacio: file.espacio, taxonomia: TAXONOMY});
      names = labels;
      priorState.value = {state: 'listo', message: `${head.classes.length} categorías · ${head.id} ${head.version}`};
    } catch (error) {
      head = null;
      priorState.value = {state: 'error', message: (error as Error).message};
    } finally { loading = null; }
  })();
  return loading;
}

export const priorActive = () => head !== null;

/** Sugerencia de la cabeza a partir de la salida del extractor (CLS crudo y media de parches de la misma imagen),
 *  usando el vector del espacio que declara la cabeza; null si no hay cabeza cargada. */
export function priorFor(cls: Float32Array, media?: Float32Array): PriorSuggestion | null {
  if (!head) return null;
  if (head.espacio === 'dinov2s-q8-media-v1') return media ? suggest(head, media) : null;
  return suggest(head, cls);
}

export const priorName = (classId: string) => names[classId] ?? classId;

/** Texto de la hipótesis («parece «taza»»), o null: lo enseñado gana y sin el ajuste no se muestra nada. */
export function priorText(prior: PriorSuggestion | null | undefined, userConcept: string | null) {
  return priorHint(head !== null, {conceptId: userConcept}, prior ?? null, id => '«' + priorName(id) + '»');
}

/** Solo para pruebas: carga una cabeza ya validada sin pasar por la red. */
export async function _setHeadForTest(file: HeadFile | null, labels: Record<string, string> = {}) {
  head = file ? await loadHead(file, {espacio: file.espacio, taxonomia: TAXONOMY}) : null;
  names = labels;
}
