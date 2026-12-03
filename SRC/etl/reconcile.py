#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Erwin's reconciliation: a card statement Joy read
(SRC/joy/statements.py) checked against the ledger. Reads only; any
change it suggests is proposed and written as always, after a yes.

    python3 SRC/etl/reconcile.py <statement>      # such as Qik-1234-2026-10-15, or a notice id

What it reports, in this order:
  * matched: a statement row and a ledger row in that card's colour, with
    the same amount within a few days. Dollar rows match a ledger row
    whose concepto keeps the dollars (`Amazon US$45.00 @ 58.90`);
  * differs: the same merchant within a few days, an amount within 10%;
  * in the tray: a row whose charge notice is still waiting (or was
    rejected), so it is not proposed twice;
  * not in the ledger: spending on the statement nobody recorded. Fees and
    interest are spending too (`💳 Tarjeta de crédito`), so they are listed
    here, apart;
  * not on the statement: ledger rows in that card's colour dated inside
    the statement's period that no row matched. Those dated in its last
    few days are most likely on the next statement, so they are set apart;
  * not spending: payments, rewards (cashback, stars), returns and cash
    advances, never proposed as entries. A return names the charge it
    cancels when the statement has it, and warns when that charge is
    recorded;
  * Tarjetas: the card's row, beside what the statement says.

The bank posts by the day it applied a charge and the ledger places it by
the day it was made, so a statement's first rows can sit in the previous
month's sheet. Every sheet is searched, by colour and date, in the workbook
of the statement's cycle, and for an Ene cycle the year before's Dic too.
"""

import argparse
import datetime as dt
import os
import re
import sys
from decimal import Decimal

SRC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.dirname(SRC_ROOT), os.path.join(SRC_ROOT, "etl"), os.path.join(SRC_ROOT, "center"),
                os.path.join(SRC_ROOT, "joy")]
import cycles  # noqa: E402
import intake  # noqa: E402
import ymir_paths  # noqa: E402
import statements  # noqa: E402
import tray  # noqa: E402
from build_data import MONTHS  # noqa: E402

DAYS = 4          # how far a ledger date may be from the statement's
NEXT_DAYS = 3     # a ledger row this close to the cut may post after it
NEAR = Decimal("0.1")  # how far apart two amounts may be for "differs", as a share
SPENDING = ("purchase", "fee")
DOLLARS = re.compile(r"US\$\s*([\d,]+\.\d\d)")
WORD = re.compile(r"[a-z0-9]{3,}")
# Words in the banks' descriptions that say where, not who.
PLACE = {"santo", "domingo", "domingododom", "domingosddom", "santodomingo", "dodom", "dom", "distrito", "nac",
         "dist", "com", "www", "bill", "the"}


def _date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    return v if isinstance(v, dt.date) else None


def ledger(card, path=None):
    """Every ledger row whose amount is in this card's colour, from every
    month sheet: {"sheet", "row", "amount", "date", "concepto", "category"}."""
    import openpyxl
    from build_data import read_copy
    wb = openpyxl.load_workbook(read_copy(path or ymir_paths.current_workbook()), data_only=True)
    out = []
    for sheet in MONTHS:
        ws = wb[sheet]
        for r in range(32, ws.max_row + 1):
            cell = ws[f"E{r}"]
            amount = intake.number(cell.value)
            colour = cell.font.color
            if amount is None or cycles.card_of_colour(
                    colour.rgb if colour is not None and colour.type == "rgb" else None) != card:
                continue
            out.append({"sheet": sheet, "row": r, "amount": Decimal(f"{amount:.2f}"),
                        "date": _date(ws[f"F{r}"].value), "concepto": str(ws[f"H{r}"].value or ""),
                        "category": ws[f"B{r}"].value})
    out += [{"tarjetas": tarjetas(wb)}]
    return out


def statement_ledger(card, st):
    """ledger() for a statement: from the workbook of its cycle's year (the
    current one while that year's does not exist), plus the year before's
    Dic when the cycle is Ene, where its first rows can sit."""
    p = cycles.place(card, dt.date.fromisoformat(st["cut"]))
    path = ymir_paths.workbook_for_year(p.year) or ymir_paths.current_workbook()
    rows = ledger(card, path)
    before = ymir_paths.workbook_for_year(p.year - 1) if p.sheet == MONTHS[0] else None
    if before and before != path:
        rows = rows[:-1] + [r for r in ledger(card, before)[:-1] if r["sheet"] == MONTHS[-1]] + rows[-1:]
    return rows


def tarjetas(wb):
    """The Tarjetas lines as {"row", "card", "bank", "currency", "limit",
    "balance", "cut", "due", "minimum"}, from either layout. The new table
    (2027 on, redesign_cards.py) adds "last4" and "statementBalance", and
    its "balance" is today's (statement + charges since the cut − payments)."""
    import redesign_cards
    ws = wb["Tarjetas"]
    if redesign_cards.find_table(ws):
        return [{"row": ln["row"], "card": ln["label"], "bank": ln["bank"], "currency": ln["currency"],
                 "limit": ln["limit"], "balance": ln["balance"], "cut": ln["cutDay"], "due": ln["dueDay"],
                 "minimum": ln["minimum"], "last4": ln["last4"], "statementBalance": ln["statementBalance"]}
                for ln in redesign_cards.read_lines(ws)]
    rows = []
    for r in range(8, 23):
        b, c, d, e, f, g, h, i = (ws.cell(r, col).value for col in range(2, 10))
        if b:
            rows.append({"row": r, "card": b, "bank": c, "currency": d, "limit": e, "balance": f, "cut": g,
                         "due": h, "minimum": i})
    return rows


