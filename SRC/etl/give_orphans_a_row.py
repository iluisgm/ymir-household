# -*- coding: utf-8 -*-
"""
Stage 0 part two, VARIABLE half.

Every orphaned category -- real spending sitting in a month's ledger with no row
in that month's budget block -- gets a row in the VARIABLES block.

No insertion, no formulas written, no formatting touched. The blank rows already
exist inside the marker run (15-33, total at 34, in 2026; 15-39, total at 40,
from 2027: read from each month by block_layout.py) and already carry
  T = '=Tutorial!$B$6'
  U = '=IF($B$9=TRUE, <prev month>!U<r>, 0)'     <- budget, left exactly as is
  W = '=SUMIF(B32:B27x, S<r>, E32:E27x)'         <- lights up on its own
so writing the category name into S is the entire change. Amounts stay unlinked
from categories, which is what Beto asked for.

Usage: python3 part2.py <out.xlsx>
"""
import openpyxl, shutil, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ymir_paths as p
import block_layout

MONTHS = ["Ene","Feb","Mar","Abr","May","Jun","Jul","Ago","Sep","Oct","Nov","Dic"]
CAT_COL_FIJOS, CAT_COL_VAR = 12, 19      # L, S
n = lambda v: str(v).strip() if v is not None else ""


def plan(path):
    """Which (month, category, target row) -- computed, never hardcoded."""
    wf = openpyxl.load_workbook(path, data_only=False)
    wv = openpyxl.load_workbook(path, data_only=True)
    out, problems = [], []
    for m in MONTHS:
        ws, wsv = wf[m], wv[m]
        rows = block_layout.of_sheet(ws).rows     # the month's own block rows
        budgeted = set()
        for col in (CAT_COL_FIJOS, CAT_COL_VAR):
            for r in rows:
                v = n(ws.cell(r, col).value)
                if v and not v.startswith("="):
                    budgeted.add(v)
        spend = {}
        for r in range(32, 275):
            c = n(ws.cell(r, 2).value)
            a = wsv.cell(r, 5).value
            if c and isinstance(a, (int, float)):
                spend[c] = spend.get(c, 0.0) + float(a)
        orphans = {k: round(v, 2) for k, v in spend.items() if k not in budgeted}

        free = [r for r in rows
                if not n(ws.cell(r, CAT_COL_VAR).value)]
        if len(orphans) > len(free):
            problems.append("%s needs %d rows, only %d free" % (m, len(orphans), len(free)))
        for (cat, amt), row in zip(sorted(orphans.items(), key=lambda x: -x[1]), free):
            out.append((m, cat, row, amt))
    return out, problems


def apply_com(path, assignments):
    import win32com.client as win32
    excel = None
    try:
        excel = win32.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        wb = excel.Workbooks.Open(os.path.abspath(path))
        for m, cat, row, _amt in assignments:
            ws = wb.Worksheets(m)
            cell = ws.Cells(row, CAT_COL_VAR)
            if n(cell.Value):
                raise RuntimeError("%s!S%d is not empty -- refusing" % (m, row))
            cell.Value = cat
        excel.CalculateFullRebuild()
        wb.SaveAs(os.path.abspath(path), FileFormat=51)
        wb.Close(SaveChanges=False)
        excel.Quit()
        excel = None
    finally:
        if excel is not None:
            try:
                excel.Quit()
            except Exception:
                pass


def main(out):
    src = p.current_workbook()
    assignments, problems = plan(src)
    print("orphans to give a budget row (%d):" % len(assignments))
    tot = 0.0
    for m, cat, row, amt in assignments:
        print("   %-4s S%-3d  %-34s RD$ %10.2f" % (m, row, cat[:34], amt))
        tot += amt
    print("   %-45s RD$ %10.2f" % ("TOTAL to become visible", tot))
    if problems:
        print("\n*** NOT ENOUGH ROOM ***")
        for x in problems:
            print("   ", x)
        sys.exit(1)
    shutil.copy2(src, out)
    apply_com(out, assignments)
    print("\nwrote:", out)


if __name__ == "__main__":
    main(sys.argv[1])
