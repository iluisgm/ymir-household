#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Ymir: runs and controls everything in ymir.services.json.

    python ymir.py run                  the supervisor (MicroTerminal Manager runs this)
    python ymir.py status               what each service is doing
    python ymir.py start   <id>         start one (also after it failed)
    python ymir.py stop    <id>         stop one; it stays stopped until start or a Ymir restart
    python ymir.py restart <id>         stop and start one (Erwin re-reads his rules this way)
    python ymir.py reload               read the list again; starts only NEW enabled entries, touches no running one
    python ymir.py factory <id> --to <user id>  make a new agent's bot (the kit's job; Ymir's own session steps aside)
    python ymir.py logs    <id> [-n N]  its last lines (`ymir` for Ymir's own)
    python ymir.py check                read-only: would each service start right now?

`--registry PATH` reads another list (the tests use one of stand-ins).
Every command but `run` and `check` asks the running supervisor, on
127.0.0.1 only. Windows only: services run in WinPTY terminals.
"""

import argparse
import json
import os
import shutil
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "SRC"))
from ymir import registry as reg  # noqa: E402

for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def ask(registry, method, path):
    url = f"http://127.0.0.1:{registry.control_port}{path}"
    req = urllib.request.Request(url, method=method, data=b"" if method == "POST" else None)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            body = json.load(e)
        except ValueError:
            body = {"error": str(e)}
        sys.exit(f"Ymir said no: {body.get('error')}")
    except (urllib.error.URLError, OSError):
        sys.exit(f"Ymir is not running (nothing on 127.0.0.1:{registry.control_port}).")


def show_status(st):
    y = st["ymir"]
    print(f"Ymir  PID {y['pid']}, since {y['since']}" + ("  (stopping)" if y.get("stopping") else ""))
    for s in st["services"]:
        extra = []
        if s["pid"]:
            extra.append(f"PID {s['pid']}")
        if s["since"]:
            extra.append(f"since {s['since'][11:16]}")
        if s["restartsLastHour"]:
            extra.append(f"{s['restartsLastHour']} restart(s) this hour")
        if s.get("retryIn") is not None:
            extra.append(f"next try in {s['retryIn']}s")
        print(f"  {s['id']:<16} {s['state']:<9} {', '.join(extra)}")
        if s["note"] and s["state"] not in ("running", "starting", "disabled"):
            print(f"  {'':<16} {s['note']}")


def show_reload(r):
    print("started: " + (", ".join(r["started"]) or "nothing new"))
    if r["added_disabled"]:
        print("added, disabled: " + ", ".join(r["added_disabled"]))
    for n in r["needs_restart"]:
        print(f"needs a restart of Ymir: {n['id']} ({n['why']}); it was left running as it is")


def check(registry):
    """What `run` would find, without starting anything."""
    sys.path.insert(0, os.path.join(ROOT, "SRC"))
    from ymir import winproc
    procs, ports = winproc.processes(), winproc.listening_ports()
    bad = 0
    owner = ports.get(registry.control_port)
    print(f"control port {registry.control_port}: " + (f"held by PID {owner} (a Ymir already running?)"
                                                       if owner else "free"))
    bad += bool(owner)
    for s in registry.services:
        if not s.enabled:
            print(f"  {s.id:<16} disabled")
            continue
        problems = []
        exe = s.argv[0]
        if not (os.path.isfile(exe) or shutil.which(exe)):
            problems.append(f"not found: {exe}")
        if not os.path.isdir(s.cwd):
            problems.append(f"folder not found: {s.cwd}")
        if s.port and ports.get(s.port):
            problems.append(f"port {s.port} is held by PID {ports[s.port]}")
        bots = winproc.bot_pids(registry.bot_folders(), procs)
        for p in winproc.find_conflicts(s.conflicts, procs, mine=[os.getpid()], bots=bots):
            problems.append("already running: " + winproc.describe(p))
        print(f"  {s.id:<16} {'ok' if not problems else 'would wait'}")
        for p in problems:
            print(f"  {'':<16} {p}")
        bad += bool(problems)
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ymir", description=__doc__.split("\n\n")[0])
    ap.add_argument("--registry", default=reg.REGISTRY, help="the services list (default: ymir.services.json)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run").add_argument("--logs", default=os.path.join(ROOT, "logs"),
                                       help="where the logs go (default: logs/ in the repo)")
    sub.add_parser("status")
    sub.add_parser("check")
    sub.add_parser("reload")
    fc = sub.add_parser("factory")
    fc.add_argument("id")
    fc.add_argument("--to", type=int, required=True, help="the Telegram user id who will tap the button")
    for name in ("start", "stop", "restart"):
        sub.add_parser(name).add_argument("id")
    lg = sub.add_parser("logs")
    lg.add_argument("id")
    lg.add_argument("-n", type=int, default=40)
    a = ap.parse_args(argv)

    try:
        registry = reg.load(a.registry)
    except (reg.RegistryError, OSError) as e:
        sys.exit(f"Can't read the services list: {e}")

    if a.cmd == "run":
        from ymir.supervisor import Supervisor
        try:
            Supervisor(registry, a.logs).run()
        except OSError as e:
            sys.exit(f"Ymir is already running, or port {registry.control_port} is taken: {e}")
    elif a.cmd == "check":
        sys.exit(1 if check(registry) else 0)
    elif a.cmd == "status":
        show_status(ask(registry, "GET", "/status"))
    elif a.cmd == "reload":
        show_reload(ask(registry, "POST", "/reload"))
    elif a.cmd == "factory":
        print(ask(registry, "POST", f"/factory/{a.id}?to={a.to}")["ok"])
    elif a.cmd == "logs":
        for ln in ask(registry, "GET", f"/logs/{a.id}?lines={a.n}")["lines"]:
            print(ln)
    else:
        print(ask(registry, "POST", f"/{a.cmd}/{a.id}")["ok"])


if __name__ == "__main__":
    main()
