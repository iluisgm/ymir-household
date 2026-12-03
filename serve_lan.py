#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Serves the two dashboards on the local network. Invoked by serve-lan.sh.

Deliberately does NOT serve the project directory as a whole -- only
whitelisted paths are reachable:
    /            -> HTML/Financial.html   (one self-contained file)
    /react/...   -> REACT/dist/            (the built React app)
    /ymir        -> Ymir's service states (read-only page)
    /oficina/... -> OFFICE/ (the office page; a few web extensions only) and
                    /oficina/estado.json, its live state

Everything else 404s. Without this whitelist, Python's default directory
listing would expose "EXCEL DATA"/ (the live workbook), ARCHIVE/ and
BACKUPS/ to anyone on the WiFi who guessed the folder name --
more than "share the dashboard" implies.
"""

import datetime as dt
import glob
import json
import mimetypes
import os
import posixpath
import shutil
import socket
import subprocess
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))

# The workbook lives outside the repo now -- see ymir_paths.py.
import ymir_paths

DEFAULT_PORT = 9192
HTML_FILE = os.path.join(ROOT, "HTML", "Financial.html")
REACT_DIR = os.path.join(ROOT, "REACT", "dist")
REACT_INDEX = os.path.join(REACT_DIR, "index.html")

# --------------------------------------------------------------------------
# Auto-rebuild: "EXCEL DATA"/ is the source of truth, so dashboards must not be
# allowed to drift from it. Both are static artefacts (the data is baked into
# Financial.html and into the React bundle), so "the workbook changed" has to
# trigger an actual rebuild -- there is nothing to re-read at request time.
# --------------------------------------------------------------------------

_build_lock = threading.Lock()

# The code is the other input. A `git pull` of new dashboard code leaves the
# old build in place, and the workbook check alone would keep serving it until
# the Excel next changed. So each build is also stale when any file it is made
# from is newer than the file it writes: git gives what it checks out the
# time of the pull.
HTML_INPUTS = [os.path.join(ROOT, "HTML", "template.html"),
               os.path.join(ROOT, "SRC", "etl", "build_html.py"),
               os.path.join(ROOT, "SRC", "assets", "fonts.css")]
REACT_INPUTS = [os.path.join(ROOT, "REACT", name) for name in ("index.html", "vite.config.js", "package.json")]
REACT_SRC = os.path.join(ROOT, "REACT", "src")


def _mtime(path):
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


def _react_sources():
    for dirpath, dirnames, filenames in os.walk(REACT_SRC):
        # src/data/ and src/fonts.css are copies the build itself writes
        # (REACT/scripts/sync-data.mjs), not sources.
        dirnames[:] = [d for d in dirnames if not (dirpath == REACT_SRC and d == "data")]
        for name in filenames:
            if not (dirpath == REACT_SRC and name == "fonts.css"):
                yield os.path.join(dirpath, name)


def _npm():
    return shutil.which("npm") or shutil.which("npm.cmd")


def code_changed():
    """
    True when a dashboard's code is newer than its build. Version B only
    counts where npm can rebuild it: otherwise its build could never catch
    up, and every page load would start another rebuild.
    """
    built = _mtime(HTML_FILE)
    if built is not None and any((_mtime(p) or 0) > built for p in HTML_INPUTS):
        return True
    built = _mtime(REACT_INDEX)
    if built is not None and _npm():
        return any((_mtime(p) or 0) > built for p in [*REACT_INPUTS, *_react_sources()])
    return False


def workbook_path():
    return ymir_paths.current_workbook()


SOURCE_STAMP = os.path.join(ROOT, "SRC", "data", ".source-stamp")


def needs_rebuild():
    """
    Stale == the dashboards' code is newer than their build (code_changed),
    or the workbook's (mtime, size) differ from the ones the current
    dashboard was built from. build_data.py writes that marker, and every
    build path -- refresh.py and this server both -- goes through it, so the
    two cannot disagree.

    Must be stat, not a content hash: Excel holds an exclusive read lock on an
    open workbook, so reading its bytes raises PermissionError and the change
    would go undetected precisely when you have just saved one. os.stat works
    through the lock.
    """
    wb = workbook_path()
    if not wb:
        return False
    if not os.path.exists(HTML_FILE):
        return True
    if code_changed():
        return True
    try:
        st = os.stat(wb)
    except OSError:
        return False                # mid-save; catch it on the next request
    current = f"{st.st_mtime_ns}:{st.st_size}"
    try:
        with open(SOURCE_STAMP, encoding="utf-8") as f:
            return f.read().strip() != current
    except OSError:
        return True                 # never built, or marker lost


def rebuild(reason=""):
    """
    Run the same steps as refresh.py, in process order. Serialised behind a
    mutex and re-checked inside it: loading /react/ is three requests
    (index.html + js + css) and without the second check they would each kick
    off their own build. Vite also rehashes the bundle every build, so a
    rebuild landing between index.html and its asset fetch serves a stale
    filename -- a reload fixes it, and holding the lock keeps it to that.
    """
    with _build_lock:
        if not needs_rebuild():
            return False
        # flush: this is a ~20s silent stretch, and when the output is piped
        # Python block-buffers it, so without this you stare at nothing.
        what = "Code changed" if code_changed() else "Excel changed"
        print(f"\n  {what}{reason} -- rebuilding (~20s, only this once)...", flush=True)
        py = sys.executable
        steps = [
            ("datos", [py, os.path.join("SRC", "etl", "build_data.py")], ROOT),
            ("Version A", [py, os.path.join("SRC", "etl", "build_html.py")], ROOT),
        ]
        npm = _npm()
        if npm:
            steps.append(("Version B", [npm, "run", "build"], os.path.join(ROOT, "REACT")))

        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        for label, args, cwd in steps:
            r = subprocess.run(args, cwd=cwd, env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            if r.returncode != 0:
                # Keep serving the previous build rather than a broken page.
                msg = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
                print(f"  FAILED to rebuild '{label}' -- still serving the previous version")
                for line in msg[-3:]:
                    print(f"    {line}")
                return False
            print(f"    {label} listo", flush=True)

        # No marker to write here: build_data.py wrote .source-stamp itself as
        # part of the run above, recording the workbook it actually consumed.
        print("  Done -- reload the page\n", flush=True)
        return True


def lan_ip():
    """The routing-table trick: connecting a UDP socket picks the outbound
    interface without sending any packet, which is what gives us the LAN IP
    regardless of adapter name or OS locale (unlike parsing `ipconfig`)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


