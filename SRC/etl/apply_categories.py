# -*- coding: utf-8 -*-
"""
The 30 categories of 2027 go into a Financial workbook whose blocks are
already 25 rows (grow_blocks.py first). CATEGORIES-2027.md, phase 3.

    python3 SRC/etl/apply_categories.py 2027                 # that year's workbook, in place (backed up first)
    python3 SRC/etl/apply_categories.py --file X.xlsx [--out Y.xlsx] [--budgets B.md]
    python3 SRC/etl/apply_categories.py check X.xlsx [--before B.xlsx]   # read-only checks
    python3 SRC/etl/apply_categories.py probe X.xlsx         # test amounts on new categories, on a copy, never saved
    python3 SRC/etl/apply_categories.py pdf X.xlsx --to DIR [--months Ene,Jul]

What it writes, and nothing else:

  * `Categorias!A2:B31`: the 30 names and their GRUPO, in the order of
    ERWIN/categories_2027.json; the old GASTOS rows below are emptied with
    ClearContents (never a delete: D, F, H and J share those rows, and the
    PF_* names start at row 2). PF_Categorias measures column A by itself, so
    it becomes exactly A2:A31.
  * In each month, the name cells: the 13 Fijos in L15:L27, the 17 Variables
    in S15:S31, each copied inside Excel from its `Categorias` cell (never
    retyped); every other name cell of rows 15-39 is emptied (ClearContents
    keeps the dropdown and the format). That also ends the copy-forward name
    formulas of Feb-Dic, which showed 0.00 and put a category "0" in
    Consolidado Manual.
  * In each month, the budget cells (N, U) of rows 15-39. Every amount stays
    counted: a new category's budget in a month is the sum of that month's
    budgets of the old categories that map to it (read by name, from both
    blocks, before anything is written). In Ene it is typed: the old cell's
    own text when one old category carries it all and its text has no
    reference (10500, =1000.01+1100), else the number. In Feb-Dic it is
    =IF($B$9=TRUE,<the month before>!N<r>,0) whenever that formula gives the
    same amount (B9 read from the month), and typed as in Ene where the month
    had a budget of its own. Rows with no category: blank in Ene, the
    copy-forward formula in Feb-Dic, as the template has them.

It refuses, writing nothing, when a month is not grown, a block holds a name
that is neither one of the 30 nor one of 2026's 74, a dropped category or a
row without a name carries a budget, a budget formula has no cached value, or
the ledger holds a category that is not one of the 30 (its amount would stop
counting). Every amount, old -> new, goes into the budgets report.

Safe to run again: everything above is computed from the file being changed
(a new name maps to itself), so on a file already done the plan is empty and
nothing is written. The promotion re-runs it on a fresh copy of the live file.

Windows only: Excel makes the edits in an instance of its own (DispatchEx),
with a watchdog; the workbook is only read with openpyxl.
"""

import argparse
import datetime as dt
import os
import re
import shutil
import sys
import tempfile
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [REPO, HERE]
import ymir_paths  # noqa: E402
import categories as cats_json  # noqa: E402
import grow_blocks as gb  # noqa: E402
from build_data import MONTHS, read_copy  # noqa: E402

FIRST, LAST, TOTAL = gb.FIRST, gb.NEW_LAST, gb.NEW_TOTAL     # 15, 39, 40
ROWS = tuple(range(FIRST, LAST + 1))
COLS = {"fijos": ("L", "N"), "variables": ("S", "U")}       # name, budget
CAT_SHEET, LIST_NAME = "Categorias", "PF_Categorias"
CAT_FIRST = 2                    # Categorias!A2 is the first category
LEDGER_ROWS = (31, 274)          # what the P/W SUMIFs read (B31 is the ledger's header)
LEDGER_HEADER = "CATEGORÍA"
CONST_RE = re.compile(r"^=[\d\s.+\-*/()]+$")
EPS = 0.005


class Refused(ValueError):
    """The file is not in a state this step can change safely; nothing is written."""


# ------------------------------------------------------------------ the 30 (pure)


def layout():
    """[(name, block, row, name col, budget col, Categorias row)] in JSON order."""
    order = {n: CAT_FIRST + i for i, n in enumerate(cats_json.categories())}
    out = []
    for b, names in cats_json.blocks().items():
        nc, bc = COLS[b]
        out += [(n, b, FIRST + i, nc, bc, order[n]) for i, n in enumerate(names)]
    return out


def check_source():
    """The JSON fits the blocks, and a new name that is also an old one maps to
    itself (otherwise a re-run on a finished file would map it a second time)."""
    lay = layout()
    for b in cats_json.BLOCKS:
        n = sum(1 for x in lay if x[1] == b)
        if n > len(ROWS):
            raise Refused(f"{b}: {n} categories do not fit in {len(ROWS)} rows")
    mp = cats_json._data()["map"]
    bad = [n for n in cats_json.categories() if n in mp and mp[n] != n]
    if bad:
        raise Refused(f"new names that the map sends elsewhere: {bad}")
    return lay


