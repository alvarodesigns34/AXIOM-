/**
 * Formato numérico en español para texto que lee una persona (coma decimal).
 * Los datos que viajan a Mistral, las coordenadas SVG y los estilos CSS conservan el punto.
 */

/** Cifra con `d` decimales y coma decimal: num(1.25, 1) → «1,3». */
export const num = (v: number, d: number) => v.toFixed(d).replace('.', ',');

/**
 * Cambia el punto decimal por coma en un texto ya compuesto. Respeta versiones y fechas con varios
 * puntos («1.1.0», «10.12.2026»), que no son cifras decimales.
 */
export const deci = (text: string) => text.replace(/(?<![\d.])(\d+)\.(\d+)(?![.\d])/g, '$1,$2');
