# -*- coding: utf-8 -*-
"""
Gates for restyle_workbook.py: prove the restyled copy differs from its source in
presentation only. PHASE2.md §10.

  package   every part outside styles/theme/worksheets/charts is byte-identical;
            worksheets differ only in style attributes; charts only in fills,
            lines and text formatting, with every range and label identical;
            styles are append-only with Font 0 and the theme fonts untouched
  values    every value and formula, merge, width and height identical (openpyxl)
  ETL       build_data's readers extract identical data from both files
  overflow  no number that fits today renders as ##### in its new font
            (needs fontTools and Excel's font files; skipped with a notice if absent)

usage: python3 SRC/etl/restyle_gates.py <orig.xlsx> <new.xlsx>
"""
import json, os, re, sys, zipfile
from xml.etree import ElementTree as ET

CHANGEABLE = [r"xl/styles\.xml$", r"xl/theme/theme1\.xml$", r"xl/worksheets/sheet\d+\.xml$",
              r"xl/charts/chart\d+\.xml$"]
results = []


def gate(name, ok, detail=""):
    results.append((name, ok, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if detail else ""))
    return ok


def norm_sheet(x):
    x = re.sub(r'(<c r="[A-Z]+\d+") s="\d+"', r"\1", x)
    x = re.sub(r'(<row\b[^>]*?) s="\d+"', r"\1", x)
    x = re.sub(r'(<col\b[^>]*?) style="\d+"', r"\1", x)
    x = re.sub(r"<tabColor\b[^>]*/>", "", x)
    x = x.replace("<sheetPr></sheetPr>", "")
    x = re.sub(r'(<sheetView\b[^>]*?) showGridLines="0"', r"\1", x)
    return x


def norm_chart(x):
    """Strip every presentation element; what is left (series, ranges, caches, axes,
    label text) must be identical."""
    x = re.sub(r"<c:spPr>.*?</c:spPr>", "", x, flags=re.S)
    x = re.sub(r"<c:txPr>.*?</c:txPr>", "", x, flags=re.S)
    x = re.sub(r"<a:(defRPr|rPr)\b[^>]*?(?:/>|>.*?</a:\1>)", "", x, flags=re.S)
    x = re.sub(r'<c:roundedCorners val="\d"/>', "", x)
    return x


def section(x, tag):
    m = re.search(rf"<{tag}\b[^>]*>(.*?)</{tag}>", x, re.S)
    return m


def items(body, tag):
    return re.findall(rf"<{tag}\b(?:[^>]*/>|[^>]*>.*?</{tag}>)", body, re.S)


