/* A budget row: the category, what was spent against what was budgeted,
   and the bar. The bar grows in when seen and glides when the month
   changes; past the budget line the excess is drawn as hatching. Hovering
   (or focusing) a row shows how much is left or how far it went over.

   Editorial and Pastel stack the bar under the label, full width, so every
   bar lines up by construction. Rossonero keeps a single tabular line (name,
   bar, value), and lines its bars up with the same invisible "ghost" value
   the HTML version uses (model.js barGhost). */

import { useRef } from 'react';
import { motion } from 'framer-motion';
import { useUI } from './context.js';
import { money } from './format.js';
import { Icon, useSeen } from './primitives.jsx';

export function BarRow({ row, block, index, ghost }) {
  const { ui, M } = useUI();
  const ref = useRef(null);
  const seen = useSeen(ref, '-20px');
  const inline = ui.skin === 'milan';
  const solid = (row.over ? row.mark : row.fill) * 100;
  const excess = row.over ? 100 - solid : 0;
  const delay = 0.1 + index * 0.05;
  const share = row.budget > 0 ? `${Math.round((row.actual / row.budget) * 100)}% del presupuesto` : 'Gasto sin presupuesto';
  const status = row.budget <= 0 ? 'No estaba presupuestado'
    : row.over ? `Excedido por ${money(row.actual - row.budget)}` : `Quedan ${money(row.budget - row.actual)}`;
  const value = (
    <>
      <b className="x-row-a">{money(row.actual)}</b>
      <span className="x-row-b"> / {money(row.budget)}</span>
    </>
  );
  const bar = (
    <div className="x-bar">
      <motion.span className="x-bar-f" style={{ background: block.fillV }} initial={{ width: 0 }}
        animate={{ width: seen ? `${solid}%` : 0 }} transition={{ ...M.bar, delay }} />
      {row.over && (
        <motion.span className="x-bar-x" initial={{ width: 0, left: `${solid}%` }}
          animate={{ width: seen ? `${excess}%` : 0, left: `${solid}%` }} transition={{ ...M.bar, delay: delay + 0.4 }} />
      )}
      {row.budget > 0 && (
        <motion.span className="x-bar-m" initial={{ left: '0%', opacity: 0 }}
          animate={{ left: seen ? `${row.mark * 100}%` : '0%', opacity: seen ? 1 : 0 }} transition={{ ...M.bar, delay }} />
      )}
    </div>
  );
  const tip = <span className="x-tip" role="tooltip"><b>{share}</b><span>{status}</span></span>;
  if (inline) {
    return (
      <motion.div ref={ref} className={'x-row x-row--in' + (row.over ? ' is-over' : '')} variants={M.item} tabIndex={0}>
        <span className="x-row-ic" style={{ color: block.deepV }}><Icon name={row.icon} size={15} /></span>
        <span className="x-row-name">{row.name}</span>
        {bar}
        <span className="x-row-val x-ghosted">
          <span>{value}</span>
          <span className="x-ghost" aria-hidden="true"><b className="x-row-a">{ghost.a}</b><span className="x-row-b"> / {ghost.b}</span></span>
        </span>
        {tip}
      </motion.div>
    );
  }
  return (
    <motion.div ref={ref} className={'x-row' + (row.over ? ' is-over' : '')} variants={M.item} tabIndex={0}>
      <div className="x-row-top">
        <span className="x-row-ic" style={{ background: block.chipV, color: block.deepV }}><Icon name={row.icon} size={14} /></span>
        <span className="x-row-name">{row.name}</span>
        <span className="x-row-val">{value}</span>
      </div>
      {bar}
      {tip}
    </motion.div>
  );
}

export function BarLegend({ block }) {
  return (
    <div className="x-legend">
      <span><i className="x-lg-real" style={{ background: block.fillV }} />Real</span>
      <span><i className="x-lg-mark" />Presupuestado</span>
      {block.rows.some(r => r.over) && <span><i className="x-lg-over" />Exceso</span>}
    </div>
  );
}
