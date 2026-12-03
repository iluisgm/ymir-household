/* Shared render logic for both Version A (vanilla) and Version B (React).
   Pure functions over a module-scoped `state`/`D` + the loaded data --
   ported directly from HTML/template.html so both versions stay in sync.
   setData()/state are the only mutable pieces; everything else is a pure
   function of them, called fresh on every React render. */
import { iconFor, clean } from './icons.js';

const use = (name, size, extra) => `<svg width="${size}" height="${size}" style="display:block;flex:none;${extra||''}"><use href="#i-${name}"></use></svg>`;

const nf0 = new Intl.NumberFormat('es-DO', { maximumFractionDigits: 0 });
const nf2 = new Intl.NumberFormat('es-DO', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const money = n => (n == null ? '—' : 'RD$' + nf0.format(Math.round(n)));
const money2 = n => (n == null ? '—' : 'RD$' + nf2.format(n));
const sym = c => (c === 'USD' ? 'US$' : 'RD$');
const moneyC = (n, c) => (n == null ? '—' : sym(c) + nf0.format(Math.round(n)));
const fdate = s => { if (!s) return '—'; const p = s.split('-'); return p[2] + '/' + p[1] + '/' + p[0].slice(2); };
const esc = s => String(s ?? '').replace(/[&<>"]/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[m]));
const daysUntilDay = (day, today = new Date()) => {
  if (day == null) return null;
  const now = today.getDate();
  const dim = new Date(today.getFullYear(), today.getMonth() + 1, 0).getDate();
  return day >= now ? day - now : dim - now + day;
};
// "2026-11-10" read as a local calendar day (new Date('2026-11-10') is UTC
// midnight, which in Santo Domingo is still the 9th).
const localDay = s => new Date(s + 'T12:00:00');
const daysFromToday = (s, today = new Date()) => {
  if (!s) return null;
  const t = new Date(today.getFullYear(), today.getMonth(), today.getDate(), 12);
  return Math.round((localDay(s) - t) / 86400000);
};
// The card's next payment date: the statement's while it is ahead (the
// ETL's nextDue is worked out the day the page is built, so it can go
// stale), else the next time the due day comes round.
const nextDueISO = (nextDue, dueDay, today = new Date()) => {
  if (nextDue && daysFromToday(nextDue, today) >= 0) return nextDue;
  if (dueDay == null) return null;
  const pad = n => String(n).padStart(2, '0');
  for (let k = 0; k < 2; k++) {
    const y = today.getFullYear(), mo = today.getMonth() + k;
    const dim = new Date(y, mo + 1, 0).getDate();
    const d = new Date(y, mo, Math.min(Math.round(dueDay), dim), 12);
    if (daysFromToday(d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()), today) >= 0)
      return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  }
  return null;
};
const MES_CORTO = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
const fdayMonth = s => { if (!s) return '—'; const d = localDay(s); return d.getDate() + ' ' + MES_CORTO[d.getMonth()]; };
const arc = (cx, cy, r0, r1, a0, a1) => {
  const p = (r, a) => [cx + r * Math.cos(a), cy + r * Math.sin(a)];
  const [x0,y0]=p(r1,a0), [x1,y1]=p(r1,a1), [x2,y2]=p(r0,a1), [x3,y3]=p(r0,a0);
  const big = a1 - a0 > Math.PI ? 1 : 0;
  return `M${x0.toFixed(2)} ${y0.toFixed(2)}A${r1} ${r1} 0 ${big} 1 ${x1.toFixed(2)} ${y1.toFixed(2)}L${x2.toFixed(2)} ${y2.toFixed(2)}A${r0} ${r0} 0 ${big} 0 ${x3.toFixed(2)} ${y3.toFixed(2)}Z`;
};
const dashFor = (p, r) => { const c = 2 * Math.PI * r; return (c * (p || 0)).toFixed(1) + ' ' + c.toFixed(1); };

const NAV = [['Resumen','sparkles','resumen'],['Mes','calendar','mes'],['Categorías','tag','categorias'],
  ['Deudas','landmark','deudas'],['Ahorros','piggy-bank','ahorros'],['Tarjetas','credit-card','tarjetas'],['Reportes','file-text','reportes']];
const BLOCK_DEFS = [['Gastos fijos','fixed','house',1],['Gastos variables','variable','shopping-bag',2],
  ['Abonos a ahorros','savings','piggy-bank',3],['Abonos a deudas','debtPayments','landmark',4]];
const CAT_SLOTS = ['a1','a2','a3','a4'];
// One colour per card, the same in its tile, the doughnut and the bars. The
// four accents first, then their deep tones (no new tokens).
const CARD_SLOTS = ['a1','a2','a3','a4','a1d','a3d','a4d','a2d'];
// A payment due this many days from today, or sooner, is highlighted.
const CARD_NEAR_DAYS = 5;

const TX_SORTERS = {
  'date-desc': (a, b) => (b.date || '').localeCompare(a.date || ''),
  'date-asc': (a, b) => (a.date || '').localeCompare(b.date || ''),
  'amount-desc': (a, b) => b.amount - a.amount,
  'amount-asc': (a, b) => a.amount - b.amount,
  'category-asc': (a, b) => clean(a.category).localeCompare(clean(b.category)),
  'category-desc': (a, b) => clean(b.category).localeCompare(clean(a.category)),
};
const TX_SORT_OPTIONS = [
  ['date-desc', 'Más reciente'], ['date-asc', 'Más antiguo'],
  ['amount-desc', 'Monto: mayor a menor'], ['amount-asc', 'Monto: menor a mayor'],
  ['category-asc', 'Categoría A-Z'], ['category-desc', 'Categoría Z-A'],
];
const CAT_SORTERS = {
  'total-desc': (a, b) => b.total - a.total,
  'total-asc': (a, b) => a.total - b.total,
  'count-desc': (a, b) => b.count - a.count,
  'count-asc': (a, b) => a.count - b.count,
  'name-asc': (a, b) => clean(a.category).localeCompare(clean(b.category)),
  'name-desc': (a, b) => clean(b.category).localeCompare(clean(a.category)),
};
const CAT_SORT_OPTIONS = [
  ['total-desc', 'Total: mayor a menor'], ['total-asc', 'Total: menor a mayor'],
  ['count-desc', 'Movimientos: más a menos'], ['count-asc', 'Movimientos: menos a más'],
  ['name-asc', 'Categoría A-Z'], ['name-desc', 'Categoría Z-A'],
];

/* =================================================================== state */
let D = null;
const state = {
  skin: 'editorial', theme: 'light', view: 'resumen', month: null,
  query: '', showAll: false, catScope: 'all', catQuery: '', checklistDone: {},
  txSort: 'date-desc', txCatFilter: '', catSort: 'total-desc',
};


/* ================================================================ view model */
function computeVM() {
  const m = D.months.find(x => x.code === state.month) || D.months[0];
  const t = m.totals;
  const S = D.summary;
  // Every bar row's value cell is sized by an invisible "ghost": the widest
  // actual and the widest budget any row shows in ANY month, digits written
  // as 0 (the widest digit). Every cell is then exactly as wide, so each bar
  // starts and ends at the same place in every card, and nothing moves when
  // the month changes. See amtCell().
  const zeros = s => s.replace(/\d/g, '0');
  const widest = list => list.reduce((a, s) => (s.length > a.length ? s : a), '');
  const barSource = D.months.flatMap(mm => BLOCK_DEFS.flatMap(([, key]) => mm[key].filter(x => x.actual || x.budget)));
  const ghostA = zeros(widest(barSource.map(r => money(r.actual))));
  const ghostB = zeros(widest(barSource.map(r => money(r.budget))));

  const blocks = BLOCK_DEFS.map(([title, key, icon, ai]) => {
    const fillV = `var(--a${ai})`, deepV = `var(--a${ai}d)`, chipV = `var(--a${ai}c)`;
    const rows = m[key].filter(x => x.actual || x.budget).map(r => {
      const max = Math.max(r.actual, r.budget, 1);
      const over = r.actual > r.budget + 0.01;
      return {
        name: clean(r.category), icon: iconFor(r.category), fillV, deepV, chipV,
        w: (r.actual / max * 100).toFixed(2) + '%', mark: (r.budget / max * 100).toFixed(2) + '%',
        amount: money(r.actual), budget: money(r.budget),
        amtColor: over ? deepV : 'var(--ink)', amtWeight: over ? '600' : '500',
        over, ghostA, ghostB,
      };
    });
    return { title, rows, icon, fillV, deepV, chipV, sub: rows.length + ' categorías', total: money(t[key].actual), budget: money(t[key].budget) };
  });

  const q = state.query.trim().toLowerCase();
  const txCatFilter = state.txCatFilter;
  const txSorter = TX_SORTERS[state.txSort] || TX_SORTERS['date-desc'];
  const allTx = m.transactions.slice()
    .filter(x => !q || x.category.toLowerCase().includes(q) || (x.concept || '').toLowerCase().includes(q))
    .filter(x => !txCatFilter || x.category === txCatFilter)
    .sort(txSorter);
  const shown = state.showAll ? allTx : allTx.slice(0, 8);
  const tx = shown.map(x => ({ category: clean(x.category), icon: iconFor(x.category), concept: x.concept || '—', date: fdate(x.date), amount: money2(x.amount) }));
  const txCategories = [...new Set(m.transactions.map(x => x.category))]
    .map(c => ({ raw: c, name: clean(c) })).sort((a, b) => a.name.localeCompare(b.name));

  const months = D.months.map(mm => ({ code: mm.code, name: mm.name, emoji: mm.emoji, on: mm.code === m.code, has: mm.transactions.length > 0 }));

  const stats = [
    ['wallet','Ingresos', money(t.income.actual), 'presupuesto ' + money(t.income.budget), 3],
    ['receipt','Gastado', money(t.spent), 'fijos, variables, deudas y ahorros', 1],
    ['scale','Balance', money(t.balance), t.balance < 0 ? 'gastaste más de lo que entró' : 'te sobró este ciclo', 2, t.balance < 0 ? 'var(--a1d)' : 'var(--a3d)'],
    ['notebook-pen','Transacciones', String(m.transactions.length), 'registradas en el ciclo', 2],
  ].map(([icon, label, value, detail, ai, tone]) => ({ icon, label, value, detail, bg: `var(--a${ai})`, tone: tone || 'var(--ink)' }));

  const catScope = state.catScope;
  const catScopeMonth = catScope !== 'all' ? D.months.find(x => x.code === catScope) : null;
  const rowsForScope = catScope === 'all' ? D.derived.categories : (() => {
    const agg = new Map();
    (catScopeMonth ? catScopeMonth.transactions : []).forEach(x => {
      const cur = agg.get(x.category) || { category: x.category, total: 0, count: 0 };
      cur.total += x.amount; cur.count += 1; agg.set(x.category, cur);
    });
    return [...agg.values()].sort((a, b) => b.total - a.total);
  })();
  const catQ = state.catQuery.trim().toLowerCase();
  const catSorter = CAT_SORTERS[state.catSort] || CAT_SORTERS['total-desc'];
  const catFiltered = rowsForScope.filter(c => !catQ || clean(c.category).toLowerCase().includes(catQ)).slice().sort(catSorter);
  const grand = rowsForScope.reduce((a, c) => a + c.total, 0) || 1;
  const top4 = rowsForScope.slice(0, 4);
  const otherTotal = rowsForScope.slice(4).reduce((a, c) => a + c.total, 0);
  const donutItems = top4.map((c, i) => ({ name: clean(c.category), value: c.total, fillV: `var(--${CAT_SLOTS[i]})` }));
  if (otherTotal > 0) donutItems.push({ name: 'Otras', value: otherTotal, fillV: 'var(--donut-rest,var(--muted))' });
  let ang = -Math.PI / 2;
  const catDonut = donutItems.map(d => {
    const sweep = d.value / grand * Math.PI * 2;
    const pad = sweep > 0.05 ? 0.02 : 0;
    const path = arc(110, 110, 62, 100, ang + pad, ang + sweep - pad);
    ang += sweep;
    return { name: d.name, fillV: d.fillV, path, pct: (d.value / grand * 100).toFixed(1) + '%' };
  });
  const rankMax = Math.max(...rowsForScope.slice(0, 8).map(c => c.total), 1);
  // Same for the ranking: the widest yearly total sizes every value cell
  // (a month's total can never be wider than the year's).
  const rankGhost = zeros(widest(D.derived.categories.map(c => money(c.total))));
  const catRanked = rowsForScope.slice(0, 8).map((c, i) => ({ name: clean(c.category), fillV: `var(--${CAT_SLOTS[i % 4]})`, w: (c.total / rankMax * 100).toFixed(1) + '%', amount: money(c.total), ghost: rankGhost }));
  const catTable = catFiltered.map(c => ({ name: clean(c.category), icon: iconFor(c.category), count: c.count, total: money(c.total), pct: (c.total / grand * 100).toFixed(1) + '%' }));

  const DS = D.debtSummary;
  const debtStats = [
    ['landmark','Total adeudado', money(DS.totalOwed), D.debts.length + ' préstamos activos', 2, 'var(--ink)'],
    ['circle-check','Pagado', money(DS.paid), 'de ' + money(DS.totalOwed) + ' en total', 3, 'var(--a3d)'],
    ['hourglass','Restante', money(DS.remaining), 'por pagar en total', 1, 'var(--a1d)'],
  ].map(([icon,label,value,detail,ai,tone]) => ({ icon, label, value, detail, bg:`var(--a${ai})`, tone }));
  const debts = D.debts.map((d, i) => {
    const ai = (i % 4) + 1;
    const fillV = `var(--a${ai})`;
    const schedMax = Math.max(...d.schedule.map(s => s.amount), 1);
    return {
      name: d.name, category: clean(d.category), fillV,
      pct: (d.progress * 100).toFixed(0) + '%', dashBig: dashFor(d.progress, 42), dashSmall: dashFor(d.progress, 37),
      principal: money(d.principal), paid: money(d.paid), remaining: money(d.remaining), monthly: money(d.monthlyPayment),
      rate: (d.annualRate * 100).toFixed(0) + '% anual', term: d.termMonths != null ? Math.round(d.termMonths) + ' meses' : '—',
      atRate: d.monthsAtCurrentRate != null ? d.monthsAtCurrentRate.toFixed(1) + ' meses a este ritmo' : '—',
      schedule: d.schedule.map(s => ({ h: Math.max(4, s.amount / schedMax * 100).toFixed(1) + '%' })),
    };
  });

  const SS = D.savingsSummary;
  const savingsStats = [
    ['piggy-bank','Total ahorrado', money(SS.totalSaved), D.savings.length + ' metas', 3, 'var(--a3d)'],
    ['target','Falta para las metas', money(SS.totalRemaining), 'sumando las metas con monto definido', 2, 'var(--ink)'],
  ].map(([icon,label,value,detail,ai,tone]) => ({ icon, label, value, detail, bg:`var(--a${ai})`, tone }));
  const goals = D.savings.map((g, i) => {
    const ai = (i % 4) + 1;
    const fillV = `var(--a${ai})`;
    const hasTarget = g.target != null;
    const schedMax = Math.max(...g.schedule.map(s => s.amount), 1);
    return {
      name: clean(g.name), category: clean(g.category), fillV, hasTarget,
      pct: hasTarget ? (g.progress * 100).toFixed(0) + '%' : '—',
      dashBig: dashFor(hasTarget ? g.progress : 0, 35), dashSmall: dashFor(hasTarget ? g.progress : 0, 31),
      saved: moneyC(g.saved, g.currency),
      goalLine: hasTarget ? 'meta ' + moneyC(g.target, g.currency) + ' · faltan ' + moneyC(g.remaining, g.currency) : 'sin meta definida en la hoja',
      schedule: g.schedule.map(s => ({ h: Math.max(4, s.amount / schedMax * 100).toFixed(1) + '%' })),
    };
  });

  /* Tarjetas. The workbook has one line per card and currency; a tile is one
     card, so lines are grouped by the card's label (2027 layout) or by bank
     and name (2026). In the 2027 layout a blank cell arrives as null and
     means "sin dato": never 0, and the ETL's own available/utilization are
     used as they are. The 2026 layout has no such fields, so they are worked
     out here, and only when the balance is known. */
  const cardsRaw = D.cards || [];
  const newLayout = cardsRaw.some(c => 'available' in c);
  const urgLabel = n => (n == null ? '—' : n === 0 ? 'hoy' : n === 1 ? 'mañana' : 'en ' + n + ' días');
  const isNear = n => n != null && n <= CARD_NEAR_DAYS;
  // Pastel's --a1 is a lavender; its warning colour is the rose.
  const nearTone = n => (n == null ? 'var(--muted)' : isNear(n) ? 'var(--rose-d,var(--a1d))' : 'var(--ink2)');
  const lineAvail = c => ('available' in c ? c.available : (c.balance != null && c.limit != null ? c.limit - c.balance : null));
  const lineUtil = c => ('utilization' in c ? c.utilization : (c.balance != null && c.limit ? c.balance / c.limit : null));
  const utilTone = (u, fillV) => (u == null ? 'var(--muted)' : u >= 0.9 ? 'var(--a1d)' : u >= 0.7 ? 'var(--a4d)' : fillV);
  const pctFmt = u => (u == null ? '—' : Math.round(u * 100) + '%');
  const groupMap = new Map();
  cardsRaw.forEach(c => {
    const k = c.label || ((c.bank || '') + ' ' + c.name);
    if (!groupMap.has(k)) groupMap.set(k, []);
    groupMap.get(k).push(c);
  });
  // Pesos first on every card, whatever the sheet's order (2026 lists Jetblue's dollars first).
  const cardGroups = [...groupMap.entries()].map(([key, sheetLines], gi) => {
    const lines = sheetLines.slice().sort((a, b) => (a.currency === 'USD') - (b.currency === 'USD'));
    const slot = CARD_SLOTS[gi % CARD_SLOTS.length];
    const fillV = `var(--${slot})`;
    const deepV = slot.endsWith('d') ? fillV : `var(--${slot}d)`;
    const chipV = slot.endsWith('d') ? 'var(--track)' : `var(--${slot}c)`;
    const first = lines[0];
    const toCut = daysUntilDay(first.cutDay);
    const dueISO = nextDueISO(first.nextDue, first.dueDay);
    const toDue = dueISO ? daysFromToday(dueISO) : null;
    const hasStatement = newLayout && lines.some(c => c.statementCut != null || c.statementBalance != null);
    const spendByMonth = first.spendByMonth || null;
    const spendYear = spendByMonth ? Object.values(spendByMonth).reduce((a, v) => a + (v || 0), 0) : null;
    // The statement's fields, one value per line that has it ("RD$17,472 · US$275").
    const stmtRow = (label, field, fmt) => {
      const vals = lines.filter(c => c[field] != null).map(c => fmt(c[field], c.currency));
      return vals.length ? { label, value: [...new Set(vals)].join(' · ') } : null;
    };
    const statement = hasStatement ? [
      stmtRow('Fecha límite de pago', 'statementDue', v => fdate(v)),
      stmtRow('Balance al corte', 'statementBalance', moneyC),
      stmtRow('Pago mínimo', 'minimum', moneyC),
      stmtRow('Pago para no generar intereses', 'noInterestPayment', moneyC),
      stmtRow('Cargos desde el corte', 'chargesSinceCut', moneyC),
      stmtRow('Pagos desde el corte', 'paymentsSinceCut', moneyC),
    ].filter(Boolean) : [];
    const note = lines.map(c => c.note).find(Boolean) || '';
    return {
      key, fillV, deepV, chipV, isExample: lines.some(c => !!c.isExample),
      title: first.last4 ? (first.bank ? first.bank + ' ' : '') + '···' + first.last4 : (first.label || first.name),
      sub: (first.last4 || first.label ? first.name : first.bank) || '',
      owner: first.owner || null,
      currencies: lines.map(c => sym(c.currency)).join(' · '),
      lines: lines.map(c => {
        const util = lineUtil(c);
        return {
          currency: c.currency || 'DOP', cur: sym(c.currency),
          limitN: c.limit, balanceN: c.balance, availableN: lineAvail(c), util,
          limit: moneyC(c.limit, c.currency), balance: moneyC(c.balance, c.currency), available: moneyC(lineAvail(c), c.currency),
          utilLabel: pctFmt(util), utilW: (Math.min(Math.max(util || 0, 0), 1) * 100).toFixed(1) + '%', utilTone: utilTone(util, 'var(--ink2)'),
          known: c.balance != null,
        };
      }),
      cutDay: first.cutDay != null ? Math.round(first.cutDay) : '—', cutLabel: urgLabel(toCut), cutTone: 'var(--ink2)',
      dueDay: first.dueDay != null ? Math.round(first.dueDay) : '—',
      dueDate: dueISO ? fdayMonth(dueISO) : '—', dueIn: toDue, dueLabel: urgLabel(toDue), dueTone: nearTone(toDue), dueNear: isNear(toDue),
      hasStatement, showStatement: newLayout, statement,
      statementTitle: hasStatement ? 'Estado de cuenta' + (first.statementCut ? ' · corte ' + fdate(first.statementCut) : '') : 'Sin estado de cuenta aún',
      note: hasStatement ? note : note.replace(/^Sin estado de cuenta a[uú]n\.?\s*/i, ''),
      spendByMonth, spendYear, spendYearFmt: spendYear == null ? null : money(spendYear),
    };
  });
  const cardColor = new Map(cardGroups.map(g => [g.key, g]));

  // Totals per currency, never RD$ and US$ added together. The balance and
  // the available add up only the lines that have one, and % de uso is that
  // balance over those same lines' limits.
  const cardCurrencies = [...new Set(cardsRaw.map(c => c.currency || 'DOP'))].sort((a, b) => (a === 'DOP' ? -1 : b === 'DOP' ? 1 : a.localeCompare(b)));
  const cardTotalsByCur = cardCurrencies.map(cur => {
    const ls = cardsRaw.filter(c => (c.currency || 'DOP') === cur);
    const known = ls.filter(c => c.balance != null);
    const limit = ls.reduce((a, c) => a + (c.limit || 0), 0);
    const balance = known.reduce((a, c) => a + c.balance, 0);
    const knownLimit = known.reduce((a, c) => a + (c.limit || 0), 0);
    const avail = ls.map(lineAvail).filter(v => v != null);
    const util = known.length && knownLimit ? balance / knownLimit : null;
    const missing = ls.length - known.length;
    const missingNote = missing ? (missing === 1 ? '1 tarjeta sin dato' : missing + ' tarjetas sin dato') : 'todas con dato';
    return {
      currency: cur, cur: sym(cur), title: cur === 'USD' ? 'En dólares (US$)' : 'En pesos (RD$)',
      limitN: limit, balanceN: known.length ? balance : null, availableN: avail.length ? avail.reduce((a, v) => a + v, 0) : null, util, missing,
      stats: [
        ['credit-card', 'Límite total', moneyC(limit, cur), ls.length + (ls.length === 1 ? ' línea' : ' líneas'), 2, 'var(--ink)'],
        ['receipt', 'Balance', known.length ? moneyC(balance, cur) : '—', missingNote, 1, 'var(--ink)'],
        ['wallet', 'Disponible', avail.length ? moneyC(avail.reduce((a, v) => a + v, 0), cur) : '—', missingNote, 3, 'var(--a3d)'],
        ['percent', '% de uso', pctFmt(util), known.length ? 'de las tarjetas con dato' : 'sin dato', 4, utilTone(util, 'var(--ink)')],
      ].map(([icon, label, value, detail, ai, tone]) => ({ icon, label, value, detail, bg: `var(--a${ai})`, tone })),
    };
  });

  // The balance split across cards, in pesos (as the workbook's doughnut).
  const donutFor = cur => {
    const items = cardGroups.map(g => {
      const ln = g.lines.find(l => l.currency === cur);
      return ln && ln.balanceN != null && ln.balanceN > 0 ? { key: g.key, name: g.title, value: ln.balanceN, fillV: g.fillV } : null;
    }).filter(Boolean);
    const tot = items.reduce((a, d) => a + d.value, 0);
    const unknown = cardGroups.filter(g => g.lines.some(l => l.currency === cur && l.balanceN == null)).map(g => g.title);
    let a0 = -Math.PI / 2;
    const slices = items.map(d => {
      const sweep = d.value / (tot || 1) * Math.PI * 2;
      const pad = sweep > 0.05 && items.length > 1 ? 0.02 : 0;
      const path = items.length === 1 ? arc(110, 110, 62, 100, -Math.PI / 2, Math.PI * 1.5 - 0.0001) : arc(110, 110, 62, 100, a0 + pad, a0 + sweep - pad);
      a0 += sweep;
      return { ...d, path, pct: (d.value / (tot || 1) * 100).toFixed(1) + '%', amount: moneyC(d.value, cur) };
    });
    return { currency: cur, cur: sym(cur), slices, total: tot, totalFmt: moneyC(tot, cur),
      title: cur === 'USD' ? 'Balance en dólares por tarjeta' : 'Balance en pesos por tarjeta',
      unknownNote: unknown.length ? 'Sin dato: ' + unknown.join(', ') : '' };
  };
  const cardDonuts = cardCurrencies.map(donutFor).filter(d => d.slices.length);

  // Spending per card per month, from the TARJETA column (2027 on).
  const spendSeries = cardGroups.filter(g => g.spendByMonth);
  const cardSpendKnown = spendSeries.length > 0;
  const spendMonths = D.months.map(mm => {
    const parts = spendSeries.map(g => ({ key: g.key, name: g.title, fillV: g.fillV, value: g.spendByMonth[mm.code] || 0 })).filter(p => p.value > 0);
    return { code: mm.code, name: mm.name, total: parts.reduce((a, p) => a + p.value, 0), parts };
  });
  const spendMax = Math.max(...spendMonths.map(x => x.total), 0);
  const cardSpend = {
    known: cardSpendKnown, hasAny: spendMax > 0,
    empty: !cardSpendKnown ? 'Este libro no guarda con qué tarjeta se pagó cada gasto.' : 'Todavía no hay gastos con tarjeta en ' + D.meta.year + '.',
    months: spendMonths.map(x => ({ ...x, totalFmt: money(x.total), h: spendMax ? (x.total / spendMax * 100).toFixed(1) + '%' : '0%',
      parts: x.parts.map(p => ({ ...p, h: (p.value / (x.total || 1) * 100).toFixed(2) + '%', amount: money(p.value) })) })),
    legend: spendSeries.filter(g => spendMonths.some(x => x.parts.some(p => p.key === g.key))).map(g => ({ name: g.title, fillV: g.fillV, total: money(g.spendYear) })),
  };

  // The month's spending per card (Mes), from each movement's `card`.
  const monthHasCards = m.transactions.some(x => x.card);
  const monthCardsAgg = new Map();
  if (monthHasCards) m.transactions.forEach(x => {
    const k = x.card || 'Sin indicar';
    monthCardsAgg.set(k, (monthCardsAgg.get(k) || 0) + x.amount);
  });
  const monthCardTotal = [...monthCardsAgg.values()].reduce((a, v) => a + v, 0) || 1;
  const monthCardMax = Math.max(...monthCardsAgg.values(), 1);
  const monthCards = monthHasCards ? [...monthCardsAgg.entries()].sort((a, b) => b[1] - a[1]).map(([k, v]) => {
    const g = cardColor.get(k);
    return { name: g ? g.title : k, value: v, fillV: g ? g.fillV : 'var(--donut-rest,var(--muted))', amount: money(v),
      pct: (v / monthCardTotal * 100).toFixed(0) + '%', w: (v / monthCardMax * 100).toFixed(1) + '%' };
  }) : null;

  const lineName = c => (c.label || c.name) + (cardsRaw.filter(x => (x.label || x.name) === (c.label || c.name)).length > 1 ? ' (' + sym(c.currency) + ')' : '');
  const interestOf = c => (c.balance != null && c.apr != null ? c.balance * c.apr / 12 : null);
  const planRows = cardsRaw.map(c => ({ name: lineName(c), balance: moneyC(c.balance, c.currency), minimum: moneyC(c.minimum, c.currency), interest: moneyC(interestOf(c), c.currency) }));
  const cardTotals = cardCurrencies.map(cur => {
    const ls = cardsRaw.filter(c => (c.currency || 'DOP') === cur);
    const sumKnown = f => { const v = ls.map(f).filter(x => x != null); return v.length ? v.reduce((a, x) => a + x, 0) : null; };
    return { name: 'Total ' + sym(cur), balance: moneyC(sumKnown(c => c.balance), cur), minimum: moneyC(sumKnown(c => c.minimum), cur), interest: moneyC(sumKnown(interestOf), cur) };
  });
  const hasExampleCards = cardsRaw.some(c => c.isExample);
  const cardsWithStatement = cardGroups.filter(g => g.hasStatement).length;
  const cardsKicker = cardGroups.length + (cardGroups.length === 1 ? ' tarjeta' : ' tarjetas') + (newLayout ? ' · ' + cardsWithStatement + ' con estado de cuenta' : '');

  const duesRaw = [
    ...D.debts.map(d => ({ icon: 'landmark', name: d.name, note: 'Cuota mensual · ' + clean(d.category), amount: d.monthlyPayment || 0, currency: 'DOP' })),
    ...cardsRaw.map(c => {
      const due = nextDueISO(c.nextDue, c.dueDay);
      return { icon: 'credit-card', name: lineName(c), note: 'Pago mínimo' + (due ? ' · vence el ' + fdayMonth(due) : c.dueDay != null ? ' · vence el día ' + Math.round(c.dueDay) : '') + (c.isExample ? ' · ejemplo' : ''), amount: c.minimum || 0, currency: c.currency || 'DOP' };
    }),
  ].filter(d => d.amount > 0);
  const dues = duesRaw.map((d, i) => ({ ...d, done: !!state.checklistDone[i], amountFmt: moneyC(d.amount, d.currency), i }));
  const dueCurs = [...new Set(duesRaw.map(d => d.currency))].sort((a, b) => (a === 'DOP' ? -1 : b === 'DOP' ? 1 : a.localeCompare(b)));
  const dueSum = (cur, onlyDone) => duesRaw.reduce((a, d, i) => a + (d.currency === cur && (!onlyDone || state.checklistDone[i]) ? d.amount : 0), 0);
  const dueJoin = f => dueCurs.map(cur => moneyC(f(cur), cur)).join(' · ') || money(0);
  const dueAll = dueJoin(cur => dueSum(cur, false));
  const duePaid = dueJoin(cur => dueSum(cur, true));
  const dueRemaining = dueJoin(cur => dueSum(cur, false) - dueSum(cur, true));
  const dueByCur = dueCurs.map(cur => ({ currency: cur, all: dueSum(cur, false), paid: dueSum(cur, true) }));
  const duePending = duesRaw.filter((d, i) => !state.checklistDone[i]).length;

  const monthAgg = [...m.transactions.reduce((agg, x) => { agg.set(x.category, (agg.get(x.category) || 0) + x.amount); return agg; }, new Map()).entries()].sort((a, b) => b[1] - a[1]);
  const reportRows = monthAgg.map(([cat, val]) => ({ name: clean(cat), icon: iconFor(cat), total: money2(val) }));
  const reportTiles = [
    ['Ingresos', t.income.actual], ['Gastos fijos', t.fixed.actual], ['Gastos variables', t.variable.actual],
    ['Abonos a deudas', t.debtPayments.actual], ['Abonos a ahorros', t.savings.actual], ['Balance', t.balance],
  ].map(([label, v]) => ({ label, value: money(v) }));

  const flowMax = Math.max(...S.months.map(x => Math.max(x.income, x.expenses)), 1);
  const flowBars = S.months.map(x => ({ mes: x.code, incH: (x.income / flowMax * 100).toFixed(1) + '%', expH: (x.expenses / flowMax * 100).toFixed(1) + '%' }));
  let run = 0;
  const cum = S.months.map(x => (run += x.income - x.expenses));
  const lo = Math.min(0, ...cum), hi = Math.max(0, ...cum);
  const cw = 560, ch = 200;
  const px = i => 6 + i * (cw - 12) / (cum.length - 1);
  const py = v => 8 + (hi - v) / ((hi - lo) || 1) * (ch - 16);
  const lineD = cum.map((v, i) => (i ? 'L' : 'M') + px(i).toFixed(1) + ' ' + py(v).toFixed(1)).join('');
  const areaD = lineD + `L${px(cum.length - 1).toFixed(1)} ${py(lo).toFixed(1)}L${px(0).toFixed(1)} ${py(lo).toFixed(1)}Z`;

  const destino = [
    { name: 'Gastos fijos', value: D.months.reduce((a, x) => a + (x.totals.fixed.actual || 0), 0), ai: 1 },
    { name: 'Gastos variables', value: D.months.reduce((a, x) => a + (x.totals.variable.actual || 0), 0), ai: 2 },
    { name: 'Abonos a deudas', value: S.debtActual, ai: 4 },
    { name: 'Abonos a ahorros', value: S.savingsActual, ai: 3 },
  ];
  const dTot = destino.reduce((a, d) => a + d.value, 0) || 1;
  let dAng = -Math.PI / 2;
  const destinoDonut = destino.map(d => {
    const sweep = d.value / dTot * Math.PI * 2;
    const pad = sweep > 0.05 ? 0.02 : 0;
    const path = arc(110, 110, 62, 100, dAng + pad, dAng + sweep - pad);
    dAng += sweep;
    return { name: d.name, fillV: `var(--a${d.ai})`, path, pct: (d.value / dTot * 100).toFixed(1) + '%' };
  });

  return {
    m, t, S,
    year: D.meta.year, yearRoman: roman(D.meta.year), monthRoman: roman(D.months.indexOf(m) + 1),
    annualBalance: money(S.annualBalance),
    annualNote: 'Ingresos de ' + money(S.totalIncome) + ' frente a ' + money(S.totalExpenses) + ' entre gastos, abonos a deudas y ahorros.',
    resumenStats: [
      ['wallet','Ingresos', money(S.totalIncome), D.derived.transactions.length + ' transacciones', 3],
      ['receipt','Gastos totales', money(S.totalExpenses), 'incluye deudas y ahorros', 1],
      ['landmark','Abonado a deudas', money(S.debtActual), 'de ' + money(S.debtBudgeted) + ' presupuestado', 2],
      ['piggy-bank','Ahorrado', money(S.savingsActual), 'de ' + money(S.savingsBudgeted) + ' presupuestado', 4],
    ].map(([icon,label,value,detail,ai]) => ({ icon, label, value, detail, bg:`var(--a${ai})`, tone:'var(--ink)' })),
    flowBars, areaD, lineD, cw, ch, destinoDonut, debtRings: debts,
    debtStats, debts, savingsStats, goals,
    cardGroups, cardTotalsByCur, cardDonuts, cardSpend, cardsKicker, cardsNewLayout: newLayout, monthCards,
    cardTotals, planRows, hasExampleCards, dues, dueAll, duePaid, dueRemaining, dueByCur, duePending, dueCount: duesRaw.length,
    reportRows, reportTiles, reportMonthName: m.name,
    catSub: rowsForScope.length + ' categorías · ' + money(grand) + (catScope === 'all' ? ' en todo el año' : ' en ' + (catScopeMonth ? catScopeMonth.name : m.name)),
    catScope, catQuery: state.catQuery, catDonut, catRanked, catTable,
    cycleLabel: 'Ciclo de ' + m.name, heroEyebrow: m.name + ' ' + D.meta.year + ' · ' + m.transactions.length + ' movimientos',
    eyebrow: 'Ciclo financiero · ' + m.transactions.length + ' movimientos', monthName: m.name + ' ' + D.meta.year,
    quote: m.quote, balance: money(t.balance), balanceNote: t.balance < 0 ? 'gastaste más de lo que entró' : 'te sobró este ciclo',
    months, stats, hasOrphan: m.orphanTotal > 0,
    orphanTitle: money(m.orphanTotal) + ' quedó fuera del presupuesto de ' + m.name,
    orphanBody: 'Estas transacciones existen en tu lista pero su categoría no aparece en Gastos Fijos ni Variables, así que el SUMIF de la hoja no las suma: ' + m.orphanCategories.map(o => clean(o.category) + ' (' + money(o.amount) + ')').join(' · ') + '.',
    blocks, txSub: shown.length + ' de ' + allTx.length + ' movimientos de ' + m.name, tx, txCategories,
    toggleLabel: state.showAll ? 'Ver menos' : 'Ver las ' + allTx.length + ' transacciones',
    footer: 'Generado desde ' + D.meta.source + ' · ' + D.derived.transactions.length + ' transacciones · ' + D.months.length + ' meses · moneda ' + D.meta.currency,
  };
}

/* ============================================================== shared bits */
const isPastel = () => state.skin === 'pastel';
const isMilan = () => state.skin === 'milan';
// Roman numerals, for Rossonero's decorations (2026 -> MMXXVI).
const roman = n => [[1000,'M'],[900,'CM'],[500,'D'],[400,'CD'],[100,'C'],[90,'XC'],[50,'L'],[40,'XL'],[10,'X'],[9,'IX'],[5,'V'],[4,'IV'],[1,'I']]
  .reduce((s, [v, r]) => { while (n >= v) { s += r; n -= v; } return s; }, '');
// Pastel sets headings and figures in Prata. The other skins set headings
// in --f-head (Editorial: Bodoni Moda, Rossonero: Cinzel), figures in Bodoni.
const fontHead = () => isPastel() ? "'Prata',serif" : "var(--f-head,'Bodoni Moda',serif)";
const fontNum = () => isPastel() ? "'Prata',serif" : "'Bodoni Moda',serif";
const scallop = color => `<div style="height:14px;background:radial-gradient(circle 14px at 14px 0, ${color} 99%, transparent 100%) 0 0/28px 14px repeat-x"></div>`;

/* ---- Rossonero */
// Rossonero's wordmark.
const MILAN_BRAND = 'Rossonero';
// A plain striped shield with a gold rim: an emblem, not the club's crest.
const MI_SHIELD = 'M0 0h28v17c0 8.2-5.8 13-14 17C5.8 30 0 25.2 0 17z';
const milanShield = () => `<svg width="28" height="34" viewBox="-1 -1 30 36" aria-hidden="true" style="display:block;flex:none">
    <defs><clipPath id="pf-mi-shield"><path d="${MI_SHIELD}"/></clipPath></defs>
    <g clip-path="url(#pf-mi-shield)"><rect width="28" height="34" fill="#0B0B0C"/>${[0, 8, 16, 24].map(x => `<rect x="${x}" width="4" height="34" fill="var(--mi-stripe)"/>`).join('')}</g>
    <path d="${MI_SHIELD}" fill="none" stroke="var(--mi-gold)" stroke-width="1.2"/>
  </svg>`;
// Red and black stripes, like the jersey. `extra` sizes or places it.
const milanRibbon = (h = 6, extra = '') => `<div aria-hidden="true" style="height:${h}px;${extra}background:repeating-linear-gradient(90deg,var(--mi-stripe) 0 14px,var(--mi-nero) 14px 28px)"></div>`;
// The gold hairline that leads an eyebrow label.
const milanDash = `<span style="width:28px;height:1px;background:var(--mi-gold);flex:none"></span>`;
// Red hatching: the part of a bar that went over its budget.
const MI_HATCH = 'repeating-linear-gradient(-45deg,var(--a1) 0 2px,transparent 2px 5px)';

// The Mes month strip: twelve equal cells, the chosen month in red, months
// with no movements yet in --muted. The left padding repeats the tracking
// that follows the last letter, so the name stays centred.
const milanMonthStrip = vm => `<div class="pf-mimonths">${vm.months.map(m => `<button data-month="${m.code}" style="font:inherit;cursor:pointer;border:0;padding:13px 0 12px .22em;background:${m.on ? 'var(--a1)' : 'var(--card)'};color:${m.on ? '#FFFFFF' : m.has ? 'var(--ink)' : 'var(--muted)'};font-size:11px;font-weight:${m.on ? 600 : 500};letter-spacing:.22em;text-transform:uppercase">${esc(m.name.slice(0, 3))}</button>`).join('')}</div>`;

// The Mes hero: the quote in Bodoni italic, the cycle's balance in big Bodoni
// figures, the month as a Roman numeral watermark, the ribbon below.
const milanHero = vm => `<div class="pf-hero pf-hero--split pf-mihero" style="position:relative;overflow:hidden;background:var(--mi-hero);color:var(--mi-hero-ink);border-radius:var(--r-card) var(--r-card) 0 0;padding:44px 48px 40px;display:grid;grid-template-columns:1.5fr 1fr;gap:48px;align-items:end">
    <div class="pf-miwm" aria-hidden="true" style="position:absolute;right:28px;top:-30px;font-family:'Cinzel',serif;font-size:200px;font-weight:600;line-height:1;opacity:.06;pointer-events:none">${vm.monthRoman}</div>
    <div style="position:relative">
      <div class="pf-eyebrow" style="font-size:10.5px;letter-spacing:.3em;text-transform:uppercase;color:var(--mi-hero-sub);display:flex;align-items:center;gap:12px">${milanDash}${esc(vm.heroEyebrow)}</div>
      <div class="pf-heroquote" style="font-family:'Bodoni Moda',serif;font-style:italic;font-size:30px;line-height:1.35;margin-top:16px;max-width:30ch">${esc(vm.quote || '')}</div>
    </div>
    <div class="pf-heroside" style="position:relative;text-align:right">
      <div class="pf-eyebrow" style="font-size:10.5px;letter-spacing:.3em;text-transform:uppercase;color:var(--mi-hero-sub)">Balance del ciclo</div>
      <div class="pf-heronum" style="font-family:'Bodoni Moda',serif;font-size:clamp(38px,4.8vw,58px);font-weight:600;line-height:1.05;letter-spacing:-.01em;margin-top:8px;font-variant-numeric:tabular-nums;color:${vm.t.balance < 0 ? 'var(--mi-hero-neg)' : 'var(--mi-hero-pos)'}">${vm.balance}</div>
      <div style="font-size:12.5px;color:var(--mi-hero-sub);margin-top:6px">${esc(vm.balanceNote)}</div>
    </div>
  </div>${milanRibbon()}`;

// The Resumen hero, same language, with the year as the watermark.
const milanHeroResumen = vm => `<div class="pf-hero" style="position:relative;overflow:hidden;background:var(--mi-hero);color:var(--mi-hero-ink);border-radius:var(--r-card) var(--r-card) 0 0;padding:46px 48px 40px">
    <div class="pf-miwm" aria-hidden="true" style="position:absolute;right:28px;bottom:-44px;font-family:'Cinzel',serif;font-size:170px;font-weight:600;line-height:1;opacity:.06;pointer-events:none;white-space:nowrap">${vm.yearRoman}</div>
    <div class="pf-eyebrow" style="position:relative;font-size:10.5px;letter-spacing:.3em;text-transform:uppercase;color:var(--mi-hero-sub);display:flex;align-items:center;gap:12px">${milanDash}Balance anual ${vm.year}</div>
    <div class="pf-heronum" style="position:relative;font-family:'Bodoni Moda',serif;font-size:clamp(40px,6vw,64px);font-weight:600;line-height:1.05;letter-spacing:-.01em;margin-top:10px;font-variant-numeric:tabular-nums;color:${vm.S.annualBalance < 0 ? 'var(--mi-hero-neg)' : 'var(--mi-hero-pos)'}">${vm.annualBalance}</div>
    <div style="position:relative;font-size:13px;color:var(--mi-hero-sub);margin-top:8px;max-width:60ch">${esc(vm.annualNote)}</div>
  </div>${milanRibbon()}`;

// A Mes card: a rule in the block's colour on top, the title in Roman
// capitals, the total in Bodoni, a hairline, the rows, a legend.
const milanBlock = b => `<div style="background:var(--card);border:1px solid var(--line);border-top:3px solid ${b.fillV};border-radius:var(--r-card)">
    <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:6px 14px;padding:16px 20px 14px;border-bottom:1px solid var(--line)">
      <div style="display:flex;align-items:center;gap:10px;font-family:'Cinzel',serif;font-size:14px;font-weight:600;letter-spacing:.12em;text-transform:uppercase;white-space:nowrap">${use(b.icon, 15, `color:${b.deepV}`)}${esc(b.title)}</div>
      <div style="white-space:nowrap"><span style="font-family:'Bodoni Moda',serif;font-size:21px;font-weight:600;font-variant-numeric:tabular-nums">${b.total}</span><span style="font-size:11px;color:var(--muted)"> de ${b.budget}</span></div>
    </div>
    <div style="padding:2px 20px 16px">${b.rows.map(barRow).join('')}
      <div style="display:flex;flex-wrap:wrap;gap:8px 18px;margin-top:12px;font-size:10.5px;letter-spacing:.14em;text-transform:uppercase;color:var(--muted)">
        <span style="display:flex;align-items:center;gap:7px"><span style="width:14px;height:5px;background:${b.fillV}"></span>Real</span>
        <span style="display:flex;align-items:center;gap:7px"><span style="width:2px;height:12px;background:var(--ink)"></span>Presupuestado</span>
        ${b.rows.some(r => r.over) ? `<span style="display:flex;align-items:center;gap:7px"><span style="width:14px;height:5px;background:${MI_HATCH}"></span>Exceso</span>` : ''}
      </div>
    </div>
  </div>`;

// A bar row: square, 6px tall, the budget line in ink. Over budget, the block
// colour fills up to the budget line and the excess is red hatching (all of
// it when there is no budget), and the value turns red.
function milanBarRow(r) {
  const fill = r.over
    ? `<div style="position:absolute;top:0;bottom:0;left:0;width:${r.mark};background:${r.fillV}"></div><div style="position:absolute;top:0;bottom:0;left:${r.mark};right:0;background:${MI_HATCH}"></div>`
    : `<div style="position:absolute;top:0;bottom:0;left:0;width:${r.w};background:${r.fillV}"></div>`;
  return `<div class="pf-barrow pf-barrow--ed" style="display:grid;grid-template-columns:26px minmax(90px,1.1fr) minmax(60px,1fr) max-content;gap:12px;align-items:center;padding:10px 0;border-bottom:1px solid var(--line)">
    <span style="width:26px;height:26px;display:grid;place-items:center;color:${r.deepV}">${use(r.icon, 15)}</span>
    <div style="font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(r.name)}</div>
    <div style="position:relative;height:6px;background:var(--track)">${fill}
      <div style="position:absolute;top:-4px;bottom:-4px;width:2px;background:var(--ink);transform:translateX(-50%);left:${r.mark}"></div>
    </div>
    ${amtCell({ ...r, amtColor: r.over ? 'var(--a1d)' : 'var(--ink)' }, 'font-size:12px;letter-spacing:.02em')}
  </div>`;
}

function statTile(s, first) {
  if (isPastel()) {
    // A solid var(--aN) card with hardcoded near-black text reads fine in
    // light mode -- var(--aN) is pale there -- but dark mode's var(--aN) is
    // a medium-bright swatch, so fixed dark text loses contrast. The chip
    // variant (var(--aNc), a low-opacity wash already used for icon chips
    // elsewhere) mostly resolves to var(--card) with a tint in dark mode,
    // so var(--ink)/var(--ink2)/var(--muted) -- already calibrated against
    // --card in both themes -- stay legible instead.
    const bgc = s.bg.slice(0, -1) + 'c)';
    return `<div class="pf-stat" style="border-radius:20px;padding:16px 17px;background:${bgc};border:1px solid var(--line);min-width:0;overflow:hidden">
      <div class="pf-eyebrow" style="font-size:10px;letter-spacing:.18em;text-transform:uppercase;color:var(--muted);display:flex;align-items:center;gap:7px">${use(s.icon,14)}${esc(s.label)}</div>
      <div class="pf-statv" style="font-family:'Prata',serif;font-size:clamp(19px,1.85vw,25px);line-height:1.25;margin-top:8px;font-variant-numeric:tabular-nums;white-space:nowrap;color:${s.tone}">${s.value}</div>
      <div style="font-size:11.5px;color:var(--ink2);margin-top:3px;line-height:1.45">${esc(s.detail)}</div>
    </div>`;
  }
  return `<div class="pf-stat pf-stat--ed" style="padding:0 20px;min-width:0;border-left:1px solid ${first ? 'transparent' : 'var(--line)'}">
    <div class="pf-eyebrow" style="font-size:10px;letter-spacing:.2em;text-transform:uppercase;color:var(--muted);display:flex;align-items:center;gap:7px">${use(s.icon,13)}${esc(s.label)}</div>
    <div class="pf-statv" style="font-family:'Bodoni Moda',serif;font-size:clamp(22px,2.4vw,30px);font-weight:600;letter-spacing:-.02em;line-height:1.2;margin-top:8px;font-variant-numeric:tabular-nums;white-space:nowrap;color:${s.tone}">${s.value}</div>
    <div style="font-size:12px;color:var(--ink2);margin-top:2px">${esc(s.detail)}</div>
  </div>`;
}
const statGrid = (list, cols) => `<div class="pf-stats" style="display:grid;grid-template-columns:repeat(${cols},minmax(0,1fr));${isPastel() ? 'gap:14px' : ''}">${list.map((s,i) => statTile(s, i===0)).join('')}</div>`;

// A bar row's value cell. The label and an invisible ghost of the widest
// label (see computeVM) share one grid cell, so every cell is exactly as wide
// as the ghost and every bar lines up. `cell` and `budget` carry each skin's
// type sizes.
const amtCell = (r, cell, budget = '') => `<div class="pf-amt" style="display:grid;justify-items:end;text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums;${cell}">
      <span style="grid-area:1/1;color:${r.amtColor};font-weight:${r.amtWeight}">${r.amount}<span style="color:var(--muted);font-weight:400;${budget}"> / ${r.budget}</span></span>
      <span aria-hidden="true" style="grid-area:1/1;visibility:hidden;font-weight:600">${r.ghostA}<span style="font-weight:400;${budget}"> / ${r.ghostB}</span></span>
    </div>`;

function barRow(r) {
  if (isPastel()) {
    return `<div class="pf-barrow" style="display:grid;grid-template-columns:minmax(72px,1fr) minmax(48px,.9fr) max-content;gap:10px;align-items:center;padding:8px 0">
      <div style="display:flex;align-items:center;gap:9px;min-width:0">${use(r.icon,14,`color:${r.deepV}`)}<span style="font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(r.name)}</span></div>
      <div style="position:relative;height:10px;border-radius:999px;background:var(--track)">
        <div style="position:absolute;top:0;bottom:0;left:0;border-radius:999px;background:${r.fillV};width:${r.w}"></div>
        <div style="position:absolute;top:-3px;bottom:-3px;width:2px;border-radius:2px;background:${r.deepV};opacity:.85;transform:translateX(-50%);left:${r.mark}"></div>
      </div>
      ${amtCell(r, 'font-size:11.5px', 'font-size:10.5px')}
    </div>`;
  }
  if (isMilan()) return milanBarRow(r);
  return `<div class="pf-barrow pf-barrow--ed" style="display:grid;grid-template-columns:26px minmax(90px,1.1fr) minmax(60px,1fr) max-content;gap:12px;align-items:center;padding:9px 0;border-bottom:1px solid var(--line)">
    <span style="width:26px;height:26px;border-radius:50%;display:grid;place-items:center;background:${r.chipV};color:${r.deepV}">${use(r.icon,14)}</span>
    <div style="font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(r.name)}</div>
    <div style="position:relative;height:9px;border-radius:999px;background:var(--track)">
      <div style="position:absolute;top:0;bottom:0;left:0;border-radius:999px;background:${r.fillV};width:${r.w}"></div>
      <div style="position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--ink);opacity:.75;border-radius:2px;transform:translateX(-50%);left:${r.mark}"></div>
    </div>
    ${amtCell(r, 'font-size:12px')}
  </div>`;
}

function donutSVG(items, size) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 220 220">${items.map(d => `<path d="${d.path}" fill="${d.fillV}"></path>`).join('')}</svg>`;
}
const donutLegend = items => `<div style="display:flex;flex-direction:column;gap:8px;margin-top:16px;width:100%">${items.map(d => `<div style="display:flex;justify-content:space-between;font-size:12.5px"><span style="display:flex;align-items:center;gap:8px"><span style="width:10px;height:10px;border-radius:3px;background:${d.fillV};flex:none"></span>${esc(d.name)}</span><span style="color:var(--ink2)">${d.pct}</span></div>`).join('')}</div>`;

function ringSVG(pct01, dashArray, colorV, size, sw) {
  const r = (size - sw * 2) / 2;
  return `<svg width="${size}" height="${size}" style="transform:rotate(-90deg)">
    <circle cx="${size/2}" cy="${size/2}" r="${r}" fill="none" stroke="var(--track)" stroke-width="${sw}"></circle>
    <circle cx="${size/2}" cy="${size/2}" r="${r}" fill="none" stroke="${colorV}" stroke-width="${sw}" stroke-linecap="round" stroke-dasharray="${dashArray}"></circle>
  </svg>`;
}
const cardOpen = () => isPastel() ? `background:var(--card);border:1px solid var(--line);border-radius:24px;padding:22px 24px` : `background:var(--card);border:1px solid var(--line);border-radius:var(--r-card,14px);padding:24px`;
const heading = (text, sub) => isPastel()
  ? `<h1 class="pf-h1" style="font-family:'Prata',serif;font-size:50px;font-weight:400;line-height:1.05;margin:0 0 22px;letter-spacing:-.015em">${esc(text)}</h1>`
  : `<div class="pf-h1" style="font-family:var(--f-head,'Bodoni Moda',serif);font-size:38px;font-weight:600;letter-spacing:var(--ls-head,-.015em);margin-bottom:22px">${esc(text)}</div>`;

/* ---------------------------------------------------------------- Resumen */
function viewResumen(vm) {
  const p = isPastel();
  const mi = isMilan();
  const heroBg = p ? 'var(--rose)' : 'var(--hero)';
  const heroInk = p ? '#302A33' : 'var(--hero-ink)';
  const hero = mi ? milanHeroResumen(vm) : `<div class="pf-hero" style="background:${heroBg};border-radius:${p?'24px 24px 0 0':'14px 14px 0 0'};padding:${p?'30px 32px':'42px 44px 34px'};color:${heroInk}">
      <div class="pf-eyebrow" style="font-size:10.5px;letter-spacing:.22em;text-transform:uppercase;opacity:${p?'.7':'.85'}">Balance anual ${vm.year}</div>
      <div class="pf-heronum" style="font-family:${fontNum()};font-size:clamp(${p?'34px,5.4vw,50px':'38px,6vw,58px'});${p?'line-height:1.05':'font-weight:600;letter-spacing:-.02em'};margin-top:8px">${vm.annualBalance}</div>
      <div style="font-size:${p?'12.5px':'13px'};opacity:${p?'.75':'.9'};margin-top:6px;max-width:60ch">${esc(vm.annualNote)}</div>
    </div>${scallop(heroBg)}`;
  const chartCard = (title, sub, body) => `<div style="${cardOpen()}">
      <div style="font-family:${fontHead()};font-size:${p?'17px':'18px'};${p?'':'font-weight:600'};margin-bottom:4px">${esc(title)}</div>
      <div style="font-size:11.5px;color:var(--muted);margin-bottom:16px">${esc(sub)}</div>${body}</div>`;
  const flow = chartCard('Ingresos vs. gastos', 'Cada barra es un ciclo financiero', `
    <div class="pf-flow" style="display:flex;align-items:flex-end;gap:2px;height:${p?150:170}px;border-bottom:1px solid var(--line)">
      ${vm.flowBars.map(f => `<div style="flex:1;display:flex;justify-content:center;gap:2px;align-items:flex-end;height:100%">
        <div style="width:${p?8:9}px;border-radius:2px 2px 0 0;background:var(--a3);height:${f.incH}"></div>
        <div style="width:${p?8:9}px;border-radius:2px 2px 0 0;background:${p?'var(--rose)':'var(--a1)'};height:${f.expH}"></div>
      </div>`).join('')}</div>
    ${p ? '' : `<div style="display:flex;margin-top:6px">${vm.flowBars.map(f => `<div style="flex:1;text-align:center;font-size:10px;color:var(--muted)">${f.mes}</div>`).join('')}</div>`}
    <div style="display:flex;gap:${p?14:16}px;margin-top:${p?10:12}px;font-size:${p?11:11.5}px;color:var(--ink2)">
      <span style="display:flex;align-items:center;gap:6px"><span style="width:${p?9:10}px;height:${p?9:10}px;border-radius:3px;background:var(--a3)"></span>Ingresos</span>
      <span style="display:flex;align-items:center;gap:6px"><span style="width:${p?9:10}px;height:${p?9:10}px;border-radius:3px;background:${p?'var(--rose)':'var(--a1)'}"></span>Gastos</span>
    </div>`);
  const accum = chartCard('Balance acumulado', 'Ingresos menos gastos, mes a mes', `
    <svg viewBox="0 0 ${vm.cw} ${vm.ch}" preserveAspectRatio="none" style="width:100%;height:${p?160:190}px;display:block">
      <path d="${vm.areaD}" fill="var(--a2c)"></path><path d="${vm.lineD}" fill="none" stroke="var(--a2d)" stroke-width="2"></path>
    </svg>`);
  const destino = chartCard('A dónde va el dinero', 'Distribución anual por destino', `
    <div style="display:flex;justify-content:center">${donutSVG(vm.destinoDonut, p?170:190)}</div>${donutLegend(vm.destinoDonut)}`);
  const debtCard = chartCard('Progreso de deudas', 'Ver detalle en la pestaña Deudas', `
    <div style="display:flex;gap:${p?14:16}px;justify-content:space-around;flex-wrap:wrap">
      ${vm.debtRings.map(d => `<div style="text-align:center">
        <div style="display:grid;place-items:center;position:relative">${ringSVG(0, d.dashSmall, d.fillV, p?86:84, p?6:7)}
          <div style="position:absolute;text-align:center"><b style="font-family:${fontNum()};font-size:${p?12:13}px">${d.pct}</b></div>
        </div>
        <div style="font-size:${p?10.5:11}px;color:var(--muted);margin-top:6px">${esc(d.name)}</div>
      </div>`).join('')}</div>`);
  const body = `${hero}
    <div style="height:${p?18:28}px"></div>
    ${statGrid(vm.resumenStats, 4)}
    <div style="height:${p?16:30}px"></div>
    <div class="pf-grid2" style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:${p?14:24}px">${flow}${accum}${destino}${debtCard}</div>`;
  // Pastel's shell wraps every view in <main max-width:1240px>, so it returns
  // bare content -- same shape as viewMes's `if (p)` branch. Editorial has no
  // container at all: renderEditorial drops renderView() straight into the
  // page, so each view must bring its own <section>. Every other view does.
  // Resumen didn't, which is why it alone stretched edge-to-edge in Editorial.
  if (p) return body;
  return `<section class="pf-sec" style="max-width:1180px;margin:26px auto 0;padding:0 24px">${body}</section>`;
}

/* ------------------------------------------------------------------- Mes */
function viewMes(vm) {
  const p = isPastel();
  const mi = isMilan();
  const monthPills = mi ? milanMonthStrip(vm) : p
    ? `<div class="pf-months pf-months--pastel">${vm.months.map(m => `<button data-month="${m.code}" style="font:inherit;cursor:pointer;box-sizing:border-box;white-space:nowrap;text-align:center;font-size:12px;padding:6px 10px;border-radius:999px;border:1px solid ${m.on?'var(--ink)':'var(--line)'};background:${m.on?'var(--ink)':'var(--card)'};color:${m.on?'var(--paper)':'var(--ink2)'};font-weight:${m.on?'600':'400'}">${m.name.slice(0,3)}</button>`).join('')}</div>`
    : `<div class="pf-months">${vm.months.map(m => `<button data-month="${m.code}" style="font:inherit;cursor:pointer;box-sizing:border-box;white-space:nowrap;text-align:center;font-size:10.5px;letter-spacing:.16em;text-transform:uppercase;padding:8px 10px;border-radius:999px;border:1px solid ${m.on?'var(--a2)':'var(--line)'};background:${m.on?'var(--a2)':'var(--card)'};color:${m.on?'var(--hero-ink)':'var(--ink2)'}">${m.emoji} ${esc(m.name)}</button>`).join('')}</div>`;

  const heroBg = p ? 'var(--rose)' : 'var(--hero)';
  const heroInk = p ? '#302A33' : 'var(--hero-ink)';
  const hero = mi ? milanHero(vm) : p
    ? `<div class="pf-hero" style="background:${heroBg};border-radius:24px 24px 0 0;padding:26px 32px 22px;display:flex;gap:20px;align-items:flex-start">
        ${use('quote',22,`color:var(--ink);opacity:.55;margin-top:6px`)}
        <div style="font-family:'Prata',serif;font-size:23px;line-height:1.45;letter-spacing:-.005em;color:#302A33">${esc(vm.quote||'')}</div>
      </div>${scallop(heroBg)}`
    : `<div class="pf-hero pf-hero--split" style="background:${heroBg};border-radius:14px 14px 0 0;padding:42px 44px 34px;color:${heroInk};display:grid;grid-template-columns:1.5fr 1fr;gap:44px;align-items:end">
        <div><div class="pf-eyebrow" style="font-size:10.5px;letter-spacing:.22em;text-transform:uppercase;opacity:.85">${esc(vm.heroEyebrow)}</div>
          <div class="pf-heroquote" style="font-family:'Yellowtail',cursive;font-size:34px;line-height:1.35;margin-top:14px;max-width:30ch">${esc(vm.quote||'')}</div></div>
        <div class="pf-heroside" style="text-align:right"><div class="pf-eyebrow" style="font-size:10.5px;letter-spacing:.22em;text-transform:uppercase;opacity:.85">Balance del ciclo</div>
          <div class="pf-heronum" style="font-family:'Bodoni Moda',serif;font-size:54px;line-height:1.05;font-weight:600;letter-spacing:-.02em;margin-top:6px">${vm.balance}</div>
          <div style="font-size:12.5px;opacity:.9;margin-top:4px">${esc(vm.balanceNote)}</div></div>
      </div>${scallop(heroBg)}`;

  const topRow = p
    ? `<div style="display:flex;justify-content:space-between;align-items:flex-end;gap:24px;flex-wrap:wrap">
        <div><div class="pf-eyebrow" style="font-size:10.5px;letter-spacing:.22em;text-transform:uppercase;color:var(--muted)">${esc(vm.eyebrow)}</div>
          <h1 class="pf-h1" style="font-family:'Prata',serif;font-size:50px;font-weight:400;line-height:1.05;margin:8px 0 0;letter-spacing:-.015em">${esc(vm.monthName)}</h1></div>
        ${monthPills}</div>`
    : '';

  const orphan = vm.hasOrphan ? (p
    ? `<div style="margin-top:18px;display:flex;gap:13px;align-items:flex-start;padding:16px 20px;border-radius:18px;background:var(--card);border:1px solid var(--a2)">
        ${use('search',17,'color:var(--a2d);margin-top:3px')}<div><div style="font-size:13.5px;font-weight:600">${esc(vm.orphanTitle)}</div><div style="font-size:12.5px;color:var(--ink2);margin-top:3px">${esc(vm.orphanBody)}</div></div></div>`
    : `<div style="display:flex;gap:14px;align-items:flex-start;padding:16px 18px;border-radius:var(--r-box,6px);background:var(--warn-bg,rgba(227,178,60,.16));border:1px solid var(--warn-line,rgba(227,178,60,.5));margin-top:30px">
        ${use('search',17,'color:var(--warn-ink,var(--a4d));margin-top:2px')}<div><div style="font-size:13px;font-weight:600;letter-spacing:.01em">${esc(vm.orphanTitle)}</div><div style="font-size:12.5px;color:var(--ink2);margin-top:3px">${esc(vm.orphanBody)}</div></div></div>`
  ) : '';

  const blockCard = b => mi ? milanBlock(b) : p
    ? `<div style="background:var(--card);border:1px solid var(--line);border-radius:24px;padding:22px 24px">
        <div style="display:flex;align-items:center;gap:11px">
          <span style="width:32px;height:32px;border-radius:11px;display:grid;place-items:center;flex:none;background:${b.chipV};color:${b.deepV}">${use(b.icon,16)}</span>
          <div style="font-family:'Prata',serif;font-size:17px;line-height:1.25">${esc(b.title)}</div>
        </div>
        <div style="display:flex;justify-content:space-between;align-items:baseline;gap:12px;margin-top:12px;padding-bottom:12px;border-bottom:1px solid var(--line)">
          <div class="pf-blocksub" style="font-size:11.5px;color:var(--muted);white-space:nowrap">${esc(b.sub)}</div>
          <div style="white-space:nowrap;flex:none"><span style="font-family:'Prata',serif;font-size:18px;font-variant-numeric:tabular-nums">${b.total}</span><span style="font-size:11px;color:var(--muted)"> de ${b.budget}</span></div>
        </div>
        <div style="margin-top:8px">${b.rows.map(barRow).join('')}</div>
      </div>`
    : `<div>
        <div style="background:${b.fillV};color:var(--hero-ink);border-radius:10px 10px 0 0;padding:12px 18px;display:flex;justify-content:space-between;align-items:center;gap:14px">
          <div class="pf-eyebrow" style="font-size:11px;letter-spacing:.18em;text-transform:uppercase;display:flex;align-items:center;gap:9px">${use(b.icon,14)}${esc(b.title)}</div>
          <div style="font-family:'Bodoni Moda',serif;font-size:15px;font-weight:600;font-variant-numeric:tabular-nums;white-space:nowrap">${b.total}<span style="font-family:'Libre Franklin',sans-serif;font-size:11px;font-weight:400;opacity:.8"> de ${b.budget}</span></div>
        </div>
        <div style="border:1px solid var(--line);border-top:0;border-radius:0 0 10px 10px;background:var(--card);padding:6px 18px 16px">
          ${b.rows.map(barRow).join('')}
          <div style="display:flex;gap:18px;margin-top:12px;font-size:11px;color:var(--muted);letter-spacing:.04em">
            <span style="display:flex;align-items:center;gap:6px"><span style="width:14px;height:6px;border-radius:999px;background:${b.fillV}"></span>Real</span>
            <span style="display:flex;align-items:center;gap:6px"><span style="width:2px;height:12px;background:var(--ink);opacity:.75"></span>Presupuestado</span>
          </div>
        </div>
      </div>`;

  const txRow = x => p
    ? `<div class="pf-txrow" style="display:grid;grid-template-columns:34px minmax(0,1.1fr) minmax(0,1.3fr) max-content max-content;gap:14px;align-items:center;padding:11px 0;border-top:1px solid var(--line)">
        <span style="width:34px;height:34px;border-radius:12px;display:grid;place-items:center;background:var(--rose-c);color:var(--rose-d)">${use(x.icon,16)}</span>
        <div style="font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(x.category)}</div>
        <div style="font-size:12.5px;color:var(--ink2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(x.concept)}</div>
        <div style="font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums">${x.date}</div>
        <div style="font-family:'Prata',serif;font-size:15px;font-variant-numeric:tabular-nums;text-align:right">${x.amount}</div>
      </div>`
    : `<tr>
        <td style="padding:10px 10px 10px 0;border-top:1px solid var(--line);font-size:13px"><span style="display:flex;align-items:center;gap:9px">${use(x.icon,14,'color:var(--a1d)')}${esc(x.category)}</span></td>
        <td style="padding:10px;border-top:1px solid var(--line);font-size:13px;color:var(--ink2)">${esc(x.concept)}</td>
        <td style="padding:10px;border-top:1px solid var(--line);font-size:12.5px;color:var(--muted);font-variant-numeric:tabular-nums">${x.date}</td>
        <td style="padding:10px 0 10px 10px;border-top:1px solid var(--line);text-align:right;font-family:'Bodoni Moda',serif;font-size:15px;font-variant-numeric:tabular-nums">${x.amount}</td>
      </tr>`;

  const searchBox = `<label style="display:flex;align-items:center;gap:${p?9:8}px;border:1px solid var(--line);border-radius:var(--r-pill,999px);padding:${p?'8px 15px':'7px 14px'};background:${p?'var(--paper)':'var(--card)'}">
      ${use('search',13,'color:var(--muted)')}<input id="pf-query" type="search" value="${esc(state.query)}" placeholder="Buscar concepto…" style="border:0;outline:none;background:none;font:inherit;font-size:12.5px;color:var(--ink);width:${p?160:150}px" /></label>`;
  const selectStyle = `font:inherit;cursor:pointer;border:1px solid var(--line);border-radius:var(--r-pill,999px);padding:${p?'8px 14px':'7px 12px'};background:${p?'var(--paper)':'var(--card)'};color:var(--ink);font-size:12.5px`;
  const catFilterSelect = `<select id="pf-catfilter" style="${selectStyle}">
      <option value="">Todas las categorías</option>${vm.txCategories.map(c => `<option value="${esc(c.raw)}"${state.txCatFilter===c.raw?' selected':''}>${esc(c.name)}</option>`).join('')}
    </select>`;
  const txSortSelect = `<select id="pf-sort" style="${selectStyle}">${TX_SORT_OPTIONS.map(([v,l]) => `<option value="${v}"${state.txSort===v?' selected':''}>${esc(l)}</option>`).join('')}</select>`;
  const controls = `<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">${searchBox}${catFilterSelect}${txSortSelect}</div>`;

  const txSection = p
    ? `<div style="background:var(--card);border:1px solid var(--line);border-radius:24px;padding:24px 26px;margin-top:20px">
        <div style="display:flex;justify-content:space-between;align-items:flex-end;gap:20px;flex-wrap:wrap">
          <div><div style="font-family:'Prata',serif;font-size:22px;line-height:1.25;white-space:nowrap">Movimientos</div><div style="font-size:12px;color:var(--muted)">${esc(vm.txSub)}</div></div>${controls}
        </div>
        <div style="margin-top:14px">${vm.tx.map(txRow).join('')}</div>
        <div style="margin-top:18px"><button id="pf-toggle-all" style="font:inherit;cursor:pointer;width:100%;padding:12px;border-radius:14px;border:1px solid var(--line);background:var(--paper);color:var(--ink);font-size:12.5px;display:flex;align-items:center;justify-content:center;gap:9px">${esc(vm.toggleLabel)}${use('chevron-down',14)}</button></div>
      </div>`
    : `<section class="pf-sec" style="max-width:1180px;margin:44px auto 0;padding:0 24px">
        <div style="display:flex;justify-content:space-between;align-items:flex-end;gap:20px;flex-wrap:wrap;padding-bottom:12px;border-bottom:1px solid var(--line)">
          <div style="flex:0 0 auto"><div class="pf-h1 pf-h1--sm" style="font-family:var(--f-head,'Bodoni Moda',serif);font-size:30px;font-weight:600;letter-spacing:var(--ls-head,-.01em);white-space:nowrap;line-height:1.25">Diario del ciclo</div><div style="font-size:12.5px;color:var(--ink2);margin-top:2px">${esc(vm.txSub)}</div></div>${controls}
        </div>
        <table class="pf-txtable" style="border-collapse:collapse;width:100%;margin-top:4px">
          <thead><tr>
            <th class="pf-eyebrow" style="text-align:left;font-size:10px;letter-spacing:.18em;text-transform:uppercase;color:var(--muted);font-weight:600;padding:12px 10px 10px 0">Categoría</th>
            <th class="pf-eyebrow" style="text-align:left;font-size:10px;letter-spacing:.18em;text-transform:uppercase;color:var(--muted);font-weight:600;padding:12px 10px 10px">Concepto</th>
            <th class="pf-eyebrow" style="text-align:left;font-size:10px;letter-spacing:.18em;text-transform:uppercase;color:var(--muted);font-weight:600;padding:12px 10px 10px">Fecha</th>
            <th class="pf-eyebrow" style="text-align:right;font-size:10px;letter-spacing:.18em;text-transform:uppercase;color:var(--muted);font-weight:600;padding:12px 0 10px 10px">Monto</th>
          </tr></thead>
          <tbody>${vm.tx.map(txRow).join('')}</tbody>
        </table>
        <div style="text-align:center;margin-top:20px"><button id="pf-toggle-all" style="font:inherit;cursor:pointer;font-size:10.5px;letter-spacing:.18em;text-transform:uppercase;padding:11px 24px;border-radius:var(--r-pill,999px);border:1px solid var(--ink);background:none;color:var(--ink);display:inline-flex;align-items:center;gap:9px">${esc(vm.toggleLabel)}${use('chevron-down',13)}</button></div>
      </section>`;

  const blocksGrid = `<div class="pf-grid2 pf-blocks" style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:${p?16:30}px;margin-top:${p?20:0}px">${vm.blocks.map(blockCard).join('')}</div>`;

  // The month's spending per card. Only for a workbook that records the card
  // of each movement (2027 on), and only when this month has one.
  const byCard = vm.monthCards ? `<div style="${cardOpen()};margin-top:${p?16:0}px">
      <div style="display:flex;justify-content:space-between;align-items:baseline;gap:6px 14px;flex-wrap:wrap;margin-bottom:8px">
        <div style="display:flex;align-items:center;gap:9px;font-family:${fontHead()};font-size:${p?17:18}px;${p?'':'font-weight:600;letter-spacing:var(--ls-head,normal)'}">${use('credit-card',16,'color:var(--ink2)')}Por tarjeta</div>
        <div style="font-size:11.5px;color:var(--muted)">Lo gastado en ${esc(vm.m.name)} con cada tarjeta</div>
      </div>
      ${vm.monthCards.map(r => `<div class="pf-cardrow" style="display:grid;grid-template-columns:minmax(90px,1fr) minmax(0,1.6fr) 118px;gap:12px;align-items:center;padding:8px 0">
        <div style="display:flex;align-items:center;gap:8px;min-width:0;font-size:13px"><span style="width:10px;height:10px;border-radius:3px;background:${r.fillV};flex:none"></span><span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(r.name)}</span></div>
        <div style="position:relative;height:9px;border-radius:var(--r-bar,999px);background:var(--track)"><div style="position:absolute;top:0;bottom:0;left:0;border-radius:var(--r-bar,999px);background:${r.fillV};width:${r.w}"></div></div>
        <div style="text-align:right;font-size:12px;white-space:nowrap;font-variant-numeric:tabular-nums;color:var(--ink2)">${r.amount} <span style="color:var(--muted)">· ${r.pct}</span></div>
      </div>`).join('')}
    </div>` : '';

  if (p) {
    return `${topRow}<div style="margin-top:26px">${hero}</div><div style="height:18px"></div>${statGrid(vm.stats,4)}${orphan}${blocksGrid}${byCard}${txSection}`;
  }
  return `<section class="pf-sec" style="max-width:1180px;margin:26px auto 0;padding:0 24px">${hero}</section>
    <section class="pf-sec" style="max-width:1180px;margin:30px auto 0;padding:0 24px">${monthPills}</section>
    <section class="pf-sec" style="max-width:1180px;margin:34px auto 0;padding:0 24px">${statGrid(vm.stats,4)}</section>
    <section class="pf-sec" style="max-width:1180px;margin:30px auto 0;padding:0 24px">${orphan}</section>
    <section class="pf-sec" style="max-width:1180px;margin:38px auto 0;padding:0 24px">${blocksGrid}</section>
    ${byCard ? `<section class="pf-sec" style="max-width:1180px;margin:30px auto 0;padding:0 24px">${byCard}</section>` : ''}
    ${txSection}`;
}

