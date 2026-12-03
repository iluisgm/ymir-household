# -*- coding: utf-8 -*-
"""
Tests for the trip list (trips.py), on a throwaway data root:

    python3 SRC/etl/test_trips.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import datetime as dt
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trips  # noqa: E402

D = dt.date


class TripsTest(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="trips_test_")
        self.saved = os.environ.get("YMIR_DATA_ROOT")
        os.environ["YMIR_DATA_ROOT"] = self.root

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        if self.saved is None:
            os.environ.pop("YMIR_DATA_ROOT", None)
        else:
            os.environ["YMIR_DATA_ROOT"] = self.saved

    def test_a_day_inside_a_trip_both_ends_included(self):
        t = trips.add([], "México", "2027-01-20", "2027-01-25", by="Beto", today=D(2027, 1, 18))
        self.assertEqual(t[0], {"name": "México", "from": "2027-01-20", "to": "2027-01-25",
                                "by": "Beto", "when": "2027-01-18"})
        self.assertIsNone(trips.on(t, D(2027, 1, 19)))
        self.assertEqual(trips.on(t, D(2027, 1, 20))["name"], "México")
        self.assertEqual(trips.on(t, "2027-01-25")["name"], "México")
        self.assertIsNone(trips.on(t, D(2027, 1, 26)))

    def test_a_trip_not_back_yet_covers_every_day_until_it_is_ended(self):
        t = trips.add([], "Madrid", "2027-03-01")
        self.assertEqual(trips.on(t, D(2027, 6, 1))["name"], "Madrid")
        t = trips.end(t, "Madrid", "2027-03-09")
        self.assertEqual(t[0]["to"], "2027-03-09")
        self.assertIsNone(trips.on(t, D(2027, 3, 10)))
        with self.assertRaisesRegex(trips.TripError, "starts on"):
            trips.end(t, "Madrid", "2027-02-01")
        with self.assertRaisesRegex(trips.TripError, "no trip"):
            trips.end(t, "Lima")

    def test_trips_never_overlap_but_one_can_be_corrected(self):
        t = trips.add([], "México", "2027-01-20", "2027-01-25")
        with self.assertRaisesRegex(trips.TripError, "overlaps 'México'"):
            trips.add(t, "Cancún", "2027-01-24", "2027-01-30")
        t = trips.add(t, "México", "2027-01-20", "2027-01-27")   # the same trip, corrected
        self.assertEqual([(x["name"], x["to"]) for x in t], [("México", "2027-01-27")])
        t = trips.add(t, "Lima", "2027-02-01", "2027-02-03")
        self.assertEqual([x["name"] for x in t], ["México", "Lima"])

    def test_bad_input_is_refused(self):
        with self.assertRaisesRegex(trips.TripError, "before it starts"):
            trips.add([], "X", "2027-01-20", "2027-01-19")
        with self.assertRaisesRegex(trips.TripError, "not a date"):
            trips.add([], "X", "20/01/2027")
        with self.assertRaisesRegex(trips.TripError, "one line"):
            trips.add([], "", "2027-01-20")
        with self.assertRaisesRegex(trips.TripError, "not one of Beto, Ana"):
            trips.add([], "X", "2027-01-20", by="Erwin")

    def test_the_file_lives_in_the_data_half(self):
        self.assertEqual(trips.load(), [])
        t = trips.add([], "México", "2027-01-20", "2027-01-25")
        p = trips.save(t)
        self.assertEqual(p, os.path.join(self.root, "DIVISIONS", "erwin", "trips.json"))
        self.assertEqual(trips.load(), t)

    def test_the_command_line(self):
        env = dict(os.environ, YMIR_DATA_ROOT=self.root, PYTHONIOENCODING="utf-8")
        run = lambda *a: subprocess.run([sys.executable, os.path.join(HERE, "trips.py"), *a],  # noqa: E731
                                        capture_output=True, text=True, encoding="utf-8", env=env)
        out = run("add", "México", "--from", "2027-01-20", "--by", "Ana")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("México: 2027-01-20 to (not back yet)", out.stdout)
        out = run("end", "México", "--on", "2027-01-25")
        self.assertIn("México: 2027-01-20 to 2027-01-25", out.stdout)
        out = run("add", "Cancún", "--from", "2027-01-22")
        self.assertEqual(out.returncode, 1)
        self.assertIn("STOP -- it overlaps", out.stdout)
        self.assertIn("México: 2027-01-20 to 2027-01-25", run("list").stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
