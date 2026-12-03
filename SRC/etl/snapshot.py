#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Backup first, then change: a verified snapshot before every change to the
workbook, a journal of what changed, and a cell-level diff that proves it.

    python3 SRC/etl/snapshot.py take --what "Oct ledger row 52: 🛒 Supermercado 2,348.00 La Sirena"
    python3 SRC/etl/snapshot.py take --year 2027 --what "..."   # another year's workbook
    python3 SRC/etl/snapshot.py diff 2026-09-22_221503 --expect Oct!B52,Oct!E52,Oct!F52,Oct!H52
    python3 SRC/etl/snapshot.py done 2026-09-22_221503 --result "Oct!P18 +2,348.00, nothing else moved"
    python3 SRC/etl/snapshot.py list

Why this exists next to the BACKUPS/ rotation. build_data.py keeps the ten
most recent versions of the workbook and deletes older ones, so it is a
history, not a safety net for one particular edit: ten changes in an afternoon
and the state before the first is gone. A snapshot here is the state
immediately *before* one change, proven readable, kept in BACKUPS/PRE-CHANGE/
where the rotation never looks, and deleted by nothing. The journal beside it
says who asked for what, when, and how the result was verified.

Erwin (.claude/agents/erwin.md) takes one before every change;
the shared write path should too, once it exists (PHASE2.md §5, Stage 3).

Nothing in this file writes the workbook. It only reads it.
"""

import argparse
import datetime as dt
import getpass
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

import openpyxl
from openpyxl.utils.cell import coordinate_to_tuple

SRC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(SRC_ROOT)

# The workbook and BACKUPS/ live outside the repo -- see ymir_paths.py.
sys.path.insert(0, PROJECT_ROOT)
import ymir_paths  # noqa: E402

# Matchers, not prose: the sheet names a real Financial workbook has (CLAUDE.md, Language).
MONTHS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
REQUIRED_SHEETS = MONTHS + ["Categorias"]

ID_FORMAT = "%Y-%m-%d_%H%M%S"
ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}$")
EVENT_RE = re.compile(r"· (SNAPSHOT|RESULT) `(\d{4}-\d{2}-\d{2}_\d{6})`(?: · (\w+))?")

JOURNAL_HEADER = """# Financial change journal

Append-only. Every change to the workbook gets a SNAPSHOT line before it and a
RESULT line after it. Each snapshot is the file beside this one whose name
starts with its id. A SNAPSHOT with no RESULT is a change that was started and
never confirmed.

