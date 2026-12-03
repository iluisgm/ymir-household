# -*- coding: utf-8 -*-
"""
Next year's workbook from this year's: the same workbook with every month
emptied, ready for January.

    python3 SRC/etl/new_year.py 2027                 # Financial 2027.xlsx from 2026's workbook
    python3 SRC/etl/new_year.py 2027 --from X --out Y [--force]
    python3 SRC/etl/new_year.py check <old.xlsx> <new.xlsx>

Run it once a year, in December, before the first card charge of the new
year's Ene arrives (Premia from Dec 8, Qik from Dec 16; ERWIN/WORKBOOK.md,
*Cycles*). Windows only: the edits are made by Excel itself.

What it keeps, untouched: every sheet, formula, chart, picture, dropdown,
named range (PF_*), conditional format and merged range, the categories,
the budgets and fixed expenses, the cards in Tarjetas, the loans' and goals'
terms, the template's help notes, and the monthly book.

What it empties, in each of the twelve months (only typed entries, never a
template formula; a typed running sum such as `=450+650` is an entry):
  * the ledger (TRANSACCIONES): category, amount, date, concepto, REF. BOT
    and TARJETA, from row 32 down, and the amounts' card colour goes back to
    the ink;
  * the income received (I14:I18), and the actual savings and loan payments
    (AD15:AD21, AD27:AD33);
  * the unplanned purchases, the shopping list and the notes below the blocks;
  * the notes (comments) attached to any of those cells.

And outside the months:
  * Deudas' "Monto pendiente" and Ahorros' "Lo que tengo hasta ahora" of every
    real loan and goal become blank inputs, with a note saying to fill them on
    January 1 with the closing figures of the year before;
  * an empty leftover "Sheet1" is removed;
  * any text that names the old year names the new one (dates are left alone:
    the only ones outside the ledger are PLAN's goals, which are history);
  * the theme is named "Financial", which restyle_workbook.py reads as
    "already styled";
  * the logo at the foot of each month, the template's "Planifesto"
    wordmark, becomes Financial's (SRC/assets/financial-logo.png): the same
    picture part with new bytes, so its place and size do not move.

From 2027, the new workbook also gets the credit-card redesign
(redesign_cards.py: the TARJETA column in each ledger, the Tarjetas table
and its charts, and the card block of every month), built from the old
Tarjetas lines, Erwin's card map and Joy's statements. A source that already
has it keeps its table, inputs included (`--no-cards` leaves it out).

From 2027 too, a source whose blocks are still 2026's 19 rows (15-33, totals
in row 34) gets 2027's 25-row blocks and 30 categories (grow_blocks.py, then
apply_categories.py; CATEGORIES-2027.md). A source that already has them,
such as 2027 for 2028, keeps its layout and its categories as they are: the
blocks' rows are read from the sheet (block_layout.py), never assumed.

Why Excel and not openpyxl: an openpyxl save wipes every cached formula
result, drops the dynamic-array metadata behind Consolidado Manual!A2 and the
threaded comments, and rewrites the charts (WORKBOOK.md, *Traps* 3). So the
workbook is only *read* with openpyxl, to plan the edits; Excel makes them,
recalculates and saves, in a separate instance of its own (DispatchEx) that
is killed if it stops answering. Only the theme's name and the logo's bytes
are changed afterwards, in the package, which leaves every cached value in
place.

`check` compares the two files: same sheets (less the removed leftover), the
same template formulas cell by cell, dropdowns, names, charts, pictures,
conditional formats and merges, the cards and categories, cached values
present, the months empty, the opening balances blank, and no old name left.
When only the new file has the card redesign (2026 -> 2027), what the
redesign owns is set apart (redesign_cards.owns) and checked by
redesign_cards.check() instead, and every old Tarjetas line must be in the
new table. Likewise when only the new file has the 25-row blocks: the old
file is read as the insert moved it (grow_blocks' model of Excel's shift:
cells, formulas, dropdowns, conditional formats and merges below the blocks
six rows down), the six new rows are set apart, and grow_blocks.check()
runs; and when the new file has 2027's 30 categories and the old one does
not, the names and budgets of the blocks, Categorias' GASTOS and
Consolidado Manual's spill are set apart and apply_categories.check() runs.
"""

import argparse
import datetime as dt
import hashlib
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [REPO, HERE]
import ymir_paths  # noqa: E402
from build_data import MONTHS, is_placeholder, key, read_copy  # noqa: E402

THEME_NAME = "Financial"
OLD_NAME = "Planifesto"
# The month sheets' logo (L62/L63 in 2026, L68/L69 from 2027) was the template's "Planifesto" wordmark.
# It is swapped for Financial's, same size, by the hash of the old picture.
LOGO = os.path.join(REPO, "SRC", "assets", "financial-logo.png")
OLD_LOGOS = {"a992b2a28c51342f039c675ed48787419cb01a0a72b4713f4b3d1db8f529ed90"}
LEFTOVER_SHEETS = ("Sheet1", "Hoja1")
OPENING_NOTE = "Llenar el 1 de enero con el cierre de {year}"

# The month layout (WORKBOOK.md, *A month sheet*). Each is checked against its
# label before anything is planned, so a drifted template stops the run.
LAYOUT_LABELS = {"B31": "categoría", "F12": "estimado", "H12": "actual",
                 "Z14": "categoría", "AC14": "actual", "Z26": "categoría", "AC26": "actual"}
