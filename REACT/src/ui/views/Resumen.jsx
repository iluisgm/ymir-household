/* Resumen: the year. The annual balance, four headline figures, the twelve
   months as tiles you can open, the charts, and every day of the year as a
   heatmap. */

import { useMemo, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { useUI } from '../context.js';
import { money, roman } from '../format.js';
import { yearMonths } from '../model.js';
import { Card, Item, Num, Stagger, Stat, useSeen } from '../primitives.jsx';
import { BalanceArea, Donut, FlowChart, Heatmap, Ring } from '../charts.jsx';
import { YearHero } from '../heroes.jsx';

export function ChartHead({ title, sub, children }) {
  return (
    <div className="x-chart-h">
      <div>
        <h3 className="x-h3">{title}</h3>
        {sub && <div className="x-sub">{sub}</div>}
      </div>
      {children}
    </div>
  );
}

export function Legend({ items, hot, onHot, total }) {
  return (
    <ul className="x-lgd">
      {items.map(d => (
        <li key={d.id} className={hot === d.id ? 'is-hot' : hot ? 'is-dim' : ''} onPointerEnter={() => onHot && onHot(d.id)} onPointerLeave={() => onHot && onHot(null)}>
          <i style={{ background: d.color }} />
          <span className="x-lgd-n">{d.name}</span>
          <span className="x-lgd-v">{total ? Math.round((d.value / total) * 1000) / 10 + '%' : money(d.value)}</span>
        </li>
      ))}
    </ul>
  );
}

// The twelve months as tiles: its balance, a bar of income against
// spending, and a click opens it.
function YearStrip({ months }) {
  const { ui, actions } = useUI();
  const ref = useRef(null);
  const seen = useSeen(ref);
  const top = Math.max(...months.map(m => Math.max(m.income, m.expenses)), 1);
  return (
    <div ref={ref}>
    <Stagger inView className="x-year">
      {months.map((m, i) => {
        const empty = !m.count;
        return (
          <Item key={m.code} as="button" type="button" className={'x-ym' + (m.code === ui.month ? ' is-cur' : '') + (empty ? ' is-empty' : '') + (m.balance < 0 ? ' is-neg' : ' is-pos')}
            onClick={e => actions.openMonth(m.code, e)} whileHover={empty ? undefined : { y: -4 }} whileTap={{ scale: 0.97 }}>
            <span className="x-ym-top">
              <span className="x-ym-name">{ui.skin === 'milan' ? roman(i + 1) : m.emoji} <b>{m.name.slice(0, 3)}</b></span>
            </span>
            <span className="x-ym-bal">{empty ? '—' : money(m.balance)}</span>
            <span className="x-ym-bars" aria-hidden="true">
              <motion.i className="is-in" initial={{ scaleX: 0 }} animate={{ scaleX: seen ? m.income / top : 0 }} transition={{ duration: 0.9, delay: 0.2 + i * 0.04 }} />
              <motion.i className="is-out" initial={{ scaleX: 0 }} animate={{ scaleX: seen ? m.expenses / top : 0 }} transition={{ duration: 0.9, delay: 0.26 + i * 0.04 }} />
            </span>
          </Item>
        );
      })}
    </Stagger>
    </div>
  );
}

export default function Resumen() {
  const { ui, vm, data, actions } = useUI();
  const S = vm.S;
  const months = useMemo(() => yearMonths(data), [data]);
  const cum = useMemo(() => { let run = 0; return months.map(m => (run += m.balance)); }, [months]);
  const [hot, setHot] = useState(null);
  const destino = [
    { id: 'fixed', name: 'Gastos fijos', value: data.months.reduce((a, x) => a + (x.totals.fixed.actual || 0), 0), color: 'var(--a1)' },
    { id: 'variable', name: 'Gastos variables', value: data.months.reduce((a, x) => a + (x.totals.variable.actual || 0), 0), color: 'var(--a2)' },
    { id: 'debt', name: 'Abonos a deudas', value: S.debtActual, color: 'var(--a4)' },
    { id: 'savings', name: 'Abonos a ahorros', value: S.savingsActual, color: 'var(--a3)' },
  ];
  const destTotal = destino.reduce((a, d) => a + d.value, 0);
  const outColor = ui.skin === 'pastel' ? 'var(--rose)' : 'var(--a1)';
  return (
    <>
      <YearHero cum={cum} />
      <Stagger className="x-stats">
        <Stat icon="wallet" label="Ingresos" value={S.totalIncome} detail={`${data.derived.transactions.length} transacciones`} ai={3} />
        <Stat icon="receipt" label="Gastos totales" value={S.totalExpenses} detail="incluye deudas y ahorros" ai={1} />
        <Stat icon="landmark" label="Abonado a deudas" value={S.debtActual} detail={`de ${money(S.debtBudgeted)} presupuestado`} ai={2} progress={S.debtBudgeted ? S.debtActual / S.debtBudgeted : 0} />
        <Stat icon="piggy-bank" label="Ahorrado" value={S.savingsActual} detail={`de ${money(S.savingsBudgeted)} presupuestado`} ai={4} progress={S.savingsBudgeted ? S.savingsActual / S.savingsBudgeted : 0} />
      </Stagger>

      <section className="x-sec">
        <div className="x-sec-h"><h2 className="x-h2">El año, mes a mes</h2><span className="x-sub">Toca un mes para abrirlo</span></div>
        <YearStrip months={months} />
      </section>

      <Stagger inView className="x-grid2 x-sec">
        <Card className="x-chart">
          <ChartHead title="Ingresos vs. gastos" sub="Cada barra es un ciclo financiero">
            <div className="x-keys"><span><i className="x-dot is-in" />Ingresos</span><span><i className="x-dot" style={{ background: outColor }} />Gastos</span></div>
          </ChartHead>
          <FlowChart months={months} current={ui.month} onPick={actions.openMonth} outColor={outColor} />
        </Card>
        <Card className="x-chart">
          <ChartHead title="Balance acumulado" sub="Ingresos menos gastos, mes a mes" />
          <BalanceArea months={months} onPick={actions.openMonth} />
        </Card>
        <Card className="x-chart">
          <ChartHead title="A dónde va el dinero" sub="Distribución anual por destino" />
          <div className="x-donut-row">
            <Donut items={destino} hot={hot} onHot={setHot} size={210} centerLabel="En el año" centerValue={<Num value={destTotal} />} />
            <Legend items={destino} hot={hot} onHot={setHot} total={destTotal} />
          </div>
        </Card>
        <Card className="x-chart">
          <ChartHead title="Progreso de deudas" sub="Toca una para ver el detalle" />
          <div className="x-rings">
            {data.debts.map((d, i) => (
              <motion.button key={d.name} type="button" className="x-ring-btn" onClick={() => actions.go('deudas')} whileHover={{ y: -4 }} whileTap={{ scale: 0.96 }}>
                <Ring value={d.progress} size={96} stroke={8} color={`var(--a${(i % 4) + 1})`} delay={i * 0.15}>
                  <b className="x-ring-v">{Math.round(d.progress * 100)}%</b>
                </Ring>
                <span className="x-ring-n">{d.name}</span>
              </motion.button>
            ))}
          </div>
        </Card>
      </Stagger>

      <section className="x-sec">
        <div className="x-sec-h"><h2 className="x-h2">Cada día del año</h2><span className="x-sub">Cuánto se gastó cada día, del primer movimiento al último</span></div>
        <Stagger inView><Card className="x-chart x-chart--wide" hover={false}><Heatmap data={data} /></Card></Stagger>
      </section>
    </>
  );
}
