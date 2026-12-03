# -*- coding: utf-8 -*-
"""
Gastos Fijos and Gastos Variables grow from 19 rows to 25 in every month of
a Financial workbook (2027 on): rows 15-39, totals in row 40 (were 15-33 and
34). CATEGORIES-2027.md, phase 2.

    python3 SRC/etl/grow_blocks.py 2027                 # that year's workbook, in place (backed up first)
    python3 SRC/etl/grow_blocks.py --file X.xlsx [--out Y.xlsx]
    python3 SRC/etl/grow_blocks.py check X.xlsx [--before B.xlsx]   # read-only checks
    python3 SRC/etl/grow_blocks.py probe X.xlsx         # a test amount in the new rows, on a copy, never saved
    python3 SRC/etl/grow_blocks.py pdf X.xlsx --to DIR  # each month to PDF, to look at

How. In each month, Excel inserts six cells *inside* the blocks: L33:X38,
shifting down. Only columns L to X move (the two blocks, their currency
markers and the gutter X), so the ledger (B:K), Abono a Ahorros and Abono a
Deudas (Z:AD), the card block (AJ:AR) and the charts at the top stay where
they are; what sits below the blocks (Libro del mes, Gastos NO planificados,
the shopping list and the logo) moves down six rows with them. Because the
insert falls inside every range that ends at row 33, Excel itself grows them:
the totals (SUM 15:33 -> 15:39), G22 and I26 (row 34 -> 40), Consolidado
Manual (its VSTACK and SUMIFs), the doughnuts' series, the conditional formats
and the category dropdown. An insert at row 34 would move the totals but
leave them adding 15-33, and money in the new rows would count nowhere.

Then the six new rows (33-38) are given the formulas of the block's last row
(the old row 33, now 39), each written out as A1 text with only its own row
changed: the RD$ markers (M, O, T, V), the actual (P, W: the same SUMIF over
the same ledger range as that row, never filled or copied, which would slide
a relative ledger range), and, when that row has them, the copy-forward
budget (N, U: =IF($B$9=TRUE,<the month it copies>!N<r>,0)) and name
(=IF($B$9=TRUE,<that month>!L<r>,"")). Ene's last row has no budget or name
formula, so its new rows have none either. Category names are not changed.

Safe to run again: a month whose totals are already in row 40 is not
inserted into again; only the formulas the script owns in the new rows
(markers and actuals) are rewritten where they differ, never a name or a
budget, which people (and the categories step) fill in. A run with nothing
to do writes nothing.

Windows only, like redesign_cards.py: Excel makes the edits in an instance of
its own (DispatchEx), with a watchdog; the workbook is only read with
openpyxl.
"""

import argparse
import datetime as dt
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [REPO, HERE]
import ymir_paths  # noqa: E402
from build_data import MONTHS, read_copy  # noqa: E402

# ------------------------------------------------------------------ layout

FIRST = 15                     # first category row of both blocks
OLD_LAST, NEW_LAST = 33, 39    # last category row before and after
ADD = NEW_LAST - OLD_LAST      # rows inserted
OLD_TOTAL, NEW_TOTAL = OLD_LAST + 1, NEW_LAST + 1
INSERT_AT = OLD_LAST           # inside the ranges, never at the total
LEFT, RIGHT = "L", "X"         # the columns that move
LEFT_I, RIGHT_I = 12, 24
NEW_ROWS = tuple(range(INSERT_AT, INSERT_AT + ADD))           # 33..38, after the insert
INSERT_RANGE = f"{LEFT}{INSERT_AT}:{RIGHT}{INSERT_AT + ADD - 1}"
BLOCKS = {"fijos": ("L", "N", "P"), "variables": ("S", "U", "W")}  # name, budget, actual
MARKER_COLS = ("M", "O", "T", "V")
SPACER_COLS = ("Q", "R", "X")
TOTAL_COLS = ("N", "P", "U", "W")
MARKER = "=Tutorial!$B$6"
LIST_NAME = "PF_Categorias"
XL_SHIFT_DOWN, XL_FORMAT_FROM_ABOVE = -4121, 0

SUMIF_RE = re.compile(r"^(=SUMIF\(\s*\$?B\$?\d+:\$?B\$?\d+\s*,\s*)([LS])(\d+)(\s*,\s*\$?E\$?\d+:\$?E\$?\d+\s*\))$",
                      re.I)
LEDGER_RE = re.compile(r"^=SUMIF\(\s*\$?B\$?(\d+):\$?B\$?(\d+)\s*,\s*\$?([LS])\$?(\d+)\s*,"
                       r"\s*\$?E\$?(\d+):\$?E\$?(\d+)\s*\)$", re.I)
COPY_RE = re.compile(r"^(=IF\(\$B\$9=TRUE,\s*)('?[A-Za-z]+'?)!([A-Z]+)(\d+)(\s*,\s*(?:0|\"\")\s*\))$", re.I)


def total_formula(col, last):
    return f"=SUM({col}{FIRST}:{col}{last})"


# ------------------------------------------------------------------ plan (pure)


def block_state(get):
    """'old' (rows 15-33, totals 34), 'grown' (15-39, totals 40) for one month,
    from get(coord) -> its formula or value. Anything else raises: a template
    that has drifted is not guessed at."""
    old = all(get(f"{c}{OLD_TOTAL}") == total_formula(c, OLD_LAST) for c in TOTAL_COLS)
    grown = all(get(f"{c}{NEW_TOTAL}") == total_formula(c, NEW_LAST) for c in TOTAL_COLS)
    if old and not grown:
        return "old"
    if grown and not old:
        return "grown"
    seen = {f"{c}{r}": get(f"{c}{r}") for c in TOTAL_COLS for r in (OLD_TOTAL, NEW_TOTAL)}
    raise ValueError(f"the block totals are neither in row {OLD_TOTAL} nor in row {NEW_TOTAL}: {seen}")


