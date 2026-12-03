/* The small parts every view is built from: icons, animated numbers,
   reveal-on-enter containers, cards, segmented controls, meters, the view
   header. Their look comes from ui.css, per skin; their motion from the
   skin's presets in motion.js. */

import { useEffect, useRef } from 'react';
import { motion, animate, useInView, useMotionValue, useReducedMotion, useSpring, useTransform } from 'framer-motion';
import { useUI } from './context.js';
import { money } from './format.js';
import { EASE_OUT } from './motion.js';
import { useRevealAll } from './reveal.js';

export function Icon({ name, size = 16, className, style }) {
  return (
    <svg width={size} height={size} className={className} style={{ display: 'block', flex: 'none', ...style }} aria-hidden="true">
      <use href={`#i-${name}`} />
    </svg>
  );
}

// true once the element has scrolled into view (and stays true), or when
// the page is about to print (reveal.js).
export function useSeen(ref, margin = '-40px') {
  const inView = useInView(ref, { once: true, margin });
  return useRevealAll() || inView;
}

/* A figure that counts up to its value the first time it is seen, and
   glides to the new value whenever it changes (a new month, a new scope). */
export function CountUp({ value, format = money, className, style }) {
  const { M } = useUI();
  const reduce = useReducedMotion();
  const ref = useRef(null);
  const seen = useSeen(ref);
  const fmt = useRef(format);
  fmt.current = format;
  const mv = useMotionValue(reduce ? value : 0);
  const text = useTransform(mv, v => fmt.current(v));
  useEffect(() => {
    if (!seen) return undefined;
    if (reduce) { mv.set(value); return undefined; }
    const controls = animate(mv, value, M.number);
    return () => controls.stop();
  }, [value, seen, reduce]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <span ref={ref} className={className} style={style}>
      <span className="x-sr">{format(value)}</span>
      <motion.span aria-hidden="true">{text}</motion.span>
    </span>
  );
}

const DIGITS = '0123456789'.split('');

function Digit({ d, delay, reduce }) {
  return (
    <span className="x-odo-d" aria-hidden="true">
      <motion.span
        className="x-odo-s"
        initial={false}
        animate={{ y: `${-d * 10}%` }}
        transition={reduce ? { duration: 0 } : { type: 'spring', stiffness: 80, damping: 16, delay }}
      >
        {DIGITS.map(n => <span key={n}>{n}</span>)}
      </motion.span>
    </span>
  );
}

/* Rossonero's figures roll into place digit by digit, like a stadium
   scoreboard. Digits keep their identity counted from the right, so a
   month change rolls each one to its new value. */
export function Odometer({ value, format = money, className, style }) {
  const reduce = useReducedMotion();
  const ref = useRef(null);
  const seen = useSeen(ref);
  const str = format(value);
  const chars = [...str];
  return (
    <span ref={ref} className={'x-odo ' + (className || '')} style={style}>
      <span className="x-sr">{str}</span>
      {chars.map((ch, i) => {
        const k = chars.length - i;
        return /\d/.test(ch)
          ? <Digit key={'d' + k} d={seen || reduce ? +ch : 0} delay={0.05 + k * 0.035} reduce={reduce} />
          : <span key={'c' + k + ch} className="x-odo-c" aria-hidden="true">{ch}</span>;
      })}
    </span>
  );
}

// The skin's way of showing a figure: Rossonero rolls, the others count.
export function Num(props) {
  const { ui } = useUI();
  return ui.skin === 'milan' ? <Odometer {...props} /> : <CountUp {...props} />;
}

/* Containers that reveal their children one after another. `inView` waits
   until the block is scrolled into view; otherwise it plays at once. */
export function Stagger({ as = 'div', className, style, children, inView = false, delay = 0, ...rest }) {
  const { M } = useUI();
  const all = useRevealAll();
  const C = motion[as];
  const variants = { hidden: {}, show: { transition: { staggerChildren: M.stagger, delayChildren: delay } } };
  const trigger = inView && !all ? { whileInView: 'show', viewport: { once: true, margin: '-60px' } } : { animate: 'show' };
  return <C className={className} style={style} initial="hidden" variants={variants} {...trigger} {...rest}>{children}</C>;
}

export function Item({ as = 'div', className, style, children, ...rest }) {
  const { M } = useUI();
  const C = motion[as];
  return <C className={className} style={style} variants={M.item} {...rest}>{children}</C>;
}

// Passes the parent's reveal on to its own children, one after another.
export function Cascade({ as = 'div', className, style, children }) {
  const { M } = useUI();
  const C = motion[as];
  return <C className={className} style={style} variants={{ hidden: {}, show: { transition: { staggerChildren: M.stagger * 0.8 } } }}>{children}</C>;
}

/* A card that lifts on hover and carries a soft spotlight that follows the
   pointer (ui.css draws it from --mx/--my). */
export function Card({ as = 'div', className = '', style, children, hover = true, ...rest }) {
  const { M } = useUI();
  const C = motion[as];
  const onPointerMove = e => {
    const r = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.setProperty('--mx', `${e.clientX - r.left}px`);
    e.currentTarget.style.setProperty('--my', `${e.clientY - r.top}px`);
  };
  return (
    <C className={'x-card ' + className} style={style} variants={M.item} whileHover={hover ? M.hover : undefined} onPointerMove={onPointerMove} {...rest}>
      {children}
    </C>
  );
}

