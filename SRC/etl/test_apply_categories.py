# -*- coding: utf-8 -*-
"""
Tests for apply_categories.py's planning (no Excel needed): where the 30
names go, how each new budget is the sum of the old ones that map to it, when
Feb-Dic copy the month before and when they keep a budget of their own, what
makes it refuse, and that a second run on a finished file plans nothing.

    python3 SRC/etl/test_apply_categories.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(os.path.dirname(HERE))]
import apply_categories as ac  # noqa: E402
import categories as C  # noqa: E402

LAY = ac.layout()
ROW = {n: (b, r, nc, bc) for n, b, r, nc, bc, _ in LAY}
MAP = C._data()["map"]


def cell(block, row, name, raw, value=None):
    return {"block": block, "row": row, "name": name, "raw": raw,
            "value": raw if value is None and not (isinstance(raw, str) and raw.startswith("=")) else value}


def old_name(new):
    """One 2026 name that maps to `new` (and is not `new` itself), from the JSON."""
    return next(o for o, n in MAP.items() if n == new and o != new)


def by_name(plan):
    return {x[0]: x for x in plan["lines"]}


class LayoutTest(unittest.TestCase):

    def test_names_rows_and_categorias_rows_follow_the_json(self):
        fijos, variables = C.blocks()["fijos"], C.blocks()["variables"]
        self.assertEqual([(r, nc, bc) for n, b, r, nc, bc, _ in LAY if b == "fijos"],
                         [(15 + i, "L", "N") for i in range(len(fijos))])
        self.assertEqual([(r, nc, bc) for n, b, r, nc, bc, _ in LAY if b == "variables"],
                         [(15 + i, "S", "U") for i in range(len(variables))])
        self.assertEqual([x[5] for x in LAY], list(range(2, 2 + len(C.categories()))))
        self.assertEqual(ROW[fijos[-1]][1], 27)
        self.assertEqual(ROW[variables[-1]][1], 31)

    def test_source_is_safe_to_rerun(self):
        ac.check_source()
        for n in C.categories():
            if n in MAP:
                self.assertEqual(MAP[n], n)


class TargetTest(unittest.TestCase):

    def test_new_old_dropped_unknown(self):
        self.assertEqual(ac.target("🌮 Comida callejera"), "🌮 Comida callejera")
        self.assertEqual(ac.target("🚗 Delivery"), "🌮 Comida callejera")
        self.assertIsNone(ac.target("🏠 Hipoteca"))
        with self.assertRaises(ac.Refused):
            ac.target("🦄 Unicornios")


class TypedTest(unittest.TestCase):

    def test_constant_or_not(self):
        for raw in (10500, 3200.50, 0, "=1000.01+1100", "=500.25*4", "=2000+3000"):
            self.assertTrue(ac.is_constant(raw), raw)
        for raw in ("=IF($B$9=TRUE,Ene!N15,0)", "=A1+1", "=SUM(N15:N20)", True, None, "texto"):
            self.assertFalse(ac.is_constant(raw), raw)

    def test_one_carrying_cell_keeps_its_text_else_the_number(self):
        p = lambda raw, value: {"raw": raw, "value": value}
        self.assertEqual(ac.typed([p("=1000.01+1100", 2100.01)], 2100.01), "=1000.01+1100")
        self.assertEqual(ac.typed([p(30000, 30000), p(None, None)], 30000), 30000)
        # A formula with a reference is never carried to another row.
        self.assertEqual(ac.typed([p("=IF($B$9=TRUE,Jun!N21,0)", 2000)], 2000), 2000)
        self.assertEqual(ac.typed([p(2000, 2000), p(4000, 4000)], 6000), 6000)
        self.assertEqual(ac.typed([], 0), 0)
        self.assertEqual(ac.typed([p(None, None)], 0), 0)


class EneTest(unittest.TestCase):

    def plan(self, cells):
        return ac.plan_month("Ene", None, cells, None, None, LAY)

    def test_sums_by_name_across_blocks_and_moves_block(self):
        delivery, fast = "🚗 Delivery", "🍕 Fast Food"
        cells = [cell("fijos", 22, delivery, 4000), cell("variables", 30, fast, 250),
                 cell("fijos", 19, "💅 Uñas", 5500), cell("fijos", 17, "📱 Teléfono", "=1000.01+1100", 2100.01),
                 cell("variables", 26, "❤️👩‍❤️‍💋‍👨 Aniversario", None)]
        p = self.plan(cells)
        w = p["want"]
        b, r, nc, bc = ROW["🌮 Comida callejera"]
        self.assertEqual(w[f"{bc}{r}"], 4250)
        self.assertEqual(w[f"{nc}{r}"][:2], ("name", "🌮 Comida callejera"))
        b, r, nc, bc = ROW["💅 Uñas"]                     # was Fijos, is Variables now
        self.assertEqual((nc, bc, w[f"{bc}{r}"]), ("S", "U", 5500))
        b, r, nc, bc = ROW["📱 Teléfono"]
        self.assertEqual(w[f"{bc}{r}"], "=1000.01+1100")
        b, r, nc, bc = ROW["🏨 Alojamiento"]
        self.assertEqual(w[f"{bc}{r}"], 0)                # nothing mapped: 0
        self.assertEqual(sum(p["values"].values()), 4250 + 5500 + 2100.01)

    def test_rows_without_a_category_are_blank(self):
        w = self.plan([])["want"]
        self.assertIsNone(w["L28"])
        self.assertIsNone(w["N28"])
        self.assertIsNone(w["S32"])
        self.assertIsNone(w["U39"])
        self.assertEqual(len(w), 4 * 25)


class FebDicTest(unittest.TestCase):

    def setUp(self):
        self.ene = ac.plan_month("Ene", None, [cell("fijos", 15, "🏠 Renta", 10500),
                                              cell("fijos", 21, "👩‍⚕️ Consulta médica", 2000)], None, None, LAY)

    def test_copy_the_month_before_when_it_gives_the_same_amount(self):
        feb = ac.plan_month("Feb", "Ene", [cell("fijos", 15, "🏠 Renta", "=IF($B$9=TRUE,Ene!N15,0)", 10500)],
                            True, self.ene["values"], LAY)
        b, r, nc, bc = ROW["🏠 Renta"]
        self.assertEqual(feb["want"][f"{bc}{r}"], f"=IF($B$9=TRUE,Ene!{bc}{r},0)")
        self.assertEqual(by_name(feb)["🏠 Renta"][4], "copy")
        b, r, nc, bc = ROW["🩺 Médico"]                   # nothing in Feb, 2000 in Ene: typed 0
        self.assertEqual(feb["want"][f"{bc}{r}"], 0)
        self.assertEqual(feb["want"]["N28"], "=IF($B$9=TRUE,Ene!N28,0)")
        self.assertEqual(feb["want"]["U39"], "=IF($B$9=TRUE,Ene!U39,0)")
        self.assertIsNone(feb["want"]["L28"])

    def test_a_budget_of_its_own_stays_typed_and_sums_by_name(self):
        terapia = "🧠 Terapia"
        cells = [cell("fijos", 15, "🏠 Renta", 15000),
                 cell("fijos", 21, "👩‍⚕️ Consulta médica", "=IF($B$9=TRUE,Ene!N21,0)", 2000),
                 cell("variables", 25, terapia, 4000)]
        feb = ac.plan_month("Feb", "Ene", cells, True, self.ene["values"], LAY)
        b, r, nc, bc = ROW["🏠 Renta"]
        self.assertEqual(feb["want"][f"{bc}{r}"], 15000)
        b, r, nc, bc = ROW["🩺 Médico"]
        self.assertEqual(feb["want"][f"{bc}{r}"], 6000)   # 2000 (through the old copy) + 4000
        self.assertEqual(by_name(feb)["🩺 Médico"][4], "typed")

    def test_b9_off_copies_zero(self):
        cells = [cell("fijos", 15, "🏠 Renta", "=IF($B$9=TRUE,Ene!N15,0)", 0)]
        feb = ac.plan_month("Feb", "Ene", cells, False, self.ene["values"], LAY)
        b, r, nc, bc = ROW["🏠 Renta"]
        self.assertEqual(feb["want"][f"{bc}{r}"], f"=IF($B$9=TRUE,Ene!{bc}{r},0)")
        cells = [cell("fijos", 15, "🏠 Renta", 10500)]
        feb = ac.plan_month("Feb", "Ene", cells, False, self.ene["values"], LAY)
        self.assertEqual(feb["want"][f"{bc}{r}"], 10500)


class RefuseTest(unittest.TestCase):

    def test_anything_that_would_lose_an_amount(self):
        for cells in ([cell("fijos", 20, "🏠 Hipoteca", 9000)],                    # dropped with a budget
                      [cell("fijos", 28, None, 500)],                             # a budget with no category
                      [cell("fijos", 20, "🦄 Unicornios", 0)],                    # unknown name
                      [cell("fijos", 15, "🏠 Renta", "=1+1", None)]):            # no cached value
            with self.assertRaises(ac.Refused):
                ac.plan_month("Ene", None, cells, None, None, LAY)
        # A dropped category with no budget is fine.
        ac.plan_month("Ene", None, [cell("variables", 26, "🏠 Hipoteca", None)], None, None, LAY)

    def test_ledger_strays(self):
        rows = [(31, "CATEGORÍA"), (32, "🌮 Comida callejera"), (33, None), (34, "🚗 Delivery")]
        self.assertEqual(ac.ledger_strays(rows), [(34, "🚗 Delivery")])


class IdempotentTest(unittest.TestCase):

    def applied_cells(self, plan, months_values):
        """The month's cells as the first run leaves them."""
        out = []
        for block, (nc, bc) in ac.COLS.items():
            for r in ac.ROWS:
                n = plan["want"][f"{nc}{r}"]
                raw = plan["want"][f"{bc}{r}"]
                name = n[1] if isinstance(n, tuple) else None
                value = months_values.get(name, 0) if name else (0 if raw is not None else None)
                out.append({"block": block, "row": r, "name": name, "raw": raw, "value": value})
        return out

    def test_a_second_run_plans_nothing(self):
        ene_cells = [cell("fijos", 22, "🚗 Delivery", 4000), cell("variables", 30, "🍕 Fast Food", 250),
                     cell("fijos", 17, "📱 Teléfono", "=1000.01+1100", 2100.01)]
        ene = ac.plan_month("Ene", None, ene_cells, None, None, LAY)
        feb = ac.plan_month("Feb", "Ene", [cell("fijos", 15, "🏠 Renta", 15000),
                                           cell("fijos", 22, "🚗 Delivery", "=IF($B$9=TRUE,Ene!N22,0)", 4000)],
                            True, ene["values"], LAY)
        ene2 = ac.plan_month("Ene", None, self.applied_cells(ene, ene["values"]), None, None, LAY)
        feb2 = ac.plan_month("Feb", "Ene", self.applied_cells(feb, feb["values"]), True, ene2["values"], LAY)
        for first, again in ((ene, ene2), (feb, feb2)):
            have = {k: (v[1] if isinstance(v, tuple) else v) for k, v in first["want"].items()}
            self.assertEqual(ac.month_writes(have.get, again["want"]), {})


