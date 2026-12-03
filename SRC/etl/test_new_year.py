# -*- coding: utf-8 -*-
"""
Tests for new_year.py: which cells count as a year's entries, the opening
balances, the leftover sheet, the theme's name, and the check that compares
two years' files. Excel is not needed: the workbooks here are small ones made
on the spot, and nothing real is read or written:

    python3 SRC/etl/test_new_year.py

The real build is checked by `python3 SRC/etl/new_year.py check <old> <new>`.
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import datetime as dt
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

import openpyxl
from openpyxl.comments import Comment
from openpyxl.worksheet.datavalidation import DataValidation

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(os.path.dirname(HERE))]
import build_data  # noqa: E402
import new_year  # noqa: E402


def month(wb, name="Ene", grown=False):
    """A month sheet with the labels new_year.py anchors on, and a few of
    every kind of cell: entries, template formulas, budgets, markers. Its
    blocks are 2026's rows 15-33 (totals in 34), or 2027's 15-39 (totals in
    40) when `grown`, with what sits below them in L:X six rows lower."""
    ws = wb.create_sheet(name)
    d = 6 if grown else 0
    for a, text in {"B31": "CATEGORÍA", "F12": "Estimado", "H12": "Actual", "Z14": "Categoría",
                    "AC14": "Actual", "Z26": "Categoría", "AC26": "Actual",
                    "L14": "Categoría", "S14": "Categoría"}.items():
        ws[a] = text
    for c in ("N", "P", "U", "W"):
        ws[f"{c}{34 + d}"] = f"=SUM({c}15:{c}{33 + d})"
    ws["L15"] = "🛒 Supermercado"
    ws["G22"] = f"=N{34 + d}+U{34 + d}+AB22+AB34"   # AB34 is Abono a Deudas: it never moves
    ws.add_data_validation(DataValidation(type="list", formula1="PF_Categorias", sqref=f"L15:L{33 + d} S15:S{33 + d}"))
    ws["G14"] = 120000                              # expected income: a budget, kept
    ws["I14"] = "=22000+23000.50"                   # income received: an entry
    ws["I15"] = "=IF($B$9=TRUE,Dic!I15,0)"          # template formula, kept
    ws["I16"] = 64500
    ws["I16"].comment = Comment("Jan 7th, Jan 21st", "Ana")
    ws["N15"] = 11500                               # a budget, kept
    ws["P15"] = "=SUMIF(B$32:B$270, L15, E$32:E$270)"
    ws["D22"] = "=SUM(I14:I18)"
    ws["AD15"] = "=150+150"
    ws["AD27"] = 15000
    ws["AB27"] = "=400*57"                          # a budget written as a sum: kept
    for r in range(32, 40):
        ws[f"D{r}"] = "=Tutorial!$B$6"              # the marker, a template formula
    ws["B32"], ws["E32"], ws["F32"], ws["H32"] = "🛒 Supermercado", 1764.4, dt.datetime(2025, 12, 9), "Nacional"
    ws["E32"].font = openpyxl.styles.Font(color="FF5D7946")
    ws["E32"].comment = Comment("PREMIA", "Ana")
    ws["B33"], ws["E33"], ws["J33"] = "🚕 Uber", "=130+325", "ref-1"
    ws["K33"] = "Qik ···2222"                       # the TARJETA column (2027 on): an entry
    below = {"S36": "Gastos NO planificados", "S38": "Artículo", "S39": "Diving Cap", "V39": "🥰", "S61": "🎄",
             "L39": "Daring Greatly",               # the month's book, kept
             "L43": "    Lista de Planificación de Compras💅", "L45": "Artículo ", "O45": "Monto",
             "L46": "Velas", "O46": "RD$", "P46": 500, "L61": "🎄"}
    for a, v in below.items():
        ws[down(a, d)] = v
    ws["Z36"], ws["Z38"] = "Notas", "Pagar el seguro"
    return ws


def down(coord, rows):
    """A cell of L:X below the blocks, `rows` lower."""
    col, row = openpyxl.utils.cell.coordinate_from_string(coord)
    return f"{col}{row + rows}"


def bands(wb):
    d = wb.create_sheet("Deudas")
    for col, name, cat, amount in (("G", "SCOTIABANK", "🏦Préstamo 1", 150000.00),
                                   ("L", "Deuda 4💫", "EJEMPLO", 1)):
        c = openpyxl.utils.column_index_from_string(col)
        d.cell(2, c, name)
        d.cell(6, c, "Categoría")
        d.cell(6, c + 1, cat)
        d.cell(8, c, "Monto pendiente")
        d.cell(8, c + 2, amount)
    a = wb.create_sheet("Ahorros")
    for col, name, cat in (("I", "Emergency 🚨💰", "💰 Fondo de emergencia"),
                           ("N", "Nombre de tu Meta💫", "🚗 Ahorro para carro")):
        c = openpyxl.utils.column_index_from_string(col)
        a.cell(2, c, name)
        a.cell(6, c, cat)
        a.cell(9, c, "Lo que tengo hasta ahora")
        a.cell(9, c + 2, 0)
    return d, a


class EntriesTest(unittest.TestCase):

    def test_a_running_sum_is_an_entry_and_a_reference_is_not(self):
        for f in ("=450+650", "=400*57", "= 22000+23000.50", "=-5", "=(1+2)*3"):
            self.assertTrue(new_year.is_entry_formula(f), f)
        for f in ("=SUM(A1:A3)", "=Tutorial!$B$6", "=IF($B$9=TRUE,Sep!N15,0)", "=E3", "450"):
            self.assertFalse(new_year.is_entry_formula(f), f)

    def test_constants_are_entries_and_formulas_are_not(self):
        self.assertTrue(new_year.is_entry(12.5))
        self.assertTrue(new_year.is_entry("La Sirena"))
        self.assertTrue(new_year.is_entry(dt.datetime(2026, 9, 8)))
        self.assertFalse(new_year.is_entry(None))
        self.assertFalse(new_year.is_entry("=SUM(A1)"))
        self.assertFalse(new_year.is_entry(openpyxl.worksheet.formula.ArrayFormula("A2", "=UNIQUE(B1:B9)")))

    def test_a_month_loses_its_entries_and_keeps_its_template(self):
        wb = openpyxl.Workbook()
        p = new_year.month_plan(month(wb))
        self.assertEqual(sorted(p["clear"]), sorted([
            "I14", "I16", "AD15", "AD27",                       # actuals
            "B32", "E32", "F32", "H32", "B33", "E33", "J33", "K33",    # the ledger
            "S39", "V39", "L46", "P46", "Z38"]))                # the lists below
        for kept in ("G14", "I15", "N15", "P15", "AB27", "D32", "L39", "O46", "S61", "L61"):
            self.assertNotIn(kept, p["clear"])
        self.assertEqual(p["uncomment"], ["E32", "I16"])
        self.assertEqual(p["ink"], "E32:E33")

    def test_a_month_with_no_ledger_needs_no_ink(self):
        wb = openpyxl.Workbook()
        ws = month(wb)
        for a in ("B32", "E32", "F32", "H32", "B33", "E33", "J33", "K33"):
            ws[a] = None
        self.assertIsNone(new_year.month_plan(ws)["ink"])

    def test_a_moved_layout_stops_the_plan(self):
        wb = openpyxl.Workbook()
        ws = month(wb)
        ws["B31"] = "FECHA"
        with self.assertRaisesRegex(ValueError, "Ene!B31"):
            new_year.month_plan(ws)


class OutsideTheMonthsTest(unittest.TestCase):

    def test_opening_balances_of_real_loans_and_goals_only(self):
        wb = openpyxl.Workbook()
        bands(wb)
        self.assertEqual(new_year.opening_cells(wb), [("Deudas", "I8"), ("Ahorros", "K9")])

    def test_an_empty_leftover_sheet_goes(self):
        wb = openpyxl.Workbook()
        wb.active.title = "Sheet1"
        self.assertEqual(new_year.leftover_sheets(wb), ["Sheet1"])

    def test_a_leftover_sheet_with_something_in_it_stays(self):
        wb = openpyxl.Workbook()
        wb.active.title = "Sheet1"
        wb.active["A1"] = "Lista de compras (Supermercado)"
        self.assertEqual(new_year.leftover_sheets(wb), [])

    def test_a_leftover_sheet_something_points_at_stays(self):
        wb = openpyxl.Workbook()
        wb.active.title = "Sheet1"
        wb.create_sheet("RESUMEN")["A1"] = "=Sheet1!A1"
        self.assertEqual(new_year.leftover_sheets(wb), [])

    def test_texts_that_name_the_old_year_name_the_new_one(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "PLAN"
        ws["A1"], ws["A2"], ws["A3"], ws["A4"] = "Metas 2026", "id 20261", "=YEAR(2026)", dt.datetime(2026, 1, 3)
        self.assertEqual(new_year.year_texts(wb, 2026, 2027, skip=set()), [("PLAN", "A1", "Metas 2027")])
        self.assertEqual(new_year.year_texts(wb, 2026, 2027, skip={("PLAN", "A1")}), [])


class PackageTest(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="new_year_test_")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def test_the_theme_is_renamed_and_everything_else_is_copied_as_it_was(self):
        src, dst = os.path.join(self.dir, "a.xlsx"), os.path.join(self.dir, "b.xlsx")
        book = (b'<workbook><mc:AlternateContent xmlns:mc="m"><mc:Choice Requires="x15">'
                b'<x15ac:absPath url="C:\\Temp\\" xmlns:x15ac="x"/></mc:Choice></mc:AlternateContent><sheets/></workbook>')
        with zipfile.ZipFile(src, "w") as z:
            z.writestr("xl/theme/theme1.xml", '<a:theme><a:clrScheme name="Planifesto"><a:dk1/></a:clrScheme></a:theme>')
            z.writestr("xl/worksheets/sheet1.xml", "<c><v>46022</v></c>")
            z.writestr("xl/workbook.xml", book)
        new_year.rename_theme(src, dst)
        self.assertEqual(new_year.theme_name(src), "Planifesto")
        self.assertEqual(new_year.theme_name(dst), "Financial")
        with zipfile.ZipFile(dst) as z:
            self.assertEqual(z.read("xl/worksheets/sheet1.xml"), b"<c><v>46022</v></c>")
            self.assertEqual(z.read("xl/workbook.xml"), b"<workbook><sheets/></workbook>")

    def test_the_old_logo_is_swapped_and_other_pictures_are_not(self):
        src, dst = os.path.join(self.dir, "a.xlsx"), os.path.join(self.dir, "b.xlsx")
        logo = os.path.join(self.dir, "financial-logo.png")
        with open(logo, "wb") as fh:
            fh.write(b"financial")
        with zipfile.ZipFile(src, "w") as z:
            z.writestr("xl/theme/theme1.xml", '<a:clrScheme name="Planifesto">')
            z.writestr("xl/media/image9.png", b"planifesto")
            z.writestr("xl/media/image1.png", b"tutorial")
        old = {new_year._sha(b"planifesto")}
        self.assertEqual(new_year.old_logos(src, old), ["xl/media/image9.png"])
        self.assertEqual(new_year.rename_theme(src, dst, logo=logo, old=old), ["xl/media/image9.png"])
        self.assertEqual(new_year.old_logos(dst, old), [])
        with zipfile.ZipFile(dst) as z:
            self.assertEqual(z.read("xl/media/image9.png"), b"financial")
            self.assertEqual(z.read("xl/media/image1.png"), b"tutorial")

    def test_the_logo_in_the_repo_is_a_square_png(self):
        with open(new_year.LOGO, "rb") as fh:
            head = fh.read(24)
        self.assertEqual(head[:8], bytes.fromhex("89504e470d0a1a0a"))
        self.assertEqual(int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big"))

    def years(self):
        """2026's file and a 2027 made from it the way new_year.py would,
        with openpyxl standing in for Excel."""
        wb = openpyxl.Workbook()
        wb.active.title = "Sheet1"
        month(wb)
        bands(wb)
        wb["Ene"].add_data_validation(DataValidation(type="list", formula1="PF_Categorias", sqref="B32:B270"))
        wb.defined_names["PF_Categorias"] = openpyxl.workbook.defined_name.DefinedName(
            "PF_Categorias", attr_text="Categorias!$A$2:$A$9")
        old = os.path.join(self.dir, "Planifesto 2026.xlsx")
        wb.save(old)
        plan = new_year.make_plan(openpyxl.load_workbook(old), 2026, 2027)
        wb = openpyxl.load_workbook(old)
        for m, p in plan["months"].items():
            for a in p["clear"]:
                wb[m][a] = None
            for a in p["uncomment"]:
                wb[m][a].comment = None
            wb[m][p["ink"].split(":")[0]].font = openpyxl.styles.Font(color=new_year.INK)
        for s, a in plan["opening"]:
            wb[s][a] = None
            wb[s][a].comment = Comment(new_year.OPENING_NOTE.format(year=2026), "Ymir")
        for s in plan["delete"]:
            del wb[s]
        made = os.path.join(self.dir, "made.xlsx")
        wb.save(made)
        new = os.path.join(self.dir, "Financial 2027.xlsx")
        new_year.rename_theme(made, new)
        return old, new, plan

    def failures(self, old, new, plan):
        res = new_year.compare(old, new, plan_removed=plan["delete"], old_year=2026)
        return [m for ok, m in res if not ok]

    def test_the_check_passes_a_faithful_new_year(self):
        old, new, plan = self.years()
        self.assertEqual(plan["delete"], ["Sheet1"])
        # openpyxl caches no results, so only that check may fail here.
        self.assertEqual([m for m in self.failures(old, new, plan) if not m.startswith("cached")], [])

    def test_the_check_catches_a_lost_dropdown_name_or_formula(self):
        old, new, plan = self.years()
        wb = openpyxl.load_workbook(new)
        wb["Ene"].data_validations.dataValidation = []
        del wb.defined_names["PF_Categorias"]
        wb["Ene"]["P15"] = 0
        broken = os.path.join(self.dir, "broken.xlsx")
        wb.save(broken)
        fixed = os.path.join(self.dir, "Financial 2027 b.xlsx")
        new_year.rename_theme(broken, fixed)
        bad = " | ".join(self.failures(old, fixed, plan))
        self.assertIn("Ene: dv 0 = 2", bad)
        self.assertIn("defined names", bad)
        self.assertIn("1 differ, e.g. [('P15'", bad)

    def test_the_check_catches_a_leftover_entry_and_the_old_name(self):
        old, new, plan = self.years()
        wb = openpyxl.load_workbook(new)
        wb["Ene"]["E32"] = 99
        wb["Ene"]["A1"] = "Planifesto 2026"
        broken = os.path.join(self.dir, "broken.xlsx")
        wb.save(broken)
        bad = " | ".join(self.failures(old, broken, plan))
        self.assertIn("still there: ['Ene!E32']", bad)
        self.assertIn("no 'Planifesto'", bad)
        self.assertIn("no text names 2026", bad)


class LayoutsTest(unittest.TestCase):
    """2026's 19-row blocks (15-33, totals 34) and 2027's 25 (15-39, totals 40)."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_a_grown_month_empties_its_lists_where_they_moved_and_keeps_its_blocks(self):
        p = new_year.month_plan(month(openpyxl.Workbook(), grown=True))
        self.assertEqual(sorted(p["clear"]), sorted([
            "I14", "I16", "AD15", "AD27", "B32", "E32", "F32", "H32", "B33", "E33", "J33", "K33",
            "S45", "V45", "L52", "P52", "Z38"]))          # the lists six rows lower; Z:AD's notes stay
        # 2028 from 2027: nothing in the blocks is emptied, so the 25 rows and
        # the 30 names and budgets are copied as they are.
        from openpyxl.utils.cell import coordinate_from_string, column_index_from_string
        for a in p["clear"]:
            col, row = coordinate_from_string(a)
            self.assertFalse(12 <= column_index_from_string(col) <= 24 and row <= 40, a)

    def test_a_month_without_its_block_totals_stops_the_plan(self):
        ws = month(openpyxl.Workbook())
        ws["P34"] = "=SUM(P15:P30)"
        with self.assertRaisesRegex(ValueError, "layout has moved"):
            new_year.month_plan(ws)

    def years(self, stale_g22=False, leftover=None):
        """2026's file, and a 2027 made from it with the blocks grown, the way
        new_year.py and grow_blocks.py would, with openpyxl standing in for
        Excel (the six new rows carry their own formulas)."""
        import grow_blocks as gb

        def book(grown):
            wb = openpyxl.Workbook()
            wb.active.title = "Sheet1"
            ws = month(wb, grown=grown)
            bands(wb)
            last = 39 if grown else 33
            cm = wb.create_sheet("Consolidado Manual")
            cm["A2"] = f'=LET(x,VSTACK(Ene!L15:L{last},Ene!S15:S{last}),UNIQUE(FILTER(x,x<>"")))'
            cm["B2"] = f"=SUMIF(Ene!L15:L{last},A2,Ene!P15:P{last})"
            if grown:
                for r in range(33, 39):
                    ws[f"P{r}"] = f"=SUMIF(B$32:B$270, L{r}, E$32:E$270)"
                    ws[f"M{r}"] = "=Tutorial!$B$6"
                if stale_g22:
                    ws["G22"] = "=N34+U34+AB22+AB34"
            return wb

        wb = book(False)
        old = os.path.join(self.dir, "Planifesto 2026.xlsx")
        wb.save(old)
        plan = new_year.make_plan(openpyxl.load_workbook(old), 2026, 2027)
        wb = book(True)
        for m, p in plan["months"].items():
            for a in p["clear"] + p["uncomment"]:
                col, row = gb.shift_cell(*openpyxl.utils.cell.coordinate_from_string(a))
                if a in p["clear"]:
                    wb[m][f"{col}{row}"] = None
                wb[m][f"{col}{row}"].comment = None
            wb[m]["E32"].font = openpyxl.styles.Font(color=new_year.INK)
        for s, a in plan["opening"]:
            wb[s][a] = None
            wb[s][a].comment = Comment(new_year.OPENING_NOTE.format(year=2026), "Ymir")
        del wb["Sheet1"]
        if leftover:
            wb["Ene"][leftover] = "Diving Cap"
        made = os.path.join(self.dir, "made.xlsx")
        wb.save(made)
        new = os.path.join(self.dir, "Financial 2027.xlsx")
        new_year.rename_theme(made, new)
        return old, new, plan

    def failures(self, *a, **k):
        old, new, plan = self.years(*a, **k)
        res = new_year.compare(old, new, plan_removed=plan["delete"], old_year=2026)
        self.assertIn((True, "blocks grown from rows 15-33 to 15-39 in 1 of 1 months"), res)
        # openpyxl caches nothing, and grow_blocks.check() wants a real workbook.
        return [m for ok, m in res if not ok and not m.startswith(("cached", "grown blocks:"))]

    def test_the_check_reads_2026_as_the_insert_moved_it(self):
        self.assertEqual(self.failures(), [])

    def test_the_check_still_catches_a_total_left_at_row_34_and_a_list_entry_left_behind(self):
        bad = " | ".join(self.failures(stale_g22=True, leftover="S45"))
        self.assertIn("('G22', '=N34+U34+AB22+AB34')", bad)
        self.assertIn("still there: ['Ene!S45']", bad)

    def test_a_2027_file_against_itself_needs_no_shift(self):
        wb = openpyxl.Workbook()
        month(wb, grown=True)
        self.assertEqual(new_year.changed_layout(wb, wb), (set(), False))


class BuildDataYearTest(unittest.TestCase):

    def tearDown(self):
        build_data.set_year(build_data.FALLBACK_YEAR)

    def test_the_year_comes_from_the_workbook(self):
        build_data.set_year(2027)
        self.assertEqual(build_data.YEAR, 2027)
        # Ene 2027's cycles start in December 2026: a real date, kept.
        self.assertEqual(build_data.clean_date(dt.datetime(2026, 12, 9), "Ene", "F32"), "2026-12-09")
        # A typo'd year is corrected to the workbook's year, not to 2026.
        self.assertEqual(build_data.clean_date(dt.datetime(3037, 1, 9), "Ene", "F33"), "2027-01-09")


if __name__ == "__main__":
    unittest.main()
