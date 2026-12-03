# -*- coding: utf-8 -*-
"""
Tests for Ymir's supervisor: the services list, the conflict guard, and each
service's states, with stand-in processes (nothing is started):

    python -m unittest discover -s SRC/ymir -p "test_*.py"

test_live.py runs the real thing on stand-in services.
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ymir import kit  # noqa: E402
from ymir import registry as reg  # noqa: E402
from ymir import supervisor as sv  # noqa: E402
from ymir import winproc  # noqa: E402

VALUES = {"python": r"C:\Py\python.exe", "repo": r"C:\repo", "home": r"C:\Users\x",
          "claude": r"C:\npm\claude.exe", "bash": r"C:\Git\bash.exe", "telegram_dir": r"C:\Users\x\.claude\channels\t",
          "channels": r"C:\Users\x\.claude\channels"}


def one(**fields):
    base = {"id": "svc", "argv": ["{python}", "x.py"]}
    base.update(fields)
    return {"services": [base]}


class RegistryTest(unittest.TestCase):

    def test_placeholders_are_filled_and_cwd_defaults_to_the_repo(self):
        r = reg.parse(one(env={"T": "{telegram_dir}"}), VALUES)
        s = r.get("svc")
        self.assertEqual(s.argv, (r"C:\Py\python.exe", "x.py"))
        self.assertEqual(s.cwd, r"C:\repo")
        self.assertEqual(s.env, {"T": r"C:\Users\x\.claude\channels\t"})
        self.assertEqual(r.control_port, reg.DEFAULT_CONTROL_PORT)

    def test_mistakes_are_named(self):
        bad = [one(argv=["{nope}"]), one(id="Erwin"), one(colour="red"), one(port=reg.DEFAULT_CONTROL_PORT),
               one(argv=[]), one(conflicts=["("]), one(stop_grace_s=0),
               {"services": [{"id": "a", "argv": ["x"]}, {"id": "a", "argv": ["y"]}]},
               {"services": [{"id": "a", "argv": ["x"], "port": 9}, {"id": "b", "argv": ["y"], "port": 9}]}]
        for data in bad:
            with self.assertRaises(reg.RegistryError, msg=data):
                reg.parse(data, VALUES)

    def test_a_disabled_service_may_have_no_argv(self):
        s = reg.parse(one(argv=[], enabled=False), VALUES).get("svc")
        self.assertFalse(s.enabled)

    def test_the_child_gets_the_whole_environment(self):
        s = reg.parse(one(env={"A": "1"}), VALUES).get("svc")
        self.assertEqual(s.full_env({"PATH": "p", "A": "0"}), {"PATH": "p", "A": "1"})

    def test_machine_settings_come_from_the_config(self):
        p = reg.places({"claude": r"D:\c.exe"}, python="py")
        self.assertEqual(p["claude"], r"D:\c.exe")
        self.assertEqual(p["bash"], reg.DEFAULTS["bash"])

    def test_channels_is_a_place_and_a_conflict_may_name_its_bot(self):
        r = reg.parse(one(env={"T": "{channels}/ymir-admin"},
                          conflicts=[{"match": "x", "orphan": True, "bot": "{channels}/ymir-admin"}, "y"]), VALUES)
        s = r.get("svc")
        self.assertEqual(s.env["T"], r"C:\Users\x\.claude\channels/ymir-admin")
        self.assertEqual([c.bot for c in s.conflicts], [r"C:\Users\x\.claude\channels/ymir-admin", None])
        self.assertEqual(r.bot_folders(), [r"C:\Users\x\.claude\channels/ymir-admin"])
        self.assertEqual(reg.places({"channels": r"D:\ch"}, python="py")["channels"], r"D:\ch")
        self.assertTrue(reg.places({}, python="py")["channels"].endswith("channels"))
        with self.assertRaises(reg.RegistryError):
            reg.parse(one(conflicts=[{"match": "x", "bot": 5}]), VALUES)

    def test_the_real_list_loads(self):
        r = reg.load(python=r"C:\Py\python.exe")
        self.assertEqual([s.id for s in r.enabled()], ["dashboard", "joy-watch", "erwin", "erwin-announce", "ymir-watch", "ymir-agent", "joy", "joy-remind"])
        self.assertEqual({s.id for s in r.services if not s.enabled}, {"inventory", "health"})
        agent, watch = r.get("ymir-agent"), r.get("ymir-watch")
        self.assertEqual(agent.argv[agent.argv.index("--agent") + 1], "ymir")
        self.assertTrue(agent.env["TELEGRAM_STATE_DIR"].replace("\\", "/").endswith("channels/ymir-admin"))
        self.assertNotEqual(agent.env["TELEGRAM_STATE_DIR"], r.get("erwin").env["TELEGRAM_STATE_DIR"])
        self.assertEqual(watch.env["TELEGRAM_STATE_DIR"], agent.env["TELEGRAM_STATE_DIR"])
        # Stage 1 changes nothing: no file writes, and her own bot folder is off limits.
        for rule in ("Read(~/.claude/channels/**)", "Edit", "Write", "Bash(*channels*)"):
            self.assertIn(rule, agent.argv)
        erwin = r.get("erwin")
        self.assertIn("--agent", erwin.argv)
        self.assertTrue(erwin.argv[0].endswith("claude.exe"))
        self.assertTrue(erwin.ctrl_c_twice)
        self.assertFalse(r.get("joy-watch").ctrl_c_twice)
        self.assertIn("TELEGRAM_STATE_DIR", erwin.env)


def p(pid, name, cmd, ppid=1):
    return {"pid": pid, "ppid": ppid, "name": name, "cmdline": cmd}


class ConflictTest(unittest.TestCase):
    """The patterns of the real list, against the command lines seen on Beto's
    PC on 2026-10-31."""

    def setUp(self):
        r = reg.load(python="py")
        self.erwin, self.joy, self.ann = r.get("erwin"), r.get("joy-watch"), r.get("erwin-announce")
        self.procs = [
            p(1, "System", ""),
            p(37860, "claude.exe", " --agent accountant --channels plugin:telegram@claude-plugins-official "
                                   "--permission-mode auto", 48952),
            p(30532, "bun.exe", "bun run --cwd C:/Users/<you>/.claude/plugins/cache/claude-plugins-official/telegram/0.0.7"
                                " --shell=bun --silent start", 37860),
            p(51344, "python.exe", "C:\\Py\\python.exe SRC/secretary/charges.py watch --every 300"),
            p(53388, "python.exe", "C:\\Py\\python.exe SRC/etl/announce.py watch --topic 19"),
            p(54948, "python.exe", "C:\\Py\\python.exe search_bot.py"),
            p(44860, "claude.exe", "C:\\Claude\\claude.exe --output-format stream-json --verbose"),
            p(48952, "pythonw.exe", "microterminal.pyw --tray"),
        ]

    def ids(self, svc, procs=None, mine=()):
        return [x["pid"] for x in winproc.find_conflicts(svc.conflicts, procs or self.procs, mine)]

    def test_the_old_services_block_the_new_ones(self):
        self.assertEqual(self.ids(self.erwin), [37860])
        self.assertEqual(self.ids(self.joy), [51344])
        self.assertEqual(self.ids(self.ann), [53388])

    def test_other_claude_sessions_and_bots_do_not(self):
        rest = [x for x in self.procs if x["pid"] not in (37860, 30532, 51344, 53388)]
        for svc in (self.erwin, self.joy, self.ann):
            self.assertEqual(self.ids(svc, rest), [])

    def test_a_poller_left_behind_blocks_erwin(self):
        orphan = [x for x in self.procs if x["pid"] != 37860]
        self.assertEqual(self.ids(self.erwin, orphan), [30532])

    def test_ymirs_own_children_do_not_count(self):
        procs = self.procs + [p(900, "claude.exe", "claude.exe --agent erwin --channels plugin:telegram", 800),
                              p(901, "bun.exe", "bun run telegram start", 900),
                              p(800, "winpty-agent.exe", "", 700)]
        procs = [x for x in procs if x["pid"] not in (37860, 30532)]
        self.assertEqual(self.ids(self.erwin, procs, mine=[700]), [])
        self.assertEqual(self.ids(self.erwin, procs), [900])


class BotConflictTest(unittest.TestCase):
    """A Telegram poller left behind blocks only the service of its own bot."""

    def setUp(self):
        r = reg.load(python="py")
        self.erwin, self.ymir = r.get("erwin"), r.get("ymir-agent")
        self.erwin_dir = next(c.bot for c in self.erwin.conflicts if c.bot)
        self.ymir_dir = next(c.bot for c in self.ymir.conflicts if c.bot)
        # Ymir's claude.exe is gone; its bun wrapper (700) and poller (701) are left behind.
        self.procs = [p(700, "bun.exe", "bun run --cwd C:/plugins/telegram/0.0.7 --shell=bun --silent start", 999),
                      p(701, "bun.exe", "bun server.ts", 700)]

    def ids(self, svc, bots):
        return [x["pid"] for x in winproc.find_conflicts(svc.conflicts, self.procs, bots=bots)]

    def test_the_leftover_belongs_to_the_bot_whose_pid_file_points_into_it(self):
        bots = {self.ymir_dir: 701}
        self.assertEqual(self.ids(self.ymir, bots), [700])
        self.assertEqual(self.ids(self.erwin, bots), [])
        bots = {self.erwin_dir: 701}
        self.assertEqual(self.ids(self.erwin, bots), [700])
        self.assertEqual(self.ids(self.ymir, bots), [])

    def test_a_leftover_nobody_claims_blocks_everyone_as_before(self):
        for bots in (None, {}, {self.ymir_dir: 4242}):
            self.assertEqual(self.ids(self.erwin, bots), [700])
        self.assertEqual(self.ids(self.ymir, None), [700])

    def test_a_poller_whose_claude_is_alive_is_not_a_leftover(self):
        self.procs.append(p(1700, "claude.exe", "claude.exe --agent ymir", 1))
        self.procs[0]["ppid"] = 1700
        self.assertEqual(self.ids(self.ymir, {self.ymir_dir: 701}), [])

    def test_ymir_agent_is_not_mistaken_for_erwin_nor_the_reverse(self):
        procs = [p(1, "claude.exe", "claude.exe --agent ymir --channels plugin:telegram@claude-plugins-official"),
                 p(2, "claude.exe", "claude.exe --agent erwin --channels plugin:telegram@claude-plugins-official")]
        got = lambda svc: [x["pid"] for x in winproc.find_conflicts(svc.conflicts, procs)]  # noqa: E731
        self.assertEqual((got(self.erwin), got(self.ymir)), ([2], [1]))

    def test_bot_pids_reads_only_pid_files_of_running_processes(self):
        d1, d2, d3 = (tempfile.mkdtemp() for _ in range(3))
        for d, text in ((d1, "701"), (d2, "9999"), (d3, "not a pid")):
            with open(os.path.join(d, "bot.pid"), "w") as fh:
                fh.write(text)
        self.assertEqual(winproc.bot_pids([d1, d2, d3, os.path.join(d1, "none")], self.procs), {d1: 701})


class LogTest(unittest.TestCase):

    def test_ansi_goes_and_a_redrawn_line_keeps_its_last_version(self):
        lines, rest = sv.clean_lines("par", "tial\x1b[0m\x1b[0K\r\n\x1b[32mok\x1b[0m\r\n10%\r50%\r100%\nhalf")
        self.assertEqual(lines, ["partial", "ok", "100%"])
        self.assertEqual(rest, "half")

    def test_the_log_rotates(self):
        d = tempfile.mkdtemp()
        log = sv.Log(os.path.join(d, "a.log"))
        old = sv.MAX_LOG_BYTES
        sv.MAX_LOG_BYTES = 50
        try:
            for i in range(10):
                log.write(f"line {i}")
        finally:
            sv.MAX_LOG_BYTES = old
        self.assertTrue(os.path.exists(os.path.join(d, "a.log.1")))
        self.assertTrue(log.tail(1)[0].rstrip().endswith("line 9"))


# ------------------------------------------------------------------ states


class FakePty:
    count = 100

    def __init__(self):
        FakePty.count += 1
        self.pid = FakePty.count
        self.live, self.intrs, self.exitstatus = True, 0, None
        self.ignores_intr = False

    def isalive(self):
        return self.live

    def sendintr(self):
        self.intrs += 1
        if not self.ignores_intr:
            self.live = False

    def die(self, code=1):
        self.live, self.exitstatus = False, code


class FakeWorld:
    def __init__(self):
        self.clash, self.ports = [], {}

    def refresh(self):
        pass

    def conflicts(self, svc):
        return self.clash

    def port_owner(self, port):
        return self.ports.get(port)


class StateTest(unittest.TestCase):

    def setUp(self):
        self.ptys = []
        exe = sys.executable

        def spawn(svc, log):
            pty = FakePty()
            self.ptys.append(pty)
            return pty, None
        self.svc = reg.parse(one(argv=[exe], max_restarts_per_hour=2, stop_grace_s=5), VALUES).get("svc")
        self.svc = self.svc.__class__(**{**self.svc.__dict__, "cwd": os.getcwd()})
        self.said = []
        self.c = sv.Child(self.svc, tempfile.mkdtemp(), self.said.append, spawn)
        self.w = FakeWorld()
        real = sv.winproc.terminate_job
        sv.winproc.terminate_job = lambda job: True
        self.addCleanup(setattr, sv.winproc, "terminate_job", real)

    def test_an_exit_is_started_again_after_a_growing_wait_then_it_fails(self):
        c, w = self.c, self.w
        c.start(0, w)
        self.assertEqual(c.state, sv.RUNNING)
        self.ptys[-1].die(3)
        c.tick(1, w)
        self.assertEqual(c.state, sv.WAITING)
        self.assertEqual(c.next_try, 1 + 5)
        self.assertIn("code 3", c.last_exit)
        c.tick(6, w)
        self.assertEqual((c.state, len(self.ptys)), (sv.RUNNING, 2))
        self.ptys[-1].die()
        c.tick(7, w)
        self.assertEqual(c.next_try, 7 + 15)
        c.tick(22, w)
        self.ptys[-1].die()
        c.tick(23, w)
        self.assertEqual(c.state, sv.FAILED)              # 3 exits > 2 an hour
        c.tick(10_000, w)
        self.assertEqual(len(self.ptys), 3)                # a failed service waits for `start`

    def test_a_clash_blocks_it_until_the_other_copy_is_gone(self):
        c, w = self.c, self.w
        w.clash = [p(5, "claude.exe", "--agent accountant")]
        c.start(0, w)
        self.assertEqual(c.state, sv.BLOCKED)
        self.assertEqual(self.ptys, [])
        c.tick(10, w)
        self.assertEqual(c.state, sv.BLOCKED)
        w.clash = []
        c.tick(30, w)
        self.assertEqual(c.state, sv.RUNNING)

    def test_a_port_service_runs_once_its_port_listens(self):
        svc = self.svc.__class__(**{**self.svc.__dict__, "port": 9999})
        c = sv.Child(svc, tempfile.mkdtemp(), self.said.append, lambda s, l: (FakePty(), None))
        self.w.ports = {9999: 123}
        c.start(0, self.w)
        self.assertEqual(c.state, sv.BLOCKED)              # someone else holds it
        self.w.ports = {}
        c.tick(30, self.w)
        self.assertEqual(c.state, sv.STARTING)
        self.w.ports = {9999: c.pid}
        c.tick(31, self.w)
        self.assertEqual(c.state, sv.RUNNING)

    def test_stop_sends_ctrl_c_twice_to_claude_then_ends_the_tree(self):
        self.c.svc = self.svc.__class__(**{**self.svc.__dict__, "ctrl_c_twice": True})
        c, w = self.c, self.w
        killed = []
        c.kill = lambda: killed.append(True)
        c.start(0, w)
        pty = self.ptys[-1]
        pty.ignores_intr = True
        c.stop(10)
        self.assertEqual((c.state, pty.intrs), (sv.STOPPING, 1))
        c.tick(11, w)
        self.assertEqual(pty.intrs, 1)
        c.tick(11.6, w)
        self.assertEqual(pty.intrs, 2)
        c.tick(15.1, w)
        self.assertEqual(killed, [True])
        pty.live = False
        c.tick(16, w)
        self.assertEqual(c.state, sv.STOPPED)
        c.tick(10_000, w)
        self.assertEqual(len(self.ptys), 1)                # stopped by hand stays stopped

    def test_others_get_one_ctrl_c(self):
        c, w = self.c, self.w
        c.kill = lambda: None
        c.start(0, w)
        self.ptys[-1].ignores_intr = True
        c.stop(10)
        c.tick(12, w)
        self.assertEqual(self.ptys[-1].intrs, 1)

    def test_restart_starts_it_again_once_it_has_stopped(self):
        c, w = self.c, self.w
        c.start(0, w)
        c.stop(1, restart=True)
        c.tick(2, w)
        self.assertEqual((c.state, len(self.ptys)), (sv.RUNNING, 2))

    def test_a_missing_program_fails_at_once(self):
        svc = self.svc.__class__(**{**self.svc.__dict__, "argv": (r"C:\nowhere\nothing.exe",)})
        c = sv.Child(svc, tempfile.mkdtemp(), self.said.append, lambda s, l: self.fail("spawned"))
        c.start(0, self.w)
        self.assertEqual(c.state, sv.FAILED)
        self.assertIn("not found", c.note)

    def test_backoff(self):
        self.assertEqual([sv.backoff(n) for n in range(7)], [5, 15, 30, 60, 120, 120, 120])


class ReloadTest(unittest.TestCase):

    def setUp(self):
        self.ptys = []

        def spawn(svc, log):
            pty = FakePty()
            self.ptys.append(pty)
            return pty, None
        self.spawn = spawn
        real = sv.winproc.terminate_job
        sv.winproc.terminate_job = lambda job: True
        self.addCleanup(setattr, sv.winproc, "terminate_job", real)

    def registry(self, *entries, port=None):
        data = {"services": [dict({"argv": [sys.executable], "cwd": os.getcwd()}, **e) for e in entries]}
        if port:
            data["control_port"] = port
        return reg.parse(data, VALUES)

    def supervisor(self, first, then):
        self.then = then
        return sv.Supervisor(first, tempfile.mkdtemp(), spawn=self.spawn, world=FakeWorld(), loader=lambda: self.then)

    def test_only_new_enabled_entries_start(self):
        a = {"id": "a"}
        s = self.supervisor(self.registry(a), self.registry(a, {"id": "b"}, {"id": "c", "enabled": False, "argv": []}))
        s.start_all()
        self.assertEqual(len(self.ptys), 1)
        r = s.reload(10)
        self.assertEqual((r["started"], r["added_disabled"], r["needs_restart"]), (["b"], ["c"], []))
        self.assertEqual([c.svc.id for c in s.children], ["a", "b", "c"])
        self.assertEqual((s.child("b").state, s.child("c").state), (sv.RUNNING, sv.DISABLED))
        self.assertEqual(len(self.ptys), 2)
        self.assertEqual(s.reload(11)["started"], [])               # a second reload starts nothing again
        self.assertEqual(len(self.ptys), 2)

    def test_a_disabled_entry_switched_on_starts_at_reload(self):
        off = {"id": "j", "enabled": False, "argv": []}
        s = self.supervisor(self.registry({"id": "a"}, off), self.registry({"id": "a"}, {"id": "j"}))
        s.start_all()
        self.assertEqual(s.child("j").state, sv.DISABLED)
        r = s.reload(10)
        self.assertEqual((r["started"], r["needs_restart"]), (["j"], []))
        self.assertEqual(s.child("j").state, sv.RUNNING)
        self.assertEqual([c.svc.id for c in s.children].count("j"), 1)
        self.assertEqual(len(self.ptys), 2)

    def test_a_running_service_is_never_touched_and_changes_are_reported(self):
        a, b = {"id": "a"}, {"id": "b"}
        s = self.supervisor(self.registry(a, b), self.registry({"id": "a", "env": {"X": "1"}}, port=9500))
        s.start_all()
        before = [(c.state, c.pid) for c in s.children]
        r = s.reload(10)
        self.assertEqual(r["started"], [])
        self.assertEqual(r["needs_restart"], [{"id": "a", "why": "changed"}, {"id": "b", "why": "removed"},
                                              {"id": "control_port", "why": "changed"}])
        self.assertEqual([(c.state, c.pid) for c in s.children], before)
        self.assertEqual([x.intrs for x in self.ptys], [0, 0])
        self.assertEqual(len(self.ptys), 2)

    def test_a_bad_list_is_an_error_and_changes_nothing(self):
        s = self.supervisor(self.registry({"id": "a"}), None)

        def broken():
            raise reg.RegistryError("nope")
        s.loader = broken
        job = sv.Reload()
        s.commands.put(("reload", job))
        s.step()
        self.assertTrue(job.done.is_set())
        self.assertIn("nope", job.error)
        self.assertEqual(len(s.children), 1)

    def test_the_control_api_asks_the_loop(self):
        a = {"id": "a"}
        s = self.supervisor(self.registry(a), self.registry(a, {"id": "b"}))
        job = sv.Reload()
        s.commands.put(("reload", job))
        s.step()
        self.assertEqual(job.result["started"], ["b"])


class FactoryTest(unittest.TestCase):
    """The supervisor's bot-factory job: ymir-agent steps aside, botfactory runs as a plain subprocess
    (faked here), and ymir-agent ALWAYS comes back."""

    def setUp(self):
        self.ptys = []

        def spawn(svc, log):
            pty = FakePty()
            self.ptys.append(pty)
            return pty, None
        real = sv.winproc.terminate_job
        sv.winproc.terminate_job = lambda job: True
        self.addCleanup(setattr, sv.winproc, "terminate_job", real)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.kit_dir = tmp.name
        self.save(spec={"id": "sol", "bot_name": "Sol", "bot_username": "sol_household_bot"})
        data = {"services": [dict({"argv": [sys.executable], "cwd": os.getcwd()}, id=i)
                             for i in ("dashboard", "ymir-agent")]}
        self.runs, self.during = [], []
        self.outcome = (0, "@sol_household_bot 4242\n", "")
        self.sup = sv.Supervisor(reg.parse(data, VALUES), tempfile.mkdtemp(), spawn=spawn, world=FakeWorld(),
                                 kit_dir=self.kit_dir, factory_run=self.fake_factory)
        self.sup.factory_poll_s = 0.01
        self.sup.start_all()
        self.sup._publish(time.monotonic())
        self.pumping = True
        self.pump = threading.Thread(target=self.loop, daemon=True)
        self.pump.start()
        self.addCleanup(self.stop_pump)
        self.release = threading.Event()
        self.release.set()

    def stop_pump(self):
        self.pumping = False
        self.pump.join(5)

    def loop(self):
        while self.pumping:
            self.sup.step()
            time.sleep(0.01)

    def save(self, **doc):
        doc.setdefault("state", {})
        kit.save_doc(self.kit_dir, "sol", doc)

    def doc(self):
        return kit.load_doc(self.kit_dir, "sol")

    def fake_factory(self, argv, timeout):
        self.runs.append((argv, timeout))
        self.during.append(self.sup._agent_state())
        self.release.wait(10)
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome

    def ask(self):
        code, body = self.sup.start_factory("sol", 111111111)
        if code == 202:
            self.sup.factory_thread.join(10)
            self.assertFalse(self.sup.factory_thread.is_alive())
        return code, body

    def agent(self):
        return self.sup.child("ymir-agent")

    def test_she_steps_aside_the_factory_runs_and_she_comes_back(self):
        self.assertEqual(self.ask()[0], 202)
        argv, timeout = self.runs[0]
        self.assertTrue(argv[1].endswith("botfactory.py"))
        self.assertEqual(argv[2:], ["create", "sol", "--to", "111111111", "--name", "Sol", "--username", "sol_household_bot"])
        self.assertEqual(timeout, 12 * 60)
        self.assertEqual(self.during, [sv.STOPPED])                    # she was down while it ran
        time.sleep(0.2)
        self.assertEqual(self.agent().state, sv.RUNNING)
        self.assertEqual(len(self.ptys), 3)                            # dashboard, ymir-agent, ymir-agent again
        state = self.doc()["state"]
        self.assertEqual(state["bot"], {"username": "sol_household_bot", "id": 4242})
        self.assertTrue(state["factory"]["ok"] and not state["factory"]["running"])
        self.assertIn("factory sol: ok @sol_household_bot", "".join(self.sup.ylog.tail(10)))

    def test_she_comes_back_when_botfactory_fails(self):
        self.outcome = (1, "", "botfactory: Telegram refused getUpdates: 1234567:ABCDEFGHIJKLMNOPQRSTUVWX is bad")
        self.assertEqual(self.ask()[0], 202)
        time.sleep(0.2)
        self.assertEqual(self.agent().state, sv.RUNNING)
        state = self.doc()["state"]
        self.assertNotIn("bot", state)
        self.assertFalse(state["factory"]["ok"])
        self.assertNotIn("ABCDEFGHIJ", json.dumps(state) + "".join(self.sup.ylog.tail(10)))
        self.assertIn("<token>", state["factory"]["error"])

    def test_she_comes_back_when_it_times_out_or_blows_up(self):
        for boom in (subprocess.TimeoutExpired(["x"], 1), RuntimeError("kaput")):
            self.outcome = boom
            self.assertEqual(self.ask()[0], 202)
            time.sleep(0.2)
            self.assertEqual(self.agent().state, sv.RUNNING)
            self.assertFalse(self.doc()["state"]["factory"]["ok"])
        self.assertEqual(len(self.ptys), 4)

    def test_output_without_a_bot_is_a_failure(self):
        self.outcome = (0, "something else\n", "")
        self.assertEqual(self.ask()[0], 202)
        self.assertFalse(self.doc()["state"]["factory"]["ok"])

    def test_a_second_job_is_refused_while_one_runs(self):
        self.release.clear()
        self.assertEqual(self.sup.start_factory("sol", 1)[0], 202)
        code, body = self.sup.start_factory("sol", 1)
        self.assertEqual(code, 409)
        self.assertIn("already running", body["error"])
        self.release.set()
        self.sup.factory_thread.join(10)
        self.assertEqual(len(self.runs), 1)
        time.sleep(0.2)
        self.assertEqual(self.agent().state, sv.RUNNING)

    def test_refused_without_bot_names_a_kit_file_or_when_the_bot_exists(self):
        self.assertEqual(self.sup.start_factory("nope", 1)[0], 409)
        self.save(spec={"id": "sol"})
        code, body = self.sup.start_factory("sol", 1)
        self.assertEqual((code, "no bot names" in body["error"]), (409, True))
        self.save(spec={"id": "sol", "bot_name": "Sol"}, state={"bot": {"username": "x_bot", "id": 1}})
        self.assertEqual(self.sup.start_factory("sol", 1)[0], 409)
        self.assertEqual(self.runs, [])
        self.assertEqual(self.agent().state, sv.RUNNING)                # nothing was stopped
        self.assertEqual(len(self.ptys), 2)


if __name__ == "__main__":
    unittest.main()