class BudgetsReportTest(unittest.TestCase):

    def test_written_only_by_a_run_that_changes_the_file(self):
        import tempfile
        ene = ac.plan_month("Ene", None, [cell("fijos", 22, "🚗 Delivery", 4000)], None, None, LAY)
        month = {"sheet": "Ene", "writes": {}, "values": ene["values"], "lines": ene["lines"], "b9": None}
        done = {"categorias": {"write": False}, "months": [month], "before": {}}
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "BUDGETS.md")
            self.assertFalse(ac.write_budgets(done, "x.xlsx", path))
            self.assertFalse(os.path.exists(path))
            todo = {**done, "months": [{**month, "writes": {"N24": 4000}}],
                    "before": {m: {"N40": 0, "U40": 0, "G22": 0} for m in ac.MONTHS}}
            todo["months"] += [{**month, "sheet": m} for m in ac.MONTHS[1:]]
            self.assertTrue(ac.write_budgets(todo, "x.xlsx", path))
            with open(path, encoding="utf-8") as f:
                text = f.read()
            self.assertIn("🌮 Comida callejera | 4,000.00 | 🚗 Delivery (N22) 4,000.00", text)


class CategoriasTest(unittest.TestCase):

    def test_old_list_is_rewritten_new_list_is_left(self):
        old = [(o, "G") for o in MAP]                   # the 74, as 2026 had them
        p = ac.plan_categorias(old)
        self.assertTrue(p["write"])
        self.assertEqual(p["clear_to"], 1 + len(old))
        new = [(n, C.groups()[n]) for n in C.categories()]
        self.assertFalse(ac.plan_categorias(new + [(None, None)])["write"])
        with self.assertRaises(ac.Refused):            # an unchanged name not found byte for byte
            ac.plan_categorias([("🏠Renta", "Hogar")])

    def test_same_and_allowed(self):
        self.assertTrue(ac.same(10500, 10500.0))
        self.assertTrue(ac.same("", None))
        self.assertTrue(ac.same("🏠 Renta", ("name", "🏠 Renta", 2)))
        self.assertFalse(ac.same(None, 0))
        self.assertTrue(ac.allowed_input("Categorias", "B75"))
        self.assertFalse(ac.allowed_input("Categorias", "J2"))
        self.assertFalse(ac.allowed_input("Categorias", "A1"))
        self.assertTrue(ac.allowed_input("Feb", "U39"))
        self.assertFalse(ac.allowed_input("Feb", "P20"))
        self.assertFalse(ac.allowed_input("Feb", "B40"))
        self.assertFalse(ac.allowed_input("Deudas", "C43"))


if __name__ == "__main__":
    unittest.main()