def target(name, new_names=None, mapping=None):
    """The 2027 category an existing name counts under: itself when it is one
    of the 30, else its map entry (None: dropped). Unknown names raise."""
    new_names = set(cats_json.categories()) if new_names is None else new_names
    mapping = cats_json._data()["map"] if mapping is None else mapping
    if name in new_names:
        return name
    if name in mapping:
        return mapping[name]
    raise Refused(f"not one of the 30 nor one of 2026's 74: {name!r}")


def is_blank(v):
    return v is None or v == "" or (isinstance(v, (int, float)) and not isinstance(v, bool) and v == 0)


def num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def is_constant(raw):
    """A budget whose text can move to another row as it is: a number, or a
    formula of numbers only (=1000.01+1100). A formula with a reference never."""
    if isinstance(raw, bool):
        return False
    if isinstance(raw, (int, float)):
        return True
    return isinstance(raw, str) and bool(CONST_RE.match(raw))


def copy_formula(prev, col, row):
    return f"=IF($B$9=TRUE,{prev}!{col}{row},0)"


def _clean(x):
    x = round(x, 6)
    return int(x) if x == int(x) else x


def typed(parts, value):
    """What a typed budget cell holds: the one old cell's own text when it
    carries the whole amount and has no reference, else the number."""
    carrying = [p for p in parts if abs(num(p["value"])) > EPS / 10]
    if len(carrying) == 1 and is_constant(carrying[0]["raw"]):
        return carrying[0]["raw"]
    return _clean(value)


def plan_month(sheet, prev, cells, b9, prev_values, lay=None, new_names=None, mapping=None):
    """What one month's name and budget cells must hold.

    cells: [{"block", "row", "name" (shown), "raw" (budget formula or value),
    "value" (budget cached)}] for rows 15-39 of both blocks. prev: the month
    before (None for Ene); prev_values: {new name: budget} planned for it; b9:
    the month's B9 (copy the budget from the month before).

    Returns {"want": {coord: content}, "values": {new name: amount},
    "lines": [(new name, block, row, amount, mode, parts)]}, mode one of
    "typed", "copy". Raises Refused for anything that would lose an amount."""
    lay = lay or layout()
    contrib, problems = defaultdict(list), []
    for c in cells:
        n = c["name"]
        raw, val = c["raw"], c["value"]
        if isinstance(raw, str) and raw.startswith("=") and val is None:
            problems.append(f"{sheet}!{COLS[c['block']][1]}{c['row']} has no cached value ({raw})")
            continue
        if is_blank(n):
            if abs(num(val)) > EPS:
                problems.append(f"{sheet}!{COLS[c['block']][1]}{c['row']}: budget {val} on a row without a category")
            continue
        try:
            t = target(n, new_names, mapping)
        except Refused as e:
            problems.append(f"{sheet}!{COLS[c['block']][0]}{c['row']}: {e}")
            continue
        if t is None:
            if abs(num(val)) > EPS:
                problems.append(f"{sheet}: {n} is dropped in 2027 but carries a budget of {val}")
            continue
        contrib[t].append({**c, "coord": f"{COLS[c['block']][1]}{c['row']}"})
    if problems:
        raise Refused("; ".join(problems))
    want, values, lines = {}, {}, []
    used = set()
    for name, block, row, nc, bc, cat_row in lay:
        used.add((nc, row))
        parts = contrib.get(name, [])
        value = sum(num(p["value"]) for p in parts)
        want[f"{nc}{row}"] = ("name", name, cat_row)
        if prev is None:
            content, mode = typed(parts, value), "typed"
        else:
            expected = prev_values[name] if b9 is True else 0.0
            if abs(value - expected) < EPS:
                content, mode = copy_formula(prev, bc, row), "copy"
            else:
                content, mode = typed(parts, value), "typed"
        want[f"{bc}{row}"] = content
        values[name] = value
        lines.append((name, block, row, value, mode, parts))
    for block, (nc, bc) in COLS.items():
        for row in ROWS:
            if (nc, row) in used:
                continue
            want[f"{nc}{row}"] = None
            want[f"{bc}{row}"] = None if prev is None else copy_formula(prev, bc, row)
    return {"want": want, "values": values, "lines": lines}


def same(have, want):
    """A cell's content (formula text or value) against what the plan wants."""
    if isinstance(want, tuple):                       # ("name", text, row)
        want = want[1]
    if want is None:
        return have is None or have == ""
    if isinstance(want, (int, float)) and isinstance(have, (int, float)) and not isinstance(have, bool):
        return abs(float(want) - float(have)) < 1e-9
    return have == want


def month_writes(get, want):
    """{coord: content} of the cells that differ."""
    return {coord: w for coord, w in want.items() if not same(get(coord), w)}


def plan_categorias(rows, lay=None):
    """rows: [(A, B)] of Categorias from row 2 down to the last non-empty
    one. Returns {"write": bool, "clear_to": last old row, "want": [(name,
    group)]}."""
    lay = lay or layout()
    groups = cats_json.groups()
    want = [(n, groups[n]) for n in cats_json.categories()]
    have = [(a, b) for a, b in rows]
    while have and have[-1] == (None, None):
        have.pop()
    names_now = {a for a, _ in have if a not in (None, "")}
    missing = [n for n in cats_json.categories() if n in cats_json._data()["map"] and n not in names_now]
    if missing:
        raise Refused(f"unchanged names not found byte for byte in {CAT_SHEET}!A: {missing}")
    return {"write": have != want, "clear_to": CAT_FIRST + len(have) - 1, "want": want}


