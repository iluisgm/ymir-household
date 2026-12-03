#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Erwin's merchant list (PHASE2.md §3.2, Stage 2): which category a
merchant's charges go to, and how the house writes its name in the concepto.

It is seeded from the ledger, where the concepto names the merchant in 427
of 428 rows, and it grows with what Beto and Ana teach Erwin. It
lives in the data half, DIVISIONS/erwin/merchants.json, never in git,
because it is built from their spending.

Three sources, in this order: what they taught, their own ledger, and
ERWIN/brands.json, well-known Dominican and online merchants (fuel,
pharmacies, supermarkets, couriers, ...). The brand list is public knowledge,
so it lives in the repo. It is used only when the first two do not know a
merchant, and its keys match only as whole words.

    python3 SRC/etl/merchants.py build                          # seed from the ledger, keeping what they taught
    python3 SRC/etl/merchants.py find "LA SIRENA J CONTRERAS" [--year 2027]   # what a bank's name suggests
    python3 SRC/etl/merchants.py list [--ask] [--brands]        # the list; only those to ask about; with brands
    python3 SRC/etl/merchants.py teach "PEDIDOSYA*MARKET" --concepto "PedidosYa Market" \
        --category "🛒 Supermercado" --by Ana [--year 2027]

A suggestion is a proposal and never a decision: the category is always
confirmed with them, and no amount is ever remembered (PHASE2.md §3.6).

**Two years (CATEGORIES-2027.md §4).** The list stays in 2026's names. A
charge that lands in 2026 or before is looked up exactly as always. A charge
that lands in 2027 or later (`--year`, default this calendar year) is looked
up in this order, each old name translated through the map in
`ERWIN/categories_2027.json` (`categories.in_year`):

  1. what they taught *for 2027* (`category_2027` on a taught entry);
  2. what they taught before, unless Beto's defaults file names the merchant
     with a key at least as long;
  3. Beto's defaults, `DIVISIONS/erwin/merchant_defaults_2027.json` (data
     half; a missing file means no defaults). Its keys match as whole words,
     like the brands, and the longest key wins: `UBER EATS` before `UBER`;
  4. the ledger and the brands, ranked against each other as always.

A translation that lands on null (a category gone in 2027) makes the
suggestion an `ASK:`. A bank name with one of the defaults' `not_expenses`
words (`DESEMBOLSO`, `INTERES`...) is flagged as not an expense: it is matched
as the start of a word, so `INTERESES` is caught too.