# --------------------------------------------------------------------------
# /ymir: what Ymir's supervisor (ymir.py run) is running, read-only. The
# supervisor's control API answers on 127.0.0.1 only; this page asks it from
# here and shows the state of each service, never a button: anyone on the
# WiFi can open it. Details and control stay on the PC (`python ymir.py`).

# SRC first, so `ymir` is the package SRC/ymir and never the CLI ymir.py
# beside this file (the script's folder is on the path too).
def _src_first():
    # Other modules (etl/announce.py) put the repo root at the front of the
    # path when imported, and there `ymir` is the CLI ymir.py, not SRC/ymir.
    if sys.path[:1] != [os.path.join(ROOT, "SRC")]:
        sys.path.insert(0, os.path.join(ROOT, "SRC"))


_src_first()

YMIR_STATES = {
    "running": ("Funcionando", "ok"), "starting": ("Arrancando", "wait"), "stopping": ("Deteniéndose", "wait"),
    "waiting": ("Reiniciando pronto", "wait"), "blocked": ("En espera: hay otra copia abierta", "wait"),
    "stopped": ("Detenido", "off"), "failed": ("Falló", "bad"), "disabled": ("Aún no activo", "off"),
}


def ymir_status():
    """The supervisor's /status, or None when it is not running."""
    import urllib.request
    port = 9193
    try:
        _src_first()
        from ymir import registry
        port = registry.load().control_port
    except Exception:  # noqa: BLE001 -- the default port is enough to ask
        pass
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/status", timeout=3) as r:
            return json.load(r)
    except Exception:  # noqa: BLE001
        return None