def ledger_strays(values, new_names=None):
    """Ledger categories that are not one of the 30: [(row, value)]."""
    new_names = set(cats_json.categories()) if new_names is None else new_names
    out = []
    for r, v in values:
        if v in (None, ""):
            continue
        if r == LEDGER_ROWS[0] and isinstance(v, str) and v.strip().upper() == LEDGER_HEADER:
            continue
        if v not in new_names:
            out.append((r, v))
    return out


# ------------------------------------------------------------------ plan (openpyxl)


def _text(v):
    from new_year import formula_text
    f = formula_text(v)
    return f if f is not None else v


def plan_workbook(path):
    """Everything the step would write, read from `path` (through a copy).
    {"categorias", "months": [{"sheet", "writes", "values", "lines", "b9"}],
    "before": {sheet: {"N40", "U40", "G22"}}}. Raises Refused."""
    import openpyxl
    lay = check_source()
    copy = read_copy(path)
    wf = openpyxl.load_workbook(copy)
    wv = openpyxl.load_workbook(copy, data_only=True)
    try:
        cs = wf[CAT_SHEET]
        last = max([r for r in range(CAT_FIRST, cs.max_row + 1)
                    if cs.cell(r, 1).value not in (None, "") or cs.cell(r, 2).value not in (None, "")] or [CAT_FIRST - 1])
        cat = plan_categorias([(cs.cell(r, 1).value, cs.cell(r, 2).value) for r in range(CAT_FIRST, last + 1)], lay)
        months, prev_values, strays, problems = [], None, [], []
        for i, m in enumerate(MONTHS):
            ws, vs = wf[m], wv[m]
            try:
                state = gb.block_state(lambda c, ws=ws: _text(ws[c].value))
            except ValueError as e:
                raise Refused(f"{m}: {e}") from None
            if state != "grown":
                raise Refused(f"{m}: the blocks are not grown yet (run grow_blocks.py first)")
            cells = []
            for block, (nc, bc) in COLS.items():
                for r in ROWS:
                    cells.append({"block": block, "row": r, "name": vs[f"{nc}{r}"].value,
                                  "raw": _text(ws[f"{bc}{r}"].value), "value": vs[f"{bc}{r}"].value})
            strays += [(m, r, v) for r, v in ledger_strays(
                [(r, vs[f"B{r}"].value) for r in range(LEDGER_ROWS[0], LEDGER_ROWS[1] + 1)])]
            b9 = vs["B9"].value
            try:
                p = plan_month(m, MONTHS[i - 1] if i else None, cells, b9, prev_values, lay)
            except Refused as e:
                problems.append(str(e))
                prev_values = None
                continue
            writes = month_writes(lambda c, ws=ws: _text(ws[c].value), p["want"])
            months.append({"sheet": m, "writes": writes, "values": p["values"], "lines": p["lines"],
                           "b9": b9, "want": p["want"]})
            prev_values = p["values"]
        if strays:
            problems.append("the ledger holds categories that are not one of the 30 (their amounts would stop "
                            "counting): " + ", ".join(f"{m}!B{r} {v!r}" for m, r, v in strays[:10]))
        if problems:
            raise Refused(" | ".join(problems))
        before = {m: {k: num(wv[m][k].value) for k in ("N40", "U40", "G22")} for m in MONTHS}
        return {"categorias": cat, "months": months, "before": before}
    finally:
        wf.close()
        wv.close()


def nothing_to_do(plan):
    return not plan["categorias"]["write"] and not any(m["writes"] for m in plan["months"])


# ------------------------------------------------------------------ the budgets report


def _amount(x):
    return f"{x:,.2f}"


def _part(p):
    raw = p["raw"]
    shown = _amount(num(p["value"]))
    if isinstance(raw, str) and raw.startswith("=") and not is_constant(raw):
        how = "via the copy formula"
    elif isinstance(raw, str):
        how = raw
    else:
        how = None
    return f"{p['name']} ({p['coord']}) {shown}" + (f" [{how}]" if how and how != shown.replace(",", "") else "")


