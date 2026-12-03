// live.js — the office's live state: polls estado.json every 5 s, or runs a
// believable demo when there is no endpoint (preview server) or ?demo=1.
//
//   live.state        { supervisor, demo, generated, agents: {id: {activity, since, service, helpers}} }
//   live.subscribe(fn) fn(state) now (if there is one) and on every change
//
// The latest state is also kept on office.live. `?rapido=1` shortens the
// demo's timings (and behavior.js's routines) five times.

import { AGENT_IDS, VACANT_IDS } from './roster.js';

const params = new URLSearchParams(location.search);
export const RAPIDO = params.get('rapido') === '1';
/** Time scale for anything that waits: 1 normally, 0.2 with ?rapido=1. */
export const K = RAPIDO ? 0.2 : 1;

const POLL_MS = 5000;
const rand = (a, b) => a + Math.random() * (b - a);

const listeners = new Set();
let started = false;
let office = null;

export const live = {
  state: null,
  subscribe(fn) {
    listeners.add(fn);
    if (live.state) fn(live.state);
    return () => listeners.delete(fn);
  },
};

function publish(state) {
  live.state = state;
  if (office) office.live = state;
  for (const fn of listeners) {
    try { fn(state); } catch (err) { console.warn('live listener', err); }
  }
}

// ---------------------------------------------------------------------------
// Real state

function normalise(json) {
  const agents = {};
  for (const a of json.agents || []) {
    if (!a || !a.id) continue;
    agents[a.id] = {
      activity: a.activity || 'idle',
      since: a.since || null,
      service: a.service || 'unknown',
      helpers: a.helpers || [],
    };
  }
  return { supervisor: !!json.supervisor, demo: false, generated: json.generated || null, agents };
}

async function fetchEstado() {
  const r = await fetch('estado.json', { cache: 'no-store' });
  if (!r.ok) throw new Error('estado.json ' + r.status);
  return normalise(await r.json());
}

async function pollLoop() {
  let first = true;
  for (;;) {
    try {
      publish(await fetchEstado());
    } catch (err) {
      if (first) return startDemo(); // no endpoint here: simulate
      // later failures: keep the last state and try again
    }
    first = false;
    await new Promise((res) => setTimeout(res, POLL_MS));
  }
}

// ---------------------------------------------------------------------------
// Demo: now and then an order, a little celebration, a rare nap or an errand.

function startDemo() {
  const t0 = Date.now();
  const sim = {};
  for (const id of AGENT_IDS) {
    // The first orders come early so a reviewer sees a reaction quickly.
    sim[id] = { act: 'idle', since: t0, until: 0, next: t0 + rand(7, 45) * 1000 * K, service: 'running' };
  }
  const build = () => {
    const agents = {};
    for (const id of AGENT_IDS) {
      const d = sim[id];
      agents[id] = {
        activity: d.act,
        since: d.act === 'idle' ? null : new Date(d.since).toISOString(),
        service: d.act === 'away' ? 'stopped' : 'running',
        helpers: [],
      };
    }
    for (const id of VACANT_IDS) agents[id] = { activity: 'vacant', since: null, service: 'disabled', helpers: [] };
    return { supervisor: true, demo: true, generated: new Date().toISOString(), agents };
  };
  const setAct = (d, act, ms) => { d.act = act; d.since = Date.now(); d.until = d.since + ms; };
  const idleAgain = (d) => { d.act = 'idle'; d.since = Date.now(); d.next = d.since + rand(25, 90) * 1000 * K; };

  const tick = () => {
    const now = Date.now();
    let changed = false;
    const away = AGENT_IDS.filter((id) => sim[id].act === 'away').length;
    for (const id of AGENT_IDS) {
      const d = sim[id];
      if (d.act === 'idle') {
        if (now < d.next) continue;
        const r = Math.random();
        if (r < 0.07 && away < 1) setAct(d, 'away', Math.max(10000, rand(20, 40) * 1000 * K));
        else if (r < 0.11) setAct(d, 'sleeping', Math.max(10000, rand(25, 45) * 1000 * K));
        else setAct(d, 'working', Math.max(14000, rand(20, 60) * 1000 * K));
        changed = true;
      } else if (now >= d.until) {
        if (d.act === 'working') setAct(d, 'done', 5000);
        else idleAgain(d);
        changed = true;
      }
    }
    if (changed || !live.state) publish(build());
  };
  tick();
  setInterval(tick, 500);
}

// ---------------------------------------------------------------------------

export function init(o) {
  if (started) return;
  started = true;
  office = o;
  if (live.state) o.live = live.state;
  if (params.get('demo') === '1') startDemo();
  else pollLoop();
}
