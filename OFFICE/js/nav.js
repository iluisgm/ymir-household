// nav.js — where an agent may walk: a floor grid, A* with string pulling, and
// a debug overlay (?nav=1).
//
// Everything here is in FLOOR METRES (x lateral, z depth, as in world.js);
// behavior.js converts to world px with project(). The floor is a grid of
// CELL-metre cells. Every furniture footprint is an obstacle, grown by the
// agent's RADIUS, so a route for a point never touches furniture.
//
// Routes are: [exit step] -> A* over free cells (smoothed by line of sight)
// -> [approach point] -> [last short step into the POI]. A POI that sits
// inside an inflated obstacle (a chair seat, the sofa, the fig's corner) is
// reached through an approach point; only the last step may cross the raw
// footprint, and only into that POI.

import { POI, LAYOUT, DESK, DESK_SLOTS, WORLD, project } from './world.js';

/** Agent radius, metres. 0.18 (not 0.22) because the gap behind the sofa,
 *  between the desk row (z 0.74) and the sofa back (z 1.18), is 0.44 m: it
 *  is the only way to the bookshelf and the nook. */
export const RADIUS = 0.18;
export const CELL = 0.05;

// Floor limits an agent's feet may use (metres).
const X0 = -4.8, X1 = 4.8, Z0 = 0.15, Z1 = 3.6;
const NX = Math.round((X1 - X0) / CELL);
const NZ = Math.round((Z1 - Z0) / CELL);

/** Where the agent's feet go when seated on the sofa (metres). The route
 *  ends at the same spot, in front of the sofa's seat. */
export const SOFA_FEET = { x: 3.62, z: 2.22 };

// ---------------------------------------------------------------------------
// Obstacles: raw footprints, metres.
//   box    {x0, x1, z0, z1}
//   circle {x, z, r}

const OBSTACLES = [];
const box = (name, x0, x1, z0, z1) => OBSTACLES.push({ name, t: 'box', x0, x1, z0, z1 });
const circle = (name, x, z, r) => OBSTACLES.push({ name, t: 'circle', x, z, r });

{
  const L = LAYOUT;
  // world.js LAYOUT: the furniture room.js is built from.
  for (const k of ['fridge', 'counter', 'bookshelf', 'sofa']) box(k, L[k].x0, L[k].x1, L[k].z0, L[k].z1);
  circle('lamp', L.lamp.x, L.lamp.z, 0.2);   // room.js floorLamp: tripod legs within ~0.2 m of (x, z)
  circle('fig', L.fig.x, L.fig.z, 0.23);     // room.js fig(): the big terracotta pot, ~0.46 m wide
  circle('side-table', 2.6, 1.62, 0.22);     // room.js sideTable(): x = 2.6, z = 1.62, top ~22 cm radius
  for (const d of DESK_SLOTS) {
    // room.js desks(): DESK.width x DESK.depth from DESK.z0
    box(`desk.${d.id}`, d.x - DESK.width / 2, d.x + DESK.width / 2, DESK.z0, DESK.z0 + DESK.depth);
    // room.js chairs(): the chair base is ~0.5 m wide at the seat; vacant ones are pushed under the desk
    circle(`chair.${d.id}`, d.x, d.vacant ? DESK.z0 + DESK.depth - 0.02 : DESK.seatZ, 0.25);
  }
}

/** Distance from a point to a shape's edge (0 when inside). */
function distTo(o, x, z) {
  if (o.t === 'box') return Math.hypot(Math.max(o.x0 - x, 0, x - o.x1), Math.max(o.z0 - z, 0, z - o.z1));
  return Math.max(0, Math.hypot(x - o.x, z - o.z) - o.r);
}
const EPS = 0.02;
/** Strictly inside the raw footprint (touching the edge does not count). */
function insideRaw(o, x, z) {
  if (o.t === 'box') return x > o.x0 + EPS && x < o.x1 - EPS && z > o.z0 + EPS && z < o.z1 - EPS;
  return Math.hypot(x - o.x, z - o.z) < o.r - EPS;
}
/** The raw footprint containing the point, or null. */
export function rawAt(x, z) {
  return OBSTACLES.find((o) => insideRaw(o, x, z)) || null;
}

// ---------------------------------------------------------------------------
// The grid

const blocked = new Uint8Array(NX * NZ);
const cx = (i) => X0 + (i + 0.5) * CELL;
const cz = (j) => Z0 + (j + 0.5) * CELL;
const ci = (x) => Math.max(0, Math.min(NX - 1, Math.floor((x - X0) / CELL)));
const cj = (z) => Math.max(0, Math.min(NZ - 1, Math.floor((z - Z0) / CELL)));

