# -*- coding: utf-8 -*-
"""
Tests for Erwin's out-of-usage notice (limit_notice.py), on
made-up transcripts. Nothing reaches Telegram, and the data half is a
throwaway folder:

    python3 SRC/etl/test_limit_notice.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import limit_notice as ln  # noqa: E402

LIMIT = "You've hit your session limit · resets 3:10am (America/La_Paz)"


def telegram(message_id, chat=-1001234567890, text="MCDONALD va en Delivery"):
    return (f'<channel source="plugin:telegram:telegram" chat_id="{chat}" message_id="{message_id}" '
            f'user="alguien" user_id="1" ts="2026-09-26T05:58:24.000Z">\n{text}\n</channel>')


class LimitNoticeTest(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="limit_test_")
        self.saved = os.environ.get("YMIR_DATA_ROOT")
        os.environ["YMIR_DATA_ROOT"] = self.root
        self.posts = []

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        if self.saved is None:
            os.environ.pop("YMIR_DATA_ROOT", None)
        else:
            os.environ["YMIR_DATA_ROOT"] = self.saved

    def post(self, text, topic, reply_to=None, chat=None):
        self.posts.append((text, topic, reply_to, chat))
        return 1

    def hook(self, *contents, error="rate_limit", message=LIMIT):
        path = os.path.join(self.root, "t.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            for c in contents:
                # As Claude Code writes them: a channel message is isMeta.
                meta = isinstance(c, str) and c.startswith("<channel")
                fh.write(json.dumps({"type": "user", "isMeta": meta, "message": {"role": "user", "content": c}}) + "\n")
        return {"hook_event_name": "StopFailure", "error": error, "last_assistant_message": message,
                "transcript_path": path}

    def test_a_telegram_message_that_hits_the_limit_gets_an_answer_in_its_thread(self):
        ln.handle(self.hook(telegram(85)), post=self.post)
        ((text, topic, reply_to, chat),) = self.posts
        self.assertEqual((topic, reply_to, chat), (None, 85, -1001234567890))
        self.assertIn("hasta las 3:10 a. m.", text)

    def test_each_message_is_answered_once(self):
        hook = self.hook(telegram(85))
        ln.handle(hook, post=self.post)
        ln.handle(hook, post=self.post)
        ln.handle(self.hook(telegram(85), telegram(86)), post=self.post)
        self.assertEqual([p[2] for p in self.posts], [85, 86])

    def test_nothing_is_posted_outside_telegram_or_for_other_errors(self):
        tool_result = [{"type": "tool_result", "tool_use_id": "x", "content": "ok"}]
        for hook in (self.hook("¿Cuánto nos queda?"), self.hook(telegram(85), error="server_error"),
                     self.hook(telegram(85), "Your claude.ai usage limit has reset.")):
            ln.handle(hook, post=self.post)
        self.assertEqual(self.posts, [])
        ln.handle(self.hook(telegram(87), tool_result), post=self.post)
        self.assertEqual([p[2] for p in self.posts], [87])

    def test_each_bot_keeps_its_own_list_of_answered_messages(self):
        suffix = lambda folder: ln.bot_suffix({"TELEGRAM_STATE_DIR": folder})  # noqa: E731
        self.assertEqual([suffix(r"C:\u\.claude\channels\erwin"), suffix(r"C:\u\.claude\channels\ymir"),
                          suffix(r"C:\u\.claude\channels\planifesto"), suffix("")], ["", "", "", ""])
        self.assertEqual(suffix(r"C:\u\.claude\channels\joy"), "-joy")
        self.assertEqual(suffix(r"C:\u\.claude\channels\ymir-admin"), "-ymir-admin")
        self.assertEqual(ln.bot_suffix({}), "")

    def test_the_reset_time_is_said_in_spanish_or_left_out(self):
        self.assertEqual(ln.when_back(LIMIT), "las 3:10 a. m.")
        self.assertEqual(ln.when_back("You've hit your weekly limit · resets Oct 2, 5pm (America/La_Paz)"),
                         "el 2 oct a las 5:00 p. m.")
        self.assertNotIn("hasta", ln.text(ln.when_back("Usage limit reached")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