LEDGER_FIRST = 32
LEDGER_COLS = "BCEFGHIJK"           # D is the RD$ marker, a template formula; K the TARJETA (2027 on)
ACTUAL_RANGES = (("I", 14, 18), ("AD", 15, 21), ("AD", 27, 33))
INK = "FF3A2E29"                    # the colour of an empty ledger amount

ENTRY_FORMULA = re.compile(r"^=\s*[-+(]*\s*\d[\d.,\s+\-*/()]*$")
HANG_SECONDS = 180
CARDS_FROM = 2027                   # the first year whose workbook gets the card redesign


def is_entry_formula(value):
    """A typed running sum such as `=450+650` or `=400*57`: numbers and
    arithmetic only, no reference. Those are entries, not template formulas."""
    return isinstance(value, str) and bool(ENTRY_FORMULA.match(value.strip()))


def is_entry(value):
    """A cell content that a person typed: a constant, or a running sum."""
    if value is None:
        return False
    text = getattr(value, "text", None)       # openpyxl's ArrayFormula
    if text is not None:
        return False
    if isinstance(value, str) and value.startswith("="):
        return is_entry_formula(value)
    return True


def formula_text(value):
    """The formula of a cell, or None for a constant."""
    text = getattr(value, "text", None)
    if text is not None:
        return text
    if isinstance(value, str) and value.startswith("="):
        return value
    return None


def _addr(col, row):
    from openpyxl.utils import column_index_from_string, get_column_letter
    if isinstance(col, int):
        return f"{get_column_letter(col)}{row}"
    column_index_from_string(col)
    return f"{col}{row}"


def is_marker(k):
    """A list's closing row holds only the month's emoji (👻 in Oct, 🎄 in Dic)."""
    return bool(k) and len(k) <= 4 and not any(ch.isalnum() for ch in k)


def _find(ws, test, rows, cols):
    """(row, col) of the first cell in rows x cols whose key() passes test."""
    for r in rows:
        for c in cols:
            if test(key(ws.cell(r, c).value)):
                return r, c
    return None


def check_layout(ws):
    """Raise when a month sheet's labels are not where the plan expects them."""
    wrong = [f"{ws.title}!{a} is {ws[a].value!r}" for a, label in LAYOUT_LABELS.items()
             if not key(ws[a].value).startswith(label)]
    if wrong:
        raise ValueError("the month layout has moved: " + "; ".join(wrong)
                         + ". Update LAYOUT_LABELS in new_year.py and ERWIN/WORKBOOK.md.")


def _section_cells(ws, title_test, title_col, cols, below, header="artículo"):
    """Entries of a list below the blocks: the rows between its 'Artículo'
    header and its closing row (the month's emoji), in the given columns.
    `below` is the blocks' total row: the lists sit under it (36 and 43 in
    2026, six rows lower from 2027)."""
    from openpyxl.utils import column_index_from_string
    c0 = column_index_from_string(title_col)
    found = _find(ws, title_test, range(below + 1, below + 26), [c0])
    if not found:
        return []
    r0 = found[0]
    head = _find(ws, lambda k: k.startswith(header), range(r0 + 1, r0 + 6), [c0])
    first = (head[0] if head else r0) + 1
    end = _find(ws, is_marker, range(first, first + 40), [c0])
    last = (end[0] - 1) if end else first + 20
    out = []
    for r in range(first, last + 1):
        for col in cols:
            c = column_index_from_string(col)
            if is_entry(ws.cell(r, c).value):
                out.append(_addr(c, r))
    return out


def month_plan(ws):
    """What to empty in one month sheet: {"clear": [...], "uncomment": [...],
    "ink": "E32:E<n>" or None}. `clear` holds top-left cells only. The
    blocks' names and budgets are never in it: a new year keeps them, in
    whichever layout the source has."""
    import block_layout
    from openpyxl.utils import column_index_from_string
    check_layout(ws)
    try:
        total = block_layout.of_sheet(ws).total
    except block_layout.LayoutError as e:
        raise ValueError(f"the month layout has moved: {e}") from None
    clear, uncomment = [], []
    ledger_last = LEDGER_FIRST - 1
    for r in range(LEDGER_FIRST, ws.max_row + 1):
        for col in LEDGER_COLS:
            cell = ws.cell(r, column_index_from_string(col))
            if is_entry(cell.value):
                clear.append(cell.coordinate)
                ledger_last = max(ledger_last, r)
            if cell.comment is not None:
                uncomment.append(cell.coordinate)
    for col, a, b in ACTUAL_RANGES:
        for r in range(a, b + 1):
            cell = ws[f"{col}{r}"]
            if is_entry(cell.value):
                clear.append(cell.coordinate)
            if cell.comment is not None:
                uncomment.append(cell.coordinate)
    # Below the blocks: unplanned purchases, the shopping list (its O column is
    # the RD$ marker, typed as text in Jun, so it is not an entry) and notes.
    below = (_section_cells(ws, lambda k: "no planificados" in k, "S", "STUVW", total)
             + _section_cells(ws, lambda k: "lista de planificación" in k, "L", "LMNP", total)
             + _notes_cells(ws))
    clear += below
    uncomment += [a for a in below if ws[a].comment is not None]
    ink = f"E{LEDGER_FIRST}:E{ledger_last}" if ledger_last >= LEDGER_FIRST else None
    return {"clear": clear, "uncomment": sorted(set(uncomment)), "ink": ink}


