# -*- coding: utf-8 -*-
"""
Where Ymir's data lives.

The code is in git; the workbook is not. "EXCEL DATA/Financial 2027.xlsx"
stays in OneDrive so both of us can co-author it in Excel -- git cannot merge
a .xlsx, and syncing the repo itself through OneDrive corrupts .git. So the
two halves live apart, and this module is the single place that knows how to
find the data half.

Resolution order, first hit wins:

  1. $YMIR_DATA_ROOT      -- folder holding "EXCEL DATA", BACKUPS, ARCHIVE
  2. ymir.config.json     -- {"data_root": "..."} beside this file
  3. the repo itself      -- a self-contained checkout with the data inside

The old names still work, behind the new ones, until both machines have moved
over: $PLANIFESTO_DATA_ROOT after $YMIR_DATA_ROOT, and planifesto.config.json
after ymir.config.json. Each is marked below and goes after the cutover.

Set it once per machine; see ymir.config.json.example. Option 3 keeps
the old single-folder layout working, so nothing breaks if you clone this
somewhere with the workbook sitting inside.

Each year has its own workbook, named for its year: "Financial 2027.xlsx", or
"Planifesto 2026.xlsx" while 2026's file keeps its old name. In December both
sit in "EXCEL DATA" side by side, so a tool asks for a year
(workbook_for_year) or takes the current one (current_workbook), never just
the first file it finds.
"""

import datetime as dt
import glob
import json
import os
import re

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(ROOT, "ymir.config.json")
# Goes after the cutover, with the PLANIFESTO_DATA_ROOT fallback below.
OLD_CONFIG = os.path.join(ROOT, "planifesto.config.json")


def _from_config(path):
    """(folder, source) for one config file, or None when it does not exist.
    A file that exists but gives no usable folder still answers, with the
    repo and a source that says why, so a wrong path is obvious."""
    if not os.path.exists(path):
        return None
    name = os.path.basename(path)
    try:
        with open(path, encoding="utf-8") as fh:
            configured = json.load(fh).get("data_root")
        if configured:
            return os.path.expanduser(os.path.expandvars(configured)), name
        # The file exists but data_root is still the empty placeholder.
        # Say so: "from ymir.config.json" would be a lie, and the
        # whole point of this string is to make a wrong path obvious.
        return ROOT, f"repo default -- {name} has no data_root"
    except (ValueError, OSError):
        # A broken config should not be fatal -- fall through to the repo
        # and let the caller report "no workbook found" in its own words.
        return ROOT, f"repo default -- {name} is unreadable"


def _resolve():
    """(folder, where-it-came-from). See the note above for the order."""
    env = os.environ.get("YMIR_DATA_ROOT")
    if env:
        return os.path.expanduser(os.path.expandvars(env)), "$YMIR_DATA_ROOT"

    # Fallback until the cutover: the machine that has not switched yet still
    # sets the old variable. Remove with the planifesto.config.json fallback.
    env = os.environ.get("PLANIFESTO_DATA_ROOT")
    if env:
        return os.path.expanduser(os.path.expandvars(env)), "$PLANIFESTO_DATA_ROOT"

    # ymir.config.json first; planifesto.config.json is the same fallback
    # (goes after the cutover).
    for path in (CONFIG, OLD_CONFIG):
        found = _from_config(path)
        if found:
            return found

    return ROOT, "repo default -- no data root configured"


def data_root():
    """The folder that contains 'EXCEL DATA'."""
    return _resolve()[0]


def excel_dir():
    return os.path.join(data_root(), "EXCEL DATA")


def backups_dir():
    return os.path.join(data_root(), "BACKUPS")


def archive_dir():
    return os.path.join(data_root(), "ARCHIVE")


def tray_dir():
    """Where the divisions leave each other notices (YMIR.md). In the data
    half, because a notice can hold amounts."""
    return os.path.join(data_root(), "TRAY")


# The divisions' data folders were named for the roles before the agents got
# their names: DIVISIONS/accountant becomes DIVISIONS/erwin, DIVISIONS/secretary
# becomes DIVISIONS/joy, TRAY/accountant becomes TRAY/erwin. The folders move at
# the cutover, so until then a tool looks for the new name first and falls
# back to the old one. Remove LEGACY_DIVISIONS and _named_folder() (use the
# plain join) after the cutover.
LEGACY_DIVISIONS = {"erwin": "accountant", "joy": "secretary"}


def division_name(division):
    """A division's current name: "accountant" is "erwin" and "secretary" is
    "joy". Any other name is returned as it is."""
    old = {v: k for k, v in LEGACY_DIVISIONS.items()}
    return old.get(division, division)


def _named_folder(parent, division):
    """parent/<new name>, unless only parent/<old name> exists yet."""
    name = division_name(division)
    new = os.path.join(parent, name)
    legacy = LEGACY_DIVISIONS.get(name)
    if legacy and not os.path.isdir(new):
        old = os.path.join(parent, legacy)
        if os.path.isdir(old):
            return old
    return new


def tray_division_dir(division):
    """A division's own tray folder (TRAY/erwin, or TRAY/accountant until the
    cutover). Not created here."""
    return _named_folder(tray_dir(), division)


