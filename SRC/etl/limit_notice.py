#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Erwin's out-of-usage notice. When Claude's usage limit stops the
Erwin's Telegram session, the model cannot answer, so Beto and Ana
saw nothing at all (2026-09-26: a reply at 1:58 a. m. waited until 3:12).
This runs as the session's StopFailure hook instead: no model, just the
bot. It answers the Telegram message that hit the limit, in its thread,
with when Erwin will be back. The session itself answers once
the limit resets, as it already did.

    (hook) python SRC/etl/limit_notice.py        # the hook's JSON on stdin
    python SRC/etl/limit_notice.py --dry-run < hook.json

It is registered only on Beto's PC, in .claude/settings.local.json (the
Erwin's cwd is the clone; see CLAUDE.md). In any other session the
last message is not from Telegram, so it does nothing. It never fails the
hook: whatever goes wrong is printed and it exits 0.
"""

import argparse
import datetime as dt
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import announce  # noqa: E402

# The errors that mean "out of usage", as Claude Code names them.
LIMITS = ("rate_limit", "billing_error")
_CHANNEL = re.compile(r'^\s*<channel source="plugin:telegram:telegram" chat_id="(-?\d+)" message_id="(\d+)"')
# "You've hit your session limit · resets 3:10am (America/La_Paz)"
_RESETS = re.compile(r"resets (?:([A-Z][a-z]{2} \d{1,2}), )?(\d{1,2})(?::(\d{2}))?\s*([ap]m)", re.I)
KEEP = 200
TAIL = 512 * 1024
MONTHS = dict(zip("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),
                  "ene feb mar abr may jun jul ago sep oct nov dic".split()))


def text_of(content):
    if isinstance(content, str):
        return content
    return "".join(part.get("text", "") for part in content or [] if isinstance(part, dict))


def last_telegram(transcript):
    """(chat_id, message_id) of the transcript's last message from a person,
    when it came from Telegram; else None. Only the transcript's tail is
    read: it grows for days, and a hook runs before every tool."""
    last = None
    try:
        with open(transcript, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            start = max(0, fh.tell() - TAIL)
            fh.seek(start)
            lines = fh.read().decode("utf-8", errors="replace").splitlines()
            for raw in lines[1:] if start else lines:
                try:
                    entry = json.loads(raw)
                except ValueError:
                    continue
                # Claude Code marks channel messages isMeta, so that flag
                # cannot be the test: what matters is the text.
                if entry.get("type") != "user":
                    continue
                message = entry.get("message") or {}
                content = message.get("content")
                # Tool results come back as user entries too: not a person.
                if isinstance(content, list) and any(isinstance(p, dict) and p.get("type") == "tool_result"
                                                     for p in content):
                    continue
                last = text_of(content)
    except (FileNotFoundError, TypeError):
        return None
    m = _CHANNEL.match(last or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def when_back(message):
    """The reset time from Claude Code's message, in Spanish, or None."""
    m = _RESETS.search(message or "")
    if not m:
        return None
    day, hour, minute, half = m.groups()
    at = f"{int(hour)}:{minute or '00'} {'a. m.' if half.lower() == 'am' else 'p. m.'}"
    if not day:
        return f"las {at}"
    month, date = day.split()
    return f"el {date} {MONTHS.get(month, month)} a las {at}"


def text(back):
    return ("⏳ Me quedé sin uso de Claude " + (f"hasta {back}" if back else "por ahora")
            + ". Ya tengo tu mensaje y te respondo en cuanto vuelva.").replace(". .", ".").replace("m..", "m.")


ERWIN_BOT_FOLDERS = ("erwin", "ymir", "planifesto")   # the bot folders that are Erwin's (channels/<name>)


def bot_suffix(env=os.environ):
    """"" for Erwin's bot, and "-<folder>" for any other bot (channels/ymir-admin
    gives "-ymir-admin"): the hooks run for every agent that has a bot, and
    each keeps its own state file, so one never reads another's message."""
    folder = env.get("TELEGRAM_STATE_DIR") or ""
    name = os.path.basename(os.path.normpath(folder)).lower() if folder else ""
    return "" if not name or name in ERWIN_BOT_FOLDERS else "-" + name


def state_path(env=os.environ):
    return os.path.join(announce.ymir_paths.division_dir("erwin"), f"limit_notices{bot_suffix(env)}.json")


def load_state():
    try:
        with open(state_path(), encoding="utf-8") as fh:
            return json.load(fh).get("answered", [])
    except (FileNotFoundError, ValueError):
        return []


def save_state(answered):
    path = state_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"about": "The Telegram messages already told Erwin is out of usage "
                            "(SRC/etl/limit_notice.py).", "answered": answered[-KEEP:]}, fh, indent=1)
        fh.write("\n")


def handle(hook, post=announce.send, dry_run=False):
    """What was done, as a line for the log."""
    if hook.get("hook_event_name") != "StopFailure" or hook.get("error") not in LIMITS:
        return "not a usage limit: nothing to do"
    found = last_telegram(hook.get("transcript_path"))
    if not found:
        return "the last message is not from Telegram: nothing to do"
    chat, message = found
    key = f"{chat}:{message}"
    answered = load_state()
    if key in answered:
        return f"message {key} was already told"
    body = text(when_back(hook.get("last_assistant_message")))
    if dry_run:
        return f"would reply to {key}: {body}"
    # The reply keeps it in the topic the message came from.
    post(body, None, reply_to=message, chat=chat)
    save_state(answered + [key])
    return f"replied to {key}"


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Erwin's out-of-usage notice: see the module docstring.")
    ap.add_argument("--dry-run", action="store_true", help="say what it would post, and post nothing")
    a = ap.parse_args()
    try:
        print(f"{dt.datetime.now():%Y-%m-%d %H:%M} limit notice: "
              + handle(json.loads(sys.stdin.read() or "{}"), dry_run=a.dry_run))
    except Exception as e:  # a hook must never break the session
        print(f"limit notice not sent -- {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
