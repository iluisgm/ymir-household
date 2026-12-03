/* Deudas: what is owed, what is paid, and each loan with its progress ring
   and the payments month by month. */

import { useUI } from '../context.js';
import { money } from '../format.js';
import { zipRaw } from '../model.js';
import { Card, CountUp, Meter, Num, Stagger, Stat, ViewHeader } from '../primitives.jsx';
import { MiniBars, Ring } from '../charts.jsx';

function DebtCard({ d, i }) {
  const raw = d.raw;
  const color = `var(--a${(i % 4) + 1})`;
  return (
    <Card className="x-debt" style={{ '--c': color }}>
      <Ring value={raw.progress} size={118} stroke={9} color={color} delay={i * 0.15}>
        <b className="x-ring-v"><CountUp value={(raw.progress || 0) * 100} format={v => Math.round(v) + '%'} /></b>
        <span className="x-ring-l">pagado</span>
      </Ring>
      <div className="x-debt-main">
        <h3 className="x-h3">{d.name}</h3>
        <div className="x-sub">{d.category} · {d.rate} · {d.term}</div>
        <dl className="x-kv">
          <dt>Original</dt><dd><Num value={raw.principal} /></dd>
          <dt>Pagado</dt><dd><Num value={raw.paid} /></dd>
          <dt>Restante</dt><dd className="is-strong"><Num value={raw.remaining} /></dd>
          <dt>Cuota</dt><dd>{d.monthly}</dd>
        </dl>
        <Meter className="x-debt-meter" value={raw.paid} max={Math.max(raw.principal, raw.paid, 1)} color={color} delay={0.3} />
      </div>
      <div className="x-debt-sched">
        <div className="x-eyebrow">Abonos por mes</div>
        <MiniBars values={raw.schedule.map(s => s.amount)} labels={raw.schedule.map(s => s.month)} color={color} height={70} />
        <div className="x-sub">{d.atRate}</div>
      </div>
    </Card>
  );
}

export default function Deudas() {
  const { vm, data } = useUI();
  const DS = data.debtSummary;
  return (
    <>
      <ViewHeader kicker={`${data.debts.length} préstamos activos`} title="Deudas" />
      <Stagger className="x-stats x-stats--3">
        <Stat icon="landmark" label="Total adeudado" value={DS.totalOwed} detail={`${data.debts.length} préstamos activos`} ai={2} />
        <Stat icon="circle-check" label="Pagado" value={DS.paid} detail={`de ${money(DS.totalOwed)} en total`} ai={3} tone="var(--a3d)" progress={DS.totalOwed ? DS.paid / DS.totalOwed : 0} />
        <Stat icon="hourglass" label="Restante" value={DS.remaining} detail="por pagar en total" ai={1} tone="var(--a1d)" />
      </Stagger>
      <Stagger inView className="x-debts x-sec">
        {zipRaw(vm.debts, data.debts).map((d, i) => <DebtCard key={d.name + i} d={d} i={i} />)}
      </Stagger>
    </>
  );
}
