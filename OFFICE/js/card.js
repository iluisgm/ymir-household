// card.js — click or tap an agent: who they are and what they are doing.
// Spanish UI. Live while open (office.live changes every few seconds).

import { ROSTER, ACTIVITY_LABEL, HELPER_LABEL, SERVICE_STATE, ROUTINE_LABEL, telegramUrl } from './roster.js';
import { live } from './live.js';
import { DESK_SLOTS, DESK, project } from './world.js';

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const pad = (n) => String(n).padStart(2, '0');

function sinceText(iso) {
  if (!iso) return '';
  const t = new Date(iso).getTime();
  if (!t) return '';
  const min = Math.floor((Date.now() - t) / 60000);
  if (min < 1) return 'hace un momento';
  if (min < 60) return `desde hace ${min} min`;
  const d = new Date(t);
  return `desde las ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function portrait(accent) {
  return `<svg viewBox="0 0 52 52" aria-hidden="true"><path d="M8 52c1-11 8-16 18-16s17 5 18 16z" fill="${accent}"/><circle cx="26" cy="24" r="11" fill="#f3d2b6"/><path d="M14.5 24c-1-9 5-14 12-14s13 5 11.5 14c-2-4-5-6-11.5-6s-10 2-12 6z" fill="#4b3a33"/><path d="M14.5 22c3-6 8-8 13-7" fill="none" stroke="${accent}" stroke-width="3" stroke-linecap="round"/></svg>`;
}

function helperRows(helpers) {
  const rows = [];
  for (const h of helpers || []) {
    const id = typeof h === 'string' ? h : h.id || h.name;
    if (!id) continue;
    const st = (typeof h === 'object' && (h.state || h.service || h.status)) || 'running';
    const [word, tone] = SERVICE_STATE[st] || SERVICE_STATE.unknown;
    rows.push(`<li><span class="dot ${tone}"></span>${esc(HELPER_LABEL[id] || id)} · ${word}</li>`);
  }
  return rows.join('');
}

export function init(office) {
  const css = document.createElement('link');
  css.rel = 'stylesheet';
  css.href = 'card.css';
  document.head.appendChild(css);

  const card = document.createElement('aside');
  card.id = 'card';
  card.hidden = true;
  card.setAttribute('role', 'dialog');
  card.setAttribute('aria-modal', 'false');
  document.body.appendChild(card);

  let openId = null;
  let opener = null;

  const routine = (id) => {
    const b = office.behavior?.agents?.find((x) => x.id === id);
    const c = b?.cur;
    if (!c || b.tag !== 'excursion') return '';
    return ROUTINE_LABEL[c.go] || ROUTINE_LABEL[c.act] || '';
  };

  function render() {
    if (!openId) return;
    const r = ROSTER[openId];
    if (r.vacant) {
      card.style.setProperty('--card-accent', '#9a8f86');
      card.setAttribute('aria-label', `Escritorio reservado, ${r.division}`);
      card.innerHTML = `<button class="close" type="button" aria-label="Cerrar">×</button>
        <div class="head"><div class="portrait vacant" aria-hidden="true">🪑</div>
          <div><h2>Escritorio reservado</h2><div class="role">${esc(r.division)}</div></div></div>
        <p class="soon">Próximamente</p>`;
      return;
    }
    const accent = r.accent || '#f2b33d';
    card.style.setProperty('--card-accent', accent);
    card.setAttribute('aria-label', r.name ? `${r.name}, ${r.role}` : `Escritorio reservado, ${r.role}`);
    const close = '<button class="close" type="button" aria-label="Cerrar">×</button>';
    const st = office.live?.agents?.[openId];
    const act = st?.activity || 'idle';
    const since = sinceText(st?.since);
    const doing = routine(openId);
    const helpers = helperRows(st?.helpers);
    card.innerHTML = `${close}
      <div class="head"><div class="portrait">${portrait(accent)}</div>
        <div><h2>${esc(r.name)}</h2><div class="role">${esc(r.role)}</div></div></div>
      <div class="state">${esc(ACTIVITY_LABEL[act] || act)}</div>
      ${since ? `<div class="since">${since}</div>` : ''}
      ${doing ? `<div class="doing">Ahora: ${esc(doing)}</div>` : ''}
      ${helpers ? `<h3>Ayudantes</h3><ul>${helpers}</ul>` : ''}
      <a class="tgbtn" href="${telegramUrl(r.telegram)}" target="_blank" rel="noopener">Escribir por Telegram</a>
      ${office.live?.demo ? '<p class="demo">Modo demostración</p>' : ''}`;
  }

  function open(id, from) {
    if (!ROSTER[id]) return;
    const fresh = openId !== id;
    openId = id;
    opener = from || null;
    card.hidden = false;
    render();
    if (fresh || !card.classList.contains('open')) {
      card.classList.remove('open');
      void card.offsetWidth;
      requestAnimationFrame(() => card.classList.add('open'));
    }
  }
  function close() {
    if (!openId) return;
    openId = null;
    card.classList.remove('open');
    setTimeout(() => { if (!openId) card.hidden = true; }, 260);
    if (opener && card.contains(document.activeElement)) opener.focus?.();
  }

  card.addEventListener('click', (e) => { if (e.target.closest('.close')) close(); });
  addEventListener('keydown', (e) => { if (e.key === 'Escape') close(); });

  // Vacant desks: hit-tested in world space (screen -> world with the view's
  // scale and pan), against the desk's projected footprint.
  const boxes = DESK_SLOTS.filter((d) => d.vacant).map((d) => {
    const xs = [], ys = [];
    for (const x of [d.x - DESK.width / 2, d.x + DESK.width / 2])
      for (const y of [0, 1.15])
        for (const z of [DESK.z0, DESK.z0 + DESK.depth]) { const [px, py] = project(x, y, z); xs.push(px); ys.push(py); }
    return { id: d.id, x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) };
  });
  const vacantAt = (cx, cy) => {
    const r = viewport.getBoundingClientRect();
    const v = office.view;
    const wx = (cx - r.left + v.x) / v.scale, wy = (cy - r.top + v.y) / v.scale;
    return boxes.find((b) => wx >= b.x0 && wx <= b.x1 && wy >= b.y0 && wy <= b.y1)?.id || null;
  };

  // A click is a short, small press; anything else is a pan.
  const viewport = document.getElementById('viewport');
  let down = null;
  viewport.addEventListener('pointerdown', (e) => {
    down = { x: e.clientX, y: e.clientY, t: performance.now(), id: e.pointerId };
  });
  viewport.addEventListener('pointerup', (e) => {
    const d = down;
    down = null;
    if (!d || d.id !== e.pointerId) return;
    if (Math.hypot(e.clientX - d.x, e.clientY - d.y) > 6 || performance.now() - d.t > 300) return;
    const hit = document.elementsFromPoint(e.clientX, e.clientY).find((el) => el.closest?.('.agent'));
    const el = hit?.closest('.agent');
    if (el) open(el.dataset.id, el);
    else {
      const v = vacantAt(e.clientX, e.clientY);
      if (v) open(v);
      else close();
    }
  });
  viewport.addEventListener('pointermove', (e) => {
    if (e.pointerType === 'touch' || viewport.classList.contains('dragging')) return;
    const over = !!vacantAt(e.clientX, e.clientY) && !document.elementsFromPoint(e.clientX, e.clientY).some((n) => n.closest?.('.agent'));
    const want = over ? 'pointer' : '';
    if (viewport.style.cursor !== want) viewport.style.cursor = want;
  });

  // Keyboard: agents are focusable; Enter or Space opens the card.
  const prepare = () => {
    for (const el of document.querySelectorAll('#actors .agent[data-id]')) {
      const r = ROSTER[el.dataset.id];
      if (!r || el.dataset.cardKeys) continue;
      el.dataset.cardKeys = '1';
      el.tabIndex = 0;
      el.setAttribute('role', 'button');
      el.setAttribute('aria-label', `${r.name}, ${r.role}. Ver ficha`);
      el.style.setProperty('--glow', r.accent);
      el.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(el.dataset.id, el); }
      });
    }
  };
  prepare();
  setTimeout(prepare, 1000);

  live.subscribe(render);
  setInterval(render, 20000); // "desde hace N min" ages without a state change

  const debug = new URLSearchParams(location.search).get('ficha');
  if (debug) open(debug);
  office.card = { open, close };
}
