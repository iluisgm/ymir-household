#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Gates for a change to the workbook's data: prove the changed file differs from
the file before only by the planned edit, and that nothing else was lost.

    python3 SRC/etl/write_gates.py <before.xlsx> <after.xlsx> --expect Oct!B50,Oct!E50 [--moves 1234.56|any]

<before> is normally the change's snapshot (BACKUPS/PRE-CHANGE/, see snapshot.py)
and <after> a copy of the live workbook once Excel has saved it. snapshot.py's
own `diff` checks cells; these gates check everything a cell diff cannot see:

  cells     exactly the --expect cells were typed or edited; every category in
            them is byte-identical to its Categorias string, and every card
            label (the TARJETA column, 2027 on) to its TARJETAS string; no
            formula lost its stored result (Excel recalculated); with --moves,
            at least one total moved and every one that moved moved by exactly
            that amount (with --moves any, they are only reported); without
            it, none moved. Shares and dates are not totals: a cell formatted
            as a percentage or a date, or whose formula reads TODAY() or
            NOW(), is reported apart, never checked against the amount
  ledger    per month and category, the ledger money the totals miss or count
            twice grew nowhere. An amount outside its category's SUMIF range
            moves no total at all, so this is the only gate that sees it
  dropdowns every covered cell still covered, by the same list
  structure charts and their ranges, defined names, sheets, tab colours,
            conditional-format rules
  look      every cell's font, colour, fill, format, border and alignment, except
            in the rows of the planned cells; the redesign's colour scheme;
            merges, widths and fixed row heights beyond Excel's own rounding
  ETL       build_data's readers: orphanTotal up nowhere, warnings unchanged

Written for the first write through Excel for Mac (PHASE2.md §13), where the
first Excel save of the redesigned workbook also showed what Excel changes on
its own: it drops unused font records, snaps widths (<= 0.06 of a character)
and fixed heights (<= 0.25 pt), and re-fits rows that have no fixed height.
Those are reported, not failed.

