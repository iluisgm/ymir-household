#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Erwin's announcer: it posts each new notice from Joy in
the Finance topic, with Erwin's own bot, without waiting to be
asked (YMIR.md, *Notices*). No model runs here. A charge's
message is exactly the one intake.py builds. Their reply ("sí", a
category, a concepto) goes to Erwin's Telegram session, which
writes after a yes as always (.claude/agents/erwin.md, *When you are
on Telegram*).

    python3 SRC/etl/announce.py test  --topic <id>    # one short message, to check the topic
    python3 SRC/etl/announce.py once  --topic <id>    # announce what is waiting, then stop
    python3 SRC/etl/announce.py watch --topic <id> [--every 60]

The topic is the Finance topic's number in the household group: the middle number of a
message link from it (t.me/c/1234567890/<topic>/<message>). The Telegram
plugin cannot start a message inside a topic, which is why this posts
through the Bot API itself.

It runs on Beto's PC, where the bot's token is: TELEGRAM_STATE_DIR/.env,
or ~/.claude/channels/erwin/.env (the old bot's channels/ymir, then channels/planifesto, as fallbacks). It reads the token and never prints
it. What it has announced is kept in DIVISIONS/erwin/announced.json,
so nothing is posted twice.

What it posts, for each kind of notice:
  * card_charge: the planned entry. The waiting charges are proposed in a
    row (intake.review), so their rows follow each other. The message ends
    with a "Ref." line: the notice id's last six characters.
  * card_reversal: when the charge it cancels is still waiting, it closes
    both and says the charge will not be recorded, as a reply to the
    charge's message. When the charge was already recorded, it asks
    whether to take the entry out, and leaves the reversal waiting for the
    Erwin's session. When no charge was found, it says so.
  * unread_email: that a bank email could not be read or proven, and to
    look in Joy's mailbox.
  * card_statement: the statement's balances, minimum and due date, its
    fees and interest, and how it compares with the ledger in numbers
    (reconcile.py). It asks for nothing, since any clear yes answers the
    latest proposal: the notice stays waiting for Erwin's
    session, which shows the detail and proposes the changes when asked.

Automatic recording (auto.py). A charge that matches a rule in
DIVISIONS/erwin/auto_rules.json and passes every check (the right category
for its year, an amount in the rule's band, no similar row already in that
month, no duplicate, no trip) is written without asking, through write.py,
at most one per round. The family gets one short line. A failed write is
tried again 10 minutes later, three times in all, and then posted as the
normal proposal with the reason, for Erwin's session to handle. Five
minutes after a write the announcer looks for the entry in the workbook, and
says something only when it is gone. What it has tried is in
DIVISIONS/erwin/auto_state.json. With no rules file, nothing changes.
"""

import argparse
import copy
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SRC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.dirname(SRC_ROOT), os.path.join(SRC_ROOT, "etl"), os.path.join(SRC_ROOT, "center")]
import auto  # noqa: E402
import intake  # noqa: E402
import merchants  # noqa: E402
import ymir_paths  # noqa: E402
import reconcile  # noqa: E402
import statements  # noqa: E402
import tray  # noqa: E402
import trips  # noqa: E402

HOME_GROUP = ymir_paths.household()["telegram_group"]  # the household group (ymir.config.json)
API = "https://api.telegram.org"
KEEP_DAYS = 60


class AnnounceError(RuntimeError):
    pass


def token():
    channels = os.path.join(os.path.expanduser("~"), ".claude", "channels")
    # Erwin's bot folder: channels/erwin since his own bot (2026-11-14);
    # channels/ymir and channels/planifesto held the old @old_household_bot.
    folder = os.environ.get("TELEGRAM_STATE_DIR") or next(
        (os.path.join(channels, n) for n in ("erwin", "ymir") if os.path.isdir(os.path.join(channels, n))),
        os.path.join(channels, "planifesto"))
    path = os.path.join(folder, ".env")
    try:
        with open(path, encoding="utf-8-sig") as fh:
            for raw in fh:
                name, _, value = raw.strip().partition("=")
                if name == "TELEGRAM_BOT_TOKEN" and value.strip():
                    return value.strip()
    except FileNotFoundError:
        pass
    raise AnnounceError(f"no TELEGRAM_BOT_TOKEN in {path}: the announcer runs on the PC with Erwin's bot")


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
        raise AnnounceError("Telegram could not be reached: " + str(e).replace(secret, "<token>")) from None
    if not body.get("ok"):
        raise AnnounceError(f"Telegram refused {method}: " + str(body.get("description")).replace(secret, "<token>"))
    return body["result"]


def send(text, topic, reply_to=None, chat=HOME_GROUP):
    """Post one message in the topic, and return its message id. With no
    topic, a reply lands in the thread of the message it answers."""
    data = {"chat_id": chat, "text": text}
    if topic:
        data["message_thread_id"] = topic
    if reply_to:
        data["reply_parameters"] = json.dumps({"message_id": reply_to, "allow_sending_without_reply": True})
    return call("sendMessage", data)["message_id"]


def react(chat, message, emoji, timeout=5):
    """Set the bot's one reaction on a message; no emoji clears it."""
    reaction = [{"type": "emoji", "emoji": emoji}] if emoji else []
    call("setMessageReaction", {"chat_id": chat, "message_id": message, "reaction": json.dumps(reaction)}, timeout)


def announced_path():
    return os.path.join(ymir_paths.division_dir("erwin"), "announced.json")


def load_announced():
    try:
        with open(announced_path(), encoding="utf-8") as fh:
            return json.load(fh).get("notices", {})
    except FileNotFoundError:
        return {}


def save_announced(announced):
    cutoff = dt.datetime.now().astimezone() - dt.timedelta(days=KEEP_DAYS)
    keep = {k: v for k, v in announced.items() if dt.datetime.fromisoformat(v["at"]) > cutoff}
    intake._write_json(announced_path(), {"about": "What the announcer has posted in Finance, by notice id, "
                                                   "so nothing is posted twice (SRC/etl/announce.py).",
                                          "notices": keep})


# --------------------------------------------------------------------------
# The messages, in Spanish: they are what Beto and Ana read
# --------------------------------------------------------------------------

def when_of(iso):
    return intake.fecha(dt.datetime.fromisoformat(iso).astimezone(intake.AST))


def where(books, ref):
    """(sheet, row) of the ledger row whose REF. BOT is ref, in any year's
    book, or None."""
    for book in intake.by_year(books).values():
        for sheet, s in book["sheets"].items():
            for row, cells in s["rows"].items():
                if cells.get("J") == ref:
                    return sheet, row
    return None


def reversal_text(n, state, recorded, cards, merchant_list):
    d = n["data"]
    card = intake.card_for(cards, d["bank"], d["card"])
    who = f"{d['bank']} de {card['owner']}" if card else f"{d['bank']} ···{d['card']}"
    best, _ = merchants.resolve(merchant_list, d["merchant"], merchants.cats.FIRST_YEAR - 1)
    lines = [f"↩️ {who} · {intake.money(d['amount'], d['currency'])} reversado",
             f"{best['concepto'] if best else d['merchant']} · {when_of(d['when'])}", ""]
    if state == "new":
        lines.append("El cargo todavía no estaba anotado, así que no lo anoto.")
    elif state == "done" and recorded:
        lines.append(f"Ese cargo ya está anotado en {recorded[0]}, fila {recorded[1]}. ¿Lo quito? "
                     "Responde «sí» a este mensaje.")
    elif state == "done":
        lines.append("Ese cargo se había cerrado, pero no lo encuentro en el Excel. Revísalo.")
    else:
        lines.append("No encuentro el cargo que se reversó. Revísalo.")
    return "\n".join(lines + [f"Ref. {n['id'][-6:]}"])


def unread_text(n):
    d = n["data"]
    bank = f"de {d['bank']}" if d["bank"] else "de un banco"
    when = when_of(n["source"]["received"])
    if d["problem"] == "unreadable":
        text = (f"⚠️ Llegó un correo {bank} que no pude leer ({when}). Puede ser un cargo: revísalo en el "
                "correo de la Secretaria.")
    else:
        text = (f"⚠️ Llegó un cargo {bank} que no pude comprobar que venga del banco ({when}). No lo anoto: "
                "revísalo en el correo de la Secretaria.")
    return f"{text}\nRef. {n['id'][-6:]}"


def plural(n, one, many):
    return f"{n} {one if n == 1 else many}"


def statement_text(n, cards, compare=None):
    """What the statement says, in a few lines for a phone. compare gives
    reconcile.counts for it, or raises; a failure leaves the comparison out,
    never the message."""
    d = n["data"]
    card = intake.card_for(cards, d["bank"], d["card"])
    who = f"{d['bank']} de {card['owner']} (···{d['card']})" if card else f"{d['bank']} ···{d['card']}"
    day = lambda iso: intake.fecha(dt.date.fromisoformat(iso), hour=False)  # noqa: E731
    both = lambda key: " + ".join(intake.money(b[key], c) for c, b in d["balances"].items())  # noqa: E731
    lines = [f"📄 Estado de cuenta · {who}", f"Corte {day(d['cut'])} · pagar a más tardar el {day(d['due'])}",
             f"Balance {both('closing')} · mínimo {both('minimum')}"]
    try:
        st = statements.load_statement(d["statement"])
    except (OSError, ValueError):
        st = None
    fees = {}
    for r in (st or {}).get("rows", []):
        if r["kind"] == "fee":
            fees[r["currency"]] = fees.get(r["currency"], 0) + float(r["amount"])
    if fees:
        lines.append("⚠️ Comisiones, mora e intereses: " + " + ".join(intake.money(v, c) for c, v in fees.items()))
    try:
        found = (compare or reconcile.counts)(st) if st else False
    except Exception as e:  # the comparison is a help, not the message
        print(f"could not compare {d['statement']} with the ledger -- {type(e).__name__}: {e}", flush=True)
        found = False
    if found is None:
        lines.append("Esta tarjeta no está en el Excel, así que no la comparo.")
    elif found:
        parts = [plural(found["matched"], "cargo cuadra", "cargos cuadran")]
        if found["differs"]:
            parts.append(plural(found["differs"], "tiene otro monto", "tienen otro monto"))
        if found["missing"]:
            parts.append(plural(found["missing"], "no está anotado", "no están anotados"))
        if found.get("in_tray"):
            parts.append(plural(found["in_tray"], "ya espera en la bandeja", "ya esperan en la bandeja"))
        if found["unmatched"]:
            parts.append(plural(found["unmatched"], "anotado no aparece", "anotados no aparecen"))
        if found["recorded_returns"]:
            parts.append(plural(found["recorded_returns"], "devolución de algo anotado",
                                "devoluciones de algo anotado"))
        lines.append("Comparado con el Excel: " + ", ".join(parts) + ".")
    lines.append("Pídanme el detalle cuando quieran.")
    return "\n".join(lines + [f"Ref. {n['id'][-6:]}"])


# --------------------------------------------------------------------------
# One round, and the service
# --------------------------------------------------------------------------

def announce_once(topic, post=send, read_book=None, merchant_list=None, cards=None, windows=None,
                  compare=None, defaults=None, trip_list=None, rules=None, writer=None, now=None):
    """Post what is waiting in Erwin's tray and has not been
    announced yet. Returns the notice ids it announced. Beto's 2027
    defaults and the trips are read from the data half unless given, so
    a 2027 charge is announced as `intake.py propose` would propose it.
    `rules` (auto.load_rules() unless given) and `writer` (auto.write) are
    for automatic recording; `now` is a datetime or a function giving one."""
    announced = load_announced()
    state = auto.load_state()
    moment = (now() if callable(now) else now) or dt.datetime.now(intake.AST)
    posted = []

    def remember(nid, message_id):
        announced[nid] = {"message": message_id, "at": dt.datetime.now().astimezone().isoformat(timespec="seconds")}
        save_announced(announced)
        posted.append(nid)

    def close(nid, status, note):
        try:
            tray.close("erwin", nid, status, note)
        except tray.NoticeError as e:  # the session may have closed it meanwhile
            print(f"could not close {nid}: {e}", flush=True)

    def keep(nid, **fields):
        state[nid] = {**state.get(nid, {}), **fields, "at": auto.stamp(moment)}
        auto.save_state(state, moment)

    # 1. Automatic entries written a few minutes ago: are they still in the
    # workbook? A content check, not a hash: another write meanwhile is no alarm.
    for nid, st in list(state.items()):
        due = auto.parse(st.get("recheck_at"))
        if st.get("status") != "written" or not due or due > moment:
            continue
        _, charge = tray.find("erwin", nid)
        try:
            cards = intake.load_cards() if cards is None else cards
            books = (read_book or (lambda: intake.read_books([charge] if charge else [], cards)))()
        except (OSError, intake.IntakeError) as e:  # try again next round
            print(f"could not recheck {nid} -- {type(e).__name__}: {e}", flush=True)
            continue
        if where(books, st["ref"]):
            keep(nid, status="checked")
        else:
            post(auto.lost_text(st.get("label", "un cargo"), nid), topic, (announced.get(nid) or {}).get("message"))
            keep(nid, status="lost")

    waiting, broken = [], []
    for path, n, bad in tray.pending("erwin"):
        if bad:
            broken.append(os.path.basename(path))
        else:
            waiting.append(n)
    fresh = [n for n in waiting if n["id"] not in announced]
    broken = [name for name in broken if name not in announced]
    if not fresh and not broken:
        return posted
    merchant_list = merchants.load() if merchant_list is None else merchant_list
    cards = intake.load_cards() if cards is None else cards
    needs_book = any(n["kind"] in ("card_charge", "card_reversal") for n in fresh)
    # Every year the waiting charges land in: 2026's Dic and 2027's Ene in December.
    book = (read_book or (lambda: intake.read_books(waiting, cards)))() if needs_book else None
    fresh_charges = [n for n in fresh if n["kind"] == "card_charge"]
    if fresh_charges:
        defaults = merchants.read_defaults() if defaults is None else defaults
        trip_list = trips.load() if trip_list is None else trip_list

    # 2. Fixed recurring charges with a rule: at most one write per round,
    # since the workbook changes with it. The rest wait for the next round,
    # out of the normal posting.
    handled, attempt = set(), None
    rules = auto.load_rules() if rules is None else rules
    for n in sorted(fresh_charges, key=lambda n: dt.datetime.fromisoformat(n["data"]["when"])):
        st = state.get(n["id"], {})
        if st.get("status") == "gave_up":
            continue
        if st.get("status") == "retrying" and (auto.parse(st.get("next_at")) or moment) > moment:
            handled.add(n["id"])
            continue
        rule = auto.rule_for(n, rules)
        if rule is None:
            continue
        p, why = auto.candidate(n, rule, book, merchant_list, cards, defaults, trip_list, windows)
        if p is None:
            print(f"{n['id']}: not automatic -- {why}", flush=True)
            continue
        handled.add(n["id"])
        attempt = attempt or (n, rule, p)
    if attempt:
        n, rule, p = attempt
        plan_path = os.path.join(intake.plans_dir(), f"{n['id']}.json")
        intake._write_json(plan_path, intake.write_plan(p))
        try:
            ok, error = (writer or auto.write)(plan_path)
        except Exception as e:  # noqa: BLE001 -- a crash is a failed attempt
            ok, error = False, f"{type(e).__name__}: {e}"
        if ok:
            close(n["id"], "done", f"{p['sheet']} row {p['row']}, recorded automatically")
            remember(n["id"], post(auto.success_text(p), topic))
            keep(n["id"], status="written", ref=p["ref"], recheck_at=auto.stamp(moment + auto.RECHECK_AFTER),
                 label=f"{intake.concepto_final(p)} · {auto.amount_text(p)}", error="")
            if not where(book, p["ref"]):  # the normal proposals below follow this row
                book = copy.deepcopy(book)
                intake.apply(book, p)
        else:
            attempts = state.get(n["id"], {}).get("attempts", 0) + 1
            print(f"{n['id']}: automatic write failed ({attempts}) -- {error}", flush=True)
            if attempts < auto.MAX_ATTEMPTS:
                keep(n["id"], status="retrying", attempts=attempts, error=error,
                     next_at=auto.stamp(moment + auto.RETRY_AFTER))
            else:
                remember(n["id"], post(auto.gave_up_text(p, error), topic))
                keep(n["id"], status="gave_up", attempts=attempts, error=error)

    # 3. Everything else, as ever.
    if any(n["id"] not in handled for n in fresh_charges):
        charges = [n for n in waiting if n["kind"] == "card_charge" and n["id"] not in handled]
        for p in intake.review(charges, book, merchant_list, cards, windows=windows,
                               defaults=defaults, trips=trip_list):
            if p["notice"] not in announced:
                remember(p["notice"], post(f"{intake.message(p)}\nRef. {p['notice'][-6:]}", topic))
    for n in fresh:
        if n["kind"] == "card_reversal":
            cancels = n["data"]["cancels"]
            state, charge = tray.find("erwin", cancels) if cancels else (None, None)
            if state == "rejected":
                close(n["id"], "done", f"cancels {cancels}, which was already rejected")
                remember(n["id"], None)
                continue
            recorded = where(book, charge["source"]["ref"]) if state == "done" else None
            reply_to = (announced.get(cancels) or {}).get("message") if cancels else None
            message_id = post(reversal_text(n, state, recorded, cards, merchant_list), topic, reply_to)
            if state == "new":
                close(cancels, "rejected", f"reversed by the bank: {n['id']}")
                close(n["id"], "done", f"cancelled {cancels}, which was still waiting")
            elif not recorded:
                close(n["id"], "done", "announced: no recorded charge found")
            remember(n["id"], message_id)
        elif n["kind"] == "unread_email":
            message_id = post(unread_text(n), topic)
            close(n["id"], "done", "announced in Finance")
            remember(n["id"], message_id)
        elif n["kind"] == "card_statement":
            remember(n["id"], post(statement_text(n, cards, compare), topic))
    for name in broken:
        remember(name, post("⚠️ Hay un aviso en la bandeja del Contador que no cuadra. Lo dejo ahí para "
                            "que lo revisen.", topic))
    return posted


def watch(topic, every=60):
    print(f"announcing in topic {topic} every {every} seconds", flush=True)
    while True:
        stamp = f"--- {dt.datetime.now(intake.AST):%Y-%m-%d %H:%M}"
        try:
            posted = announce_once(topic)
            if posted:
                print(f"{stamp} announced {', '.join(posted)}", flush=True)
        except Exception as e:  # a lost connection must not end the service
            print(f"{stamp} this round stopped -- {type(e).__name__}: {e}", flush=True)
        time.sleep(every)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Erwin's announcer: see the module docstring.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, text in (("test", "post one short message, to check the topic"),
                       ("once", "announce what is waiting, then stop"),
                       ("watch", "the service: announce every few seconds")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--topic", type=int, required=True, help="the Finance topic's number in the household group")
        if name == "watch":
            p.add_argument("--every", type=int, default=60, help="seconds between rounds")
    a = ap.parse_args()
    try:
        if a.cmd == "test":
            message_id = send("🔧 Prueba del anunciador del Contador: si ves este mensaje en este tema, "
                              "quedó bien configurado.", a.topic)
            print(f"posted message {message_id} in topic {a.topic}")
        elif a.cmd == "once":
            posted = announce_once(a.topic)
            print("announced " + ", ".join(posted) if posted else "nothing new to announce")
        else:
            watch(a.topic, a.every)
    except (AnnounceError, intake.IntakeError, tray.NoticeError) as e:
        print(f"STOP -- {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
