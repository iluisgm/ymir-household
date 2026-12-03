# -*- coding: utf-8 -*-
"""
Where a month's Gastos Fijos and Gastos Variables rows are, read from the
sheet itself, never assumed (CATEGORIES-2027.md, phase 4).

Two layouts are in use, and both are read the same way:

    2026        rows 15-33, totals in row 34   (19 rows)
    2027 on     rows 15-39, totals in row 40   (25 rows, grow_blocks.py)

The first row is the one below the blocks' `Categoría` header (L14 and S14).
The total row is the first row below it whose N, P, U and W all hold
`=SUM(<col><first>:<col><last>)` with `last` the row just above: that SUM is
what the month counts, so the rows it covers are the block, whatever the
template says. A sheet where the four disagree, or where no such row exists,
raises: a template that has drifted is not guessed at.

    python3 SRC/etl/block_layout.py [X.xlsx]     # each month's rows (default: this year's workbook)

Reads only.
"""

import os
import re
import sys
from collections import namedtuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(os.path.dirname(HERE)), HERE]

FIRST = 15                          # the template's first block row, below the header in row 14
HEADER = "categoría"                # L14 and S14
NAME_COLS = ("L", "S")              # Fijos, Variables
TOTAL_COLS = ("N", "P", "U", "W")   # budget and actual of each block
MAX_ROWS = 60                       # how far below the header a total row is looked for
L_I, W_I = 12, 23                   # columns L..W


class LayoutError(ValueError):
    pass


class Layout(namedtuple("Layout", "first last total")):
    """first..last are the category rows of both blocks; total is the row of
    their sums (last + 1)."""

    @property
    def rows(self):
        return range(self.first, self.last + 1)

    @property
    def size(self):
        return self.last - self.first + 1

    def __str__(self):
        return f"rows {self.first}-{self.last}, totals in row {self.total}"


OLD = Layout(15, 33, 34)            # 2026
GROWN = Layout(15, 39, 40)          # 2027 on

_SUM = re.compile(r"^=\s*SUM\(\s*\$?([A-Z]+)\$?(\d+)\s*:\s*\$?([A-Z]+)\$?(\d+)\s*\)\s*$", re.I)


def _key(v):
    from build_data import key
    return key(v)


def _text(v):
    """A cell's formula text (also openpyxl's ArrayFormula), or its value."""
    t = getattr(v, "text", None)
    return t if isinstance(t, str) else v


def total_of(text, col):
    """(first, last) when `text` is `=SUM(<col>a:<col>b)`, else None."""
    m = _SUM.match(text) if isinstance(text, str) else None
    if not m or m[1].upper() != col or m[3].upper() != col:
        return None
    return int(m[2]), int(m[4])


def find(get, sheet="the sheet"):
    """The Layout of one month, from get(coord) -> its formula text or value
    (formulas, not cached results)."""
    header = next((r for r in range(1, FIRST + 10) if _key(get(f"L{r}")) == HEADER), None)
    if header is None:
        raise LayoutError(f"{sheet}: no '{HEADER}' header above the Fijos block in column L")
    if _key(get(f"S{header}")) != HEADER:
        raise LayoutError(f"{sheet}: L{header} is the Fijos header but S{header} is {get(f'S{header}')!r}")
    first = header + 1
    for r in range(first + 1, first + MAX_ROWS):
        spans = {c: total_of(get(f"{c}{r}"), c) for c in TOTAL_COLS}
        if not any(spans.values()):
            continue
        want = (first, r - 1)
        if all(s == want for s in spans.values()):
            return Layout(first, r - 1, r)
        raise LayoutError(f"{sheet}: row {r} holds block totals that do not all add rows {first}-{r - 1}: "
                          + ", ".join(f"{c}{r} {get(f'{c}{r}')!r}" for c in TOTAL_COLS))
    raise LayoutError(f"{sheet}: no row below {first} totals the blocks (=SUM(N{first}:N...) in N, P, U and W)")


def of_sheet(ws):
    """The Layout of an openpyxl month sheet loaded with formulas (normal or
    read_only)."""
    cells = {}
    for row in ws.iter_rows(min_row=1, max_row=FIRST + MAX_ROWS + 10, min_col=L_I, max_col=W_I):
        for c in row:
            v = getattr(c, "value", None)
            if v is not None and hasattr(c, "coordinate"):
                cells[c.coordinate] = _text(v)
    return find(cells.get, getattr(ws, "title", "the sheet"))


def of_workbook(wf, months=None):
    """{month: Layout} for every month of an openpyxl workbook (formulas)."""
    from build_data import MONTHS
    return {m: of_sheet(wf[m]) for m in (months or MONTHS) if m in wf.sheetnames}


def of_path(path):
    """{month: Layout} of a workbook file, read through a verified copy."""
    import openpyxl
    from build_data import read_copy
    wf = openpyxl.load_workbook(read_copy(path), read_only=True)
    try:
        return of_workbook(wf)
    finally:
        wf.close()


def one(layouts):
    """The single Layout every month shares; raises when months differ."""
    seen = set(layouts.values())
    if len(seen) != 1:
        raise LayoutError("the months do not share one layout: "
                          + "; ".join(f"{m} {lay}" for m, lay in layouts.items()))
    return seen.pop()


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    import ymir_paths
    path = sys.argv[1] if len(sys.argv) > 1 else ymir_paths.current_workbook()
    print(path)
    for m, lay in of_path(path).items():
        print(f"  {m}: {lay}")


if __name__ == "__main__":
    main()