Reads only. Exit 0 when every gate passes, 1 otherwise.
"""

import argparse
import json
import os
import re
import sys
import zipfile
from collections import Counter

import openpyxl
from openpyxl.utils.cell import column_index_from_string, coordinate_to_tuple, range_boundaries

SRC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.dirname(SRC_ROOT), os.path.join(SRC_ROOT, "etl")]
import block_layout  # noqa: E402
import build_data as bd  # noqa: E402
import redesign_cards  # noqa: E402
import snapshot  # noqa: E402

# Share ratios move whenever any total does; they are not totals themselves.
RATIO_CELLS = re.compile(r"^E\d+$")
RATIO_SHEET = "Consolidado Manual"

results = []
VERBOSE = [True]

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def gate(name, ok, detail=""):
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  -- {detail}" if detail else ""))


def note(text):
    if VERBOSE[0]:
        print(f"      {text}")


# --------------------------------------------------------------------------
# Package readers (XML: openpyxl cannot see x14 dropdowns or fixed row heights)
# --------------------------------------------------------------------------

def sheet_parts(z):
    wbx = z.read("xl/workbook.xml").decode()
    rels = z.read("xl/_rels/workbook.xml.rels").decode()
    targets = {}
    for rel in re.findall(r"<Relationship\b[^>]*/>", rels):
        rid = re.search(r'Id="([^"]+)"', rel).group(1)
        targets[rid] = "xl/" + re.search(r'Target="([^"]+)"', rel).group(1).replace("/xl/", "").lstrip("/")
    out = []
    for s in re.findall(r"<sheet\b[^>]*/>", wbx):
        name = re.search(r'name="([^"]+)"', s).group(1).replace("&amp;", "&")
        state = (re.search(r'state="([^"]+)"', s) or [None, "visible"])[1]
        out.append((name, state, targets[re.search(r'r:id="([^"]+)"', s).group(1)]))
    return out


def cells_of(sqref):
    cells = set()
    for rng in sqref.split():
        c1, r1, c2, r2 = range_boundaries(rng)
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                cells.add((r, c))
    return cells


def validations(path):
    """{(sheet, row, col): list formula} for every cell a dropdown covers."""
    z = zipfile.ZipFile(path)
    covered = {}
    for name, _, part in sheet_parts(z):
        x = z.read(part).decode()
        for el in re.findall(r"<dataValidation\b.*?</dataValidation>", x, re.S):
            f1 = (re.search(r"<formula1>(.*?)</formula1>", el, re.S) or [None, ""])[1]
            for rc in cells_of(re.search(r'sqref="([^"]+)"', el).group(1)):
                covered[(name,) + rc] = f1
        for el in re.findall(r"<x14:dataValidation\b.*?</x14:dataValidation>", x, re.S):
            f1 = (re.search(r"<xm:f>(.*?)</xm:f>", el, re.S) or [None, ""])[1]
            for rc in cells_of(re.search(r"<xm:sqref>(.*?)</xm:sqref>", el).group(1)):
                covered[(name,) + rc] = f1
    return covered


def charts(path):
    z = zipfile.ZipFile(path)
    parts = [n for n in z.namelist() if re.match(r"xl/charts/chart\d+\.xml$", n)]
    refs = Counter()
    for n in parts:
        refs.update(re.findall(r"<c:f>(.*?)</c:f>", z.read(n).decode()))
    return len(parts), refs


def defined_names(path):
    x = zipfile.ZipFile(path).read("xl/workbook.xml").decode()
    return dict(re.findall(r'<definedName\b[^>]*name="([^"]+)"[^>]*>(.*?)</definedName>', x, re.S))


def sheet_meta(path):
    z = zipfile.ZipFile(path)
    meta = []
    for name, state, part in sheet_parts(z):
        x = z.read(part).decode()
        tab = re.search(r"<tabColor\b([^>]*)/>", x)
        meta.append((name, state, tab.group(1).strip() if tab else None, len(re.findall(r"<cfRule\b", x))))
    return meta


def colour_scheme(path):
    theme = zipfile.ZipFile(path).read("xl/theme/theme1.xml").decode()
    m = re.search(r'<a:clrScheme name="([^"]+)"', theme)
    return m.group(1) if m else None


def dims(path):
    """{sheet: (merges, {col: width}, {row: (height, fixed)})}."""
    z = zipfile.ZipFile(path)
    out = {}
    for name, _, part in sheet_parts(z):
        x = z.read(part).decode()
        cols = {}
        for m in re.finditer(r"<col\b([^>]*)/>", x):
            a = m.group(1)
            lo, hi = int(re.search(r'min="(\d+)"', a).group(1)), int(re.search(r'max="(\d+)"', a).group(1))
            w = re.search(r'width="([^"]+)"', a)
            for c in range(lo, min(hi, 200) + 1):
                cols[c] = float(w.group(1)) if w else None
        rows = {}
        for m in re.finditer(r"<row\b([^>]*)>", x):
            a = m.group(1)
            ht = re.search(r'\bht="([^"]+)"', a)
            fixed = re.search(r'customHeight="(\w+)"', a)
            rows[int(re.search(r'\br="(\d+)"', a).group(1))] = (
                float(ht.group(1)) if ht else None, bool(fixed and fixed.group(1) in ("1", "true")))
        out[name] = (sorted(re.findall(r'<mergeCell ref="([^"]+)"', x)), cols, rows)
    return out


def dims_moved(before, after):
    """(moved, refitted): beyond Excel's rounding, and rows Excel sizes itself."""
    moved, refit = [], []
    for s in before:
        (ma, wa, ha), (mb, wb, hb) = before[s], after.get(s, ([], {}, {}))
        if ma != mb:
            moved.append(f"{s} merged cells")
        for k in set(wa) | set(wb):
            a, b = wa.get(k), wb.get(k)
            if (a is None) != (b is None) or (a is not None and abs(a - b) > 0.06):
                moved.append(f"{s} col {k} {a}->{b}")
        for k in set(ha) | set(hb):
            (a, fa), (b, fb) = ha.get(k, (None, False)), hb.get(k, (None, False))
            if a is None or b is None or abs(a - b) <= 0.25:
                continue
            (moved if fa or fb else refit).append(f"{s} row {k} {a}->{b}")
    return moved, refit


