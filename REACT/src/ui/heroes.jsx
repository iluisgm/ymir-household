/* The big panels that open Resumen (the year) and Mes (one cycle), and the
   month picker. Each skin dresses them its own way in ui.css; the
   decorations that need markup are chosen here: Editorial's floating month
   emoji and scalloped edge, Pastel's twinkling sparkles, Rossonero's Roman
   numeral watermark, light sweep and striped ribbon. */

import { AnimatePresence, motion, useScroll, useTransform } from 'framer-motion';
import { useUI } from './context.js';
import { money, roman } from './format.js';
import { EASE_OUT } from './motion.js';
import { Icon, Meter, Num } from './primitives.jsx';
import { Sparkline } from './charts.jsx';

function Sparkles() {
  return (
    <div className="x-sparkles" aria-hidden="true">
      {[0, 1, 2, 3].map(i => (
        <svg key={i} viewBox="0 0 24 24" className={'x-sparkle x-sparkle--' + i}>
          <path d="M12 2c.6 4.6 2.4 7.4 7 8-4.6.6-6.4 3.4-7 8-.6-4.6-2.4-7.4-7-8 4.6-.6 6.4-3.4 7-8z" fill="currentColor" />
        </svg>
      ))}
    </div>
  );
}

// A large, faint numeral behind the hero that drifts slower than the page.
function Watermark({ text }) {
  const { scrollY } = useScroll();
  const y = useTransform(scrollY, [0, 600], [0, 90]);
  return <motion.div className="x-hero-wm" style={{ y }} aria-hidden="true">{text}</motion.div>;
}

// A soft light on the hero that follows the pointer (ui.css draws it).
const follow = e => {
  const r = e.currentTarget.getBoundingClientRect();
  e.currentTarget.style.setProperty('--mx', `${e.clientX - r.left}px`);
  e.currentTarget.style.setProperty('--my', `${e.clientY - r.top}px`);
};

// The bottom edge of a hero: scallops for Editorial and Pastel, the striped
// ribbon for Rossonero. Both draw themselves in from the left.
function HeroEdge() {
  const { ui } = useUI();
  return (
    <motion.div className={ui.skin === 'milan' ? 'x-ribbon' : 'x-scallop'} aria-hidden="true"
      initial={{ clipPath: 'inset(0 100% 0 0)' }} animate={{ clipPath: 'inset(0 0% 0 0)' }} transition={{ duration: 1.1, ease: EASE_OUT, delay: 0.35 }} />
  );
}

function HeroDecor({ watermark }) {
  const { ui } = useUI();
  if (ui.skin === 'milan') return <><Watermark text={watermark} /><div className="x-hero-sweep" aria-hidden="true" /></>;
  if (ui.skin === 'pastel') return <Sparkles />;
  return <Watermark text={watermark} />;
}

// Editorial opens each month's eyebrow with the month's emoji, which pops in
// when the month changes and then bobs gently.
function MonthMark({ code, emoji }) {
  const { ui } = useUI();
  if (ui.skin !== 'editorial' || !emoji) return <i className="x-hero-dash" />;
  return (
    <AnimatePresence mode="wait" initial={false}>
      <motion.span key={code} className="x-hero-emoji" aria-hidden="true" initial={{ scale: 0.3, rotate: -25, opacity: 0 }}
        animate={{ scale: 1, rotate: 0, opacity: 1 }} exit={{ scale: 0.3, rotate: 20, opacity: 0 }} transition={{ type: 'spring', stiffness: 300, damping: 16 }}>
        <span>{emoji}</span>
      </motion.span>
    </AnimatePresence>
  );
}

const heroIn = { initial: { opacity: 0, y: 22 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.8, ease: EASE_OUT } };

export function YearHero({ cum }) {
  const { ui, vm, data } = useUI();
  const year = data.meta.year || 2026;
  const neg = vm.S.annualBalance < 0;
  return (
    <div className="x-hero-wrap">
      <motion.section className={'x-hero x-hero--year ' + (neg ? 'is-neg' : 'is-pos')} {...heroIn} onPointerMove={follow}>
        <HeroDecor watermark={ui.skin === 'milan' ? roman(year) : String(year)} />
        <div className="x-hero-main">
          <div className="x-hero-eyebrow"><i className="x-hero-dash" />Balance anual {year}</div>
          <div className="x-hero-num"><Num value={vm.S.annualBalance} /></div>
          <p className="x-hero-note">{vm.annualNote}</p>
        </div>
        <div className="x-hero-side">
          <Sparkline values={cum} width={210} height={58} />
          <span className="x-hero-cap">Balance acumulado, mes a mes</span>
        </div>
      </motion.section>
      <HeroEdge />
    </div>
  );
}

