/* Most things animate in the first time they scroll into view. Printing
   must not wait for that: a figure never scrolled to would print as zero and
   a card as blank. So just before the print dialog renders the page, every
   reveal is switched on and every animation jumps to its end state, in one
   synchronous render. */

import { useSyncExternalStore } from 'react';
import { flushSync } from 'react-dom';
import { MotionGlobalConfig } from 'framer-motion';

let revealAll = false;
const listeners = new Set();
const subscribe = fn => { listeners.add(fn); return () => listeners.delete(fn); };

if (typeof window !== 'undefined') {
  window.addEventListener('beforeprint', () => {
    MotionGlobalConfig.skipAnimations = true;
    revealAll = true;
    flushSync(() => listeners.forEach(fn => fn()));
  });
  window.addEventListener('afterprint', () => {
    MotionGlobalConfig.skipAnimations = new URLSearchParams(window.location.search).has('still');
  });
}

// true once everything should show without waiting to be scrolled to.
export const useRevealAll = () => useSyncExternalStore(subscribe, () => revealAll, () => false);
