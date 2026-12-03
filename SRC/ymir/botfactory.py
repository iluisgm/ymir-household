# -*- coding: utf-8 -*-
"""
Make a new agent's Telegram bot through Ymir's own bot, with no model.

Telegram's Bot API 10.0 lets a bot create bots it manages. Ymir's bot sends the
user a reply-keyboard button (KeyboardButtonRequestManagedBot); the user taps
it and names the bot; Telegram tells Ymir's bot (update `managed_bot`, and a
`managed_bot_created` service message), and `getManagedBotToken` gives the new
bot's token. That token goes into {channels}/<agent-id>/.env and nowhere else.

    python SRC/ymir/botfactory.py create <agent-id> --to <telegram user id>
                                   [--name "Display name"] [--username suggested_bot]

Run it with the ymir-agent service STOPPED (`python ymir.py stop ymir-agent`):
Telegram allows one getUpdates consumer per token and the Telegram plugin of
ymir-agent is that consumer. Start her again afterwards.

It prints the new bot's @username and numeric id, and nothing else on stdout.
No token (Ymir's or the new one) is ever printed, logged or put in an error.
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)  # so `ymir` is the package, not the repo's ymir.py
from ymir import registry as reg  # noqa: E402

API = "https://api.telegram.org"
ADMIN_FOLDER = "ymir-admin"
ALIVE = ("starting", "running", "stopping", "waiting", "blocked")  # states in which her plugin can poll
WAIT_S = 600          # how long the user has to tap the button
LONG_POLL_S = 25      # one getUpdates call
UPDATES = ["message", "managed_bot"]
TOKEN_SHAPE = re.compile(r"\d{5,}:[A-Za-z0-9_-]{20,}")


class FactoryError(Exception):
    pass


def scrub(text, secrets=()):
    """Take every known token, and anything shaped like one, out of a message."""
    text = str(text)
    for s in secrets:
        if s:
            text = text.replace(s, "<token>")
    return TOKEN_SHAPE.sub("<token>", text)


# ------------------------------------------------------------------ HTTP layer
def urlopen_post(url, body, timeout):
    """The real transport: POST form data, return (status, body bytes)."""
    request = urllib.request.Request(url, data=body)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


class BotApi:
    """Bot API calls over an injectable transport: opener(url, body, timeout) -> (status, bytes)."""

    def __init__(self, opener=urlopen_post):
        self.opener = opener
        self.secrets = set()

    def call(self, token, method, params=None, timeout=30):
        self.secrets.add(token)
        data = {k: (json.dumps(v) if isinstance(v, (dict, list, bool)) else v)
                for k, v in (params or {}).items() if v is not None}
        status = 0
        try:
            status, raw = self.opener(f"{API}/bot{token}/{method}", urllib.parse.urlencode(data).encode(), timeout)
            body = json.loads(raw.decode("utf-8"))
        except (urllib.error.URLError, OSError) as e:
            raise FactoryError(f"Telegram could not be reached ({method}): " + scrub(e, self.secrets)) from None
        except ValueError:
            raise FactoryError(f"Telegram answered {method} with something that is not JSON (HTTP {status})") from None
        if not body.get("ok"):
            raise FactoryError(f"Telegram refused {method} (HTTP {status}): "
                               + scrub(body.get("description"), self.secrets))
        return body["result"]


# ------------------------------------------------------------------ the checks
def read_token(path):
    try:
        with open(path, encoding="utf-8-sig") as fh:
            for raw in fh:
                name, _, value = raw.strip().partition("=")
                if name == "TELEGRAM_BOT_TOKEN" and value.strip():
                    return value.strip()
    except FileNotFoundError:
        pass
    raise FactoryError(f"no TELEGRAM_BOT_TOKEN in {path}")


def control_status(port, timeout=3):
    """Ymir's /status, or None when nothing answers (Ymir is not running)."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/status", timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return None


def agent_running(status):
    for s in (status or {}).get("services", []):
        if s.get("id") == "ymir-agent" and s.get("state") in ALIVE:
            return s["state"]
    return None


def _control_port():
    try:
        return reg.load().control_port
    except Exception:  # noqa: BLE001
        return reg.DEFAULT_CONTROL_PORT