def budgets_report(plan, source, after=None):
    """Markdown: Ene's old -> new table, then per month what is typed and what
    copies the month before, and the block totals before and after."""
    out = [f"# 2027 budgets, old categories -> new", "",
           f"Source: `{source}`, read {dt.datetime.now():%Y-%m-%d %H:%M} before the change. "
           "Each new category's budget is the sum of that month's budgets of the old categories that map to it "
           "(by name, from both blocks). Not in git: it holds amounts.", ""]
    for mp in plan["months"]:
        m = mp["sheet"]
        if m == MONTHS[0]:
            out += [f"## {m} (typed)", "", "| # | Block | New category | Amount | = old |", "|---|---|---|---:|---|"]
            for i, (name, block, row, value, mode, parts) in enumerate(mp["lines"], 1):
                src = " + ".join(_part(p) for p in parts) or "nothing mapped: 0"
                out.append(f"| {i} | {block} {COLS[block][1]}{row} | {name} | {_amount(value)} | {src} |")
            out.append("")
            continue
        typed_l = [x for x in mp["lines"] if x[4] == "typed"]
        out += [f"## {m} (B9 {mp['b9']}): {len(mp['lines']) - len(typed_l)} copy the month before, "
                f"{len(typed_l)} typed", ""]
        for name, block, row, value, mode, parts in typed_l:
            src = " + ".join(_part(p) for p in parts) or "nothing mapped"
            out.append(f"- {COLS[block][1]}{row} {name}: **{_amount(value)}** = {src}")
        out.append("")
    out += ["## Block totals per month", "",
            "| Month | Fijos N40 before | after | Variables U40 before | after | G22 before | after |",
            "|---|---:|---:|---:|---:|---:|---:|"]
    for m in MONTHS:
        b = plan["before"][m]
        fij = sum(x[3] for x in next(mp for mp in plan["months"] if mp["sheet"] == m)["lines"] if x[1] == "fijos")
        var = sum(x[3] for x in next(mp for mp in plan["months"] if mp["sheet"] == m)["lines"] if x[1] == "variables")
        a = (after or {}).get(m)
        out.append(f"| {m} | {_amount(b['N40'])} | {_amount(a['N40'] if a else fij)} | {_amount(b['U40'])} | "
                   f"{_amount(a['U40'] if a else var)} | {_amount(b['G22'])} | {_amount(a['G22']) if a else '(after the run)'} |")
    out += ["", "The block totals move because some categories change block (for example Servicios Hogar, "
            "Suscripciones and Combustible are Fijos now; Uñas and the medical ones are Variables). "
            "N40 + U40 and G22 stay the same in every month.", ""]
    return "\n".join(out)


# ------------------------------------------------------------------ Excel


def apply_with_excel(xl, plan, log=print):
    """[(ok, message)] measured in the same Excel after the writes."""
    res = []
    wb = xl.wb
    cs = wb.Worksheets(CAT_SHEET)
    cat = plan["categorias"]
    if cat["write"]:
        band = [cs.Range("A2").Interior.Color]
        g0 = cs.Range("B2").Value
        r = 3
        while cs.Range(f"B{r}").Value not in (None, "") and r < 200:
            if cs.Range(f"B{r}").Value != g0:
                band.append(cs.Range(f"A{r}").Interior.Color)
                break
            r += 1
        n = len(cat["want"])
        if cat["clear_to"] > CAT_FIRST + n - 1:
            cs.Range(f"A{CAT_FIRST + n}:B{cat['clear_to']}").ClearContents()
        b, prev_group = len(band) - 1, None
        for i, (name, group) in enumerate(cat["want"], start=CAT_FIRST):
            cs.Range(f"A{i}").Value = name
            cs.Range(f"B{i}").Value = group
            if len(band) == 2:
                if group != prev_group:
                    b, prev_group = 1 - b, group
                cs.Range(f"A{i}:B{i}").Interior.Color = band[b]
        xl.tick()
        log(f"  {CAT_SHEET}: A{CAT_FIRST}:B{CAT_FIRST + n - 1} written ({n}), "
            f"A{CAT_FIRST + n}:B{cat['clear_to']} emptied")
    addr = wb.Names(LIST_NAME).RefersToRange.Address
    want_addr = f"$A${CAT_FIRST}:$A${CAT_FIRST + len(cat['want']) - 1}"
    res.append((addr == want_addr, f"{LIST_NAME} measures {addr} (want {want_addr})"))
    for mp in plan["months"]:
        ws = wb.Worksheets(mp["sheet"])
        for coord, w in mp["writes"].items():
            rng = ws.Range(coord)
            if w is None:
                rng.ClearContents()
            elif isinstance(w, tuple):                         # a name: from Categorias, inside Excel
                rng.Value = cs.Range(f"A{w[2]}").Value
            elif isinstance(w, str):
                rng.Formula = w
            else:
                rng.Value = w
        xl.tick()
        log(f"  {mp['sheet']}: {len(mp['writes'])} cells written")
    xl.app.Calculate()
    # Each name cell holds exactly the Categorias string, and is valid for its dropdown.
    bad = []
    for mp in plan["months"]:
        ws = wb.Worksheets(mp["sheet"])
        for coord, w in mp["want"].items():
            if isinstance(w, tuple):
                c = ws.Range(coord)
                if c.Value != w[1] or c.Value != cs.Range(f"A{w[2]}").Value or not c.Validation.Value:
                    bad.append(f"{mp['sheet']}!{coord}")
    res.append((not bad, "every block name is its Categorias string and passes its dropdown"
                + (f" -- {bad[:5]}" if bad else "")))
    return res


