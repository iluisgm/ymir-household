# -*- coding: utf-8 -*-
"""
Tests for where build_excel.py writes, and that it keeps a copy of the file it
is about to replace. The data half is a throwaway folder; nothing real is read
or written:

    python3 SRC/etl/test_build_excel.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(os.path.dirname(HERE)), HERE]
import build_excel  # noqa: E402


class TargetTest(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="build_excel_test_")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        env = mock.patch.dict(os.environ, {"YMIR_DATA_ROOT": self.root})
        env.start()
        self.addCleanup(env.stop)
        patch = mock.patch.object(build_excel, "OUT_DIR", os.path.join(self.root, "EXCEL DATA"))
        patch.start()
        self.addCleanup(patch.stop)

    def put(self, name, text=b"x", folder="EXCEL DATA"):
        os.makedirs(os.path.join(self.root, folder), exist_ok=True)
        path = os.path.join(self.root, folder, name)
        with open(path, "wb") as fh:
            fh.write(text)
        return path

    def test_a_new_year_gets_the_financial_name(self):
        out = build_excel.target_for("Copia de Ana (Home) 2027.xlsx")
        self.assertEqual(out, os.path.join(self.root, "EXCEL DATA", "Financial 2027.xlsx"))

    def test_a_year_with_a_file_under_the_old_name_keeps_that_name(self):
        old = self.put("Planifesto 2026.xlsx")
        self.assertEqual(build_excel.target_for("Copia de Ana (Home) Planifesto 2026.xlsx"), old)

    def test_a_year_with_a_file_under_the_new_name_keeps_that_name(self):
        new = self.put("Financial 2027.xlsx")
        self.assertEqual(build_excel.target_for("export 2027.xlsx"), new)

    def test_the_other_years_file_is_not_the_target(self):
        self.put("Planifesto 2026.xlsx")
        out = build_excel.target_for("export 2027.xlsx")
        self.assertEqual(os.path.basename(out), "Financial 2027.xlsx")

    def test_the_file_being_replaced_is_copied_to_backups_first(self):
        live = self.put("Planifesto 2026.xlsx", b"typed since the last import")
        kept = build_excel.backup_before_overwrite(live)
        self.assertEqual(os.path.dirname(kept), os.path.join(self.root, "BACKUPS"))
        self.assertIn("Planifesto 2026 (before reimport)", os.path.basename(kept))
        with open(kept, "rb") as fh:
            self.assertEqual(fh.read(), b"typed since the last import")

    def test_nothing_to_replace_means_no_backup(self):
        out = os.path.join(self.root, "EXCEL DATA", "Financial 2027.xlsx")
        self.assertIsNone(build_excel.backup_before_overwrite(out))
        self.assertFalse(os.path.exists(os.path.join(self.root, "BACKUPS")))

    def test_a_backup_that_cannot_be_made_is_an_error(self):
        live = self.put("Planifesto 2026.xlsx")
        with mock.patch.object(build_excel.shutil, "copy2", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                build_excel.backup_before_overwrite(live)


if __name__ == "__main__":
    unittest.main(verbosity=2)
