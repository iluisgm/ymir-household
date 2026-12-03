# -*- coding: utf-8 -*-
"""
Ymir for real, on stand-in services: the supervisor runs in a WinPTY
terminal, as MicroTerminal Manager runs it, and is stopped with Ctrl+C.
Nothing of Erwin, Joy or the dashboard is started. Windows only, and slow
(about a minute), so it runs only when asked:

    set YMIR_LIVE=1 && python -m unittest SRC/ymir/test_live.py

The stand-ins: one that runs, one that crashes, a web server on a port, and
one that ignores Ctrl+C and starts a child of its own (the way claude.exe
starts its bun poller), which must go when its parent is ended.
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.dirname(HERE))
from ymir import winproc  # noqa: E402

CONTROL, WEB = 9295, 9294

STEADY = "import time\nwhile True:\n    print('tick', flush=True)\n    time.sleep(1)\n"
CRASHER = "import sys, time\nprint('up', flush=True)\ntime.sleep(1)\nsys.exit(3)\n"
LEAVER = """import subprocess, sys, os
child = subprocess.Popen([sys.executable, "-c", "import time\\nwhile True: time.sleep(1)"])
open(os.environ["LEFT_FILE"], "a").write(str(child.pid) + "\\n")
print("leaving a child behind", flush=True)
"""
STUBBORN = """import signal, subprocess, sys, time, os
signal.signal(signal.SIGINT, signal.SIG_IGN)
child = subprocess.Popen([sys.executable, "-c", "import time\\nwhile True: time.sleep(1)"])
open(os.environ["GRANDCHILD_FILE"], "w").write(str(child.pid))
print("stubborn up", flush=True)
while True:
    time.sleep(1)
