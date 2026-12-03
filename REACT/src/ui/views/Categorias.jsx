/* Categorías: where the money went, for the whole year or one month. The
   donut and the ranking answer each other on hover; the table re-sorts and
   filters in place. */

import { useMemo, useRef, useState } from 'react';
import { AnimatePresence, LayoutGroup, motion } from 'framer-motion';
import { CAT_SORT_OPTIONS } from '../../financial-core.js';
import { clean, iconFor } from '../../icons.js';
import { useUI } from '../context.js';
import { money } from '../format.js';
import { categoriesFor, merchantsFor } from '../model.js';
import { Card, Cascade, Icon, Num, Segmented, Stagger, ViewHeader, useSeen } from '../primitives.jsx';
import { Donut } from '../charts.jsx';
import { ChartHead, Legend } from './Resumen.jsx';

// One line of a ranking: name, a bar against the largest, the amount.
function RankRow({ name, value, max, color, index, hot, onEnter, onLeave, icon }) {
  const { M } = useUI();
  const ref = useRef(null);
  const seen = useSeen(ref, '-20px');
  return (
    <motion.div ref={ref} className={'x-rank' + (hot === true ? ' is-hot' : hot === false ? ' is-dim' : '')} variants={M.item} onPointerEnter={onEnter} onPointerLeave={onLeave}>
      <span className="x-rank-n">{icon && <Icon name={icon} size={14} />}<span>{name}</span></span>
      <span className="x-bar x-bar--rank">
        <motion.span className="x-bar-f" style={{ background: color }} initial={{ width: 0 }} animate={{ width: seen ? `${(value / (max || 1)) * 100}%` : 0 }} transition={{ ...M.bar, delay: 0.1 + index * 0.05 }} />
      </span>
      <span className="x-rank-v">{money(value)}</span>
    </motion.div>
  );
}

export default function Categorias() {
  const { ui, vm, data, set, M } = useUI();
  const [hot, setHot] = useState(null);
  const scope = ui.catScope;
  const rows = useMemo(() => categoriesFor(data, scope), [data, scope]);
  const merchants = useMemo(() => merchantsFor(data, scope), [data, scope]);
  const grand = rows.reduce((a, c) => a + c.total, 0);
  const others = rows.slice(4).reduce((a, c) => a + c.total, 0);
  const donut = [
    ...rows.slice(0, 4).map((c, i) => ({ id: c.category, name: clean(c.category), value: c.total, color: `var(--a${i + 1})` })),
    ...(others > 0 ? [{ id: '__others', name: 'Otras', value: others, color: 'var(--donut-rest, var(--muted))' }] : []),
  ];
  const ranked = rows.slice(0, 8);
  const hotOf = (c, i) => (hot == null ? null : hot === c.category || (hot === '__others' && i >= 4));
  const scopes = [{ value: 'all', label: 'Todo el año' }, ...data.months.filter(m => m.transactions.length).map(m => ({ value: m.code, label: m.name.slice(0, 3), title: m.name }))];
  const scopeName = scope === 'all' ? 'En el año' : 'En ' + ((data.months.find(m => m.code === scope) || {}).name || '');
  const maxMerchant = merchants.length ? merchants[0].amount : 1;
  return (
    <>
      <ViewHeader kicker={vm.catSub} title="Categorías">
        <Segmented items={scopes} value={scope} onChange={v => set({ catScope: v })} layoutId="x-scope" className="x-seg--scroll" label="Periodo" />
      </ViewHeader>

      <Stagger inView className="x-split x-sec">
        <Card className="x-chart x-cat-donut">
          <ChartHead title="Reparto" sub={`${rows.length} categorías`} />
          <div className="x-donut-col">
            <Donut items={donut} hot={hot} onHot={setHot} size={240} thickness={26} centerLabel={scopeName} centerValue={<Num value={grand} />} />
            <Legend items={donut} hot={hot} onHot={setHot} total={grand} />
          </div>
        </Card>
        <Card className="x-chart">
          <ChartHead title="Ranking de categorías" sub="Las ocho con más gasto" />
          <Cascade className="x-ranks">
            {ranked.map((c, i) => (
              <RankRow key={c.category + scope} name={clean(c.category)} icon={iconFor(c.category)} value={c.total} max={ranked[0].total} index={i}
                color={`var(--a${(i % 4) + 1})`} hot={hotOf(c, i)} onEnter={() => setHot(i < 4 ? c.category : '__others')} onLeave={() => setHot(null)} />
            ))}
          </Cascade>
        </Card>
      </Stagger>

      <Stagger inView className="x-split x-split--rev x-sec">
        <Card className="x-chart">
          <ChartHead title="Dónde más gastamos" sub={scope === 'all' ? 'Los comercios con más gasto en el año' : 'Los conceptos con más gasto en el mes'} />
          <Cascade className="x-ranks">
            {merchants.map((mm, i) => (
              <RankRow key={mm.name + scope} name={mm.name} value={mm.amount} max={maxMerchant} index={i} color="var(--x-accent)" />
            ))}
          </Cascade>
        </Card>
        <Card className="x-chart x-cat-table" hover={false}>
          <ChartHead title="Todas las categorías">
            <div className="x-tx-controls">
              <label className="x-search">
                <Icon name="search" size={14} />
                <input id="x-catquery" type="search" value={ui.catQuery} placeholder="Buscar categoría…" onChange={e => set({ catQuery: e.target.value })} />
              </label>
              <select className="x-select" value={ui.catSort} onChange={e => set({ catSort: e.target.value })} aria-label="Orden">
                {CAT_SORT_OPTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            </div>
          </ChartHead>
          <LayoutGroup>
            <motion.ul className="x-cat-list" layout>
              <AnimatePresence initial={false} mode="popLayout">
                {vm.catTable.map((c, i) => (
                  <motion.li key={c.name} layout className="x-cat-row"
                    initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0, transition: { ...M.spring, delay: Math.min(i, 14) * 0.02 } }}
                    exit={{ opacity: 0, transition: { duration: 0.12 } }}>
                    <span className="x-tx-ic"><Icon name={c.icon} size={15} /></span>
                    <span className="x-cat-n">{c.name}<small>{c.count} mov.</small></span>
                    <span className="x-cat-share"><motion.i initial={{ width: 0 }} animate={{ width: c.pct }} transition={{ ...M.bar, delay: 0.1 }} /></span>
                    <span className="x-cat-t">{c.total}</span>
                    <span className="x-cat-p">{c.pct}</span>
                  </motion.li>
                ))}
              </AnimatePresence>
              {!vm.catTable.length && <li className="x-empty">Ninguna categoría coincide con la búsqueda.</li>}
            </motion.ul>
          </LayoutGroup>
        </Card>
      </Stagger>
    </>
  );
}
