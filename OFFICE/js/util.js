// util.js — small shared helpers: a seeded random generator (so the scene is
// the same on every load and in every screenshot) and SVG string builders.
// SVG is assembled as strings and inserted once; nothing here touches the DOM.

/** Deterministic PRNG (mulberry32). rng() -> [0, 1). */
export function rng(seed) {
  let a = seed >>> 0;
  const next = () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  next.range = (lo, hi) => lo + next() * (hi - lo);
  next.int = (lo, hi) => Math.floor(lo + next() * (hi - lo + 1));
  next.pick = (arr) => arr[Math.floor(next() * arr.length)];
  next.chance = (p) => next() < p;
  return next;
}

/** Warm ink for every outline (never pure black). */
export const INK = '#2b2522';

/** Number -> short string for SVG attributes. */
export const n = (v) => (Math.round(v * 10) / 10).toString();

/** [[x, y], ...] -> "x,y x,y ..." */
export const pts = (list) => list.map(([x, y]) => `${n(x)},${n(y)}`).join(' ');

/** Attributes object -> string. Skips null/undefined/false. */
export function attrs(o = {}) {
  let s = '';
  for (const k in o) {
    const v = o[k];
    if (v === null || v === undefined || v === false) continue;
    s += ` ${k}="${typeof v === 'number' ? n(v) : v}"`;
  }
  return s;
}

export const poly = (list, fill, a = {}) => `<polygon points="${pts(list)}"${attrs({ fill, ...a })}/>`;
export const pline = (list, stroke, a = {}) =>
  `<polyline points="${pts(list)}"${attrs({ fill: 'none', stroke, ...a })}/>`;
export const rect = (x, y, w, h, fill, a = {}) => `<rect${attrs({ x, y, width: w, height: h, fill, ...a })}/>`;
export const circle = (cx, cy, r, fill, a = {}) => `<circle${attrs({ cx, cy, r, fill, ...a })}/>`;
export const ellipse = (cx, cy, rx, ry, fill, a = {}) => `<ellipse${attrs({ cx, cy, rx, ry, fill, ...a })}/>`;
export const path = (d, fill, a = {}) => `<path${attrs({ d, fill, ...a })}/>`;
export const line = (x1, y1, x2, y2, stroke, a = {}) => `<line${attrs({ x1, y1, x2, y2, stroke, ...a })}/>`;
export const g = (inner, a = {}) => `<g${attrs(a)}>${inner}</g>`;
export const text = (x, y, str, a = {}) => `<text${attrs({ x, y, ...a })}>${str}</text>`;

/** Ink stroke attributes at a given width. */
export const ink = (w = 2.4, extra = {}) => ({
  stroke: INK, 'stroke-width': w, 'stroke-linejoin': 'round', 'stroke-linecap': 'round', ...extra,
});

/** Rounded-rectangle path data. */
export function rr(x, y, w, h, r) {
  r = Math.min(r, w / 2, h / 2);
  return `M${n(x + r)},${n(y)}H${n(x + w - r)}Q${n(x + w)},${n(y)} ${n(x + w)},${n(y + r)}V${n(y + h - r)}Q${n(x + w)},${n(y + h)} ${n(x + w - r)},${n(y + h)}H${n(x + r)}Q${n(x)},${n(y + h)} ${n(x)},${n(y + h - r)}V${n(y + r)}Q${n(x)},${n(y)} ${n(x + r)},${n(y)}Z`;
}

/** Smooth closed path through points (Catmull-Rom -> cubic Bezier). */
export function smoothClosed(list, tension = 0.5) {
  const L = list.length;
  let d = `M${n(list[0][0])},${n(list[0][1])}`;
  for (let i = 0; i < L; i++) {
    const p0 = list[(i - 1 + L) % L];
    const p1 = list[i];
    const p2 = list[(i + 1) % L];
    const p3 = list[(i + 2) % L];
    const c1 = [p1[0] + ((p2[0] - p0[0]) * tension) / 3, p1[1] + ((p2[1] - p0[1]) * tension) / 3];
    const c2 = [p2[0] - ((p3[0] - p1[0]) * tension) / 3, p2[1] - ((p3[1] - p1[1]) * tension) / 3];
    d += `C${n(c1[0])},${n(c1[1])} ${n(c2[0])},${n(c2[1])} ${n(p2[0])},${n(p2[1])}`;
  }
  return d + 'Z';
}

/** Smooth open path through points. */
export function smoothOpen(list, tension = 0.5) {
  const L = list.length;
  let d = `M${n(list[0][0])},${n(list[0][1])}`;
  for (let i = 0; i < L - 1; i++) {
    const p0 = list[Math.max(0, i - 1)];
    const p1 = list[i];
    const p2 = list[i + 1];
    const p3 = list[Math.min(L - 1, i + 2)];
    const c1 = [p1[0] + ((p2[0] - p0[0]) * tension) / 3, p1[1] + ((p2[1] - p0[1]) * tension) / 3];
    const c2 = [p2[0] - ((p3[0] - p1[0]) * tension) / 3, p2[1] - ((p3[1] - p1[1]) * tension) / 3];
    d += `C${n(c1[0])},${n(c1[1])} ${n(c2[0])},${n(c2[1])} ${n(p2[0])},${n(p2[1])}`;
  }
  return d;
}

/** A leaf shape (pointed ellipse) from base (x, y), length len, angle a (rad), width w. */
export function leafPath(x, y, len, a, w) {
  const tx = x + Math.cos(a) * len;
  const ty = y + Math.sin(a) * len;
  const nx = -Math.sin(a) * w;
  const ny = Math.cos(a) * w;
  const mx = x + Math.cos(a) * len * 0.45;
  const my = y + Math.sin(a) * len * 0.45;
  return `M${n(x)},${n(y)}Q${n(mx + nx)},${n(my + ny)} ${n(tx)},${n(ty)}Q${n(mx - nx)},${n(my - ny)} ${n(x)},${n(y)}Z`;
}