def _notes_cells(ws):
    found = _find(ws, lambda k: k == "notas", range(34, 40), [26])   # Z
    if not found:
        return []
    out = []
    for r in range(found[0] + 1, found[0] + 26):
        for c in range(26, 31):                                          # Z..AD
            if is_entry(ws.cell(r, c).value):
                out.append(_addr(c, r))
    return out


def opening_cells(wb):
    """The opening balances of every real loan and savings goal: Deudas'
    'Monto pendiente' and Ahorros' 'Lo que tengo hasta ahora', two columns to
    the right of the label. Placeholder bands (EJEMPLO, 'Nombre de tu Meta')
    are left alone. [(sheet, address)]"""
    out = []
    specs = (("Deudas", "monto pendiente", lambda ws, c: (ws.cell(2, c).value, ws.cell(6, c + 1).value)),
             ("Ahorros", "lo que tengo hasta ahora", lambda ws, c: (ws.cell(2, c).value, ws.cell(6, c).value)))
    for sheet, label, names in specs:
        if sheet not in wb.sheetnames:
            continue
        ws = wb[sheet]
        for r in range(6, 13):
            for c in range(1, 70):
                if key(ws.cell(r, c).value) == label:
                    name, category = names(ws, c)
                    if is_placeholder(name) or is_placeholder(category):
                        continue
                    out.append((sheet, _addr(c + 2, r)))
    return out


def year_texts(wb, old, new, skip):
    """Text cells that name the old year: [(sheet, address, new text)].
    `skip` holds the (sheet, address) pairs being emptied anyway."""
    pat = re.compile(rf"(?<!\d){old}(?!\d)")
    out = []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                v = cell.value
                if (isinstance(v, str) and not v.startswith("=") and pat.search(v)
                        and (ws.title, cell.coordinate) not in skip):
                    out.append((ws.title, cell.coordinate, pat.sub(str(new), v)))
    return out


def leftover_sheets(wb):
    """Empty leftover sheets ("Sheet1") that nothing refers to."""
    out = []
    for name in LEFTOVER_SHEETS:
        if name not in wb.sheetnames:
            continue
        ws = wb[name]
        if any(c.value is not None for row in ws.iter_rows() for c in row):
            continue
        if any(name + "!" in (formula_text(c.value) or "")
               for other in wb.worksheets for row in other.iter_rows() for c in row):
            continue
        out.append(name)
    return out


def make_plan(wb, old_year, new_year):
    """Everything the new year changes, read from the old workbook (openpyxl,
    formulas loaded). Pure: nothing is written."""
    months = {m: month_plan(wb[m]) for m in MONTHS if m in wb.sheetnames}
    skip = {(m, a) for m, p in months.items() for a in p["clear"]}
    return {
        "old": old_year, "new": new_year,
        "months": months,
        "opening": opening_cells(wb),
        "texts": year_texts(wb, old_year, new_year, skip),
        "delete": leftover_sheets(wb),
    }


# ------------------------------------------------------------------ Excel


def _excel_pids():
    import subprocess
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq EXCEL.EXE", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    return {int(m.group(1)) for m in re.finditer(r'"EXCEL\.EXE","(\d+)"', out, re.I)}


class Watchdog:
    """Kills our own Excel (and only it) when a call has not come back for
    HANG_SECONDS: a dialog or a hang would otherwise wait all night."""

    def __init__(self, pid, seconds=HANG_SECONDS):
        self.pid, self.seconds = pid, seconds
        self.last, self.fired = time.monotonic(), False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def tick(self):
        self.last = time.monotonic()

    def _run(self):
        while not self._stop.wait(5):
            if time.monotonic() - self.last > self.seconds:
                self.fired = True
                kill(self.pid)
                return

    def stop(self):
        self._stop.set()


def kill(pid):
    import subprocess
    if pid:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)


