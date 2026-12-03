#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Financial <year>.xlsx -> financial.json

Reads the Financial workbook and emits one normalized JSON document that both
dashboards (HTML and REACT) consume.

Design note: every block is located by its LABEL text, never by hard-coded
coordinates. The month sheets drift -- 'Ene' puts its income totals at S6/U6
while 'Ago' puts them at T4/V4 -- so anchoring on coordinates silently
mis-reads whichever months you did not happen to inspect.

Usage:
    python SRC/etl/build_data.py
    python SRC/etl/build_data.py --xlsx "path/to/other.xlsx" --out SRC/data/financial.json
"""

import argparse
import datetime as dt
import filecmp
import glob
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import zipfile
import unicodedata
from collections import Counter, defaultdict

import openpyxl

# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------

SRC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(SRC_ROOT)

# The workbook and BACKUPS/ live outside the repo -- see ymir_paths.py.
sys.path.insert(0, PROJECT_ROOT)
import ymir_paths  # noqa: E402

MONTHS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]

MONTH_META = {
    #        full name      emoji  tint       accent     ink
    "Ene": ("Enero",       "❄️", "#E4EFFE", "#6FA8DC", "#1B3A57"),
    "Feb": ("Febrero",     "\U0001f498", "#F4CCCC", "#CC4125", "#5C1A12"),
    "Mar": ("Marzo",       "\U0001f326️", "#F3EBF7", "#9A86C4", "#3B2A56"),
    "Abr": ("Abril",       "\U0001f338", "#F9EDF2", "#E0819F", "#5A2740"),
    "May": ("Mayo",        "#FCE5CD", "#FCE5CD", "#E69138", "#5C3310"),
    "Jun": ("Junio",       "\U0001f3d6️", "#FFF2CC", "#D9A404", "#5A4302"),
    "Jul": ("Julio",       "\U0001f334", "#FCE5CD", "#E07B39", "#5C2F10"),
    "Ago": ("Agosto",      "\U0001f980", "#FFF2CC", "#E69138", "#5C3310"),
    "Sep": ("Septiembre",  "\U0001f342", "#F4CCCC", "#980000", "#4A0000"),
    "Oct": ("Octubre",     "\U0001f383", "#FCE5CD", "#783F04", "#3D2002"),
    "Nov": ("Noviembre",   "✨", "#F3EBF7", "#8E7CB8", "#332552"),
    "Dic": ("Diciembre",   "\U0001f385", "#D9EAD3", "#5E9E62", "#1E3D20"),
}
# May's emoji is a butterfly; keep the table above readable by patching it here.
MONTH_META["May"] = ("Mayo", "\U0001f98b", "#FCE5CD", "#E69138", "#5C3310")

# Slots the template ships with but the user never filled in.
PLACEHOLDER_RE = re.compile(r"^(EJEMPLO|Nombre de tu Meta|Deuda \d+)", re.I)

# Currency markers that delimit a budget block. Almost everything is RD$, but
# 'Jul' and 'Oct' record the 🧳 Viaje savings goal in USD$ -- treating only RD$
# as valid truncates those blocks and loses the rows below.
CURRENCY_MARKERS = {"rd$": "DOP", "usd$": "USD", "us$": "USD", "$": "USD"}

# Warnings are shown to the user inside the dashboard, so they are written in
# Spanish rather than in parser vocabulary.
BLOCK_LABEL = {
    "fixed": "fixed expenses",
    "variable": "variable expenses",
    "savings": "savings contributions",
    "debtPayments": "debt payments",
}

# The workbook's year comes from its file name ("Financial 2027.xlsx"), set by
# main() through set_year(). 2026 is only the answer for a file whose name has
# no year, such as an old Google export.
FALLBACK_YEAR = 2026
YEAR = FALLBACK_YEAR
# A ledger date outside these years is a typo (Abr!F72 was once dated 3036).
# Ene's cycles start in December, so the year before is valid too.
VALID_YEARS = range(YEAR - 2, YEAR + 3)


def set_year(year):
    """Make `year` the workbook's year: meta.year, and the year a mistyped
    ledger date is corrected to."""
    global YEAR, VALID_YEARS
    YEAR = year
    VALID_YEARS = range(year - 2, year + 3)

warnings = []


def warn(msg):
    warnings.append(msg)
    print(f"  [warn] {msg}")


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def norm(v):
    """Normalize a cell's text for label matching: strip, collapse space, casefold."""
    if v is None:
        return ""
    s = unicodedata.normalize("NFKC", str(v))
    s = s.replace(" ", " ").replace("\t", " ").replace("\n", " ")
    return re.sub(r"\s+", " ", s).strip()


def key(v):
    return norm(v).casefold()


