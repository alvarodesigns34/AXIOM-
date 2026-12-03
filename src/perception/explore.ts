// Exploración de escena bajo demanda: busca lo que AXIOM ha aprendido en CUALQUIER parte del encuadre, sin
// depender de las 80 categorías del detector. Analiza ventanas a varias escalas (más las cajas del detector) con
// el extractor local y conserva las que el motor acepta, suprimiendo duplicados. Una segunda pasada afina alrededor
// de los casi-aciertos (ventanas desplazadas y más cerradas), porque una rejilla fija suele cortar el objeto.
// No es un detector de vocabulario abierto: solo encuentra conceptos enseñados, y sus cajas son aproximadas
// (del tamaño de la ventana que coincidió).
import type {Box} from '../core/types.ts';
import {draw, bitmap} from '../camera/camera.ts';
import {embed} from './workers.ts';
import {recognize} from '../memory/knowledge.ts';
import {windows, suppress, refine, seeds, type Found, type Exploration, type Seed} from './windows.ts';

export type {Found, Exploration} from './windows.ts';

/** Por debajo del umbral, pero a menos de esto: merece mirar alrededor. */
const nearMiss = 0.1;

export async function explore(source: HTMLVideoElement | HTMLCanvasElement, detections: Box[] = [], signal?: AbortSignal): Promise<Exploration> {
  const t0 = performance.now();
  const frame = draw(source, null, 768);
  const found: Found[] = [];
  const candidates: Seed[] = [];
  async function scan(boxes: Box[]) {
    const decided: (string | null)[] = [];
    for (let i = 0; i < boxes.length; i += 4) {
      if (signal?.aborted) throw new Error('Exploración cancelada.');
      const slice = boxes.slice(i, i + 4);
      const bitmaps = await Promise.all(slice.map(b => bitmap(draw(frame, b, 256, true, 1))));
      const {vectors} = await embed(bitmaps);
      vectors.forEach((v, j) => {
        const d = recognize(v);
        decided.push(d.conceptId);
        const over = d.score - d.threshold;
        if (d.conceptId && d.name) found.push({conceptId: d.conceptId, name: d.name, box: slice[j]!, score: d.score, over, margin: d.margin});
        else if (d.best && over > -nearMiss) candidates.push({box: slice[j]!, conceptId: d.best, over});
      });
    }
    return decided;
  }
  const first = [...windows(frame.width, frame.height), ...detections];
  const decided = await scan(first);
  // Segunda pasada: alrededor de las ventanas que casi reconocen algo (y de las aceptadas, para ajustar la caja).
  const second = seeds([...candidates, ...found.map(f => ({box: f.box, conceptId: f.conceptId, over: f.over}))]).flatMap(s => refine(s.box));
  await scan(second);
  // Lo que el detector ve pero ninguna memoria reconoce: candidatos a enseñar o a preguntar.
  const unrecognized = detections.filter((_, k) => decided[first.length - detections.length + k] === null);
  return {found: suppress(found), windows: first.length + second.length, refined: second.length, ms: performance.now() - t0, unrecognized};
}
