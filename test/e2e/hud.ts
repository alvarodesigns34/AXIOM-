// Auditor de HUD: recorre los elementos visibles de una pantalla y devuelve fallos geométricos concretos.
// Detecta lo que la comprobación de desbordamiento del documento no ve:
// - controles fuera de la pantalla o tapados por otra capa (centro ocluido);
// - scroll horizontal interno inesperado dentro de paneles, tarjetas o barras;
// - texto recortado sin puntos suspensivos;
// - controles táctiles por debajo de 24 × 24 px (WCAG 2.2 · 2.5.8) y, como aviso, por debajo de 44 px (Apple HIG).
import type {Page} from '@playwright/test';

export interface HudReport {screen: string; errors: string[]; warnings: string[]}

/** Contenedores donde el desplazamiento horizontal es intencionado. */
const SCROLL_X_ALLOWED = ['studio-mobile-nav', 'ontology-canvas-box', 'payload', 'ocr', 'table-scroll', 'mode-switch'];

export async function auditHud(page: Page, screen: string): Promise<HudReport> {
  // Espera las transiciones finitas (las animaciones infinitas, como el punto de grabación, nunca terminan).
  await page.evaluate(() => Promise.all(document.getAnimations()
    .filter(a => a.effect?.getTiming().iterations !== Infinity)
    .map(a => a.finished.catch(() => {}))));
  const result = await page.evaluate((allowed: string[]) => {
    const errors: string[] = [];
    const warnings: string[] = [];
    const vw = document.documentElement.clientWidth;
    const vh = document.documentElement.clientHeight;
    const name = (el: Element) => {
      const label = el.getAttribute('aria-label') || (el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 40);
      const cls = typeof el.className === 'string' ? el.className.split(' ').filter(Boolean).slice(0, 2).join('.') : '';
      return `${el.tagName.toLowerCase()}${cls ? '.' + cls : ''}«${label}»`;
    };
    const visible = (el: Element) => {
      const r = el.getBoundingClientRect();
      if (r.width <= 1 || r.height <= 1) return false;
      // El contenido de un <details> cerrado no se pinta aunque conserve caja.
      const closed = el.closest('details:not([open])');
      if (closed && !el.closest('summary')) return false;
      for (let n: Element | null = el; n; n = n.parentElement) {
        const cs = getComputedStyle(n);
        if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) return false;
        if (n.hasAttribute('hidden') || n.getAttribute('aria-hidden') === 'true' && n !== el) return false;
      }
      return true;
    };
    // Con un diálogo modal abierto, solo se audita su contenido (lo de detrás queda bajo el velo).
    const modal = [...document.querySelectorAll('[role="dialog"][aria-modal="true"]')].filter(visible).at(-1);
    const scope: ParentNode = modal ?? document;
    const clipRect = (el: Element) => {
      let rect = {left: 0, top: 0, right: vw, bottom: vh};
      for (let n = el.parentElement; n; n = n.parentElement) {
        const cs = getComputedStyle(n);
        if (/(auto|scroll|hidden|clip)/.test(cs.overflowX + cs.overflowY)) {
          const r = n.getBoundingClientRect();
          rect = {left: Math.max(rect.left, r.left), top: Math.max(rect.top, r.top), right: Math.min(rect.right, r.right), bottom: Math.min(rect.bottom, r.bottom)};
        }
      }
      return rect;
    };
    const inScrollX = (el: Element) => {
      for (let n = el.parentElement; n; n = n.parentElement) {
        const cs = getComputedStyle(n);
        if (/(auto|scroll)/.test(cs.overflowX) && n.scrollWidth > n.clientWidth + 1) return true;
      }
      return false;
    };

    // 1. Scroll horizontal interno inesperado.
    for (const el of scope.querySelectorAll('*')) {
      if (!visible(el)) continue;
      const cs = getComputedStyle(el);
      const cls = typeof el.className === 'string' ? el.className : '';
      if (/(auto|scroll)/.test(cs.overflowX) && el.scrollWidth > el.clientWidth + 1 && !allowed.some(a => cls.split(' ').includes(a)) && el.tagName !== 'PRE') {
        errors.push(`scroll horizontal interno en ${name(el)} (${el.scrollWidth} > ${el.clientWidth} px)`);
      }
    }

    // 2. Controles: fuera de pantalla, ocluidos y tamaño táctil.
    const controls = [...scope.querySelectorAll('button, a[href], input:not([type=hidden]), select, textarea, [role="button"], summary')]
      .filter(el => visible(el) && !(el as HTMLButtonElement).disabled && getComputedStyle(el).pointerEvents !== 'none');
    for (const el of controls) {
      const r = el.getBoundingClientRect();
      if (inScrollX(el)) continue;
      if (r.right > vw + 1 || r.left < -1) errors.push(`fuera de la pantalla en horizontal: ${name(el)} (${Math.round(r.left)}–${Math.round(r.right)} de ${vw})`);
      const clip = clipRect(el);
      const fullyShown = r.left >= clip.left - 1 && r.right <= clip.right + 1 && r.top >= clip.top - 1 && r.bottom <= clip.bottom + 1;
      if (fullyShown) {
        const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
        const hit = document.elementFromPoint(cx, cy);
        if (hit && hit !== el && !el.contains(hit) && !hit.contains(el)) {
          const hitStyle = getComputedStyle(hit);
          if (hitStyle.pointerEvents !== 'none') errors.push(`${name(el)} queda tapado por ${name(hit)}`);
        }
      }
      // Control aplastado: un contenedor que recorta (o desplaza) es más bajo que el propio control.
      for (let n = el.parentElement; n && n !== document.body; n = n.parentElement) {
        const ncs = getComputedStyle(n);
        if (/(auto|scroll|hidden|clip)/.test(ncs.overflowY) || /(auto|scroll|hidden|clip)/.test(ncs.overflowX)) {
          if (n.clientHeight + 1 < Math.min(r.height, 24)) errors.push(`${name(el)} recortado en vertical por ${name(n)} de ${n.clientHeight} px`);
          break;
        }
      }
      const type = (el as HTMLInputElement).type;
      const inline = el.tagName === 'A' && getComputedStyle(el).display === 'inline';
      if (!inline && type !== 'checkbox' && type !== 'radio' && type !== 'range') {
        if (r.width < 24 || r.height < 24) errors.push(`objetivo táctil de ${Math.round(r.width)}×${Math.round(r.height)} px: ${name(el)}`);
        else if (r.width < 44 && r.height < 44) warnings.push(`objetivo táctil de ${Math.round(r.width)}×${Math.round(r.height)} px: ${name(el)}`);
      }
    }

    // 3. Texto recortado sin puntos suspensivos y texto que se sale de su caja.
    for (const el of scope.querySelectorAll('h1, h2, h3, p, span, strong, small, label, button, li, dd, dt, summary')) {
      if (!visible(el) || el.children.length > 2) continue;
      const cs = getComputedStyle(el);
      if (el.scrollWidth > el.clientWidth + 1 && el.clientWidth > 0 && cs.display !== 'inline') {
        if (cs.textOverflow !== 'ellipsis' && /(hidden|clip)/.test(cs.overflowX)) errors.push(`texto recortado sin «…»: ${name(el)}`);
        else if (cs.overflowX === 'visible' && cs.whiteSpace.startsWith('nowrap') && !inScrollX(el)) {
          const r = el.getBoundingClientRect();
          const clip = clipRect(el);
          if (r.left + el.scrollWidth > clip.right + 1) errors.push(`texto que se sale de su caja: ${name(el)}`);
        }
      }
    }

    // 4. Desbordamiento del documento.
    const overflow = document.documentElement.scrollWidth - document.documentElement.clientWidth;
    if (overflow > 0) errors.push(`el documento desborda ${overflow} px en horizontal`);
    return {errors: [...new Set(errors)], warnings: [...new Set(warnings)]};
  }, SCROLL_X_ALLOWED);
  return {screen, ...result};
}