def num(v):
    """Coerce to float, turning cached Excel errors and junk into None."""
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        if f != f or f in (float("inf"), float("-inf")):
            return None
        return round(f, 2)
    s = norm(v)
    if s.startswith("#") or s == "":
        return None
    s = s.replace("RD$", "").replace(",", "").replace("$", "").strip()
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def pct(v):
    """Percentages arrive as 0..1 floats; cached #DIV/0! arrives as a string."""
    n = num(v)
    if n is None:
        return None
    if n < -50 or n > 50:  # e.g. the bogus 200 in unfilled template slots
        return None
    return round(n, 4)


def clean_date(v, sheet, coord):
    if not isinstance(v, (dt.datetime, dt.date)):
        return None
    d = v.date() if isinstance(v, dt.datetime) else v
    if d.year not in VALID_YEARS:
        warn(f"{sheet} had a transaction dated {d.year} (cell {coord}); "
             f"corrected to {YEAR}.")
        try:
            d = d.replace(year=YEAR)
        except ValueError:
            return None
    return d.isoformat()


def find_cells(ws, predicate, max_row=None, max_col=None):
    """Yield (row, col, value) for every cell matching predicate."""
    mr = max_row or min(ws.max_row, 80)
    mc = max_col or min(ws.max_column, 70)
    for r in range(1, mr + 1):
        for c in range(1, mc + 1):
            v = ws.cell(r, c).value
            if v is not None and predicate(v):
                yield r, c, v


def is_placeholder(name):
    n = norm(name)
    return not n or bool(PLACEHOLDER_RE.match(n))


# --------------------------------------------------------------------------
# Month sheets
# --------------------------------------------------------------------------

def read_currency_run(ws, header_row, label_col, start_offset=1, limit=40):
    """
    A budget block is the contiguous run of rows below the header whose currency
    marker column reads 'RD$'. The final row of that run is the block total.
    Returns (data_rows, total_row_or_None).
    """
    rows = []
    r = header_row + start_offset
    end = min(ws.max_row, header_row + limit)
    while r <= end:
        marker_a = key(ws.cell(r, label_col + 1).value)
        marker_b = key(ws.cell(r, label_col + 3).value)
        if marker_a in CURRENCY_MARKERS or marker_b in CURRENCY_MARKERS:
            rows.append(r)
            r += 1
        else:
            break
    if not rows:
        return [], None
    return rows[:-1], rows[-1]


def read_budget_block(ws, header_row, cat_col, sheet_name, block_name):
    """
    Layout, anchored on the 'Categoría' header cell at (header_row, cat_col):
        cat_col      -> category name
        cat_col + 1  -> 'RD$'         cat_col + 2 -> presupuestado
        cat_col + 3  -> 'RD$'         cat_col + 4 -> actual
    """
    data_rows, total_row = read_currency_run(ws, header_row, cat_col)
    items = []
    for r in data_rows:
        name = norm(ws.cell(r, cat_col).value)
        budget = num(ws.cell(r, cat_col + 2).value)
        actual = num(ws.cell(r, cat_col + 4).value)
        if not name:
            continue
        currency = CURRENCY_MARKERS.get(key(ws.cell(r, cat_col + 1).value), "DOP")
        items.append({
            "category": name,
            "budget": budget or 0.0,
            "actual": actual or 0.0,
            "currency": currency,
        })

    sheet_total = None
    if total_row:
        sheet_total = {
            "budget": num(ws.cell(total_row, cat_col + 2).value) or 0.0,
            "actual": num(ws.cell(total_row, cat_col + 4).value) or 0.0,
        }

    computed = {
        "budget": round(sum(i["budget"] for i in items), 2),
        "actual": round(sum(i["actual"] for i in items), 2),
    }
    currencies = {i["currency"] for i in items}
    if len(currencies) > 1:
        warn(
            f"In {sheet_name} the {BLOCK_LABEL.get(block_name, block_name)} block mixes "
            f"{' and '.join(sorted(currencies))}: the sheet total adds them up without converting. "
            f"Shown as-is, exactly as the workbook has it."
        )

    if sheet_total:
        for field in ("budget", "actual"):
            if abs(sheet_total[field] - computed[field]) > 1.0:
                warn(
                    f"In {sheet_name}, the {BLOCK_LABEL.get(block_name, block_name)} total "
                    f"({'budgeted' if field == 'budget' else 'actual'}) does not reconcile: "
                    f"the sheet says {sheet_total[field]:,.2f}, the rows add up to {computed[field]:,.2f}."
                )
    return items, computed, sheet_total


