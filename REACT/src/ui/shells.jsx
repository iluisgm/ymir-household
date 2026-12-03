/* The three shells: everything around the views. Each skin keeps the
   frame its HTML twin has (Editorial's masthead, Pastel's sidebar, AC
   Milan's black band) and brings it to life: a masthead that sets itself
   letter by letter and a menu that follows you down the page, a floating
   glass sidebar over drifting colour, a black band with a moving ribbon and
   stadium light. Also here: the skin dock, the theme and print buttons, and
   the scroll progress line. */

import { useState } from 'react';
import { AnimatePresence, motion, useMotionValueEvent, useScroll, useSpring } from 'framer-motion';
import { NAV } from '../financial-core.js';
import { useUI } from './context.js';
import { roman } from './format.js';
import { EASE_OUT } from './motion.js';
import { Icon } from './primitives.jsx';

const SKINS = [['editorial', 'Editorial'], ['pastel', 'Pastel'], ['milan', 'Rossonero']];

// Rossonero's wordmark; the HTML version uses the same one.
export const MILAN_BRAND = 'Rossonero';

// true once the page has scrolled past `threshold` pixels.
function useScrolledPast(threshold) {
  const { scrollY } = useScroll();
  const [past, setPast] = useState(() => typeof window !== 'undefined' && window.scrollY > threshold);
  useMotionValueEvent(scrollY, 'change', v => setPast(v > threshold));
  return past;
}

// A thin line across the top of the window that fills as the page scrolls.
export function ScrollProgress() {
  const { scrollYProgress } = useScroll();
  const scaleX = useSpring(scrollYProgress, { stiffness: 200, damping: 32, restDelta: 0.001 });
  return <motion.div className="x-progress no-print" style={{ scaleX }} aria-hidden="true" />;
}

// The floating switch between the three skins.
export function SkinDock() {
  const { ui, actions } = useUI();
  return (
    <nav className="x-dock no-print" aria-label="Estilo del tablero">
      {SKINS.map(([id, label]) => {
        const on = ui.skin === id;
        return (
          <button key={id} type="button" className={'x-dock-b' + (on ? ' is-on' : '')} aria-pressed={on} onClick={e => actions.skin(id, e)}>
            {on && <motion.span layoutId="x-dock-pill" className="x-dock-pill" transition={{ type: 'spring', stiffness: 420, damping: 34 }} />}
            <span className={'x-dock-dot x-dock-dot--' + id} aria-hidden="true" />
            <span className="x-dock-t">{label}</span>
          </button>
        );
      })}
    </nav>
  );
}

export function ThemeButton({ text, className = '' }) {
  const { ui, actions } = useUI();
  const dark = ui.theme === 'dark';
  return (
    <button type="button" className={'x-act ' + className} onClick={e => actions.theme(e)} aria-label={text || 'Cambiar tema'} title="Cambiar tema">
      <span className="x-act-ic">
        <AnimatePresence mode="wait" initial={false}>
          <motion.span key={dark ? 'sun' : 'moon'} style={{ display: 'block' }}
            initial={{ rotate: -90, scale: 0.5, opacity: 0 }} animate={{ rotate: 0, scale: 1, opacity: 1 }} exit={{ rotate: 90, scale: 0.5, opacity: 0 }}
            transition={{ duration: 0.28, ease: EASE_OUT }}>
            <Icon name={dark ? 'sun' : 'moon'} size={15} />
          </motion.span>
        </AnimatePresence>
      </span>
      {text && <span className="x-act-t">{text}</span>}
    </button>
  );
}

export function PrintButton({ text, className = '' }) {
  return (
    <button type="button" className={'x-act ' + className} onClick={() => window.print()} aria-label={text || 'Imprimir'} title="Imprimir">
      <span className="x-act-ic"><Icon name="printer" size={15} /></span>
      {text && <span className="x-act-t">{text}</span>}
    </button>
  );
}

// A menu entry; the highlight slides from the old entry to the new one.
function NavLink({ id, label, icon, layoutId, className = '' }) {
  const { ui, actions } = useUI();
  const on = ui.view === id;
  return (
    <a href="#" className={'x-nav ' + className + (on ? ' is-on' : '')} aria-current={on ? 'page' : undefined}
      onClick={e => { e.preventDefault(); actions.go(id); }}>
      {on && <motion.span layoutId={layoutId} className="x-nav-ind" transition={{ type: 'spring', stiffness: 440, damping: 36 }} />}
      {icon && <Icon name={icon} size={16} className="x-nav-ic" />}
      <span className="x-nav-t">{label}</span>
    </a>
  );
}

const Footer = ({ className = '' }) => {
  const { vm } = useUI();
  return <footer className={'x-foot ' + className}>{vm.footer}</footer>;
};

/* ---------------------------------------------------------------- Editorial */

