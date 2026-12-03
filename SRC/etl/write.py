#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
The write path (PHASE2.md §5, Stage 3): one command that changes the workbook's
data safely.

    python3 SRC/etl/write.py plan.json               # test on a copy, then apply
    python3 SRC/etl/write.py plan.json --copy-only   # test on a copy, change nothing
    python3 SRC/etl/write.py recheck <md5>           # minutes later: still applied?
    python3 SRC/etl/write.py recheck <md5> --wait 300   # the same, after waiting itself

What it does, in order, stopping at the first problem:

  1. checks the plan against the workbook: sheets exist, categories exist in
     `Categorias`, every cell the change will touch is guarded, and every
     ledger amount it writes or moves will be counted by a total (its category
     has one Fijos or Variables row, whose SUMIF range covers the row);
  2. takes a verified snapshot (snapshot.py), refusing when OneDrive is not
     running or the workbook is open in Excel here;
  3. applies the plan to a copy through Excel and gates it (write_gates.py);
  4. applies it to the live workbook and gates it again against the snapshot.
     On the Mac Excel edits the live file in place (excel_mac.py). On Windows
     the gated copy is promoted over it (excel_win.py): the whole file is
     replaced, so Excel must be closed on both machines;
  5. if a live gate fails, it restores the snapshot;
  6. writes the RESULT in the journal, then rebuilds the dashboards
     (refresh.py). The RESULT comes first, so a failed rebuild can never
     leave an applied change without one.

The plan itself is kept beside its snapshot in BACKUPS/PRE-CHANGE/ as
"<id> plan.json".

It never decides *what* to change. Erwin (or a person) writes the
plan, and it is confirmed with Beto or Ana before this runs.

A plan is JSON:

    {
      "what":   "one line for the journal",
      "year":   2027,                           // whose workbook; leave it out for the current one
      "expect": ["Oct!B52", "Oct!E52", ...],   // every cell the change types or edits
      "moves":  2348.00,                        // what every dependent total moves by;
                                                // null: nothing may move; "any": several amounts
      "relabel": {"Qik ···2222": "Qik ···1111"}, // optional: a planned rename; formulas that only
                                                // show the new label are not moved totals
      "ops": [
        {"op": "guard", "cell": "Oct!B52", "empty": true},
        {"op": "guard", "cell": "Oct!E50", "number": 1234.56},
        {"op": "guard", "cell": "Oct!B50", "text": "🛒 Supermercado"},
        {"op": "guard", "cell": "Oct!F32", "date": "2026-08-09"},
        {"op": "set",   "cell": "Oct!B52", "category": "🛒 Supermercado"},
        {"op": "set",   "cell": "Oct!E52", "number": 2348},
        {"op": "set",   "cell": "Oct!F52", "date": "2026-09-21", "format": "mm/dd/yyyy"},
        {"op": "set",   "cell": "Oct!H52", "text": "La Sirena"},
        {"op": "set",   "cell": "Oct!K52", "card": "Qik ···2222"},   // 2027 on: the TARJETA column
        {"op": "set",   "cell": "Oct!I14", "formula": "=24636+22604+24000"},
        {"op": "color", "cell": "Oct!E52", "rgb": "5D7946"},
        {"op": "copy",  "from": "Oct!B51:J51", "to": "Oct!B50"},
        {"op": "clear", "cell": "Oct!B51"},
        {"op": "format","cell": "Oct!F52", "numberFormat": "mm/dd/yyyy"}
      ]
    }