# --------------------------------------------------------------------------
# Cell readers
# --------------------------------------------------------------------------

def looks(path):
    """{(sheet, cell): presentation tuple} for every cell that carries anything."""
    wb = openpyxl.load_workbook(path)
    out = {}
    for ws in wb.worksheets:
        for cell in ws._cells.values():
            f = cell.font
            colour = None if f.color is None else (
                f.color.rgb if f.color.type == "rgb" else f"{f.color.type}:{f.color.theme}:{f.color.tint}")
            fill = cell.fill.fgColor.rgb if cell.fill is not None and cell.fill.fill_type else None
            b = cell.border
            out[(ws.title, cell.coordinate)] = (
                f.name, f.sz, f.b, f.i, colour, fill, cell.number_format,
                b.left.style, b.right.style, b.top.style, b.bottom.style,
                cell.alignment.horizontal, cell.alignment.wrap_text)
    return out


def etl(path):
    bd.warnings.clear()
    wb = openpyxl.load_workbook(path, data_only=True)
    months = [bd.read_month(wb, c) for c in bd.MONTHS if c in wb.sheetnames]
    debts, _ = bd.read_debts(wb)
    savings, _ = bd.read_savings(wb)
    bd.apply_savings_currency(months, savings)
    return {"orphans": {m["code"]: m["orphanTotal"] for m in months},
            "warnings": list(bd.warnings), "debts": debts, "savings": savings,
            "cards": card_inputs(wb), "summary": bd.read_summary(wb)}


def card_inputs(wb):
    """What a data change must leave alone in Tarjetas. In the new table
    (2027 on) that is only the typed inputs: a charge moves the balance, the
    available, the % de uso and the charges since the cut by itself. In the
    old sheet every figure is typed, so all of them."""
    if "Tarjetas" in wb.sheetnames and redesign_cards.find_table(wb["Tarjetas"]):
        return [{f: ln[f] for f in ("row",) + redesign_cards.INPUT_FIELDS}
                for ln in redesign_cards.read_lines(wb["Tarjetas"])]
    return bd.read_cards(wb)


def card_strings(path):
    """The TARJETAS list (Categorias), or None for a workbook without it."""
    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        found = redesign_cards.card_list(wb)
        return {label for _, label in found} if found else None
    finally:
        wb.close()


VOLATILE = re.compile(r"\b(TODAY|NOW)\(", re.I)


def derived(path, keys):
    """The cells among `keys` that are shares or dates rather than totals: a
    percentage or date number format, or a formula that reads TODAY()/NOW().
    A charge moves a share by amount/limit, and a date cell moves with the
    calendar, so neither can move "by exactly the amount"."""
    from openpyxl.styles.numbers import is_date_format
    wb = openpyxl.load_workbook(path)
    out = set()
    try:
        for s, c in keys:
            if s not in wb.sheetnames:
                continue
            cell = wb[s][c]
            f = cell.value if isinstance(cell.value, str) else getattr(cell.value, "text", None)
            fmt = cell.number_format or ""
            if "%" in fmt or is_date_format(fmt) or (isinstance(f, str) and VOLATILE.search(f)):
                out.add((s, c))
    finally:
        wb.close()
    return out


def categories(path):
    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        return {r[0] for r in wb["Categorias"].iter_rows(min_row=2, max_col=1, values_only=True) if r[0]}
    finally:
        wb.close()


# --------------------------------------------------------------------------
# Ledger coverage
# --------------------------------------------------------------------------