def read_month(wb, code):
    ws = wb[code]
    full, emoji, tint, accent, ink = MONTH_META[code]

    out = {
        "code": code,
        "name": full,
        "emoji": emoji,
        "theme": {"tint": tint, "accent": accent, "ink": ink},
        "quote": None,
        "income": [],
        "fixed": [],
        "variable": [],
        "savings": [],
        "debtPayments": [],
        "transactions": [],
        "totals": {},
    }

    # -- motivational quote (row 4-ish, column B) ---------------------------
    for r, c, v in find_cells(ws, lambda v: isinstance(v, str) and v.strip().startswith('"'), max_row=8, max_col=6):
        out["quote"] = norm(v).strip('"')
        break

    # -- income ------------------------------------------------------------
    inc_header = None
    for r, c, v in find_cells(ws, lambda v: key(v) == "estimado", max_row=20, max_col=12):
        inc_header = (r, c)
        break
    if inc_header:
        hr, est_col = inc_header
        act_col = est_col + 2
        for r, c, v in find_cells(ws, lambda v: key(v) == "actual", max_row=hr, max_col=12):
            if r == hr:
                act_col = c
                break
        # Unlike the expense blocks, income has no total row inside the run --
        # the 'Total de Ingresos' label sits below it -- so keep every row.
        data_rows, last = read_currency_run(ws, hr, est_col - 1, start_offset=2)
        for r in data_rows + ([last] if last else []):
            name = norm(ws.cell(r, 2).value)
            if not name:
                continue
            out["income"].append({
                "category": name,
                "budget": num(ws.cell(r, est_col + 1).value) or 0.0,
                "actual": num(ws.cell(r, act_col + 1).value) or 0.0,
                "currency": CURRENCY_MARKERS.get(key(ws.cell(r, est_col).value), "DOP"),
            })

    # -- the four 'Categoría' blocks --------------------------------------
    cat_headers = [(r, c) for r, c, v in find_cells(ws, lambda v: key(v) == "categoría", max_row=40)]
    for hr, hc in cat_headers:
        # Identify the block by the section title sitting above it.
        title = ""
        for up in range(hr - 1, max(0, hr - 4), -1):
            for probe in (hc, hc - 1, hc + 1):
                if probe < 1:
                    continue
                t = key(ws.cell(up, probe).value)
                if t:
                    title = t
                    break
            if title:
                break

        if "fijos" in title:
            bucket = "fixed"
        elif "variables" in title:
            bucket = "variable"
        elif "ahorro" in title:
            bucket = "savings"
        elif "deuda" in title:
            bucket = "debtPayments"
        else:
            continue

        items, computed, sheet_total = read_budget_block(ws, hr, hc, code, bucket)
        out[bucket] = items
        out["totals"][bucket] = sheet_total or computed

    # -- transaction ledger ------------------------------------------------
    # Case matters here: the ledger header is 'CATEGORÍA' in caps, while the four
    # budget blocks above use 'Categoría'. Matching case-insensitively finds the
    # budget header first and reads an empty ledger.
    led = None
    for r, c, v in find_cells(ws, lambda v: norm(v) == "CATEGORÍA", max_row=min(ws.max_row, 60)):
        led = (r, c)
        break
    if led:
        hr, cat_col = led
        monto_col = fecha_col = concepto_col = card_col = None
        for c in range(cat_col, min(ws.max_column, cat_col + 15) + 1):
            k = norm(ws.cell(hr, c).value).upper()
            if k == "MONTO":
                monto_col = c + 1
            elif k == "FECHA":
                fecha_col = c
            elif k == "CONCEPTO":
                concepto_col = c
            elif k == "TARJETA":                    # 2027 on: which card paid
                card_col = c
        for r in range(hr + 1, ws.max_row + 1):
            cat = norm(ws.cell(r, cat_col).value)
            amt = num(ws.cell(r, monto_col).value) if monto_col else None
            if not cat or amt is None:
                continue
            date = clean_date(ws.cell(r, fecha_col).value, code, f"F{r}") if fecha_col else None
            tx = {
                "category": cat,
                "amount": amt,
                "date": date,
                "concept": norm(ws.cell(r, concepto_col).value) if concepto_col else "",
            }
            if card_col:
                tx["card"] = norm(ws.cell(r, card_col).value) or None
            out["transactions"].append(tx)

    # -- derived totals ----------------------------------------------------
    t = out["totals"]
    income_actual = round(sum(i["actual"] for i in out["income"]), 2)
    income_budget = round(sum(i["budget"] for i in out["income"]), 2)
    fixed = t.get("fixed", {"budget": 0, "actual": 0})
    var = t.get("variable", {"budget": 0, "actual": 0})
    sav = t.get("savings", {"budget": 0, "actual": 0})
    debt = t.get("debtPayments", {"budget": 0, "actual": 0})

    spent = round(fixed["actual"] + var["actual"] + debt["actual"] + sav["actual"], 2)
    out["totals"]["income"] = {"budget": income_budget, "actual": income_actual}
    out["totals"]["spent"] = spent
    out["totals"]["balance"] = round(income_actual - spent, 2)

    # -- orphan categories: spent but invisible to the sheet's own SUMIF ----
    budgeted = {i["category"] for i in out["fixed"]} | {i["category"] for i in out["variable"]}
    orphans = Counter()
    for tx in out["transactions"]:
        if tx["category"] not in budgeted:
            orphans[tx["category"]] += tx["amount"]
    out["orphanCategories"] = [
        {"category": k, "amount": round(v, 2)} for k, v in orphans.most_common()
    ]
    out["orphanTotal"] = round(sum(orphans.values()), 2)

    return out


