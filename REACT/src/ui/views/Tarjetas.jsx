/* Tarjetas: what each credit card owes, how much of it is used and when it
   has to be paid. The totals per currency (never pesos and dollars added
   together), the balance split across cards, the spending per card month
   by month, then each card as a card you can hold: it tilts toward the
   pointer, and turns over on a click to show its latest statement. Last,
   the plan for the next cycle and the payments checklist.

   Everything comes from the shared view model (computeVM), which already
   groups the workbook's lines by card and keeps null as "sin dato". */

import { useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { useUI } from '../context.js';
import { moneyFor, percent } from '../format.js';
import { Card, Check, Icon, Item, Meter, Num, Stagger, TiltCard, ViewHeader, useSeen } from '../primitives.jsx';
import { Donut } from '../charts.jsx';
import { ChartHead } from './Resumen.jsx';

// One figure of the totals. A figure the workbook does not have is "—",
// never an animated 0.
function TotStat({ icon, label, value, format, detail, ai, tone, progress }) {
  return (
    <Card className="x-stat" style={{ '--ai': `var(--a${ai})`, '--aic': `var(--a${ai}c)`, '--aid': `var(--a${ai}d)` }}>
      <div className="x-stat-top">
        <span className="x-stat-ic"><Icon name={icon} size={15} /></span>
        <span className="x-eyebrow">{label}</span>
      </div>
      <div className={'x-stat-v' + (value == null ? ' is-none' : '')} style={tone ? { color: tone } : undefined}>
        {value == null ? '—' : <Num value={value} format={format} />}
      </div>
      {detail && <div className="x-stat-d">{detail}</div>}
      {progress != null && <Meter className="x-stat-m" value={progress} color={`var(--a${ai})`} delay={0.3} />}
    </Card>
  );
}

function Totals({ t }) {
  const fmt = moneyFor(t.currency);
  const missing = t.missing ? (t.missing === 1 ? '1 tarjeta sin dato' : `${t.missing} tarjetas sin dato`) : 'todas con dato';
  const tone = t.util == null ? undefined : t.util >= 0.9 ? 'var(--a1d)' : t.util >= 0.7 ? 'var(--a4d)' : undefined;
  return (
    <div className="x-ctot">
      <div className="x-eyebrow x-ctot-h">{t.title}</div>
      <Stagger className="x-stats">
        <TotStat icon="credit-card" label="Límite total" value={t.limitN} format={fmt} detail={t.stats[0].detail} ai={2} />
        <TotStat icon="receipt" label="Balance" value={t.balanceN} format={fmt} detail={missing} ai={1} />
        <TotStat icon="wallet" label="Disponible" value={t.availableN} format={fmt} detail={missing} ai={3} tone="var(--a3d)" />
        <TotStat icon="percent" label="% de uso" value={t.util} format={percent} detail={t.util == null ? 'sin dato' : 'de las tarjetas con dato'} ai={4} tone={tone}
          progress={t.util == null ? null : Math.min(t.util, 1)} />
      </Stagger>
    </div>
  );
}

// The balance per card, one doughnut per currency, with an emoji legend.
function BalanceDonuts() {
  const { vm } = useUI();
  const [hot, setHot] = useState(null);
  const many = vm.cardDonuts.length > 1;
  return (
    <Card className="x-chart">
      <ChartHead title={many ? 'Balance por tarjeta' : vm.cardDonuts[0] ? vm.cardDonuts[0].title : 'Balance por tarjeta'} sub="Lo que se debe en cada una, sin mezclar monedas" />
      {!vm.cardDonuts.length && <p className="x-cempty"><Icon name="credit-card" size={16} />Ninguna tarjeta tiene un balance conocido todavía.</p>}
      <div className="x-cdonuts">
        {vm.cardDonuts.map(d => {
          const items = d.slices.map(s => ({ id: d.currency + s.key, name: s.name, value: s.value, color: s.fillV, amount: s.amount, pct: s.pct }));
          return (
            <div key={d.currency} className="x-cdonut">
              {many && <div className="x-eyebrow x-cdonut-h">{d.title}</div>}
              <Donut items={items} size={190} thickness={22} hot={hot} onHot={setHot} format={moneyFor(d.currency)} centerLabel="Total" centerValue={d.totalFmt} />
              <ul className="x-lgd x-clgd">
                {items.map(s => (
                  <li key={s.id} className={hot === s.id ? 'is-hot' : hot ? 'is-dim' : ''} onPointerEnter={() => setHot(s.id)} onPointerLeave={() => setHot(null)}>
                    <i style={{ background: s.color }} />
                    <span className="x-lgd-n"><span aria-hidden="true">💳 </span>{s.name}</span>
                    <span className="x-lgd-v">{s.amount} · {s.pct}</span>
                  </li>
                ))}
              </ul>
              {d.unknownNote && <p className="x-sub x-cdonut-note">{d.unknownNote}</p>}
            </div>
          );
        })}
      </div>
    </Card>
  );
}

// Spending per card, month by month: one stacked bar per month.
function SpendBars() {
  const { vm, M } = useUI();
  const S = vm.cardSpend;
  const ref = useRef(null);
  const seen = useSeen(ref);
  const [hot, setHot] = useState(null);
  const h = hot != null ? S.months[hot] : null;
  return (
    <Card className="x-chart">
      <ChartHead title="Gasto con tarjeta por mes" sub="Cada barra es un mes; cada color, una tarjeta" />
      {!S.hasAny ? <p className="x-cempty"><Icon name="calendar" size={16} />{S.empty}</p> : (
        <div ref={ref}>
          <div className="x-cbars">
            {S.months.map((x, i) => (
              <div key={x.code} className={'x-cbar' + (hot === i ? ' is-hot' : '') + (hot != null && hot !== i ? ' is-dim' : '')}
                onPointerEnter={() => setHot(i)} onPointerLeave={() => setHot(null)} aria-label={`${x.name}: ${x.totalFmt}`}>
                <motion.div className="x-cbar-s" initial={{ height: 0 }} animate={{ height: seen ? x.h : 0 }} transition={{ ...M.bar, delay: 0.1 + i * 0.04 }}>
                  {x.parts.map(p => <span key={p.key} style={{ height: p.h, background: p.fillV }} />)}
                </motion.div>
              </div>
            ))}
            <AnimatePresence>
              {h && h.total > 0 && (
                <motion.div key="tip" className="x-tipbox x-cbar-tip" style={{ left: `clamp(84px, ${((hot + 0.5) / S.months.length) * 100}%, calc(100% - 84px))` }}
                  initial={{ opacity: 0, y: 6, x: '-50%' }} animate={{ opacity: 1, y: 0, x: '-50%' }} exit={{ opacity: 0, y: 4, x: '-50%' }} transition={{ duration: 0.18 }}>
                  <b>{h.name} · {h.totalFmt}</b>
                  {h.parts.map(p => <span key={p.key}><i className="x-dot" style={{ background: p.fillV }} />{p.name} {p.amount}</span>)}
                </motion.div>
              )}
            </AnimatePresence>
          </div>
          <div className="x-flow-axis">{S.months.map(x => <span key={x.code}>{x.code}</span>)}</div>
          <div className="x-keys x-ckeys">{S.legend.map(l => <span key={l.name}><i className="x-dot" style={{ background: l.fillV }} />{l.name} <em>{l.total}</em></span>)}</div>
        </div>
      )}
    </Card>
  );
}

function CreditCard({ g, i }) {
  const [flipped, setFlipped] = useState(false);
  const main = g.lines[0];
  const toggle = () => setFlipped(f => !f);
  return (
    <Item className="x-cc-slot">
      <TiltCard className={'x-cc x-cc--' + ((i % 4) + 1)}>
        <motion.div className="x-cc-inner" animate={{ rotateY: flipped ? 180 : 0 }} transition={{ type: 'spring', stiffness: 110, damping: 15 }}
          onClick={toggle} onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); } }}
          role="button" tabIndex={0} aria-pressed={flipped} aria-label={`${g.title}: ${flipped ? 'ver el frente' : 'ver el estado de cuenta'}`}>
          <div className="x-cc-face x-cc-front">
            <div className="x-cc-top">
              <span className="x-cc-bank">{g.title}</span>
              <span className="x-cc-cur">{g.lines.map(l => l.currency).join(' · ')}</span>
            </div>
            <div className="x-cc-mid">
              <span className="x-cc-chip" aria-hidden="true" />
              <span className="x-cc-name">{g.sub}{g.owner && <small> · de {g.owner}</small>}</span>
            </div>
            <div className="x-cc-bal">
              {main.balanceN == null ? <span className="is-none">Sin dato</span> : <Num value={main.balanceN} format={moneyFor(main.currency)} />}
              <small>de {main.limit} · disponible {main.available}</small>
            </div>
            <div className="x-cc-util">
              <Meter value={Math.min(main.util || 0, 1)} color="currentColor" delay={0.2 + i * 0.05} />
              <span>{main.util == null ? 'uso: sin dato' : main.utilLabel + ' de uso'}</span>
            </div>
            <div className="x-cc-days">
              <span className="x-cc-day">Corte · día {g.cutDay}</span>
              <span className={'x-cc-day' + (g.dueNear ? ' is-urgent' : '')}>Pago · {g.dueDate} · {g.dueLabel}</span>
            </div>
          </div>
          <div className="x-cc-face x-cc-back">
            {!g.showStatement ? (
              <dl className="x-cc-kv">
                {g.lines.map(l => [<dt key={l.currency + 'l'}>Límite {l.cur}</dt>, <dd key={l.currency + 'lv'}>{l.limit}</dd>,
                  <dt key={l.currency + 'a'}>Disponible {l.cur}</dt>, <dd key={l.currency + 'av'}>{l.available}</dd>])}
              </dl>
            ) : g.hasStatement ? (
              <>
                <div className="x-cc-st">{g.statementTitle}</div>
                <dl className="x-cc-kv">
                  {g.statement.slice(0, 4).map(r => [<dt key={r.label}>{r.label}</dt>, <dd key={r.label + 'v'}>{r.value}</dd>])}
                </dl>
              </>
            ) : (
              <div className="x-cc-none">
                <b>Sin estado de cuenta aún</b>
                {g.note && <p>{g.note}</p>}
              </div>
            )}
            <span className="x-cc-hint"><Icon name="rotate-ccw" size={12} />Toca para volver</span>
          </div>
        </motion.div>
      </TiltCard>
      <div className="x-cc-lines" style={{ '--c': g.fillV }}>
        {g.lines.map(l => (
          <div key={l.currency} className="x-cc-line">
            <div className="x-cc-line-h"><i className="x-dot" style={{ background: g.fillV }} /><span>{l.cur}</span><b style={{ color: l.utilTone }}>{l.util == null ? '—' : l.utilLabel + ' de uso'}</b></div>
            <Meter value={l.known ? Math.min(l.util || 0, 1) : 0} color={g.fillV} />
            <dl>
              <div><dt>Límite</dt><dd>{l.limit}</dd></div>
              <div><dt>Balance</dt><dd className={l.balanceN == null ? 'is-none' : ''}>{l.balance}</dd></div>
              <div><dt>Disponible</dt><dd className={l.availableN == null ? 'is-none' : 'is-pos'}>{l.available}</dd></div>
            </dl>
          </div>
        ))}
        {g.showStatement && g.hasStatement && g.statement.length > 4 && (
          <dl className="x-cc-more">{g.statement.slice(4).map(r => <div key={r.label}><dt>{r.label}</dt><dd>{r.value}</dd></div>)}</dl>
        )}
        {g.spendYearFmt != null && <div className="x-sub">Gastado con ella este año: <b>{g.spendYearFmt}</b></div>}
      </div>
    </Item>
  );
}

