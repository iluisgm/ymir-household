# -*- coding: utf-8 -*-
"""
Tests for finding each year's workbook (ymir_paths.py), in a throwaway
data folder holding empty stand-ins. Nothing real is read:

    python3 test_ymir_paths.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import datetime as dt
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ymir_paths as pp  # noqa: E402

D = dt.date


class YearsTest(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="paths_test_")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        env = mock.patch.dict(os.environ, {"YMIR_DATA_ROOT": self.root})
        env.start()
        self.addCleanup(env.stop)

    def put(self, *names, folder="EXCEL DATA"):
        os.makedirs(os.path.join(self.root, folder), exist_ok=True)
        for name in names:
            open(os.path.join(self.root, folder, name), "wb").close()
        return [os.path.join(self.root, folder, n) for n in names]

    def test_each_year_by_its_name_under_either_prefix(self):
        old, new = self.put("Planifesto 2026.xlsx", "Financial 2027.xlsx", "~$Financial 2027.xlsx",
                            "Planifesto 2026 - PRE-2026-10-01.xlsx", "notes.xlsx")[:2]
        self.assertEqual(pp.workbooks(), {2026: old, 2027: new})
        self.assertEqual(pp.workbook_for_year(2027), new)
        self.assertIsNone(pp.workbook_for_year(2028))
        self.assertEqual(pp.workbook_for_date(D(2026, 12, 31)), old)
        self.assertEqual(pp.workbook_for_date(D(2027, 1, 1)), new)

    def test_the_name_is_matched_without_case(self):
        book, = self.put("FINANCIAL 2028.xlsx")
        self.assertEqual(pp.workbooks(), {2028: book})

    def test_current_is_this_calendar_years_workbook(self):
        old, new = self.put("Planifesto 2026.xlsx", "Financial 2027.xlsx")
        # Dec 20: Premia and Qik already fill 2027's Ene, but 2026's Dic is open.
        self.assertEqual(pp.current_workbook(today=D(2026, 12, 20)), old)
        self.assertEqual(pp.current_workbook(today=D(2027, 1, 2)), new)
        self.assertEqual(pp.current_year(today=D(2026, 12, 20)), 2026)

    def test_current_falls_back_to_the_newest_year(self):
        old, = self.put("Planifesto 2026.xlsx")
        self.assertEqual(pp.current_workbook(today=D(2027, 1, 2)), old)
        new, = self.put("Financial 2027.xlsx")
        os.remove(old)
        self.assertEqual(pp.current_workbook(today=D(2026, 12, 20)), new)
        self.put("Planifesto 2025.xlsx")
        self.assertEqual(pp.current_workbook(today=D(2030, 6, 1)), new)

    def test_with_no_year_named_workbook_the_old_order_holds(self):
        self.assertIsNone(pp.current_workbook())
        self.assertIsNone(pp.current_year())
        export, = self.put("Copia de Ana (Home ⭐) Planifesto 2026.xlsx", folder="ARCHIVE")
        self.assertEqual(pp.current_workbook(), export)
        first = self.put("b.xlsx", "a.xlsx")[1]
        self.assertEqual(pp.current_workbook(), first)

    def test_both_names_for_one_year_take_the_new_one(self):
        old, new = self.put("Planifesto 2027.xlsx", "Financial 2027.xlsx")
        self.assertEqual(pp.workbooks(), {2027: new})
        self.assertEqual(pp.ignored_workbooks(), [old])

    def test_the_year_comes_from_the_name(self):
        self.assertEqual(pp.workbook_year("EXCEL DATA/Planifesto 2026.xlsx"), 2026)
        self.assertEqual(pp.workbook_year("Financial 2027.xlsx"), 2027)
        self.assertEqual(pp.workbook_year("Copia de Ana (Home ⭐) Planifesto 2026.xlsx"), 2026)
        self.assertIsNone(pp.workbook_year("notes.xlsx"))
        self.assertIsNone(pp.workbook_year(None))


class DataRootTest(unittest.TestCase):
    """$YMIR_DATA_ROOT, then the old $PLANIFESTO_DATA_ROOT; ymir.config.json,
    then planifesto.config.json. The old names are fallbacks until the cutover."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="paths_root_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("YMIR_DATA_ROOT", None)
        os.environ.pop("PLANIFESTO_DATA_ROOT", None)
        for attr, name in (("CONFIG", "ymir.config.json"), ("OLD_CONFIG", "planifesto.config.json")):
            patch = mock.patch.object(pp, attr, os.path.join(self.tmp, name))
            patch.start()
            self.addCleanup(patch.stop)

    def config(self, path, root):
        import json
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"data_root": root}, fh)

    def test_the_new_variable_wins_over_the_old_one(self):
        os.environ["YMIR_DATA_ROOT"] = "/new"
        os.environ["PLANIFESTO_DATA_ROOT"] = "/old"
        self.assertEqual(pp._resolve(), ("/new", "$YMIR_DATA_ROOT"))

    def test_the_old_variable_still_works_alone(self):
        os.environ["PLANIFESTO_DATA_ROOT"] = "/old"
        self.assertEqual(pp._resolve(), ("/old", "$PLANIFESTO_DATA_ROOT"))

    def test_a_variable_beats_either_config(self):
        self.config(pp.CONFIG, "/from-config")
        os.environ["PLANIFESTO_DATA_ROOT"] = "/old"
        self.assertEqual(pp.data_root(), "/old")

    def test_the_new_config_wins_over_the_old_one(self):
        self.config(pp.CONFIG, "/new")
        self.config(pp.OLD_CONFIG, "/old")
        self.assertEqual(pp._resolve(), ("/new", "ymir.config.json"))

    def test_the_old_config_still_works_alone(self):
        self.config(pp.OLD_CONFIG, "/old")
        self.assertEqual(pp._resolve(), ("/old", "planifesto.config.json"))

    def test_a_new_config_without_a_root_does_not_fall_to_the_old_one(self):
        self.config(pp.CONFIG, "")
        self.config(pp.OLD_CONFIG, "/old")
        self.assertEqual(pp.data_root(), pp.ROOT)

    def test_nothing_configured_is_the_repo(self):
        self.assertEqual(pp._resolve()[0], pp.ROOT)

    def test_a_new_workbook_is_named_financial(self):
        self.assertEqual(pp.workbook_name(2027), "Financial 2027.xlsx")


