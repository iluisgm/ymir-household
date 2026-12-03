// room.js — the interior: glass wall, floor, walls, ceiling, desks, kitchen,
// lounge, plants, and the light that falls on them.
//
// Built once as SVG strings. Time of day re-tints it through one colour
// matrix (#tint, applied to groups with class "tg" while the root has class
// "tinted"); emissive things (screens, bulbs) live outside those groups so
// night never dims them. Three outputs:
//   #room    the back-wall art: everything nothing can walk in front of... or
//            behind (desks, kitchen, shelves) — one static SVG
//   #actors  front props (chairs, sofa, floor lamp, side table, steam), each
//            its own element with z-index = its baseline y
//   #light   sun rays, lamp pools, screen glow — plain alpha overlays

import {
  PPM, CAMERA, ROOM, GLASS, LEDGE, DESK, DESK_SLOTS, LAYOUT, WORLD, project, scaleAtDepth,
} from './world.js';
import {
  rng, INK, n, pts, poly, pline, rect, circle, ellipse, path, line, g, text, ink, rr, smoothOpen, leafPath, attrs,
} from './util.js';
import { mix, rgba, ZONE } from './time.js';

// ---------------------------------------------------------------------------
// Projection shorthands

/** Metres -> [x, y] world px. */
const P = (x, y, z) => { const r = project(x, y, z); return [r[0], r[1]]; };
/** World px per centimetre at depth z. */
const K = (z) => (PPM * scaleAtDepth(z)) / 100;
/** A point on a surface at height y, depth z: {x, y, k} (k = px per cm). */
const at = (x, z, y = DESK.height) => { const [px, py] = P(x, y, z); return { x: px, y: py, k: K(z) }; };

/**
 * Axis-aligned box in metres, drawn with its visible faces only (one-point
 * perspective: the camera sees tops below eye level, the side that faces the
 * centre line, and always the front).
 */
function box(x0, x1, y0, y1, z0, z1, c) {
  let s = '';
  const eye = CAMERA.height;
  if (c.top && y1 < eye) s += poly([P(x0, y1, z0), P(x1, y1, z0), P(x1, y1, z1), P(x0, y1, z1)], c.top, c.topA);
  if (c.bottom && y0 > eye) s += poly([P(x0, y0, z0), P(x1, y0, z0), P(x1, y0, z1), P(x0, y0, z1)], c.bottom);
  if (c.side && x0 > 0) s += poly([P(x0, y1, z0), P(x0, y1, z1), P(x0, y0, z1), P(x0, y0, z0)], c.side);
  if (c.side && x1 < 0) s += poly([P(x1, y1, z0), P(x1, y1, z1), P(x1, y0, z1), P(x1, y0, z0)], c.side);
  if (c.front) {
    const [ax, ay] = P(x0, y1, z1);
    const [bx, by] = P(x1, y0, z1);
    s += c.round
      ? path(rr(ax, ay, bx - ax, by - ay, c.round), c.front, c.frontA)
      : poly([[ax, ay], [bx, ay], [bx, by], [ax, by]], c.front, c.frontA);
  }
  return s;
}

/** Front face rectangle of a box, in px: [x, y, w, h]. */
function face(x0, x1, y0, y1, z) {
  const [ax, ay] = P(x0, y1, z);
  const [bx, by] = P(x1, y0, z);
  return [ax, ay, bx - ax, by - ay];
}

/** A quad on the floor (y = 0) from metre corners. */
const floorQuad = (x0, x1, z0, z1, fill, a) => poly([P(x0, 0, z0), P(x1, 0, z0), P(x1, 0, z1), P(x0, 0, z1)], fill, a);

/** Point on the left side wall (x = ROOM.left) or right side wall. */
const WL = (z, y) => P(ROOM.left, y, z);
const WR = (z, y) => P(ROOM.right, y, z);

// ---------------------------------------------------------------------------
// Interior palette (daylight; night comes from the tint matrix)

const C = {
  ceiling: '#efe9de', ceilingFar: '#e3dbcd', ceilingSeam: '#d7cebf',
  wallL: '#e9e2d6', wallR: '#f4efe6', base: '#d6cbb9',
  mullion: '#2f3a36', mullionSide: '#45534c', mullionHi: '#73837a',
  ledgeTop: '#f4efe5', ledgeFront: '#d9d0c1',
  gap: '#a87943', planks: ['#dbb27a', '#d2a56b', '#c99a5e', '#e2bd87'],
  oakTop: '#efd5a6', oakEdge: '#dcb57c', oakSide: '#c79f6a', oakDark: '#a87d4f',
  cream: '#f5eddc', creamShade: '#ddd0bd', creamSide: '#e6dac7',
  metal: '#3b3e46', metalHi: '#70737f', chrome: '#dfe4ea', chromeShade: '#9aa3b2',
  leaf: '#4f9a55', leafLight: '#9fd36b', leafShade: '#2c5a3c', leafMid: '#6fb35f',
  terracotta: '#d0784f', terracottaShade: '#a5534a', terracottaRim: '#e3936a',
  paper: '#fbf8f1', paperShade: '#e7e1d6',
  fridge: '#9ed8c6', fridgeShade: '#79bcae', fridgeHi: '#c7ece0',
  sofa: '#f2b33d', sofaTop: '#f8c862', sofaShade: '#c8913f', sofaDeep: '#a97a3e',
};

const BOOK_COLORS = [
  '#d9483b', '#f2b33d', '#3f6e8c', '#4f9a55', '#f08a6c', '#9ed8c6', '#7fb8e0', '#e9d6b8',
  '#8a5a7a', '#2f4858', '#c8553d', '#f4ede0', '#5b7a3a', '#b7a1d6', '#e7c34a', '#6d8fbf', '#c27a4a',
];

// ---------------------------------------------------------------------------
// Structure: ceiling, side walls, floor, glass

function ceiling() {
  const L = ROOM.left, R = ROOM.right, Y = ROOM.height, F = ROOM.front;
  let s = poly([P(L, Y, 0), P(R, Y, 0), P(R, Y, F), P(L, Y, F)], 'url(#gCeiling)', { stroke: 'none' });
  // Seams converging on the vanishing point, and cross seams.
  let seams = '';
  for (let x = L + 1.2; x < R; x += 1.2) seams += line(...P(x, Y, 0), ...P(x, Y, F), C.ceilingSeam);
  for (const z of [1.1, 2.3]) seams += line(...P(L, Y, z), ...P(R, Y, z), C.ceilingSeam);
  s += g(seams, { 'stroke-width': 1.6 });
  // Recessed downlights and a smoke detector: small things that make a ceiling real.
  for (const [x, z] of [[-2.4, 1.7], [0, 1.7], [2.4, 1.7], [-3.6, 2.9], [3.6, 2.9]]) {
    const [cx, cy] = P(x, Y, z);
    const k = K(z);
    s += ellipse(cx, cy, 7 * k, 2.4 * k, '#fbf7ee', { stroke: C.ceilingSeam, 'stroke-width': 1.4 });
    s += ellipse(cx, cy, 4 * k, 1.3 * k, '#fff9e8', { stroke: 'none', class: 'downlight' });
  }
  const [sx, sy] = P(1.25, Y, 2.5);
  s += ellipse(sx, sy + 2, 6, 2.6, '#f7f3ea', { stroke: C.ceilingSeam, 'stroke-width': 1.3 });
  s += circle(sx + 3, sy + 2, 1, '#e45b4a', { stroke: 'none' });
  // The beam above the glass.
  s += box(L, R, 2.92, Y, -0.02, 0.16, { bottom: '#3c4843', front: C.mullion });
  return s;
}

function sideWalls() {
  const L = ROOM.left, R = ROOM.right, Y = ROOM.height, F = ROOM.front;
  let s = '';
  s += poly([WL(0, 0), WL(0, Y), WL(F, Y), WL(F, 0)], 'url(#gWallL)', { stroke: 'none' });
  s += poly([WR(0, 0), WR(0, Y), WR(F, Y), WR(F, 0)], 'url(#gWallR)', { stroke: 'none' });
  // Baseboards.
  s += poly([WL(0, 0), WL(0, 0.1), WL(F, 0.1), WL(F, 0)], C.base, { stroke: 'none' });
  s += poly([WR(0, 0), WR(0, 0.1), WR(F, 0.1), WR(F, 0)], C.base, { stroke: 'none' });
  // Corner and edge lines in ink: the dollhouse box.
  s += pline([WL(F, Y), WL(0, Y), WL(0, 0), WL(F, 0)], INK, { 'stroke-width': 2.2 });
  s += pline([WR(F, Y), WR(0, Y), WR(0, 0), WR(F, 0)], INK, { 'stroke-width': 2.2 });
  return s;
}

/** Herringbone, laid out in metres and projected plank by plank. */
function floor() {
  const R = rng(11);
  const w = 0.11, Lp = 0.55, r2 = Math.SQRT1_2, ins = 0.0065;
  const buckets = C.planks.map(() => []);
  const grain = [];
  const addPlank = (p0, p1, q0, q1, horizontal) => {
    const c = [[p0 + ins, q0 + ins], [p1 - ins, q0 + ins], [p1 - ins, q1 - ins], [p0 + ins, q1 - ins]]
      .map(([p, q]) => [(p - q) * r2, (p + q) * r2]);
    if (c.every(([X]) => X < ROOM.left) || c.every(([X]) => X > ROOM.right)) return;
    if (c.every(([, Z]) => Z < -0.05) || c.every(([, Z]) => Z > ROOM.front + 0.2)) return;
    const sp = c.map(([X, Z]) => P(X, 0, Z));
    if (sp.every(([x]) => x < -20) || sp.every(([x]) => x > WORLD.w + 20) || sp.every(([, y]) => y > WORLD.h + 20)) return;
    const r = R();
    const idx = r < 0.36 ? 0 : r < 0.66 ? 1 : r < 0.84 ? 2 : 3;
    buckets[idx].push(`M${sp.map(([x, y]) => `${n(x)},${n(y)}`).join('L')}Z`);
    // A faint grain line on some planks, along the plank's length.
    if (R() < 0.35) {
      const t = 0.3 + R() * 0.4;
      const a = horizontal ? [p0 + 0.04, q0 + w * t] : [p0 + w * t, q0 + 0.04];
      const b = horizontal ? [p1 - 0.12, q0 + w * t] : [p0 + w * t, q1 - 0.12];
      const A = P((a[0] - a[1]) * r2, 0, (a[0] + a[1]) * r2);
      const B = P((b[0] - b[1]) * r2, 0, (b[0] + b[1]) * r2);
      grain.push(`M${n(A[0])},${n(A[1])}L${n(B[0])},${n(B[1])}`);
    }
  };
  for (let a = -45; a <= 75; a++) {
    for (let b = -14; b <= 14; b++) {
      const ox = a * w + b * 2 * Lp;
      const oy = a * w;
      addPlank(ox, ox + Lp, oy, oy + w, true);
      addPlank(ox + Lp, ox + Lp + w, oy - (Lp - w), oy + w, false);
    }
  }
  let s = floorQuad(ROOM.left, ROOM.right, 0, ROOM.front + 0.3, C.gap, { stroke: 'none' });
  buckets.forEach((list, i) => { s += path(list.join(''), C.planks[i], { stroke: 'none' }); });
  s += path(grain.join(''), 'none', { stroke: '#b88a56', 'stroke-width': 1.1, opacity: 0.45 });
  // Window light on the back of the floor; a cooler, darker front edge.
  s += floorQuad(ROOM.left, ROOM.right, 0, ROOM.front + 0.3, 'url(#gFloorGlow)', { stroke: 'none' });
  // Soft reflections of the bright glass on the varnished wood.
  const refl = [];
  const xs = mullionXs();
  for (let i = 0; i < xs.length - 1; i++) {
    const x0 = xs[i] + 0.12, x1 = xs[i + 1] - 0.12;
    refl.push(poly([P(x0, 0, 0.12), P(x1, 0, 0.12), P(x1, 0, 1.6), P(x0, 0, 1.6)], 'url(#gFloorRefl)'));
  }
  s += g(refl.join(''), { stroke: 'none', class: 'floor-refl' });
  return s;
}

/** Soft contact shadows where furniture meets the floor. */
function contactShadows() {
  let s = '';
  const quad = (x0, x1, z0, z1, a = 0.2) => floorQuad(x0, x1, z0, z1, `rgba(74,48,40,${a})`, { stroke: 'none' });
  for (const d of DESK_SLOTS) s += quad(d.x - DESK.width / 2 - 0.02, d.x + DESK.width / 2 + 0.02, DESK.z0 - 0.02, DESK.z0 + DESK.depth + 0.05, 0.16);
  const F = LAYOUT.fridge, Cn = LAYOUT.counter, B = LAYOUT.bookshelf, S = LAYOUT.sofa;
  s += quad(F.x0, F.x1 + 0.04, F.z0, F.z1 + 0.06, 0.22);
  s += quad(Cn.x0, Cn.x1 + 0.04, Cn.z0, Cn.z1 + 0.06, 0.22);
  s += quad(B.x0 - 0.04, B.x1, B.z0, B.z1 + 0.06, 0.22);
  s += quad(S.x0 - 0.03, S.x1 + 0.03, S.z0, S.z1 + 0.08, 0.2);
  const [lx, ly] = P(LAYOUT.lamp.x, 0, LAYOUT.lamp.z);
  s += ellipse(lx, ly, 60, 12, 'url(#gContact)', { stroke: 'none' });
  const [tx, ty] = P(2.6, 0, 1.62);
  s += ellipse(tx, ty, 50, 11, 'url(#gContact)', { stroke: 'none' });
  const [gx, gy] = P(LAYOUT.fig.x, 0, LAYOUT.fig.z);
  s += ellipse(gx, gy, 70, 12, 'url(#gContact)', { stroke: 'none' });
  return g(s, { filter: 'url(#soft)' });
}

function mullionXs() {
  const panes = 7;
  return Array.from({ length: panes + 1 }, (_, i) => ROOM.left + (i * (ROOM.right - ROOM.left)) / panes);
}

function glass() {
  const xs = mullionXs();
  let s = '';
  // The glass itself (tinted by --glass), and the anime glare streaks.
  s += rect(GLASS.x0, GLASS.y0, GLASS.w, GLASS.h, 'none', { class: 'glass', stroke: 'none' });
  let glare = '';
  const streak = (x, w, gap, w2, top, bottom, lean) => {
    const dx = (bottom - top) * lean;
    glare += poly([[x, top], [x + w, top], [x + w - dx, bottom], [x - dx, bottom]], 'url(#gGlare)');
    const x2 = x + w + gap;
    glare += poly([[x2, top], [x2 + w2, top], [x2 + w2 - dx, bottom], [x2 - dx, bottom]], 'url(#gGlare)');
  };
  streak(GLASS.x0 + 420, 58, 16, 12, GLASS.y0, GLASS.y0 + 470, 0.62);
  streak(GLASS.x0 + 1500, 34, 12, 8, GLASS.y0, GLASS.y0 + 330, 0.62);
  streak(GLASS.x0 + 2380, 64, 18, 14, GLASS.y0, GLASS.y0 + 520, 0.62);
  s += g(glare, { id: 'glare', stroke: 'none', 'clip-path': 'url(#clipGlass)' });
  // Transom and mullions (slim, dark green-black, with a lit inner edge).
  let frame = '';
  frame += box(ROOM.left, ROOM.right, 2.5, 2.56, -0.02, 0.07, { bottom: C.mullionSide, front: C.mullion });
  xs.forEach((x, i) => {
    const x0 = i === 0 ? x : i === xs.length - 1 ? x - 0.07 : x - 0.035;
    const x1 = x0 + 0.07;
    frame += box(x0, x1, LEDGE.h, 2.92, -0.02, 0.07, { side: C.mullionSide, front: C.mullion });
    const [hx, hy] = P(x0 + 0.012, 2.9, 0.07);
    const [, hy2] = P(x0, LEDGE.h, 0.07);
    frame += line(hx, hy, hx, hy2, C.mullionHi, { 'stroke-width': 1.6, stroke: C.mullionHi });
  });
  s += g(frame, ink(2));
  // The stone ledge at the foot of the glass.
  s += g(box(ROOM.left, ROOM.right, 0, LEDGE.h, LEDGE.z0, LEDGE.z1, { top: C.ledgeTop, front: C.ledgeFront }), ink(2));
  return s;
}

// ---------------------------------------------------------------------------
// Walls: the door (left), a clock, a poster and a sconce (right)