def parse_template(cells, row):
    """What the new rows copy from the block's last row (`row`), per column:
    {col: None | ("marker",) | ("sumif", prefix, suffix) | ("copy", prefix, sheet, suffix)}.
    `cells` is {col: formula or value} of that row. A typed name or budget
    is never copied (it would put a category in two rows); a cell the
    template does not explain stops the plan."""
    out = {}
    for name_col, budget_col, actual_col in BLOCKS.values():
        f = cells.get(actual_col)
        m = SUMIF_RE.match(f) if isinstance(f, str) else None
        if not m or m[2].upper() != name_col or int(m[3]) != row:
            raise ValueError(f"{actual_col}{row} is not the block's SUMIF over {name_col}{row}: {f!r}")
        lm = LEDGER_RE.match(f)
        if lm[1] != lm[5]:
            raise ValueError(f"{actual_col}{row}: the ledger and amount ranges start on different rows: {f!r}")
        out[actual_col] = ("sumif", m[1], m[4])
        for col in (name_col, budget_col):
            v = cells.get(col)
            c = COPY_RE.match(v) if isinstance(v, str) else None
            if c and c[3].upper() == col and int(c[4]) == row:
                out[col] = ("copy", c[1], c[2], c[5])
            else:
                out[col] = None           # blank, or typed: the new rows stay blank
    for col in MARKER_COLS:
        v = cells.get(col)
        if v == MARKER:
            out[col] = ("marker",)
        elif v in (None, ""):
            out[col] = None
        else:
            raise ValueError(f"{col}{row} is not the RD$ marker: {v!r}")
    for col in SPACER_COLS:
        if cells.get(col) not in (None, ""):
            raise ValueError(f"{col}{row} was expected empty: {cells.get(col)!r}")
        out[col] = None
    return out


def row_formulas(template, r):
    """{col: text or None} of one new row from the template: the template's
    own text with only its row changed (A1 text, never a fill)."""
    out = {}
    for col, t in template.items():
        if t is None:
            out[col] = None
        elif t[0] == "marker":
            out[col] = MARKER
        elif t[0] == "sumif":
            name_col = next(n for n, _, a in BLOCKS.values() if a == col)
            out[col] = f"{t[1]}{name_col}{r}{t[2]}"
        elif t[0] == "copy":
            out[col] = f"{t[1]}{t[2]}!{col}{r}{t[3]}"
    return out


OWNED = MARKER_COLS + tuple(a for _, _, a in BLOCKS.values())   # rewritten on a re-run where they differ
INPUTS = tuple(c for n, b, _ in BLOCKS.values() for c in (n, b))  # filled once, then people's


def month_plan(get, sheet):
    """What one month needs: {"sheet", "state", "insert", "template_row",
    "template", "writes": {coord: formula}} in the coordinates after the
    insert. Pure: get(coord) reads the workbook as it is now."""
    state = block_state(get)
    trow = OLD_LAST if state == "old" else NEW_LAST
    cols = [c for c in _cols(LEFT, RIGHT)]
    template = parse_template({c: get(f"{c}{trow}") for c in cols}, trow)
    writes = {}
    for r in NEW_ROWS:
        for col, f in row_formulas(template, r).items():
            coord = f"{col}{r}"
            if state == "old":
                if f is not None:
                    writes[coord] = f
            elif col in OWNED and f is not None and get(coord) != f:
                writes[coord] = f         # names and budgets (INPUTS) of a grown block are never touched
    return {"sheet": sheet, "state": state, "insert": state == "old", "template_row": trow,
            "template": template, "writes": writes}


def _cols(a, b):
    from openpyxl.utils import column_index_from_string, get_column_letter
    return [get_column_letter(i) for i in range(column_index_from_string(a), column_index_from_string(b) + 1)]


def plan_workbook(wf):
    """[month_plan] for every month of an openpyxl workbook (formulas)."""
    from new_year import formula_text
    out = []
    for m in MONTHS:
        ws = wf[m]

        def get(coord, ws=ws):
            v = ws[coord].value
            f = formula_text(v)
            return f if f is not None else v
        out.append(month_plan(get, m))
    return out


def nothing_to_do(plans):
    return not any(p["insert"] or p["writes"] for p in plans)


# ------------------------------------------------------------------ the shift, as Excel makes it (pure)
# Used by the checks to say what every formula, range and anchor must look
# like after the insert: a reference into a grown month's L:X at row 33 or
# below moves down six rows; a range whose columns lie inside L:X has each end
# moved on its own, so one that ends at or below 33 and starts above it grows.

REF_RE = re.compile(r"(?<![\w.$!'])((?:'[^']+'|[A-Za-z_][\w.]*)!)?(\$?)([A-Z]{1,3})(\$?)(\d+)"
                    r"(?::(\$?)([A-Z]{1,3})(\$?)(\d+))?(?![\w(!])")


def _ci(col):
    from openpyxl.utils import column_index_from_string
    return column_index_from_string(col)


def _moves(c, r):
    return LEFT_I <= c <= RIGHT_I and r >= INSERT_AT


def shift_cell(col, row):
    """(col, row) of a month's cell after the insert."""
    return (col, row + ADD) if _moves(_ci(col), row) else (col, row)


def shift_formula(text, host, grown):
    """`text` (a formula on sheet `host`) as it reads once every month in
    `grown` has had the insert."""
    if not isinstance(text, str) or not text.startswith("="):
        return text
    parts = re.split(r'("(?:[^"]|"")*")', text)          # string literals stay as they are

    def fix(m):
        sheet = m[1][:-1].strip("'") if m[1] else host
        if sheet not in grown:
            return m[0]
        try:
            c1 = _ci(m[3])
        except ValueError:
            return m[0]
        r1 = int(m[5])
        if m[7] is None:
            if _moves(c1, r1):
                r1 += ADD
            return f"{m[1] or ''}{m[2]}{m[3]}{m[4]}{r1}"
        c2, r2 = _ci(m[7]), int(m[9])
        if LEFT_I <= c1 and c2 <= RIGHT_I:
            r1 += ADD if r1 >= INSERT_AT else 0
            r2 += ADD if r2 >= INSERT_AT else 0
        return f"{m[1] or ''}{m[2]}{m[3]}{m[4]}{r1}:{m[6]}{m[7]}{m[8]}{r2}"
    return "".join(p if i % 2 else REF_RE.sub(fix, p) for i, p in enumerate(parts))


