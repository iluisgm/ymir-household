#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
The tray: how Ymir's divisions pass each other information
(YMIR.md, *Notices*).

A notice is a small JSON file of checked fields, never prose. The sending
division leaves it in TRAY/<receiving division>/new/, in the data half
(OneDrive, never git). The receiver checks it again, brings it to Beto or
Ana as a proposal, and closes it into done/ or rejected/ with a note.

    python3 SRC/center/tray.py list erwin            # what is waiting for a division
    python3 SRC/center/tray.py show erwin <id>       # one notice, checked
    python3 SRC/center/tray.py check <file.json>     # does a notice file check out?
    python3 SRC/center/tray.py close erwin <id> done "Oct row 52"

Every field is checked on the way in (put) and again on the way out
(pending, show), because a notice can start in the outside world: a bank
email is written by whoever sent it. A notice that does not check out is
never trusted and never closed as done; it waits for Beto or Ana.
"""

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import tempfile
from decimal import Decimal, InvalidOperation

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)
import ymir_paths  # noqa: E402

DIVISIONS = ("joy", "erwin")
# Notices already on disk say "secretary" and "accountant", the divisions' old
# names, and the commands still take them, so both are read as the new names
# (ymir_paths.LEGACY_DIVISIONS; they go with the fallback after the cutover).
# New notices use the new names.
# Each kind of notice travels in one direction only.
KINDS = {"card_charge": ("joy", "erwin"),
         # A reversal the bank reported, with the id of the charge notice it
         # cancels, or null when that charge was not found.
         "card_reversal": ("joy", "erwin"),
         # A bank email Joy could not read, or could not prove came
         # from the bank. Only the fact travels, never the email's text.
         "unread_email": ("joy", "erwin"),
         # A card's monthly statement, read and checked by Joy:
         # its dates and balances here, its rows in the statement file it
         # names (statements.py, in the data half).
         "card_statement": ("joy", "erwin")}
UNREAD = ("unreadable", "not_proven")
BANKS = ("BHD", "Qik")
CURRENCIES = ("DOP", "USD")
MAX_AMOUNT = Decimal("1000000")
MAX_MERCHANT = 80
MAX_NOTE = 200

FIELDS = {"id", "from", "to", "kind", "created", "source", "data"}
REF = re.compile(r"^[0-9a-f]{12}$")
# The id is also the file name, so no ':' -- Windows refuses it.
ID = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}-[0-9a-f]{6}$")
CARD = re.compile(r"^\d{4}$")
STATEMENT = re.compile(r"^(BHD|Qik)-\d{4}-\d{4}-\d{2}-\d{2}$")
BALANCES = ("previous", "closing", "minimum")


class NoticeError(ValueError):
    pass


def division_of(name):
    """A division's current name, whichever of its names was given. Anything
    that is not a division comes back as it is (hashable ones only)."""
    return ymir_paths.division_name(name) if isinstance(name, str) else name


def now():
    return dt.datetime.now().astimezone()


def ref_of(identity):
    """A short reference: 12 hex digits of the SHA-256 of what identifies
    something. For a charge, the reader passes the charge itself (bank, card,
    amount, time, merchant: charges.charge_ref), so the same charge has the
    same reference however it arrives and in whichever email lists it. The
    notice and the ledger's REF. BOT column carry it."""
    text = str(identity).strip().strip("<>").strip()
    if not text:
        raise NoticeError("a reference needs something to identify")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def card_charge(ref, received, bank, card, amount, currency, merchant, when, created=None):
    """A card-charge notice from Joy to Erwin. Not checked
    here: put() checks it."""
    created = created or now()
    return {
        "id": f"{created:%Y-%m-%d_%H%M%S}-{str(ref)[:6]}",
        "from": "joy", "to": "erwin", "kind": "card_charge",
        "created": created.isoformat(timespec="seconds"),
        "source": {"type": "email", "ref": ref, "received": received},
        "data": {"bank": bank, "card": card, "amount": amount, "currency": currency,
                 "merchant": merchant, "when": when},
    }