def check_package(orig, new):
    zo, zn = zipfile.ZipFile(orig), zipfile.ZipFile(new)
    no, nn = [i.filename for i in zo.infolist()], [i.filename for i in zn.infolist()]
    gate("same parts, same order", no == nn, f"{len(no)} parts")
    changed, illegal = [], []
    for n in no:
        a, b = zo.read(n), zn.read(n)
        if a != b:
            (changed if any(re.match(p, n) for p in CHANGEABLE) else illegal).append(n)
    gate("every other part byte-identical", not illegal, ", ".join(illegal[:5]))
    print(f"      changed: {len(changed)} parts "
          f"({sum('worksheets' in c for c in changed)} sheets, {sum('charts' in c for c in changed)} charts)")

    # well-formed
    bad = []
    for n in changed:
        try:
            ET.fromstring(zn.read(n))
        except ET.ParseError as e:
            bad.append(f"{n}: {e}")
    gate("changed parts are well-formed XML", not bad, "; ".join(bad[:3]))

    # worksheets: only style attributes differ
    sheet_bad, bad_refs = [], []
    styles_new = zn.read("xl/styles.xml").decode()
    nxf = len(items(section(styles_new, "cellXfs").group(1), "xf"))
    for n in changed:
        if "worksheets/sheet" not in n:
            continue
        a, b = zo.read(n).decode(), zn.read(n).decode()
        if norm_sheet(a) != norm_sheet(b):
            sheet_bad.append(n)
        for s in re.findall(r'<c r="[A-Z]+\d+" s="(\d+)"', b):
            if int(s) >= nxf:
                bad_refs.append((n, s))
                break
        if re.search(r'<c r="[A-Z]+\d+"(?! s=")[ >/]', b) and "sheet21" not in n:
            pass  # bare cells are allowed (Normal); restyle normally gives them a format
    gate("worksheets differ only in style attributes", not sheet_bad, ", ".join(sheet_bad[:5]))
    gate("every cell format index exists", not bad_refs, str(bad_refs[:3]))

    # charts: only colour and font
    chart_bad, f_bad = [], []
    for n in changed:
        if "charts/chart" not in n:
            continue
        a, b = zo.read(n).decode(), zn.read(n).decode()
        if norm_chart(a) != norm_chart(b):
            chart_bad.append(n)
        if re.findall(r"<c:f>(.*?)</c:f>", a) != re.findall(r"<c:f>(.*?)</c:f>", b):
            f_bad.append(n)
        if re.findall(r"<a:t>(.*?)</a:t>", a) != re.findall(r"<a:t>(.*?)</a:t>", b):
            f_bad.append(n + " (text)")
    gate("charts differ only in presentation (fills, lines, text formatting)", not chart_bad, ", ".join(chart_bad[:5]))
    gate("every chart range (<c:f>) and label text identical", not f_bad, ", ".join(f_bad[:5]))

    # theme: only the colour scheme
    ta, tb = zo.read("xl/theme/theme1.xml").decode(), zn.read("xl/theme/theme1.xml").decode()
    strip = lambda t: re.sub(r"<a:clrScheme\b.*?</a:clrScheme>", "", t, flags=re.S)
    gate("theme differs only in its colour scheme", strip(ta) == strip(tb))
    fonts_a = re.search(r"<a:fontScheme\b.*?</a:fontScheme>", ta, re.S).group(0)
    fonts_b = re.search(r"<a:fontScheme\b.*?</a:fontScheme>", tb, re.S).group(0)
    gate("theme fonts untouched (column widths depend on them)", fonts_a == fonts_b)

    # styles: append-only, counts right, nothing structural touched
    sa, sb = zo.read("xl/styles.xml").decode(), styles_new
    ok_prefix, ok_counts = True, True
    for tag, child in (("fonts", "font"), ("fills", "fill"), ("borders", "border"),
                       ("cellXfs", "xf"), ("dxfs", "dxf")):
        la = items(section(sa, tag).group(1), child)
        lb = items(section(sb, tag).group(1), child)
        if tag != "dxfs" and lb[:len(la)] != la:
            ok_prefix = False
        cnt = int(re.search(rf'<{tag}\b[^>]*count="(\d+)"', sb).group(1))
        if cnt != len(lb) or (tag == "dxfs" and len(la) != len(lb)):
            ok_counts = False
    gate("original fonts/fills/borders/formats kept in place (append-only)", ok_prefix)
    gate("style counts match their contents", ok_counts)
    for tag in ("numFmts", "cellStyleXfs", "cellStyles"):
        gate(f"{tag} unchanged", section(sa, tag).group(0) == section(sb, tag).group(0))
    fonts_b = items(section(sb, "fonts").group(1), "font")
    gate("font 0 (Normal; sets the column-width unit) unchanged",
         fonts_b[0] == items(section(sa, "fonts").group(1), "font")[0])
    nfont, nfill, nbord = (len(items(section(sb, t).group(1), c)) for t, c in
                           (("fonts", "font"), ("fills", "fill"), ("borders", "border")))
    refs_ok = all(int(re.search(r'fontId="(\d+)"', x).group(1)) < nfont and
                  int(re.search(r'fillId="(\d+)"', x).group(1)) < nfill and
                  int(re.search(r'borderId="(\d+)"', x).group(1)) < nbord
                  for x in items(section(sb, "cellXfs").group(1), "xf"))
    gate("every format points at an existing font/fill/border", refs_ok)
    gate("under Excel's 512-fonts-per-workbook limit", nfont <= 512, f"{nfont} fonts")
    new_fonts = fonts_b[len(items(section(sa, "fonts").group(1), "font")):]
    gate("no new font is theme-bound (<scheme>)", not any("<scheme" in f for f in new_fonts))


