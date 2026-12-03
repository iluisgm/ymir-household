/* Charts drawn by hand in SVG and animated with framer-motion: income vs
   spending by month, the running balance, the donut, progress rings, the
   little monthly bars, and the daily spending heatmap. Every one of them
   answers the pointer: hover to read the numbers, click a month to open it. */

import { useLayoutEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { useUI } from './context.js';
import { compact, longDate, money, percent } from './format.js';
import { EASE_OUT } from './motion.js';
import { dailySpend, WEEKDAYS } from './model.js';
import { useSeen } from './primitives.jsx';

// Width of an element, kept current as it resizes.
export function useWidth(ref) {
  const [w, setW] = useState(0);
  useLayoutEffect(() => {
    if (!ref.current) return undefined;
    const ro = new ResizeObserver(([e]) => setW(e.contentRect.width));
    ro.observe(ref.current);
    setW(ref.current.getBoundingClientRect().width);
    return () => ro.disconnect();
  }, [ref]);
  return w;
}

// A smooth line through points that never overshoots them (monotone cubic,
// Fritsch-Carlson), so a flat month stays flat.
export function smoothPath(pts) {
  const n = pts.length;
  if (n < 2) return '';
  const dx = [], m = [];
  for (let i = 0; i < n - 1; i++) { dx[i] = pts[i + 1][0] - pts[i][0]; m[i] = (pts[i + 1][1] - pts[i][1]) / (dx[i] || 1); }
  const t = [m[0]];
  for (let i = 1; i < n - 1; i++) t[i] = m[i - 1] * m[i] <= 0 ? 0 : (m[i - 1] + m[i]) / 2;
  t[n - 1] = m[n - 2];
  for (let i = 0; i < n - 1; i++) {
    if (m[i] === 0) { t[i] = 0; t[i + 1] = 0; continue; }
    const a = t[i] / m[i], b = t[i + 1] / m[i], s = a * a + b * b;
    if (s > 9) { const k = 3 / Math.sqrt(s); t[i] = k * a * m[i]; t[i + 1] = k * b * m[i]; }
  }
  let d = `M${pts[0][0].toFixed(1)},${pts[0][1].toFixed(1)}`;
  for (let i = 0; i < n - 1; i++) {
    const h = dx[i] / 3;
    d += `C${(pts[i][0] + h).toFixed(1)},${(pts[i][1] + t[i] * h).toFixed(1)} ${(pts[i + 1][0] - h).toFixed(1)},${(pts[i + 1][1] - t[i + 1] * h).toFixed(1)} ${pts[i + 1][0].toFixed(1)},${pts[i + 1][1].toFixed(1)}`;
  }
  return d;
}

/* Income and spending, month by month. Hover a month to read it; click it
   to open that month. */
export function FlowChart({ months, current, onPick, outColor = 'var(--a1)' }) {
  const { M } = useUI();
  const ref = useRef(null);
  const seen = useSeen(ref);
  const [hot, setHot] = useState(null);
  const max = Math.max(...months.map(m => Math.max(m.income, m.expenses)), 1);
  const grid = [0.25, 0.5, 0.75, 1];
  const h = hot != null ? months[hot] : null;
  return (
    <div className="x-flow" ref={ref}>
      <div className="x-flow-plot">
        {grid.map(g => <span key={g} className="x-flow-grid" style={{ bottom: `${g * 100}%` }}><i>{compact(max * g)}</i></span>)}
        {months.map((m, i) => (
          <button key={m.code} type="button" className={'x-flow-g' + (hot === i ? ' is-hot' : '') + (m.code === current ? ' is-cur' : '') + (hot != null && hot !== i ? ' is-dim' : '')}
            onPointerEnter={() => setHot(i)} onPointerLeave={() => setHot(null)} onFocus={() => setHot(i)} onBlur={() => setHot(null)}
            onClick={e => onPick(m.code, e)} aria-label={`${m.name}: ingresos ${money(m.income)}, gastos ${money(m.expenses)}`}>
            <motion.span className="x-flow-b is-in" initial={{ height: 0 }} animate={{ height: seen ? `${(m.income / max) * 100}%` : 0 }} transition={{ ...M.bar, delay: 0.1 + i * 0.045 }} />
            <motion.span className="x-flow-b is-out" style={{ background: outColor }} initial={{ height: 0 }} animate={{ height: seen ? `${(m.expenses / max) * 100}%` : 0 }} transition={{ ...M.bar, delay: 0.16 + i * 0.045 }} />
          </button>
        ))}
        <AnimatePresence>
          {h && (
            <motion.div key="tip" className="x-tipbox x-flow-tip" style={{ left: `clamp(84px, ${((hot + 0.5) / months.length) * 100}%, calc(100% - 84px))` }}
              initial={{ opacity: 0, y: 6, x: '-50%' }} animate={{ opacity: 1, y: 0, x: '-50%' }} exit={{ opacity: 0, y: 4, x: '-50%' }} transition={{ duration: 0.18 }}>
              <b>{h.name}</b>
              <span><i className="x-dot is-in" />Ingresos {money(h.income)}</span>
              <span><i className="x-dot" style={{ background: outColor }} />Gastos {money(h.expenses)}</span>
              <span className={h.balance < 0 ? 'is-neg' : 'is-pos'}>Balance {money(h.balance)}</span>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
      <div className="x-flow-axis">{months.map(m => <span key={m.code} className={m.code === current ? 'is-cur' : ''}>{m.code}</span>)}</div>
    </div>
  );
}

/* The running balance through the year, drawn as a line that writes itself,
   with a crosshair that follows the pointer. */
export function BalanceArea({ months, height = 210, onPick }) {
  const ref = useRef(null);
  const width = useWidth(ref);
  const seen = useSeen(ref);
  const [hot, setHot] = useState(null);
  const gid = useMemo(() => 'g' + Math.random().toString(36).slice(2, 8), []);
  let run = 0;
  const cum = months.map(m => (run += m.balance));
  const lo = Math.min(0, ...cum), hi = Math.max(0, ...cum);
  const W = Math.max(width, 10), H = height, padX = 10, padY = 16;
  const x = i => padX + (i * (W - padX * 2)) / (cum.length - 1);
  const y = v => padY + ((hi - v) / ((hi - lo) || 1)) * (H - padY * 2);
  const pts = cum.map((v, i) => [x(i), y(v)]);
  const line = smoothPath(pts);
  const area = line + `L${x(cum.length - 1).toFixed(1)},${(H - 2).toFixed(1)}L${x(0).toFixed(1)},${(H - 2).toFixed(1)}Z`;
  const onMove = e => {
    const r = ref.current.getBoundingClientRect();
    const i = Math.round(((e.clientX - r.left - padX) / (W - padX * 2)) * (cum.length - 1));
    setHot(Math.max(0, Math.min(cum.length - 1, i)));
  };
  return (
    <div className="x-area" ref={ref} onPointerMove={onMove} onPointerLeave={() => setHot(null)} onClick={() => hot != null && onPick && onPick(months[hot].code)}>
      {width > 0 && (
        <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Balance acumulado mes a mes">
          <defs>
            <linearGradient id={gid} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--x-line)" stopOpacity="0.28" />
              <stop offset="100%" stopColor="var(--x-line)" stopOpacity="0" />
            </linearGradient>
          </defs>
          {lo < 0 && hi > 0 && <line x1={padX} x2={W - padX} y1={y(0)} y2={y(0)} className="x-area-zero" />}
          <motion.path d={area} fill={`url(#${gid})`} initial={{ opacity: 0 }} animate={{ opacity: seen ? 1 : 0 }} transition={{ duration: 1, delay: 0.9 }} />
          <motion.path d={line} fill="none" stroke="var(--x-line)" strokeWidth="2.2" strokeLinecap="round"
            initial={{ pathLength: 0 }} animate={{ pathLength: seen ? 1 : 0 }} transition={{ duration: 1.6, ease: EASE_OUT, delay: 0.15 }} />
          {pts.map(([px, py], i) => (
            <motion.circle key={i} cx={px} cy={py} r={hot === i ? 5.5 : 2.6} fill="var(--card)" stroke="var(--x-line)" strokeWidth="2"
              initial={{ opacity: 0 }} animate={{ opacity: seen ? 1 : 0 }} transition={{ delay: 0.3 + i * 0.09 }} />
          ))}
          {hot != null && <line x1={x(hot)} x2={x(hot)} y1={padY - 6} y2={H - 2} className="x-area-cross" />}
        </svg>
      )}
      <AnimatePresence>
        {hot != null && (
          <motion.div key="tip" className="x-tipbox x-area-tip" style={{ left: Math.max(88, Math.min(W - 88, x(hot))), bottom: H - y(cum[hot]) + 14 }}
            initial={{ opacity: 0, y: 4, x: '-50%' }} animate={{ opacity: 1, y: 0, x: '-50%' }} exit={{ opacity: 0, x: '-50%' }} transition={{ duration: 0.15 }}>
            <b>{months[hot].name}</b>
            <span className={cum[hot] < 0 ? 'is-neg' : 'is-pos'}>Acumulado {money(cum[hot])}</span>
            <span>En el mes {money(months[hot].balance)}</span>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

/* A donut whose slices sweep in one after another. Hovering a slice (or its
   legend row, through `hot`) lifts it and shows it in the middle. `format`
   prints a slice's amount (pesos unless told otherwise). */
export function Donut({ items, size = 220, thickness = 24, hot, onHot, centerLabel, centerValue, format = money }) {
  const ref = useRef(null);
  const seen = useSeen(ref);
  const { ui } = useUI();
  const total = items.reduce((a, d) => a + d.value, 0) || 1;
  const r = size / 2 - thickness / 2 - 8;
  const gap = items.length > 1 ? (ui.skin === 'milan' ? 0.006 : 0.012) : 0;
  let acc = 0;
  const h = items.find(d => d.id === hot);
  return (
    <div className="x-donut" ref={ref} style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={centerLabel}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--track)" strokeWidth={thickness} />
        <g transform={`rotate(-90 ${size / 2} ${size / 2})`}>
          {items.map((d, i) => {
            const frac = d.value / total, start = acc;
            acc += frac;
            const len = Math.max(0.0001, frac - gap);
            const on = hot === d.id;
            return (
              <motion.circle key={d.id} cx={size / 2} cy={size / 2} r={r} fill="none" stroke={d.color}
                strokeLinecap={ui.skin === 'milan' ? 'butt' : 'round'}
                initial={{ pathLength: 0, pathOffset: start, strokeWidth: thickness, opacity: 1 }}
                animate={{ pathLength: seen ? len : 0, pathOffset: start, strokeWidth: on ? thickness + 10 : thickness, opacity: hot && !on ? 0.35 : 1 }}
                transition={{ pathLength: { duration: 0.9, delay: 0.15 + i * 0.12, ease: EASE_OUT }, default: { duration: 0.25 } }}
                onPointerEnter={() => onHot && onHot(d.id)} onPointerLeave={() => onHot && onHot(null)} style={{ cursor: 'pointer' }} />
            );
          })}
        </g>
      </svg>
      <div className="x-donut-c">
        <AnimatePresence mode="wait">
          <motion.div key={h ? h.id : 'total'} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.18 }}>
            <div className="x-donut-l">{h ? h.name : centerLabel}</div>
            <div className="x-donut-v">{h ? percent(h.value / total) : centerValue}</div>
            {h && <div className="x-donut-s">{format(h.value)}</div>}
          </motion.div>
        </AnimatePresence>
      </div>
    </div>
  );
}

// A progress ring that draws itself when seen.
export function Ring({ value, size = 96, stroke = 8, color = 'var(--a1)', children, delay = 0 }) {
  const ref = useRef(null);
  const seen = useSeen(ref);
  const { ui } = useUI();
  const p = Math.max(0, Math.min(1, value || 0));
  const r = (size - stroke) / 2 - 1;
  return (
    <div className="x-ring" ref={ref} style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--track)" strokeWidth={stroke} />
        <g transform={`rotate(-90 ${size / 2} ${size / 2})`}>
          <motion.circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth={stroke}
            strokeLinecap={ui.skin === 'milan' ? 'butt' : 'round'}
            initial={{ pathLength: 0, opacity: 0 }} animate={{ pathLength: seen ? p : 0, opacity: seen && p > 0 ? 1 : 0 }}
            transition={{ duration: 1.5, ease: EASE_OUT, delay: 0.2 + delay }} />
        </g>
      </svg>
      <div className="x-ring-c">{children}</div>
    </div>
  );
}

// Small bars, one per month (debt payments, savings contributions).
export function MiniBars({ values, labels, color = 'var(--a1)', height = 56 }) {
  const { M } = useUI();
  const ref = useRef(null);
  const seen = useSeen(ref);
  const max = Math.max(...values, 1);
  return (
    <div className="x-mini" ref={ref} style={{ height }}>
      {values.map((v, i) => (
        <motion.span key={i} className="x-mini-b" title={labels ? `${labels[i]}: ${money(v)}` : money(v)} style={{ background: color }}
          initial={{ height: 0 }} animate={{ height: seen ? `${Math.max(v > 0 ? 6 : 2, (v / max) * 100)}%` : 0 }}
          transition={{ ...M.bar, delay: 0.1 + i * 0.035 }} />
      ))}
    </div>
  );
}

// A tiny line of the running balance, for the Resumen hero.
export function Sparkline({ values, width = 180, height = 44, color = 'currentColor' }) {
  const lo = Math.min(...values), hi = Math.max(...values);
  const pts = values.map((v, i) => [3 + (i * (width - 6)) / (values.length - 1), 4 + ((hi - v) / ((hi - lo) || 1)) * (height - 8)]);
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="x-spark" aria-hidden="true">
      <motion.path d={smoothPath(pts)} fill="none" stroke={color} strokeWidth="2" strokeLinecap="round"
        initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 1.8, ease: EASE_OUT, delay: 0.5 }} />
      <motion.circle cx={pts[pts.length - 1][0]} cy={pts[pts.length - 1][1]} r="3.5" fill={color} initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ delay: 2.1, type: 'spring', stiffness: 400, damping: 15 }} />
    </svg>
  );
}