def card_reversal(ref, received, bank, card, amount, currency, merchant, when, cancels, created=None):
    """A reversal notice: the charge's six fields as the bank reported the
    reversal, and the id of the charge notice it cancels, or None."""
    n = card_charge(ref, received, bank, card, amount, currency, merchant, when, created)
    n["kind"] = "card_reversal"
    n["data"]["cancels"] = cancels
    return n


def unread_email(ref, received, bank, problem, created=None):
    """A notice that a bank email could not be read or proven: which bank,
    if known, and which problem. Nothing of the email's text."""
    created = created or now()
    return {
        "id": f"{created:%Y-%m-%d_%H%M%S}-{str(ref)[:6]}",
        "from": "joy", "to": "erwin", "kind": "unread_email",
        "created": created.isoformat(timespec="seconds"),
        "source": {"type": "email", "ref": ref, "received": received},
        "data": {"bank": bank, "problem": problem},
    }


def card_statement(ref, received, bank, card, cut, due, balances, statement, created=None):
    """A statement notice: the card, its cut and due dates, and for each
    currency the previous and closing balances and the minimum, as
    {"DOP": {"previous": .., "closing": .., "minimum": ..}}. statement
    names the file its rows are in."""
    created = created or now()
    return {
        "id": f"{created:%Y-%m-%d_%H%M%S}-{str(ref)[:6]}",
        "from": "joy", "to": "erwin", "kind": "card_statement",
        "created": created.isoformat(timespec="seconds"),
        "source": {"type": "email", "ref": ref, "received": received},
        "data": {"bank": bank, "card": card, "cut": cut, "due": due, "balances": balances,
                 "statement": statement},
    }


# --------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------

def _timestamp(value, what):
    if not isinstance(value, str):
        return f"{what} is not a date-time"
    try:
        t = dt.datetime.fromisoformat(value)
    except ValueError:
        return f"{what} is not an ISO 8601 date-time: {value!r}"
    if t.tzinfo is None:
        return f"{what} has no UTC offset: {value!r}"
    return None


def _text(value, what, limit):
    if not isinstance(value, str) or not value.strip():
        return f"{what} is empty"
    if len(value) > limit:
        return f"{what} is longer than {limit} characters"
    if not value.isprintable():
        return f"{what} holds a control or invisible character"
    return None


