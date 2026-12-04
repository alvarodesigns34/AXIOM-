// Medida experimental del laboratorio con el motor físico (fabrica/motor, P-M1b), integrada en P-I1.
// Condiciones: coordinacion/solicitudes/claude-20261204-auditoria-pm1b.md.
// - La σ de las esquinas se mide a partir de toques repetidos; 2,5 px por toque es solo el suelo.
// - Si los toques de una misma esquina son poco consistentes, se pide repetir la calibración.
// - Regla de presentación prerregistrada en P-M1b: la cifra sale con su IC95 solo si el semiancho es ≤ 25 %.
// - El movimiento detectado es una hipótesis.
// Nivel de evidencia: probado con datos sintéticos. No está validado en el dispositivo.
import {calibrar, coordenadas, magnitud, type Calibracion} from '../../fabrica/motor/geometria.ts';
import {analizarObservaciones} from '../../fabrica/motor/ruido.ts';

/** Suelo de la desviación típica de un toque (px de la imagen analizada). */
export const SUELO_TOQUE_PX = 2.5;
/** Dispersión máxima admitida entre toques de una misma esquina (px por eje); por encima, se pide repetir. */
export const MAX_DISPERSION_PX = 3;

export interface PuntoPx {x: number; y: number}

export type Calibrado =
  | {ok: true; cal: Calibracion; dispersion: number; sigmaToque: number}
  | {ok: false; motivo: string};

/**
 * Calibra con al menos dos toques por esquina, en orden: superior izquierda, superior derecha, inferior derecha e
 * inferior izquierda.
 */
export function calibrarConToques(esquinas: PuntoPx[][], ancho: number, alto: number): Calibrado {
  if (esquinas.length !== 4 || esquinas.some(e => e.length < 2)) return {ok: false, motivo: 'Hacen falta al menos dos toques por esquina.'};
  if (![ancho, alto].every(v => Number.isFinite(v) && v > 0)) return {ok: false, motivo: 'Medidas del rectángulo no válidas.'};
  const medias = esquinas.map(e => ({x: e.reduce((s, p) => s + p.x, 0) / e.length, y: e.reduce((s, p) => s + p.y, 0) / e.length}));
  const gl = 2 * esquinas.reduce((s, e) => s + e.length - 1, 0);
  const suma = esquinas.reduce((s, e, i) => s + e.reduce((a, p) => a + (p.x - medias[i]!.x) ** 2 + (p.y - medias[i]!.y) ** 2, 0), 0);
  const dispersion = Math.sqrt(suma / gl);
  if (dispersion > MAX_DISPERSION_PX)
    return {ok: false, motivo: 'Los toques de una misma esquina no coinciden (' + dispersion.toFixed(1) + ' px). Amplía la imagen y vuelve a marcar.'};
  // Con pocos toques, la dispersión estimada es ruidosa: se usa su cota superior al 90 % (χ² con gl grados de
  // libertad, aproximación de Wilson-Hilferty) para no infravalorar el error real del dedo.
  const z = -1.2815515655446004, a = 2 / (9 * gl);
  const cota = dispersion * Math.sqrt(1 / Math.max(1e-6, (1 - a + z * Math.sqrt(a)) ** 3));
  const sigmaToque = Math.max(SUELO_TOQUE_PX, cota);
  const plano = [[0, 0], [ancho, 0], [ancho, alto], [0, alto]] as const;
  const r = calibrar(medias.map((m, i) => ({
    imagen: coordenadas(m.x, m.y, 'px'), plano: coordenadas(plano[i]![0], plano[i]![1], 'm'),
    sigma: magnitud(sigmaToque / Math.sqrt(esquinas[i]!.length), 'px'),
  })));
  return r.ok ? {ok: true, cal: r.valor, dispersion, sigmaToque} : {ok: false, motivo: 'No se pudo calibrar: ' + r.motivo};
}

const HIPOTESIS: Record<string, string> = {reposo: 'en reposo', mru: 'velocidad constante', mrua: 'aceleración constante'};

export type Medida =
  | {tipo: 'cifra'; valor: number; ic95: [number, number]; hipotesis: string; ruidoPx: number | null}
  | {tipo: 'poco_precisa'; hipotesis: string; ruidoPx: number | null}
  | {tipo: 'falta_escala'}
  | {tipo: 'invalida'; motivo: string};

/** Observaciones en px de la imagen analizada y en segundos. El plano es horizontal: sin modelos de gravedad. */
export function medir(cal: Calibracion | null, obs: {t: number; x: number; y: number}[], fps?: number): Medida {
  if (!cal) return {tipo: 'falta_escala'};
  const r = analizarObservaciones(cal, obs.map(o => ({t: magnitud(o.t, 's'), imagen: coordenadas(o.x, o.y, 'px')})),
    fps ? {planoVertical: false, fps} : {planoVertical: false});
  if (!r.ok) return r.motivo === 'sin_escala' ? {tipo: 'falta_escala'} : {tipo: 'invalida', motivo: r.motivo};
  const sel = r.valor.seleccion;
  const hipotesis = sel.ok ? HIPOTESIS[sel.valor] ?? sel.valor : 'ambiguo';
  const ruidoPx: number | null = r.valor.ruido.pixel;
  const p = r.valor.presentacion;
  if (p.mostrar) return {tipo: 'cifra', valor: p.medida.valor, ic95: [p.medida.ic95[0], p.medida.ic95[1]], hipotesis, ruidoPx};
  return p.motivo === 'sin_escala' ? {tipo: 'falta_escala'} : {tipo: 'poco_precisa', hipotesis, ruidoPx};
}