def apply_with_excel(path, plan, log=print):
    """Make the plan's edits on the workbook at `path` (a temp copy) in a new
    Excel instance of our own, recalculate, and save it in place."""
    import pythoncom
    import win32com.client as win32
    import win32process

    pythoncom.CoInitialize()
    before = _excel_pids()
    excel = win32.DispatchEx("Excel.Application")
    pid = None
    try:
        pid = win32process.GetWindowThreadProcessId(excel.Hwnd)[1]
    except Exception:  # noqa: BLE001
        new = _excel_pids() - before
        pid = new.pop() if len(new) == 1 else None
    log(f"  Excel started on its own (pid {pid}); the Excel already running is not touched")
    dog = Watchdog(pid)
    wb = None
    try:
        excel.Visible = False
        excel.DisplayAlerts = False
        excel.AskToUpdateLinks = False
        excel.ScreenUpdating = False
        excel.EnableEvents = False
        wb = excel.Workbooks.Open(os.path.abspath(path), 0, False)
        if wb.ReadOnly:
            raise RuntimeError("the copy opened read-only")
        excel.Calculation = -4135                      # manual while editing
        dog.tick()

        for sheet, p in plan["months"].items():
            ws = wb.Worksheets(sheet)
            for a in p["uncomment"]:
                ws.Range(a).ClearComments()
            for a in p["clear"]:
                ws.Range(a).MergeArea.ClearContents()
            if p["ink"]:
                ws.Range(p["ink"]).Font.Color = _bgr(INK)
            dog.tick()
            log(f"  {sheet}: {len(p['clear'])} entries emptied, {len(p['uncomment'])} notes removed")

        note = OPENING_NOTE.format(year=plan["old"])
        for sheet, a in plan["opening"]:
            rg = wb.Worksheets(sheet).Range(a)
            rg.MergeArea.ClearContents()
            cm = rg.Comment
            if cm is not None:
                old = cm.Text()
                if note not in old:
                    cm.Delete()
                    rg.AddComment(note + "\n\n" + old)
            else:
                rg.AddComment(note)
            dog.tick()
        log(f"  opening balances left blank with a note: "
            + ", ".join(f"{s}!{a}" for s, a in plan["opening"]))

        for sheet, a, text in plan["texts"]:
            wb.Worksheets(sheet).Range(a).Value = text
        log(f"  {len(plan['texts'])} text(s) now name {plan['new']}")

        for name in plan["delete"]:
            wb.Worksheets(name).Delete()
            log(f"  removed the empty leftover sheet '{name}'")

        first = [m for m in MONTHS if m in plan["months"]]
        if first:
            wb.Worksheets(first[0]).Activate()
        excel.Calculation = -4105                      # automatic again
        dog.tick()
        excel.CalculateFullRebuild()
        dog.tick()
        wb.SaveAs(os.path.abspath(path), 51)
        dog.tick()
        wb.Close(False)
        wb = None
        log("  Excel recalculated every formula and saved")
    except Exception as e:  # noqa: BLE001
        if dog.fired:
            raise RuntimeError(f"Excel stopped answering for {HANG_SECONDS}s and was closed (pid {pid})") from e
        raise
    finally:
        dog.stop()
        if wb is not None:
            try:
                wb.Close(False)
            except Exception:  # noqa: BLE001
                pass
        try:
            excel.Quit()
        except Exception:  # noqa: BLE001
            pass
        del excel
        pythoncom.CoUninitialize()
        # Quit normally ends it; a hung one is ended here, ours only.
        for _ in range(20):
            if pid is None or pid not in _excel_pids():
                break
            time.sleep(0.5)
        else:
            kill(pid)
            log(f"  our Excel (pid {pid}) did not exit and was ended")


def reopen_in_excel(path):
    """Open the finished file read-only in a new Excel of our own and read a
    few results back. The package was edited after Excel's save (theme,
    logo), so this proves Excel still opens it without a repair. Returns
    (sheets, Ene!P15, Consolidado Manual!A2's text)."""
    import pythoncom
    import win32com.client as win32
    import win32process

    pythoncom.CoInitialize()
    excel = win32.DispatchEx("Excel.Application")
    pid = win32process.GetWindowThreadProcessId(excel.Hwnd)[1]
    dog = Watchdog(pid)
    wb = None
    try:
        excel.Visible = False
        excel.DisplayAlerts = False
        excel.AskToUpdateLinks = False
        wb = excel.Workbooks.Open(os.path.abspath(path), 0, True)
        got = (wb.Worksheets.Count, wb.Worksheets("Ene").Range("P15").Value,
               wb.Worksheets("Consolidado Manual").Range("A2").Text)
        wb.Close(False)
        wb = None
        return got
    except Exception as e:  # noqa: BLE001
        if dog.fired:
            raise RuntimeError(f"Excel stopped answering for {HANG_SECONDS}s and was closed (pid {pid})") from e
        raise
    finally:
        dog.stop()
        if wb is not None:
            try:
                wb.Close(False)
            except Exception:  # noqa: BLE001
                pass
        try:
            excel.Quit()
        except Exception:  # noqa: BLE001
            pass
        del excel
        pythoncom.CoUninitialize()
        for _ in range(20):
            if pid not in _excel_pids():
                break
            time.sleep(0.5)
        else:
            kill(pid)


def _bgr(argb):
    rgb = argb[-6:]
    r, g, b = int(rgb[0:2], 16), int(rgb[2:4], 16), int(rgb[4:6], 16)
    return r + g * 256 + b * 65536


# ------------------------------------------------------------------ package


def theme_name(path):
    with zipfile.ZipFile(path) as z:
        m = re.search(r'<a:clrScheme name="([^"]*)"', z.read("xl/theme/theme1.xml").decode("utf-8"))
    return m.group(1) if m else None


ABS_PATH = re.compile(rb'<mc:AlternateContent[^>]*><mc:Choice Requires="x15"><x15ac:absPath [^>]*/>'
                      rb'</mc:Choice></mc:AlternateContent>')


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def old_logos(path, old=OLD_LOGOS):
    """The picture parts that are still the old wordmark."""
    with zipfile.ZipFile(path) as z:
        return [n for n in z.namelist() if n.startswith("xl/media/") and _sha(z.read(n)) in old]


def rename_theme(src, dst, name=THEME_NAME, logo=LOGO, old=OLD_LOGOS):
    """Copy the package, renaming the theme's colour scheme and swapping the
    old wordmark's picture for `logo` (the same part, so every anchor and
    size stays). Also drops the folder Excel saved it from (our temp folder),
    which Excel writes again on its next save. Every other part is copied
    byte for byte, so the cached values Excel just wrote stay. Returns the
    picture parts swapped."""
    new_logo = open(logo, "rb").read() if logo and os.path.exists(logo) else None
    swapped = []
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if new_logo and info.filename.startswith("xl/media/") and _sha(data) in old:
                data = new_logo
                swapped.append(info.filename)
            if info.filename == "xl/theme/theme1.xml":
                data = re.sub(rb'(<a:clrScheme name=")[^"]*(")', rb"\g<1>" + name.encode() + rb"\g<2>", data, count=1)
            elif info.filename == "xl/workbook.xml":
                data = ABS_PATH.sub(b"", data, count=1)
            zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = info.external_attr
            zout.writestr(zi, data)
    return swapped