# ------------------------------------------------------------------ the flow
def found_bot(update, user_id):
    """The managed bot (a User) in an update, if the user we asked made it."""
    mb = update.get("managed_bot")
    if mb and (mb.get("user") or {}).get("id") == user_id and mb.get("bot"):
        return mb["bot"]
    msg = update.get("message") or {}
    if (msg.get("from") or {}).get("id") == user_id and (msg.get("managed_bot_created") or {}).get("bot"):
        return msg["managed_bot_created"]["bot"]
    return None


def create(agent_id, user_id, name=None, username=None, channels=None, api=None, status_fn=None,
           clock=time.monotonic, wait_s=WAIT_S, long_poll_s=LONG_POLL_S):
    """Make the bot and write its .env. Returns (username, id)."""
    if not reg.ID.match(agent_id):
        raise FactoryError(f"'{agent_id}' is not an agent id (lowercase letters, digits and hyphens)")
    api = api or BotApi()
    channels = channels or reg.places(reg.read_config())["channels"]
    status_fn = status_fn or (lambda: control_status(_control_port()))

    state = agent_running(status_fn())
    if state:
        raise FactoryError(f"ymir-agent is {state}: her Telegram plugin is polling Ymir's bot and Telegram allows "
                           "one consumer. Run `python ymir.py stop ymir-agent` first, and start her again after.")
    target = os.path.join(channels, agent_id, ".env")
    if os.path.exists(target):
        raise FactoryError(f"{target} already exists: that agent has a bot. Nothing was changed.")
    admin = read_token(os.path.join(channels, ADMIN_FOLDER, ".env"))

    label = name or agent_id.replace("-", " ").title()
    request = {"request_id": 1, "suggested_name": label}
    if username:
        request["suggested_username"] = username
    button = {"text": f"Crear el bot de {label}", "request_managed_bot": request}
    api.call(admin, "sendMessage", {
        "chat_id": user_id, "text": f"Toca el botón para crear el bot de {label}.",
        "reply_markup": {"keyboard": [[button]], "one_time_keyboard": True, "resize_keyboard": True}})

    deadline = clock() + wait_s
    offset, bot = None, None
    while bot is None:
        if clock() >= deadline:
            try:
                api.call(admin, "sendMessage", {"chat_id": user_id, "text": "Se acabó el tiempo; no se creó el bot.",
                                                "reply_markup": {"remove_keyboard": True}})
            except FactoryError:
                pass
            raise FactoryError(f"nobody created the bot within {wait_s // 60} minutes. Nothing was written.")
        updates = api.call(admin, "getUpdates", {"offset": offset, "timeout": long_poll_s,
                                                 "allowed_updates": UPDATES}, timeout=long_poll_s + 15)
        for u in updates:
            offset = u["update_id"] + 1
            bot = bot or found_bot(u, user_id)
    api.call(admin, "getUpdates", {"offset": offset, "timeout": 0, "allowed_updates": UPDATES})  # acknowledge

    new = api.call(admin, "getManagedBotToken", {"user_id": bot["id"]})
    api.secrets.add(new)
    me = api.call(new, "getMe")
    if me.get("id") != bot["id"]:
        raise FactoryError("the token fetched does not belong to the bot that was created. Nothing was written.")

    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"TELEGRAM_BOT_TOKEN={new}\n")
    try:
        api.call(admin, "sendMessage", {"chat_id": user_id, "text": f"Listo: @{me.get('username')} está creado.",
                                        "reply_markup": {"remove_keyboard": True}})
    except FactoryError:
        pass  # the bot exists and its .env is written; a lost courtesy message is not a failure
    return me.get("username"), me["id"]


def main(argv=None, **kwargs):
    ap = argparse.ArgumentParser(description="Create a new agent's Telegram bot through Ymir's bot.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("agent_id")
    c.add_argument("--to", type=int, required=True, help="the Telegram user id who will tap the button")
    c.add_argument("--name", help="display name suggested for the bot")
    c.add_argument("--username", help="username suggested for the bot (must end in 'bot')")
    args = ap.parse_args(argv)
    try:
        username, bot_id = create(args.agent_id, args.to, args.name, args.username, **kwargs)
    except FactoryError as e:
        print(f"botfactory: {scrub(e)}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("botfactory: interrupted. Nothing was written.", file=sys.stderr)
        return 1
    print(f"@{username} {bot_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