Every cell in "expect" must have a guard, so the state the plan was written
against is checked, cell by cell, before anything changes.
"""

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from decimal import Decimal

import openpyxl
from openpyxl.utils.cell import range_boundaries

SRC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(SRC_ROOT)
sys.path[:0] = [PROJECT_ROOT, os.path.join(SRC_ROOT, "etl")]
import ymir_paths  # noqa: E402
import redesign_cards  # noqa: E402
import snapshot  # noqa: E402
import write_gates  # noqa: E402
from build_data import MONTHS  # noqa: E402

# Unlocked 2026-09-23 after a --copy-only run on Beto's machine passed 15/15
# gates (PHASE2.md §14). Set it back to False to keep Windows to copies again.
WINDOWS_LIVE = True

EXCEL_EPOCH = dt.date(1899, 12, 30)
RISKY_TEXT = re.compile(r"^[\s\d.,/:%$()+\-]+$")

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


class PlanError(ValueError):
    pass


def say(text=""):
    print(text, flush=True)


def stop(msg):
    say(f"\nSTOP -- {msg}\n")
    sys.exit(1)


def md5(path):
    with open(path, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


def backend():
    if sys.platform == "darwin":
        import excel_mac as b
    elif os.name == "nt":
        import excel_win as b
    else:
        stop("the write path needs Excel: macOS or Windows")
    return b


# --------------------------------------------------------------------------
# The plan
# --------------------------------------------------------------------------

def split_cell(ref, what="cell"):
    if "!" not in ref:
        raise PlanError(f"{what} {ref!r} needs a sheet: Sheet!A1")
    sheet, addr = ref.rsplit("!", 1)
    addr = addr.replace("$", "").upper()
    try:
        range_boundaries(addr)
    except ValueError:
        raise PlanError(f"{what} {ref!r} is not a cell or range")
    return sheet.strip("'"), addr


def ratio(x):
    n, d = Decimal(str(x)).as_integer_ratio()
    return str(n), str(d)


def serial(iso):
    return str((dt.date.fromisoformat(iso) - EXCEL_EPOCH).days)


def clean_text(t, where):
    if not isinstance(t, str) or not t:
        raise PlanError(f"{where}: text must be a non-empty string")
    if "\t" in t or "\n" in t:
        raise PlanError(f"{where}: text may not contain tabs or line breaks")
    # Excel would read these as a number, a date or a formula; the leading
    # apostrophe keeps them text, as it does when typing.
    if RISKY_TEXT.match(t) or t[0] in "=+-@":
        return "'" + t
    return t


def plan_year(path):
    """The year whose workbook the plan changes, or None for the current one.
    Raises PlanError."""
    try:
        with open(path, encoding="utf-8") as fh:
            year = json.load(fh).get("year")
    except (OSError, ValueError, AttributeError) as e:
        raise PlanError(f"cannot read the plan: {e}")
    if not (year is None or (isinstance(year, int) and not isinstance(year, bool) and 2000 <= year <= 2099)):
        raise PlanError('"year" is a year such as 2027, or left out for the current workbook')
    return year


def plan_relabel(path):
    """The plan's planned renames, {old: new} (strings), or {}."""
    try:
        with open(path, encoding="utf-8") as fh:
            relabel = json.load(fh).get("relabel") or {}
    except (OSError, ValueError) as e:
        raise PlanError(f"cannot read the plan: {e}")
    if not isinstance(relabel, dict) or not all(isinstance(k, str) and k and isinstance(v, str) and v
                                                  for k, v in relabel.items()):
        raise PlanError('"relabel" maps old strings to new ones')
    return relabel