# ------------------------------------------------------------------ build


def needs_categories(src, new_year):
    """True when a year from 2027 on is built from a source whose blocks are
    still 2026's (rows 15-33): it then gets the 25-row blocks and the 30
    categories. A source already grown (2027 for 2028) keeps its layout and
    its categories, including any added since (CATEGORIES-2027.md, §5)."""
    import block_layout
    import categories as cats_json
    if cats_json.for_year(new_year) is None:
        return False
    return set(block_layout.of_path(src).values()) == {block_layout.OLD}


def grow_and_categorize(path, work, log=print):
    """grow_blocks.py, then apply_categories.py, on copies in `work` (never
    in place, so neither writes to BACKUPS/; the budgets report, old -> new,
    goes in `work` too and is logged). Returns the finished copy. Either
    script refusing stops the build before anything is written."""
    import apply_categories
    import grow_blocks
    log("")
    log("The 25-row blocks (grow_blocks.py):")
    grown = os.path.join(work, "grown.xlsx")
    out, res = grow_blocks.run(path, grown, log=log)
    if out is None:
        shutil.copy2(path, grown)
    bad = [m for ok, m in res if not ok]
    if bad:
        raise RuntimeError(f"growing the blocks failed: {bad[:3]}")
    log("")
    log("The 30 categories of 2027 (apply_categories.py):")
    done = os.path.join(work, "categories.xlsx")
    budgets = os.path.join(work, "budgets.md")
    out, res, _ = apply_categories.run(grown, done, budgets=budgets, log=log)
    if out is None:
        shutil.copy2(grown, done)
    bad = [m for ok, m in res if not ok]
    if bad:
        raise RuntimeError(f"writing the categories failed: {bad[:3]}")
    if os.path.exists(budgets):
        with open(budgets, encoding="utf-8") as fh:
            log(fh.read())
    return done


def build(new_year, src=None, out=None, force=False, log=print, cards=True):
    import openpyxl

    old_year = new_year - 1
    src = src or ymir_paths.workbook_for_year(old_year)
    if not src or not os.path.exists(src):
        raise SystemExit(f"No workbook for {old_year} under {ymir_paths.describe()}")
    out = out or os.path.join(ymir_paths.excel_dir(), ymir_paths.workbook_name(new_year))
    if os.path.abspath(out) == os.path.abspath(src):
        raise SystemExit("Refusing to write over the source workbook.")
    if os.path.exists(out) and not force:
        raise SystemExit(f"{out} already exists. Nothing was touched (--force replaces it).")

    log(f"Source : {src}")
    log(f"Target : {out}")
    work = tempfile.mkdtemp(prefix=f"ymir_new_year_{new_year}_")
    snap = os.path.join(work, "source.xlsx")
    shutil.copy2(read_copy(src), snap)               # a verified-whole copy, never the original
    edit = os.path.join(work, f"edit {new_year}.xlsx")
    shutil.copy2(snap, edit)

    log("Planning (reading only):")
    plan = make_plan(openpyxl.load_workbook(snap), old_year, new_year)
    n = sum(len(p["clear"]) for p in plan["months"].values())
    log(f"  {n} entries in {len(plan['months'])} months, {len(plan['opening'])} opening balances, "
        f"{len(plan['texts'])} year texts, leftover sheets: {plan['delete'] or 'none'}")

    log("Editing in Excel:")
    apply_with_excel(edit, plan, log)

    log(f"Naming the theme '{THEME_NAME}', swapping the logo:")
    final = os.path.join(work, "final.xlsx")
    swapped = rename_theme(edit, final)
    log(f"  theme was '{theme_name(edit)}', now '{theme_name(final)}'")
    log(f"  the month logo now reads Financial ({', '.join(swapped) or 'no old logo found'})")

    if cards and new_year >= CARDS_FROM:
        import redesign_cards
        log("")
        log("The credit-card redesign (redesign_cards.py):")
        carded = os.path.join(work, "cards.xlsx")
        redesign_cards.run(final, carded, redesign_cards.STEPS, log=log)
        final = carded

    if needs_categories(snap, new_year):
        final = grow_and_categorize(final, work, log)

    if os.path.exists(out):
        import build_excel
        kept = build_excel.backup_before_overwrite(out)
        log(f"  kept the file being replaced: {kept}")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    shutil.copy2(final, out)
    log(f"Wrote {out} ({os.path.getsize(out) / 1e6:.1f} MB)")

    log("\nChecking against the source:")
    ok = report(compare(snap, out, plan_removed=plan["delete"], old_year=old_year), log)
    sheets, p15, a2 = reopen_in_excel(final)
    log(f"  Excel reopens the finished file: {sheets} sheets, Ene!P15 = {p15}, "
        f"Consolidado Manual!A2 = {a2!r}")
    shutil.rmtree(work, ignore_errors=True)
    return ok


# ------------------------------------------------------------------ check


def _package_text(path):
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if n.endswith((".xml", ".rels", ".vml")):
                yield n, z.read(n).decode("utf-8", "replace")