# --------------------------------------------------------------------------
# Deudas
# --------------------------------------------------------------------------

def read_debts(wb):
    ws = wb["Deudas"]
    debts = []
    # Each debt occupies a 5-column band; the 'Categoría' label marks its anchor.
    anchors = sorted({c for r, c, v in find_cells(ws, lambda v: key(v) == "categoría", max_row=10, max_col=60)})
    for c in anchors:
        name = norm(ws.cell(2, c).value)
        category = norm(ws.cell(6, c + 1).value)
        if is_placeholder(name) or is_placeholder(category):
            continue

        def lbl(row):
            return num(ws.cell(row, c + 2).value)

        rows_by_label = {}
        for r in range(6, 20):
            k = key(ws.cell(r, c).value)
            if k:
                rows_by_label[k] = r

        def by(prefix, default=None):
            for k, r in rows_by_label.items():
                if k.startswith(prefix):
                    return num(ws.cell(r, c + 2).value)
            return default

        schedule = []
        for r in range(29, 41):
            month = norm(ws.cell(r, c).value)
            amt = num(ws.cell(r, c + 1).value)
            if month and month.startswith("\U0001f4cd"):
                schedule.append({"month": month.replace("\U0001f4cd", ""), "amount": amt or 0.0})

        paid = num(ws.cell(24, c).value)
        remaining_pct = pct(ws.cell(18, c + 2).value)

        debts.append({
            "name": name,
            "category": category,
            "principal": by("monto pendiente"),
            "startMonth": norm(ws.cell(9, c + 2).value).replace("\U0001f4cd", ""),
            "annualRate": by("interés anual"),
            "termMonths": by("tiempo"),
            "monthlyPayment": by("cuota mensual"),
            "interestByTerm": by("total de intereses en base a número"),
            "interestByPayments": by("total de intereses en base a abonos"),
            "totalToPay": by("total a pagar"),
            "paid": paid,
            "remaining": num(ws.cell(24, c + 2).value),
            "progress": pct(ws.cell(18, c + 1).value),
            "remainingPct": remaining_pct,
            # 'A este ritmo pagarás tu deuda en...' lives well below the label
            # block at the top of each debt band.
            "monthsAtCurrentRate": num(ws.cell(43, c + 2).value),
            "schedule": schedule,
        })

    summary = {
        "totalOwed": num(ws.cell(4, 2).value),
        "paid": num(ws.cell(8, 2).value),
        "remaining": num(ws.cell(8, 4).value),
    }
    return debts, summary


# --------------------------------------------------------------------------
# Ahorros
# --------------------------------------------------------------------------

def read_savings(wb):
    ws = wb["Ahorros"]
    goals = []
    anchors = sorted({c for r, c, v in find_cells(ws, lambda v: key(v) == "meta", max_row=10, max_col=60)})
    for c in anchors:
        name = norm(ws.cell(2, c).value)
        category = norm(ws.cell(6, c).value)
        if is_placeholder(name):
            continue

        schedule = []
        for r in range(29, 41):
            month = norm(ws.cell(r, c).value)
            amt = num(ws.cell(r, c + 1).value)
            if month and month.startswith("\U0001f4cd"):
                schedule.append({"month": month.replace("\U0001f4cd", ""), "amount": amt or 0.0})

        target = num(ws.cell(8, c + 2).value)
        saved = num(ws.cell(41, c + 1).value)  # the 🎯 row is the real accumulated total

        # 'Madore' and 'A&LF Anniversary' are real, named goals whose target was
        # never filled in (Meta reads 1 or 0). Keep the goal, null the target, and
        # let the UI show it as "sin meta definida" rather than dropping it.
        if target is not None and target <= 1:
            warn(f"Goal «{name}» has no target amount on the Ahorros sheet, "
                 f"so it renders without a target line or percentage.")
            target = None

        goals.append({
            "name": name,
            "category": category,
            "currency": "DOP",  # refined from the month sheets in main()
            "target": target,
            "saved": saved or 0.0,
            "remaining": round(target - (saved or 0), 2) if target else None,
            "progress": pct(ws.cell(41, c + 2).value) if target else None,
            "monthsToGoal": num(ws.cell(43, c + 2).value) if target else None,
            "schedule": schedule,
        })

    # The sheet's own headline (Ahorros!C8) can read more than its goals add
    # up to -- the gap is the USD goal counted twice upstream. Showing
    # C8 as a tile directly above cards that sum to something else is a visible
    # contradiction, so the headline is derived from the goals and the sheet's
    # figure is surfaced as a note instead of silently overriding hers.
    sheet_saved = num(ws.cell(8, 3).value)
    sheet_remaining = num(ws.cell(12, 3).value)
    computed_saved = round(sum(g["saved"] or 0 for g in goals), 2)
    computed_remaining = round(sum(g["remaining"] or 0 for g in goals if g["remaining"]), 2)

    if sheet_saved is not None and abs(sheet_saved - computed_saved) > 1:
        warn(
            f"The Ahorros sheet shows {sheet_saved:,.2f} as total saved, but the goals "
            f"add up to {computed_saved:,.2f}. The goal sum is shown instead, so it "
            f"reconciles with RESUMEN and with each goal's card."
        )

    summary = {
        "totalSaved": computed_saved,
        "totalRemaining": computed_remaining,
        "sheetTotalSaved": sheet_saved,
        "sheetTotalRemaining": sheet_remaining,
    }
    return goals, summary


