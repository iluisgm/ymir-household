/* Builds an SVG <symbol> sprite from lucide's icon data, appended to the
   document once and referenced with <use href="#i-name">. Kept outside React
   so re-renders never touch it; if the lucide script has not loaded, the
   <use> refs simply resolve to nothing and the layout is unaffected. */

const CDN = 'https://unpkg.com/lucide@0.474.0/dist/umd/lucide.min.js';
const NS = 'http://www.w3.org/2000/svg';
const pascal = n => n.split('-').map(p => p.charAt(0).toUpperCase() + p.slice(1)).join('');

function loadLucide() {
  if (window.lucide) return Promise.resolve(window.lucide);
  if (!window.__lucideLoading) {
    window.__lucideLoading = new Promise(res => {
      const s = document.createElement('script');
      s.src = CDN;
      s.onload = () => res(window.lucide);
      s.onerror = () => res(null);
      document.head.appendChild(s);
    });
  }
  return window.__lucideLoading;
}

function node(spec) {
  const [tag, attrs, kids] = spec;
  const el = document.createElementNS(NS, tag);
  for (const k in attrs || {}) el.setAttribute(k, attrs[k]);
  (Array.isArray(kids) ? kids : []).forEach(k => el.appendChild(node(k)));
  return el;
}

/* lucide exposes each icon as a single IconNode: ['svg', attrs, children].
   Older/other shapes hand back a bare array of child specs. */
function childrenOf(data) {
  if (!Array.isArray(data)) return [];
  if (data[0] === 'svg') return Array.isArray(data[2]) ? data[2] : [];
  return data.filter(Array.isArray);
}

export async function buildSprite(names) {
  const lucide = await loadLucide();
  if (!lucide) return false;
  let sprite = document.getElementById('__icon-sprite');
  if (!sprite) {
    sprite = document.createElementNS(NS, 'svg');
    sprite.id = '__icon-sprite';
    sprite.setAttribute('aria-hidden', 'true');
    sprite.setAttribute('style', 'position:absolute;width:0;height:0;overflow:hidden');
    document.body.appendChild(sprite);
  }
  for (const name of new Set(names)) {
    if (document.getElementById('i-' + name)) continue;
    const data = lucide.icons?.[pascal(name)];
    if (!data) continue;
    const sym = document.createElementNS(NS, 'symbol');
    sym.id = 'i-' + name;
    sym.setAttribute('viewBox', '0 0 24 24');
    sym.setAttribute('fill', 'none');
    sym.setAttribute('stroke', 'currentColor');
    sym.setAttribute('stroke-width', '1.7');
    sym.setAttribute('stroke-linecap', 'round');
    sym.setAttribute('stroke-linejoin', 'round');
    childrenOf(data).forEach(spec => sym.appendChild(node(spec)));
    sprite.appendChild(sym);
  }
  return true;
}

const MAP = [
  [/renta/i, 'house'], [/internet/i, 'wifi'], [/tel[eé]fono/i, 'smartphone'],
  [/supermercado/i, 'shopping-cart'], [/u[ñn]as/i, 'sparkles'], [/mami/i, 'heart'],
  [/consulta|m[eé]dic/i, 'stethoscope'], [/delivery/i, 'bike'], [/servicios hogar/i, 'droplet'],
  [/compras loft|loft/i, 'sofa'], [/compras/i, 'shopping-bag'], [/pelo/i, 'scissors'],
  [/salidas/i, 'party-popper'], [/regalos/i, 'gift'], [/diving/i, 'waves'],
  [/suscripciones/i, 'tv'], [/uber/i, 'car'], [/combustible/i, 'fuel'],
  [/ropa|accesorios/i, 'shirt'], [/aniversario/i, 'heart-handshake'],
  [/piel|skin/i, 'flower'], [/vitamina|suplemento/i, 'pill'], [/music/i, 'music'],
  [/inversion/i, 'landmark'], [/cashback/i, 'credit-card'], [/inter[eé]s/i, 'percent'],
  [/emergencia/i, 'piggy-bank'], [/ahorro para casa|casa/i, 'house'],
  [/pr[eé]stamo/i, 'banknote'], [/extra/i, 'circle-plus'], [/mascota|perr/i, 'dog'],
];

export const iconFor = name => (MAP.find(([re]) => re.test(name)) || [null, 'tag'])[1];
export const clean = name => String(name)
  .replace(/[\u{1F000}-\u{1FFFF}\u{2190}-\u{2BFF}\u{2600}-\u{27BF}\u200d\uFE0F\u2764]/gu, '')
  .replace(/^[^\p{L}\p{N}]+/u, '').replace(/\s+/g, ' ').trim();
