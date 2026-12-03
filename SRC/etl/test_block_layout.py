# -*- coding: utf-8 -*-
"""
Tests for the two block layouts, as every reader finds them (CATEGORIES-2027.md,
phase 4): 2026's Gastos Fijos and Variables in rows 15-33 with totals in row
34, and 2027's in rows 15-39 with totals in row 40. The workbooks are small
ones made on the spot; nothing real is read or written:

    python3 SRC/etl/test_block_layout.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import os
import shutil
import sys
import tempfile
import unittest

import openpyxl

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(os.path.dirname(HERE))]
import block_layout  # noqa: E402
import build_data  # noqa: E402

MARKER = "=Tutorial!$B$6"
LEDGER = "B$32:B$270"


def month(ws, last, names=None, budgets=None, values=False):
    """The blocks of one month on `ws`: header in row 14, category rows
    15..`last`, totals in `last` + 1. `names`/`budgets` are {row: value} for
    the Fijos block (Variables mirrors it with "V:" names). With `values`,
    the cells hold what Excel would have cached instead of formulas: "RD$"
    for the markers, the budgets and actuals as numbers."""
    names, budgets = names or {}, budgets or {}
    ws["L12"], ws["S12"] = "Gastos Fijos🌹", "Gastos Variables💌"
    ws["L14"] = ws["S14"] = "Categoría"
    for r in range(15, last + 2):
        for col in ("M", "O", "T", "V"):
            ws[f"{col}{r}"] = "RD$" if values else MARKER
    for r in range(15, last + 1):
        if r in names:
            ws[f"L{r}"], ws[f"S{r}"] = names[r], "V:" + names[r]
        ws[f"N{r}"] = ws[f"U{r}"] = budgets.get(r, 0)
        if values:
            ws[f"P{r}"] = ws[f"W{r}"] = 0
        else:
            ws[f"P{r}"] = f"=SUMIF({LEDGER}, L{r}, E$32:E$270)"
            ws[f"W{r}"] = f"=SUMIF({LEDGER}, S{r}, E$32:E$270)"
    for col in ("N", "P", "U", "W"):
        ws[f"{col}{last + 1}"] = (sum(budgets.values()) if col in "NU" else 0) if values \
            else f"=SUM({col}15:{col}{last})"
    ws[f"L{last + 1}"] = ws[f"S{last + 1}"] = "💘"
    return ws


def sheet(last, **kw):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ene"
    return month(ws, last, **kw)


class FindTest(unittest.TestCase):

    def test_both_layouts_are_read_from_the_totals(self):
        self.assertEqual(block_layout.of_sheet(sheet(33)), block_layout.OLD)
        self.assertEqual(block_layout.of_sheet(sheet(39)), block_layout.GROWN)
        self.assertEqual(list(block_layout.GROWN.rows), list(range(15, 40)))
        self.assertEqual(block_layout.GROWN.size, 25)
        self.assertEqual(block_layout.OLD.size, 19)

    def test_an_insert_at_the_total_row_is_refused(self):
        # Totals moved to row 40 but still adding 15-33: money in 34-39 would count nowhere.
        ws = sheet(33)
        for c in ("N", "P", "U", "W"):
            ws[f"{c}40"], ws[f"{c}34"] = f"=SUM({c}15:{c}33)", None
        with self.assertRaisesRegex(block_layout.LayoutError, "row 40"):
            block_layout.of_sheet(ws)

    def test_totals_that_disagree_or_are_missing_are_refused(self):
        ws = sheet(39)
        ws["W40"] = "=SUM(W15:W33)"
        with self.assertRaisesRegex(block_layout.LayoutError, "do not all add"):
            block_layout.of_sheet(ws)
        ws = sheet(39)
        for c in ("N", "P", "U", "W"):
            ws[f"{c}40"] = None
        with self.assertRaisesRegex(block_layout.LayoutError, "no row below"):
            block_layout.of_sheet(ws)
        ws = sheet(33)
        ws["L14"] = "Concepto"
        with self.assertRaisesRegex(block_layout.LayoutError, "header"):
            block_layout.of_sheet(ws)

    def test_a_read_only_workbook_and_absolute_sums_are_read_too(self):
        d = tempfile.mkdtemp()
        try:
            ws = sheet(39)
            ws["N40"] = "=SUM($N$15:$N$39)"
            path = os.path.join(d, "x.xlsx")
            ws.parent.save(path)
            wf = openpyxl.load_workbook(path, read_only=True)
            self.assertEqual(block_layout.of_workbook(wf), {"Ene": block_layout.GROWN})
            wf.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_months_that_differ_have_no_single_layout(self):
        self.assertEqual(block_layout.one({"Ene": block_layout.OLD, "Feb": block_layout.OLD}), block_layout.OLD)
        with self.assertRaises(block_layout.LayoutError):
            block_layout.one({"Ene": block_layout.OLD, "Feb": block_layout.GROWN})


class LedgerGateTest(unittest.TestCase):
    """write_gates.block_rows, which the write path and Erwin's intake use to
    decide whether a ledger amount is counted by its month's totals."""

    def rows(self, last, names):
        import write_gates
        f = sheet(last, names=names)
        v = sheet(last, names=names, values=True)
        return {cell: (cat, first, end) for cat, cell, first, end, _ in write_gates.block_rows(v, f)}

    def test_2026_rows_stop_at_33(self):
        got = self.rows(33, {15: "🏠 Renta", 33: "❗️Extra 1"})
        self.assertEqual(len(got), 38)
        self.assertEqual(got["P33"], ("❗️Extra 1", 32, 270))
        self.assertNotIn("P34", got)

    def test_2027_rows_34_to_39_are_counted(self):
        got = self.rows(39, {15: "🏠 Renta", 37: "🧳 Gastos de viaje"})
        self.assertEqual(len(got), 50)
        self.assertEqual(got["P37"], ("🧳 Gastos de viaje", 32, 270))
        self.assertEqual(got["W37"], ("V:🧳 Gastos de viaje", 32, 270))
        self.assertEqual(got["P39"], (None, 32, 270))
        self.assertNotIn("P40", got)          # the total row is not a category row

    def test_a_ledger_amount_on_a_category_in_row_37_has_no_gap(self):
        import write_gates
        d = tempfile.mkdtemp()
        try:
            wb = openpyxl.Workbook()
            ws = month(wb.active, 39, names={37: "🧳 Gastos de viaje"})
            ws.title = "Ene"
            ws["B32"], ws["E32"] = "🧳 Gastos de viaje", 1234.56
            ws["P37"] = 1234.56            # what Excel would cache for the SUMIF (openpyxl caches nothing)
            path = os.path.join(d, "x.xlsx")
            wb.save(path)
            # Formulas and values are read from the same file, so the
            # "values" the gate sees are the numbers typed above.
            self.assertEqual(write_gates.ledger_gaps(path), {})
            ws["P37"] = 0                  # in the ledger, counted nowhere
            wb.save(path)
            self.assertEqual(write_gates.ledger_gaps(path), {("Ene", "🧳 Gastos de viaje"): 1234.56})
        finally:
            shutil.rmtree(d, ignore_errors=True)