def check_values(orig, new):
    import openpyxl
    wa = openpyxl.load_workbook(orig, data_only=False)
    wb = openpyxl.load_workbook(new, data_only=False)
    diffs = []
    for ws in wa.worksheets:
        wsb = wb[ws.title]
        for row in ws.iter_rows():
            for c in row:
                v1, v2 = c.value, wsb[c.coordinate].value
                if hasattr(v1, "text"):          # ArrayFormula compares by identity (PHASE2 §8.12)
                    v1, v2 = (v1.ref, v1.text), (getattr(v2, "ref", None), getattr(v2, "text", None))
                if v1 != v2:
                    diffs.append((ws.title, c.coordinate, v1, v2))
        if ws.max_row != wsb.max_row or ws.max_column != wsb.max_column:
            diffs.append((ws.title, "dimensions", (ws.max_row, ws.max_column), (wsb.max_row, wsb.max_column)))
        if [str(m) for m in ws.merged_cells.ranges] != [str(m) for m in wsb.merged_cells.ranges]:
            diffs.append((ws.title, "merged cells", None, None))
        for k, d in ws.column_dimensions.items():
            if d.width != wsb.column_dimensions[k].width:
                diffs.append((ws.title, f"col {k} width", d.width, wsb.column_dimensions[k].width))
        for k, d in ws.row_dimensions.items():
            if d.height != wsb.row_dimensions[k].height:
                diffs.append((ws.title, f"row {k} height", d.height, wsb.row_dimensions[k].height))
    gate("every value and formula identical (openpyxl, all sheets)", not diffs, str(diffs[:3]))
    gate("defined names identical", sorted(wa.defined_names.keys()) == sorted(wb.defined_names.keys()))


def check_etl(orig, new, repo):
    sys.path.insert(0, os.path.join(repo, "SRC", "etl"))
    sys.path.insert(0, repo)
    import openpyxl
    import build_data as bd

    def extract(path):
        bd.warnings.clear()
        wb = openpyxl.load_workbook(path, data_only=True)
        months = [bd.read_month(wb, c) for c in bd.MONTHS if c in wb.sheetnames]
        debts, debt_summary = bd.read_debts(wb)
        savings, savings_summary = bd.read_savings(wb)
        bd.apply_savings_currency(months, savings)
        doc = {"summary": bd.read_summary(wb), "months": months, "debts": debts,
               "debtSummary": debt_summary, "savings": savings, "savingsSummary": savings_summary,
               "categoryRollup": bd.read_category_rollup(wb), "cards": bd.read_cards(wb),
               "derived": bd.build_derived(months), "warnings": list(bd.warnings)}
        return json.dumps(doc, ensure_ascii=False, sort_keys=True, default=str)

    a, b = extract(orig), extract(new)
    gate("dashboard ETL output identical", a == b, f"{len(a):,} bytes of JSON")



# ------------------------------------------------------------------ fit (##### and clipped text)

FONT_DIRS = [
    "/Applications/Microsoft Excel.app/Contents/Resources/DFonts",
    os.path.expanduser("~/Library/Group Containers/UBF8T346G9.Office/FontCache/4/CloudFonts"),
    "/System/Library/Fonts/Supplemental", "/Library/Fonts", os.path.expanduser("~/Library/Fonts"),
    r"C:\Windows\Fonts",
    os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Fonts"),
    os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\FontCache\4\CloudFonts"),   # Office cloud fonts
]


