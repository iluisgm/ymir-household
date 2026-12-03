#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
One command to rebuild the dashboards from the Excel workbook.

    python refresh.py

"EXCEL DATA/Financial <year>.xlsx" is the source of truth. You edit it, this reads it:

  1. build_data   -- parses the workbook into SRC/data/financial.json
  2. build_html   -- inlines the data + fonts into HTML/Financial.html
  3. npm build    -- rebuilds the React app (skipped if npm is unavailable)

    python refresh.py --from-google

Re-imports from the archived Google Sheets export in ARCHIVE/, REPLACING the workbook.
That is how the Google sheet gets back in, and how the dropdown fix and the
other conversion repairs are re-applied -- but it overwrites the workbook, so
anything typed into Excel since the last import is lost. Only the 'Tarjetas'
sheet is carried across. The 'Categorias' tab that replaced 'Listas' (Stage 0,
PHASE2.md §8.9 and §8.12) is NOT: a re-import brings back the old 13-column
'Listas' and loses every dropdown option added since. The redesigned look
(PHASE2.md §10) is lost too: run SRC/etl/restyle_workbook.py afterwards.

--skip-excel is still accepted; it is now the default and does nothing.
"""

import datetime as dt
import glob
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable

# The workbook lives outside the repo now (OneDrive). ymir_paths is the
# only thing that knows where -- see its docstring.
import ymir_paths

# The child steps get PYTHONIOENCODING below, but this script's own prints go
# through the console's codepage -- cp1252 on Windows, which can't encode the
# checkmarks and emoji in the summary. Without this the whole run exits 1 after
# every step already succeeded.
for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def run(label, args, cwd=ROOT, optional=False):
    print(f"\n{'=' * 66}\n  {label}\n{'=' * 66}")
    try:
        r = subprocess.run(args, cwd=cwd, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    except FileNotFoundError:
        if optional:
            print(f"  skipped — {args[0]} not found on PATH")
            return True
        raise
    if r.returncode != 0:
        if optional:
            print(f"  skipped — {label} exited {r.returncode}")
            return True
        print(f"\n  FAILED: {label} exited {r.returncode}")
        return False
    return True


BACKUP_DIR = ymir_paths.backups_dir()


def current_workbook():
    return ymir_paths.current_workbook()


def confirm_replace():
    """
    --from-google destroys work. It is the one command here that can, so it
    asks rather than warns: a warning printed above a running build is read
    after the fact, if at all.
    """
    wb = current_workbook()
    print(f"\n{'=' * 66}")
    print("  REIMPORT FROM GOOGLE  --  this REPLACES your Excel workbook")
    print(f"{'=' * 66}")
    if wb:
        edited = dt.datetime.fromtimestamp(os.stat(wb).st_mtime)
        print(f"  About to overwrite:   {os.path.basename(wb)}")
        print(f"  Last edited:          {edited:%Y-%m-%d %H:%M}")
    print("  EVERYTHING typed into Excel since the last import is lost.")
    print("  Only the 'Tarjetas' sheet survives. The 'Categorias' tab and")
    print("  every dropdown option added to it are lost too, and so is the")
    print("  redesigned look (re-apply it with SRC/etl/restyle_workbook.py).")
    print("  (A copy is saved to BACKUPS/ before anything is touched.)")
    print()

    # --force is checked before anything else on purpose. isatty() is not
    # trustworthy here -- under Git Bash it reports True even with stdin
    # redirected from /dev/null, so gating --force behind it made the flag
    # unreachable: the prompt ran, hit EOF, and cancelled.
    if "--force" in sys.argv:
        print("  --force: continuing without asking.")
        return True

    try:
        answer = input('  Type REPLACE to continue (or press Enter to cancel): ')
    except (EOFError, KeyboardInterrupt):
        return False
    return answer.strip().upper() == "REPLACE"


def snapshot_before_import():
    """
    The normal backup happens in build_data.py, which runs AFTER the workbook
    has already been overwritten -- so it would preserve the imported copy and
    not the one being replaced. This is the only chance to keep the version the
    user actually worked in.
    """
    wb = current_workbook()
    if not wb:
        return
    try:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        name = f"{dt.datetime.now():%Y-%m-%d_%H%M} {os.path.splitext(os.path.basename(wb))[0]} (before reimport).xlsx"
        shutil.copy2(wb, os.path.join(BACKUP_DIR, name))
        print(f"\n  Saved a copy: BACKUPS/{name}")
    except OSError as e:
        print(f"\n  [warn] could not back up before reimporting: {e}")


def main():
    # Rebuilding the workbook is now opt-in. It used to be the default, which
    # meant a plain `python refresh.py` silently replaced EXCEL/Financial
    # <year>.xlsx with a fresh conversion of the Google export -- destroying
    # anything typed into Excel since. With Excel as the source of truth, that
    # has to be a deliberate act.
    from_google = "--from-google" in sys.argv
    steps = []
    if from_google:
        if not confirm_replace():
            sys.exit("\n  Cancelled. The workbook was not touched.\n")
        snapshot_before_import()
        steps.append(("1/4  Google Sheets export -> native Excel", [PY, "SRC/etl/build_excel.py"], ROOT, False))
    steps += [
        ("2/4  Excel -> SRC/data/financial.json", [PY, "SRC/etl/build_data.py"], ROOT, False),
        ("3/4  Version A -> HTML/Financial.html", [PY, "SRC/etl/build_html.py"], ROOT, False),
    ]

    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if npm:
        steps.append(("4/4  Version B -> REACT/dist", [npm, "run", "build"],
                      os.path.join(ROOT, "REACT"), True))

    for label, args, cwd, optional in steps:
        if not run(label, args, cwd, optional):
            sys.exit(1)

    print(f"\n{'=' * 66}")
    print("  Done ✨")
    print("    Source      EXCEL DATA/Financial <year>.xlsx  <- edit here")
    print("    Version A   HTML/Financial.html   (double-click, no server)")
    print("    Version B   ./serve-lan.sh  ->  /react/")
    if not from_google:
        print("\n    The workbook was NOT touched. To reimport from Google:")
        print("      python refresh.py --from-google")
    print(f"{'=' * 66}")


if __name__ == "__main__":
    main()