"""


def get(path):
    with urllib.request.urlopen(f"http://127.0.0.1:{CONTROL}{path}", timeout=5) as r:
        return json.load(r)


def post(path):
    req = urllib.request.Request(f"http://127.0.0.1:{CONTROL}{path}", method="POST", data=b"")
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.load(r)


def states():
    return {s["id"]: s for s in get("/status")["services"]}


def until(cond, timeout=30, step=0.5):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if cond():
                return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(step)
    return False


@unittest.skipUnless(os.environ.get("YMIR_LIVE") == "1" and sys.platform == "win32", "set YMIR_LIVE=1")
class LiveTest(unittest.TestCase):

    def test_the_supervisor_from_start_to_ctrl_c(self):
        import winpty
        ports = winproc.listening_ports()
        self.assertNotIn(CONTROL, ports, "the test's control port is taken")
        self.assertNotIn(WEB, ports, "the test's web port is taken")

        d = tempfile.mkdtemp(prefix="ymir-live-")
        for name, code in (("steady", STEADY), ("crasher", CRASHER), ("stubborn", STUBBORN), ("leaver", LEAVER)):
            with open(os.path.join(d, f"{name}.py"), "w") as fh:
                fh.write(code)
        grandchild_file = os.path.join(d, "grandchild.pid")
        left_file = os.path.join(d, "left.pid")
        services = [
            {"id": "steady", "argv": ["{python}", "steady.py"], "cwd": d},
            {"id": "crasher", "argv": ["{python}", "crasher.py"], "cwd": d, "max_restarts_per_hour": 1},
            {"id": "web", "argv": ["{python}", "-m", "http.server", str(WEB), "--bind", "127.0.0.1"], "cwd": d,
             "port": WEB},
            {"id": "stubborn", "argv": ["{python}", "stubborn.py"], "cwd": d, "stop_grace_s": 3,
             "env": {"GRANDCHILD_FILE": grandchild_file}},
            {"id": "leaver", "argv": ["{python}", "leaver.py"], "cwd": d, "max_restarts_per_hour": 0,
             "env": {"LEFT_FILE": left_file}},
            {"id": "later", "enabled": False, "argv": []},
        ]
        reg_path = os.path.join(d, "services.json")
        with open(reg_path, "w") as fh:
            json.dump({"control_port": CONTROL, "services": services}, fh)

        ymir = winpty.PtyProcess.spawn([sys.executable, os.path.join(REPO, "ymir.py"), "--registry", reg_path,
                                        "run", "--logs", os.path.join(d, "logs")], cwd=REPO, env=dict(os.environ), dimensions=(50, 200),
                                       backend=winpty.Backend.WinPTY)
        # As under MTM: Ymir inside a kill-on-close job of its own, so each
        # service's job is nested in it.
        outer = winproc.create_kill_on_close_job()
        self.assertTrue(winproc.assign_to_job(outer, ymir.pid))
        try:
            self.assertTrue(until(lambda: states()["web"]["state"] == "running"), "web never ran")

            # A service that exits on its own and leaves a child: the child goes with it.
            self.assertTrue(until(lambda: states()["leaver"]["state"] == "failed", timeout=15), states()["leaver"])
            with open(left_file) as fh:
                left = [int(x) for x in fh.read().split()]
            self.assertTrue(left)
            self.assertTrue(until(lambda: not any(winproc.process_alive(x) for x in left), timeout=5),
                            "a child left behind outlived its service")
            st = states()
            self.assertEqual(st["steady"]["state"], "running")
            self.assertEqual(st["stubborn"]["state"], "running")
            self.assertEqual(st["later"]["state"], "disabled")
            pids = {k: v["pid"] for k, v in st.items() if v["pid"]}

            # The crasher: restarted once after 5 s, then failed (cap 1).
            self.assertTrue(until(lambda: states()["crasher"]["state"] == "failed", timeout=20),
                            states()["crasher"])
            self.assertEqual(states()["crasher"]["restartsLastHour"], 2)

            # A second Ymir is refused.
            import subprocess
            second = subprocess.run([sys.executable, os.path.join(REPO, "ymir.py"), "--registry", reg_path, "run",
                                     "--logs", os.path.join(d, "logs2")],
                                    capture_output=True, text=True, timeout=30)
            self.assertNotEqual(second.returncode, 0)
            self.assertIn("already running", second.stderr)

            # Restart one: a new PID, the others untouched.
            post("/restart/steady")
            self.assertTrue(until(lambda: states()["steady"]["pid"] not in (None, pids["steady"])
                                  and states()["steady"]["state"] == "running"))
            self.assertEqual(states()["web"]["pid"], pids["web"])
            self.assertFalse(winproc.process_alive(pids["steady"]))

            # Stop one by hand: it stays stopped.
            post("/stop/web")
            self.assertTrue(until(lambda: states()["web"]["state"] == "stopped"))
            time.sleep(3)
            self.assertEqual(states()["web"]["state"], "stopped")
            self.assertNotIn(WEB, winproc.listening_ports())
            post("/start/web")
            self.assertTrue(until(lambda: states()["web"]["state"] == "running"))

            logs = get("/logs/steady?lines=5")["lines"]
            self.assertTrue(any("tick" in ln for ln in logs), logs)
            self.assertFalse(any("\x1b" in ln for ln in logs))

            # Ctrl+C, as MTM's Stop sends it.
            with open(grandchild_file) as fh:
                grandchild = int(fh.read())
            final = {k: v["pid"] for k, v in states().items() if v["pid"]}
            self.assertTrue(winproc.process_alive(grandchild))
            ymir.sendintr()
            self.assertTrue(until(lambda: not ymir.isalive(), timeout=30), "Ymir did not stop")
            for sid, pid in final.items():
                self.assertFalse(winproc.process_alive(pid), f"{sid} (PID {pid}) outlived Ymir")
            self.assertTrue(until(lambda: not winproc.process_alive(grandchild), timeout=5),
                            "the stubborn one's child outlived it")
            ports = winproc.listening_ports()
            self.assertNotIn(WEB, ports)
            self.assertNotIn(CONTROL, ports)
            for name in os.listdir(os.path.join(d, "logs")):
                with open(os.path.join(d, "logs", name), encoding="utf-8") as fh:
                    self.assertNotIn("no job object", fh.read(), name)
        finally:
            if ymir.isalive():
                ymir.terminate(force=True)
            winproc.close_handle(outer)

    def test_mtm_ending_its_job_takes_everything(self):
        """MTM's force stop: the job Ymir runs in is ended, no Ctrl+C."""
        import winpty
        self.assertNotIn(CONTROL, winproc.listening_ports())
        d = tempfile.mkdtemp(prefix="ymir-live-")
        with open(os.path.join(d, "stubborn.py"), "w") as fh:
            fh.write(STUBBORN)
        grandchild_file = os.path.join(d, "grandchild.pid")
        reg_path = os.path.join(d, "services.json")
        with open(reg_path, "w") as fh:
            json.dump({"control_port": CONTROL, "services": [
                {"id": "stubborn", "argv": ["{python}", "stubborn.py"], "cwd": d,
                 "env": {"GRANDCHILD_FILE": grandchild_file}}]}, fh)
        ymir = winpty.PtyProcess.spawn([sys.executable, os.path.join(REPO, "ymir.py"), "--registry", reg_path,
                                        "run", "--logs", os.path.join(d, "logs")], cwd=REPO, env=dict(os.environ),
                                       dimensions=(50, 200), backend=winpty.Backend.WinPTY)
        outer = winproc.create_kill_on_close_job()
        self.assertTrue(winproc.assign_to_job(outer, ymir.pid))
        try:
            self.assertTrue(until(lambda: states()["stubborn"]["state"] == "running"))
            self.assertTrue(until(lambda: os.path.exists(grandchild_file)))
            with open(grandchild_file) as fh:
                grandchild = int(fh.read())
            child = states()["stubborn"]["pid"]
            winproc.terminate_job(outer)
            alive = lambda: [x for x in (ymir.pid, child, grandchild) if winproc.process_alive(x)]  # noqa: E731
            self.assertTrue(until(lambda: not alive(), timeout=10), f"outlived MTM's job: {alive()}")
        finally:
            winproc.terminate_job(outer)
            winproc.close_handle(outer)