def division_dir(division):
    """A division's own data, such as Erwin's merchant list (DIVISIONS/erwin,
    or DIVISIONS/accountant until the cutover). In the data half, because it
    is built from their records."""
    return _named_folder(os.path.join(data_root(), "DIVISIONS"), division)


def _xlsx_in(folder):
    # "~$" files are Excel's lock files for an open workbook, not data.
    return sorted(p for p in glob.glob(os.path.join(folder, "*.xlsx"))
                  if not os.path.basename(p).startswith("~$"))


# A year's workbook, by its exact name: the old prefix and the new one. Only
# these count, so "Planifesto 2026 - PRE-*.xlsx" copies and Excel's "~$" lock
# files are never taken for a year's workbook. The "Planifesto" prefix is a
# fallback for 2026's file, which keeps its old name; it goes once that file is
# renamed to "Financial 2026.xlsx" (the cutover).
WORKBOOK_NAME = re.compile(r"^(Planifesto|Financial) (20\d\d)\.xlsx$", re.IGNORECASE)
# Both names for one year in one folder (a copy made at the rename): the new
# one is the live one.
PREFERRED_PREFIX = "financial"
NEW_PREFIX = "Financial"


def workbook_name(year):
    """The file name a new workbook for that year gets."""
    return f"{NEW_PREFIX} {year}.xlsx"


def workbook_year(path):
    """The year in a workbook's file name, or None. A year's own workbook
    gives its year; any other file, such as the Google export in ARCHIVE/,
    gives the first year its name holds."""
    name = os.path.basename(path or "")
    m = WORKBOOK_NAME.match(name)
    if m:
        return int(m.group(2))
    m = re.search(r"(20\d\d)", name)
    return int(m.group(1)) if m else None


def workbooks():
    """{year: path} for every year's workbook in EXCEL DATA/."""
    found = {}
    for p in _xlsx_in(excel_dir()):
        m = WORKBOOK_NAME.match(os.path.basename(p))
        if m:
            year = int(m.group(2))
            if year not in found or m.group(1).lower() == PREFERRED_PREFIX:
                found[year] = p
    return found


def ignored_workbooks():
    """Year-named files that lost to the other name for the same year."""
    kept = set(workbooks().values())
    return [p for p in _xlsx_in(excel_dir()) if WORKBOOK_NAME.match(os.path.basename(p)) and p not in kept]


def workbook_for_year(year):
    """That year's workbook, or None while it does not exist."""
    return workbooks().get(year)


def workbook_for_date(day):
    """The workbook a day's calendar month lives in: cash's cycle. A card
    charge follows its card's cycle instead (cycles.workbook_for)."""
    return workbook_for_year(day.year)


def current_year(today=None):
    """The year the tools work in by default, or None: today's calendar year
    when its workbook exists, else the newest year present. Calendar, not a
    card's cycle: from Dec 8 Premia charges go to next year's Ene, but this
    year's Dic stays open until the 31st, and the dashboards show it."""
    found = workbooks()
    if not found:
        return None
    year = (today or dt.date.today()).year
    return year if year in found else max(found)


def current_workbook(today=None):
    """The live workbook, or None: the current year's (current_year). With
    no year-named workbook, the first .xlsx, falling back to ARCHIVE/ like
    build_data did."""
    year = current_year(today)
    if year is not None:
        return workbooks()[year]
    found = _xlsx_in(excel_dir()) or _xlsx_in(archive_dir())
    return found[0] if found else None


def describe():
    """One line for error messages, so a wrong path is obvious on sight."""
    root, source = _resolve()
    return f"{root}  ({source})"


# The household: who lives in it and where the agents talk to them. Set it in
# ymir.config.json under "household" (see ymir.config.json.example). Unset
# keys keep the sample household below, which the tests use; $YMIR_HOUSEHOLD
# set to "sample" forces it, so the tests pass on a configured machine too.
SAMPLE_HOUSEHOLD = {
    "people": ["Beto", "Ana"],              # first names, as the agents address them
    "mac_user": "Ana",                     # who keeps the workbook open on a Mac, if anyone
    "telegram_group": -1001234567890,       # the household's Telegram group (a supergroup id)
    "telegram_users": ["111111111", "222222222"],  # each person's Telegram user id, as strings
    "google_account": "household@example.com",     # the Gmail account Joy reads
}


def household():
    """The household settings: the sample, overlaid with ymir.config.json's
    "household" object (unless $YMIR_HOUSEHOLD is "sample")."""
    out = {k: (list(v) if isinstance(v, list) else v) for k, v in SAMPLE_HOUSEHOLD.items()}
    if os.environ.get("YMIR_HOUSEHOLD") == "sample":
        return out
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            mine = json.load(fh).get("household") or {}
    except (OSError, ValueError, AttributeError):
        return out
    out.update({k: v for k, v in mine.items() if k in SAMPLE_HOUSEHOLD and v not in (None, "", [])})
    return out


def people():
    """The household's people, as a tuple of first names."""
    return tuple(household()["people"])


if __name__ == "__main__":
    print(f"data root : {describe()}")
    print(f"workbook  : {current_workbook() or 'NOT FOUND'}")
    for year, path in sorted(workbooks().items()):
        print(f"  {year}    : {path}")
    for path in ignored_workbooks():
        print(f"  IGNORED : {path}  (the other name for its year wins)")
