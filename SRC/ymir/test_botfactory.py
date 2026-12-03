# -*- coding: utf-8 -*-
"""
Tests for botfactory.py against a fake Bot API (nothing touches Telegram, the
network or the real ~/.claude/channels):

    python SRC/ymir/test_botfactory.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ymir import botfactory as bf  # noqa: E402

ADMIN = "1111111:ADMINTOKENADMINTOKENADMINTOKEN"
NEW = "2222222:NEWBOTTOKENNEWBOTTOKENNEWBOT"
USER = 111111111
BOT = {"id": 2222222, "is_bot": True, "username": "joy_test_bot", "first_name": "Joy"}


class FakeTelegram:
    """The transport: opener(url, body, timeout) -> (status, bytes)."""

    def __init__(self, tap=True, fail=None, wrong_id=False):
        self.calls = []          # (token, method, params)
        self.tap = tap
        self.fail = fail         # method name -> (status, description)
        self.wrong_id = wrong_id
        self.polls = 0

    def __call__(self, url, body, timeout):
        rest = url.split("/bot", 1)[1]
        token, method = rest.split("/", 1)
        params = {k: v[0] for k, v in urllib.parse.parse_qs(body.decode()).items()}
        self.calls.append((token, method, params))
        if self.fail and method in self.fail:
            status, text = self.fail[method]
            return status, json.dumps({"ok": False, "description": text}).encode()
        return 200, json.dumps({"ok": True, "result": self.result(token, method, params)}).encode()

    def result(self, token, method, params):
        if method == "getUpdates":
            self.polls += 1
            if self.tap and self.polls == 2:
                return [{"update_id": 40, "message": {"from": {"id": 1}, "text": "hola"}},
                        {"update_id": 41, "managed_bot": {"user": {"id": USER}, "bot": BOT}}]
            return []
        if method == "getManagedBotToken":
            assert token == ADMIN and params["user_id"] == str(BOT["id"])
            return NEW
        if method == "getMe":
            assert token == NEW
            return dict(BOT, id=999 if self.wrong_id else BOT["id"])
        return True

    def sent(self, method):
        return [c for c in self.calls if c[1] == method]


class Clock:
    def __init__(self):
        self.t = 0

    def __call__(self):
        self.t += 100
        return self.t


def running(state="running"):
    return lambda: {"services": [{"id": "ymir-agent", "state": state}, {"id": "dashboard", "state": "running"}]}


class BotFactoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.channels = self.tmp.name
        os.makedirs(os.path.join(self.channels, "ymir-admin"))
        with open(os.path.join(self.channels, "ymir-admin", ".env"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(f"TELEGRAM_BOT_TOKEN={ADMIN}\n")
        self.env = os.path.join(self.channels, "joy-test", ".env")

    def make(self, fake, **kw):
        kw.setdefault("status_fn", running("stopped"))
        return bf.create("joy-test", USER, name="Joy", channels=self.channels, api=bf.BotApi(fake), **kw)

    def test_happy_path_writes_env_and_returns_identity(self):
        fake = FakeTelegram()
        result = self.make(fake, username="joy_test_bot")
        self.assertEqual(result, ("joy_test_bot", 2222222))
        with open(self.env, "rb") as fh:
            raw = fh.read()
        self.assertEqual(raw, f"TELEGRAM_BOT_TOKEN={NEW}\n".encode())  # UTF-8, LF, no BOM
        # the button
        first = fake.sent("sendMessage")[0][2]
        self.assertEqual(first["chat_id"], str(USER))
        self.assertIn("Toca el botón", first["text"])
        button = json.loads(first["reply_markup"])["keyboard"][0][0]["request_managed_bot"]
        self.assertEqual(button["suggested_username"], "joy_test_bot")
        self.assertEqual(button["suggested_name"], "Joy")
        self.assertIn("request_id", button)
        # polling asked for the managed-bot update, and the offset was acknowledged
        polls = fake.sent("getUpdates")
        self.assertEqual(json.loads(polls[0][2]["allowed_updates"]), ["message", "managed_bot"])
        self.assertEqual(polls[-1][2]["offset"], "42")
        # keyboard removed at the end
        self.assertEqual(json.loads(fake.sent("sendMessage")[-1][2]["reply_markup"]), {"remove_keyboard": True})

    def test_main_prints_only_username_and_id(self):
        fake = FakeTelegram()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = bf.main(["create", "joy-test", "--to", str(USER)], channels=self.channels,
                           api=bf.BotApi(fake), status_fn=running("stopped"))
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue(), "@joy_test_bot 2222222\n")
        for secret in (ADMIN, NEW):
            self.assertNotIn(secret, out.getvalue() + err.getvalue())
            self.assertNotIn(secret.split(":")[1], out.getvalue() + err.getvalue())

    def test_managed_bot_created_service_message_also_counts(self):
        fake = FakeTelegram(tap=False)
        original = fake.result

        def result(token, method, params):
            if method == "getUpdates" and fake.polls == 0:
                fake.polls += 1
                return [{"update_id": 7, "message": {"from": {"id": USER}, "managed_bot_created": {"bot": BOT}}}]
            return original(token, method, params)
        fake.result = result
        self.assertEqual(self.make(fake)[1], 2222222)

    def test_refuses_while_ymir_agent_runs(self):
        for state in ("running", "starting", "waiting", "blocked"):
            fake = FakeTelegram()
            with self.assertRaises(bf.FactoryError) as cm:
                self.make(fake, status_fn=running(state))
            self.assertIn("python ymir.py stop ymir-agent", str(cm.exception))
            self.assertEqual(fake.calls, [])
        self.assertFalse(os.path.exists(self.env))

    def test_allowed_when_ymir_is_not_running_at_all(self):
        self.assertEqual(self.make(FakeTelegram(), status_fn=lambda: None)[0], "joy_test_bot")

    def test_refuses_existing_env_and_leaves_it(self):
        os.makedirs(os.path.dirname(self.env))
        with open(self.env, "w", encoding="utf-8") as fh:
            fh.write("TELEGRAM_BOT_TOKEN=keepme\n")
        fake = FakeTelegram()
        with self.assertRaises(bf.FactoryError) as cm:
            self.make(fake)
        self.assertIn("already exists", str(cm.exception))
        self.assertEqual(fake.calls, [])
        with open(self.env, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "TELEGRAM_BOT_TOKEN=keepme\n")

    def test_times_out_cleanly(self):
        fake = FakeTelegram(tap=False)
        with self.assertRaises(bf.FactoryError) as cm:
            self.make(fake, clock=Clock(), wait_s=1000)
        self.assertIn("Nothing was written", str(cm.exception))
        self.assertFalse(os.path.exists(self.env))
        self.assertEqual(json.loads(fake.sent("sendMessage")[-1][2]["reply_markup"]), {"remove_keyboard": True})
        self.assertEqual(fake.sent("getManagedBotToken"), [])

    def test_mismatched_token_is_not_written(self):
        with self.assertRaises(bf.FactoryError):
            self.make(FakeTelegram(wrong_id=True))
        self.assertFalse(os.path.exists(self.env))

    def test_http_error_message_never_contains_a_token(self):
        # Telegram's description echoes a token; the message must not.
        fake = FakeTelegram(fail={"getUpdates": (401, f"Unauthorized bot{ADMIN} and {NEW}")})
        with self.assertRaises(bf.FactoryError) as cm:
            self.make(fake)
        text = str(cm.exception)
        self.assertIn("401", text)
        for secret in (ADMIN, NEW, ADMIN.split(":")[1], NEW.split(":")[1]):
            self.assertNotIn(secret, text)

    def test_network_error_message_never_contains_a_token(self):
        def opener(url, body, timeout):
            raise urllib.error.URLError(f"connection reset while calling {url}")
        with self.assertRaises(bf.FactoryError) as cm:
            self.make(opener)
        text = str(cm.exception)
        self.assertNotIn(ADMIN, text)
        self.assertNotIn(ADMIN.split(":")[1], text)
        self.assertIsNone(cm.exception.__cause__)
        self.assertTrue(cm.exception.__suppress_context__)

    def test_scrub_catches_token_shapes_it_was_never_told_about(self):
        self.assertNotIn("ABCDEFGHIJKLMNOPQRSTUVWX", bf.scrub("x /bot123456:ABCDEFGHIJKLMNOPQRSTUVWX/getMe"))

    def test_bad_agent_id(self):
        with self.assertRaises(bf.FactoryError):
            bf.create("../Evil", USER, channels=self.channels, api=bf.BotApi(FakeTelegram()),
                      status_fn=running("stopped"))


if __name__ == "__main__":
    unittest.main()
