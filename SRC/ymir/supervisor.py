# -*- coding: utf-8 -*-
"""
Ymir's supervisor: the one service in MicroTerminal Manager that starts,
watches and stops everything in ymir.services.json.

Each service runs in its own pseudo-terminal, as MTM gave it one: Erwin's
claude.exe needs a terminal. The rules are MTM's, measured on this PC
(mtm/runner.py):

  * the WinPTY backend, never ConPTY: ConPTY swallows Ctrl+C;
  * read() blocks, so each child has a reader thread of its own;
  * the child gets the whole environment plus its own changes;
  * each child goes in a kill-on-close job right after the spawn, so a stop
    or a crash takes its whole tree along (Erwin's bun poller included).

What it adds:

  * a service that exits on its own is started again after 5, 15, 30, 60,
    then 120 seconds, up to max_restarts_per_hour; past that it is *failed*
    and waits for `ymir start`;
  * a service never starts beside a copy of itself: its `conflicts` are
    checked against the running processes first (two Erwins fight over the
    bot), and so is its port. A blocked service looks again every 30 seconds;
  * a control API on 127.0.0.1 only (status, start, stop, restart, reload,
    factory, logs), which `python ymir.py ...` talks to. `reload` reads the services
    list again and starts only the entries that are new: it never stops or
    restarts a running service. `factory` makes a new agent's bot: it stops
    ymir-agent, runs botfactory.py and starts her again, whatever happened.
    Binding the port is also the guard against a second Ymir;
  * one log per service in logs/, ANSI stripped, rotated at 5 MB.

Ctrl+C (MTM's Stop) stops the services in reverse order: Ctrl+C to each,
then the job kill after its stop_grace_s.
"""

import collections
import datetime as dt
import json
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import botfactory
from . import kit
from . import registry as reg
from . import winproc

# States, in the words `ymir status` shows.
DISABLED = "disabled"
STOPPED = "stopped"          # stopped by hand, or not started yet
STARTING = "starting"        # spawned; its port is not listening yet
RUNNING = "running"
STOPPING = "stopping"
WAITING = "waiting"          # exited on its own; started again at next_try
BLOCKED = "blocked"          # a conflict or its port is held; looked at again at next_try
FAILED = "failed"            # too many restarts, or it cannot start at all

BACKOFF_S = (5, 15, 30, 60, 120)
BLOCKED_RETRY_S = 30
SECOND_INTR_S = 1.5          # for ctrl_c_twice (claude.exe); the others get one, as under MTM
MAX_LOG_BYTES = 5 * 1024 * 1024
LOG_TAIL_MAX = 500
FACTORY_AGENT = "ymir-agent"     # the service whose Telegram plugin polls Ymir's bot, so it steps aside
FACTORY_TIMEOUT_S = 12 * 60      # botfactory waits 10 minutes for the tap
FACTORY_POLL_S = 0.5
FACTORY_BOT = re.compile(r"^@(\w+) (\d+)$", re.MULTILINE)

ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]")


def backoff(restarts):
    """Seconds before the next start, after `restarts` in the last hour."""
    return BACKOFF_S[min(restarts, len(BACKOFF_S) - 1)]


def clean_lines(buffer, chunk):
    """(complete lines, rest) from terminal output: ANSI stripped, and a
    line redrawn in place with \\r keeps only its last version."""
    text = buffer + ANSI_RE.sub("", chunk)
    parts = re.split(r"\r?\n", text)
    rest = parts.pop()
    lines = [p.rsplit("\r", 1)[-1].rstrip() for p in parts]
    return [ln for ln in lines if ln], rest


class Log:
    """One append-only log file, rotated to .1 at MAX_LOG_BYTES."""

    def __init__(self, path):
        self.path, self.lock = path, threading.Lock()
        os.makedirs(os.path.dirname(path), exist_ok=True)

    def write(self, line):
        stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.lock:
            try:
                if os.path.exists(self.path) and os.path.getsize(self.path) > MAX_LOG_BYTES:
                    os.replace(self.path, self.path + ".1")
                with open(self.path, "a", encoding="utf-8", errors="replace") as fh:
                    fh.write(f"{stamp} {line}\n")
            except OSError:
                pass

    def tail(self, n):
        try:
            with open(self.path, encoding="utf-8", errors="replace") as fh:
                return list(collections.deque(fh, maxlen=n))
        except OSError:
            return []


