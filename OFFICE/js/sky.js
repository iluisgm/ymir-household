// sky.js — the view through the glass, painted on one canvas: sky, cumulus,
// sun or moon and stars, the sea with glints and a sailboat, the headland,
// the seaside town on its hill, the train viaduct, birds.
//
// Everything is drawn in world px (the canvas covers GLASS exactly).
// Static layers (sky gradient, far land and sea, town) are cached on
// offscreen canvases and repainted only when the palette changes; each
// frame (capped at 30 fps) blits them, moves the clouds, and draws the small
// live things: glints, boat, birds, twinkling stars.

import { GLASS, SEA_Y, VP } from './world.js';
import { rng } from './util.js';
import { mix, rgba } from './time.js';
import { createTraffic } from './traffic.js';

const SHORE_Y = SEA_Y + 112;  // where the water meets the beach
const DECK_Y = SEA_Y + 82;    // top of the viaduct's deck (the train runs on it)
const X0 = GLASS.x0;
const X1 = GLASS.x1;
const FPS = 30;

/** Exported so later chunks (the train) can ride the same line. */
export const VIEW = { seaY: SEA_Y, shoreY: SHORE_Y, deckY: DECK_Y, tunnelX: 1165 };

// ---------------------------------------------------------------------------
// Shapes of the land (world px)

/** The far headland across the bay, on the left. */
function headlandY(x) {
  const t = (x - X0) / (1240 - X0);
  if (t >= 1) return SEA_Y + 6;
  const base = SEA_Y + 6;
  const top = 318;
  const shape = Math.pow(1 - Math.max(0, t), 1.35);
  return base - (base - top) * shape * (0.92 + 0.08 * Math.sin(x * 0.02));
}

/** The near hill the town climbs, lower left, down to the shore. */
function hillY(x) {
  const t = (x - X0) / (1420 - X0);
  if (t >= 1) return SHORE_Y + 14;
  const top = 452;
  const base = SHORE_Y + 14;
  const e = 1 - Math.pow(Math.max(0, t), 1.6);
  return base - (base - top) * e + Math.sin(x * 0.013) * 6;
}

// ---------------------------------------------------------------------------