def tarjetas_row(rows, st, currency):
    """The Tarjetas row for this statement and currency: same bank and
    currency, then the same cut day and limit, as far as needed to leave
    one. None when none is left or several are."""
    cut = dt.date.fromisoformat(st["cut"]).day
    limit = Decimal(st["currencies"][currency]["limit"])
    found = [r for r in rows if r["bank"] == st["bank"] and r["currency"] == currency]
    by_last4 = [r for r in found if r.get("last4") and r["last4"] == st["card"]]
    if by_last4:                       # the new table knows the card by its last four
        return by_last4[0] if len(by_last4) == 1 else None
    # A line that belongs to another card's last four is never this one.
    found = [r for r in found if not r.get("last4") or r["last4"] == st["card"]]
    for test in (lambda r: r["cut"] == cut, lambda r: intake.number(r["limit"]) == float(limit)):
        if len(found) > 1:
            found = [r for r in found if test(r)]
    return found[0] if len(found) == 1 else None


def words(text):
    return set(WORD.findall(statements.plain(text).lower())) - PLACE


def _dollars(entry):
    m = DOLLARS.search(entry["concepto"])
    return Decimal(m.group(1).replace(",", "")) if m else None


def _close(r, e):
    return e["date"] is not None and abs((e["date"] - r["day"]).days) <= DAYS


def charge_notices():
    """(state, notice) for every card-charge notice in Erwin's tray."""
    return [(state, n) for state, _, n, _ in tray.notices("erwin") if n and n.get("kind") == "card_charge"]


def in_tray(r, st, notices):
    """(state, notice id) of the charge notice for this statement row, when
    one is waiting, was rejected or was closed: same bank, card, currency
    and amount, within DAYS. A statement comes days after the cut, so its
    last charges are often still waiting, and proposing them again would
    record them twice."""
    for state, n in notices:
        d = n["data"]
        when = dt.datetime.fromisoformat(d["when"]).date()
        if ((d["bank"], d["card"], d["currency"]) == (st["bank"], st["card"], r["currency"])
                and Decimal(str(d["amount"])) == r["amount"] and abs((when - r["day"]).days) <= DAYS):
            return state, n["id"]
    return None


