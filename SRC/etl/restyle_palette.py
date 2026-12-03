# -*- coding: utf-8 -*-
"""
Colour science and the palette for restyle_workbook.py.

Families are generated in OKLCH so every family's levels sit at the same
perceived lightness: a 'band' is equally pale whether it is rose or sage, and
every 'deep' passes 4.5:1 on its own band.

The month names and the emoji in the comments are the workbook's, not prose.
"""
import math

# ---------------------------------------------------------------- OKLab / OKLCH

def _srgb_to_lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _lin_to_srgb(c):
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def hex_to_oklch(h):
    h = h.lstrip("#")
    r, g, b = (_srgb_to_lin(int(h[i:i + 2], 16) / 255) for i in (0, 2, 4))
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l, m, s = (math.copysign(abs(v) ** (1 / 3), v) for v in (l, m, s))
    L = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s
    a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    bb = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    C = math.hypot(a, bb)
    H = math.degrees(math.atan2(bb, a)) % 360
    return L, C, H


def _oklch_to_lin(L, C, H):
    a, b = C * math.cos(math.radians(H)), C * math.sin(math.radians(H))
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)


def oklch_to_hex(L, C, H):
    """Gamut-map by reducing chroma until the colour fits sRGB."""
    for _ in range(40):
        rgb = _oklch_to_lin(L, C, H)
        if all(-1e-4 <= v <= 1 + 1e-4 for v in rgb):
            break
        C *= 0.93
    rgb = [min(1, max(0, _lin_to_srgb(max(0, v)))) for v in _oklch_to_lin(L, C, H)]
    return "".join(f"{round(v * 255):02X}" for v in rgb)


def contrast(h1, h2):
    def lum(h):
        r, g, b = (_srgb_to_lin(int(h[i:i + 2], 16) / 255) for i in (0, 2, 4))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    a, b = sorted((lum(h1), lum(h2)), reverse=True)
    return (a + 0.05) / (b + 0.05)


# ---------------------------------------------------------------- palette

# hue in OKLCH degrees, and a chroma multiplier (yellows need more to read as yellow,
# blues less to stay dusty).
FAMILIES = {
    "rose":       (8,   1.00),
    "coral":      (28,  1.00),
    "terracotta": (42,  1.05),
    "apricot":    (62,  1.05),
    "amber":      (72,  1.10),
    "butter":     (92,  1.25),
    "sage":       (132, 0.85),
    "pine":       (158, 0.80),
    "seafoam":    (192, 0.75),
    "sky":        (238, 0.80),
    "periwinkle": (272, 0.85),
    "lilac":      (308, 0.85),
    "plum":       (345, 0.90),
    "cocoa":      (55,  0.55),
    "taupe":      (62,  0.22),
    "wine":       (8,   1.00),
}

# Each skin decides the lightness/chroma of every level and the neutrals.
SKINS = {
    # Ivory paper, muted seasonal colours, light bands with deep text. Dashboard 'editorial'.
    "editorial": {
        "levels": {            # (L, C) before the family's chroma multiplier
            "tint":   (0.975, 0.012),
            "soft":   (0.945, 0.026),
            "band":   (0.895, 0.046),
            "mid":    (0.800, 0.070),
            "accent": (0.670, 0.090),
            "text":   (0.540, 0.095),
            "deep":   (0.455, 0.080),
        },
        "neutral": {
            "paper": "FBF8F4", "card": "FFFFFF", "ink": "3A2E29", "ink2": "6E5E56",
            "muted": "9E8C83", "line": "E9DFD6", "line2": "D5C5B8",
        },
    },
    # White paper, livelier pastels, plum-charcoal ink. Dashboard 'pastel'.
    "pastel": {
        "levels": {
            "tint":   (0.980, 0.016),
            "soft":   (0.957, 0.036),
            "band":   (0.912, 0.066),
            "mid":    (0.840, 0.090),
            "accent": (0.720, 0.110),
            "text":   (0.555, 0.105),
            "deep":   (0.470, 0.085),
        },
        "neutral": {
            "paper": "FFFFFF", "card": "FFFFFF", "ink": "302A33", "ink2": "6E6472",
            "muted": "9A90A0", "line": "EDE4EA", "line2": "DCCFD8",
        },
    },
    # One colour everywhere: wine bands with cream text on a beige page.
    "borgona": {
        "levels": {
            "tint":   (0.968, 0.010),
            "soft":   (0.935, 0.020),
            "band":   (0.420, 0.100),
            "mid":    (0.640, 0.090),
            "accent": (0.520, 0.110),
            "text":   (0.450, 0.100),
            "deep":   (0.380, 0.090),
        },
        "neutral": {
            "paper": "F7F1EB", "card": "FFFFFF", "ink": "3B2427", "ink2": "6F5A5C",
            "muted": "A08D8E", "line": "E8DCD3", "line2": "CDBAAE",
        },
        "one_family": "wine",          # every sheet and month
        "vivid_level": "soft",         # colour-coded rows stay light under dark bands
    },
}

