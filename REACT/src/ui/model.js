/* Raw figures for the React views. The shared core's computeVM() hands
   back formatted strings (it was written for the HTML version); animated
   numbers, charts and the heatmap need the numbers themselves, so they are
   derived here from the same data, with the same rules as computeVM(). */

import { clean, iconFor } from '../icons.js';
import { money } from './format.js';

export const BLOCKS = [
  { key: 'fixed', title: 'Gastos fijos', icon: 'house', ai: 1 },
  { key: 'variable', title: 'Gastos variables', icon: 'shopping-bag', ai: 2 },
  { key: 'savings', title: 'Abonos a ahorros', icon: 'piggy-bank', ai: 3 },
  { key: 'debtPayments', title: 'Abonos a deudas', icon: 'landmark', ai: 4 },
];

export const MONTH_SHORT = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic'];
export const WEEKDAYS = ['L', 'M', 'X', 'J', 'V', 'S', 'D'];

const colors = ai => ({ fillV: `var(--a${ai})`, deepV: `var(--a${ai}d)`, chipV: `var(--a${ai}c)` });

// The four budget blocks of one month, row by row, with the numbers the bars
// and tooltips need. Same filter as computeVM(): a row shows when it has an
// actual or a budget.
export function blocksFor(m) {
  return BLOCKS.map(b => {
    const rows = m[b.key].filter(x => x.actual || x.budget).map(r => {
      const max = Math.max(r.actual, r.budget, 1);
      return {
        id: r.category, name: clean(r.category), icon: iconFor(r.category),
        actual: r.actual, budget: r.budget, over: r.actual > r.budget + 0.01,
        fill: r.actual / max, mark: r.budget / max,
      };
    });
    const t = m.totals[b.key];
    return { ...b, ...colors(b.ai), rows, actual: t.actual, budget: t.budget };
  });
}

// The widest value label any bar row shows in any month, digits written as
// 0: the invisible "ghost" that gives every value cell the same width, so
// every bar lines up (same technique as amtCell() in the templates).
export function barGhost(data) {
  const all = data.months.flatMap(mm => BLOCKS.flatMap(b => mm[b.key].filter(x => x.actual || x.budget)));
  const widest = list => list.reduce((a, s) => (s.length > a.length ? s : a), '');
  const zeros = s => s.replace(/\d/g, '0');
  return { a: zeros(widest(all.map(r => money(r.actual)))), b: zeros(widest(all.map(r => money(r.budget)))) };
}

// The twelve months at a glance, for the year strip and the charts.
export function yearMonths(data) {
  return data.summary.months.map(s => {
    const m = data.months.find(x => x.code === s.code) || {};
    return {
      code: s.code, name: m.name || s.code, emoji: m.emoji || '',
      income: s.income || 0, expenses: s.expenses || 0, balance: (s.income || 0) - (s.expenses || 0),
      count: (m.transactions || []).length,
    };
  });
}

// Category totals for "all" (the whole year) or one month's code. Same rule
// as computeVM(): the year uses the ETL's rollup, a month adds up its own
// transactions.
export function categoriesFor(data, scope) {
  if (scope === 'all') return data.derived.categories.map(c => ({ category: c.category, total: c.total, count: c.count }));
  const m = data.months.find(x => x.code === scope);
  const agg = new Map();
  (m ? m.transactions : []).forEach(x => {
    const cur = agg.get(x.category) || { category: x.category, total: 0, count: 0 };
    cur.total += x.amount; cur.count += 1; agg.set(x.category, cur);
  });
  return [...agg.values()].sort((a, b) => b.total - a.total);
}

// Where the money went, by merchant. The year uses the ETL's list; a month
// groups its own transactions by concept.
export function merchantsFor(data, scope, limit = 8) {
  if (scope === 'all') return (data.derived.topMerchants || []).slice(0, limit);
  const m = data.months.find(x => x.code === scope);
  const agg = new Map();
  (m ? m.transactions : []).forEach(x => {
    const name = String(x.concept || '').trim();
    if (!name) return;
    agg.set(name, (agg.get(name) || 0) + x.amount);
  });
  return [...agg.entries()].map(([name, amount]) => ({ name, amount })).sort((a, b) => b.amount - a.amount).slice(0, limit);
}

/* Every day from the first transaction to the last, laid out as weeks
   (columns, Monday first) by weekdays (rows), for the spending heatmap.
   Levels 1-4 split the days that had spending into quartiles, so one huge
   rent day does not wash every other day out. */
export function dailySpend(data) {
  const byDay = new Map();
  for (const t of data.derived.transactions) {
    if (!t.date) continue;
    const d = byDay.get(t.date) || { total: 0, count: 0, items: [] };
    d.total += t.amount; d.count += 1; d.items.push(t);
    byDay.set(t.date, d);
  }
  const dates = [...byDay.keys()].sort();
  if (!dates.length) return { weeks: [], months: [], max: 0 };
  const toDate = s => new Date(s + 'T12:00:00');
  const iso = d => d.toISOString().slice(0, 10);
  const start = toDate(dates[0]);
  start.setDate(start.getDate() - ((start.getDay() + 6) % 7));
  const end = toDate(dates[dates.length - 1]);
  const totals = [...byDay.values()].map(d => d.total).filter(v => v > 0).sort((a, b) => a - b);
  const q = p => totals[Math.min(totals.length - 1, Math.floor(p * totals.length))];
  const cuts = [q(0.25), q(0.5), q(0.75)];
  const level = v => (v <= 0 ? 0 : v <= cuts[0] ? 1 : v <= cuts[1] ? 2 : v <= cuts[2] ? 3 : 4);
  const weeks = [], months = [];
  const cur = new Date(start);
  let lastMonth = -1;
  while (cur <= end) {
    const week = [];
    for (let i = 0; i < 7; i++) {
      const key = iso(cur);
      const d = byDay.get(key);
      const inRange = cur >= toDate(dates[0]) && cur <= end;
      week.push({ date: key, total: d ? d.total : 0, count: d ? d.count : 0, items: d ? d.items : [], level: d ? level(d.total) : 0, inRange });
      if (i === 0 && cur.getMonth() !== lastMonth) {
        months.push({ index: weeks.length, label: MONTH_SHORT[cur.getMonth()] });
        lastMonth = cur.getMonth();
      }
      cur.setDate(cur.getDate() + 1);
    }
    weeks.push(week);
  }
  return { weeks, months, max: totals[totals.length - 1] || 0 };
}

// Each debt, goal and card with its raw numbers next to computeVM()'s
// formatted strings (the arrays line up index by index).
export const zipRaw = (formatted, raw) => formatted.map((f, i) => ({ ...f, raw: raw[i] || {} }));
