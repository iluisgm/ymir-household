# -*- coding: utf-8 -*-
"""
Give the workbook its designed look -- fonts, fills, borders, tab colours,
chart colours -- without touching a single value. PHASE2.md §10.

Why it edits the .xlsx package directly: openpyxl cannot write this workbook
(it drops the x14 dropdowns and every cached formula result, PHASE2.md §4.2 and
§8.5), and Excel COM is Windows-only. A restyle is pure presentation, so it is
done as text surgery on the XML parts, which also works on the Mac:

  * xl/styles.xml   -- new fonts/fills/borders/cell formats are APPENDED; the
                       originals stay where they are, so nothing that points at
                       them can dangle. Font 0 (the Normal font, which sets the
                       column-width unit) and the theme fonts are never touched.
  * worksheets      -- only the s="" of <c>, <row> and <col>, <tabColor>, and
                       showGridLines on Categorias.
  * charts          -- fills, lines and text formatting; every range untouched.
  * theme1.xml      -- colour scheme only (the palette Excel's colour picker shows).

Every other part of the package is copied byte-for-byte; restyle_gates.py proves
all of the above on the output, and that the dashboard ETL reads the same data.

It styles the workbook as the Google export left it. A workbook that already
carries the look is refused (its theme is named "Financial", or "Planifesto" for the old look), so it cannot be
applied twice. Rebuilding from Google (refresh.py --from-google) loses the look;
run this again afterwards.

usage: python3 SRC/etl/restyle_workbook.py <out.xlsx> [--skin editorial|pastel|borgona]
                                         [--fonts editorial|rounded|luxe|classic]
                                         [--from <in.xlsx>] [--no-gates]

Reads the live workbook (or --from), writes <out.xlsx>, never the live file.
Promotion to the live file is left to the operator, after the gates pass.
"""
import argparse, collections, os, re, shutil, sys, tempfile, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, REPO)

from restyle_palette import (SKINS, FONT_SETS, MONTHS, MONTH_FAMILY, family_levels,
                             hex_to_oklch, nearest_family)

SCRIPT_FONTS = {"Dancing Script", "Homemade Apple", "Satisfy", "Indie Flower", "Lobster"}

# ------------------------------------------------------------------ sheet profiles
# mode "accent": every coloured fill takes the sheet's family (months, one per season)
# mode "hue":    every coloured fill keeps its own hue family (Tarjetas' colour-coded rows)
PROFILES = {m: {"mode": "accent", "family": MONTH_FAMILY[m], "canvas": "paper",
                "body_to_card": True, "month": True, "text_mode": "hue"} for m in MONTHS}
PROFILES.update({
    "Tutorial":  {"mode": "accent", "family": "lilac", "canvas": "paper"},
    "PLAN":      {"mode": "accent", "family": "butter", "canvas": "paper"},
    "Deudas":    {"mode": "accent", "family": "rose", "canvas": "paper"},
    "Tarjetas":  {"mode": "hue", "family": "plum", "canvas": "paper"},
    "Ahorros":   {"mode": "accent", "family": "sage", "canvas": "paper"},
    "RESUMEN":   {"mode": "accent", "family": "terracotta", "canvas": "paper",
                  "body_to_card": True},
    "Consolidado Manual": {"mode": "hue", "family": "taupe", "canvas": "white"},
    "Categorias": {"mode": "accent", "family": "cocoa", "canvas": "white",
                   "neutral_bands": True, "no_gridlines": True},
})
SKIP_SHEETS = {"Sheet1"}

# Titles whose box is too small for the new face at the size the rest of the rules give
# it (restyle_gates.py measures every cell; these are the ones it flagged).
SIZE_OVERRIDES = {
    "PLAN": {"E2": 38,         # '⭐Planifestando mis sueños⭐' in E2:K5 -- one line at 38pt
             "B28": 11},       # a two-line prompt; Windows' taller line spacing needs 11
    # 'A este ritmo pagarás tu deuda en...' on every debt card: two lines in a fixed
    # 28.5pt row, which Libre Franklin only fits on Windows at 9pt
    "Deudas": {f"{c}43": 9 for c in ("G", "L", "Q", "V", "AA", "AF", "AK", "AP", "AU", "AZ")},
}

# theme colour index as used by SpreadsheetML (note lt1/dk1 order is swapped vs clrScheme)
THEME_ORDER = ["lt1", "dk1", "lt2", "dk2", "accent1", "accent2", "accent3", "accent4",
               "accent5", "accent6", "hlink", "folHlink"]


# ================================================================== helpers

def _sections(xml, tag):
    m = re.search(rf"<{tag}\b[^>]*>(.*?)</{tag}>", xml, re.S)
    return m


def _items(body, tag):
    return re.findall(rf"<{tag}\b(?:[^>]*/>|[^>]*>.*?</{tag}>)", body, re.S)


def _attr(x, name):
    m = re.search(rf'\b{name}="([^"]*)"', x)
    return m.group(1) if m else None