export function createSky(canvas) {
  const ctx = canvas.getContext('2d');
  canvas.style.left = `${X0}px`;
  canvas.style.top = `${GLASS.y0}px`;
  canvas.style.width = `${GLASS.w}px`;
  canvas.style.height = `${GLASS.h}px`;

  let k = 0.6; // canvas px per world px
  let state = null;
  let pal = null;
  let lastDraw = -1e9;
  let t0 = performance.now();
  const caches = { sky: document.createElement('canvas'), far: document.createElement('canvas'), near: document.createElement('canvas') };

  // ---- Static data generated once (seeded, so every load looks the same).
  const R = rng(2024);
  const CLOUDS = [
    { x: 330, base: 500, w: 780, h: 300, speed: 3.2, towers: [[0.28, 0.3, 0.7], [0.52, 0.28, 1], [0.76, 0.22, 0.62]] },
    { x: 1330, base: 512, w: 1000, h: 340, speed: 2.6, towers: [[0.2, 0.22, 0.5], [0.42, 0.26, 0.88], [0.6, 0.22, 1], [0.82, 0.18, 0.55]] },
    { x: 2380, base: 520, w: 660, h: 270, speed: 3.6, towers: [[0.33, 0.3, 0.82], [0.64, 0.28, 1]] },
    { x: 960, base: 548, w: 340, h: 84, speed: 1.6, towers: [[0.3, 0.4, 0.8], [0.7, 0.35, 1]] },
    { x: 2050, base: 552, w: 300, h: 70, speed: 1.4, towers: [[0.4, 0.45, 1], [0.75, 0.3, 0.6]] },
    { x: 1820, base: 286, w: 210, h: 64, speed: 4.4, towers: [[0.4, 0.45, 1], [0.7, 0.3, 0.7]] },
    { x: 760, base: 250, w: 170, h: 50, speed: 4.8, towers: [[0.5, 0.5, 1]] },
    { x: 2760, base: 330, w: 240, h: 68, speed: 4.1, towers: [[0.35, 0.4, 1], [0.7, 0.35, 0.8]] },
  ].map((c, i) => ({ ...c, seed: 100 + i * 17, puffs: null, sprite: null }));
  const SPAN = X1 - X0 + 1400;
  for (const c of CLOUDS) c.puffs = makePuffs(rng(c.seed), c.w, c.h, c.towers);

  const STARS = Array.from({ length: 170 }, () => ({
    x: X0 + R() * (X1 - X0), y: GLASS.y0 + Math.pow(R(), 1.4) * (SEA_Y - 30 - GLASS.y0),
    r: R() < 0.12 ? 2.4 : 1 + R() * 1, tw: R() * 6.28, sp: 0.6 + R() * 1.6, cross: R() < 0.08,
  }));
  const GLINTS = Array.from({ length: 110 }, () => {
    const d = Math.pow(R(), 0.8);
    return { x: X0 + R() * (X1 - X0), y: SEA_Y + 3 + d * (SHORE_Y - SEA_Y - 10), len: 3 + d * 12, ph: R() * 6.28, sp: 1 + R() * 2.2 };
  });
  const BIRDS = Array.from({ length: 6 }, (_, i) => ({
    x: 900 + i * 46 + R() * 30, y: 330 + R() * 50 + (i % 3) * 14, s: 0.8 + R() * 0.5, ph: R() * 6.28, sp: 7 + R() * 2,
  }));
  const GULLS = Array.from({ length: 3 }, (_, i) => ({ x: 2000 + i * 120, y: 590 + i * 9, s: 0.55, ph: i * 2, sp: 9 }));
  const TOWN = makeTown(rng(77));
  const traffic = createTraffic({ deckY: DECK_Y, tunnelX: VIEW.tunnelX, hillY });

  // ---- Sizing

  function resize(stageScale) {
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    k = Math.max(0.3, Math.min(1.2, stageScale * dpr));
    const w = Math.round(GLASS.w * k);
    const h = Math.round(GLASS.h * k);
    if (canvas.width === w && canvas.height === h) return;
    canvas.width = w;
    canvas.height = h;
    for (const c of Object.values(caches)) { c.width = w; c.height = h; }
    if (pal) repaint();
  }

  /** Context set up to draw in world px. */
  function worldCtx(c) {
    const x = c.getContext('2d');
    x.setTransform(k, 0, 0, k, -X0 * k, -GLASS.y0 * k);
    return x;
  }

  // ---- Palette changes repaint the caches and the cloud sprites.

  function setState(st) {
    state = st;
    pal = st.palette;
    traffic.setState(st);
    repaint();
  }

  function repaint() {
    paintSky();
    paintFar();
    paintNear();
    const light = lightDir();
    for (const c of CLOUDS) c.sprite = renderCloud(c, light);
    lastDraw = -1e9;
  }

  /** Direction the light comes from, as a unit vector pointing toward it. */
  function lightDir() {
    const st = state;
    if (st.weights.night > 0.5) {
      const dx = st.moon.x - 1600, dy = st.moon.y - 900;
      const L = Math.hypot(dx, dy);
      return [dx / L, dy / L];
    }
    const dx = Math.max(-1, Math.min(1, (st.sun.x - 1600) / 900));
    const up = Math.max(0.35, Math.min(1, st.sun.elev / 40));
    const L = Math.hypot(dx, up);
    return [dx / L, -up / L];
  }

  // ---- Sky: gradient, sun glow, moon.

  function paintSky() {
    const c = worldCtx(caches.sky);
    const p = pal;
    const gr = c.createLinearGradient(0, GLASS.y0 - 60, 0, SEA_Y);
    gr.addColorStop(0, p.skyTop);
    gr.addColorStop(0.5, p.skyMid);
    gr.addColorStop(0.88, p.skyLow);
    gr.addColorStop(1, p.haze);
    c.fillStyle = gr;
    c.fillRect(X0, GLASS.y0, X1 - X0, SEA_Y - GLASS.y0 + 2);
    c.fillStyle = p.haze;
    c.fillRect(X0, SEA_Y, X1 - X0, GLASS.y1 - SEA_Y);
    // Daylight leaks in from the high sun at the top-left.
    const day = state.weights.day + state.weights.golden * 0.5;
    if (day > 0.01) {
      const lg = c.createRadialGradient(X0 + 200, GLASS.y0 - 260, 40, X0 + 200, GLASS.y0 - 260, 1300);
      lg.addColorStop(0, rgba('#ffffff', 0.28 * day));
      lg.addColorStop(1, rgba('#ffffff', 0));
      c.fillStyle = lg;
      c.fillRect(X0, GLASS.y0, X1 - X0, GLASS.h);
    }
    // The sun, when it is low enough to be in the glass.
    const sun = state.sun;
    if (sun.up && sun.y > GLASS.y0 - 300) {
      const glow = c.createRadialGradient(sun.x, sun.y, 10, sun.x, sun.y, 760);
      glow.addColorStop(0, rgba(p.sunGlow, 0.85));
      glow.addColorStop(0.18, rgba(p.sunGlow, 0.45));
      glow.addColorStop(1, rgba(p.sunGlow, 0));
      c.fillStyle = glow;
      c.fillRect(X0, GLASS.y0, X1 - X0, SEA_Y - GLASS.y0);
      // A warm bloom, then a warm disc with a bright core: the sun reads as a sun.
      const warmSun = mix(p.sun, '#ffcf6a', 0.5);
      const bloom = c.createRadialGradient(sun.x, sun.y, 20, sun.x, sun.y, 420);
      bloom.addColorStop(0, rgba('#ffd27a', 0.6));
      bloom.addColorStop(0.3, rgba('#ffd27a', 0.22));
      bloom.addColorStop(1, rgba('#ffd27a', 0));
      c.fillStyle = bloom;
      c.fillRect(sun.x - 420, sun.y - 420, 840, 840);
      c.fillStyle = rgba(warmSun, 0.4);
      c.beginPath(); c.arc(sun.x, sun.y, 50, 0, Math.PI * 2); c.fill();
      c.fillStyle = warmSun;
      c.beginPath(); c.arc(sun.x, sun.y, 34, 0, Math.PI * 2); c.fill();
      c.fillStyle = mix(p.sun, '#ffffff', 0.6);
      c.beginPath(); c.arc(sun.x, sun.y, 23, 0, Math.PI * 2); c.fill();
    }
    // Moon with a soft halo.
    if (p.moon > 0.02) {
      const { x, y } = state.moon;
      const halo = c.createRadialGradient(x, y, 20, x, y, 260);
      halo.addColorStop(0, rgba('#e9ecff', 0.35 * p.moon));
      halo.addColorStop(1, rgba('#e9ecff', 0));
      c.fillStyle = halo;
      c.fillRect(x - 260, y - 260, 520, 520);
      const mc = document.createElement('canvas');
      mc.width = mc.height = Math.ceil(80 * k);
      const m = mc.getContext('2d');
      m.setTransform(k, 0, 0, k, 40 * k, 40 * k);
      m.fillStyle = '#fff6dc';
      m.beginPath(); m.arc(0, 0, 27, 0, Math.PI * 2); m.fill();
      m.globalCompositeOperation = 'destination-out';
      m.beginPath(); m.arc(13, -7, 25, 0, Math.PI * 2); m.fill();
      c.save();
      c.globalAlpha = p.moon;
      c.drawImage(mc, x - 40, y - 40, 80, 80);
      c.restore();
    }
  }

  // ---- Far: mountains, headland with its lighthouse, the sea, the near hill.

  function paintFar() {
    const c = caches.far.getContext('2d');
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, caches.far.width, caches.far.height);
    c.setTransform(k, 0, 0, k, -X0 * k, -GLASS.y0 * k);
    const p = pal;
    const R2 = rng(9);
    const ink = rgba('#2b2522', 0.55);

    // Distant mountains along the horizon on the right, in haze.
    c.fillStyle = mix(p.mountain, p.haze, 0.25);
    c.beginPath();
    c.moveTo(1760, SEA_Y + 2);
    const peaks = [[1880, SEA_Y - 26], [1990, SEA_Y - 12], [2120, SEA_Y - 44], [2260, SEA_Y - 22], [2380, SEA_Y - 58], [2520, SEA_Y - 30], [2640, SEA_Y - 48], [2780, SEA_Y - 20], [X1 + 20, SEA_Y - 34]];
    for (const [x, y] of peaks) c.quadraticCurveTo(x - 50, y + 6, x, y);
    c.lineTo(X1 + 20, SEA_Y + 2);
    c.closePath();
    c.fill();
    c.fillStyle = rgba(p.haze, 0.45);
    c.fillRect(1760, SEA_Y - 12, X1 - 1740, 14);

    // The sea.
    const sg = c.createLinearGradient(0, SEA_Y, 0, SHORE_Y + 20);
    sg.addColorStop(0, p.seaFar);
    sg.addColorStop(0.45, p.seaMid);
    sg.addColorStop(1, p.seaNear);
    c.fillStyle = sg;
    c.fillRect(X0, SEA_Y, X1 - X0, SHORE_Y + 40 - SEA_Y);
    // Horizon haze line and long wave strokes.
    c.fillStyle = rgba(p.seaLine, 0.7);
    c.fillRect(X0, SEA_Y, X1 - X0, 2.2);
    c.strokeStyle = rgba(p.seaLine, 0.35);
    for (let i = 0; i < 46; i++) {
      const y = SEA_Y + 6 + Math.pow(R2(), 0.9) * (SHORE_Y - SEA_Y - 8);
      const x = X0 + R2() * (X1 - X0);
      const len = 20 + (y - SEA_Y) * 0.9 * R2();
      c.lineWidth = 0.8 + (y - SEA_Y) / 80;
      c.beginPath(); c.moveTo(x, y); c.quadraticCurveTo(x + len / 2, y - 1.4, x + len, y); c.stroke();
    }
    // Sun or moon path on the water.
    const pathX = state.weights.night > 0.4 ? state.moon.x : state.sun.x;
    const pathA = state.weights.night > 0.4 ? 0.28 * p.moon : state.sun.visible ? 0.4 * (state.weights.golden + state.weights.dusk + state.weights.dawn) : 0;
    if (pathA > 0.01) {
      // Broken horizontal strokes, wider toward the shore: light on water.
      const Rp = rng(5);
      for (let y = SEA_Y + 2; y < SHORE_Y; y += 2.6 + (y - SEA_Y) * 0.04) {
        const d = (y - SEA_Y) / (SHORE_Y - SEA_Y);
        const half = 14 + d * 120;
        for (let i = 0; i < 3; i++) {
          const cx = pathX + (Rp() - 0.5) * half * 1.6;
          const len = (6 + Rp() * 26) * (0.5 + d);
          const a = pathA * (1 - Math.abs(cx - pathX) / (half * 1.1)) * (0.6 + Rp() * 0.6);
          if (a <= 0) continue;
          c.fillStyle = rgba(p.glint, Math.min(0.9, a));
          c.fillRect(cx - len / 2, y, len, 1 + d * 1.6);
        }
      }
    }

    // Headland across the bay.
    c.beginPath();
    c.moveTo(X0 - 10, SEA_Y + 8);
    for (let x = X0 - 10; x <= 1260; x += 8) c.lineTo(x, headlandY(x));
    c.lineTo(1260, SEA_Y + 8);
    c.closePath();
    c.fillStyle = p.hillFar;
    c.fill();
    // Its trees: rows of soft bumps along the ridge, lit side to the light.
    // A lit ridge of tree tops, only where the land is tall enough.
    c.save();
    c.beginPath();
    c.moveTo(X0 - 10, SEA_Y + 8);
    for (let x = X0 - 10; x <= 1260; x += 8) c.lineTo(x, headlandY(x));
    c.lineTo(1260, SEA_Y + 8);
    c.closePath();
    c.clip();
    for (let x = X0; x < 1200; x += 12) {
      const y = headlandY(x);
      const tall = SEA_Y - y;
      if (tall < 26) continue;
      const r = Math.min(10, tall * 0.18) * (0.8 + R2() * 0.4);
      c.fillStyle = mix(p.hillFar, p.hillLight, 0.3);
      c.beginPath(); c.arc(x, y + r * 0.9, r, 0, Math.PI * 2); c.fill();
    }
    // Valleys running down the slope.
    c.strokeStyle = rgba(mix(p.hillFar, p.hillShadow, 0.5), 0.5);
    c.lineWidth = 6;
    for (let i = 0; i < 7; i++) {
      const x = X0 + 60 + i * 120 + R2() * 40;
      const y = headlandY(x) + 18;
      c.beginPath(); c.moveTo(x, y); c.quadraticCurveTo(x + 30, (y + SEA_Y) / 2, x + 20 + R2() * 40, SEA_Y + 4); c.stroke();
    }
    c.fillStyle = rgba(p.haze, 0.2);
    c.fillRect(X0, 300, 1260 - X0, SEA_Y - 292);
    c.restore();
    // Lighthouse on the point.
    {
      const lx = 1150, ly = headlandY(1150) + 2;
      c.fillStyle = '#f4ede0';
      c.beginPath(); c.moveTo(lx - 5, ly); c.lineTo(lx - 3.4, ly - 30); c.lineTo(lx + 3.4, ly - 30); c.lineTo(lx + 5, ly); c.fill();
      c.fillStyle = p.roofA;
      c.fillRect(lx - 4.4, ly - 20, 8.8, 4);
      c.fillRect(lx - 3.8, ly - 9, 7.6, 3.4);
      c.fillStyle = state.night > 0.4 ? '#ffe9a8' : '#f6e7b8';
      c.fillRect(lx - 3, ly - 36, 6, 6);
      c.fillStyle = p.roofA;
      c.beginPath(); c.moveTo(lx - 4, ly - 36); c.lineTo(lx, ly - 41); c.lineTo(lx + 4, ly - 36); c.fill();
    }

    // The near hill with trees, down to the shore (the town sits on it).
    c.beginPath();
    c.moveTo(X0 - 10, GLASS.y1 + 10);
    for (let x = X0 - 10; x <= 1440; x += 8) c.lineTo(x, hillY(x));
    c.lineTo(1440, GLASS.y1 + 10);
    c.closePath();
    const hg = c.createLinearGradient(0, 440, 0, SHORE_Y + 40);
    hg.addColorStop(0, p.hillMid);
    hg.addColorStop(1, mix(p.hillMid, p.hillShadow, 0.5));
    c.fillStyle = hg;
    c.fill();
    c.strokeStyle = ink;
    c.lineWidth = 1.2;
    c.beginPath();
    for (let x = X0 - 10; x <= 1440; x += 8) x === X0 - 10 ? c.moveTo(x, hillY(x)) : c.lineTo(x, hillY(x));
    c.stroke();
    paintTreeMass(c, p, rng(15), (x) => hillY(x), X0, 1400, 0.6);
  }

  /** Painted tree clumps: shadow, mid and lit bumps along a surface. */
  function paintTreeMass(c, p, Rt, surf, xa, xb, density) {
    const L = lightDir();
    const count = Math.round((xb - xa) * density * 0.35);
    const blobs = [];
    for (let i = 0; i < count; i++) {
      const x = xa + Rt() * (xb - xa);
      const y = surf(x) + 4 + Math.pow(Rt(), 1.6) * 120;
      blobs.push({ x, y, r: 8 + Rt() * 12 });
    }
    // Ridge line first so the top edge reads as trees.
    for (let x = xa; x < xb; x += 14) blobs.push({ x, y: surf(x) + 6, r: 10 + Rt() * 6 });
    blobs.sort((a, b) => a.y - b.y);
    for (const b of blobs) {
      c.fillStyle = p.hillShadow;
      c.beginPath(); c.arc(b.x - L[0] * b.r * 0.25, b.y - L[1] * b.r * 0.25 + 1, b.r, 0, Math.PI * 2); c.fill();
      c.fillStyle = p.hillMid;
      c.beginPath(); c.arc(b.x, b.y, b.r * 0.92, 0, Math.PI * 2); c.fill();
      c.fillStyle = p.hillLight;
      c.beginPath(); c.arc(b.x + L[0] * b.r * 0.3, b.y + L[1] * b.r * 0.3, b.r * 0.55, 0, Math.PI * 2); c.fill();
    }
  }

  // ---- Near: beach, viaduct, town, palms.

  function paintNear() {
    const c = caches.near.getContext('2d');
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, caches.near.width, caches.near.height);
    c.setTransform(k, 0, 0, k, -X0 * k, -GLASS.y0 * k);
    const p = pal;
    const ink = rgba('#2b2522', 0.6);

    // Beach, foam, and the promenade.
    c.fillStyle = p.beach;
    c.fillRect(1300, SHORE_Y - 2, X1 - 1300, 30);
    c.strokeStyle = rgba(p.foam, 0.9);
    c.lineWidth = 2;
    c.beginPath();
    for (let x = 1300; x <= X1; x += 6) {
      const y = SHORE_Y - 2 + Math.sin(x * 0.05) * 1.4;
      x === 1300 ? c.moveTo(x, y) : c.lineTo(x, y);
    }
    c.stroke();
    // Beach umbrellas.
    const um = rng(4);
    for (let i = 0; i < 14; i++) {
      const x = 1420 + um() * (X1 - 1460);
      const y = SHORE_Y + 4 + um() * 8;
      c.strokeStyle = ink; c.lineWidth = 0.8;
      c.beginPath(); c.moveTo(x, y); c.lineTo(x, y - 7); c.stroke();
      c.fillStyle = [p.roofA, '#f2b33d', '#7fb8e0', '#f08a6c', '#ffffff'][i % 5];
      c.beginPath(); c.moveTo(x - 6, y - 6); c.quadraticCurveTo(x, y - 12, x + 6, y - 6); c.closePath(); c.fill();
    }

    // The viaduct: piers and arches along the shore, out of a tunnel portal.
    {
      const x0 = VIEW.tunnelX, deck = DECK_Y;
      c.fillStyle = p.viaductShade;
      c.fillRect(x0, deck + 7, X1 - x0 + 20, 4);
      // Piers with arches between.
      c.fillStyle = p.viaduct;
      const span = 64;
      for (let x = x0 + 30; x < X1 + span; x += span) {
        c.beginPath();
        c.moveTo(x - 5, deck + 8);
        c.lineTo(x - 6.5, SHORE_Y + 10);
        c.lineTo(x + 6.5, SHORE_Y + 10);
        c.lineTo(x + 5, deck + 8);
        c.fill();
        c.fillStyle = p.viaductShade;
        c.fillRect(x + 1.5, deck + 10, 4, SHORE_Y + 9 - deck - 10);
        c.fillStyle = p.viaduct;
      }
      for (let x = x0 + 30; x < X1 + span; x += span) {
        c.strokeStyle = p.viaductShade;
        c.lineWidth = 2;
        c.beginPath();
        c.arc(x + span / 2, deck + 26, span / 2 - 6, Math.PI, 0);
        c.stroke();
      }
      // Deck with a railing and catenary poles for the train.
      c.fillStyle = p.viaduct;
      c.fillRect(x0, deck, X1 - x0 + 20, 8);
      c.strokeStyle = ink;
      c.lineWidth = 1;
      c.strokeRect(x0, deck, X1 - x0 + 20, 8);
      c.strokeStyle = rgba('#3a3532', 0.65);
      c.lineWidth = 0.9;
      c.beginPath(); c.moveTo(x0, deck - 4); c.lineTo(X1 + 20, deck - 4); c.stroke();
      for (let x = x0 + 10; x < X1 + 20; x += 9) { c.beginPath(); c.moveTo(x, deck); c.lineTo(x, deck - 4); c.stroke(); }
      c.lineWidth = 1.1;
      for (let x = x0 + 60; x < X1 + 20; x += 128) {
        c.beginPath(); c.moveTo(x, deck); c.lineTo(x, deck - 24); c.lineTo(x + 9, deck - 24); c.stroke();
      }
      c.lineWidth = 0.7;
      c.beginPath(); c.moveTo(x0, deck - 21); c.lineTo(X1 + 20, deck - 21); c.stroke();
      // Lamps along the deck at night.
      if (p.litWindows > 0.3) {
        for (let x = x0 + 60; x < X1 + 20; x += 128) {
          const g = c.createRadialGradient(x + 9, deck - 22, 0, x + 9, deck - 22, 7);
          g.addColorStop(0, rgba('#ffe2a0', 0.95 * p.litWindows));
          g.addColorStop(0.35, rgba('#ffe2a0', 0.5 * p.litWindows));
          g.addColorStop(1, rgba('#ffe2a0', 0));
          c.fillStyle = g;
          c.fillRect(x + 2, deck - 29, 14, 14);
        }
      }
      // Tunnel portal in the hillside.
      c.fillStyle = p.viaduct;
      c.beginPath(); c.moveTo(x0 - 22, deck + 14); c.lineTo(x0 - 22, deck - 24); c.quadraticCurveTo(x0 - 2, deck - 46, x0 + 18, deck - 24); c.lineTo(x0 + 18, deck + 14); c.fill();
      c.fillStyle = '#2a2630';
      c.beginPath(); c.moveTo(x0 - 14, deck + 8); c.lineTo(x0 - 14, deck - 20); c.quadraticCurveTo(x0 - 2, deck - 34, x0 + 10, deck - 20); c.lineTo(x0 + 10, deck + 8); c.fill();
      c.strokeStyle = ink; c.lineWidth = 1;
      c.beginPath(); c.moveTo(x0 - 22, deck + 14); c.lineTo(x0 - 22, deck - 24); c.quadraticCurveTo(x0 - 2, deck - 46, x0 + 18, deck - 24); c.lineTo(x0 + 18, deck + 14); c.stroke();
    }

    // The town: back rows first. Hill houses follow the slope.
    for (const b of TOWN) drawItem(c, b, p, ink);
  }

  function drawItem(c, b, p, ink) {
    if (b.kind === 'palm') return drawPalm(c, b, p, ink);
    if (b.kind === 'tree') return drawTree(c, b, p);
    if (b.kind === 'church') return drawChurch(c, b, p, ink);
    drawHouse(c, b, p, ink);
  }

  function drawHouse(c, b, p, ink) {
    const { x, y, w, h } = b;
    const H = (col) => (b.haze ? mix(col, p.haze, b.haze) : col);
    const wall = H(b.pastel ? mix(p.townWall, b.pastel, 0.5 * (1 - state.night * 0.6)) : b.alt ? p.townWall2 : p.townWall);
    const lw = Math.max(0.6, b.s * 1.1);
    // Body.
    c.fillStyle = wall;
    c.fillRect(x, y - h, w, h);
    // Shaded side (away from the light).
    const L = lightDir();
    c.fillStyle = rgba(H(p.townShade), 0.75);
    const sw = w * 0.16;
    if (L[0] > 0) c.fillRect(x, y - h, sw, h); else c.fillRect(x + w - sw, y - h, sw, h);
    // Roof.
    c.lineWidth = lw;
    c.strokeStyle = ink;
    if (b.roof === 'flat') {
      c.fillStyle = mix(wall, p.townShade, 0.35);
      c.fillRect(x - 1, y - h - 3 * b.s, w + 2, 3 * b.s);
      c.strokeRect(x - 1, y - h - 3 * b.s, w + 2, 3 * b.s);
      if (b.tank) {
        const tx = x + w * b.tank, ty = y - h - 3 * b.s;
        c.fillStyle = state.night > 0.5 ? '#1e2236' : '#2f3a4a';
        c.fillRect(tx - 4 * b.s, ty - 7 * b.s, 8 * b.s, 7 * b.s);
        c.fillStyle = '#4b5a70';
        c.fillRect(tx - 4 * b.s, ty - 7.5 * b.s, 8 * b.s, 1.6 * b.s);
      }
    } else {
      const rh = h * (b.roof === 'hip' ? 0.32 : 0.45);
      c.fillStyle = H(b.roof === 'blue' ? p.roofB : p.roofA);
      c.beginPath();
      if (b.roof === 'hip') {
        c.moveTo(x - 2 * b.s, y - h); c.lineTo(x + w * 0.2, y - h - rh); c.lineTo(x + w * 0.8, y - h - rh); c.lineTo(x + w + 2 * b.s, y - h);
      } else {
        c.moveTo(x - 2 * b.s, y - h); c.lineTo(x + w / 2, y - h - rh); c.lineTo(x + w + 2 * b.s, y - h);
      }
      c.closePath();
      c.fill();
      c.fillStyle = rgba(b.roof === 'blue' ? '#1d2b45' : p.roofShade, 0.5);
      c.fillRect(x - 2 * b.s, y - h - 1.6 * b.s, w + 4 * b.s, 1.6 * b.s);
      c.stroke();
    }
    c.strokeRect(x, y - h, w, h);
    // Windows (some with shutters, a balcony), lit at night.
    const cols = Math.max(1, Math.round(w / (14 * b.s)));
    const rows = Math.max(1, Math.round(h / (16 * b.s)));
    const ww = 4.2 * b.s, wh = 5.6 * b.s;
    for (let r = 0; r < rows; r++) {
      for (let q = 0; q < cols; q++) {
        const wx = x + ((q + 0.5) * w) / cols - ww / 2;
        const wy = y - h + ((r + 0.4) * h) / rows - wh / 2;
        const lit = b.lit[(r * cols + q) % b.lit.length] < p.litWindows;
        c.fillStyle = lit ? p.windowLit : H(p.windowDay);
        c.fillRect(wx, wy, ww, wh);
        if (lit && b.s > 0.7) {
          const g = c.createRadialGradient(wx + ww / 2, wy + wh / 2, 0, wx + ww / 2, wy + wh / 2, 10 * b.s);
          g.addColorStop(0, rgba('#ffcf6e', 0.35));
          g.addColorStop(1, rgba('#ffcf6e', 0));
          c.fillStyle = g;
          c.fillRect(wx - 10 * b.s, wy - 10 * b.s, ww + 20 * b.s, wh + 20 * b.s);
        }
        if (b.shutters && b.s > 0.6) {
          c.fillStyle = b.shutters;
          c.fillRect(wx - 1.8 * b.s, wy, 1.6 * b.s, wh);
          c.fillRect(wx + ww + 0.2 * b.s, wy, 1.6 * b.s, wh);
        }
      }
      if (b.balcony && r === rows - 1 && b.s > 0.8) {
        c.strokeStyle = ink; c.lineWidth = lw * 0.8;
        const by = y - h + ((r + 0.4) * h) / rows + wh / 2 + 1;
        c.beginPath(); c.moveTo(x + 2, by); c.lineTo(x + w - 2, by); c.stroke();
        for (let bx = x + 4; bx < x + w - 2; bx += 3 * b.s) { c.beginPath(); c.moveTo(bx, by); c.lineTo(bx, by + 3 * b.s); c.stroke(); }
      }
    }
    // Flower boxes and awnings on the bigger, nearer houses.
    if (b.awning && b.s > 0.9) {
      c.fillStyle = b.awning;
      c.beginPath(); c.moveTo(x + 3, y - 10 * b.s); c.lineTo(x + w - 3, y - 10 * b.s); c.lineTo(x + w, y - 5 * b.s); c.lineTo(x, y - 5 * b.s); c.fill();
      c.fillStyle = 'rgba(255,255,255,0.7)';
      for (let ax = x + 4; ax < x + w - 3; ax += 6 * b.s) c.fillRect(ax, y - 10 * b.s, 2.6 * b.s, 5 * b.s);
    }
  }

  function drawChurch(c, b, p, ink) {
    const { x, y, s } = b;
    c.lineWidth = 1;
    c.strokeStyle = ink;
    // Nave.
    c.fillStyle = p.townWall;
    c.fillRect(x, y - 30 * s, 46 * s, 30 * s);
    c.strokeRect(x, y - 30 * s, 46 * s, 30 * s);
    c.fillStyle = p.roofA;
    c.beginPath(); c.moveTo(x - 2, y - 30 * s); c.lineTo(x + 23 * s, y - 44 * s); c.lineTo(x + 46 * s + 2, y - 30 * s); c.fill(); c.stroke();
    // Bell tower with a dome.
    c.fillStyle = p.townWall2;
    c.fillRect(x + 46 * s, y - 64 * s, 16 * s, 64 * s);
    c.strokeRect(x + 46 * s, y - 64 * s, 16 * s, 64 * s);
    c.fillStyle = p.windowDay;
    c.beginPath(); c.arc(x + 54 * s, y - 50 * s, 3.4 * s, Math.PI, 0); c.lineTo(x + 57.4 * s, y - 44 * s); c.lineTo(x + 50.6 * s, y - 44 * s); c.fill();
    c.fillStyle = p.roofB;
    c.beginPath(); c.arc(x + 54 * s, y - 64 * s, 8 * s, Math.PI, 0); c.fill(); c.stroke();
    c.strokeStyle = ink;
    c.beginPath(); c.moveTo(x + 54 * s, y - 72 * s); c.lineTo(x + 54 * s, y - 80 * s); c.moveTo(x + 51 * s, y - 77 * s); c.lineTo(x + 57 * s, y - 77 * s); c.stroke();
    c.fillStyle = state.night > 0.4 ? p.windowLit : p.windowDay;
    c.beginPath(); c.arc(x + 23 * s, y - 20 * s, 4 * s, 0, Math.PI * 2); c.fill();
  }

  function drawPalm(c, b, p, ink) {
    const { x, y, s } = b;
    const h = 46 * s;
    c.strokeStyle = p.trunk;
    c.lineWidth = 2.6 * s;
    c.beginPath(); c.moveTo(x, y); c.quadraticCurveTo(x + b.lean * 10 * s, y - h * 0.6, x + b.lean * 14 * s, y - h); c.stroke();
    const tx = x + b.lean * 14 * s, ty = y - h;
    const fronds = 7;
    for (let i = 0; i < fronds; i++) {
      const a = -Math.PI / 2 + (i - (fronds - 1) / 2) * 0.48 + b.lean * 0.1;
      const len = (20 + (i % 2) * 4) * s;
      const ex = tx + Math.cos(a) * len, ey = ty + Math.sin(a) * len + len * 0.35;
      c.strokeStyle = i % 2 ? p.hillMid : p.hillLight;
      c.lineWidth = 3.2 * s;
      c.beginPath(); c.moveTo(tx, ty); c.quadraticCurveTo(tx + Math.cos(a) * len * 0.6, ty + Math.sin(a) * len * 0.6 - 4 * s, ex, ey); c.stroke();
    }
    c.fillStyle = p.trunk;
    c.beginPath(); c.arc(tx, ty + 1, 2 * s, 0, Math.PI * 2); c.fill();
  }

  function drawTree(c, b, p) {
    const { x, y, s } = b;
    const L = lightDir();
    c.fillStyle = p.trunk;
    c.fillRect(x - 1.2 * s, y - 8 * s, 2.4 * s, 8 * s);
    const parts = [[0, -16, 10], [-7, -12, 7.5], [7, -12, 7.5], [0, -22, 7]];
    for (const [dx, dy, r] of parts) {
      c.fillStyle = p.hillShadow;
      c.beginPath(); c.arc(x + dx * s, y + dy * s + 1.5 * s, r * s, 0, Math.PI * 2); c.fill();
    }
    for (const [dx, dy, r] of parts) {
      c.fillStyle = p.hillMid;
      c.beginPath(); c.arc(x + dx * s, y + dy * s, r * s * 0.92, 0, Math.PI * 2); c.fill();
      c.fillStyle = p.hillLight;
      c.beginPath(); c.arc(x + dx * s + L[0] * r * s * 0.3, y + dy * s + L[1] * r * s * 0.3, r * s * 0.5, 0, Math.PI * 2); c.fill();
    }
  }

  // ---- Clouds
  //
  // Anime cumulus, cel-shaded as one mass: the silhouette is filled with the
  // lit colour; the shade is "silhouette minus the silhouette nudged toward
  // the light" (so it lands on the far side and in the creases under each
  // billow), a deeper shade does the same with a bigger nudge, and the rim is
  // "silhouette minus the silhouette nudged away from the light".

  function renderCloud(cl, L) {
    const p = pal;
    const pad = 40;
    const cw = Math.ceil((cl.w + pad * 2) * k);
    const ch = Math.ceil((cl.h + pad * 2) * k);
    const cv = document.createElement('canvas');
    cv.width = cw;
    cv.height = ch;
    const c = cv.getContext('2d');
    const tmp = document.createElement('canvas');
    tmp.width = cw;
    tmp.height = ch;
    const t = tmp.getContext('2d');
    const setT = (x) => x.setTransform(k, 0, 0, k, pad * k, (cl.h + pad) * k); // origin: base-left
    const puffsPath = (x, dx, dy, grow = 1) => {
      x.beginPath();
      for (const q of cl.puffs) {
        const cx = q.x + dx * q.r, cy = q.y + dy * q.r;
        x.moveTo(cx + q.r * 1.12 * grow, cy);
        x.ellipse(cx, cy, q.r * 1.12 * grow, q.r * grow, 0, 0, Math.PI * 2);
      }
    };
    const clipBase = (x) => { x.beginPath(); x.rect(-pad, -cl.h - pad, cl.w + pad * 2, cl.h + pad + 1); x.clip(); };

    // 1. The whole silhouette in shade, deeper toward the flat base.
    setT(c);
    c.save();
    clipBase(c);
    const sg = c.createLinearGradient(0, -cl.h, 0, 0);
    sg.addColorStop(0, p.cloudShade);
    sg.addColorStop(0.55, mix(p.cloudShade, p.cloudDeep, 0.5));
    sg.addColorStop(1, p.cloudDeep);
    c.fillStyle = sg;
    puffsPath(c, 0, 0);
    c.fill();
    c.restore();

    // 2. The lit cauliflower: only the surface billows (and a few bulges low
    //    down), nudged toward the light, so the shade below them is scalloped.
    const surface = cl.puffs.filter((q) => q.kind === 'mass' || q.kind === 'billow' || q.litFill);
    const litPath = (x, shift, grow) => {
      x.beginPath();
      for (const q of surface) {
        const sh = q.litFill ? shift * 1.6 : shift;
        const cx = q.x + L[0] * q.r * sh, cy = q.y + L[1] * q.r * sh;
        const rr2 = q.r * grow * (q.litFill ? 0.8 : 1);
        x.moveTo(cx + rr2 * 1.12, cy);
        x.ellipse(cx, cy, rr2 * 1.12, rr2, 0, 0, Math.PI * 2);
      }
    };
    c.save();
    c.globalCompositeOperation = 'source-atop';
    const lg = c.createLinearGradient(0, -cl.h, 0, 0);
    lg.addColorStop(0, p.cloudLit);
    lg.addColorStop(0.7, p.cloudLit);
    lg.addColorStop(1, mix(p.cloudLit, p.cloudShade, 0.4));
    c.fillStyle = lg;
    litPath(c, 0.16, 0.9);
    c.fill();
    c.restore();

    // A band of the silhouette left over after nudging it by (dx, dy).
    const band = (color, dx, dy, alpha, blur) => {
      t.setTransform(1, 0, 0, 1, 0, 0);
      t.clearRect(0, 0, cw, ch);
      setT(t);
      t.fillStyle = color;
      puffsPath(t, 0, 0);
      t.fill();
      t.globalCompositeOperation = 'destination-out';
      puffsPath(t, dx, dy);
      t.fill();
      t.globalCompositeOperation = 'source-over';
      c.save();
      c.setTransform(1, 0, 0, 1, 0, 0);
      c.globalCompositeOperation = 'source-atop';
      c.globalAlpha = alpha;
      if (blur) c.filter = `blur(${(blur * k).toFixed(2)}px)`;
      c.drawImage(tmp, 0, 0);
      c.restore();
    };

    // 3. Soft folds inside the lit part: a faint crescent under each billow.
    t.setTransform(1, 0, 0, 1, 0, 0);
    t.clearRect(0, 0, cw, ch);
    setT(t);
    const folds = cl.puffs.filter((q) => q.kind === 'billow').sort((a, b) => a.y - b.y);
    for (const q of folds) {
      t.globalCompositeOperation = 'source-over';
      t.fillStyle = p.cloudShade;
      t.beginPath(); t.ellipse(q.x, q.y, q.r * 1.12, q.r, 0, 0, Math.PI * 2); t.fill();
      t.globalCompositeOperation = 'destination-out';
      t.beginPath(); t.ellipse(q.x + L[0] * q.r * 0.2, q.y + L[1] * q.r * 0.2, q.r * 1.12, q.r, 0, 0, Math.PI * 2); t.fill();
    }
    t.globalCompositeOperation = 'source-over';
    c.save();
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.globalCompositeOperation = 'source-atop';
    c.globalAlpha = 0.55;
    c.filter = `blur(${(0.8 * k).toFixed(2)}px)`;
    c.drawImage(tmp, 0, 0);
    c.restore();
    // 4. A bright rim on the edges that face the light.
    band(p.cloudRim, -L[0] * 0.06, -L[1] * 0.06, 0.95, 0);

    // 2. The flat underside in lilac shadow.
    setT(c);
    c.globalCompositeOperation = 'source-atop';
    const bg = c.createLinearGradient(0, -cl.h * 0.32, 0, 0);
    bg.addColorStop(0, rgba(p.cloudBase, 0));
    bg.addColorStop(0.7, rgba(p.cloudBase, 0.35));
    bg.addColorStop(1, rgba(p.cloudBase, 0.75));
    c.fillStyle = bg;
    c.fillRect(-pad, -cl.h * 0.32, cl.w + pad * 2, cl.h * 0.32 + 2);
    // 3. A low sun warms the side that faces it.
    if (state.sun.visible && state.weights.night < 0.5) {
      const sx = state.sun.x - cl.x;
      const wg = c.createRadialGradient(sx, state.sun.y - cl.base, 10, sx, state.sun.y - cl.base, 1000);
      wg.addColorStop(0, rgba(p.sunGlow, 0.55));
      wg.addColorStop(1, rgba(p.sunGlow, 0));
      c.fillStyle = wg;
      c.fillRect(-pad, -cl.h - pad, cl.w + pad * 2, cl.h + pad * 2);
    }
    c.globalCompositeOperation = 'source-over';
    return cv;
  }

  // ---- Per frame

  function frame(now, dt, force = false) {
    if (!pal) return;
    if (!force && now - lastDraw < 1000 / FPS - 2) return;
    const elapsed = lastDraw < 0 ? 0 : Math.min(0.2, (now - lastDraw) / 1000);
    lastDraw = now;
    const t = (now - t0) / 1000;
    const p = pal;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.drawImage(caches.sky, 0, 0);
    ctx.setTransform(k, 0, 0, k, -X0 * k, -GLASS.y0 * k);

    // Stars twinkle.
    if (p.stars > 0.02) {
      for (const s of STARS) {
        const a = Math.min(1, p.stars * (0.75 + 0.35 * Math.sin(t * s.sp + s.tw)));
        ctx.fillStyle = rgba('#fff8e6', a);
        ctx.fillRect(s.x - s.r / 2, s.y - s.r / 2, s.r, s.r);
        if (s.cross) {
          ctx.fillRect(s.x - 3.5, s.y - 0.4, 7, 0.8);
          ctx.fillRect(s.x - 0.4, s.y - 3.5, 0.8, 7);
        }
      }
    }

    traffic.update(elapsed);

    // Clouds drift to the right and wrap; at night they thin out.
    ctx.globalAlpha = 1 - 0.3 * state.night;
    for (const cl of CLOUDS) {
      cl.x += cl.speed * elapsed;
      if (cl.x > X1 + 120) cl.x -= SPAN + cl.w;
      if (!cl.sprite) continue;
      ctx.drawImage(cl.sprite, cl.x - 40, cl.base - cl.h - 40, cl.sprite.width / k, cl.sprite.height / k);
    }
    ctx.globalAlpha = 1;
    traffic.drawHigh(ctx, t); // jets and their contrails, above the cloud tops
    // A low sun blooms over the cloud edges in front of it.
    const sun = state.sun;
    const low = state.weights.golden + state.weights.dusk + state.weights.dawn + state.weights.day * 0.8;
    if (sun.visible && low > 0.02) {
      ctx.globalCompositeOperation = 'screen';
      const b = ctx.createRadialGradient(sun.x, sun.y, 0, sun.x, sun.y, 340);
      b.addColorStop(0, rgba(p.sun, 0.75 * low));
      b.addColorStop(0.12, rgba(p.sunGlow, 0.45 * low));
      b.addColorStop(1, rgba(p.sunGlow, 0));
      ctx.fillStyle = b;
      ctx.fillRect(sun.x - 340, sun.y - 340, 680, 680);
      ctx.globalCompositeOperation = 'source-over';
    }

    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.drawImage(caches.far, 0, 0);
    ctx.setTransform(k, 0, 0, k, -X0 * k, -GLASS.y0 * k);

    // Glints on the water; denser under a low sun or the moon.
    const gx = state.weights.night > 0.4 ? state.moon.x : state.sun.x;
    const focus = state.weights.night > 0.4 ? p.moon : state.sun.visible ? 1 : 0;
    ctx.fillStyle = p.glint;
    for (const g of GLINTS) {
      let a = Math.max(0, Math.sin(t * g.sp + g.ph));
      a = a * a * a * p.glints;
      const near = focus ? Math.max(0, 1 - Math.abs(g.x - gx) / (90 + (g.y - SEA_Y) * 1.4)) : 0;
      a = Math.min(1, a * (0.45 + near * 1.6));
      if (a < 0.03) continue;
      ctx.globalAlpha = a;
      ctx.fillRect(g.x, g.y, g.len, 1.3 + (g.y - SEA_Y) / 70);
    }
    ctx.globalAlpha = 1;

    // Ships on the sea, then balloons, the plane and flocks in front of the hills.
    traffic.drawSea(ctx, t);
    traffic.drawAir(ctx, t);

    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.drawImage(caches.near, 0, 0);
    ctx.setTransform(k, 0, 0, k, -X0 * k, -GLASS.y0 * k);
    traffic.drawTrain(ctx, t);

    // Lighthouse beam at night.
    if (p.lighthouse > 0.05) {
      const lx = 1150, ly = headlandY(1150) - 31;
      const ang = t * 0.8;
      const dir = Math.cos(ang);
      const g = ctx.createRadialGradient(lx, ly, 0, lx, ly, 260);
      g.addColorStop(0, rgba('#fff2c0', 0.55 * p.lighthouse * Math.abs(dir)));
      g.addColorStop(1, rgba('#fff2c0', 0));
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.moveTo(lx, ly);
      ctx.lineTo(lx + dir * 260, ly - 22);
      ctx.lineTo(lx + dir * 260, ly + 16);
      ctx.closePath();
      ctx.fill();
      ctx.fillStyle = rgba('#fff6d8', p.lighthouse);
      ctx.beginPath(); ctx.arc(lx, ly, 3.2, 0, Math.PI * 2); ctx.fill();
    }

    // Birds: a small flock, and gulls over the beach.
    const birdA = Math.max(0.25, 1 - state.night * 0.85);
    ctx.strokeStyle = rgba(p.bird, 0.85 * birdA);
    ctx.lineCap = 'round';
    for (const b of BIRDS) {
      b.x += b.sp * elapsed;
      if (b.x > X1 + 40) b.x = X0 - 60;
      drawBird(ctx, b.x, b.y + Math.sin(t * 0.7 + b.ph) * 4, b.s * 7, Math.sin(t * b.sp * 0.9 + b.ph));
    }
    for (const b of GULLS) {
      const x = b.x + Math.sin(t * 0.18 + b.ph) * 60;
      drawBird(ctx, x, b.y + Math.sin(t * 0.5 + b.ph) * 3, b.s * 7, Math.sin(t * 3 + b.ph) * 0.6);
    }
  }

  function drawBird(c, x, y, s, flap) {
    const w = flap * 0.6;
    c.lineWidth = Math.max(1, s * 0.26);
    c.beginPath();
    c.moveTo(x - s, y - s * (0.2 + w));
    c.quadraticCurveTo(x - s * 0.45, y - s * (0.55 + w * 0.6), x, y);
    c.quadraticCurveTo(x + s * 0.45, y - s * (0.55 + w * 0.6), x + s, y - s * (0.2 + w));
    c.stroke();
  }

  return { resize, setState, frame, view: VIEW };
}