def _amount(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "data.amount is not a number"
    try:
        d = Decimal(str(value))
    except InvalidOperation:
        return "data.amount is not a number"
    if not d.is_finite():
        return "data.amount is not a finite number"
    if d <= 0:
        return "data.amount is not positive"
    if d > MAX_AMOUNT:
        return f"data.amount is above {MAX_AMOUNT:,}"
    if d != d.quantize(Decimal("0.01")):
        return "data.amount has more than two decimals"
    return None


def _card_charge_problems(data):
    need = {"bank", "card", "amount", "currency", "merchant", "when"}
    if not isinstance(data, dict) or set(data) != need:
        return ["data needs exactly " + ", ".join(sorted(need))]
    out = []
    if not isinstance(data["bank"], str) or data["bank"] not in BANKS:
        out.append(f"data.bank {data['bank']!r} is not one of {', '.join(BANKS)}")
    if not (isinstance(data["card"], str) and CARD.match(data["card"])):
        out.append("data.card is not the card's last four digits")
    if not isinstance(data["currency"], str) or data["currency"] not in CURRENCIES:
        out.append(f"data.currency {data['currency']!r} is not one of {', '.join(CURRENCIES)}")
    for p in (_amount(data["amount"]), _text(data["merchant"], "data.merchant", MAX_MERCHANT),
              _timestamp(data["when"], "data.when")):
        if p:
            out.append(p)
    return out


def _card_reversal_problems(data):
    if not isinstance(data, dict) or "cancels" not in data:
        return ["data needs the charge's fields and cancels"]
    out = _card_charge_problems({k: v for k, v in data.items() if k != "cancels"})
    c = data["cancels"]
    if c is not None and not (isinstance(c, str) and ID.match(c)):
        out.append("data.cancels is neither null nor a notice id")
    return out


def _unread_problems(data):
    if not isinstance(data, dict) or set(data) != {"bank", "problem"}:
        return ["data needs exactly bank, problem"]
    out = []
    if data["bank"] is not None and data["bank"] not in BANKS:
        out.append(f"data.bank {data['bank']!r} is neither null nor one of {', '.join(BANKS)}")
    if data["problem"] not in UNREAD:
        out.append(f"data.problem {data['problem']!r} is not one of {', '.join(UNREAD)}")
    return out


def _day(value, what):
    try:
        dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        return f"{what} is not a date like 2026-10-15"
    return None if len(value) == 10 else f"{what} is not a date like 2026-10-15"


def _balance(value, what):
    """A balance can be zero or negative (money in the card's favour)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return f"{what} is not a number"
    d = Decimal(str(value))
    if not d.is_finite() or abs(d) > MAX_AMOUNT or d != d.quantize(Decimal("0.01")):
        return f"{what} is not an amount"
    return None


def _card_statement_problems(data):
    need = {"bank", "card", "cut", "due", "balances", "statement"}
    if not isinstance(data, dict) or set(data) != need:
        return ["data needs exactly " + ", ".join(sorted(need))]
    out = []
    if data["bank"] not in BANKS:
        out.append(f"data.bank {data['bank']!r} is not one of {', '.join(BANKS)}")
    if not (isinstance(data["card"], str) and CARD.match(data["card"])):
        out.append("data.card is not the card's last four digits")
    out += [p for p in (_day(data["cut"], "data.cut"), _day(data["due"], "data.due")) if p]
    if not out and data["due"] <= data["cut"]:
        out.append("data.due is not after data.cut")
    b = data["balances"]
    if not isinstance(b, dict) or not b or not set(b) <= set(CURRENCIES):
        out.append(f"data.balances needs one or both of {', '.join(CURRENCIES)}")
    else:
        for c, v in b.items():
            if not isinstance(v, dict) or set(v) != set(BALANCES):
                out.append(f"data.balances.{c} needs exactly " + ", ".join(BALANCES))
            else:
                out += [p for k in BALANCES for p in [_balance(v[k], f"data.balances.{c}.{k}")] if p]
    s = data["statement"]
    if not (isinstance(s, str) and STATEMENT.match(s)):
        out.append("data.statement is not a statement's name, like Qik-1234-2026-10-15")
    elif not out and s != f"{data['bank']}-{data['card']}-{data['cut']}":
        out.append("data.statement does not name this bank, card and cut")
    return out


def _closed_problems(closed):
    need = {"status", "note", "when", "by"}
    if not isinstance(closed, dict) or set(closed) != need:
        return ["closed needs exactly " + ", ".join(sorted(need))]
    out = []
    if closed["status"] not in ("done", "rejected"):
        out.append(f"closed.status {closed['status']!r} is not done or rejected")
    if not isinstance(closed["by"], str) or division_of(closed["by"]) not in DIVISIONS:
        out.append(f"closed.by {closed['by']!r} is not a division")
    for p in (_text(closed["note"], "closed.note", MAX_NOTE), _timestamp(closed["when"], "closed.when")):
        if p:
            out.append(p)
    return out


def problems(notice):
    """Everything wrong with a notice, as short lines. Empty when it checks out."""
    if not isinstance(notice, dict):
        return ["a notice is a JSON object"]
    out = []
    missing = sorted(FIELDS - set(notice))
    extra = sorted(set(notice) - FIELDS - {"closed"})
    if missing:
        out.append("missing " + ", ".join(missing))
    if extra:
        out.append("unexpected " + ", ".join(extra))
    if missing:
        return out

    kind, frm, to = notice["kind"], notice["from"], notice["to"]
    if not isinstance(kind, str) or kind not in KINDS:
        out.append(f"unknown kind {kind!r}")
    elif (division_of(frm), division_of(to)) != KINDS[kind]:
        out.append(f"a {kind} goes from {KINDS[kind][0]} to {KINDS[kind][1]}, not from {frm!r} to {to!r}")

    src = notice["source"]
    ref = None
    if not isinstance(src, dict) or set(src) != {"type", "ref", "received"}:
        out.append("source needs exactly type, ref and received")
    else:
        if src["type"] != "email":
            out.append(f"source.type {src['type']!r} is not 'email'")
        if isinstance(src["ref"], str) and REF.match(src["ref"]):
            ref = src["ref"]
        else:
            out.append("source.ref is not 12 hex digits")
        p = _timestamp(src["received"], "source.received")
        if p:
            out.append(p)

    nid = notice["id"]
    if not (isinstance(nid, str) and ID.match(nid)):
        out.append("id is not like 2026-09-23_140512-3f9a1c")
    elif ref and not nid.endswith("-" + ref[:6]):
        out.append("id does not end with the first six digits of source.ref")
    p = _timestamp(notice["created"], "created")
    if p:
        out.append(p)

    if kind == "card_charge":
        out += _card_charge_problems(notice["data"])
    elif kind == "card_reversal":
        out += _card_reversal_problems(notice["data"])
    elif kind == "unread_email":
        out += _unread_problems(notice["data"])
    elif kind == "card_statement":
        out += _card_statement_problems(notice["data"])
    if "closed" in notice:
        out += _closed_problems(notice["closed"])
    return out


# --------------------------------------------------------------------------
# The tray on disk
# --------------------------------------------------------------------------

def folder(division, state="new"):
    if division_of(division) not in DIVISIONS:
        raise NoticeError(f"no division named {division!r}")
    if state not in ("new", "done", "rejected"):
        raise NoticeError(f"no tray state named {state!r}")
    # TRAY/erwin, or TRAY/erwin until the cutover (ymir_paths.py).
    path = os.path.join(ymir_paths.tray_division_dir(division_of(division)), state)
    os.makedirs(path, exist_ok=True)
    return path


def _write(path, notice):
    # Written beside its final name and renamed into place, so a half-written
    # notice never carries a notice's name.
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".partial-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(notice, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def notices(division, states=("new", "done", "rejected")):
    """(state, path, notice or None, problems) for every notice file in a
    division's tray. A file that is unreadable, misnamed or misaddressed is
    listed with that as its problem, never skipped."""
    out = []
    for state in states:
        d = folder(division, state)
        for name in sorted(os.listdir(d)):
            if name.startswith(".") or not name.endswith(".json"):
                continue
            path = os.path.join(d, name)
            try:
                n = _read(path)
            except (OSError, ValueError) as e:
                out.append((state, path, None, [f"unreadable: {e}"]))
                continue
            bad = problems(n)
            if not bad and name != n["id"] + ".json":
                bad = [f"the file name {name} does not match its id {n['id']}"]
            if not bad and division_of(n["to"]) != division_of(division):
                bad = [f"addressed to {n['to']!r} but found in {division!r}'s tray"]
            out.append((state, path, n, bad))
    return out


def by_ref(division, ref):
    """(state, id) of the notice in a division's tray with this reference,
    or None."""
    for state, path, n, _ in notices(division):
        src = n.get("source") if isinstance(n, dict) else None
        if isinstance(src, dict) and src.get("ref") == ref:
            return state, os.path.basename(path)[:-len(".json")]
    return None


def put(notice):
    """Check a notice and leave it in its division's new/. Returns its path."""
    bad = problems(notice)
    if bad:
        raise NoticeError("; ".join(bad))
    if "closed" in notice:
        raise NoticeError("a new notice cannot already be closed")
    ref = notice["source"]["ref"]
    for state, path, n, _ in notices(notice["to"]):
        src = n.get("source") if isinstance(n, dict) else None
        if isinstance(src, dict) and src.get("ref") == ref:
            raise NoticeError(f"reference {ref} already has a notice ({state}/{os.path.basename(path)})")
    path = os.path.join(folder(notice["to"]), notice["id"] + ".json")
    if os.path.exists(path):
        raise NoticeError(f"a notice named {notice['id']} already exists")
    _write(path, notice)
    return path


def pending(division):
    """The notices waiting in a division's new/, as (path, notice, problems).
    Problems is empty when the notice checks out."""
    closed = {os.path.basename(p) for _, p, _, _ in notices(division, ("done", "rejected"))}
    return [(p, n, bad) for _, p, n, bad in notices(division, ("new",))
            if os.path.basename(p) not in closed]


def find(division, nid):
    """(state, notice) for a notice id in any of a division's folders, or
    (None, None). A closed copy wins over one still in new/."""
    for state in ("done", "rejected", "new"):
        path = os.path.join(folder(division, state), f"{nid}.json")
        if os.path.exists(path):
            return state, _read(path)
    return None, None


def close(division, nid, status, note, by=None):
    """Move a notice from new/ to done/ or rejected/, with a note saying what
    became of it. A notice that does not check out stays where it is."""
    if status not in ("done", "rejected"):
        raise NoticeError(f"a notice closes as done or rejected, not {status!r}")
    src = os.path.join(folder(division), f"{nid}.json")
    if not os.path.exists(src):
        raise NoticeError(f"no notice {nid} is waiting for {division}")
    n = _read(src)
    bad = problems(n)
    if bad:
        raise NoticeError(f"{nid} does not check out ({'; '.join(bad)}); it stays in new/ "
                          "for Beto or Ana to look at")
    n["closed"] = {"status": status, "note": note, "when": now().isoformat(timespec="seconds"),
                   "by": by or division}
    bad = problems(n)
    if bad:
        raise NoticeError("; ".join(bad))
    dest = os.path.join(folder(division, status), f"{nid}.json")
    if os.path.exists(dest):
        raise NoticeError(f"{nid} is already {status}")
    _write(dest, n)
    os.remove(src)
    return dest


def summary(n):
    """One line for a notice, for a console or a message."""
    d = n.get("data") or {}
    if n.get("kind") in ("card_charge", "card_reversal"):
        line = (f"{n['id']}  {d['bank']} {d['card']}  {d['currency']} {d['amount']:,.2f}  "
                f"{d['merchant']}  {d['when'][:16].replace('T', ' ')}")
        if n["kind"] == "card_reversal":
            line += f"  REVERSAL, cancels {d['cancels'] or 'no charge found'}"
        return line
    if n.get("kind") == "unread_email":
        return (f"{n['id']}  UNREAD EMAIL  {d['bank'] or 'bank unknown'}  {d['problem']}  "
                f"received {n['source']['received'][:16].replace('T', ' ')}")
    if n.get("kind") == "card_statement":
        money = ", ".join(f"{c} {b['closing']:,.2f}" for c, b in d["balances"].items())
        return f"{n['id']}  STATEMENT  {d['bank']} {d['card']}  cut {d['cut']}, due {d['due']}  {money}"
    return f"{n.get('id')}  {n.get('kind')}"


# --------------------------------------------------------------------------

def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Ymir's tray: see the module docstring.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="what is waiting for a division").add_argument("division")
    p = sub.add_parser("show", help="one notice, checked")
    p.add_argument("division")
    p.add_argument("id")
    sub.add_parser("check", help="does a notice file check out?").add_argument("file")
    p = sub.add_parser("close", help="move a notice to done/ or rejected/")
    p.add_argument("division")
    p.add_argument("id")
    p.add_argument("status", choices=("done", "rejected"))
    p.add_argument("note")
    a = ap.parse_args()

    try:
        if a.cmd == "list":
            waiting = pending(a.division)
            for _, n, bad in waiting:
                print(("DOES NOT CHECK OUT  " + "; ".join(bad)) if bad else summary(n))
            print(f"\n{len(waiting)} waiting for {a.division}")
        elif a.cmd == "show":
            path = os.path.join(folder(a.division), f"{a.id}.json")
            if not os.path.exists(path):
                raise NoticeError(f"no notice {a.id} is waiting for {a.division}")
            n = _read(path)
            print(json.dumps(n, ensure_ascii=False, indent=1))
            bad = problems(n)
            print("\nDOES NOT CHECK OUT: " + "; ".join(bad) if bad else "\nCHECKS OUT")
            sys.exit(1 if bad else 0)
        elif a.cmd == "check":
            bad = problems(_read(a.file))
            print("DOES NOT CHECK OUT: " + "; ".join(bad) if bad else "CHECKS OUT")
            sys.exit(1 if bad else 0)
        elif a.cmd == "close":
            print(f"closed: {close(a.division, a.id, a.status, a.note)}")
    except NoticeError as e:
        print(f"STOP -- {e}")
        sys.exit(1)
    except (OSError, ValueError) as e:
        print(f"STOP -- {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