/* ------------------------------------------------------------- Categorías */
function viewCategorias(vm) {
  const p = isPastel();
  const scopeBtns = `<div style="display:flex;gap:${p?6:7}px;align-items:center">
    <button data-catscope="all" style="font:inherit;cursor:pointer;font-size:${p?12:11}px;${p?'':'letter-spacing:.08em;text-transform:uppercase;'}padding:${p?'6px 13px':'9px 16px'};border-radius:var(--r-pill,999px);border:1px solid ${vm.catScope==='all'?'var(--ink)':'var(--line)'};background:${vm.catScope==='all'?'var(--ink)':'var(--card)'};color:${vm.catScope==='all'?'var(--paper)':'var(--ink2)'};font-weight:${vm.catScope==='all'?'600':'400'}">Todo el año</button>
    <select id="pf-catscope-month" style="font:inherit;cursor:pointer;font-size:${p?12:11}px;${p?'':'letter-spacing:.08em;text-transform:uppercase;'}padding:${p?'6px 13px':'9px 16px'};border-radius:var(--r-pill,999px);border:1px solid ${vm.catScope!=='all'?'var(--ink)':'var(--line)'};background:${vm.catScope!=='all'?'var(--ink)':'var(--card)'};color:${vm.catScope!=='all'?'var(--paper)':'var(--ink2)'};font-weight:${vm.catScope!=='all'?'600':'400'}">
      <option value=""${vm.catScope==='all'?' selected':''} disabled>Elegir mes…</option>
      ${vm.months.map(m => `<option value="${m.code}"${vm.catScope===m.code?' selected':''}>${esc(m.name)}</option>`).join('')}
    </select>
  </div>`;
  const header = p
    ? `<div style="display:flex;justify-content:space-between;align-items:flex-end;gap:24px;flex-wrap:wrap">
        <div><div class="pf-eyebrow" style="font-size:10.5px;letter-spacing:.22em;text-transform:uppercase;color:var(--muted)">${esc(vm.catSub)}</div><h1 class="pf-h1" style="font-family:'Prata',serif;font-size:50px;font-weight:400;line-height:1.05;margin:8px 0 0;letter-spacing:-.015em">Categorías</h1></div>${scopeBtns}
      </div>`
    : `<div style="display:flex;justify-content:space-between;align-items:flex-end;gap:20px;flex-wrap:wrap">
        <div><div class="pf-h1" style="font-family:var(--f-head,'Bodoni Moda',serif);font-size:38px;font-weight:600;letter-spacing:var(--ls-head,-.015em)">Categorías</div><div style="font-size:12.5px;color:var(--ink2);margin-top:4px">${esc(vm.catSub)}</div></div>${scopeBtns}
      </div>`;
  const rank = `<div style="${cardOpen()}">
      <div style="font-family:${fontHead()};font-size:${p?17:0};${p?'margin-bottom:14px':'font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:var(--muted);margin-bottom:14px;font-family:inherit'}">${p?'Ranking de categorías':'Ranking de categorías'}</div>
      ${vm.catRanked.map(r => `<div class="pf-rankrow" style="display:grid;grid-template-columns:minmax(90px,1.2fr) minmax(0,1fr) max-content;gap:12px;align-items:center;padding:8px 0">
        <div style="font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(r.name)}</div>
        <div style="position:relative;height:9px;border-radius:var(--r-bar,999px);background:var(--track)"><div style="position:absolute;top:0;bottom:0;left:0;border-radius:var(--r-bar,999px);background:${r.fillV};width:${r.w}"></div></div>
        <div class="pf-amt" style="display:grid;justify-items:end;font-size:12px;white-space:nowrap;font-variant-numeric:tabular-nums;color:var(--ink2)"><span style="grid-area:1/1">${r.amount}</span><span aria-hidden="true" style="grid-area:1/1;visibility:hidden">${r.ghost}</span></div>
      </div>`).join('')}
    </div>`;
  const donutCard = `<div style="${cardOpen()};display:flex;flex-direction:column;align-items:center">
      ${donutSVG(vm.catDonut, p?190:200)}${donutLegend(vm.catDonut)}</div>`;
  const searchBox = `<label style="display:flex;align-items:center;gap:${p?9:8}px;border:1px solid var(--line);border-radius:var(--r-pill,999px);padding:${p?'8px 15px':'7px 14px'};background:${p?'var(--paper)':'var(--card)'}">${use('search',13,'color:var(--muted)')}<input id="pf-catquery" type="search" value="${esc(state.catQuery)}" placeholder="Buscar categoría…" style="border:0;outline:none;background:none;font:inherit;font-size:12.5px;color:var(--ink);width:${p?160:150}px" /></label>`;
  const catSortSelect = `<select id="pf-catsort" style="font:inherit;cursor:pointer;border:1px solid var(--line);border-radius:var(--r-pill,999px);padding:${p?'8px 14px':'7px 12px'};background:${p?'var(--paper)':'var(--card)'};color:var(--ink);font-size:12.5px">${CAT_SORT_OPTIONS.map(([v,l]) => `<option value="${v}"${state.catSort===v?' selected':''}>${esc(l)}</option>`).join('')}</select>`;
  const controls = `<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">${searchBox}${catSortSelect}</div>`;
  const tableRow = c => p
    ? `<div class="pf-catrow" style="display:grid;grid-template-columns:34px minmax(0,1.3fr) max-content max-content;gap:14px;align-items:center;padding:11px 0;border-top:1px solid var(--line)">
        <span style="width:34px;height:34px;border-radius:12px;display:grid;place-items:center;background:var(--rose-c);color:var(--rose-d)">${use(c.icon,16)}</span>
        <div style="font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(c.name)}<span style="color:var(--muted);font-size:12px"> · ${c.count} mov.</span></div>
        <div style="font-family:'Prata',serif;font-size:15px;font-variant-numeric:tabular-nums;text-align:right">${c.total}</div>
        <div style="font-size:12px;color:var(--muted);text-align:right;font-variant-numeric:tabular-nums">${c.pct}</div>
      </div>`
    : `<tr>
        <td style="padding:10px 10px 10px 0;border-top:1px solid var(--line);font-size:13px"><span style="display:flex;align-items:center;gap:9px">${use(c.icon,14,'color:var(--a1d)')}${esc(c.name)}</span></td>
        <td style="padding:10px;border-top:1px solid var(--line);text-align:right;font-size:12.5px;color:var(--ink2);font-variant-numeric:tabular-nums">${c.count}</td>
        <td style="padding:10px;border-top:1px solid var(--line);text-align:right;font-family:'Bodoni Moda',serif;font-size:14px;font-variant-numeric:tabular-nums">${c.total}</td>
        <td style="padding:10px 0 10px 10px;border-top:1px solid var(--line);text-align:right;font-size:12.5px;color:var(--muted);font-variant-numeric:tabular-nums">${c.pct}</td>
      </tr>`;
  const tableSection = p
    ? `<div style="${cardOpen()};margin-top:16px">
        <div style="display:flex;justify-content:space-between;align-items:flex-end;gap:20px;flex-wrap:wrap"><div style="font-family:'Prata',serif;font-size:22px">Todas las categorías</div>${controls}</div>
        <div style="margin-top:14px">${vm.catTable.map(tableRow).join('')}</div>
      </div>`
    : `<div style="display:flex;justify-content:space-between;align-items:flex-end;gap:20px;flex-wrap:wrap;padding-bottom:12px;border-bottom:1px solid var(--line)"><div style="font-family:var(--f-head,'Bodoni Moda',serif);font-size:22px;font-weight:600;letter-spacing:var(--ls-head,normal)">Todas las categorías</div>${controls}</div>
      <table class="pf-txtable" style="border-collapse:collapse;width:100%;margin-top:4px">
        <thead><tr>
          <th class="pf-eyebrow" style="text-align:left;font-size:10px;letter-spacing:.18em;text-transform:uppercase;color:var(--muted);font-weight:600;padding:12px 10px 10px 0">Categoría</th>
          <th class="pf-eyebrow" style="text-align:right;font-size:10px;letter-spacing:.18em;text-transform:uppercase;color:var(--muted);font-weight:600;padding:12px 10px">Movimientos</th>
          <th class="pf-eyebrow" style="text-align:right;font-size:10px;letter-spacing:.18em;text-transform:uppercase;color:var(--muted);font-weight:600;padding:12px 10px">Total</th>
          <th class="pf-eyebrow" style="text-align:right;font-size:10px;letter-spacing:.18em;text-transform:uppercase;color:var(--muted);font-weight:600;padding:12px 0 10px 10px">% del total</th>
        </tr></thead><tbody>${vm.catTable.map(tableRow).join('')}</tbody>
      </table>`;
  if (p) return `${header}<div class="pf-split" style="display:grid;grid-template-columns:1fr 1.3fr;gap:16px;margin-top:26px">${donutCard}${rank}</div>${tableSection}`;
  return `<section class="pf-sec" style="max-width:1180px;margin:34px auto 0;padding:0 24px">${header}</section>
    <section class="pf-sec pf-split" style="max-width:1180px;margin:24px auto 0;padding:0 24px;display:grid;grid-template-columns:1fr 1.3fr;gap:30px">${donutCard}${rank}</section>
    <section class="pf-sec" style="max-width:1180px;margin:34px auto 0;padding:0 24px">${tableSection}</section>`;
}