class IntakeBookTest(unittest.TestCase):

    def test_the_intake_reads_every_block_row_of_both_layouts(self):
        import intake
        d = tempfile.mkdtemp()
        try:
            for year, last, row in ((2026, 33, 33), (2027, 39, 37)):
                wb = openpyxl.Workbook()
                wb.active.title = "Categorias"
                wb["Categorias"]["A2"] = "🧳 Gastos de viaje"
                for m in build_data.MONTHS:
                    month(wb.create_sheet(m), last, names={row: "🧳 Gastos de viaje"}, budgets={row: 500})
                path = os.path.join(d, f"Financial {year}.xlsx")
                wb.save(path)
                book = intake.read_book(path)
                got = book["sheets"]["Dic"]["blocks"]["🧳 Gastos de viaje"]
                self.assertEqual(book["year"], year)
                self.assertEqual([(b["cell"], b["first"], b["last"], b["budget"]) for b in got],
                                 [(f"P{row}", 32, 270, 500)], year)
                self.assertEqual(book["sheets"]["Dic"]["blocks"]["V:🧳 Gastos de viaje"][0]["cell"], f"W{row}")
        finally:
            shutil.rmtree(d, ignore_errors=True)


class DashboardTest(unittest.TestCase):
    """build_data reads a block as the run of RD$ markers below its header;
    the last row of the run is the total."""

    def test_both_layouts_reconcile_with_their_own_total_row(self):
        for last in (33, 39):
            ws = sheet(last, names={15: "🏠 Renta", last: "🧳 Gastos de viaje"},
                       budgets={15: 10500, last: 789.01}, values=True)
            items, computed, total = build_data.read_budget_block(ws, 14, 12, "Ene", "fixed")
            self.assertEqual([i["category"] for i in items], ["🏠 Renta", "🧳 Gastos de viaje"], last)
            self.assertEqual(computed["budget"], 11289.01)
            self.assertEqual(total["budget"], 11289.01)   # read from row 34 or 40, and it matches

    def test_the_whole_month_reads_25_rows_in_2027(self):
        wb = openpyxl.Workbook()
        ws = month(wb.active, 39, names={r: f"cat {r}" for r in range(15, 40)}, values=True)
        ws.title = "Ene"
        out = build_data.read_month(wb, "Ene")
        self.assertEqual(len(out["fixed"]), 25)
        self.assertEqual(len(out["variable"]), 25)
        self.assertEqual(out["totals"]["fixed"], {"budget": 0.0, "actual": 0.0})


