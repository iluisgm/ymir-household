#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
One-command setup for a new machine.

    python3 setup.py            # find the workbook, write the config, check tools
    python3 setup.py --build    # ...and then actually build both dashboards

The only thing that differs between our two machines is where OneDrive put the
workbook, and that is the thing least worth typing by hand. This finds it,
writes ymir.config.json, and tells you exactly what is still missing.

It changes nothing outside this folder. It never touches the workbook.
"""

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "ymir.config.json"
FOLDER = "Ymir"                          # the folder OneDrive shares
MARKER = "EXCEL DATA"                    # what proves we found the right one


# --------------------------------------------------------------------------
# Output helpers -- this is read by someone who does not use a terminal.
# --------------------------------------------------------------------------

# A Windows console is cp1252 and cannot encode the accents or the emoji below,
# which kills the script mid-run with UnicodeEncodeError. This is the very
# first thing a new machine runs, so it must not be the thing that breaks.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError, OSError):
        pass


def say(msg=""):
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:
        # Last resort: drop what the console cannot render rather than die.
        print(msg.encode("ascii", "replace").decode("ascii"), flush=True)


def ok(msg):
    say(f"  [ok]    {msg}")


def bad(msg):
    say(f"  [ISSUE] {msg}")


def head(msg):
    say()
    say("=" * 68)
    say(f"  {msg}")
    say("=" * 68)


# --------------------------------------------------------------------------
# Finding the workbook
# --------------------------------------------------------------------------

def folder_key(p):
    """
    A stable identity for a directory, used only for de-duplication.

    Symlinks make one folder look like several. A Mac that has had the older
    OneDrive client keeps ~/OneDrive as a link to
    ~/Library/CloudStorage/OneDrive-Personal, so the same workbook is found
    twice under two names and setup stops to ask which one you meant -- with
    both answers pointing at the same file. Compare resolved paths so only
    genuinely different folders count as different.
    """
    try:
        return str(Path(p).resolve())
    except (OSError, RuntimeError):
        # A broken link or a symlink loop: fall back to the literal path
        # rather than taking the whole setup down over a de-dup key.
        return str(p)


def candidate_roots():
    """
    Every place OneDrive plausibly put things, newest conventions first.

    macOS puts a folder shared *with* you under ~/Library/CloudStorage/, not
    ~/OneDrive -- that is the single most confusing part of this setup, and the
    reason this function exists instead of a documented path.
    """
    home = Path.home()
    seen, out = set(), []

    def add(p):
        try:
            p = Path(p).expanduser()
        except (TypeError, ValueError):
            return
        if p.is_dir() and folder_key(p) not in seen:
            seen.add(folder_key(p))
            out.append(p)

    # Windows OneDrive exports these.
    for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        if os.environ.get(var):
            add(os.environ[var])

    # macOS: ~/Library/CloudStorage/OneDrive-Personal, OneDrive-<Org>, ...
    cloud = home / "Library" / "CloudStorage"
    if cloud.is_dir():
        for child in sorted(cloud.iterdir()):
            add(child)

    # Classic layout on both platforms.
    for child in sorted(home.glob("OneDrive*")):
        add(child)
    add(home)

    return out


def find_data_roots():
    """Folders that contain an 'EXCEL DATA' holding at least one real .xlsx."""
    hits, seen = [], set()
    # Depth-limited on purpose: a full home-directory walk is slow and can wake
    # up every cloud placeholder it touches.
    patterns = [MARKER, f"{FOLDER}/{MARKER}", f"*/{MARKER}", f"*/*/{MARKER}"]
    for root in candidate_roots():
        for pattern in patterns:
            for found in glob.glob(str(root / pattern)):
                d = Path(found)
                if not d.is_dir():
                    continue
                books = [b for b in d.glob("*.xlsx")
                         if not b.name.startswith("~$")]
                if books and folder_key(d.parent) not in seen:
                    seen.add(folder_key(d.parent))
                    hits.append((d.parent, books[0]))
    return hits


# --------------------------------------------------------------------------
# Steps
# --------------------------------------------------------------------------

def configure(explicit=None):
    """Write ymir.config.json. Returns the data root, or None."""
    head("1. Finding the Excel workbook")

    if os.environ.get("YMIR_DATA_ROOT"):
        root = Path(os.environ["YMIR_DATA_ROOT"])
        ok(f"$YMIR_DATA_ROOT is set -> {root}")
        say("          That wins over the config file, so nothing to write.")
        return root

    # Fallback until the cutover: the old variable still wins over the config
    # file in ymir_paths, so say so rather than write a file that is ignored.
    if os.environ.get("PLANIFESTO_DATA_ROOT"):
        root = Path(os.environ["PLANIFESTO_DATA_ROOT"])
        ok(f"$PLANIFESTO_DATA_ROOT (the old name) is set -> {root}")
        say("          That wins over the config file, so nothing to write.")
        say("          Rename it to $YMIR_DATA_ROOT when you move to Ymir.")
        return root

    if explicit:
        root = Path(explicit).expanduser()
        if not (root / MARKER).is_dir():
            bad(f"No '{MARKER}' folder inside: {root}")
            say(f"          Expected: {root / MARKER}")
            return None
        ok(f"Using the path you gave: {root}")
    else:
        hits = find_data_roots()
        if not hits:
            bad("Could not find the workbook automatically.")
            say()
            say("  The folder is shared with you in OneDrive. Make sure it is")
            say("  synced to this Mac (in OneDrive online, open the shared")
            say(f"  '{FOLDER}' folder and choose 'Add shortcut to My files'),")
            say("  then run this again.")
            say()
            say("  Or pass the path directly:")
            say("      python3 setup.py --data-root \"/path/to/Ymir\"")
            return None
        if len(hits) > 1:
            bad(f"Found {len(hits)} possible folders -- pick one:")
            for r, b in hits:
                say(f"          python3 setup.py --data-root \"{r}\"     ({b.name})")
            return None
        root, book = hits[0]
        ok(f"Found it: {root}")
        ok(f"Workbook: {book.name}")

    CONFIG.write_text(
        json.dumps({"data_root": str(root).replace("\\", "/")}, indent=2) + "\n",
        encoding="utf-8")
    ok(f"Wrote {CONFIG.name} (this file is yours alone; git ignores it)")
    return root


def verify():
    """Ask ymir_paths itself, so this agrees with the real build."""
    head("2. Checking that the scripts can read it")
    sys.path.insert(0, str(ROOT))
    for mod in ("ymir_paths",):
        sys.modules.pop(mod, None)
    import ymir_paths

    book = ymir_paths.current_workbook()
    say(f"  data root : {ymir_paths.describe()}")
    if not book:
        bad("No workbook found there. Nothing else will work until this does.")
        return False
    ok(f"workbook  : {book}")
    for year, other in sorted(ymir_paths.workbooks().items()):
        if other != book:
            ok(f"also {year} : {other}")
    try:
        size = os.path.getsize(book)
        ok(f"readable  : {size:,} bytes")
        if size < 100_000:
            bad("That looks too small -- OneDrive may still be downloading it.")
            say("          Open the file once in Finder, wait for the green tick,")
            say("          then run this again.")
            return False
    except OSError as e:
        bad(f"Could not read it: {e}")
        return False
    return True


def pip_flags():
    """
    Extra flags pip needs on an "externally managed" interpreter (PEP 668).

    Homebrew's Python and most Linux distro Pythons refuse a plain
    `pip install` outright, to stop you fighting the system package manager.
    Suggesting the bare command there just produces an error wall.

    `--user` keeps the package in the home directory, and
    `--break-system-packages` is what pip demands to proceed -- alarming name,
    but with `--user` it only touches this account, never the system tree.
    A venv would be the textbook answer and is deliberately not used here: it
    would have to be activated before every `python3 refresh.py`, which breaks
    the no-terminal workflow this repo is built around.
    """
    marker = Path(sysconfig.get_path("stdlib")) / "EXTERNALLY-MANAGED"
    return " --user --break-system-packages" if marker.exists() else ""


def check_tools():
    head("3. Checking the tools this needs")
    problems = []

    say(f"  python    : {sys.version.split()[0]}")

    try:
        import openpyxl  # noqa: F401
        ok("openpyxl  : installed")
    except ImportError:
        bad("openpyxl  : MISSING -- needed to read the workbook")
        problems.append(f'"{sys.executable}" -m pip install{pip_flags()} openpyxl')

    try:
        import pymupdf  # noqa: F401
        ok("pymupdf   : installed")
    except ImportError:
        bad("pymupdf   : MISSING -- needed to read the banks' statements")
        problems.append(f'"{sys.executable}" -m pip install{pip_flags()} pymupdf')

    node = shutil.which("node")
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if node and npm:
        ok(f"node/npm  : {node}")
    else:
        bad("node/npm  : MISSING -- only needed for Version B (the React app)")
        say("          Version A works without it.")
        problems.append("brew install node    # or from https://nodejs.org")

    if (ROOT / "REACT" / "node_modules").is_dir():
        ok("packages  : REACT/node_modules present")
    elif npm:
        problems.append("cd REACT && npm install && cd ..")

    return problems


def build():
    head("4. Building both dashboards")
    r = subprocess.run([sys.executable, "refresh.py"], cwd=str(ROOT))
    return r.returncode == 0


def main():
    ap = argparse.ArgumentParser(description="Set this machine up for Ymir.")
    ap.add_argument("--data-root", default=None,
                    help="The OneDrive folder containing 'EXCEL DATA' (skips auto-detection)")
    ap.add_argument("--build", action="store_true",
                    help="Also run refresh.py once everything checks out")
    args = ap.parse_args()

    say()
    say("  Ymir -- machine setup")
    say("  Nothing outside this folder is modified, and the workbook is never touched.")

    root = configure(args.data_root)
    if root is None:
        head("Not done yet")
        say("  Fix the issue above and run this again.")
        return 1

    if not verify():
        head("Not done yet")
        say("  The config was written but the workbook could not be read.")
        return 1

    problems = check_tools()

    if problems:
        head("Almost there -- run these, then this script again")
        for p in problems:
            say(f"      {p}")
        say()
        say("  The config is already saved, so re-running is quick.")
        return 1

    if args.build:
        if not build():
            head("Build failed")
            say("  The setup is correct but the build did not finish.")
            say("  Read the error above -- it is usually a missing package.")
            return 1

    head("Ready ✨")
    say(f"  Workbook   {root / MARKER}")
    say("  Version A  HTML/Financial.html   (double-click, no server)")
    say("  Version B  cd REACT && npm run dev")
    say("  Both       ./serve-lan.sh")
    if not args.build:
        say()
        say("  Nothing is built yet. Run:  python3 refresh.py")
    say()
    say("  Then read CLAUDE.md -- it covers how the two of you work on this.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