function door() {
  let s = '';
  const z0 = LAYOUT.door.z0, z1 = LAYOUT.door.z1, h = LAYOUT.door.h;
  // Casing, leaf, two panels, a frosted window, the knob.
  s += poly([WL(z0 - 0.06, 0), WL(z0 - 0.06, h + 0.07), WL(z1 + 0.06, h + 0.07), WL(z1 + 0.06, 0)], '#f7f2e9');
  s += poly([WL(z0, 0), WL(z0, h), WL(z1, h), WL(z1, 0)], '#c98f5c');
  s += poly([WL(z0 + 0.12, 1.12), WL(z0 + 0.12, 1.95), WL(z1 - 0.12, 1.95), WL(z1 - 0.12, 1.12)], '#cfe3ec', { 'stroke-width': 1.6 });
  s += poly([WL(z0 + 0.16, 1.2), WL(z0 + 0.16, 1.5), WL(z0 + 0.28, 1.5), WL(z0 + 0.28, 1.2)], 'rgba(255,255,255,0.55)', { stroke: 'none' });
  s += poly([WL(z0 + 0.12, 0.18), WL(z0 + 0.12, 0.92), WL(z1 - 0.12, 0.92), WL(z1 - 0.12, 0.18)], '#bd8452', { 'stroke-width': 1.6 });
  const [kx, ky] = WL(z1 - 0.1, 1.0);
  s += ellipse(kx, ky, 3.2, 6, '#e8c46a', { 'stroke-width': 1.5 });
  // A little brass sign: "Oficina".
  const [ax, ay] = WL((z0 + z1) / 2, h + 0.22);
  s += poly([WL(z0 + 0.22, h + 0.14), WL(z0 + 0.22, h + 0.3), WL(z1 - 0.22, h + 0.3), WL(z1 - 0.22, h + 0.14)], '#e9c873', { 'stroke-width': 1.5 });
  s += circle(ax, ay, 2.2, INK, { stroke: 'none', opacity: 0.6 });
  // Light switch, and a doormat on the floor.
  s += poly([WL(z0 - 0.22, 1.05), WL(z0 - 0.22, 1.2), WL(z0 - 0.15, 1.2), WL(z0 - 0.15, 1.05)], '#fbf8f2', { 'stroke-width': 1.4 });
  s += floorQuad(ROOM.left + 0.02, ROOM.left + 0.6, z0 + 0.05, z1 - 0.05, '#7a8f6a', { 'stroke-width': 1.6 });
  s += floorQuad(ROOM.left + 0.07, ROOM.left + 0.55, z0 + 0.1, z1 - 0.1, 'none', { stroke: '#a9bb8f', 'stroke-width': 1.4, 'stroke-dasharray': '4 4' });
  // Coat hooks with a scarf and a tote bag.
  let hooks = '';
  for (const z of [0.62, 0.74]) {
    const [hx, hy] = WL(z, 1.72);
    hooks += circle(hx, hy, 2.6, '#e8c46a', { 'stroke-width': 1.3 });
  }
  const [b0x, b0y] = WL(0.62, 1.7);
  hooks += path(`M${n(b0x)},${n(b0y)}q-4,26 2,64q6,8 12,0q-2,-36 -9,-64`, '#e2856a', { 'stroke-width': 1.6 });
  hooks += path(`M${n(b0x + 1)},${n(b0y + 40)}l9,-2`, 'none', { stroke: '#f6c8a8', 'stroke-width': 1.4 });
  const [b1x, b1y] = WL(0.74, 1.7);
  hooks += path(`M${n(b1x - 9)},${n(b1y + 22)}q9,-30 18,0`, 'none', { 'stroke-width': 1.5 });
  hooks += path(`M${n(b1x - 12)},${n(b1y + 22)}h24l3,46h-30z`, '#efe3c8', { 'stroke-width': 1.6 });
  hooks += path(`M${n(b1x - 4)},${n(b1y + 38)}q4,-6 8,0q-4,8 -8,0z`, '#f08a6c', { stroke: 'none' });
  s += hooks;
  return g(s, ink(1.8));
}

/** The wall clock above the fridge shows Santo Domingo's time. */
function clockFace() {
  const zc = 0.46, yc = 2.36, r = 0.16;
  const ring = [];
  const face = [];
  for (let i = 0; i < 48; i++) {
    const a = (i / 48) * Math.PI * 2;
    ring.push(WL(zc + Math.cos(a) * (r + 0.025), yc + Math.sin(a) * (r + 0.025)));
    face.push(WL(zc + Math.cos(a) * r, yc + Math.sin(a) * r));
  }
  let s = poly(ring, '#f2b33d', { 'stroke-width': 2 });
  s += poly(face, '#fffaf0', { 'stroke-width': 1.4 });
  for (let i = 0; i < 12; i++) {
    const a = (i / 12) * Math.PI * 2;
    const [ax, ay] = WL(zc + Math.cos(a) * r * 0.78, yc + Math.sin(a) * r * 0.78);
    const [bx, by] = WL(zc + Math.cos(a) * r * 0.9, yc + Math.sin(a) * r * 0.9);
    s += line(ax, ay, bx, by, INK, { 'stroke-width': i % 3 === 0 ? 1.8 : 1 });
  }
  s += line(0, 0, 0, 0, INK, { id: 'clock-h', 'stroke-width': 2.4 });
  s += line(0, 0, 0, 0, INK, { id: 'clock-m', 'stroke-width': 1.6 });
  const [cx, cy] = WL(zc, yc);
  s += circle(cx, cy, 2, '#d9483b', { stroke: 'none' });
  return g(s, ink(1.6));
}

function setClockHands(hour) {
  const zc = 0.46, yc = 2.36, r = 0.16;
  const hand = (id, frac, len) => {
    const el = document.getElementById(id);
    if (!el) return;
    // Seen from inside, the wall's "clockwise" runs from +y toward -z.
    const a = Math.PI / 2 - frac * Math.PI * 2;
    const [x1, y1] = WL(zc, yc);
    const [x2, y2] = WL(zc - Math.cos(a) * r * len, yc + Math.sin(a) * r * len);
    el.setAttribute('x1', n(x1)); el.setAttribute('y1', n(y1));
    el.setAttribute('x2', n(x2)); el.setAttribute('y2', n(y2));
  };
  hand('clock-h', (hour % 12) / 12, 0.5);
  hand('clock-m', (hour % 1), 0.78);
}

function rightWall() {
  let s = '';
  // A framed print: a snowy mountain, for Ymir the frost giant.
  const z0 = 0.62, z1 = 1.32, y0 = 1.22, y1 = 2.12;
  s += poly([WR(z0, y0), WR(z0, y1), WR(z1, y1), WR(z1, y0)], '#3a3532', { 'stroke-width': 2 });
  const zi0 = z0 + 0.06, zi1 = z1 - 0.06, yi0 = y0 + 0.07, yi1 = y1 - 0.07;
  s += poly([WR(zi0, yi0), WR(zi0, yi1), WR(zi1, yi1), WR(zi1, yi0)], '#cfe6f2', { stroke: 'none' });
  const mz = (t) => zi0 + (zi1 - zi0) * t;
  const my = (t) => yi0 + (yi1 - yi0) * t;
  s += poly([WR(mz(0), my(0)), WR(mz(0), my(0.35)), WR(mz(0.3), my(0.62)), WR(mz(0.5), my(0.82)), WR(mz(0.72), my(0.55)), WR(mz(1), my(0.42)), WR(mz(1), my(0))], '#7fa7c9', { stroke: 'none' });
  s += poly([WR(mz(0.3), my(0.62)), WR(mz(0.5), my(0.82)), WR(mz(0.62), my(0.68)), WR(mz(0.54), my(0.6)), WR(mz(0.46), my(0.66)), WR(mz(0.38), my(0.58))], '#ffffff', { stroke: 'none' });
  s += poly([WR(mz(0), my(0)), WR(mz(0), my(0.14)), WR(mz(1), my(0.2)), WR(mz(1), my(0))], '#9fd36b', { stroke: 'none' });
  const [sx, sy] = WR(mz(0.22), my(0.86));
  s += ellipse(sx, sy, 4, 9, '#ffe7b0', { stroke: 'none' });
  // A brass sconce lower down.
  const [lx, ly] = WR(1.62, 1.6);
  s += path(`M${n(lx)},${n(ly)}l-14,4l0,10l14,6z`, '#e8c46a', { 'stroke-width': 1.6 });
  s += path(`M${n(lx - 14)},${n(ly - 10)}l-12,-2l-6,30l18,8z`, '#fff4dc', { 'stroke-width': 1.6 });
  return g(s, ink(1.8));
}

// ---------------------------------------------------------------------------
// Plants

/** A pot (frontal) at base centre (cx, by), cm scale k. Returns svg. */
function pot(cx, by, k, wcm, hcm, color = C.terracotta, shade = C.terracottaShade, rim = C.terracottaRim, deco = '') {
  const w = wcm * k, h = hcm * k, rimH = Math.min(3.2 * k, h * 0.25);
  let s = path(`M${n(cx - w / 2)},${n(by - h + rimH)}L${n(cx + w / 2)},${n(by - h + rimH)}L${n(cx + w * 0.4)},${n(by)}L${n(cx - w * 0.4)},${n(by)}Z`, color);
  s += path(`M${n(cx + w * 0.12)},${n(by - h + rimH)}L${n(cx + w / 2)},${n(by - h + rimH)}L${n(cx + w * 0.4)},${n(by)}L${n(cx + w * 0.05)},${n(by)}Z`, shade, { stroke: 'none', opacity: 0.55 });
  s += deco;
  s += path(rr(cx - w / 2 - 0.8 * k, by - h, w + 1.6 * k, rimH, 1.2 * k), rim);
  return s;
}

/** A bunch of leaves around a stem tip, used for small desk and ledge plants. */
function leafCluster(cx, by, k, R, count, len, spread, palette = [C.leaf, C.leafMid, C.leafShade]) {
  let s = '';
  const leaves = [];
  for (let i = 0; i < count; i++) {
    const a = -Math.PI / 2 + (R() - 0.5) * spread;
    const l = len * k * (0.65 + R() * 0.5);
    leaves.push({ a, l, c: R.pick(palette) });
  }
  leaves.sort((p, q) => Math.abs(q.a + Math.PI / 2) - Math.abs(p.a + Math.PI / 2));
  for (const L of leaves) {
    s += path(leafPath(cx, by, L.l, L.a, L.l * 0.32), L.c, { 'stroke-width': 1.3 });
    const tx = cx + Math.cos(L.a) * L.l * 0.75, ty = by + Math.sin(L.a) * L.l * 0.75;
    s += line(cx, by, tx, ty, 'rgba(255,255,255,0.35)', { stroke: 'rgba(255,255,255,0.35)', 'stroke-width': 1 });
  }
  return s;
}

/** The tall fiddle-leaf fig by the glass, between the kitchen and the desks. */
function fig() {
  const R = rng(5);
  const { x: cx, y: by, k } = at(LAYOUT.fig.x, LAYOUT.fig.z, LEDGE.h * 0);
  let s = '';
  // Trunk: a gentle S up to ~2.05 m.
  const top = by - 205 * k;
  const trunk = [[cx, by - 30 * k], [cx + 4 * k, by - 80 * k], [cx - 3 * k, by - 140 * k], [cx + 2 * k, top]];
  s += path(smoothOpen(trunk), 'none', { stroke: '#7a5a3e', 'stroke-width': 5 });
  s += path(smoothOpen(trunk), 'none', { stroke: '#9b7650', 'stroke-width': 2.2 });
  // Violin-shaped leaves along the upper trunk, back ones first.
  const leaves = [];
  for (let i = 0; i < 26; i++) {
    const t = 0.32 + (i / 26) * 0.7 + R() * 0.04;
    const y = by - 30 * k - (205 - 30) * k * Math.min(1, t);
    const side = i % 2 ? 1 : -1;
    const a = -Math.PI / 2 + side * (0.5 + R() * 0.9) + (t > 0.95 ? (R() - 0.5) * 0.6 : 0);
    const len = (22 + R() * 12) * k * (t > 0.9 ? 0.85 : 1);
    leaves.push({ x: cx + (R() - 0.5) * 6 * k, y, a, len, back: R() < 0.45 });
  }
  leaves.sort((p, q) => (q.back - p.back) || (p.y - q.y) * -1);
  for (const L of leaves) {
    const tipx = L.x + Math.cos(L.a) * L.len, tipy = L.y + Math.sin(L.a) * L.len;
    const nx = -Math.sin(L.a), ny = Math.cos(L.a);
    const w = L.len * 0.42;
    const m1x = L.x + Math.cos(L.a) * L.len * 0.68, m1y = L.y + Math.sin(L.a) * L.len * 0.68;
    const b1x = L.x + Math.cos(L.a) * L.len * 0.22, b1y = L.y + Math.sin(L.a) * L.len * 0.22;
    const d = `M${n(L.x)},${n(L.y)}C${n(b1x + nx * w * 0.7)},${n(b1y + ny * w * 0.7)} ${n(m1x + nx * w * 1.15)},${n(m1y + ny * w * 1.15)} ${n(tipx)},${n(tipy)}C${n(m1x - nx * w * 1.15)},${n(m1y - ny * w * 1.15)} ${n(b1x - nx * w * 0.7)},${n(b1y - ny * w * 0.7)} ${n(L.x)},${n(L.y)}Z`;
    s += path(d, L.back ? C.leafShade : C.leaf, { 'stroke-width': 1.6 });
    if (!L.back) {
      const hd = `M${n(L.x + nx * 1)},${n(L.y + ny * 1)}C${n(b1x + nx * w * 0.5)},${n(b1y + ny * w * 0.5)} ${n(m1x + nx * w * 0.8)},${n(m1y + ny * w * 0.8)} ${n(tipx)},${n(tipy)}L${n(m1x)},${n(m1y)}Z`;
      s += path(hd, C.leafMid, { stroke: 'none', opacity: 0.85 });
    }
    s += line(L.x, L.y, L.x + Math.cos(L.a) * L.len * 0.85, L.y + Math.sin(L.a) * L.len * 0.85, L.back ? '#3f7550' : '#bfe39a', { stroke: L.back ? '#3f7550' : '#bfe39a', 'stroke-width': 1.1 });
  }
  // A woven basket pot.
  const w = 36 * k, h = 34 * k;
  let basket = path(`M${n(cx - w / 2)},${n(by - h)}L${n(cx + w / 2)},${n(by - h)}L${n(cx + w * 0.42)},${n(by)}L${n(cx - w * 0.42)},${n(by)}Z`, '#e3c08a', { 'stroke-width': 2 });
  for (let i = 1; i < 6; i++) {
    const yy = by - h + (h * i) / 6;
    basket += line(cx - w / 2 + (w * 0.08 * i) / 6, yy, cx + w / 2 - (w * 0.08 * i) / 6, yy, '#c99c62', { stroke: '#c99c62', 'stroke-width': 1.4 });
  }
  basket += path(`M${n(cx + w * 0.15)},${n(by - h)}L${n(cx + w / 2)},${n(by - h)}L${n(cx + w * 0.42)},${n(by)}L${n(cx + w * 0.1)},${n(by)}Z`, '#a98fa0', { stroke: 'none', opacity: 0.3 });
  basket += path(rr(cx - w / 2 - 2, by - h - 4 * k, w + 4, 5 * k, 2 * k), '#d4ac72', { 'stroke-width': 1.8 });
  return g(s + basket, ink(1.6));
}

/** Hanging pothos in a macramé hanger. */
function pothos(x, z, potY, seed, vineLen = 1.0) {
  const R = rng(seed);
  const [cx, py] = P(x, potY, z);
  const [, cy] = P(x, ROOM.height, z);
  const k = K(z);
  let s = '';
  // Cords from the ceiling hook.
  for (const dx of [-11, 0, 11]) s += line(cx, cy, cx + dx * k, py - 6 * k, '#e8dcc4', { stroke: '#cdbf9f', 'stroke-width': 1.3 });
  s += circle(cx, cy + 2, 3, '#e8c46a', { 'stroke-width': 1.2 });
  // Vines (behind the pot), heart-shaped leaves along them.
  let vines = '';
  for (let v = 0; v < 6; v++) {
    const dir = v % 2 ? 1 : -1;
    const sx = cx + dir * (3 + R() * 9) * k;
    const len = (vineLen * (0.45 + R() * 0.6)) * 100 * k;
    const pts2 = [];
    for (let t = 0; t <= 1.0001; t += 0.25) pts2.push([sx + dir * Math.sin(t * 2.5 + v) * 10 * k + dir * t * 8 * k, py - 4 * k + t * len]);
    vines += path(smoothOpen(pts2), 'none', { stroke: '#4c7f45', 'stroke-width': 1.4 });
    for (let t = 0.12; t < 1; t += 0.16 + R() * 0.06) {
      const i = Math.floor(t * 4), f = t * 4 - i;
      const a = pts2[i], b = pts2[Math.min(4, i + 1)];
      const lx = a[0] + (b[0] - a[0]) * f, ly = a[1] + (b[1] - a[1]) * f;
      const side = R() < 0.5 ? -1 : 1;
      const ang = Math.PI / 2 + side * (0.9 + R() * 0.5);
      const L = (5 + R() * 3) * k;
      vines += path(leafPath(lx, ly, L, ang, L * 0.55), R() < 0.3 ? C.leafLight : R() < 0.5 ? C.leafMid : C.leaf, { 'stroke-width': 1.1 });
    }
  }
  s += vines;
  s += pot(cx, py + 12 * k, k, 20, 14, '#f4ede0', '#cfc4b6', '#fbf7ef');
  s += leafCluster(cx, py - 1 * k, k, R, 9, 9, 3.2, [C.leaf, C.leafMid, C.leafLight]);
  return g(s, ink(1.3));
}

function snakePlant(cx, by, k, R) {
  let s = '';
  for (let i = 0; i < 7; i++) {
    const dx = (i - 3) * 2.4 * k;
    const h = (24 + R() * 18) * k;
    const lean = (i - 3) * 1.4 * k;
    const w = 3.4 * k;
    const d = `M${n(cx + dx - w)},${n(by)}Q${n(cx + dx - w + lean * 0.4)},${n(by - h * 0.6)} ${n(cx + dx + lean)},${n(by - h)}Q${n(cx + dx + w + lean * 0.4)},${n(by - h * 0.6)} ${n(cx + dx + w)},${n(by)}Z`;
    s += path(d, i % 2 ? '#3f7d4e' : '#4f8f55', { 'stroke-width': 1.3 });
    s += path(`M${n(cx + dx - w * 0.6)},${n(by - 2)}Q${n(cx + dx - w * 0.4 + lean * 0.4)},${n(by - h * 0.6)} ${n(cx + dx + lean)},${n(by - h + 2)}`, 'none', { stroke: '#e2d77a', 'stroke-width': 1.2 });
  }
  return s;
}