function Checklist() {
  const { vm, actions, M } = useUI();
  const done = vm.dues.filter(d => d.done).length;
  return (
    <Card className="x-dues" hover={false}>
      <ChartHead title="Lo que hay que pagar este ciclo" sub={`${vm.duePending} de ${vm.dueCount} pendientes`} />
      <Meter className="x-dues-meter" value={done} max={vm.dueCount || 1} color="var(--a3)" />
      <ul className="x-dues-list">
        {vm.dues.map(d => (
          <motion.li key={d.i} className={'x-due' + (d.done ? ' is-done' : '')} onClick={() => actions.toggleDue(d.i)} whileTap={{ scale: 0.985 }}
            role="checkbox" aria-checked={d.done} tabIndex={0} onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); actions.toggleDue(d.i); } }}>
            <Check on={d.done} />
            <span className="x-due-main">
              <span className="x-due-n">{d.name}<motion.i className="x-strike" initial={false} animate={{ scaleX: d.done ? 1 : 0 }} transition={M.spring} /></span>
              <span className="x-sub">{d.note}</span>
            </span>
            <span className="x-due-a">{d.amountFmt}</span>
          </motion.li>
        ))}
      </ul>
      <div className="x-dues-tot">
        <div><span className="x-eyebrow">Total del ciclo</span><b>{vm.dueAll}</b></div>
        <div><span className="x-eyebrow">Ya pagado</span><b className="is-pos">{vm.duePaid}</b></div>
        <div><span className="x-eyebrow">Falta por pagar</span><b className="is-neg">{vm.dueRemaining}</b></div>
      </div>
    </Card>
  );
}

