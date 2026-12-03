// behavior.js — each agent's day: idle routines between points of interest,
// chatting, and reacting to live state (an order, done, out of usage, away).
//
// It only decides where an agent goes, which way it faces and what it plays.
// Everything is placed through the Agent API in OFFICE/PLAN.md; any member
// that does not exist yet is skipped, so the page never breaks.

import { POI, WALK, DESK, LAYOUT, PPM, scaleAtY, scaleAtDepth, project, toFloor } from './world.js';
import * as nav from './nav.js';
import { ROSTER } from './roster.js';
import { live, K, RAPIDO } from './live.js';

const rand = (a, b) => a + Math.random() * (b - a);
const pick = (list) => list[Math.floor(Math.random() * list.length)];
function weighted(items) {
  let r = Math.random() * items.reduce((s, i) => s + i[1], 0);
  for (const [v, w] of items) if ((r -= w) <= 0) return v;
  return items[0][0];
}
const T = (a, b) => rand(a, b) * K; // a natural duration, scaled by ?rapido=1
const WALK_BOOST = RAPIDO ? 2.5 : 1;

const SCENE = new URLSearchParams(location.search).get('escena'); // debug: ?escena=sofa
const BUSY = new Set(['working', 'sleeping']);
// The sofa sit, seen from the front. The cushion's top is 0.46 m up and runs
// z 1.56-1.96 (room.js, sofa()). The hips sink into it at mid-depth, the
// thighs run toward us to the knees just past its front edge, and the shins
// hang to the floor in front of the base (FB_SEAT in agent-art.js is drawn to
// these numbers). The drawing's plane is the knees' depth.
const SOFA_HIP = { y: 0.40, z: 1.72 };
const SOFA_KNEE_Z = 2.02;

let office = null;
const bs = []; // one state machine per agent
const reserved = new Map(); // POI name -> agent id

/** Call an Agent API member if it exists. */
function call(a, name, ...args) {
  try { return a[name]?.(...args); } catch (err) { console.warn('agent', a.id, name, err); }
}

// ---------------------------------------------------------------------------
// Placement

function homeZ(a) { return a.home?.z ?? project(0, 0, DESK.seatZ)[1]; }

function placeB(b) {
  const a = b.a;
  if (b.mode === 'seat-desk' && a.home) {
    a.place(a.home.x, a.home.y, a.home.s, homeZ(a));
  } else if (b.mode === 'seat-sofa') {
    const [x, y] = project(nav.SOFA_FEET.x, SOFA_HIP.y, SOFA_HIP.z);
    // In front of sofa.front (z = its baseline), so the legs hang over the seat's face.
    a.place(x, y, scaleAtDepth(SOFA_KNEE_Z), project(0, 0, LAYOUT.sofa.z1)[1] + 3);
  } else if (b.mode === 'stand') {
    a.place(b.x, b.y, scaleAtY(b.y), b.y);
  }
}

function deskPoi(b) { return POI[ROSTER[b.id].desk]; }
function resolvePoi(b, name) {
  if (name === 'desk') return deskPoi(b);
  return POI[name];
}

/** Stand at floor metres (mx, mz); b.x / b.y are the same spot in world px. */
function setPos(b, mx, mz) {
  b.mx = mx; b.mz = mz;
  const p = project(mx, 0, mz);
  b.x = p[0]; b.y = p[1];
}

// ---------------------------------------------------------------------------
// Plans

function release(b) {
  for (const [k, v] of reserved) if (v === b.id) reserved.delete(k);
}

/** A POI too near one somebody else is going to (0.5 m) counts as taken. */
function crowded(n) {
  for (const r of reserved.keys()) {
    if (r === n) return true;
    if (Math.hypot(POI[r].mx - POI[n].mx, POI[r].mz - POI[n].mz) < 0.5) return true;
  }
  return false;
}

function claim(b, names) {
  const free = names.filter((n) => !crowded(n));
  if (!free.length) return null;
  const n = pick(free);
  reserved.set(n, b.id);
  return n;
}