function cactus(cx, by, k) {
  let s = path(`M${n(cx - 7 * k)},${n(by)}C${n(cx - 9 * k)},${n(by - 16 * k)} ${n(cx + 9 * k)},${n(by - 16 * k)} ${n(cx + 7 * k)},${n(by)}Z`, '#6fae6a', { 'stroke-width': 1.4 });
  s += path(`M${n(cx)},${n(by - 12 * k)}L${n(cx)},${n(by - 1)}M${n(cx - 4 * k)},${n(by - 10 * k)}Q${n(cx - 5 * k)},${n(by - 4 * k)} ${n(cx - 4.5 * k)},${n(by - 1)}M${n(cx + 4 * k)},${n(by - 10 * k)}Q${n(cx + 5 * k)},${n(by - 4 * k)} ${n(cx + 4.5 * k)},${n(by - 1)}`, 'none', { stroke: '#4f8f55', 'stroke-width': 1 });
  s += circle(cx + 1 * k, by - 12.5 * k, 2 * k, '#f08a6c', { 'stroke-width': 1 });
  return s;
}

function sprout(cx, by, k) {
  let s = pot(cx, by, k, 9, 8);
  s += path(`M${n(cx)},${n(by - 7.5 * k)}q-1,-5 0,-9`, 'none', { stroke: '#5b8f45', 'stroke-width': 1.6 });
  s += path(leafPath(cx, by - 15 * k, 6 * k, -Math.PI * 0.85, 2.6 * k), '#8fcf6a', { 'stroke-width': 1.2 });
  s += path(leafPath(cx, by - 15.5 * k, 7 * k, -Math.PI * 0.18, 3 * k), '#9fd36b', { 'stroke-width': 1.2 });
  return s;
}

/** Plants on the ledge in the window nook, behind the sofa. */
function nookPlants() {
  const R = rng(21);
  let s = '';
  {
    const { x, y, k } = at(2.72, 0.06, LEDGE.h);
    s += pot(x, y, k, 18, 16, '#f4ede0', '#cfc4b6', '#fbf7ef', `<path d="M${n(x - 7 * k)},${n(y - 8 * k)}h${n(14 * k)}" stroke="#7fb8e0" stroke-width="2"/>`);
    s += snakePlant(x, y - 15 * k, k, R);
  }
  {
    const { x, y, k } = at(3.08, 0.06, LEDGE.h);
    s += pot(x, y, k, 13, 10, '#7fb8e0', '#5a86bf', '#a9d2ee');
    s += cactus(x, y - 9 * k, k);
  }
  {
    const { x, y, k } = at(3.46, 0.06, LEDGE.h);
    s += leafCluster(x, y - 13 * k, k, R, 14, 15, 3.6);
    s += pot(x, y, k, 17, 14);
    // A trailing stem spilling over the ledge.
    s += path(`M${n(x + 6 * k)},${n(y - 12 * k)}q14,6 12,${n(22 * k)}`, 'none', { stroke: '#4c7f45', 'stroke-width': 1.3 });
    for (let i = 0; i < 4; i++) s += path(leafPath(x + (9 + i * 1.5) * k, y - (8 - i * 5) * k, 5 * k, 0.4 + i * 0.4, 2.4 * k), C.leafMid, { 'stroke-width': 1 });
  }
  // A small watering can on the floor in the nook.
  {
    const { x, y, k } = at(3.32, 0.3, 0);
    s += path(rr(x - 9 * k, y - 13 * k, 18 * k, 13 * k, 2.5 * k), '#f2b33d', { 'stroke-width': 1.5 });
    s += path(`M${n(x + 8 * k)},${n(y - 9 * k)}l${n(12 * k)},${n(-9 * k)}l${n(2 * k)},${n(2 * k)}`, 'none', { 'stroke-width': 2.2 });
    s += path(`M${n(x - 5 * k)},${n(y - 13 * k)}q${n(5 * k)},${n(-8 * k)} ${n(10 * k)},0`, 'none', { 'stroke-width': 1.6 });
  }
  return g(s, ink(1.5));
}

// ---------------------------------------------------------------------------
// Kitchen

function kitchen() {
  const R = rng(31);
  const F = LAYOUT.fridge, Cn = LAYOUT.counter;
  let s = '';

  // ---- Fridge: rounded retro mint, magnets on the lower door.
  {
    s += box(F.x0, F.x1, 0.04, F.h - 0.02, F.z0, F.z1 - 0.02, { side: C.fridgeShade });
    s += poly([P(F.x1, F.h - 0.06, F.z0 + 0.04), P(F.x1, F.h - 0.06, F.z1 - 0.06), P(F.x1, 0.1, F.z1 - 0.06), P(F.x1, 0.1, F.z0 + 0.04)], 'url(#gFridgeSide)', { stroke: 'none' });
    const [x, y, w, h] = face(F.x0, F.x1, 0.04, F.h, F.z1);
    const k = K(F.z1);
    s += path(rr(x, y, w, h, 9 * k), C.fridge, { 'stroke-width': 2.4 });
    s += path(`M${n(x + 4 * k)},${n(y + 10 * k)}V${n(y + h - 10 * k)}`, 'none', { stroke: C.fridgeHi, 'stroke-width': 5, opacity: 0.9 });
    const split = y + h * 0.3;
    s += line(x + 2, split, x + w - 2, split, INK, { 'stroke-width': 2 });
    // Handles (chrome).
    s += path(rr(x + w - 9 * k, y + h * 0.12, 3.2 * k, h * 0.13, 1.6 * k), C.chrome, { 'stroke-width': 1.6 });
    s += path(rr(x + w - 9 * k, split + h * 0.06, 3.2 * k, h * 0.22, 1.6 * k), C.chrome, { 'stroke-width': 1.6 });
    // Badge and feet.
    s += path(rr(x + w * 0.32, y + h * 0.06, w * 0.3, 4 * k, 2 * k), '#e7eef0', { 'stroke-width': 1.2 });
    s += rect(x + 6 * k, y + h - 1, 7 * k, 3 * k, C.metal, { stroke: 'none' });
    s += rect(x + w - 13 * k, y + h - 1, 7 * k, 3 * k, C.metal, { stroke: 'none' });
    // Magnets and papers.
    const mx = (t) => x + w * t, my = (t) => split + (y + h - split) * t;
    let m = '';
    m += path(rr(mx(0.12), my(0.1), w * 0.3, w * 0.36, 1.5), '#ffffff', { 'stroke-width': 1.3, transform: `rotate(-6 ${n(mx(0.27))} ${n(my(0.2))})` });
    m += rect(mx(0.15), my(0.12), w * 0.24, w * 0.22, '#7fc4e8', { stroke: 'none', transform: `rotate(-6 ${n(mx(0.27))} ${n(my(0.2))})` });
    m += circle(mx(0.22), my(0.15), 3, '#ffe7b0', { stroke: 'none' });
    m += path(`M${n(mx(0.15))},${n(my(0.25))}q8,-6 16,0t16,0`, '#4f9a55', { stroke: 'none' });
    m += circle(mx(0.27), my(0.09), 3.2, '#d9483b', { 'stroke-width': 1 });
    m += path(rr(mx(0.5), my(0.08), w * 0.32, w * 0.4, 1), '#fff7c9', { 'stroke-width': 1.3, transform: `rotate(5 ${n(mx(0.66))} ${n(my(0.2))})` });
    for (let i = 0; i < 4; i++) m += line(mx(0.55), my(0.15) + i * 5, mx(0.55) + w * 0.2, my(0.15) + i * 5 + 1, '#c9b48a', { stroke: '#c9b48a', 'stroke-width': 1 });
    m += circle(mx(0.66), my(0.07), 3.4, '#4f9a55', { 'stroke-width': 1 });
    // A lemon, a heart, a star, a flower.
    m += ellipse(mx(0.26), my(0.52), 7, 5.2, '#f5d547', { 'stroke-width': 1.2 });
    m += path(leafPath(mx(0.3), my(0.47), 6, -0.6, 2.4), '#6fb35f', { 'stroke-width': 1 });
    const hx = mx(0.62), hy = my(0.5);
    m += path(`M${n(hx)},${n(hy + 6)}C${n(hx - 9)},${n(hy - 1)} ${n(hx - 4)},${n(hy - 8)} ${n(hx)},${n(hy - 3)}C${n(hx + 4)},${n(hy - 8)} ${n(hx + 9)},${n(hy - 1)} ${n(hx)},${n(hy + 6)}Z`, '#f08a6c', { 'stroke-width': 1.2 });
    const sxx = mx(0.42), syy = my(0.7);
    const star = [];
    for (let i = 0; i < 10; i++) { const a = -Math.PI / 2 + (i * Math.PI) / 5; const r = i % 2 ? 3 : 7; star.push([sxx + Math.cos(a) * r, syy + Math.sin(a) * r]); }
    m += poly(star, '#f2b33d', { 'stroke-width': 1.1 });
    const fx = mx(0.75), fy = my(0.74);
    for (let i = 0; i < 5; i++) { const a = (i * Math.PI * 2) / 5; m += circle(fx + Math.cos(a) * 4, fy + Math.sin(a) * 4, 3.2, '#ffffff', { 'stroke-width': 1 }); }
    m += circle(fx, fy, 2.6, '#f2b33d', { stroke: 'none' });
    // A child's drawing of a house and a sun.
    m += path(rr(mx(0.1), my(0.8), w * 0.34, w * 0.28, 1), '#ffffff', { 'stroke-width': 1.2, transform: `rotate(-3 ${n(mx(0.27))} ${n(my(0.88))})` });
    m += path(`M${n(mx(0.15))},${n(my(0.95))}l7,-7l7,7v6h-14z`, 'none', { stroke: '#d9483b', 'stroke-width': 1.3 });
    m += circle(mx(0.38), my(0.84), 3, 'none', { stroke: '#f2b33d', 'stroke-width': 1.4 });
    s += g(m, ink(1.2));
    // A small trailing plant on top of the fridge.
    const top = y;
    s += pot(x + w * 0.62, top, k, 16, 11, '#f4ede0', '#cfc4b6', '#fbf7ef');
    s += leafCluster(x + w * 0.62, top - 10 * k, k, R, 10, 11, 3.4);
    let trail = '';
    for (let i = 0; i < 6; i++) trail += path(leafPath(x + w * 0.66 + (i % 2 ? 5 : -2), top + i * 9 * k, 6 * k, 1.4 + (i % 2 ? -0.6 : 0.6), 2.8 * k), i % 2 ? C.leafMid : C.leaf, { 'stroke-width': 1 });
    s += path(`M${n(x + w * 0.66)},${n(top - 4)}q6,${n(25 * k)} 0,${n(52 * k)}`, 'none', { stroke: '#4c7f45', 'stroke-width': 1.2 }) + trail;
  }

  // ---- Counter: cream cabinets, butcher-block top.
  {
    const zf = Cn.z1 - 0.02;
    s += box(Cn.x0, Cn.x1, 0.08, Cn.h - 0.05, Cn.z0, zf, { side: C.creamSide, front: C.cream });
    s += box(Cn.x0 + 0.02, Cn.x1 - 0.02, 0, 0.08, Cn.z0, zf - 0.05, { front: '#5a5550' });
    const [x, y, w, h] = face(Cn.x0, Cn.x1, 0.08, Cn.h - 0.05, zf);
    const k = K(zf);
    // Drawers on top, doors below, brass pulls.
    const dh = h * 0.27;
    const cols = 3;
    for (let i = 0; i < cols; i++) {
      const cx0 = x + (w * i) / cols + 3, cw = w / cols - 6;
      s += path(rr(cx0, y + 4, cw, dh - 6, 2.5), '#f8f2e6', { 'stroke-width': 1.5 });
      s += path(rr(cx0 + cw * 0.35, y + dh * 0.42, cw * 0.3, 2.6 * k * 0.6, 1.2), '#e2b94e', { 'stroke-width': 1.1 });
      s += path(rr(cx0, y + dh + 2, cw, h - dh - 6, 2.5), '#f8f2e6', { 'stroke-width': 1.5 });
      s += path(rr(cx0 + (i === 1 ? cw * 0.06 : cw * 0.82), y + dh + 14, 2.4 * k * 0.6, 12 * k * 0.6, 1.2), '#e2b94e', { 'stroke-width': 1.1 });
    }
    // A striped tea towel on the middle drawer.
    const tx = x + w * 0.4, ty = y + dh * 0.5;
    s += path(`M${n(tx)},${n(ty)}h${n(w * 0.16)}l2,${n(h * 0.42)}h${n(-w * 0.16 - 4)}z`, '#fbf6ee', { 'stroke-width': 1.4 });
    for (let i = 1; i < 4; i++) s += line(tx + 1, ty + h * 0.1 * i, tx + w * 0.16 + 1, ty + h * 0.1 * i, '#e0614a', { stroke: '#e0614a', 'stroke-width': 2 });
    // Butcher-block top.
    s += box(Cn.x0 - 0.02, Cn.x1 + 0.02, Cn.h - 0.05, Cn.h, Cn.z0 - 0.02, Cn.z1 + 0.02, { top: '#e7bf86', side: '#c38d55', front: '#d4a066' });
  }
  const topY = Cn.h;

  // ---- On the counter, back to front.
  // Herbs and a utensil jar by the glass.
  {
    const a = at(-4.06, 0.24, topY);
    s += pot(a.x, a.y, a.k, 12, 10);
    s += leafCluster(a.x, a.y - 9 * a.k, a.k, R, 12, 9, 3.4, ['#5aa856', '#7cc46a', '#4f9a55']);
    const b = at(-3.62, 0.22, topY);
    s += path(`M${n(b.x - 5 * b.k)},${n(b.y)}h${n(10 * b.k)}v${n(-14 * b.k)}h${n(-10 * b.k)}z`, '#e8eef2', { 'stroke-width': 1.4 });
    for (const [dx, hh, c] of [[-2.5, 26, '#c48a55'], [0.5, 30, '#d9a66b'], [3, 24, '#b07a4a']]) {
      s += line(b.x + dx * b.k, b.y - 12 * b.k, b.x + dx * b.k * 1.4, b.y - hh * b.k, c, { stroke: c, 'stroke-width': 2.4 });
    }
    s += ellipse(b.x + 0.5 * b.k * 1.4, b.y - 30 * b.k, 2 * b.k, 3.4 * b.k, '#d9a66b', { 'stroke-width': 1.1 });
  }
  // Sink and gooseneck faucet.
  {
    const x0 = -4.0, x1 = -3.64, z0 = 0.34, z1 = 0.62;
    s += poly([P(x0, topY + 0.002, z0), P(x1, topY + 0.002, z0), P(x1, topY + 0.002, z1), P(x0, topY + 0.002, z1)], '#c9d0d8', { 'stroke-width': 1.6 });
    s += poly([P(x0 + 0.03, topY + 0.002, z0 + 0.03), P(x1 - 0.03, topY + 0.002, z0 + 0.03), P(x1 - 0.03, topY + 0.002, z1 - 0.03), P(x0 + 0.03, topY + 0.002, z1 - 0.03)], '#8e98a8', { stroke: 'none' });
    const f = at(-3.82, 0.28, topY);
    const k = f.k;
    s += path(`M${n(f.x)},${n(f.y)}V${n(f.y - 26 * k)}q0,${n(-10 * k)} ${n(8 * k)},${n(-10 * k)}q${n(8 * k)},0 ${n(8 * k)},${n(10 * k)}v${n(5 * k)}`, 'none', { stroke: INK, 'stroke-width': 5.4 });
    s += path(`M${n(f.x)},${n(f.y)}V${n(f.y - 26 * k)}q0,${n(-10 * k)} ${n(8 * k)},${n(-10 * k)}q${n(8 * k)},0 ${n(8 * k)},${n(10 * k)}v${n(5 * k)}`, 'none', { stroke: C.chrome, 'stroke-width': 2.8 });
    s += path(rr(f.x - 5 * k, f.y - 3 * k, 10 * k, 3 * k, 1), C.chromeShade, { 'stroke-width': 1.2 });
    // A yellow sponge.
    const sp = at(-3.62, 0.66, topY);
    s += path(rr(sp.x - 5 * sp.k, sp.y - 4 * sp.k, 10 * sp.k, 4 * sp.k, 1), '#f5d547', { 'stroke-width': 1.2 });
    s += rect(sp.x - 5 * sp.k, sp.y - 4 * sp.k, 10 * sp.k, 1.4 * sp.k, '#5aa856', { stroke: 'none' });
  }
  // Fruit bowl: bananas, oranges, a mango, a green apple.
  {
    const b = at(-3.47, 0.56, topY);
    const k = b.k;
    let fr = '';
    fr += circle(b.x - 6 * k, b.y - 7 * k, 4.6 * k, '#f39a3a', { 'stroke-width': 1.3 });
    fr += circle(b.x + 3 * k, b.y - 8 * k, 4.4 * k, '#f5a742', { 'stroke-width': 1.3 });
    fr += path(`M${n(b.x - 1 * k)},${n(b.y - 9 * k)}c${n(2 * k)},${n(-6 * k)} ${n(10 * k)},${n(-7 * k)} ${n(11 * k)},${n(-3 * k)}c${n(-1 * k)},${n(5 * k)} ${n(-8 * k)},${n(6 * k)} ${n(-11 * k)},${n(3 * k)}z`, '#f08a3c', { 'stroke-width': 1.3 });
    fr += path(`M${n(b.x + 2 * k)},${n(b.y - 11 * k)}c${n(3 * k)},${n(-3 * k)} ${n(6 * k)},${n(-3 * k)} ${n(8 * k)},${n(-2 * k)}`, 'none', { stroke: '#e4553e', 'stroke-width': 2 });
    fr += path(`M${n(b.x - 11 * k)},${n(b.y - 9 * k)}q${n(8 * k)},${n(-9 * k)} ${n(18 * k)},${n(-5 * k)}q${n(-9 * k)},${n(-1 * k)} ${n(-18 * k)},${n(9 * k)}z`, '#f5d547', { 'stroke-width': 1.3 });
    fr += path(`M${n(b.x - 10 * k)},${n(b.y - 7 * k)}q${n(9 * k)},${n(-11 * k)} ${n(19 * k)},${n(-6 * k)}q${n(-10 * k)},${n(1 * k)} ${n(-19 * k)},${n(6 * k)}z`, '#f2c93b', { 'stroke-width': 1.3 });
    fr += circle(b.x + 9 * k, b.y - 6 * k, 3.8 * k, '#9fd36b', { 'stroke-width': 1.3 });
    s += fr;
    s += path(`M${n(b.x - 14 * k)},${n(b.y - 6 * k)}h${n(28 * k)}q${n(-2 * k)},${n(7 * k)} ${n(-14 * k)},${n(6 * k)}q${n(-12 * k)},${n(1 * k)} ${n(-14 * k)},${n(-6 * k)}z`, '#ffffff', { 'stroke-width': 1.6 });
    s += path(`M${n(b.x - 13.4 * k)},${n(b.y - 4.4 * k)}h${n(26.8 * k)}`, 'none', { stroke: '#3f6e8c', 'stroke-width': 1.8 });
  }
  // Espresso machine (coral red, chrome), a cup under the group head.
  {
    const m = at(-3.24, 0.42, topY);
    const k = m.k;
    const w = 26 * k, h = 33 * k;
    const x = m.x - w / 2, y = m.y - h;
    s += path(rr(x, y, w, h, 3 * k), '#e0614a', { 'stroke-width': 2 });
    s += path(rr(x + 2 * k, y + 2 * k, 4 * k, h - 4 * k, 2 * k), '#f08a6c', { stroke: 'none', opacity: 0.8 });
    s += path(rr(x - 1 * k, y - 3 * k, w + 2 * k, 4 * k, 1.5 * k), C.chrome, { 'stroke-width': 1.6 });
    // Two tiny cups warming on top.
    s += path(rr(x + 4 * k, y - 7.5 * k, 5 * k, 4.5 * k, 1 * k), '#ffffff', { 'stroke-width': 1.1 });
    s += path(rr(x + 11 * k, y - 7.5 * k, 5 * k, 4.5 * k, 1 * k), '#9ed8c6', { 'stroke-width': 1.1 });
    // Gauge.
    s += circle(x + w * 0.5, y + 8 * k, 4 * k, '#fbf8f1', { 'stroke-width': 1.4 });
    s += line(x + w * 0.5, y + 8 * k, x + w * 0.5 + 2.4 * k, y + 6 * k, INK, { 'stroke-width': 1.1 });
    // Group head, portafilter handle, drip tray, the cup.
    s += path(rr(x + w * 0.28, y + 14 * k, w * 0.44, 4 * k, 1.5 * k), C.chromeShade, { 'stroke-width': 1.4 });
    s += path(rr(x + w * 0.58, y + 15 * k, w * 0.6, 3 * k, 1.5 * k), '#2f2a28', { 'stroke-width': 1.2 });
    s += path(rr(x + 2 * k, m.y - 4 * k, w - 4 * k, 3.4 * k, 1 * k), C.chrome, { 'stroke-width': 1.3 });
    s += path(`M${n(m.x - 3.6 * k)},${n(m.y - 10.5 * k)}h${n(7.2 * k)}l-1,${n(6 * k)}h${n(-5.2 * k)}z`, '#ffffff', { 'stroke-width': 1.2 });
    s += path(`M${n(m.x + 3.4 * k)},${n(m.y - 9.4 * k)}q${n(3 * k)},${n(1 * k)} 0,${n(3.6 * k)}`, 'none', { 'stroke-width': 1.2 });
    // Steam wand.
    s += path(`M${n(x + w)},${n(y + 12 * k)}q${n(4 * k)},${n(2 * k)} ${n(3 * k)},${n(14 * k)}`, 'none', { stroke: INK, 'stroke-width': 3.6 });
    s += path(`M${n(x + w)},${n(y + 12 * k)}q${n(4 * k)},${n(2 * k)} ${n(3 * k)},${n(14 * k)}`, 'none', { stroke: C.chrome, 'stroke-width': 1.6 });
    STEAM.push({ x: m.x, y: m.y - 10.5 * k, k, z: LAYOUT.counter.z1 });
  }
  // Kettle: cream enamel dome, dark handle, a spout.
  {
    const kt = at(-3.07, 0.5, topY);
    const k = kt.k;
    s += path(`M${n(kt.x - 6 * k)},${n(kt.y - 11 * k)}l${n(-7 * k)},${n(-6 * k)}l${n(1.5 * k)},${n(-1.6 * k)}l${n(8 * k)},${n(4 * k)}`, '#f4ede0', { 'stroke-width': 1.3 });
    s += path(`M${n(kt.x - 9 * k)},${n(kt.y)}C${n(kt.x - 11 * k)},${n(kt.y - 16 * k)} ${n(kt.x + 11 * k)},${n(kt.y - 16 * k)} ${n(kt.x + 9 * k)},${n(kt.y)}Z`, '#f4ede0', { 'stroke-width': 1.6 });
    s += path(`M${n(kt.x - 9 * k)},${n(kt.y - 3 * k)}h${n(18 * k)}`, 'none', { stroke: '#3f6e8c', 'stroke-width': 2 });
    s += path(`M${n(kt.x - 6 * k)},${n(kt.y - 13 * k)}q${n(6 * k)},${n(-12 * k)} ${n(12 * k)},0`, 'none', { stroke: '#3a2e2a', 'stroke-width': 3 });
    s += circle(kt.x, kt.y - 12.8 * k, 1.8 * k, '#3a2e2a', { stroke: 'none' });
  }

  // ---- The hanging mug shelf.
  {
    const x0 = -4.1, x1 = -3.04, z0 = 0.22, z1 = 0.46, y0 = 1.5, y1 = 1.54;
    let sh = '';
    for (const rx of [x0 + 0.08, x1 - 0.08]) {
      const [ax, ay] = P(rx, ROOM.height, (z0 + z1) / 2);
      const [bx, by] = P(rx, y1, (z0 + z1) / 2);
      sh += line(ax, ay, bx, by, '#3b3e46', { stroke: '#3b3e46', 'stroke-width': 2 });
    }
    // Hooks and mugs hanging under the plank.
    const under = [[-3.94, '#f08a6c'], [-3.74, '#ffffff'], [-3.54, '#7fb8e0'], [-3.34, '#f2b33d'], [-3.16, '#9ed8c6']];
    for (const [mxm, col] of under) {
      const a = at(mxm, z1 - 0.06, y0);
      const k = a.k;
      sh += line(a.x, a.y, a.x, a.y + 3 * k, INK, { 'stroke-width': 1.2 });
      sh += path(rr(a.x - 4.5 * k, a.y + 3 * k, 9 * k, 9.5 * k, 2 * k), col, { 'stroke-width': 1.3 });
      sh += path(`M${n(a.x + 4.4 * k)},${n(a.y + 5 * k)}q${n(3.6 * k)},${n(1 * k)} 0,${n(5 * k)}`, 'none', { 'stroke-width': 1.3 });
    }
    sh += box(x0, x1, y0, y1, z0, z1, { bottom: '#b07e4f', front: '#c9945e', side: '#b8875a' });
    // Standing on top: mugs, a coffee-bean jar, a tiny plant.
    const top = [[-4.0, 'mug', '#ffffff'], [-3.82, 'jar'], [-3.6, 'mug', '#d9483b'], [-3.44, 'mug', '#3f6e8c'], [-3.24, 'plant']];
    for (const [mx2, kind, col] of top) {
      const a = at(mx2, (z0 + z1) / 2, y1);
      const k = a.k;
      if (kind === 'mug') {
        sh += path(rr(a.x - 4.5 * k, a.y - 9.5 * k, 9 * k, 9.5 * k, 1.8 * k), col, { 'stroke-width': 1.3 });
        sh += path(`M${n(a.x + 4.4 * k)},${n(a.y - 7.5 * k)}q${n(3.6 * k)},${n(1 * k)} 0,${n(5 * k)}`, 'none', { 'stroke-width': 1.3 });
        if (col === '#ffffff') for (let i = 0; i < 3; i++) sh += circle(a.x - 2 * k + i * 2.2 * k, a.y - 5 * k - (i % 2) * 2 * k, 0.9 * k, '#f08a6c', { stroke: 'none' });
      } else if (kind === 'jar') {
        sh += path(rr(a.x - 5 * k, a.y - 14 * k, 10 * k, 14 * k, 2 * k), 'rgba(220,235,240,0.7)', { 'stroke-width': 1.3 });
        sh += path(rr(a.x - 4 * k, a.y - 9 * k, 8 * k, 8.5 * k, 1.5 * k), '#6b4630', { stroke: 'none' });
        sh += path(rr(a.x - 5.5 * k, a.y - 16.5 * k, 11 * k, 3 * k, 1 * k), '#c9945e', { 'stroke-width': 1.2 });
      } else {
        sh += pot(a.x, a.y, k, 9, 7);
        sh += leafCluster(a.x, a.y - 6 * k, k, R, 7, 7, 3);
      }
    }
    s += sh;
  }
  return g(s, ink(1.8));
}

