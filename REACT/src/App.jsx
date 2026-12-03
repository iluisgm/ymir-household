import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, MotionConfig, motion } from 'framer-motion';
import data from './data/financial.json';
import { buildSprite } from './icons.js';
import { state, setData, computeVM } from './financial-core.js';
import { UICtx } from './ui/context.js';
import { MOTION, revealTheme, wipeSkin } from './ui/motion.js';
import { SHELLS, ScrollProgress, SkinDock } from './ui/shells.jsx';
import Resumen from './ui/views/Resumen.jsx';
import Mes from './ui/views/Mes.jsx';
import Categorias from './ui/views/Categorias.jsx';
import Deudas from './ui/views/Deudas.jsx';
import Ahorros from './ui/views/Ahorros.jsx';
import Tarjetas from './ui/views/Tarjetas.jsx';
import Reportes from './ui/views/Reportes.jsx';

/* Version B: the interactive dashboard. It shares its view model with
   Version A -- financial-core.js's computeVM(), kept identical to the one
   in HTML/template.html -- but draws everything itself, with React
   components (src/ui/) and framer-motion, instead of Version A's HTML
   strings. The skins' colours and fonts are the same tokens as Version A's
   (theme.css); the layouts, motion and interactions are its own. */

setData(data);
// The tab says the data's year (2026 until Jan 1, then 2027).
if (data.meta && data.meta.year) document.title = 'Financial ' + data.meta.year;

const ICON_NAMES = ['moon','sun','printer','search','chevron-down','chevron-left','chevron-right','rotate-ccw','quote','calendar','file-text',
  'wallet','receipt','scale','notebook-pen','house','shopping-bag','piggy-bank','landmark',
  'wifi','smartphone','shopping-cart','sparkles','heart','stethoscope','bike','droplet',
  'scissors','party-popper','gift','waves','tv','car','fuel','shirt','sofa',
  'heart-handshake','circle-plus','flower','pill','music','credit-card','percent',
  'banknote','tag','dog','circle-check','hourglass','target','triangle-alert',
  'clock','square-check','calendar-check'];

const VIEWS = { resumen: Resumen, mes: Mes, categorias: Categorias, deudas: Deudas, ahorros: Ahorros, tarjetas: Tarjetas, reportes: Reportes };

function liveMonth() {
  const withData = data.months.filter(m => m.transactions.length);
  if (!withData.length) return data.months[0].code;
  const newest = m => m.transactions.reduce((a, t) => (t.date > a ? t.date : a), '');
  return withData.reduce((best, m) => (newest(m) > newest(best) ? m : best)).code;
}

// The skin and theme you last chose are remembered in this browser only.
const PREFS = 'financial-react-look';
function readLook() {
  try {
    const p = JSON.parse(localStorage.getItem(PREFS) || '{}');
    return {
      skin: ['editorial', 'pastel', 'milan'].includes(p.skin) ? p.skin : 'editorial',
      theme: p.theme === 'dark' ? 'dark' : 'light',
    };
  } catch { return { skin: 'editorial', theme: 'light' }; }
}