/* ----------------------------------------------------------------- Deudas */
function viewDeudas(vm) {
  const p = isPastel();
  const cards = vm.debts.map(d => p
    ? `<div style="background:var(--card);border:1px solid var(--line);border-radius:24px;padding:22px 24px;display:grid;grid-template-columns:90px 1fr 1.4fr;gap:24px;align-items:center" class="pf-debt">
        <div style="display:grid;place-items:center;position:relative">${ringSVG(0,d.dashSmall,d.fillV,84,7)}<div style="position:absolute;text-align:center"><b style="display:block;font-family:'Prata',serif;font-size:17px">${d.pct}</b></div></div>
        <div><div style="font-family:'Prata',serif;font-size:18px">${esc(d.name)}</div><div style="font-size:11.5px;color:var(--muted);margin-top:2px">${esc(d.category)} · ${d.rate}</div>
          <div style="display:grid;grid-template-columns:auto 1fr;gap:4px 14px;margin-top:12px;font-size:12px">
            <span style="color:var(--muted)">Original</span><span style="text-align:right;font-variant-numeric:tabular-nums">${d.principal}</span>
            <span style="color:var(--muted)">Restante</span><span style="text-align:right;font-variant-numeric:tabular-nums;font-weight:600">${d.remaining}</span>
            <span style="color:var(--muted)">Cuota</span><span style="text-align:right;font-variant-numeric:tabular-nums">${d.monthly}</span>
          </div></div>
        <div><div style="font-size:10.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin-bottom:8px">Abonos por mes</div>
          <div style="display:flex;align-items:flex-end;gap:4px;height:52px">${d.schedule.map(sd => `<div style="flex:1;height:${sd.h};background:${d.fillV};border-radius:3px 3px 0 0;opacity:.85"></div>`).join('')}</div>
          <div style="font-size:11px;color:var(--muted);margin-top:9px">${d.atRate}</div></div>
      </div>`
    : `<div style="background:var(--card);border:1px solid var(--line);border-radius:var(--r-card,14px);padding:24px 26px;display:grid;grid-template-columns:100px 1fr 1.4fr;gap:28px;align-items:center" class="pf-debt">
        <div style="display:grid;place-items:center;position:relative">${ringSVG(0,d.dashBig,d.fillV,94,8)}<div style="position:absolute;text-align:center"><b style="display:block;font-family:'Bodoni Moda',serif;font-size:19px">${d.pct}</b></div></div>
        <div><div style="font-family:var(--f-head,'Bodoni Moda',serif);font-size:20px;font-weight:600;letter-spacing:var(--ls-head,normal)">${esc(d.name)}</div><div style="font-size:12px;color:var(--muted);margin-top:2px">${esc(d.category)} · ${d.rate}</div>
          <div style="display:grid;grid-template-columns:auto 1fr;gap:4px 14px;margin-top:14px;font-size:12.5px">
            <span style="color:var(--muted)">Original</span><span style="text-align:right;font-variant-numeric:tabular-nums">${d.principal}</span>
            <span style="color:var(--muted)">Pagado</span><span style="text-align:right;font-variant-numeric:tabular-nums">${d.paid}</span>
            <span style="color:var(--muted)">Restante</span><span style="text-align:right;font-variant-numeric:tabular-nums;font-weight:600">${d.remaining}</span>
            <span style="color:var(--muted)">Cuota</span><span style="text-align:right;font-variant-numeric:tabular-nums">${d.monthly}</span>
          </div></div>
        <div><div style="font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);margin-bottom:8px">Abonos por mes</div>
          <div style="display:flex;align-items:flex-end;gap:4px;height:60px">${d.schedule.map(sd => `<div style="flex:1;height:${sd.h};background:${d.fillV};border-radius:3px 3px 0 0;opacity:.85"></div>`).join('')}</div>
          <div style="font-size:11.5px;color:var(--muted);margin-top:10px">${d.atRate}</div></div>
      </div>`).join(p?'':'');
  const list = `<div style="display:flex;flex-direction:column;gap:${p?14:18}px;${p?'':'margin-top:30px'}">${cards}</div>`;
  if (p) return `${heading('Deudas')}${statGrid(vm.debtStats,3)}<div style="margin-top:16px">${list}</div>`;
  return `<section class="pf-sec" style="max-width:1180px;margin:34px auto 0;padding:0 24px">${heading('Deudas')}${statGrid(vm.debtStats,3)}</section>
    <section class="pf-sec" style="max-width:1180px;margin:0 auto;padding:0 24px">${list}</section>`;
}