def shift_area(area):
    """'L25:L33' -> 'L25:L39' for an sqref area or a merged range of a grown month."""
    return shift_formula("=" + area, "_", {"_"})[1:]


def area_cells(sqref):
    """Every cell of an sqref ('B32:B44 L15:L20 L21') as a set of (col index, row)."""
    from openpyxl.utils.cell import range_boundaries
    out = set()
    for area in str(sqref).split():
        c1, r1, c2, r2 = range_boundaries(area)
        out |= {(c, r) for c in range(c1, c2 + 1) for r in range(r1, r2 + 1)}
    return out


def shifted_cells(sqref):
    return area_cells(" ".join(shift_area(a) for a in str(sqref).split()))


# ------------------------------------------------------------------ Excel


def _census(ws):
    """{name: (type, top-left row, col, bottom-right row, col, left, top, width, height, below)} of
    every chart and picture; `below` is True for one that sits over L:X at
    or below row 33, which moves down with the cells."""
    out = {}
    lo = ws.Range(f"{LEFT}1").Left - 1
    hi = ws.Range(f"{RIGHT}1").Left + ws.Range(f"{RIGHT}1").Width
    top = ws.Range(f"{LEFT}{INSERT_AT}").Top
    for sh in ws.Shapes:
        if sh.Type not in (3, 13):        # msoChart, msoPicture
            continue
        tl, br = sh.TopLeftCell, sh.BottomRightCell
        below = lo <= sh.Left < hi and sh.Top >= top - 0.5
        out[sh.Name] = (sh.Type, tl.Row, tl.Column, br.Row, br.Column, round(sh.Left, 1), round(sh.Top, 1),
                        round(sh.Width, 1), round(sh.Height, 1), below)
    return out


def _follow(ws, before):
    """Pictures over L:X below the blocks that Excel left behind (one whose
    anchor cell is K though it is drawn in L, as in Sep): moved down by the
    same six rows, keeping their offset in the row."""
    moved = []
    for sh in ws.Shapes:
        b = before.get(sh.Name)
        if not b or not b[9] or round(sh.Top, 1) != b[6]:
            continue
        r = b[1]
        offset = sh.Top - ws.Range(f"{LEFT}{r}").Top
        sh.Top = ws.Range(f"{LEFT}{r + ADD}").Top + offset
        moved.append(sh.Name)
    return moved


def _series(ws):
    out = {}
    for co in ws.ChartObjects():
        sc = co.Chart.SeriesCollection()
        out[co.Name] = [str(sc.Item(i).Formula) for i in range(1, sc.Count + 1)]
    return out


def apply_with_excel(xl, plans, log=print):
    """The inserts and the writes; returns [(ok, message)] about the shapes
    and the chart series, measured in the same Excel."""
    res = []
    old_range = re.compile(rf"\$[LPSW]\${FIRST}:\$[LPSW]\${OLD_LAST}(?!\d)")
    for p in plans:
        m = p["sheet"]
        ws = xl.wb.Worksheets(m)
        before = _census(ws)
        followed = []
        if p["insert"]:
            ws.Range(INSERT_RANGE).Insert(XL_SHIFT_DOWN, XL_FORMAT_FROM_ABOVE)
            xl.tick()
            followed = _follow(ws, before)
        for coord, f in p["writes"].items():
            ws.Range(coord).Formula = f
        # The category dropdown came with the insert; added only where it did not.
        added = []
        for name_col, _, _ in BLOCKS.values():
            for r in NEW_ROWS:
                c = ws.Range(f"{name_col}{r}")
                try:
                    has = c.Validation.Type == 3 and c.Validation.Formula1 == f"={LIST_NAME}"
                except Exception:  # noqa: BLE001  (no validation on the cell)
                    has = False
                if not has:
                    try:
                        c.Validation.Delete()
                    except Exception:  # noqa: BLE001
                        pass
                    c.Validation.Add(3, 1, 1, f"={LIST_NAME}")
                    added.append(f"{name_col}{r}")
        # Chart series: Excel grows them with the insert; set by hand only if one did not.
        fixed = []
        for co in ws.ChartObjects():
            sc = co.Chart.SeriesCollection()
            for i in range(1, sc.Count + 1):
                s = sc.Item(i)
                f = str(s.Formula)
                if old_range.search(f):
                    s.Formula = re.sub(rf"(\$[LPSW]\${FIRST}:\$[LPSW]\$){OLD_LAST}(?!\d)", rf"\g<1>{NEW_LAST}", f)
                    fixed.append(f"{co.Name}: {f} -> {s.Formula}")
        after = _census(ws)
        xl.tick()
        if p["insert"]:
            want = {}
            for name, (t, r1, c1, r2, c2, left, top, w, h, below) in before.items():
                want[name] = (t, r1 + ADD, c1, r2 + ADD, c2, left, w, h) if below else (t, r1, c1, r2, c2, left, w, h)
            got = {n: (v[0], v[1], v[2], v[3], v[4], v[5], v[7], v[8]) for n, v in after.items()}
            moved = [n for n, b in before.items() if b[9]]
            bad = [f"{n} {got.get(n)} != {want[n]}" for n in want if got.get(n) != want[n]]
            res.append((not bad and set(got) == set(want),
                        f"{m}: {len(before)} charts/pictures, {len(moved)} below the blocks moved down six rows "
                        f"with the cells ({', '.join(moved) or 'none'}"
                        + (f"; {', '.join(followed)} by hand, Excel had left it" if followed else "")
                        + "), the rest in place" + (f" -- {bad[:3]}" if bad else "")))
            stale = [f"{n}: {f}" for n, fs in _series(ws).items() for f in fs if old_range.search(f)]
            res.append((not stale, f"{m}: chart series grown to {FIRST}:{NEW_LAST}"
                        + (f" ({len(fixed)} set by hand)" if fixed else " (by Excel)")
                        + (f" -- still {stale}" if stale else "")))
        res.append((True, f"{m}: dropdown {LIST_NAME} " + (f"added on {added}" if added else "came with the insert")))
        log(f"  {m}: {'inserted ' + INSERT_RANGE + ', ' if p['insert'] else 'already grown, '}"
            f"{len(p['writes'])} cells written" + (f"; series set by hand: {fixed}" if fixed else ""))
    return res