function setPlan(b, steps, tag = 'desk') {
  release(b);
  if (b.chat) b.chat.cancelled = true;
  b.chat = null;
  b.queue = steps;
  b.cur = null;
  b.tag = tag;
}

const upCount = () => bs.filter((b) => b.tag === 'excursion' && b.mode !== 'hidden').length;
const upCap = () => (bs.filter((b) => b.mode !== 'hidden').length >= 3 ? 2 : 1);

const closing = () => ({ sit: 'desk', act: 'sit-type', dur: 2 * K, hold: 'none', emote: [null] });

function deskAct(b) {
  const act = weighted([['sit-type', 60], ['sit-think', 22], ['sit-idle', 18]]);
  const dur = act === 'sit-type' ? T(25, 90) : T(12, 35);
  const step = { sit: 'desk', act, dur, hold: 'none' };
  if (act === 'sit-think' && Math.random() < 0.35) step.emote = ['idea', 3];
  return step;
}

function planIdle(b) {
  release(b);
  b.chat = null;
  const wasUp = b.tag === 'excursion';
  b.tag = 'desk';
  const steps = [];
  if (b.mode !== 'seat-desk') steps.push({ go: 'desk' });
  const canUp = !wasUp && !b.justBack && upCount() < upCap();
  b.justBack = wasUp;
  if (!canUp || Math.random() < 0.45) {
    steps.push(deskAct(b));
  } else {
    const kind = weighted([['coffee', 22], ['window', 18], ['fridge', 12], ['plants', 12],
      ['book', 14], ['stretch', 10], ['chat', 14]]);
    const ex = excursion(b, kind);
    if (ex) { steps.push(...ex); b.tag = 'excursion'; } else steps.push(deskAct(b));
  }
  b.queue = steps;
}

function excursion(b, kind) {
  switch (kind) {
    case 'coffee': {
      if (!claim(b, ['coffee'])) return null;
      return [
        { go: 'coffee' },
        { stand: 'use-counter', view: 'back', dur: T(7, 11) },
        { go: 'desk', hold: 'mug' },
        { sit: 'desk', act: 'sit-drink', dur: T(5, 9), emote: ['coffee', 3] },
        { sit: 'desk', act: 'sit-idle', dur: T(4, 10) },
        closing(),
      ];
    }
    case 'fridge': {
      if (!claim(b, ['fridge'])) return null;
      return [
        { go: 'fridge' },
        { stand: 'reach-low', view: 'back', dur: T(5, 8) },
        { go: 'desk', hold: 'snack' },
        { sit: 'desk', act: 'sit-idle', dur: T(8, 16) },
        closing(),
      ];
    }
    case 'window': {
      const w = claim(b, ['window.1', 'window.2', 'window.3']);
      if (!w) return null;
      return [{ go: w }, { stand: 'look-out', view: 'back', dur: T(15, 50) }, { go: 'desk' }, closing()];
    }
    case 'plants': {
      const p = claim(b, ['plants.fig', 'plants.ledge', 'plants.pothos']);
      if (!p) return null;
      return [
        { go: p, hold: 'can' },
        { stand: 'water', dur: T(10, 20) },
        { go: 'desk', hold: 'none' },
        closing(),
      ];
    }
    case 'book': {
      if (!claim(b, ['bookshelf']) || !claim(b, ['sofa'])) { release(b); return null; }
      return [
        { go: 'bookshelf' },
        { stand: 'reach-high', view: 'back', dur: T(5, 8) },
        { go: 'sofa', hold: 'book' },
        { sit: 'sofa', act: 'sit-read', dur: T(40, 120) },
        { go: 'desk', hold: 'none' },
        closing(),
      ];
    }
    case 'stretch': {
      return [
        { go: 'desk' },
        { stand: 'stretch', view: 'back', dur: T(4, 6) },
        closing(),
      ];
    }
    case 'chat': return chatPlan(b);
    default: return null;
  }
}