def write_budgets(plan, source, budgets, after=None):
    """The budgets report, only for a run that changes the file: a re-run on a
    finished file would replace the real old -> new table with "X = X"."""
    if not budgets or nothing_to_do(plan):
        return False
    with open(budgets, "w", encoding="utf-8") as f:
        f.write(budgets_report(plan, source, after))
    return True


def run(path, out=None, budgets=None, log=print):
    """Apply to `path` (written to `out`, default in place after a backup).
    Returns (output path or None when nothing was to do, results, plan)."""
    import redesign_cards as rc
    out = out or path
    plan = plan_workbook(path)
    for mp in plan["months"]:
        typed_n = sum(1 for x in mp["lines"] if x[4] == "typed")
        log(f"  {mp['sheet']}: {len(mp['writes'])} cells to write; budgets {typed_n} typed, "
            f"{len(mp['lines']) - typed_n} copy the month before")
    log(f"  {CAT_SHEET}: " + ("to rewrite" if plan["categorias"]["write"] else "already the 30"))
    if write_budgets(plan, path, budgets):
        log(f"  budgets report: {budgets}")
    if nothing_to_do(plan):
        log("Nothing to do: Categorias and every month already hold the 30 categories. Nothing written "
            "(the budgets report from the run that did it is left as it is).")
        return None, [], plan
    work = tempfile.mkdtemp(prefix="ymir_cats_")
    edit = os.path.join(work, "edit.xlsx")
    shutil.copy2(read_copy(path), edit)
    with rc.Excel(edit, log=log) as xl:
        res = apply_with_excel(xl, plan, log)
        xl.wb.Worksheets(MONTHS[0]).Activate()
        xl.save()
    if os.path.abspath(out) == os.path.abspath(path):
        kept = backup(path)
        log(f"  kept the file before the change: {kept}")
    shutil.copy2(edit, out)
    shutil.rmtree(work, ignore_errors=True)
    log(f"Wrote {out}")
    return out, res, plan


def backup(path):
    folder = ymir_paths.backups_dir()
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, f"PRE-CATEGORIES {dt.datetime.now():%Y-%m-%d %H%M%S} {os.path.basename(path)}")
    shutil.copy2(path, dest)
    return dest


# ------------------------------------------------------------------ check (openpyxl, read-only)

# Cells this step may change, besides what Excel recalculates.
def allowed_input(sheet, coord):
    from openpyxl.utils.cell import coordinate_from_string
    col, row = coordinate_from_string(coord)
    if sheet == CAT_SHEET:
        return col in ("A", "B") and row >= CAT_FIRST
    if sheet in MONTHS:
        return col in ("L", "N", "S", "U") and FIRST <= row <= LAST
    return False


def spill_cells():
    """Cells filled by a dynamic array's spill (openpyxl reads them as plain
    values): Consolidado Manual's column A below its VSTACK in A2."""
    return {("Consolidado Manual", f"A{r}") for r in range(3, 200)}


def diff_report(before, after):
    """[(ok, message)]: every input that changed is one this step owns or a
    spill Excel recalculated; lists the recalculated results by sheet."""
    from snapshot import diff_cells, formula_text
    # Two copies of our own: read_copy() always writes the same temp file, so
    # two of its paths would be one file.
    work = tempfile.mkdtemp(prefix="ymir_cats_diff_")
    try:
        b_copy, a_copy = os.path.join(work, "before.xlsx"), os.path.join(work, "after.xlsx")
        shutil.copy2(before, b_copy)
        shutil.copy2(after, a_copy)
        inputs, computed, added, removed = diff_cells(b_copy, a_copy)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    spill = spill_cells()
    owned, spilled, other = [], [], []
    for (sheet, coord), b, a in inputs:
        if allowed_input(sheet, coord):
            owned.append((sheet, coord))
        elif sheet == "Consolidado Manual" and coord == "A2" and \
                re.sub(r"^\{[^}]*\}", "", str(formula_text(b))) == re.sub(r"^\{[^}]*\}", "", str(formula_text(a))):
            spilled.append((sheet, coord))                # the same VSTACK; only its spill size moved
        elif (sheet, coord) in spill and not (isinstance(b, str) and b.startswith("=")) \
                and not (isinstance(a, str) and a.startswith("=")):
            spilled.append((sheet, coord))
        else:
            other.append(f"{sheet}!{coord}: {formula_text(b)!r} -> {formula_text(a)!r}")
    by_sheet = defaultdict(int)
    for (sheet, _), _, _ in computed:
        by_sheet[sheet] += 1
    by_owned = defaultdict(int)
    for s, _ in owned:
        by_owned[s] += 1
    res = [(not other and not added and not removed,
            f"cell diff against the file before: {len(owned)} inputs changed, all owned by this step "
            f"({', '.join(f'{s} {n}' for s, n in by_owned.items())}); {len(spilled)} Consolidado Manual "
            f"spill cells recalculated by Excel"
            + (f" -- {len(other)} OTHER inputs changed: {other[:6]}" if other else "")
            + (f" -- sheets added {added} removed {removed}" if added or removed else "")),
           (True, f"results recalculated by Excel: {sum(by_sheet.values())} "
            f"({', '.join(f'{s} {n}' for s, n in by_sheet.items())})")]
    return res


