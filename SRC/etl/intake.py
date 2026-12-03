#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Erwin's intake: from a card-charge notice (SRC/center/tray.py) to
the message Beto or Ana approve in Finance, and the plan write.py runs
after their yes (YMIR.md, PHASE2.md §15).

    python3 SRC/etl/intake.py propose <notice id | notice.json> [--rate 58.90]
                                      [--category "🛒 Supermercado"] [--concepto "La Sirena"]
    python3 SRC/etl/intake.py review [--answer <notice id> category "🍔 Comida"] ...
    python3 SRC/etl/intake.py cards                                  # the card map
    python3 SRC/etl/intake.py cards add Qik 1234 --cycle qik --owner Ana
    python3 SRC/etl/intake.py cards add Qik 1234 --cycle off --owner Beto   # known, not in the workbook

For each notice it works out, and shows them:

  * whose card it is, from the card map (DIVISIONS/erwin/cards.json,
    in the data half: card endings stay out of git);
  * the sheet and the colour, from that card's cycle (cycles.py), in the
    workbook of that cycle's year; while that year's workbook does not
    exist, the charge waits;
  * the concepto and the category, from the merchant list (merchants.py),
    in that year's categories: from 2027, the 30 of categories_2027.json,
    through Beto's defaults and the map (merchants.resolve); a 2027 charge
    dated inside one of their trips (trips.py) goes to a travel category,
    and one whose bank name says it is a cash advance, a disbursement or
    interest (the defaults' not_expenses) is not proposed as an expense;
  * the next free ledger row, and what the category's total does;
  * in a workbook whose ledger has the TARJETA column (2027 on), the card's
    label there, from the Tarjetas sheet's bank and last four; a card that
    is not on the list is asked about (redesign_cards.py);
  * whether the same email is already in the ledger (REF. BOT, column J),
    or an entry with the same amount a few days either side;
  * for dollars, the rate question comes first.

`review` shows every notice waiting in the tray at once, oldest charge
first, each proposed as if the ones before it had been written: the rows
follow each other and the totals add up. It saves no plan. Each charge is
still written on its own, proposed again right before (`propose`), so its
row and plan come from the workbook as it is by then.

It never writes the workbook. A complete proposal saves its plan in
DIVISIONS/erwin/plans/, and write.py applies it once they say yes.
The message is in Spanish because it is what they read on Telegram
(CLAUDE.md, *Language*); everything else here is English.
"""

import argparse
import copy
import datetime as dt
import json
import os
import sys
import tempfile
from decimal import Decimal

SRC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.dirname(SRC_ROOT), os.path.join(SRC_ROOT, "etl"), os.path.join(SRC_ROOT, "center")]
import block_layout  # noqa: E402
import categories as cats  # noqa: E402
import cycles  # noqa: E402
import merchants  # noqa: E402
import trips as trips_file  # noqa: E402
import redesign_cards  # noqa: E402
import ymir_paths  # noqa: E402
import tray  # noqa: E402
import write_gates  # noqa: E402
from build_data import MONTHS  # noqa: E402

AST = dt.timezone(dt.timedelta(hours=-4), "AST")  # the Dominican Republic, all year round
DUPLICATE_DAYS = 3
MONTH_ABBR = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
OWNERS = ymir_paths.people()
# A card that is theirs but not in the workbook, so it has no cycle: Beto's
# cards, which they do not use today (2026-09-27). Its charges are
# never proposed as entries; they are asked about.
OFF = "off"
# On Windows every write replaces the whole file, so the confirmation asks
# about Excel on the Mac (.claude/agents/erwin.md, step 4).
MAC_USER = ymir_paths.household()["mac_user"]
MAX_CONCEPTO = 60


class IntakeError(ValueError):
    pass


def number(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".partial-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


# --------------------------------------------------------------------------
# The card map
# --------------------------------------------------------------------------

def cards_path():
    return os.path.join(ymir_paths.division_dir("erwin"), "cards.json")


def load_cards():
    try:
        with open(cards_path(), encoding="utf-8") as fh:
            return json.load(fh).get("cards", [])
    except FileNotFoundError:
        return []


def add_card(cards, bank, last4, cycle, owner):
    """The card map with a card added; one already there with the same bank
    and ending is replaced."""
    if bank not in tray.BANKS:
        raise IntakeError(f"{bank!r} is not one of {', '.join(tray.BANKS)}")
    if not (isinstance(last4, str) and len(last4) == 4 and last4.isdigit()):
        raise IntakeError("a card is named by its last four digits")
    if cycle != OFF and (cycle not in cycles.CARDS or cycle == "cash"):
        raise IntakeError(f"{cycle!r} is not a card cycle in cycles.py, nor {OFF!r}")
    if owner not in OWNERS:
        raise IntakeError(f"{owner!r} is not one of {', '.join(OWNERS)}")
    kept = [c for c in cards if (c["bank"], c["last4"]) != (bank, last4)]
    return kept + [{"bank": bank, "last4": last4, "cycle": cycle, "owner": owner}]


def card_for(cards, bank, last4):
    return next((c for c in cards if (c["bank"], c["last4"]) == (bank, last4)), None)


# --------------------------------------------------------------------------
# The workbook, as the intake needs it
# --------------------------------------------------------------------------

def read_book(path=None):
    """What the intake needs from the workbook, read through a copy: each
    month's ledger rows (B, E, F, H, J, K) and last used row, whether it has
    the TARJETA column, its Fijos and Variables rows with their actual and
    budget, the Categorias strings, the card list (PF_Tarjetas) with each
    card's label by bank and last four, and the workbook's year."""
    import openpyxl
    from build_data import read_copy
    path = path or ymir_paths.current_workbook()
    copy = read_copy(path)
    wv = openpyxl.load_workbook(copy, read_only=True, data_only=True)
    wf = openpyxl.load_workbook(copy, read_only=True)
    try:
        book = {"year": cycles.workbook_year(path), "sheets": {},
                "categories": [r[0] for r in wv["Categorias"].iter_rows(min_row=2, max_col=1, values_only=True)
                               if r[0]],
                "card_list": [lb for _, lb in redesign_cards.card_list(wv)],
                "card_labels": redesign_cards.card_labels(wv)}
        for m in MONTHS:
            ws = wv[m]
            ws.reset_dimensions()
            rows, last = {}, write_gates.LEDGER_FIRST - 1
            head = next(ws.iter_rows(min_row=redesign_cards.LEDGER_HEADER_ROW, max_row=redesign_cards.LEDGER_HEADER_ROW,
                                     min_col=11, max_col=11, values_only=True), (None,))[0]
            card_col = str(head or "").strip().upper() == redesign_cards.LEDGER_CARD_HEADER
            for r, (b, _, _, e, f, _, h, _, j, k) in enumerate(
                    ws.iter_rows(min_row=write_gates.LEDGER_FIRST, min_col=2, max_col=11, values_only=True),
                    write_gates.LEDGER_FIRST):
                cells = {"B": b, "E": e, "F": f, "H": h, "J": j, "K": k}
                if any(v not in (None, "") for v in cells.values()):
                    rows[r], last = cells, r
            lay = block_layout.of_sheet(wf[m])                # rows 15-33 in 2026, 15-39 from 2027
            span = list(wv[m].iter_rows(min_row=lay.first, max_row=lay.last, min_col=12, max_col=23,
                                        values_only=True))
            blocks = {}
            for cat, cell, first, end, actual in write_gates.block_rows(wv[m], wf[m], lay):
                if cat:
                    r = int(cell[1:])
                    budget = span[r - lay.first][{"P": 2, "W": 9}[cell[0]]]  # N and U, counted from L
                    blocks.setdefault(cat, []).append(
                        {"cell": cell, "first": first, "last": end, "actual": actual, "budget": budget})
            book["sheets"][m] = {"rows": rows, "last": last, "blocks": blocks, "card_col": card_col}
        return book
    finally:
        wv.close()
        wf.close()


def by_year(books):
    """{year: book}. A single book stands for its own year."""
    return {books["year"]: books} if "sheets" in books else books


def read_books(notices=(), cards=None, today=None):
    """{year: book} for the current workbook and every year these notices'
    cycles land in. A year with no workbook in EXCEL DATA/ is left out, so
    its charges wait (propose's "year" question)."""
    found = ymir_paths.workbooks()
    if not found:
        raise IntakeError("no workbook named for its year (\"Planifesto 2026.xlsx\", \"Financial 2027.xlsx\") "
                          f"in 'EXCEL DATA/' under {ymir_paths.describe()}")
    cards = load_cards() if cards is None else cards
    years = {ymir_paths.current_year(today)}
    for n in notices:
        d = n.get("data") or {}
        card = card_for(cards, d.get("bank"), d.get("card"))
        if card and card["cycle"] in cycles.CARDS and d.get("when"):
            years.add(cycles.place(card["cycle"], dt.datetime.fromisoformat(d["when"]).astimezone(AST).date()).year)
    # One at a time: read_copy() always copies to the same temp file.
    return {y: read_book(found[y]) for y in sorted(years) if y in found}


def _as_date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    return v if isinstance(v, dt.date) else None


def similar(book, sheet, amount, day):
    """Entries with the same peso amount a few days either side, in the
    sheet and its neighbours: a charge someone may already have typed."""
    i = MONTHS.index(sheet)
    out = []
    for m in MONTHS[max(0, i - 1):i + 2]:
        for r, cells in book["sheets"][m]["rows"].items():
            e, f = number(cells["E"]), _as_date(cells["F"])
            if e is not None and f and abs(e - amount) < 0.005 and abs((f - day).days) <= DUPLICATE_DAYS:
                out.append({"sheet": m, "row": r, "amount": e, "concepto": cells["H"], "date": f})
    return out


# --------------------------------------------------------------------------
# The proposal
# --------------------------------------------------------------------------

def _options(best, others):
    """The categories to offer when a merchant's category is not clear, each
    with a note on where the suggestion comes from."""
    opts = []

    def add(category, note):
        if category not in [c for c, _ in opts]:
            opts.append((category, note))

    for e in [best] + list(others):
        if e.get("category") is None and e.get("source") != "brands":
            continue                                  # gone in 2027: nothing to offer
        if e.get("source") == "brands":
            if e.get("category") is not None:
                add(e["category"], "según la marca")
            for c in e.get("or", []):
                add(c, "según la marca")
        elif e.get("source") == "defaults":
            add(e["category"], "la de siempre")
        elif e.get("source") == "told":
            add(e["category"], f"lo dijo {e.get('by_2027') if e.get('category_2027') else e['by']}")
        else:
            add(e["category"], f"{e.get('top', e['seen'] - sum(e['also'].values()))} de {e['seen']} veces")
            for c, n in e["also"].items():
                add(c, f"{n} de {e['seen']}")
    return opts[:5]


def propose(notice, books, merchant_list, cards, rate=None, category=None, concepto=None, windows=None,
            defaults=None, trips=None):
    """Everything Erwin shows Beto or Ana about one charge, and what
    is still missing before it can be written. `books` is {year: book} (or
    one book); the charge goes in its cycle's year. From 2027 the category is
    that year's: `defaults` is merchants.read_defaults() and `trips` the trip
    list (trips.load()); None means none, so a caller that wants them passes
    them (main and the announcer do). Before 2027 neither is used. Reads
    only."""
    bad = tray.problems(notice)
    if bad:
        raise IntakeError("the notice does not check out: " + "; ".join(bad))
    d = notice["data"]
    p = {"notice": notice["id"], "ref": notice["source"]["ref"], "bank": d["bank"], "last4": d["card"],
         "merchant": d["merchant"], "currency": d["currency"], "amount": d["amount"],
         "when": dt.datetime.fromisoformat(d["when"]).astimezone(AST),
         "windows": (os.name == "nt") if windows is None else windows,
         "questions": [], "duplicates": [], "options": [], "recorded": None}

    card = card_for(cards, d["bank"], d["card"])
    if card:
        p["owner"], p["cycle"] = card["owner"], card["cycle"]
    # 2026 and before, as always: a merchant taught only for 2027 is not seen here.
    best, others = merchants.resolve(merchant_list, d["merchant"], cats.FIRST_YEAR - 1)
    if best:
        p["concepto"] = best["concepto"]

    books = by_year(books)
    for book in books.values():
        for m in MONTHS:
            for r, cells in book["sheets"][m]["rows"].items():
                if cells["J"] == p["ref"]:
                    p["recorded"] = {"sheet": m, "row": r}
                    return p
    if card is None:
        p["questions"].append("card")
        return p
    if card["cycle"] == OFF:
        p["questions"].append("off")
        return p
    place = cycles.place(card["cycle"], p["when"].date())
    p.update(sheet=place.sheet, year=place.year, rgb=place.rgb)
    book = books.get(place.year)
    if book is None:
        p["questions"].append("year")
        return p
    sheet = book["sheets"][place.sheet]
    p["row"] = sheet["last"] + 1
    if place.year >= cats.FIRST_YEAR:
        # 2027 on (CATEGORIES-2027.md §4, §5): the year's categories, through
        # what they taught for 2027, Beto's defaults and the map.
        best, others = merchants.resolve(merchant_list, d["merchant"], place.year, defaults,
                                         known=book.get("categories", []))
        if best and best.get("concepto"):
            p["concepto"] = best["concepto"]
        word = None if category else (merchants.not_expense(d["merchant"], defaults)
                                       or merchants.not_expense(concepto, defaults))
        if word:
            p["not_expense"] = word
            p["questions"].append("not_expense")
            return p
        trip = trips_file.on(trips or [], p["when"].date())
        if trip:
            p["trip"] = trip
    if sheet.get("card_col"):
        # 2027 on: the ledger says which card paid, by its label on the list.
        label = book.get("card_labels", {}).get((d["bank"], d["card"]))
        if label is None or label not in book.get("card_list", []):
            p["questions"].append("cardlabel")
            return p
        p["card_label"] = label

    if d["currency"] == "USD":
        if rate is None:
            p["questions"].append("rate")
        elif not (isinstance(rate, (int, float)) and rate > 0):
            raise IntakeError("the rate is a positive number, pesos per dollar")
        else:
            p["rate"] = float(rate)
            p["amount_dop"] = float((Decimal(str(d["amount"])) * Decimal(str(rate))).quantize(Decimal("0.01")))
    else:
        p["amount_dop"] = float(d["amount"])

    p["source"] = best["source"] if best else None
    if concepto:
        concepto = str(concepto).strip()
        if not concepto or len(concepto) > MAX_CONCEPTO or not concepto.isprintable():
            raise IntakeError(f"the concepto must be one line of up to {MAX_CONCEPTO} characters")
        p["concepto"] = concepto
    elif not p.get("concepto"):
        p["questions"].append("concepto")
    if category:
        if category not in book["categories"]:
            raise IntakeError(f"{category!r} is not in Categorias!A, byte for byte")
        p["category"] = category
    elif p.get("trip"):
        # Everything spent on a trip is travel: a flight, a stay or a car when
        # the merchant's own category says so, otherwise Gastos de viaje.
        guess = best.get("category") if best else None
        p["category"] = guess if guess in cats.travel() else cats.travel_default()
    elif best is None:
        p["questions"].insert(0, "category")
    elif best.get("category") is None or merchants.doubtful(best, others):
        p["questions"].append("category")
        p["options"] = _options(best, others)
        if best.get("category") is None and best.get("was"):
            p["gone"] = best["was"]
    else:
        p["category"] = best["category"]

    if p.get("category"):
        rows = sheet["blocks"].get(p["category"], [])
        if len(rows) != 1:
            p["questions"].append("block")
            p["block_rows"] = len(rows)
        elif p.get("amount_dop") is not None:
            b = rows[0]
            before = number(b["actual"]) or 0.0
            p["effect"] = {"before": before, "after": round(before + p["amount_dop"], 2),
                           "budget": number(b["budget"])}
    if p.get("amount_dop") is not None:
        p["duplicates"] = similar(book, place.sheet, p["amount_dop"], p["when"].date())
    return p


# --------------------------------------------------------------------------
# The message and the plan
# --------------------------------------------------------------------------

def money(x, currency="DOP"):
    return f"{'US$' if currency == 'USD' else 'RD$'}{x:,.2f}"


def fecha(when, hour=True):
    text = f"{when.day} {MONTH_ABBR[when.month - 1]}"
    if hour:
        h = when.hour % 12 or 12
        text += f", {h}:{when.minute:02d} {'a. m.' if when.hour < 12 else 'p. m.'}"
    return text


def concepto_final(p):
    """The concepto as written: dollars keep their original amount and rate
    (`Shein US$45.00 @ 58.90`, the house precedent)."""
    if p["currency"] == "USD" and p.get("rate") and not p.get("concepto_literal"):
        # concepto_literal (auto.py): the rule's concepto already says them.
        return f"{p['concepto']} US${p['amount']:,.2f} @ {p['rate']:.2f}"
    return p["concepto"]


def message(p):
    """What Beto or Ana read on Telegram, in Spanish, written for a phone."""
    who = f"{p['bank']} de {p['owner']}" if p.get("owner") else f"{p['bank']} ···{p['last4']}"
    if p["currency"] == "USD" and p.get("rate"):
        amount = f"{money(p['amount'], 'USD')} × {p['rate']:.2f} = {money(p['amount_dop'])}"
    else:
        amount = money(p["amount"], p["currency"])
    lines = [f"💳 {who} · {amount}", f"{p.get('concepto') or p['merchant']} · {fecha(p['when'])}", ""]
    q = p["questions"]

    if p["recorded"]:
        # 2026-09-24: even a sure match is checked with them first.
        r = p["recorded"]
        lines.append(f"Este cargo parece estar anotado ya en {r['sheet']}, fila {r['row']} (tiene la misma "
                     "referencia del correo). ¿Lo dejo así? Responde «sí» y no lo anoto de nuevo; si es "
                     "otro cargo, dímelo.")
        return "\n".join(lines)
    if "card" in q:
        lines.append(f"No conozco la tarjeta {p['bank']} ···{p['last4']}. ¿De quién es, y cuál es "
                     "(Premia, Qik u otra)?")
        return "\n".join(lines)
    if "off" in q:
        lines.append("Esta tarjeta no está en el Financial, así que no anoto nada por mi cuenta. "
                     "¿Este cargo va al libro? Si es así, dime en qué hoja y ciclo.")
        return "\n".join(lines)
    if "year" in q:
        lines.append(f"Cae en el ciclo que va en {p['sheet']} {p['year']}, y el libro de {p['year']} "
                     "todavía no existe. Lo dejo pendiente.")
        return "\n".join(lines)
    if "not_expense" in q:
        lines.append(f"Esto no parece un gasto (dice «{p['not_expense'].lower()}»). Si es un avance o un "
                     "desembolso para pagar un préstamo o una tarjeta, va en Abono a Deudas (🏦Préstamo 1–3, "
                     "💳Tarjeta 1–5), no en el libro; si son intereses o comisiones, no se anotan. "
                     "¿Qué hago con él?")
        return "\n".join(lines)
    if "cardlabel" in q:
        lines.append(f"Esta tarjeta no está en la lista de tarjetas del Financial {p['year']} (hoja Tarjetas, "
                     "columna Últimos 4), así que no sé qué poner en la columna Tarjeta. Hay que agregarla "
                     "primero; es un cambio aparte.")
        return "\n".join(lines)
    if "rate" in q:
        lines.append("Es en dólares. ¿A qué tasa lo cobró el banco?")
        return "\n".join(lines)

    for dup in p["duplicates"]:
        lines.append(f"⚠️ Ojo: se parece a {dup['sheet']}, fila {dup['row']}: {money(dup['amount'])}, "
                     f"{dup['concepto']}, {fecha(dup['date'], hour=False)}. ¿Es otro cargo?")
    if p.get("trip"):
        t = p["trip"]
        until = f" al {fecha(dt.date.fromisoformat(t['to']), hour=False)}" if t.get("to") else ""
        lines.append(f"🧳 Es del viaje «{t['name']}» (del {fecha(dt.date.fromisoformat(t['from']), hour=False)}"
                     f"{until}), así que va en los gastos de viaje.")
    if "category" in q and "concepto" in q:
        lines.append("No conozco este comercio. ¿Qué es, y en qué categoría lo anoto?")
    elif "category" in q:
        if p.get("gone"):
            lines.append(f"Antes iba en {p['gone']}, que ya no existe en el Financial {p['year']}.")
        lines.append(f"→ {p['sheet']}. ¿En qué categoría?")
        lines += [f"{i}. {c} ({note})" for i, (c, note) in enumerate(p["options"], 1)]
        lines.append("Responde con el número o el nombre." if p["options"] else
                     "Responde con el nombre de la categoría.")
    elif "concepto" in q:
        lines.append("¿Cómo lo escribo en el concepto?")
    elif "block" in q:
        why = "no tiene fila" if not p.get("block_rows") else "aparece más de una vez"
        lines.append(f"{p['category']} {why} en {p['sheet']}, así que no contaría bien en los totales. "
                     "Primero hay que arreglar eso; es un cambio aparte.")
    else:
        # The row is the write path's business, not theirs (2026-11-15).
        lines.append(f"→ {p['sheet']} · {p['category']}"
                     + (f" · {p['card_label']}" if p.get("card_label") else ""))
        e = p.get("effect")
        if e:
            line = f"{p['category']}: {money(e['before'])} → {money(e['after'])}"
            if e["budget"]:
                left = e["budget"] - e["after"]
                line += f" de {money(e['budget'])} " + (f"(quedan {money(left)})" if left >= 0
                                                          else f"(se pasa por {money(-left)})")
            else:
                line += " (sin presupuesto)"
            lines.append(line)
        lines.append("")
        excel = f" {MAC_USER}, ¿tienes el Excel cerrado en la Mac?" if p["windows"] else ""
        lines.append(f"¿Lo agrego?{excel} Responde «sí» a este mensaje.")
    return "\n".join(lines)


def complete(p):
    return not p["questions"] and not p["recorded"]


def apply(books, p):
    """The books as they will read once proposal p is written: its row taken,
    and its category's total moved, in its year's book."""
    sheet = by_year(books)[p["year"]]["sheets"][p["sheet"]]
    sheet["rows"][p["row"]] = {"B": p["category"], "E": p["amount_dop"], "F": p["when"].date(),
                               "H": concepto_final(p), "J": p["ref"], "K": p.get("card_label")}
    sheet["last"] = max(sheet["last"], p["row"])
    block = sheet["blocks"][p["category"]][0]
    block["actual"] = round((number(block["actual"]) or 0.0) + p["amount_dop"], 2)


def review(notices, books, merchant_list, cards, answers=None, windows=None, defaults=None, trips=None):
    """Proposals for several notices, oldest charge first, each made as if
    the complete ones before it had been written. `answers` maps a notice
    id to its propose() answers (rate, category, concepto). Reads only."""
    books, answers = by_year(copy.deepcopy(books)), answers or {}
    out = []
    for n in sorted(notices, key=lambda n: dt.datetime.fromisoformat(n["data"]["when"])):
        p = propose(n, books, merchant_list, cards, windows=windows, defaults=defaults, trips=trips,
                    **answers.get(n["id"], {}))
        if complete(p):
            apply(books, p)
        out.append(p)
    return out


def write_plan(p):
    """The plan write.py runs after their yes (ERWIN/WORKBOOK.md,
    *Writing a plan*): guards on the five cells (six with the TARJETA
    column), then the entry, in the workbook of the plan's year."""
    if not complete(p):
        raise IntakeError("the proposal still waits for: " + (", ".join(p["questions"]) or "nothing to do"))
    s, r = p["sheet"], p["row"]
    card = p.get("card_label")
    cells = [f"{s}!{c}{r}" for c in "BEFHJ" + ("K" if card else "")]
    day = p["when"].date().isoformat()
    text = concepto_final(p)
    return {"what": f"{s} {p['year']}: {p['category']} {p['amount_dop']:,.2f}, {text}, {day}, "
                    f"{card or p['bank']} {p['owner']}; notice {p['notice']}",
            "year": p["year"], "expect": cells, "moves": p["amount_dop"],
            "ops": [{"op": "guard", "cell": c, "empty": True} for c in cells] + [
                {"op": "set", "cell": f"{s}!B{r}", "category": p["category"]},
                {"op": "set", "cell": f"{s}!E{r}", "number": p["amount_dop"]},
                {"op": "color", "cell": f"{s}!E{r}", "rgb": p["rgb"]},
                {"op": "set", "cell": f"{s}!F{r}", "date": day, "format": "mm/dd/yyyy"},
                {"op": "set", "cell": f"{s}!H{r}", "text": text},
                {"op": "set", "cell": f"{s}!J{r}", "text": p["ref"]}]
                + ([{"op": "set", "cell": f"{s}!K{r}", "card": card}] if card else [])}


def plans_dir():
    return os.path.join(ymir_paths.division_dir("erwin"), "plans")


# --------------------------------------------------------------------------

def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Erwin's intake: see the module docstring.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("propose", help="the Finance message for a notice, and its plan when complete")
    p.add_argument("notice", help="a notice id waiting in TRAY/erwin/new/, or a notice file")
    p.add_argument("--rate", type=float, help="pesos per dollar, as the bank applied it")
    p.add_argument("--category", help="exactly as in Categorias")
    p.add_argument("--concepto", help="how the house writes the merchant")
    r = sub.add_parser("review", help="every notice waiting in the tray, proposed in a row; saves nothing")
    r.add_argument("--answer", nargs=3, action="append", default=[], metavar=("NOTICE", "WHAT", "VALUE"),
                   help="an answer for one notice: rate, category or concepto")
    c = sub.add_parser("cards", help="the card map")
    csub = c.add_subparsers(dest="action")
    add = csub.add_parser("add", help="add or replace a card")
    add.add_argument("bank", choices=tray.BANKS)
    add.add_argument("last4")
    add.add_argument("--cycle", required=True, choices=sorted(k for k in cycles.CARDS if k != "cash") + [OFF],
                     help=f"{OFF!r}: theirs, but not in the workbook")
    add.add_argument("--owner", required=True, choices=OWNERS)
    a = ap.parse_args()

    try:
        if a.cmd == "cards":
            cards = load_cards()
            if a.action == "add":
                cards = add_card(cards, a.bank, a.last4, a.cycle, a.owner)
                _write_json(cards_path(), {"about": "Which card is whose, and which cycle it follows "
                                                    "(SRC/etl/intake.py). Card endings stay out of git.",
                                           "cards": cards})
            for card in cards:
                print(f"{card['bank']} ···{card['last4']}  {card['owner']}  cycle {card['cycle']}")
            if not cards:
                print("no cards yet")
            return
        if a.cmd == "review":
            answers = {}
            for nid, what, value in a.answer:
                if what not in ("rate", "category", "concepto"):
                    raise IntakeError(f"an answer is a rate, a category or a concepto, not {what!r}")
                answers.setdefault(nid, {})[what] = float(value) if what == "rate" else value
            waiting, broken = [], []
            for path, n, bad in tray.pending("erwin"):
                (broken if bad else waiting).append((path, n, bad))
            unknown = sorted(set(answers) - {n["id"] for _, n, _ in waiting})
            if unknown:
                raise IntakeError("no notice waiting with the id " + ", ".join(unknown))
            cards = load_cards()
            # Only charges: a statement or an unread email has no "when" to sort by.
            notices = [n for _, n, _ in waiting if n["kind"] == "card_charge"]
            defaults = merchants.read_defaults()
            for problem in defaults["problems"]:
                print(f"DEFAULTS: {problem}")
            props = review(notices, read_books(notices, cards), merchants.load(), cards, answers,
                           defaults=defaults, trips=trips_file.load())
            for i, prop in enumerate(props, 1):
                state = ("ready" if complete(prop) else
                         "looks already recorded" if prop["recorded"] else
                         "waiting for " + ", ".join(prop["questions"]))
                print(f"--- {i} of {len(props)} · notice {prop['notice']} · {state}")
                print(message(prop))
                print()
            for path, _, bad in broken:
                print(f"--- DOES NOT CHECK OUT, left for Beto and Ana: {os.path.basename(path)}: {'; '.join(bad)}")
            if not props and not broken:
                print("nothing is waiting in the tray")
            return
        if os.path.exists(a.notice):
            with open(a.notice, encoding="utf-8") as fh:
                notice = json.load(fh)
        else:
            path = os.path.join(tray.folder("erwin"), f"{a.notice}.json")
            if not os.path.exists(path):
                raise IntakeError(f"no notice {a.notice} is waiting for Erwin")
            with open(path, encoding="utf-8") as fh:
                notice = json.load(fh)
        cards = load_cards()
        defaults = merchants.read_defaults()
        for problem in defaults["problems"]:
            print(f"DEFAULTS: {problem}")
        prop = propose(notice, read_books([notice], cards), merchants.load(), cards,
                       rate=a.rate, category=a.category, concepto=a.concepto,
                       defaults=defaults, trips=trips_file.load())
        print(message(prop))
        print()
        if complete(prop):
            out = os.path.join(plans_dir(), f"{prop['notice']}.json")
            _write_json(out, write_plan(prop))
            print(f"PLAN SAVED: {out}  (the {prop['year']} workbook)")
            print(f"After their yes:  python3 SRC/etl/write.py '{out}'")
            print(f"Then:             python3 SRC/center/tray.py close erwin {prop['notice']} done "
                  f"'{prop['sheet']} row {prop['row']}'")
        elif prop["recorded"]:
            print("LOOKS ALREADY RECORDED. Only after their yes:  python3 SRC/center/tray.py close erwin "
                  f"{prop['notice']} done 'already in {prop['recorded']['sheet']} row {prop['recorded']['row']}'")
        else:
            print("WAITING FOR: " + ", ".join(prop["questions"]))
    except (IntakeError, tray.NoticeError) as e:
        print(f"STOP -- {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