export function EditorialShell({ children }) {
  const { vm } = useUI();
  const stuck = useScrolledPast(250);
  return (
    <div className="x-shell x-ed">
      <div className="x-grain" aria-hidden="true" />
      <div className="x-ed-top no-print">
        <div className="x-wrap x-ed-top-in">
          <span className="x-ed-cycle">Ymir · Financial {vm.year} · {vm.cycleLabel}</span>
          <span className="x-ed-acts"><ThemeButton text="Tema" /><PrintButton text="Imprimir" /></span>
        </div>
      </div>
      <header className="x-ed-mast">
        <h1 className="x-ed-brand" aria-label="Financial">
          {'Financial'.split('').map((ch, i) => (
            <motion.span key={i} aria-hidden="true" initial={{ y: '0.45em', opacity: 0, rotate: 4 }} animate={{ y: 0, opacity: 1, rotate: 0 }}
              transition={{ delay: 0.08 + i * 0.045, duration: 0.9, ease: EASE_OUT }}>{ch}</motion.span>
          ))}
        </h1>
        <motion.div className="x-ed-tag" initial={{ clipPath: 'inset(0 100% 0 0)' }} animate={{ clipPath: 'inset(0 0% 0 0)' }}
          transition={{ delay: 0.65, duration: 1.3, ease: EASE_OUT }}>tu dinero, claro y bonito</motion.div>
      </header>
      <nav className={'x-ed-nav no-print' + (stuck ? ' is-stuck' : '')}>
        <div className="x-wrap x-ed-nav-in">
          <AnimatePresence>
            {stuck && (
              <motion.span className="x-ed-mini" initial={{ opacity: 0, x: -12 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -12 }}
                transition={{ duration: 0.35, ease: EASE_OUT }}>Financial</motion.span>
            )}
          </AnimatePresence>
          <div className="x-ed-links">{NAV.map(([label, , id]) => <NavLink key={id} id={id} label={label} layoutId="x-ed-ind" />)}</div>
        </div>
      </nav>
      <main className="x-wrap x-main">{children}</main>
      <Footer className="x-wrap" />
    </div>
  );
}

/* ------------------------------------------------------------------- Pastel */

export function PastelShell({ children }) {
  const { vm } = useUI();
  return (
    <div className="x-shell x-pa">
      <div className="x-aurora" aria-hidden="true"><i /><i /><i /><i /></div>
      <aside className="x-pa-side no-print">
        <motion.div className="x-pa-brand" initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease: EASE_OUT }}>
          <div className="x-pa-logo">Financial</div>
          <div className="x-pa-year">Ymir · {vm.year}</div>
        </motion.div>
        <nav className="x-pa-nav">{NAV.map(([label, icon, id]) => <NavLink key={id} id={id} label={label} icon={icon} layoutId="x-pa-ind" className="x-pa-link" />)}</nav>
        <div className="x-pa-deco" aria-hidden="true" />
        <div className="x-pa-acts"><ThemeButton text="Cambiar tema" /><PrintButton text="Imprimir" /></div>
      </aside>
      <main className="x-pa-main">
        {children}
        <Footer />
      </main>
    </div>
  );
}

/* ----------------------------------------------------------------- Rossonero */

// A plain striped shield with a gold rim: an emblem, not the club's crest.
const SHIELD = 'M0 0h28v17c0 8.2-5.8 13-14 17C5.8 30 0 25.2 0 17z';
function Shield() {
  return (
    <svg width="28" height="34" viewBox="-1 -1 30 36" aria-hidden="true" className="x-mi-shield">
      <defs><clipPath id="x-mi-shield"><path d={SHIELD} /></clipPath></defs>
      <g clipPath="url(#x-mi-shield)">
        <rect width="28" height="34" fill="#0B0B0C" />
        {[0, 8, 16, 24].map((x, i) => (
          <motion.rect key={x} x={x} width="4" height="34" fill="var(--mi-stripe)" initial={{ y: 34 }} animate={{ y: 0 }}
            transition={{ delay: 0.2 + i * 0.08, duration: 0.6, ease: [0.7, 0, 0.2, 1] }} />
        ))}
      </g>
      <path d={SHIELD} fill="none" stroke="var(--mi-gold)" strokeWidth="1.2" />
    </svg>
  );
}

export function MilanShell({ children }) {
  const { data } = useUI();
  const compact = useScrolledPast(70);
  return (
    <div className="x-shell x-mi">
      <div className="x-mi-lights" aria-hidden="true"><i /><i /></div>
      <div className="x-grain" aria-hidden="true" />
      <header className={'x-mi-band no-print' + (compact ? ' is-compact' : '')}>
        <div className="x-mi-ribbon" aria-hidden="true" />
        <div className="x-wrap x-mi-row">
          <div className="x-mi-brand">
            <Shield />
            <div>
              <div className="x-mi-word">{MILAN_BRAND}</div>
              <div className="x-mi-sub">Finanzas familiares · {roman(data.meta.year || 2026)}</div>
            </div>
          </div>
          <div className="x-mi-acts"><ThemeButton /><PrintButton /></div>
        </div>
        <nav className="x-wrap x-mi-nav">{NAV.map(([label, , id]) => <NavLink key={id} id={id} label={label} layoutId="x-mi-ind" />)}</nav>
      </header>
      <main className="x-wrap x-main">{children}</main>
      <div className="x-wrap"><div className="x-mi-endmark" aria-hidden="true" /></div>
      <Footer className="x-wrap" />
    </div>
  );
}

export const SHELLS = { editorial: EditorialShell, pastel: PastelShell, milan: MilanShell };