/* ---------------------------------------------------------------- Ahorros */
function viewAhorros(vm) {
  const p = isPastel();
  const goalCard = g => p
    ? `<div style="background:var(--card);border:1px solid var(--line);border-radius:24px;padding:22px 24px">
        <div style="display:flex;gap:18px;align-items:center">
          <div style="display:grid;place-items:center;position:relative;flex:none">${ringSVG(0,g.dashSmall,g.fillV,72,6)}<div style="position:absolute;text-align:center"><b style="display:block;font-family:'Prata',serif;font-size:14px">${g.pct}</b></div></div>
          <div style="min-width:0"><div style="font-family:'Prata',serif;font-size:17px">${esc(g.name)}</div><div style="font-family:'Prata',serif;font-size:20px;margin-top:6px;font-variant-numeric:tabular-nums">${g.saved}</div><div style="font-size:11.5px;color:var(--muted);margin-top:2px">${esc(g.goalLine)}</div></div>
        </div>
        <div style="display:flex;align-items:flex-end;gap:3px;height:30px;margin-top:14px">${g.schedule.map(sd => `<div style="flex:1;height:${sd.h};background:${g.fillV};border-radius:2px 2px 0 0;opacity:.85"></div>`).join('')}</div>
      </div>`
    : `<div style="background:var(--card);border:1px solid var(--line);border-radius:var(--r-card,14px);padding:22px 24px">
        <div style="display:flex;gap:20px;align-items:center">
          <div style="display:grid;place-items:center;position:relative;flex:none">${ringSVG(0,g.dashBig,g.fillV,80,7)}<div style="position:absolute;text-align:center"><b style="display:block;font-family:'Bodoni Moda',serif;font-size:15px">${g.pct}</b></div></div>
          <div style="min-width:0"><div style="font-family:var(--f-head,'Bodoni Moda',serif);font-size:19px;font-weight:600;letter-spacing:var(--ls-head,normal)">${esc(g.name)}</div><div style="font-size:12px;color:var(--muted);margin-top:2px">${esc(g.category)}</div>
            <div style="font-family:'Bodoni Moda',serif;font-size:22px;font-weight:600;margin-top:8px;font-variant-numeric:tabular-nums">${g.saved}</div><div style="font-size:12px;color:var(--ink2);margin-top:2px">${esc(g.goalLine)}</div></div>
        </div>
        <div style="display:flex;align-items:flex-end;gap:3px;height:34px;margin-top:16px">${g.schedule.map(sd => `<div style="flex:1;height:${sd.h};background:${g.fillV};border-radius:2px 2px 0 0;opacity:.85"></div>`).join('')}</div>
      </div>`;
  const grid = `<div class="pf-grid2" style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:${p?14:18}px;${p?'':'margin-top:30px'}">${vm.goals.map(goalCard).join('')}</div>`;
  if (p) return `${heading('Ahorros')}${statGrid(vm.savingsStats,2)}<div style="margin-top:16px">${grid}</div>`;
  return `<section class="pf-sec" style="max-width:1180px;margin:34px auto 0;padding:0 24px">${heading('Ahorros')}${statGrid(vm.savingsStats,2)}</section>
    <section class="pf-sec" style="max-width:1180px;margin:0 auto;padding:0 24px">${grid}</section>`;
}

