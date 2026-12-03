# -*- coding: utf-8 -*-
"""
Text from the outside world, made safe to show (YMIR.md, rule 3).

An email, a subject line or a calendar invitation is written by whoever sent
it. Invisible characters (zero-width spaces, direction overrides, private-use
codepoints) can hide words from a person while a program still reads them,
which is a classic way to smuggle instructions. So before Joy
shows or reads any of it, they are removed and counted.
"""

import re
import unicodedata

# Format characters (zero-width, bidi controls), private use, surrogates,
# and controls other than a line break or a tab.
HIDDEN = {"Cf", "Co", "Cs", "Cc"}


def clean(text, limit=None):
    """(text, hidden): the text without hidden characters and with runs of
    spaces folded, and how many characters were removed. With a limit, a
    longer text is cut and says how much was left out."""
    out, hidden = [], 0
    for ch in str(text or ""):
        if ch in "\n\t":
            out.append(ch)
        elif unicodedata.category(ch) in HIDDEN:
            hidden += 1
        else:
            out.append(ch)
    s = re.sub(r"[ \t ]+", " ", "".join(out))
    s = re.sub(r" *\n *", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    if limit and len(s) > limit:
        s = s[:limit] + f" ... [{len(s) - limit} more characters]"
    return s, hidden
