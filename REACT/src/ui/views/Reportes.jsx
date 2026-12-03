/* Reportes: one cycle on a page, ready to print. The six figures, then
   spending by category with bars. */

import { useMemo, useRef } from 'react';
import { motion } from 'framer-motion';
import { clean, iconFor } from '../../icons.js';
import { useUI } from '../context.js';
import { money2 } from '../format.js';
import { categoriesFor } from '../model.js';
import { Card, Cascade, Icon, Num, Stagger, ViewHeader, useSeen } from '../primitives.jsx';
import { MonthPicker } from '../heroes.jsx';
import { PrintButton } from '../shells.jsx';
import { ChartHead } from './Resumen.jsx';

function ReportRow({ c, max, index }) {
  const { M } = useUI();
  const ref = useRef(null);
  const seen = useSeen(ref, '-20px');
  return (
    <motion.li ref={ref} className="x-rep-row" variants={M.item}>
      <span className="x-tx-ic"><Icon name={iconFor(c.category)} size={15} /></span>
      <span className="x-rep-n">{clean(c.category)}<small>{c.count} mov.</small></span>
      <span className="x-bar x-bar--rank">
        <motion.span className="x-bar-f" style={{ background: `var(--a${(index % 4) + 1})` }} initial={{ width: 0 }}
          animate={{ width: seen ? `${(c.total / (max || 1)) * 100}%` : 0 }} transition={{ ...M.bar, delay: 0.1 + index * 0.04 }} />
      </span>
      <span className="x-rep-v">{money2(c.total)}</span>
    </motion.li>
  );
}

export default function Reportes() {
  const { ui, vm, data } = useUI();
  const t = vm.t;
  const cats = useMemo(() => categoriesFor(data, ui.month), [data, ui.month]);
  const tiles = [
    ['Ingresos', t.income.actual, 3], ['Gastos fijos', t.fixed.actual, 1], ['Gastos variables', t.variable.actual, 2],
    ['Abonos a deudas', t.debtPayments.actual, 4], ['Abonos a ahorros', t.savings.actual, 3], ['Balance', t.balance, t.balance < 0 ? 1 : 3],
  ];
  return (
    <>
      <ViewHeader kicker="Reporte del ciclo" title={`Reporte de ${vm.reportMonthName}`}>
        <div className="x-rep-acts"><MonthPicker compact /><PrintButton text="Imprimir" className="x-act--solid" /></div>
      </ViewHeader>
      <Stagger className="x-tiles">
        {tiles.map(([label, value, ai], i) => (
          <Card key={label} className={'x-tile' + (label === 'Balance' ? (value < 0 ? ' is-neg' : ' is-pos') : '')} style={{ '--ai': `var(--a${ai})` }}>
            <span className="x-eyebrow">{label}</span>
            <b className="x-tile-v"><Num value={value} /></b>
            <i className="x-tile-bar" aria-hidden="true" />
          </Card>
        ))}
      </Stagger>
      <Stagger inView className="x-sec">
        <Card className="x-chart" hover={false}>
          <ChartHead title="Gasto por categoría" sub={`${cats.length} categorías con movimientos en ${vm.reportMonthName}`} />
          <Cascade as="ul" className="x-rep-list">
            {cats.map((c, i) => <ReportRow key={c.category + ui.month} c={c} max={cats[0] ? cats[0].total : 1} index={i} />)}
          </Cascade>
        </Card>
      </Stagger>
    </>
  );
}
