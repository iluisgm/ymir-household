// traffic.js — life outside the glass: ships on the sea, jets with contrails,
// hot-air balloons, a small plane towing a banner, V flocks, and the train on
// the viaduct. Pure canvas, flat cel style (clean shapes, one shade, a light
// rim). sky.js owns the canvas and calls the draw functions at the right
// depth; everything is drawn in world px.
//
// Light on the CPU: a handful of objects at a time, a few px per frame,
// colours memoised per palette, glow sprites made once.
// ?rapido=1 makes traffic appear 5x as often (and ships move faster).

import { GLASS, SEA_Y } from './world.js';
import { mix, rgba } from './time.js';

const X0 = GLASS.x0;
const X1 = GLASS.x1;
const RAPID = new URLSearchParams(location.search).get('rapido') ? 5 : 1;
const INK = '#2b2522';

const rnd = Math.random;
const pick = (a) => a[Math.floor(rnd() * a.length)];
const clamp01 = (v) => Math.max(0, Math.min(1, v));

const PHRASES = ['¡Buen día, equipo!', '¡Ánimo, Erwin!', 'Ymir ♥ Joy', '¡A cuadrar el mes!', '¡Gracias, Joy!', '¡Buen viento!'];
const BOX_COLORS = ['#d9483b', '#f2b33d', '#3f6e8c', '#4f9a55', '#e9e6df', '#e07a3f', '#2f8f86', '#8a5fb5'];
const BALLOONS = [
  ['#e8453c', '#ffd24a', '#ffffff'], ['#2f9ae0', '#ffffff', '#f2b33d'], ['#2fb59a', '#ffd24a', '#e8453c'],
  ['#c75fd0', '#ffffff', '#2f9ae0'], ['#f08a3c', '#fdf1d0', '#3f6e8c'],
];

// Per ship type: base half-length and height (at scale 1), lane (px below the
// horizon), speed (px/s at scale 1).
const SHIPS = {
  cruise: { half: 68, top: 44, lane: [10, 44], v: 12 },
  container: { half: 54, top: 26, lane: [10, 50], v: 10 },
  ferry: { half: 24, top: 20, lane: [14, 70], v: 20 },
  fishing: { half: 18, top: 24, lane: [26, 90], v: 8 },
  sail: { half: 15, top: 38, lane: [18, 92], v: 7 },
};
const SHIP_ORDER = ['cruise', 'sail', 'container', 'ferry', 'fishing', 'sail'];

function glowSprite(rgb) {
  const c = document.createElement('canvas');
  c.width = c.height = 32;
  const x = c.getContext('2d');
  const g = x.createRadialGradient(16, 16, 0, 16, 16, 16);
  g.addColorStop(0, `rgba(${rgb},1)`);
  g.addColorStop(0.25, `rgba(${rgb},0.55)`);
  g.addColorStop(1, `rgba(${rgb},0)`);
  x.fillStyle = g;
  x.fillRect(0, 0, 32, 32);
  return c;
}

/**
 * @param {{deckY:number, tunnelX:number, seaBottom:number, hillY:(x:number)=>number}} o
 */