def overlap_report(xl):
    """[(ok, message)]: no chart reaches into the blocks or below them."""
    res = []
    for m in MONTHS:
        ws = xl.wb.Worksheets(m)
        top = ws.Range(f"{LEFT}14").Top
        lo, hi = ws.Range(f"{LEFT}1").Left, ws.Range(f"{RIGHT}1").Left + ws.Range(f"{RIGHT}1").Width
        bad = [sh.Name for sh in ws.Shapes if sh.Type == 3 and sh.Left < hi and sh.Left + sh.Width > lo
               and sh.Top + sh.Height > top]
        res.append((not bad, f"{m}: no chart over {LEFT}14:{RIGHT}… (the blocks and what is below them)"
                    + (f" -- {bad}" if bad else "")))
    return res


# ------------------------------------------------------------------ run


def run(path, out=None, log=print):
    """Grow the blocks of `path` (written to `out`, default in place after a
    backup in BACKUPS/). Returns (output path or None when nothing was to do,
    the Excel-side results)."""
    import openpyxl
    import redesign_cards as rc
    out = out or path
    wf = openpyxl.load_workbook(read_copy(path))
    plans = plan_workbook(wf)
    wf.close()
    for p in plans:
        t = p["template"]
        log(f"  {p['sheet']}: {p['state']}, template row {p['template_row']} -- names "
            f"{_say(t['L'])}/{_say(t['S'])}, budgets {_say(t['N'])}/{_say(t['U'])}, "
            f"{len(p['writes'])} cells to write")
    if nothing_to_do(plans):
        log("Nothing to do: every month is already grown and its new rows are in place. Nothing written.")
        return None, []
    work = tempfile.mkdtemp(prefix="ymir_grow_")
    edit = os.path.join(work, "edit.xlsx")
    shutil.copy2(read_copy(path), edit)
    with rc.Excel(edit, log=log) as xl:
        # Screen updating on (the instance stays hidden): with it off, Excel was
        # seen leaving the chart series at 15:33 until later.
        xl.app.ScreenUpdating = True
        res = apply_with_excel(xl, plans, log)
        res += overlap_report(xl)
        xl.wb.Worksheets(MONTHS[0]).Activate()
        xl.save()
    if os.path.abspath(out) == os.path.abspath(path):
        kept = backup(path)
        log(f"  kept the file before the change: {kept}")
    shutil.copy2(edit, out)
    shutil.rmtree(work, ignore_errors=True)
    log(f"Wrote {out}")
    return out, res


def _say(t):
    return "blank" if t is None else f"copy {t[2]}" if t[0] == "copy" else t[0]


def backup(path):
    folder = ymir_paths.backups_dir()
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, f"PRE-GROW {dt.datetime.now():%Y-%m-%d %H%M%S} {os.path.basename(path)}")
    shutil.copy2(path, dest)
    return dest


# ------------------------------------------------------------------ check (openpyxl, read-only)


def _formula(v):
    from new_year import formula_text
    return formula_text(v)


def _text(v):
    f = _formula(v)
    return f if f is not None else v


def _chart_refs(ws):
    out = []
    for ch in ws._charts:
        refs = []
        for s in ch.series:
            for part in (s.tx and s.tx.strRef, s.cat and (s.cat.strRef or s.cat.numRef),
                         s.val and s.val.numRef):
                if part is not None and getattr(part, "f", None):
                    refs.append(part.f)
        out.append(tuple(refs))
    return out


def _anchor(a):
    f = a._from
    return (type(a).__name__, f.col, f.row)