class Reader(threading.Thread):
    """Blocking reads of one child's terminal, into its log."""

    def __init__(self, pty, log):
        super().__init__(daemon=True, name="ymir-reader")
        self.pty, self.log = pty, log

    def run(self):
        rest = ""
        try:
            while True:
                chunk = self.pty.read()
                if not chunk:
                    if not self.pty.isalive():
                        break
                    continue
                lines, rest = clean_lines(rest, chunk)
                for ln in lines:
                    self.log.write(ln)
        except Exception:  # noqa: BLE001 -- EOF/WinptyError when the child exits
            pass
        if rest.strip():
            self.log.write(rest.strip())


class Child:
    """One service: its process, its state and its restarts. Driven by the
    supervisor's loop (tick), never by its own threads."""

    def __init__(self, svc, log_dir, say, spawn=None):
        self.svc, self.say = svc, say
        self.log = Log(os.path.join(log_dir, f"{svc.id}.log"))
        self.spawn = spawn or self._spawn
        self.state = STOPPED if svc.enabled else DISABLED
        self.wanted = False
        self.pty = self.job = None
        self.pid = None
        self.started_at = None           # wall clock, for status
        self.next_try = None             # monotonic
        self.stop_deadline = self.stop_sent = None
        self.second_intr = False
        self.restart_after_stop = False
        self.exits = collections.deque()  # monotonic times of exits on its own
        self.last_exit = None
        self.note = svc.note if not svc.enabled else ""

    # ---------------------------------------------------------------- status

    def restarts_last_hour(self, now):
        while self.exits and now - self.exits[0] > 3600:
            self.exits.popleft()
        return len(self.exits)

    def status(self, now):
        return {"id": self.svc.id, "name": self.svc.name, "state": self.state, "pid": self.pid,
                "port": self.svc.port,
                "since": self.started_at and dt.datetime.fromtimestamp(self.started_at).isoformat(timespec="seconds"),
                "restartsLastHour": self.restarts_last_hour(now), "lastExit": self.last_exit,
                "retryIn": max(0, round(self.next_try - now)) if self.next_try and self.state in (WAITING, BLOCKED)
                else None,
                "note": self.note}

    def _set(self, state, note=None):
        if note is not None:
            self.note = note
        if state != self.state or note:
            self.state = state
            self.say(f"{self.svc.id}: {state}" + (f" -- {note}" if note else ""))
            self.log.write(f"[ymir] {state}" + (f" -- {note}" if note else ""))

    def alive(self):
        if self.pty is not None:
            try:
                return self.pty.isalive()
            except Exception:  # noqa: BLE001
                return winproc.process_alive(self.pid)
        return False

    # ---------------------------------------------------------------- actions

    def start(self, now, world):
        """Start it if nothing stands in the way. `world` answers
        conflicts(svc) and port_owner(port)."""
        if not self.svc.enabled:
            return
        self.wanted = True
        if self.alive():
            return
        exe = self.svc.argv[0]
        if not (os.path.isfile(exe) or shutil.which(exe)):
            self._set(FAILED, f"not found: {exe}")
            return
        if not os.path.isdir(self.svc.cwd):
            self._set(FAILED, f"folder not found: {self.svc.cwd}")
            return
        clash = world.conflicts(self.svc)
        if clash:
            self.next_try = now + BLOCKED_RETRY_S
            self._set(BLOCKED, "already running elsewhere: " + "; ".join(winproc.describe(p) for p in clash[:2]))
            return
        owner = world.port_owner(self.svc.port)
        if owner:
            self.next_try = now + BLOCKED_RETRY_S
            self._set(BLOCKED, f"port {self.svc.port} is held by PID {owner}")
            return
        self.log.write(f"[ymir] starting: {' '.join(self.svc.argv)}  (cwd {self.svc.cwd})")
        try:
            self.pty, self.job = self.spawn(self.svc, self.log)
        except Exception as e:  # noqa: BLE001
            self.pty = self.job = None
            self._exited(now, f"could not start: {type(e).__name__}: {e}")
            return
        self.pid = self.pty.pid
        self.started_at = time.time()
        self.next_try = None
        self._set(STARTING if self.svc.port else RUNNING, f"PID {self.pid}")

    @staticmethod
    def _spawn(svc, log):
        import winpty
        pty = winpty.PtyProcess.spawn(list(svc.argv), cwd=svc.cwd, env=svc.full_env(), dimensions=(50, 200),
                                      backend=winpty.Backend.WinPTY)
        job = winproc.create_kill_on_close_job()     # at once: anything spawned in the gap escapes it
        if not winproc.assign_to_job(job, pty.pid):
            winproc.close_handle(job)
            job = None
            log.write("[ymir] no job object; a stop falls back to taskkill /T")
        Reader(pty, log).start()
        return pty, job

    def stop(self, now, restart=False):
        self.wanted = restart
        self.restart_after_stop = restart
        if self.state in (WAITING, BLOCKED, FAILED):
            self.next_try = None
            if not restart:
                self._set(STOPPED, "")
        if not self.alive():
            if restart:
                self.exits.clear()
            return
        self._set(STOPPING, "")
        self._intr()
        self.stop_sent, self.second_intr = now, False
        self.stop_deadline = now + self.svc.stop_grace_s

    def _intr(self):
        try:
            self.pty.sendintr()
        except Exception:  # noqa: BLE001
            pass

    def kill(self):
        killed = winproc.terminate_job(self.job) if self.job else False
        if not killed and self.pid:
            winproc.taskkill_tree(self.pid)

    def _release(self):
        """Close the job (its kill-on-close takes any leftover, a bun poller
        included) and forget the process."""
        if self.job is not None:
            winproc.terminate_job(self.job)
            winproc.close_handle(self.job)
        code = None
        try:
            code = self.pty.exitstatus if self.pty is not None else None
        except Exception:  # noqa: BLE001
            pass
        self.pty = self.job = None
        self.pid = None
        self.started_at = None
        return code

    def _exited(self, now, why):
        """It ended without being asked to: start it again later, or give up."""
        self.exits.append(now)
        self.last_exit = why
        n = self.restarts_last_hour(now)
        if n > self.svc.max_restarts_per_hour:
            self.next_try = None
            self._set(FAILED, f"{why}; {n} exits in the last hour, not restarting. `ymir start {self.svc.id}`")
        else:
            wait = backoff(n - 1)
            self.next_try = now + wait
            self._set(WAITING, f"{why}; starting again in {wait}s")

    # ---------------------------------------------------------------- tick

    def tick(self, now, world):
        st = self.state
        if st in (STARTING, RUNNING):
            if not self.alive():
                code = self._release()
                self._exited(now, f"exited (code {code})")
            elif st == STARTING and world.port_owner(self.svc.port):
                self._set(RUNNING, f"PID {self.pid}, port {self.svc.port}")
        elif st == STOPPING:
            if not self.alive():
                self._release()
                self.stop_deadline = None
                if self.restart_after_stop:
                    self.restart_after_stop = False
                    self.exits.clear()
                    self._set(STOPPED, "")
                    self.start(now, world)
                else:
                    self._set(STOPPED, "")
            elif self.svc.ctrl_c_twice and not self.second_intr and now - self.stop_sent >= SECOND_INTR_S:
                self.second_intr = True
                self._intr()
            elif self.stop_deadline and now >= self.stop_deadline:
                self.log.write("[ymir] did not stop in time; ending its process tree")
                self.kill()
                self.stop_deadline = None
        elif st in (WAITING, BLOCKED) and self.wanted and self.next_try and now >= self.next_try:
            self.start(now, world)


