import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import datetime as dt
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import reminders as R  # noqa: E402

AST = R.AST
NOW = dt.datetime(2026, 11, 16, 9, 0, tzinfo=AST)
SECRET = "123456:SECRET-TOKEN"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = os.path.join(self.tmp.name, "reminders.json")
        p = mock.patch.object(R, "store_path", lambda: path)
        p.start()
        self.addCleanup(p.stop)
        self.lines = []
        self.posts = []

    def post(self, text, topic, reply_to=None):
        self.posts.append((text, topic, reply_to))
        return 900 + len(self.posts)

    def watch(self, now, post=None):
        return R.watch_once(436, post or self.post, now, self.lines.append)


class TestAdd(Base):
    def test_adds_and_lists(self):
        rid = R.add("2026-11-16T10:30", " llamar ", reply_to=55, until="2026-11-16T12:30", now=NOW)
        self.assertEqual(len(rid), 6)
        rows = R.listing()
        self.assertEqual((rows[0]["text"], rows[0]["reply_to"], rows[0]["until"]), ("llamar", 55, "2026-11-16T12:30"))

    def test_validation(self):
        with self.assertRaises(R.ReminderError):
            R.add("2026-11-16T08:00", "x", now=NOW)
        with self.assertRaises(R.ReminderError):
            R.add("2026-11-16T10:00", "x", until="2026-11-16T10:00", now=NOW)
        with self.assertRaises(R.ReminderError):
            R.add("2026-11-16T10:00-04:00", "x", now=NOW)
        with self.assertRaises(R.ReminderError):
            R.add("2026-11-16T10:00Z", "x", now=NOW)
        with self.assertRaises(R.ReminderError):
            R.add("nonsense", "x", now=NOW)
        self.assertEqual(R.load(), [])

    def test_list_order_cancel_and_all(self):
        b = R.add("2026-11-16T11:00", "b", now=NOW)
        a = R.add("2026-11-16T10:00", "a", now=NOW)
        self.assertEqual([r["id"] for r in R.listing()], [a, b])
        R.cancel(a, now=NOW)
        self.assertEqual([r["id"] for r in R.listing()], [b])
        self.assertEqual([r["status"] for r in R.listing(True)], ["cancelled", "pending"])
        with self.assertRaises(R.ReminderError):
            R.cancel(a)
        with self.assertRaises(R.ReminderError):
            R.cancel("zzzzzz")


class TestWatch(Base):
    def test_sends_with_thread_and_reply_then_not_again(self):
        rid = R.add("2026-11-16T10:00", "tomar la pastilla", reply_to=77, now=NOW)
        self.assertEqual(self.watch(NOW + dt.timedelta(minutes=30)), [])
        self.assertEqual(self.posts, [])
        later = dt.datetime(2026, 11, 16, 10, 2, tzinfo=AST)
        self.assertEqual(self.watch(later), [rid])
        self.assertEqual(self.posts, [("⏰ Recordatorio: tomar la pastilla", 436, 77)])
        r = R.load()[0]
        self.assertEqual((r["status"], r["message"], r["sent_at"]), ("sent", 901, "2026-11-16T10:02"))
        self.assertEqual(self.watch(later + dt.timedelta(minutes=1)), [])
        self.assertEqual(len(self.posts), 1)

    def test_late_one_says_so(self):
        R.add("2026-11-16T15:05", "x", now=NOW)
        self.watch(dt.datetime(2026, 11, 16, 15, 30, tzinfo=AST))
        self.assertIn("(Con retraso: era para las 3:05 p. m., Joy estuvo apagada.)", self.posts[0][0])

    def test_morning_clock(self):
        self.assertEqual(R.clock(dt.datetime(2026, 11, 16, 0, 7)), "12:07 a. m.")
        self.assertEqual(R.clock(dt.datetime(2026, 11, 16, 12, 0)), "12:00 p. m.")

    def test_past_until_is_missed_and_not_sent(self):
        rid = R.add("2026-11-16T10:00", "cita", until="2026-11-16T11:00", now=NOW)
        self.assertEqual(self.watch(dt.datetime(2026, 11, 16, 11, 30, tzinfo=AST)), [])
        self.assertEqual(self.posts, [])
        r = R.load()[0]
        self.assertEqual((r["id"], r["status"], r["missed_at"]), (rid, "missed", "2026-11-16T11:30"))
        self.assertTrue(any("missed" in line for line in self.lines))

    def test_failed_send_stays_pending(self):
        R.add("2026-11-16T10:00", "x", now=NOW)

        def boom(text, topic, reply_to=None):
            raise R.ReminderError("Telegram refused sendMessage: nope")
        later = dt.datetime(2026, 11, 16, 10, 1, tzinfo=AST)
        self.assertEqual(self.watch(later, boom), [])
        self.assertEqual(R.load()[0]["status"], "pending")
        self.assertEqual(self.watch(later + dt.timedelta(seconds=30)), [R.load()[0]["id"]])

    def test_token_never_printed(self):
        env = os.path.join(self.tmp.name, ".env")
        with open(env, "w", encoding="utf-8") as fh:
            fh.write(f"TELEGRAM_BOT_TOKEN={SECRET}\n")
        R.add("2026-11-16T10:00", "x", now=NOW)

        def boom(text, topic, reply_to=None):
            raise OSError(f"cannot reach https://api.telegram.org/bot{SECRET}/sendMessage")
        with mock.patch.dict(os.environ, {"TELEGRAM_STATE_DIR": self.tmp.name}):
            self.watch(dt.datetime(2026, 11, 16, 10, 1, tzinfo=AST), boom)
        self.assertTrue(self.lines)
        self.assertNotIn(SECRET, "\n".join(self.lines))

    def test_cancelled_is_not_sent(self):
        rid = R.add("2026-11-16T10:00", "x", now=NOW)
        R.cancel(rid, now=NOW)
        self.assertEqual(self.watch(dt.datetime(2026, 11, 16, 10, 5, tzinfo=AST)), [])
        self.assertEqual(self.posts, [])


class TestToken(unittest.TestCase):
    def test_missing_token_refuses(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"TELEGRAM_STATE_DIR": d}):
            with self.assertRaises(R.ReminderError):
                R.token()

    def test_send_builds_request(self):
        with mock.patch.object(R, "call", return_value={"message_id": 5}) as c:
            self.assertEqual(R.send("hola", 436, 9), 5)
        data = c.call_args[0][1]
        self.assertEqual((data["chat_id"], data["message_thread_id"]), (R.HOME_GROUP, 436))
        self.assertIn('"allow_sending_without_reply": true', data["reply_parameters"])


if __name__ == "__main__":
    unittest.main()