def check(path, before=None):
    """[(ok, message)] for a grown workbook, read through a copy; with
    `before` (the file before the run) also every cell, range, dropdown,
    format, merge, chart and picture outside the new rows against it, as
    the insert must have moved it."""
    import openpyxl
    from openpyxl.utils import get_column_letter
    res = []

    def ok(cond, msg):
        res.append((bool(cond), msg))

    copy = read_copy(path)
    wf = openpyxl.load_workbook(copy)
    wv = openpyxl.load_workbook(copy, data_only=True)
    months_in_l_x = re.compile(r"(?:'?(" + "|".join(MONTHS) + r")'?)!\$?([A-Z]{1,3})\$?(\d+):\$?([A-Z]{1,3})\$?(\d+)")
    for m in MONTHS:
        ws, vs = wf[m], wv[m]

        def get(coord, ws=ws):
            return _text(ws[coord].value)
        try:
            state = block_state(get)
        except ValueError as e:
            ok(False, f"{m}: {e}")
            continue
        ok(state == "grown", f"{m}: blocks are rows {FIRST}-{NEW_LAST}, totals in row {NEW_TOTAL} "
           f"({', '.join(f'{c}{NEW_TOTAL} {get(c + str(NEW_TOTAL))}' for c in TOTAL_COLS)})")
        if state != "grown":
            continue
        g22, i26 = get("G22"), get("I26")
        ok(isinstance(g22, str) and f"N{NEW_TOTAL}" in g22 and f"U{NEW_TOTAL}" in g22
           and f"N{OLD_TOTAL}" not in g22 and f"U{OLD_TOTAL}" not in g22, f"{m}: G22 {g22}")
        ok(isinstance(i26, str) and f"P{NEW_TOTAL}" in i26 and f"W{NEW_TOTAL}" in i26
           and f"P{OLD_TOTAL}" not in i26 and f"W{OLD_TOTAL}" not in i26, f"{m}: I26 {i26}")
        # Every row 15-39: its SUMIF over its own name cell, the markers.
        bad, ranges = [], {}
        for name_col, _, act in BLOCKS.values():
            for r in range(FIRST, NEW_LAST + 1):
                f = get(f"{act}{r}")
                lm = LEDGER_RE.match(f) if isinstance(f, str) else None
                if not lm or lm[3].upper() != name_col or int(lm[4]) != r:
                    bad.append(f"{act}{r}")
                    continue
                ranges.setdefault(act, set()).add(f"B{lm[1]}:B{lm[2]}/E{lm[5]}:E{lm[6]}")
                if int(lm[1]) > 32 or int(lm[5]) > 32:
                    bad.append(f"{act}{r} starts after the ledger's first row")
        ok(not bad, f"{m}: every row {FIRST}-{NEW_LAST} has its SUMIF over its own category "
           f"(ledger ranges: {'; '.join(f'{k} ' + ', '.join(sorted(v)) for k, v in sorted(ranges.items()))})"
           + (f" -- {bad[:5]}" if bad else ""))
        tmpl = parse_template({c: get(f"{c}{NEW_LAST}") for c in _cols(LEFT, RIGHT)}, NEW_LAST)
        wrong = []
        for r in NEW_ROWS:
            for col, f in row_formulas(tmpl, r).items():
                have = get(f"{col}{r}")
                if col in OWNED and have != f:
                    wrong.append(f"{col}{r}={have!r}")
                if col in INPUTS and have not in (None, "", f) and isinstance(have, str) and have.startswith("="):
                    wrong.append(f"{col}{r}={have!r}")       # a formula that is not the template's
                if col in SPACER_COLS and have not in (None, ""):
                    wrong.append(f"{col}{r}={have!r}")
        marks = [f"{c}{r}" for c in MARKER_COLS for r in range(FIRST, NEW_TOTAL + 1) if get(f"{c}{r}") != MARKER]
        ok(not wrong and not marks,
           f"{m}: new rows {NEW_ROWS[0]}-{NEW_ROWS[-1]} follow row {NEW_LAST} (names {_say(tmpl['L'])}/"
           f"{_say(tmpl['S'])}, budgets {_say(tmpl['N'])}/{_say(tmpl['U'])}), RD$ markers in rows "
           f"{FIRST}-{NEW_TOTAL}" + (f" -- {(wrong + marks)[:5]}" if wrong or marks else ""))
        # Dropdown on every name cell, and not on the totals.
        dv = set()
        for d in ws.data_validations.dataValidation:
            if d.formula1 == LIST_NAME:
                dv |= area_cells(d.sqref)
        need = {(_ci(c), r) for c in ("L", "S") for r in range(FIRST, NEW_LAST + 1)}
        ok(need <= dv and not {(_ci(c), NEW_TOTAL) for c in ("L", "S")} & dv,
           f"{m}: {LIST_NAME} dropdown on L{FIRST}:L{NEW_LAST} and S{FIRST}:S{NEW_LAST}, not on row {NEW_TOTAL}"
           + ("" if need <= dv else f" -- missing {sorted(need - dv)[:5]}"))
        cf_old = [str(c.sqref) for c in ws.conditional_formatting
                  if any(re.fullmatch(rf"[L-X]\d+:[L-X]{OLD_LAST}", a) for a in str(c.sqref).split())]
        ok(not cf_old, f"{m}: no conditional format still ends at row {OLD_LAST}" + (f" -- {cf_old}" if cf_old else ""))
        stale = [refs for refs in _chart_refs(ws) if any(re.search(rf"\${FIRST}:\$[A-Z]+\${OLD_LAST}(?!\d)", f)
                                                          for f in refs)]
        grown_series = [refs for refs in _chart_refs(ws) if any(f"${FIRST}:$" in f and f"${NEW_LAST}" in f
                                                                for f in refs)]
        ok(not stale and len(grown_series) == 2,
           f"{m}: the Fijos and Variables doughnuts read rows {FIRST}-{NEW_LAST} ({len(grown_series)})"
           + (f" -- still {stale}" if stale else ""))
        cached = {f"{c}{r}": vs[f"{c}{r}"].value for c, r in
                  [(c, NEW_TOTAL) for c in TOTAL_COLS] + [("G", 22), ("I", 26), ("D", 22)]}
        ok(all(v is not None for v in cached.values()), f"{m}: cached values {cached}")
        # Formats of the new rows: the template's (row 32's, through the insert).
        fmt = []
        for col in _cols(LEFT, RIGHT):
            a = ws[f"{col}{OLD_LAST - 1}"]
            for r in NEW_ROWS:
                b = ws[f"{col}{r}"]
                if list(a._style) != list(b._style):      # the font, fill, border, format, alignment ids
                    fmt.append(f"{col}{r}")
        ok(not fmt, f"{m}: new rows formatted like row {OLD_LAST - 1}" + (f" -- {fmt[:6]}" if fmt else ""))

    # References into a month's blocks from anywhere: none may stop at row 33.
    stale, grown_refs = [], 0
    for ws in wf.worksheets:
        for row in ws.iter_rows():
            for c in row:
                f = _formula(c.value)
                if not f:
                    continue
                for mm in months_in_l_x.finditer(f):
                    c1, c2 = _ci(mm[2]), _ci(mm[4])
                    if not (c1 >= LEFT_I and c2 <= RIGHT_I):
                        continue
                    r1, r2 = int(mm[3]), int(mm[5])
                    if r1 <= FIRST and r2 == OLD_LAST:
                        stale.append(f"{ws.title}!{c.coordinate}: {mm[0]}")
                    elif r1 <= FIRST and r2 == NEW_LAST:
                        grown_refs += 1
    ok(not stale, f"every reference into a month's blocks from any sheet covers {FIRST}:{NEW_LAST} "
       f"({grown_refs} of them)" + (f" -- still :{OLD_LAST}: {stale[:5]}" if stale else ""))
    a2 = _formula(wf["Consolidado Manual"]["A2"].value) or ""
    want = [f"{m}!{c}{FIRST}:{c}{NEW_LAST}" for m in MONTHS for c in ("L", "S")]
    ok(all(w in a2 for w in want), f"Consolidado Manual!A2: VSTACK over L{FIRST}:L{NEW_LAST} and "
       f"S{FIRST}:S{NEW_LAST} of all twelve months" + ("" if all(w in a2 for w in want) else f" -- {a2[:160]}"))
    probes = [("RESUMEN", "F4"), ("RESUMEN", "F6"), ("RESUMEN", "F8"), ("Consolidado Manual", "A2")]
    ok(all(wv[s][a].value is not None for s, a in probes),
       "cached values: " + ", ".join(f"{s}!{a}={wv[s][a].value}" for s, a in probes))

    if before:
        res += compare(before, copy, wf, wv)
    wf.close()
    wv.close()
    return res


