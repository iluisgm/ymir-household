#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
The expense categories from 2027 on (CATEGORIES-2027.md, section 3).

2026's workbook keeps its 74 categories, read from its own `Categorias` sheet
as always. From 2027 there are 30, in two blocks (13 in Gastos Fijos, 17 in
Gastos Variables), and this module is where every script and test gets them:
ERWIN/categories_2027.json is the one source. It also holds the map from each
of 2026's 74 names to its new name (or null, when the category is gone), which
is how Erwin turns the merchant list, written in the old names, into 2027's.

    python3 SRC/etl/categories.py            # the 30, by block and group
    python3 SRC/etl/categories.py map        # every old name and where it goes

The names carry invisible characters (VS16, ZWJ). Never retype one: take it
from the JSON, or from the workbook's `Categorias!A`.

Reads only.
"""

import json
import os
import sys

SRC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(os.path.dirname(SRC_ROOT), "ERWIN", "categories_2027.json")

# The first year the new list applies to. Earlier years read `Categorias`.
FIRST_YEAR = 2027
BLOCKS = ("fijos", "variables")

_cache = None


class CategoryError(ValueError):
    pass


def _data():
    global _cache
    if _cache is None:
        with open(FILE, encoding="utf-8") as f:
            _cache = json.load(f)
    return _cache


def categories():
    """The 30 names, in the order of the blocks and of `Categorias!A`."""
    return [c["name"] for c in _data()["categories"]]


def groups():
    """Each name's group, in the same order: {"🏠 Renta": "Hogar", ...}."""
    return {c["name"]: c["group"] for c in _data()["categories"]}


def blocks():
    """The names by block, each in order: {"fijos": [...], "variables": [...]}."""
    out = {b: [] for b in BLOCKS}
    for c in _data()["categories"]:
        out[c["block"]].append(c["name"])
    return out


def block(name):
    """"fijos" or "variables": the block a new category lives in."""
    for c in _data()["categories"]:
        if c["name"] == name:
            return c["block"]
    raise CategoryError("not a 2027 category: %r" % (name,))


def map_old(name):
    """Where one of 2026's 74 categories goes in 2027: its new name, or None
    when it is gone (a debt, a pet, school: they go by type or are no longer
    categories)."""
    try:
        return _data()["map"][name]
    except KeyError:
        raise CategoryError("not a 2026 category: %r" % (name,)) from None


def for_year(year):
    """The category list a year's workbook is built with: the 30 from 2027 on,
    None before that, meaning read `Categorias` from the workbook as today."""
    return categories() if year >= FIRST_YEAR else None


TRAVEL_GROUP = "Viajes"


def travel():
    """The four travel categories, in order (Vuelos, Alojamiento, Renta de
    vehículo, Gastos de viaje): where everything spent on a trip goes."""
    return [c["name"] for c in _data()["categories"] if c["group"] == TRAVEL_GROUP]


def travel_default():
    """🧳 Gastos de viaje: a trip's charge that is not a flight, a stay or a
    car rental."""
    return next(n for n in travel() if n.endswith("Gastos de viaje"))


def in_year(name, year, known=()):
    """A category as it reads in `year`. Before 2027 it is unchanged. From
    2027 a 2027 name (or one of `known`, the year's own Categorias, which may
    hold a category added on request) stays as it is, an old name goes
    through the map, and None means there is no 2027 category for it: gone,
    or not a name either year knows. Never raises."""
    if name is None or year < FIRST_YEAR:
        return name
    if name in categories() or name in known:
        return name
    return _data()["map"].get(name)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "map":
        for old, new in _data()["map"].items():
            print("%-34s -> %s" % (old, new if new is not None else "(gone)"))
        return
    by_block = blocks()
    group_of = groups()
    for b in BLOCKS:
        print("%s (%d of 25)" % (b, len(by_block[b])))
        for name in by_block[b]:
            print("  %-34s %s" % (name, group_of[name]))


if __name__ == "__main__":
    main()
