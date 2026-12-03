// ¿Decidir con varios fotogramas seguidos del mismo objeto mejora el reconocimiento frente a un único fotograma?
// Tarea «objeto» del protocolo 2.0 (enseñar 3 vistas de la sesión 1; prueba en las sesiones de desarrollo 3 y 7;
// desconocidos: instancia 4). Estrategias: un fotograma; media de los vectores de k fotogramas; voto de k decisiones.
// Uso: node --experimental-strip-types experiments/core50_temporal.ts <emb.npy> <names.json> [dev|final]
import {readFileSync} from 'node:fs';
import {train, classify, defaultConfig, type Sample} from '../src/learning/engine.ts';
import {normalize} from '../src/learning/vec.ts';

const [npy, namesPath, phase = 'dev'] = process.argv.slice(2) as [string, string, string?];
const buf = readFileSync(npy); const hl = buf.readUInt16LE(8);
const shape = buf.subarray(10, 10 + hl).toString('latin1').match(/'shape': \(([^)]*)\)/)![1]!.split(',').map(s => s.trim()).filter(Boolean).map(Number);
const data = new Float32Array(buf.buffer.slice(buf.byteOffset + 10 + hl, buf.byteOffset + buf.length));
const D = shape[2]!, DIM = Math.min(384, D);
const vec = (i: number, f = 0) => data.slice((i * 2 + f) * D, (i * 2 + f) * D + DIM);
const meta = (JSON.parse(readFileSync(namesPath, 'utf8')) as string[]).map(n => { const [s, o] = n.split('/'); const oo = Number(o!.slice(1)); return {s: Number(s!.slice(1)), o: oo, inst: (oo - 1) % 5}; });
const TEST = phase === 'final' ? [10, 11] : [3, 7];
const idx = meta.map((_, i) => i);
let x = 12345; const rnd = () => { x ^= x << 13; x ^= x >>> 17; x ^= x << 5; return (x >>> 0) / 4294967296; };
const center = idx.filter(i => meta[i]!.inst === 3 && [8, 9, 11].includes(meta[i]!.s)).map(i => vec(i));
const results: Record<string, number[]> = {};
for (let seed = 0; seed < 5; seed++) {
  const samples: Sample[] = [];
  const byObj = new Map<number, number[]>();
  for (const i of idx.filter(i => meta[i]!.s === 1 && meta[i]!.inst <= 1)) byObj.set(meta[i]!.o, [...(byObj.get(meta[i]!.o) ?? []), i]);
  for (const [o, list] of byObj) for (const i of list.sort(() => rnd() - 0.5).slice(0, 3)) {
    samples.push({vector: vec(i), conceptId: 'o' + o, group: 's1', kind: 'instance'}, {vector: vec(i, 1), conceptId: 'o' + o, group: 's1', kind: 'instance', aug: true});
  }
  const model = train(samples, center, defaultConfig);
  for (const k of [1, 3, 5]) for (const mode of k === 1 ? ['uno'] : ['media', 'voto']) {
    let kok = 0, kn = 0, uok = 0, un = 0;
    const groups = new Map<string, number[]>();
    for (const i of idx.filter(i => TEST.includes(meta[i]!.s) && (meta[i]!.inst <= 1 || meta[i]!.inst === 4))) groups.set(meta[i]!.s + '-' + meta[i]!.o, [...(groups.get(meta[i]!.s + '-' + meta[i]!.o) ?? []), i]);
    for (const list of groups.values()) {
      // Ventanas de k fotogramas consecutivos (los de CORe50 están ordenados en el tiempo).
      for (let a = 0; a + k <= list.length; a += k) {
        const win = list.slice(a, a + k);
        let decision: string | null;
        if (mode === 'media' || mode === 'uno') {
          const m = new Float32Array(DIM); for (const i of win) { const v = normalize(vec(i)); for (let d = 0; d < DIM; d++) m[d]! += v[d]!; }
          decision = classify(model, m).conceptId;
        } else {
          const votes = new Map<string | null, number>(); for (const i of win) { const c = classify(model, vec(i)).conceptId; votes.set(c, (votes.get(c) ?? 0) + 1); }
          decision = [...votes].sort((p, q) => q[1] - p[1])[0]![0];
        }
        const truth = meta[win[0]!]!.inst <= 1 ? 'o' + meta[win[0]!]!.o : null;
        if (truth) { kn++; kok += +(decision === truth); } else { un++; uok += +(decision === null); }
      }
    }
    (results[mode + '-' + k] ??= []).push((kok / kn + uok / un) / 2, kok / kn, uok / un);
  }
}
for (const [key, v] of Object.entries(results)) {
  const pick = (o: number) => v.filter((_, i) => i % 3 === o);
  const mean = (a: number[]) => a.reduce((s, x) => s + x, 0) / a.length;
  console.log(key.padEnd(8), 'equilibrada', mean(pick(0)).toFixed(3), 'conocidos', mean(pick(1)).toFixed(3), 'rechazo', mean(pick(2)).toFixed(3));
}