def compare(before, after_copy, wf=None, wv=None):
    """[(ok, message)]: everything in `before` is in the grown file where
    the insert put it, formulas rewritten only as the insert rewrites them,
    cached results unchanged; the only cells that are new are the planned
    ones in rows 33-38 of L:X."""
    import openpyxl
    from openpyxl.utils import get_column_letter
    from openpyxl.utils.cell import coordinate_from_string
    from snapshot import comparable
    res = []

    def ok(cond, msg):
        res.append((bool(cond), msg))

    bf = openpyxl.load_workbook(read_copy(before))
    bv = openpyxl.load_workbook(read_copy(before), data_only=True)
    af = wf or openpyxl.load_workbook(after_copy)
    av = wv or openpyxl.load_workbook(after_copy, data_only=True)
    grown = {m for m in MONTHS if m in af.sheetnames}
    plans = {p["sheet"]: p for p in plan_workbook(bf)} if all(
        block_state(lambda c, ws=bf[m]: _text(ws[c].value)) == "old" for m in MONTHS) else {}
    ok(af.sheetnames == bf.sheetnames, f"sheets: the same {len(af.sheetnames)}")

    def where(sheet, coord):
        if sheet not in grown:
            return coord
        col, row = coordinate_from_string(coord)
        col2, row2 = shift_cell(col, row)
        return f"{col2}{row2}"

    changed, rewritten, lost, new, volatile = [], [], [], [], []
    for ws in bf.worksheets:
        name = ws.title
        if name not in af.sheetnames:
            continue
        a_ws, a_vs, b_vs = af[name], av[name], bv[name]
        seen = set()
        for row in ws.iter_rows():
            for c in row:
                if c.value is None:
                    continue
                to = where(name, c.coordinate)
                seen.add(to)
                bt, at = _text(c.value), _text(a_ws[to].value)
                if _formula(c.value) is not None:
                    want = shift_formula(bt, name, grown)
                    if at != want:
                        changed.append(f"{name}!{c.coordinate}->{to}: {bt!r} -> {at!r} (want {want!r})")
                    elif want != bt:
                        rewritten.append(f"{name}!{to}")
                elif comparable(at) != comparable(bt):
                    changed.append(f"{name}!{c.coordinate}->{to}: {bt!r} -> {at!r}")
                if comparable(b_vs[c.coordinate].value) != comparable(a_vs[to].value):
                    f = _formula(c.value) or ""
                    (volatile if re.search(r"\b(TODAY|NOW)\(", f, re.I) else lost).append(
                        f"{name}!{c.coordinate}->{to}: {b_vs[c.coordinate].value!r} -> {a_vs[to].value!r}")
        for row in a_ws.iter_rows():
            for c in row:
                if c.value is not None and c.coordinate not in seen:
                    new.append(f"{name}!{c.coordinate}")
    planned = {f"{p['sheet']}!{k}" for p in plans.values() for k in p["writes"]}
    unplanned = [n for n in new if n not in planned] if plans else [
        n for n in new if not (n.split("!")[0] in grown and _in_new_rows(n.split("!")[1]))]
    ok(not changed, f"every cell outside the new rows is where the insert put it, the same "
       f"({len(rewritten)} formulas rewritten by Excel's reference shift only)"
       + (f" -- {len(changed)} differ: {changed[:4]}" if changed else ""))
    ok(not lost, f"every cached result unchanged (no total moved)" + (f" -- {len(lost)}: {lost[:4]}" if lost else ""))
    ok(True, f"{len(volatile)} results read TODAY() and were recalculated on a later day, as any save does"
       + (f": {', '.join(v.split(':')[0] for v in volatile)}" if volatile else ""))
    ok(not unplanned and (not plans or len(new) == len(planned)),
       f"the only new cells are the {len(new)} written in rows {NEW_ROWS[0]}-{NEW_ROWS[-1]}"
       + (f" -- unplanned {unplanned[:5]}" if unplanned else "")
       + (f" -- planned {len(planned)} but {len(new)} new" if plans and len(new) != len(planned) else ""))
    outside = sorted({r for r in rewritten if not (r.split("!")[0] in grown
                                                   and LEFT_I <= _ci(coordinate_from_string(r.split("!")[1])[0]) <= RIGHT_I)})
    by_sheet = {}
    for r in outside:
        by_sheet.setdefault(r.split("!")[0], []).append(r.split("!")[1])
    ok(True, "formulas outside L:X that the shift rewrote: "
       + "; ".join(f"{s} {len(v)} ({', '.join(v[:4])}{'…' if len(v) > 4 else ''})" for s, v in by_sheet.items()))

    for m in sorted(grown, key=MONTHS.index):
        b, a = bf[m], af[m]
        # Dropdowns, as cell sets: the insert's shift, plus the new name cells.
        def dvs(ws, shift):
            out = {}
            for d in ws.data_validations.dataValidation:
                k = (d.type, d.formula1, d.formula2)
                out.setdefault(k, set()).update(shifted_cells(d.sqref) if shift else area_cells(d.sqref))
            return out
        want_dv, got_dv = dvs(b, True), dvs(a, False)
        ok(want_dv == got_dv, f"{m}: {len(got_dv)} dropdowns moved and grown as the insert does"
           + ("" if want_dv == got_dv else f" -- {[k for k in set(want_dv) | set(got_dv) if want_dv.get(k) != got_dv.get(k)]}"))
        want_cf = sorted((tuple(sorted(shifted_cells(c.sqref))), len(c.rules)) for c in b.conditional_formatting)
        got_cf = sorted((tuple(sorted(area_cells(c.sqref))), len(c.rules)) for c in a.conditional_formatting)
        ok(want_cf == got_cf, f"{m}: {len(got_cf)} conditional formats moved and grown as the insert does")
        want_mg = sorted(shift_area(str(r)) for r in b.merged_cells.ranges)
        got_mg = sorted(str(r) for r in a.merged_cells.ranges)
        ok(want_mg == got_mg, f"{m}: {len(got_mg)} merged ranges, those below the blocks six rows down"
           + ("" if want_mg == got_mg else f" -- {sorted(set(want_mg) ^ set(got_mg))[:4]}"))
        want_ch = sorted(tuple(shift_formula("=" + f, m, grown)[1:] for f in refs) for refs in _chart_refs(b))
        got_ch = sorted(_chart_refs(a))
        ok(want_ch == got_ch, f"{m}: {len(got_ch)} charts, series as the insert grows them"
           + ("" if want_ch == got_ch else f" -- {set(want_ch) ^ set(got_ch)}"))
        want_an = sorted(_anchor(c.anchor) for c in b._charts)
        got_an = sorted(_anchor(c.anchor) for c in a._charts)
        ok(want_an == got_an, f"{m}: chart anchors unchanged {got_an}")
        # Pictures below the blocks go down six rows. Their anchor is in L:X,
        # or in K for Sep's logo, which is drawn in L (the ledger has none).
        want_im = sorted((t, col, row + ADD if LEFT_I - 2 <= col <= RIGHT_I - 1 and row >= INSERT_AT - 1 else row)
                         for t, col, row in (_anchor(i.anchor) for i in b._images))
        got_im = sorted(_anchor(i.anchor) for i in a._images)
        ok(want_im == got_im, f"{m}: pictures below the blocks moved down with them {got_im}")
        ok(all(a.row_dimensions[r].height == b.row_dimensions[r].height for r in range(1, 120)),
           f"{m}: row heights unchanged (rows are shared with the ledger and Z:AD)")
    names_b = {n: d.attr_text for n, d in bf.defined_names.items()}
    names_a = {n: d.attr_text for n, d in af.defined_names.items()}
    ok(names_a == names_b, f"defined names unchanged ({len(names_a)})")
    return res