# Each Fijos and Variables row totals one category over the month's ledger,
# P15 = SUMIF(B$32:B$270, L15, E$32:E$270). A ledger amount is counted only
# when its category has exactly one such row and the ledger row sits inside
# that row's range, at both ends. Otherwise it is in the ledger and in no
# total, and nothing fails (ERWIN/WORKBOOK.md, Traps 1 and 2).
# The block rows are read from each month (block_layout.py): 15-33 in 2026,
# 15-39 from 2027, whatever row the month's =SUM totals cover.
SUMIF = re.compile(r"^=SUMIF\(\s*\$?B\$?(\d+):\$?B\$?(\d+)\s*,\s*\$?([LS])\$?(\d+)\s*,"
                   r"\s*\$?E\$?(\d+):\$?E\$?(\d+)\s*\)$", re.I)
BLOCKS = (("L", "P"), ("S", "W"))   # (category, actual) columns: Fijos, Variables
LEDGER_FIRST = 32


def is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def block_rows(values_ws, formulas_ws, layout=None):
    """Every Fijos and Variables row of one month sheet, as (category or None,
    actual cell, first, last, actual value). first..last are the ledger rows
    its SUMIF counts; both None when it is not the template's SUMIF over its
    own category cell, with categories and amounts starting on the same row.
    The rows are the month's own (block_layout.of_sheet), unless `layout`
    says."""
    lay = layout or block_layout.of_sheet(formulas_ws)
    lo, hi = lay.first, lay.last
    span = dict(min_row=lo, max_row=hi, min_col=12, max_col=23, values_only=True)  # L..W
    out = []
    for r, (vals, forms) in enumerate(zip(values_ws.iter_rows(**span), formulas_ws.iter_rows(**span)), lo):
        for cat_col, act_col in BLOCKS:
            ci, ai = column_index_from_string(cat_col) - 12, column_index_from_string(act_col) - 12
            cat, formula = vals[ci], forms[ai]
            m = SUMIF.match(formula) if isinstance(formula, str) else None
            own = bool(m) and m[3].upper() == cat_col and int(m[4]) == r and m[1] == m[5]
            out.append((cat if isinstance(cat, str) and cat.strip() else None, f"{act_col}{r}",
                        int(m[1]) if own else None, int(m[2]) if own else None, vals[ai]))
    return out


def ledger_gaps(path):
    """{(month, category): money in the ledger minus what the month's totals
    count}, zeros left out. Positive: in the ledger but in no total. Negative:
    counted more than once. Empty when every peso is counted exactly once."""
    wv = openpyxl.load_workbook(path, read_only=True, data_only=True)
    wf = openpyxl.load_workbook(path, read_only=True)
    gaps = Counter()
    try:
        for m in bd.MONTHS:
            if m not in wv.sheetnames:
                continue
            for cat, _, _, _, value in block_rows(wv[m], wf[m]):
                if is_number(value):
                    gaps[(m, cat)] -= value
            ws = wv[m]
            ws.reset_dimensions()  # read the whole ledger, whatever the sheet's stored size says
            for b, _, _, e in ws.iter_rows(min_row=LEDGER_FIRST, min_col=2, max_col=5, values_only=True):
                if is_number(e):
                    gaps[(m, b if isinstance(b, str) and b.strip() else None)] += e
    finally:
        wv.close()
        wf.close()
    return {k: round(v, 2) for k, v in gaps.items() if abs(v) > 0.005}


# --------------------------------------------------------------------------

def ledger_category_inputs(inputs):
    """[(cell, text)] for the CATEGORÍA cells (B, ledger rows) a change wrote in
    a month sheet. Not Categorias!B, which is a group label: a new category's
    GRUPO (WORKBOOK.md, "A new category, 2027 on") is not a category."""
    return [(k, a) for k, _, a in inputs
            if k[0] in bd.MONTHS and re.fullmatch(r"B\d+", k[1]) and int(k[1][1:]) >= LEDGER_FIRST
            and isinstance(a, str) and a.strip()]