# --------------------------------------------------------------------------
# RESUMEN + Consolidado Manual
# --------------------------------------------------------------------------

def read_summary(wb):
    ws = wb["RESUMEN"]
    rows = []
    for i, code in enumerate(MONTHS):
        r = 13 + i * 2
        rows.append({
            "code": code,
            "label": norm(ws.cell(r, 9).value),
            "income": num(ws.cell(r, 11).value) or 0.0,
            "expenses": num(ws.cell(r, 13).value) or 0.0,
            "debt": num(ws.cell(r, 15).value) or 0.0,
            "savings": num(ws.cell(r, 17).value) or 0.0,
        })
    return {
        "totalIncome": num(ws.cell(4, 6).value),
        "totalExpenses": num(ws.cell(6, 6).value),
        "annualBalance": num(ws.cell(8, 6).value),
        "savingsBudgeted": num(ws.cell(30, 7).value),
        "savingsActual": num(ws.cell(32, 7).value),
        "debtBudgeted": num(ws.cell(30, 4).value),
        "debtActual": num(ws.cell(32, 4).value),
        "months": rows,
    }


def read_category_rollup(wb):
    if "Consolidado Manual" not in wb.sheetnames:
        return []
    ws = wb["Consolidado Manual"]
    out = []
    for r in range(2, ws.max_row + 1):
        name = norm(ws.cell(r, 1).value)
        total = num(ws.cell(r, 4).value)
        if not name or not total:
            continue
        out.append({
            "category": name,
            "fixed": num(ws.cell(r, 2).value) or 0.0,
            "variable": num(ws.cell(r, 3).value) or 0.0,
            "total": total,
            "share": pct(ws.cell(r, 5).value),
        })
    return sorted(out, key=lambda x: -x["total"])


# --------------------------------------------------------------------------
# Tarjetas (optional -- created in phase 2)
# --------------------------------------------------------------------------

def _iso(v):
    if isinstance(v, dt.datetime):
        return v.date().isoformat()
    return v.isoformat() if isinstance(v, dt.date) else None


def _day(v):
    n = num(v)
    return int(n) if n is not None and n == int(n) and 1 <= n <= 31 else None


def next_due(statement_due, due_day, today=None):
    """The statement's due date while it is ahead, else the next time the
    due day comes round (the month's last day for a 31 in a short month).
    The same rule as Tarjetas!N, worked out when the JSON is built so it is
    never a stale cached date."""
    import calendar
    today = today or dt.date.today()
    if statement_due and statement_due >= today:
        return statement_due
    if not due_day:
        return None
    y, m = today.year, today.month
    for _ in range(2):
        d = dt.date(y, m, min(due_day, calendar.monthrange(y, m)[1]))
        if d >= today:
            return d
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return None


def card_spend(wb):
    """{label: {month code: amount}} from each month's TARJETA column (2027
    on); {} for a workbook without it."""
    import redesign_cards as rc
    out = {}
    for code in MONTHS:
        if code not in wb.sheetnames or not rc.ledger_has_card_column(wb[code]):
            continue
        ws = wb[code]
        for r in range(rc.LEDGER_FIRST, rc.LEDGER_LAST + 1):
            label = norm(ws[f"{rc.LEDGER_CARD_COL}{r}"].value)
            amt = num(ws[f"E{r}"].value)
            if label and amt is not None:
                months = out.setdefault(label, {})
                months[code] = round(months.get(code, 0) + amt, 2)
    return out