/* --------------------------------------------------------------- Tarjetas */
function viewTarjetas(vm) {
  const p = isPastel();
  const warn = vm.hasExampleCards ? (p
    ? `<div style="display:flex;gap:13px;align-items:flex-start;padding:16px 20px;border-radius:18px;background:var(--card);border:1px solid var(--a2);margin-bottom:20px">${use('triangle-alert',17,'color:var(--a2d);margin-top:2px')}<div style="font-size:12.5px;color:var(--ink2)">Estos son datos de ejemplo. Sustitúyelos por tus tarjetas reales en la hoja <b>Tarjetas</b> del Excel.</div></div>`
    : `<div style="display:flex;gap:14px;align-items:flex-start;padding:16px 18px;border-radius:var(--r-box,6px);background:var(--warn-bg,rgba(227,178,60,.16));border:1px solid var(--warn-line,rgba(227,178,60,.5));margin-bottom:24px">${use('triangle-alert',17,'color:var(--warn-ink,var(--a4d));margin-top:2px')}<div style="font-size:12.5px;color:var(--ink2)">Estos son datos de ejemplo. Sustitúyelos por tus tarjetas reales en la hoja <b>Tarjetas</b> del Excel.</div></div>`
  ) : '';
  const eyebrow = 'font-size:10px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted)';
  const inner = p ? '14px' : 'var(--r-inner,10px)';
  const titleFont = `font-family:${fontHead()};${p ? '' : 'font-weight:600;letter-spacing:var(--ls-head,normal);'}`;
  const kicker = `<div style="font-size:12.5px;color:var(--ink2);margin:-14px 0 4px">${esc(vm.cardsKicker)}</div>`;

  // Totals, one row of four per currency.
  const totals = vm.cardTotalsByCur.map(t => `<div style="margin-top:${p?16:20}px">
      <div class="pf-eyebrow" style="${eyebrow};margin-bottom:10px">${esc(t.title)}</div>${statGrid(t.stats, 4)}</div>`).join('');

  // The doughnut(s): balance per card, one per currency, with an emoji legend.
  const donutBlock = d => `<div style="flex:1 1 220px;min-width:0;display:flex;flex-direction:column;align-items:center">
      ${vm.cardDonuts.length > 1 ? `<div class="pf-eyebrow" style="${eyebrow};margin-bottom:10px">${esc(d.title)}</div>` : ''}
      <div style="position:relative;display:grid;place-items:center">${donutSVG(d.slices, p?176:186)}
        <div style="position:absolute;text-align:center"><div style="${eyebrow}">Total</div><div style="font-family:${fontNum()};font-size:${p?16:17}px;${p?'':'font-weight:600'};font-variant-numeric:tabular-nums;margin-top:2px">${d.totalFmt}</div></div></div>
      <div style="display:flex;flex-direction:column;gap:8px;margin-top:16px;width:100%">${d.slices.map(s => `<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;font-size:12.5px">
          <span style="display:flex;align-items:center;gap:8px;min-width:0"><span style="width:10px;height:10px;border-radius:3px;background:${s.fillV};flex:none"></span><span aria-hidden="true">💳</span><span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(s.name)}</span></span>
          <span style="color:var(--ink2);white-space:nowrap;font-variant-numeric:tabular-nums">${s.amount} · ${s.pct}</span></div>`).join('')}</div>
      ${d.unknownNote ? `<div style="font-size:11.5px;color:var(--muted);margin-top:12px;width:100%">${esc(d.unknownNote)}</div>` : ''}
    </div>`;
  const chartCard = (title, sub, body) => `<div style="${cardOpen()};min-width:0">
      <div style="${titleFont}font-size:${p?17:18}px;margin-bottom:4px">${esc(title)}</div>
      <div style="font-size:11.5px;color:var(--muted);margin-bottom:16px">${esc(sub)}</div>${body}</div>`;
  const emptyBox = (icon, text) => `<div style="display:flex;gap:12px;align-items:center;padding:18px;border:1px dashed var(--line);border-radius:${inner};color:var(--ink2);font-size:12.5px">${use(icon,17,'color:var(--muted)')}<span>${esc(text)}</span></div>`;
  const donutCard = chartCard(vm.cardDonuts.length === 1 ? vm.cardDonuts[0].title : 'Balance por tarjeta', 'Lo que se debe en cada una, sin mezclar monedas',
    vm.cardDonuts.length ? `<div style="display:flex;flex-wrap:wrap;gap:26px;justify-content:center">${vm.cardDonuts.map(donutBlock).join('')}</div>` : emptyBox('credit-card', 'Ninguna tarjeta tiene un balance conocido todavía.'));

  // Spending per card per month: one stacked bar per month.
  const S = vm.cardSpend;
  const spendBody = S.hasAny ? `
      <div style="display:flex;align-items:flex-end;gap:4px;height:${p?160:170}px;border-bottom:1px solid var(--line)">
        ${S.months.map(x => `<div title="${esc(x.name)}: ${x.totalFmt}" style="flex:1 1 0;min-width:0;height:100%;display:flex;align-items:flex-end;justify-content:center">
          <div style="width:min(100%,22px);height:${x.h};display:flex;flex-direction:column-reverse;border-radius:${p?'4px 4px 0 0':'var(--r-bar,3px) var(--r-bar,3px) 0 0'};overflow:hidden">${x.parts.map(pp => `<div title="${esc(pp.name)}: ${pp.amount}" style="flex:none;height:${pp.h};background:${pp.fillV}"></div>`).join('')}</div></div>`).join('')}
      </div>
      <div style="display:flex;gap:4px;margin-top:6px">${S.months.map(x => `<div style="flex:1 1 0;min-width:0;text-align:center;font-size:10px;color:var(--muted)">${esc(x.code)}</div>`).join('')}</div>
      <div style="display:flex;flex-wrap:wrap;gap:8px 16px;margin-top:14px;font-size:11.5px;color:var(--ink2)">${S.legend.map(l => `<span style="display:flex;align-items:center;gap:6px"><span style="width:10px;height:10px;border-radius:3px;background:${l.fillV}"></span>${esc(l.name)} <span style="color:var(--muted);font-variant-numeric:tabular-nums">${l.total}</span></span>`).join('')}</div>`
    : emptyBox('calendar', S.empty);
  const spendCard = chartCard('Gasto con tarjeta por mes', 'Cada barra es un mes; cada color, una tarjeta', spendBody);
  const charts = `<div class="pf-grid2" style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:${p?14:24}px">${donutCard}${spendCard}</div>`;

  // One tile per card.
  const fig = (label, value, tone) => `<div style="min-width:0"><div style="${eyebrow}">${label}</div><div style="font-family:${fontNum()};font-size:${p?15:16}px;${p?'':'font-weight:600'};margin-top:3px;font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:${value === '—' ? 'var(--muted)' : tone || 'var(--ink)'}">${value}</div></div>`;
  const lineBlock = l => `<div style="margin-top:14px">
      <div style="display:flex;justify-content:space-between;align-items:baseline;gap:10px"><span style="${eyebrow}">${l.cur} · % de uso</span><b style="font-size:12.5px;font-variant-numeric:tabular-nums;color:${l.utilTone}">${l.utilLabel}</b></div>
      <div style="position:relative;height:9px;border-radius:var(--r-bar,999px);background:var(--track);margin-top:6px"><div style="position:absolute;top:0;bottom:0;left:0;border-radius:var(--r-bar,999px);background:${l.known ? 'var(--fill)' : 'transparent'};width:${l.utilW}"></div></div>
      <div class="pf-cardfig" style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-top:10px">${fig('Límite', l.limit)}${fig('Balance', l.balance)}${fig('Disponible', l.available, 'var(--a3d)')}</div>
    </div>`;
  const dateBox = (label, value, tone, near) => `<div style="flex:1;min-width:0;border:1px solid ${near ? 'var(--rose-d,var(--a1d))' : 'var(--line)'};background:${near ? 'var(--rose-c,var(--a1c))' : 'transparent'};border-radius:${inner};padding:${p?'9px 12px':'10px 12px'}">
      <div style="${eyebrow}">${label}</div><div style="font-size:12.5px;font-weight:600;margin-top:4px;color:${tone};display:flex;align-items:center;gap:6px">${near ? use('clock',13) : ''}${value}</div></div>`;
  const statementBlock = g => !g.showStatement ? '' : g.hasStatement
    ? `<div style="margin-top:14px;padding-top:12px;border-top:1px solid var(--line)">
        <div style="${eyebrow};display:flex;align-items:center;gap:6px"${g.note ? ` title="${esc(g.note)}"` : ''}>${use('file-text',12)}${esc(g.statementTitle)}</div>
        <div style="display:grid;grid-template-columns:minmax(0,1fr) auto;gap:5px 14px;margin-top:9px;font-size:12.5px">${g.statement.map(r => `<span style="color:var(--muted)">${esc(r.label)}</span><span style="text-align:right;font-variant-numeric:tabular-nums">${r.value}</span>`).join('')}</div>
      </div>`
    : `<div style="margin-top:14px;padding:11px 13px;border:1px dashed var(--line);border-radius:${inner}">
        <div style="font-size:12.5px;font-weight:600;color:var(--ink2);display:flex;align-items:center;gap:7px">${use('file-text',13,'color:var(--muted)')}Sin estado de cuenta aún</div>
        ${g.note ? `<div style="font-size:11.5px;color:var(--muted);margin-top:4px">${esc(g.note)}</div>` : ''}
      </div>`;
  const cardTile = g => `<div style="--fill:${g.fillV};background:var(--card);border:1px solid var(--line);border-radius:${p?'24px':'var(--r-card,14px)'};padding:22px 24px;min-width:0">
      <div style="display:flex;gap:12px;align-items:center">
        <span style="width:36px;height:36px;border-radius:${p?'12px':'var(--r-box,10px)'};display:grid;place-items:center;flex:none;background:${g.chipV};color:${g.deepV}">${use('credit-card',17)}</span>
        <div style="min-width:0;flex:1"><div style="${titleFont}font-size:${p?18:19}px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(g.title)}</div>
          <div style="font-size:12px;color:var(--muted);margin-top:2px">${esc(g.sub)}${g.sub ? ' · ' : ''}${g.currencies}</div></div>
        ${g.owner ? `<span style="flex:none;font-size:11.5px;padding:4px 11px;border-radius:var(--r-pill,999px);background:${g.chipV};color:${g.deepV};font-weight:600">de ${esc(g.owner)}</span>` : ''}
      </div>
      ${g.lines.map(lineBlock).join('')}
      <div style="display:flex;gap:${p?9:10}px;margin-top:16px">
        ${dateBox('Corte · día ' + g.cutDay, g.cutLabel, g.cutTone, false)}
        ${dateBox('Pago · día ' + g.dueDay, (g.dueDate !== '—' ? g.dueDate + ' · ' : '') + g.dueLabel, g.dueTone, g.dueNear)}
      </div>
      ${statementBlock(g)}
      ${g.spendYearFmt != null ? `<div style="font-size:11.5px;color:var(--muted);margin-top:12px">Gastado con ella en ${vm.year}: <b style="color:var(--ink2);font-variant-numeric:tabular-nums">${g.spendYearFmt}</b></div>` : ''}
    </div>`;
  const grid = `<div class="pf-grid2" style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:${p?14:18}px">${vm.cardGroups.map(cardTile).join('')}</div>`;

  const tdS = 'padding:9px 10px;border-top:1px solid var(--line);text-align:right;font-variant-numeric:tabular-nums;font-size:13px';
  const tdT = 'padding:9px 10px;text-align:right;font-variant-numeric:tabular-nums;font-weight:600;font-size:13px';
  const plan = `<div style="${p?cardOpen():''}${p?';margin-top:16px':''}">
      ${p?`<div style="font-family:'Prata',serif;font-size:20px;margin-bottom:14px">Plan del próximo ciclo</div>`:`<div style="font-family:var(--f-head,'Bodoni Moda',serif);font-size:22px;font-weight:600;letter-spacing:var(--ls-head,normal);margin-bottom:14px">Plan del próximo ciclo</div>`}
      <table class="pf-txtable" style="border-collapse:collapse;width:100%"><tbody>
        ${vm.planRows.map(r => `<tr><td style="padding:9px 10px 9px 0;border-top:1px solid var(--line);font-size:13px">${esc(r.name)}</td><td style="${tdS}">${r.balance}</td><td style="${tdS};color:var(--muted)">mín. ${r.minimum}</td><td style="${tdS};padding-right:0;color:var(--muted)">int. ${r.interest}</td></tr>`).join('')}
        ${vm.cardTotals.map((t, i) => { const bt = 'border-top:' + (i ? '1px solid var(--line)' : '1.5px solid var(--ink)'); return `<tr><td style="padding:9px 10px 9px 0;${bt};font-weight:600;font-size:13px">${esc(t.name)}</td><td style="${tdT};${bt}">${t.balance}</td><td style="${tdT};${bt}">${t.minimum}</td><td style="${tdT};${bt};padding-right:0">${t.interest}</td></tr>`; }).join('')}
      </tbody></table>
    </div>`;
  const dueRow = d => `<div data-due="${d.i}" style="display:grid;grid-template-columns:24px minmax(0,1fr) max-content;gap:14px;align-items:center;padding:${p?'10px':'11px'} 0;border-top:1px solid var(--line);cursor:pointer">
      <span style="width:22px;height:22px;border-radius:${p?'8px':'var(--r-box,6px)'};border:1.5px solid ${d.done?'var(--a3)':'var(--line)'};background:${d.done?'var(--a3)':'transparent'};display:grid;place-items:center;color:#fff">${use('square-check',13)}</span>
      <div><div style="font-size:${p?13:13.5}px;text-decoration:${d.done?'line-through':'none'};opacity:${d.done?'.55':'1'}">${esc(d.name)}</div><div style="font-size:11.5px;color:var(--muted)">${esc(d.note)}</div></div>
      <div style="font-size:13.5px;font-variant-numeric:tabular-nums;text-decoration:${d.done?'line-through':'none'};opacity:${d.done?'.55':'1'}">${d.amountFmt}</div>
    </div>`;
  const checklist = `<div style="${p?cardOpen():''}${p?';margin-top:16px':''}">
      <div style="display:flex;justify-content:space-between;align-items:flex-end;gap:20px;flex-wrap:wrap;${p?'':'padding-bottom:12px;border-bottom:1px solid var(--line)'}">
        ${p?`<div style="font-family:'Prata',serif;font-size:20px">Lo que hay que pagar este ciclo</div>`:`<div style="font-family:var(--f-head,'Bodoni Moda',serif);font-size:22px;font-weight:600;letter-spacing:var(--ls-head,normal)">Lo que hay que pagar este ciclo</div>`}
        <div style="font-size:12.5px;color:var(--muted)">${vm.duePending} de ${vm.dueCount} pendientes</div>
      </div>
      <div style="margin-top:${p?8:0}">${vm.dues.map(dueRow).join('')}</div>
      <div class="pf-totals" style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin-top:${p?16:18}px;padding-top:16px;border-top:1.5px solid var(--ink)">
        <div style="text-align:center"><div style="font-size:10.5px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted)">Total${p?'':' del ciclo'}</div><b style="font-family:${fontNum()};font-size:${p?17:19}px;font-variant-numeric:tabular-nums">${vm.dueAll}</b></div>
        <div style="text-align:center"><div style="font-size:10.5px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted)">${p?'Pagado':'Ya pagado'}</div><b style="font-family:${fontNum()};font-size:${p?17:19}px;font-variant-numeric:tabular-nums;color:var(--a3d)">${vm.duePaid}</b></div>
        <div style="text-align:center"><div style="font-size:10.5px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted)">${p?'Falta':'Falta por pagar'}</div><b style="font-family:${fontNum()};font-size:${p?17:19}px;font-variant-numeric:tabular-nums;color:${p?'var(--rose-d)':'var(--a1d)'}">${vm.dueRemaining}</b></div>
      </div>
    </div>`;
  if (p) return `${heading('Tarjetas')}${kicker}${warn}${totals}<div style="height:16px"></div>${charts}<div style="height:16px"></div>${grid}${plan}${checklist}`;
  return `<section class="pf-sec" style="max-width:1180px;margin:34px auto 0;padding:0 24px">${heading('Tarjetas')}${kicker}${warn}${totals}</section>
    <section class="pf-sec" style="max-width:1180px;margin:30px auto 0;padding:0 24px">${charts}</section>
    <section class="pf-sec" style="max-width:1180px;margin:30px auto 0;padding:0 24px">${grid}</section>
    <section class="pf-sec" style="max-width:1180px;margin:30px auto 0;padding:0 24px">${plan}</section>
    <section class="pf-sec" style="max-width:1180px;margin:38px auto 0;padding:0 24px">${checklist}</section>`;
}