def load_plan(path, workbook):
    """(what, encoded ops, expected cells, moves). Raises PlanError."""
    try:
        with open(path, encoding="utf-8") as fh:
            plan = json.load(fh)
    except (OSError, ValueError) as e:
        raise PlanError(f"cannot read the plan: {e}")

    what = snapshot.one_line(plan.get("what", ""))
    if not what:
        raise PlanError('"what" is required: one line for the journal')
    if not plan.get("expect"):
        raise PlanError('"expect" is required: every cell the change types or edits')
    expected = {split_cell(c, "expect") for c in plan["expect"]}
    moves = plan.get("moves", None)
    if not (moves is None or moves == "any" or isinstance(moves, (int, float))):
        raise PlanError('"moves" is a number, null or "any"')

    copy, tmp = snapshot.stable_copy(workbook)  # never read the live file mid-sync
    if not copy:
        raise PlanError("could not get a stable copy of the workbook to check the plan against")
    try:
        wb = openpyxl.load_workbook(copy, read_only=True)
        sheets = set(wb.sheetnames)
        categories = [r[0] for r in wb["Categorias"].iter_rows(min_row=1, max_col=1, values_only=True)]
        card_cells = {label: cell for cell, label in redesign_cards.card_list(wb)}
        wb.close()
        ledger = read_ledger(copy, month_sheets(plan))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    encoded, guarded = [], set()
    for i, op in enumerate(plan.get("ops") or [], 1):
        kind = op.get("op")
        where = f"op {i} ({kind})"
        if kind in ("guard", "set", "color", "clear", "format"):
            sheet, addr = split_cell(op.get("cell", ""), where)
        elif kind == "copy":
            sheet, addr = split_cell(op.get("from", ""), where)
            to_sheet, to_addr = split_cell(op.get("to", ""), where)
            if to_sheet != sheet:
                raise PlanError(f"{where}: copy within one sheet only")
        else:
            raise PlanError(f"{where}: unknown operation")
        if sheet not in sheets:
            raise PlanError(f"{where}: no sheet named {sheet!r}")

        if kind == "guard":
            guarded.add((sheet, addr))
            if op.get("empty"):
                fields = ["empty"]
            elif "text" in op:
                fields = ["text", op["text"]]
            elif "number" in op:
                fields = ["number", *ratio(op["number"])]
            elif "date" in op:
                fields = ["date", serial(op["date"])]
            else:
                raise PlanError(f"{where}: a guard needs empty, text, number or date")
            encoded.append("\t".join(["guard", sheet, addr, *fields]))
        elif kind == "set":
            if "category" in op:
                name = op["category"]
                if name not in categories:
                    raise PlanError(f"{where}: {name!r} is not in Categorias!A, byte for byte")
                fields = ["category", sheet, addr, str(categories.index(name) + 1)]
            elif "card" in op:
                # Copied inside Excel from its cell in the TARJETAS list, so it
                # is never retyped, like a category.
                name = op["card"]
                if not card_cells:
                    raise PlanError(f"{where}: this workbook has no TARJETAS list (Categorias); "
                                    "its ledger has no card column")
                if name not in card_cells:
                    raise PlanError(f"{where}: {name!r} is not in the TARJETAS list (Categorias), byte for byte")
                fields = ["card", sheet, addr, card_cells[name]]
            elif "number" in op:
                fields = ["number", sheet, addr, *ratio(op["number"])]
            elif "text" in op:
                fields = ["text", sheet, addr, clean_text(op["text"], where)]
            elif "formula" in op:
                f = op["formula"]
                if not isinstance(f, str) or not f.startswith("=") or "\t" in f:
                    raise PlanError(f"{where}: a formula starts with '='")
                fields = ["formula", sheet, addr, f]
            elif "date" in op:
                fields = ["date", sheet, addr, serial(op["date"]), op.get("format", "mm/dd/yyyy")]
            else:
                raise PlanError(f"{where}: set needs category, card, number, text, formula or date")
            encoded.append("\t".join(fields))
        elif kind == "color":
            rgb = str(op.get("rgb", "")).lstrip("#")
            if not re.fullmatch(r"[0-9A-Fa-f]{6}", rgb):
                raise PlanError(f"{where}: rgb is six hex digits, e.g. 5D7946")
            encoded.append("\t".join(["color", sheet, addr] + [str(int(rgb[j:j + 2], 16)) for j in (0, 2, 4)]))
        elif kind == "copy":
            encoded.append("\t".join(["copy", sheet, addr, to_addr]))
        elif kind == "clear":
            encoded.append("\t".join(["clear", sheet, addr]))
        elif kind == "format":
            nf = op.get("numberFormat")
            if not nf or "\t" in nf:
                raise PlanError(f"{where}: numberFormat is required")
            encoded.append("\t".join(["format", sheet, addr, nf]))

    changes = [e for e in encoded if not e.startswith("guard\t")]
    if not guarded or not changes:
        raise PlanError("a plan needs guards and at least one change")
    unguarded = sorted(expected - guarded)
    if unguarded:
        raise PlanError("every expected cell needs a guard first; missing: "
                        + ", ".join(f"{s}!{c}" for s, c in unguarded))
    check_ledger(plan["ops"], ledger)
    return what, encoded, expected, moves


def month_sheets(plan):
    """The month sheets a plan names: the ledgers check_ledger has to read."""
    names = set()
    for op in plan.get("ops") or []:
        for key in ("cell", "to"):
            ref = op.get(key)
            if isinstance(ref, str) and "!" in ref:
                names.add(ref.rsplit("!", 1)[0].strip("'"))
    return names & set(MONTHS)