class OtherScriptsTest(unittest.TestCase):

    def test_consolidado_reads_each_months_rows(self):
        import build_excel
        old = ",".join(f"{m}!L15:L33,{m}!S15:S33" for m in build_data.MONTHS)
        self.assertEqual(build_excel.category_stack(),
                         f'=LET(x,VSTACK({old}),UNIQUE(FILTER(x,x<>"")))')      # the 2026 formula, as before
        grown = build_excel.category_stack({m: block_layout.GROWN for m in build_data.MONTHS})
        self.assertIn("Ene!L15:L39,Ene!S15:S39", grown)
        self.assertIn("Dic!L15:L39,Dic!S15:S39", grown)
        self.assertNotIn(":L33", grown)

    def test_the_variables_doughnut_reads_each_months_rows(self):
        import add_variables_chart as av
        chart = lambda name, ref: (name, -4120, 10.0, 20.0, 300.0, 200.0, (ref,))
        before = {m: [chart("Chart 1", "=SERIES(,Ene!$Z$15:$Z$21,Ene!$AD$15:$AD$21,1)"),
                      chart("Chart 2", "=SERIES(,Ene!$L$15:$L$39,Ene!$P$15:$P$39,1)"),
                      chart("Chart 3", "=SERIES(,Ene!$F$14:$F$18,Ene!$I$14:$I$18,1)")]
                  for m in build_data.MONTHS}
        jobs, problems = av.plan(before, {m: block_layout.GROWN for m in build_data.MONTHS})
        self.assertEqual(problems, [])
        self.assertEqual((jobs[0]["cats"], jobs[0]["vals"]), ("$S$15:$S$39", "$W$15:$W$39"))
        _, problems = av.plan(before, {m: block_layout.OLD for m in build_data.MONTHS})
        self.assertEqual(len(problems), 12)               # a 2027 chart is not a 2026 Fijos doughnut

    def test_the_dropdown_groups_of_2027_come_from_the_json(self):
        import categories
        import reorganize_lists as rl
        self.assertEqual(rl.groups_for(2026), (rl.GROUPS, rl.RENAMES, rl.DROP))
        groups, renames, drop = rl.groups_for(2027)
        self.assertEqual((renames, drop), ({}, set()))
        keys = [k for _, ks in groups for k in ks]
        self.assertEqual(keys, [rl.key(n) for n in categories.categories()])     # JSON order
        self.assertEqual(groups[0][0], "Hogar")

    def test_an_orphan_gets_a_free_row_of_the_grown_block(self):
        import give_orphans_a_row as go
        d = tempfile.mkdtemp()
        try:
            wb = openpyxl.Workbook()
            wb.remove(wb.active)
            for m in build_data.MONTHS:
                ws = month(wb.create_sheet(m), 39, names={r: f"cat {r}" for r in range(15, 39)})
            ws = wb["Ene"]
            ws["B40"], ws["E40"] = "🧳 Gastos de viaje", 80.0
            path = os.path.join(d, "x.xlsx")
            wb.save(path)
            plan, problems = go.plan(path)
            self.assertEqual(problems, [])
            self.assertEqual(plan, [("Ene", "🧳 Gastos de viaje", 39, 80.0)])   # row 39 is the free one
        finally:
            shutil.rmtree(d, ignore_errors=True)