**A 2027 teaching** (`teach --year 2027`, or any `teach` from 2027 on) is
stored on the taught entry as `category_2027`, next to the 2026 `category`,
which it never changes; an entry taught only for 2027 has `"category": null`
and is invisible to 2026's lookups. `build` keeps taught entries whole, so it
survives a rebuild.
"""

import argparse
import datetime as dt
import json
import os
import re
import sys
import tempfile
import unicodedata
from collections import Counter

SRC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.dirname(SRC_ROOT), os.path.join(SRC_ROOT, "etl")]
import ymir_paths  # noqa: E402
import categories as cats  # noqa: E402

BRANDS = os.path.join(os.path.dirname(SRC_ROOT), "ERWIN", "brands.json")
RANK = {"told": 2, "ledger": 1, "brands": 0}
DEFAULTS_FILE = "merchant_defaults_2027.json"
# Keys from these sources match only as whole words of the bank's name.
WHOLE_WORDS = ("brands", "defaults")

# A key this long may match anywhere in a bank's merchant name; a shorter one
# only as its first word or words, or "MJ" would match inside other names.
MIN_ANYWHERE = 4
# Below this share of the rows, the category is offered with its alternatives
# instead of being suggested alone.
CLEAR = 0.8
MAX_CONCEPTO = 60


class MerchantError(ValueError):
    pass


def words(text):
    """Upper-case ASCII words, accents dropped and punctuation turned into
    spaces: "Wendy's" -> "WENDY S", "PedidosYa*Market" -> "PEDIDOSYA MARKET"."""
    s = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9]+", " ", s)).strip().upper()


def compact(text):
    return words(text).replace(" ", "")


def head(concepto):
    """The merchant part of a concepto; what follows " - " is a note.
    "Uber - Casa de Genesis" -> "Uber"."""
    return str(concepto).split(" - ")[0].strip()


def default_key(descriptor):
    """A bank's merchant name without the codes that change from charge to
    charge: "UBER *TRIP 5KD8H" -> "UBER TRIP"."""
    return " ".join(w for w in words(descriptor).split() if not any(ch.isdigit() for ch in w))


# --------------------------------------------------------------------------
# Seeding and finding
# --------------------------------------------------------------------------

def seed(rows):
    """One entry per merchant from ledger rows of (category, concepto, date):
    the name the house uses, its most used category, and whether that
    category is clear enough to suggest alone."""
    groups = {}
    for category, concepto, day in rows:
        name = head(concepto)
        key = compact(name)
        if not key:
            continue
        g = groups.setdefault(key, {"names": Counter(), "keys": set(), "cats": Counter(), "last": None})
        g["names"][name] += 1
        g["keys"].add(words(name))
        g["cats"][category] += 1
        if isinstance(day, dt.datetime):
            day = day.date()
        if isinstance(day, dt.date) and (g["last"] is None or day > g["last"]):
            g["last"] = day
    out = []
    for g in groups.values():
        seen = sum(g["cats"].values())
        category, n = g["cats"].most_common(1)[0]
        out.append({
            "concepto": g["names"].most_common(1)[0][0],
            "keys": sorted(g["keys"]),
            "category": category,
            "share": round(n / seen, 2),
            "seen": seen,
            "last": g["last"].isoformat() if g["last"] else None,
            "also": {c: k for c, k in g["cats"].most_common() if c != category},
            "ask": n / seen < CLEAR,
            "source": "ledger",
        })
    out.sort(key=lambda e: (-e["seen"], e["concepto"]))
    return out


def score(entry, descriptor):
    """How strongly a bank's merchant name matches an entry: the length of
    its longest key found in the name, or 0. A brand's key must be whole
    words of the name, so "OLE" never claims "SOLE" and "POLA" never claims
    "POLARIS". A brand that is also an everyday word stays off the list:
    whole words cannot tell the phone company Viva from "VIVA WYNDHAM"."""
    d_words, d_compact = words(descriptor), compact(descriptor)
    best = 0
    for key in entry["keys"]:
        k = key.replace(" ", "")
        if entry.get("source") in WHOLE_WORDS:
            hit = f" {key} " in f" {d_words} "
        else:
            hit = (len(k) >= MIN_ANYWHERE and k in d_compact) or d_words == key or d_words.startswith(key + " ")
        if hit:
            best = max(best, len(k))
    return best


def find(merchants, descriptor):
    """(entry, others): the merchant a bank's merchant name most likely is,
    and the other entries that matched too. (None, []) when none does. What
    they taught wins; then the longest key; then the ledger over a brand;
    then the most seen."""
    hits = [(e.get("source") == "told", score(e, descriptor), RANK.get(e.get("source"), 0),
             e.get("seen", 0), i) for i, e in enumerate(merchants)]
    hits = sorted((h for h in hits if h[1]), reverse=True)
    if not hits:
        return None, []
    return merchants[hits[0][4]], [merchants[h[4]] for h in hits[1:]]


def doubtful(best, others):
    """Whether a suggestion should be offered with its alternatives: its
    category varies, or it rests on a single ledger row that another match
    disagrees with (one "Burger King" filed under Supermercado should not
    outweigh the brand)."""
    if best.get("ask"):
        return True
    return (best.get("source") == "ledger" and best.get("seen", 0) < 2
            and any(o["category"] != best["category"] for o in others))


def brands(categories=None, source=BRANDS):
    """(entries, problems): the brand list as merchant entries. With the
    Categorias strings given, a brand whose category is not one of them is
    left out and named in problems."""
    with open(source, encoding="utf-8") as fh:
        raw = json.load(fh)["brands"]
    entries, problems = [], []
    for b in raw:
        wanted = [b["category"]] + list(b.get("or", []))
        missing = [c for c in wanted if categories is not None and c not in categories]
        if missing:
            problems.append(f"{b['concepto']}: {', '.join(missing)} not in Categorias")
            continue
        entries.append({"concepto": b["concepto"], "keys": sorted({words(k) for k in b["keys"]}),
                        "category": b["category"], "kind": b["kind"], "or": list(b.get("or", [])),
                        "ask": bool(b.get("or")), "source": "brands"})
    return entries, problems


def taught(descriptor, concepto, category, by, categories, key=None, today=None, year=None):
    """A new entry from what Beto or Ana said a bank's merchant name is.
    With a year from 2027 on, the category is that year's (one of
    `categories`, the year's list) and is kept as `category_2027`; the 2026
    `category` is left empty (None) for add_taught to fill from an earlier
    answer."""
    if category not in categories:
        raise MerchantError(f"{category!r} is not in Categorias!A, byte for byte")
    concepto = str(concepto).strip()
    if not concepto or len(concepto) > MAX_CONCEPTO or not concepto.isprintable():
        raise MerchantError(f"the concepto must be one line of up to {MAX_CONCEPTO} characters")
    k = words(key) if key else default_key(descriptor)
    if len(k.replace(" ", "")) < 2:
        raise MerchantError(f"no usable key in {descriptor!r}; give one with --key")
    entry = {"concepto": concepto, "keys": [k], "category": category, "source": "told",
             "by": by, "when": (today or dt.date.today()).isoformat(), "from": str(descriptor)}
    if year is not None and year >= cats.FIRST_YEAR:
        entry.update(category=None, category_2027=category, by_2027=by, when_2027=entry["when"])
    return entry


NEW_YEAR_FIELDS = ("category_2027", "by_2027", "when_2027")


def add_taught(merchants, entry):
    """The list with a taught entry added; an earlier one with the same key
    is replaced, because the newer answer wins. The two years are kept
    apart: a 2027 answer keeps the earlier 2026 category, and a 2026 answer
    keeps the earlier 2027 one."""
    same = [e for e in merchants if e.get("source") == "told" and e["keys"] == entry["keys"]]
    kept = [e for e in merchants if not (e.get("source") == "told" and e["keys"] == entry["keys"])]
    if same:
        old = same[0]
        if entry.get("category_2027") and entry.get("category") is None and old.get("category") is not None:
            entry = dict(entry, category=old["category"], by=old["by"], when=old["when"])
        elif not entry.get("category_2027") and old.get("category_2027"):
            entry = dict(entry, **{f: old[f] for f in NEW_YEAR_FIELDS if f in old})
    return [entry] + kept


def reseed(merchants, rows, brand_entries=()):
    """A fresh seed from the ledger, with everything they taught kept first
    and the brand list last."""
    return [e for e in merchants if e.get("source") == "told"] + seed(rows) + list(brand_entries)


# --------------------------------------------------------------------------
# A charge's year: 2027's categories (CATEGORIES-2027.md §4)
# --------------------------------------------------------------------------

def no_defaults():
    return {"entries": [], "not_expenses": [], "problems": []}


def read_defaults(source=None):
    """Beto's defaults for 2027 as merchant entries, one per key, plus the
    not-expense words and any problems. A missing file is no defaults; a
    file that cannot be read, or a category that is not one of 2027's, is a
    problem, left out, never a crash: the intake must still propose."""
    source = source or defaults_path()
    out = no_defaults()
    try:
        with open(source, encoding="utf-8") as fh:
            raw = json.load(fh)
    except FileNotFoundError:
        return out
    except (OSError, ValueError) as e:
        out["problems"].append(f"{os.path.basename(source)} could not be read: {e}")
        return out
    valid = set(cats.categories())
    for d in raw.get("defaults") or []:
        category = d.get("category")
        if category != "ask" and category not in valid:
            out["problems"].append(f"{category!r} is not a 2027 category; its merchants are left out")
            continue
        for k in d.get("merchants") or []:
            key = words(k)
            if key:
                out["entries"].append({"keys": [key], "category": None if category == "ask" else category,
                                       "ask": category == "ask", "source": "defaults"})
    ne = raw.get("not_expenses") or {}
    out["not_expenses"] = [w for w in (words(x) for x in ne.get("concepto_words") or []) if w]
    return out


def defaults_path():
    return os.path.join(ymir_paths.division_dir("erwin"), DEFAULTS_FILE)


def not_expense(text, defaults):
    """The not-expense words found in a bank's merchant name or a concepto,
    or None. Each word may start a longer one (INTERES catches INTERESES); a
    phrase must match word after word."""
    have = words(text or "").split()
    for phrase in (defaults or {}).get("not_expenses", []):
        want = phrase.split()
        for i in range(len(have) - len(want) + 1):
            if all(have[i + j].startswith(w) for j, w in enumerate(want)):
                return phrase
    return None


def _in_year(e, year, known):
    """A copy of an entry with its categories as they read in `year`, and
    what it was (`was`) when the translation changed it."""
    t = dict(e)
    src = e.get("source")
    if src == "defaults":
        return t
    if src == "told":
        new = e.get("category_2027") or cats.in_year(e.get("category"), year, known)
        t.update(category=new, ask=new is None)
    elif src == "ledger":
        top = e["seen"] - sum(e["also"].values())
        counts, order = Counter(), []
        for c, n in [(e["category"], top)] + list(e["also"].items()):
            new = cats.in_year(c, year, known)
            counts[new] += n
            if new not in order:
                order.append(new)
        gone = counts.pop(None, 0)
        if counts:
            category = max(counts, key=lambda c: (counts[c], -order.index(c)))
            n = counts[category]
        else:
            category, n = None, 0
        t.update(category=category, top=n, gone=gone, share=round(n / e["seen"], 2) if e["seen"] else 0,
                 also={c: k for c, k in counts.items() if c != category},
                 ask=(category is None or cats.in_year(e["category"], year, known) is None
                      or n / e["seen"] < CLEAR))
    elif src == "brands":
        category = cats.in_year(e["category"], year, known)
        alternatives = []
        for c in e.get("or", []):
            new = cats.in_year(c, year, known)
            if new is not None and new != category and new not in alternatives:
                alternatives.append(new)
        t.update(category=category, ask=category is None or bool(alternatives))
        t["or"] = alternatives
    if t.get("category") != e.get("category") and e.get("category") is not None:
        t["was"] = e.get("category")
    return t


def resolve(merchants, descriptor, year, defaults=None, known=()):
    """(entry, others) for a charge that lands in `year`, like find(). Before
    2027 it is find() itself, on the entries that have a 2026 category, which
    is every entry but one taught only for 2027. From 2027 the order is the
    module docstring's, every category is that year's, and an entry whose
    category is None (gone in 2027) is one to ask about. `known` are the
    year's own Categorias, which may hold a category added on request."""
    if year < cats.FIRST_YEAR:
        return find([e for e in merchants if e.get("category") is not None], descriptor)
    defaults = defaults or no_defaults()

    def hits(entries, ranked=False):
        out = []
        for i, e in enumerate(entries):
            s = score(e, descriptor)
            if s:
                out.append(((s, RANK.get(e.get("source"), 0), e.get("seen", 0)) if ranked else (s,), i, e))
        return [(h[0][0], h[2]) for h in sorted(out, key=lambda h: (h[0], h[1]), reverse=True)]

    told = [e for e in merchants if e.get("source") == "told"]
    new_told = hits([e for e in told if e.get("category_2027")])
    old_told = hits([e for e in told if not e.get("category_2027") and e.get("category") is not None])
    by_default = hits(defaults["entries"])
    rest = hits([e for e in merchants if e.get("source") != "told"], ranked=True)
    if old_told and by_default and by_default[0][0] >= old_told[0][0]:
        order = new_told + by_default + old_told + rest      # the defaults name this merchant
    else:
        order = new_told + old_told + by_default + rest
    if not order:
        return None, []
    named, _ = find(merchants, descriptor)                    # the house's name for the concepto
    out = []
    for _, e in order:
        t = _in_year(e, year, known)
        if t.get("source") == "defaults":
            t["concepto"] = named["concepto"] if named else None
        out.append(t)
    return out[0], out[1:]