Written by `SRC/etl/snapshot.py` in the code repo. Do not edit past lines, and
do not delete snapshots during the governance period (see
`.claude/agents/erwin.md` in the repo).
"""

# Recalculation moves the 17th digit of some ratios (PHASE2.md §8.12).
DIGITS = 6

# The same trick as refresh.py: a Windows console is cp1252 and cannot print
# the emoji in category names.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


# --------------------------------------------------------------------------
# Where things are
# --------------------------------------------------------------------------

def snapshot_dir():
    return os.path.join(ymir_paths.backups_dir(), "PRE-CHANGE")


def journal_path():
    return os.path.join(snapshot_dir(), "JOURNAL.md")


def live_workbook(year=None):
    """The workbook in EXCEL DATA/ (that year's, or the current one), or exit.
    Never ARCHIVE/: snapshotting the Google export would record the wrong
    file as the state before a change."""
    if year is not None:
        wb = ymir_paths.workbook_for_year(year)
        if not wb:
            fail(f"No {year} workbook in 'EXCEL DATA/' under\n"
                 f"  {ymir_paths.describe()}\n"
                 "Check it with: python3 ymir_paths.py")
        return wb
    wb = ymir_paths.current_workbook()
    if not wb or os.path.normcase(os.path.dirname(os.path.abspath(wb))) != \
            os.path.normcase(os.path.abspath(ymir_paths.excel_dir())):
        fail("No workbook in 'EXCEL DATA/' under\n"
             f"  {ymir_paths.describe()}\n"
             "Check it with: python3 ymir_paths.py")
    return wb


def workbook_of(snapshot_file):
    """The live workbook a snapshot was taken of: the year in its name after
    the id ("<id> Planifesto 2026.xlsx" or "<id> Financial 2027.xlsx"), or the current one."""
    name = os.path.basename(snapshot_file).split(" ", 1)[-1]
    return live_workbook(ymir_paths.workbook_year(name))


def snapshots():
    """[(id, path)], oldest first."""
    try:
        names = os.listdir(snapshot_dir())
    except OSError:
        return []
    found = []
    for name in names:
        sid = name.split(" ", 1)[0]
        if name.lower().endswith(".xlsx") and ID_RE.match(sid):
            found.append((sid, os.path.join(snapshot_dir(), name)))
    return sorted(found)


def snapshot_path(sid):
    if sid == "latest":
        found = snapshots()
        if not found:
            fail(f"No snapshots yet in {snapshot_dir()}")
        return found[-1]
    for found_id, path in snapshots():
        if found_id == sid:
            return found_id, path
    fail(f"No snapshot with id {sid} in {snapshot_dir()}\n"
         "List them with: python3 SRC/etl/snapshot.py list")


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def fail(msg, code=1):
    print(f"\nSTOP -- {msg}\n", file=sys.stderr)
    sys.exit(code)


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def who():
    """Whoever is at this machine: git's user.name for this repo, else the login."""
    try:
        name = subprocess.run(["git", "config", "user.name"], cwd=PROJECT_ROOT,
                              capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        name = ""
    return f"{name or getpass.getuser()} on {platform.node() or 'this machine'}"


def one_line(text):
    return re.sub(r"\s+", " ", text or "").strip()


def onedrive_running():
    """True / False, or None where this OS cannot be asked."""
    try:
        if sys.platform == "darwin":
            return subprocess.run(["pgrep", "-x", "OneDrive"],
                                  capture_output=True).returncode == 0
        if os.name == "nt":
            out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq OneDrive.exe"],
                                 capture_output=True, text=True).stdout
            return "onedrive.exe" in out.lower()
    except OSError:
        pass
    return None


def open_in_excel_here(wb):
    """Excel drops '~$<name>' beside a workbook it has open. That lock file is
    local -- it says nothing about the other machine."""
    return os.path.exists(os.path.join(os.path.dirname(wb), "~$" + os.path.basename(wb)))


def stable_copy(src, attempts=5):
    """
    A temp copy of src that is provably the whole file as it was.

    Two copies taken back to back must hash the same. One copy can land
    mid-save -- Excel writes to a temp file and renames, and OneDrive rewrites
    the file while it syncs (CLAUDE.md, Gotchas) -- and shutil reports success
    either way. Hashing the copies rather than the source also works on
    Windows while Excel holds its lock on the original, where a plain open()
    raises PermissionError (see source_stamp() in build_data.py).

    Returns (copy_path, temp_dir) -- the caller removes temp_dir -- or
    (None, None).
    """
    tmp = tempfile.mkdtemp(prefix="ymir_snapshot_")
    first, second = os.path.join(tmp, "first.xlsx"), os.path.join(tmp, "second.xlsx")
    for i in range(attempts):
        try:
            shutil.copy2(src, first)
            shutil.copy2(src, second)
            if md5(first) == md5(second) and os.path.getsize(first) == os.path.getsize(src):
                os.remove(second)
                return first, tmp
        except OSError:
            pass
        time.sleep(0.5 * (i + 1))
    shutil.rmtree(tmp, ignore_errors=True)
    return None, None


def verify(path):
    """What is wrong with a candidate snapshot; [] when it is a sound workbook."""
    try:
        with zipfile.ZipFile(path) as z:
            bad = z.testzip()
    except zipfile.BadZipFile:
        return ["not a zip file -- a truncated copy?"]
    if bad:
        return [f"zip member {bad} fails its CRC check"]
    try:
        wb = openpyxl.load_workbook(path, read_only=True)
        sheets = list(wb.sheetnames)
        wb.close()
    except Exception as e:  # openpyxl raises a zoo of types on a damaged file
        return [f"openpyxl cannot open it: {e}"]
    missing = [s for s in REQUIRED_SHEETS if s not in sheets]
    return [f"missing sheets: {', '.join(missing)}"] if missing else []


# --------------------------------------------------------------------------
# The journal
# --------------------------------------------------------------------------

def append_journal(lines):
    os.makedirs(snapshot_dir(), exist_ok=True)
    path = journal_path()
    fresh = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        if fresh:
            fh.write(JOURNAL_HEADER + "\n")
        fh.write("\n".join(lines) + "\n")


def journal_events():
    """{id: {"plan": str, "status": str|None, "result": str|None}} from the journal."""
    events = {}
    try:
        with open(journal_path(), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return events
    current = None
    for line in lines:
        m = EVENT_RE.search(line)
        if m:
            kind, sid, status = m.groups()
            entry = events.setdefault(sid, {"plan": "", "status": None, "result": None})
            if kind == "RESULT":
                entry["status"] = status
            current = (sid, kind)
            continue
        if current and line.startswith("  - plan: "):
            events[current[0]]["plan"] = line[len("  - plan: "):]
        elif current and line.startswith("  - result: "):
            events[current[0]]["result"] = line[len("  - result: "):]
    return events


# --------------------------------------------------------------------------
# take
# --------------------------------------------------------------------------

def take(what, dry_run=False, year=None):
    """
    Take a verified snapshot of the live workbook (that year's, or the current
    one) and journal it. Returns a dict (id, path, md5, bytes, onedrive,
    workbook); with dry_run, verifies and returns the same without writing
    anything. Any problem is a STOP (exit).
    """
    what = one_line(what)
    if not what:
        fail("--what is required: one line saying what is about to change.")
    wb = live_workbook(year)

    # A write OneDrive is not watching can be pushed back over an hour later
    # (HANDOFF.md, 2026-09-22). The snapshot does not need OneDrive, but the
    # change it precedes does -- so this is where to stop.
    onedrive = None
    if "onedrive" in os.path.abspath(ymir_paths.data_root()).lower():
        onedrive = onedrive_running()
        if onedrive is False:
            fail("OneDrive is not running. Anything written now may never reach the\n"
                 "cloud, and a later sync can put the old file back over it.\n"
                 "Start OneDrive, let it finish syncing, then take the snapshot again.", 2)

    copy, tmp = stable_copy(wb)
    if not copy:
        fail("Could not get a stable copy of the workbook -- it kept changing while\n"
             "being read (mid-save or mid-sync?). Nothing was changed. Try again in a minute.")
    try:
        problems = verify(copy)
        if problems:
            fail("The LIVE workbook does not verify: " + "; ".join(problems) + "\n"
                 "Do not change anything. Compare it with the newest file in BACKUPS/.")
        digest, size = md5(copy), os.path.getsize(copy)

        sid = dt.datetime.now().strftime(ID_FORMAT)
        dest = os.path.join(snapshot_dir(), f"{sid} {os.path.basename(wb)}")
        if os.path.exists(dest):
            fail("A snapshot with this id already exists. Wait a second and run it again.")
        taken = {"id": sid, "path": dest, "md5": digest, "bytes": size,
                 "onedrive": onedrive, "workbook": wb}
        if dry_run:
            return taken

        os.makedirs(snapshot_dir(), exist_ok=True)
        partial = dest + ".partial"
        shutil.copy2(copy, partial)
        if md5(partial) != digest:
            os.remove(partial)
            fail("The copy into the snapshot folder did not match. Nothing was changed.")
        # Only a verified file ever carries a snapshot's name.
        os.replace(partial, dest)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    append_journal([
        f"- {dt.datetime.now():%Y-%m-%d %H:%M:%S} · SNAPSHOT `{sid}` · by {who()} · "
        f"{size:,} bytes · md5 `{digest[:12]}` · verified",
        f"  - plan: {what}",
    ])
    return taken


def cmd_take(args):
    taken = take(args.what, dry_run=args.dry_run, year=args.year)
    sid, dest, digest = taken["id"], taken["path"], taken["md5"]
    if args.dry_run:
        print(f"DRY RUN -- the workbook verifies and would be snapshotted as\n  {dest}")
        print(f"  {taken['bytes']:,} bytes  md5 {digest}")
        onedrive = taken["onedrive"]
        print(f"  onedrive  {'running' if onedrive else 'not checked' if onedrive is None else 'NOT running'}")
        return
    rel = os.path.relpath(dest, ymir_paths.data_root())
    print(f"SNAPSHOT OK  {sid}")
    print(f"  file      {rel}")
    print(f"  verified  two identical copies, zip CRCs sound, all month sheets present")
    print(f"  bytes     {taken['bytes']:,}   md5 {digest}")
    if taken["onedrive"] is not None:
        print("  onedrive  running")
    print(f"  excel     {'OPEN on this machine' if open_in_excel_here(taken['workbook']) else 'not open on this machine'}")
    print("\nNext: make the change, then")
    print(f"  python3 SRC/etl/snapshot.py diff {sid} --expect <Sheet!Cell,...>")
    print(f'  python3 SRC/etl/snapshot.py done {sid} --result "<what changed, how it verified>"')


# --------------------------------------------------------------------------
# done
# --------------------------------------------------------------------------

STATUSES = ["applied", "abandoned", "failed", "restored"]


def record(sid, status, result):
    """Append the RESULT line for a snapshot id to the journal."""
    if sid == "latest":
        sid = snapshot_path("latest")[0]
    if not ID_RE.match(sid):
        fail(f"{sid} is not a snapshot id (expected YYYY-MM-DD_HHMMSS).")
    if status not in STATUSES:
        fail(f"status must be one of {', '.join(STATUSES)}")
    if sid not in journal_events():
        fail(f"The journal has no SNAPSHOT line for {sid}.")
    result = one_line(result)
    if not result:
        fail("--result is required: what changed and how it was verified.")
    append_journal([
        f"- {dt.datetime.now():%Y-%m-%d %H:%M:%S} · RESULT `{sid}` · {status} · by {who()}",
        f"  - result: {result}",
    ])
    return sid


def cmd_done(args):
    sid = record(args.id, args.status, args.result)
    print(f"RESULT recorded for {sid}: {args.status}")


# --------------------------------------------------------------------------
# diff
# --------------------------------------------------------------------------

def is_formula(v):
    return (isinstance(v, str) and v.startswith("=")) or hasattr(v, "text")


def formula_text(v):
    # openpyxl ArrayFormula objects compare by identity, so two identical
    # array formulas look "changed" unless compared by text (PHASE2.md §8.12).
    if hasattr(v, "text"):
        return f"{{{getattr(v, 'ref', '')}}}{v.text}"
    return v


def comparable(v):
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return round(float(v), DIGITS)
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat()
    return v


def shown(v):
    if v is None:
        return "(empty)"
    if isinstance(v, bool):
        return str(v).upper()
    if isinstance(v, float):
        return f"{v:,.2f}"
    if isinstance(v, int):
        return f"{v:,}"
    if isinstance(v, dt.datetime) and v.time() == dt.time(0, 0):
        return f"date {v:%Y-%m-%d}"
    if isinstance(v, (dt.datetime, dt.date)):
        return f"date {v.isoformat()}"
    text = str(formula_text(v))
    return repr(text if len(text) <= 70 else text[:67] + "...")


def read_cells(path):
    """({(sheet, cell): raw}, {(sheet, cell): cached}) for every non-empty cell."""
    raw, cached = {}, {}
    for data_only, into in ((False, raw), (True, cached)):
        wb = openpyxl.load_workbook(path, read_only=True, data_only=data_only)
        try:
            for ws in wb.worksheets:
                for row in ws.iter_rows():
                    for c in row:
                        if c.value is not None and getattr(c, "coordinate", None):
                            into[(ws.title, c.coordinate)] = c.value
        finally:
            wb.close()
    return raw, cached


def diff_cells(before_path, after_path):
    """(inputs, computed, sheets_added, sheets_removed) -- see cmd_diff."""
    b_raw, b_val = read_cells(before_path)
    a_raw, a_val = read_cells(after_path)
    b_wb = openpyxl.load_workbook(before_path, read_only=True)
    a_wb = openpyxl.load_workbook(after_path, read_only=True)
    b_sheets, a_sheets = list(b_wb.sheetnames), list(a_wb.sheetnames)
    b_wb.close()
    a_wb.close()

    order = {name: i for i, name in enumerate(b_sheets + [s for s in a_sheets if s not in b_sheets])}
    inputs, computed = [], []
    for key in sorted(set(b_raw) | set(a_raw) | set(b_val) | set(a_val),
                      key=lambda k: (order.get(k[0], len(order)), coordinate_to_tuple(k[1]))):
        br, ar = b_raw.get(key), a_raw.get(key)
        if is_formula(br) or is_formula(ar):
            if formula_text(br) != formula_text(ar):
                inputs.append((key, br, ar))
            elif comparable(b_val.get(key)) != comparable(a_val.get(key)):
                computed.append((key, b_val.get(key), a_val.get(key)))
        elif comparable(br) != comparable(ar):
            inputs.append((key, br, ar))
    added = [s for s in a_sheets if s not in b_sheets]
    removed = [s for s in b_sheets if s not in a_sheets]
    return inputs, computed, added, removed


def parse_expect(text):
    cells = set()
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "!" not in part:
            fail(f"--expect wants Sheet!Cell, got {part!r}")
        sheet, cell = part.rsplit("!", 1)
        cells.add((sheet.strip("'"), cell.replace("$", "").upper()))
    return cells


def cmd_diff(args):
    sid, before = snapshot_path(args.id)
    live = workbook_of(before)
    copy, tmp = stable_copy(live)
    if not copy:
        fail("Could not get a stable copy of the live workbook. Try again in a minute.")
    try:
        inputs, computed, added, removed = diff_cells(before, copy)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    limit = args.limit
    print(f"Live workbook ({os.path.basename(live)}) vs snapshot {sid}\n")
    if added or removed:
        print(f"Sheets added: {added or '-'}   removed: {removed or '-'}\n")
    print(f"Typed values and formulas that changed: {len(inputs)}")
    for (sheet, cell), b, a in inputs[:limit]:
        print(f"  {sheet}!{cell:<7} {shown(b)}  ->  {shown(a)}")
    if len(inputs) > limit:
        print(f"  ... and {len(inputs) - limit} more")
    print(f"\nComputed results that moved (formulas unchanged): {len(computed)}")
    for (sheet, cell), b, a in computed[:limit]:
        delta = ""
        if isinstance(b, (int, float)) and isinstance(a, (int, float)) \
                and not isinstance(b, bool) and not isinstance(a, bool):
            delta = f"   ({a - b:+,.2f})"
        print(f"  {sheet}!{cell:<7} {shown(b)}  ->  {shown(a)}{delta}")
    if len(computed) > limit:
        print(f"  ... and {len(computed) - limit} more")

    # A formula whose stored result vanished was saved without being
    # recalculated -- the signature of an openpyxl save (PHASE2.md §4.2).
    # Excel never leaves a formula with no result, so one is enough to worry.
    lost = [key for key, b, a in computed if b is not None and a is None]
    if lost:
        print(f"\nLOST -- {len(lost)} formula result(s) are now empty, e.g. "
              f"{', '.join(f'{s}!{c}' for s, c in lost[:5])}. The file was saved without "
              "being recalculated (an openpyxl save?). The dashboards would read zeros.")

    if args.expect is None:
        return
    expected = parse_expect(args.expect)
    changed = {key for key, _, _ in inputs}
    unexpected, missing = sorted(changed - expected), sorted(expected - changed)
    print()
    if not unexpected and not missing and not added and not removed and not lost:
        print(f"EXPECTED -- exactly the {len(expected)} planned cell(s) changed, nothing else.")
        return
    if unexpected:
        print(f"UNEXPECTED -- changed but not planned: {', '.join(f'{s}!{c}' for s, c in unexpected[:40])}")
    if missing:
        print(f"MISSING -- planned but unchanged: {', '.join(f'{s}!{c}' for s, c in missing[:40])}")
    if added or removed:
        print("UNEXPECTED -- the set of sheets changed")
    if lost:
        print("NOT RECALCULATED -- see LOST above")
    sys.exit(1)


# --------------------------------------------------------------------------
# list
# --------------------------------------------------------------------------

def cmd_list(args):
    found = snapshots()
    events = journal_events()
    print(f"{snapshot_dir()}\n")
    if not found:
        print("No snapshots yet.")
        return
    for sid, path in list(reversed(found))[:args.n]:
        entry = events.get(sid, {})
        status = entry.get("status") or "no result"
        print(f"{sid}  {os.path.getsize(path):>11,}  {status:<10} {entry.get('plan', '')}")
    total = sum(os.path.getsize(p) for _, p in found)
    print(f"\n{len(found)} snapshot(s), {total / 1e6:,.1f} MB in total")


# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="Backup first, then change -- see the module docstring.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("take", help="verified snapshot of the live workbook, before a change")
    p.add_argument("--what", required=True, help="one line: the change about to be made")
    p.add_argument("--dry-run", action="store_true", help="verify and report, write nothing")
    p.add_argument("--year", type=int, help="that year's workbook (default: the current one)")
    p.set_defaults(func=cmd_take)

    p = sub.add_parser("done", help="record the outcome of a change in the journal")
    p.add_argument("id", help="the snapshot id printed by take, or 'latest'")
    p.add_argument("--result", required=True, help="one line: what changed and how it was verified")
    p.add_argument("--status", default="applied", choices=STATUSES)
    p.set_defaults(func=cmd_done)

    p = sub.add_parser("diff", help="every cell that differs between a snapshot and the live workbook")
    p.add_argument("id", help="snapshot id, or 'latest'")
    p.add_argument("--expect", help="Sheet!Cell,... -- exit 1 unless exactly these typed cells changed")
    p.add_argument("--limit", type=int, default=40, help="lines per section (default 40)")
    p.set_defaults(func=cmd_diff)

    p = sub.add_parser("list", help="recent snapshots and what each was for")
    p.add_argument("-n", type=int, default=15)
    p.set_defaults(func=cmd_list)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
