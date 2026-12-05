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
/** Espacio del extractor de producción (igual que `extractorId` en workers.ts; aquí sin importar el worker). */
const extractorId = 'dinov2s-q8-cls-v1';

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
      head = await loadHead(file, {espacio: extractorId, taxonomia: TAXONOMY});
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

/** Sugerencia de la cabeza para un CLS crudo del extractor activo, o null si no hay cabeza cargada. */
export function priorFor(cls: Float32Array): PriorSuggestion | null {
  return head ? suggest(head, cls) : null;
}

export const priorName = (classId: string) => names[classId] ?? classId;

/** Texto de la hipótesis («parece «taza»»), o null: lo enseñado gana y sin el ajuste no se muestra nada. */
export function priorText(prior: PriorSuggestion | null | undefined, userConcept: string | null) {
  return priorHint(head !== null, {conceptId: userConcept}, prior ?? null, id => '«' + priorName(id) + '»');
}

/** Solo para pruebas: carga una cabeza ya validada sin pasar por la red. */
export async function _setHeadForTest(file: HeadFile | null, labels: Record<string, string> = {}) {
  head = file ? await loadHead(file, {espacio: extractorId, taxonomia: TAXONOMY}) : null;
  names = labels;
}
