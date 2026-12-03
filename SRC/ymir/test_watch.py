# -*- coding: utf-8 -*-
"""
Tests for Ymir's watch, with Telegram, Ymir's status and the data half faked:

    python -m unittest discover -s SRC/ymir -p "test_*.py"
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import datetime as dt
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ymir import watch  # noqa: E402


def svc(sid, state, name=None):
    return {"id": sid, "name": name or sid.capitalize(), "state": state}


class Sent(list):
    def __call__(self, text):
        self.append(text)


class Feed:
    """A status that tests change between rounds."""

    def __init__(self, *services):
        self.services = list(services)

    def __call__(self):
        return {"ymir": {}, "services": self.services}


MORNING = dt.datetime(2026, 11, 4, 8, 5)


def watcher(feed, sent, now=MORNING, state=None, save=None, **kw):
    return watch.Watcher(feed, sent, counts=lambda: {"erwin": 2, "joy": 0},
                         journal=lambda: dt.datetime(2026, 11, 2, 15, 15), clock=lambda: now,
                         state=state, save=save, **kw)


class ChangeTest(unittest.TestCase):

    def test_a_service_that_fails_or_is_blocked_is_told_once_and_again_when_it_is_back(self):
        feed, sent = Feed(svc("erwin", "running"), svc("dash", "running")), Sent()
        w = watcher(feed, sent)
        self.assertEqual(w.check(), [])
        feed.services[0]["state"] = "blocked"
        self.assertEqual(len(w.check()), 1)
        self.assertEqual(w.check(), [])                              # still blocked: nothing new
        feed.services[0]["state"] = "running"
        self.assertEqual(len(w.check()), 1)
        feed.services[1]["state"] = "failed"
        w.check()
        self.assertEqual(len(sent), 3)
        self.assertTrue(sent[0].startswith("⚠️ Erwin") and "otra copia" in sent[0])
        self.assertTrue(sent[1].startswith("✅ Erwin"))
        self.assertTrue(sent[2].startswith("⚠️ Dash") and "falló" in sent[2])

    def test_a_service_already_bad_when_the_watch_starts_is_told(self):
        sent = Sent()
        self.assertEqual(len(watcher(Feed(svc("a", "failed")), sent).check()), 1)

    def test_restarts_and_stops_by_hand_are_not_news(self):
        feed, sent = Feed(svc("a", "running")), Sent()
        w = watcher(feed, sent)
        w.check()
        for state in ("waiting", "running", "stopping", "stopped", "starting"):
            feed.services[0]["state"] = state
            w.check()
        self.assertEqual(sent, [])

    def test_a_failed_post_is_tried_again_next_round(self):
        feed, sent = Feed(svc("a", "running")), Sent()
        w = watcher(feed, sent)
        w.check()
        feed.services[0]["state"] = "failed"
        w.post = lambda text: (_ for _ in ()).throw(watch.WatchError("down"))
        with self.assertRaises(watch.WatchError):
            w.check()
        w.post = sent
        self.assertEqual(len(w.check()), 1)

    def test_nothing_answering_is_not_news(self):
        self.assertEqual(watcher(lambda: None, Sent()).check(), [])

    def test_the_notes_never_reach_the_family(self):
        feed = Feed(dict(svc("a", "failed"), note="C:\\secret\\path --token"))
        sent = Sent()
        watcher(feed, sent).check()
        self.assertNotIn("secret", sent[0])


class DigestTest(unittest.TestCase):

    def test_it_says_each_service_the_trays_and_the_journal_in_spanish(self):
        feed = Feed(svc("a", "running", "Panel Financial"), svc("b", "blocked", "Erwin (Telegram)"),
                    svc("c", "disabled", "Salud"))
        sent = Sent()
        w = watcher(feed, sent)
        text = w.digest()
        self.assertEqual(sent, [text])
        self.assertIn("• Panel Financial: en marcha", text)
        self.assertIn("• Erwin (Telegram): bloqueado", text)
        self.assertNotIn("Salud", text)
        self.assertIn("Erwin 2, Joy 0", text)
        self.assertIn("2 nov, 3:15 p. m.", text)

    def test_one_digest_a_day_at_eight_and_not_when_started_late(self):
        saved, sent = [], Sent()
        feed = Feed(svc("a", "running"))
        early = watcher(feed, sent, now=dt.datetime(2026, 11, 4, 7, 59))
        self.assertIsNone(early.digest())
        w = watcher(feed, sent, now=MORNING, state={}, save=lambda s: saved.append(dict(s)))
        self.assertIsNotNone(w.digest())
        self.assertIsNone(w.digest())                                # not twice
        self.assertEqual(saved, [{"digest": "2026-11-04"}])
        again = watcher(feed, sent, now=MORNING, state=saved[0])      # a restart the same morning
        self.assertIsNone(again.digest())
        late = watcher(feed, sent, now=dt.datetime(2026, 11, 4, 14, 0), state={})
        self.assertIsNone(late.digest())
        nextday = watcher(feed, sent, now=dt.datetime(2026, 11, 5, 8, 0), state=saved[0])
        self.assertIsNotNone(nextday.digest())

    def test_no_journal_is_said(self):
        w = watcher(Feed(svc("a", "running")), Sent())
        w.journal = lambda: None
        self.assertIn("sin registro", w.digest(force=True))


class DataTest(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="watch_test_")
        self.addCleanup(shutil.rmtree, self.root, True)

    def put(self, division, state, name, text="{}"):
        d = os.path.join(self.root, division, state)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name), "w") as fh:
            fh.write(text)

    def test_the_tray_is_counted_by_file_name_and_never_opened(self):
        self.put("erwin", "new", "n1.json", "NOT JSON AT ALL")
        self.put("erwin", "new", "n2.json")
        self.put("erwin", "new", "n3.json")
        self.put("erwin", "done", "n3.json")
        self.put("erwin", "new", ".hidden.json")
        opened = []
        real = open
        watch.open = lambda *a, **k: opened.append(a) or real(*a, **k)
        self.addCleanup(delattr, watch, "open")
        self.assertEqual(watch.tray_counts(self.root), {"erwin": 2, "joy": 0})
        self.assertEqual(opened, [])

    def test_the_journal_time(self):
        path = os.path.join(self.root, "JOURNAL.md")
        self.assertIsNone(watch.journal_time(path))
        with open(path, "w") as fh:
            fh.write("x")
        self.assertIsInstance(watch.journal_time(path), dt.datetime)


class TokenTest(unittest.TestCase):

    def test_it_reads_only_its_own_folder_and_never_falls_back(self):
        with self.assertRaises(watch.WatchError):
            watch.token({})
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        with self.assertRaises(watch.WatchError) as cm:
            watch.token({"TELEGRAM_STATE_DIR": d})
        self.assertIn(d, str(cm.exception))
        with open(os.path.join(d, ".env"), "w") as fh:
            fh.write("TELEGRAM_BOT_TOKEN=abc:123\n")
        self.assertEqual(watch.token({"TELEGRAM_STATE_DIR": d}), "abc:123")


if __name__ == "__main__":
    unittest.main()
