#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Erwin's working signal: the bot's reaction on the Telegram message
it is answering, so Beto and Ana can see it heard them and is at work
(2026-09-26: a 3-minute write looked like silence). No model runs
here, and it never shows what Erwin is doing, only how far along:

    👀  heard: set by the Telegram plugin on arrival (ackReaction in
        access.json), before the model sees the message, so it shows even
        when usage is out;
    ✍   working: set here before the first tool of the turn;
    👌  done: set here when the turn ends;
    😴  out of usage: set here on a usage limit (limit_notice.py answers too).

It runs as Erwin's PreToolUse, Stop and StopFailure hooks, in the
background (async), registered only on Beto's PC in the clone's
.claude/settings.local.json. It acts only in a session that has
TELEGRAM_STATE_DIR: Erwin's service, and any other agent with a bot (Ymir's),
each with a state file of its own (limit_notice.bot_suffix). It prints
nothing and always exits 0, so it can never block a tool.

    (hook) python SRC/etl/working_signal.py     # the hook's JSON on stdin
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import announce  # noqa: E402
import limit_notice  # noqa: E402

WORKING, DONE, SLEEPING = "✍", "👌", "😴"  # ✍ without its variation selector: Telegram's list has it bare


def state_path(env=os.environ):
    return os.path.join(announce.ymir_paths.division_dir("erwin"), f"working_signal{limit_notice.bot_suffix(env)}.json")


def load_state(env=os.environ):
    try:
        with open(state_path(env), encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, ValueError):
        return {}


def save_state(state, env=os.environ):
    path = state_path(env)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".partial"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(dict(state, about="The Telegram message Erwin is on, and its reaction "
                                    "(SRC/etl/working_signal.py)."), fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, path)


def handle(hook, react=announce.react, env=os.environ):
    """What was done, for the tests; the hook itself prints nothing."""
    if not env.get("TELEGRAM_STATE_DIR"):
        return "not Erwin's session"
    event = hook.get("hook_event_name")
    if event == "StopFailure" and hook.get("error") not in limit_notice.LIMITS:
        return "not a usage limit"
    emoji = {"PreToolUse": WORKING, "Stop": DONE, "StopFailure": SLEEPING}.get(event)
    if not emoji:
        return "not a hook it handles"
    state = load_state(env)
    found = limit_notice.last_telegram(hook.get("transcript_path"))
    # After a usage limit resets, the session carries on without a new
    # message: the one it is on is still the one in the state.
    target = list(found) if found else (state.get("on") if state.get("reaction") in (WORKING, SLEEPING) else None)
    if not target:
        return "no Telegram message in hand"
    if state.get("on") == target and state.get("reaction") == emoji:
        return "already so"
    if emoji == WORKING and state.get("on") == target and state.get("reaction") == DONE:
        # The last word of a turn can still use a tool after Stop: never undo 👌.
        return "already done"
    react(target[0], target[1], emoji)
    save_state({"on": target, "reaction": emoji}, env)
    return f"{emoji} on {target[0]}:{target[1]}"


def main():
    try:
        handle(json.loads(sys.stdin.read() or "{}"))
    except Exception:  # a hook must never break the session, nor speak in it
        pass


if __name__ == "__main__":
    main()
