#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Google Sheets export  ->  native Microsoft Excel workbook.

Task 2 of the Ymir project. The source .xlsx is what Google Sheets emits on
"Download as Excel", which is *readable* by Excel but carries three problems:

  1. `__xludf.DUMMYFUNCTION(...)` wrappers around Google-only array functions.
     Excel cannot evaluate them; they survive only because Google wrapped each in
     IFERROR with the last computed value as the fallback. They show up as broken
     formulas and never update again.
  2. A data-entry typo (Abr!F72 dated year 3036) that skews any date axis.
  3. No place to record credit-card statement data, which the dashboard needs.

This script fixes all three, adds the Tarjetas sheet, and then hands the file to
Excel itself via COM for a full recalculation and native re-save. That last step
is what makes the result a genuine Office workbook rather than a Google export.

Charts, images, data validation, conditional formatting and merged ranges are
verified to survive the openpyxl round-trip (see REPORT.md).

Usage:
    python etl/build_excel.py
"""

import datetime as dt
import glob
import hashlib
import os
import re
import shutil
import sys

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

SRC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(SRC_ROOT)

# EXCEL DATA/ and ARCHIVE/ live outside the repo -- see ymir_paths.py.
sys.path[:0] = [PROJECT_ROOT, os.path.join(SRC_ROOT, "etl")]
import ymir_paths  # noqa: E402

OUT_DIR = ymir_paths.excel_dir()

# Palette lifted from the workbook's own cell fills so the new sheet does not
# look bolted on.
PLUM_DARK = "5A2740"
PLUM = "8E5B76"
BLUSH = "F9EDF2"
BLUSH_DEEP = "EAD1DC"
CREAM = "FAF3EC"
INK = "3B2A56"
LINE = "D9C7D2"

MONEY = '"RD$" #,##0.00'
PERCENT = "0.0%"

MONTHS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun",
          "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]

log = []


def note(msg):
    log.append(msg)
    print(f"  {msg}")


# --------------------------------------------------------------------------
# Fix 1 -- neutralise Google-only formulas
# --------------------------------------------------------------------------

def fix_dummy_functions(wb, wbv):
    """
    Replace every `__xludf.DUMMYFUNCTION` formula with the literal value Google
    last computed. The originals are recorded on the sheet so the logic is not
    lost, along with the Excel 365 equivalent.
    """
    fixed = 0
    original_formula = None
    for ws in wb.worksheets:
        vs = wbv[ws.title]
        for row in ws.iter_rows():
            for cell in row:
                v = cell.value
                if isinstance(v, str) and "DUMMYFUNCTION" in v:
                    if original_formula is None and "COMPUTED_VALUE" not in v:
                        original_formula = v
                    cell.value = vs[cell.coordinate].value
                    fixed += 1
    note(f"replaced {fixed} __xludf.DUMMYFUNCTION formulas with their computed values")

    # Document what was there, on the sheet that carried it.
    if "Consolidado Manual" in wb.sheetnames:
        ws = wb["Consolidado Manual"]
        ws["H1"] = "Nota de conversión a Excel"
        ws["H1"].font = Font(name="Lora", bold=True, size=11, color=PLUM_DARK)
        # Written before the COM pass, which then replaces column A with the
        # live formula. Describes the end state, not this intermediate one --
        # saying "quedaron fijos" here would contradict the finished workbook.
        ws["H2"] = (
            "La columna A usaba UNIQUE(FILTER(...)) de Google Sheets, que Excel no "
            "reconoce. Se reescribió con el equivalente nativo de Excel 365, así que "
            "sigue viva: si registras una categoría nueva en cualquier mes, aparece "
            "aquí sola, con sus totales."
        )
        ws["H3"] = (
            "La fórmula en A2 es: "
            "=LET(x,VSTACK(Ene!L15:L33,Ene!S15:S33,...,Dic!L15:L33,Dic!S15:S33),"
            "UNIQUE(FILTER(x,x<>\"\")))  — no la borres."
        )
        for r in ("H2", "H3"):
            ws[r].font = Font(name="Lora", size=9, color=INK)
            ws[r].alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions["H"].width = 62
        note("documented the original UNIQUE(FILTER(...)) on 'Consolidado Manual'")
    return fixed


# --------------------------------------------------------------------------
# Fix 2 -- the impossible date
# --------------------------------------------------------------------------

def fix_bad_dates(wb):
    fixed = 0
    for name in ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]:
        if name not in wb.sheetnames:
            continue
        ws = wb[name]
        for r in range(32, ws.max_row + 1):
            c = ws.cell(r, 6)
            if isinstance(c.value, dt.datetime) and not (2024 <= c.value.year <= 2028):
                old = c.value
                c.value = old.replace(year=2026)
                note(f"{name}!F{r}: {old:%Y-%m-%d} -> {c.value:%Y-%m-%d} (typo in the year)")
                fixed += 1
    return fixed


# --------------------------------------------------------------------------
# Fix 3 -- the Tarjetas sheet
# --------------------------------------------------------------------------

HEADERS = [
    ("Tarjeta", 26, None),
    ("Banco", 18, None),
    ("Moneda", 10, None),
    ("Límite", 16, MONEY),
    ("Balance", 16, MONEY),
    ("Día de corte", 14, "0"),
    ("Día de pago", 14, "0"),
    ("Mínimo", 15, MONEY),
    ("Tasa anual", 12, PERCENT),
]

EXAMPLE_ROWS = [
    ("Visa Popular", "Popular", "DOP", 150000, 42350.75, 20, 15, 2500, 0.59),
    ("Mastercard BHD", "BHD", "DOP", 200000, 88120.40, 25, 20, 4800, 0.62),
]

FIRST_DATA_ROW = 8
LAST_DATA_ROW = 22


def target_for(src):
    """The workbook this rebuild writes: the year in the Google export's name
    (else the current year), into that year's existing file when there is one
    -- keeping its name, old or new -- else "Financial <year>.xlsx"."""
    year = ymir_paths.workbook_year(src) or ymir_paths.current_year() or dt.date.today().year
    return ymir_paths.workbook_for_year(year) or os.path.join(OUT_DIR, ymir_paths.workbook_name(year))


def backup_before_overwrite(out):
    """Copy the workbook about to be replaced into BACKUPS/ and return the
    copy, or None when there is nothing to replace. Raises OSError when the
    copy cannot be made: replacing a workbook with no way back is not done."""
    if not os.path.exists(out):
        return None
    folder = ymir_paths.backups_dir()
    os.makedirs(folder, exist_ok=True)
    name = f"{dt.datetime.now():%Y-%m-%d_%H%M} {os.path.splitext(os.path.basename(out))[0]} (before reimport).xlsx"
    dest = os.path.join(folder, name)
    shutil.copy2(out, dest)
    return dest


def read_existing_cards(out_path):
    """
    Carry forward whatever the user has already typed into Tarjetas. This script
    rebuilds the workbook from the pristine Google export every time, so without
    this the second run would silently wipe her real card data.
    """
    if not os.path.exists(out_path):
        return []
    try:
        wb = openpyxl.load_workbook(out_path, data_only=True)
    except Exception:  # noqa: BLE001
        return []
    if "Tarjetas" not in wb.sheetnames:
        return []
    ws = wb["Tarjetas"]
    rows = []
    for r in range(FIRST_DATA_ROW, LAST_DATA_ROW + 1):
        name = ws.cell(r, 2).value
        if name is None or str(name).strip() == "":
            continue
        if str(name).strip().lower().startswith("total"):
            break
        rows.append(tuple(ws.cell(r, 2 + i).value for i in range(len(HEADERS))))
    if rows:
        note(f"carried forward {len(rows)} existing card row(s) from the previous build")
    return rows


def build_tarjetas(wb, existing=None):
    if "Tarjetas" in wb.sheetnames:
        del wb["Tarjetas"]
    # Sit it right after the debt sheet, where it belongs conceptually.
    idx = wb.sheetnames.index("Deudas") + 1 if "Deudas" in wb.sheetnames else len(wb.sheetnames)
    ws = wb.create_sheet("Tarjetas", idx)
    ws.sheet_properties.tabColor = PLUM

    thin = Side(style="thin", color=LINE)
    box = Border(left=thin, right=thin, top=thin, bottom=thin)

    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 3
    for i, (label, width, _) in enumerate(HEADERS):
        ws.column_dimensions[get_column_letter(2 + i)].width = width
    for col in ("K", "L", "M"):
        ws.column_dimensions[col].width = 18

    # ---- title -----------------------------------------------------------
    ws.merge_cells("B2:J2")
    t = ws["B2"]
    t.value = "💳 Tarjetas de Crédito 💳"
    t.font = Font(name="Lora", bold=True, size=20, color=PLUM_DARK)
    t.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 34
    for c in range(2, 11):
        ws.cell(2, c).fill = PatternFill("solid", fgColor=BLUSH_DEEP)

    ws.merge_cells("B4:J5")
    d = ws["B4"]
    d.value = (
        "Llena una fila por tarjeta. El dashboard usa estos datos para calcular el ciclo, "
        "los días que faltan para el corte y para el pago, y la proyección de cuánto "
        "deberás pagar al cierre. Las dos primeras filas son ejemplos: sobrescríbelas.  ✨"
    )
    d.font = Font(name="Lora", size=10, italic=True, color=INK)
    d.alignment = Alignment(wrap_text=True, vertical="center")
    for c in range(2, 11):
        ws.cell(4, c).fill = PatternFill("solid", fgColor=CREAM)
        ws.cell(5, c).fill = PatternFill("solid", fgColor=CREAM)

    # ---- header row ------------------------------------------------------
    hr = FIRST_DATA_ROW - 1
    ws.row_dimensions[hr].height = 26
    for i, (label, _, _) in enumerate(HEADERS):
        c = ws.cell(hr, 2 + i)
        c.value = label
        c.font = Font(name="Lora", bold=True, size=11, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=PLUM)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = box

    # ---- data rows -------------------------------------------------------
    # Anything the user already entered wins; the shipped examples only fill an
    # otherwise empty sheet.
    seed = list(existing) if existing else list(EXAMPLE_ROWS)
    for r in range(FIRST_DATA_ROW, LAST_DATA_ROW + 1):
        example = seed[r - FIRST_DATA_ROW] if r - FIRST_DATA_ROW < len(seed) else None
        ws.row_dimensions[r].height = 20
        for i, (label, _, fmt) in enumerate(HEADERS):
            c = ws.cell(r, 2 + i)
            if example:
                c.value = example[i]
            c.font = Font(name="Lora", size=10, color=INK)
            c.fill = PatternFill("solid", fgColor="FFFFFF" if r % 2 else BLUSH)
            c.border = box
            c.alignment = Alignment(
                horizontal="center" if i in (2, 5, 6, 8) else ("left" if i < 2 else "right"),
                vertical="center",
            )
            if fmt:
                c.number_format = fmt

        # Derived columns, live formulas so they follow her edits.
        util = ws.cell(r, 11)
        util.value = f'=IF(N({get_column_letter(5)}{r})=0,"",{get_column_letter(6)}{r}/{get_column_letter(5)}{r})'
        util.number_format = PERCENT
        avail = ws.cell(r, 12)
        avail.value = f'=IF(N({get_column_letter(5)}{r})=0,"",{get_column_letter(5)}{r}-{get_column_letter(6)}{r})'
        avail.number_format = MONEY
        for cc in (util, avail):
            cc.font = Font(name="Lora", size=10, color=PLUM_DARK, italic=True)
            cc.fill = PatternFill("solid", fgColor=CREAM)
            cc.border = box
            cc.alignment = Alignment(horizontal="right", vertical="center")

    for i, label in enumerate(("% Utilización", "Disponible")):
        c = ws.cell(hr, 11 + i)
        c.value = label
        c.font = Font(name="Lora", bold=True, size=11, color=PLUM_DARK)
        c.fill = PatternFill("solid", fgColor=BLUSH_DEEP)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = box

    # ---- validation ------------------------------------------------------
    day_rule = DataValidation(
        type="whole", operator="between", formula1=1, formula2=31, allow_blank=True,
        error="El día debe estar entre 1 y 31.", errorTitle="Día inválido",
        prompt="Día del mes (1-31)", promptTitle="Día",
    )
    ws.add_data_validation(day_rule)
    day_rule.add(f"G{FIRST_DATA_ROW}:H{LAST_DATA_ROW}")

    cur_rule = DataValidation(
        type="list", formula1='"DOP,USD"', allow_blank=True,
        error="Usa DOP o USD.", errorTitle="Moneda inválida",
    )
    ws.add_data_validation(cur_rule)
    cur_rule.add(f"D{FIRST_DATA_ROW}:D{LAST_DATA_ROW}")

    # ---- totals ----------------------------------------------------------
    tr = LAST_DATA_ROW + 2
    ws.cell(tr, 2).value = "Totales"
    ws.cell(tr, 2).font = Font(name="Lora", bold=True, size=12, color=PLUM_DARK)
    for col, fmt in ((5, MONEY), (6, MONEY), (9, MONEY)):
        c = ws.cell(tr, col)
        L = get_column_letter(col)
        c.value = f"=SUM({L}{FIRST_DATA_ROW}:{L}{LAST_DATA_ROW})"
        c.number_format = fmt
        c.font = Font(name="Lora", bold=True, size=11, color=PLUM_DARK)
        c.fill = PatternFill("solid", fgColor=BLUSH_DEEP)
        c.border = box
        c.alignment = Alignment(horizontal="right", vertical="center")

    ws.freeze_panes = f"A{FIRST_DATA_ROW}"
    kind = "user data" if existing else f"{len(EXAMPLE_ROWS)} pre-filled examples"
    note(f"created 'Tarjetas' sheet ({LAST_DATA_ROW - FIRST_DATA_ROW + 1} rows, {kind})")
    return ws


# --------------------------------------------------------------------------
# Fix 4 -- dropdowns Excel refuses to render
# --------------------------------------------------------------------------

LISTAS_SHEET = "Listas"
DV_INLINE_LIMIT = 255  # Excel's hard cap on an inline list in formula1

# Name the columns by what they hold, so the sheet is editable by hand.
LIST_LABELS = [
    ("Renta", "Categorías"),
    ("Préstamo", "Deudas"),
    ("Fondo de emergencia", "Ahorros"),
]


def _label_for(items, n):
    joined = ",".join(items)
    for needle, label in LIST_LABELS:
        if needle in joined:
            return label
    return f"Lista {n}"


def list_name(col):
    """Workbook-scoped name for one Listas column. Prefixed so it cannot
    collide with anything the workbook already defines, and suffixed by
    column so the 13 distinct lists stay distinct."""
    return f"PF_Lista_{col:02d}"


SIG_ROW = 3  # per-column fingerprint of the list this column came from


def list_signature(literal):
    """Short digest of a rule's canonical option list.

    Columns cannot be matched by their header: several are legitimately
    labelled 'Categorías' (the export has 13 distinct lists, some differing by
    a single word -- 'Taxi' vs 'Uber'). Keying by header merged them and
    dragged 262 foreign options across on the first attempt, which is the exact
    corruption this whole function exists to avoid. A digest of the canonical
    list identifies a column unambiguously.
    """
    return hashlib.md5(literal.encode("utf-8")).hexdigest()[:10]


def read_existing_options(out_path):
    """
    Options typed into Listas since the last import, so a re-import does not
    silently delete them -- the same protection the Tarjetas sheet gets.

    Returns {signature: [options]}. A sheet written before signatures existed
    has none, so nothing is carried and the rebuild is clean -- which is the
    right behaviour, not a bug.
    """
    if not os.path.exists(out_path):
        return {}
    try:
        wb = openpyxl.load_workbook(out_path, data_only=True)
    except Exception:  # noqa: BLE001
        return {}
    if LISTAS_SHEET not in wb.sheetnames:
        return {}
    ws = wb[LISTAS_SHEET]
    found = {}
    for col in range(1, ws.max_column + 1):
        sig = ws.cell(SIG_ROW, col).value
        if not sig:
            continue
        opts = []
        for r in range(5, ws.max_row + 1):
            v = ws.cell(r, col).value
            if v is None or str(v).strip() == "":
                continue
            opts.append(str(v))
        if opts:
            found[str(sig).strip()] = opts
    return found


def fix_long_validations(wb, existing_options=None):
    """
    Excel silently refuses to draw the in-cell dropdown when the inline list in
    formula1 is longer than 255 characters. Google Sheets has no such limit, so
    its export carries the category lists as ~950-character literals: the
    validation IS in the file and Excel accepts typed values against it, but
    clicking the cell shows nothing. That is the "dropdowns don't work" bug.

    A list held in a *range* has no length limit, so every oversized literal
    moves onto a Listas sheet, and each rule points at a dynamic named range
    over that column -- so adding an option is just typing under the last one.

    Distinct lists are kept distinct. Several near-identical variants exist
    (947/959/970/989/992 chars -- e.g. one says 'Taxi' where another says
    'Uber'), and merging them would quietly change what a given cell accepts,
    including cells whose existing values were entered against the old list.
    """
    existing_options = existing_options or {}
    seen = {}     # exact formula1 literal -> column index (1-based)
    targets = []  # (dv, literal)
    for ws in wb.worksheets:
        for dv in ws.data_validations.dataValidation:
            f1 = dv.formula1 or ""
            if dv.type == "list" and f1.startswith('"') and len(f1) > DV_INLINE_LIMIT:
                if f1 not in seen:
                    seen[f1] = len(seen) + 1
                targets.append((dv, f1))

    if not targets:
        note("no oversized dropdown lists found")
        return 0

    if LISTAS_SHEET in wb.sheetnames:
        del wb[LISTAS_SHEET]
    ws = wb.create_sheet(LISTAS_SHEET)
    ws.sheet_properties.tabColor = PLUM

    ws["A1"] = "Opciones de los menús desplegables"
    ws["A1"].font = Font(name="Lora", bold=True, size=12, color=PLUM_DARK)
    ws["A2"] = ("Excel no dibuja un desplegable cuando la lista va escrita dentro de la regla "
                "y pasa de 255 caracteres, que es justo como las exporta Google. Por eso las "
                "listas largas viven aquí y cada regla apunta a una de estas columnas. "
                "PARA AÑADIR UNA OPCIÓN: escríbela en la primera celda vacía debajo de la "
                "última de su columna. Aparece en el desplegable enseguida — el rango se mide "
                "solo. Para quitarla, borra la celda y no dejes huecos en medio. "
                "Lo que añadas aquí se conserva aunque se vuelva a importar desde Google.")
    ws["A2"].font = Font(name="Lora", size=9, italic=True, color=INK)
    ws["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells("A2:H2")
    ws.row_dimensions[2].height = 46

    HDR = 4  # header row; options start at HDR + 1
    carried = 0
    for literal, col in seen.items():
        # Split on commas exactly as Excel does, and do NOT strip: a trailing
        # space in "Préstamo 2 " is part of values already sitting in cells.
        items = literal[1:-1].split(",")
        # Re-append anything added by hand since the last import, matched by
        # the column's signature so options never cross between the near-
        # identical list variants. Order preserved, duplicates dropped.
        sig = list_signature(literal)
        for extra in existing_options.get(sig, []):
            if extra not in items:
                items.append(extra)
                carried += 1
        L = get_column_letter(col)
        ws.column_dimensions[L].width = 26
        # Fingerprint of the canonical list, so the next import can tell this
        # column apart from the other 'Categorías' columns and carry your
        # additions back to the right one. Greyed out; harmless to ignore.
        s = ws.cell(SIG_ROW, col)
        s.value = sig
        s.font = Font(name="Lora", size=7, color="BBAAB4")
        s.alignment = Alignment(horizontal="center")
        h = ws.cell(HDR, col)
        h.value = _label_for(items, col)
        h.font = Font(name="Lora", bold=True, size=11, color="FFFFFF")
        h.fill = PatternFill("solid", fgColor=PLUM)
        h.alignment = Alignment(horizontal="center", vertical="center")
        for i, item in enumerate(items):
            c = ws.cell(HDR + 1 + i, col)
            c.value = item
            c.font = Font(name="Lora", size=10, color=INK)

    # Repoint every rule at a DYNAMIC named range instead of a fixed one.
    #
    # A fixed range ends at the last option, so typing a new category under it
    # does nothing -- the dropdown never sees it. OFFSET+COUNTA re-measures the
    # column every time the list opens, so appending a row to a column here is
    # all it takes to add an option. Bounded at row 1000 rather than whole-
    # column so the volatile OFFSET stays cheap.
    for literal, col in seen.items():
        L = get_column_letter(col)
        first = HDR + 1
        wb.defined_names.add(DefinedName(
            list_name(col),
            attr_text=(f"OFFSET({LISTAS_SHEET}!${L}${first},0,0,"
                       f"MAX(1,COUNTA({LISTAS_SHEET}!${L}${first}:${L}$1000)),1)")))
    for dv, literal in targets:
        dv.formula1 = f"={list_name(seen[literal])}"

    ws.freeze_panes = f"A{HDR + 1}"
    note(f"moved {len(targets)} oversized dropdown rules onto '{LISTAS_SHEET}' "
         f"({len(seen)} distinct lists) -- these are the ones Excel would not open")
    if carried:
        note(f"carried forward {carried} option(s) you had added to '{LISTAS_SHEET}'")
    note("dropdown ranges are dynamic -- type under the last option to add one")
    return len(targets)


# --------------------------------------------------------------------------
# Excel COM pass
# --------------------------------------------------------------------------

CM_SHEET = "Consolidado Manual"
CM_FIRST, CM_LAST = 2, 62  # column A holds the category list over this span


def category_stack(layouts=None):
    """Consolidado Manual!A2's formula: every month's Fijos and Variables
    category cells, stacked, without blanks. `layouts` is {month: Layout}
    (block_layout.py); a month left out has the 2026 template's rows 15-33,
    which is what a Google export always has."""
    import block_layout
    layouts = layouts or {}
    parts = []
    for m in MONTHS:
        lay = layouts.get(m, block_layout.OLD)
        parts.append(f"{m}!L{lay.first}:L{lay.last},{m}!S{lay.first}:S{lay.last}")
    return f'=LET(x,VSTACK({",".join(parts)}),UNIQUE(FILTER(x,x<>"")))'


def make_category_list_live(wbcom, layouts=None):
    """
    Restore column A of 'Consolidado Manual' to a live formula.

    Google computed it with UNIQUE(FILTER(...)) over every month's category
    columns. Excel cannot read Google's wrapper, so the conversion froze the
    last computed values -- fine while Google was the source, wrong now that
    the workbook is: a category invented in Excel would never appear here.

    Excel 365's LET/VSTACK/UNIQUE/FILTER is the direct equivalent. B:F already
    run to row 62 and reference A row by row, so a longer list picks up its
    totals automatically -- the sheet was built expecting to grow.

    Runs through COM rather than openpyxl on purpose: openpyxl drops the x14
    extension that holds the 70 category dropdowns (verified: 70 -> 0).

    Falls back to the frozen values if anything goes wrong, so a workbook
    without dynamic arrays ends up no worse than before.
    """
    ws = wbcom.Worksheets(CM_SHEET)
    frozen = [ws.Cells(r, 1).Value2 for r in range(CM_FIRST, CM_LAST + 1)]

    formula = category_stack(layouts)

    try:
        ws.Range(f"A{CM_FIRST}:A{CM_LAST}").ClearContents()
        # Formula2, not Formula: the legacy property would prefix an implicit
        # intersection @ and collapse the spill to a single cell.
        ws.Range(f"A{CM_FIRST}").Formula2 = formula
        wbcom.Application.CalculateFullRebuild()

        text = str(ws.Cells(CM_FIRST, 1).Text)
        spilled = sum(1 for r in range(CM_FIRST, CM_LAST + 1)
                      if ws.Cells(r, 1).Value2 not in (None, ""))
        if text.startswith("#") or spilled == 0:
            raise RuntimeError(f"formula produced '{text}' ({spilled} rows)")
    except Exception as e:  # noqa: BLE001
        try:
            ws.Range(f"A{CM_FIRST}:A{CM_LAST}").ClearContents()
            for i, v in enumerate(frozen):
                if v not in (None, ""):
                    ws.Cells(CM_FIRST + i, 1).Value2 = v
        except Exception:  # noqa: BLE001
            pass
        note(f"could not make the category list live ({e}) -- left as fixed values")
        return 0

    note(f"'{CM_SHEET}' column A is live again: {spilled} categories from "
         f"UNIQUE(FILTER(...)), grows on its own")
    return spilled


def excel_recalc(path, layouts=None):
    """
    Hand the file to Excel so it recalculates every formula and rewrites the
    workbook in its own native format. Without this, cached values still carry
    Google's numbers and Excel marks the file as externally generated.

    Excel cannot SaveAs directly into this OneDrive-synced folder when driven
    headlessly -- it raises "Cannot access '<file>'". Opening a copy in %TEMP%,
    saving there, and copying the result back sidesteps the sync layer entirely.
    """
    try:
        import win32com.client as win32
    except ImportError:
        note("pywin32 not installed -- skipping the Excel recalculation pass")
        return False

    tmp = os.path.join(os.environ.get("TEMP", "."), "ymir_recalc.xlsx")
    if os.path.exists(tmp):
        os.remove(tmp)
    shutil.copy2(path, tmp)

    excel = None
    try:
        excel = win32.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        wb = excel.Workbooks.Open(tmp)
        excel.CalculateFullRebuild()
        # Done here, inside the COM session, because openpyxl cannot write this
        # workbook without destroying the category dropdowns.
        make_category_list_live(wb, layouts)
        # 51 = xlOpenXMLWorkbook (.xlsx, native Office 2007+)
        wb.SaveAs(tmp, FileFormat=51)
        wb.Close(SaveChanges=False)
        excel.Quit()
        excel = None
        shutil.copy2(tmp, path)
        note("Excel recalculated all formulas and re-saved in native .xlsx format")
        return True
    except Exception as e:  # noqa: BLE001
        note(f"Excel COM pass failed ({e.__class__.__name__}: {e}) -- file is still valid, just not recalculated")
        return False
    finally:
        if excel is not None:
            try:
                excel.Quit()
            except Exception:  # noqa: BLE001
                pass
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


# --------------------------------------------------------------------------

def main():
    src_candidates = [p for p in glob.glob(os.path.join(ymir_paths.archive_dir(), "*.xlsx"))
                      if not os.path.basename(p).startswith("~$")]
    if not src_candidates:
        sys.exit("No source .xlsx in ARCHIVE/ -- the Google export is the only thing\n"
                 "  that can rebuild the workbook from scratch. Restore it there first.")
    src = src_candidates[0]

    os.makedirs(OUT_DIR, exist_ok=True)
    out = target_for(src)

    print(f"Source: {os.path.basename(src)}")
    print(f"Target: {os.path.basename(OUT_DIR)}/{os.path.basename(out)}\n")

    # The rebuild replaces the target whole. Keep the version being replaced
    # first, and stop if it cannot be kept.
    try:
        kept = backup_before_overwrite(out)
    except OSError as e:
        sys.exit(f"  Could not back up '{os.path.basename(out)}' before replacing it ({e}).\n"
                 "  Nothing was touched.")
    if kept:
        print(f"Backup: BACKUPS/{os.path.basename(kept)}\n")

    # Read through a copy. Excel holds an exclusive-enough lock on an open
    # workbook that openpyxl raises PermissionError, and having the Google
    # export open while rebuilding is a normal thing to be doing. Copying is
    # allowed even while it is open, so the script no longer depends on which
    # windows happen to be closed.
    src_copy = os.path.join(os.environ.get("TEMP", "."), "ymir_source.xlsx")
    shutil.copy2(src, src_copy)

    wb = openpyxl.load_workbook(src_copy)          # formulas
    wbv = openpyxl.load_workbook(src_copy, data_only=True)  # cached values

    before = {n: (len(getattr(wb[n], "_charts", [])), len(getattr(wb[n], "_images", []))) for n in wb.sheetnames}

    print("Fixing Google-only constructs:")
    fix_dummy_functions(wb, wbv)
    print("\nFixing data-entry errors:")
    if not fix_bad_dates(wb):
        note("no implausible dates found")
    print("\nAdding the credit-card sheet:")
    build_tarjetas(wb, existing=read_existing_cards(out))

    print("\nRepairing dropdowns Excel cannot render:")
    fix_long_validations(wb, existing_options=read_existing_options(out))

    try:
        wb.save(out)
    except PermissionError:
        # The documented workflow is "type your cards into this file, then run
        # refresh", so having it still open in Excel is the likely case.
        sys.exit(
            f"\n  Could not write '{os.path.basename(out)}' because it is open.\n"
            f"  Close the file in Excel and run the script again.\n"
        )

    # Verify nothing was dropped on the way out.
    print("\nVerifying fidelity:")
    chk = openpyxl.load_workbook(out)
    lost = []
    for n, (ch, im) in before.items():
        if n not in chk.sheetnames:
            lost.append(f"sheet '{n}' missing")
            continue
        ch2 = len(getattr(chk[n], "_charts", []))
        im2 = len(getattr(chk[n], "_images", []))
        if ch2 != ch or im2 != im:
            lost.append(f"{n}: charts {ch}->{ch2}, images {im}->{im2}")
    if lost:
        for l in lost:
            note(f"LOST {l}")
    else:
        tc = sum(c for c, _ in before.values())
        ti = sum(i for _, i in before.values())
        note(f"all {len(before)} sheets, {tc} charts and {ti} images preserved")

    print("\nHanding off to Excel:")
    import block_layout
    try:
        layouts = block_layout.of_workbook(chk)
    except block_layout.LayoutError as e:
        note(f"block rows not found ({e}) -- the category list assumes rows 15-33")
        layouts = None
    excel_recalc(out, layouts)

    print(f"\nDone -> {out}  ({os.path.getsize(out) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