def _sheet_facts(ws):
    formulas, values = {}, {}
    for row in ws.iter_rows():
        for c in row:
            if c.value is None:
                continue
            f = formula_text(c.value)
            if f is not None:
                formulas[c.coordinate] = f
            values[c.coordinate] = f if f is not None else c.value
    dv = sorted((str(d.sqref), d.type, d.formula1, d.formula2) for d in ws.data_validations.dataValidation)
    cf = sorted((str(r.sqref), len(r.rules)) for r in ws.conditional_formatting)
    merged = sorted(str(r) for r in ws.merged_cells.ranges)
    return {"formulas": formulas, "values": values, "dv": dv, "cf": cf, "merged": merged,
            "charts": len(ws._charts), "images": len(ws._images)}


def _categories_list(wb):
    if "Categorias" not in wb.sheetnames:
        return []
    ws = wb["Categorias"]
    return [ws.cell(r, 1).value for r in range(2, ws.max_row + 1) if ws.cell(r, 1).value not in (None, "")]


def changed_layout(old_f, new_f):
    """(months whose blocks grew from 2026's rows to 2027's, True when the new
    file has the 30 categories of 2027 and the old one does not)."""
    import block_layout
    import categories as cats_json

    def layouts(wb):
        try:
            return block_layout.of_workbook(wb)
        except block_layout.LayoutError:
            return {}
    lo, ln = layouts(old_f), layouts(new_f)
    grown = {m for m in MONTHS if lo.get(m) == block_layout.OLD and ln.get(m) == block_layout.GROWN}
    new_names = _categories_list(new_f)
    recat = bool(grown) and new_names == cats_json.categories() and _categories_list(old_f) != new_names
    return grown, recat


def _canon(facts, sheet=None, grown=(), gb=None):
    """Dropdowns and conditional formats as cell sets (Excel splits and
    reorders their ranges as it likes), moved as the insert moves them when
    `sheet` is in `grown`; merged ranges moved likewise."""
    import grow_blocks
    gb = gb or grow_blocks
    move = sheet in grown
    cells = (lambda sq: gb.shifted_cells(sq)) if move else (lambda sq: gb.area_cells(sq))
    by_rule = {}
    for sqref, typ, f1, f2 in facts["dv"]:
        by_rule.setdefault((typ, f1, f2), set()).update(cells(sqref))
    out = dict(facts)
    out["dv"] = sorted((tuple(sorted(c)), t, f1, f2) for (t, f1, f2), c in by_rule.items())
    out["cf"] = sorted((tuple(sorted(cells(sq))), n) for sq, n in facts["cf"])
    out["merged"] = sorted(gb.shift_area(m) for m in facts["merged"]) if move else facts["merged"]
    return out


def shifted_facts(facts, sheet, grown, gb):
    """An old file's sheet facts (_sheet_facts) as they read once every month
    in `grown` has had grow_blocks' insert: each cell where the insert put it,
    each formula rewritten as Excel rewrites it."""
    from openpyxl.utils.cell import coordinate_from_string

    def where(coord):
        if sheet not in grown:
            return coord
        col, row = gb.shift_cell(*coordinate_from_string(coord))
        return f"{col}{row}"
    out = dict(facts)
    out["formulas"] = {where(c): gb.shift_formula(f, sheet, grown) for c, f in facts["formulas"].items()}
    out["values"] = {where(c): (gb.shift_formula(v, sheet, grown) if formula_text(v) is not None else v)
                     for c, v in facts["values"].items()}
    return _canon(out, sheet, grown, gb)


