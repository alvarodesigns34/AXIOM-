// Protocolo CORe50 2.0: ¿mejora AXIOM con el uso? Simula días de uso con retroalimentación del usuario y mide,
// tras cada día, sobre un conjunto FINAL que nunca se enseña, nunca se muestra en el uso y nunca decide nada.
// Ejecuta el código de producción (src/learning/*): engine, feedback e improve.
//
// Particiones (declaradas antes de ejecutar; ver docs/benchmark.md):
//   enseñar: sesión 1 · uso diario: sesiones 2,4,5,6,8,9 · desarrollo: 3,7 · FINAL: 10,11
// Tarea «objeto»: conocidos = instancias 0 y 1 de cada categoría (20 objetos). En el uso aparecen también los
//   parecidos de la instancia 2; en la prueba final, otros parecidos nunca vistos (instancia 4).
//   Centrado: instancia 3 en las sesiones 8,9,11. Sondas de rechazo para el motor de mejora: instancia 3, sesión 2.
// Tarea «categoría»: conocidas 7 categorías; se enseña la instancia 0 y en el uso aparecen las 1 y 2 y la
//   categoría desconocida «pelota» (0-2). Final: instancias 3 y 4 de las conocidas, pelota 3-4 y «rotulador»
//   (nunca vista). Centrado: gafas en 8,9,11. Sondas: gafas en la sesión 2.
// Uso: node --experimental-strip-types experiments/core50_loop.ts <emb.npy> <names.json> <salida.json> [dev|final] [estrategias,separadas]
import {readFileSync, writeFileSync} from 'node:fs';
import {train, classify, defaultConfig, type EngineConfig, type Sample} from '../src/learning/engine.ts';
import {planFeedback, type Verdict, type FeedbackContext} from '../src/learning/feedback.ts';
import {improve, monitor, type Experience} from '../src/learning/improve.ts';
import type {Vec} from '../src/learning/vec.ts';

const [npyPath, namesPath, outPath, phase = 'dev', only] = process.argv.slice(2) as [string, string, string, string?, string?];

function loadNpy(path: string) {
  const buf = readFileSync(path);
  const headerLen = buf.readUInt16LE(8);
  const header = buf.subarray(10, 10 + headerLen).toString('latin1');
  const shape = header.match(/'shape': \(([^)]*)\)/)![1]!.split(',').map(s => s.trim()).filter(Boolean).map(Number);
  const data = new Float32Array(buf.buffer.slice(buf.byteOffset + 10 + headerLen, buf.byteOffset + buf.length));
  return {shape, data};
}
const {shape, data} = loadNpy(npyPath);
const [N, , D] = shape as [number, number, number];
// CLS de DINOv2-S, como en la app; el evaluador de AXIOM 3.0 indica otra dimensión con AXIOM_DIM.
const DIM = Number(process.env['AXIOM_DIM'] ?? 384);
const vec = (i: number, flip: 0 | 1) => data.slice((i * 2 + flip) * D, (i * 2 + flip) * D + DIM);
const names: string[] = JSON.parse(readFileSync(namesPath, 'utf8'));
const meta = names.map(n => { const [s, o] = n.split('/'); const so = Number(s!.slice(1)), oo = Number(o!.slice(1)); return {s: so, o: oo, cat: Math.floor((oo - 1) / 5), inst: (oo - 1) % 5}; });
if (meta.length !== N) throw new Error('names/npy no coinciden');

const TEACH = [1], STREAM = [2, 4, 5, 6, 8, 9], TEST = phase === 'final' ? [10, 11] : [3, 7];
const SEEDS = phase === 'final' ? [0, 1, 2, 3, 4] : [100, 101];

interface Task {name: string; known: (i: number) => string | null; teach: (i: number) => boolean; stream: (i: number) => boolean; final: (i: number) => boolean; center: (i: number) => boolean; probe: (i: number) => boolean}
const knownCats = [0, 1, 2, 3, 4, 8, 9];
const tasks: Task[] = [
  {name: 'objeto',
    known: i => meta[i]!.inst <= 1 ? 'o' + meta[i]!.o : null,
    teach: i => meta[i]!.inst <= 1 && TEACH.includes(meta[i]!.s),
    stream: i => meta[i]!.inst <= 2 && STREAM.includes(meta[i]!.s),
    final: i => (meta[i]!.inst <= 1 || meta[i]!.inst === 4) && TEST.includes(meta[i]!.s),
    center: i => meta[i]!.inst === 3 && [8, 9, 11].includes(meta[i]!.s),
    probe: i => meta[i]!.inst === 3 && meta[i]!.s === 2},
  {name: 'categoria',
    known: i => knownCats.includes(meta[i]!.cat) ? 'c' + meta[i]!.cat : null,
    teach: i => knownCats.includes(meta[i]!.cat) && meta[i]!.inst === 0 && TEACH.includes(meta[i]!.s),
    stream: i => (knownCats.includes(meta[i]!.cat) || meta[i]!.cat === 6) && meta[i]!.inst >= 1 && meta[i]!.inst <= 2 && STREAM.includes(meta[i]!.s)
      || meta[i]!.cat === 6 && meta[i]!.inst === 0 && STREAM.includes(meta[i]!.s),
    final: i => ((knownCats.includes(meta[i]!.cat) || meta[i]!.cat === 6) && meta[i]!.inst >= 3 || meta[i]!.cat === 7) && TEST.includes(meta[i]!.s),
    center: i => meta[i]!.cat === 5 && [8, 9, 11].includes(meta[i]!.s),
    probe: i => meta[i]!.cat === 5 && meta[i]!.s === 2}
];

