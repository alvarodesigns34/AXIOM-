/**
 * Análisis progresivo durante la grabación (capa local, 0 USD).
 *
 * Mientras se graba, AXIOM acumula lo que ve el motor local en muestras espaciadas (conceptos del foco, movimiento de la
 * cámara) y las consolida en observaciones PROVISIONALES con su intervalo de tiempo y su apoyo (cuántas muestras las
 * sostienen). No hay identificación de personas ni seguimiento individual: solo conceptos agregados por intervalo.
 * El informe final (local o con Mistral) las confirma o las descarta; aquí nunca se declaran confirmadas.
 */

/** `mistral`: lectura contextual opcional durante la grabación (también provisional). */
export type ProvisionalKind = 'concepto' | 'camara' | 'mistral';

export interface ProvisionalObservation {
  kind: ProvisionalKind;
  /** Texto en español, ya legible («Se ve una mesa»). */
  text: string;
  /** Clave estable (concepto o dirección) para fusionar muestras. */
  key: string;
  startSec: number;
  endSec: number;
  /** Muestras que la sostienen y muestras tomadas mientras estuvo vigente. */
  support: number;
  samples: number;
  /** Probabilidad media del concepto (solo `concepto`). */
  meanP?: number;
  /** Confianza declarada por Mistral (solo `mistral`). */
  confidence?: 'baja' | 'media' | 'alta';
  status: 'provisional';
}

export interface ConceptSample {name: string; p: number}

/** Una observación nace cuando la sostienen al menos `MIN_SUPPORT` muestras. */
export const MIN_SUPPORT = 2;
/** Si un concepto deja de verse durante más de este hueco, la siguiente aparición abre otro intervalo. */
export const GAP_SEC = 12;
/** Probabilidad mínima para contar una muestra de concepto. */
export const MIN_P = 0.5;

interface Open {obs: ProvisionalObservation; lastSeen: number; sumP: number}

export class ProvisionalLedger {
  private open = new Map<string, Open>();
  private closed: ProvisionalObservation[] = [];
  private sampleCount = 0;

  /** Registra una muestra de conceptos (sin repetidos) tomada en `sec`. */
  addConcepts(sec: number, concepts: ConceptSample[]) {
    this.sampleCount++;
    const seen = new Set<string>();
    for (const c of concepts) {
      if (!c.name || c.p < MIN_P || seen.has(c.name)) continue;
      seen.add(c.name);
      this.touch(`c:${c.name}`, sec, 'concepto', `Se ve: ${c.name}`, c.p);
    }
    this.expire(sec);
  }

  /** Registra que la cámara se movió en `sec` con la dirección dada («paneo a la derecha»). */
  addCamera(sec: number, direction: string) {
    if (!direction) return;
    this.touch(`m:${direction}`, sec, 'camara', `Cámara: ${direction}`);
    this.expire(sec);
  }

  private touch(key: string, sec: number, kind: ProvisionalKind, text: string, p?: number) {
    const cur = this.open.get(key);
    if (cur && sec - cur.lastSeen <= GAP_SEC) {
      cur.obs.endSec = sec;
      cur.obs.support++;
      cur.lastSeen = sec;
      if (p != null) { cur.sumP += p; cur.obs.meanP = cur.sumP / cur.obs.support; }
      return;
    }
    if (cur) this.close(key, cur);
    this.open.set(key, {
      obs: {kind, key, text, startSec: sec, endSec: sec, support: 1, samples: 0, meanP: p, status: 'provisional'},
      lastSeen: sec,
      sumP: p ?? 0,
    });
  }

  private expire(sec: number) {
    for (const [key, cur] of this.open) if (sec - cur.lastSeen > GAP_SEC) this.close(key, cur);
  }

  private close(key: string, cur: Open) {
    this.open.delete(key);
    if (cur.obs.support >= MIN_SUPPORT) this.closed.push({...cur.obs});
  }

  /** Observaciones consolidadas hasta ahora (abiertas y cerradas), por orden de inicio. */
  observations(): ProvisionalObservation[] {
    const live = [...this.open.values()].filter(o => o.obs.support >= MIN_SUPPORT).map(o => ({...o.obs}));
    return [...this.closed, ...live].sort((a, b) => a.startSec - b.startSec || b.support - a.support);
  }

  /** Lo vigente ahora mismo, de más a menos apoyado: para el visor. */
  current(limit = 3): ProvisionalObservation[] {
    return [...this.open.values()]
      .filter(o => o.obs.support >= MIN_SUPPORT)
      .map(o => ({...o.obs}))
      .sort((a, b) => b.support - a.support || (b.meanP ?? 0) - (a.meanP ?? 0))
      .slice(0, limit);
  }

  get totalSamples() { return this.sampleCount; }
}
