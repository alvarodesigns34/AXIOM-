// Conector de fuentes externas (CSV/hojas de cálculo y sensores) y correlación cruzada con sesiones de AXIOM.
import type {DataSourceRecord, SessionRecord} from './types.ts';
import {analyzeRamp, analyzePendulum} from '../lab/physics.ts';

/** Parsea CSV o TSV (soporta coma, punto y coma y comillas) infiriendo números automáticamente. */
export function parseCsv(text: string): {columns: string[]; rows: Record<string, string | number>[]} {
  const lines = text.replace(/\r\n/g, '\n').split('\n').map(l => l.trim()).filter(Boolean);
  if (lines.length < 2) return {columns: [], rows: []};
  const header = lines[0]!;
  const sep = (header.match(/;/g)?.length ?? 0) > (header.match(/,/g)?.length ?? 0) ? ';' : header.includes('\t') ? '\t' : ',';
  const split = (line: string) => {
    const out: string[] = [];
    let cur = '', inQ = false;
    for (let i = 0; i < line.length; i++) {
      const ch = line[i]!;
      if (ch === '"') { inQ = !inQ; continue; }
      if (ch === sep && !inQ) { out.push(cur.trim()); cur = ''; } else cur += ch;
    }
    out.push(cur.trim());
    return out;
  };
  const columns = split(header).map((c, i) => c || `col_${i + 1}`);
  const rows = lines.slice(1).map(line => {
    const vals = split(line);
    const row: Record<string, string | number> = {};
    columns.forEach((col, i) => {
      const raw = vals[i] ?? '';
      const numStr = sep === ';' ? raw.replace(',', '.') : raw;
      const num = numStr !== '' && !Number.isNaN(Number(numStr)) ? Number(numStr) : null;
      row[col] = num !== null ? num : raw;
    });
    return row;
  });
  return {columns, rows};
}

export interface CorrelationFinding {
  sourceName: string;
  column: string;
  metric: string;
  n: number;
  r: number;
  slope: number;
  intercept: number;
  strength: 'fuerte' | 'moderada' | 'débil';
  summary: string;
}

/** Correlación de Pearson y recta de regresión lineal y = intercept + slope·x. */
export function pearson(xs: number[], ys: number[]): {r: number; slope: number; intercept: number} | null {
  const n = Math.min(xs.length, ys.length);
  if (n < 3) return null;
  const mx = xs.reduce((a, b) => a + b, 0) / n;
  const my = ys.reduce((a, b) => a + b, 0) / n;
  let sxx = 0, syy = 0, sxy = 0;
  for (let i = 0; i < n; i++) {
    const dx = xs[i]! - mx, dy = ys[i]! - my;
    sxx += dx * dx; syy += dy * dy; sxy += dx * dy;
  }
  if (sxx < 1e-12 || syy < 1e-12) return null;
  const r = sxy / Math.sqrt(sxx * syy);
  const slope = sxy / sxx;
  return {r, slope, intercept: my - slope * mx};
}

/** Extrae la métrica numérica principal de una sesión (velocidad, período o recuento). */
export function sessionPrimaryMetric(session: SessionRecord): {name: string; value: number; unit: string} | null {
  for (const tr of session.trajectories) {
    const p = tr.pendulum ?? (session.mode === 'pendulum' ? analyzePendulum(tr.points) : undefined);
    if (p?.valid) return {name: 'período', value: p.periodZeroCross, unit: 's'};
    const r = tr.ramp ?? analyzeRamp(tr.points);
    if (r.valid) return {name: 'velocidad', value: r.speedOls, unit: r.unit === 'm' ? 'm/s' : 'u/s'};
  }
  return session.summary.eventCount > 0 ? {name: 'eventos', value: session.summary.eventCount, unit: 'uds'} : null;
}

/** Cruza columnas numéricas de fuentes CSV con sesiones (por título/id/escena o por orden cronológico) y detecta correlaciones. */
export function correlateSourcesWithSessions(sources: DataSourceRecord[], sessions: SessionRecord[]): CorrelationFinding[] {
  const ordered = [...sessions].filter(s => !s.deleted).sort((a, b) => a.startedAt - b.startedAt);
  const findings: CorrelationFinding[] = [];
  for (const src of sources.filter(s => !s.deleted)) {
    const scoped = src.linkedSceneTag ? ordered.filter(s => s.sceneTag === src.linkedSceneTag) : ordered;
    if (scoped.length < 3) continue;
    const numericCols = src.columns.filter(col => src.rows.filter(r => typeof r[col] === 'number').length >= 3);
    for (const col of numericCols) {
      const xs: number[] = [];
      const ys: number[] = [];
      let metricName = '';
      let metricUnit = '';
      // Emparejar por columna 'sesion'/'session'/'titulo' si existe; si no, por orden cronológico.
      const keyCol = src.columns.find(c => /^(sesion|sesión|session|titulo|título|ensayo)$/i.test(c));
      for (let i = 0; i < src.rows.length; i++) {
        const row = src.rows[i]!;
        const xVal = row[col];
        if (typeof xVal !== 'number') continue;
        const match = keyCol
          ? scoped.find(s => s.title.toLowerCase().includes(String(row[keyCol]).toLowerCase()) || s.id === String(row[keyCol]))
          : scoped[i];
        if (!match) continue;
        const m = sessionPrimaryMetric(match);
        if (!m) continue;
        if (!metricName) { metricName = m.name; metricUnit = m.unit; }
        if (m.name !== metricName) continue;
        xs.push(xVal);
        ys.push(m.value);
      }
      const stat = pearson(xs, ys);
      if (!stat) continue;
      const absR = Math.abs(stat.r);
      const strength = absR >= 0.75 ? 'fuerte' : absR >= 0.45 ? 'moderada' : 'débil';
      if (absR >= 0.45) {
        findings.push({
          sourceName: src.name, column: col, metric: metricName, n: xs.length,
          r: stat.r, slope: stat.slope, intercept: stat.intercept, strength,
          summary: `Correlación ${strength} (r = ${stat.r.toFixed(2)}, n = ${xs.length}) entre «${col}» (${src.name}) y ${metricName} (${metricUnit}): pendiente ${stat.slope >= 0 ? '+' : ''}${stat.slope.toFixed(3)}.`,
        });
      }
    }
  }
  return findings.sort((a, b) => Math.abs(b.r) - Math.abs(a.r));
}
