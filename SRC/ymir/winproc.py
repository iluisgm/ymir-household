# -*- coding: utf-8 -*-
"""
Windows process primitives for Ymir's supervisor: job objects, liveness,
listening ports, and the running processes' command lines.

The job, liveness and port code is MicroTerminal Manager's (mtm/winproc.py),
whose rules were measured, not assumed:

  * a kill-on-close job is assigned right after the spawn, so nothing the
    child starts (Erwin's bun poller) escapes it;
  * port ownership is read from the kernel's TCP table: bind() and connect()
    probes both misreport a service listening on 0.0.0.0.
"""

import ctypes
import os
import socket
import subprocess
from ctypes import wintypes

import win32api
import win32con
import win32job
import win32process

STILL_ACTIVE = 259


# ------------------------------------------------------------------ jobs


def create_kill_on_close_job():
    """A job whose closing takes every process inside it along."""
    job = win32job.CreateJobObject(None, "")
    info = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
    info["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, info)
    return job


def assign_to_job(job, pid):
    try:
        handle = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, pid)
    except Exception:  # noqa: BLE001
        return False
    try:
        win32job.AssignProcessToJobObject(job, handle)
        return True
    except Exception:  # noqa: BLE001
        return False
    finally:
        win32api.CloseHandle(handle)


def terminate_job(job):
    try:
        win32job.TerminateJobObject(job, 1)
        return True
    except Exception:  # noqa: BLE001
        return False


def close_handle(handle):
    try:
        win32api.CloseHandle(handle)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ processes


def process_alive(pid):
    if not pid:
        return False
    try:
        handle = win32api.OpenProcess(win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    except Exception:  # noqa: BLE001
        return False
    try:
        return win32process.GetExitCodeProcess(handle) == STILL_ACTIVE
    finally:
        win32api.CloseHandle(handle)


def taskkill_tree(pid):
    """The last resort when a job could not be assigned."""
    try:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW, timeout=15)
        return True
    except Exception:  # noqa: BLE001
        return False


def processes():
    """[{"pid", "ppid", "name", "cmdline"}] of every running process, from
    WMI (the command line is not readable any other way without psutil)."""
    import pythoncom
    import win32com.client
    # Initialised and never uninitialised: COM objects still unreleased at
    # CoUninitialize print "Win32 exception occurred releasing IUnknown".
    pythoncom.CoInitialize()
    wmi = win32com.client.GetObject("winmgmts:")
    out = []
    for p in wmi.ExecQuery("SELECT ProcessId, ParentProcessId, Name, CommandLine FROM Win32_Process"):
        out.append({"pid": int(p.ProcessId), "ppid": int(p.ParentProcessId or 0),
                    "name": p.Name or "", "cmdline": p.CommandLine or ""})
    return out


def descendants(procs, roots):
    """The pids of `roots` and everything under them."""
    children = {}
    for p in procs:
        children.setdefault(p["ppid"], []).append(p["pid"])
    seen, todo = set(), [r for r in roots if r]
    while todo:
        pid = todo.pop()
        if pid in seen:
            continue
        seen.add(pid)
        todo.extend(children.get(pid, []))
    return seen


def bot_pids(folders, procs):
    """{bot folder: pid} from the Telegram plugin's bot.pid in each folder,
    for the pids that are running. The plugin writes the pid of the poller it
    started there and removes the file on a clean exit; only that one file is
    read, never anything else in the folder."""
    alive = {p["pid"] for p in procs}
    found = {}
    for folder in folders:
        try:
            with open(os.path.join(folder, "bot.pid"), encoding="utf-8") as fh:
                pid = int(fh.read().strip())
        except (OSError, ValueError):
            continue
        if pid in alive:
            found[folder] = pid
    return found


def _same(a, b):
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def find_conflicts(conflicts, procs, mine=(), bots=None):
    """The processes matching any of a service's conflicts, leaving out
    Ymir's own children and their trees (`mine`). An orphan-only conflict
    counts when the match's parent is gone.

    A conflict that names a `bot` folder is about that bot's poller only.
    `bots` is bot_pids() for every bot folder the services list knows: an
    orphan counts when its tree holds this bot's poller, and not when it
    holds another bot's. One nobody claims counts for everyone, as before
    conflicts named a bot."""
    alive = {p["pid"] for p in procs}
    ours = descendants(procs, mine)
    bots = bots or {}
    found = []
    for p in procs:
        if p["pid"] in ours:
            continue
        for c in conflicts:
            if not c.matches(p["name"], p["cmdline"]) or (c.orphan and p["ppid"] in alive):
                continue
            if c.bot and c.orphan:
                tree = descendants(procs, [p["pid"]])
                mine_pid = next((v for k, v in bots.items() if _same(k, c.bot)), None)
                theirs = [v for k, v in bots.items() if not _same(k, c.bot)]
                if mine_pid not in tree and any(v in tree for v in theirs):
                    continue
            found.append(p)
            break
    return found


def describe(p):
    cmd = " ".join(p["cmdline"].split())
    return f"{p['name']} (PID {p['pid']}): {cmd[:120]}"


# ------------------------------------------------------------------ ports


class _TcpRow(ctypes.Structure):
    _fields_ = [("dwState", wintypes.DWORD), ("dwLocalAddr", wintypes.DWORD), ("dwLocalPort", wintypes.DWORD),
                ("dwRemoteAddr", wintypes.DWORD), ("dwRemotePort", wintypes.DWORD),
                ("dwOwningPid", wintypes.DWORD)]


class _Tcp6Row(ctypes.Structure):
    _fields_ = [("ucLocalAddr", ctypes.c_ubyte * 16), ("dwLocalScopeId", wintypes.DWORD),
                ("dwLocalPort", wintypes.DWORD), ("ucRemoteAddr", ctypes.c_ubyte * 16),
                ("dwRemoteScopeId", wintypes.DWORD), ("dwRemotePort", wintypes.DWORD),
                ("dwState", wintypes.DWORD), ("dwOwningPid", wintypes.DWORD)]


_AF_INET, _AF_INET6 = 2, 23
_TCP_TABLE_OWNER_PID_LISTENER = 3


def _listeners(family, row_type):
    size = wintypes.DWORD(0)
    iphlpapi = ctypes.windll.iphlpapi
    iphlpapi.GetExtendedTcpTable(None, ctypes.byref(size), False, family, _TCP_TABLE_OWNER_PID_LISTENER, 0)
    if not size.value:
        return {}
    buf = ctypes.create_string_buffer(size.value)
    if iphlpapi.GetExtendedTcpTable(buf, ctypes.byref(size), False, family, _TCP_TABLE_OWNER_PID_LISTENER, 0):
        return {}
    count = ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD)).contents.value
    rows = ctypes.cast(ctypes.byref(buf, ctypes.sizeof(wintypes.DWORD)), ctypes.POINTER(row_type))
    found = {}
    for i in range(count):
        found.setdefault(socket.ntohs(rows[i].dwLocalPort & 0xFFFF), rows[i].dwOwningPid)
    return found


def listening_ports():
    """{port: owning pid} of every TCP listener, IPv4 and IPv6."""
    ports = {}
    for family, row_type in ((_AF_INET, _TcpRow), (_AF_INET6, _Tcp6Row)):
        try:
            ports.update(_listeners(family, row_type))
        except Exception:  # noqa: BLE001
            pass
    return ports
