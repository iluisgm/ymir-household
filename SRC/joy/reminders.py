#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Joy's reminders: kept on disk, sent by a small always-on process. No model
runs here, so a restart of Joy's session never loses one.

    python3 SRC/joy/reminders.py add --at 2026-11-16T10:30 --text "..." [--reply-to <message id>] [--until 2026-11-16T12:30]
    python3 SRC/joy/reminders.py list [--all]
    python3 SRC/joy/reminders.py cancel <id>
    python3 SRC/joy/reminders.py due                      # what would be sent now; sends nothing
    python3 SRC/joy/reminders.py watch --topic <id> [--every 30]
    python3 SRC/joy/reminders.py test  --topic <id>

Times are Dominican time (UTC-4, no daylight saving), written without a
zone. `--until` is when the reminder stops being useful (an event's start):
a reminder found overdue after that is marked `missed` and never sent.

The store is DIVISIONS/joy/reminders.json. The bot's token is read from
TELEGRAM_STATE_DIR/.env and never printed.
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
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, PROJECT_ROOT]
import ymir_paths  # noqa: E402

AST = dt.timezone(dt.timedelta(hours=-4), "AST")
HOME_GROUP = ymir_paths.household()["telegram_group"]  # the household group (ymir.config.json)
API = "https://api.telegram.org"
LATE_AFTER = dt.timedelta(minutes=10)
FORMAT = "%Y-%m-%dT%H:%M"


class ReminderError(RuntimeError):
    pass


def store_path():
    return os.path.join(ymir_paths.division_dir("joy"), "reminders.json")


def now_ast():
    return dt.datetime.now(AST)


def parse_time(text, name):
    try:
        t = dt.datetime.fromisoformat(text)
    except ValueError:
        raise ReminderError(f"{name} must look like 2026-11-16T10:30, not {text!r}") from None
    if t.tzinfo is not None:
        raise ReminderError(f"{name} is Dominican time with no zone: leave off any offset or Z")
    return t.replace(tzinfo=AST)


def stamp(t):
    return t.strftime(FORMAT)


def clock(t):
    """h:mm a. m./p. m., as it is read in Spanish."""
    return f"{(t.hour % 12) or 12}:{t.minute:02d} {'a. m.' if t.hour < 12 else 'p. m.'}"


def load():
    try:
        with open(store_path(), encoding="utf-8") as fh:
            return json.load(fh).get("reminders", [])
    except FileNotFoundError:
        return []


def save(reminders):
    path = store_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"about": "Joy's reminders, sent by SRC/joy/reminders.py watch. Times are Dominican time.",
                   "reminders": reminders}, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def add(at, text, reply_to=None, until=None, now=None):
    now = now or now_ast()
    when = parse_time(at, "--at")
    if when <= now:
        raise ReminderError(f"--at {at} is not in the future (it is {stamp(now)} now)")
    if not text.strip():
        raise ReminderError("--text is empty")
    r = {"id": uuid.uuid4().hex[:6], "at": stamp(when), "text": text.strip(), "status": "pending",
         "created": stamp(now)}
    if until:
        end = parse_time(until, "--until")
        if end <= when:
            raise ReminderError("--until must be after --at")
        r["until"] = stamp(end)
    if reply_to:
        r["reply_to"] = int(reply_to)
    reminders = load()
    reminders.append(r)
    save(reminders)
    return r["id"]


def cancel(rid, now=None):
    reminders = load()
    for r in reminders:
        if r["id"] == rid:
            if r["status"] != "pending":
                raise ReminderError(f"{rid} is already {r['status']}")
            r["status"] = "cancelled"
            r["cancelled_at"] = stamp(now or now_ast())
            save(reminders)
            return
    raise ReminderError(f"no reminder {rid}")


def listing(show_all=False):
    rows = [r for r in load() if show_all or r["status"] == "pending"]
    return sorted(rows, key=lambda r: r["at"])


def due(now=None):
    """The pending reminders whose time has come: (reminder, action), where
    the action is "send" or "missed"."""
    now = now or now_ast()
    out = []
    for r in listing():
        if parse_time(r["at"], "at") <= now:
            end = parse_time(r["until"], "until") if r.get("until") else None
            out.append((r, "missed" if end and now > end else "send"))
    return out


# --------------------------------------------------------------------------
# Telegram: the same small helpers as SRC/etl/announce.py
# --------------------------------------------------------------------------

def token():
    folder = os.environ.get("TELEGRAM_STATE_DIR")
    if not folder:
        raise ReminderError("TELEGRAM_STATE_DIR is not set: this runs with Joy's bot folder")
    path = os.path.join(folder, ".env")
    try:
        with open(path, encoding="utf-8-sig") as fh:
            for raw in fh:
                name, _, value = raw.strip().partition("=")
                if name == "TELEGRAM_BOT_TOKEN" and value.strip():
                    return value.strip()
    except FileNotFoundError:
        pass
    raise ReminderError(f"no TELEGRAM_BOT_TOKEN in {path}")