for (let j = 0; j < NZ; j++) {
  for (let i = 0; i < NX; i++) {
    const x = cx(i), z = cz(j);
    let b = x < X0 + RADIUS || x > X1 - RADIUS;
    if (!b) for (const o of OBSTACLES) if (distTo(o, x, z) < RADIUS) { b = true; break; }
    blocked[j * NX + i] = b ? 1 : 0;
  }
}

/** Is the point on a free (inflated) cell? */
export function isFree(x, z) {
  if (x < X0 || x > X1 || z < Z0 || z > Z1) return false;
  return !blocked[cj(z) * NX + ci(x)];
}

/** Line of sight over free cells. */
function los(a, b) {
  const d = Math.hypot(b.x - a.x, b.z - a.z);
  const n = Math.max(1, Math.ceil(d / (CELL * 0.4)));
  for (let k = 0; k <= n; k++) {
    const t = k / n;
    if (!isFree(a.x + (b.x - a.x) * t, a.z + (b.z - a.z) * t)) return false;
  }
  return true;
}

/** No raw footprint crossed (a short last step into a POI). */
function rawClear(a, b, ignore) {
  const d = Math.hypot(b.x - a.x, b.z - a.z);
  const n = Math.max(1, Math.ceil(d / 0.02));
  for (let k = 0; k <= n; k++) {
    const t = k / n;
    const o = rawAt(a.x + (b.x - a.x) * t, a.z + (b.z - a.z) * t);
    if (o && o.name !== ignore) return false;
  }
  return true;
}

/** The nearest free spot to a point, with (optionally) a raw-clear line back to it. */
function nearestFree(p, needClear = false, maxR = 1.2) {
  if (isFree(p.x, p.z)) return { x: p.x, z: p.z };
  const i0 = ci(p.x), j0 = cj(p.z), R = Math.ceil(maxR / CELL);
  let best = null, bd = Infinity;
  for (let j = Math.max(0, j0 - R); j <= Math.min(NZ - 1, j0 + R); j++) {
    for (let i = Math.max(0, i0 - R); i <= Math.min(NX - 1, i0 + R); i++) {
      if (blocked[j * NX + i]) continue;
      const q = { x: cx(i), z: cz(j) };
      const d = Math.hypot(q.x - p.x, q.z - p.z);
      if (d >= bd || d > maxR) continue;
      if (needClear && !rawClear(p, q)) continue;
      best = q; bd = d;
    }
  }
  return best;
}

// ---------------------------------------------------------------------------
// A* (8-connected, no corner cutting) over free cells, then string pulling.

class Heap {
  constructor() { this.a = []; }
  push(k, v) {
    const a = this.a; a.push([k, v]);
    let i = a.length - 1;
    while (i > 0) { const p = (i - 1) >> 1; if (a[p][0] <= a[i][0]) break; [a[p], a[i]] = [a[i], a[p]]; i = p; }
  }
  pop() {
    const a = this.a, top = a[0], last = a.pop();
    if (a.length) {
      a[0] = last;
      let i = 0;
      for (;;) {
        const l = 2 * i + 1, r = l + 1;
        let m = i;
        if (l < a.length && a[l][0] < a[m][0]) m = l;
        if (r < a.length && a[r][0] < a[m][0]) m = r;
        if (m === i) break;
        [a[m], a[i]] = [a[i], a[m]]; i = m;
      }
    }
    return top[1];
  }
  get size() { return this.a.length; }
}

const NB = [[1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1], [1, 1, Math.SQRT2], [1, -1, Math.SQRT2], [-1, 1, Math.SQRT2], [-1, -1, Math.SQRT2]];

/** A route between two free points, smoothed. Includes both ends. null if none. */
export function findPath(a, b) {
  if (!isFree(a.x, a.z) || !isFree(b.x, b.z)) return null;
  if (los(a, b)) return [a, b];
  const si = ci(a.x), sj = cj(a.z), gi = ci(b.x), gj = cj(b.z);
  const g = new Float32Array(NX * NZ).fill(Infinity);
  const from = new Int32Array(NX * NZ).fill(-1);
  const h = (i, j) => { const dx = Math.abs(i - gi), dz = Math.abs(j - gj); return dx + dz + (Math.SQRT2 - 2) * Math.min(dx, dz); };
  const open = new Heap();
  const s = sj * NX + si, goal = gj * NX + gi;
  g[s] = 0; open.push(h(si, sj), s);
  while (open.size) {
    const cur = open.pop();
    if (cur === goal) break;
    const i = cur % NX, j = (cur - i) / NX;
    for (const [di, dj, w] of NB) {
      const ni = i + di, nj = j + dj;
      if (ni < 0 || nj < 0 || ni >= NX || nj >= NZ) continue;
      const n = nj * NX + ni;
      if (blocked[n]) continue;
      if (di && dj && (blocked[j * NX + ni] || blocked[nj * NX + i])) continue;
      const ng = g[cur] + w;
      if (ng < g[n]) { g[n] = ng; from[n] = cur; open.push(ng + h(ni, nj), n); }
    }
  }
  if (from[goal] < 0 && goal !== s) return null;
  const cells = [];
  for (let n = goal; n !== -1; n = from[n]) cells.push({ x: cx(n % NX), z: cz((n - (n % NX)) / NX) });
  cells.reverse();
  cells[0] = a; cells[cells.length - 1] = b;
  // String pulling: from each anchor, jump to the farthest cell still in sight.
  const out = [a];
  let k = 0;
  while (k < cells.length - 1) {
    let m = cells.length - 1;
    while (m > k + 1 && !los(cells[k], cells[m])) m--;
    out.push(cells[m]);
    k = m;
  }
  return out;
}

