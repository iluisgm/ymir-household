# -*- coding: utf-8 -*-
"""
Automatic recording of fixed recurring card charges, for the announcer
(announce.py). No model runs here. A rule in DIVISIONS/erwin/auto_rules.json
names a charge that is always the same kind of thing (the Claro bill, a
subscription): its merchant pattern, the concepto and the category to write,
the band the amount must fall in, and the words a ledger row of that month
may not start with (so a second one in the same cycle is looked at by a
person). A charge that passes every check is written through write.py, and
the family is told in one line. Anything else goes through the normal
proposal.

    {"name": "Claro, internet", "match": "^CLARO\\b.*0130$", "concepto": "Claro",
     "category": {"2026": "...", "2027": "..."}, "currency": "DOP",
     "min": 3000, "max": 3500, "same": ["claro"]}

A dollar rule adds "rate" and may use {amount} and {rate} in its concepto.

What the announcer has tried is kept in DIVISIONS/erwin/auto_state.json,
by notice id, so a restart resumes a retry and never repeats a write.
"""

import copy
import datetime as dt
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [REPO, HERE, os.path.join(os.path.dirname(HERE), "center")]
import intake  # noqa: E402
import ymir_paths  # noqa: E402

KEEP_DAYS = 60
MAX_ATTEMPTS = 3
RETRY_AFTER = dt.timedelta(minutes=10)
RECHECK_AFTER = dt.timedelta(minutes=5)
WRITE_TIMEOUT = 900


# --------------------------------------------------------------------------
# The rules
# --------------------------------------------------------------------------

def rules_path():
    return os.path.join(ymir_paths.division_dir("erwin"), "auto_rules.json")


def _check(rule):
    """Why a rule is unusable, or None."""
    if not isinstance(rule, dict):
        return "not an object"
    for key in ("name", "match", "concepto", "category", "currency", "min", "max"):
        if key not in rule:
            return f"no {key!r}"
    if not isinstance(rule["category"], dict) or not rule["category"]:
        return "'category' must map a year to a category"
    if rule["currency"] not in ("DOP", "USD"):
        return "currency is DOP or USD"
    if rule["currency"] == "USD" and not isinstance(rule.get("rate"), (int, float)):
        return "a dollar rule needs a numeric 'rate'"
    if not all(isinstance(rule[k], (int, float)) for k in ("min", "max")):
        return "'min' and 'max' are numbers"
    if not isinstance(rule.get("same", []), list):
        return "'same' is a list"
    try:
        re.compile(rule["match"])
        rule["concepto"].format(amount=1.0, rate=rule.get("rate"))
    except (re.error, KeyError, IndexError, ValueError, AttributeError) as e:
        return f"{type(e).__name__}: {e}"
    return None


def load_rules():
    """The usable rules; [] when there is no file. A bad rule is skipped
    with a warning, never a crash."""
    try:
        with open(rules_path(), encoding="utf-8-sig") as fh:
            raw = json.load(fh).get("rules", [])
    except FileNotFoundError:
        return []
    except (OSError, ValueError, AttributeError) as e:
        print(f"auto rules skipped -- {rules_path()}: {e}", flush=True)
        return []
    rules = []
    for i, rule in enumerate(raw if isinstance(raw, list) else []):
        why = _check(rule)
        if why:
            name = rule.get("name", i) if isinstance(rule, dict) else i
            print(f"auto rule {name!r} skipped -- {why}", flush=True)
        else:
            rules.append(rule)
    return rules


def rule_for(notice, rules):
    """The first rule that matches this charge's merchant and currency."""
    d = notice["data"]
    for rule in rules or []:
        if rule["currency"] == d["currency"] and re.search(rule["match"], d["merchant"] or "", re.IGNORECASE):
            return rule
    return None


def concepto_of(rule, amount):
    return rule["concepto"].format(amount=amount, rate=rule.get("rate"))


def _norm(text):
    return " ".join(str(text or "").lower().split())