# --------------------------------------------------------------------------
# The file, and the workbook
# --------------------------------------------------------------------------

def path():
    return os.path.join(ymir_paths.division_dir("erwin"), "merchants.json")


def load():
    try:
        with open(path(), encoding="utf-8") as fh:
            return json.load(fh).get("merchants", [])
    except FileNotFoundError:
        return []


def save(merchants):
    p = path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    data = {"about": "Erwin's merchant list (PHASE2.md §3.2), written by SRC/etl/merchants.py. "
                     "Entries from the ledger are rebuilt by 'build'; entries they taught are kept.",
            "written": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "merchants": merchants}
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), prefix=".partial-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        os.replace(tmp, p)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return p


def workbook(every=False):
    """(ledger rows of (category, concepto, date) from every year's workbook,
    the current workbook's Categorias strings). Every year, because the list
    is rebuilt from these rows: a January build from the new year alone would
    forget what the last one taught. With every=True, a third item: every
    workbook's Categorias strings together, 2026's names and 2027's, which is
    what the list (old names) and its 2027 teachings are checked against."""
    import openpyxl
    from build_data import MONTHS, read_copy
    current = ymir_paths.current_workbook()
    rows, categories, union = [], [], []
    # One at a time: read_copy() always copies to the same temp file.
    for path in sorted((set(ymir_paths.workbooks().values()) | {current}) - {None}):
        wb = openpyxl.load_workbook(read_copy(path), read_only=True, data_only=True)
        try:
            for m in MONTHS:
                ws = wb[m]
                ws.reset_dimensions()
                for b, _, _, e, f, _, h in ws.iter_rows(min_row=32, min_col=2, max_col=8, values_only=True):
                    if isinstance(b, str) and b.strip() and h and isinstance(e, (int, float)) \
                            and not isinstance(e, bool):
                        rows.append((b, str(h), f))
            names = [r[0] for r in wb["Categorias"].iter_rows(min_row=2, max_col=1, values_only=True) if r[0]]
            union += [n for n in names if n not in union]
            if path == current:
                categories = names
        finally:
            wb.close()
    return (rows, categories, union) if every else (rows, categories)