def read_ledger(path, months):
    """{month: (cells, blocks)}: the category (B) and amount (E) cells of each
    month as they are now, keyed (row, column), and for each category the
    block rows that total it, as (actual cell, first, last) ledger rows."""
    if not months:
        return {}
    wv = openpyxl.load_workbook(path, read_only=True, data_only=True)
    wf = openpyxl.load_workbook(path, read_only=True)
    try:
        out = {}
        for m in months & set(wv.sheetnames):
            ws = wv[m]
            ws.reset_dimensions()
            cells = {}
            for r, (b, _, _, e) in enumerate(ws.iter_rows(min_col=2, max_col=5, values_only=True), 1):
                cells[(r, 2)], cells[(r, 5)] = b, e
            blocks = {}
            for cat, cell, first, last, _ in write_gates.block_rows(wv[m], wf[m]):
                if cat:
                    blocks.setdefault(cat, []).append((cell, first, last))
            out[m] = (cells, blocks)
        return out
    finally:
        wv.close()
        wf.close()


def check_ledger(ops, ledger):
    """Stop a plan that would leave ledger money out of every total.

    Replays the plan's changes on the category (B) and amount (E) cells of the
    months it touches. Every ledger row it leaves holding an amount needs a
    category with exactly one row in that month's Fijos or Variables block,
    and has to sit inside the ledger rows that block row's SUMIF counts.
    Otherwise the money is in the ledger and in no total, and nothing fails:
    not Excel, and not a gate watching how totals move, because none does."""
    state = {m: dict(cells) for m, (cells, _) in ledger.items()}
    touched = set()
    for op in ops:
        kind = op["op"]
        if kind not in ("set", "clear", "copy"):
            continue
        sheet, addr = split_cell(op["from" if kind == "copy" else "cell"])
        if sheet not in state:
            continue
        cells = state[sheet]
        c1, r1, c2, r2 = range_boundaries(addr)
        if kind == "copy":
            tc, tr = range_boundaries(split_cell(op["to"])[1])[:2]
            written = {(tr + r - r1, tc + c - c1): cells.get((r, c))
                       for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)}
        else:
            value = None if kind == "clear" else next(
                op[k] for k in ("category", "card", "number", "text", "formula", "date") if k in op)
            written = {(r, c): value for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)}
        for (r, c), v in written.items():
            if c in (2, 5) and r >= write_gates.LEDGER_FIRST:
                cells[(r, c)] = v
                touched.add((sheet, r))

    for sheet, r in sorted(touched, key=lambda k: (MONTHS.index(k[0]), k[1])):
        cat, amount = state[sheet].get((r, 2)), state[sheet].get((r, 5))
        if amount in (None, ""):
            continue
        if not (isinstance(cat, str) and cat.strip()):
            raise PlanError(f"{sheet}!E{r} would hold an amount with no category in {sheet}!B{r}; "
                            "no total counts it")
        rows = ledger[sheet][1].get(cat, [])
        if not rows:
            raise PlanError(f"{sheet}!B{r}: {cat!r} has no row in {sheet}'s Fijos or Variables block, "
                            f"so no total would count {sheet}!E{r}. Giving it a row is a change of its own")
        if len(rows) > 1:
            raise PlanError(f"{sheet}!B{r}: {cat!r} is listed {len(rows)} times in {sheet}'s blocks "
                            f"({', '.join(sheet + '!' + c for c, _, _ in rows)}), so {sheet}!E{r} "
                            f"would be counted {len(rows)} times")
        cell, first, last = rows[0]
        if first is None:
            raise PlanError(f"{sheet}!B{r}: cannot tell which ledger rows {sheet}!{cell} counts for {cat!r}; "
                            "it is not the template's SUMIF over its own category")
        if not first <= r <= last:
            raise PlanError(f"{sheet}!B{r}: {sheet}!{cell} counts {cat!r} only in ledger rows {first}-{last}, "
                            f"so row {r} would be counted in no total. Fixing that range is a change of its own")


# --------------------------------------------------------------------------
# Steps
# --------------------------------------------------------------------------

def wait_for_new_bytes(path, old, seconds=90):
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            if md5(path) != old:
                return True
        except OSError:
            pass
        time.sleep(1)
    return False


def stable_copy_to(path, dest):
    copy, tmp = snapshot.stable_copy(path)
    if not copy:
        return False
    shutil.copyfile(copy, dest)
    shutil.rmtree(tmp, ignore_errors=True)
    return True


def restore(taken, live):
    """Put the snapshot back over the live workbook; keep the failed state beside it."""
    failed = os.path.join(snapshot.snapshot_dir(), f"FAILED {taken['id']} {os.path.basename(live)}")
    try:
        shutil.copyfile(live, failed)
    except OSError:
        failed = None
    shutil.copy2(taken["path"], live)
    ok = md5(live) == taken["md5"]
    return ok, failed


