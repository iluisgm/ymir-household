# -*- coding: utf-8 -*-
"""
Tests for grow_blocks.py's planning and its model of the insert (no Excel
needed): what the six new rows of each block copy from the last row, how a
month already grown is left alone, and how every reference must read after
the insert.

    python3 SRC/etl/test_grow_blocks.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(os.path.dirname(HERE))]
import grow_blocks as gb  # noqa: E402

MONTHS = set(gb.MONTHS)


def month(rows=33, last=None, **over):
    """A month's cells as get(coord): rows 15..`rows` of both blocks, the
    totals one row below, the last row shaped by `last` ({col: value})."""
    cells = {}
    for r in range(15, rows + 1):
        cells.update({f"M{r}": gb.MARKER, f"O{r}": gb.MARKER, f"T{r}": gb.MARKER, f"V{r}": gb.MARKER,
                      f"P{r}": f"=SUMIF(B32:B274, L{r}, E32:E270)", f"W{r}": f"=SUMIF(B32:B274, S{r}, E32:E270)"})
    for c in gb.TOTAL_COLS:
        cells[f"{c}{rows + 1}"] = f"=SUM({c}15:{c}{rows})"
    for col, v in (last or {}).items():
        cells[f"{col}{rows}"] = v
    cells.update(over)
    return cells.get


FEB_LAST = {"L": '=IF($B$9=TRUE,Ene!L33,"")', "N": "=IF($B$9=TRUE,Ene!N33,0)", "U": "=IF($B$9=TRUE,Ene!U33,0)"}


class StateTest(unittest.TestCase):

    def test_old_grown_and_anything_else(self):
        self.assertEqual(gb.block_state(month()), "old")
        self.assertEqual(gb.block_state(month(rows=39)), "grown")
        with self.assertRaises(ValueError):            # totals moved but still adding 15-33: an insert at 34
            gb.block_state(month(**{f"{c}40": f"=SUM({c}15:{c}33)" for c in gb.TOTAL_COLS},
                                 **{f"{c}34": None for c in gb.TOTAL_COLS}))
        with self.assertRaises(ValueError):
            gb.block_state(lambda c: None)


class TemplateTest(unittest.TestCase):

    def test_the_sumif_keeps_its_ledger_range_and_only_its_row_changes(self):
        for f in ("=SUMIF(B32:B274, L33, E32:E270)", "=SUMIF(B$32:B$270, L33, E$32:E$270)",
                  "=SUMIF(B$32:B$269, L33, E$32:E$269)"):
            t = gb.parse_template({"P": f, "W": f.replace("L33", "S33")}, 33)
            for r in (33, 36, 38):
                got = gb.row_formulas(t, r)
                self.assertEqual(got["P"], f.replace("L33", f"L{r}"))
                self.assertEqual(got["W"], f.replace("L33", f"S{r}"))

    def test_a_relative_ledger_range_never_slides(self):
        # Traps 2: filling row 39 up to row 33 would make B26:B268. The text is written, not filled.
        t = gb.parse_template({"P": "=SUMIF(B32:B274, L39, E32:E270)", "W": "=SUMIF(B32:B274, S39, E32:E270)"}, 39)
        self.assertEqual(gb.row_formulas(t, 33)["P"], "=SUMIF(B32:B274, L33, E32:E270)")

    def test_copy_forward_names_and_budgets_follow_their_own_month(self):
        t = gb.parse_template({"P": "=SUMIF(B32:B274, L33, E32:E270)", "W": "=SUMIF(B32:B274, S33, E32:E270)",
                               "L": '=IF($B$9=TRUE,Nov!L33,"")', "N": "=IF($B$9=TRUE,Nov!N33,0)",
                               "U": "=IF($B$9=TRUE,Nov!U33,0)"}, 33)
        got = gb.row_formulas(t, 37)
        self.assertEqual(got["L"], '=IF($B$9=TRUE,Nov!L37,"")')
        self.assertEqual(got["N"], "=IF($B$9=TRUE,Nov!N37,0)")
        self.assertEqual(got["U"], "=IF($B$9=TRUE,Nov!U37,0)")
        self.assertIsNone(got["S"])

    def test_typed_names_and_budgets_are_never_copied(self):
        t = gb.parse_template({"P": "=SUMIF(B32:B274, L33, E32:E270)", "W": "=SUMIF(B32:B274, S33, E32:E270)",
                               "L": "🛒 Supermercado", "N": 30000, "U": "=1000.01+1100",
                               "S": '=IF($B$9=TRUE,Ene!L33,"")'}, 33)  # another column's copy: not this one's
        got = gb.row_formulas(t, 34)
        self.assertIsNone(got["L"])
        self.assertIsNone(got["N"])
        self.assertIsNone(got["U"])
        self.assertIsNone(got["S"])

    def test_a_template_it_does_not_understand_stops(self):
        base = {"P": "=SUMIF(B32:B274, L33, E32:E270)", "W": "=SUMIF(B32:B274, S33, E32:E270)"}
        for bad in ({"P": "=SUMIF(B32:B274, L32, E32:E270)"},         # not its own row
                    {"W": "=SUMIF(B32:B274, L33, E32:E270)"},         # the other block's name
                    {"P": "=SUMIF(B31:B274, L33, E32:E270)"},         # ranges start on different rows
                    {"P": "=SUM(E32:E270)"},
                    {"M": "RD$"},
                    {"Q": "x"}):
            with self.assertRaises(ValueError, msg=bad):
                gb.parse_template({**base, **bad}, 33)


class PlanTest(unittest.TestCase):

    def test_an_old_month_inserts_and_writes_the_six_rows(self):
        p = gb.month_plan(month(last=FEB_LAST), "Feb")
        self.assertTrue(p["insert"])
        self.assertEqual(p["template_row"], 33)
        self.assertEqual(sorted({int(k[1:]) for k in p["writes"]}), [33, 34, 35, 36, 37, 38])
        self.assertEqual(p["writes"]["P35"], "=SUMIF(B32:B274, L35, E32:E270)")
        self.assertEqual(p["writes"]["N35"], "=IF($B$9=TRUE,Ene!N35,0)")
        self.assertEqual(p["writes"]["V38"], gb.MARKER)
        self.assertNotIn("S35", p["writes"])
        self.assertEqual(len(p["writes"]), 6 * 9)        # M N O P T U V W L
        self.assertFalse(any(k.startswith(("Q", "R", "X")) for k in p["writes"]))

    def test_ene_has_no_budget_or_name_formula_to_copy(self):
        p = gb.month_plan(month(), "Ene")
        self.assertEqual(len(p["writes"]), 6 * 6)        # markers and actuals only
        self.assertFalse(any(k[0] in "LNSU" for k in p["writes"]))

    def test_a_grown_month_is_not_inserted_into_again_and_writes_nothing(self):
        grown = month(rows=39, last={"L": '=IF($B$9=TRUE,Ene!L39,"")', "N": "=IF($B$9=TRUE,Ene!N39,0)"})
        p = gb.month_plan(grown, "Feb")
        self.assertFalse(p["insert"])
        self.assertEqual(p["template_row"], 39)
        self.assertEqual(p["writes"], {})
        self.assertTrue(gb.nothing_to_do([p]))

    def test_a_grown_month_repairs_only_what_the_script_owns(self):
        over = {"P36": "=SUMIF(B26:B268, L36, E26:E264)",          # a slid range: repaired
                "M37": None,                                        # a lost marker: repaired
                "L35": "🏨 Alojamiento", "N35": 4000,               # names and budgets: people's, kept
                "L34": None, "N34": None}                           # blank inputs: left blank
        p = gb.month_plan(month(rows=39, last={"L": '=IF($B$9=TRUE,Ene!L39,"")'}, **over), "Feb")
        self.assertEqual(p["writes"], {"P36": "=SUMIF(B32:B274, L36, E32:E270)", "M37": gb.MARKER})


class ShiftTest(unittest.TestCase):

    def test_ranges_that_end_in_the_blocks_grow_and_cells_below_move(self):
        s = gb.shift_formula
        self.assertEqual(s("=SUM(P15:P33)", "Ene", MONTHS), "=SUM(P15:P39)")
        self.assertEqual(s("=SUM(N34+U34+AB22+AB34)", "Ene", MONTHS), "=SUM(N40+U40+AB22+AB34)")
        self.assertEqual(s("=SUM(P46:P60)", "Ene", MONTHS), "=SUM(P52:P66)")
        self.assertEqual(s("=SUMIF(B32:B274, L33, E32:E270)", "Ene", MONTHS), "=SUMIF(B32:B274, L39, E32:E270)")
        self.assertEqual(s("=P32+P15", "Ene", MONTHS), "=P32+P15")

    def test_other_sheets_and_other_columns_do_not_move(self):
        s = gb.shift_formula
        self.assertEqual(s("=SUM(AD27:AD33)", "Ene", MONTHS), "=SUM(AD27:AD33)")
        self.assertEqual(s("=SUM(K32:K270)", "Ene", MONTHS), "=SUM(K32:K270)")
        self.assertEqual(s("=SUM(P15:P33)", "RESUMEN", MONTHS), "=SUM(P15:P33)")
        self.assertEqual(s("=Tutorial!$B$6", "Ene", MONTHS), "=Tutorial!$B$6")
        self.assertEqual(s("=SUM(K30:Z40)", "Ene", MONTHS), "=SUM(K30:Z40)")    # not inside L:X

    def test_references_from_other_sheets(self):
        s = gb.shift_formula
        self.assertEqual(s("=SUMIF(Ene!$L$15:$L$33, A2, Ene!$P$15:$P$33)", "Consolidado Manual", MONTHS),
                         "=SUMIF(Ene!$L$15:$L$39, A2, Ene!$P$15:$P$39)")
        self.assertEqual(s("=VSTACK(Ene!L15:L33,'Dic'!S15:S33)", "Consolidado Manual", MONTHS),
                         "=VSTACK(Ene!L15:L39,'Dic'!S15:S39)")
        self.assertEqual(s('=IF(C13="", "", SUMIF(Nov!U31:U37, C13, Nov!Y31:Y37))', "Deudas", MONTHS),
                         '=IF(C13="", "", SUMIF(Nov!U31:U43, C13, Nov!Y31:Y37))')
        self.assertEqual(s("=Ene!I26", "RESUMEN", MONTHS), "=Ene!I26")
        self.assertEqual(s("=IF($B$9=TRUE,Ene!N33,0)", "Feb", MONTHS), "=IF($B$9=TRUE,Ene!N39,0)")
        self.assertEqual(s("=Ene!P33", "RESUMEN", {"Feb"}), "=Ene!P33")      # a month not grown

    def test_text_and_functions_are_not_references(self):
        s = gb.shift_formula
        self.assertEqual(s('="L33 "&LOG10(P40)', "Ene", MONTHS), '="L33 "&LOG10(P46)')
        self.assertEqual(s("plain text L33", "Ene", MONTHS), "plain text L33")

    def test_areas_merges_and_cell_sets(self):
        self.assertEqual(gb.shift_area("L25:L33"), "L25:L39")
        self.assertEqual(gb.shift_area("L36:P38"), "L42:P44")
        self.assertEqual(gb.shift_area("Z38:AD39"), "Z38:AD39")
        self.assertEqual(gb.shift_area("B26:B27"), "B26:B27")
        cells = gb.shifted_cells("L25:L33 S21 B32:B33")
        self.assertIn((12, 38), cells)
        self.assertIn((19, 21), cells)
        self.assertEqual(len(cells), 15 + 1 + 2)
        self.assertEqual(gb.shift_cell("P", 33), ("P", 39))
        self.assertEqual(gb.shift_cell("P", 32), ("P", 32))
        self.assertEqual(gb.shift_cell("Z", 34), ("Z", 34))


if __name__ == "__main__":
    unittest.main()