def year_categories(year):
    """The categories a teaching for a year from 2027 on may use: the 30 of
    ERWIN/categories_2027.json, plus anything added to that year's
    `Categorias!A` on request, when its workbook exists."""
    import openpyxl
    from build_data import read_copy
    names = list(cats.for_year(year))
    path = ymir_paths.workbooks().get(year)
    if path:
        wb = openpyxl.load_workbook(read_copy(path), read_only=True, data_only=True)
        try:
            names += [r[0] for r in wb["Categorias"].iter_rows(min_row=2, max_col=1, values_only=True)
                      if r[0] and r[0] not in names]
        finally:
            wb.close()
    return names


def line(e):
    """One entry for a person to read. An entry as resolve() returns it for
    2027 also says what it was in 2026 (`was`), or that it is gone."""
    category = e["category"] if e.get("category") is not None else "(no 2027 category: ask)"
    was = ""
    if "was" in e:
        was = f"; in 2026 {e['was']}" + (", gone in 2027" if e.get("category") is None else "")
    if e.get("source") == "defaults":
        return f"{e.get('concepto') or '?'} -> {category}  (Beto's default for 2027)"
    if e.get("source") == "told":
        if e.get("category_2027") and e.get("category") == e["category_2027"]:
            return (f"{e['concepto']} -> {category}  "
                    f"(taught for 2027 by {e['by_2027']} on {e['when_2027']}{was})")
        if e.get("category_2027") and e.get("category") is None:
            return (f"{e['concepto']} -> 2027: {e['category_2027']}  "
                    f"(taught by {e['by_2027']} on {e['when_2027']})")
        extra = (f"; 2027: {e['category_2027']}, taught by {e['by_2027']} on {e['when_2027']}"
                 if e.get("category_2027") else "")
        return f"{e['concepto']} -> {category}  (taught by {e['by']} on {e['when']}{extra}{was})"
    if e.get("source") == "brands":
        alternatives = f"; or {', '.join(e['or'])}" if e.get("or") else ""
        article = "an" if e["kind"][:1].lower() in "aeiou" else "a"
        return (f"{e['concepto']} -> {category}  ({article} {e['kind']}: a guess from the brand"
                f"{alternatives}{was})")
    also = ", ".join(f"{c} {n}" for c, n in e["also"].items())
    top = e.get("top", e["seen"] - sum(e["also"].values()))
    gone = f"; {e['gone']} in categories gone in 2027" if e.get("gone") else ""
    return (f"{e['concepto']} -> {category}  ({top} of {e['seen']} times"
            + (f"; also {also}" if also else "") + gone + was + ")")


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Erwin's merchant list: see the module docstring.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build", help="seed from the ledger, keeping what they taught")
    p = sub.add_parser("find", help="what a bank's merchant name suggests")
    p.add_argument("descriptor")
    p.add_argument("--year", type=int, help="the year the charge lands in (cycles.py); default this year")
    p = sub.add_parser("list", help="the list")
    p.add_argument("--ask", action="store_true", help="only the merchants to ask about")
    p.add_argument("--brands", action="store_true", help="include the brand list")
    p = sub.add_parser("teach", help="record what Beto or Ana said a merchant is")
    p.add_argument("descriptor", help="the merchant name as the bank writes it")
    p.add_argument("--concepto", required=True, help="how the house writes it")
    p.add_argument("--category", required=True, help="exactly as in Categorias")
    p.add_argument("--by", required=True, choices=ymir_paths.people())
    p.add_argument("--key", help="what to match on, when the bank's name carries codes")
    p.add_argument("--year", type=int, help="the year whose categories it is in; default this year. "
                                            "From 2027 it is kept as category_2027")
    a = ap.parse_args()

    try:
        if a.cmd == "build":
            # Every year's names: from January the current workbook has only
            # 2027's, and the list (and the brands) stay in 2026's.
            rows, _, categories = workbook(every=True)
            brand_entries, problems = brands(categories)
            merchants = reseed(load(), rows, brand_entries)
            used = {e["category"] for e in merchants} | {e.get("category_2027") for e in merchants}
            stray = sorted(used - set(categories) - {None})
            p = save(merchants)
            ledger = [e for e in merchants if e["source"] == "ledger"]
            told = [e for e in merchants if e["source"] == "told"]
            print(f"{len(rows)} ledger rows -> {len(ledger)} merchants "
                  f"({sum(not e['ask'] for e in ledger)} with a clear category, "
                  f"{sum(e['ask'] for e in ledger)} to ask about); "
                  f"{len(told)} taught entries kept; {len(brand_entries)} brands")
            for problem in problems:
                print(f"BRAND LEFT OUT: {problem}")
            if stray:
                print("NOT IN CATEGORIAS, check these: " + ", ".join(stray))
            print(f"written to {p}")
        elif a.cmd == "find":
            merchants = load()
            if not merchants:
                raise MerchantError("no merchant list yet; run: python3 SRC/etl/merchants.py build")
            year = a.year or ymir_paths.current_year()
            defaults = read_defaults() if year >= cats.FIRST_YEAR else no_defaults()
            for problem in defaults["problems"]:
                print(f"DEFAULTS: {problem}")
            word = not_expense(a.descriptor, defaults)
            if word:
                print(f"NOT AN EXPENSE in {year}: {word!r} in {a.descriptor!r}. A cash advance to pay a loan "
                      "goes in Abono a Deudas; interest and fees are not recorded. Ask them.")
                return
            best, others = resolve(merchants, a.descriptor, year, defaults)
            if best is None:
                print(f"UNKNOWN: nothing matches {a.descriptor!r}. Ask them what it is, then teach it.")
            else:
                print(("ASK: " if doubtful(best, others) else "") + line(best))
                for e in others[:3]:
                    print("  also matched: " + line(e))
        elif a.cmd == "list":
            for e in load():
                if (not a.ask or e.get("ask")) and (a.brands or e.get("source") != "brands"):
                    print(("ASK  " if e.get("ask") else "     ") + line(e))
        elif a.cmd == "teach":
            year = a.year or ymir_paths.current_year()
            if year >= cats.FIRST_YEAR:
                entry = taught(a.descriptor, a.concepto, a.category, a.by, year_categories(year),
                               key=a.key, year=year)
            else:
                _, categories = workbook()
                entry = taught(a.descriptor, a.concepto, a.category, a.by, categories, key=a.key)
            save(add_taught(load(), entry))
            what = (f"{entry['category_2027']} (for {year} on)" if entry.get("category_2027")
                    else entry["category"])
            print(f"taught: {entry['keys'][0]} -> {entry['concepto']}, {what}")
    except MerchantError as e:
        print(f"STOP -- {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