def ymir_page():
    import html
    st = ymir_status()
    rows = []
    if st is None:
        rows.append('<li class="bad"><b>Ymir no está corriendo</b><span>Ábrelo en MicroTerminal Manager.</span></li>')
    else:
        for s in st["services"]:
            label, tone = YMIR_STATES.get(s["state"], (s["state"], "off"))
            extra = []
            if s.get("since") and s["state"] == "running":
                extra.append(f"desde las {s['since'][11:16]}")
            if s.get("retryIn") is not None:
                extra.append(f"otro intento en {s['retryIn']} s")
            if s.get("restartsLastHour"):
                extra.append(f"{s['restartsLastHour']} reinicio(s) en la última hora")
            rows.append(f'<li class="{tone}"><b>{html.escape(s["name"])}</b>'
                        f'<span>{html.escape(label)}{" · " + html.escape(", ".join(extra)) if extra else ""}</span></li>')
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="15">
<title>Ymir</title><style>
body{{font:16px system-ui,sans-serif;margin:0;padding:24px 16px;background:#f6f4f1;color:#2b2b2b}}
h1{{font-size:20px;margin:0 0 4px}} p{{margin:0 0 16px;color:#777;font-size:13px}}
ul{{list-style:none;padding:0;margin:0;max-width:560px}}
li{{background:#fff;border-radius:10px;padding:12px 14px;margin-bottom:8px;border-left:6px solid #ccc}}
li b{{display:block}} li span{{font-size:14px;color:#666}}
.ok{{border-color:#7fc8a9}} .wait{{border-color:#f2c57c}} .bad{{border-color:#e88c8c}} .off{{border-color:#d0d0d0}}
@media (prefers-color-scheme:dark){{body{{background:#1d1d1f;color:#eee}} li{{background:#2a2a2d}} li span,p{{color:#aaa}}}}
</style></head><body><h1>Ymir</h1><p>Se actualiza cada 15 segundos. Solo lectura.</p>
<ul>{"".join(rows)}</ul></body></html>"""


# --------------------------------------------------------------------------
# /oficina: the live office page (OFFICE/) and its state, /oficina/estado.json.
# The state is only states and times, never a chat or message id.

OFFICE_DIR = os.path.join(ROOT, "OFFICE")
OFFICE_EXTENSIONS = (".html", ".css", ".js", ".svg", ".png", ".webp", ".jpg", ".woff2")
OFFICE_HIDDEN_DIRS = ("refs", "shots")      # reference art and screenshots: never served

WORKING_MAX_S = 20 * 60        # a working signal older than this is stale -> idle
SLEEPING_MAX_S = 5 * 3600      # out of usage: shown asleep for up to this long
DONE_MAX_S = 3 * 60            # a finished job shows as "done" for this long
REACTION_WORKING, REACTION_DONE, REACTION_SLEEPING = "✍", "\U0001f44c", "\U0001f634"
OFFICE_AWAY_STATES = ("stopped", "failed", "blocked", "disabled", "stopping", "starting", "waiting")


def office_roster():
    """The desks, in the order of ymir.services.json: a service run with
    `--agent <name>` is agent <name>; a disabled service with no argv is a
    vacant desk; other services are helpers of the agent whose id prefixes
    theirs (joy-watch -> joy), and `dashboard` belongs to nobody."""
    _src_first()
    from ymir import registry
    services = registry.load().services
    agents = []
    for s in services:
        argv = list(s.argv)
        if "--agent" in argv and argv.index("--agent") + 1 < len(argv):
            agents.append({"id": argv[argv.index("--agent") + 1], "service": s.id,
                           "state_dir": s.env.get("TELEGRAM_STATE_DIR"), "helpers": []})
        elif not s.enabled and not argv:
            agents.append({"id": s.id, "service": s.id, "state_dir": None, "helpers": [], "vacant": True})
    for s in services:
        if s.argv and "--agent" not in s.argv and s.id != "dashboard":
            owners = [a for a in agents if not a.get("vacant") and s.id.startswith(a["id"] + "-")]
            if owners:
                max(owners, key=lambda a: len(a["id"]))["helpers"].append(s.id)
    return agents


def office_signal(agent):
    """(reaction, mtime) of the agent's working-signal file, or (None, None).
    Nothing else in the file is read out."""
    try:
        from etl import limit_notice
        suffix = limit_notice.bot_suffix({"TELEGRAM_STATE_DIR": agent.get("state_dir") or ""})
        path = os.path.join(ymir_paths.division_dir("erwin"), f"working_signal{suffix}.json")
        mtime = os.stat(path).st_mtime
        with open(path, encoding="utf-8") as fh:
            reaction = json.load(fh).get("reaction")
        return (reaction if isinstance(reaction, str) else None), mtime
    except Exception:  # noqa: BLE001 -- no signal is a normal state
        return None, None


def office_activity(service, reaction, mtime, now):
    """(activity, since epoch or None); first match wins."""
    if service in OFFICE_AWAY_STATES:
        return "away", None
    age = (now - mtime) if mtime is not None else None
    if reaction == REACTION_WORKING and age is not None and age < WORKING_MAX_S:
        return "working", mtime
    if reaction == REACTION_SLEEPING and age is not None and age < SLEEPING_MAX_S:
        return "sleeping", mtime
    if reaction == REACTION_DONE and age is not None and age < DONE_MAX_S:
        return "done", mtime
    return "idle", None


def _iso(epoch):
    return dt.datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="seconds")


def office_estado(now=None):
    """The live state of the office. Never raises."""
    now = now if now is not None else dt.datetime.now().timestamp()
    out = {"generated": _iso(now), "supervisor": False, "agents": []}
    try:
        status = ymir_status()
    except Exception:  # noqa: BLE001
        status = None
    states = {}
    if isinstance(status, dict):
        out["supervisor"] = True
        for s in status.get("services") or []:
            if isinstance(s, dict) and s.get("id"):
                states[s["id"]] = s
    try:
        roster = office_roster()
    except Exception:  # noqa: BLE001
        roster = []
    for a in roster:
        try:
            if a.get("vacant"):
                out["agents"].append({"id": a["id"], "service": "disabled", "activity": "vacant",
                                      "since": None, "helpers": []})
                continue
            svc = states.get(a["service"]) or {}
            reaction, mtime = office_signal(a)
            if out["supervisor"]:
                service = str(svc.get("state") or "unknown")
                activity, since = office_activity(service, reaction, mtime, now)
            else:
                # Nobody to ask: only a recent signal says the agent is around.
                service = "unknown"
                activity, since = office_activity("running", reaction, mtime, now)
                if activity == "idle":
                    activity = "away"
            since_iso = _iso(since) if since is not None else (svc.get("since") or None)
            helpers = [{"id": h, "state": str((states.get(h) or {}).get("state") or "unknown")}
                       for h in a["helpers"]]
            out["agents"].append({"id": a["id"], "service": service, "activity": activity,
                                  "since": since_iso, "helpers": helpers})
        except Exception:  # noqa: BLE001
            out["agents"].append({"id": str(a.get("id", "?")), "service": "unknown", "activity": "away",
                                  "since": None, "helpers": []})
    return out


def office_file(path):
    """The file a /oficina/<rel> request names, or None. Whitelist: web
    extensions only, never OFFICE/refs or OFFICE/shots, nothing hidden."""
    rel = path[len("/oficina/"):]
    if not rel or "\\" in rel or "\0" in rel or ":" in rel:
        return None
    rel = posixpath.normpath(rel)
    parts = rel.split("/")
    if rel.startswith("/") or any(p == ".." or p.startswith(".") or p.lower() in OFFICE_HIDDEN_DIRS
                                  for p in parts):
        return None
    if not rel.lower().endswith(OFFICE_EXTENSIONS):
        return None
    full = os.path.abspath(os.path.join(OFFICE_DIR, rel))
    if not full.startswith(os.path.abspath(OFFICE_DIR) + os.sep):
        return None
    return full


class Handler(BaseHTTPRequestHandler):
    server_version = "FinancialLAN/1.0"

    # A connection that opens and then says nothing used to hang the whole
    # server: the old single-threaded TCPServer blocked in readline() forever,
    # the accept backlog filled, and every later connection -- including the
    # browser on this machine -- got refused. Port-scanning bots do exactly
    # this. Threads plus a read deadline mean a silent client costs one short-
    # lived thread instead of the entire dashboard.
    timeout = 15

    def _resolve(self):
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)

        if path in ("/", "/index.html"):
            return HTML_FILE

        if path in ("/react", "/react/"):
            return REACT_INDEX if os.path.exists(REACT_INDEX) else None

        if path.startswith("/react/"):
            rel = posixpath.normpath(path[len("/react/"):])
            if rel.startswith(".."):
                return None
            full = os.path.join(REACT_DIR, rel)
            # Guard against ../.. path traversal past REACT_DIR.
            if not os.path.abspath(full).startswith(os.path.abspath(REACT_DIR) + os.sep):
                return None
            return full

        return None

    def _serve(self):
        # Only the two entry points trigger a rebuild, never the hashed assets.
        # Vite renames the bundle on every build, so if a save landed between
        # index.html and its .js request, rebuilding here would serve a file
        # the just-delivered index.html does not reference. Checking only at
        # the entry point means the page and its assets always come from the
        # same build. `timeout` above bounds socket reads, not handler
        # runtime, so the ~20s rebuild does not trip it.
        raw = urllib.parse.urlparse(self.path).path
        if raw == "/status":
            # Cheap poll target for the "datos actualizados" banner: just the
            # os.stat check, never rebuild() -- a background tab polling this
            # every 30-60s must not itself trigger the ~20s rebuild.
            try:
                stale = needs_rebuild()
            except Exception:
                stale = False
            body = json.dumps({"stale": stale}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
            return
        if raw in ("/ymir", "/ymir/"):
            self._send_html(ymir_page())
            return
        opath = urllib.parse.unquote(raw)
        if opath == "/oficina":
            self.send_response(301)
            self.send_header("Location", "/oficina/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if opath == "/oficina/estado.json":
            body = json.dumps(office_estado(), ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
            return
        if opath.startswith("/oficina/"):
            # Static files only: never reaches needs_rebuild()/rebuild().
            self._send_file(os.path.join(OFFICE_DIR, "index.html") if opath == "/oficina/" else office_file(opath))
            return
        if raw in ("/", "/index.html", "/react", "/react/"):
            try:
                if needs_rebuild():
                    rebuild(" while the server was running")
            except Exception as e:  # noqa: BLE001
                print(f"  notice: could not check the Excel file ({e}) -- serving what is already built")

        self._send_file(self._resolve())

    def _send_file(self, path):
        if path is None or not os.path.isfile(path):
            self.send_error(404, "Not found")
            return
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            self.send_error(404, "Not found")
            return
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_html(self, text):
        body = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        self._serve()

    def do_HEAD(self):
        self._serve()

    def log_message(self, fmt, *args):
        sys.stderr.write("  " + (fmt % args) + "\n")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    # HTTPServer defaults this to True, which on Windows means SO_REUSEADDR --
    # and on Windows that flag lets a SECOND process bind a port another
    # process is already listening on. That is how this used to fail: a wedged
    # server kept the socket, a freshly started one bound "successfully",
    # printed the banner, and served nothing. Restarting looked like it worked
    # and never did. False makes a busy port a loud error instead of a lie.
    allow_reuse_address = False


def port_owner(port):
    """Best-effort 'who has my port' for the error message. Windows only;
    returns None anywhere it doesn't work, since this is only ever a hint."""
    try:
        import subprocess
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"(Get-NetTCPConnection -LocalPort {port} -State Listen "
             f"-ErrorAction SilentlyContinue | Select-Object -First 1 "
             f"-ExpandProperty OwningProcess | ForEach-Object "
             f"{{ (Get-Process -Id $_).ProcessName + ' (PID ' + $_ + ')' }})"],
            capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or None
    except Exception:
        return None


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PORT
    ip = lan_ip()

    # Rebuild before binding, not on the first request: "run the dashboard and
    # see what I changed" is the whole point, and you are already waiting for
    # startup here. The per-request check then only matters for edits made
    # while the server is already up.
    wb = workbook_path()
    if wb:
        if needs_rebuild():
            print(f"\n  Revisando {os.path.basename(wb)}...", flush=True)
            rebuild(" desde el ultimo arranque")
        else:
            print(f"\n  {os.path.basename(wb)} unchanged -- nothing to rebuild", flush=True)

    has_react = os.path.exists(REACT_INDEX)

    print("=" * 68)
    print("  Financial Dashboard -- available on your local network")
    print("=" * 68)
    print(f"  Version A (HTML):   http://{ip}:{port}/")
    if has_react:
        print(f"  Version B (React):  http://{ip}:{port}/react/")
    else:
        print("  Version B: not built yet -- cd REACT && npm run build")
    print()
    print("  ANYONE who can reach this machine on port")
    print(f"  {port} can open those links -- with NO password. Normally that")
    print("  is just your WiFi, but if your router forwards this port")
    print("  (port forwarding / UPnP), it is the entire internet.")
    print("  This dashboard contains all of your financial data.")
    print()
    print("  Only those links (plus /ymir and /oficina/) are exposed -- the rest of the project")
    print("  ('EXCEL DATA'/, ARCHIVE/, BACKUPS/) is not served.")
    print()
    print("  The source is 'EXCEL DATA/Financial <year>.xlsx'. Edit it, save,")
    print("  and reload the page: it rebuilds itself. You can leave this running.")
    print()
    print("  If Windows asks about the Firewall, choose 'Allow access'")
    print("  (tick at least the 'Private' network).")
    print()
    print("  Ctrl+C to stop.")
    print("=" * 68)

    try:
        with Server(("0.0.0.0", port), Handler) as httpd:
            httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n  Server stopped.")
    except OSError as e:
        print(f"\n  Could not start on port {port}: {e}")
        owner = port_owner(port)
        if owner:
            print(f"  That port is already taken by: {owner}")
        print(f"  Try another port: ./serve-lan.sh {port + 1}")
        print("  (This used to NOT fail: it started, printed all of this, and")
        print("   served nothing. It now fails loudly, which is correct.)")
        sys.exit(1)


if __name__ == "__main__":
    main()