def call(method, data, timeout=30):
    """One Bot API call, and its result. The token never reaches a message."""
    secret = token()
    request = urllib.request.Request(f"{API}/bot{secret}/{method}", data=urllib.parse.urlencode(data).encode())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as r:
            body = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8"))
        except ValueError:
            body = {"description": f"HTTP {e.code}"}
    except (urllib.error.URLError, OSError) as e:
        raise ReminderError("Telegram could not be reached: " + str(e).replace(secret, "<token>")) from None
    if not body.get("ok"):
        raise ReminderError(f"Telegram refused {method}: " + str(body.get("description")).replace(secret, "<token>"))
    return body["result"]


def send(text, topic, reply_to=None, chat=HOME_GROUP):
    """Post one message in the topic, and return its message id."""
    data = {"chat_id": chat, "text": text, "message_thread_id": topic}
    if reply_to:
        data["reply_parameters"] = json.dumps({"message_id": reply_to, "allow_sending_without_reply": True})
    return call("sendMessage", data)["message_id"]


def message(r, now):
    text = f"⏰ Recordatorio: {r['text']}"
    at = parse_time(r["at"], "at")
    if now - at > LATE_AFTER:
        text += f"\n(Con retraso: era para las {clock(at)}, Joy estuvo apagada.)"
    return text


def scrub(text):
    try:
        secret = token()
    except ReminderError:
        return text
    return text.replace(secret, "<token>")


def watch_once(topic, post=send, now=None, out=print):
    """One pass. Returns the ids it sent. State is saved right after each
    send, so a crash cannot send one twice."""
    now = now or now_ast()
    sent = []
    for r, action in due(now):
        reminders = load()  # fresh each time: a cancel may have landed meanwhile
        current = next((x for x in reminders if x["id"] == r["id"]), None)
        if not current or current["status"] != "pending":
            continue
        if action == "missed":
            current["status"], current["missed_at"] = "missed", stamp(now)
            save(reminders)
            out(f"{stamp(now)} {r['id']} missed (past its --until): {r['text']}")
            continue
        try:
            message_id = post(message(r, now), topic, r.get("reply_to"))
        except Exception as e:  # stays pending; the next pass tries again
            out(f"{stamp(now)} {r['id']} not sent -- {type(e).__name__}: {scrub(str(e))}")
            continue
        current["status"], current["sent_at"], current["message"] = "sent", stamp(now), message_id
        save(reminders)
        sent.append(r["id"])
        out(f"{stamp(now)} {r['id']} sent")
    return sent


def watch(topic, every=30):
    print(f"sending reminders in topic {topic} every {every} seconds", flush=True)
    while True:
        try:
            watch_once(topic, out=lambda s: print(s, flush=True))
        except Exception as e:  # a bad file or a lost connection must not end the service
            print(f"--- {stamp(now_ast())} this pass stopped -- {type(e).__name__}: {scrub(str(e))}", flush=True)
        time.sleep(every)


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Joy's reminders: see the module docstring.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add")
    p.add_argument("--at", required=True)
    p.add_argument("--text", required=True)
    p.add_argument("--reply-to", type=int)
    p.add_argument("--until")
    p = sub.add_parser("list")
    p.add_argument("--all", action="store_true")
    sub.add_parser("cancel").add_argument("id")
    sub.add_parser("due")
    for name in ("watch", "test"):
        p = sub.add_parser(name)
        p.add_argument("--topic", type=int, required=True)
        if name == "watch":
            p.add_argument("--every", type=int, default=30)
    a = ap.parse_args()
    try:
        if a.cmd == "add":
            print(add(a.at, a.text, a.reply_to, a.until))
        elif a.cmd == "list":
            for r in listing(a.all):
                print("  ".join([r["id"], r["at"]] + ([r["status"]] if a.all else []) + [r["text"]]))
        elif a.cmd == "cancel":
            cancel(a.id)
            print(f"cancelled {a.id}")
        elif a.cmd == "due":
            for r, action in due():
                print(f"{r['id']}  {r['at']}  {action}  {r['text']}")
        elif a.cmd == "test":
            token()
            print(f"posted message {send('🔧 Prueba de los recordatorios de Joy: si ves este mensaje, quedó bien configurado.', a.topic)} in topic {a.topic}")
        else:
            token()
            watch(a.topic, a.every)
    except ReminderError as e:
        print(f"STOP -- {scrub(str(e))}")
        sys.exit(1)


if __name__ == "__main__":
    main()