def _in_new_rows(coord):
    from openpyxl.utils.cell import coordinate_from_string
    col, row = coordinate_from_string(coord)
    return LEFT_I <= _ci(col) <= RIGHT_I and row in NEW_ROWS


def report(results, log=print):
    for good, msg in results:
        log(f"  {'ok  ' if good else 'FAIL'} {msg}")
    bad = sum(1 for good, _ in results if not good)
    log(f"  {len(results) - bad}/{len(results)} checks pass" + ("" if not bad else f", {bad} FAIL"))
    return bad == 0


# ------------------------------------------------------------------ probe and pdf (Excel, never saved)

PROBES = (  # (month, Fijos row, Variables row): one new row each, Ene's pattern and a copy-forward month's
    ("Ene", 37, 34),
    ("Jul", 39, 38),
)
PROBE_AMOUNTS = (1234.56, 789.01)
PROBE_BUDGETS = (100.0, 50.0)


def _n(rng):
    """A cell's number through COM (Value2: no Decimal for currency formats); 0 for blank or text."""
    v = rng.Value2
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def probe(path, log=print):
    """[(ok, message)]: a test amount in a new row of each block moves the
    row, the block total, I26, RESUMEN and Consolidado by it, and a test
    budget moves G22. Made on a copy in an Excel of our own and closed
    without saving: the file itself is never written."""
    import redesign_cards as rc
    res = []
    work = tempfile.mkdtemp(prefix="ymir_grow_probe_")
    scratch = os.path.join(work, "probe.xlsx")
    shutil.copy2(read_copy(path), scratch)
    with rc.Excel(scratch, log=log) as xl:
        wb = xl.wb
        xl.app.Calculation = -4105
        cats = wb.Worksheets("Categorias")
        names = []
        r = 2
        while cats.Range(f"A{r}").Value not in (None, ""):
            names.append((r, cats.Range(f"A{r}").Value))
            r += 1
        res += overlap_report(xl)
        for m, fr, vr in PROBES:
            ws = wb.Worksheets(m)
            used = {ws.Range(f"{c}{r}").Value for c in ("L", "S") for r in range(FIRST, NEW_LAST + 1)}
            free = [(r, n) for r, n in names if n not in used]
            if len(free) < 2:
                res.append((False, f"{m}: no two categories free for the probe"))
                continue
            ledger = next(r for r in range(32, 270) if ws.Range(f"B{r}").Value in (None, "")
                          and ws.Range(f"E{r}").Value in (None, "") and ws.Range(f"B{r + 1}").Value in (None, ""))
            idx = MONTHS.index(m)
            resumen = wb.Worksheets("RESUMEN")
            watch = {"P40": (ws, f"P{NEW_TOTAL}"), "W40": (ws, f"W{NEW_TOTAL}"), "N40": (ws, f"N{NEW_TOTAL}"),
                     "U40": (ws, f"U{NEW_TOTAL}"), "G22": (ws, "G22"), "I26": (ws, "I26"),
                     f"RESUMEN!M{13 + 2 * idx}": (resumen, f"M{13 + 2 * idx}"), "RESUMEN!F6": (resumen, "F6")}
            xl.app.Calculate()
            base = {k: _n(s.Range(a)) for k, (s, a) in watch.items()}
            (r1, n1), (r2, n2) = free[0], free[-1]
            kept = {}
            for (name_col, budget_col, _), row in ((BLOCKS["fijos"], fr), (BLOCKS["variables"], vr)):
                for col in (name_col, budget_col):
                    kept[f"{col}{row}"] = ws.Range(f"{col}{row}").Formula
            for (col, bcol, acol), row, (cr, cname), amount, budget, lr in (
                    (BLOCKS["fijos"], fr, (r1, n1), PROBE_AMOUNTS[0], PROBE_BUDGETS[0], ledger),
                    (BLOCKS["variables"], vr, (r2, n2), PROBE_AMOUNTS[1], PROBE_BUDGETS[1], ledger + 1)):
                ws.Range(f"{col}{row}").Value = cats.Range(f"A{cr}").Value     # from the list, never retyped
                ws.Range(f"{bcol}{row}").Value = budget
                ws.Range(f"B{lr}").Value = cats.Range(f"A{cr}").Value
                ws.Range(f"E{lr}").Value = amount
            xl.app.Calculate()
            xl.tick()
            got = {k: _n(s.Range(a)) - base[k] for k, (s, a) in watch.items()}
            spent = sum(PROBE_AMOUNTS)
            want = {"P40": PROBE_AMOUNTS[0], "W40": PROBE_AMOUNTS[1], "N40": PROBE_BUDGETS[0],
                    "U40": PROBE_BUDGETS[1], "G22": sum(PROBE_BUDGETS), "I26": spent,
                    f"RESUMEN!M{13 + 2 * idx}": spent, "RESUMEN!F6": spent}
            rows_ok = (abs(_n(ws.Range(f"P{fr}")) - PROBE_AMOUNTS[0]) < 0.005
                       and abs(_n(ws.Range(f"W{vr}")) - PROBE_AMOUNTS[1]) < 0.005)
            off = {k: round(got[k], 2) for k in want if abs(got[k] - want[k]) > 0.005}
            res.append((rows_ok and not off,
                        f"{m}: {PROBE_AMOUNTS[0]} on L{fr} ({n1}) and {PROBE_AMOUNTS[1]} on S{vr} ({n2}), ledger rows "
                        f"{ledger}-{ledger + 1}, budgets {PROBE_BUDGETS}: P{fr}/W{vr} and "
                        + ", ".join(f"{k} +{round(got[k], 2)}" for k in want) + (f" -- off: {off}" if off else "")))
            cm = wb.Worksheets("Consolidado Manual")
            xl.app.Calculate()
            found = {}
            for rr in range(2, 120):
                v = cm.Range(f"A{rr}").Value
                if v in (n1, n2):
                    found[v] = _n(cm.Range(f"D{rr}"))
            res.append((abs((found.get(n1) or 0) - PROBE_AMOUNTS[0]) < 0.005
                        and abs((found.get(n2) or 0) - PROBE_AMOUNTS[1]) < 0.005,
                        f"{m}: Consolidado Manual lists both probe categories with their amounts {found}"))
            # Undone in the session too, so the next month's probe starts clean.
            for coord, f in kept.items():
                ws.Range(coord).Formula = f
            for lr in (ledger, ledger + 1):
                ws.Range(f"B{lr}").MergeArea.ClearContents()   # never D: its RD$ marker is a template formula
                ws.Range(f"E{lr}").MergeArea.ClearContents()
            xl.app.Calculate()
            after = {k: _n(s.Range(a)) for k, (s, a) in watch.items()}
            res.append((all(abs(after[k] - base[k]) < 0.005 for k in base),
                        f"{m}: probe undone in the session, every watched total back where it was"))
        xl.wb.Saved = True
    shutil.rmtree(work, ignore_errors=True)
    res.append((True, "the probe ran on a throwaway copy, closed without saving: the file was not written"))
    return res