function rng(seed: number) { let x = (seed * 2654435761) >>> 0 || 1; return () => { x ^= x << 13; x ^= x >>> 17; x ^= x << 5; return (x >>> 0) / 4294967296; }; }
function pick<T>(list: T[], k: number, r: () => number) { const a = [...list]; for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [a[i], a[j]] = [a[j]!, a[i]!]; } return a.slice(0, k); }

type Strategy = 'congelado' | 'todo' | 'informativo' | 'aleatorio-igual' | 'activo' | 'informativo+mejora' | 'dañina+vigilancia';
const allStrategies: Strategy[] = ['congelado', 'todo', 'informativo', 'aleatorio-igual', 'activo', 'informativo+mejora', 'dañina+vigilancia'];
// Un subconjunto opcional (separado por comas). «aleatorio-igual» necesita «informativo» antes.
const strategies = only ? allStrategies.filter(s => only.split(',').includes(s)) : allStrategies;

const indices = Array.from({length: N}, (_, i) => i);
const out: Record<string, unknown> = {protocol: only ? '2.1' : '2.0', strategies, phase, teachSessions: TEACH, streamSessions: STREAM, testSessions: TEST, seeds: SEEDS, results: {}};

for (const task of tasks) {
  const centerVecs = indices.filter(task.center).map(i => vec(i, 0));
  const probes = indices.filter(task.probe).map(i => vec(i, 0));
  const finalIdx = indices.filter(task.final);
  const res: Record<string, unknown[]> = {};
  for (const seed of SEEDS) {
    const r = rng(seed);
    // Enseñanza inicial: pocas vistas (3) por concepto, como haría un usuario con prisa.
    const byConcept = new Map<string, number[]>();
    for (const i of indices.filter(task.teach)) { const c = task.known(i)!; byConcept.set(c, [...(byConcept.get(c) ?? []), i]); }
    const teachIdx = [...byConcept.values()].flatMap(list => pick(list, 3, r));
    // Uso diario: 4 fotogramas por objeto y sesión, en orden aleatorio.
    const days = STREAM.map(s => { const objs = new Map<number, number[]>(); for (const i of indices.filter(i => task.stream(i) && meta[i]!.s === s)) objs.set(meta[i]!.o, [...(objs.get(meta[i]!.o) ?? []), i]); return pick([...objs.values()].flatMap(l => pick(l, 4, r)), 1e9, r); });
    let informativeAdds: number[] = [];
    for (const strategy of strategies) {
      const r2 = rng(seed * 31 + 7);
      let clock = 1;
      const samples: Sample[] = [];
      // El tipo de concepto decide la aceptación por defecto: «objeto» → instance, «categoria» → category.
      const kind = task.name === 'objeto' ? 'instance' as const : 'category' as const;
      const add = (i: number, conceptId: string, group: string, negative = false) => {
        samples.push({vector: vec(i, 0), conceptId, group, at: clock, kind, ...(negative ? {negative: true} : {})});
        if (!negative) samples.push({vector: vec(i, 1), conceptId, group, at: clock, kind, aug: true});
      };
      for (const i of teachIdx) add(i, task.known(i)!, 'teach-s1');
      let config: EngineConfig = {...defaultConfig};
      let previous: {config: EngineConfig; since: number} | null = null;
      const experiences: Experience[] = [];
      const log: {day: number; known: number; unknownRej: number; balanced: number; stored: number; questions: number; abstainKnown: number; event?: string}[] = [];
      const finalEval = () => {
        const model = train(samples, centerVecs, config);
        let k = 0, kok = 0, u = 0, uok = 0;
        for (const i of finalIdx) { const t = task.known(i); const d = classify(model, vec(i, 0)).conceptId; if (t) { k++; kok += +(d === t); } else { u++; uok += +(d === null); } }
        return {known: kok / k, unknownRej: uok / u, balanced: (kok / k + uok / u) / 2};
      };
      log.push({day: 0, ...finalEval(), stored: samples.length, questions: 0, abstainKnown: 0});
      let questions = 0;
      for (const [d, day] of days.entries()) {
        const group = 'use-s' + STREAM[d];
        let abstain = 0, knownSeen = 0, addsToday = 0;
        const dayItems: {i: number; truth: string | null; claimed: string | null}[] = [];
        let event: string | undefined;
        if (strategy === 'dañina+vigilancia' && d === 2) { previous = {config, since: clock}; config = {...config, accept: {category: 0.9, instance: 0.9}, negativeMargin: 0.05}; event = 'actualización dañina forzada'; }
        let model = train(samples, centerVecs, config);
        for (const i of day) {
          clock++;
          const truth = task.known(i);
          const decision = classify(model, vec(i, 0));
          if (truth) { knownSeen++; if (decision.conceptId === null) abstain++; }
          if (strategy === 'congelado') continue;
          // El usuario responde lo que ve. En «activo» AXIOM solo pregunta cuando duda (o se equivoca a la vista).
          const uncertain = decision.conceptId ? decision.score - decision.threshold < 0.1 || decision.margin < 0.06 : decision.score > decision.threshold - 0.1;
          const visibleError = decision.conceptId !== null && decision.conceptId !== truth;
          // Además de dudar, comprueba al azar el 15 % de sus afirmaciones seguras: sin eso solo aprende positivos y
          // acaba aceptando desconocidos (visto en desarrollo).
          if (strategy === 'activo' && !uncertain && !(visibleError && r2() < 0.5) && !(decision.conceptId && r2() < 0.15)) continue;
          questions++;
          const verdict: Verdict = decision.conceptId ? (decision.conceptId === truth ? 'correct' : truth ? 'corrected' : 'wrong') : (truth ? 'corrected' : 'unknown-ok');
          experiences.push({vector: vec(i, 0), truth, group, at: clock});
          if (strategy === 'todo') {
            if (truth) add(i, truth, group);
            if (decision.conceptId && decision.conceptId !== truth) add(i, decision.conceptId, group, true);
            model = train(samples, centerVecs, config); continue;
          }
          if (strategy === 'aleatorio-igual') { dayItems.push({i, truth, claimed: decision.conceptId}); continue; }
          const ctx: FeedbackContext = {
            views: (c, neg) => samples.filter(s => s.conceptId === c && Boolean(s.negative) === neg && !s.aug).map(s => s.vector),
            parentOf: () => null,
            concepts: () => [...new Set(samples.filter(s => !s.negative).map(s => s.conceptId))]
          };
          const plan = planFeedback(vec(i, 0), decision, verdict, truth, ctx);
          for (const a of plan.learn) { add(i, a.conceptId, group, a.negative); addsToday++; }
          if (plan.learn.length) model = train(samples, centerVecs, config);
        }
        if (strategy === 'informativo') informativeAdds[d] = addsToday;
        if (strategy === 'aleatorio-igual') {
          // Mismo número de ejemplos que «informativo» ese día, elegidos al azar entre las respuestas.
          for (const it of pick(dayItems, informativeAdds[d] ?? 0, r2)) {
            if (it.truth) add(it.i, it.truth, group);
            else if (it.claimed) add(it.i, it.claimed, group, true);
          }
        }
        // Mejora controlada al final del día (en la app: en reposo, tras nuevas experiencias).
        if (strategy === 'informativo+mejora' || strategy === 'dañina+vigilancia') {
          const data = {samples, experiences, background: centerVecs, unknowns: probes};
          if (previous) {
            const m = monitor(config, previous.config, data, previous.since);
            if (m.rollback) { config = previous.config; event = (event ? event + '; ' : '') + `vuelta atrás (${m.items} pruebas: ${m.current.toFixed(2)} frente a ${m.previous.toFixed(2)})`; previous = null; }
          }
          if (!previous || strategy === 'informativo+mejora') {
            const {next, attempt} = improve(config, data, clock);
            if (next) { previous = {config, since: clock}; config = next; event = (event ? event + '; ' : '') + 'adoptada: ' + attempt.candidates[attempt.chosen!]!.reason + ` (selección ${attempt.baseline.select.toFixed(3)}→${attempt.candidates[attempt.chosen!]!.select.toFixed(3)}; auditoría ${attempt.baseline.audit?.toFixed(3) ?? '—'}→${attempt.audit?.toFixed(3) ?? '—'})`; }
            else if (attempt.candidates.length) event = (event ? event + '; ' : '') + `${attempt.candidates.length} candidatos rechazados`;
          }
        }
        log.push({day: d + 1, ...finalEval(), stored: samples.length, questions, abstainKnown: knownSeen ? abstain / knownSeen : 0, ...(event ? {event} : {})});
      }
      (res[strategy] ??= []).push({seed, config, log});
      const last = log.at(-1)!;
      console.log(task.name, seed, strategy.padEnd(18), 'día0', log[0]!.balanced.toFixed(3), '→ final', last.balanced.toFixed(3), `(conocidos ${last.known.toFixed(3)}, rechazo ${last.unknownRej.toFixed(3)}) muestras ${last.stored} preguntas ${last.questions}`);
      for (const l of log) if (l.event) console.log('   día', l.day, l.event);
    }
  }
  (out['results'] as Record<string, unknown>)[task.name] = res;
}
writeFileSync(outPath, JSON.stringify(out, null, 1));