def read_card_table(wb, ws, today=None):
    """The 2027 Tarjetas table (redesign_cards.py), one entry per card and
    currency, in the shape the dashboards already read (name, bank, limit,
    balance, cutDay, dueDay, minimum, apr, currency, isExample) plus the new
    fields. A figure the sheet leaves blank is null, never 0: available and
    use % are null while the balance is unknown. spendByMonth is on the
    card's first line only (its pesos line), so a sum over cards counts each
    charge once; the card's other lines carry null."""
    import redesign_cards as rc
    today = today or dt.date.today()
    spend = card_spend(wb)
    seen, cards = set(), []
    for ln in rc.read_lines(ws):
        label = norm(ln["label"])
        statement_due = ln["statementDue"].date() if isinstance(ln["statementDue"], dt.datetime) else (
            ln["statementDue"] if isinstance(ln["statementDue"], dt.date) else None)
        due = next_due(statement_due, _day(ln["dueDay"]), today)
        card = {
            "name": norm(ln["name"]) or label, "isExample": False, "bank": norm(ln["bank"]),
            "limit": num(ln["limit"]), "balance": num(ln["balance"]), "cutDay": _day(ln["cutDay"]),
            "dueDay": _day(ln["dueDay"]), "minimum": num(ln["minimum"]), "apr": pct(ln["apr"]),
            "currency": norm(ln["currency"]) or "DOP",
            "label": label, "last4": ln["last4"], "owner": norm(ln["owner"]) or None,
            "available": num(ln["available"]), "utilization": pct(ln["utilization"]),
            "nextDue": due.isoformat() if due else None, "daysToDue": (due - today).days if due else None,
            "statementCut": _iso(ln["statementCut"]), "statementDue": _iso(ln["statementDue"]),
            "statementBalance": num(ln["statementBalance"]), "noInterestPayment": num(ln["noInterestPayment"]),
            "chargesSinceCut": num(ln["chargesSinceCut"]), "paymentsSinceCut": num(ln["paymentsSinceCut"]),
            "paymentCategory": norm(ln["paymentCategory"]) or None, "note": norm(ln["note"]) or None,
            "spendByMonth": None if label in seen else spend.get(label, {}),
        }
        seen.add(label)
        cards.append(card)
    return cards


def read_cards(wb):
    if "Tarjetas" not in wb.sheetnames:
        return []
    ws = wb["Tarjetas"]
    import redesign_cards  # here, not at the top: it imports this module
    if redesign_cards.find_table(ws):
        return read_card_table(wb, ws)
    header_row = None
    for r, c, v in find_cells(ws, lambda v: key(v) in ("tarjeta", "nombre de la tarjeta"), max_row=20, max_col=20):
        header_row = r
        break
    if header_row is None:
        return []

    cols = {}
    for c in range(1, min(ws.max_column, 25) + 1):
        k = key(ws.cell(header_row, c).value)
        if k:
            cols[k] = c

    def pick(*names):
        for n in names:
            for k, c in cols.items():
                if k.startswith(n):
                    return c
        return None

    cmap = {
        "name": pick("tarjeta", "nombre"),
        "bank": pick("banco"),
        "limit": pick("límite", "limite"),
        "balance": pick("balance", "deuda"),
        "cutDay": pick("día de corte", "dia de corte", "corte"),
        "dueDay": pick("día de pago", "dia de pago", "vencim", "pago"),
        "minimum": pick("mínimo", "minimo"),
        "apr": pick("tasa", "interés", "interes", "apr"),
        "currency": pick("moneda"),
    }

    # Rows shipped with the sheet so the module has something to render before
    # the user fills in real cards. Flagged so the UI can label them clearly --
    # invented balances must never sit unmarked next to her real numbers.
    SAMPLES = {"visa popular", "mastercard bhd"}

    cards = []
    for r in range(header_row + 1, ws.max_row + 1):
        name = norm(ws.cell(r, cmap["name"]).value) if cmap["name"] else ""
        if key(name).startswith("total"):
            break  # the summary row closes the table
        if not name or is_placeholder(name):
            continue
        card = {"name": name, "isExample": name.casefold() in SAMPLES}
        for field, c in cmap.items():
            if field == "name" or not c:
                continue
            v = ws.cell(r, c).value
            card[field] = norm(v) if field in ("bank", "currency") else num(v)
        cards.append(card)
    return cards


# --------------------------------------------------------------------------
# Derived analytics
# --------------------------------------------------------------------------

def apply_savings_currency(months, savings):
    """
    The Ahorros sheet records no currency, but the monthly 'Abono a Ahorros'
    blocks do -- 'Jul' and 'Oct' mark 🧳 Viaje as USD$. Without this, a goal
    whose target is 800 dollars renders as RD$800.
    """
    by_category = {}
    for m in months:
        for item in m["savings"]:
            if item["currency"] != "DOP":
                by_category[item["category"]] = item["currency"]
    for g in savings:
        cur = by_category.get(g["category"])
        if cur:
            g["currency"] = cur
            warn(f"Goal «{g['name']}» is recorded in {cur}, not pesos: "
                 f"amounts are shown in {cur}.")
    return savings