def _tint(hex6, tint):
    """Excel's tint: HLS lightness moved towards white (+) or black (-)."""
    import colorsys
    r, g, b = (int(hex6[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    l = l * (1 + tint) if tint < 0 else l * (1 - tint) + tint
    r, g, b = colorsys.hls_to_rgb(h, l, s)
    return "".join(f"{round(v * 255):02X}" for v in (r, g, b))


class Theme:
    def __init__(self, xml):
        self.xml = xml
        self.colors = {}
        for k in ["dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4",
                  "accent5", "accent6", "hlink", "folHlink"]:
            m = re.search(rf"<a:{k}>(.*?)</a:{k}>", xml, re.S)
            v = re.search(r'(?:val|lastClr)="([0-9A-Fa-f]{6})"', m.group(1))
            self.colors[k] = v.group(1).upper()

    def resolve(self, color_xml):
        """<color .../> or <fgColor .../> -> 'RRGGBB' or None (auto / absent)."""
        if not color_xml:
            return None
        rgb = _attr(color_xml, "rgb")
        if rgb:
            return rgb[-6:].upper()
        th = _attr(color_xml, "theme")
        if th is not None:
            base = self.colors[THEME_ORDER[int(th)]]
            t = _attr(color_xml, "tint")
            return _tint(base, float(t)) if t else base
        idx = _attr(color_xml, "indexed")
        if idx is not None:
            return {"8": "000000", "9": "FFFFFF", "64": None, "65": "FFFFFF"}.get(idx, "000000")
        return None


# ================================================================== styles.xml

class Styles:
    def __init__(self, xml, theme):
        self.xml, self.theme = xml, theme
        self.fonts = _items(_sections(xml, "fonts").group(1), "font")
        self.fills = _items(_sections(xml, "fills").group(1), "fill")
        self.borders = _items(_sections(xml, "borders").group(1), "border")
        self.xfs = _items(_sections(xml, "cellXfs").group(1), "xf")
        self.n0 = (len(self.fonts), len(self.fills), len(self.borders), len(self.xfs))
        self._font_ix = {x: i for i, x in enumerate(self.fonts)}
        self._fill_ix = {x: i for i, x in enumerate(self.fills)}
        self._border_ix = {x: i for i, x in enumerate(self.borders)}
        self._xf_ix = {}

    # ---- reading
    def xf(self, i):
        x = self.xfs[i]
        return {"raw": x, "font": int(_attr(x, "fontId") or 0), "fill": int(_attr(x, "fillId") or 0),
                "border": int(_attr(x, "borderId") or 0), "numFmt": int(_attr(x, "numFmtId") or 0),
                "halign": _attr(x, "horizontal")}

    def font(self, i):
        f = self.fonts[i]
        sz = re.search(r'<sz val="([\d.]+)"', f)
        name = re.search(r'<name val="([^"]+)"', f)
        col = re.search(r"<color\b[^>]*/>", f)
        u = re.search(r"<u\b[^>]*/>", f)
        return {"b": "<b/>" in f or '<b val="1"' in f, "i": "<i/>" in f or '<i val="1"' in f,
                "u": _attr(u.group(0), "val") or "single" if u else None,
                "strike": "<strike/>" in f, "sz": float(sz.group(1)) if sz else 10.0,
                "name": (name.group(1).replace("&quot;", "") if name else "Georgia"),
                "color": self.theme.resolve(col.group(0)) if col else None}

    def fill(self, i):
        f = self.fills[i]
        pt = _attr(f, "patternType")
        if pt != "solid":
            return None
        fg = re.search(r"<fgColor\b[^>]*/>", f)
        return self.theme.resolve(fg.group(0)) if fg else None

    def border(self, i):
        b = self.borders[i]
        sides = {}
        for side in ("left", "right", "top", "bottom"):
            m = re.search(rf'<{side} style="([^"]+)"', b)
            if m:
                sides[side] = m.group(1)
        return sides

    # ---- writing (append + dedupe)
    def _add(self, lst, ix, x):
        if x not in ix:
            ix[x] = len(lst)
            lst.append(x)
        return ix[x]

    def add_font(self, name, sz, color, b=False, i=False, u=None, strike=False, family=None):
        parts = []
        if b: parts.append("<b/>")
        if i: parts.append("<i/>")
        if strike: parts.append("<strike/>")
        if u: parts.append("<u/>" if u == "single" else f'<u val="{u}"/>')
        parts.append(f'<sz val="{sz:g}"/>')
        parts.append(f'<color rgb="FF{color}"/>')
        parts.append(f'<name val="{name}"/>')
        if family: parts.append(f'<family val="{family}"/>')
        # never <scheme>: a scheme font is replaced by the theme font (Georgia) on load
        return self._add(self.fonts, self._font_ix, "<font>" + "".join(parts) + "</font>")

    def add_fill(self, hex6):
        return self._add(self.fills, self._fill_ix,
                         f'<fill><patternFill patternType="solid"><fgColor rgb="FF{hex6}"/>'
                         f'<bgColor indexed="64"/></patternFill></fill>')

    def add_border(self, sides):
        """sides: {side: (style, hex6)}"""
        parts = []
        for side in ("left", "right", "top", "bottom"):
            if side in sides:
                st, c = sides[side]
                parts.append(f'<{side} style="{st}"><color rgb="FF{c}"/></{side}>')
            else:
                parts.append(f"<{side}/>")
        parts.append("<diagonal/>")
        return self._add(self.borders, self._border_ix, "<border>" + "".join(parts) + "</border>")

    def add_xf(self, base_raw, font_id, fill_id, border_id, align=None):
        tag = re.match(r"<xf\b[^>]*?/?>", base_raw).group(0)
        new = tag
        for k, v in (("fontId", font_id), ("fillId", fill_id), ("borderId", border_id)):
            new = re.sub(rf'\b{k}="\d+"', f'{k}="{v}"', new)
        applies = ["applyFont", "applyFill", "applyBorder"] + (["applyAlignment"] if align else [])
        for k in applies:
            if f'{k}="' in new:
                new = re.sub(rf'\b{k}="\d"', f'{k}="1"', new)
            else:
                new = re.sub(r"(/?>)$", f' {k}="1"\\1', new)
        rest = base_raw[len(tag):]
        if align:
            if new.endswith("/>"):                      # <xf .../>  ->  <xf ...><alignment/></xf>
                new, rest = new[:-2] + ">", "</xf>"
            m = re.search(r"<alignment\b[^>]*/>", rest)
            al = m.group(0) if m else "<alignment/>"
            for k, v in align.items():
                if f'{k}="' in al:
                    al = re.sub(rf'\b{k}="[^"]*"', f'{k}="{v}"', al)
                else:
                    al = al.replace("<alignment", f'<alignment {k}="{v}"', 1)
            rest = rest.replace(m.group(0), al, 1) if m else al + rest
        x = new + rest
        if x not in self._xf_ix:
            self._xf_ix[x] = len(self.xfs)
            self.xfs.append(x)
        return self._xf_ix[x]

    def render(self, dxfs_xml=None, mru=None):
        xml = self.xml

        def swap(xml, tag, items):
            m = _sections(xml, tag)
            open_tag = re.match(rf"<{tag}\b[^>]*>", xml[m.start():]).group(0)
            new_open = re.sub(r'count="\d+"', f'count="{len(items)}"', open_tag)
            return xml[:m.start()] + new_open + "".join(items) + f"</{tag}>" + xml[m.end():]

        xml = swap(xml, "fonts", self.fonts)
        xml = swap(xml, "fills", self.fills)
        xml = swap(xml, "borders", self.borders)
        xml = swap(xml, "cellXfs", self.xfs)
        if dxfs_xml is not None:
            m = _sections(xml, "dxfs")
            xml = xml[:m.start()] + dxfs_xml + xml[m.end():]
        if mru:
            colors = "".join(f'<color rgb="FF{c}"/>' for c in mru)
            xml = re.sub(r"<mruColors>.*?</mruColors>", f"<mruColors>{colors}</mruColors>", xml, flags=re.S)
        return xml


# ================================================================== the design

class Designer:
    def __init__(self, styles, skin="editorial", fonts="editorial"):
        self.st = styles
        self.skin = SKINS[skin]
        self.N = self.skin["neutral"]
        fs = FONT_SETS[fonts]
        self.F = {k: fs[k][0] for k in ("display", "italic", "body")}
        self.FAM = {k: fs[k][1] for k in ("display", "italic", "body")}
        self.italic_bump = fs["italic_bump"]
        self.body_scale = fs["body_scale"]
        self.script_scale = fs["script_display_scale"]
        self.skin_name = skin
        self._fam = {}
        self._cache = {}
        self.role_log = collections.Counter()

    def fam(self, name):
        if name not in self._fam:
            self._fam[name] = family_levels(self.skin_name, name)
        return self._fam[name]

    # ---- fills
    def fill_for(self, old_hex, in_card, bold, centered, prof, role):
        """-> (hex, family-or-None, level)"""
        N = self.N
        canvas = N["paper"] if prof["canvas"] == "paper" else N["card"]
        pf = prof["family"]
        fam = self.fam(pf)
        if role == "total":
            return fam["soft"], pf, "soft"
        if role == "aux":
            return canvas, None, "canvas"
        if prof.get("band_fills") and old_hex not in (None, "FFFFFF"):
            if old_hex in prof["band_fills"]:                # this month's header colour
                return fam["band"], pf, "band"
            if not bold:                                     # anything else coloured is body
                return N["card"], None, "card"
            return fam["tint"], pf, "tint"                   # bold labels, column headers
        if old_hex is None or old_hex == "FFFFFF":
            if not in_card:                                  # the page between blocks
                return canvas, None, "canvas"
            if bold and centered:                            # column headers on white
                return fam["tint"], pf, "tint"
            return N["card"], None, "card"
        L, C, H = hex_to_oklch(old_hex)
        neutral, vivid = C < 0.03, C >= 0.12
        if L >= 0.90 and not vivid:                          # light fills: bodies, bands of rows
            if prof.get("body_to_card") and not bold:
                return N["card"], None, "card"
            if neutral:
                if prof.get("neutral_bands"):
                    return fam["soft"], pf, "soft"
                if not in_card:
                    return canvas, None, "canvas"
                if prof["mode"] == "accent":
                    return fam["tint"], pf, "tint"
                return self.fam("taupe")["tint"], "taupe", "tint"
            fname = pf if prof["mode"] == "accent" else nearest_family(old_hex)
            level = "tint" if L >= 0.955 else "soft"
            return self.fam(fname)[level], fname, level
        # medium, dark or vivid fills: header bands and colour-coded rows
        if neutral:
            fname = pf if prof["mode"] == "accent" else "taupe"
        else:
            fname = pf if prof["mode"] == "accent" else nearest_family(old_hex)
        if prof["mode"] == "hue" and not neutral and self.skin.get("vivid_level"):
            lv = self.skin["vivid_level"]
            return self.fam(fname)[lv], fname, lv
        return self.fam(fname)["band"], fname, "band"

    # ---- text colour
    def text_color(self, old_hex, fill_family, big, prof):
        N = self.N
        if old_hex is None:
            old_hex = "000000"
        L, C, H = hex_to_oklch(old_hex)
        if L > 0.93 and C < 0.05:                            # white text of an old dark band
            return self.fam(fill_family)["deep"] if fill_family else N["ink"]
        if C < 0.03:
            if big and prof["mode"] == "accent":
                return self.fam(prof["family"])["deep"]
            if L < 0.62:
                return N["ink"]
            if L < 0.80:
                return N["ink2"]
            return N["muted"]
        if big:                                               # titles keep their own hue
            f = self.fam(nearest_family(old_hex))
            return f["accent"] if L >= 0.55 else f["deep"]
        if prof.get("text_mode", "accent" if prof["mode"] == "accent" else "hue") == "accent":
            return self.fam(prof["family"])["deep"]
        return self.fam(nearest_family(old_hex))["text"]    # colour-coded values stay distinct

    # ---- one cell format
    def transform(self, xf_idx, prof, role=None, in_card=None):
        st0 = self.st
        if in_card is None:                                  # no geometry known: 2+ borders = a box
            in_card = len(st0.border(st0.xf(xf_idx)["border"])) >= 2
        key = (xf_idx, tuple(sorted((k, str(v)) for k, v in prof.items())), role, in_card)
        if key in self._cache:
            return self._cache[key]
        st, N, F = self.st, self.N, self.F
        xf = st.xf(xf_idx)
        font = st.font(xf["font"])
        old_fill = st.fill(xf["fill"])
        sides = st.border(xf["border"])
        centered = xf["halign"] == "center"
        fill_hex, fill_family, level = self.fill_for(old_fill, in_card, font["b"], centered,
                                                     prof, role)
        old_white_text = font["color"] is not None and hex_to_oklch(font["color"])[0] > 0.93

        sz, b, i = font["sz"], font["b"], font["i"]
        align = {}
        FAM = self.FAM
        half = lambda x: max(8.0, int(x * 2) / 2)          # floor to a half point, never below 8
        if role == "aux":
            name, fam_code, sz, b, i = F["body"], FAM["body"], 9, True, False
        elif sz >= 18:
            name, fam_code, b, i = F["display"], FAM["display"], False, False
            if font["name"] in SCRIPT_FONTS:
                sz = float(int(sz * self.script_scale))
        elif level == "band" and sz >= 13 and (font["b"] or old_white_text):
            name, fam_code, b, i = F["display"], FAM["display"], False, False   # section titles
            align["vertical"] = "center"
        elif i or font["name"] in SCRIPT_FONTS:
            name, fam_code, i = F["italic"], FAM["italic"], True
            sz = sz + self.italic_bump if sz <= 12 else sz
        else:
            name, fam_code = F["body"], FAM["body"]
            sz = half(sz * self.body_scale)
        if role and role.startswith("size:"):
            sz = float(role[5:])
        if role == "total":
            b = True
        color = self.text_color(font["color"], fill_family, sz >= 18, prof)
        if role == "total":
            color = self.fam(prof["family"])["deep"]
        if role == "aux":
            color = N["muted"]
        if hex_to_oklch(fill_hex)[0] < 0.6:
            color = "FBF3EE"
        font_id = st.add_font(name, sz, color, b=b, i=i, u=font["u"], strike=font["strike"],
                              family=fam_code)
        fill_id = st.add_fill(fill_hex)
        new_sides = {}
        for side, style in sides.items():
            heavy = style in ("medium", "thick", "double", "mediumDashed", "mediumDashDot",
                              "mediumDashDotDot", "slantDashDot")
            new_sides[side] = ("thin", N["line2"] if heavy else N["line"])
        border_id = st.add_border(new_sides) if new_sides else 0
        new = st.add_xf(xf["raw"], font_id, fill_id, border_id, align)
        self._cache[key] = new
        self.role_log[role or "base"] += 1
        return new


# ================================================================== worksheets

def shared_strings(z):
    try:
        x = z.read("xl/sharedStrings.xml").decode("utf-8")
    except KeyError:
        return []
    out = []
    for si in re.findall(r"<si>(.*?)</si>", x, re.S):
        out.append("".join(re.findall(r"<t[^>]*>(.*?)</t>", si, re.S)))
    return out


def col_to_num(c):
    n = 0
    for ch in c:
        n = n * 26 + ord(ch) - 64
    return n


def num_to_col(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


HEARTS = set("💖💘💗💓💕💞❤️♥️🩷💝")


def month_roles(xml, sst):
    """{cell_ref: role} for one month sheet: the emoji total rows of the budget blocks
    (💖 🌈 🍹 🎄 ... one per season) and the bot's REF. BOT label."""
    roles = {}
    aux = {i for i, t in enumerate(sst) if t.strip() == "REF. BOT"}
    for m in re.finditer(r'<c r="([A-Z]+)(\d+)"([^>]*)>', xml):
        attrs = m.group(3)
        if attrs.endswith("/") or 't="s"' not in attrs:
            continue
        col, row = m.group(1), m.group(2)
        end = xml.find("</c>", m.end())
        v = re.search(r"<v>(\d+)</v>", xml[m.end():end])
        if not v:
            continue
        idx = int(v.group(1))
        if idx in aux:
            roles[f"{col}{row}"] = "aux"
            continue
        if col not in ("L", "S", "Z"):
            continue
        text = sst[idx].strip()
        if text and len(text) <= 6 and not any(ch.isalnum() for ch in text):
            start = col_to_num(col)
            for c in range(start, start + 5):
                roles[f"{num_to_col(c)}{row}"] = "total"
    return roles


def card_cells(xml, styles):
    """
    Cells that sit inside a block (a card), as a set of (row, col).

    A block is found from its structure: cells with a colour fill (not the near-white
    tint some sheets paint the whole page with), with two or more borders, or with
    only a bottom border (the ruled rows of a list) are joined
    4-connected into groups, and each group's bounding rectangle is the card.
    Everything inside the rectangle -- the unbordered gaps of a ruled list
    included -- is card; everything outside is page. A cell carrying only the
    top or left edge of a neighbouring box does not start a card of its own.
    """
    strong_xf = {}

    def page_tint(fill):                  # a near-white neutral: some sheets paint the page
        L, C, _ = hex_to_oklch(fill)
        return L >= 0.93 and C < 0.03

    def strong(s):
        if s not in strong_xf:
            xf = styles.xf(s)
            fill = styles.fill(xf["fill"])
            sides = styles.border(xf["border"])
            coloured = fill is not None and fill != "FFFFFF" and not page_tint(fill)
            strong_xf[s] = coloured or len(sides) >= 2 or set(sides) == {"bottom"}
        return strong_xf[s]

    grid = set()
    for col, row, s in re.findall(r'<c r="([A-Z]+)(\d+)" s="(\d+)"', xml):
        if strong(int(s)):
            grid.add((int(row), col_to_num(col)))
    boxes, seen = [], set()
    for start in grid:
        if start in seen:
            continue
        stack, seen_here = [start], {start}
        r0 = r1 = start[0]; c0 = c1 = start[1]
        while stack:
            r, c = stack.pop()
            r0, r1, c0, c1 = min(r0, r), max(r1, r), min(c0, c), max(c1, c)
            for nb in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
                if nb in grid and nb not in seen_here:
                    seen_here.add(nb); stack.append(nb)
        seen |= seen_here
        boxes.append((r0, r1, c0, c1))
    inside = set()
    for r0, r1, c0, c1 in boxes:
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                inside.add((r, c))
    return inside


HEADER_ANCHORS = ["B12", "L12", "S12", "Z12", "Z24", "B20", "F20", "H20", "B24", "D24",
                  "F24", "H24", "B29"]


def header_fills(xml, styles):
    """The fill colours a month uses for its block titles (Ingresos, Gastos Fijos, ...)."""
    sid = dict(re.findall(r'<c r="([A-Z]+\d+)" s="(\d+)"', xml))
    out = set()
    for ref in HEADER_ANCHORS:
        if ref in sid:
            h = styles.fill(styles.xf(int(sid[ref]))["fill"])
            if h and h != "FFFFFF":
                out.add(h)
    return tuple(sorted(out))


def restyle_sheet(xml, designer, prof, roles):
    cards = card_cells(xml, designer.st)

    def in_card(ref):
        col, row = re.match(r"([A-Z]+)(\d+)", ref).groups()
        return (int(row), col_to_num(col)) in cards

    def cell(m):
        ref, s = m.group(1), int(m.group(2))
        return f'<c r="{ref}" s="{designer.transform(s, prof, roles.get(ref), in_card(ref))}"'
    xml = re.sub(r'<c r="([A-Z]+\d+)" s="(\d+)"', cell, xml)

    def bare(m):                                  # no s="" -> Normal (xf 0)
        ref = m.group(1)
        return f'<c r="{ref}" s="{designer.transform(0, prof, roles.get(ref), in_card(ref))}"'
    xml = re.sub(r'<c r="([A-Z]+\d+)"(?= |>|/)(?! s=")', bare, xml)

    def row(m):
        return m.group(1) + f' s="{designer.transform(int(m.group(2)), prof)}"'
    xml = re.sub(r'(<row\b[^>]*?) s="(\d+)"', row, xml)

    def col(m):
        return m.group(1) + f' style="{designer.transform(int(m.group(2)), prof)}"'
    xml = re.sub(r'(<col\b[^>]*?) style="(\d+)"', col, xml)
    if prof.get("no_gridlines"):
        xml = re.sub(r'<sheetView\b(?![^>]*showGridLines)', '<sheetView showGridLines="0"', xml, count=1)
    return xml


def set_tab_color(xml, color_attr):
    """color_attr like 'theme="4"' (a theme colour, so it can be picked again from
    Excel's palette), or None to remove the tab colour."""
    if color_attr is None:
        return re.sub(r"<tabColor\b[^>]*/>", "", xml, count=1)
    tab = f"<tabColor {color_attr}/>"
    if re.search(r"<tabColor\b[^>]*/>", xml):
        return re.sub(r"<tabColor\b[^>]*/>", tab, xml, count=1)
    if re.search(r"<sheetPr\b[^>]*/>", xml):
        return re.sub(r"<sheetPr\b([^>]*)/>", rf"<sheetPr\1>{tab}</sheetPr>", xml, count=1)
    if re.search(r"<sheetPr\b[^>]*>", xml):
        return re.sub(r"(<sheetPr\b[^>]*>)", rf"\1{tab}", xml, count=1)
    return re.sub(r"(<worksheet\b[^>]*>)", rf"\1<sheetPr>{tab}</sheetPr>", xml, count=1)


def ledger_entries(xml):
    """How many amounts a month's ledger holds (column E, from the ledger header down)."""
    n = 0
    for row, v in re.findall(r'<c r="E(\d+)"[^>]*?(?<!/)>(?:<f[^<]*(?:</f>)?)?<v>([^<]*)</v>', xml):
        try:
            if int(row) >= 32 and float(v) != 0:
                n += 1
        except ValueError:
            pass
    return n


def completed_months(xmls):
    """A month is complete once a later month's ledger has entries: the family has
    moved on to it. The last month with entries is the one in progress."""
    active = [m for m in MONTHS if m in xmls and ledger_entries(xmls[m]) > 0]
    if not active:
        return set()
    last = MONTHS.index(active[-1])
    return set(MONTHS[:last])


# Tab colours: one for finished months, one for the sheets with a job of their own;
# months still open stay plain. Theme references, so Excel's palette offers the same
# swatch when the next month closes (Tab Color -> top row, 5th swatch).
TAB_DONE = 'theme="4"'        # accent1
TAB_TOOL = 'theme="5"'        # accent2
TOOL_SHEETS = {"Tutorial", "PLAN", "Deudas", "Tarjetas", "Ahorros", "RESUMEN", "Categorias"}


# ================================================================== dxfs, theme, charts

def restyle_dxfs(styles_xml, designer):
    """All 24 dxfs are the 'over budget' highlight (actual > budget): rose band, bold deep text."""
    m = _sections(styles_xml, "dxfs")
    rose = designer.fam("rose")
    new_items = []
    for d in _items(m.group(1), "dxf"):
        d2 = re.sub(r'<fgColor rgb="FF[0-9A-F]{6}"/>', f'<fgColor rgb="FF{rose["band"]}"/>', d)
        d2 = re.sub(r'<bgColor rgb="FF[0-9A-F]{6}"/>', f'<bgColor rgb="FF{rose["band"]}"/>', d2)
        if "<font>" not in d2:
            d2 = d2.replace("<dxf>", f'<dxf><font><b/><color rgb="FF{rose["deep"]}"/></font>', 1)
        new_items.append(d2)
    open_tag = re.match(r"<dxfs\b[^>]*>", styles_xml[m.start():]).group(0)
    return open_tag + "".join(new_items) + "</dxfs>"


def restyle_theme(xml, designer):
    N = designer.N
    fam = designer.fam
    scheme = {
        "dk1": N["ink"], "lt1": "FFFFFF", "dk2": N["ink2"], "lt2": N["paper"],
        "accent1": fam("terracotta")["mid"], "accent2": fam("sage")["mid"],
        "accent3": fam("sky")["mid"], "accent4": fam("butter")["mid"],
        "accent5": fam("rose")["mid"], "accent6": fam("lilac")["mid"],
        "hlink": fam("sky")["deep"], "folHlink": fam("plum")["deep"],
    }
    for k, v in scheme.items():
        xml = re.sub(rf"<a:{k}>.*?</a:{k}>", f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>', xml,
                     count=1, flags=re.S)
    xml = re.sub(r'(<a:clrScheme name=")[^"]*"', rf'\1{THEME_NAME}"', xml, count=1)
    return xml


def restyle_chart(xml, designer, family):
    N, F = designer.N, designer.F

    def recolor(m):
        old = m.group(1).upper()
        L, C, H = hex_to_oklch(old)
        if old == "FFFFFF":
            return m.group(0)
        if C < 0.03:
            if L > 0.9:
                new = N["line"]
            elif L > 0.65:
                new = N["line2"]
            else:
                new = N["ink2"]
        else:
            new = designer.fam(nearest_family(old))["mid"]
        return f'<a:srgbClr val="{new}"/>'

    def text_run(m):
        return re.sub(r'<a:srgbClr val="[0-9A-Fa-f]{6}"/>', f'<a:srgbClr val="{N["ink2"]}"/>', m.group(0))
    xml = re.sub(r"<a:(defRPr|rPr)\b[^>]*>.*?</a:\1>", text_run, xml, flags=re.S)
    xml = re.sub(r'<a:srgbClr val="([0-9A-Fa-f]{6})"/>',
                 lambda m: m.group(0) if m.group(1).upper() == N["ink2"] else recolor(m), xml)
    xml = xml.replace('typeface="+mn-lt"', f'typeface="{F["body"]}"')

    # the chart's own border: a hairline in the page's line colour instead of the style default
    xml = re.sub(r'(</c:chart><c:spPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill>)'
                 r'<a:ln><a:prstDash val="solid"/></a:ln>',
                 rf'\1<a:ln w="9525"><a:solidFill><a:srgbClr val="{N["line"]}"/></a:solidFill>'
                 r'<a:prstDash val="solid"/></a:ln>', xml)

    # charts built without any formatting (the VARIABLES doughnuts): same card as the rest
    if "</c:chart><c:spPr>" not in xml:
        card = (f'<c:spPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill>'
                f'<a:ln w="9525"><a:solidFill><a:srgbClr val="{N["line"]}"/></a:solidFill>'
                f'<a:prstDash val="solid"/></a:ln></c:spPr>'
                f'<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr><a:solidFill>'
                f'<a:srgbClr val="{N["ink2"]}"/></a:solidFill><a:latin typeface="{F["body"]}"/>'
                f'</a:defRPr></a:pPr><a:endParaRPr lang="es-DO"/></a:p></c:txPr>')
        xml = xml.replace("</c:chart>", "</c:chart>" + card, 1)
        xml = xml.replace('<c:roundedCorners val="0"/>', '<c:roundedCorners val="1"/>', 1)

    # titles: display face, the sheet's deep colour
    deep = designer.fam(family)["deep"] if family else N["ink"]
    props = (f'<a:solidFill><a:srgbClr val="{deep}"/></a:solidFill>'
             f'<a:latin typeface="{F["display"]}"/>')

    def title(m):
        t = m.group(0)
        t = re.sub(r"<a:defRPr\b[^>]*?(?:/>|>.*?</a:defRPr>)",
                   f'<a:defRPr sz="1300" b="0">{props}</a:defRPr>', t, flags=re.S)
        def run(r):
            lang = re.search(r'lang="([^"]*)"', r.group(0))
            la = f' lang="{lang.group(1)}"' if lang else ""
            return f'<a:rPr{la} sz="1300" b="0">{props}</a:rPr>'
        t = re.sub(r"<a:rPr\b[^>]*?(?:/>|>.*?</a:rPr>)", run, t, flags=re.S)
        return t
    # only the chart's own title, not the (empty) axis titles
    xml = re.sub(r"(?<=<c:chart>)<c:title>.*?</c:title>", title, xml, count=1, flags=re.S)
    return xml


def chart_sheets(z, sheets):
    """{chart part: sheet name}, following sheet -> drawing -> chart relationships."""
    out = {}
    names = set(z.namelist())
    for name, path in sheets.items():
        rels = path.replace("worksheets/", "worksheets/_rels/") + ".rels"
        if rels not in names:
            continue
        for tgt in re.findall(r'Target="([^"]*drawing\d+\.xml)"', z.read(rels).decode()):
            dpath = "xl/drawings/" + tgt.split("/")[-1]
            drels = dpath.replace("drawings/", "drawings/_rels/") + ".rels"
            if drels not in names:
                continue
            for c in re.findall(r'Target="([^"]*chart\d+\.xml)"', z.read(drels).decode()):
                out["xl/charts/" + c.split("/")[-1]] = name
    return out


# ================================================================== driver

def sheet_paths(z):
    wbx = z.read("xl/workbook.xml").decode()
    relx = z.read("xl/_rels/workbook.xml.rels").decode()
    rels = {}
    for r in re.findall(r"<Relationship [^>]+>", relx):
        rels[_attr(r, "Id")] = _attr(r, "Target")
    out = {}
    for s in re.findall(r"<sheet [^>]+>", wbx):
        name = _attr(s, "name").replace("&amp;", "&")
        out[name] = "xl/" + rels[_attr(s, "r:id")].lstrip("/").replace("xl/", "")
    return out


def profile_for(name, skin):
    prof = dict(PROFILES.get(name, {"mode": "hue", "family": "taupe", "canvas": "white"}))
    one = SKINS[skin].get("one_family")
    if one:
        prof["family"] = one
    return prof


def restyle(src, dst, skin="editorial", fonts="editorial"):
    zin = zipfile.ZipFile(src)
    parts = {i.filename: zin.read(i.filename) for i in zin.infolist()}
    theme = Theme(parts["xl/theme/theme1.xml"].decode("utf-8"))
    styles = Styles(parts["xl/styles.xml"].decode("utf-8"), theme)
    designer = Designer(styles, skin, fonts)
    sst = shared_strings(zin)

    paths = sheet_paths(zin)
    done = completed_months({m: parts[paths[m]].decode("utf-8") for m in MONTHS if m in paths})
    print("completed months (coloured tabs):", ", ".join(m for m in MONTHS if m in done) or "none")
    for name, path in paths.items():
        if name in SKIP_SHEETS:
            continue
        prof = profile_for(name, skin)
        xml = parts[path].decode("utf-8")
        roles = month_roles(xml, sst) if prof.get("month") else {}
        for ref, size in SIZE_OVERRIDES.get(name, {}).items():
            roles[ref] = f"size:{size}"
        if prof.get("month"):
            prof["band_fills"] = header_fills(xml, styles)
        xml = restyle_sheet(xml, designer, prof, roles)
        if name in MONTHS:
            xml = set_tab_color(xml, TAB_DONE if name in done else None)
        elif name in TOOL_SHEETS:
            xml = set_tab_color(xml, TAB_TOOL)
        parts[path] = xml.encode("utf-8")

    owners = chart_sheets(zin, sheet_paths(zin))
    for p in parts:
        if re.match(r"xl/charts/chart\d+\.xml$", p):
            owner = owners.get(p)
            fam = profile_for(owner, skin)["family"] if owner else None
            parts[p] = restyle_chart(parts[p].decode("utf-8"), designer, fam).encode("utf-8")

    parts["xl/theme/theme1.xml"] = restyle_theme(theme.xml, designer).encode("utf-8")
    mru = [designer.fam(f)["accent"] for f in ("terracotta", "sage", "sky", "rose", "butter",
                                               "lilac", "seafoam", "cocoa")]
    dx = restyle_dxfs(styles.xml, designer)
    parts["xl/styles.xml"] = styles.render(dxfs_xml=dx, mru=mru).encode("utf-8")

    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = info.external_attr
            zout.writestr(zi, parts[info.filename])
    print(f"fonts {styles.n0[0]} -> {len(styles.fonts)}, fills {styles.n0[1]} -> {len(styles.fills)}, "
          f"borders {styles.n0[2]} -> {len(styles.borders)}, xfs {styles.n0[3]} -> {len(styles.xfs)}")
    print("roles:", dict(designer.role_log))
    return dst


# The theme name is a matcher: already_restyled() reads it back. "Planifesto" is
# what 2026's workbook carries; it goes once that file has been restyled again.
THEME_NAME = "Financial"
THEME_NAMES = ("Financial", "Planifesto")


def already_restyled(path):
    theme = zipfile.ZipFile(path).read("xl/theme/theme1.xml").decode("utf-8")
    m = re.search(r'<a:clrScheme name="([^"]*)"', theme)
    return m is not None and m.group(1) in THEME_NAMES


def main():
    import ymir_paths
    from build_data import read_copy

    ap = argparse.ArgumentParser(description="Restyle the Financial workbook (style only).")
    ap.add_argument("out", help="where to write the restyled copy -- never the live workbook")
    ap.add_argument("--skin", default="editorial", choices=sorted(SKINS))
    ap.add_argument("--fonts", default="editorial", choices=sorted(FONT_SETS))
    ap.add_argument("--from", dest="src", default=None, help="input workbook (default: the live one)")
    ap.add_argument("--no-gates", action="store_true")
    args = ap.parse_args()

    live = ymir_paths.current_workbook()
    src = args.src or live
    if not src:
        sys.exit("No workbook found; see python3 ymir_paths.py")
    if live and os.path.abspath(args.out) == os.path.abspath(live):
        sys.exit("Refusing to write the live workbook. Write a copy, check it, then promote it.")

    # a verified-complete snapshot of our own (OneDrive can hand back a short file)
    snap = os.path.join(tempfile.gettempdir(), "ymir_restyle_source.xlsx")
    shutil.copy2(read_copy(src), snap)
    if already_restyled(snap):
        sys.exit(f"{os.path.basename(src)} already carries the Financial look; nothing to do.")

    print(f"Restyling {os.path.basename(src)} -> {args.out}  (skin: {args.skin}, fonts: {args.fonts})")
    restyle(snap, args.out, args.skin, args.fonts)
    if args.no_gates:
        return
    import restyle_gates
    ok = restyle_gates.run(snap, args.out, REPO)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