def check(path, before=None, plan_before=None):
    """[(ok, message)] for a file the step has run on; with `before`, also
    the amounts and the cell diff against it."""
    import openpyxl
    res = []

    def ok(cond, msg):
        res.append((bool(cond), msg))

    lay = check_source()
    names = cats_json.categories()
    groups = cats_json.groups()
    copy = read_copy(path)
    wf = openpyxl.load_workbook(copy)
    wv = openpyxl.load_workbook(copy, data_only=True)
    cs = wf[CAT_SHEET]
    col_a = [cs.cell(r, 1).value for r in range(CAT_FIRST, 1001)]
    col_b = [cs.cell(r, 2).value for r in range(CAT_FIRST, 1001)]
    n = len(names)
    ok(col_a[:n] == names and all(v in (None, "") for v in col_a[n:]),
       f"{CAT_SHEET}!A{CAT_FIRST}:A{CAT_FIRST + n - 1}: the {n} names byte-equal to the JSON, nothing below")
    ok(col_b[:n] == [groups[x] for x in names] and all(v in (None, "") for v in col_b[n:]),
       f"{CAT_SHEET}!B: each name's GRUPO, nothing below")
    dn = wf.defined_names.get(LIST_NAME)
    ok(dn is not None and dn.attr_text == "OFFSET(Categorias!$A$2,0,0,MAX(1,COUNTA(Categorias!$A$2:$A$1000)),1)"
       and sum(1 for v in col_a if v not in (None,)) == n,
       f"{LIST_NAME} = {dn.attr_text if dn else None}, COUNTA = {sum(1 for v in col_a if v is not None)}")
    plan_values = {}
    if plan_before:
        plan_values = {mp["sheet"]: mp["values"] for mp in plan_before["months"]}
    listed = set(names)
    for i, m in enumerate(MONTHS):
        ws, vs = wf[m], wv[m]
        wrong, dup, seen = [], [], set()
        for name, block, row, nc, bc, cat_row in lay:
            if ws[f"{nc}{row}"].value != name:
                wrong.append(f"{nc}{row}={ws[f'{nc}{row}'].value!r}")
        for block, (nc, bc) in COLS.items():
            for r in ROWS:
                v = vs[f"{nc}{r}"].value
                if v in (None, ""):
                    continue
                if v in seen:
                    dup.append(v)
                seen.add(v)
                if v not in listed:
                    wrong.append(f"{nc}{r}={v!r} not in {LIST_NAME}")
        extra = [f"{nc}{r}" for nc, last in (("L", FIRST + 12), ("S", FIRST + 16)) for r in range(last + 1, LAST + 1)
                 if ws[f"{nc}{r}"].value not in (None, "")]
        ok(not wrong and not dup and not extra,
           f"{m}: L15:L27 the 13 Fijos, S15:S31 the 17 Variables, byte-equal; names unique and in {LIST_NAME}; "
           f"the other name cells blank" + (f" -- {(wrong + dup + extra)[:5]}" if wrong or dup or extra else ""))
        nocache = [f"{bc}{r}" for _, (nc, bc) in COLS.items() for r in ROWS
                   if isinstance(_text(ws[f"{bc}{r}"].value), str) and str(_text(ws[f"{bc}{r}"].value)).startswith("=")
                   and vs[f"{bc}{r}"].value is None]
        ok(not nocache, f"{m}: every budget formula has a cached value" + (f" -- {nocache[:5]}" if nocache else ""))
        prev = MONTHS[i - 1] if i else None
        shape = []
        for _, block, row, nc, bc, _ in lay:
            f = _text(ws[f"{bc}{row}"].value)
            if isinstance(f, str) and f.startswith("=") and not is_constant(f) \
                    and (prev is None or f != copy_formula(prev, bc, row)):
                shape.append(f"{bc}{row} {f}")
        for _, (nc, bc) in COLS.items():
            used = {r for _, _, r, c, _, _ in lay if c == nc}
            for r in ROWS:
                if r in used:
                    continue
                f = _text(ws[f"{bc}{r}"].value)
                if f != (None if prev is None else copy_formula(prev, bc, r)):
                    shape.append(f"{bc}{r} {f!r}")
        ok(not shape, f"{m}: budgets are typed or " + ("—" if prev is None else f"=IF($B$9=TRUE,{prev}!N/U<r>,0) on "
                                                       "their own row") + "; rows without a category "
           + ("blank" if prev is None else "copy the month before") + (f" -- {shape[:4]}" if shape else ""))
        if m in plan_values:
            off = {}
            for name, block, row, nc, bc, _ in lay:
                got = num(vs[f"{bc}{row}"].value)
                if abs(got - plan_values[m][name]) > EPS:
                    off[name] = (got, plan_values[m][name])
            ok(not off, f"{m}: each new category's budget, as Excel computes it, is the planned sum of its old ones"
               + (f" -- {list(off.items())[:4]}" if off else ""))
        if before:
            b = plan_before["before"][m] if plan_before else None
            if b:
                a = {k: num(vs[k].value) for k in ("N40", "U40", "G22")}
                ok(abs((a["N40"] + a["U40"]) - (b["N40"] + b["U40"])) < EPS and abs(a["G22"] - b["G22"]) < EPS,
                   f"{m}: budget N40+U40 {_amount(a['N40'] + a['U40'])} and G22 {_amount(a['G22'])} as before "
                   f"(Fijos {_amount(b['N40'])} -> {_amount(a['N40'])}, Variables {_amount(b['U40'])} -> {_amount(a['U40'])})")
    strays = [(m, r, v) for m in MONTHS for r, v in ledger_strays(
        [(r, wv[m][f"B{r}"].value) for r in range(LEDGER_ROWS[0], LEDGER_ROWS[1] + 1)])]
    ok(not strays, f"the ledger holds only the 30 (or nothing)" + (f" -- {strays[:4]}" if strays else ""))
    a2 = [wv["Consolidado Manual"][f"A{r}"].value for r in range(2, 200)]
    a2 = [v for v in a2 if v not in (None, "")]
    ok(sorted(a2) == sorted(names), f"Consolidado Manual lists exactly the 30 ({len(a2)})"
       + ("" if sorted(a2) == sorted(names) else f" -- {sorted(set(a2) ^ set(names))[:5]}"))
    wf.close()
    wv.close()
    # The blocks, as phase 2 left them: totals 15-39 in row 40, SUMIFs on their own row, dropdowns, charts.
    res += [(g, "grow_blocks: " + msg) for g, msg in gb.check(path)]
    if before:
        res += diff_report(before, path)
    # Idempotent: a second run would write nothing.
    try:
        again = plan_workbook(path)
        ok(nothing_to_do(again), "a second run would write nothing"
           + ("" if nothing_to_do(again) else f" -- {[(x['sheet'], list(x['writes'])[:4]) for x in again['months'] if x['writes']][:3]}"))
    except Refused as e:
        ok(False, f"a second run refuses: {e}")
    return res