/* --------------------------------------------------------------- Reportes */
function viewReportes(vm) {
  const p = isPastel();
  const tiles = `<div class="pf-grid3" style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;${p?'':'margin-top:22px'}">${vm.reportTiles.map(t => `<div style="${p?'background:var(--card);border:1px solid var(--line);border-radius:16px':'border:1px solid var(--line);border-radius:var(--r-inner,10px)'};padding:14px 16px"><div style="font-size:10px;letter-spacing:${p?'.1em':'.14em'};text-transform:uppercase;color:var(--muted)">${esc(t.label)}</div><div style="font-family:${fontNum()};font-size:19px;${p?'':'font-weight:600'};margin-top:6px;font-variant-numeric:tabular-nums">${t.value}</div></div>`).join('')}</div>`;
  const rows = p
    ? `<div style="${cardOpen()};margin-top:16px"><div style="font-family:'Prata',serif;font-size:18px;margin-bottom:10px">Gasto por categoría</div>${vm.reportRows.map(r => `<div style="display:flex;justify-content:space-between;align-items:center;padding:9px 0;border-top:1px solid var(--line)"><span style="display:flex;align-items:center;gap:9px;font-size:13px">${use(r.icon,14,'color:var(--rose-d)')}${esc(r.name)}</span><span style="font-variant-numeric:tabular-nums;font-size:13px">${r.total}</span></div>`).join('')}</div>`
    : `<div style="margin-top:26px"><div style="font-family:var(--f-head,'Bodoni Moda',serif);font-size:20px;font-weight:600;letter-spacing:var(--ls-head,normal);margin-bottom:10px">Gasto por categoría</div>
        <table class="pf-txtable" style="border-collapse:collapse;width:100%"><tbody>${vm.reportRows.map(r => `<tr><td style="padding:8px 10px 8px 0;border-top:1px solid var(--line);font-size:13px"><span style="display:flex;align-items:center;gap:9px">${use(r.icon,14,'color:var(--a1d)')}${esc(r.name)}</span></td><td style="padding:8px 0;border-top:1px solid var(--line);text-align:right;font-variant-numeric:tabular-nums;font-size:13px">${r.total}</td></tr>`).join('')}</tbody></table>
      </div>`;
  if (p) return `${heading('Reporte de ' + vm.reportMonthName)}${tiles}${rows}`;
  return `<section class="pf-sec" style="max-width:1180px;margin:34px auto 0;padding:0 24px">
      <div class="pf-h1" style="font-family:var(--f-head,'Bodoni Moda',serif);font-size:38px;font-weight:600;letter-spacing:var(--ls-head,-.015em)">Reporte de ${esc(vm.reportMonthName)}</div>${tiles}${rows}
    </section>`;
}