def candidate(notice, rule, books, merchant_list, cards, defaults, trips, windows):
    """(proposal, None) when this charge may be written without asking, else
    (None, why). The proposal is for this notice alone, against a copy of the
    books: intake.review would first "apply" earlier proposals nobody has
    approved, and shift the row."""
    d = notice["data"]
    kw = dict(windows=windows, defaults=defaults, trips=trips)
    try:
        first = intake.propose(notice, copy.deepcopy(books), merchant_list, cards, **kw)
        if first.get("recorded"):
            return None, "already recorded"
        if "year" not in first:
            return None, "no workbook year for it"
        category = rule["category"].get(str(first["year"]))
        if not category:
            return None, f"the rule has no category for {first['year']}"
        p = intake.propose(notice, copy.deepcopy(books), merchant_list, cards,
                           rate=rule.get("rate") if d["currency"] == "USD" else None,
                           category=category, concepto=concepto_of(rule, d["amount"]), **kw)
    except intake.IntakeError as e:
        return None, str(e)
    if not intake.complete(p):
        return None, "still has questions: " + ", ".join(p["questions"])
    if p["duplicates"] or p.get("trip"):
        return None, "looks like a duplicate or a trip charge"
    if p.get("category") != category:
        return None, "category differs from the rule's"
    if not rule["min"] <= d["amount"] <= rule["max"]:
        return None, "the amount is outside the rule's band"
    rows = intake.by_year(books)[p["year"]]["sheets"][p["sheet"]]["rows"]
    same = [_norm(w) for w in rule.get("same", []) if _norm(w)]
    for cells in rows.values():
        h = _norm(cells.get("H"))
        if h and any(h.startswith(w) for w in same):
            return None, "the month already has a row like it"
    p["concepto_literal"] = True  # the rule's concepto already says the amount and the rate
    return p, None


# --------------------------------------------------------------------------
# What has been tried
# --------------------------------------------------------------------------

def state_path():
    return os.path.join(ymir_paths.division_dir("erwin"), "auto_state.json")


def load_state():
    try:
        with open(state_path(), encoding="utf-8") as fh:
            return json.load(fh).get("notices", {})
    except FileNotFoundError:
        return {}


def parse(iso):
    if not iso:
        return None
    t = dt.datetime.fromisoformat(iso)
    return t if t.tzinfo else t.replace(tzinfo=intake.AST)


def stamp(t):
    return t.isoformat(timespec="seconds")


def save_state(state, now=None):
    """Save atomically; entries older than KEEP_DAYS are dropped."""
    now = now or dt.datetime.now().astimezone()
    cutoff = now - dt.timedelta(days=KEEP_DAYS)
    for nid in [k for k, v in state.items() if parse(v.get("at")) and parse(v["at"]) <= cutoff]:
        del state[nid]
    intake._write_json(state_path(), {"about": "What the announcer's automatic recording has tried, by notice id "
                                               "(SRC/etl/auto.py).", "notices": state})


# --------------------------------------------------------------------------
# The write
# --------------------------------------------------------------------------

def write(plan_path):
    """Run write.py on a plan. (ok, error text): the STOP line, or the last
    line it printed. Timeouts and crashes are failures too."""
    try:
        r = subprocess.run([sys.executable, os.path.join(HERE, "write.py"), plan_path], cwd=REPO,
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"}, capture_output=True,
                           encoding="utf-8", errors="replace", timeout=WRITE_TIMEOUT)
    except subprocess.TimeoutExpired:
        return False, "write.py timed out"
    except Exception as e:  # noqa: BLE001 -- any failure is a failed attempt
        return False, f"{type(e).__name__}: {e}"
    if r.returncode == 0 and "RESULT applied" in (r.stdout or ""):
        return True, ""
    lines = [ln.strip() for ln in ((r.stdout or "") + "\n" + (r.stderr or "")).splitlines() if ln.strip()]
    stops = [ln for ln in lines if ln.startswith("STOP")]
    return False, stops[0] if stops else (lines[-1] if lines else f"exit {r.returncode}")


# --------------------------------------------------------------------------
# The messages, in Spanish: they are what Beto and Ana read
# --------------------------------------------------------------------------

def amount_text(p):
    if p["currency"] == "USD" and p.get("rate"):
        return f"{intake.money(p['amount'], 'USD')} × {p['rate']:g} = {intake.money(p['amount_dop'])}"
    return intake.money(p["amount"], p["currency"])


def ref(notice_id):
    return f"Ref. {notice_id[-6:]}"


def success_text(p):
    return (f"🤖 Anotado automático: {intake.concepto_final(p)} · {amount_text(p)} → {p['category']} "
            f"({p['sheet']})\n{ref(p['notice'])}")


def reason_es(error):
    low = (error or "").lower()
    if "excel" in low and ("open" in low or "abierto" in low):
        return "el Excel está abierto"
    if "onedrive" in low and "not running" in low:
        return "OneDrive no está corriendo"
    if "changed after the snapshot" in low:
        return "el libro cambió mientras lo escribía"
    return "el libro no aceptó el cambio"


def gave_up_text(p, error):
    return (f"⚠️ No pude anotarlo solo ({MAX_ATTEMPTS} intentos): {reason_es(error)}.\n"
            f"{intake.message(p)}\n{ref(p['notice'])}")


def lost_text(label, notice_id):
    return (f"⚠️ La anotación automática de {label} ya no está en el libro (¿OneDrive la deshizo?). "
            f"Pídele a Erwin que lo revise.\n{ref(notice_id)}")