# ------------------------------------------------------------------ probe and pdf (Excel, never saved)

PROBES = (  # (month, Fijos category, Variables category)
    ("Ene", "🌮 Comida callejera", "🧳 Gastos de viaje"),
    ("Jul", "🛵 Combustible y peajes", "🏨 Alojamiento"),
)
PROBE_AMOUNTS = (1234.56, 789.01)
OLD_NAME = "🚗 Delivery"          # an old name: the ledger dropdown must refuse it now


def probe(path, log=print):
    """[(ok, message)]: a test amount on a new category in each block moves
    its row, the block total, I26, RESUMEN and Consolidado by it; G22 stays.
    On a copy in an Excel of our own, closed without saving."""
    import redesign_cards as rc
    res = []
    lay = {x[0]: x for x in layout()}
    work = tempfile.mkdtemp(prefix="ymir_cats_probe_")
    scratch = os.path.join(work, "probe.xlsx")
    shutil.copy2(read_copy(path), scratch)
    with rc.Excel(scratch, log=log) as xl:
        wb = xl.wb
        xl.app.Calculation = -4105
        cats = wb.Worksheets(CAT_SHEET)
        resumen = wb.Worksheets("RESUMEN")
        cm = wb.Worksheets("Consolidado Manual")
        for m, fname, vname in PROBES:
            ws = wb.Worksheets(m)
            idx = MONTHS.index(m)
            _, _, fr, _, _, fcat = lay[fname]
            _, _, vr, _, _, vcat = lay[vname]
            ledger = next(r for r in range(32, 270) if ws.Range(f"B{r}").Value in (None, "")
                          and ws.Range(f"E{r}").Value in (None, "") and ws.Range(f"B{r + 1}").Value in (None, ""))
            watch = {f"P{fr}": (ws, f"P{fr}"), f"W{vr}": (ws, f"W{vr}"), "P40": (ws, "P40"), "W40": (ws, "W40"),
                     "G22": (ws, "G22"), "I26": (ws, "I26"),
                     f"RESUMEN!M{13 + 2 * idx}": (resumen, f"M{13 + 2 * idx}"), "RESUMEN!F6": (resumen, "F6")}
            xl.app.Calculate()
            base = {k: gb._n(s.Range(a)) for k, (s, a) in watch.items()}
            ws.Range(f"B{ledger}").Value = OLD_NAME
            old_refused = not ws.Range(f"B{ledger}").Validation.Value
            ws.Range(f"B{ledger}").Value = cats.Range(f"A{fcat}").Value       # from the list, never retyped
            ws.Range(f"E{ledger}").Value = PROBE_AMOUNTS[0]
            ws.Range(f"B{ledger + 1}").Value = cats.Range(f"A{vcat}").Value
            ws.Range(f"E{ledger + 1}").Value = PROBE_AMOUNTS[1]
            valid = ws.Range(f"B{ledger}").Validation.Value and ws.Range(f"B{ledger + 1}").Validation.Value
            xl.app.Calculate()
            xl.tick()
            got = {k: gb._n(s.Range(a)) - base[k] for k, (s, a) in watch.items()}
            spent = sum(PROBE_AMOUNTS)
            want = {f"P{fr}": PROBE_AMOUNTS[0], f"W{vr}": PROBE_AMOUNTS[1], "P40": PROBE_AMOUNTS[0],
                    "W40": PROBE_AMOUNTS[1], "G22": 0.0, "I26": spent,
                    f"RESUMEN!M{13 + 2 * idx}": spent, "RESUMEN!F6": spent}
            off = {k: round(got[k], 2) for k in want if abs(got[k] - want[k]) > EPS}
            res.append((not off and valid and old_refused,
                        f"{m}: {PROBE_AMOUNTS[0]} on {fname} and {PROBE_AMOUNTS[1]} on {vname} (ledger rows "
                        f"{ledger}-{ledger + 1}, names from {CAT_SHEET}): " + ", ".join(f"{k} +{round(got[k], 2)}" for k in want)
                        + f"; the ledger dropdown takes them{'' if valid else ' -- NOT'} and refuses {OLD_NAME}"
                        + ("" if old_refused else " -- NOT") + (f" -- off: {off}" if off else "")))
            found = {}
            for rr in range(2, 120):
                v = cm.Range(f"A{rr}").Value
                if v in (fname, vname):
                    found[v] = gb._n(cm.Range(f"D{rr}"))
            res.append((abs((found.get(fname) or 0) - PROBE_AMOUNTS[0]) < EPS
                        and abs((found.get(vname) or 0) - PROBE_AMOUNTS[1]) < EPS,
                        f"{m}: Consolidado Manual has both with their amounts {found}"))
            for lr in (ledger, ledger + 1):
                ws.Range(f"B{lr}").MergeArea.ClearContents()
                ws.Range(f"E{lr}").MergeArea.ClearContents()
            xl.app.Calculate()
            after = {k: gb._n(s.Range(a)) for k, (s, a) in watch.items()}
            res.append((all(abs(after[k] - base[k]) < EPS for k in base),
                        f"{m}: probe undone in the session, every watched total back where it was"))
        xl.wb.Saved = True
    shutil.rmtree(work, ignore_errors=True)
    res.append((True, "the probe ran on a throwaway copy, closed without saving: the file was not written"))
    return res


