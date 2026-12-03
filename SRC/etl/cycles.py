#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Which month sheet an expense belongs to, and the colour of its amount.

The month sheets follow the cards' statement cycles, not calendar months
(ERWIN/WORKBOOK.md, *Cycles*). A sheet holds each card's charges from
the cycle that ends in that month, and the amount's font colour says which
card paid:

    premia   BHD Visa Premia   cut on the 7th    the 8th to the 7th     green       5D7946
    qik      Qik Mastercard    cut on the 15th   the 16th to the 15th   blue        417596
    cash     cash              no cycle          the calendar month     terracotta  9B5E31
    jetblue  Popular JetBlue   cut on the 10th   no longer used         mauve       925A7A

    python3 SRC/etl/cycles.py premia 2026-10-09   # which sheet, which colour, which cycle
    python3 SRC/etl/cycles.py check [--year 2027] # every dated ledger row against its colour's cycle

Reads only.
"""

import argparse
import datetime as dt
import os
import sys
from collections import Counter, namedtuple

SRC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.dirname(SRC_ROOT), os.path.join(SRC_ROOT, "etl")]
import ymir_paths  # noqa: E402
from build_data import MONTHS  # noqa: E402

Card = namedtuple("Card", "key name cut rgb colours retired")
CARDS = {
    "premia": Card("premia", "BHD Visa Premia", 7, "5D7946", ("FF5D7946",), False),
    # Blue has two shades since the redesign; new entries use the Sep-Oct one.
    "qik": Card("qik", "Qik Mastercard", 15, "417596", ("FF5E6C9E", "FF417596"), False),
    "cash": Card("cash", "cash", None, "9B5E31", ("FF9B5E31",), False),
    "jetblue": Card("jetblue", "Popular JetBlue", 10, "925A7A", ("FF925A7A",), True),
}
Placement = namedtuple("Placement", "year sheet start end rgb")


def _next_month(y, m):
    return (y + 1, 1) if m == 12 else (y, m + 1)


def _previous_month(y, m):
    return (y - 1, 12) if m == 1 else (y, m - 1)


def place(card, day):
    """Where an expense paid with `card` on `day` belongs: the workbook year
    and month sheet, the first and last day of its cycle, and the colour of
    its amount."""
    c = CARDS[card]
    if c.cut is None:
        y, m = _next_month(day.year, day.month)
        return Placement(day.year, MONTHS[day.month - 1], day.replace(day=1),
                         dt.date(y, m, 1) - dt.timedelta(days=1), c.rgb)
    if day.day > c.cut:
        y, m = _next_month(day.year, day.month)
        start = dt.date(day.year, day.month, c.cut + 1)
    else:
        y, m = day.year, day.month
        py, pm = _previous_month(y, m)
        start = dt.date(py, pm, c.cut + 1)
    return Placement(y, MONTHS[m - 1], start, dt.date(y, m, c.cut), c.rgb)


def card_of_colour(argb):
    """The card an amount's font colour names, or None (Ene's black and purple
    amounts are from before the system settled)."""
    for c in CARDS.values():
        if argb in c.colours:
            return c.key
    return None


workbook_year = ymir_paths.workbook_year


def workbook_for(card, day):
    """The workbook an expense paid with `card` on `day` goes in: its
    cycle's year. None while that year's workbook does not exist."""
    return ymir_paths.workbook_for_year(place(card, day).year)


def check(year=None):
    """Every ledger row that has an amount in a card's colour and a real date,
    against the sheet that card's cycle says. Returns the rows that disagree."""
    import openpyxl
    from build_data import read_copy

    path = ymir_paths.workbook_for_year(year) if year else ymir_paths.current_workbook()
    if not path:
        sys.exit(f"No workbook for {year} in 'EXCEL DATA/' under {ymir_paths.describe()}")
    year = workbook_year(path)
    wb = openpyxl.load_workbook(read_copy(path))
    counts, off = Counter(), []
    for sheet in MONTHS:
        ws = wb[sheet]
        for r in range(32, ws.max_row + 1):
            amount, day = ws[f"E{r}"], ws[f"F{r}"].value
            if amount.value in (None, ""):
                continue
            colour = amount.font.color
            card = card_of_colour(colour.rgb if colour is not None and colour.type == "rgb" else None)
            if card is None:
                counts["no card colour"] += 1
            elif not isinstance(day, dt.datetime):
                counts["no real date"] += 1
            else:
                p = place(card, day.date())
                if (p.year, p.sheet) == (year, sheet):
                    counts["agree"] += 1
                else:
                    off.append((f"{sheet}!F{r}", card, day.date(), p, ws[f"H{r}"].value))

    print(f"{os.path.basename(path)}, every ledger row with an amount:")
    print(f"  {counts['agree']:>4} sit in the sheet their card's cycle says")
    print(f"  {len(off):>4} do not" + (":" if off else ""))
    for cell, card, day, p, concepto in off:
        print(f"         {cell:<9} {card:<8} {day}  cycle says {p.sheet} {p.year}  ({concepto})")
    print(f"  {counts['no card colour']:>4} have no card colour")
    print(f"  {counts['no real date']:>4} have no real date")
    return off


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if len(sys.argv) >= 2 and sys.argv[1] == "check":
        cp = argparse.ArgumentParser(prog="cycles.py check")
        cp.add_argument("--year", type=int, help="that year's workbook (default: the current one)")
        check(cp.parse_args(sys.argv[2:]).year)
        return
    ap = argparse.ArgumentParser(description="Which sheet and colour an expense takes: see the module docstring.")
    ap.add_argument("card", choices=sorted(CARDS))
    ap.add_argument("date", help="the day of the expense, as 2026-10-09")
    a = ap.parse_args()
    try:
        day = dt.date.fromisoformat(a.date)
    except ValueError:
        ap.error(f"{a.date!r} is not a date like 2026-10-09")
    c, p = CARDS[a.card], place(a.card, dt.date.fromisoformat(a.date))
    print(f"{c.name} on {day}: sheet {p.sheet}, colour {p.rgb}, cycle {p.start} to {p.end}")
    if c.retired:
        print(f"Note: {c.name} is no longer used.")
    year = workbook_year(ymir_paths.current_workbook())
    if year and p.year != year:
        there = ymir_paths.workbook_for_year(p.year)
        if there:
            print(f"IN ANOTHER WORKBOOK: that cycle belongs to {p.sheet} {p.year}, in {os.path.basename(there)}; "
                  f"the current workbook is {year}.")
        else:
            print(f"NOT IN THIS WORKBOOK: that cycle belongs to {p.sheet} {p.year}, and there is no "
                  f"{p.year} workbook yet; the workbook is {year}. Ask before recording it.")


if __name__ == "__main__":
    main()
