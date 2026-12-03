# -*- coding: utf-8 -*-
"""
Tests for what Joy may change: Gmail's Trash and Spam (gmail.py) and the
shared calendars (gcal.py). Google is faked, and the secrets and the trash
log live in throwaway folders: nothing reaches the network, her account or
OneDrive.

    python3 SRC/joy/test_gmail_gcal.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import datetime as dt
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gcal  # noqa: E402
import gmail  # noqa: E402
import google_api as g  # noqa: E402
from test_google_api import Base  # noqa: E402

MSG = {"internalDate": "1763100000000", "payload": {"headers": [
    {"name": "From", "value": "Promo <promo@example.com>"}, {"name": "Subject", "value": "Oferta​ ya"}]}}


class Tidy(Base):
    def setUp(self):
        super().setUp()
        self.log = os.path.join(self.dir, "trash-log.jsonl")
        patcher = mock.patch.object(gmail, "trash_log_path", lambda: self.log)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.signed_in()
        self.signed_in(name=g.ASSISTANT)

    def lines(self):
        with open(self.log, encoding="utf-8") as fh:
            return [json.loads(x) for x in fh]


class GmailChangeTest(Tidy):

    def test_trash_describes_with_the_reader_then_posts_with_the_assistant(self):
        fake = self.fake((200, MSG), (200, {"id": "m1"}))
        md = gmail.trash("m1")
        self.assertEqual(md["from"], "Promo <promo@example.com>")
        (m1, u1, h1, _), (m2, u2, h2, d2) = fake.calls
        self.assertEqual((m1, h1["Authorization"]), ("GET", "Bearer a1"))
        self.assertEqual((m2, u2, h2["Authorization"]), ("POST", f"{g.GMAIL}/messages/m1/trash",
                                                         "Bearer assistant-a1"))
        entry, = self.lines()
        self.assertEqual((entry["action"], entry["id"], entry["from"]), ("trash", "m1", "Promo <promo@example.com>"))
        self.assertTrue(entry["at"].endswith("-04:00"))
        self.assertIn("when", entry)

    def test_nothing_is_logged_when_google_refuses(self):
        self.fake((200, MSG), (403, {"error": {"message": "nope"}}))
        with self.assertRaises(g.GoogleError):
            gmail.trash("m1")
        self.assertFalse(os.path.exists(self.log))

    def test_a_bank_email_is_never_trashed_or_marked(self):
        bank = {"internalDate": "1763100000000", "payload": {"headers": [
            {"name": "From", "value": "Qik <Notificaciones@qik.do>"}, {"name": "Subject", "value": "Consumo"}]}}
        for change in (gmail.trash, gmail.spam):
            fake = self.fake((200, bank))
            with self.assertRaises(g.GoogleError):
                change("m1")
            self.assertEqual(len(fake.calls), 1)   # only the read; nothing was posted
        self.assertFalse(os.path.exists(self.log))

    def test_untrash_posts_to_untrash_and_is_logged(self):
        fake = self.fake((200, MSG), (200, {}))
        gmail.untrash("m1")
        self.assertTrue(fake.calls[1][1].endswith("/messages/m1/untrash"))
        self.assertEqual(self.lines()[0]["action"], "untrash")

    def test_spam_adds_the_label_and_leaves_the_inbox(self):
        fake = self.fake((200, MSG), (200, {}))
        gmail.spam("m1")
        method, url, _, data = fake.calls[1]
        self.assertEqual((method, url), ("POST", f"{g.GMAIL}/messages/m1/modify"))
        self.assertEqual(json.loads(data), {"addLabelIds": ["SPAM"], "removeLabelIds": ["INBOX"]})
        self.assertEqual(self.lines()[0]["action"], "spam")

    def test_trashed_keeps_only_the_last_days(self):
        now = dt.datetime(2026, 11, 14, 12, 0, tzinfo=gmail.AST)
        with open(self.log, "w", encoding="utf-8") as fh:
            for at, mid in (("2026-11-10T09:00:00-04:00", "old"), ("2026-11-13T09:00:00-04:00", "recent"),
                            ("2026-11-14T08:00:00-04:00", "today")):
                fh.write(json.dumps({"at": at, "action": "trash", "id": mid, "from": "x", "subject": "y",
                                     "when": at}) + "\n")
            fh.write("not json\n")
        self.assertEqual([e["id"] for e in gmail.logged(1, now)], ["today"])
        self.assertEqual([e["id"] for e in gmail.logged(2, now)], ["recent", "today"])
        self.assertEqual([e["id"] for e in gmail.logged(7, now)], ["old", "recent", "today"])

    def test_trashed_with_no_log_is_empty(self):
        self.assertEqual(gmail.logged(1), [])

    def test_mail_can_never_be_deleted_for_good(self):
        with open(os.path.join(HERE, "gmail.py"), encoding="utf-8") as fh:
            source = fh.read()
        self.assertNotIn("batchDelete", source)
        self.assertNotIn("DELETE", source)
        self.assertNotIn("mail.google.com", source)


CALS = {"items": [{"id": "family@group.calendar.google.com", "summary": "Familia", "accessRole": "writer"},
                  {"id": "ana@example.com", "summary": "Ana", "accessRole": "reader"}]}
FAMILY = "family%40group.calendar.google.com"


class CalendarChangeTest(Tidy):

    def test_a_timed_event_is_posted_in_dominican_time_and_marked_hers(self):
        fake = self.fake((200, CALS), (200, {"id": "e1", "htmlLink": "https://x", "start": {}}))
        made = gcal.add_event("family@group.calendar.google.com", " Dentista ", "2026-11-20T10:00",
                              "2026-11-20T11:30", location="Clinica", description="Llevar cedula")
        self.assertEqual(made["id"], "e1")
        self.assertEqual(fake.calls[0][2]["Authorization"], "Bearer assistant-a1")
        method, url, headers, data = fake.calls[1]
        self.assertEqual((method, url), ("POST", f"{g.CALENDAR}/calendars/{FAMILY}/events"))
        self.assertEqual(headers["Authorization"], "Bearer assistant-a1")
        self.assertEqual(json.loads(data), {
            "summary": "Dentista", "location": "Clinica", "description": "Llevar cedula",
            "start": {"dateTime": "2026-11-20T10:00:00", "timeZone": "America/Santo_Domingo"},
            "end": {"dateTime": "2026-11-20T11:30:00", "timeZone": "America/Santo_Domingo"},
            "extendedProperties": {"private": {"addedBy": "joy"}}})

    def test_an_all_day_event_ends_the_next_day(self):
        fake = self.fake((200, CALS), (200, {"id": "e2"}))
        gcal.add_event("family@group.calendar.google.com", "Cumple", date="2026-11-30")
        body = json.loads(fake.calls[1][3])
        self.assertEqual((body["start"], body["end"]), ({"date": "2026-11-30"}, {"date": "2026-12-01"}))
        self.assertEqual(body["extendedProperties"]["private"]["addedBy"], "joy")

    def test_a_calendar_she_only_reads_is_refused(self):
        fake = self.fake((200, CALS))
        with self.assertRaisesRegex(g.GoogleError, "writer or owner"):
            gcal.add_event("ana@example.com", "x", "2026-11-20T10:00", "2026-11-20T11:00")
        self.assertEqual(len(fake.calls), 1)

    def test_an_unknown_calendar_is_refused(self):
        self.fake((200, CALS), (404, {"error": {"message": "Not Found"}}))
        with self.assertRaisesRegex(g.GoogleError, "not shared with her"):
            gcal.add_event("other@example.com", "x", "2026-11-20T10:00", "2026-11-20T11:00")

    def test_a_shared_calendar_not_yet_in_her_list_is_found_through_its_events(self):
        fake = self.fake((200, CALS), (200, {"accessRole": "writer", "items": []}), (200, {"id": "e3"}))
        gcal.add_event("beto@example.com", "x", "2026-11-20T10:00", "2026-11-20T11:00")
        self.assertEqual(fake.calls[1][1], f"{g.CALENDAR}/calendars/beto%40example.com/events?maxResults=1")
        self.assertEqual(fake.calls[2][0], "POST")

    def test_a_shared_calendar_she_only_reads_is_refused_too(self):
        fake = self.fake((200, CALS), (200, {"accessRole": "reader", "items": []}))
        with self.assertRaisesRegex(g.GoogleError, "writer or owner"):
            gcal.add_event("beto@example.com", "x", "2026-11-20T10:00", "2026-11-20T11:00")
        self.assertEqual(len(fake.calls), 2)

    def test_bad_times_are_refused_before_anything_is_sent(self):
        fake = self.fake()
        cal = "family@group.calendar.google.com"
        for args in (dict(start="2026-11-20T11:00", end="2026-11-20T10:00"),
                     dict(start="2026-11-20T10:00", end="2026-11-20T10:00"),
                     dict(start="manana", end="2026-11-20T10:00"),
                     dict(start="2026-11-20T10:00"),
                     dict(date="20-11-2026"),
                     dict(date="2026-11-20", start="2026-11-20T10:00", end="2026-11-20T11:00")):
            with self.assertRaises(g.GoogleError, msg=args):
                gcal.add_event(cal, "x", **args)
        self.assertEqual(fake.calls, [])

    def test_remove_refuses_an_event_she_did_not_add(self):
        for event in ({"id": "e1", "summary": "Reunion"},
                      {"id": "e1", "extendedProperties": {"private": {"addedBy": "someone"}}}):
            fake = self.fake((200, event))
            with self.assertRaisesRegex(g.GoogleError, "did not add"):
                gcal.remove_event("family@group.calendar.google.com", "e1")
            self.assertEqual([c[0] for c in fake.calls], ["GET"])

    def test_remove_deletes_an_event_she_added(self):
        fake = self.fake((200, {"id": "e1", "summary": "Dentista",
                                "extendedProperties": {"private": {"addedBy": "joy"}}}), (204, b""))
        gcal.remove_event("family@group.calendar.google.com", "e1")
        self.assertEqual([(c[0], c[1]) for c in fake.calls],
                         [("GET", f"{g.CALENDAR}/calendars/{FAMILY}/events/e1"),
                          ("DELETE", f"{g.CALENDAR}/calendars/{FAMILY}/events/e1")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