// ---------------------------------------------------------------------------
// Approach points. `a` is where the walk ends or starts; `enter` says the
// route then takes one short step into the POI itself (the seat).

const APPROACH = {
  // The aisle between two chairs: 0.51 m from the seat, then a sidestep in.
  'desk.erwin': { a: { x: -1.02 - 0.51, z: DESK.seatZ }, enter: true },
  'desk.joy': { a: { x: -0.51, z: DESK.seatZ }, enter: true },
  'desk.ymir': { a: { x: 1.02 + 0.51, z: DESK.seatZ }, enter: true },
  // In front of the sofa, where the feet will rest; the sit swaps in there.
  sofa: { a: { x: SOFA_FEET.x, z: SOFA_FEET.z }, enter: false },
  // The corner of the health desk: reached from the lane side, one step in.
  'plants.fig': { a: { x: -2.75, z: 0.95 }, enter: true },
};

/** Resolve a goal to {a, final}: where the A* ends and the last step (or null). */
function resolveGoal(spec) {
  if (spec.poi) {
    const p = POI[spec.poi];
    const ap = APPROACH[spec.poi];
    if (ap) return { a: ap.a, final: ap.enter ? { x: p.mx, z: p.mz } : null };
    const pt = { x: p.mx, z: p.mz };
    if (isFree(pt.x, pt.z)) return { a: pt, final: null };
    const f = nearestFree(pt, true);
    return f ? { a: f, final: pt } : null;
  }
  const f = nearestFree({ x: spec.x, z: spec.z });
  return f ? { a: f, final: null } : null;
}

/**
 * Plan a walk. `from` {x, z} metres; `fromAt` the POI name it stands on, if
 * any (a seat's exit is its approach point); `spec` {poi} or {x, z}.
 * Returns the waypoints after `from`, or null when there is no way.
 */
export function route(from, fromAt, spec) {
  const pts = [];
  let start = { x: from.x, z: from.z };
  if (!isFree(start.x, start.z)) {
    const ap = fromAt && APPROACH[fromAt];
    const ex = ap ? ap.a : nearestFree(start, true);
    if (!ex) return null;
    pts.push(ex);
    start = ex;
  }
  const goal = resolveGoal(spec);
  if (!goal) return null;
  const path = findPath(start, goal.a);
  if (!path) return null;
  pts.push(...path.slice(1));
  if (goal.final) pts.push(goal.final);
  // Drop zero-length steps.
  const out = [];
  let last = from;
  for (const p of pts) {
    if (Math.hypot(p.x - last.x, p.z - last.z) > 0.01) { out.push(p); last = p; }
  }
  return out;
}

// ---------------------------------------------------------------------------
// Self-test: every POI reachable from the lane, and no step inside a footprint.

export function check(log = true) {
  const starts = [{ x: 0, z: 2.15 }, { x: -4.3, z: 2.15 }, { x: 4.3, z: 2.15 }];
  const unreachable = [], bad = [];
  for (const name of Object.keys(POI)) {
    for (const s of starts) {
      const r = route(s, null, { poi: name });
      if (!r) { unreachable.push(`${name} from x=${s.x}`); continue; }
      let prev = s;
      const lastIdx = r.length - 1;
      const enters = !!(APPROACH[name]?.enter) || (!APPROACH[name] && !isFree(POI[name].mx, POI[name].mz));
      r.forEach((p, k) => {
        const finalStep = enters && k === lastIdx;
        if (finalStep) { if (!rawClear(prev, p, name.startsWith('desk.') ? `chair.${name.slice(5)}` : undefined)) bad.push(`${name}: last step crosses a footprint`); }
        else if (!los(prev, p)) bad.push(`${name}: segment ${k} leaves free floor`);
        prev = p;
      });
    }
  }
  // Leaving each seat and the plants.fig corner by their exits.
  for (const [name, ap] of Object.entries(APPROACH)) {
    const p = POI[name];
    const r = route({ x: p.mx, z: p.mz }, name, { x: 0, z: 2.15 });
    if (!r) unreachable.push(`${name} -> lane`);
    else if (!isFree(ap.a.x, ap.a.z)) bad.push(`${name}: approach point is not free`);
  }
  const res = { pois: Object.keys(POI).length, unreachable, bad };
  if (log) console.info(unreachable.length || bad.length ? '[nav] PROBLEMS' : '[nav] ok', res);
  return res;
}