export default function Tarjetas() {
  const { vm } = useUI();
  const planRef = useRef(null);
  const planSeen = useSeen(planRef);
  return (
    <>
      <ViewHeader kicker={`${vm.cardsKicker} · toca una para girarla`} title="Tarjetas" />
      <AnimatePresence>
        {vm.hasExampleCards && (
          <Stagger>
            <Card className="x-alert" hover={false}>
              <span className="x-alert-ic"><Icon name="triangle-alert" size={17} /></span>
              <div><p>Estos son datos de ejemplo. Sustitúyelos por tus tarjetas reales en la hoja <b>Tarjetas</b> del Excel.</p></div>
            </Card>
          </Stagger>
        )}
      </AnimatePresence>
      {vm.cardTotalsByCur.map(t => <Totals key={t.currency} t={t} />)}
      <Stagger inView className="x-grid2 x-sec">
        <BalanceDonuts />
        <SpendBars />
      </Stagger>
      <Stagger inView className="x-cards x-sec">
        {vm.cardGroups.map((g, i) => <CreditCard key={g.key} g={g} i={i} />)}
      </Stagger>
      <Stagger inView className="x-split x-sec">
        <Card className="x-plan" hover={false}>
          <ChartHead title="Plan del próximo ciclo" sub="Saldo, pago mínimo e interés de cada tarjeta" />
          <table className="x-table" ref={planRef}>
            <thead><tr><th>Tarjeta</th><th>Saldo</th><th>Mínimo</th><th>Interés</th></tr></thead>
            <tbody>
              {vm.planRows.map((r, i) => (
                <motion.tr key={i} initial={{ opacity: 0, x: -8 }} animate={planSeen ? { opacity: 1, x: 0 } : { opacity: 0, x: -8 }} transition={{ delay: i * 0.04 }}>
                  <td>{r.name}</td><td>{r.balance}</td><td className="is-muted">{r.minimum}</td><td className="is-muted">{r.interest}</td>
                </motion.tr>
              ))}
            </tbody>
            <tfoot>
              {vm.cardTotals.map(t => <tr key={t.name}><td>{t.name}</td><td>{t.balance}</td><td>{t.minimum}</td><td>{t.interest}</td></tr>)}
            </tfoot>
          </table>
        </Card>
        <Checklist />
      </Stagger>
    </>
  );
}