def run(plan_path, copy_only=False, refresh=True):
    b = backend()
    try:
        year = plan_year(plan_path)
    except PlanError as e:
        stop(f"the plan is not valid: {e}")
    live = snapshot.live_workbook(year)  # stops here while that year's workbook does not exist
    try:
        b.ensure_closed(live)
    except b.ExcelError as e:
        stop(str(e))

    try:
        what, encoded, expected, moves = load_plan(plan_path, live)
        relabel = plan_relabel(plan_path)
    except PlanError as e:
        stop(f"the plan is not valid: {e}")
    say(f"Plan: {what}")
    say(f"  workbook: {os.path.basename(live)}")
    say(f"  {len(encoded)} operations, {len(expected)} cells expected to change, "
        f"totals move by {'nothing' if moves is None else moves}\n")

    taken = snapshot.take(what, year=year)
    sid = taken["id"]
    # The exact plan, kept beside its snapshot: snapshot, plan and journal line
    # together say what was done, to what, and why.
    shutil.copyfile(plan_path, os.path.join(snapshot.snapshot_dir(), f"{sid} plan.json"))
    say(f"SNAPSHOT OK  {sid}  (md5 {taken['md5'][:12]}; plan kept beside it)\n")
    work = tempfile.mkdtemp(prefix="ymir_write_")
    test = os.path.join(work, "COPIA DE PRUEBA - " + os.path.basename(live))
    shutil.copyfile(taken["path"], test)
    b.prepare_copy(test)

    # 1. the copy
    say("1/4  on a copy")
    try:
        b.apply(test, encoded)
    except b.ExcelError as e:
        snapshot.record(sid, "failed", f"copy test: Excel stopped: {e}. Live workbook untouched.")
        stop(f"on the copy, Excel stopped: {e}\nThe live workbook was not touched.")
    if not write_gates.check(taken["path"], test, expected, moves, verbose=False, relabel=relabel):
        snapshot.record(sid, "failed", f"copy test failed its gates; live workbook untouched. Copy kept at {test}")
        stop(f"the copy failed its gates (kept at {test}). The live workbook was not touched.")
    gates_copy = f"{sum(write_gates.results)}/{len(write_gates.results)}"
    if copy_only:
        snapshot.record(sid, "abandoned", f"--copy-only: the copy passed {gates_copy} gates; nothing applied.")
        say(f"\nThe copy passed {gates_copy} gates. --copy-only: nothing was applied.")
        return 0
    if os.name == "nt" and not WINDOWS_LIVE:
        snapshot.record(sid, "abandoned", f"copy passed {gates_copy} gates; Windows live step still locked.")
        say(f"\nThe copy passed {gates_copy} gates. The Windows live step is locked until a copy-only run "
            "on this machine has been reviewed (WINDOWS_LIVE in write.py). Nothing was applied.")
        return 0

    # 2. the live workbook
    say("\n2/4  on the live workbook")
    if md5(live) != taken["md5"]:
        snapshot.record(sid, "abandoned", "the workbook changed after the snapshot; nothing applied.")
        stop("the workbook changed after the snapshot (someone saved it?). Nothing was applied; "
             "write the plan again against what is there now.")
    try:
        if os.name == "nt":
            shutil.copy2(test, live)
            if md5(live) != md5(test):
                raise b.ExcelError("the promoted copy did not land byte for byte")
        else:
            b.apply(live, encoded)
            if not wait_for_new_bytes(live, taken["md5"]):
                raise b.ExcelError("Excel saved, but the file on disk did not change")
    except b.ExcelError as e:
        ok, failed = restore(taken, live) if md5(live) != taken["md5"] else (True, None)
        snapshot.record(sid, "restored" if ok else "failed",
                        f"live step stopped: {e}. Snapshot {'restored' if ok else 'NOT restored'}.")
        stop(f"on the live workbook: {e}\nSnapshot {'restored' if ok else 'NOT restored -- restore it by hand'}.")

    after = os.path.join(work, "after.xlsx")
    if not stable_copy_to(live, after):
        stop("could not read the live workbook back to verify it. Run the gates by hand: "
             f"write_gates.py '{taken['path']}' <live copy> ...")
    if not write_gates.check(taken["path"], after, expected, moves, verbose=True, relabel=relabel):
        ok, failed = restore(taken, live)
        snapshot.record(sid, "restored" if ok else "failed",
                        f"live gates failed; snapshot {'restored' if ok else 'NOT restored'}; "
                        f"failed state kept as {os.path.basename(failed) if failed else 'nothing'}.")
        stop(f"the live workbook failed its gates. Snapshot {'restored' if ok else 'NOT restored -- restore it by hand'}.")
    gates_live = f"{sum(write_gates.results)}/{len(write_gates.results)}"
    after_md5 = md5(live)

    # 3. the journal, before anything else can fail: the change is applied and gated
    say("\n3/4  journal")
    snapshot.record(sid, "applied",
                    f"write.py: {len(expected)} cell(s) as planned ({', '.join(f'{s}!{c}' for s, c in sorted(expected))}); "
                    f"gates {gates_copy} on the copy, {gates_live} on the live workbook; md5 now {after_md5[:12]}; "
                    f"dashboards {'rebuilt next' if refresh else 'not rebuilt (--no-refresh)'}.")
    shutil.rmtree(work, ignore_errors=True)
    say(f"  RESULT applied for {sid}")

    # 4. the dashboards
    if refresh:
        say("\n4/4  dashboards")
        # refresh.py prints UTF-8. Without the encoding, Windows decoded it as
        # cp1252, failed, and r.stdout came back None (2026-09-24).
        r = subprocess.run([sys.executable, os.path.join(PROJECT_ROOT, "refresh.py")], cwd=PROJECT_ROOT,
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"}, capture_output=True,
                           encoding="utf-8", errors="replace")
        if r.returncode == 0:
            say("  rebuilt; " + ("all months reconcile" if "all months reconcile" in (r.stdout or "")
                                 else "check the reconciliation by hand"))
        else:
            say(f"  REBUILD FAILED (exit {r.returncode}). The change itself is applied and in the journal; "
                "run python3 refresh.py by hand.")
            for line in (r.stderr or r.stdout or "").strip().splitlines()[-5:]:
                say(f"    {line}")
    say("\nDone. Re-check in a few minutes that OneDrive kept it:")
    say(f"  python3 SRC/etl/write.py recheck {after_md5}")
    return 0