// ---------------------------------------------------------------------------
// Desks

const STEAM = [];
const SCREENS = [];
const LAMPS = [];

function monitor(cx, by, k, wcm, hcm, screenArt, opts = {}) {
  const standH = (opts.standH ?? 10) * k;
  const bw = wcm * k, bh = hcm * k;
  const x = cx - bw / 2, y = by - standH - bh;
  let body = '';
  body += ellipse(cx, by - 1.2 * k, 9 * k, 2.4 * k, '#2d3036', { 'stroke-width': 1.5 });
  body += path(rr(cx - 2.2 * k, y + bh - 2 * k, 4.4 * k, standH, 1.2 * k), '#3b3e46', { 'stroke-width': 1.4 });
  body += path(rr(x, y, bw, bh, 1.6 * k), '#2a2d33', { 'stroke-width': 2 });
  body += circle(x + bw - 3 * k, y + bh - 1.4 * k, 0.8 * k, opts.led || '#8be08b', { stroke: 'none', class: 'led' });
  const sx = x + 1.2 * k, sy = y + 1.2 * k, sw = bw - 2.4 * k, sh = bh - 3.2 * k;
  SCREENS.push({ x: sx, y: sy, w: sw, h: sh, glow: opts.glow || '#bfe6ff', art: screenArt(sx, sy, sw, sh, k) });
  return { body, x, y, w: bw, h: bh };
}

function spreadsheet(x, y, w, h, k) {
  let s = rect(x, y, w, h, '#f6faf4');
  s += rect(x, y, w, h * 0.13, '#3f7d5a');
  for (let i = 0; i < 4; i++) s += circle(x + 3 * k + i * 2.6 * k, y + h * 0.065, 0.7 * k, '#d9efdf');
  const rows = 9, cols = 6;
  for (let r = 1; r < rows; r++) s += line(x, y + h * 0.13 + (r * h * 0.87) / rows, x + w, y + h * 0.13 + (r * h * 0.87) / rows, '#cfe1d4', { 'stroke-width': 0.8 });
  for (let c = 1; c < cols; c++) s += line(x + (c * w) / cols, y + h * 0.13, x + (c * w) / cols, y + h, '#cfe1d4', { 'stroke-width': 0.8 });
  const R = rng(3);
  for (let r = 1; r < rows; r++) for (let c = 1; c < cols - 2; c++) {
    if (R() < 0.75) s += rect(x + (c * w) / cols + 1.5, y + h * 0.13 + (r * h * 0.87) / rows + 2, (w / cols) * (0.3 + R() * 0.5), 1.6, '#7a9c86');
  }
  s += rect(x + (2 * w) / cols, y + h * 0.13 + (4 * h * 0.87) / rows, w / cols, (h * 0.87) / rows, 'rgba(242,179,61,0.55)');
  // A little bar chart in the corner.
  for (let i = 0; i < 4; i++) {
    const bh = h * (0.12 + i * 0.07);
    s += rect(x + w * 0.72 + i * w * 0.06, y + h * 0.92 - bh, w * 0.04, bh, i === 3 ? '#f2b33d' : '#5aa874');
  }
  return s;
}

function calendarScreen(x, y, w, h, k) {
  let s = rect(x, y, w, h, '#fffaf5');
  s += rect(x, y, w, h * 0.14, '#f08a6c');
  s += rect(x, y + h * 0.14, w * 0.26, h * 0.86, '#fdeee6');
  for (let i = 0; i < 5; i++) {
    const ry = y + h * 0.2 + i * h * 0.15;
    s += rect(x + w * 0.03, ry, w * 0.2, h * 0.1, i === 1 ? '#ffd7c9' : '#ffffff');
    s += rect(x + w * 0.05, ry + h * 0.035, w * 0.04, h * 0.035, '#f08a6c');
    s += rect(x + w * 0.11, ry + h * 0.03, w * 0.1, 1.2, '#c9a8a0');
  }
  const gx = x + w * 0.28, gw = w * 0.7, gy = y + h * 0.18, gh = h * 0.78;
  for (let c = 0; c <= 5; c++) s += line(gx + (c * gw) / 5, gy, gx + (c * gw) / 5, gy + gh, '#f1ddd4', { 'stroke-width': 0.8 });
  for (let r = 0; r <= 4; r++) s += line(gx, gy + (r * gh) / 4, gx + gw, gy + (r * gh) / 4, '#f1ddd4', { 'stroke-width': 0.8 });
  const ev = [[0, 0.3, 0.2, '#9ed8c6'], [1, 0.1, 0.3, '#f2b33d'], [2, 0.5, 0.25, '#f08a6c'], [3, 0.2, 0.18, '#7fb8e0'], [4, 0.6, 0.22, '#b7a1d6'], [1, 0.65, 0.2, '#9ed8c6']];
  for (const [c, t, d, col] of ev) s += path(rr(gx + (c * gw) / 5 + 1.2, gy + gh * t, gw / 5 - 2.4, gh * d, 1.2), col);
  return s;
}

function statusScreen(x, y, w, h, k, variant) {
  let s = rect(x, y, w, h, '#1d2740');
  s += rect(x, y, w, h * 0.12, '#27345a');
  s += circle(x + 3 * k, y + h * 0.06, 0.8 * k, '#7fb8e0');
  if (variant === 0) {
    const cols = ['#6fdc8c', '#6fdc8c', '#f2c94c', '#6fdc8c', '#6fdc8c', '#6fdc8c'];
    for (let i = 0; i < 6; i++) {
      const ry = y + h * 0.2 + i * h * 0.13;
      s += circle(x + w * 0.08, ry + 2, 1.6, cols[i]);
      s += rect(x + w * 0.15, ry + 1, w * (0.35 + ((i * 37) % 30) / 100), 1.6, '#8fa3c8');
      s += rect(x + w * 0.78, ry + 1, w * 0.14, 1.6, cols[i] === '#f2c94c' ? '#f2c94c' : '#4f6a9a');
    }
  } else {
    const ptsL = [];
    for (let i = 0; i <= 12; i++) ptsL.push([x + w * 0.06 + (i * w * 0.88) / 12, y + h * 0.5 - Math.sin(i * 0.9) * h * 0.12 - (i % 3) * h * 0.03]);
    s += pline(ptsL, '#7fe0ff', { 'stroke-width': 1.4, fill: 'none' });
    s += pline(ptsL.map(([a, b]) => [a, b + h * 0.12]), '#b7a1d6', { 'stroke-width': 1.1, fill: 'none' });
    for (let i = 0; i < 4; i++) s += rect(x + w * 0.06, y + h * 0.7 + i * h * 0.065, w * (0.25 + ((i * 29) % 40) / 100), 1.4, i === 2 ? '#6fdc8c' : '#6d84b5');
    // Ymir's snowflake in the corner.
    const fx = x + w * 0.86, fy = y + h * 0.82, r = 2.6 * k;
    for (let i = 0; i < 3; i++) {
      const a = (i * Math.PI) / 3;
      s += line(fx - Math.cos(a) * r, fy - Math.sin(a) * r, fx + Math.cos(a) * r, fy + Math.sin(a) * r, '#cfeaff', { stroke: '#cfeaff', 'stroke-width': 1 });
    }
  }
  return s;
}