export function createTraffic(o) {
  const { deckY, tunnelX, hillY } = o;
  const GLOW = { red: glowSprite('255,70,60'), green: glowSprite('90,255,140'), white: glowSprite('255,250,235'), warm: glowSprite('255,214,130') };
  const scratch = document.createElement('canvas').getContext('2d');
  scratch.font = '700 15px "Segoe UI", system-ui, sans-serif';

  let env = null;
  let clock = 0;
  const memo = new Map();
  const ships = [];
  const jets = [];
  const balloons = [];
  const flocks = [];
  let plane = null;
  let train = null;
  let shipIdx = Math.floor(rnd() * SHIP_ORDER.length);
  let trainDir = 1;
  let populated = false;
  const next = { ship: 4, jet: 25, balloon: 40, plane: 50, flock: 20, train: 30 };
  const every = { ship: 60, jet: 95, balloon: 110, plane: 150, flock: 75, train: 150 };
  const reset = (k) => { next[k] = (every[k] * (0.7 + 0.6 * rnd())) / RAPID; };

  // Water is visible only where the near hill is not: clip ships to it.
  const waterClip = new Path2D();
  waterClip.moveTo(X0, GLASS.y0);
  for (let x = X0; x <= 1440; x += 8) waterClip.lineTo(x, hillY(x));
  waterClip.lineTo(X1 + 10, hillY(1440));
  waterClip.lineTo(X1 + 10, GLASS.y0);
  waterClip.closePath();

  // ---- Time of day

  function setState(st) {
    const p = st.palette;
    const w = st.weights;
    const lights = clamp01((st.night - 0.3) / 0.45);
    const warm = Math.min(1, w.golden + w.dusk * 0.7 + w.dawn * 0.5);
    const sx = st.night > 0.5 ? st.moon.x : st.sun.x;
    env = {
      p, night: st.night, warm, lights,
      rimDir: sx >= 1600 ? 1 : -1,
      win: mix(p.windowDay, '#ffd98a', lights),
      rim: warm > 0.12 ? mix(p.cloudRim, '#ffd99a', warm) : p.cloudRim,
      ink: rgba(INK, 0.55),
    };
    memo.clear();
  }

  /** Dim and warm a saturated colour to suit the hour. */
  function T(c) {
    let v = memo.get(c);
    if (v) return v;
    v = c;
    if (env.night > 0.02) v = mix(v, '#1d2550', Math.min(0.75, env.night * 0.78));
    if (env.warm > 0.02) v = mix(v, env.p.sunGlow, 0.18 * env.warm);
    memo.set(c, v);
    return v;
  }

  function glow(c, spr, x, y, r, a) {
    if (a <= 0.01) return;
    c.globalAlpha = Math.min(1, a);
    c.drawImage(spr, x - r, y - r, r * 2, r * 2);
    c.globalAlpha = 1;
  }

  // ---- Spawning

  function spawnShip(type, atX) {
    const sp = SHIPS[type];
    for (let tries = 0; tries < 8; tries++) {
      const y = SEA_Y + sp.lane[0] + rnd() * (sp.lane[1] - sp.lane[0]);
      const s = 0.46 + (y - SEA_Y) * 0.0105;
      const top = sp.top * s + 8;
      const bot = 12 * s + 4;
      if (ships.some((q) => y - top < q.y + q.bot && y + bot > q.y - q.top)) continue;
      const dir = rnd() < 0.5 ? -1 : 1;
      const half = sp.half * s;
      const sh = {
        type, dir, y, s, half, top, bot, ph: rnd() * 6.28,
        x: atX ?? (dir > 0 ? X0 - half - 30 : X1 + half + 30),
        v: sp.v * s * (RAPID > 1 ? 2 : 1),
        hue: pick(['#d9483b', '#2f6fa8', '#2f8f86', '#f2b33d']),
        spin: pick([0, 1]),
        boxes: null, gulls: null,
      };
      if (type === 'container') {
        sh.boxes = [];
        for (let i = 0; i < 11; i++) {
          const n = 1 + Math.floor(rnd() * 3);
          for (let r = 0; r < n; r++) sh.boxes.push({ x: -32 + i * 7.2, r, col: pick(BOX_COLORS) });
        }
      }
      if (type === 'fishing') sh.gulls = Array.from({ length: 4 }, (_, i) => ({ dx: 22 + i * 13, dy: -14 - (i % 2) * 9, ph: i * 1.7 }));
      ships.push(sh);
      return true;
    }
    return false;
  }

  function spawnJet(atX) {
    const dir = rnd() < 0.5 ? -1 : 1;
    const j = {
      dir, y: GLASS.y0 + 70 + rnd() * 170, sc: 0.8 + rnd() * 0.5, v: 38 + rnd() * 16, slope: (rnd() - 0.5) * 0.05,
      x: atX ?? (dir > 0 ? X0 - 60 : X1 + 60), trail: [], done: false,
    };
    if (atX != null) { // a trail already behind it
      for (let i = 30; i >= 0; i--) j.trail.push({ x: j.x - dir * i * 10, y: j.y - j.slope * dir * i * 10, at: clock - (i * 10) / j.v });
    }
    jets.push(j);
  }

  function spawnBalloon(atX) {
    const dir = rnd() < 0.5 ? -1 : 1;
    balloons.push({
      dir, r: 15 + rnd() * 9, y: 340 + rnd() * 130, v: 4 + rnd() * 3, ph: rnd() * 6.28,
      x: atX ?? (dir > 0 ? X0 - 70 : X1 + 70), cols: pick(BALLOONS),
    });
  }

  function spawnPlane(atX) {
    const dir = rnd() < 0.5 ? -1 : 1;
    const text = rnd() < 0.7 ? pick(PHRASES) : null;
    const wb = text ? scratch.measureText(text).width + 24 : 0;
    const widths = text ? [...text].map((ch) => scratch.measureText(ch).width) : null;
    plane = { dir, y: 420 + rnd() * 70, v: 52 + rnd() * 10, x: atX ?? (dir > 0 ? X0 - 80 : X1 + 80), text, wb, widths, ph: rnd() * 6.28, sc: 1.35 };
    plane.len = wb + 40 * plane.sc;
  }

  function spawnFlock(atX) {
    const dir = rnd() < 0.5 ? -1 : 1;
    flocks.push({ dir, y: 200 + rnd() * 200, s: 0.8 + rnd() * 0.4, v: 24 + rnd() * 8, n: 5 + Math.floor(rnd() * 5), ph: rnd() * 6.28, x: atX ?? (dir > 0 ? X0 - 80 : X1 + 80) });
  }

  function spawnTrain(dir, atX) {
    const n = 2 + Math.floor(rnd() * 3);
    const len = n * 44 + (n - 1) * 3;
    train = { dir, n, len, base: 66 + rnd() * 12, hue: pick(['#2f8f86', '#d9483b', '#3f6e8c', '#e07a3f']), x: atX ?? (dir > 0 ? tunnelX - 6 : X1 + 20) };
  }

  function populate() {
    populated = true;
    spawnShip('cruise', X0 + (X1 - X0) * (0.45 + rnd() * 0.2));
    spawnShip('sail', X0 + (X1 - X0) * (0.75 + rnd() * 0.1));
    spawnJet(X0 + (X1 - X0) * 0.55);
    if (env.night < 0.35) spawnBalloon(X0 + (X1 - X0) * 0.4);
    if (env.night < 0.35) spawnBalloon(X0 + (X1 - X0) * 0.78);
    if (env.night < 0.5) spawnPlane(X0 + (X1 - X0) * 0.3);
    if (env.night < 0.5) spawnFlock(X0 + (X1 - X0) * 0.6);
    spawnTrain(1, tunnelX + (X1 - tunnelX) * 0.5 + 60);
  }

  // ---- Update

  function update(dt) {
    if (!env) return;
    if (!populated) populate();
    clock += dt;
    const fast = RAPID > 1;
    for (const k of Object.keys(next)) next[k] -= dt;

    // Ships.
    for (let i = ships.length - 1; i >= 0; i--) {
      const sh = ships[i];
      sh.x += sh.dir * sh.v * dt;
      if ((sh.dir > 0 && sh.x > X1 + sh.half + 40) || (sh.dir < 0 && sh.x < X0 - sh.half - 40)) ships.splice(i, 1);
    }
    if (next.ship <= 0) {
      if (ships.length < (fast ? 3 : 2) && spawnShip(SHIP_ORDER[shipIdx % SHIP_ORDER.length])) { shipIdx++; reset('ship'); } else next.ship = 6;
    }

    // Jets and their trails.
    for (let i = jets.length - 1; i >= 0; i--) {
      const j = jets[i];
      if (!j.done) {
        j.x += j.dir * j.v * dt;
        j.y += j.slope * j.dir * j.v * dt;
        const last = j.trail[j.trail.length - 1];
        if (!last || Math.abs(j.x - last.x) >= 10) j.trail.push({ x: j.x, y: j.y, at: clock });
        if ((j.dir > 0 && j.x > X1 + 80) || (j.dir < 0 && j.x < X0 - 80)) j.done = true;
      }
      while (j.trail.length && clock - j.trail[0].at > 50) j.trail.shift();
      if (j.done && !j.trail.length) jets.splice(i, 1);
    }
    if (next.jet <= 0) { if (jets.length < 2) spawnJet(); reset('jet'); }

    // Balloons are put away at night.
    for (let i = balloons.length - 1; i >= 0; i--) {
      const b = balloons[i];
      b.x += b.dir * b.v * dt;
      if (env.night > 0.6 || (b.dir > 0 && b.x > X1 + 90) || (b.dir < 0 && b.x < X0 - 90)) balloons.splice(i, 1);
    }
    if (next.balloon <= 0) { if (env.night < 0.35 && balloons.length < (fast ? 3 : 2)) spawnBalloon(); reset('balloon'); }

    // The avioneta.
    if (plane) {
      plane.x += plane.dir * plane.v * dt;
      const gone = plane.dir > 0 ? plane.x - plane.len > X1 + 60 : plane.x + plane.len < X0 - 60;
      if (gone || env.night > 0.6) plane = null;
    }
    if (next.plane <= 0) { if (!plane && env.night < 0.5) spawnPlane(); reset('plane'); }

    for (let i = flocks.length - 1; i >= 0; i--) {
      const f = flocks[i];
      f.x += f.dir * f.v * dt;
      if ((f.dir > 0 && f.x - 200 > X1) || (f.dir < 0 && f.x + 200 < X0) || env.night > 0.7) flocks.splice(i, 1);
    }
    if (next.flock <= 0) { if (env.night < 0.6 && flocks.length < 2) spawnFlock(); reset('flock'); }

    // The train: alternates direction, slows a little mid-view.
    if (train) {
      const mid = (tunnelX + X1) / 2;
      const slow = 1 - 0.35 * Math.exp(-(((train.x - mid) / 220) ** 2));
      const ease = clamp01(0.55 + (Math.abs(train.x - (train.dir > 0 ? tunnelX : X1)) / 160) * 0.45);
      train.x += train.dir * train.base * slow * ease * dt;
      const gone = train.dir > 0 ? train.x - train.len > X1 + 30 : train.x + train.len < tunnelX + 6;
      if (gone) train = null;
    }
    if (next.train <= 0) { if (!train) { trainDir = -trainDir; spawnTrain(trainDir); } reset('train'); }
  }

  // ---- Shared bits

  function windows(c, a, b, y, h) {
    c.save();
    c.setLineDash([1.9, 1.3]);
    c.lineWidth = h;
    c.strokeStyle = env.win;
    c.beginPath(); c.moveTo(a, y); c.lineTo(b, y); c.stroke();
    c.restore();
  }

  function rimLine(c, a, b, y, lw) {
    c.strokeStyle = env.rim;
    c.lineWidth = lw * 1.3;
    c.beginPath(); c.moveTo(a, y); c.lineTo(b, y); c.stroke();
  }

  function wake(c, sternX, len, lw) {
    c.strokeStyle = env.p.foam;
    for (let i = 0; i < 3; i++) {
      c.globalAlpha = 0.6 - i * 0.15;
      c.lineWidth = lw * 1.4;
      c.beginPath(); c.moveTo(sternX + 2, 0.9 + i * 1.5); c.lineTo(sternX - len * (0.55 + i * 0.25), 0.9 + i * 1.5); c.stroke();
    }
    c.globalAlpha = 1;
  }

  function reflect(c, a, b, t, ph) {
    const { p, lights } = env;
    c.save();
    c.lineWidth = 1.4;
    c.setLineDash([4, 3]);
    for (let i = 0; i < 4; i++) {
      const y = 4.4 + i * 2.8;
      c.lineDashOffset = -(t * 2.5 + i * 2.2 + ph * 5);
      c.strokeStyle = rgba(p.seaFar, 0.3 - i * 0.06);
      c.beginPath(); c.moveTo(a + i * 2, y); c.lineTo(b - i * 2, y); c.stroke();
      if (lights > 0.05) {
        c.strokeStyle = rgba('#ffd98a', (0.5 - i * 0.1) * lights);
        c.beginPath(); c.moveTo(a + 6 + i * 3, y); c.lineTo(b - 6 - i * 3, y); c.stroke();
      }
    }
    c.restore();
  }

  // ---- Ships (local coords: waterline at y=0, bow toward +x, origin amidships)

  const DRAW = {
    cruise(c, sh, lw, ls, t) {
      const p = env.p;
      const W = p.cloudLit, S = p.cloudShade;
      wake(c, -66, 90, lw);
      reflect(c, -62, 64, t, sh.ph);
      c.lineWidth = lw;
      c.strokeStyle = env.ink;
      const hull = new Path2D('M-64,-9 L58,-9 Q70,-9 67,-5 L59,3 L-62,3 Q-67,0 -64,-9 Z');
      c.fillStyle = W; c.fill(hull); c.stroke(hull);
      c.save(); c.clip(hull);
      c.fillStyle = S; c.fillRect(-70, -4.5, 140, 8);
      c.fillStyle = T('#2f4f78'); c.fillRect(-70, 0, 140, 4);
      c.restore();
      // Decks, narrowing upward.
      const tiers = [[-57, 52], [-52, 46], [-46, 36], [-38, 24]];
      for (let i = 0; i < tiers.length; i++) {
        const [a, b] = tiers[i];
        const yb = -9 - i * 5.5;
        c.fillStyle = W; c.fillRect(a, yb - 5.5, b - a, 5.5);
        c.fillStyle = S;
        if (ls > 0) c.fillRect(a, yb - 5.5, 5, 5.5); else c.fillRect(b - 5, yb - 5.5, 5, 5.5);
        c.fillRect(a, yb - 1.2, b - a, 1.2);
        c.strokeRect(a, yb - 5.5, b - a, 5.5);
        windows(c, a + 3, b - 3, yb - 3.2, 2);
        rimLine(c, a, b, yb - 5.5, lw);
      }
      // Lifeboats.
      c.save();
      c.setLineDash([3.2, 2.2]); c.lineWidth = 2.2; c.strokeStyle = T('#f08a3c');
      c.beginPath(); c.moveTo(-42, -10.4); c.lineTo(-8, -10.4); c.stroke();
      c.restore();
      // Funnel and mast.
      const fun = new Path2D('M4,-31 L19,-31 L17,-41 L6.5,-41 Z');
      c.fillStyle = T('#d9483b'); c.fill(fun); c.stroke(fun);
      c.fillStyle = W; c.fillRect(5.6, -38.2, 12.2, 1.8);
      c.fillStyle = T('#2b2522'); c.fillRect(6.2, -42, 10.8, 1.2);
      c.strokeStyle = env.ink;
      c.beginPath(); c.moveTo(30, -31); c.lineTo(30, -38); c.stroke();
      if (env.lights > 0.05) {
        glow(c, GLOW.white, 30, -38, 5, env.lights);
        for (const x of [-30, 0, 30]) glow(c, GLOW.warm, x, -14, 12, env.lights * 0.4);
      }
    },

    container(c, sh, lw, ls, t) {
      const p = env.p;
      const W = p.cloudLit, S = p.cloudShade;
      wake(c, -52, 70, lw);
      reflect(c, -50, 48, t, sh.ph);
      c.lineWidth = lw;
      c.strokeStyle = env.ink;
      const hull = new Path2D('M-52,-6 L44,-6 Q52,-7 54,-9 L47,3 L-50,3 Q-54,0 -52,-6 Z');
      c.fillStyle = T('#7a2c34'); c.fill(hull); c.stroke(hull);
      c.save(); c.clip(hull);
      c.fillStyle = T('#2b2522'); c.fillRect(-60, 0, 120, 4);
      c.restore();
      // Containers.
      for (const b of sh.boxes) {
        const y = -6 - (b.r + 1) * 3.7;
        c.fillStyle = T(b.col); c.fillRect(b.x, y, 6.6, 3.5);
        c.fillStyle = rgba(INK, 0.22);
        if (ls > 0) c.fillRect(b.x, y, 1.5, 3.5); else c.fillRect(b.x + 5.1, y, 1.5, 3.5);
      }
      // Stern house with a funnel.
      c.fillStyle = W; c.fillRect(-50, -22, 14, 16);
      c.fillStyle = S;
      if (ls > 0) c.fillRect(-50, -22, 4, 16); else c.fillRect(-40, -22, 4, 16);
      c.strokeRect(-50, -22, 14, 16);
      windows(c, -48, -38, -18.6, 2); windows(c, -48, -38, -13, 2);
      rimLine(c, -50, -36, -22, lw);
      c.fillStyle = T('#d9483b'); c.fillRect(-46, -27, 6, 5);
      c.fillStyle = T('#2b2522'); c.fillRect(-46.4, -28, 6.8, 1.1);
      if (env.lights > 0.05) {
        glow(c, GLOW.white, -43, -29, 4.5, env.lights);
        glow(c, GLOW.red, 52, -8, 4, env.lights * 0.8);
        glow(c, GLOW.warm, -43, -16, 11, env.lights * 0.45);
      }
    },

    ferry(c, sh, lw, ls, t) {
      const p = env.p;
      const W = p.cloudLit, S = p.cloudShade;
      wake(c, -22, 44, lw);
      reflect(c, -20, 20, t, sh.ph);
      c.lineWidth = lw;
      c.strokeStyle = env.ink;
      const hull = new Path2D('M-24,-6 L20,-6 Q27,-6 25,-3 L20,2 L-22,2 Q-25,0 -24,-6 Z');
      c.fillStyle = W; c.fill(hull); c.stroke(hull);
      c.save(); c.clip(hull);
      c.fillStyle = T('#2f6fa8'); c.fillRect(-30, -2.5, 60, 6);
      c.restore();
      c.fillStyle = W; c.fillRect(-17, -12, 32, 6); c.strokeRect(-17, -12, 32, 6);
      c.fillStyle = S; if (ls > 0) c.fillRect(-17, -12, 4, 6); else c.fillRect(11, -12, 4, 6);
      windows(c, -15, 13, -9, 2.6);
      c.fillStyle = W; c.fillRect(-9, -17, 18, 5); c.strokeRect(-9, -17, 18, 5);
      windows(c, -7, 7, -14.5, 2.2);
      rimLine(c, -17, 15, -12, lw); rimLine(c, -9, 9, -17, lw);
      c.fillStyle = T('#d9483b'); c.fillRect(-4, -22, 5, 5); c.strokeRect(-4, -22, 5, 5);
      c.beginPath(); c.moveTo(5, -17); c.lineTo(5, -23); c.stroke();
      c.fillStyle = T('#f2b33d'); c.fillRect(5, -23, 4, 2.2);
      if (env.lights > 0.05) {
        glow(c, GLOW.white, 5, -23, 4, env.lights);
        glow(c, GLOW.warm, 0, -10, 14, env.lights * 0.45);
      }
    },

    fishing(c, sh, lw, ls, t) {
      const p = env.p;
      wake(c, -16, 40, lw);
      reflect(c, -14, 14, t, sh.ph);
      c.lineWidth = lw;
      c.strokeStyle = env.ink;
      const hull = new Path2D('M-18,-5 L14,-5 Q19,-6 19,-8 L14,2 L-15,2 Q-19,0 -18,-5 Z');
      c.fillStyle = T(sh.hue); c.fill(hull); c.stroke(hull);
      c.save(); c.clip(hull);
      c.fillStyle = p.cloudLit; c.fillRect(-20, -4, 40, 1.6);
      c.restore();
      c.fillStyle = p.cloudLit; c.fillRect(-14, -12, 10, 7); c.strokeRect(-14, -12, 10, 7);
      windows(c, -12.4, -5.6, -9, 2.4);
      rimLine(c, -14, -4, -12, lw);
      c.strokeStyle = env.ink;
      c.beginPath(); c.moveTo(4, -5); c.lineTo(4, -22); c.moveTo(4, -19); c.lineTo(16, -9); c.moveTo(4, -19); c.lineTo(-6, -12); c.stroke();
      c.fillStyle = T('#f2b33d'); c.fillRect(4, -22.5, 3.4, 2);
      if (env.lights > 0.05) {
        glow(c, GLOW.white, 4, -22, 4, env.lights);
        glow(c, GLOW.warm, -9, -9, 9, env.lights * 0.5);
      }
    },

    sail(c, sh, lw, ls, t) {
      const p = env.p;
      wake(c, -12, 28, lw);
      reflect(c, -10, 10, t, sh.ph);
      c.lineWidth = lw;
      c.strokeStyle = env.ink;
      c.fillStyle = p.cloudLit;
      c.beginPath(); c.moveTo(-13, -3); c.lineTo(13, -3); c.lineTo(9, 2); c.lineTo(-10, 2); c.closePath(); c.fill(); c.stroke();
      c.fillStyle = T(sh.hue); c.fillRect(-11, -1.2, 22, 1.4);
      c.fillStyle = sh.spin ? T(sh.hue) : mix('#ffffff', p.cloudLit, 0.3);
      c.beginPath(); c.moveTo(-1, -5); c.lineTo(-1, -33); c.lineTo(-13, -5); c.closePath(); c.fill(); c.stroke();
      c.fillStyle = sh.spin ? T('#ffffff') : mix('#ffffff', p.cloudShade, 0.35);
      c.beginPath(); c.moveTo(1, -5); c.lineTo(1, -27); c.lineTo(10, -5); c.closePath(); c.fill(); c.stroke();
      c.fillStyle = T('#d9483b'); c.fillRect(-1, -35.5, 4, 2.4);
      rimLine(c, -1, -1, -33, lw);
      if (env.lights > 0.05) glow(c, GLOW.white, 0, -34, 4, env.lights * 0.9);
    },
  };

  function drawShip(c, sh, t) {
    c.save();
    c.translate(sh.x, sh.y + Math.sin(t * 0.9 + sh.ph) * 0.5 * sh.s);
    c.rotate(Math.sin(t * 0.7 + sh.ph) * 0.012);
    c.scale(sh.dir * sh.s, sh.s);
    DRAW[sh.type](c, sh, 0.95 / sh.s, env.rimDir * sh.dir, t);
    c.restore();
    if (sh.gulls) {
      c.strokeStyle = rgba(env.p.cloudRim, 0.95);
      c.lineCap = 'round';
      for (const g of sh.gulls) {
        const gx = sh.x - sh.dir * g.dx * sh.s + Math.sin(t * 0.8 + g.ph) * 6;
        const gy = sh.y + g.dy * sh.s + Math.sin(t * 1.3 + g.ph) * 3;
        bird(c, gx, gy, 4.6 * sh.s + 1.6, Math.sin(t * 8 + g.ph) * 0.7, 1.1);
      }
    }
  }

  function bird(c, x, y, s, flap, lw) {
    const w = flap * 0.6;
    c.lineWidth = lw ?? Math.max(1, s * 0.26);
    c.beginPath();
    c.moveTo(x - s, y - s * (0.2 + w));
    c.quadraticCurveTo(x - s * 0.45, y - s * (0.55 + w * 0.6), x, y);
    c.quadraticCurveTo(x + s * 0.45, y - s * (0.55 + w * 0.6), x + s, y - s * (0.2 + w));
    c.stroke();
  }

  // ---- Sky things

  function drawJet(c, j, t) {
    const { p, night, lights } = env;
    // Contrail: bucketed by age so it fades and widens with few strokes.
    const BK = 6;
    const life = 50;
    c.lineCap = 'round';
    const day = night < 0.5;
    const col = day ? mix('#ffffff', '#ffd9b0', env.warm * 0.7) : p.cloudRim;
    const base = day ? 0.95 : 0.3;
    const pts = j.trail;
    for (let b = 0; b < BK; b++) {
      const age = ((b + 0.5) / BK) * life;
      c.strokeStyle = rgba(col, base * Math.pow(1 - age / life, 1.3));
      c.lineWidth = (1.6 + 3.6 * (age / life)) * j.sc;
      if (day) { c.shadowColor = 'rgba(40,80,140,0.45)'; c.shadowBlur = 3; }
      c.beginPath();
      let any = false;
      for (let i = 1; i < pts.length; i++) {
        const bi = Math.min(BK - 1, Math.floor(((clock - pts[i].at) / life) * BK));
        if (bi !== b) continue;
        c.moveTo(pts[i - 1].x, pts[i - 1].y); c.lineTo(pts[i].x, pts[i].y); any = true;
      }
      if (any) c.stroke();
    }
    c.shadowBlur = 0; c.shadowColor = 'transparent';
    if (j.done) return;
    c.save();
    c.translate(j.x, j.y);
    c.scale(j.dir * j.sc * 1.5, j.sc * 1.5);
    const dayJet = night < 0.5;
    c.fillStyle = dayJet ? '#f3f6fb' : p.cloudLit;
    c.strokeStyle = 'rgba(52,78,122,0.85)'; c.lineWidth = 0.55;
    c.beginPath(); c.moveTo(-9, -1.1); c.lineTo(6, -1.1); c.quadraticCurveTo(11, 0, 6, 1.1); c.lineTo(-9, 1.1); c.closePath(); c.fill(); if (dayJet) c.stroke();
    c.fillStyle = dayJet ? '#6f87ad' : p.cloudShade;
    c.beginPath(); c.moveTo(2, 0.8); c.lineTo(-3.4, 4.6); c.lineTo(-5.4, 4.6); c.lineTo(-1.2, 0.8); c.closePath(); c.fill();
    c.beginPath(); c.ellipse(-1, 2.6, 1.6, 0.7, 0, 0, Math.PI * 2); c.fill();
    if (dayJet) { c.fillStyle = '#7e93b6'; c.fillRect(-9, 0.2, 15, 0.9); }
    c.fillStyle = dayJet ? '#d9503c' : p.cloudLit;
    c.beginPath(); c.moveTo(-8.4, -1); c.lineTo(-11, -4.4); c.lineTo(-9, -4.4); c.lineTo(-5.8, -1); c.closePath(); c.fill();
    c.fillStyle = env.rim; c.fillRect(-9, -1.2, 15, 0.45);
    c.restore();
    if (lights > 0.05) {
      const x = (dx) => j.x + j.dir * dx * j.sc * 1.5;
      const y = (dy) => j.y + dy * j.sc * 1.5;
      glow(c, GLOW.red, x(-4.4), y(4.6), 4, lights * 0.9);
      glow(c, GLOW.green, x(5), y(-0.6), 3.4, lights * 0.8);
      if (((t * 0.7 + j.x * 0.001) % 1) < 0.1) glow(c, GLOW.white, x(-10), y(-3.6), 7, lights);
      if (((t * 0.9 + 0.5) % 1.3) < 0.12) glow(c, GLOW.red, x(-1), y(1.4), 6, lights);
    }
  }

  function drawBalloon(c, b, t) {
    const { p, night, warm } = env;
    const a = 1 - clamp01((night - 0.3) / 0.3);
    if (a <= 0.01) return;
    c.save();
    c.globalAlpha = a;
    c.translate(b.x, b.y + Math.sin(t * 0.35 + b.ph) * 3);
    c.rotate(Math.sin(t * 0.5 + b.ph) * 0.035);
    c.scale(b.r, b.r);
    const lw = 0.9 / b.r;
    const N = 3;
    const gore = (u0, u1) => {
      const p0 = new Path2D();
      p0.moveTo(0.27 * u0, 0);
      p0.quadraticCurveTo(2.05 * u0, -1.25, 0, -2.3);
      p0.quadraticCurveTo(2.05 * u1, -1.25, 0.27 * u1, 0);
      p0.closePath();
      return p0;
    };
    // Basket and ropes behind the envelope's lower edge.
    c.strokeStyle = env.ink; c.lineWidth = lw;
    c.beginPath(); c.moveTo(-0.22, -0.02); c.lineTo(-0.15, 0.58); c.moveTo(0.22, -0.02); c.lineTo(0.15, 0.58); c.stroke();
    c.fillStyle = T('#8a5a3a'); c.fillRect(-0.2, 0.55, 0.4, 0.26); c.strokeRect(-0.2, 0.55, 0.4, 0.26);
    if (Math.sin(t * 7 + b.ph) > 0.4) { c.fillStyle = T('#ffb23c'); c.beginPath(); c.ellipse(0, 0.12, 0.07, 0.14, 0, 0, Math.PI * 2); c.fill(); }
    for (let k = -N; k < N; k++) {
      c.fillStyle = T(b.cols[(k + N) % b.cols.length]);
      c.fill(gore(k / N, (k + 1) / N));
    }
    // Shade on the side away from the light, a rim on the lit one.
    const side = env.rimDir * b.dir * 0 + env.rimDir; // world side of the light
    c.fillStyle = rgba(p.cloudShade, 0.42);
    c.fill(side > 0 ? gore(-1, -0.34) : gore(0.34, 1));
    c.strokeStyle = warm > 0.12 ? '#ffe3a0' : p.cloudRim;
    c.lineWidth = lw * 1.8;
    c.beginPath();
    if (side > 0) { c.moveTo(0.27, 0); c.quadraticCurveTo(2.05, -1.25, 0, -2.3); } else { c.moveTo(-0.27, 0); c.quadraticCurveTo(-2.05, -1.25, 0, -2.3); }
    c.stroke();
    c.strokeStyle = env.ink; c.lineWidth = lw;
    c.stroke(gore(-1, -1)); c.stroke(gore(1, 1));
    c.restore();
    c.globalAlpha = 1;
  }

  function drawPlane(c, pl, t) {
    const { p, warm } = env;
    const bob = Math.sin(t * 1.1 + pl.ph) * 3;
    const y = pl.y + bob;
    const sc = pl.sc;
    const d = pl.dir;
    // Banner first (it trails behind), drawn unflipped so text reads right.
    if (pl.text) {
      const bx = pl.x - d * (17 * sc + 16);
      const h = 21;
      const left = d > 0 ? bx - pl.wb : bx;
      const wave = (x) => {
        const dist = d > 0 ? bx - x : x - bx;
        return Math.sin(t * 3.2 - dist * 0.09 + pl.ph) * (0.6 + 3 * (dist / pl.wb));
      };
      c.strokeStyle = env.ink; c.lineWidth = 0.9;
      c.beginPath(); c.moveTo(pl.x - d * 17 * sc, y); c.lineTo(bx, y + wave(bx)); c.stroke();
      const top = new Path2D();
      const bot = [];
      for (let i = 0; i <= 12; i++) {
        const x = left + (pl.wb * i) / 12;
        const yy = y + wave(x);
        if (i === 0) top.moveTo(x, yy - h / 2); else top.lineTo(x, yy - h / 2);
        bot.push([x, yy + h / 2]);
      }
      for (let i = bot.length - 1; i >= 0; i--) top.lineTo(bot[i][0], bot[i][1]);
      top.closePath();
      c.fillStyle = p.cloudLit; c.fill(top);
      c.strokeStyle = env.ink; c.stroke(top);
      c.save();
      c.clip(top);
      c.fillStyle = rgba(p.cloudShade, 0.55);
      c.fillRect(left, y - h / 2 + h * 0.62 - 6, pl.wb, h);
      c.restore();
      c.font = '700 15px "Segoe UI", system-ui, sans-serif';
      c.textBaseline = 'middle';
      c.fillStyle = T('#c8402f');
      let x = left + 12;
      pl.widths.forEach((w, i) => {
        const chars = [...pl.text];
        c.fillText(chars[i], x, y + wave(x + w / 2) + 0.5);
        x += w;
      });
    }
    c.save();
    c.translate(pl.x, y);
    c.rotate(Math.sin(t * 0.8 + pl.ph) * 0.03);
    c.scale(d * sc, sc);
    const red = T('#d9483b');
    c.lineWidth = 0.8; c.strokeStyle = env.ink;
    // Tail, body, wing.
    c.fillStyle = red;
    c.beginPath(); c.moveTo(-14, -1.5); c.lineTo(-17.5, -7.5); c.lineTo(-12.5, -5); c.lineTo(-9, -2.6); c.closePath(); c.fill(); c.stroke();
    const body = new Path2D('M-15,-1.5 L6,-4.2 Q12.5,-4.2 13.2,-1 Q12.4,2.8 6,3.2 L-15,0.6 Z');
    c.fillStyle = p.cloudLit; c.fill(body); c.stroke(body);
    c.save(); c.clip(body);
    c.fillStyle = red; c.fillRect(-16, -0.4, 32, 1.7);
    c.fillStyle = p.cloudShade; c.fillRect(-16, 1.8, 32, 3);
    c.restore();
    c.fillStyle = mix(p.windowDay, '#bfe3f5', 0.5); c.beginPath(); c.ellipse(3, -2.2, 3, 1.4, 0, 0, Math.PI * 2); c.fill();
    c.fillStyle = p.cloudLit;
    c.beginPath(); c.moveTo(-4.6, -5.6); c.lineTo(8, -5.6); c.lineTo(6.6, -4.2); c.lineTo(-5.4, -4.2); c.closePath(); c.fill(); c.stroke();
    c.strokeStyle = env.rim; c.lineWidth = 0.6; c.beginPath(); c.moveTo(-4, -5.7); c.lineTo(7.6, -5.7); c.stroke();
    c.strokeStyle = env.ink; c.lineWidth = 0.7;
    c.beginPath(); c.moveTo(3, -4.2); c.lineTo(1.4, 0); c.moveTo(4.6, 3); c.lineTo(4.6, 5); c.stroke();
    c.fillStyle = '#2b2522'; c.beginPath(); c.arc(4.6, 5.4, 1.5, 0, Math.PI * 2); c.fill();
    c.fillStyle = p.cloudShade; c.beginPath(); c.ellipse(-12.6, -1.8, 3, 0.9, 0, 0, Math.PI * 2); c.fill();
    // Propeller: a blur disc and one blade at a time.
    c.fillStyle = rgba('#ffffff', 0.28);
    c.beginPath(); c.ellipse(13.6, -0.6, 0.9, 5, 0, 0, Math.PI * 2); c.fill();
    const a = t * 38;
    c.strokeStyle = rgba(INK, 0.6); c.lineWidth = 0.8;
    c.beginPath(); c.moveTo(13.6, -0.6 + Math.sin(a) * 4.6); c.lineTo(13.6, -0.6 - Math.sin(a) * 4.6); c.stroke();
    if (warm > 0.12) { c.fillStyle = rgba('#ffe3a0', 0.9 * warm); c.fillRect(-4, -5.8, 11, 0.7); }
    c.restore();
    if (env.lights > 0.05) {
      glow(c, GLOW.red, pl.x - d * 3, y - 6 * sc, 5, env.lights);
    }
  }

  function drawFlock(c, f, t) {
    const a = Math.max(0.25, 1 - env.night * 0.85);
    c.strokeStyle = rgba(env.p.bird, 0.85 * a);
    c.lineCap = 'round';
    for (let i = 0; i < f.n; i++) {
      const k = Math.ceil(i / 2);
      const sgn = i % 2 ? 1 : -1;
      const x = f.x - f.dir * k * 15 * f.s;
      const y = f.y + (i === 0 ? 0 : sgn * k * 8 * f.s) + Math.sin(t * 0.8 + f.ph + k) * 2;
      bird(c, x, y, 6.4 * f.s, Math.sin(t * 7.5 + i * 0.6 + f.ph), null);
    }
  }

  // ---- The train

  function drawTrain(c, t) {
    if (!train) return;
    const { p, lights } = env;
    const tr = train;
    const lit = p.litWindows > 0.3 ? lights : 0;
    c.save();
    c.beginPath(); c.rect(tunnelX + 4, deckY - 40, X1 - tunnelX + 80, 44); c.clip();
    c.translate(tr.x, deckY);
    c.scale(tr.dir, 1);
    const ls = env.rimDir * tr.dir;
    c.lineWidth = 0.9;
    c.strokeStyle = env.ink;
    for (let i = 0; i < tr.n; i++) {
      const x1 = -i * 47;
      const x0 = x1 - 44;
      const head = i === 0;
      const body = new Path2D();
      if (head) {
        body.moveTo(x0, -13); body.lineTo(x1 - 4, -13); body.quadraticCurveTo(x1 + 0.4, -12.6, x1 + 1, -8); body.lineTo(x1 + 1, -3.2); body.lineTo(x0, -3.2); body.closePath();
      } else {
        body.roundRect(x0, -13, 44, 9.8, 2.4);
      }
      c.fillStyle = p.cloudLit; c.fill(body); c.stroke(body);
      c.save(); c.clip(body);
      c.fillStyle = T(tr.hue); c.fillRect(x0 - 2, -6.8, 50, 3.4);
      c.fillStyle = rgba(p.cloudShade, 0.6); c.fillRect(x0 - 2, -4.1, 50, 1.2);
      if (ls > 0) { c.fillStyle = rgba(p.cloudShade, 0.5); c.fillRect(x0, -13, 3, 10); } else { c.fillStyle = rgba(p.cloudShade, 0.5); c.fillRect(x1 - 3, -13, 3, 10); }
      c.restore();
      c.strokeStyle = env.rim; c.lineWidth = 1.1;
      c.beginPath(); c.moveTo(x0 + 2, -12.9); c.lineTo(x1 - (head ? 5 : 2), -12.9); c.stroke();
      c.strokeStyle = env.ink; c.lineWidth = 0.9;
      // Windows and doors.
      c.save();
      c.setLineDash([5.2, 2.6]);
      c.lineWidth = 3.6;
      c.strokeStyle = lit > 0.05 ? mix(p.windowDay, '#ffd98a', lit) : mix(p.windowDay, '#9fc4e0', 0.25 * (1 - env.night));
      c.beginPath(); c.moveTo(x0 + 3, -9.6); c.lineTo(x1 - (head ? 10 : 2), -9.6); c.stroke();
      c.restore();
      if (head) {
        c.fillStyle = mix(p.windowDay, '#1f2a3d', 0.4);
        c.beginPath(); c.moveTo(x1 - 7.4, -11.6); c.lineTo(x1 - 3, -11.6); c.quadraticCurveTo(x1 - 0.4, -11.2, x1 + 0.3, -8); c.lineTo(x1 - 7.4, -8); c.closePath(); c.fill();
        c.fillStyle = lit > 0.05 ? '#fff4c8' : p.cloudRim;
        c.beginPath(); c.arc(x1 + 0.4, -5.2, 1.1, 0, Math.PI * 2); c.fill();
      }
      // Roof gear: a vent, and a pantograph on the second car (or the first).
      c.fillStyle = p.cloudShade;
      c.fillRect(x0 + 8, -14.2, 7, 1.3);
      if (i === (tr.n > 1 ? 1 : 0)) {
        const px = x0 + 22;
        c.strokeStyle = rgba(INK, 0.7); c.lineWidth = 0.8;
        c.beginPath(); c.moveTo(px - 3, -13.2); c.lineTo(px, -18.4); c.lineTo(px + 3, -13.2); c.moveTo(px - 2.2, -18.6); c.lineTo(px + 2.2, -18.6); c.stroke();
      }
      // Bogies.
      c.fillStyle = '#3a3540';
      c.fillRect(x0 + 4, -3.4, 8, 2.6); c.fillRect(x1 - 12, -3.4, 8, 2.6);
      if (lit > 0.05) glow(c, GLOW.warm, (x0 + x1) / 2, -8, 34, lit * 0.28);
    }
    // Headlight beam at night.
    if (lit > 0.05) {
      glow(c, GLOW.white, 1.2, -5.2, 9, lit);
      c.fillStyle = rgba('#fff4c8', 0.12 * lit);
      c.beginPath(); c.moveTo(1, -6); c.lineTo(60, -12); c.lineTo(60, 0); c.closePath(); c.fill();
    }
    c.restore();
  }

  // ---- Layers (called by sky.js with the world transform already set)

  function drawHigh(c, t) {
    if (!env) return;
    for (const j of jets) drawJet(c, j, t);
  }

  function drawAir(c, t) {
    if (!env) return;
    for (const f of flocks) drawFlock(c, f, t);
    for (const b of balloons) drawBalloon(c, b, t);
    if (plane) drawPlane(c, plane, t);
  }

  function drawSea(c, t) {
    if (!env || !ships.length) return;
    c.save();
    c.clip(waterClip);
    const order = ships.slice().sort((a, b) => a.y - b.y);
    for (const sh of order) drawShip(c, sh, t);
    c.restore();
  }

  return { setState, update, drawHigh, drawAir, drawSea, drawTrain };
}
