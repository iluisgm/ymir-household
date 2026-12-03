# -*- coding: utf-8 -*-
"""
Tests for Erwin's working signal (working_signal.py), on made-up
transcripts. Nothing reaches Telegram, and the data half is a throwaway
folder:

    python3 SRC/etl/test_working_signal.py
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
import working_signal as ws  # noqa: E402

CHAT = -1001234567890
ERWIN = {"TELEGRAM_STATE_DIR": "somewhere"}


def telegram(message_id):
    return (f'<channel source="plugin:telegram:telegram" chat_id="{CHAT}" message_id="{message_id}" '
            f'user="alguien" user_id="1" ts="2026-09-26T16:43:23.000Z">\nsí\n</channel>')


class WorkingSignalTest(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="signal_test_")
        self.saved = os.environ.get("YMIR_DATA_ROOT")
        os.environ["YMIR_DATA_ROOT"] = self.root
        self.path = os.path.join(self.root, "t.jsonl")
        self.reactions = []

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        if self.saved is None:
            os.environ.pop("YMIR_DATA_ROOT", None)
        else:
            os.environ["YMIR_DATA_ROOT"] = self.saved

    def says(self, content):
        # As Claude Code writes them: a channel message is isMeta.
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "user", "isMeta": isinstance(content, str),
                                 "message": {"role": "user", "content": content}}) + "\n")

    def hook(self, event, env=ERWIN, **more):
        return ws.handle(dict(hook_event_name=event, transcript_path=self.path, **more),
                         react=lambda chat, message, emoji: self.reactions.append((message, emoji)), env=env)

    def test_a_turn_goes_from_working_to_done_once(self):
        self.says(telegram(93))
        for _ in range(3):
            self.hook("PreToolUse")
            self.says([{"type": "tool_result", "tool_use_id": "x", "content": "ok"}])
        self.hook("Stop")
        self.hook("PreToolUse")
        self.assertEqual(self.reactions, [(93, ws.WORKING), (93, ws.DONE)])

    def test_a_usage_limit_sleeps_and_the_carry_on_finishes_the_same_message(self):
        self.says(telegram(85))
        self.hook("StopFailure", error="rate_limit")
        self.hook("StopFailure", error="server_error")
        self.says("Your claude.ai usage limit has reset. Continue the task you were working on.")
        self.hook("PreToolUse")
        self.hook("Stop")
        self.assertEqual(self.reactions, [(85, ws.SLEEPING), (85, ws.WORKING), (85, ws.DONE)])

    def test_a_new_message_gets_its_own_signal(self):
        self.says(telegram(91))
        self.hook("Stop")
        self.says(telegram(93))
        self.hook("PreToolUse")
        self.assertEqual(self.reactions, [(91, ws.DONE), (93, ws.WORKING)])

    def test_only_erwins_session_and_only_telegram(self):
        self.says(telegram(93))
        self.hook("PreToolUse", env={})
        self.says("¿Cuánto nos queda?")
        self.hook("PreToolUse")
        self.hook("Stop")
        self.assertEqual(self.reactions, [])

    def test_each_bot_keeps_its_own_state(self):
        channels = os.path.join(self.root, ".claude", "channels")
        erwin, ymir = ({"TELEGRAM_STATE_DIR": os.path.join(channels, n)} for n in ("ymir", "ymir-admin"))
        names = [os.path.basename(ws.state_path(e)) for e in (erwin, {"TELEGRAM_STATE_DIR": os.path.join(channels, "planifesto")},
                                                              {}, ymir)]
        self.assertEqual(names, ["working_signal.json"] * 3 + ["working_signal-ymir-admin.json"])
        # Erwin's turn is done; the same message seen by Ymir's session is still its own to signal.
        self.says(telegram(93))
        self.hook("PreToolUse", env=erwin)
        self.hook("Stop", env=erwin)
        self.hook("PreToolUse", env=ymir)
        self.assertEqual(self.reactions, [(93, ws.WORKING), (93, ws.DONE), (93, ws.WORKING)])

    def test_it_never_fails_the_hook(self):
        def broken(*_):
            raise ws.announce.AnnounceError("Telegram could not be reached")
        self.says(telegram(93))
        with self.assertRaises(ws.announce.AnnounceError):
            ws.handle({"hook_event_name": "Stop", "transcript_path": self.path}, react=broken, env=ERWIN)
        # main() swallows it, and prints nothing.
        self.assertIn("except Exception", open(ws.__file__, encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main(verbosity=2)