/** The shared desk: oak top, slim dark legs, a cream drawer pedestal. */
function deskFrame(slot, pedestalSide = 1) {
  const x0 = slot.x - DESK.width / 2, x1 = slot.x + DESK.width / 2;
  const z0 = DESK.z0, z1 = DESK.z0 + DESK.depth, top = DESK.height;
  let s = '';
  const legW = 0.035;
  const legCol = { front: C.metal, side: '#2c2e35' };
  const px0 = pedestalSide > 0 ? x1 - 0.4 : x0 + 0.02;
  const px1 = pedestalSide > 0 ? x1 - 0.02 : x0 + 0.4;
  // Back legs, then the pedestal, then the open-side front leg.
  const legX = pedestalSide > 0 ? x0 + 0.03 : x1 - 0.03 - legW;
  s += box(legX, legX + legW, 0, top - 0.035, z0 + 0.04, z0 + 0.04 + legW, legCol);
  s += box(px0, px1, 0.02, top - 0.035, z0 + 0.03, z1 - 0.03, { side: C.creamSide, front: C.cream, top: C.cream });
  const [fx, fy, fw, fh] = face(px0, px1, 0.02, top - 0.035, z1 - 0.03);
  for (let i = 0; i < 3; i++) {
    const dy = fy + (fh * i) / 3;
    s += path(rr(fx + 3, dy + 3, fw - 6, fh / 3 - 5, 2), '#f9f3e8', { 'stroke-width': 1.4 });
    s += path(rr(fx + fw * 0.4, dy + fh / 6 - 1.5, fw * 0.2, 3, 1.5), '#c9a26c', { 'stroke-width': 1 });
  }
  s += box(legX, legX + legW, 0, top - 0.035, z1 - 0.06, z1 - 0.06 + legW, legCol);
  // Top slab.
  s += box(x0, x1, top - 0.035, top, z0, z1, { top: C.oakTop, side: C.oakSide, front: C.oakEdge });
  return g(s, ink(2));
}

/** A desk mat on the desk top (a quad). */
const deskMat = (x0, x1, z0, z1, fill) => poly([P(x0, DESK.height + 0.002, z0), P(x1, DESK.height + 0.002, z0), P(x1, DESK.height + 0.002, z1), P(x0, DESK.height + 0.002, z1)], fill, { 'stroke-width': 1.4 });

function bookStack(cx, by, k, books) {
  let s = '';
  let y = by;
  for (const [wcm, hcm, col, dx = 0] of books) {
    s += path(rr(cx - (wcm * k) / 2 + dx * k, y - hcm * k, wcm * k, hcm * k, 0.8 * k), col, { 'stroke-width': 1.4 });
    s += path(`M${n(cx - (wcm * k) / 2 + dx * k + 1.5 * k)},${n(y - hcm * k * 0.5)}h${n(wcm * k - 3 * k)}`, 'none', { stroke: 'rgba(255,236,170,0.8)', 'stroke-width': 1 });
    y -= hcm * k;
  }
  return s;
}

function erwinDesk(slot) {
  const R = rng(41);
  let s = deskFrame(slot, -1);
  s += deskMat(slot.x - 0.3, slot.x + 0.28, 0.38, 0.7, '#3f7d5a');
  // Banker's lamp: brass base, green glass shade (it glows at night).
  {
    const a = at(slot.x + 0.42, 0.52);
    const k = a.k;
    s += ellipse(a.x, a.y - 1.4 * k, 9 * k, 2.6 * k, '#d9b25a', { 'stroke-width': 1.5 });
    s += path(`M${n(a.x - 1 * k)},${n(a.y - 2 * k)}V${n(a.y - 26 * k)}h${n(2 * k)}V${n(a.y - 2 * k)}z`, '#d9b25a', { 'stroke-width': 1.2 });
    s += path(`M${n(a.x - 15 * k)},${n(a.y - 26 * k)}q${n(15 * k)},${n(-12 * k)} ${n(30 * k)},0z`, '#2f7a55', { 'stroke-width': 1.8 });
    s += path(`M${n(a.x - 15 * k)},${n(a.y - 26 * k)}h${n(30 * k)}`, 'none', { stroke: '#d9b25a', 'stroke-width': 2.2 });
    s += path(`M${n(a.x - 9 * k)},${n(a.y - 30 * k)}q${n(6 * k)},${n(-5 * k)} ${n(14 * k)},${n(-3 * k)}`, 'none', { stroke: '#7fc9a0', 'stroke-width': 1.6 });
    s += line(a.x + 8 * k, a.y - 26 * k, a.x + 8 * k, a.y - 19 * k, '#d9b25a', { 'stroke-width': 1 });
    s += circle(a.x + 8 * k, a.y - 18.5 * k, 0.9 * k, '#d9b25a', { stroke: 'none' });
    LAMPS.push({ kind: 'banker', x: a.x, y: a.y - 26 * k, k, pool: at(slot.x + 0.3, 0.6) });
  }
  // Monitor with a spreadsheet, a sticky note on its bezel.
  {
    const a = at(slot.x - 0.36, 0.3);
    const m = monitor(a.x, a.y, a.k, 46, 28, spreadsheet);
    s += m.body;
    s += path(rr(m.x + m.w - 6 * a.k, m.y + 1.5 * a.k, 5 * a.k, 5 * a.k, 0.6), '#fff27a', { 'stroke-width': 1.1, transform: `rotate(6 ${n(m.x + m.w - 3.5 * a.k)} ${n(m.y + 4 * a.k)})` });
  }
  // Ledgers stacked, a pen cup, a succulent, the coin jar, the calculator.
  {
    const a = at(slot.x + 0.3, 0.32);
    s += bookStack(a.x, a.y, a.k, [[22, 3.4, '#3f6e5a'], [20, 3, '#8a3b3b', 1], [21, 3.2, '#2f4858', -0.6], [18, 2.6, '#c8a25a', 0.4]]);
  }
  {
    const a = at(slot.x + 0.1, 0.24);
    const k = a.k;
    s += path(rr(a.x - 3.6 * k, a.y - 10 * k, 7.2 * k, 10 * k, 1.2 * k), '#2f4858', { 'stroke-width': 1.3 });
    for (const [dx, hh, col] of [[-1.6, 17, '#f2b33d'], [0.6, 19, '#d9483b'], [2, 16, '#3f7d5a']]) s += line(a.x + dx * k, a.y - 9 * k, a.x + dx * k * 1.6, a.y - hh * k, col, { stroke: col, 'stroke-width': 2 });
  }
  {
    const a = at(slot.x + 0.38, 0.6);
    const k = a.k;
    s += path(rr(a.x - 5 * k, a.y - 12 * k, 10 * k, 12 * k, 3 * k), 'rgba(210,235,240,0.75)', { 'stroke-width': 1.4 });
    for (let i = 0; i < 9; i++) s += ellipse(a.x - 3 * k + (i % 3) * 3 * k, a.y - 2 * k - Math.floor(i / 3) * 1.8 * k, 1.6 * k, 0.7 * k, i % 4 ? '#e8c04f' : '#c9ccd4', { 'stroke-width': 0.7 });
    s += path(rr(a.x - 4.2 * k, a.y - 14.5 * k, 8.4 * k, 3 * k, 1 * k), '#c99a62', { 'stroke-width': 1.2 });
    s += path(`M${n(a.x - 3 * k)},${n(a.y - 10 * k)}v${n(6 * k)}`, 'none', { stroke: 'rgba(255,255,255,0.8)', 'stroke-width': 1.4 });
  }
  {
    const a = at(slot.x - 0.36, 0.64);
    const k = a.k;
    s += path(rr(a.x - 6 * k, a.y - 13 * k, 12 * k, 13 * k, 1.4 * k), '#ece3cf', { 'stroke-width': 1.5 });
    s += path(rr(a.x - 4.6 * k, a.y - 11.6 * k, 9.2 * k, 3 * k, 0.6 * k), '#a9c7a0', { 'stroke-width': 1 });
    for (let r = 0; r < 3; r++) for (let c = 0; c < 4; c++) s += path(rr(a.x - 4.8 * k + c * 2.5 * k, a.y - 7.4 * k + r * 2.3 * k, 1.8 * k, 1.5 * k, 0.4 * k), c === 3 ? '#f08a6c' : '#fbf8f1', { 'stroke-width': 0.7 });
    // Its paper tape curling over the back.
    s += path(`M${n(a.x - 3 * k)},${n(a.y - 13 * k)}q${n(1 * k)},${n(-9 * k)} ${n(6 * k)},${n(-8 * k)}q${n(4 * k)},${n(1 * k)} ${n(2 * k)},${n(5 * k)}`, '#fffdf6', { 'stroke-width': 1.1 });
  }
  {
    const a = at(slot.x + 0.38, 0.2);
    s += pot(a.x, a.y, a.k, 9, 7, '#f4ede0', '#cfc4b6', '#fbf7ef');
    s += leafCluster(a.x, a.y - 6 * a.k, a.k, R, 8, 6, 2.8, ['#8fc9a0', '#6fae8a', '#a9d8b4']);
  }
  return s;
}

function joyDesk(slot) {
  const R = rng(43);
  let s = deskFrame(slot, 1);
  s += deskMat(slot.x - 0.3, slot.x + 0.3, 0.4, 0.7, '#f6cdbd');
  // Monitor with her calendar, pastel sticky notes.
  {
    const a = at(slot.x + 0.22, 0.3);
    const m = monitor(a.x, a.y, a.k, 46, 28, calendarScreen, { glow: '#ffe1d4' });
    s += m.body;
    s += path(rr(m.x + 1.5 * a.k, m.y - 2 * a.k, 5 * a.k, 5 * a.k, 0.6), '#ffb7c5', { 'stroke-width': 1.1, transform: `rotate(-8 ${n(m.x + 4 * a.k)} ${n(m.y)})` });
    s += path(rr(m.x + m.w - 5.5 * a.k, m.y + m.h - 7 * a.k, 5 * a.k, 5 * a.k, 0.6), '#bfe9d9', { 'stroke-width': 1.1, transform: `rotate(7 ${n(m.x + m.w - 3 * a.k)} ${n(m.y + m.h - 4.5 * a.k)})` });
  }
  // The desk calendar shows today's date (setState fills it in).
  {
    const a = at(slot.x - 0.3, 0.38);
    const k = a.k;
    s += path(`M${n(a.x - 9 * k)},${n(a.y)}L${n(a.x - 7 * k)},${n(a.y - 14 * k)}H${n(a.x + 7 * k)}L${n(a.x + 9 * k)},${n(a.y)}Z`, '#fbf8f1', { 'stroke-width': 1.5 });
    s += path(`M${n(a.x - 7 * k)},${n(a.y - 14 * k)}H${n(a.x + 7 * k)}L${n(a.x + 7.4 * k)},${n(a.y - 10.5 * k)}H${n(a.x - 7.4 * k)}Z`, '#f08a6c', { 'stroke-width': 1.2 });
    for (let i = 0; i < 4; i++) s += circle(a.x - 4.5 * k + i * 3 * k, a.y - 14 * k, 0.8 * k, '#8a8f99', { stroke: 'none' });
    s += text(a.x, a.y - 11.5 * k, 'nov', { id: 'cal-month', 'font-size': n(2.8 * k), 'text-anchor': 'middle', fill: '#ffffff', 'font-weight': 700, 'font-family': 'var(--font)', stroke: 'none' });
    s += text(a.x, a.y - 2.6 * k, '26', { id: 'cal-day', 'font-size': n(7.2 * k), 'text-anchor': 'middle', fill: '#3a302b', 'font-weight': 700, 'font-family': 'var(--font)', stroke: 'none' });
  }
  // Letter tray with envelopes (one sealed with a heart).
  {
    const a = at(slot.x - 0.1, 0.28);
    const k = a.k;
    let t = '';
    for (const lvl of [0, 1]) {
      const yy = a.y - lvl * 8 * k;
      t += path(rr(a.x - 11 * k, yy - 7.5 * k, 22 * k, 4.5 * k, 1 * k), lvl ? '#fdf3e3' : '#f4e4cc', { 'stroke-width': 1.2, transform: `rotate(${lvl ? -3 : 2} ${n(a.x)} ${n(yy - 5 * k)})` });
      t += path(`M${n(a.x - 12 * k)},${n(yy - 4 * k)}h${n(24 * k)}v${n(-1.2 * k)}`, 'none', { stroke: '#c9a26c', 'stroke-width': 1.6 });
    }
    t += line(a.x - 12 * k, a.y, a.x - 12 * k, a.y - 12 * k, '#c9a26c', { stroke: '#c9a26c', 'stroke-width': 1.4 });
    t += line(a.x + 12 * k, a.y, a.x + 12 * k, a.y - 12 * k, '#c9a26c', { stroke: '#c9a26c', 'stroke-width': 1.4 });
    t += circle(a.x + 3 * k, a.y - 14 * k, 1.3 * k, '#d9483b', { stroke: 'none' });
    t += path(`M${n(a.x - 4 * k)},${n(a.y - 6.5 * k)}l${n(3 * k)},${n(1.4 * k)}l${n(3 * k)},${n(-1.4 * k)}`, 'none', { stroke: '#c9a26c', 'stroke-width': 0.9 });
    s += t;
  }
  // Little flowers in a jar.
  {
    const a = at(slot.x - 0.36, 0.64);
    const k = a.k;
    const stems = [[-3, -20, '#ffb7c5'], [0, -24, '#fff27a'], [3, -19, '#ffffff'], [1.5, -16, '#f08a6c']];
    for (const [dx, hh, col] of stems) {
      s += path(`M${n(a.x)},${n(a.y - 8 * k)}Q${n(a.x + dx * k * 0.5)},${n(a.y - 14 * k)} ${n(a.x + dx * k)},${n(a.y + hh * k)}`, 'none', { stroke: '#5b8f45', 'stroke-width': 1.3 });
      for (let i = 0; i < 5; i++) {
        const ang = (i * Math.PI * 2) / 5;
        s += circle(a.x + dx * k + Math.cos(ang) * 1.6 * k, a.y + hh * k + Math.sin(ang) * 1.6 * k, 1.3 * k, col, { 'stroke-width': 0.8 });
      }
      s += circle(a.x + dx * k, a.y + hh * k, 0.9 * k, '#f2b33d', { stroke: 'none' });
    }
    s += path(`M${n(a.x - 3.6 * k)},${n(a.y)}h${n(7.2 * k)}l${n(-0.6 * k)},${n(-9 * k)}h${n(-6 * k)}z`, 'rgba(200,230,240,0.75)', { 'stroke-width': 1.3 });
    s += path(`M${n(a.x - 2 * k)},${n(a.y - 8 * k)}v${n(6 * k)}`, 'none', { stroke: 'rgba(255,255,255,0.9)', 'stroke-width': 1.2 });
  }
  // Pen cup with a pencil and a feather pen.
  {
    const a = at(slot.x + 0.4, 0.62);
    const k = a.k;
    s += path(rr(a.x - 3.4 * k, a.y - 9 * k, 6.8 * k, 9 * k, 1.4 * k), '#9ed8c6', { 'stroke-width': 1.3 });
    s += line(a.x - 1 * k, a.y - 8 * k, a.x - 3 * k, a.y - 18 * k, '#f2b33d', { stroke: '#f2b33d', 'stroke-width': 2.2 });
    s += path(`M${n(a.x + 1 * k)},${n(a.y - 8 * k)}q${n(2 * k)},${n(-8 * k)} ${n(6 * k)},${n(-12 * k)}q${n(-1 * k)},${n(7 * k)} ${n(-5 * k)},${n(11 * k)}z`, '#fbf6ee', { 'stroke-width': 1 });
  }
  return s;
}

function ymirDesk(slot) {
  const R = rng(47);
  let s = deskFrame(slot, 1);
  s += deskMat(slot.x - 0.32, slot.x + 0.3, 0.42, 0.7, '#cfe3f2');
  // Two monitors with status boards; tiny status LEDs on the bezels.
  {
    const a = at(slot.x - 0.27, 0.32);
    const m = monitor(a.x, a.y, a.k, 38, 25, (x, y, w, h, k) => statusScreen(x, y, w, h, k, 0), { glow: '#bfe0ff', led: '#6fdc8c' });
    s += m.body;
    const b = at(slot.x + 0.17, 0.32);
    const m2 = monitor(b.x, b.y, b.k, 38, 25, (x, y, w, h, k) => statusScreen(x, y, w, h, k, 1), { glow: '#bfe0ff', led: '#7fe0ff' });
    s += m2.body;
    // Cables dropping behind the desk.
    s += path(`M${n(a.x)},${n(a.y - 2)}q${n(20)},${n(-6)} ${n(34)},${n(30)}`, 'none', { stroke: '#2d3036', 'stroke-width': 1.6, opacity: 0.8 });
  }
  // A mini server with blinking lights.
  {
    const a = at(slot.x + 0.4, 0.28);
    const k = a.k;
    s += path(rr(a.x - 5 * k, a.y - 20 * k, 10 * k, 20 * k, 1.4 * k), '#e9eef4', { 'stroke-width': 1.5 });
    for (let i = 0; i < 4; i++) {
      s += line(a.x - 3.4 * k, a.y - 17 * k + i * 3.2 * k, a.x + 1 * k, a.y - 17 * k + i * 3.2 * k, '#b9c4d6', { stroke: '#b9c4d6', 'stroke-width': 1 });
      s += circle(a.x + 3 * k, a.y - 17 * k + i * 3.2 * k, 0.8 * k, i === 2 ? '#f2c94c' : '#6fdc8c', { stroke: 'none', class: 'led' });
    }
  }
  // The snowflake mug (its steam is in the actors layer).
  {
    const a = at(slot.x + 0.36, 0.62);
    const k = a.k;
    s += path(rr(a.x - 4.6 * k, a.y - 10 * k, 9.2 * k, 10 * k, 1.8 * k), '#f7fbff', { 'stroke-width': 1.4 });
    s += path(`M${n(a.x + 4.5 * k)},${n(a.y - 8 * k)}q${n(4 * k)},${n(1 * k)} 0,${n(5.6 * k)}`, 'none', { 'stroke-width': 1.4 });
    const fx = a.x - 0.3 * k, fy = a.y - 5.2 * k, r = 2.6 * k;
    for (let i = 0; i < 3; i++) {
      const ang = (i * Math.PI) / 3;
      s += line(fx - Math.cos(ang) * r, fy - Math.sin(ang) * r, fx + Math.cos(ang) * r, fy + Math.sin(ang) * r, '#7fb8e0', { stroke: '#7fb8e0', 'stroke-width': 1.1 });
    }
    STEAM.push({ x: a.x, y: a.y - 10 * k, k, z: 0.62 });
  }
  // A small air plant in a glass sphere.
  {
    const a = at(slot.x - 0.38, 0.62);
    const k = a.k;
    s += circle(a.x, a.y - 6 * k, 6 * k, 'rgba(210,235,245,0.6)', { 'stroke-width': 1.3 });
    s += leafCluster(a.x, a.y - 3 * k, k, R, 7, 7, 2.8, ['#a7c9a0', '#8fb89a', '#c3dbb4']);
    s += path(`M${n(a.x - 3 * k)},${n(a.y - 9 * k)}q${n(1 * k)},${n(-2 * k)} ${n(3 * k)},${n(-2.4 * k)}`, 'none', { stroke: 'rgba(255,255,255,0.9)', 'stroke-width': 1.3 });
  }
  return s;
}