class DivisionFoldersTest(unittest.TestCase):
    """DIVISIONS/erwin, DIVISIONS/joy and TRAY/erwin are the folders' new
    names. Until the cutover moves them, a data root that still has the old
    names (accountant, secretary) keeps working."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="divisions_test_")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        env = mock.patch.dict(os.environ, {"YMIR_DATA_ROOT": self.root})
        env.start()
        self.addCleanup(env.stop)

    def make(self, *parts):
        os.makedirs(os.path.join(self.root, *parts))

    def test_the_new_name_is_used_when_nothing_exists_yet(self):
        self.assertEqual(pp.division_dir("erwin"), os.path.join(self.root, "DIVISIONS", "erwin"))
        self.assertEqual(pp.division_dir("joy"), os.path.join(self.root, "DIVISIONS", "joy"))
        self.assertEqual(pp.tray_division_dir("erwin"), os.path.join(self.root, "TRAY", "erwin"))

    def test_the_old_folder_is_used_while_it_is_the_only_one(self):
        self.make("DIVISIONS", "accountant")
        self.make("DIVISIONS", "secretary")
        self.make("TRAY", "accountant")
        self.assertEqual(pp.division_dir("erwin"), os.path.join(self.root, "DIVISIONS", "accountant"))
        self.assertEqual(pp.division_dir("joy"), os.path.join(self.root, "DIVISIONS", "secretary"))
        self.assertEqual(pp.tray_division_dir("erwin"), os.path.join(self.root, "TRAY", "accountant"))

    def test_the_new_folder_wins_when_both_exist(self):
        self.make("DIVISIONS", "accountant")
        self.make("DIVISIONS", "erwin")
        self.assertEqual(pp.division_dir("erwin"), os.path.join(self.root, "DIVISIONS", "erwin"))

    def test_each_division_looks_at_its_own_old_folder_only(self):
        self.make("DIVISIONS", "accountant")
        self.assertEqual(pp.division_dir("joy"), os.path.join(self.root, "DIVISIONS", "joy"))

    def test_the_old_names_of_the_divisions_still_ask_for_the_same_folders(self):
        self.make("DIVISIONS", "erwin")
        self.assertEqual(pp.division_dir("accountant"), pp.division_dir("erwin"))
        self.assertEqual(pp.division_name("secretary"), "joy")
        self.assertEqual(pp.division_name("joy"), "joy")


if __name__ == "__main__":
    unittest.main(verbosity=2)
