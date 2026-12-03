#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Joy's statement reader: a bank's monthly card statement, a PDF
attached to an email, becomes a statement Erwin can check the
ledger against (YMIR.md, *Notices*). It works by fixed rules,
never by a model, like the charge reader. Each bank's layout is matched
exactly, and a statement is read only when its own figures add up: for
each currency, the previous balance plus every row must give the closing
balance. One that does not is filed and shown, never guessed. The layouts
and their traps are in JOY/BANK_EMAILS.md, *Monthly statements*.

    python3 SRC/joy/statements.py read <file.pdf | gmail id>
    python3 SRC/joy/statements.py scan [--days 45] [--put]
    python3 SRC/joy/statements.py key [<name>]        # add or replace a holder's cédula

`read` shows what one statement says. `scan` finds the statement emails in
her mailbox, proves them as the charge reader does, files each PDF and,
with --put, leaves a card_statement notice in Erwin's tray. The
charge reader's watch also runs this every round (watch_once), so no
other service is needed.

Some statements are locked with the holder's cédula, written without
dashes (BHD's are). The cédulas live on each machine only, in
~/.claude/channels/secretary/statements/passwords.json, never in the repo
or OneDrive; `key` writes them there without showing them. The PDF is
filed as it came, still locked: in DIVISIONS/joy/statements/, beside
what was read from it. What is read keeps only the bank, the card's last
four digits, the dates, the balances and the rows: never the holder's
name, address or email. So Erwin needs no cédula to use it.
"""

import argparse
import datetime as dt
import email
import email.policy
import getpass
import json
import os
import re
import sys
import unicodedata
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "center")]
import charges  # noqa: E402
import gmail  # noqa: E402
import tray  # noqa: E402
from tray import ymir_paths  # noqa: E402
from untrusted import clean  # noqa: E402

AST = gmail.AST
# The addresses the banks send statements from, which differ from the ones
# their charge alerts come from (charges.SENDERS).
SENDERS = {"no-reply-qik@qik.com.do": ("Qik", "qik.com.do"), "servicios@bhd.com.do": ("BHD", "bhd.com.do")}
SUBJECT = "estado de cuenta"
MAX_DESCRIPTION = 80
SEEN_DAYS = 120

MONEY = re.compile(r"^\d{1,3}(?:,\d{3})*\.\d\d$")
MESES = {m: i for i, m in enumerate(("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct",
                                       "nov", "dic"), 1)}

# What a row is, by its description. The first that fits wins, so rewards
# come before returns: Qik writes its cashback as a "Payment Return".
KINDS = (("payment", re.compile(r"^pago\b", re.I)),
         ("reward", re.compile(r"recompensas|rebate|cashback|canje de estrellas|^ahorro superm", re.I)),
         ("return", re.compile(r"^purchase returns?\b|^devoluci", re.I)),
         ("fee", re.compile(r"^fee\b|^cargo por mora|^inter[eé]s|^comisi[oó]n|^cargo\b|^seguro|^itbis|"
                            r"^impuesto", re.I)),
         ("cash", re.compile(r"^banco\b|^avance|^retiro", re.I)))


class Unreadable(ValueError):
    pass


class NotACard(Unreadable):
    """A statement of a kind Joy knows and files but does not
    read yet, such as a savings account's. Nobody needs to be told."""


def amount_of(text):
    return Decimal(text.replace(",", ""))


def kind_of(description, amount):
    for kind, pattern in KINDS:
        if pattern.search(description):
            return kind
    return "purchase" if amount > 0 else "credit"


def plain(text):
    """Text as a matcher sees it: accents dropped, so a PDF whose font lost
    them (BHD's and Qik's print U+FFFD) and one that kept them read alike."""
    text = unicodedata.normalize("NFKD", text.replace("�", ""))
    return "".join(ch for ch in text if not unicodedata.combining(ch))


# --------------------------------------------------------------------------
# The cédulas, on this machine only
# --------------------------------------------------------------------------

def secrets_dir():
    return os.path.expanduser(os.environ.get("SECRETARY_STATEMENTS_DIR")
                              or os.path.join("~", ".claude", "channels", "secretary", "statements"))


def passwords_path():
    return os.path.join(secrets_dir(), "passwords.json")


def load_holders():
    try:
        with open(passwords_path(), encoding="utf-8") as fh:
            return json.load(fh).get("holders", [])
    except FileNotFoundError:
        return []


def add_holder(name, cedula):
    cedula = re.sub(r"[\s-]", "", cedula)
    if not re.fullmatch(r"\d{11}", cedula):
        raise ValueError("a cédula has 11 digits")
    holders = [h for h in load_holders() if h["name"] != name] + [{"name": name, "cedula": cedula}]
    os.makedirs(secrets_dir(), exist_ok=True)
    charges._write_json(passwords_path(), {
        "note": "Each holder's cédula, without dashes: the password on some bank statements. This machine only.",
        "holders": holders})
    if os.name != "nt":
        os.chmod(passwords_path(), 0o600)
    return [h["name"] for h in holders]


def open_pdf(data, holders=None):
    """(document, who opened it): the PDF opened with the holder's cédula
    when it is locked, or None for one that is not."""
    import pymupdf
    doc = pymupdf.open(stream=data, filetype="pdf")
    if not doc.needs_pass:
        return doc, None
    for h in load_holders() if holders is None else holders:
        if doc.authenticate(h["cedula"]):
            return doc, h["name"]
    raise Unreadable("it is locked, and no cédula on this machine opens it (statements.py key)")


# --------------------------------------------------------------------------
# The layouts
# --------------------------------------------------------------------------

# What the banks append to a merchant: the city and country (Qik runs them
# together, "Santo Domingododom"), and Qik's long name for its cashback.
NOISE = ((re.compile(r"\s+(Santo ?Domingo\s?\w*|Distrito Nac\w* \w+|Dist Nac Dom|Cupertino Causa|"
                     r"SANTO DOMINGO-DO)$", re.I), ""),
         (re.compile(r"^Payment Return/prepaid Activation And Load/prepaid Load -\s*(Recompensas Qik) Rebate "
                     r"\w+$", re.I), r"\1 (cashback)"))


def row(when, posted, description, amount, currency):
    description = " ".join(description.split())
    for pattern, replacement in NOISE:
        description = pattern.sub(replacement, description)
    description = clean(description, MAX_DESCRIPTION)[0].strip(" -")
    return {"when": when.isoformat(), "posted": posted.isoformat(), "description": description,
            "amount": f"{amount:.2f}", "currency": currency, "kind": kind_of(description, amount)}


def _dmy(text):
    return dt.datetime.strptime(text, "%d/%m/%Y").date()


def _spoken(text):
    """A date as Qik writes it, '15 oct 2026'."""
    m = re.fullmatch(r"(\d{1,2}) (\w{3}) (\d{4})", text.strip().lower())
    if not m or m.group(2) not in MESES:
        raise Unreadable(f"{text!r} is not a date like '15 oct 2026'")
    return dt.date(int(m.group(3)), MESES[m.group(2)], int(m.group(1)))


def read_qik(doc):
    """Qik's statement: a summary on the first page, then one row per
    transaction over every page (date, posted date, description, amount;
    a credit has a '-' before 'RD$'). Its plain text gives one field per
    line, and a long description takes two."""
    pages = [[plain(" ".join(l.split())) for l in p.get_text().splitlines() if l.strip()] for p in doc]
    first = pages[0]

    def after(label):
        for i, line in enumerate(first):
            if re.fullmatch(label, line) and i + 1 < len(first):
                return first[i + 1]
        raise Unreadable(f"no {label!r} on the first page")

    def pesos(text):
        m = re.fullmatch(r"(?:RD\$\s*)?([\d,]+\.\d\d)", text.replace("\xa0", " ").strip())
        if not m:
            raise Unreadable(f"{text!r} is not an amount in pesos")
        return amount_of(m.group(1))

    period = next((l for l in first if l.startswith("Periodo:")), None)
    cut = next((l for l in first if l.startswith("Fecha de corte:")), None)
    card = next((re.fullmatch(r"\*{6,}(\d{4})", l) for l in first if re.fullmatch(r"\*{6,}\d{4}", l)), None)
    limit = next((re.search(r"RD\$\s*([\d,]+\.\d\d)", l) for l in first if l.startswith("Limite Aprobado")), None)
    if not (period and cut and card and limit):
        raise Unreadable("it does not have Qik's period, cut date, card and limit")
    m = re.fullmatch(r"Periodo: (\d{1,2} \w{3}) - (\d{1,2} \w{3} \d{4})", period)
    if not m:
        raise Unreadable(f"{period!r} is not a period like 'Período: 16 sep - 15 oct 2026'")
    end = _spoken(m.group(2))
    start = _spoken(f"{m.group(1)} {end.year}")
    if start > end:
        start = start.replace(year=end.year - 1)
    cut = _spoken(cut[len("Fecha de corte:"):])
    if cut != end:
        raise Unreadable(f"the cut date {cut} is not the period's last day {end}")
    st = {"bank": "Qik", "card": card.group(1), "start": start.isoformat(), "cut": cut.isoformat(),
          "due": _spoken(after(r"Fecha Limite de Pago")).isoformat(),
          "currencies": {"DOP": {"previous": f"{pesos(after('Balance al corte anterior')):.2f}",
                                 "closing": f"{pesos(after('Balance al corte')):.2f}",
                                 "minimum": f"{pesos(after('Monto minimo a pagar')):.2f}",
                                 "limit": f"{amount_of(limit.group(1)):.2f}"}},
          "rows": []}

    date = re.compile(r"^\d\d/\d\d/\d{4}$")
    amount = re.compile(r"^(-\s*)?(US|RD)\$\s*([\d,]+\.\d\d)$")
    for lines in pages:
        try:
            i = next(i for i in range(len(lines) - 3)
                     if lines[i:i + 4] == ["Fecha", "Entrada", "Descripcion", "Monto"]) + 4
        except StopIteration:
            continue
        while i + 2 < len(lines) and date.match(lines[i]):
            if not date.match(lines[i + 1]):
                raise Unreadable(f"a row dated {lines[i]} has no posted date")
            j, words = i + 2, []
            while j < len(lines) and not amount.match(lines[j]):
                if date.match(lines[j]) or len(words) == 3:
                    raise Unreadable(f"the row dated {lines[i]} has no amount")
                words.append(lines[j])
                j += 1
            if j == len(lines):
                raise Unreadable(f"the row dated {lines[i]} has no amount")
            sign, currency, figure = amount.match(lines[j]).groups()
            if currency != "RD":
                raise Unreadable("it has a dollar row, which no Qik statement has had yet")
            value = amount_of(figure) * (-1 if sign else 1)
            st["rows"].append(row(_dmy(lines[i]), _dmy(lines[i + 1]), " ".join(words), value, "DOP"))
            i = j + 1
    return st


def _lines(page):
    """The page's words as lines, top to bottom: (y, [(x0, x1, word)])."""
    out = []
    for x0, y0, x1, _, word, *_ in sorted(page.get_text("words"), key=lambda w: (round(w[1]), w[0])):
        word = plain(word)
        if out and abs(out[-1][0] - y0) < 2.5:
            out[-1][1].append((x0, x1, word))
        else:
            out.append((y0, [(x0, x1, word)]))
    return [(y, sorted(ws)) for y, ws in out]


def _numbers(words):
    return [amount_of(w) for _, _, w in words if MONEY.match(w)]


def read_bhd(doc):
    """BHD's card statement: a summary on the first page; then, from the
    second, the rows in pesos and then in dollars, each with a debit or a
    credit column, closed by their totals. Which column a figure is in is
    told by where it sits under the headers, so the layout is read by
    position, word by word."""
    pages = [_lines(p) for p in doc]
    text = [" ".join(w for _, ws in lines for _, _, w in ws) for lines in pages]
    card = re.search(r"\b\d{6}\*{6}(\d{4})\b", text[0])
    dates = re.search(r"\b(\d\d/\d\d/\d{4}) .*?\b(\d\d/\d\d/\d{4})\b", text[0])
    limit = re.search(r"RD\$ ([\d,]+\.\d\d) y US\$ ([\d,]+\.\d\d)", text[0])
    if not (card and dates and limit):
        raise Unreadable("it does not have BHD's card, cut and due dates, and limit")
    cut, due = _dmy(dates.group(1)), _dmy(dates.group(2))
    if not cut < due:
        raise Unreadable(f"the cut date {cut} is not before the due date {due}")

    summary = {}
    for label, key in (("Balance anterior", "previous"), ("Compras y creditos", "credits"),
                       ("Compras y debitos", "debits"), ("Pago minimo total", "minimum")):
        line = next((ws for _, ws in pages[0] if " ".join(w for _, _, w in ws).startswith(label)), None)
        if line is None or len(_numbers(line)) != 2:
            raise Unreadable(f"no {label!r} line in pesos and dollars on the first page")
        summary[key] = _numbers(line)

    # The closing balance is "Pago total, Tarjeta de crédito" in the table
    # at the foot of the second page: the sixth of eight figures, a line for
    # pesos and one for dollars.
    totals = [n for _, ws in pages[1] for n in [_numbers(ws)] if len(n) == 8]
    if len(totals) != 2:
        raise Unreadable("the second page does not have its table of what to pay")
    closing = [totals[0][5], totals[1][5]]

    st = {"bank": "BHD", "card": card.group(1), "start": None, "cut": cut.isoformat(), "due": due.isoformat(),
          "currencies": {c: {"previous": f"{summary['previous'][i]:.2f}", "closing": f"{closing[i]:.2f}",
                             "minimum": f"{summary['minimum'][i]:.2f}",
                             "limit": f"{amount_of(limit.group(i + 1)):.2f}"}
                         for i, c in enumerate(("DOP", "USD"))},
          "rows": []}

    day = re.compile(r"^(\d\d)/(\d\d)$")
    currency, columns, stated = None, None, {}

    def on(dd_mm):
        d, m = (int(x) for x in day.match(dd_mm).groups())
        return dt.date(cut.year if m <= cut.month else cut.year - 1, m, d)

    for lines in pages[1:]:
        for _, ws in lines:
            words = [w for _, _, w in ws]
            joined = " ".join(words)
            if "Concepto" in words and "Debito" in words and "Credito" in words:
                columns = {w: x1 for _, x1, w in ws if w in ("Debito", "Credito")}
            elif joined.startswith("TRANSACCIONES EN PESOS"):
                currency = "DOP"
            elif joined.startswith("TRANSACCIONES EN DOLARES"):
                currency = "USD"
            elif "TOTAL TRANSACCIONES" in joined:
                if currency is None or len(_numbers(ws)) != 2:
                    raise Unreadable(f"a totals line that cannot be read: {joined[:60]!r}")
                stated[currency] = _numbers(ws)
                currency = None
            elif len(words) >= 3 and day.match(words[0]) and day.match(words[1]):
                if currency is None or columns is None:
                    raise Unreadable(f"a row outside the pesos and dollars sections: {joined[:60]!r}")
                x0, x1, figure = ws[-1]
                if not MONEY.match(figure):
                    raise Unreadable(f"a row with no amount at its end: {joined[:60]!r}")
                side = min(columns, key=lambda c: abs(columns[c] - x1))
                if abs(columns[side] - x1) > 30:
                    raise Unreadable(f"a row whose amount is under neither column: {joined[:60]!r}")
                rest = ws[2:-1]
                if rest and re.fullmatch(r"\d{4}", rest[0][2]):
                    rest = rest[1:]  # the card's last four, as the reference
                value = amount_of(figure) * (1 if side == "Debito" else -1)
                st["rows"].append(row(on(words[0]), on(words[1]), " ".join(w for _, _, w in rest), value,
                                      currency))

    for i, c in enumerate(("DOP", "USD")):
        rows = [Decimal(r["amount"]) for r in st["rows"] if r["currency"] == c]
        debits, credits = sum(a for a in rows if a > 0), -sum(a for a in rows if a < 0)
        if c not in stated and rows:
            raise Unreadable(f"no totals line for the rows in {c}")
        if c in stated and [debits, credits] != stated[c]:
            raise Unreadable(f"the rows in {c} add up to {debits:,.2f} and {credits:,.2f}, not to the totals "
                             f"{stated[c][0]:,.2f} and {stated[c][1]:,.2f}")
        if [debits, credits] != [summary["debits"][i], summary["credits"][i]]:
            raise Unreadable(f"the rows in {c} do not add up to the first page's summary")
    return st


def is_savings(doc):
    return "Balance inicial" in plain(doc[0].get_text()) and "Numero de cuenta" in plain(doc[0].get_text())


def parse(doc):
    """The statement this PDF holds, checked, as a dict. Raises Unreadable
    when it fits no layout, fits badly, or does not add up."""
    first = plain(doc[0].get_text())
    if "qik.com.do" in first and "Balance al corte anterior" in first:
        st = read_qik(doc)
    elif "ESTADOS DE CUENTA DE: TARJETA DE CREDITO" in first and "BHD" in first:
        st = read_bhd(doc)
    elif is_savings(doc):
        raise NotACard("it is a savings account statement, which Joy does not read yet")
    else:
        raise Unreadable("it fits neither Qik's nor BHD's card statement")
    for problem in adds_up(st):
        raise Unreadable(problem)
    return st


def adds_up(st):
    """What does not add up: for each currency, the previous balance plus
    every row must give the closing balance."""
    out = []
    for c, b in st["currencies"].items():
        rows = sum(Decimal(r["amount"]) for r in st["rows"] if r["currency"] == c)
        if Decimal(b["previous"]) + rows != Decimal(b["closing"]):
            out.append(f"in {c}, the previous balance {b['previous']} and the rows ({rows:,.2f}) do not give the "
                       f"closing balance {b['closing']}")
    if not st["rows"]:
        out.append("it has no rows")
    return out


# --------------------------------------------------------------------------
# The emails
# --------------------------------------------------------------------------

def is_statement_email(msg):
    subject = plain(str(msg.get("Subject", ""))).lower()
    return SUBJECT in subject


def proof(msg, family):
    """How a statement email is proven, as for a charge (charges.proof):
    ("bank", bank), ("redirect", name) or ("forward", name), or None. A
    forward's header must name one of the banks' statement addresses."""
    frm = charges.sender(msg)
    checks = gmail.gmails_checks(msg)
    if frm in SENDERS:
        bank, domain = SENDERS[frm]
        if charges.signed_by(checks, domain):
            return ("bank", bank)
        name = charges.redirected_by(msg, family, domain)
        return ("redirect", name) if name else None
    if frm in family:
        domain = frm.rsplit("@", 1)[1]
        named = charges.forwarded_sender(charges.lines_of(gmail.text_of(msg)))
        if ("dmarc", "pass", domain) in checks and named in SENDERS:
            return ("forward", family[frm])
    return None


def pdfs(msg):
    """(file name, bytes) of every PDF attached."""
    out = []
    for part in msg.iter_attachments():
        name = part.get_filename() or ""
        data = part.get_payload(decode=True) or b""
        if data.startswith(b"%PDF") or name.lower().endswith(".pdf"):
            out.append((clean(name, 80)[0], data))
    return out


def bank_of(msg):
    """The bank a statement email comes from, or for a forward the bank its
    header names, or None."""
    known = SENDERS.get(charges.sender(msg))
    if known:
        return known[0]
    named = charges.forwarded_sender(charges.lines_of(gmail.text_of(msg)))
    return SENDERS[named][0] if named in SENDERS else None


def query(days, family):
    return (f"in:anywhere -in:trash newer_than:{days}d has:attachment subject:({SUBJECT}) "
            f"from:({' OR '.join(sorted(SENDERS) + sorted(family))})")


# --------------------------------------------------------------------------
# Filing, and the notice
# --------------------------------------------------------------------------

def statements_dir():
    return os.path.join(ymir_paths.division_dir("joy"), "statements")


def stem(st):
    return f"{st['bank']}-{st['card']}-{st['cut']}"


def statement_path(name):
    """Where a statement read from a PDF is kept, by its stem."""
    if not re.fullmatch(r"(BHD|Qik)-\d{4}-\d{4}-\d\d-\d\d", name):
        raise ValueError(f"{name!r} is not a statement's name")
    return os.path.join(statements_dir(), name + ".json")


def load_statement(name):
    with open(statement_path(name), encoding="utf-8") as fh:
        return json.load(fh)


def file_statement(st, data, source):
    """Keep the PDF as it came (still locked, if it was) and what was read
    from it. The same statement arriving twice is kept once."""
    os.makedirs(statements_dir(), exist_ok=True)
    pdf = os.path.join(statements_dir(), stem(st) + ".pdf")
    if not os.path.exists(pdf):
        with open(pdf, "wb") as fh:
            fh.write(data)
    charges._write_json(statement_path(stem(st)), dict(st, source=source))
    return stem(st)


def file_unread(name, data, mid):
    """A PDF that could not be read is still kept, under its email's id."""
    folder = os.path.join(statements_dir(), "unread")
    os.makedirs(folder, exist_ok=True)
    safe = re.sub(r"[^\w.-]+", "_", name)[-60:] or "statement.pdf"
    path = os.path.join(folder, f"{mid}-{safe}")
    if not os.path.exists(path):
        with open(path, "wb") as fh:
            fh.write(data)
    return path


def ref_of(st):
    return tray.ref_of(f"statement|{stem(st)}")


def notice(st, received, created=None):
    return tray.card_statement(
        ref_of(st), received.isoformat(timespec="seconds"), st["bank"], st["card"], st["cut"], st["due"],
        {c: {k: float(v) for k, v in b.items() if k != "limit"} for c, b in st["currencies"].items()},
        stem(st), created)


# --------------------------------------------------------------------------
# Reading her mailbox
# --------------------------------------------------------------------------

def read_email(mid, msg, received, family, keep=False):
    """What one statement email holds: a list of results, one per PDF,
    each {"name", "statement"} or {"name", "problem"}, plus how the email
    is proven. With keep, files every PDF of a proven email."""
    p = proof(msg, family)
    out = []
    for name, data in pdfs(msg):
        if p is None:
            out.append({"name": name, "problem": "not proven to come from the bank"})
            continue
        try:
            doc, _ = open_pdf(data)
            st = parse(doc)
        except Unreadable as e:
            out.append({"name": name, "problem": str(e), "filed": file_unread(name, data, mid) if keep else None,
                        "quiet": isinstance(e, NotACard)})
            continue
        except Exception as e:  # a PDF that does not even open is a problem to show, not a crash
            out.append({"name": name, "problem": f"it does not open as a PDF ({type(e).__name__})",
                        "filed": file_unread(name, data, mid) if keep else None})
            continue
        source = {"email": mid, "received": received.isoformat(timespec="seconds"),
                  "proof": charges.described(p)}
        out.append({"name": name, "statement": st, "stem": file_statement(st, data, source) if keep else stem(st)})
    return p, out


def handle(emails, family, put=False):
    """[(mid, received, proof, results)] for these emails; with put, a
    card_statement notice in the tray for each statement read, unless one
    for it is there already, and every PDF filed. A statement that could
    not be read or proven gets an unread_email notice, so that it is told
    in Finance like a charge that could not be: a statement that vanished
    would only be missed a month later. Without put it only reads."""
    handled = []
    for mid, msg, received, _ in emails:
        if not is_statement_email(msg):
            continue
        p, results = read_email(mid, msg, received, family, keep=put)
        for r in results:
            if "statement" not in r:
                if r.get("quiet"):
                    continue
                ref = tray.ref_of(f"statement-email|{mid}|{r['name']}")
                n = tray.unread_email(ref, received.isoformat(timespec="seconds"), bank_of(msg),
                                      "not_proven" if p is None else "unreadable")
            else:
                n = notice(r["statement"], received)
            found = tray.by_ref("erwin", n["source"]["ref"])
            if found:
                r["already"] = found
            elif put:
                r["notice"] = os.path.basename(tray.put(n))[:-len(".json")]
        handled.append((mid, received, p, results))
    return handled


def report(handled):
    lines = []
    for mid, received, p, results in handled:
        lines.append(f"{mid}  {received:%Y-%m-%d %H:%M}  {charges.described(p)}")
        for r in results:
            if "statement" in r:
                st = r["statement"]
                money = ", ".join(f"{charges.money(c, Decimal(b['closing']))} (minimum "
                                  f"{charges.money(c, Decimal(b['minimum']))})" for c, b in st["currencies"].items())
                tail = (f"notice {r['notice']}" if r.get("notice") else
                        f"already in the tray ({r['already'][0]})" if r.get("already") else "not passed on")
                lines.append(f"    {st['bank']} ···{st['card']}  cut {st['cut']}, due {st['due']}: {money}; "
                             f"{len(st['rows'])} rows -- {tail}")
            else:
                told = (f" -- notice {r['notice']}" if r.get("notice") else
                        " -- already told" if r.get("already") else "")
                lines.append(f"    {r['name']}: NOT READ -- {r['problem']}{told}")
    return "\n".join(lines) or "no statement emails"


def seen_path():
    return os.path.join(ymir_paths.division_dir("joy"), "statements-seen.json")


def load_seen():
    try:
        with open(seen_path(), encoding="utf-8") as fh:
            return json.load(fh).get("emails", {})
    except FileNotFoundError:
        return {}


def save_seen(seen, now):
    keep = {mid: at for mid, at in seen.items()
            if dt.datetime.fromisoformat(at) > now - dt.timedelta(days=SEEN_DAYS)}
    charges._write_json(seen_path(), {"about": "The statement emails the watch has handled, so it reads each "
                                               "one once (SRC/joy/statements.py).", "emails": keep})


def scan(days=45, put=False, family=None):
    family = charges.load_family() if family is None else family
    return handle([(mid,) + charges.load(mid) for mid in gmail.message_ids(query(days, family), limit=50)],
                  family, put)


def watch_once(days=7, family=None, now=None):
    """One round, for the charge reader's watch: the statement emails not
    handled yet, read, filed and passed on, then remembered."""
    family = charges.load_family() if family is None else family
    seen = load_seen()
    fresh = [mid for mid in gmail.message_ids(query(days, family), limit=50) if mid not in seen]
    if not fresh:
        return []
    handled = handle([(mid,) + charges.load(mid) for mid in fresh], family, put=True)
    now = now or dt.datetime.now(AST)
    for mid in fresh:
        seen[mid] = now.isoformat(timespec="seconds")
    save_seen(seen, now)
    return handled


# --------------------------------------------------------------------------
# Showing one
# --------------------------------------------------------------------------

def show(st):
    lines = [f"{st['bank']} ···{st['card']}  {st['start'] or '?'} to {st['cut']}, due {st['due']}"]
    for c, b in st["currencies"].items():
        lines.append(f"  {c}: previous {b['previous']}  closing {b['closing']}  minimum {b['minimum']}  "
                     f"limit {b['limit']}")
    for r in st["rows"]:
        lines.append(f"  {r['when']}  {r['currency']} {Decimal(r['amount']):>12,.2f}  {r['kind']:<8} "
                     f"{r['description']}")
    return "\n".join(lines)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Joy's statement reader: see the module docstring.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("read", help="what one statement says")
    p.add_argument("source", help="a PDF file, or a Gmail message id")
    p = sub.add_parser("scan", help="the statement emails in her mailbox")
    p.add_argument("--days", type=int, default=45)
    p.add_argument("--put", action="store_true", help="file them and leave notices in the tray")
    p = sub.add_parser("key", help="add or replace a holder's cédula on this machine, without showing it")
    p.add_argument("name", nargs="?", choices=ymir_paths.people())
    a = ap.parse_args()
    try:
        if a.cmd == "read":
            if os.path.isfile(a.source):
                with open(a.source, "rb") as fh:
                    doc, who = open_pdf(fh.read())
                print(show(parse(doc)) + (f"\n(opened with {who}'s cédula)" if who else ""))
            else:
                msg, received, labels = charges.load(a.source)
                print(report(handle([(a.source, msg, received, labels)], charges.load_family())))
        elif a.cmd == "scan":
            print(report(scan(a.days, a.put)))
        else:
            name = a.name or input(f"Whose cédula, {' or '.join(ymir_paths.people())}? ").strip().title()
            if name not in ymir_paths.people():
                ap.error(f"the holder is one of {', '.join(ymir_paths.people())}")
            names = add_holder(name, getpass.getpass(f"{name}'s cédula (not shown): "))
            print(f"saved in {passwords_path()}; holders on this machine: {', '.join(names)}")
    except (Unreadable, ValueError, tray.NoticeError) as e:
        sys.exit(f"NOT READ: {e}")


if __name__ == "__main__":
    main()