function vacantDesk(slot) {
  let s = deskFrame(slot, slot.x < 0 ? -1 : 1);
  // "Reservado" tent card.
  {
    const a = at(slot.x + 0.08, 0.5);
    const k = a.k;
    s += path(`M${n(a.x - 12 * k)},${n(a.y)}L${n(a.x - 11 * k)},${n(a.y - 8.5 * k)}H${n(a.x + 11 * k)}L${n(a.x + 12 * k)},${n(a.y)}Z`, '#fffdf8', { 'stroke-width': 1.5 });
    s += path(`M${n(a.x - 11 * k)},${n(a.y - 8.5 * k)}H${n(a.x + 11 * k)}`, 'none', { stroke: '#f2b33d', 'stroke-width': 1.8 });
    s += text(a.x, a.y - 2.6 * k, 'Reservado', { 'font-size': n(4 * k), 'text-anchor': 'middle', fill: '#6b5d52', 'font-weight': 700, 'font-family': 'var(--font)', stroke: 'none', 'letter-spacing': '0.3' });
  }
  // A sprout in a little pot, a closed notebook.
  {
    const a = at(slot.x - 0.26, 0.4);
    s += sprout(a.x, a.y, a.k);
    const b = at(slot.x + 0.32, 0.32);
    s += bookStack(b.x, b.y, b.k, [[17, 2, '#e9d6b8']]);
  }
  return s;
}

function desks() {
  const order = [...DESK_SLOTS].sort((a, b) => Math.abs(b.x) - Math.abs(a.x));
  let s = '';
  for (const slot of order) {
    if (slot.vacant) s += vacantDesk(slot);
    else if (slot.id === 'erwin') s += erwinDesk(slot);
    else if (slot.id === 'joy') s += joyDesk(slot);
    else s += ymirDesk(slot);
  }
  return g(s, ink(1.6));
}

// ---------------------------------------------------------------------------
// Lounge: the bookshelf, the rug

function bookshelf() {
  const R = rng(57);
  const B = LAYOUT.bookshelf;
  const zf = B.z1;
  const t = 0.03;
  const shelves = [0.1, 0.46, 0.83, 1.2, 1.57, 1.93, B.h - t];
  let s = '';
  // Carcass: back panel, the visible outer side, the frame.
  s += box(B.x0, B.x1, 0, B.h, B.z0, zf, { side: '#a7774c' });
  const [bx, by, bw, bh] = face(B.x0 + t, B.x1 - t, 0, B.h, B.z0 + 0.01);
  s += rect(bx, by, bw, bh, '#8f6544', { stroke: 'none' });
  let books = '';
  for (let i = 0; i < shelves.length - 1; i++) {
    const y0 = shelves[i] + t, y1 = shelves[i + 1];
    // The compartment's right inner wall and its floor (shelf top) in depth.
    books += poly([P(B.x1 - t, y0, B.z0), P(B.x1 - t, y0, zf), P(B.x1 - t, y1, zf), P(B.x1 - t, y1, B.z0)], '#9c6f48', { stroke: 'none' });
    if (y0 < CAMERA.height) books += poly([P(B.x0 + t, y0, B.z0), P(B.x1 - t, y0, B.z0), P(B.x1 - t, y0, zf), P(B.x0 + t, y0, zf)], '#b98a5c', { stroke: 'none' });
    else books += poly([P(B.x0 + t, y1, B.z0), P(B.x1 - t, y1, B.z0), P(B.x1 - t, y1, zf), P(B.x0 + t, y1, zf)], '#7d5638', { stroke: 'none' });
    // Fill the shelf left to right.
    const zb = zf - 0.07;
    const k = K(zb);
    let X = B.x0 + t + 0.02;
    const end = B.x1 - t - 0.02;
    const maxH = (y1 - y0 - 0.03) * 100;
    const decorAt = R() < 0.75 ? 0.25 + R() * 0.5 : -1;
    let decorDone = false;
    while (X < end - 0.03) {
      const [px, base] = P(X, y0, zb);
      if (!decorDone && decorAt > 0 && (X - B.x0) / (B.x1 - B.x0) > decorAt) {
        decorDone = true;
        const kind = R.pick(['plant', 'stack', 'frame', 'jar', 'lean']);
        if (kind === 'plant') {
          books += pot(px + 6 * k, base, k, 10, 8, R.pick(['#f4ede0', '#7fb8e0', C.terracotta]), '#bba', '#fbf7ef');
          books += leafCluster(px + 6 * k, base - 7 * k, k, R, 8, 8, 3.2);
          X += 0.14;
          continue;
        }
        if (kind === 'stack') {
          books += bookStack(px + 9 * k, base, k, [[18, 3, R.pick(BOOK_COLORS)], [16, 2.6, R.pick(BOOK_COLORS), 0.6], [17, 3.2, R.pick(BOOK_COLORS), -0.4]]);
          X += 0.2;
          continue;
        }
        if (kind === 'frame') {
          books += path(rr(px, base - 14 * k, 11 * k, 14 * k, 0.8 * k), '#f4ede0', { 'stroke-width': 1.4, transform: `rotate(-4 ${n(px + 5 * k)} ${n(base)})` });
          books += rect(px + 1.6 * k, base - 12.4 * k, 7.8 * k, 9 * k, '#9fd0ec', { stroke: 'none', transform: `rotate(-4 ${n(px + 5 * k)} ${n(base)})` });
          books += circle(px + 4 * k, base - 9 * k, 1.5 * k, '#f08a6c', { stroke: 'none', transform: `rotate(-4 ${n(px + 5 * k)} ${n(base)})` });
          X += 0.13;
          continue;
        }
        if (kind === 'jar') {
          books += path(rr(px, base - 11 * k, 9 * k, 11 * k, 3 * k), R.pick(['#e9d6b8', '#9ed8c6', '#f7c8b8']), { 'stroke-width': 1.3 });
          books += path(`M${n(px + 2 * k)},${n(base - 8 * k)}q${n(2.5 * k)},${n(-2 * k)} ${n(5 * k)},0`, 'none', { stroke: '#ffffff', 'stroke-width': 1.2 });
          X += 0.11;
          continue;
        }
        // A leaning book: tilted against the next one.
        const w = 3.2 * k, h = Math.min(maxH, 26) * k;
        const ang = -16 - R() * 8;
        books += path(rr(px + 6 * k, base - h, w, h, 0.6 * k), R.pick(BOOK_COLORS), { 'stroke-width': 1.3, transform: `rotate(${n(-ang)} ${n(px + 6 * k + w)} ${n(base)})` });
        X += 0.1;
        continue;
      }
      const wcm = 2.2 + R() * 3.2;
      const hcm = Math.min(maxH, 18 + R() * 12);
      const col = R.pick(BOOK_COLORS);
      const w = wcm * K(zb), h = hcm * K(zb);
      books += path(rr(px, base - h, w, h, 0.5), col, { 'stroke-width': 1.2 });
      // Spine bands, sometimes a label.
      const band = mix(col, '#ffffff', 0.45);
      if (R() < 0.7) books += rect(px + 0.8, base - h * 0.86, w - 1.6, Math.max(1.2, h * 0.04), band, { stroke: 'none' });
      if (R() < 0.6) books += rect(px + 0.8, base - h * 0.2, w - 1.6, Math.max(1.2, h * 0.035), band, { stroke: 'none' });
      if (R() < 0.35) books += rect(px + w * 0.25, base - h * 0.62, w * 0.5, h * 0.18, mix(col, '#2b2522', 0.25), { stroke: 'none' });
      X += wcm / 100 + 0.003;
    }
    // The shelf board's front edge.
    books += box(B.x0 + t, B.x1 - t, y1 - (i === shelves.length - 2 ? 0 : 0.0), y1 + (i === shelves.length - 2 ? 0 : t), zf - 0.02, zf, { front: '#b07e52' });
  }
  s += books;
  // Frame: the two posts and the top/bottom boards.
  s += box(B.x0, B.x0 + t, 0, B.h, B.z0, zf, { front: '#b98757', side: '#a7774c' });
  s += box(B.x1 - t, B.x1, 0, B.h, B.z0, zf, { front: '#b98757' });
  s += box(B.x0, B.x1, 0, 0.1, B.z0, zf, { front: '#a7774c', top: '#c49464' });
  s += box(B.x0, B.x1, B.h - t, B.h, B.z0, zf, { front: '#b98757' });
  // On top: a trailing plant and a little globe.
  {
    const a = at(B.x0 + 0.28, (B.z0 + zf) / 2, B.h);
    s += pot(a.x, a.y, a.k, 16, 12, '#f4ede0', '#cfc4b6', '#fbf7ef');
    s += leafCluster(a.x, a.y - 11 * a.k, a.k, R, 10, 12, 3.4);
    let tr = '';
    for (let i = 0; i < 7; i++) tr += path(leafPath(a.x - 7 * a.k - (i % 2) * 3, a.y + i * 9 * a.k, 6 * a.k, 1.6 + (i % 2 ? 0.7 : -0.5), 2.8 * a.k), i % 2 ? C.leafMid : C.leaf, { 'stroke-width': 1 });
    s += path(`M${n(a.x - 6 * a.k)},${n(a.y - 4)}q-8,${n(30 * a.k)} -2,${n(64 * a.k)}`, 'none', { stroke: '#4c7f45', 'stroke-width': 1.3 }) + tr;
    const b = at(B.x1 - 0.24, (B.z0 + zf) / 2, B.h);
    s += path(`M${n(b.x - 5 * b.k)},${n(b.y)}h${n(10 * b.k)}l${n(-2 * b.k)},${n(-4 * b.k)}h${n(-6 * b.k)}z`, '#c9a26c', { 'stroke-width': 1.3 });
    s += circle(b.x, b.y - 12 * b.k, 8 * b.k, '#7fb8e0', { 'stroke-width': 1.4 });
    s += path(`M${n(b.x - 5 * b.k)},${n(b.y - 16 * b.k)}q${n(4 * b.k)},${n(-2 * b.k)} ${n(6 * b.k)},${n(2 * b.k)}q${n(-1 * b.k)},${n(5 * b.k)} ${n(-5 * b.k)},${n(6 * b.k)}z`, '#9fd36b', { stroke: 'none' });
    s += path(`M${n(b.x + 9 * b.k)},${n(b.y - 12 * b.k)}a${n(9 * b.k)},${n(9 * b.k)} 0 0 1 ${n(-9 * b.k)},${n(9 * b.k)}`, 'none', { stroke: '#c9a26c', 'stroke-width': 1.6 });
  }
  return g(s, ink(1.6));
}

function rug() {
  const Rg = LAYOUT.rug;
  const q = (x0, x1, z0, z1, fill, a) => floorQuad(x0, x1, z0, z1, fill, a);
  let s = q(Rg.x0, Rg.x1, Rg.z0, Rg.z1, '#f4ead8', { 'stroke-width': 2 });
  s += q(Rg.x0 + 0.1, Rg.x1 - 0.1, Rg.z0 + 0.1, Rg.z1 - 0.1, '#e9806a', { stroke: 'none' });
  s += q(Rg.x0 + 0.16, Rg.x1 - 0.16, Rg.z0 + 0.16, Rg.z1 - 0.16, '#f4ead8', { stroke: 'none' });
  // A row of diamonds down the middle, and dotted inner borders.
  const cx = (Rg.x0 + Rg.x1) / 2;
  for (let z = Rg.z0 + 0.36; z < Rg.z1 - 0.3; z += 0.34) {
    s += poly([P(cx, 0, z - 0.14), P(cx + 0.28, 0, z), P(cx, 0, z + 0.14), P(cx - 0.28, 0, z)], '#2f8f86', { stroke: 'none' });
    s += poly([P(cx, 0, z - 0.07), P(cx + 0.14, 0, z), P(cx, 0, z + 0.07), P(cx - 0.14, 0, z)], '#f2b33d', { stroke: 'none' });
  }
  for (const side of [-1, 1]) {
    const x = cx + side * 0.68;
    for (let z = Rg.z0 + 0.3; z < Rg.z1 - 0.25; z += 0.2) s += poly([P(x, 0, z - 0.05), P(x + 0.06, 0, z), P(x, 0, z + 0.05), P(x - 0.06, 0, z)], '#e9806a', { stroke: 'none' });
  }
  // Fringe at both ends.
  let fr = '';
  for (let x = Rg.x0 + 0.04; x < Rg.x1; x += 0.07) {
    fr += line(...P(x, 0, Rg.z0), ...P(x, 0, Rg.z0 - 0.06), '#e4d6bd');
    fr += line(...P(x, 0, Rg.z1), ...P(x, 0, Rg.z1 + 0.06), '#e4d6bd');
  }
  s += g(fr, { stroke: '#d8c8aa', 'stroke-width': 1.6 });
  return g(s, ink(1.6));
}

// ---------------------------------------------------------------------------
// Pendant lamps

function pendants() {
  let s = '';
  for (const slot of DESK_SLOTS.filter((d) => !d.vacant)) {
    const x = slot.x, z = 0.66, yb = 2.12;
    const [cx, cy] = P(x, yb, z);
    const [, ty] = P(x, ROOM.height, z);
    const k = K(z);
    s += line(cx, ty, cx, cy - 15 * k, INK, { 'stroke-width': 1.4 });
    s += ellipse(cx, ty + 1, 4 * k, 1.4 * k, '#e8c46a', { 'stroke-width': 1.2 });
    s += path(rr(cx - 3 * k, cy - 18 * k, 6 * k, 5 * k, 1.5 * k), '#e8c46a', { 'stroke-width': 1.4 });
    s += path(`M${n(cx - 18 * k)},${n(cy)}C${n(cx - 17 * k)},${n(cy - 12 * k)} ${n(cx - 8 * k)},${n(cy - 15 * k)} ${n(cx)},${n(cy - 15 * k)}C${n(cx + 8 * k)},${n(cy - 15 * k)} ${n(cx + 17 * k)},${n(cy - 12 * k)} ${n(cx + 18 * k)},${n(cy)}Z`, '#f6efe1', { 'stroke-width': 2 });
    s += path(`M${n(cx - 12 * k)},${n(cy - 8 * k)}q${n(5 * k)},${n(-5 * k)} ${n(10 * k)},${n(-5.5 * k)}`, 'none', { stroke: '#ffffff', 'stroke-width': 2.2 });
    s += ellipse(cx, cy, 18 * k, 3.2 * k, '#d9cdb8', { 'stroke-width': 1.6 });
    LAMPS.push({ kind: 'pendant', x: cx, y: cy, k, pool: at(x, 0.5) });
  }
  return g(s, ink(1.6));
}

// ---------------------------------------------------------------------------
// Front props (actors layer): chairs, sofa, floor lamp, side table, steam

const CHAIR_COLORS = {
  erwin: ['#b06e43', '#83503b', '#c98a5a'],
  joy: ['#f3cdbd', '#d3a3a6', '#fbe2d6'],
  ymir: ['#dfe8f1', '#a9b8d4', '#f4f8fc'],
  vacant: ['#e5d8c4', '#bfae9d', '#f1e8da'],
};

/** Chair back + base, local units (origin = seat centre, 270 units per metre). */
function chairBackArt(cols) {
  const [c, shade, light] = cols;
  // Star base and casters (on the floor, 0.48 m below the seat).
  const fy = 130;
  let s = ellipse(0, fy + 2, 96, 18, 'url(#gContact)', { stroke: 'none' });
  s += path(`M-4,22V${fy - 18}h8V22z`, '#3b3e46');
  s += path(`M-2,24V${fy - 20}`, 'none', { stroke: '#8a8f9c', 'stroke-width': 2 });
  for (const [dx, dy] of [[-78, 6], [78, 6], [-46, 22], [46, 22], [0, -6]]) {
    s += path(`M0,${fy - 14}L${dx},${fy - 14 + dy}`, 'none', { stroke: INK, 'stroke-width': 9 });
    s += path(`M0,${fy - 14}L${dx},${fy - 14 + dy}`, 'none', { stroke: '#4a4e58', 'stroke-width': 5.4 });
    s += path(rr(dx - 6, fy - 14 + dy, 12, 10, 4.5), '#2f3238');
  }
  s += ellipse(0, fy - 15, 10, 4, '#3b3e46');
  // Seat's rear edge and the spine to the backrest.
  s += path(rr(-60, 2, 120, 17, 8), shade);
  s += path('M-7,6C-8,-10 -6,-22 -6,-30H6C6,-22 8,-10 7,6Z', '#3b3e46');
  // Armrests (posts + pad ends).
  for (const sgn of [-1, 1]) {
    s += path(`M${sgn * 58 - 4},12V-42h8V12z`, '#3b3e46');
    s += path(rr(sgn * 60 - 10, -52, 20, 11, 4), '#2f3238');
    s += path(`M${sgn * 60 - 7},-50h14`, 'none', { stroke: '#5c606c', 'stroke-width': 2 });
  }
  // Backrest: upholstered, with stitching and a soft shade at the bottom.
  s += path(rr(-50, -84, 100, 60, 24), c, { 'stroke-width': 2.6 });
  s += path('M-48,-50C-40,-34 40,-34 48,-50V-46C48,-30 36,-24 28,-24H-28C-36,-24 -48,-30 -48,-46Z', shade, { stroke: 'none', opacity: 0.55 });
  s += path(rr(-40, -75, 80, 42, 16), 'none', { stroke: light, 'stroke-width': 2, 'stroke-dasharray': '5 4' });
  s += path('M-32,-78C-16,-82 16,-82 32,-78', 'none', { stroke: light, 'stroke-width': 3.5, opacity: 0.9 });
  return g(s, ink(2.2));
}

