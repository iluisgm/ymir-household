/* Motion, per skin. Each skin moves in its own character:
   Editorial eases like a page settling (long, soft ease-outs, a touch of
   focus-pull blur); Pastel springs and slightly overshoots; Rossonero is
   quick and exact (hard ease-in-out, no bounce), like a tailor's cut.
   Every component reads these presets instead of hard-coding timings, so a
   skin's feel can be tuned in one place. */

import { flushSync } from 'react-dom';

export const EASE_OUT = [0.16, 1, 0.3, 1];
const EASE_IN = [0.4, 0, 1, 1];
const MILAN = [0.7, 0, 0.2, 1];

export const MOTION = {
  editorial: {
    page: {
      initial: { opacity: 0, y: 26, filter: 'blur(6px)' },
      animate: { opacity: 1, y: 0, filter: 'blur(0px)', transition: { duration: 0.75, ease: EASE_OUT } },
      exit: { opacity: 0, y: -12, filter: 'blur(4px)', transition: { duration: 0.25, ease: EASE_IN } },
    },
    item: {
      hidden: { opacity: 0, y: 24 },
      show: { opacity: 1, y: 0, transition: { duration: 0.8, ease: EASE_OUT } },
    },
    stagger: 0.07,
    bar: { duration: 1.2, ease: EASE_OUT },
    number: { duration: 1.5, ease: EASE_OUT },
    spring: { type: 'spring', stiffness: 260, damping: 30 },
    hover: { y: -4, transition: { duration: 0.35, ease: EASE_OUT } },
  },
  pastel: {
    page: {
      initial: { opacity: 0, scale: 0.965, y: 18 },
      animate: { opacity: 1, scale: 1, y: 0, transition: { type: 'spring', stiffness: 190, damping: 21 } },
      exit: { opacity: 0, scale: 0.985, transition: { duration: 0.18, ease: EASE_IN } },
    },
    item: {
      hidden: { opacity: 0, y: 28, scale: 0.95 },
      show: { opacity: 1, y: 0, scale: 1, transition: { type: 'spring', stiffness: 230, damping: 19 } },
    },
    stagger: 0.06,
    bar: { type: 'spring', stiffness: 90, damping: 13, mass: 0.9 },
    number: { duration: 1.3, ease: EASE_OUT },
    spring: { type: 'spring', stiffness: 380, damping: 26 },
    hover: { y: -6, scale: 1.012, transition: { type: 'spring', stiffness: 300, damping: 18 } },
  },
  milan: {
    page: {
      initial: { opacity: 0, x: 56 },
      animate: { opacity: 1, x: 0, transition: { duration: 0.6, ease: MILAN } },
      exit: { opacity: 0, x: -36, transition: { duration: 0.22, ease: EASE_IN } },
    },
    item: {
      hidden: { opacity: 0, x: -18 },
      show: { opacity: 1, x: 0, transition: { duration: 0.55, ease: [0.2, 0.8, 0.2, 1] } },
    },
    stagger: 0.045,
    bar: { duration: 0.95, ease: MILAN },
    number: { duration: 1, ease: EASE_OUT },
    spring: { type: 'spring', stiffness: 520, damping: 42 },
    hover: { y: -2, transition: { duration: 0.2, ease: MILAN } },
  },
};

const reducedMotion = () => typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const canTransition = () => typeof document !== 'undefined' && typeof document.startViewTransition === 'function' && !reducedMotion();

/* Theme change as a circle of the new theme growing out of the button that
   was pressed. Uses the View Transitions API where the browser has it, and
   simply switches where it does not. */
export function revealTheme(event, apply) {
  if (!canTransition()) { apply(); return; }
  const x = event?.clientX ?? window.innerWidth - 40;
  const y = event?.clientY ?? 40;
  const r = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y));
  const t = document.startViewTransition(() => flushSync(apply));
  t.ready.then(() => {
    document.documentElement.animate(
      { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] },
      { duration: 700, easing: 'cubic-bezier(.2,.8,.2,1)', pseudoElement: '::view-transition-new(root)' },
    );
  }).catch(() => {});
}

/* Skin change as a wipe: the new skin slides in over the old one from the
   side of the button that was pressed, like turning to a new spread. */
export function wipeSkin(event, apply) {
  if (!canTransition()) { apply(); return; }
  const fromRight = (event?.clientX ?? window.innerWidth) > window.innerWidth / 2;
  const t = document.startViewTransition(() => flushSync(apply));
  t.ready.then(() => {
    document.documentElement.animate(
      { clipPath: fromRight ? ['inset(0 0 0 100%)', 'inset(0 0 0 0)'] : ['inset(0 100% 0 0)', 'inset(0 0 0 0)'] },
      { duration: 820, easing: 'cubic-bezier(.7,0,.2,1)', pseudoElement: '::view-transition-new(root)' },
    );
  }).catch(() => {});
}
