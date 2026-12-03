#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Ymir's watch: it tells the family when a service stops working, and what the
night looked like, in Ymir's topic of the household group, with Ymir's own bot. No model
runs here (YMIR-AGENT.md, stage 1).

    python SRC/ymir/watch.py test   --topic <id>             # one short message, to check the topic
    python SRC/ymir/watch.py digest --topic <id>             # the morning digest, now
    python SRC/ymir/watch.py watch  --topic <id> [--every 15]

It asks the running Ymir for its status (GET 127.0.0.1:9193/status) and says
one line when a service turns *failed* or *blocked*, and one when it comes
back. At 08:00 (this PC's clock) it posts a digest: each service's state, how
many notices wait in each tray, and when the Financial change journal last
moved. The tray is only counted, by file name: a notice is never opened here.

The bot's token is TELEGRAM_STATE_DIR/.env, which the services list sets to
channels/ymir-admin for this service. There is no fallback to another bot's
folder: without it, this stops. It reads the token and never prints it.
"""

import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_ROOT = os.path.dirname(HERE)
# SRC first: the repo root holds ymir.py, which would shadow the ymir package.
sys.path[:0] = [SRC_ROOT, os.path.dirname(SRC_ROOT)]
import ymir_paths  # noqa: E402
from ymir import registry  # noqa: E402

HOME_GROUP = ymir_paths.household()["telegram_group"]  # the household group (ymir.config.json)
API = "https://api.telegram.org"
BAD = ("failed", "blocked")
BACK = ("running", "starting")
DIGEST_AT = dt.time(8, 0)
DIGEST_WINDOW = dt.timedelta(hours=2)    # a watch that starts later than this does not send the morning's digest
TRAYS = ("erwin", "joy")

STATE_ES = {"running": "en marcha", "starting": "arrancando", "stopped": "detenido", "stopping": "deteniéndose",
            "waiting": "reintentando", "blocked": "bloqueado", "failed": "falló"}
MONTHS_ES = "ene feb mar abr may jun jul ago sep oct nov dic".split()


class WatchError(RuntimeError):
    pass


# --------------------------------------------------------------------------
# Telegram: only this bot's folder, only sending
# --------------------------------------------------------------------------

def token(env=os.environ):
    folder = env.get("TELEGRAM_STATE_DIR")
    if not folder:
        raise WatchError("TELEGRAM_STATE_DIR is not set: the watch needs Ymir's own bot folder "
                         "(channels/ymir-admin) and never falls back to another bot's")
    path = os.path.join(folder, ".env")
    try:
        with open(path, encoding="utf-8-sig") as fh:
            for raw in fh:
                name, _, value = raw.strip().partition("=")
                if name == "TELEGRAM_BOT_TOKEN" and value.strip():
                    return value.strip()
    except FileNotFoundError:
        pass
    raise WatchError(f"no TELEGRAM_BOT_TOKEN in {path}")


def send(text, topic, chat=HOME_GROUP, timeout=30):
    """Post one message in the topic. The token never reaches a message."""
    secret = token()
    data = {"chat_id": chat, "text": text}
    if topic:
        data["message_thread_id"] = topic
    request = urllib.request.Request(f"{API}/bot{secret}/sendMessage", data=urllib.parse.urlencode(data).encode())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as r:
            body = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8"))
        except ValueError:
            body = {"description": f"HTTP {e.code}"}
    except (urllib.error.URLError, OSError) as e:
        raise WatchError("Telegram could not be reached: " + str(e).replace(secret, "<token>")) from None
    if not body.get("ok"):
        raise WatchError("Telegram refused sendMessage: " + str(body.get("description")).replace(secret, "<token>"))
    return body["result"]["message_id"]


# --------------------------------------------------------------------------
# What it looks at
# --------------------------------------------------------------------------

def get_status(port=registry.DEFAULT_CONTROL_PORT, timeout=5):
    """Ymir's /status, or None when nothing answers."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/status", timeout=timeout) as r:
            return json.load(r)
    except (urllib.error.URLError, OSError, ValueError):
        return None


def tray_counts(root=None):
    """{division: notices waiting} from the file names in TRAY/<division>/new,
    less those already in done/ or rejected/ (tray.pending's rule). Notices are
    never opened."""
    out = {}
    for division in TRAYS:
        base = os.path.join(root, division) if root else ymir_paths.tray_division_dir(division)

        def names(state):
            try:
                return {n for n in os.listdir(os.path.join(base, state)) if n.endswith(".json") and not n.startswith(".")}
            except OSError:
                return set()
        out[division] = len(names("new") - names("done") - names("rejected"))
    return out


def journal_time(path=None):
    """When the change journal last changed, or None."""
    if path is None:
        path = os.path.join(ymir_paths.backups_dir(), "PRE-CHANGE", "JOURNAL.md")
    try:
        return dt.datetime.fromtimestamp(os.path.getmtime(path))
    except OSError:
        return None


# --------------------------------------------------------------------------
# The messages, in Spanish: they are what Beto and Ana read
# --------------------------------------------------------------------------

def hour_es(when):
    h = when.hour % 12 or 12
    return f"{h}:{when.minute:02d} {'a. m.' if when.hour < 12 else 'p. m.'}"


def when_es(when):
    return f"{when.day} {MONTHS_ES[when.month - 1]}, {hour_es(when)}"


def change_text(old, svc):
    """The line for a service whose state went from `old` to its current one,
    or None. Only failed and blocked are news, and their return."""
    new, name = svc["state"], svc["name"]
    if new in BAD and old not in BAD:
        if new == "failed":
            return f"⚠️ {name} falló y Ymir ya no lo reinicia solo. {ymir_paths.people()[0]} tiene que mirarlo."
        return f"⚠️ {name} no puede arrancar: ya hay otra copia corriendo o su puerto está ocupado. Ymir lo vuelve a intentar."
    if old in BAD and new in BACK:
        return f"✅ {name} volvió a funcionar."
    return None


def digest_text(status, counts, journal, now):
    lines = [f"☀️ Buenos días. Así amanece Ymir ({now.day} {MONTHS_ES[now.month - 1]}):", ""]
    for s in status["services"]:
        if s["state"] != "disabled":
            lines.append(f"• {s['name']}: {STATE_ES.get(s['state'], s['state'])}")
    lines.append("")
    waiting = ", ".join(f"{d.capitalize()} {n}" for d, n in counts.items())
    lines.append(f"📥 Avisos esperando en las bandejas: {waiting}")
    lines.append("📒 Último cambio al Excel: " + (when_es(journal) if journal else "sin registro"))
    return "\n".join(lines)


# --------------------------------------------------------------------------
# One round, and the service
# --------------------------------------------------------------------------

class Watcher:
    """Everything it touches is handed in, so the tests run with none of it:
    status() gives Ymir's status or None, post(text) sends, counts() and
    journal() read the data half, clock() is now. `state` holds the day of the
    last digest, kept between runs by load/save when given."""

    def __init__(self, status, post, counts=tray_counts, journal=journal_time, clock=dt.datetime.now,
                 state=None, save=None):
        self.status, self.post, self.counts, self.journal, self.clock = status, post, counts, journal, clock
        self.state, self.save = state if state is not None else {}, save
        self.prev = {}

    def check(self):
        """Tell what changed since the last round. Returns the texts posted.
        A message that could not be sent leaves that service's old state, so
        the next round tries again."""
        st = self.status()
        if not st:
            return []
        posted = []
        for svc in st["services"]:
            text = change_text(self.prev.get(svc["id"]), svc)
            if text:
                self.post(text)
                posted.append(text)
            self.prev[svc["id"]] = svc["state"]
        return posted

    def digest_due(self):
        now = self.clock()
        start = dt.datetime.combine(now.date(), DIGEST_AT)
        return start <= now < start + DIGEST_WINDOW and self.state.get("digest") != now.date().isoformat()

    def digest(self, force=False):
        """Post the morning digest when it is due (or now, with force)."""
        if not force and not self.digest_due():
            return None
        st = self.status()
        if not st:
            return None
        now = self.clock()
        text = digest_text(st, self.counts(), self.journal(), now)
        self.post(text)
        self.state["digest"] = now.date().isoformat()
        if self.save:
            self.save(self.state)
        return text


def state_path():
    return os.path.join(ymir_paths.division_dir("ymir"), "watch.json")


def load_state():
    try:
        with open(state_path(), encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, ValueError):
        return {}


def save_state(state):
    path = state_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".partial"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(dict(state, about="The day of the last morning digest (SRC/ymir/watch.py)."), fh, indent=1)
        fh.write("\n")
    os.replace(tmp, path)


def watch(topic, every=15, port=registry.DEFAULT_CONTROL_PORT):
    print(f"watching Ymir on port {port} every {every} seconds, posting in topic {topic}", flush=True)
    w = Watcher(lambda: get_status(port), lambda text: send(text, topic), state=load_state(), save=save_state)
    while True:
        stamp = f"--- {dt.datetime.now():%Y-%m-%d %H:%M}"
        try:
            for text in w.check():
                print(f"{stamp} {text}", flush=True)
            if w.digest():
                print(f"{stamp} morning digest posted", flush=True)
        except Exception as e:  # a lost connection must not end the service
            print(f"{stamp} this round stopped -- {type(e).__name__}: {e}", flush=True)
        time.sleep(every)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Ymir's watch: see the module docstring.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, text in (("test", "post one short message, to check the topic"),
                       ("digest", "post the morning digest now"),
                       ("watch", "the service: watch Ymir and post")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--topic", type=int, required=True, help="Ymir's topic number in the household group")
        if name == "watch":
            p.add_argument("--every", type=int, default=15, help="seconds between rounds")
        p.add_argument("--port", type=int, default=registry.DEFAULT_CONTROL_PORT, help="Ymir's control port")
    a = ap.parse_args()
    try:
        if a.cmd == "test":
            print(f"posted message {send('🔧 Prueba de la vigilancia de Ymir: si ves este mensaje en este tema, quedó bien configurada.', a.topic)} in topic {a.topic}")
        elif a.cmd == "digest":
            w = Watcher(lambda: get_status(a.port), lambda text: send(text, a.topic))
            print(w.digest(force=True) or "Ymir did not answer: nothing posted")
        else:
            watch(a.topic, a.every, a.port)
    except WatchError as e:
        print(f"STOP -- {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