PDF_LAST_ROW = 82               # below the logo (L69:Q80 once grown)


def export_pdfs(path, folder, log=print, months=None):
    """Each month (or those in `months`) to <folder>/<Mes>.pdf, one page, the
    blocks' side of the sheet (K1:AE82). The page setup is changed only in the
    read-only instance, never saved."""
    import redesign_cards as rc
    os.makedirs(folder, exist_ok=True)
    out = []
    with rc.Excel(path, readonly=True, log=log) as xl:
        for m in months or MONTHS:
            ws = xl.wb.Worksheets(m)
            last = PDF_LAST_ROW
            try:
                xl.app.PrintCommunication = False
            except Exception:  # noqa: BLE001
                pass
            ps = ws.PageSetup
            ps.PrintArea = f"$K$1:$AE${last}"
            ps.Orientation = 1                       # portrait: the area is taller than wide
            ps.Zoom = False
            ps.FitToPagesWide = 1
            ps.FitToPagesTall = 1
            try:
                xl.app.PrintCommunication = True
            except Exception:  # noqa: BLE001
                pass
            dest = os.path.join(folder, f"{m}.pdf")
            ws.ExportAsFixedFormat(0, dest)
            xl.tick()
            out.append(dest)
            log(f"  {m}: {dest} (K1:AE{last})")
        xl.wb.Saved = True
    return out


# ------------------------------------------------------------------ main


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if len(sys.argv) >= 2 and sys.argv[1] in ("check", "probe", "pdf"):
        cmd = sys.argv[1]
        cp = argparse.ArgumentParser(prog=f"grow_blocks.py {cmd}")
        cp.add_argument("file")
        cp.add_argument("--before", help="check: the file before the run, to compare every cell against")
        cp.add_argument("--to", help="pdf: the folder for the PDFs")
        a = cp.parse_args(sys.argv[2:])
        if cmd == "check":
            sys.exit(0 if report(check(a.file, a.before)) else 1)
        if cmd == "probe":
            sys.exit(0 if report(probe(a.file)) else 1)
        if not a.to:
            cp.error("pdf needs --to")
        export_pdfs(a.file, a.to)
        sys.exit(0)
    ap = argparse.ArgumentParser(description="Gastos Fijos and Variables to 25 rows (see the docstring).")
    ap.add_argument("year", type=int, nargs="?", help="the workbook's year, e.g. 2027")
    ap.add_argument("--file", help="a workbook by path instead of by year")
    ap.add_argument("--out", help="write here instead of in place")
    a = ap.parse_args()
    path = a.file or (ymir_paths.workbook_for_year(a.year) if a.year else None)
    if not path or not os.path.exists(path):
        ap.error("name a year whose workbook exists, or --file")
    if (ymir_paths.workbook_year(path) or 9999) < 2027 and not a.out:
        ap.error(f"{os.path.basename(path)} is before 2027; its layout stays as it is (use --out for a copy)")
    work = tempfile.mkdtemp(prefix="ymir_grow_before_")
    before = os.path.join(work, "before.xlsx")
    shutil.copy2(read_copy(path), before)
    print(f"Growing the blocks of {path}:")
    out, res = run(path, a.out)
    print("\nChecking:")
    good = report(res + check(out or path, before if out else None))   # nothing written: check the input as it is
    shutil.rmtree(work, ignore_errors=True)
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()