class LedgerCategoryGate(unittest.TestCase):
    """Phase 6: the new-category recipe writes Categorias!A32/B32 (a name and
    its GRUPO). The gate "every category written is a Categorias string" is
    for the ledger's CATEGORIA cells, not for that group label."""

    def test_only_month_ledger_b_cells_count(self):
        import write_gates
        inputs = [(("Categorias", "A32"), None, "🧪 Prueba"), (("Categorias", "B32"), None, "Prueba"),
                  (("Ene", "B32"), None, "🛒 Supermercado"), (("Ene", "B40"), None, "x"),
                  (("Ene", "B16"), None, "🎧Music"), (("Ene", "E32"), None, "10"),
                  (("Consolidado Manual", "B40"), None, "y")]
        got = write_gates.ledger_category_inputs(inputs)
        self.assertEqual(got, [(("Ene", "B32"), "🛒 Supermercado"), (("Ene", "B40"), "x")])


class ConsolidadoSpill(unittest.TestCase):
    """A category name typed into a month's block grows (or shrinks) the hidden
    Consolidado Manual's spill: that is a consequence, not a stray edit."""

    def test_names_written_into_blocks(self):
        import write_gates
        inputs = [(("Ene", "S34"), None, "🧪 Prueba"), (("Ene", "B32"), None, "x"), (("Categorias", "A32"), None, "n"),
                  (("Dic", "L20"), "🏠 Renta", None)]
        self.assertEqual(write_gates.block_names_written(inputs), {"🧪 Prueba", "🏠 Renta"})

    def test_appended_and_mid_list_names_are_explained(self):
        import write_gates
        A = lambda *r: [(n, *v) for n, v in r]
        before = A(("a", (1, 0, 1, 0.5)), ("c", (1, 0, 1, 0.5)))
        after = A(("a", (1, 0, 1, 0.5)), ("b", (0, 0, 0, 0)), ("c", (1, 0, 1, 0.5)))   # b joined mid-list
        inputs = [(("Ene", "S34"), None, "b"), (("Consolidado Manual", "A2"), "=f()", "=g()"),
                  (("Consolidado Manual", "A4"), None, "c")]
        computed = [(("Consolidado Manual", "F3"), "c: x", "b: x"), (("Consolidado Manual", "B3"), 1, 0),
                    (("Consolidado Manual", "E3"), 0.5, 0)]
        i, c = write_gates.spill_adjust(before, after, {"b"}, inputs, computed)
        self.assertEqual(i, [(("Ene", "S34"), None, "b")])
        self.assertEqual(c, [])                  # c only changed rows; its own amounts are the same
        # a real amount on c still shows, at c's new row
        after2 = A(("a", (1, 0, 1, 0.5)), ("b", (0, 0, 0, 0)), ("c", (6, 0, 6, 0.5)))
        i, c = write_gates.spill_adjust(before, after2, {"b"}, inputs, computed)
        self.assertEqual(c, [(("Consolidado Manual", "B4"), 1, 6), (("Consolidado Manual", "D4"), 1, 6)])

    def test_a_name_nobody_wrote_is_not_excused(self):
        import write_gates
        before = [("a", 0, 0, 0, 0)]
        after = [("a", 0, 0, 0, 0), ("z", 0, 0, 0, 0)]
        inputs = [(("Consolidado Manual", "A3"), None, "z")]
        self.assertEqual(write_gates.spill_adjust(before, after, {"b"}, inputs, []), (inputs, []))
        self.assertEqual(write_gates.spill_adjust(before, after, set(), inputs, []), (inputs, []))


if __name__ == "__main__":
    unittest.main()