class World:
    """What the children ask about the rest of the machine, read once per
    tick at most."""

    def __init__(self, supervisor):
        self.sup = supervisor
        self._procs = self._ports = None

    def refresh(self):
        self._procs = self._ports = None

    def procs(self):
        if self._procs is None:
            self._procs = winproc.processes()
        return self._procs

    def conflicts(self, svc):
        if not svc.conflicts:
            return []
        mine = [c.pid for c in self.sup.children if c.pid]
        # Which bot each poller belongs to: a conflict that names a bot only counts that bot's.
        bots = winproc.bot_pids(reg.bot_folders([c.svc for c in self.sup.children]), self.procs())
        return winproc.find_conflicts(svc.conflicts, self.procs(), mine=mine + [os.getpid()], bots=bots)

    def port_owner(self, port):
        if not port:
            return None
        if self._ports is None:
            self._ports = winproc.listening_ports()
        return self._ports.get(port)


class Supervisor:

    def __init__(self, registry, log_dir, spawn=None, world=None, loader=None, kit_dir=None, factory_run=None):
        self.registry = registry
        self.log_dir, self.spawn = log_dir, spawn
        self.loader = loader or (lambda: reg.load(registry.path))
        self.ylog = Log(os.path.join(log_dir, "ymir.log"))
        self.children = [Child(s, log_dir, self.say, spawn) for s in registry.services]
        self.world = world or World(self)
        self.commands = queue.Queue()
        self.lock = threading.Lock()
        self.snapshot = []
        self.started = time.time()
        self.stopping = False
        self.kit_dir = kit_dir
        self.factory_run = factory_run or run_factory_process
        self.factory_timeout_s, self.factory_poll_s = FACTORY_TIMEOUT_S, FACTORY_POLL_S
        self.factory_id = None           # the agent whose bot is being made; one job at a time
        self.factory_lock = threading.Lock()
        self.factory_thread = None

    def say(self, line):
        stamp = dt.datetime.now().strftime("%H:%M:%S")
        print(f"{stamp} {line}", flush=True)
        self.ylog.write(line)

    def child(self, sid):
        return next((c for c in self.children if c.svc.id == sid), None)

    # ---------------------------------------------------------------- loop

    def start_all(self):
        now = time.monotonic()
        self.world.refresh()
        for c in self.children:
            if c.svc.enabled:
                c.start(now, self.world)
                self.world.refresh()

    def step(self):
        now = time.monotonic()
        self.world.refresh()
        while True:
            try:
                action, sid = self.commands.get_nowait()
            except queue.Empty:
                break
            if action == "reload":                 # sid is the Reload the control API waits on
                sid.run(self, now)
                self.world.refresh()
                continue
            c = self.child(sid)
            if action == "start":
                c.exits.clear()
                c.start(now, self.world)
            elif action == "stop":
                c.stop(now)
            elif action == "restart":
                if c.alive():
                    c.stop(now, restart=True)
                else:
                    c.exits.clear()
                    c.start(now, self.world)
            self.world.refresh()
        for c in self.children:
            c.tick(now, self.world)
        self._publish(now)

    def reload(self, now):
        """Read the services list again. A service that is new is added, and
        started if it is enabled. So is one that was disabled and has no
        process (the kit's `enable`): its entry is taken as it is now. A
        running one is never touched: one whose entry changed or was removed
        is only reported, and waits for a restart of Ymir. Returns what it
        did, for the control API."""
        new = self.loader()
        known = {c.svc.id: c.svc for c in self.children}
        added = [s for s in new.services if s.id not in known]
        idle = {c.svc.id for c in self.children if c.state == DISABLED and c.pid is None}
        renewed = [s for s in new.services if s.id in idle and s != known[s.id]]
        for s in renewed:
            self.children = [c for c in self.children if c.svc.id != s.id]
        added += renewed
        changed = [s.id for s in new.services if s.id in known and s.id not in idle and s != known[s.id]]
        removed = [sid for sid in known if new.get(sid) is None]
        needs_restart = [{"id": i, "why": "changed"} for i in changed] + [{"id": i, "why": "removed"} for i in removed]
        if new.control_port != self.registry.control_port:
            needs_restart.append({"id": "control_port", "why": "changed"})
        started = []
        for s in added:
            child = Child(s, self.log_dir, self.say, self.spawn)
            self.children.append(child)
            if s.enabled:
                child.start(now, self.world)
                started.append(s.id)
            self.world.refresh()
        self._publish(now)
        self.say(f"Ymir: reloaded -- started {started or 'nothing'}"
                 + (f"; needs a restart of Ymir: {[n['id'] for n in needs_restart]}" if needs_restart else ""))
        return {"started": started, "added_disabled": [s.id for s in added if not s.enabled],
                "needs_restart": needs_restart}

    # ---------------------------------------------------------------- bot factory

    def start_factory(self, agent_id, user_id):
        """Make a new agent's bot, in a thread of its own so the loop never waits
        on the minutes it takes. Returns (HTTP code, body)."""
        if self.stopping:
            return 409, {"error": "Ymir is stopping"}
        directory = self.kit_dir or kit.kit_dir()
        try:
            doc = kit.load_doc(directory, agent_id)
        except kit.KitError as e:
            return 409, {"error": str(e)}
        spec, state = doc.get("spec", {}), doc["state"]
        if not spec.get("bot_name"):
            return 409, {"error": f"the kit file for {agent_id} has no bot names"}
        if state.get("bot"):
            return 409, {"error": f"{agent_id} already has its bot"}
        if self.child(FACTORY_AGENT) is None:
            return 409, {"error": f"there is no {FACTORY_AGENT} service to step aside"}
        with self.factory_lock:
            if self.factory_id:
                return 409, {"error": f"a factory job for {self.factory_id} is already running"}
            self.factory_id = agent_id
        try:
            state["factory"] = {"running": True, "since": kit.now_iso()}
            kit.save_doc(directory, agent_id, doc)
        except OSError as e:
            self.factory_id = None
            return 409, {"error": f"cannot write the kit file: {e}"}
        self.say(f"factory {agent_id}: starting; {FACTORY_AGENT} steps aside")
        self.factory_thread = threading.Thread(target=self._factory, args=(agent_id, user_id, directory, spec),
                                               daemon=True, name="ymir-factory")
        self.factory_thread.start()
        return 202, {"ok": f"factory {agent_id}: asked"}

    def _agent_state(self):
        return next((s["state"] for s in self.status()["services"] if s["id"] == FACTORY_AGENT), None)

    def _factory(self, agent_id, user_id, directory, spec):
        """Stop ymir-agent, run botfactory, and ALWAYS start ymir-agent again."""
        result = {"running": False, "at": kit.now_iso()}
        try:
            child = self.child(FACTORY_AGENT)
            self.commands.put(("stop", FACTORY_AGENT))
            limit = time.monotonic() + child.svc.stop_grace_s + 30
            while self._agent_state() not in (STOPPED, DISABLED, FAILED):
                if time.monotonic() > limit:
                    raise RuntimeError(f"{FACTORY_AGENT} did not stop")
                time.sleep(self.factory_poll_s)
            argv = [sys.executable, os.path.join(reg.REPO, "SRC", "ymir", "botfactory.py"), "create", agent_id,
                    "--to", str(user_id), "--name", spec["bot_name"]]
            if spec.get("bot_username"):
                argv += ["--username", spec["bot_username"]]
            code, out, err = self.factory_run(argv, self.factory_timeout_s)
            found = FACTORY_BOT.search(out or "")
            if code != 0 or not found:
                raise RuntimeError(((err or out or "").strip().splitlines() or [f"exit code {code}"])[-1])
            result.update(ok=True, username=found.group(1), id=int(found.group(2)))
        except subprocess.TimeoutExpired:
            result.update(ok=False, error=f"the bot was not made within {self.factory_timeout_s // 60} minutes")
        except Exception as e:  # noqa: BLE001 -- whatever happens, she must come back
            result.update(ok=False, error=botfactory.scrub(e)[:300])
        finally:
            self.commands.put(("start", FACTORY_AGENT))
            try:
                doc = kit.load_doc(directory, agent_id)
                doc["state"]["factory"] = {k: v for k, v in result.items() if k not in ("username", "id")}
                if result.get("ok"):
                    doc["state"]["bot"] = {"username": result["username"], "id": result["id"]}
                kit.save_doc(directory, agent_id, doc)
            except (kit.KitError, OSError) as e:
                self.say(f"factory {agent_id}: could not write the kit file: {botfactory.scrub(e)}")
            outcome = (f"ok @{result['username']} ({result['id']})" if result.get("ok")
                       else f"failed -- {result.get('error')}")
            self.say(f"factory {agent_id}: {outcome}; {FACTORY_AGENT} started again")
            self.factory_id = None

    def _publish(self, now):
        snap = [c.status(now) for c in self.children]
        with self.lock:
            self.snapshot = snap

    def status(self):
        with self.lock:
            services = list(self.snapshot)
        return {"ymir": {"pid": os.getpid(), "since": dt.datetime.fromtimestamp(self.started).isoformat(
                    timespec="seconds"), "registry": self.registry.path, "stopping": self.stopping},
                "services": services}

    def shutdown(self, max_wait=None):
        """Stop every service, last first, and wait for them."""
        self.stopping = True
        self.say("Ymir: stopping every service")
        now = time.monotonic()
        for c in reversed(self.children):
            c.stop(now)
        limit = now + (max_wait or max([c.svc.stop_grace_s for c in self.children] + [1]) + 10)
        while time.monotonic() < limit and any(c.alive() for c in self.children):
            for c in self.children:
                c.tick(time.monotonic(), self.world)
            time.sleep(0.25)
        for c in self.children:
            if c.alive():
                c.kill()
            c.tick(time.monotonic(), self.world)
            if c.pty is not None or c.job is not None:
                c._release()
        self._publish(time.monotonic())
        self.say("Ymir: stopped")

    def run(self, ready=None):
        server = ControlServer(self)       # raises OSError if another Ymir holds the port
        threading.Thread(target=server.serve_forever, daemon=True, name="ymir-control").start()
        self.say(f"Ymir: {len(self.registry.enabled())} services from {self.registry.path}; "
                 f"control on 127.0.0.1:{self.registry.control_port}")
        try:
            self.start_all()
            self._publish(time.monotonic())
            if ready:
                ready()
            while True:
                self.step()
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            signal.signal(signal.SIGINT, signal.SIG_IGN)   # a second Ctrl+C must not cut the stop short
            try:
                self.shutdown()
            finally:
                server.shutdown()
                server.server_close()