def compare(old_path, new_path, plan_removed=None, old_year=None):
    """[(ok, message)] for the new year's file against the old one."""
    import openpyxl

    res = []

    def check(ok, msg):
        res.append((bool(ok), msg))

    old_f = openpyxl.load_workbook(old_path)
    new_f = openpyxl.load_workbook(new_path)
    new_v = openpyxl.load_workbook(new_path, data_only=True)
    old_year = old_year or ymir_paths.workbook_year(old_path) or (ymir_paths.workbook_year(new_path) or 1) - 1
    plan = make_plan(old_f, old_year, old_year + 1)
    removed = plan["delete"] if plan_removed is None else plan_removed
    # The year the card redesign is first made (2026 -> 2027), what it owns
    # is set apart here and checked by redesign_cards.check() below.
    import redesign_cards as rc
    redesigned = rc.has_redesign(new_f) and not rc.has_redesign(old_f)
    # The year the blocks grow to 25 rows (2026 -> 2027), the old file is read
    # as Excel's insert moved it, and the year the 30 categories arrive, what
    # they rewrite is set apart; both are checked by their own scripts below.
    import apply_categories as ac
    import grow_blocks as gb
    grown, recat = changed_layout(old_f, new_f)
    spill = ac.spill_cells() if recat else set()

    def where(sheet, coord):
        """Where an old file's cell is in the new one."""
        if sheet not in grown:
            return coord
        from openpyxl.utils.cell import coordinate_from_string
        col, row = gb.shift_cell(*coordinate_from_string(coord))
        return f"{col}{row}"

    def owned(sheet, coord):
        """A cell (new coordinates) that the grow or the categories write."""
        if sheet in grown and gb._in_new_rows(coord):
            return True
        return recat and (ac.allowed_input(sheet, coord) or (sheet, coord) in spill)

    want = [s for s in old_f.sheetnames if s not in removed]
    check(new_f.sheetnames == want,
          f"sheets: {len(new_f.sheetnames)} in order" + (f", without {', '.join(removed)}" if removed else "")
          + ("" if new_f.sheetnames == want else f" -- got {new_f.sheetnames}"))

    emptied = {(m, where(m, a)) for m, p in plan["months"].items() for a in p["clear"]}
    emptied |= set(plan["opening"])
    texts = {(s, where(s, a)) for s, a, _ in plan["texts"]}
    tot = {"formulas": 0, "dv": 0, "charts": 0, "images": 0, "cf": 0}
    for name in want:
        if name not in new_f.sheetnames:
            continue
        a, b = _sheet_facts(old_f[name]), _sheet_facts(new_f[name])
        if grown:
            a, b = shifted_facts(a, name, grown, gb), _canon(b)
            for facts in (a, b):
                for k in ("formulas", "values"):
                    facts[k] = {c: v for c, v in facts[k].items() if not owned(name, c)}
        if redesigned and name == "Tarjetas":
            # Rebuilt as one table: each old line must be in it, the rest is rc.check's.
            new_lines = {(ln["bank"], ln["currency"], ln["limit"]) for ln in rc.read_lines(new_f[name])}
            lost = [(ln["name"], ln["currency"]) for ln in rc.read_old_lines(old_f[name])
                    if (ln["bank"], ln["currency"], ln["limit"]) not in new_lines]
            check(not lost, f"{name}: rebuilt by the card redesign; every {old_year} card line is in the new "
                  "table (bank, currency, limit)" + ("" if not lost else f" -- missing {lost}"))
            continue
        if redesigned:
            for facts in (a, b):
                for k in ("formulas", "values"):
                    facts[k] = {c: v for c, v in facts[k].items() if not rc.owns(name, c, v)}
                facts["dv"] = [d for d in facts["dv"] if not rc.owns_validation(name, d)]
                facts["merged"] = [m for m in facts["merged"] if m not in rc.owned_merges(name)]
            b["charts"] -= rc.charts_added(name)
        tmpl_a = {c: f for c, f in a["formulas"].items() if (name, c) not in emptied}
        tmpl_b = b["formulas"]
        diff = sorted(set(tmpl_a.items()) ^ set(tmpl_b.items()))
        check(not diff, f"{name}: {len(tmpl_b)} template formulas, identical cell by cell"
              + (" (the card redesign's cells apart)" if redesigned and name in MONTHS else "")
              + (" (as the insert moved them; its new rows apart)" if name in grown else "")
              + (" (the 30 categories' cells apart)" if recat and name in ("Categorias", "Consolidado Manual")
                 else "")
              + ("" if not diff else f" -- {len(diff)} differ, e.g. {diff[:3]}"))
        for k in ("dv", "cf", "merged"):
            check(a[k] == b[k], f"{name}: {k} {len(b[k])} = {len(a[k])}")
        for k in ("charts", "images"):
            check(a[k] == b[k], f"{name}: {k} {b[k]} = {a[k]}"
                  + (f" (+{rc.charts_added(name)} of the card redesign)" if redesigned and k == "charts"
                     and rc.charts_added(name) else ""))
        tot["formulas"] += len(tmpl_b)
        for k in ("dv", "cf"):
            tot[k] += len(b[k])
        for k in ("charts", "images"):
            tot[k] += b[k]
        # Every constant outside what was emptied or relabelled is unchanged:
        # the categories, budgets, fixed expenses, cards, terms and labels.
        kept = {c: v for c, v in a["values"].items()
                if (name, c) not in emptied and (name, c) not in texts and formula_text(v) is None}
        changed = [c for c, v in kept.items() if b["values"].get(c) != v]
        check(not changed, f"{name}: {len(kept)} typed values kept (labels, categories, budgets, cards)"
              + ("" if not changed else f" -- {len(changed)} changed, e.g. {changed[:5]}"))

    names_a = {n: d.attr_text for n, d in old_f.defined_names.items()}
    names_b = {n: d.attr_text for n, d in new_f.defined_names.items()}
    if redesigned:
        names_b = {n: t for n, t in names_b.items() if n not in rc.names_added()}
    check(names_a == names_b, f"defined names: {sorted(names_b)}"
          + (f" (+{', '.join(sorted(rc.names_added()))} of the card redesign)" if redesigned else ""))

    # The months are empty, and Excel left a cached result behind.
    left = [f"{m}!{where(m, a)}" for m, p in plan["months"].items() for a in p["clear"]
            if new_f[m][where(m, a)].value not in (None, "")]
    check(not left, f"months emptied: {sum(len(p['clear']) for p in plan['months'].values())} entries"
          + ("" if not left else f" -- still there: {left[:5]}"))
    inked = [f"{m}!E{r}" for m, p in plan["months"].items() if p["ink"]
             for r in range(LEDGER_FIRST, int(p["ink"].split(":E")[1]) + 1)
             if (new_f[m][f"E{r}"].font.color is not None and new_f[m][f"E{r}"].font.color.type == "rgb"
                 and new_f[m][f"E{r}"].font.color.rgb not in (INK, "FF000000"))]
    check(not inked, "ledger amounts carry no card colour" + ("" if not inked else f" -- {inked[:5]}"))
    notes = [f"{m}!{where(m, a)}" for m, p in plan["months"].items() for a in p["uncomment"]
             if new_f[m][where(m, a)].comment is not None]
    check(not notes, "notes on the 2026 entries removed" + ("" if not notes else f" -- {notes[:5]}"))

    note = OPENING_NOTE.format(year=old_year)
    bad = [f"{s}!{a}" for s, a in plan["opening"]
           if new_f[s][a].value not in (None, "") or new_f[s][a].comment is None
           or note not in new_f[s][a].comment.text]
    check(not bad and plan["opening"],
          f"opening balances blank with the note '{note}': "
          + ", ".join(f"{s}!{a}" for s, a in plan["opening"]) + ("" if not bad else f" -- wrong: {bad}"))

    probes = [("Ene", "P15"), ("Ene", "D22"), ("RESUMEN", "F4"), ("Consolidado Manual", "A2")]
    missing = [f"{s}!{a}" for s, a in probes if s in new_v.sheetnames and new_v[s][a].value is None]
    uncached = sum(1 for ws in new_f.worksheets for row in ws.iter_rows() for c in row
                   if formula_text(c.value) is not None and new_v[ws.title][c.coordinate].value is None)
    check(not missing, f"cached values present ({', '.join(f'{s}!{a}' for s, a in probes)}); "
          f"{uncached} formulas cache an empty result")

    tn = theme_name(new_path)
    check(tn == THEME_NAME, f"theme named '{tn}'")
    hits = [n for n, t in _package_text(new_path) if OLD_NAME.lower() in t.lower()]
    check(not hits, f"no '{OLD_NAME}' in any text part" + ("" if not hits else f" -- in {hits}"))
    logos = old_logos(new_path)
    check(not logos, f"no '{OLD_NAME}' logo among the pictures" + ("" if not logos else f" -- {logos}"))
    pat = re.compile(rf"(?<!\d){old_year}(?!\d)")
    # The redesign's Tarjetas notes name the old year on purpose ("En la hoja
    # de 2026: balance ..."): where a blank figure was last seen.
    years = [(ws.title, c.coordinate) for ws in new_f.worksheets for row in ws.iter_rows() for c in row
             if isinstance(c.value, str) and pat.search(c.value)
             and not (redesigned and ws.title == "Tarjetas")]
    check(not years, f"no text names {old_year}" + (" (outside the redesign's Tarjetas notes)" if redesigned else "")
          + ("" if not years else f" -- {years[:5]}"))
    if redesigned:
        res += [(good, f"card redesign: {msg}") for good, msg in rc.check(new_path)]
    if grown:       # apply_categories.check() runs grow_blocks.check() too
        label, own_check = ("categories 2027", ac.check) if recat else ("grown blocks", gb.check)
        try:
            res += [(good, f"{label}: {msg}") for good, msg in own_check(new_path)]
        except ValueError as e:                    # a template the check cannot read is a failure, not a crash
            res.append((False, f"{label}: {e}"))
    if grown:
        check(len(grown) == len(plan["months"]), f"blocks grown from rows 15-33 to 15-39 in "
              f"{len(grown)} of {len(plan['months'])} months" + ("; the 30 categories of 2027" if recat else ""))
    check(True, f"totals: {tot['formulas']} template formulas, {tot['dv']} validations, "
          f"{tot['cf']} conditional formats, {tot['charts']} charts, {tot['images']} pictures")
    return res