// ---------------------------------------------------------------------------
// Cloud puffs: big masses, then billows on their upper edges, then small
// billows on those. Drawn bottom-first so each billow's lit crest sits on
// the shade of the one above and behind it.

function makePuffs(R, w, h, towers) {
  const prof = (x) => {
    let m = 0;
    for (const [cx, hw, th] of towers) {
      const u = (x - cx * w) / (hw * w);
      if (Math.abs(u) < 1) m = Math.max(m, th * h * Math.pow(1 - u * u, 0.55));
    }
    return m;
  };
  const puffs = [];
  // Masses along the profile, each filled down to the flat base.
  for (let x = w * 0.05; x < w * 0.96;) {
    const ph = prof(x);
    if (ph < h * 0.08) { x += w * 0.03; continue; }
    const r = Math.max(h * 0.09, Math.min(h * 0.32, ph * (0.3 + R() * 0.16)));
    puffs.push({ x, y: -ph + r * 0.95, r, lvl: 0, kind: 'mass' });
    for (let y = -ph + r * 2; y < -r * 0.2; y += r * 1.1) puffs.push({ x: x + (R() - 0.5) * r * 0.6, y, r: r * (0.9 + R() * 0.2), lvl: 0, kind: 'fill', litFill: R() < 0.3 });
    x += r * (0.95 + R() * 0.55);
  }
  for (let x = w * 0.08; x < w * 0.93; x += h * 0.1) {
    if (prof(x) < h * 0.12) continue;
    puffs.push({ x, y: -h * 0.06, r: h * (0.08 + R() * 0.03), lvl: 0, kind: 'base' });
  }
  // Billows on the upper rims of the top masses: few, of mixed sizes.
  const tops = puffs.filter((q) => q.lvl === 0 && q.y - q.r < -prof(q.x) * 0.7);
  for (const q of tops) {
    const count = 2 + Math.floor(R() * 2.5);
    for (let i = 0; i < count; i++) {
      const a = -Math.PI * (0.12 + R() * 0.76);
      const r = q.r * (0.3 + R() * 0.32);
      const d = q.r * (0.78 + R() * 0.12);
      const b = { x: q.x + Math.cos(a) * d * 1.12, y: q.y + Math.sin(a) * d, r, lvl: 1, kind: 'billow' };
      puffs.push(b);
      if (R() < 0.35) {
        const a2 = a + (R() - 0.5) * 0.9;
        puffs.push({ x: b.x + Math.cos(a2) * r * 0.8, y: b.y + Math.sin(a2) * r * 0.75, r: r * (0.4 + R() * 0.2), lvl: 2, kind: 'billow' });
      }
    }
  }
  return puffs;
}