def block_names_written(inputs):
    """The category names a change typed into, or cleared from, a month's
    Fijos/Variables name cells (L/S, rows 15 on): a category joining or leaving
    the year's blocks."""
    out = set()
    for (sheet, cell), before, after in inputs:
        if sheet in bd.MONTHS and re.fullmatch(r"[LS]\d+", cell) and int(cell[1:]) >= 15:
            out |= {v for v in (before, after) if isinstance(v, str) and v.strip()}
    return out


def consolidado_rows(path):
    """[(name, B, C, D, E)] of Consolidado Manual's spill, in sheet order from
    row 2, cached values (the hidden sheet whose column A is one
    UNIQUE(FILTER(VSTACK(...))) of every month's block names)."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        if RATIO_SHEET not in wb.sheetnames:
            return []
        rows = []
        for r in wb[RATIO_SHEET].iter_rows(min_row=2, max_col=5, values_only=True):
            if not (isinstance(r[0], str) and r[0].strip()):
                break
            rows.append(tuple(r))
        return rows
    finally:
        wb.close()


def spill_adjust(rows_before, rows_after, names, inputs, computed):
    """(inputs, computed) without the part of Consolidado Manual that is only
    the spill following a category name in or out of the blocks.

    A name typed into a month's block that no other block had grows the spill
    by a row (a name cleared from the last block that had it shrinks it): column
    A (the array's range, the new names), column F (the label) and, when the
    name lands mid-list, every row below it move to another row. None of that
    is typed, and none of it is a total moving. What is left to check is the
    list itself, that only the written names joined or left it, and the
    amounts per category, which stay checked by name wherever the row went.
    Nothing is dropped unless `names` (what the change wrote) is non-empty and
    explains every difference in the list."""
    if not names:
        return inputs, computed
    before = {r[0]: r[1:] for r in rows_before}
    after = {r[0]: r[1:] for r in rows_after}
    if not (set(before) ^ set(after)) <= names:
        return inputs, computed
    keep_in = [x for x in inputs if not (x[0][0] == RATIO_SHEET and x[0][1].startswith("A"))]
    keep_out = [x for x in computed if x[0][0] != RATIO_SHEET]
    row_after = {r[0]: i for i, r in enumerate(rows_after, 2)}
    for name, vals in after.items():
        if name in before and tuple(before[name]) != tuple(vals):
            for col, b, a in zip("BCDE", before[name], vals):
                if b != a:
                    keep_out.append(((RATIO_SHEET, f"{col}{row_after[name]}"), b, a))
    return keep_in, keep_out


def renamed(value, relabel):
    """value with every string that is exactly an old label replaced by its
    new one, inside lists and dicts too."""
    if isinstance(value, str):
        return relabel.get(value, value)
    if isinstance(value, list):
        return [renamed(v, relabel) for v in value]
    if isinstance(value, dict):
        return {k: renamed(v, relabel) for k, v in value.items()}
    return value


def check(before, after, expected, moves=None, verbose=True, relabel=None):
    """
    Run every gate, printing as it goes. `expected` is a set of (sheet, cell);
    `moves` is the amount every dependent total must move by, None when no
    total may move, or "any" when several amounts move (reported, not
    checked). `relabel` ({old: new}) is a planned rename, such as a replaced
    card's label: a formula result that went from exactly an old string to
    its new one is not a moved total, and the cards are compared with the
    rename applied. Returns True when every gate passes.
    """
    relabel = relabel or {}
    results.clear()
    VERBOSE[0] = verbose
    if verbose:
        print(f"before {os.path.getsize(before):,} bytes   after {os.path.getsize(after):,} bytes\n")

    # cells
    inputs, computed, added, removed = snapshot.diff_cells(before, after)
    inputs, computed = spill_adjust(consolidado_rows(before), consolidado_rows(after),
                                    block_names_written(inputs), inputs, computed)
    changed = {k for k, _, _ in inputs}
    gate(f"exactly the {len(expected)} planned cell(s) were typed or edited",
         changed == expected and not added and not removed,
         f"unexpected {sorted(changed - expected)[:6]} missing {sorted(expected - changed)[:6]}")
    for (s, c), b, a in inputs[:40]:
        note(f"{s}!{c:<6} {snapshot.shown(b)} -> {snapshot.shown(a)}")

    cats = categories(after)
    looks_like_category = ledger_category_inputs(inputs)
    stray = [(k, a) for k, a in looks_like_category if a not in cats]
    gate("every category written is byte-identical to a Categorias string", not stray, str(stray[:3]))
    cards = card_strings(after)
    if cards is not None:
        col = redesign_cards.LEDGER_CARD_COL
        written = [(k, a) for k, _, a in inputs if k[0] in bd.MONTHS and re.fullmatch(rf"{col}\d+", k[1])
                   and int(k[1][1:]) >= LEDGER_FIRST and isinstance(a, str) and a.strip()]
        odd_cards = [(k, a) for k, a in written if a not in cards]
        gate("every card written is byte-identical to a TARJETAS string", not odd_cards, str(odd_cards[:3]))

    lost = [k for k, b, a in computed if b is not None and a is None]
    gate("no formula lost its stored result (Excel recalculated)", not lost, str(lost[:5]))

    shares = derived(after, {k for k, _, _ in computed})
    renames = [(k, b, a) for k, b, a in computed if isinstance(b, str) and relabel.get(b) == a]
    if renames:
        note(f"{len(renames)} formula result(s) show the planned rename (not totals), e.g. "
             + ", ".join(f"{s}!{c}" for (s, c), _, _ in renames[:4]))
    totals = [(k, b, a) for k, b, a in computed
              if not (k[0] == RATIO_SHEET and RATIO_CELLS.match(k[1])) and k not in shares
              and not (isinstance(b, str) and relabel.get(b) == a)]
    if shares:
        note(f"{len(shares)} shares or dates moved too (not totals; not checked), e.g. "
             + ", ".join(f"{s}!{c}" for s, c in sorted(shares)[:4]))
    numeric = [(k, b, a) for k, b, a in totals
               if isinstance(b, (int, float)) and isinstance(a, (int, float))
               and not isinstance(b, bool) and not isinstance(a, bool)]
    if moves is None:
        gate("no total moved", not totals, f"{len(totals)} moved, e.g. {totals[:3]}")
    elif moves == "any":
        note(f"{len(totals)} totals moved (several amounts; reported, not checked)")
    else:
        # "Every total that moved" is true of a change that moved none, and an
        # amount no total counts moves none (the SUMIF range trap).
        odd = [(k, b, a) for k, b, a in numeric if abs(abs(a - b) - moves) > 0.005]
        gate(f"totals moved, every one by exactly {moves:,.2f}", bool(numeric) and not odd,
             "no total moved: the amount is counted nowhere" if not numeric
             else "; ".join(f"{s}!{c} {b}->{a}" for (s, c), b, a in odd[:6]))
    for (s, c), b, a in totals[:25]:
        d = f"({a - b:+,.2f})" if (s, c) in {k for k, _, _ in numeric} else ""
        note(f"{s}!{c:<6} {snapshot.shown(b)} -> {snapshot.shown(a)} {d}")
    if len(totals) > 25:
        note(f"... and {len(totals) - 25} more")

    # ledger coverage
    ga, gb = ledger_gaps(before), ledger_gaps(after)
    worse = [(k, ga.get(k, 0.0), v) for k, v in gb.items() if abs(v) > abs(ga.get(k, 0.0)) + 0.005]
    gate("every ledger amount counted once by its month's totals, as before", not worse,
         "; ".join(f"{m} {c or '(no category)'} {b:+,.2f} -> {a:+,.2f}" for (m, c), b, a in worse[:4]))
    for (m, c), v in sorted(gb.items(), key=lambda kv: (bd.MONTHS.index(kv[0][0]), str(kv[0][1]))):
        note(f"{m} {c or '(no category)'}: RD${abs(v):,.2f} "
             + ("in the ledger but in no total" if v > 0 else "counted more than once")
             + (", as before" if abs(ga.get((m, c), 0.0) - v) <= 0.005 else ""))

    # dropdowns and structure
    va, vb = validations(before), validations(after)
    gate("dropdowns: the same cells covered, each by the same list", va == vb,
         f"{len(va):,} -> {len(vb):,} cells, {len(set(va.items()) ^ set(vb.items()))} differ")
    (na, ra), (nb, rb) = charts(before), charts(after)
    gate("charts: the same number, every series range identical", na == nb and ra == rb,
         f"{na} -> {nb} charts, {sum(ra.values())} ranges")
    gate("defined names identical", defined_names(before) == defined_names(after))
    ma, mb = sheet_meta(before), sheet_meta(after)
    gate("sheets: same names, order, visibility, tab colours, conditional-format rules", ma == mb,
         str([(a, b) for a, b in zip(ma, mb) if a != b][:3]))

    # look
    ca, cb = colour_scheme(before), colour_scheme(after)
    gate("the redesign's colour scheme is still there", ca == cb and ca is not None, f"{ca} -> {cb}")
    la, lb = looks(before), looks(after)
    rows = {(s, coordinate_to_tuple(c)[0]) for s, c in expected}
    differ = sorted(k for k in set(la) | set(lb) if la.get(k) != lb.get(k))
    outside = [k for k in differ if (k[0], coordinate_to_tuple(k[1])[0]) not in rows]
    gate("every cell looks the same outside the planned rows", not outside, str(outside[:6]))
    for k in differ[:10]:
        note(f"{k[0]}!{k[1]:<6} look changed: colour {la.get(k, [None] * 5)[4]} -> {lb.get(k, [None] * 5)[4]}")
    fonts_a, fonts_b = {v[0] for v in la.values()}, {v[0] for v in lb.values()}
    gate("every font family a cell uses is still there", fonts_a == fonts_b, str(sorted(fonts_b)))
    moved, refit = dims_moved(dims(before), dims(after))
    gate("merges, widths and fixed row heights unchanged beyond Excel's rounding", not moved,
         "; ".join(moved[:5]))
    if refit:
        note(f"rows Excel sized for itself (no fixed height): {'; '.join(refit[:5])}")

    # dashboard ETL
    ea, eb = etl(before), etl(after)
    up = {m: (ea["orphans"].get(m), v) for m, v in eb["orphans"].items() if v > (ea["orphans"].get(m) or 0) + 0.005}
    gate("orphanTotal went up nowhere", not up, str(up))
    gate("ETL warnings unchanged", ea["warnings"] == eb["warnings"], f"{len(eb['warnings'])} warnings")
    gate("debts, savings goals and cards unchanged",
         ea["debts"] == eb["debts"] and ea["savings"] == eb["savings"]
         and renamed(ea["cards"], relabel) == eb["cards"])
    note(f"RESUMEN total expenses {ea['summary']['totalExpenses']:,.2f} -> {eb['summary']['totalExpenses']:,.2f}")

    print(f"\n{sum(results)}/{len(results)} gates pass")
    return all(results)


def main():
    ap = argparse.ArgumentParser(description="Gates for a change to the workbook's data.")
    ap.add_argument("before")
    ap.add_argument("after")
    ap.add_argument("--expect", required=True, help="Sheet!Cell,... -- the cells the change types or edits")
    ap.add_argument("--moves", default=None,
                    help="the amount every dependent total must move by; 'any' when several amounts "
                         "move; omit when no total may move")
    args = ap.parse_args()
    moves = args.moves if args.moves in (None, "any") else float(args.moves)
    ok = check(args.before, args.after, snapshot.parse_expect(args.expect), moves)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
