// main.js — boot, the stage (scale + pan), the animation loop, wiring.
//
// Seams for later chunks:
//   office.onUpdate(fn)   fn(dt, now) every animation frame (behavior.js)
//   office.onTime(fn)     fn(state) whenever the time-of-day state changes
//   office.agents         the characters (agents.js), office.props the
//                         front props (chairs, sofa...), office.world the
//                         layout and POIs (world.js)
//   EXTENSIONS            modules imported at boot; each exports init(office)

import * as world from './world.js';
import { WORLD, POI } from './world.js';
import { currentHour, stateAt, formatClock, PHASE_LABEL, forcedHour } from './time.js';
import { createSky } from './sky.js';
import { buildRoom } from './room.js';
import { createAgents } from './agents.js';
import { ROSTER } from './roster.js';

/** Modules a later chunk adds here, e.g. './behavior.js', './live.js'. */
const EXTENSIONS = ['./live.js', './behavior.js', './card.js', './fps.js'];

const updaters = [];
const timeListeners = [];

export const office = {
  world,
  roster: ROSTER,
  state: null,
  sky: null,
  room: null,
  props: null,
  agents: null,
  view: { scale: 1, x: 0, y: 0, vx: 0, maxX: 0, maxY: 0 },
  onUpdate(fn) {
    updaters.push(fn);
    return () => updaters.splice(updaters.indexOf(fn) >>> 0, 1);
  },
  onTime(fn) {
    timeListeners.push(fn);
    if (office.state) fn(office.state);
    return () => timeListeners.splice(timeListeners.indexOf(fn) >>> 0, 1);
  },
};

// ---------------------------------------------------------------------------
// Stage: the world is scaled to cover the viewport (height first) and panned.

const viewport = document.getElementById('viewport');
const worldEl = document.getElementById('world');
const view = office.view;

function applyView() {
  worldEl.style.transform = `translate3d(${-view.x}px, ${-view.y}px, 0) scale(${view.scale})`;
}

function setPan(x, y) {
  view.x = Math.max(0, Math.min(view.maxX, x));
  view.y = Math.max(0, Math.min(view.maxY, y));
  applyView();
}

function fit(first = false) {
  const vw = viewport.clientWidth;
  const vh = viewport.clientHeight;
  // Keep the world point at the centre of the screen where it was.
  const cx = first ? POI['desk.joy'].x : (view.x + vw / 2) / view.scale;
  const cy = first ? WORLD.h / 2 : (view.y + vh / 2) / view.scale;
  view.scale = Math.max(vh / WORLD.h, vw / WORLD.w);
  view.maxX = Math.max(0, WORLD.w * view.scale - vw);
  view.maxY = Math.max(0, WORLD.h * view.scale - vh);
  setPan(cx * view.scale - vw / 2, cy * view.scale - vh / 2);
  office.sky?.resize(view.scale);
}

// Drag (mouse, pen, touch) with a little inertia; wheel and trackpad pan too.
let drag = null;
viewport.addEventListener('pointerdown', (e) => {
  if (e.button !== undefined && e.button > 0) return;
  drag = { id: e.pointerId, x: e.clientX, y: e.clientY, px: view.x, py: view.y, lx: e.clientX, lt: performance.now(), v: 0 };
  view.vx = 0;
  viewport.setPointerCapture(e.pointerId);
  viewport.classList.add('dragging');
});
viewport.addEventListener('pointermove', (e) => {
  if (!drag || e.pointerId !== drag.id) return;
  setPan(drag.px - (e.clientX - drag.x), drag.py - (e.clientY - drag.y));
  const now = performance.now();
  const dt = Math.max(1, now - drag.lt) / 1000;
  drag.v = 0.7 * drag.v + 0.3 * (-(e.clientX - drag.lx) / dt);
  drag.lx = e.clientX;
  drag.lt = now;
  hideHint();
});
const endDrag = (e) => {
  if (!drag || e.pointerId !== drag.id) return;
  if (performance.now() - drag.lt < 80) view.vx = Math.max(-3000, Math.min(3000, drag.v));
  drag = null;
  viewport.classList.remove('dragging');
};
viewport.addEventListener('pointerup', endDrag);
viewport.addEventListener('pointercancel', endDrag);
viewport.addEventListener('wheel', (e) => {
  e.preventDefault();
  const d = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
  const k = e.deltaMode === 1 ? 32 : 1;
  view.vx = 0;
  setPan(view.x + d * k, view.y);
  hideHint();
}, { passive: false });
addEventListener('keydown', (e) => {
  if (e.key === 'ArrowLeft') setPan(view.x - 140, view.y);
  if (e.key === 'ArrowRight') setPan(view.x + 140, view.y);
});
addEventListener('resize', () => fit());

// "Desliza para mirar" on screens that cannot show the whole room.
const hint = document.getElementById('hint');
let hintTimer = 0;
function hideHint() {
  hint.classList.remove('show');
  clearTimeout(hintTimer);
}

// ---------------------------------------------------------------------------
// Time of day

const clockEl = document.getElementById('clock');
const phaseEl = document.getElementById('phase');

function refreshTime(force = false) {
  const hour = currentHour();
  if (!force && office.state && Math.abs(hour - office.state.hour) < 0.008) return;
  const state = stateAt(hour);
  office.state = state;
  document.documentElement.dataset.phase = state.phase;
  office.sky.setState(state);
  office.room.setState(state);
  office.agents.setState(state);
  for (const fn of timeListeners) fn(state);
  clockEl.textContent = formatClock(hour);
  phaseEl.textContent = PHASE_LABEL[state.phase];
}

// ---------------------------------------------------------------------------
// The loop. The sky caps itself at 30 fps; updaters run every frame.

let last = performance.now();
function loop(now) {
  const dt = Math.min(0.1, (now - last) / 1000);
  last = now;
  if (!drag && Math.abs(view.vx) > 8) {
    setPan(view.x + view.vx * dt, view.y);
    view.vx *= Math.exp(-dt * 4.5);
  } else if (!drag) {
    view.vx = 0;
  }
  const t0 = performance.now();
  office.sky.frame(now, dt);
  for (const fn of updaters) fn(dt, now);
  office.frameMs = performance.now() - t0; // script cost of this frame (read by fps.js)
  requestAnimationFrame(loop);
}

// ---------------------------------------------------------------------------
// Boot

function boot() {
  office.room = buildRoom(document.getElementById('room'), document.getElementById('actors'), document.getElementById('light'));
  office.props = office.room.props;
  office.agents = createAgents(document.getElementById('actors'));
  office.sky = createSky(document.getElementById('sky'));
  office.onUpdate((dt, now) => office.agents.update(dt, now));
  fit(true);
  refreshTime(true);
  // Draw one sky frame now, so a screenshot never catches an empty glass.
  office.sky.frame(performance.now(), 0, true);
  requestAnimationFrame(loop);
  setInterval(() => refreshTime(), forcedHour() == null ? 15000 : 60000);

  if (view.maxX > 40 && viewport.clientWidth < 900) {
    hint.classList.add('show');
    hintTimer = setTimeout(hideHint, 5000);
  }

  for (const path of EXTENSIONS) {
    import(path).then((m) => m.init?.(office)).catch((err) => console.warn('extension', path, err));
  }
  window.office = office; // handy in the console while building
}

boot();
