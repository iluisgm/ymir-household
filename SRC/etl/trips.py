#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Beto and Ana's trips, for Erwin (CATEGORIES-2027.md §5): while they are
away, everything they spend goes to the four travel categories (✈️ Vuelos,
🏨 Alojamiento, 🚙 Renta de vehículo, 🧳 Gastos de viaje). They say «estamos
en México del 20 al 25»; Erwin keeps it here, and the intake proposes a
travel category for a 2027 charge dated inside a trip (intake.py).

    python3 SRC/etl/trips.py list
    python3 SRC/etl/trips.py add "México" --from 2027-01-20 --to 2027-01-25 --by Beto
    python3 SRC/etl/trips.py add "México" --from 2027-01-20 --by Ana     # back date not known yet
    python3 SRC/etl/trips.py end "México" [--on 2027-01-25]               # default: today

It lives in the data half, DIVISIONS/erwin/trips.json, never in git: it
says where they were. Dates are the charge's own day (Dominican time), both
ends included. A trip with no end date covers every day from its start
until it is ended. Two trips never overlap: a charge belongs to one trip.

Nothing here touches the workbook.
"""

import argparse
import datetime as dt
import json
import os
import sys
import tempfile

SRC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.dirname(SRC_ROOT), os.path.join(SRC_ROOT, "etl")]
import ymir_paths  # noqa: E402

OWNERS = ymir_paths.people()
MAX_NAME = 40


class TripError(ValueError):
    pass


def _day(v):
    if v is None or isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v))
    except ValueError:
        raise TripError(f"{v!r} is not a date like 2027-01-20") from None


def _span(t):
    return _day(t["from"]), _day(t.get("to"))


def _overlap(a, b):
    a0, a1 = a
    b0, b1 = b
    return (a1 is None or b0 <= a1) and (b1 is None or a0 <= b1)


def add(trips, name, start, end=None, by=None, today=None):
    """The trips with one added. A trip of the same name that starts the
    same day is replaced (a correction); any other overlap is refused, so a
    charge never falls in two trips."""
    name = str(name or "").strip()
    if not name or len(name) > MAX_NAME or not name.isprintable():
        raise TripError(f"a trip's name is one line of up to {MAX_NAME} characters")
    start, end = _day(start), _day(end)
    if start is None:
        raise TripError("a trip needs the day it starts")
    if end is not None and end < start:
        raise TripError(f"the trip ends ({end}) before it starts ({start})")
    if by is not None and by not in OWNERS:
        raise TripError(f"{by!r} is not one of {', '.join(OWNERS)}")
    kept = [t for t in trips if not (t["name"] == name and _day(t["from"]) == start)]
    for t in kept:
        if _overlap((start, end), _span(t)):
            raise TripError(f"it overlaps {t['name']!r} ({describe(t)}); end or correct that one first")
    entry = {"name": name, "from": start.isoformat(), "to": end.isoformat() if end else None,
             "by": by, "when": (today or dt.date.today()).isoformat()}
    return sorted(kept + [entry], key=lambda t: t["from"])


def end(trips, name, day=None):
    """The trips with the open trip called `name` (or its latest one) ending
    on `day`, today by default."""
    day = _day(day) or dt.date.today()
    mine = [t for t in trips if t["name"] == name]
    if not mine:
        raise TripError(f"no trip called {name!r}")
    t = max(mine, key=lambda t: t["from"])
    if day < _day(t["from"]):
        raise TripError(f"{name!r} starts on {t['from']}, after {day}")
    others = [x for x in trips if x is not t]
    for x in others:
        if _overlap((_day(t["from"]), day), _span(x)):
            raise TripError(f"ending it on {day} would overlap {x['name']!r} ({describe(x)})")
    return sorted(others + [dict(t, to=day.isoformat())], key=lambda t: t["from"])


def on(trips, day):
    """The trip a day falls in, or None."""
    day = _day(day)
    for t in trips:
        start, stop = _span(t)
        if start <= day and (stop is None or day <= stop):
            return t
    return None


def describe(t):
    return f"{t['from']} to {t['to'] or '(not back yet)'}"


# --------------------------------------------------------------------------
# The file
# --------------------------------------------------------------------------

def path():
    return os.path.join(ymir_paths.division_dir("erwin"), "trips.json")


def load():
    try:
        with open(path(), encoding="utf-8") as fh:
            return json.load(fh).get("trips", [])
    except FileNotFoundError:
        return []


def save(trips):
    p = path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    data = {"about": "Beto and Ana's trips (SRC/etl/trips.py, CATEGORIES-2027.md §5): a 2027 charge dated "
                     "inside one is proposed in a travel category. Both dates included; to null = not back yet.",
            "trips": trips}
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


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Their trips: see the module docstring.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="every trip")
    p = sub.add_parser("add", help="add a trip, or correct one (same name and start)")
    p.add_argument("name")
    p.add_argument("--from", dest="start", required=True, help="first day, 2027-01-20")
    p.add_argument("--to", dest="end", help="last day; leave it out while it is not known")
    p.add_argument("--by", choices=OWNERS)
    p = sub.add_parser("end", help="say when a trip ended")
    p.add_argument("name")
    p.add_argument("--on", help="the last day of the trip; default today")
    a = ap.parse_args()
    try:
        trips = load()
        if a.cmd == "add":
            trips = add(trips, a.name, a.start, a.end, a.by)
            print(f"saved to {save(trips)}")
        elif a.cmd == "end":
            trips = end(trips, a.name, a.on)
            print(f"saved to {save(trips)}")
        for t in trips:
            print(f"{t['name']}: {describe(t)}")
        if not trips:
            print("no trips")
    except TripError as e:
        print(f"STOP -- {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
