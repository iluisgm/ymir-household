// poses.js — the pose sheet: every agent in every view and every action,
// animated, on a plain background. Dev page; not served by /oficina.
//
// Query: ?only=walk,drink (actions) &views=front,right &ids=joy &zoom=2
//        &strips=0 (hide the walk and emote strips) &at=2 (action time to start at) &freeze=1 (stop time)

import { createAgent, makeUpdater, STAND_ACTIONS, SIT_ACTIONS, EMOTES, ITEMS, VIEW_IDS } from '../js/agents.js';
import { AGENT_IDS } from '../js/roster.js';

const q = new URLSearchParams(location.search);
const list = (k, all) => (q.get(k) ? q.get(k).split(',').filter((v) => all.includes(v)) : all);
const actions = list('only', [...STAND_ACTIONS, ...SIT_ACTIONS]);
const views = list('views', VIEW_IDS);
const ids = list('ids', AGENT_IDS);
const zoom = +q.get('zoom') || 1;
const S = 0.42 * zoom;
const strips = q.get('strips') !== '0';

const VIEW_LABEL = { back: 'Espalda', front: 'Frente', left: 'Izquierda', right: 'Derecha' };
const HOLD = { drink: 'mug', 'sit-drink': 'mug', water: 'can', 'sit-read': 'book', walk: 'none' };

const agents = [];
const walkers = [];
const app = document.getElementById('app');

function box(parent, cls, w, h) {
  const d = document.createElement('div');
  d.className = cls;
  d.style.width = `${w}px`;
  d.style.height = `${h}px`;
  parent.appendChild(d);
  return d;
}

/** A plain stool under a seated agent, so a seated pose reads as seated. */
function stool(parent, x, y, s) {
  const d = document.createElement('div');
  d.className = 'actor';
  d.style.transform = `translate(${x}px, ${y}px) scale(${s})`;
  d.style.zIndex = '0';
  d.innerHTML = '<svg width="200" height="200" viewBox="-100 -20 200 200" style="left:-100px;top:-20px"><g stroke="#2b2522" stroke-width="2.2" stroke-linejoin="round"><path d="M-5,10V122h10V10z" fill="#9a9aa6"/><ellipse cx="0" cy="128" rx="46" ry="8" fill="#d9d2c4"/><path d="M-62,2C-60,-8 -54,-14 -46,-16H46C54,-14 60,-8 62,2C60,12 40,16 0,16C-40,16 -60,12 -62,2Z" fill="#e5d8c4"/></g></svg>';
  parent.appendChild(d);
}

function add(parent, id, x, y, s, { view = 'front', action = 'stand-idle', item = 'none', emote = null, z = 1 } = {}) {
  const a = createAgent(parent, id);
  a.setView(view);
  a.play(action);
  a.hold(item);
  if (emote) a.emote(emote, Infinity);
  a.place(x, y, s, z);
  agents.push(a);
  return a;
}

// --- Walk strip -------------------------------------------------------------
if (strips) {
  const h2 = document.createElement('h2');
  h2.textContent = 'Caminando: Erwin a paso normal con su taza, Joy con prisa, Ymir despacio con un libro';
  app.appendChild(h2);
  const strip = box(app, 'strip floor', 1500, Math.round(470 * S + 40));
  const floorY = Math.round(440 * S + 10);
  const speeds = { erwin: 1, joy: 2, ymir: 0.75 };
  const items = { erwin: 'mug', joy: 'papers', ymir: 'book' };
  ids.forEach((id, i) => {
    const a = add(strip, id, 120 + i * 420, floorY, S, { view: 'right', action: 'walk', item: items[id] });
    a.play('walk', { speed: a.walkSpeed * speeds[id] });
    walkers.push({ a, x: 120 + i * 420, dir: 1, y: floorY });
  });
}

// --- Emotes and items -------------------------------------------------------
if (strips) {
  const h2 = document.createElement('h2');
  h2.textContent = 'Emotes y objetos';
  app.appendChild(h2);
  const strip = box(app, 'strip', 1500, Math.round(560 * S + 20));
  const y = Math.round(500 * S + 10);
  EMOTES.forEach((kind, i) => {
    const id = ids[i % ids.length];
    add(strip, id, 90 + i * 180, y, S, { view: i % 2 ? 'front' : 'right', action: i === 2 ? 'stand-idle' : 'talk', item: ITEMS[(i % (ITEMS.length - 1)) + 1], emote: kind });
  });
}

// --- The grid: actions x views ----------------------------------------------
{
  const h2 = document.createElement('h2');
  h2.textContent = 'Acciones';
  app.appendChild(h2);
  const cellW = Math.round(Math.max(320, (ids.length * 100 + 40) * zoom));
  const head = box(app, 'row head', 140 + views.length * cellW, 28);
  head.innerHTML = `<div class="label"></div>${views.map((v) => `<div class="col" style="width:${cellW}px">${VIEW_LABEL[v]}</div>`).join('')}`;
  for (const action of actions) {
    const seated = SIT_ACTIONS.includes(action);
    const cellH = Math.round((seated ? 440 : 500) * S + 16);
    const row = box(app, 'row', 140 + views.length * cellW, cellH);
    row.innerHTML = `<div class="label">${action}</div>`;
    for (const view of views) {
      const cell = box(row, 'cell', cellW, cellH);
      ids.forEach((id, i) => {
        const x = Math.round(cellW / 2 + (i - (ids.length - 1) / 2) * 100 * zoom);
        const y = seated ? Math.round(cellH - 150 * S) : Math.round(cellH - 12);
        if (seated) stool(cell, x, y, S);
        add(cell, id, x, y, S, { view, action, item: HOLD[action] || 'none', z: 1 });
      });
    }
  }
}

// Start every action at its showcase moment (a screenshot catches the pose,
// not the first frame of a blend). ?at=0 starts them all from zero.
const PEAK = { 'use-counter': 1.2, 'reach-low': 2.5, 'reach-high': 2.2, water: 1.5, drink: 1.3, stretch: 2.2, wave: 1, talk: 0.5, 'sit-think': 1.5, 'sleep-desk': 2.5, 'sit-read': 1, 'sit-drink': 1.3 };
const at = q.get('at');
// ?freeze=1 holds every pose at its showcase moment (for screenshots).
const freeze = q.get('freeze') === '1';
for (const a of agents) {
  a.t = at != null ? +at : PEAK[a.action] || 0;
  a.snap();
  a.tick(0.001, 1, false);
}

// --- Loop ---------------------------------------------------------------------
const update = makeUpdater(agents);
let last = performance.now();
function frame(now) {
  const dt = Math.min(0.1, (now - last) / 1000);
  last = now;
  for (const w of walkers) {
    const v = freeze ? 0 : (+w.a.opts.speed || w.a.walkSpeed) * S;
    w.x += w.dir * v * dt;
    if (w.x > 1440) { w.dir = -1; w.a.setView('left'); }
    if (w.x < 60) { w.dir = 1; w.a.setView('right'); }
    w.a.place(w.x, w.y, S, 1);
  }
  if (!freeze) update(dt);
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
window.sheet = { agents };