def build_derived(months):
    """Cross-month rollups the dashboards need but the workbook does not store."""
    cat_by_month = defaultdict(lambda: defaultdict(float))
    cat_totals = Counter()
    weekly = defaultdict(float)
    all_tx = []

    for m in months:
        for tx in m["transactions"]:
            cat_by_month[tx["category"]][m["code"]] += tx["amount"]
            cat_totals[tx["category"]] += tx["amount"]
            all_tx.append({**tx, "month": m["code"]})
            if tx["date"]:
                d = dt.date.fromisoformat(tx["date"])
                iso = d.isocalendar()
                weekly[f"{iso[0]}-W{iso[1]:02d}"] += tx["amount"]

    categories = []
    for cat, total in cat_totals.most_common():
        categories.append({
            "category": cat,
            "total": round(total, 2),
            "share": round(total / sum(cat_totals.values()), 4) if cat_totals else 0,
            "byMonth": {k: round(v, 2) for k, v in cat_by_month[cat].items()},
            "count": sum(1 for t in all_tx if t["category"] == cat),
        })

    merchants = Counter()
    for t in all_tx:
        if t["concept"]:
            merchants[t["concept"]] += t["amount"]

    return {
        "categories": categories,
        "weekly": [{"week": k, "amount": round(v, 2)} for k, v in sorted(weekly.items())],
        "transactions": sorted(all_tx, key=lambda t: (t["date"] or "9999", t["category"])),
        "topMerchants": [{"name": k, "amount": round(v, 2)} for k, v in merchants.most_common(25)],
    }


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def read_copy(path, attempts=4):
    """
    Read the workbook through a copy in %TEMP%.

    Two reasons, both routine now that Excel is the source of truth:

      * While the workbook is open in Excel, openpyxl raises PermissionError
        on it -- and "open in Excel" is exactly the state you are in when you
        have just typed something and want to see it on the dashboard.
      * Saving in Excel is a write-to-temp-then-rename, and this folder is
        OneDrive-synced on top of that, so a copy started at the wrong instant
        can catch the file mid-swap. Hence the retries rather than one attempt.

    Falls back to the original path if copying never succeeds, so the caller
    still gets openpyxl's real error rather than one invented here.
    """
    dst = os.path.join(tempfile.gettempdir(), "ymir_read.xlsx")
    for i in range(attempts):
        try:
            shutil.copy2(path, dst)
            # A copy can succeed and still be short. OneDrive rewrites the
            # file as it syncs -- and hydrating a cloud-only placeholder is
            # itself a rewrite -- so the read can land mid-swap. copy2
            # reports no error for that: it just returns a truncated zip.
            # Verify before trusting it, or openpyxl fails later with an
            # opaque "File is not a zip file".
            if (os.path.getsize(dst) == os.path.getsize(path)
                    and zipfile.is_zipfile(dst)):
                return dst
        except (PermissionError, OSError):
            pass
        if i == attempts - 1:
            return path
        time.sleep(0.4)
    return path


SOURCE_STAMP = os.path.join(SRC_ROOT, "data", ".source-stamp")
BACKUP_DIR = ymir_paths.backups_dir()
BACKUP_KEEP = 10
BACKUP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{4} ")


def newest_backup():
    """The most recent file in BACKUPS/ that this script created, or None."""
    try:
        kept = sorted(f for f in os.listdir(BACKUP_DIR)
                      if f.lower().endswith(".xlsx") and BACKUP_RE.match(f))
    except OSError:
        return None
    return os.path.join(BACKUP_DIR, kept[-1]) if kept else None