/* Every day of the year as a square, darker the more was spent. Hover a
   day to see what happened on it. */
export function Heatmap({ data }) {
  const { weeks, months } = useMemo(() => dailySpend(data), [data]);
  const wrap = useRef(null);
  const seen = useSeen(wrap, '-80px');
  const reduce = useReducedMotion();
  const [hot, setHot] = useState(null);
  const onEnter = (e, d) => {
    if (!d.inRange) { setHot(null); return; }
    const box = wrap.current.getBoundingClientRect(), c = e.currentTarget.getBoundingClientRect();
    const x = Math.max(112, Math.min(box.width - 112, c.left - box.left + c.width / 2));
    setHot({ ...d, x, bottom: box.bottom - c.top + 8 });
  };
  const cols = { gridTemplateColumns: `20px repeat(${weeks.length}, minmax(0, 1fr))` };
  return (
    <div className="x-hm-wrap" ref={wrap} onPointerLeave={() => setHot(null)}>
      <div className="x-hm-scroll">
        <div className={'x-hm' + (seen || reduce ? ' is-in' : '')} style={cols}>
          {months.map(m => <span key={'m' + m.index} className="x-hm-mo" style={{ gridColumn: m.index + 2, gridRow: 1 }}>{m.label}</span>)}
          {WEEKDAYS.map((d, i) => <span key={'d' + i} className="x-hm-wd" style={{ gridColumn: 1, gridRow: i + 2 }}>{i % 2 === 0 ? d : ''}</span>)}
          {weeks.map((w, wi) => w.map((d, di) => (
            <span key={d.date} className={`x-hm-c l${d.level}` + (d.inRange ? '' : ' is-out') + (hot && hot.date === d.date ? ' is-hot' : '')}
              style={{ gridColumn: wi + 2, gridRow: di + 2, '--i': wi + di }} onPointerEnter={e => onEnter(e, d)} />
          )))}
        </div>
      </div>
      <AnimatePresence>
        {hot && (
          <motion.div key={hot.date} className="x-tipbox x-hm-tip" style={{ left: hot.x, bottom: hot.bottom }}
            initial={{ opacity: 0, y: 4, x: '-50%' }} animate={{ opacity: 1, y: 0, x: '-50%' }} exit={{ opacity: 0, x: '-50%' }} transition={{ duration: 0.14 }}>
            <b>{longDate(hot.date)}</b>
            {hot.count ? (
              <>
                <span className="x-hm-tip-v">{money(hot.total)} · {hot.count} {hot.count === 1 ? 'movimiento' : 'movimientos'}</span>
                {hot.items.slice().sort((a, b) => b.amount - a.amount).slice(0, 3).map((t, i) => (
                  <span key={i} className="x-hm-tip-i">{t.concept || '—'} <i>{money(t.amount)}</i></span>
                ))}
              </>
            ) : <span>Sin gastos</span>}
          </motion.div>
        )}
      </AnimatePresence>
      <div className="x-hm-legend"><span>Menos</span>{[0, 1, 2, 3, 4].map(l => <i key={l} className={`x-hm-c l${l}`} />)}<span>Más</span></div>
    </div>
  );
}
