/* Mes: one cycle. The month picker, the cover, the four figures, the four
   budget blocks with their bars, what was spent with each card (when the
   workbook records it), and the cycle's movements, which re-sort and
   filter in place. */

import { useMemo } from 'react';
import { AnimatePresence, LayoutGroup, motion } from 'framer-motion';
import { TX_SORT_OPTIONS } from '../../financial-core.js';
import { useUI } from '../context.js';
import { money } from '../format.js';
import { barGhost, blocksFor } from '../model.js';
import { Card, Cascade, Icon, Meter, Num, Stagger, Stat } from '../primitives.jsx';
import { BarLegend, BarRow } from '../bars.jsx';
import { MonthHero, MonthPicker } from '../heroes.jsx';

function BlockCard({ block, ghost }) {
  return (
    <Card className={'x-block x-block--' + block.key} hover={false}
      style={{ '--b': block.fillV, '--bd': block.deepV, '--bc': block.chipV }}>
      <header className="x-block-h">
        <span className="x-block-ic"><Icon name={block.icon} size={16} /></span>
        <span className="x-block-t">{block.title}</span>
        <span className="x-block-tot"><Num value={block.actual} /><small> de {money(block.budget)}</small></span>
      </header>
      <Meter className="x-block-meter" value={block.actual} max={Math.max(block.budget, block.actual, 1)} color="var(--b)" />
      <Cascade className="x-block-rows">
        {block.rows.map((r, i) => <BarRow key={r.id} row={r} block={block} index={i} ghost={ghost} />)}
      </Cascade>
      <BarLegend block={block} />
    </Card>
  );
}

// The month's spending per card, from each movement's card (2027 on). The
// view model leaves it null when no movement of the month names a card.
function ByCard() {
  const { vm } = useUI();
  if (!vm.monthCards) return null;
  const max = Math.max(...vm.monthCards.map(r => r.value), 1);
  return (
    <Stagger inView className="x-sec">
      <Card className="x-bycard" hover={false}>
        <header className="x-chart-h">
          <div><h3 className="x-h3"><Icon name="credit-card" size={16} />Por tarjeta</h3><div className="x-sub">Lo gastado en {vm.m.name} con cada tarjeta</div></div>
        </header>
        <ul className="x-bycard-rows">
          {vm.monthCards.map((r, i) => (
            <li key={r.name}>
              <span className="x-bycard-n"><i className="x-dot" style={{ background: r.fillV }} />{r.name}</span>
              <Meter value={r.value} max={max} color={r.fillV} delay={0.1 + i * 0.05} />
              <span className="x-bycard-v">{r.amount} <small>· {r.pct}</small></span>
            </li>
          ))}
        </ul>
      </Card>
    </Stagger>
  );
}

// A stable key per movement, so rows glide instead of re-mounting when the
// list is filtered or re-sorted.
function keyed(rows) {
  const seen = new Map();
  return rows.map(x => {
    const base = [x.date, x.category, x.concept, x.amount].join('|');
    const n = (seen.get(base) || 0) + 1;
    seen.set(base, n);
    return { ...x, key: base + '#' + n };
  });
}

function Movements() {
  const { ui, vm, set, M } = useUI();
  const rows = useMemo(() => keyed(vm.tx), [vm.tx]);
  return (
    <section className="x-sec x-tx">
      <div className="x-tx-head">
        <div>
          <h2 className="x-h2">{ui.skin === 'editorial' ? 'Diario del ciclo' : 'Movimientos'}</h2>
          <div className="x-sub">{vm.txSub}</div>
        </div>
        <div className="x-tx-controls">
          <label className="x-search">
            <Icon name="search" size={14} />
            <input id="x-query" type="search" value={ui.query} placeholder="Buscar concepto…" onChange={e => set({ query: e.target.value })} />
          </label>
          <select className="x-select" value={ui.txCatFilter} onChange={e => set({ txCatFilter: e.target.value })} aria-label="Categoría">
            <option value="">Todas las categorías</option>
            {vm.txCategories.map(c => <option key={c.raw} value={c.raw}>{c.name}</option>)}
          </select>
          <select className="x-select" value={ui.txSort} onChange={e => set({ txSort: e.target.value })} aria-label="Orden">
            {TX_SORT_OPTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
      </div>
      <Card className="x-tx-card" hover={false}>
        <LayoutGroup>
          <motion.ul className="x-tx-list" layout>
            <AnimatePresence initial={false} mode="popLayout">
              {rows.map((x, i) => (
                <motion.li key={x.key} layout className="x-tx-row"
                  initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0, transition: { ...M.spring, delay: Math.min(i, 12) * 0.02 } }}
                  exit={{ opacity: 0, scale: 0.97, transition: { duration: 0.15 } }}>
                  <span className="x-tx-ic"><Icon name={x.icon} size={15} /></span>
                  <span className="x-tx-cat">{x.category}</span>
                  <span className="x-tx-con">{x.concept}</span>
                  <span className="x-tx-date">{x.date}</span>
                  <span className="x-tx-amt">{x.amount}</span>
                </motion.li>
              ))}
            </AnimatePresence>
            {!rows.length && <li className="x-empty">Ningún movimiento coincide con la búsqueda.</li>}
          </motion.ul>
        </LayoutGroup>
      </Card>
      <motion.button type="button" className="x-more" onClick={() => set({ showAll: !ui.showAll })} whileTap={{ scale: 0.97 }}>
        {vm.toggleLabel}
        <motion.span animate={{ rotate: ui.showAll ? 180 : 0 }} transition={M.spring}><Icon name="chevron-down" size={14} /></motion.span>
      </motion.button>
    </section>
  );
}

export default function Mes() {
  const { vm, data } = useUI();
  const t = vm.t;
  const blocks = useMemo(() => blocksFor(vm.m), [vm.m]);
  const ghost = useMemo(() => barGhost(data), [data]);
  return (
    <>
      <MonthPicker />
      <MonthHero />
      <Stagger className="x-stats">
        <Stat icon="wallet" label="Ingresos" value={t.income.actual} detail={`presupuesto ${money(t.income.budget)}`} ai={3}
          progress={t.income.budget ? t.income.actual / t.income.budget : 0} />
        <Stat icon="receipt" label="Gastado" value={t.spent} detail="fijos, variables, deudas y ahorros" ai={1} />
        <Stat icon="scale" label="Balance" value={t.balance} detail={vm.balanceNote} ai={2} tone={t.balance < 0 ? 'var(--a1d)' : 'var(--a3d)'} />
        <Stat icon="notebook-pen" label="Transacciones" value={vm.m.transactions.length} format={v => String(Math.round(v))} detail="registradas en el ciclo" ai={4} />
      </Stagger>
      {vm.hasOrphan && (
        <Stagger>
          <Card className="x-alert" hover={false}>
            <span className="x-alert-ic"><Icon name="search" size={17} /></span>
            <div><b>{vm.orphanTitle}</b><p>{vm.orphanBody}</p></div>
          </Card>
        </Stagger>
      )}
      <Stagger inView className="x-blocks x-sec">
        {blocks.map(b => <BlockCard key={b.key} block={b} ghost={ghost} />)}
      </Stagger>
      <ByCard />
      <Movements />
    </>
  );
}