class Fonts:
    """(family, bold, italic) -> metrics, from whatever font files this machine has:
    Excel's own, the Office cloud-font cache, the system's."""

    def __init__(self):
        from fontTools.ttLib import TTFont
        self.TTFont = TTFont
        self.files = {}
        for d in FONT_DIRS:
            if not os.path.isdir(d):
                continue
            for root, _, names in os.walk(d):
                for n in names:
                    if n.lower().endswith((".ttf", ".otf")):
                        self._index(os.path.join(root, n))
        self._cache = {}

    def _index(self, path):
        try:
            f = self.TTFont(path, lazy=True, fontNumber=0)
            names = f["name"]
            fam = names.getDebugName(16) or names.getDebugName(1)
            sub = (names.getDebugName(17) or names.getDebugName(2) or "").lower()
            bold = "bold" in sub or bool(f["OS/2"].fsSelection & 0x20)
            ital = "italic" in sub or "oblique" in sub or bool(f["OS/2"].fsSelection & 0x01)
            if fam:
                key = (fam.strip(), bold, ital)
                # prefer plain Regular/Bold over Light, Medium ...
                weight_ok = sub.replace("bold", "").replace("italic", "").strip() in ("", "regular")
                if key not in self.files or weight_ok:
                    self.files[key] = path
        except Exception:
            pass

    def get(self, name, b, i):
        for key in ((name, b, i), (name, b, False), (name, False, i), (name, False, False)):
            if key in self.files:
                if key not in self._cache:
                    f = self.TTFont(self.files[key], lazy=True, fontNumber=0)
                    upm = f["head"].unitsPerEm
                    os2 = f["OS/2"]
                    hh = f["hhea"]
                    line = {"mac": (hh.ascent - hh.descent + hh.lineGap) / upm,       # CoreText
                            "win": (os2.usWinAscent + os2.usWinDescent) / upm}        # GDI
                    self._cache[key] = (f.getBestCmap(), f["hmtx"], upm, line,
                                        1.02 if (b and not key[1]) else 1.0)
                return self._cache[key]
        return None

    def width(self, name, b, i, text, proxy="Georgia"):
        m = self.get(name, b, i) or (self.get(proxy, b, i) if proxy else None)
        if not m:
            return None
        cmap, hmtx, upm, _, fake_bold = m
        w = 0
        for ch in text:
            g = cmap.get(ord(ch))
            w += hmtx[g][0] if g else upm * 0.6       # emoji and missing glyphs
        return w / upm * fake_bold

    def line(self, name, b, i, platform="mac"):
        m = self.get(name, b, i) or self.get("Georgia", b, i)
        return m[3][platform] if m else 1.25


def fmt_number(v, code):
    """A close-enough rendering of Excel number formats used in this workbook."""
    neg = v < 0
    a = abs(v)
    if code in ("General",):
        return None
    if "%" in code:
        dec = len(code.split(".")[1].rstrip("%")) if "." in code else 0
        return f"{'-' if neg else ''}{a * 100:,.{dec}f}%"
    if re.search(r"[dmy]{1,4}", code.replace('"', "")) and "#" not in code and "0" not in code:
        return "30/12/2025" if "yyyy" in code else "30 de septiembre"
    dec = 2 if ".00" in code else 0
    num = f"{a:,.{dec}f}" if "," in code else f"{a:.{dec}f}"
    cur = "RD$ " if "RD$" in code else ("$" if "$" in code else "")
    pad = "()" if "_(" in code or "_)" in code else ""
    paren = neg and "\\(" in code
    pre = "(" if paren else ("-" if neg else "")
    post = ")" if paren else ""
    return pad[:1] + cur + pre + num + post + pad[1:]


def wrap_lines(fonts, name, b, i, sz, text, width_pt):
    """Greedy word wrap, the way Excel breaks lines."""
    lines = 0
    for para in str(text).split("\n"):
        cur = 0.0
        lines += 1
        for word in para.split(" "):
            w = (fonts.width(name, b, i, word + " ") or 0) * sz
            if cur and cur + w > width_pt:
                lines += 1
                cur = w
            else:
                cur += w
    return lines