def reconcile(st, rows, card, notices=()):
    """The report as a dict of lists (see the module docstring). rows is
    ledger(card), card the cycle key from the card map, notices
    charge_notices()."""
    cut = dt.date.fromisoformat(st["cut"])
    start = dt.date.fromisoformat(st["start"]) if st["start"] else cycles.place(card, cut).start
    book = [dict(e, used=False) for e in rows if "tarjetas" not in e]
    lines = [dict(r, amount=Decimal(r["amount"]), day=dt.date.fromisoformat(r["when"])) for r in st["rows"]]
    out = {"start": start, "matched": [], "differs": [], "missing": [], "in_tray": [], "fees": [], "next": [],
           "unmatched": [], "payments": [], "rewards": [], "returns": [], "cash": []}

    def take(r, test):
        found = [e for e in book if not e["used"] and _close(r, e) and test(e)]
        if not found:
            return None
        e = min(found, key=lambda e: (abs((e["date"] - r["day"]).days), -len(words(e["concepto"]) &
                                                                             words(r["description"]))))
        e["used"] = True
        return e

    def same(r):
        if r["currency"] == "USD":
            return lambda e: _dollars(e) == r["amount"]
        return lambda e: e["amount"] == r["amount"]

    # A return cancels the charge from the same merchant with the same
    # amount; failing that, it gives back part of one from that merchant.
    # A charge it cancels on this statement is not spending: it is still
    # looked for in the ledger, but only to say whether it was recorded.
    purchases = [c for c in lines if c["kind"] == "purchase"]
    cancelled = set()
    for r in [r for r in lines if r["kind"] in ("return", "credit")]:
        mine = [c for c in purchases if id(c) not in cancelled and c["currency"] == r["currency"]
                and abs((c["day"] - r["day"]).days) <= 30 and words(c["description"]) & words(r["description"])]
        whole = [c for c in mine if c["amount"] == -r["amount"]]
        part = [c for c in mine if c["amount"] > -r["amount"]]
        if whole:
            cancelled.add(id(whole[0]))
        r["cancels"], r["part_of"] = (whole or [None])[0], None if whole else (part or [None])[0]
    spending = [r for r in lines if r["kind"] in SPENDING or r["kind"] == "cash"]
    for r in spending:  # exact amounts first, so a near one cannot take an exact one's row
        e = take(r, same(r))
        if e:
            out["matched"].append((r, e))
    matched = {id(r) for r, _ in out["matched"]}
    for r in [r for r in spending if id(r) not in matched | cancelled]:
        e = None
        if r["currency"] == "DOP" and r["kind"] == "purchase":
            e = take(r, lambda e: bool(words(e["concepto"]) & words(r["description"]))
                     and abs(e["amount"] - r["amount"]) <= r["amount"] * NEAR)
        waiting = None if e else in_tray(r, st, notices)
        if e:
            out["differs"].append((r, e))
        elif waiting:
            out["in_tray"].append((r, waiting))
        else:
            out[{"fee": "fees", "cash": "cash"}.get(r["kind"], "missing")].append(r)
    for r in lines:
        if r["kind"] == "payment":
            out["payments"].append(r)
        elif r["kind"] == "reward":
            out["rewards"].append(r)
        elif r["kind"] in ("return", "credit"):
            charge = r["cancels"] or r["part_of"]
            recorded = next((e for c, e in out["matched"] + out["differs"] if charge is not None and c is charge),
                            None)
            out["returns"].append((r, recorded))
    out["matched"] = [(r, e) for r, e in out["matched"] if id(r) not in cancelled]
    for e in book:
        if not e["used"] and e["date"] and start <= e["date"] <= cut:
            out["next" if (cut - e["date"]).days < NEXT_DAYS else "unmatched"].append(e)
    return out


def money(currency, amount):
    return intake.money(float(amount), currency)


def returned(r, e):
    """What a return gives back, and whether the ledger still holds it."""
    if r["cancels"]:
        c = r["cancels"]
        return (f"\n      cancels {c['when']} {money(c['currency'], c['amount'])} {c['description']}"
                + (f" -- RECORDED in {e['sheet']} row {e['row']}: take it out?" if e else ", not recorded: nothing to do"))
    if r["part_of"]:
        c = r["part_of"]
        return (f"\n      part of {c['when']} {money(c['currency'], c['amount'])} {c['description']}"
                + (f" -- recorded in full in {e['sheet']} row {e['row']}: lower it?" if e else ", not recorded"))
    return "\n      no charge from that merchant on this statement"