def recheck(expected_md5, wait=0):
    # --wait exists for Erwin on Telegram: nothing wakes it "a few minutes
    # later", but a background command that sleeps and then reports does.
    if wait:
        say(f"Waiting {wait}s before checking...")
        time.sleep(wait)
    # The md5 names the file, so with two years side by side whichever
    # workbook the write went to is the one that still has it.
    sums = {p: md5(p) for p in (list(ymir_paths.workbooks().values()) or [snapshot.live_workbook()])}
    od = snapshot.onedrive_running()
    kept = next((p for p, now in sums.items() if now == expected_md5), None)
    if kept:
        say(f"STILL APPLIED -- {os.path.basename(kept)} is the one the write path saved ({expected_md5[:12]}); "
            f"OneDrive {'running' if od else 'NOT running' if od is False else 'not checked'}.")
        return 0
    now = ", ".join(f"{os.path.basename(p)} {m[:12]}" for p, m in sums.items())
    say(f"CHANGED -- no workbook is {expected_md5[:12]} any more ({now}). Someone saved it since, "
        "or OneDrive put another version back. Compare it with the journal before anything else.")
    return 1


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "recheck":
        rp = argparse.ArgumentParser(prog="write.py recheck")
        rp.add_argument("md5", help="the md5 printed by the write")
        rp.add_argument("--wait", type=int, default=0, metavar="SECONDS",
                        help="wait this long before checking")
        ra = rp.parse_args(sys.argv[2:])
        sys.exit(recheck(ra.md5, ra.wait))
    ap = argparse.ArgumentParser(description="The write path: see the module docstring.")
    ap.add_argument("plan", help="the plan, as JSON")
    ap.add_argument("--copy-only", action="store_true", help="test on a copy; apply nothing")
    ap.add_argument("--no-refresh", action="store_true", help="skip rebuilding the dashboards")
    args = ap.parse_args()
    sys.exit(run(args.plan, copy_only=args.copy_only, refresh=not args.no_refresh))


if __name__ == "__main__":
    main()