/* Buttons sharing one highlight that slides to the chosen one. */
export function Segmented({ items, value, onChange, layoutId, className = '', label }) {
  return (
    <div className={'x-seg ' + className} role="tablist" aria-label={label}>
      {items.map(it => {
        const on = it.value === value;
        return (
          <button key={it.value} type="button" role="tab" aria-selected={on} className={'x-seg-b' + (on ? ' is-on' : '') + (it.dim ? ' is-dim' : '')} onClick={e => onChange(it.value, e)} title={it.title}>
            {on && <motion.span layoutId={layoutId} className="x-seg-pill" transition={{ type: 'spring', stiffness: 460, damping: 36 }} />}
            <span className="x-seg-t">{it.label}</span>
          </button>
        );
      })}
    </div>
  );
}

/* A bar that fills to value/max the first time it is seen, and glides when
   the value changes. */
export function Meter({ value, max = 1, color = 'var(--a1)', className = '', delay = 0 }) {
  const { M } = useUI();
  const ref = useRef(null);
  const seen = useSeen(ref);
  const p = Math.max(0, Math.min(1, max ? value / max : 0));
  return (
    <div ref={ref} className={'x-meter ' + className}>
      <motion.div className="x-meter-f" style={{ background: color }} initial={{ width: 0 }} animate={{ width: seen ? `${p * 100}%` : 0 }} transition={{ ...M.bar, delay }} />
    </div>
  );
}

// A hairline that draws itself across.
export function Rule({ className = '', delay = 0.1 }) {
  return <motion.div className={'x-rule ' + className} initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: 1.1, ease: EASE_OUT, delay }} />;
}

/* Every view except Resumen and Mes opens with this: a small kicker, the
   title, a line under it, and the view's controls on the right. */
export function ViewHeader({ kicker, title, sub, children }) {
  return (
    <Stagger className="x-vh">
      <div className="x-vh-text">
        {kicker && <Item className="x-kicker">{kicker}</Item>}
        <Item as="h1" className="x-h1">{title}</Item>
        {sub && <Item className="x-vh-sub">{sub}</Item>}
      </div>
      {children && <Item className="x-vh-actions">{children}</Item>}
      <Rule className="x-vh-rule" delay={0.2} />
    </Stagger>
  );
}

/* One figure with its label, as the four at the top of Resumen and Mes. */
export function Stat({ icon, label, value, format, detail, tone, ai = 1, progress }) {
  return (
    <Card className="x-stat" style={{ '--ai': `var(--a${ai})`, '--aic': `var(--a${ai}c)`, '--aid': `var(--a${ai}d)` }}>
      <div className="x-stat-top">
        <span className="x-stat-ic"><Icon name={icon} size={15} /></span>
        <span className="x-eyebrow">{label}</span>
      </div>
      <div className="x-stat-v" style={tone ? { color: tone } : undefined}><Num value={value} format={format} /></div>
      {detail && <div className="x-stat-d">{detail}</div>}
      {progress != null && <Meter className="x-stat-m" value={progress} color={`var(--a${ai})`} delay={0.3} />}
    </Card>
  );
}

// An animated tick for the payment checklist.
export function Check({ on }) {
  return (
    <span className={'x-check' + (on ? ' is-on' : '')}>
      <svg viewBox="0 0 20 20" width="14" height="14" aria-hidden="true">
        <motion.path d="M4.5 10.5l3.4 3.4L15.5 6.5" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"
          initial={false} animate={{ pathLength: on ? 1 : 0, opacity: on ? 1 : 0 }} transition={{ duration: 0.35, ease: EASE_OUT }} />
      </svg>
    </span>
  );
}

/* A card that tilts toward the pointer in 3D, with a sheen that follows it
   (ui.css draws the sheen from --sx/--sy). Used for the credit cards. */
export function TiltCard({ className = '', style, children }) {
  const ref = useRef(null);
  const reduce = useReducedMotion();
  const rx = useSpring(0, { stiffness: 180, damping: 16 });
  const ry = useSpring(0, { stiffness: 180, damping: 16 });
  const onPointerMove = e => {
    if (reduce || e.pointerType === 'touch') return;
    const r = ref.current.getBoundingClientRect();
    const px = (e.clientX - r.left) / r.width, py = (e.clientY - r.top) / r.height;
    ry.set((px - 0.5) * 18);
    rx.set((0.5 - py) * 14);
    ref.current.style.setProperty('--sx', `${px * 100}%`);
    ref.current.style.setProperty('--sy', `${py * 100}%`);
  };
  const onPointerLeave = () => { rx.set(0); ry.set(0); };
  return (
    <motion.div ref={ref} className={'x-tilt ' + className} style={{ ...style, rotateX: rx, rotateY: ry, transformPerspective: 1000 }}
      onPointerMove={onPointerMove} onPointerLeave={onPointerLeave}>
      {children}
      <span className="x-sheen" aria-hidden="true" />
    </motion.div>
  );
}
