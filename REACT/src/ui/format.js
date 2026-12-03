/* Number formatting for the React dashboard. Same output as the shared
   core's money()/money2()/moneyC(), so both versions print identical
   figures; kept here because the animated numbers format every frame. */

const nf0 = new Intl.NumberFormat('es-DO', { maximumFractionDigits: 0 });
const nf2 = new Intl.NumberFormat('es-DO', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

// Negative figures get a true minus sign ahead of the currency (−RD$58,543):
// "RD$-58,543", as Version A prints it, loses its hairline hyphen in Bodoni.
const MINUS = '\u2212';
const sign = v => (v < 0 ? MINUS : '');
export const money = n => (n == null ? '—' : sign(Math.round(n)) + 'RD$' + nf0.format(Math.abs(Math.round(n))));
export const money2 = n => (n == null ? '—' : sign(n) + 'RD$' + nf2.format(Math.abs(n)));
export const symbol = c => (c === 'USD' ? 'US$' : 'RD$');
export const moneyC = (n, c) => (n == null ? '—' : sign(Math.round(n)) + symbol(c) + nf0.format(Math.abs(Math.round(n))));
export const moneyFor = c => n => moneyC(n, c);
export const percent = n => (n == null || !isFinite(n) ? '—' : Math.round(n * 100) + '%');
export const plain = n => nf0.format(Math.round(n));

// Compact figures for chart axes and tiny labels: 158950 -> "159k".
export const compact = n => {
  const a = Math.abs(n);
  if (a >= 1e6) return sign(n) + (a / 1e6).toFixed(a >= 1e7 ? 0 : 1).replace('.0', '') + 'M';
  if (a >= 1e3) return sign(n) + Math.round(a / 1e3) + 'k';
  return sign(n) + String(Math.round(a));
};

// "2026-08-14" -> "14/08/26", as the HTML version prints it.
export const shortDate = s => { if (!s) return '—'; const p = s.split('-'); return p[2] + '/' + p[1] + '/' + p[0].slice(2); };

const LONG_DAY = new Intl.DateTimeFormat('es-DO', { weekday: 'long', day: 'numeric', month: 'long' });
export const longDate = iso => LONG_DAY.format(new Date(iso + 'T12:00:00'));

// Roman numerals, for Rossonero's decorations (2026 -> MMXXVI).
export const roman = n => [[1000, 'M'], [900, 'CM'], [500, 'D'], [400, 'CD'], [100, 'C'], [90, 'XC'], [50, 'L'], [40, 'XL'], [10, 'X'], [9, 'IX'], [5, 'V'], [4, 'IV'], [1, 'I']]
  .reduce((s, [v, r]) => { while (n >= v) { s += r; n -= v; } return s; }, '');