function chairSeatArt(cols) {
  const [c, , light] = cols;
  let s = path('M-64,4C-62,-10 -58,-18 -52,-22H52C58,-18 62,-10 64,4Z', c, { 'stroke-width': 2.2 });
  s += path('M-44,-16H44', 'none', { stroke: light, 'stroke-width': 2 });
  return g(s, ink(2.2));
}

/** Make an actors-layer element: a div at z-index z holding an <svg>. */
export function makeActorEl(parent, { id, z, svg, viewBox, cls = '' }) {
  const el = document.createElement('div');
  el.className = `actor ${cls}`.trim();
  if (id) el.dataset.id = id;
  el.style.zIndex = String(Math.round(z));
  const [vx, vy, vw, vh] = viewBox;
  el.innerHTML = `<svg width="${n(vw)}" height="${n(vh)}" viewBox="${n(vx)} ${n(vy)} ${n(vw)} ${n(vh)}" style="left:${n(vx)}px;top:${n(vy)}px">${svg}</svg>`;
  parent.appendChild(el);
  return el;
}

/** Position an element by its local origin at world (x, y), scale s. */
export function placeEl(el, x, y, s, z) {
  el.style.transform = `translate(${n(x)}px, ${n(y)}px) scale(${s.toFixed(4)})`;
  if (z !== undefined) el.style.zIndex = String(Math.round(z));
}

function chairs(actorsEl) {
  const out = {};
  for (const slot of DESK_SLOTS) {
    const cols = CHAIR_COLORS[slot.vacant ? 'vacant' : slot.id];
    // Agents' chairs sit at the seat; vacant ones are pushed in under the desk.
    const seatZ = slot.vacant ? DESK.z0 + DESK.depth - 0.02 : DESK.seatZ;
    const [x, y, s] = project(slot.x, DESK.seatY, seatZ);
    const zBack = project(0, 0, seatZ + 0.2)[1];
    const zSeat = project(0, 0, seatZ - 0.12)[1];
    const back = makeActorEl(actorsEl, { id: `chair.${slot.id}`, z: zBack, viewBox: [-110, -130, 220, 280], svg: `<g class="tg">${chairBackArt(cols)}</g>` });
    placeEl(back, x, y, s);
    const seat = makeActorEl(actorsEl, { id: `chair-seat.${slot.id}`, z: zSeat, viewBox: [-80, -40, 160, 60], svg: `<g class="tg">${chairSeatArt(cols)}</g>` });
    placeEl(seat, x, y, s);
    out[`chair.${slot.id}`] = { back, seat, x: slot.x, z: seatZ };
  }
  return out;
}

function sofa(actorsEl) {
  const S = LAYOUT.sofa;
  const ink2 = ink(2.2);
  const col = { top: C.sofaTop, front: C.sofa, side: C.sofaShade };
  // Back part: everything a sitter sits in front of.
  let back = '';
  back += box(S.x0, S.x1, 0.3, 0.88, S.z0, S.z0 + 0.22, { top: C.sofaTop, front: C.sofaShade });
  const xs = [S.x0 + 0.18, (S.x0 + S.x1) / 2, S.x1 - 0.18];
  for (let i = 0; i < 2; i++) {
    back += box(xs[i] + 0.01, xs[i + 1] - 0.01, 0.44, 0.84, S.z0 + 0.22, S.z0 + 0.38, { top: C.sofaTop, front: C.sofa, round: 10 });
    back += box(xs[i] + 0.01, xs[i + 1] - 0.01, 0.3, 0.46, S.z0 + 0.38, S.z1 - 0.02, { top: C.sofaTop, round: 8 });
  }
  // Throw pillows: coral, and mint with dots.
  {
    const [px, py, s] = project(S.x0 + 0.36, 0.48, S.z0 + 0.42);
    const k = (PPM * s) / 100;
    back += path(`M${n(px - 18 * k)},${n(py)}Q${n(px - 20 * k)},${n(py - 30 * k)} ${n(px - 14 * k)},${n(py - 33 * k)}Q${n(px)},${n(py - 30 * k)} ${n(px + 16 * k)},${n(py - 35 * k)}Q${n(px + 19 * k)},${n(py - 16 * k)} ${n(px + 17 * k)},${n(py)}Z`, '#f08a6c');
    back += path(`M${n(px - 10 * k)},${n(py - 22 * k)}q${n(8 * k)},${n(4 * k)} ${n(18 * k)},${n(-3 * k)}`, 'none', { stroke: '#f7b39f', 'stroke-width': 2.4 });
    const [qx, qy] = project(S.x1 - 0.36, 0.48, S.z0 + 0.42);
    back += path(`M${n(qx - 17 * k)},${n(qy)}Q${n(qx - 20 * k)},${n(qy - 18 * k)} ${n(qx - 16 * k)},${n(qy - 34 * k)}Q${n(qx)},${n(qy - 30 * k)} ${n(qx + 15 * k)},${n(qy - 33 * k)}Q${n(qx + 20 * k)},${n(qy - 30 * k)} ${n(qx + 18 * k)},${n(qy)}Z`, '#9ed8c6');
    for (let i = 0; i < 6; i++) back += circle(qx - 9 * k + (i % 3) * 9 * k, qy - 24 * k + Math.floor(i / 3) * 11 * k, 1.6 * k, '#fbf8f1', { stroke: 'none' });
  }
  // Front part: arms, the base's front, cushion fronts, legs, a knitted throw.
  let front = '';
  for (const [lx] of [[S.x0 + 0.06], [S.x1 - 0.06]]) {
    const [ax, ay] = P(lx, 0, S.z1 - 0.06);
    front += path(rr(ax - 4, ay - 14, 8, 15, 2), '#a87d4f');
  }
  front += box(S.x0, S.x1, 0.1, 0.3, S.z0 + 0.2, S.z1, { front: C.sofaShade });
  for (let i = 0; i < 2; i++) front += box(xs[i] + 0.01, xs[i + 1] - 0.01, 0.28, 0.46, S.z1 - 0.06, S.z1 - 0.02, { front: C.sofa, round: 7 });
  front += box(S.x0, S.x0 + 0.18, 0.1, 0.64, S.z0, S.z1, { ...col, round: 9 });
  front += box(S.x1 - 0.18, S.x1, 0.1, 0.64, S.z0, S.z1, { ...col, round: 9 });
  // The throw over the right arm.
  {
    const [tx, ty, s] = project(S.x1 - 0.09, 0.64, S.z1 - 0.3);
    const k = (PPM * s) / 100;
    front += path(`M${n(tx - 12 * k)},${n(ty - 2 * k)}Q${n(tx)},${n(ty - 6 * k)} ${n(tx + 13 * k)},${n(ty - 1 * k)}L${n(tx + 14 * k)},${n(ty + 30 * k)}Q${n(tx)},${n(ty + 34 * k)} ${n(tx - 13 * k)},${n(ty + 29 * k)}Z`, '#f4ede0');
    for (let i = 0; i < 4; i++) front += path(`M${n(tx - 12 * k)},${n(ty + (5 + i * 7) * k)}Q${n(tx)},${n(ty + (3 + i * 7) * k)} ${n(tx + 13 * k)},${n(ty + (5.5 + i * 7) * k)}`, 'none', { stroke: i % 2 ? '#7fb8e0' : '#f08a6c', 'stroke-width': 2 });
    for (let i = 0; i < 6; i++) front += line(tx - 11 * k + i * 4.6 * k, ty + 30 * k, tx - 11 * k + i * 4.6 * k, ty + 34 * k, '#e4d6bd', { 'stroke-width': 1.4 });
  }
  const bb = [P(S.x0, 1.0, S.z1)[0] - 20, P(0, 1.0, S.z0)[1] - 30];
  const vb = [bb[0], bb[1], P(S.x1, 0, S.z1)[0] - bb[0] + 30, P(0, 0, S.z1)[1] - bb[1] + 20];
  const elBack = makeActorEl(actorsEl, { id: 'sofa.back', z: project(0, 0, S.z0 + 0.26)[1], viewBox: vb, svg: `<g class="tg"${attrs(ink2)}>${back}</g>` });
  const elFront = makeActorEl(actorsEl, { id: 'sofa.front', z: project(0, 0, S.z1)[1], viewBox: vb, svg: `<g class="tg"${attrs(ink2)}>${front}</g>` });
  return { 'sofa.back': elBack, 'sofa.front': elFront };
}

function floorLamp(actorsEl) {
  const { x, z } = LAYOUT.lamp;
  const [fx, fy] = P(x, 0, z);
  const [hx, hy] = P(x, 1.3, z);
  const [sx, sy] = P(x, 1.5, z);
  const k = K(z);
  let s = '';
  // Tripod legs.
  for (const [dx, dz] of [[-0.2, 0.12], [0.18, 0.1], [0.0, -0.18]]) {
    const [lx, ly] = P(x + dx, 0, z + dz);
    s += line(hx, hy, lx, ly, '#a87d4f', { stroke: INK, 'stroke-width': 5 });
    s += line(hx, hy, lx, ly, '#a87d4f', { stroke: '#c49464', 'stroke-width': 2.6 });
  }
  s += line(hx, hy, sx, sy + 4, '#a87d4f', { stroke: INK, 'stroke-width': 3 });
  // Drum shade (its glow is unfiltered).
  const w = 38 * k, h = 26 * k;
  const shade = `M${n(sx - w / 2 + 3 * k)},${n(sy - h)}H${n(sx + w / 2 - 3 * k)}L${n(sx + w / 2)},${n(sy)}H${n(sx - w / 2)}Z`;
  let glow = path(shade, '#fff1cf', { stroke: 'none', class: 'lampshade-glow' });
  s += path(shade, '#f6ecd8', { 'stroke-width': 2 });
  s += path(`M${n(sx - w / 2 + 6 * k)},${n(sy - h + 4 * k)}V${n(sy - 4 * k)}`, 'none', { stroke: '#ffffff', 'stroke-width': 3 });
  s += ellipse(sx, sy, w / 2, 3 * k, '#e9dcc3', { 'stroke-width': 1.6 });
  LAMPS.push({ kind: 'floor', x: sx, y: sy - h / 2, k, pool: { x: fx, y: fy, k } });
  const vb = [fx - 90, sy - h - 20, 180, fy - sy + h + 50];
  const el = makeActorEl(actorsEl, { id: 'lamp', z: fy, viewBox: vb, svg: `<g class="tg"${attrs(ink(2))}>${s}</g><g class="emissive">${glow}</g>` });
  return { lamp: el };
}

function sideTable(actorsEl) {
  const x = 2.6, z = 1.62;
  const [cx, ty] = P(x, 0.55, z);
  const [, fy] = P(x, 0, z);
  const k = K(z);
  let s = '';
  s += line(cx, ty, cx, fy - 2, INK, { stroke: INK, 'stroke-width': 6 });
  s += line(cx, ty, cx, fy - 2, INK, { stroke: '#c49464', 'stroke-width': 3 });
  s += ellipse(cx, fy - 1, 12 * k, 3.5 * k, '#a87d4f', { 'stroke-width': 1.8 });
  s += ellipse(cx, ty + 2 * k, 22 * k, 6.5 * k, '#b98757', { 'stroke-width': 2 });
  s += ellipse(cx, ty, 22 * k, 6.5 * k, '#d6a874', { 'stroke-width': 2 });
  // A book with a ribbon and a striped mug.
  s += path(`M${n(cx - 14 * k)},${n(ty - 1 * k)}l${n(4 * k)},${n(-5 * k)}h${n(15 * k)}l${n(-4 * k)},${n(5 * k)}z`, '#3f6e8c', { 'stroke-width': 1.4 });
  s += path(`M${n(cx - 13 * k)},${n(ty - 3 * k)}h${n(14 * k)}`, 'none', { stroke: '#f4ede0', 'stroke-width': 1.4 });
  s += path(`M${n(cx - 2 * k)},${n(ty - 1 * k)}v${n(6 * k)}`, 'none', { stroke: '#d9483b', 'stroke-width': 1.6 });
  s += path(rr(cx + 6 * k, ty - 10 * k, 8 * k, 9 * k, 1.5 * k), '#fbf8f1', { 'stroke-width': 1.4 });
  s += path(`M${n(cx + 6 * k)},${n(ty - 7 * k)}h${n(8 * k)}M${n(cx + 6 * k)},${n(ty - 4 * k)}h${n(8 * k)}`, 'none', { stroke: '#f08a6c', 'stroke-width': 1.4 });
  const vb = [cx - 80, ty - 60, 160, fy - ty + 80];
  return { 'side-table': makeActorEl(actorsEl, { id: 'side-table', z: fy, viewBox: vb, svg: `<g class="tg"${attrs(ink(1.8))}>${s}</g>` }) };
}

function steam(actorsEl) {
  const out = {};
  STEAM.forEach((st, i) => {
    const k = st.k;
    const d = (dx) => `M${n(dx * k)},0c${n(-3 * k)},${n(-5 * k)} ${n(3 * k)},${n(-8 * k)} 0,${n(-13 * k)}c${n(-3 * k)},${n(-4 * k)} ${n(2 * k)},${n(-7 * k)} 0,${n(-10 * k)}`;
    const svg = `<g class="steam" fill="none" stroke="#ffffff" stroke-width="${n(1.6 * k)}" stroke-linecap="round" opacity="0.8">${path(d(-1.5), 'none')}${path(d(1), 'none')}${path(d(0), 'none')}</g>`;
    const el = makeActorEl(actorsEl, { id: `steam.${i}`, z: project(0, 0, st.z)[1] + 1, viewBox: [-20 * k, -40 * k, 40 * k, 44 * k], svg, cls: 'steam-el' });
    placeEl(el, st.x, st.y, 1);
    out[`steam.${i}`] = el;
  });
  return out;
}

// ---------------------------------------------------------------------------
// Defs: gradients and clip paths for the room SVG

function defs() {
  const floorTop = P(0, 0, 0)[1];
  return `<defs>
    <linearGradient id="gCeiling" gradientUnits="userSpaceOnUse" x1="0" y1="${n(GLASS.y0)}" x2="0" y2="0">
      <stop offset="0" stop-color="#f6f1e7"/><stop offset="1" stop-color="${C.ceilingFar}"/>
    </linearGradient>
    <linearGradient id="gWallL" gradientUnits="userSpaceOnUse" x1="${n(GLASS.x0)}" y1="0" x2="0" y2="0">
      <stop offset="0" stop-color="#f1ebe1"/><stop offset="1" stop-color="#ddd4c6"/>
    </linearGradient>
    <linearGradient id="gWallR" gradientUnits="userSpaceOnUse" x1="${n(GLASS.x1)}" y1="0" x2="${n(WORLD.w)}" y2="0">
      <stop offset="0" stop-color="#f6f1e8"/><stop offset="1" stop-color="#e6ddcf"/>
    </linearGradient>
    <linearGradient id="gFloorGlow" gradientUnits="userSpaceOnUse" x1="0" y1="${n(floorTop)}" x2="0" y2="${n(WORLD.h)}">
      <stop offset="0" stop-color="#fff6e2" stop-opacity="0.42"/>
      <stop offset="0.35" stop-color="#fff6e2" stop-opacity="0.08"/>
      <stop offset="0.7" stop-color="#6a5a78" stop-opacity="0"/>
      <stop offset="1" stop-color="#6a5a78" stop-opacity="0.16"/>
    </linearGradient>
    <linearGradient id="gFloorRefl" gradientUnits="userSpaceOnUse" x1="0" y1="${n(floorTop)}" x2="0" y2="${n(floorTop + 170)}">
      <stop offset="0" stop-color="#ffffff" stop-opacity="0.22"/><stop offset="1" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="gGlare" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#ffffff" stop-opacity="0.5"/><stop offset="0.5" stop-color="#f4fbff" stop-opacity="0.3"/><stop offset="1" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="gFridgeSide" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#5f9f97" stop-opacity="0.45"/><stop offset="0.7" stop-color="#9ed8c6" stop-opacity="0"/><stop offset="1" stop-color="#c7ece0" stop-opacity="0.5"/></linearGradient>
    <radialGradient id="gContact"><stop offset="0" stop-color="#4a3028" stop-opacity="0.32"/><stop offset="0.6" stop-color="#4a3028" stop-opacity="0.14"/><stop offset="1" stop-color="#4a3028" stop-opacity="0"/></radialGradient>
    <clipPath id="clipGlass"><rect x="${n(GLASS.x0)}" y="${n(GLASS.y0)}" width="${n(GLASS.w)}" height="${n(GLASS.h)}"/></clipPath>
    <clipPath id="clipFloor"><polygon points="${pts([P(ROOM.left, 0, 0), P(ROOM.right, 0, 0), P(ROOM.right, 0, ROOM.front + 0.3), P(ROOM.left, 0, ROOM.front + 0.3)])}"/></clipPath>
    <filter id="soft" x="-5%" y="-5%" width="110%" height="110%"><feGaussianBlur stdDeviation="2.5"/></filter>
    <filter id="softer" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="7"/></filter>
    <radialGradient id="gWarm"><stop offset="0" stop-color="#ffd596" stop-opacity="0.85"/><stop offset="0.5" stop-color="#ffbe78" stop-opacity="0.34"/><stop offset="1" stop-color="#ffb060" stop-opacity="0"/></radialGradient>
    <linearGradient id="gCone" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffe2a8" stop-opacity="0.5"/><stop offset="1" stop-color="#ffd08a" stop-opacity="0.05"/></linearGradient>
    <radialGradient id="gBulb2"><stop offset="0" stop-color="#fff1c8" stop-opacity="0.9"/><stop offset="1" stop-color="#ffd27a" stop-opacity="0"/></radialGradient>
    <radialGradient id="gScreenHalo"><stop offset="0" stop-color="#e4f5ff" stop-opacity="0.75"/><stop offset="0.45" stop-color="#a9d8ff" stop-opacity="0.28"/><stop offset="1" stop-color="#7fb8e0" stop-opacity="0"/></radialGradient>
  </defs>`;
}

