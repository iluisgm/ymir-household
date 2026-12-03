# -*- coding: utf-8 -*-
"""
Tests for the cycle calculator (cycles.py):

    python3 SRC/etl/test_cycles.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cycles import card_of_colour, place  # noqa: E402

D = dt.date


class CyclesTest(unittest.TestCase):

    def test_the_example_in_the_workbook_map(self):
        # ERWIN/WORKBOOK.md: a charge on October 10 goes to Nov with
        # Premia (cycle Oct 8 - Nov 7) but to Oct with Qik (Sep 16 - Oct 15).
        self.assertEqual(place("premia", D(2026, 10, 10)).sheet, "Nov")
        self.assertEqual(place("qik", D(2026, 10, 10)).sheet, "Oct")

    def test_the_cut_day_belongs_to_the_cycle_it_closes(self):
        self.assertEqual(place("premia", D(2026, 10, 7)).sheet, "Oct")
        self.assertEqual(place("premia", D(2026, 10, 8)).sheet, "Nov")
        self.assertEqual(place("qik", D(2026, 10, 15)).sheet, "Oct")
        self.assertEqual(place("qik", D(2026, 10, 16)).sheet, "Nov")

    def test_the_cycle_bounds(self):
        p = place("premia", D(2026, 10, 9))
        self.assertEqual((p.start, p.end), (D(2026, 10, 8), D(2026, 11, 7)))
        p = place("qik", D(2026, 9, 30))
        self.assertEqual((p.start, p.end), (D(2026, 9, 16), D(2026, 10, 15)))

    def test_cash_is_the_calendar_month(self):
        p = place("cash", D(2026, 10, 31))
        self.assertEqual((p.sheet, p.start, p.end), ("Oct", D(2026, 10, 1), D(2026, 10, 31)))
        self.assertEqual(place("cash", D(2026, 2, 28)).end, D(2026, 2, 28))

    def test_december_crosses_into_the_next_year(self):
        p = place("premia", D(2026, 12, 8))
        self.assertEqual((p.year, p.sheet), (2027, "Ene"))
        p = place("qik", D(2025, 12, 20))
        self.assertEqual((p.year, p.sheet, p.start), (2026, "Ene", D(2025, 12, 16)))
        self.assertEqual(place("cash", D(2026, 12, 31)).sheet, "Dic")

    def test_the_colours(self):
        self.assertEqual(place("premia", D(2026, 10, 1)).rgb, "5D7946")
        self.assertEqual(place("qik", D(2026, 10, 1)).rgb, "417596")
        self.assertEqual(place("cash", D(2026, 10, 1)).rgb, "9B5E31")

    def test_reading_a_colour_back(self):
        self.assertEqual(card_of_colour("FF5E6C9E"), "qik")
        self.assertEqual(card_of_colour("FF417596"), "qik")
        self.assertEqual(card_of_colour("FF5D7946"), "premia")
        self.assertIsNone(card_of_colour("FF000000"))
        self.assertIsNone(card_of_colour(None))


if __name__ == "__main__":
    unittest.main(verbosity=2)