/** Two idle agents meet on the lane, face each other and talk. */
function chatPlan(b) {
  if (upCount() + 2 > upCap()) return null;
  const partners = bs.filter((o) => o !== b && o.mode === 'seat-desk' && o.live === 'idle'
    && o.tag === 'desk' && o.cur?.sit === 'desk' && !o.chat);
  if (!partners.length) return null;
  const o = pick(partners);
  const left = POI[ROSTER[b.id].desk].x <= POI[ROSTER[o.id].desk].x ? b : o;
  const right = left === b ? o : b;
  const mx = (deskPoi(b).x + deskPoi(o).x) / 2;
  const gap = 62 * WALK.s;
  const chat = { cancelled: false, ready: new Set() };
  const talk = T(10, 28);
  const mine = (who, face, dx) => [
    { go: { x: mx + dx, y: WALK.y }, face, chat },
    { sync: chat, who: who.id, chat },
    { stand: 'talk', view: face, dur: talk, emote: ['talk', talk], chat },
    { go: 'desk' },
    closing(),
  ];
  setPlan(o, mine(o, o === left ? 'right' : 'left', o === left ? -gap : gap), 'excursion');
  o.chat = chat;
  b.chat = chat;
  return mine(b, b === left ? 'right' : 'left', b === left ? -gap : gap);
}

// ---------------------------------------------------------------------------
// Live reactions

function reactLive(b, act) {
  if (SCENE === 'librero') return; // debug scene: no live reactions, the walk plays out
  const prev = b.live;
  b.live = act;
  if (act === 'vacant' || prev === act) return;
  call(b.a, 'emote', null);
  if (act === 'working') {
    const order = { emote: ['order', 4], hold: 'none' };
    if (b.mode === 'hidden') {
      setPlan(b, [{ show: true }, { go: 'desk', hurry: true, ...order }, { sit: 'desk', act: 'sit-type-fast', dur: Infinity }], 'order');
    } else if (b.mode === 'seat-desk') {
      setPlan(b, [{ sit: 'desk', act: 'sit-type-fast', dur: Infinity, ...order }], 'order');
    } else {
      setPlan(b, [{ go: 'desk', hurry: true, ...order }, { sit: 'desk', act: 'sit-type-fast', dur: Infinity }], 'order');
    }
  } else if (act === 'done') {
    const wave = Math.random() < 0.5;
    setPlan(b, [
      { go: 'desk', hurry: true, emote: ['done', 5], hold: 'none' },
      { stand: wave ? 'wave' : 'stretch', view: wave ? 'front' : 'back', dur: 3.5 },
      { sit: 'desk', act: 'sit-idle', dur: 2 },
    ], 'desk');
  } else if (act === 'sleeping') {
    if (b.mode === 'hidden') setPlan(b, [{ show: true }, { go: 'desk' }], 'order');
    else setPlan(b, [{ go: 'desk', hold: 'none' }], 'order');
    b.queue.push({ sit: 'desk', act: 'sleep-desk', dur: Infinity, emote: ['zzz', 3600] });
  } else if (act === 'away') {
    if (b.mode === 'hidden') return;
    setPlan(b, [{ go: 'door', hold: 'none' }, { hide: true }], 'away');
  } else if (act === 'idle') {
    if (b.mode === 'hidden') {
      setPlan(b, [{ show: true }, { go: 'desk' }, { sit: 'desk', act: 'sit-type', dur: T(3, 10) }], 'desk');
    } else if (prev === 'working' || prev === 'sleeping') {
      // Back to the usual day; a sleeper wakes with a stretch.
      const st = prev === 'sleeping' ? [{ go: 'desk', emote: [null] }, { stand: 'stretch', view: 'back', dur: 3.5 }] : [];
      setPlan(b, st, 'desk');
    }
    // 'done' -> 'idle': the celebration plan finishes by itself
  }
}

// ---------------------------------------------------------------------------
// Step execution