// ---------------------------------------------------------------------------
// The town layout (positions, sizes and quirks; colours come from the palette)

function makeTown(R) {
  const items = [];
  const shutterCols = ['#3f6e8c', '#4f9a55', '#2f8f86', '#7fb8e0', '#c8553d'];
  const pastels = ['#f2b33d', '#f08a6c', '#9ed8c6', '#7fb8e0', '#e9a3b4', '#f4e27a'];
  const house = (x, y, s, haze = 0) => {
    const w = (26 + R() * 30) * s, h = (20 + R() * 26) * s;
    const roof = R() < 0.5 ? 'flat' : R() < 0.7 ? 'gable' : R() < 0.6 ? 'hip' : 'blue';
    return {
      kind: 'house', x, y, w, h, s, roof, haze,
      tank: roof === 'flat' && R() < 0.55 ? 0.2 + R() * 0.6 : 0,
      alt: R() < 0.4, pastel: R() < 0.3 ? R.pick(pastels) : null,
      shutters: R() < 0.5 ? R.pick(shutterCols) : null,
      balcony: R() < 0.35, awning: R() < 0.25 ? R.pick(['#d9483b', '#3f6e8c', '#f2b33d']) : null,
      lit: Array.from({ length: 12 }, () => R()),
    };
  };
  // Houses scattered up the hill, among its trees.
  for (let i = 0; i < 26; i++) {
    const x = X0 + 20 + R() * (1380 - X0);
    const top = hillY(x);
    const y = top + 30 + R() * (SHORE_Y + 30 - top - 30);
    const s = 0.45 + ((y - 450) / 300) * 0.5;
    items.push(house(x, y, s, 0.2));
    if (R() < 0.6) items.push({ kind: 'tree', x: x + (R() - 0.5) * 40, y: y + 3, s: s * 0.95 });
  }
  // Rows of the main town, far to near.
  const rows = [
    { y: SHORE_Y + 34, s: 0.62 }, { y: SHORE_Y + 58, s: 0.78 }, { y: SHORE_Y + 90, s: 0.95 },
    { y: SHORE_Y + 132, s: 1.15 }, { y: SHORE_Y + 186, s: 1.4 }, { y: SHORE_Y + 254, s: 1.7 }, { y: SHORE_Y + 340, s: 2.0 },
  ];
  rows.forEach((row, ri) => {
    let x = X0 - 40 + R() * 30;
    while (x < X1 + 40) {
      const s = row.s * (0.9 + R() * 0.2);
      if (ri === 2 && x > 1500 && x < 1600 && !items.some((q) => q.kind === 'church')) {
        items.push({ kind: 'church', x, y: row.y, s });
        x += 70 * s;
        continue;
      }
      const hgt = house(x, row.y + (R() - 0.5) * 6 * s, s, Math.max(0, 0.42 - ri * 0.12));
      items.push(hgt);
      const gap = (8 + R() * 26) * s;
      if (R() < 0.35) items.push({ kind: 'palm', x: x + hgt.w + gap * 0.5, y: row.y + 4 * s, s: s * 0.95, lean: R() - 0.5 });
      else if (R() < 0.55) items.push({ kind: 'tree', x: x + hgt.w + gap * 0.5, y: row.y + 2 * s, s: s * (1 + R() * 0.3) });
      x += hgt.w + gap;
    }
  });
  // Palms along the promenade by the beach.
  for (let x = 1340; x < X1; x += 90 + R() * 70) items.push({ kind: 'palm', x, y: SHORE_Y + 26, s: 0.62 + R() * 0.15, lean: R() - 0.5 });
  items.sort((a, b) => a.y - b.y);
  return items;
}