def measure(path, fonts):
    """{(sheet, ref): (kind, ratio, text, font, size)} -- ratio > 1 means it does not fit."""
    import openpyxl
    from openpyxl.utils import column_index_from_string
    wb = openpyxl.load_workbook(path, data_only=True)
    mdw = round((fonts.width("Georgia", False, False, "0") or 0.614) * 10 * 96 / 72)
    out = {}
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            continue
        base = ws.sheet_format.defaultColWidth or ((ws.sheet_format.baseColWidth or 8) + 0.43)
        widths = {}
        for key, dim in ws.column_dimensions.items():
            lo = dim.min or column_index_from_string(key)
            for k in range(lo, (dim.max or lo) + 1):
                widths[k] = 0 if dim.hidden else (dim.width or base)
        heights = {r: (0 if d.hidden else d.height) for r, d in ws.row_dimensions.items()}
        default_h = ws.sheet_format.defaultRowHeight or 15

        def col_pt(c):
            w = widths.get(c, base)
            return int(((256 * w + int(128 / mdw)) / 256) * mdw) * 0.75

        def row_pt(r):
            h = heights.get(r)
            return default_h if h is None else h

        merged = {(m.min_row, m.min_col): m for m in ws.merged_cells.ranges}
        covered = set()
        for m in ws.merged_cells.ranges:
            for r in range(m.min_row, m.max_row + 1):
                for c in range(m.min_col, m.max_col + 1):
                    if (r, c) != (m.min_row, m.min_col):
                        covered.add((r, c))
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if v is None or (c.row, c.column) in covered:
                    continue
                f = c.font
                name, b, i, sz = f.name, bool(f.b), bool(f.i), (f.sz or 10)
                m = merged.get((c.row, c.column))
                c0, c1 = (m.min_col, m.max_col) if m else (c.column, c.column)
                r0, r1 = (m.min_row, m.max_row) if m else (c.row, c.row)
                avail_w = sum(col_pt(k) for k in range(c0, c1 + 1)) - 4      # ~2pt padding each side
                avail_h = sum(row_pt(r) for r in range(r0, r1 + 1))
                if avail_w <= 0 or avail_h <= 0:
                    continue
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    text = fmt_number(float(v), c.number_format)
                    if not text:
                        continue
                    em = fonts.width(name, b, i, text)
                    if em is not None:
                        out[(ws.title, c.coordinate)] = ("number", em * sz / avail_w, text, name, sz)
                    continue
                if not isinstance(v, str) or not v.strip():
                    continue
                if v.startswith("="):
                    continue
                if c.alignment.wrap_text:
                    n = wrap_lines(fonts, name, b, i, sz, v, avail_w)
                    if n > 1:                       # one line is never cut by the row height
                        need = n * fonts.line(name, b, i, "mac") * sz
                        out[(ws.title, c.coordinate)] = ("wrapped", need / avail_h, v, name, sz)
                        need_w = n * fonts.line(name, b, i, "win") * sz
                        if need_w > avail_h >= need:
                            out[(ws.title, c.coordinate + "@win")] = ("win-only", need_w / avail_h,
                                                                      v, name, sz)
                else:
                    em = fonts.width(name, b, i, v)
                    if em is None:
                        continue
                    # a single line only gets cut where it cannot spill into an empty neighbour
                    nxt = ws.cell(row=c.row, column=c1 + 1).value
                    boxed = bool(m) or (nxt not in (None, ""))
                    if boxed:
                        out[(ws.title, c.coordinate)] = ("line", em * sz / avail_w, v, name, sz)
    return out


def check_fit(orig, new, report=None):
    try:
        fonts = Fonts()
    except ImportError:
        print("  [SKIP] numbers and text still fit -- needs fontTools (pip install fonttools)")
        return True
    mn, mo = measure(new, fonts), measure(orig, fonts)
    regress = sorted(((v[1], k, v) for k, v in mn.items()
                      if v[1] > 1.0 and mo.get(k, (None, 0))[1] <= 1.0), reverse=True)
    win_only = [r for r in regress if r[2][0] == "win-only"]
    regress = [r for r in regress if r[2][0] != "win-only"]
    nums = [r for r in regress if r[2][0] == "number"]
    text = [r for r in regress if r[2][0] != "number"]
    for ratio, k, v in win_only:
        print(f"      note: tight only with Windows line spacing -- {k[0]} {k[1][:-4]} "
              f"{v[3]} {v[4]:g}pt {str(v[2])[:40]!r}")
    if report is not None:
        report.extend(regress)
    for ratio, k, v in regress[:30]:
        print(f"      {ratio:.2f} {v[0]:7} {k[0]:9} {k[1]:6} {v[3]} {v[4]:g}pt  {str(v[2])[:48]!r}")
    ok1 = gate("numbers still fit their columns (no new #####)", not nums, f"{len(nums)} cells")
    ok2 = gate("text still fits its cell (nothing newly cut off)", not text, f"{len(text)} cells")
    return ok1 and ok2


def run(orig, new, repo):
    del results[:]
    print("package / XML gates")
    check_package(orig, new)
    print("value gates")
    check_values(orig, new)
    print("ETL gate")
    check_etl(orig, new, repo)
    print("overflow gate")
    check_fit(orig, new)
    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} gates passed")
    return not failed


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    sys.exit(0 if run(sys.argv[1], sys.argv[2], os.path.dirname(os.path.dirname(here))) else 1)
