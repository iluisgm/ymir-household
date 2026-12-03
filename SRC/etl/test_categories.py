# -*- coding: utf-8 -*-
"""
Tests for the 2027 categories (categories.py, ERWIN/categories_2027.json).
The ones that compare with the workbooks skip when a workbook is not there:

    python3 SRC/etl/test_categories.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import categories as c  # noqa: E402

NEW = ["🏨 Alojamiento", "🧳 Gastos de viaje"]   # no 2026 category becomes either


def workbook_names(year):
    """`Categorias!A` rows 2+ of that year's workbook, or None when it cannot
    be read (no workbook, no openpyxl, a short copy)."""
    try:
        import openpyxl
        import ymir_paths
        src = ymir_paths.workbook_for_year(year)
        if not src or not os.path.exists(src):
            return None
        tmp = tempfile.mkdtemp()
        try:
            dst = os.path.join(tmp, "w.xlsx")
            shutil.copy2(src, dst)
            if not zipfile.is_zipfile(dst):
                return None
            wb = openpyxl.load_workbook(dst, read_only=True, data_only=True)
            try:
                return [r[0] for r in wb["Categorias"].iter_rows(min_col=1, max_col=1, values_only=True)][1:]
            finally:
                wb.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    except Exception:
        return None


class CategoriesTest(unittest.TestCase):

    def test_there_are_30_new_names_and_none_repeats(self):
        names = c.categories()
        self.assertEqual(len(names), 30)
        self.assertEqual(len(set(names)), 30)
        for n in names:
            self.assertEqual(n, n.strip())
            self.assertTrue(n.split(" ", 1)[0] and " " in n, n)

    def test_the_blocks_fit_25_rows_each(self):
        b = c.blocks()
        self.assertEqual((len(b["fijos"]), len(b["variables"])), (13, 17))
        self.assertTrue(all(len(v) <= 25 for v in b.values()))
        # Fijos come first in the list, Variables after, as in Categorias!A.
        self.assertEqual(c.categories(), b["fijos"] + b["variables"])
        for name in b["fijos"]:
            self.assertEqual(c.block(name), "fijos")
        for name in b["variables"]:
            self.assertEqual(c.block(name), "variables")

    def test_every_category_has_a_group(self):
        g = c.groups()
        self.assertEqual(list(g), c.categories())
        self.assertTrue(all(g.values()))
        self.assertEqual(set(g.values()), {"Hogar", "Comida", "Vehículo", "Familia", "Otros",
                                           "Cuidado", "Salud", "Ocio", "Compras", "Viajes"})

    def test_the_map_has_74_old_names_each_once(self):
        d = c._data()
        self.assertEqual(len(d["map"]), 74)         # a JSON object cannot repeat a key and keep both
        replaced = [o for cat in d["categories"] for o in cat["replaces"]]
        self.assertEqual(len(replaced), len(set(replaced)))
        self.assertEqual(set(d["dropped"]), {o for o, n in d["map"].items() if n is None})
        self.assertEqual(len(d["dropped"]), 21)
        # Each old name is either listed under exactly one new category or dropped.
        self.assertEqual(set(replaced) | set(d["dropped"]), set(d["map"]))
        self.assertFalse(set(replaced) & set(d["dropped"]))
        for cat in d["categories"]:
            for o in cat["replaces"]:
                self.assertEqual(d["map"][o], cat["name"])

    def test_every_new_name_is_reached_or_marked_new(self):
        d = c._data()
        reached = {n for n in d["map"].values() if n is not None}
        for cat in d["categories"]:
            if cat["name"] in NEW:
                self.assertEqual(cat["replaces"], [], cat["name"])
                self.assertNotIn(cat["name"], reached)
            else:
                self.assertIn(cat["name"], reached, cat["name"])
        self.assertEqual(sum(1 for cat in d["categories"] if not cat["replaces"]), 2)

    def test_map_old(self):
        self.assertEqual(c.map_old("🚕 Uber"), "🚕 Uber / Taxi")
        self.assertEqual(c.map_old("🏍️ Colmado"), "🛒 Supermercado")
        self.assertEqual(c.map_old("🛍️ Compras"), "🛍️ Compras en línea")
        self.assertEqual(c.map_old("🚘 Pago Vehículo"), "🚙 Renta de vehículo")
        self.assertIsNone(c.map_old("🏠 Hipoteca"))
        self.assertIsNone(c.map_old("❤️👩‍❤️‍💋‍👨 Aniversario"))
        with self.assertRaises(c.CategoryError):
            c.map_old("🧳 Gastos de viaje")         # a 2027 name is not a 2026 one
        with self.assertRaises(c.CategoryError):
            c.block("🏠 Hipoteca")

    def test_the_travel_and_variable_names_carry_vs16(self):
        for name in ("🛍️ Compras en línea", "🛋️ Casa y muebles", "🛠️ Mantenimiento vehículo",
                     "✈️ Vuelos", "🏋️ Deporte"):
            self.assertIn(name, c.categories())
            self.assertEqual(name[1], "️", name)

    def test_for_year(self):
        self.assertIsNone(c.for_year(2026))
        self.assertIsNone(c.for_year(2025))
        self.assertEqual(c.for_year(2027), c.categories())
        self.assertEqual(c.for_year(2028), c.categories())
        c.for_year(2027).append("x")                # a copy: the caller cannot change the list
        self.assertEqual(len(c.categories()), 30)

    def test_the_old_names_are_the_2026_workbooks_byte_for_byte(self):
        names = workbook_names(2026)
        if names is None:
            self.skipTest("no readable Financial 2026 workbook")
        self.assertEqual(len(names), 74)
        self.assertEqual(list(c._data()["map"]), names)

    def test_unchanged_names_are_the_2027_workbooks_byte_for_byte(self):
        names = workbook_names(2027)
        if names is None:
            self.skipTest("no readable Financial 2027 workbook")
        old = c._data()["map"]
        unchanged = [n for n in c.categories() if old.get(n) == n]
        self.assertEqual(len(unchanged), 12)
        for n in unchanged:
            self.assertIn(n, names)                  # exact string, invisible characters and all


if __name__ == "__main__":
    unittest.main()