def previous_stamp():
    try:
        with open(SOURCE_STAMP, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return None


def backup_workbook(src_path, snapshot_path):
    """
    Keep the last BACKUP_KEEP versions of the workbook.

    Now that Excel is the source of truth, this file is the only copy of the
    workbook that reflects current reality -- ARCHIVE/ holds the original
    Google state, not anything typed since. One bad save or a corrupted file
    would otherwise be unrecoverable.

    Copies the temp snapshot rather than the original: it is the exact bytes
    this build parsed, and it is readable even while Excel holds its lock on
    the real file. Skips when the workbook has not changed since the last
    build, so repeated `refresh.py` runs do not fill the folder with
    identical copies.
    """
    stamp = source_stamp(src_path)
    if stamp == previous_stamp():
        return None

    # The stamp lives in SRC/data/.source-stamp, which is gitignored -- so a
    # fresh clone has none and its very first build always looks like "the
    # workbook changed". That wrote a backup identical to the newest one we
    # already held, and rotated a genuinely older snapshot out of a 10-slot
    # history. Cloning is not an edit; it should not cost a slot.
    #
    # Comparing bytes is safe HERE, unlike in source_stamp() above: both of
    # these are files we own. snapshot_path is the temp copy already taken,
    # and the backup is our own earlier copy -- neither is the live workbook
    # that Excel holds a read lock on.
    previous = newest_backup()
    if previous and filecmp.cmp(previous, snapshot_path, shallow=False):
        return None

    try:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        name = f"{dt.datetime.now():%Y-%m-%d_%H%M} {os.path.basename(src_path)}"
        dest = os.path.join(BACKUP_DIR, name)
        shutil.copy2(snapshot_path, dest)
    except OSError as e:
        print(f"  [warn] could not back up the workbook: {e}")
        return None

    # Only rotate files this function created. The names start with a
    # timestamp, so a plain sort is oldest-first -- and anything else dropped
    # into the folder by hand is left alone rather than deleted as "oldest".
    kept = sorted(f for f in os.listdir(BACKUP_DIR)
                  if f.lower().endswith(".xlsx") and BACKUP_RE.match(f))
    for old in kept[:-BACKUP_KEEP]:
        try:
            os.remove(os.path.join(BACKUP_DIR, old))
        except OSError:
            pass
    print(f"  backup -> BACKUPS/{name}  ({len(kept[-BACKUP_KEEP:])} kept)")
    return dest


def source_stamp(path):
    """
    Identity of the workbook as (mtime, size) -- NOT a content hash.

    Hashing was tried and cannot work: while the workbook is open in Excel,
    reading its bytes raises PermissionError (Excel takes an exclusive read
    lock), so the digest is unavailable in exactly the situation that matters
    -- you have just typed something and want to see it. os.stat keeps working
    under that lock, and both fields move on save (verified: size 2724416 ->
    2725788, mtime +1.2s).

    Recording what was built, rather than comparing against the generated
    files' timestamps, also means OneDrive rewriting the workbook after a build
    costs at most one extra rebuild: the next build records the new stat and it
    settles, instead of looking stale forever.
    """
    st = os.stat(path)
    return f"{st.st_mtime_ns}:{st.st_size}"


def write_source_stamp(path):
    """Written by whoever builds -- refresh.py and serve_lan.py both route
    through this script, so the marker can never disagree with the data."""
    try:
        os.makedirs(os.path.dirname(SOURCE_STAMP), exist_ok=True)
        with open(SOURCE_STAMP, "w", encoding="utf-8") as f:
            f.write(source_stamp(path))
    except OSError:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", default=None)
    ap.add_argument("--out", default=os.path.join(SRC_ROOT, "data", "financial.json"))
    args = ap.parse_args()

    path = args.xlsx
    if not path:
        path = ymir_paths.current_workbook()
        if not path:
            sys.exit(
                "No .xlsx found in 'EXCEL DATA/' or ARCHIVE/ under\n"
                f"  {ymir_paths.describe()}\n"
                "Set YMIR_DATA_ROOT or copy ymir.config.json.example."
            )

    set_year(ymir_paths.workbook_year(path) or FALLBACK_YEAR)
    print(f"Reading {os.path.basename(path)} (year {YEAR})")
    local = read_copy(path)
    wb = openpyxl.load_workbook(local, data_only=True)
    # Before the stamp is overwritten -- backup_workbook compares against the
    # previous one to decide whether anything actually changed.
    backup_workbook(path, local)
    # Stamp the ORIGINAL, not the temp copy: that is the file serve_lan.py
    # will stat when deciding whether anything changed.
    write_source_stamp(path)

    print("  months...")
    months = [read_month(wb, code) for code in MONTHS if code in wb.sheetnames]

    print("  debts...")
    debts, debt_summary = read_debts(wb)

    print("  savings...")
    savings, savings_summary = read_savings(wb)
    apply_savings_currency(months, savings)

    print("  summary + rollup...")
    summary = read_summary(wb)
    rollup = read_category_rollup(wb)
    cards = read_cards(wb)

    print("  derived analytics...")
    derived = build_derived(months)

    doc = {
        "meta": {
            "generatedAt": dt.datetime.now().isoformat(timespec="seconds"),
            "source": os.path.basename(path),
            "currency": "RD$",
            "locale": "es-DO",
            "year": YEAR,
            "warnings": warnings,
        },
        "summary": summary,
        "months": months,
        "debts": debts,
        "debtSummary": debt_summary,
        "savings": savings,
        "savingsSummary": savings_summary,
        "categoryRollup": rollup,
        "cards": cards,
        "derived": derived,
    }

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)

    size = os.path.getsize(args.out) / 1024
    print(f"\nWrote {args.out} ({size:,.0f} KB)")
    print(f"  {len(months)} months, {len(derived['transactions'])} transactions, "
          f"{len(debts)} debts, {len(savings)} savings goals, {len(cards)} cards")
    if warnings:
        print(f"  {len(warnings)} warning(s) recorded in meta.warnings")

    # Reconciliation against the workbook's own RESUMEN.
    print("\nReconciliation vs RESUMEN:")
    ok = True
    for m, s in zip(months, summary["months"]):
        d_inc = abs(m["totals"]["income"]["actual"] - s["income"])
        d_exp = abs(m["totals"]["spent"] - s["expenses"])
        flag = "OK " if d_inc < 1 and d_exp < 1 else "!! "
        if flag != "OK ":
            ok = False
        print(f"  {flag}{m['code']}  income d={d_inc:>10,.2f}   expenses d={d_exp:>10,.2f}")
    print("  all months reconcile" if ok else "  MISMATCHES ABOVE -- investigate before building UI")


if __name__ == "__main__":
    main()