// ---------------------------------------------------------------------------
// Debug overlay (?nav=1): the inflated grid, the footprints, the POIs and
// each agent's current route, drawn over the room in world px.

const COLORS = { erwin: '#e53935', joy: '#8e24aa', ymir: '#1e88e5' };

export function initOverlay(office) {
  const host = document.getElementById('world');
  if (!host) return;
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('width', WORLD.w);
  svg.setAttribute('height', WORLD.h);
  svg.setAttribute('viewBox', `0 0 ${WORLD.w} ${WORLD.h}`);
  svg.style.cssText = 'position:absolute;left:0;top:0;pointer-events:none;z-index:99999';
  const P = (x, z) => project(x, 0, z);
  const f = (v) => Math.round(v * 10) / 10;
  let s = '';
  // Inflated cells, merged into runs per row.
  for (let j = 0; j < NZ; j++) {
    let i = 0;
    while (i < NX) {
      if (!blocked[j * NX + i]) { i++; continue; }
      let e = i;
      while (e < NX && blocked[j * NX + e]) e++;
      const q = [P(X0 + i * CELL, Z0 + j * CELL), P(X0 + e * CELL, Z0 + j * CELL), P(X0 + e * CELL, Z0 + (j + 1) * CELL), P(X0 + i * CELL, Z0 + (j + 1) * CELL)];
      s += `<polygon points="${q.map((p) => `${f(p[0])},${f(p[1])}`).join(' ')}" fill="rgba(255,40,80,.30)"/>`;
      i = e;
    }
  }
  // Raw footprints.
  for (const o of OBSTACLES) {
    let pts;
    if (o.t === 'box') pts = [P(o.x0, o.z0), P(o.x1, o.z0), P(o.x1, o.z1), P(o.x0, o.z1)];
    else pts = Array.from({ length: 20 }, (_, k) => P(o.x + Math.cos(k / 20 * 6.2832) * o.r, o.z + Math.sin(k / 20 * 6.2832) * o.r));
    s += `<polygon points="${pts.map((p) => `${f(p[0])},${f(p[1])}`).join(' ')}" fill="none" stroke="#b00020" stroke-width="3"/>`;
  }
  // POIs and approach points.
  for (const name of Object.keys(POI)) {
    const p = POI[name];
    const [x, y] = P(p.mx, p.mz);
    s += `<circle cx="${f(x)}" cy="${f(y)}" r="7" fill="#00c853" stroke="#fff" stroke-width="2"/>`;
    s += `<text x="${f(x + 10)}" y="${f(y - 8)}" font-size="20" font-family="sans-serif" fill="#003d00" stroke="#fff" stroke-width="3" paint-order="stroke">${name}</text>`;
  }
  for (const ap of Object.values(APPROACH)) {
    const [x, y] = P(ap.a.x, ap.a.z);
    s += `<rect x="${f(x - 6)}" y="${f(y - 6)}" width="12" height="12" fill="#00b0ff" stroke="#fff" stroke-width="2" transform="rotate(45 ${f(x)} ${f(y)})"/>`;
  }
  const paths = document.createElementNS('http://www.w3.org/2000/svg', 'g');
  svg.innerHTML = s;
  svg.appendChild(paths);
  host.appendChild(svg);
  office.onUpdate(() => {
    let h = '';
    for (const b of office.behavior?.agents || []) {
      if (!b.routeAll?.length) continue;
      const col = COLORS[b.id] || '#ff6d00';
      const pts = b.routeAll.map((p) => P(p.x, p.z));
      h += `<polyline points="${pts.map((p) => `${f(p[0])},${f(p[1])}`).join(' ')}" fill="none" stroke="${col}" stroke-width="5" stroke-dasharray="14 8" stroke-linejoin="round" opacity=".9"/>`;
      for (const p of pts) h += `<circle cx="${f(p[0])}" cy="${f(p[1])}" r="5" fill="${col}"/>`;
      const [x, y] = P(b.mx, b.mz);
      h += `<circle cx="${f(x)}" cy="${f(y)}" r="9" fill="none" stroke="${col}" stroke-width="4"/>`;
    }
    paths.innerHTML = h;
  });
}