export default function App() {
  const [ui, setUi] = useState(() => ({
    ...readLook(), view: 'resumen', month: liveMonth(),
    query: '', showAll: false, catScope: 'all', catQuery: '', checklistDone: {},
    txSort: 'date-desc', txCatFilter: '', catSort: 'total-desc',
  }));
  const rootRef = useRef(null);
  const [stale, setStale] = useState(false);
  // Time-boxed, not permanent: /status keeps reporting stale:true until
  // someone actually reloads (that's what triggers the rebuild), so a
  // one-shot dismiss flag would mean "never tell me again this session" --
  // including about a second, later Excel edit.
  const [dismissedUntil, setDismissedUntil] = useState(0);

  useEffect(() => { buildSprite(ICON_NAMES); }, []);

  // Only meaningful behind serve_lan.py, which exposes GET /status
  // ({stale:bool}) from a plain os.stat -- no rebuild triggered by polling.
  // Plain `npm run dev` (no server in front) just 404s harmlessly here.
  useEffect(() => {
    const check = () => {
      if (document.hidden) return;
      fetch('/status', { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).then(d => {
        if (!d) return;
        if (!d.stale) setDismissedUntil(0);
        setStale(d.stale);
      }).catch(() => {});
    };
    const id = setInterval(check, 45000);
    return () => clearInterval(id);
  }, []);

  const set = useCallback(patch => setUi(s => ({ ...s, ...patch })), []);

  Object.assign(state, ui);
  const vm = computeVM();

  useEffect(() => {
    try { localStorage.setItem(PREFS, JSON.stringify({ skin: ui.skin, theme: ui.theme })); } catch { /* private window */ }
  }, [ui.skin, ui.theme]);

  // The page behind the dashboard takes its paper colour, so nothing flashes
  // white when a dark skin is scrolled past its edges. Read from the token,
  // not the computed background, which is still mid-transition here.
  useEffect(() => {
    document.documentElement.style.colorScheme = ui.theme;
    if (rootRef.current) document.body.style.background = getComputedStyle(rootRef.current).getPropertyValue('--paper').trim();
  }, [ui.skin, ui.theme]);

  const latest = useRef(ui);
  latest.current = ui;
  const actions = useMemo(() => ({
    go: view => setUi(s => (s.view === view ? s : { ...s, view })),
    openMonth: code => setUi(s => ({ ...s, view: 'mes', month: code, query: '', showAll: false, txCatFilter: '' })),
    month: code => setUi(s => ({ ...s, month: code, query: '', showAll: false, txCatFilter: '' })),
    theme: e => revealTheme(e, () => setUi(s => ({ ...s, theme: s.theme === 'dark' ? 'light' : 'dark' }))),
    skin: (id, e) => { if (latest.current.skin !== id) wipeSkin(e, () => setUi(s => ({ ...s, skin: id }))); },
    toggleDue: i => setUi(s => ({ ...s, checklistDone: { ...s.checklistDone, [i]: !s.checklistDone[i] } })),
  }), []);

  // ← and → move between months on Mes and Reportes, unless you are typing.
  useEffect(() => {
    const onKey = e => {
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
      if (/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return;
      if (ui.view !== 'mes' && ui.view !== 'reportes') return;
      const codes = data.months.map(m => m.code);
      const i = codes.indexOf(ui.month) + (e.key === 'ArrowRight' ? 1 : -1);
      if (i >= 0 && i < codes.length) { e.preventDefault(); actions.month(codes[i]); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [ui.view, ui.month, actions]);

  const Shell = SHELLS[ui.skin] || SHELLS.editorial;
  const View = VIEWS[ui.view] || Mes;
  const M = MOTION[ui.skin] || MOTION.editorial;
  const ctx = { ui, set, vm, data, M, actions };

  return (
    <UICtx.Provider value={ctx}>
      <MotionConfig reducedMotion="user">
        <div ref={rootRef} className="x-root" data-skin={ui.skin} data-theme={ui.theme}>
          <ScrollProgress />
          <Shell>
            <AnimatePresence mode="wait" initial={false} onExitComplete={() => window.scrollTo(0, 0)}>
              <motion.div key={ui.view} className="x-view" variants={M.page} initial="initial" animate="animate" exit="exit">
                <View />
              </motion.div>
            </AnimatePresence>
          </Shell>
          <SkinDock />
          <AnimatePresence>
            {stale && Date.now() > dismissedUntil && (
              <motion.div className="x-stale" role="status" initial={{ opacity: 0, y: -16, x: '-50%' }} animate={{ opacity: 1, y: 0, x: '-50%' }} exit={{ opacity: 0, y: -16, x: '-50%' }}>
                <span>El Excel cambió — hay datos nuevos</span>
                <button type="button" onClick={() => location.reload()}>Recargar</button>
                <button type="button" className="x-stale-x" aria-label="Cerrar" onClick={() => setDismissedUntil(Date.now() + 15 * 60000)}>×</button>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </MotionConfig>
    </UICtx.Provider>
  );
}