function renderView(vm) {
  switch (state.view) {
    case 'resumen': return viewResumen(vm);
    case 'categorias': return viewCategorias(vm);
    case 'deudas': return viewDeudas(vm);
    case 'ahorros': return viewAhorros(vm);
    case 'tarjetas': return viewTarjetas(vm);
    case 'reportes': return viewReportes(vm);
    default: return viewMes(vm);
  }
}

/* =================================================================== shell */
function skinSwitcher() {
  // Hardcoded #fff read fine in light mode (var(--ink) is dark there), but
  // var(--ink) inverts to a near-white pill in dark mode -- white text on
  // that was white-on-white. var(--paper) inverts the same way var(--ink)
  // does, so it stays the contrasting color in both themes.
  const btn = ([skin, label]) => `<button data-skinbtn="${skin}" style="font:inherit;cursor:pointer;border:0;border-radius:var(--r-pill,999px);padding:7px 13px;font-size:11.5px;letter-spacing:.05em;white-space:nowrap;background:${state.skin===skin?'var(--ink)':'transparent'};color:${state.skin===skin?'var(--paper)':'var(--ink2)'};font-weight:${state.skin===skin?'600':'400'}">${label}</button>`;
  return `<div class="no-print pf-skins" style="position:fixed;bottom:20px;right:20px;z-index:20;display:flex;gap:8px;background:var(--card);border:1px solid var(--line);border-radius:var(--r-pill,999px);padding:5px;box-shadow:0 4px 20px rgba(0,0,0,.12)">
    ${[['editorial','Editorial'],['pastel','Pastel'],['milan','Rossonero']].map(btn).join('')}
  </div>`;
}