function startStep(b, st) {
  const a = b.a;
  b.cur = st;
  b.t = 0;
  if (st.chat?.cancelled) return endStep(b);
  if (st.emote) call(a, 'emote', ...st.emote);
  if (st.hold !== undefined) call(a, 'hold', st.hold);

  if (st.go) {
    const named = typeof st.go === 'string';
    const poi = named ? resolvePoi(b, st.go) : st.go;
    if (b.mode.startsWith('seat')) {
      // Stand up where the feet are: the desk's seat, or in front of the sofa.
      if (b.mode === 'seat-desk') { b.at = ROSTER[b.id].desk; setPos(b, deskPoi(b).mx, deskPoi(b).mz); }
      else { b.at = 'sofa'; setPos(b, nav.SOFA_FEET.x, nav.SOFA_FEET.z); }
      b.mode = 'stand';
      call(a, 'play', 'walk', { speed: 0 });
    }
    let r = [];
    if (b.mode !== 'hidden') {
      const spec = named ? { poi: poi.name } : (({ x, z }) => ({ x, z }))(toFloor(poi.x, poi.y));
      r = nav.route({ x: b.mx, z: b.mz }, b.at, spec) || [];
      if (!r.length && named && Math.hypot(b.mx - poi.mx, b.mz - poi.mz) > 0.3) console.warn('nav: no route to', poi.name);
    }
    b.routeAll = [{ x: b.mx, z: b.mz }, ...r];
    b.route = r;
    b.goal = named ? poi.name : null;
    b.face = st.face || poi.face || 'back';
    b.speed = (a.walkSpeed || 110) * (st.hurry ? 1.8 : 1) * WALK_BOOST;
    b.lastView = null;
    if (!r.length) return arrive(b);
    call(a, 'play', 'walk', { speed: b.speed });
    faceSegment(b);
  } else if (st.sit) {
    b.mode = st.sit === 'sofa' ? 'seat-sofa' : 'seat-desk';
    b.routeAll = null;
    placeB(b);
    call(a, 'setView', st.sit === 'sofa' ? 'front' : 'back');
    call(a, 'play', st.act, {});
    b.t = st.dur;
  } else if (st.stand) {
    call(a, 'setView', st.view || b.face || 'back');
    call(a, 'play', st.stand, {});
    b.t = st.dur;
  } else if (st.sync) {
    st.sync.ready.add(st.who);
    call(a, 'setView', b.face || 'back');
    call(a, 'play', 'stand-idle', {});
    b.t = 12; // do not wait for ever
  } else if (st.hide) {
    a.el.style.display = 'none';
    b.mode = 'hidden';
    b.cur = null;
    b.queue = [];
  } else if (st.show) {
    const d = POI.door;
    a.el.style.display = '';
    b.mode = 'stand';
    b.at = 'door';
    setPos(b, d.mx, d.mz);
    placeB(b);
    call(a, 'setView', 'right');
    endStep(b);
  } else {
    endStep(b);
  }
}

function arrive(b) {
  b.at = b.goal || null;
  call(b.a, 'setView', b.face);
  call(b.a, 'play', 'stand-idle', {});
  endStep(b);
}

function endStep(b) {
  if (b.cur?.emote && b.cur.stand) call(b.a, 'emote', null);
  b.cur = null;
}

/** Face the way the current leg goes, with some hysteresis so a diagonal does not flicker. */
function faceSegment(b) {
  const p = b.route[0];
  if (!p) return;
  const dx = p.x - b.mx, dz = p.z - b.mz;
  if (Math.hypot(dx, dz) < 0.04) return;
  const horiz = b.lastView === 'left' || b.lastView === 'right';
  const k = b.lastView ? (horiz ? 1.3 : 0.77) : 1; // keep the current axis unless the other clearly wins
  const view = Math.abs(dx) * k >= Math.abs(dz) ? (dx > 0 ? 'right' : 'left') : (dz > 0 ? 'front' : 'back');
  if (view !== b.lastView) {
    b.lastView = view;
    call(b.a, 'setView', view);
  }
}

function walkStep(b, dt) {
  if (!b.route.length) return arrive(b);
  let left = (b.speed / PPM) * dt; // metres this frame
  while (left > 0 && b.route.length) {
    const p = b.route[0];
    const dx = p.x - b.mx, dz = p.z - b.mz;
    const d = Math.hypot(dx, dz);
    if (d <= left) {
      setPos(b, p.x, p.z);
      left -= d;
      b.route.shift();
      faceSegment(b);
    } else {
      setPos(b, b.mx + (dx / d) * left, b.mz + (dz / d) * left);
      left = 0;
    }
  }
  placeB(b);
  if (!b.route.length) arrive(b);
}