def text(st, out, card_entry, tarjetas_rows):
    who = f"{card_entry['owner']}'s " if card_entry else ""
    head = [f"{who}{st['bank']} ···{st['card']}, {out['start']} to {st['cut']}, due {st['due']}"]
    for c, b in st["currencies"].items():
        head.append(f"  {c}: closing {money(c, b['closing'])}, minimum {money(c, b['minimum'])}, "
                    f"previous {money(c, b['previous'])}")

    def row(r):
        return f"{r['when']}  {money(r['currency'], r['amount'])}  {r['description']}"

    def entry(e):
        return f"{e['sheet']} row {e['row']}: {e['date']}  RD$ {e['amount']:,.2f}  {e['concepto']}"

    body = [f"\nMATCHED ({len(out['matched'])})"] + [f"  {row(r)}  =  {entry(e)}" for r, e in out["matched"]]
    sections = (("DIFFERS: same day or merchant, another amount", [f"  {row(r)}\n      ledger {entry(e)}"
                                                                    for r, e in out["differs"]]),
                ("NOT IN THE LEDGER", [f"  {row(r)}" for r in out["missing"]]),
                ("ALREADY IN THE TRAY as a charge notice: do not propose them again",
                 [f"  {row(r)}  -- {state}: {nid}" for r, (state, nid) in out["in_tray"]]),
                ("FEES AND INTEREST, not in the ledger (💳 Tarjeta de crédito)", [f"  {row(r)}" for r in out["fees"]]),
                ("IN THE LEDGER, NOT ON THIS STATEMENT", [f"  {entry(e)}" for e in out["unmatched"]]),
                ("PROBABLY ON THE NEXT STATEMENT", [f"  {entry(e)}" for e in out["next"]]),
                ("CASH ADVANCES, not matched", [f"  {row(r)}" for r in out["cash"]]),
                ("PAYMENTS (not spending)", [f"  {row(r)}" for r in out["payments"]]),
                ("REWARDS (not spending; how to record them is not decided)", [f"  {row(r)}" for r in out["rewards"]]),
                ("RETURNS", [f"  {row(r)}" + returned(r, e) for r, e in out["returns"]]))
    for title, lines in sections:
        if lines:
            body += [f"\n{title} ({len(lines)})"] + lines
    body.append("\nTARJETAS")
    for c, b in st["currencies"].items():
        t = tarjetas_row(tarjetas_rows, st, c)
        if t is None:
            body.append(f"  {c}: no single row for {st['bank']} in {c} with this cut day and limit")
        elif "statementBalance" in t:
            body.append(f"  {c}: row {t['row']} ({t['card']}): statement balance {t['statementBalance']} -> "
                        f"{b['closing']}, minimum {t['minimum']} -> {b['minimum']}, limit {t['limit']} -> "
                        f"{b['limit']} (today's balance {t['balance']} follows from them)")
        else:
            body.append(f"  {c}: row {t['row']} ({t['card']}): balance {t['balance']} -> {b['closing']}, "
                        f"minimum {t['minimum']} -> {b['minimum']}, limit {t['limit']} -> {b['limit']}")
    return "\n".join(head + body)


def not_in_book(st):
    """For a card that is not in the ledger: what the statement says, with
    its fees and interest set apart."""
    lines = [f"{st['bank']} ···{st['card']}: not a card the ledger records (card map), so nothing is matched.",
             f"  {st['start'] or '?'} to {st['cut']}, due {st['due']}"]
    for c, b in st["currencies"].items():
        lines.append(f"  {c}: closing {money(c, b['closing'])}, minimum {money(c, b['minimum'])}")
    fees = [r for r in st["rows"] if r["kind"] == "fee"]
    if fees:
        lines.append("  FEES AND INTEREST:")
        lines += [f"    {r['when']}  {money(r['currency'], r['amount'])}  {r['description']}" for r in fees]
    return "\n".join(lines)


def counts(st, cards=None, read_ledger=None, notices=None):
    """How the statement compares with the ledger, in numbers, for the
    announcer: None when the card is not one the ledger records."""
    entry = intake.card_for(intake.load_cards() if cards is None else cards, st["bank"], st["card"])
    if not entry or entry["cycle"] not in cycles.CARDS:
        return None
    rows = read_ledger(entry["cycle"]) if read_ledger else statement_ledger(entry["cycle"], st)
    out = reconcile(st, rows, entry["cycle"],
                    charge_notices() if notices is None else notices)
    return {k: len(out[k]) for k in ("matched", "differs", "missing", "in_tray", "unmatched")} | {
        "recorded_returns": sum(1 for _, e in out["returns"] if e)}


def resolve(name):
    """A statement's stem, from a stem or a card_statement notice's id."""
    if tray.ID.match(name):
        state, n = tray.find("erwin", name)
        if not n or n["kind"] != "card_statement":
            raise SystemExit(f"{name} is not a statement notice in Erwin's tray")
        return n["data"]["statement"]
    return name


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Check a card statement against the ledger: see the module docstring.")
    ap.add_argument("statement", help="its name, such as Qik-1234-2026-10-15, or its notice's id")
    a = ap.parse_args()
    try:
        st = statements.load_statement(resolve(a.statement))
    except (FileNotFoundError, ValueError) as e:
        sys.exit(f"no such statement: {e}")
    entry = intake.card_for(intake.load_cards(), st["bank"], st["card"])
    if not entry or entry["cycle"] not in cycles.CARDS:
        print(not_in_book(st))
        return
    rows = statement_ledger(entry["cycle"], st)
    print(text(st, reconcile(st, rows, entry["cycle"], charge_notices()), entry, rows[-1]["tarjetas"]))


if __name__ == "__main__":
    main()
