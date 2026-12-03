#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
HTML/template.html + SRC/data/financial.json + SRC/assets/fonts.css
    -> HTML/Financial.html

The data is INLINED rather than fetched. A page opened by double-click runs on
file://, where fetch()/XHR against a sibling file is blocked by the browser's
origin rules -- it would work when served and fail silently the way the user
actually opens it. Inlining is what makes "double-click and it works" true.

Usage:
    python SRC/etl/build_html.py
"""

import json
import os
import sys

SRC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(SRC_ROOT)
TEMPLATE = os.path.join(PROJECT_ROOT, "HTML", "template.html")
DATA = os.path.join(SRC_ROOT, "data", "financial.json")
FONTS = os.path.join(SRC_ROOT, "assets", "fonts.css")
OUT = os.path.join(PROJECT_ROOT, "HTML", "Financial.html")


def main():
    for p in (TEMPLATE, DATA):
        if not os.path.exists(p):
            sys.exit(f"Missing {p}")

    html = open(TEMPLATE, encoding="utf-8").read()
    data = open(DATA, encoding="utf-8").read()

    fonts = ""
    if os.path.exists(FONTS):
        fonts = open(FONTS, encoding="utf-8").read()
    else:
        print("  [warn] SRC/assets/fonts.css missing -- falling back to system serif")

    # A literal '</script>' inside JSON would close the host tag early.
    data = data.replace("</", "<\\/")

    if "/*__DATA__*/" not in html:
        sys.exit("template.html has no /*__DATA__*/ placeholder")
    html = html.replace("/*__FONTS__*/", fonts)
    # Only the FIRST occurrence -- the one inside <script id="financial-data">.
    # The template keeps a second, literal '/*__DATA__*/' as a sentinel that its
    # bootstrap compares against to detect an unbuilt file. Replacing that one
    # too would splice the JSON into a single-quoted JS string, and an apostrophe
    # in the data ("Wendy's") would end the literal and break the whole script.
    html = html.replace("/*__DATA__*/", data, 1)

    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)

    kb = os.path.getsize(OUT) / 1024
    doc = json.loads(open(DATA, encoding="utf-8").read())
    print(f"Wrote {OUT}")
    print(f"  {kb:,.0f} KB total "
          f"({len(fonts) / 1024:,.0f} KB fonts, {len(data) / 1024:,.0f} KB data)")
    print(f"  {len(doc['months'])} months, {len(doc['derived']['transactions'])} transactions, "
          f"{len(doc['debts'])} debts, {len(doc['savings'])} goals, {len(doc['cards'])} cards")
    print("\n  Open it by double-clicking -- no server needed.")


if __name__ == "__main__":
    main()
