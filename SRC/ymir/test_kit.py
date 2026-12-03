# -*- coding: utf-8 -*-
"""
Tests for kit.py: a temp git repo, a temp data half and bot folder, and a fake
Bot API. Nothing touches Telegram, the real ~/.claude/channels, the real git
history or Ymir's control API:

    python SRC/ymir/test_kit.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ymir import botfactory as bf  # noqa: E402
from ymir import kit  # noqa: E402
from ymir import registry as reg  # noqa: E402

ADMIN = "1111111:ADMINTOKENADMINTOKENADMINTOKEN"
NEW = "2222222:NEWBOTTOKENNEWBOTTOKENNEWBOT"
REAL_SERVICES = os.path.join(reg.REPO, "ymir.services.json")


def spec(**over):
    base = {"id": "sol", "name": "Sol", "description": "Sol keeps the garden. Use for plants.",
            "model": "claude-sonnet-5-5", "rules": "# Sol\n\nYou keep the garden.", "command": "You are Sol. $ARGUMENTS",
            "topic": "Jardín", "bot_name": "Sol", "bot_username": "sol_household_bot"}
    base.update(over)
    return base


class FakeTelegram:
    def __init__(self):
        self.calls = []        # (token, method, params)

    def __call__(self, url, body, timeout):
        import urllib.parse
        token, method = url.split("/bot", 1)[1].split("/", 1)
        params = {k: v[0] for k, v in urllib.parse.parse_qs(body.decode()).items()}
        self.calls.append((token, method, params))
        result = {"message_thread_id": 77} if method == "createForumTopic" else True
        return 200, json.dumps({"ok": True, "result": result}).encode()


class KitTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = os.path.realpath(tmp.name)
        self.repo = os.path.join(self.tmp, "repo")
        self.data = os.path.join(self.tmp, "data")
        self.channels = os.path.join(self.tmp, "channels")
        os.makedirs(self.repo)
        os.makedirs(os.path.join(self.channels, "ymir-admin"))
        self.write(os.path.join(self.channels, "ymir-admin", ".env"), f"TELEGRAM_BOT_TOKEN={ADMIN}\n")
        self.services = os.path.join(self.repo, "ymir.services.json")
        shutil.copy(REAL_SERVICES, self.services)
        self.git("init", "-q")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "commit.gpgsign", "false")
        self.git("add", "ymir.services.json")
        self.git("commit", "-q", "-m", "start")
        self.fake = FakeTelegram()
        self.reloads = []
        self.kit = self.make()

    def make(self):
        return kit.Kit(repo=self.repo, directory=os.path.join(self.data, "DIVISIONS", "ymir", "kit"),
                       tray_for=lambda a: os.path.join(self.data, "TRAY", a),
                       division_for=lambda a: os.path.join(self.data, "DIVISIONS", a),
                       channels=self.channels, services_path=self.services, api=bf.BotApi(self.fake),
                       reload_fn=lambda: self.reloads.append(1) or {"started": [self.sid]})

    sid = "sol"

    @staticmethod
    def write(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)

    @staticmethod
    def read(path, mode="r", **kw):
        with open(path, mode, **({"encoding": "utf-8"} if "b" not in mode else {}), **kw) as fh:
            return fh.read()

    def git(self, *args):
        p = subprocess.run(["git", "-C", self.repo, *args], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.strip()

    def tree(self):
        out = set()
        for root in (self.repo, self.data, self.channels):
            for d, dirs, files in os.walk(root):
                dirs[:] = [n for n in dirs if n != ".git"]
                out.update(os.path.join(d, n) for n in files + dirs)
        return out

    def draft(self, **over):
        return self.kit.draft(over.get("id", "sol"), json.dumps(spec(**over)).encode("utf-8"))

    # ------------------------------------------------------------ draft
    def test_draft_validation(self):
        bad = [dict(id="Sol"), dict(bot_username="sol_hh"), dict(rules=""), dict(model="a b"),
               dict(agent_exists=True), dict(extra=1), dict(agent_exists="yes")]
        for over in bad:
            with self.assertRaises(kit.KitError, msg=over):
                self.kit.draft("sol", json.dumps(spec(**over)).encode())
        with self.assertRaises(kit.KitError):
            self.kit.draft("sol", b"not json")
        with self.assertRaises(kit.KitError):
            self.kit.draft("other", json.dumps(spec()).encode())          # id differs from the argument
        self.assertEqual(self.tree(), {os.path.join(self.channels, "ymir-admin"),
                                       os.path.join(self.channels, "ymir-admin", ".env"),
                                       os.path.join(self.repo, "ymir.services.json")})   # nothing saved

    def test_draft_saves_and_is_replaced_only_while_untouched(self):
        self.draft()
        self.draft(description="Changed.")                                  # untouched draft: replaced
        self.assertEqual(self.kit.doc("sol")["spec"]["description"], "Changed.")
        self.kit.apply("sol")
        with self.assertRaises(kit.KitError):
            self.draft()

    def test_agent_exists_needs_the_agent_file_and_no_rules(self):
        over = dict(agent_exists=True, rules=None, command=None)
        raw = {k: v for k, v in spec(**over).items() if v is not None}
        with self.assertRaises(kit.KitError):                                # no agent file yet
            self.kit.draft("sol", json.dumps(raw).encode())
        self.write(os.path.join(self.repo, ".claude", "agents", "sol.md"), "mine\n")
        self.kit.draft("sol", json.dumps(raw).encode())

    # ------------------------------------------------------------ plan
    def test_plan_lists_everything_and_changes_nothing(self):
        self.draft()
        before = self.tree()
        text = self.kit.plan("sol")
        self.assertEqual(self.tree() - before, {os.path.join(self.data, "DIVISIONS", "ymir", "kit", "sol.json")} - before)
        for needle in (".claude/agents/sol.md", ".claude/commands/sol.md", "TRAY/sol", "DIVISIONS/sol",
                       "{channels}/sol/access.json", "service entry 'sol', disabled", "Nothing is pushed"):
            self.assertIn(needle, text)

    def test_plan_refuses_whatever_exists(self):
        self.draft()
        cases = [os.path.join(self.repo, ".claude", "agents", "sol.md"),
                 os.path.join(self.repo, ".claude", "commands", "sol.md"),
                 os.path.join(self.data, "TRAY", "sol", "x"), os.path.join(self.data, "DIVISIONS", "sol", "x"),
                 os.path.join(self.channels, "sol", "access.json")]
        for path in cases:
            self.write(path, "mine")
            with self.assertRaises(kit.KitError, msg=path) as cm:
                self.kit.plan("sol")
            self.assertIn("already exists", str(cm.exception))
            with self.assertRaises(kit.KitError):
                self.kit.apply("sol")
            shutil.rmtree(os.path.dirname(path)) if "TRAY" in path or "DIVISIONS" in path or "channels" in path \
                else os.remove(path)
        self.assertEqual(self.kit.plan("sol")[:12], "For 'sol' (S")

    def test_plan_refuses_a_dirty_services_list_and_an_existing_service(self):
        self.draft()
        with open(self.services, "a", encoding="utf-8") as fh:
            fh.write("\n")
        with self.assertRaises(kit.KitError) as cm:
            self.kit.plan("sol")
        self.assertIn("uncommitted", str(cm.exception))
        self.git("checkout", "--", "ymir.services.json")
        self.draft(id="dashboard", name="X")                                  # 'dashboard' is a service: id becomes dashboard-agent
        self.assertIn("'dashboard-agent'", self.kit.plan("dashboard"))

    # ------------------------------------------------------------ apply
    def test_apply_creates_exactly_what_the_plan_lists_and_commits_only_that(self):
        self.draft()
        before = self.tree()
        old_services = self.read(self.services, newline="")
        self.write(os.path.join(self.repo, "unrelated.txt"), "dirty")            # must stay out of the commit
        self.git("add", "unrelated.txt")
        out = self.kit.apply("sol")
        made = self.tree() - before - {os.path.join(self.repo, "unrelated.txt")}
        j = os.path.join
        self.assertEqual(made, {j(self.repo, ".claude"), j(self.repo, ".claude", "agents"),
                                j(self.repo, ".claude", "agents", "sol.md"), j(self.repo, ".claude", "commands"),
                                j(self.repo, ".claude", "commands", "sol.md"), j(self.data, "TRAY"),
                                j(self.data, "TRAY", "sol"), j(self.data, "DIVISIONS", "sol"),
                                j(self.channels, "sol"), j(self.channels, "sol", "access.json")})
        self.assertEqual(set(self.git("show", "--name-only", "--format=", "HEAD").split()),
                         {".claude/agents/sol.md", ".claude/commands/sol.md", "ymir.services.json"})
        self.assertIn("unrelated.txt", self.git("diff", "--cached", "--name-only"))   # still staged, not committed
        # the agent file
        agent = self.read(j(self.repo, ".claude", "agents", "sol.md"))
        self.assertTrue(agent.startswith("---\nname: sol\ndescription: \"Sol keeps"))
        self.assertIn("model: claude-sonnet-5-5\n---\n\n# Sol", agent)
        # access.json: UTF-8, no BOM, LF, both people, the group with mentions only
        raw = self.read(j(self.channels, "sol", "access.json"), "rb")
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf") or b"\r" in raw)
        access = json.loads(raw.decode("utf-8"))
        self.assertEqual(access["dmPolicy"], "allowlist")
        self.assertEqual(access["allowFrom"], ["111111111", "222222222"])
        self.assertEqual(access["groups"]["-1001234567890"], {"requireMention": True,
                                                              "allowFrom": ["111111111", "222222222"]})
        self.assertEqual((access["ackReaction"], access["pending"]), ("👀", {}))
        # the services list: one entry added before inventory, nothing else touched, still readable
        new = self.read(self.services, newline="")
        entry = kit.entry_text(self.kit.doc("sol")["spec"], "sol")
        self.assertEqual(new.replace(entry + ",\n", ""), old_services)
        self.assertLess(new.index('"id": "sol"'), new.index('"id": "inventory"'))
        r = reg.parse(json.loads(new), reg.places({}))
        s = r.get("sol")
        self.assertFalse(s.enabled)
        self.assertEqual(s.env["TELEGRAM_STATE_DIR"], reg.places({})["channels"] + "/sol")
        self.assertIn("Bash(*channels*)", s.argv)
        self.assertEqual([c.bot is not None for c in s.conflicts], [False, True])
        self.assertTrue(s.conflicts[0].matches("claude.exe", r"C:\x\claude.exe --agent sol --channels plugin:telegram@x"))
        self.assertFalse(s.conflicts[0].matches("claude.exe", r"C:\x\claude.exe --agent sol-two --channels plugin:telegram"))
        # recorded for later commands
        state = self.kit.doc("sol")["state"]
        self.assertTrue(state["applied"])
        self.assertEqual(state["created"]["service"], "sol")
        self.assertEqual(len(state["created"]["files"]), 2)
        self.assertIn("Next:", out)
        with self.assertRaises(kit.KitError):
            self.kit.apply("sol")                                              # never twice

    def test_service_id_gets_agent_suffix_when_the_id_is_a_service(self):
        self.draft(id="inventory", name="Inv", bot_username="inv_household_bot")
        self.kit.apply("inventory")
        self.assertEqual(self.kit.doc("inventory")["state"]["created"]["service"], "inventory-agent")
        self.assertTrue(reg.parse(json.loads(self.read(self.services)), reg.places({}))
                        .get("inventory-agent"))

    def test_agent_exists_never_touches_the_agent_file(self):
        agent = os.path.join(self.repo, ".claude", "agents", "sol.md")
        self.write(agent, "Joy's own rules\n")
        os.makedirs(os.path.join(self.data, "TRAY", "sol"))                       # already there: left as it is
        raw = {k: v for k, v in spec(agent_exists=True).items() if k not in ("rules", "command")}
        self.kit.draft("sol", json.dumps(raw).encode())
        text = self.kit.plan("sol")
        self.assertIn("leave .claude/agents/sol.md exactly as it is", text)
        self.assertNotIn("create the file .claude/agents/sol.md", text)
        self.git("add", ".claude")
        self.git("commit", "-q", "-m", "joy")
        mtime = os.path.getmtime(agent)
        self.kit.apply("sol")
        self.assertEqual(self.read(agent), "Joy's own rules\n")
        self.assertEqual(os.path.getmtime(agent), mtime)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".claude", "commands", "sol.md")))
        self.assertEqual(self.git("show", "--name-only", "--format=", "HEAD"), "ymir.services.json")
        self.assertTrue(os.path.isfile(os.path.join(self.channels, "sol", "access.json")))

    # ------------------------------------------------------------ the rest
    def built(self):
        self.draft()
        self.kit.apply("sol")

    def test_topic_link_and_status_walk_the_steps(self):
        self.built()
        self.assertIn("factory", self.kit.status("sol"))
        with self.assertRaises(kit.KitError):
            self.kit.link("sol")                                                 # no bot yet
        with self.assertRaises(kit.KitError) as cm:
            self.kit.topic("sol")                                                # no link: says what to ask for
        self.assertIn("«Jardín»", str(cm.exception))
        with self.assertRaises(kit.KitError):
            self.kit.topic("sol", "https://t.me/c/999/77/78")                     # another group
        calls = len(self.fake.calls)
        self.assertEqual(self.kit.topic("sol", "https://t.me/c/1234567890/77/78"), "77")
        self.assertEqual(len(self.fake.calls), calls)                              # Ymir's bot makes no topic
        self.assertEqual(self.kit.topic("sol", "t.me/c/1234567890/80/81"), "80 (was 77)")
        self.kit.topic("sol", "t.me/c/1234567890/77/78")
        self.set_state(bot={"username": "sol_household_bot", "id": 9})
        self.assertEqual(self.kit.link("sol"), "https://t.me/sol_household_bot?startgroup=ymir"
                                               "&admin=delete_messages+pin_messages+manage_topics")
        self.assertIn("kit.py enable sol", self.kit.status("sol"))

    def set_state(self, **fields):
        doc = self.kit.doc("sol")
        doc["state"].update(fields)
        kit.save_doc(self.kit.dir, "sol", doc)

    def test_status_shows_a_running_and_a_failed_factory(self):
        self.built()
        self.set_state(factory={"running": True, "since": "2026-11-05T10:00:00"})
        self.assertIn("since 2026-11-05T10:00:00", self.kit.status("sol"))
        self.set_state(factory={"running": False, "ok": False, "error": "nobody tapped"})
        self.assertIn("nobody tapped", self.kit.status("sol"))

    def test_enable_refuses_what_the_kit_did_not_make(self):
        self.draft()
        self.set_state(bot={"username": "sol_household_bot", "id": 9}, topic_id=77)
        with self.assertRaises(kit.KitError) as cm:                                # never applied
            self.kit.enable("sol")
        self.assertIn("not made by the kit", str(cm.exception))
        self.set_state(created={"service": "dashboard"})                          # a real entry, not the kit's
        self.write(os.path.join(self.channels, "sol", ".env"), f"TELEGRAM_BOT_TOKEN={NEW}\n")
        before = self.read(self.services)
        with self.assertRaises(kit.KitError):
            self.kit.enable("sol")                                                # already enabled in the file
        self.assertEqual(self.read(self.services), before)
        self.assertEqual(self.reloads, [])

    def test_enable_needs_bot_and_topic(self):
        self.built()
        with self.assertRaises(kit.KitError):
            self.kit.enable("sol")

    def test_enable_flips_only_its_entry_commits_reloads_and_says_hello(self):
        self.built()
        self.write(os.path.join(self.channels, "sol", ".env"), f"TELEGRAM_BOT_TOKEN={NEW}\n")
        self.kit.topic("sol", "https://t.me/c/1234567890/77/78")
        self.set_state(bot={"username": "sol_household_bot", "id": 9})
        before = self.read(self.services)
        out = self.kit.enable("sol")
        after = self.read(self.services)
        self.assertEqual(len([1 for a, b in zip(before.splitlines(), after.splitlines()) if a != b]), 1)
        r = reg.parse(json.loads(after), reg.places({}))
        self.assertTrue(r.get("sol").enabled)
        self.assertEqual([s.id for s in r.services if not s.enabled], ["inventory", "health"])
        self.assertEqual(self.git("show", "--name-only", "--format=%s", "HEAD"), "Kit: enable sol\n\nymir.services.json")
        self.assertEqual(self.reloads, [1])
        hello = self.fake.calls[-1]
        self.assertEqual((hello[0], hello[1]), (NEW, "sendMessage"))
        self.assertEqual((hello[2]["chat_id"], hello[2]["message_thread_id"]), ("-1001234567890", "77"))
        self.assertIn("Hola, soy Sol", hello[2]["text"])
        # a second run changes nothing and does not say hello twice
        sent = len(self.fake.calls)
        self.kit.enable("sol")
        self.assertEqual(len(self.fake.calls), sent)
        self.assertIn("Said hello", out)

    def test_a_failed_reload_leaves_it_enabled_and_retryable(self):
        self.built()
        self.write(os.path.join(self.channels, "sol", ".env"), f"TELEGRAM_BOT_TOKEN={NEW}\n")
        self.set_state(bot={"username": "sol_household_bot", "id": 9}, topic_id=77)

        def down():
            raise kit.KitError("Ymir did not answer the reload.")
        good, self.kit.reload = self.kit.reload, down
        with self.assertRaises(kit.KitError) as cm:
            self.kit.enable("sol")
        self.assertIn("again for the hello", str(cm.exception))
        self.assertEqual(self.fake.calls, [])                                    # no hello for a bot that is not running
        self.kit.reload = good
        self.assertIn("Said hello", self.kit.enable("sol"))

    def test_no_token_in_any_output_state_or_commit(self):
        out, err = io.StringIO(), io.StringIO()
        k = self.kit
        stdin = json.dumps(spec()).encode()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(kit.main(["draft", "sol"], kit=k, stdin=stdin), 0)
            for cmd in ("plan", "apply"):
                self.assertEqual(kit.main([cmd, "sol"], kit=k), 0)
            self.assertEqual(kit.main(["topic", "sol", "https://t.me/c/1234567890/77/78"], kit=k), 0)
            self.write(os.path.join(self.channels, "sol", ".env"), f"TELEGRAM_BOT_TOKEN={NEW}\n")
            self.set_state(bot={"username": "sol_household_bot", "id": 9})
            for cmd in ("link", "enable", "status"):
                self.assertEqual(kit.main([cmd, "sol"], kit=k), 0)
            self.assertEqual(kit.main(["topic", "sol", "nonsense"], kit=k), 1)   # refused: reports, no traceback
        blob = out.getvalue() + err.getvalue() + self.read(kit.doc_path(k.dir, "sol"))
        blob += self.git("log", "-p", "--all") + self.read(self.services)
        for secret in (ADMIN, NEW):
            self.assertNotIn(secret, blob)
            self.assertNotIn(secret.split(":")[1], blob)

    def test_telegram_errors_are_reported_without_the_token(self):
        self.built()

        def refuse(url, body, timeout):
            return 400, json.dumps({"ok": False, "description": f"bad {ADMIN}"}).encode()
        self.kit.api = bf.BotApi(refuse)
        err = io.StringIO()
        self.set_state(bot={"username": "sol_household_bot", "id": 9}, topic_id=77)
        self.write(os.path.join(self.channels, "sol", ".env"), f"TELEGRAM_BOT_TOKEN={NEW}\n")
        self.kit.reload = lambda: {"started": ["sol"]}
        with contextlib.redirect_stderr(err):
            self.assertEqual(kit.main(["enable", "sol"], kit=self.kit), 1)      # the hello is refused
        self.assertNotIn(ADMIN, err.getvalue())
        self.assertNotIn(NEW, err.getvalue())
        self.assertNotIn("ADMINTOKEN", err.getvalue())


if __name__ == "__main__":
    unittest.main()