export function MonthHero() {
  const { ui, vm, data } = useUI();
  const m = vm.m, t = vm.t;
  const index = data.months.findIndex(x => x.code === m.code);
  const neg = t.balance < 0;
  const top = Math.max(t.income.actual, t.spent, 1);
  return (
    <div className="x-hero-wrap">
      <motion.section className={'x-hero x-hero--month ' + (neg ? 'is-neg' : 'is-pos')} {...heroIn} onPointerMove={follow}>
        <HeroDecor watermark={roman(index + 1)} />
        <div className="x-hero-main">
          <div className="x-hero-eyebrow"><MonthMark code={m.code} emoji={m.emoji} />{vm.heroEyebrow}</div>
          <AnimatePresence mode="wait">
            <motion.blockquote key={m.code} className="x-hero-quote" initial={{ opacity: 0, y: 12, filter: 'blur(4px)' }}
              animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }} exit={{ opacity: 0, y: -8, filter: 'blur(4px)' }} transition={{ duration: 0.45, ease: EASE_OUT }}>
              {m.quote || ''}
            </motion.blockquote>
          </AnimatePresence>
        </div>
        <div className="x-hero-side">
          <div className="x-hero-eyebrow">Balance del ciclo</div>
          <div className="x-hero-num x-hero-num--sm"><Num value={t.balance} /></div>
          <div className="x-hero-note">{vm.balanceNote}</div>
          <div className="x-hero-compare">
            <div><span>Ingresos</span><b>{money(t.income.actual)}</b><Meter value={t.income.actual} max={top} color="var(--x-hero-in)" /></div>
            <div><span>Gastado</span><b>{money(t.spent)}</b><Meter value={t.spent} max={top} color="var(--x-hero-out)" delay={0.15} /></div>
          </div>
        </div>
      </motion.section>
      <HeroEdge />
    </div>
  );
}

/* The month picker. ← and → also change the month (App.jsx listens). */
export function MonthPicker({ compact = false }) {
  const { ui, vm, data, actions } = useUI();
  const months = vm.months.map(m => ({ ...m, has: ((data.months.find(x => x.code === m.code) || {}).transactions || []).length > 0 }));
  const i = Math.max(0, months.findIndex(m => m.on));
  const prev = months[i - 1], next = months[i + 1];
  const arrow = (target, icon, label) => (
    <button type="button" className="x-mp-arrow" disabled={!target} aria-label={label} onClick={() => target && actions.month(target.code)}>
      <Icon name={icon} size={16} />
    </button>
  );
  if (compact) {
    return (
      <div className="x-mp-compact">
        {arrow(prev, 'chevron-left', 'Mes anterior')}
        <AnimatePresence mode="wait" initial={false}>
          <motion.span key={months[i].code} className="x-mp-name" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.2 }}>
            {months[i].name}
          </motion.span>
        </AnimatePresence>
        {arrow(next, 'chevron-right', 'Mes siguiente')}
      </div>
    );
  }
  return (
    <div className="x-mp">
      {arrow(prev, 'chevron-left', 'Mes anterior')}
      <div className="x-mp-list" role="tablist" aria-label="Mes">
        {months.map(m => (
          <button key={m.code} type="button" role="tab" aria-selected={m.on} className={'x-mp-b' + (m.on ? ' is-on' : '') + (m.has ? '' : ' is-empty')}
            onClick={() => actions.month(m.code)} title={m.name}>
            {m.on && <motion.span layoutId="x-mp-pill" className="x-mp-pill" transition={{ type: 'spring', stiffness: 430, damping: 34 }} />}
            <span className="x-mp-t">
              {ui.skin === 'editorial' && <span className="x-mp-e" aria-hidden="true">{m.emoji}</span>}
              <span className="x-mp-long">{m.name}</span>
              <span className="x-mp-short">{m.name.slice(0, 3)}</span>
            </span>
          </button>
        ))}
      </div>
      {arrow(next, 'chevron-right', 'Mes siguiente')}
    </div>
  );
}