def report(results, log=print):
    for ok, msg in results:
        log(f"  {'ok  ' if ok else 'FAIL'} {msg}")
    bad = sum(1 for ok, _ in results if not ok)
    log(f"  {len(results) - bad}/{len(results)} checks pass" + ("" if not bad else f", {bad} FAIL"))
    return bad == 0


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if len(sys.argv) >= 2 and sys.argv[1] == "check":
        cp = argparse.ArgumentParser(prog="new_year.py check")
        cp.add_argument("old")
        cp.add_argument("new")
        a = cp.parse_args(sys.argv[2:])
        print(f"{os.path.basename(a.old)} -> {os.path.basename(a.new)}")
        work = tempfile.mkdtemp(prefix="ymir_new_year_check_")
        old, new = os.path.join(work, "old.xlsx"), os.path.join(work, "new.xlsx")
        shutil.copy2(read_copy(a.old), old)          # whole copies, never the originals
        shutil.copy2(read_copy(a.new), new)
        ok = report(compare(old, new, old_year=ymir_paths.workbook_year(a.old)))
        shutil.rmtree(work, ignore_errors=True)
        sys.exit(0 if ok else 1)
    ap = argparse.ArgumentParser(description="Next year's workbook from this year's (see the docstring).")
    ap.add_argument("year", type=int, help="the new year, e.g. 2027")
    ap.add_argument("--from", dest="src", help="last year's workbook (default: found by its year)")
    ap.add_argument("--out", help="where to write (default: EXCEL DATA/Financial <year>.xlsx)")
    ap.add_argument("--force", action="store_true", help="replace an existing file (kept in BACKUPS/ first)")
    ap.add_argument("--no-cards", action="store_true",
                    help=f"leave out the credit-card redesign (applied from {CARDS_FROM} otherwise)")
    a = ap.parse_args()
    started = dt.datetime.now()
    ok = build(a.year, a.src, a.out, a.force, cards=not a.no_cards)
    print(f"\nDone in {(dt.datetime.now() - started).seconds}s" + ("" if ok else " -- SOME CHECKS FAILED"))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