# ------------------------------------------------------------------ main


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    default_budgets = os.path.join(ymir_paths.data_root(), "BUDGETS-2027.md")
    if len(sys.argv) >= 2 and sys.argv[1] in ("check", "probe", "pdf"):
        cmd = sys.argv[1]
        cp = argparse.ArgumentParser(prog=f"apply_categories.py {cmd}")
        cp.add_argument("file")
        cp.add_argument("--before", help="check: the file before the run")
        cp.add_argument("--to", help="pdf: the folder for the PDFs")
        cp.add_argument("--months", default="Ene,Jul", help="pdf: which months (comma-separated)")
        a = cp.parse_args(sys.argv[2:])
        if cmd == "check":
            pb = plan_workbook(a.before) if a.before else None
            sys.exit(0 if gb.report(check(a.file, a.before, pb)) else 1)
        if cmd == "probe":
            sys.exit(0 if gb.report(probe(a.file)) else 1)
        if not a.to:
            cp.error("pdf needs --to")
        gb.export_pdfs(a.file, a.to, months=a.months.split(","))
        sys.exit(0)
    ap = argparse.ArgumentParser(description="The 30 categories of 2027 into a workbook (see the docstring).")
    ap.add_argument("year", type=int, nargs="?", help="the workbook's year, e.g. 2027")
    ap.add_argument("--file", help="a workbook by path instead of by year")
    ap.add_argument("--out", help="write here instead of in place")
    ap.add_argument("--budgets", default=default_budgets, help=f"the budgets report (default {default_budgets})")
    a = ap.parse_args()
    path = a.file or (ymir_paths.workbook_for_year(a.year) if a.year else None)
    if not path or not os.path.exists(path):
        ap.error("name a year whose workbook exists, or --file")
    if (ymir_paths.workbook_year(path) or 9999) < cats_json.FIRST_YEAR and not a.out:
        ap.error(f"{os.path.basename(path)} is before {cats_json.FIRST_YEAR}; it keeps its categories")
    work = tempfile.mkdtemp(prefix="ymir_cats_before_")
    before = os.path.join(work, "before.xlsx")
    shutil.copy2(read_copy(path), before)
    print(f"The 2027 categories into {path}:")
    try:
        out, res, plan = run(path, a.out, a.budgets)
    except Refused as e:
        print(f"REFUSED, nothing written: {e}")
        shutil.rmtree(work, ignore_errors=True)
        sys.exit(2)
    target_file = out or path     # nothing written (None): the input is what to check
    print("\nChecking:")
    good = gb.report(res + check(target_file, before if out else None, plan if out else None))
    if out and a.budgets:
        import openpyxl
        wv = openpyxl.load_workbook(read_copy(target_file), data_only=True)
        after = {m: {k: num(wv[m][k].value) for k in ("N40", "U40", "G22")} for m in MONTHS}
        wv.close()
        write_budgets(plan, path, a.budgets, after)
    shutil.rmtree(work, ignore_errors=True)
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()