// ---------------------------------------------------------------------------
// Light: sun patches on the floor (room layer), and the overlay (#light)

/** Floor patches of sunlight shaped like the panes, for a sun at (elev, az). */
function sunPatches(sun) {
  // Stylised: a lower sun than the real one, so its panes land on the
  // visible floor instead of under the desks at noon.
  const elev = Math.max(22, Math.min(32, sun.elev * 0.55));
  const t = Math.tan((elev * Math.PI) / 180);
  const az = (Math.max(-40, Math.min(40, sun.az)) * 0.3 * Math.PI) / 180;
  const hit = (X, Y) => { const d = Y / t; return [X - d * Math.sin(az), d * Math.cos(az)]; };
  const xs = mullionXs();
  const bands = [[1.05, 2.46]];
  let s = '';
  const rays = [];
  for (let i = 0; i < xs.length - 1; i++) {
    const x0 = xs[i] + 0.13, x1 = xs[i + 1] - 0.13;
    for (const [y0, y1] of bands) {
      const q = [hit(x0, y0), hit(x1, y0), hit(x1, y1), hit(x0, y1)];
      s += poly(q.map(([X, Z]) => P(X, 0, Math.min(Z, ROOM.front + 2))), 'url(#gPatch)');
      if (y0 < 1) rays.push({ pane: [P(x0, y1, 0), P(x1, y1, 0), P(x1, y0, 0), P(x0, y0, 0)], floor: q.map(([X, Z]) => P(X, 0, Math.min(Z, ROOM.front + 2))) });
    }
  }
  return { patches: s, rays };
}

/** Convex hull (monotone chain) of world points, for the god-ray volumes. */
function hull(points) {
  const p = [...points].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lower = [];
  for (const q of p) { while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], q) <= 0) lower.pop(); lower.push(q); }
  const upper = [];
  for (const q of p.reverse()) { while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], q) <= 0) upper.pop(); upper.push(q); }
  return lower.slice(0, -1).concat(upper.slice(0, -1));
}

/**
 * Lamp light that falls on the room: pools on desks, floor and rug, the
 * cones under the pendants. Lives in the room's emissive group, under the
 * actors, so the characters stand against it like silhouettes (ref 1).
 */
function lampPools() {
  let s = '';
  for (const L of LAMPS) {
    const k = L.k;
    if (L.kind === 'pendant') {
      s += ellipse(L.pool.x, L.pool.y, 160 * L.pool.k, 42 * L.pool.k, 'url(#gWarm)');
    } else if (L.kind === 'banker') {
      s += ellipse(L.pool.x, L.pool.y, 80 * L.pool.k, 22 * L.pool.k, 'url(#gWarm)');
    } else {
      s += ellipse(L.pool.x - 40, L.pool.y, 190 * L.pool.k, 52 * L.pool.k, 'url(#gWarm)');
    }
  }
  // A wide warm wash over the floor in front of the desks, the lounge and
  // the kitchen counter.
  const [fx, fy] = P(0, 0, 1.7);
  s += ellipse(fx, fy, 1000, 150, 'url(#gWarm)', { opacity: 0.5 });
  const [lx, ly] = P(LAYOUT.lamp.x - 0.7, 0.5, LAYOUT.lamp.z);
  s += ellipse(lx, ly, 380, 220, 'url(#gWarm)', { opacity: 0.55 });
  const [kx, ky] = P(-3.6, 0.9, 0.7);
  s += ellipse(kx, ky, 330, 150, 'url(#gWarm)', { opacity: 0.45 });
  // Under-cabinet strip over the kitchen counter, a small bright spot.
  const [ux, uy] = P((LAYOUT.counter.x0 + LAYOUT.counter.x1) / 2, LAYOUT.counter.h, (LAYOUT.counter.z0 + LAYOUT.counter.z1) / 2);
  s += ellipse(ux, uy, 150, 34, 'url(#gWarm)', { opacity: 0.95 });
  s += ellipse(ux, uy - 6, 70, 12, 'url(#gBulb2)', { opacity: 0.7 });
  return s;
}

/** Soft diagonal shafts of sun through the air: built once, re-tinted by --ray. */
function shaftBands() {
  let s = '';
  const R = rng(77);
  const n0 = 9, span = GLASS.w / n0, drop = WORLD.h - GLASS.y0;
  for (let i = 0; i < n0; i++) {
    const x = GLASS.x0 + i * span + span * (0.1 + R() * 0.3);
    const w = span * (0.18 + R() * 0.22);
    const dx = drop * (0.5 + R() * 0.1);
    s += poly([[x, GLASS.y0], [x + w, GLASS.y0], [x + w + dx * 1.15, WORLD.h], [x + dx * 0.85, WORLD.h]], 'url(#gShaft)', { stroke: 'none' });
  }
  return s;
}

/** The overlay above the actors: sun rays, bulb halos, a vignette. */
function lightOverlay() {
  let s = `<defs>
    <radialGradient id="gBulb"><stop offset="0" stop-color="#fffbe8" stop-opacity="1"/><stop offset="0.25" stop-color="#ffe7b0" stop-opacity="0.7"/><stop offset="1" stop-color="#ffd27a" stop-opacity="0"/></radialGradient>
    <radialGradient id="gGreen"><stop offset="0" stop-color="#d9ffb0" stop-opacity="0.5"/><stop offset="1" stop-color="#ffd27a" stop-opacity="0"/></radialGradient>
    <linearGradient id="gRay" gradientUnits="userSpaceOnUse" x1="0" y1="${n(GLASS.y0 + 200)}" x2="0" y2="${n(WORLD.h)}">
      <stop offset="0" style="stop-color:var(--ray);stop-opacity:0"/><stop offset="0.3" style="stop-color:var(--ray);stop-opacity:0.5"/><stop offset="1" style="stop-color:var(--ray);stop-opacity:0"/>
    </linearGradient>
    <radialGradient id="gVignette" cx="0.5" cy="0.45" r="0.75"><stop offset="0.5" stop-color="#070b26" stop-opacity="0"/><stop offset="1" stop-color="#070b26" stop-opacity="0.85"/></radialGradient>
    <linearGradient id="gHaze" gradientUnits="userSpaceOnUse" x1="0" y1="${n(GLASS.y0)}" x2="0" y2="${n(WORLD.h)}"><stop offset="0" style="stop-color:var(--ray);stop-opacity:0.32"/><stop offset="0.5" style="stop-color:var(--ray);stop-opacity:0.1"/><stop offset="1" style="stop-color:var(--ray);stop-opacity:0"/></linearGradient>
    <linearGradient id="gShaft" gradientUnits="userSpaceOnUse" x1="0" y1="${n(GLASS.y0)}" x2="0" y2="${n(WORLD.h)}"><stop offset="0" style="stop-color:var(--ray);stop-opacity:0.6"/><stop offset="0.6" style="stop-color:var(--ray);stop-opacity:0.22"/><stop offset="1" style="stop-color:var(--ray);stop-opacity:0"/></linearGradient>
    <radialGradient id="gSpill"><stop offset="0" stop-color="#9fd4ff" stop-opacity="0.4"/><stop offset="1" stop-color="#6fb0f0" stop-opacity="0"/></radialGradient>
    <filter id="shaftBlur" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="9"/></filter>
  </defs>`;
  s += `<g id="rays" style="opacity:0"></g>`;
  s += `<rect id="haze" x="${n(GLASS.x0)}" y="${n(GLASS.y0)}" width="${n(GLASS.w)}" height="${n(WORLD.h - GLASS.y0)}" fill="url(#gHaze)" style="mix-blend-mode:screen;opacity:0"/>`;
  s += `<g id="shafts" style="opacity:0;mix-blend-mode:screen" filter="url(#shaftBlur)">${shaftBands()}</g>`;
  // Cool light from each monitor, falling on the person in front of it.
  s += `<g id="screen-spill" style="opacity:0;mix-blend-mode:screen">${SCREENS.map((S) => ellipse(S.x + S.w / 2, S.y + S.h * 1.25, S.w * 0.7, S.h * 0.75, 'url(#gSpill)')).join('')}</g>`;
  let bulbs = '';
  for (const L of LAMPS) {
    const k = L.k;
    if (L.kind === 'pendant') bulbs += ellipse(L.x, L.y + 2, 52 * k, 30 * k, 'url(#gBulb)');
    else if (L.kind === 'banker') bulbs += ellipse(L.x, L.y + 3 * k, 30 * k, 10 * k, 'url(#gGreen)');
    else bulbs += ellipse(L.x, L.y, 70 * k, 60 * k, 'url(#gBulb)', { opacity: 0.75 });
  }
  s += `<g id="lamp-glow" style="opacity:0">${bulbs}</g>`;
  s += rect(0, 0, WORLD.w, WORLD.h, 'url(#gVignette)', { id: 'vignette', style: 'opacity:0.25' });
  return s;
}

// ---------------------------------------------------------------------------
// Build

export function buildRoom(roomEl, actorsEl, lightEl) {
  STEAM.length = 0;
  SCREENS.length = 0;
  LAMPS.length = 0;

  const parts = [
    ceiling(),
    sideWalls(),
    g(door(), {}),
    clockFace(),
    rightWall(),
    floor(),
    contactShadows(),
    `<rect id="floorshade" clip-path="url(#clipFloor)" x="-400" y="${n(P(0, 0, 0)[1])}" width="${WORLD.w + 800}" height="${WORLD.h}" fill="#7a3f1c" style="mix-blend-mode:multiply;opacity:0"/>`,
    `<g id="sunpatch" clip-path="url(#clipFloor)" filter="url(#softer)"></g>`,
    rug(),
    glass(),
    nookPlants(),
    fig(),
    bookshelf(),
    kitchen(),
    desks(),
    pothos(3.18, 0.62, 2.18, 61, 1.0),
    pendants(),
  ];
  const patchDefs = `<defs><linearGradient id="gPatch" gradientUnits="userSpaceOnUse" x1="0" y1="${n(P(0, 0, 0)[1])}" x2="0" y2="${n(WORLD.h)}">
      <stop offset="0" style="stop-color:var(--patch);stop-opacity:1"/><stop offset="1" style="stop-color:var(--patch);stop-opacity:0.85"/></linearGradient></defs>`;
  const halos = SCREENS.map((S) => ellipse(S.x + S.w / 2, S.y + S.h / 2, S.w * 0.95, S.h * 1.15, 'url(#gScreenHalo)') + ellipse(S.x + S.w / 2, S.y + S.h + S.h * 0.55, S.w * 0.85, S.h * 0.3, 'url(#gScreenHalo)', { opacity: 0.8 })).join('');
  const screens = SCREENS.map((S) => S.art).join('');
  roomEl.innerHTML = `<svg width="${WORLD.w}" height="${WORLD.h}" viewBox="0 0 ${WORLD.w} ${WORLD.h}">${defs()}${patchDefs}
    <g class="tg">${parts.join('')}</g>
    <g class="emissive" stroke="none"><g id="lamp-pools" style="opacity:0;mix-blend-mode:screen">${lampPools()}</g><g id="screen-halo" style="opacity:0">${halos}</g>${screens}</g>
  </svg>`;

  const props = { ...chairs(actorsEl), ...sofa(actorsEl), ...floorLamp(actorsEl), ...sideTable(actorsEl), ...steam(actorsEl) };

  lightEl.innerHTML = `<svg width="${WORLD.w}" height="${WORLD.h}" viewBox="0 0 ${WORLD.w} ${WORLD.h}">${lightOverlay()}</svg>`;

  const patchEl = roomEl.querySelector('#sunpatch');
  const raysEl = lightEl.querySelector('#rays');
  const lampGlow = lightEl.querySelector('#lamp-glow');
  const lampPoolsEl = roomEl.querySelector('#lamp-pools');
  const screenHalo = roomEl.querySelector('#screen-halo');
  const vignette = lightEl.querySelector('#vignette');
  const floorShade = roomEl.querySelector('#floorshade');
  const shaftsEl = lightEl.querySelector('#shafts');
  const hazeEl = lightEl.querySelector('#haze');
  const spillEl = lightEl.querySelector('#screen-spill');
  const tintMatrix = document.getElementById('tint-matrix');
  const rootStyle = document.documentElement.style;
  const dateFmt = new Intl.DateTimeFormat('es-DO', { timeZone: ZONE, day: 'numeric', month: 'short' });
  let lastSunKey = '';

  function setState(st) {
    const p = st.palette;
    // Interior tint: saturation then a per-channel multiply, in sRGB.
    const [tr, tg, tb] = p.tint;
    const s = p.sat;
    const lr = 0.2126 * (1 - s), lg = 0.7152 * (1 - s), lb = 0.0722 * (1 - s);
    const row = (t, i) => [lr + (i === 0 ? s : 0), lg + (i === 1 ? s : 0), lb + (i === 2 ? s : 0)].map((v) => (v * t).toFixed(4));
    tintMatrix.setAttribute('values', `${row(tr, 0).join(' ')} 0 0  ${row(tg, 1).join(' ')} 0 0  ${row(tb, 2).join(' ')} 0 0  0 0 0 1 0`);
    const identity = Math.abs(tr - 1) + Math.abs(tg - 1) + Math.abs(tb - 1) + Math.abs(s - 1) < 0.01;
    document.documentElement.classList.toggle('tinted', !identity);
    rootStyle.setProperty('--glass', p.glass);
    rootStyle.setProperty('--glare', p.glare.toFixed(3));
    rootStyle.setProperty('--patch', p.shaftColor);
    rootStyle.setProperty('--ray', p.shaftColor);

    // Sun on the floor, when the sun is up and on the glass side.
    const sunKey = `${Math.round(st.sun.elev)}:${Math.round(st.sun.az)}`;
    if (sunKey !== lastSunKey) {
      lastSunKey = sunKey;
      if (st.sun.up && st.sun.elev > 2) {
        const { patches, rays } = sunPatches(st.sun);
        patchEl.innerHTML = patches;
        raysEl.innerHTML = rays.map((r) => poly(hull([...r.pane, ...r.floor]), 'url(#gRay)')).join('');
      } else {
        patchEl.innerHTML = '';
        raysEl.innerHTML = '';
      }
    }
    const sunUp = st.sun.up ? Math.min(1, Math.max(0, (st.sun.elev - 1) / 5)) : 0;
    patchEl.style.opacity = Math.min(1, p.shafts * sunUp * 1.6).toFixed(3);
    raysEl.style.opacity = (p.shafts * sunUp * 0.32).toFixed(3);
    const wt = st.weights;
    shaftsEl.style.opacity = (sunUp * (0.1 + 0.55 * wt.golden + 0.22 * wt.dawn + 0.08 * wt.dusk)).toFixed(3);
    hazeEl.style.opacity = (sunUp * (0.1 + 0.8 * wt.golden + 0.3 * wt.dawn)).toFixed(3);
    spillEl.style.opacity = Math.min(1, p.screens * (0.15 + st.night * 0.85)).toFixed(3);
    floorShade.style.opacity = (sunUp * (0.5 * wt.golden + 0.2 * wt.dawn)).toFixed(3);
    lampGlow.style.opacity = p.lamps.toFixed(3);
    lampPoolsEl.style.opacity = p.lamps.toFixed(3);
    screenHalo.style.opacity = (p.screens * 0.85).toFixed(3);
    vignette.style.opacity = (0.15 + st.night * 0.8).toFixed(3);
    actorsEl.querySelectorAll('.lampshade-glow').forEach((el) => { el.style.opacity = p.lamps.toFixed(3); });
    actorsEl.querySelectorAll('.steam').forEach((el) => { el.style.opacity = (p.steam * 0.8).toFixed(3); });

    // The wall clock and Joy's desk calendar.
    setClockHands(st.hour);
    const parts2 = Object.fromEntries(dateFmt.formatToParts(new Date()).map((q) => [q.type, q.value]));
    const day = document.getElementById('cal-day');
    const mon = document.getElementById('cal-month');
    if (day && parts2.day) day.textContent = parts2.day;
    if (mon && parts2.month) mon.textContent = parts2.month.replace('.', '');
  }

  return { setState, props };
}