function renderEditorial(vm) {
  const nav = NAV.map(([label,icon,vid]) => `<a href="#" data-nav="${vid}" style="font-size:11px;letter-spacing:.18em;text-transform:uppercase;padding-bottom:6px;border-bottom:2px solid ${state.view===vid?'var(--a1)':'transparent'};color:${state.view===vid?'var(--ink)':'var(--ink2)'}">${label}</a>`).join('');
  return `<div>
    <div class="no-print" style="background:var(--a2);color:var(--hero-ink)">
      <div class="pf-topbar" style="max-width:1180px;margin:0 auto;padding:9px 24px;display:flex;justify-content:space-between;align-items:center;gap:16px;font-size:10.5px;letter-spacing:.2em;text-transform:uppercase">
        <div>Ymir &nbsp;·&nbsp; Financial ${vm ? vm.year : ''} &nbsp;·&nbsp; ${esc(vm ? vm.cycleLabel : '')}</div>
        <div style="display:flex;gap:18px;align-items:center">
          <button data-theme-toggle style="border:0;background:none;cursor:pointer;color:inherit;font:inherit;letter-spacing:.2em;text-transform:uppercase;display:flex;align-items:center;gap:7px">${use('moon',13)}Tema</button>
          <button data-print style="border:0;background:none;cursor:pointer;color:inherit;font:inherit;letter-spacing:.2em;text-transform:uppercase;display:flex;align-items:center;gap:7px">${use('printer',13)}Imprimir</button>
        </div>
      </div>
    </div>
    <header class="pf-header" style="max-width:1180px;margin:0 auto;padding:40px 24px 0;text-align:center">
      <div class="pf-brand" style="font-family:'Bodoni Moda',serif;font-size:62px;line-height:.95;letter-spacing:-.015em;font-weight:600">Financial</div>
      <div style="font-family:'Yellowtail',cursive;font-size:22px;color:var(--a1d);margin-top:6px">tu dinero, claro y bonito</div>
      <nav class="pf-topnav" style="display:flex;justify-content:center;flex-wrap:wrap;gap:8px 30px;margin-top:26px;padding-bottom:16px;border-bottom:1px solid var(--line)">${nav}</nav>
    </header>
    ${vm ? renderView(vm) : ''}
    <footer class="pf-sec" style="max-width:1180px;margin:56px auto 0;padding:22px 24px 60px;border-top:1px solid var(--line)"><div style="font-size:10.5px;letter-spacing:.14em;text-transform:uppercase;color:var(--muted);text-align:center">${vm ? esc(vm.footer) : ''}</div></footer>
  </div>`;
}

function renderPastel(vm) {
  const nav = NAV.map(([label,icon,vid]) => `<a href="#" data-nav="${vid}" style="display:flex;align-items:center;gap:11px;padding:9px 12px;border-radius:12px;font-size:13.5px;background:${state.view===vid?'var(--rose-c)':'transparent'};color:${state.view===vid?'var(--rose-d)':'var(--ink2)'};font-weight:${state.view===vid?'600':'400'}">${use(icon,16)}${label}</a>`).join('');
  return `<div class="pf-shell" style="display:grid;grid-template-columns:236px minmax(0,1fr);min-height:100vh">
    <aside class="no-print pf-aside" style="background:var(--card);border-right:1px solid var(--line);padding:30px 20px;display:flex;flex-direction:column;gap:28px;position:sticky;top:0;align-self:start;height:100vh">
      <div class="pf-asidebrand"><div style="font-family:'Prata',serif;font-size:27px;line-height:1.1;letter-spacing:-.01em">Financial</div><div style="font-size:10.5px;letter-spacing:.24em;text-transform:uppercase;color:var(--rose-d);margin-top:5px">Ymir · ${vm ? vm.year : ''}</div></div>
      <nav class="pf-asidenav" style="display:flex;flex-direction:column;gap:3px">${nav}</nav>
      <div class="pf-asidedeco" style="height:14px;background:repeating-conic-gradient(var(--rose) 0% 25%, transparent 0% 50%) 0 0/14px 14px;border-radius:3px;opacity:.85"></div>
      <div class="pf-asideacts" style="margin-top:auto;display:flex;flex-direction:column;gap:4px">
        <button data-theme-toggle style="font:inherit;cursor:pointer;border:0;background:none;color:var(--ink2);display:flex;align-items:center;gap:11px;padding:9px 12px;border-radius:12px;font-size:13px">${use('moon',16)}Cambiar tema</button>
        <button data-print style="font:inherit;cursor:pointer;border:0;background:none;color:var(--ink2);display:flex;align-items:center;gap:11px;padding:9px 12px;border-radius:12px;font-size:13px">${use('printer',16)}Imprimir</button>
      </div>
    </aside>
    <main class="pf-main" style="padding:38px 44px 70px;max-width:1240px">${vm ? renderView(vm) : ''}<div style="font-size:11.5px;color:var(--muted);margin-top:26px">${vm ? esc(vm.footer) : ''}</div></main>
  </div>`;
}

// Rossonero's shell: a black band (in both themes) with a faint pinstripe, the
// ribbon along its top edge, the emblem and wordmark on the left, theme and
// print on the right, and the menu on a second row, the active item
// underlined in red.
function renderMilan(vm) {
  const nav = NAV.map(([label, , vid]) => {
    const on = state.view === vid;
    return `<a href="#" data-nav="${vid}" style="flex:none;font-size:10.5px;font-weight:500;letter-spacing:.22em;text-transform:uppercase;white-space:nowrap;padding:12px 0 11px;border-bottom:2px solid ${on ? 'var(--mi-stripe)' : 'transparent'};color:${on ? 'var(--mi-band-ink)' : 'var(--mi-band-mute)'}">${label}</a>`;
  }).join('');
  const act = (attr, icon, label) => `<button ${attr} aria-label="${label}" title="${label}" style="font:inherit;cursor:pointer;width:36px;height:36px;display:grid;place-items:center;border:1px solid rgba(244,240,232,.2);border-radius:var(--r-pill);background:none;color:var(--mi-band-ink)">${use(icon, 15)}</button>`;
  return `<div>
    ${milanRibbon(5)}
    <header class="no-print" style="background:repeating-linear-gradient(90deg,rgba(255,255,255,.035) 0 1px,transparent 1px 7px) var(--mi-nero);color:var(--mi-band-ink)">
      <div class="pf-mibar" style="max-width:1180px;margin:0 auto;padding:22px 24px 0;display:flex;justify-content:space-between;align-items:center;gap:20px">
        <div style="display:flex;align-items:center;gap:14px;min-width:0">${milanShield()}
          <div style="min-width:0"><div class="pf-miword" style="font-family:'Cinzel',serif;font-size:22px;font-weight:600;letter-spacing:.14em;line-height:1;white-space:nowrap">${MILAN_BRAND}</div>
            <div class="pf-misub" style="font-size:9.5px;letter-spacing:.34em;text-transform:uppercase;color:var(--mi-band-mute);margin-top:8px;white-space:nowrap">Finanzas familiares${vm ? ' · ' + vm.yearRoman : ''}</div></div>
        </div>
        <div style="display:flex;gap:8px;flex:none">${act('data-theme-toggle', 'moon', 'Cambiar tema')}${act('data-print', 'printer', 'Imprimir')}</div>
      </div>
      <nav class="pf-minav" style="max-width:1180px;margin:18px auto 0;padding:0 24px;display:flex;gap:32px">${nav}</nav>
    </header>
    ${vm ? renderView(vm) : ''}
    <footer class="pf-sec" style="max-width:1180px;margin:60px auto 0;padding:0 24px 60px;text-align:center">
      ${milanRibbon(4, 'width:56px;margin:0 auto 18px;')}
      <div style="font-size:10.5px;letter-spacing:.2em;text-transform:uppercase;color:var(--muted)">${vm ? esc(vm.footer) : ''}</div>
    </footer>
  </div>`;
}

// Both versions call this (render() here, App.jsx in React), so a new skin
// is added in one place.
function renderShell(vm) {
  const shell = isPastel() ? renderPastel(vm) : isMilan() ? renderMilan(vm) : renderEditorial(vm);
  return shell + skinSwitcher();
}

export function setData(d) { D = d; }
export { state, computeVM, renderEditorial, renderPastel, renderMilan, renderShell, skinSwitcher, NAV, TX_SORT_OPTIONS, CAT_SORT_OPTIONS };
