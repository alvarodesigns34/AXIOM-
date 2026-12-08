// Verificador local de respuestas de IA (0 USD): contrasta cada cifra que afirma Mistral con las cifras que
// realmente produjeron las herramientas deterministas y el resumen de datos que se le enviaron.
// Objetivo: que AXIOM nunca presente como hecho un número inventado. Puro y sin DOM: se prueba en Node.

export interface NumberAudit {
  /** Cifras de la respuesta respaldadas por los datos locales. */
  supported: string[];
  /** Cifras de la respuesta que no aparecen en ningún dato local (posible invención o error de cálculo). */
  unsupported: string[];
}

export interface VerificationReport extends NumberAudit {
  citationsVerified: number;
  citationsDiscarded: number;
  /** 0–1: proporción ponderada de cifras y citas comprobadas. */
  score: number;
  /** Resumen legible para la interfaz. */
  label: string;
}

const NUMBER_RE = /(?<![\p{L}\d])[-−]?\d+(?:[.,]\d+)?(?:\s?%)?(?![\p{L}\d])/gu;

/** Extrae las cifras de un texto en español (admite coma decimal y porcentajes). */
export function extractNumbers(text: string): {raw: string; value: number; percent: boolean}[] {
  const out: {raw: string; value: number; percent: boolean}[] = [];
  for (const m of text.matchAll(NUMBER_RE)) {
    const raw = m[0].trim();
    const percent = raw.endsWith('%');
    const value = Number(raw.replace('%', '').replace('−', '-').replace(',', '.').trim());
    if (Number.isFinite(value)) out.push({raw, value, percent});
  }
  return out;
}

/** Recoge todas las cifras presentes en datos arbitrarios (objetos, listas, textos). */
export function collectKnownNumbers(...sources: unknown[]): number[] {
  const found: number[] = [];
  const visit = (v: unknown, depth: number) => {
    if (depth > 8 || v === null || v === undefined) return;
    if (typeof v === 'number') { if (Number.isFinite(v)) found.push(v); return; }
    if (typeof v === 'string') { for (const n of extractNumbers(v)) found.push(n.value); return; }
    if (Array.isArray(v)) { for (const x of v.slice(0, 400)) visit(x, depth + 1); return; }
    if (typeof v === 'object') for (const x of Object.values(v as Record<string, unknown>)) visit(x, depth + 1);
  };
  for (const s of sources) visit(s, 0);
  return found;
}

/** ¿La cifra afirmada coincide con alguna conocida (redondeo, porcentaje ↔ fracción, tolerancia relativa)? */
export function isSupported(value: number, percent: boolean, known: number[]): boolean {
  const close = (a: number, b: number) => Math.abs(a - b) <= Math.max(0.011, Math.abs(b) * 0.025);
  for (const k of known) {
    if (close(value, k)) return true;
    // Un porcentaje afirmado puede venir de una fracción en los datos (0,64 → 64 %), y viceversa solo si se dijo «%».
    if (percent && (close(value, k * 100) || close(value / 100, k))) return true;
  }
  return false;
}

/**
 * Audita las cifras de una respuesta. Se ignoran las triviales (enteros 0–10, que suelen ser recuentos de
 * pasos, listas o «2 sesiones») y las que ya estaban en la pregunta del usuario.
 */
export function auditNumbers(answerTexts: string[], known: number[], question = ''): NumberAudit {
  const fromQuestion = extractNumbers(question).map(n => n.value);
  const supported: string[] = [];
  const unsupported: string[] = [];
  const seen = new Set<string>();
  for (const text of answerTexts) {
    for (const n of extractNumbers(text)) {
      if (seen.has(n.raw)) continue;
      seen.add(n.raw);
      const trivial = Number.isInteger(n.value) && n.value >= 0 && n.value <= 10 && !n.percent;
      const year = Number.isInteger(n.value) && n.value >= 1900 && n.value <= 2100;
      if (trivial || year || fromQuestion.includes(n.value)) continue;
      (isSupported(n.value, n.percent, known) ? supported : unsupported).push(n.raw);
    }
  }
  return {supported, unsupported};
}

/** Informe final de verificabilidad (cifras + citas) para mostrarlo junto a la respuesta. */
export function buildVerificationReport(audit: NumberAudit, citationsVerified: number, citationsDiscarded: number): VerificationReport {
  const numTotal = audit.supported.length + audit.unsupported.length;
  const citTotal = citationsVerified + citationsDiscarded;
  const numScore = numTotal ? audit.supported.length / numTotal : 1;
  const citScore = citTotal ? citationsVerified / citTotal : 1;
  const score = Number((numScore * 0.6 + citScore * 0.4).toFixed(2));
  const parts: string[] = [];
  parts.push(numTotal ? `${audit.supported.length}/${numTotal} cifras comprobadas` : 'sin cifras que comprobar');
  parts.push(citTotal ? `${citationsVerified}/${citTotal} citas verificadas` : 'sin citas');
  if (audit.unsupported.length) parts.push(`sin respaldo: ${audit.unsupported.slice(0, 4).join(', ')}`);
  return {...audit, citationsVerified, citationsDiscarded, score, label: parts.join(' · ')};
}