function updateB(b, dt) {
  if (b.mode === 'hidden' && !b.cur && !b.queue.length) return;
  if (!b.cur) {
    if (!b.queue.length) {
      if (BUSY.has(b.live) || b.live === 'away') return;
      planIdle(b);
    }
    startStep(b, b.queue.shift());
    return;
  }
  const st = b.cur;
  if (st.go) return walkStep(b, dt);
  if (st.chat?.cancelled) return endStep(b);
  if (st.sync) {
    b.t -= dt;
    if (st.sync.ready.size >= 2 || b.t <= 0) endStep(b);
    return;
  }
  if (st.dur !== Infinity) {
    b.t -= dt;
    if (b.t <= 0) endStep(b);
  }
}

// ---------------------------------------------------------------------------

function initialPlacement(b, act) {
  b.live = act;
  if (act === 'away') {
    b.a.el.style.display = 'none';
    b.mode = 'hidden';
    return;
  }
  if (SCENE === 'librero' && b.id === 'ymir' && act !== 'working' && act !== 'sleeping') {
    // Debug: Ymir starts on the lane and walks to the bookshelf (round the sofa).
    b.live = 'idle';
    b.mode = 'stand';
    setPos(b, 1.8, 2.15);
    placeB(b);
    call(b.a, 'setView', 'right');
    call(b.a, 'play', 'stand-idle', {});
    reserved.set('bookshelf', b.id);
    b.tag = 'excursion';
    b.queue = [{ go: 'bookshelf' }, { stand: 'reach-high', view: 'back', dur: T(5, 8) }, { go: 'desk' }, closing()];
    return;
  }
  b.mode = 'seat-desk';
  placeB(b);
  call(b.a, 'setView', 'back');
  if (act === 'working') {
    b.tag = 'order';
    b.queue = [{ sit: 'desk', act: 'sit-type-fast', dur: Infinity, hold: 'none' }];
  } else if (act === 'sleeping') {
    b.tag = 'order';
    b.queue = [{ sit: 'desk', act: 'sleep-desk', dur: Infinity, hold: 'none', emote: ['zzz', 3600] }];
  } else if (SCENE === 'sofa' && b.id === 'erwin') {
    b.live = 'idle';
    b.queue = [{ sit: 'sofa', act: 'sit-read', dur: Infinity, hold: 'book' }];
  } else {
    b.live = 'idle';
    // Staggered, so the three do not all get up together.
    b.queue = [{ sit: 'desk', act: 'sit-type', dur: T(4, 30), hold: 'none' }];
  }
}

export function init(o) {
  office = o;
  const map = o.agents?.agents ?? o.agents ?? {};
  const ids = Object.keys(map).filter((id) => typeof map[id]?.place === 'function');
  ids.forEach((id, idx) => {
    const a = map[id];
    a.controlled = true;
    bs.push({ id, a, idx, mode: 'seat-desk', x: 0, y: 0, queue: [], cur: null, t: 0, live: 'idle', tag: 'desk',
      route: [], routeAll: null, mx: 0, mz: 0, at: null, goal: null, speed: 0, face: 'back', lastView: null, chat: null, justBack: false });
  });
  let first = true;
  live.subscribe((state) => {
    for (const b of bs) {
      const act = state.agents?.[b.id]?.activity || 'idle';
      if (first) initialPlacement(b, act);
      else reactLive(b, act);
    }
    first = false;
  });
  const step = (dt) => { for (const b of bs) updateB(b, dt); };
  o.onUpdate(step);
  o.behavior = { agents: bs, reserved, step }; // step(dt): debugging aid
  o.nav = nav; // office.nav.check() prints the unreachable POIs
  if (new URLSearchParams(location.search).get('nav')) nav.initOverlay(o);
}
