/* Ahorros: what is saved, what is still missing, and each goal with its
   ring and its contributions month by month. */

import { useUI } from '../context.js';
import { moneyFor } from '../format.js';
import { zipRaw } from '../model.js';
import { Card, CountUp, Num, Stagger, Stat, ViewHeader } from '../primitives.jsx';
import { MiniBars, Ring } from '../charts.jsx';

function GoalCard({ g, i }) {
  const raw = g.raw;
  const color = `var(--a${(i % 4) + 1})`;
  return (
    <Card className="x-goal" style={{ '--c': color }}>
      <div className="x-goal-top">
        <Ring value={g.hasTarget ? raw.progress : 0} size={92} stroke={8} color={color} delay={i * 0.12}>
          <b className="x-ring-v">{g.hasTarget ? <CountUp value={(raw.progress || 0) * 100} format={v => Math.round(v) + '%'} /> : '—'}</b>
        </Ring>
        <div className="x-goal-main">
          <h3 className="x-h3">{g.name}</h3>
          <div className="x-sub">{g.category}</div>
          <div className="x-goal-v"><Num value={raw.saved || 0} format={moneyFor(raw.currency)} /></div>
          <div className="x-sub">{g.goalLine}</div>
        </div>
      </div>
      <MiniBars values={raw.schedule.map(s => s.amount)} labels={raw.schedule.map(s => s.month)} color={color} height={46} />
    </Card>
  );
}

export default function Ahorros() {
  const { vm, data } = useUI();
  const SS = data.savingsSummary;
  return (
    <>
      <ViewHeader kicker={`${data.savings.length} metas`} title="Ahorros" />
      <Stagger className="x-stats x-stats--2">
        <Stat icon="piggy-bank" label="Total ahorrado" value={SS.totalSaved} detail={`${data.savings.length} metas`} ai={3} tone="var(--a3d)" />
        <Stat icon="target" label="Falta para las metas" value={SS.totalRemaining} detail="sumando las metas con monto definido" ai={2} />
      </Stagger>
      <Stagger inView className="x-goals x-sec">
        {zipRaw(vm.goals, data.savings).map((g, i) => <GoalCard key={g.name + i} g={g} i={i} />)}
      </Stagger>
    </>
  );
}
