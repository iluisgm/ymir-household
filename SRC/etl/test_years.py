# -*- coding: utf-8 -*-
"""
Tests for the tools that open a year's workbook when 2026's and 2027's sit
side by side: the write path (write.py), snapshots (snapshot.py), the
statement check (reconcile.py) and the merchant list (merchants.py). The data
half is a throwaway folder; nothing real is read or written:

    python3 SRC/etl/test_years.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import openpyxl

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(os.path.dirname(HERE))]
import cycles  # noqa: E402
import merchants  # noqa: E402
import reconcile  # noqa: E402
import snapshot  # noqa: E402
import write  # noqa: E402
from build_data import MONTHS  # noqa: E402

D = dt.date


class YearsTest(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="years_test_")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        env = mock.patch.dict(os.environ, {"YMIR_DATA_ROOT": self.root})
        env.start()
        self.addCleanup(env.stop)
        os.makedirs(os.path.join(self.root, "EXCEL DATA"))

    def put(self, name, text="x"):
        path = os.path.join(self.root, "EXCEL DATA", name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def plan(self, **fields):
        path = os.path.join(self.root, "plan.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"what": "a test", **fields}, fh)
        return path

    # -- cycles ----------------------------------------------------------

    def test_a_charge_goes_to_its_cycles_workbook(self):
        old = self.put("Planifesto 2026.xlsx")
        self.assertIsNone(cycles.workbook_for("premia", D(2026, 12, 10)))
        new = self.put("Financial 2027.xlsx")
        self.assertEqual(cycles.workbook_for("premia", D(2026, 12, 10)), new)
        self.assertEqual(cycles.workbook_for("qik", D(2026, 12, 10)), old)
        self.assertEqual(cycles.workbook_for("cash", D(2026, 12, 31)), old)

    # -- the write path ---------------------------------------------------

    def test_a_plan_names_its_year_or_takes_the_current_one(self):
        self.assertEqual(write.plan_year(self.plan(year=2027)), 2027)
        self.assertIsNone(write.plan_year(self.plan()))
        for bad in ("2027", 27, True, 2027.0):
            with self.subTest(bad), self.assertRaises(write.PlanError):
                write.plan_year(self.plan(year=bad))

    def test_a_missing_years_workbook_stops_before_anything(self):
        self.put("Planifesto 2026.xlsx")
        with mock.patch("sys.stderr"), self.assertRaises(SystemExit):
            snapshot.live_workbook(2027)

    def test_the_live_workbook_is_the_years(self):
        old, new = self.put("Planifesto 2026.xlsx"), self.put("Financial 2027.xlsx")
        self.assertEqual(snapshot.live_workbook(2027), new)
        self.assertEqual(snapshot.live_workbook(2026), old)
        with mock.patch.object(snapshot.ymir_paths, "current_year", return_value=2026):
            self.assertEqual(snapshot.live_workbook(), old)

    def test_a_snapshot_is_compared_with_the_workbook_it_was_taken_of(self):
        old, new = self.put("Planifesto 2026.xlsx"), self.put("Financial 2027.xlsx")
        self.assertEqual(snapshot.workbook_of("BACKUPS/PRE-CHANGE/2026-12-10_101500 Financial 2027.xlsx"), new)
        self.assertEqual(snapshot.workbook_of("2027-01-02_090000 Planifesto 2026.xlsx"), old)

    def test_recheck_finds_the_write_in_whichever_workbook_it_went(self):
        self.put("Planifesto 2026.xlsx", "2026 as it was")
        new = self.put("Financial 2027.xlsx", "2027 as written")
        with mock.patch.object(snapshot, "onedrive_running", return_value=None), \
                mock.patch.object(write, "say") as said:
            self.assertEqual(write.recheck(write.md5(new)), 0)
            self.assertIn("STILL APPLIED -- Financial 2027.xlsx", said.call_args[0][0])
            self.assertEqual(write.recheck("0" * 32), 1)
            self.assertIn("CHANGED", said.call_args[0][0])

    # -- the statement check ------------------------------------------------

    def test_an_ene_statement_also_reads_the_year_befores_dic(self):
        old, new = self.put("Planifesto 2026.xlsx"), self.put("Financial 2027.xlsx")

        def fake_ledger(card, path):
            return [{"sheet": s, "from": path} for s in ("Nov", "Dic", "Ene")] + [{"tarjetas": path}]

        with mock.patch.object(reconcile, "ledger", side_effect=fake_ledger):
            rows = reconcile.statement_ledger("premia", {"cut": "2027-01-07"})
            self.assertEqual([(r.get("sheet"), r.get("from") or r.get("tarjetas")) for r in rows],
                             [("Nov", new), ("Dic", new), ("Ene", new), ("Dic", old), (None, new)])
            rows = reconcile.statement_ledger("premia", {"cut": "2026-11-07"})
            self.assertEqual({r.get("from") or r.get("tarjetas") for r in rows}, {old})
            os.remove(new)
            rows = reconcile.statement_ledger("premia", {"cut": "2027-01-07"})
            self.assertEqual({r.get("from") or r.get("tarjetas") for r in rows}, {old})

    # -- the merchant list -------------------------------------------------

    def book(self, name, rows, categories):
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        for m in MONTHS:
            wb.create_sheet(m)
        for r, (category, amount, concepto) in enumerate(rows, 32):
            ws = wb["Ene"]
            ws[f"B{r}"], ws[f"E{r}"], ws[f"H{r}"] = category, amount, concepto
        ws = wb.create_sheet("Categorias")
        ws["A1"] = "Categoría"
        for r, c in enumerate(categories, 2):
            ws[f"A{r}"] = c
        path = os.path.join(self.root, "EXCEL DATA", name)
        wb.save(path)
        return path

    def test_the_merchant_list_learns_from_every_year(self):
        self.book("Planifesto 2026.xlsx", [("🛒 Supermercado", 100, "La Sirena")], ["🛒 Supermercado"])
        self.book("Financial 2027.xlsx", [("🍔 Comida", 50, "Burger")], ["🍔 Comida", "🛒 Supermercado"])
        with mock.patch.object(merchants.ymir_paths, "current_year", return_value=2027):
            rows, categories = merchants.workbook()
        self.assertEqual(sorted(h for _, h, _ in rows), ["Burger", "La Sirena"])
        self.assertEqual(categories, ["🍔 Comida", "🛒 Supermercado"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