# Font pairings. All are Microsoft 365 cloud fonts: Office downloads them by itself on
# any machine that opens the workbook (Mac or Windows) and Office on the web can show
# them, so nothing has to be installed by hand. 'classic' uses fonts Office ships.
# family: 1 = serif, 2 = sans (Excel's fallback hint when a font is missing).
#
# Sizes are matched optically, not by point size. body_scale sets body text so it
# takes the width the template's Lora took (Libre Franklin is ~10% wider, with a
# taller x-height, so 90% looks the same size and fits the same columns); titles that
# were set in a narrow script (Lobster, Dancing Script) shrink by script_display_scale.
# restyle_gates.py measures the result against the real font files.
FONT_SETS = {
    "editorial": {"display": ("Playfair Display", 1), "italic": ("Playfair Display", 1),
                  "body": ("Libre Franklin", 2), "italic_bump": 0,
                  "body_scale": 0.9, "script_display_scale": 0.9},
    "rounded":   {"display": ("Nunito", 2), "italic": ("Nunito", 2),
                  "body": ("Nunito", 2), "italic_bump": 0,
                  "body_scale": 0.9, "script_display_scale": 0.9},
    "luxe":      {"display": ("Walbaum Display", 1), "italic": ("Walbaum Display", 1),
                  "body": ("Avenir Next LT Pro", 2), "italic_bump": 0,
                  "body_scale": 0.9, "script_display_scale": 0.9},
    "classic":   {"display": ("Baskerville Old Face", 1), "italic": ("Garamond", 1),
                  "body": ("Gill Sans MT", 2), "italic_bump": 1,
                  "body_scale": 1.0, "script_display_scale": 1.0},
}

MONTHS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]

# One family per month, following the seasons and the emoji already in each title.
MONTH_FAMILY = {
    "Ene": "sky",        # ❄️
    "Feb": "rose",       # 💘
    "Mar": "lilac",      # 🌦️ 🌈
    "Abr": "plum",       # 🌸 blossom pink
    "May": "butter",     # 🦋 🌻
    "Jun": "seafoam",    # 🏖️ 🍹
    "Jul": "coral",      # 🌴 🍉
    "Ago": "sage",       # 🦀 🏝️
    "Sep": "terracotta", # 🍂
    "Oct": "amber",      # 🎃 👻
    "Nov": "cocoa",      # ✨
    "Dic": "pine",       # 🎅 🎄
}


# dark levels drift towards a warmer hue for families that go muddy when darkened
DARK_HUE = {"butter": 70, "amber": 62, "apricot": 55}

# Yellow only reads as yellow when it is light: at the shared band lightness it turns
# khaki. Absolute (L, C) per level, before nothing -- these bypass the multiplier.
LEVEL_OVERRIDE = {
    "butter": {"tint": (0.982, 0.020), "soft": (0.963, 0.042), "band": (0.930, 0.078),
               "mid": (0.870, 0.105)},
}


def family_levels(skin, family):
    hue, mult = FAMILIES[family]
    out = {}
    for level, (L, C) in SKINS[skin]["levels"].items():
        h = DARK_HUE.get(family, hue) if level in ("accent", "text", "deep") else hue
        if skin != "borgona" and level in LEVEL_OVERRIDE.get(family, {}):
            L, C = LEVEL_OVERRIDE[family][level]
            out[level] = oklch_to_hex(L, C, h)
        else:
            out[level] = oklch_to_hex(L, C * mult, h)
    return out


def nearest_family(hex6, exclude=("taupe", "cocoa", "wine")):
    L, C, H = hex_to_oklch(hex6)
    best, bd = None, 1e9
    for name, (hue, _) in FAMILIES.items():
        if name in exclude:
            continue
        d = min(abs(H - hue), 360 - abs(H - hue))
        if d < bd:
            best, bd = name, d
    return best