def run_factory_process(argv, timeout):
    """botfactory as a plain subprocess: (exit code, stdout, stderr). A timeout kills it and raises
    subprocess.TimeoutExpired."""
    p = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                       stdin=subprocess.DEVNULL, cwd=reg.REPO, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    return p.returncode, p.stdout, p.stderr


# ------------------------------------------------------------------ control API


class Reload:
    """A reload asked of the control API, run by the supervisor's loop (it
    owns the children) while the request waits for the answer."""

    def __init__(self):
        self.done = threading.Event()
        self.result = self.error = None

    def run(self, sup, now):
        try:
            self.result = sup.reload(now)
        except (reg.RegistryError, OSError) as e:
            self.error = f"cannot read the services list: {e}"
        self.done.set()


class ControlServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, supervisor):
        self.sup = supervisor
        super().__init__(("127.0.0.1", supervisor.registry.control_port), ControlHandler)


class ControlHandler(BaseHTTPRequestHandler):
    """GET /status, GET /logs/<id>?lines=N, POST /start|stop|restart/<id>,
    POST /reload, POST /factory/<id>?to=<telegram user id> (202 at once).
    127.0.0.1 only, and only for a Host header naming it (a web page cannot
    reach it through a rebound domain)."""

    def log_message(self, *args):
        pass

    def _send(self, code, body):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _local(self):
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        if host not in ("127.0.0.1", "localhost", "::1"):
            self._send(403, {"error": "local requests only"})
            return False
        return True

    def do_GET(self):
        if not self._local():
            return
        sup = self.server.sup
        url = urllib.parse.urlparse(self.path)
        parts = [p for p in url.path.split("/") if p]
        if parts == ["status"]:
            self._send(200, sup.status())
        elif len(parts) == 2 and parts[0] == "logs":
            c = sup.child(parts[1]) if parts[1] != "ymir" else None
            log = c.log if c else (sup.ylog if parts[1] == "ymir" else None)
            if log is None:
                self._send(404, {"error": f"no service {parts[1]!r}"})
                return
            q = urllib.parse.parse_qs(url.query)
            try:
                n = max(1, min(LOG_TAIL_MAX, int(q.get("lines", ["40"])[0])))
            except ValueError:
                n = 40
            self._send(200, {"id": parts[1], "lines": [ln.rstrip("\n") for ln in log.tail(n)]})
        else:
            self._send(404, {"error": "unknown path"})

    def do_POST(self):
        if not self._local():
            return
        sup = self.server.sup
        url = urllib.parse.urlparse(self.path)
        parts = [p for p in url.path.split("/") if p]
        if len(parts) == 2 and parts[0] == "factory":
            to = urllib.parse.parse_qs(url.query).get("to", [""])[0]
            if not to.isdigit():
                self._send(409, {"error": "factory needs ?to=<the Telegram user id who taps the button>"})
            else:
                self._send(*sup.start_factory(parts[1], int(to)))
            return
        if parts == ["reload"]:
            if sup.stopping:
                self._send(409, {"error": "Ymir is stopping"})
                return
            job = Reload()
            sup.commands.put(("reload", job))
            if not job.done.wait(15):
                self._send(504, {"error": "Ymir did not answer the reload in time"})
            elif job.error:
                self._send(409, {"error": job.error})
            else:
                self._send(200, job.result)
            return
        if len(parts) != 2 or parts[0] not in ("start", "stop", "restart"):
            self._send(404, {"error": "unknown path"})
            return
        c = sup.child(parts[1])
        if c is None:
            self._send(404, {"error": f"no service {parts[1]!r}"})
        elif not c.svc.enabled:
            self._send(409, {"error": f"{parts[1]} is disabled in ymir.services.json"})
        elif sup.stopping:
            self._send(409, {"error": "Ymir is stopping"})
        else:
            sup.commands.put((parts[0], parts[1]))
            self._send(202, {"ok": f"{parts[0]} {parts[1]}: asked"})
