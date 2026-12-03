# -*- coding: utf-8 -*-
"""
PHASE2 section 9.4 -- give every month a GASTOS VARIABLES doughnut.

Each month sheet has three charts and each doughnut sits directly above its own
block: Chart 2 over Gastos Fijos (L/P), Chart 1 over Abono a Ahorros (Z/AD).
The slot above Gastos Variables (S/W) is taken by Chart 3, "Ingresos y Gastos",
so the variable half of every month's spending is charted nowhere -- including
all eight categories recovered in section 8.10.

This adds a fourth chart per month, mirroring Chart 2 exactly (xlDoughnut, same
size and top) but over S15:S33 / W15:W33 (S15:S39 / W15:W39 from 2027: the
rows are read from each month by block_layout.py). W is the actual-spend column
(=SUMIF over the ledger), the mirror of P on the fijos side; U is Presupuestado
and is deliberately NOT charted.

Placed to the right of the rightmost existing chart so nothing moves. Because it
does not sit above its own block it carries a title, read per sheet from S12
(the headers differ every month: Variables + a seasonal emoji).

Additive only: no cell is written, no existing chart is touched.

Usage:  python SRC/etl/add_variables_chart.py <out.xlsx>
Writes to <out.xlsx>; promoting it over the live workbook is the operator's call.
"""
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ymir_paths as p
import block_layout

MONTHS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun",
          "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]

XL_DOUGHNUT = -4120
NEW_NAME = "Chart Variables"
GAP = 85.0                    # matches the spacing between the existing three


def block_range(col, lay):
    """'$S$15:$S$33' for a month whose blocks are rows 15-33 (block_layout)."""
    return "$%s$%d:$%s$%d" % (col, lay.first, col, lay.last)


def census(path):
    """Every chart property that must not drift. Read-only."""
    import win32com.client as win32
    excel = win32.DispatchEx("Excel.Application")
    excel.Visible = False
    excel.DisplayAlerts = False
    out = {}
    try:
        wb = excel.Workbooks.Open(os.path.abspath(path), ReadOnly=True)
        for m in MONTHS:
            ws = wb.Worksheets(m)
            charts = []
            for i in range(1, ws.ChartObjects().Count + 1):
                co = ws.ChartObjects(i)
                ch = co.Chart
                series = []
                for s in range(1, ch.SeriesCollection().Count + 1):
                    series.append(str(ch.SeriesCollection(s).Formula))
                charts.append((
                    str(co.Name), int(ch.ChartType),
                    round(float(co.Left), 1), round(float(co.Top), 1),
                    round(float(co.Width), 1), round(float(co.Height), 1),
                    tuple(series),
                ))
            out[m] = charts
        wb.Close(SaveChanges=False)
    finally:
        try:
            excel.Quit()
        except Exception:
            pass
    return out


def plan(before, layouts):
    """Placement per month, computed from that month's own geometry.
    layouts: {month: block_layout.Layout}."""
    jobs, problems = [], []
    for m in MONTHS:
        lay = layouts[m]
        charts = before[m]
        if len(charts) != 3:
            problems.append("%s has %d charts, expected 3" % (m, len(charts)))
            continue
        if any(c[0] == NEW_NAME for c in charts):
            problems.append("%s already has a %r" % (m, NEW_NAME))
            continue
        fijos = [c for c in charts
                 if any(block_range("L", lay) in f for f in c[6])]
        if len(fijos) != 1:
            problems.append("%s: could not identify the Fijos doughnut" % m)
            continue
        model = fijos[0]
        right_edge = max(c[2] + c[4] for c in charts)
        jobs.append({
            "month": m,
            "left": round(right_edge + GAP, 1),
            "top": model[3],
            "width": model[4],
            "height": model[5],
            "cats": block_range("S", lay),      # categories, mirrors L
            "vals": block_range("W", lay),      # actual spend, mirrors P
        })
    return jobs, problems


def apply_com(path, jobs, titles):
    import win32com.client as win32
    excel = win32.DispatchEx("Excel.Application")
    excel.Visible = False
    excel.DisplayAlerts = False
    try:
        wb = excel.Workbooks.Open(os.path.abspath(path))
        for j in jobs:
            m = j["month"]
            ws = wb.Worksheets(m)
            co = ws.ChartObjects().Add(j["left"], j["top"], j["width"], j["height"])
            co.Name = NEW_NAME
            ch = co.Chart
            ch.ChartType = XL_DOUGHNUT
            ch.SeriesCollection().NewSeries()
            s = ch.SeriesCollection(1)
            s.XValues = ws.Range(j["cats"])
            s.Values = ws.Range(j["vals"])
            ch.HasLegend = True
            ch.HasTitle = True
            ch.ChartTitle.Text = titles[m]
        wb.Save()
        wb.Close(SaveChanges=False)
    finally:
        try:
            excel.Quit()
        except Exception:
            pass


def read_titles(path):
    """Block header per month, from S12 -- they differ every month."""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True)
    out = {}
    for m in MONTHS:
        v = wb[m]["S12"].value
        out[m] = (str(v).strip() if v else "Gastos Variables")
    wb.close()
    return out


def main(out):
    src = p.current_workbook()
    print("source:", src)

    before = census(src)
    titles = read_titles(src)
    jobs, problems = plan(before, block_layout.of_path(src))

    print("\nplanned (%d months):" % len(jobs))
    for j in jobs:
        print("   %-4s left=%-8.1f top=%-6.1f %.0fx%.0f   title=%r"
              % (j["month"], j["left"], j["top"], j["width"], j["height"],
                 titles[j["month"]]))
    if problems:
        print("\n*** REFUSING ***")
        for x in problems:
            print("   ", x)
        sys.exit(1)

    shutil.copy2(src, out)
    apply_com(out, jobs, titles)
    after = census(out)

    print("\n=== GATE 1: existing charts unchanged ===")
    drift = 0
    for m in MONTHS:
        old = before[m]
        new = [c for c in after[m] if c[0] != NEW_NAME]
        if old != new:
            drift += 1
            print("   %s DRIFTED" % m)
            for a, b in zip(old, new):
                if a != b:
                    print("      was:", a)
                    print("      now:", b)
    print("   %s" % ("all 12 months identical" if not drift
                     else "*** %d month(s) drifted ***" % drift))

    print("\n=== GATE 2: exactly one new chart per month ===")
    bad = [m for m in MONTHS
           if len([c for c in after[m] if c[0] == NEW_NAME]) != 1]
    print("   %s" % ("12/12 added" if not bad else "*** missing/dup: %s ***" % bad))
    for m in MONTHS[:2]:
        for c in after[m]:
            if c[0] == NEW_NAME:
                print("   %s -> %s" % (m, c[6][0]))

    print("\nwrote:", out)
    if drift or bad:
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1])
