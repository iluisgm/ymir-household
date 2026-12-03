# -*- coding: utf-8 -*-
"""
The credit-card redesign of a Financial workbook (2027 on): who paid each
ledger entry, a Tarjetas sheet that shows how each card is used, and a card
block at the top of every month.

    python3 SRC/etl/redesign_cards.py 2027                 # that year's workbook, in place (backed up first)
    python3 SRC/etl/redesign_cards.py 2027 --steps ledger  # only some steps: ledger, tarjetas, months
    python3 SRC/etl/redesign_cards.py --file X.xlsx [--out Y.xlsx]
    python3 SRC/etl/redesign_cards.py check X.xlsx         # read-only checks of a redesigned file

What it does, each step safe to run again (a step already done is redone
only where it owns the cells, and nothing typed into an input is replaced):

  ledger    a TARJETA column in every month's ledger (K, the gutter beside
            REF. BOT, widened), with a dropdown fed by PF_Tarjetas: the card
            list in Categorias (column TARJETAS), one label per card plus
            "Efectivo/Transferencia". Erwin fills it for every charge.

  tarjetas  the Tarjetas sheet as one table (header row 22, lines 23-36,
            totals 38 RD$ and 39 US$): per card and currency its bank, last
            four, owner, limit, today's balance, available, % de uso, cut and
            due days, next due date, the latest statement (cut, due date,
            balance, minimum, payment to avoid interest, rate), the charges
            since the cut (SUMIFS on every month's TARJETA column), payments
            since the cut and the Abono a Deudas category that pays it. Two
            charts in rows 7-19: % de uso per card (bars) and the peso
            balances (doughnut, the dashboard's pastel colours), fed by hidden
            AGGREGATE helpers (AB:AG) and sheet names (PF_Uso*, PF_Balance*).
            The first run replaces the old table (anything typed below it is
            moved to row 43 on); a later run redoes only formulas, helpers,
            names, charts and look, and never an input.
  months    a card block at AJ1:AM11 of every month (spent this month by
            card, paid through the card's Abono a Deudas category, available
            today) and a doughnut of the month's spending per card in AO1:AR11.

The card list is built from what is known, never invented: the old
Tarjetas sheet's lines, Erwin's card map (DIVISIONS/erwin/cards.json: bank,
last four, whose) and Joy's statements (DIVISIONS/joy/statements/*.json).
A statement is tied to an old line the way reconcile.py does it: same bank
and currency, then the same cut day and limit, as far as needed to leave
one.

Windows only, like new_year.py: Excel itself makes the edits, in a new
instance of its own (DispatchEx), hidden, killed if it stops answering, and
quit in a finally block. The workbook is only read with openpyxl.
"""

import argparse
import datetime as dt
import glob
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [REPO, HERE]
import ymir_paths  # noqa: E402
from build_data import MONTHS, key, norm, num, read_copy  # noqa: E402

# ------------------------------------------------------------------ layout

LEDGER_CARD_COL = "K"            # the gutter beside J (REF. BOT), widened
LEDGER_HEADER_ROW = 31
LEDGER_FIRST, LEDGER_LAST = 32, 270
LEDGER_CARD_HEADER = "TARJETA"
LEDGER_CARD_WIDTH = 18           # characters; K was 2.66

LIST_SHEET = "Categorias"
LIST_HEADER = "TARJETAS"         # row 1 of its column, like GASTOS / DEUDAS / AHORROS
LIST_COL = "J"
LIST_NAME = "PF_Tarjetas"
LIST_FORMULA = f"=OFFSET({LIST_SHEET}!${LIST_COL}$2,0,0,MAX(1,COUNTA({LIST_SHEET}!${LIST_COL}$2:${LIST_COL}$1000)),1)"
LIST_HOWTO = ("  TARJETAS -> la columna Tarjeta del libro de cada mes, la hoja Tarjetas y el bloque "
              "de tarjetas de cada mes.")
CASH_LABEL = "Efectivo/Transferencia"
NO_STATEMENT = "Sin estado de cuenta aún"

# The new Tarjetas sheet: one row per card and currency. The header row is
# found by its labels, never by its number; these are where the script puts
# them. Inputs are typed (by Erwin, from a statement, or by hand); the rest
# are formulas.
TABLE_HEADER_ROW = 22
TABLE_FIRST, TABLE_LAST = 23, 36
TOTAL_ROWS = {"DOP": 38, "USD": 39}
COLUMNS = (  # (column, header, JSON field, input?)
    ("B", "Tarjeta", "label", True),
    ("C", "Nombre", "name", True),
    ("D", "Banco", "bank", True),
    ("E", "Últimos 4", "last4", True),
    ("F", "Titular", "owner", True),
    ("G", "Moneda", "currency", True),
    ("H", "Límite", "limit", True),
    ("I", "Balance actual", "balance", False),
    ("J", "Disponible", "available", False),
    ("K", "% de uso", "utilization", False),
    ("L", "Día de corte", "cutDay", True),
    ("M", "Día de pago", "dueDay", True),
    ("N", "Próximo pago", "nextDue", False),
    ("O", "Días para pagar", "daysToDue", False),
    ("Q", "Corte del estado", "statementCut", True),
    ("R", "Fecha límite de pago", "statementDue", True),
    ("S", "Balance del estado", "statementBalance", True),
    ("T", "Pago mínimo", "minimum", True),
    ("U", "Pago para no generar intereses", "noInterestPayment", True),
    ("V", "Tasa anual", "apr", True),
    ("W", "Cargos desde el corte", "chargesSinceCut", False),
    ("X", "Pagos desde el corte", "paymentsSinceCut", True),
    ("Y", "Categoría de pago", "paymentCategory", True),
    ("Z", "Notas", "note", True),
)
COL = {field: col for col, _, field, _ in COLUMNS}
INPUT_FIELDS = tuple(field for _, _, field, inp in COLUMNS if inp)
LAST4_HEADER = "Últimos 4"
MONEY_FIELDS = ("limit", "balance", "available", "statementBalance", "minimum", "noInterestPayment",
                "chargesSinceCut", "paymentsSinceCut")
DATE_FIELDS = ("nextDue", "statementCut", "statementDue")
TABLE_GROUPS = (("B", "O", "La tarjeta y su uso hoy"), ("Q", "V", "Último estado de cuenta"),
                ("W", "Z", "Desde el corte"))
TITLE_CELL, INTRO_CELL = "B2", "B4"
INTRO = ("Una fila por tarjeta y moneda. Escribe solo en las columnas blancas: los datos de la tarjeta y los "
         "del último estado de cuenta. El balance de hoy, lo disponible, el % de uso y el próximo pago se "
         "calculan solos: balance del estado + cargos del libro (columna TARJETA) desde el corte − pagos "
         "desde el corte. Una celda vacía es un dato que no tenemos todavía, nunca un cero.  ✨")
SCRATCH_ROW = 42                 # where cells found below the old table are moved
SCRATCH_LABEL = "Cuentas sueltas que estaban en la hoja de 2026 (movidas aquí tal cual):"

# Chart helpers, hidden, one row per table line. AGGREGATE lists the rows
# that have a value, in the table's order; OFFSET names size each series to
# that list. No FILTER: a spilled cell looks like a typed input to the gates.
HELPERS = {  # column: (header, formula with {r})
    "AB": ("Fila (uso)", '=IFERROR(AGGREGATE(15,6,ROW($K$23:$K$36)/ISNUMBER($K$23:$K$36),ROWS(AB$23:AB{r})),"")'),
    "AC": ("Tarjeta (uso)", '=IF(AB{r}="","",INDEX($B$1:$B$36,AB{r})&IF(INDEX($G$1:$G$36,AB{r})="USD"," (US$)",""))'),
    "AD": ("% de uso", '=IF(AB{r}="","",INDEX($K$1:$K$36,AB{r}))'),
    "AE": ("Fila (balance RD$)", '=IFERROR(AGGREGATE(15,6,ROW($I$23:$I$36)/(ISNUMBER($I$23:$I$36)*($G$23:$G$36="DOP")),'
                                  'ROWS(AE$23:AE{r})),"")'),
    "AF": ("Tarjeta (balance RD$)", '=IF(AE{r}="","",INDEX($B$1:$B$36,AE{r}))'),
    "AG": ("Balance RD$", '=IF(AE{r}="","",INDEX($I$1:$I$36,AE{r}))'),
}
HELPER_NOTE = "Columnas de ayuda de los gráficos (ocultas). No escribas aquí."
CHART_NAMES = {  # sheet-scoped name: (values column, count column)
    "PF_UsoTarjetas": ("AD", "AB"), "PF_UsoNombres": ("AC", "AB"),
    "PF_BalanceTarjetas": ("AG", "AE"), "PF_BalanceNombres": ("AF", "AE"),
}
CHART_USE, CHART_BALANCE, CHART_MONTH = "PF Tarjetas uso", "PF Tarjetas balance", "PF Tarjetas del mes"
CHART_BAND = (7, 19)
# The dashboard's pastel skin (HTML/template.html: --a1..--a4, --rose), then
# two softer tones for a sixth and seventh slice.
PASTEL = ("C3CBEB", "F6D2B4", "C6D6C0", "D3C4E3", "EFC3CD", "E8DDD3", "B9D3D6")
PASTEL_INK = "4F63A0"

# The sheet's own look (restyle_workbook.py, "Tarjetas": plum).
LOOK = {"head_fill": "F2D2E3", "head_ink": "734660", "border": "E9DFD6", "ink": "7C6293",
        "calc_fill": "F8F6F5", "calc_ink": "925A7A", "paper": "FBF8F4", "input_fill": "FFFFFF",
        "font": "Libre Franklin", "title_font": "Playfair Display"}
WIDTHS = {"A": 3, "B": 20, "C": 14, "D": 9, "E": 9, "F": 9, "G": 8, "H": 13, "I": 13, "J": 13, "K": 8,
          "L": 7, "M": 7, "N": 11, "O": 8, "P": 2, "Q": 11, "R": 11, "S": 13, "T": 12, "U": 14, "V": 8,
          "W": 13, "X": 13, "Y": 18, "Z": 60, "AA": 3}

# The card block at the top of every month: AJ1, rows 1-11, beside the
# charts in K..AI, and a doughnut of the month's spending per card to its right.
BLOCK = {"title_row": 1, "head_row": 2, "first": 4, "last": 10, "total": 11,
         "cols": ("AJ", "AK", "AL", "AM"), "chart": ("AO", "AR")}
BLOCK_HEADERS = ("Tarjeta", "Gastado en el mes", "Pagado en el mes", "Disponible hoy")
BLOCK_TITLE = "💳 Tarjetas este mes"
BLOCK_NOTES = {
    "AK": "Suma de los montos de este mes por la columna TARJETA del libro (K). Una fila sin tarjeta no "
          "cuenta aquí.",
    "AL": "Lo abonado este mes en Abono a Deudas con la categoría de pago de cada tarjeta (hoja Tarjetas, "
          "columna Categoría de pago). Vacío mientras esa categoría no esté elegida.",
    "AM": "Lo disponible hoy en pesos según la hoja Tarjetas. Vacío si no se conoce el balance de la tarjeta.",
}
DEBT_ROWS = (27, 33)             # Abono a Deudas: Z category, AD actual


def card_label(bank, name, last4):
    """The label a card goes by in the ledger and the dropdown: bank and last
    four when they are known ("Qik ···2222"), else bank and name. No emoji:
    SUMIFS compares bytes, and a label is never retyped."""
    bank, name = norm(bank), norm(name)
    if last4:
        return f"{bank} ···{last4}"
    return f"{bank} {name}".strip()


# ------------------------------------------------------------------ readers


def ledger_has_card_column(ws):
    """True when a month sheet (openpyxl) carries the TARJETA column."""
    return norm(ws[f"{LEDGER_CARD_COL}{LEDGER_HEADER_ROW}"].value).upper() == LEDGER_CARD_HEADER


def card_list_column(ws):
    """The column letter of Categorias' TARJETAS list, or None."""
    from openpyxl.utils import get_column_letter
    for cell in next(ws.iter_rows(min_row=1, max_row=1, min_col=1, max_col=30), ()):
        if norm(cell.value).upper() == LIST_HEADER:
            return get_column_letter(cell.column)
    return None


def card_list(wb):
    """[(cell, label)] of the PF_Tarjetas list, in order; [] when the
    workbook has none (2026)."""
    if LIST_SHEET not in wb.sheetnames:
        return []
    ws = wb[LIST_SHEET]
    col = card_list_column(ws)
    if not col:
        return []
    from openpyxl.utils import column_index_from_string
    c = column_index_from_string(col)
    out = []
    for (cell,) in ws.iter_rows(min_row=2, max_row=1000, min_col=c, max_col=c):
        if cell.value in (None, ""):
            break
        out.append((f"{col}{cell.row}", cell.value))
    return out


def _last4(v):
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f"{int(v):04d}"
    return norm(v) or None


def find_table(ws):
    """(header row, {header key: column index}) of the new Tarjetas table,
    found by its 'Últimos 4' header; None for the old layout."""
    for row in ws.iter_rows(min_row=1, max_row=60, min_col=1, max_col=30):
        for c in row:
            if c.value is not None and key(c.value) == key(LAST4_HEADER):
                r = c.row
                heads = {}
                for cell in next(ws.iter_rows(min_row=r, max_row=r, min_col=1, max_col=40), ()):
                    if cell.value not in (None, ""):
                        heads[key(cell.value)] = cell.column
                return r, heads
    return None


def read_lines(ws):
    """The new Tarjetas table as [{"row", field: value}] for every line with
    a label, values as the workbook holds them (cached results for the
    formulas when read with data_only). [] for the old layout."""
    found = find_table(ws)
    if not found:
        return []
    hr, heads = found
    cols = {field: heads.get(key(header)) for _, header, field, _ in COLUMNS}
    out = []
    for r in range(hr + 1, hr + 1 + (TABLE_LAST - TABLE_FIRST + 1)):
        label = ws.cell(r, cols["label"]).value if cols["label"] else None
        if key(label).startswith("total"):
            break
        if label in (None, ""):
            continue
        line = {"row": r}
        for field, c in cols.items():
            line[field] = ws.cell(r, c).value if c else None
        line["last4"] = _last4(line["last4"])
        out.append(line)
    return out


def card_labels(wb):
    """{(bank, last4): label} from the new Tarjetas table; {} without it."""
    if "Tarjetas" not in wb.sheetnames:
        return {}
    return {(norm(ln["bank"]), ln["last4"]): ln["label"] for ln in read_lines(wb["Tarjetas"])
            if ln["last4"] and ln["bank"]}


def read_old_lines(ws):
    """The old Tarjetas sheet (header 'Tarjeta' in row 7, one line per card
    and currency): [{"row", "name", "bank", "currency", "limit", "balance",
    "cut", "due", "minimum", "rate"}]. Values as typed."""
    header = None
    for r in range(1, 21):
        for c in range(1, 21):
            if key(ws.cell(r, c).value) == "tarjeta":
                header = (r, c)
                break
        if header:
            break
    if not header:
        return []
    hr, c0 = header
    cols = {key(ws.cell(hr, c).value): c for c in range(c0, c0 + 15) if ws.cell(hr, c).value}

    def col(*names):
        for n in names:
            for k, c in cols.items():
                if k.startswith(n):
                    return c
        return None

    cmap = {"name": c0, "bank": col("banco"), "currency": col("moneda"), "limit": col("límite", "limite"),
            "balance": col("balance"), "cut": col("día de corte", "dia de corte"),
            "due": col("día de pago", "dia de pago"), "minimum": col("mínimo", "minimo"),
            "rate": col("tasa")}
    out = []
    for r in range(hr + 1, hr + 30):
        name = norm(ws.cell(r, c0).value)
        if key(name).startswith("total"):
            break
        if not name:
            continue
        line = {"row": r}
        for f, c in cmap.items():
            v = ws.cell(r, c).value if c else None
            line[f] = norm(v) if f in ("name", "bank", "currency") else v
        out.append(line)
    return out


def load_statements(folder=None):
    """{(bank, last4): newest statement} from Joy's statements folder."""
    folder = folder or os.path.join(ymir_paths.division_dir("joy"), "statements")
    newest = {}
    for path in glob.glob(os.path.join(folder, "*.json")):
        try:
            with open(path, encoding="utf-8") as fh:
                st = json.load(fh)
        except (OSError, ValueError):
            continue
        if not (isinstance(st, dict) and st.get("bank") and st.get("card") and st.get("cut")):
            continue
        k = (st["bank"], st["card"])
        if k not in newest or st["cut"] > newest[k]["cut"]:
            newest[k] = st
    return newest


def load_card_map(path=None):
    path = path or os.path.join(ymir_paths.division_dir("erwin"), "cards.json")
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh).get("cards", [])
    except (OSError, ValueError):
        return []


def match_line(lines, bank, currency, cut_day, limit):
    """The one old line for a statement's currency: same bank and currency,
    then the same cut day, then the same limit, as far as needed to leave
    one (reconcile.tarjetas_row). None when none or several are left."""
    found = [ln for ln in lines if ln["bank"] == bank and ln["currency"] == currency]
    for test in (lambda ln: num(ln["cut"]) == cut_day, lambda ln: num(ln["limit"]) == limit):
        if len(found) > 1:
            found = [ln for ln in found if test(ln)]
    return found[0] if len(found) == 1 else None


def _money(currency, v):
    return f"{'US$' if currency == 'USD' else 'RD$'}{v:,.2f}"


def plan_cards(old_lines, card_map, statements):
    """The cards of the new Tarjetas sheet, in order, each with its lines
    (DOP first). Pure: nothing is read or written.

    Returns [{"label", "name", "bank", "last4", "owner", "cycle", "lines":
    [{"currency", "limit", "cutDay", "dueDay", "rate", "statement": {...} or
    None, "note"}]}]."""
    # Which old card each statement belongs to, by its DOP line (or its only line).
    linked = {}                                  # (bank, old name) -> (last4, statement)
    for (bank, last4), st in sorted(statements.items()):
        cut = dt.date.fromisoformat(st["cut"]).day
        names = set()
        for cur, b in st.get("currencies", {}).items():
            ln = match_line(old_lines, bank, cur, cut, num(b.get("limit")))
            if ln:
                names.add(ln["name"])
        if len(names) == 1:
            name = names.pop()
            if (bank, name) in linked:           # two statements claim one card: tie neither
                linked[(bank, name)] = None
            else:
                linked[(bank, name)] = (last4, st)

    by_card = {}
    for ln in old_lines:
        by_card.setdefault((ln["bank"], ln["name"]), []).append(ln)

    owners = {(c["bank"], c["last4"]): c for c in card_map}
    cards = []
    for (bank, name), lines in by_card.items():
        link = linked.get((bank, name))
        last4, st = link if link else (None, None)
        entry = owners.get((bank, last4)) if last4 else None
        card = {"bank": bank, "name": name, "last4": last4, "owner": entry["owner"] if entry else None,
                "cycle": entry["cycle"] if entry else None, "lines": []}
        card["label"] = card_label(bank, name, last4)
        currencies = [ln["currency"] for ln in lines]
        if st:
            currencies += [c for c in st.get("currencies", {}) if c not in currencies]
        for cur in sorted(dict.fromkeys(currencies), key=lambda c: (c != "DOP", c)):
            ln = next((x for x in lines if x["currency"] == cur), None)
            sb = (st or {}).get("currencies", {}).get(cur)
            line = {"currency": cur, "rate": num(ln["rate"]) if ln else None}
            if sb:
                cut, due = dt.date.fromisoformat(st["cut"]), dt.date.fromisoformat(st["due"])
                line.update(limit=num(sb.get("limit")), cutDay=cut.day, dueDay=due.day,
                            statement={"cut": cut, "due": due, "balance": num(sb.get("closing")),
                                       "minimum": num(sb.get("minimum"))})
                note = [f"Del estado de cuenta con corte {cut:%d/%m/%Y} (Joy)."]
                if ln:
                    note.append("Enlazada a la línea de 2026 por banco, moneda, día de corte y límite.")
                note.append("Tasa: la de la hoja de 2026; el estado leído no la trae."
                            if line["rate"] is not None else "Tasa: el estado leído no la trae.")
                note.append("Pago para no generar intereses: el estado leído no lo trae.")
                line["note"] = " ".join(note)
            else:
                line.update(limit=num(ln["limit"]) if ln else None, cutDay=num(ln["cut"]) if ln else None,
                            dueDay=num(ln["due"]) if ln else None, statement=None)
                old = []
                if ln and num(ln["balance"]) is not None:
                    old.append(f"balance {_money(cur, num(ln['balance']))}")
                if ln and num(ln["minimum"]) is not None:
                    old.append(f"mínimo {_money(cur, num(ln['minimum']))}")
                line["note"] = f"{NO_STATEMENT}." + (f" En la hoja de 2026: {', '.join(old)}." if old else "")
            card["lines"].append(line)
        cards.append(card)

    # Cards in the card map or with a statement that no old line names.
    known = {(c["bank"], c["last4"]) for c in cards if c["last4"]}
    for (bank, last4), st in sorted(statements.items()):
        if (bank, last4) in known:
            continue
        entry = owners.get((bank, last4))
        card = {"bank": bank, "name": "", "last4": last4, "owner": entry["owner"] if entry else None,
                "cycle": entry["cycle"] if entry else None, "label": card_label(bank, "", last4), "lines": []}
        cut, due = dt.date.fromisoformat(st["cut"]), dt.date.fromisoformat(st["due"])
        for cur, sb in sorted(st.get("currencies", {}).items(), key=lambda kv: (kv[0] != "DOP", kv[0])):
            card["lines"].append({"currency": cur, "rate": None, "limit": num(sb.get("limit")), "cutDay": cut.day,
                                  "dueDay": due.day,
                                  "statement": {"cut": cut, "due": due, "balance": num(sb.get("closing")),
                                                "minimum": num(sb.get("minimum"))},
                                  "note": f"Del estado de cuenta con corte {cut:%d/%m/%Y} (Joy). Tasa y pago para "
                                          "no generar intereses: el estado leído no los trae."})
        cards.append(card)
        known.add((bank, last4))
    for entry in card_map:
        if (entry["bank"], entry["last4"]) in known:
            continue
        cards.append({"bank": entry["bank"], "name": "", "last4": entry["last4"], "owner": entry["owner"],
                      "cycle": entry["cycle"], "label": card_label(entry["bank"], "", entry["last4"]),
                      "lines": [{"currency": "DOP", "rate": None, "limit": None, "cutDay": None, "dueDay": None,
                                 "statement": None, "note": f"{NO_STATEMENT}."}]})

    # Cards with a cycle (in the ledger today) first, then other known ones,
    # then the old lines nobody has tied to a statement; stable otherwise.
    import cycles
    retired = {key(c.name) for c in cycles.CARDS.values() if c.retired}

    def rank(c):
        if c["cycle"] and c["cycle"] != "off":
            return 0
        if c["last4"]:
            return 1
        return 3 if key(f"{c['bank']} {c['name']}") in retired else 2
    cards.sort(key=rank)
    labels = [c["label"] for c in cards]
    dupes = {lb for lb in labels if labels.count(lb) > 1}
    if dupes:
        raise ValueError(f"two cards would share a label: {sorted(dupes)}")
    return cards


def list_labels(cards):
    """PF_Tarjetas: every card's label, then cash."""
    return [c["label"] for c in cards] + [CASH_LABEL]


# ------------------------------------------------------------------ formulas (pure)


def _ledger(m, col):
    return f"{m}!${col}${LEDGER_FIRST}:${col}${LEDGER_LAST}"


def charges_formula(r):
    """W: the card's charges in this workbook's ledgers after the statement's
    cut, pesos only (a dollar charge keeps "US$" in its concepto)."""
    terms = [f'SUMIFS({_ledger(m, "E")},{_ledger(m, LEDGER_CARD_COL)},$B{r},{_ledger(m, "F")},">"&$Q{r},'
             f'{_ledger(m, "H")},"<>*US$*")' for m in MONTHS]
    return f'=IF(AND($G{r}="DOP",ISNUMBER($Q{r})),{"+".join(terms)},"")'


def next_due_formula(r):
    """N: the statement's due date while it is ahead, else the next time the
    due day comes round (the last day of a short month for a 31)."""
    def on(months_ahead):
        eo = f"EOMONTH(TODAY(),{months_ahead})"
        return f"DATE(YEAR({eo}),MONTH({eo}),MIN($M{r},DAY({eo})))"
    return (f'=IF(AND(ISNUMBER($R{r}),$R{r}>=TODAY()),$R{r},IF(ISNUMBER($M{r}),'
            f'IF(DAY(TODAY())<=MIN($M{r},DAY(EOMONTH(TODAY(),0))),{on(0)},{on(1)}),""))')


def line_formulas(r):
    """{column: formula} of one table line. Blank in, blank out: a missing
    figure is never turned into a zero."""
    return {
        "I": f'=IF(ISNUMBER($S{r}),$S{r}+N($W{r})-N($X{r}),"")',
        "J": f'=IF(AND(ISNUMBER($H{r}),ISNUMBER($I{r})),$H{r}-$I{r},"")',
        "K": f'=IF(AND(ISNUMBER($H{r}),ISNUMBER($I{r})),IF($H{r}>0,$I{r}/$H{r},""),"")',
        "N": next_due_formula(r),
        "O": f'=IF(ISNUMBER($N{r}),$N{r}-TODAY(),"")',
        "W": charges_formula(r),
    }


def total_formulas(currency):
    """{column: formula} of a totals row. Balance, available and % de uso
    count only the lines whose balance is known."""
    a, b = TABLE_FIRST, TABLE_LAST
    g = f"$G${a}:$G${b}"

    def s(col):
        return f'=SUMIFS(${col}${a}:${col}${b},{g},"{currency}")'
    known = f'({g}="{currency}")*ISNUMBER($I${a}:$I${b})*ISNUMBER($H${a}:$H${b})'
    row = TOTAL_ROWS[currency]
    return {"H": s("H"), "I": s("I"), "J": s("J"),
            "K": f'=IFERROR(I{row}/SUMPRODUCT({known},$H${a}:$H${b}),"")',
            "S": s("S"), "T": s("T"), "W": s("W"), "X": s("X")}


def name_formula(name):
    values, count = CHART_NAMES[name]
    return (f"=OFFSET(Tarjetas!${values}${TABLE_FIRST},0,0,"
            f"MAX(1,COUNT(Tarjetas!${count}${TABLE_FIRST}:${count}${TABLE_LAST})),1)")


def block_formulas(i):
    """{column: formula} of the month block's i-th card row (0-based): the
    i-th label of the TARJETAS list, spent, paid and available."""
    r = BLOCK["first"] + i
    lab = f"$AJ{r}"
    t = f"Tarjetas!$B${TABLE_FIRST}:$B${TABLE_LAST}"
    pay = f"INDEX(Tarjetas!$Y${TABLE_FIRST}:$Y${TABLE_LAST},MATCH({lab},{t},0))"
    dop = (f"MATCH(1,INDEX(({t}={lab})*(Tarjetas!$G${TABLE_FIRST}:$G${TABLE_LAST}=\"DOP\"),0),0)")
    z, ad = (f"${c}${DEBT_ROWS[0]}:${c}${DEBT_ROWS[1]}" for c in ("Z", "AD"))
    return {
        "AJ": f'=IF({LIST_SHEET}!${LIST_COL}${2 + i}="","",{LIST_SHEET}!${LIST_COL}${2 + i})',
        "AK": f'=IF({lab}="","",SUMIFS($E${LEDGER_FIRST}:$E${LEDGER_LAST},${LEDGER_CARD_COL}${LEDGER_FIRST}:'
              f'${LEDGER_CARD_COL}${LEDGER_LAST},{lab}))',
        "AL": f'=IF({lab}="","",IFERROR(IF({pay}="","",SUMIF({z},{pay},{ad})),""))',
        "AM": f'=IF({lab}="","",IFERROR(INDEX(Tarjetas!$J${TABLE_FIRST}:$J${TABLE_LAST},{dop}),""))',
    }


def block_total_formulas():
    a, b, t = BLOCK["first"], BLOCK["last"], BLOCK["total"]
    return {"AJ": "Total",
            "AK": f"=SUM(AK{a}:AK{b})",
            "AL": f'=IF(COUNT(AL{a}:AL{b})=0,"",SUM(AL{a}:AL{b}))',
            "AM": f'=IF(COUNT(AM{a}:AM{b})=0,"",SUM(AM{a}:AM{b}))'}


def line_inputs(card, line):
    """{field: value} typed for one plan line, and {field: note} for the
    inputs left blank. Nothing is made up: a figure the sources do not give
    stays blank and says why."""
    st = line.get("statement")
    vals = {"label": card["label"], "name": card["name"] or None, "bank": card["bank"], "last4": card["last4"],
            "owner": card["owner"], "currency": line["currency"], "limit": line["limit"],
            "cutDay": line["cutDay"], "dueDay": line["dueDay"],
            "statementCut": st["cut"] if st else None, "statementDue": st["due"] if st else None,
            "statementBalance": st["balance"] if st else None, "minimum": st["minimum"] if st else None,
            "noInterestPayment": None, "apr": line["rate"], "paymentsSinceCut": None, "paymentCategory": None,
            "note": line["note"]}
    why = {}
    if not card["last4"]:
        why["last4"] = "No se sabe: no hay estado de cuenta de esta tarjeta."
    if not card["owner"]:
        why["owner"] = "No se sabe de quién es: no está en el mapa de tarjetas de Erwin (cards.json)."
    for f in ("limit", "cutDay", "dueDay"):
        if vals[f] is None:
            why[f] = "Sin dato: ni la hoja de 2026 ni un estado de cuenta lo traen."
    for f in ("statementCut", "statementDue", "statementBalance", "minimum"):
        if vals[f] is None:
            why[f] = f"{NO_STATEMENT}. " + (line["note"] if line["note"] != f"{NO_STATEMENT}." else "")
    why["noInterestPayment"] = ("El estado leído no lo trae. Escríbelo del estado de cuenta." if st
                                else f"{NO_STATEMENT}.")
    if vals["apr"] is None:
        why["apr"] = "El estado leído no trae la tasa." if st else f"{NO_STATEMENT}."
    return vals, {f: n.strip() for f, n in why.items()}


HEADER_NOTES = {
    "balance": "Balance del estado + cargos desde el corte − pagos desde el corte. Solo ve los cargos de este "
               "libro: los de un estado con corte del año anterior hechos en ese año no están aquí hasta el "
               "próximo estado.",
    "chargesSinceCut": "Los montos del libro de cada mes con esta tarjeta en la columna TARJETA, con fecha "
                       "después del corte del estado. Solo pesos: un cargo en dólares lleva US$ en el concepto "
                       "y no se suma.",
    "paymentsSinceCut": "Escribe aquí lo pagado a la tarjeta desde el corte del estado; se resta del balance. "
                        "Bórralo al poner un estado nuevo.",
    "paymentCategory": "La categoría de Abono a Deudas con que se paga esta tarjeta (💳Tarjeta 1–4): elígela "
                       "de la lista. El bloque de tarjetas de cada mes la usa para el Pagado.",
    "utilization": "Balance actual ÷ límite.",
    "nextDue": "La fecha límite del estado mientras no pase; si no, el próximo día de pago.",
}


# ------------------------------------------------------------------ Excel


class Excel:
    """A hidden Excel of our own (DispatchEx) on one workbook, with a
    watchdog that ends it, and only it, if a call hangs (new_year.py)."""

    def __init__(self, path, readonly=False, log=print):
        self.path, self.readonly, self.log = os.path.abspath(path), readonly, log

    def __enter__(self):
        import pythoncom
        import win32com.client as win32
        import win32process
        import new_year
        pythoncom.CoInitialize()
        before = new_year._excel_pids()
        self.app = win32.DispatchEx("Excel.Application")
        try:
            self.pid = win32process.GetWindowThreadProcessId(self.app.Hwnd)[1]
        except Exception:  # noqa: BLE001
            new = new_year._excel_pids() - before
            self.pid = new.pop() if len(new) == 1 else None
        self.log(f"  Excel started on its own (pid {self.pid}); the Excel already running is not touched")
        self.dog = new_year.Watchdog(self.pid)
        self.wb = None
        a = self.app
        a.Visible = False
        a.DisplayAlerts = False
        a.AskToUpdateLinks = False
        if not self.readonly:
            a.ScreenUpdating = False
            a.EnableEvents = False
        self.wb = a.Workbooks.Open(self.path, 0, self.readonly)
        if not self.readonly and self.wb.ReadOnly:
            raise RuntimeError("the workbook opened read-only")
        return self

    def tick(self):
        self.dog.tick()

    def save(self):
        self.app.Calculation = -4105                  # automatic
        self.tick()
        self.app.CalculateFullRebuild()
        self.tick()
        self.wb.SaveAs(self.path, 51)
        self.tick()

    def __exit__(self, *exc):
        import pythoncom
        import new_year
        fired = self.dog.fired
        self.dog.stop()
        if self.wb is not None:
            try:
                self.wb.Close(False)
            except Exception:  # noqa: BLE001
                pass
        try:
            self.app.Quit()
        except Exception:  # noqa: BLE001
            pass
        del self.app
        pythoncom.CoUninitialize()
        for _ in range(20):
            if self.pid is None or self.pid not in new_year._excel_pids():
                break
            time.sleep(0.5)
        else:
            new_year.kill(self.pid)
            self.log(f"  our Excel (pid {self.pid}) did not exit and was ended")
        if fired and exc[0] is not None:
            raise RuntimeError(f"Excel stopped answering for {new_year.HANG_SECONDS}s and was closed "
                               f"(pid {self.pid})") from exc[1]
        return False


def _rgb(hex6):
    """Excel's colour number (BGR) for 'RRGGBB'."""
    hex6 = hex6.lstrip("#")[-6:]
    return int(hex6[0:2], 16) + int(hex6[2:4], 16) * 256 + int(hex6[4:6], 16) * 65536


def _has_name(wb, name):
    for n in wb.Names:
        if n.Name == name or n.Name.endswith("!" + name):
            return True
    return False


def _shapes(ws):
    """[(shape, left, top, width, height)] of every chart and picture."""
    out = []
    for sh in ws.Shapes:
        if sh.Type in (3, 13):                     # msoChart, msoPicture
            out.append((sh, sh.Left, sh.Top, sh.Width, sh.Height))
    return out


def apply_list(xl, labels, log=print):
    """Categorias' TARJETAS column, PF_Tarjetas, and the how-to line. A list
    already there is kept as it is: people may have edited it."""
    wb = xl.wb
    ws = wb.Worksheets(LIST_SHEET)
    col = LIST_COL
    if norm(ws.Range(f"{col}1").Value).upper() == LIST_HEADER:
        log(f"  {LIST_SHEET}!{col}: the TARJETAS list is already there; kept as it is")
    else:
        if any(ws.Range(f"{col}{r}").Value not in (None, "") for r in range(1, 60)):
            raise RuntimeError(f"{LIST_SHEET}!{col} is not empty; the card list needs a free column")
        head, body = ws.Range("D1"), ws.Range("D2")
        ws.Range(f"{col}1").Value = LIST_HEADER
        _copy_look(head, ws.Range(f"{col}1"))
        for i, label in enumerate(labels, 2):
            ws.Range(f"{col}{i}").Value = label
            _copy_look(body, ws.Range(f"{col}{i}"))
        ws.Columns(col).ColumnWidth = 30
        ws.Columns(chr(ord(col) - 1)).ColumnWidth = ws.Columns("C").ColumnWidth
        log(f"  {LIST_SHEET}!{col}: TARJETAS list of {len(labels)}: {', '.join(labels)}")
    if not _has_name(wb, LIST_NAME):
        wb.Names.Add(LIST_NAME, LIST_FORMULA)
        log(f"  name {LIST_NAME} = {LIST_FORMULA[1:]}")
    howto = [norm(ws.Range(f"H{r}").Value) for r in range(1, 30)]
    if norm(LIST_HOWTO) not in howto:
        # Under AHORROS, in the free line before "AÑADIR".
        r = next((i for i in range(2, 20) if not howto[i - 1] and howto[i - 2]), None)
        if r:
            ws.Range(f"H{r}").Value = LIST_HOWTO
            _copy_look(ws.Range(f"H{r - 1}"), ws.Range(f"H{r}"))
            log(f"  {LIST_SHEET}!H{r}: how the TARJETAS list is used")


def _copy_look(src, dst):
    """Font, fill, alignment, number format and borders of one cell onto a
    range, without the clipboard."""
    f, g = src.Font, dst.Font
    g.Name, g.Size, g.Bold, g.Italic, g.Color = f.Name, f.Size, f.Bold, f.Italic, f.Color
    if src.Interior.ColorIndex == -4142:           # xlNone
        dst.Interior.ColorIndex = -4142
    else:
        dst.Interior.Color = src.Interior.Color
    dst.HorizontalAlignment = src.HorizontalAlignment
    dst.VerticalAlignment = src.VerticalAlignment
    dst.NumberFormat = src.NumberFormat
    for edge in (7, 8, 9, 10):                     # left, top, bottom, right
        s, d = src.Borders(edge), dst.Borders(edge)
        if s.LineStyle == -4142:
            d.LineStyle = -4142
        else:
            d.LineStyle, d.Weight, d.Color = s.LineStyle, s.Weight, s.Color


def apply_ledger(xl, log=print):
    """The TARJETA column in each month's ledger."""
    col = LEDGER_CARD_COL
    for m in MONTHS:
        ws = xl.wb.Worksheets(m)
        head = ws.Range(f"{col}{LEDGER_HEADER_ROW}")
        if norm(head.Value).upper() != LEDGER_CARD_HEADER:
            body = ws.Range(f"{col}{LEDGER_FIRST}:{col}{LEDGER_LAST}")
            if any(v not in (None, "") for (v,) in body.Value):
                raise RuntimeError(f"{m}!{col}{LEDGER_FIRST}:{col}{LEDGER_LAST} is not empty")
            k_left = ws.Range(f"{col}1").Left
            before = _shapes(ws)
            next_left = ws.Range("L1").Left
            ws.Columns(col).ColumnWidth = LEDGER_CARD_WIDTH
            delta = ws.Range("L1").Left - next_left
            # The ledger's own look (CONCEPTO's, H), not REF. BOT's: J is
            # faint on purpose, being the bot's, and the card is for people.
            _copy_look(ws.Range(f"H{LEDGER_HEADER_ROW}"), head)
            _copy_look(ws.Range(f"H{LEDGER_FIRST}"), body)
            for edge in (10, 12):                    # right, and between the rows
                b, left = body.Borders(edge), ws.Range(f"H{LEDGER_FIRST}").Borders(7)
                if left.LineStyle != -4142:
                    b.LineStyle, b.Weight, b.Color = left.LineStyle, left.Weight, left.Color
            for edge in (7, 10):
                b, left = head.Borders(edge), ws.Range(f"H{LEDGER_HEADER_ROW}").Borders(7)
                if left.LineStyle != -4142:
                    b.LineStyle, b.Weight, b.Color = left.LineStyle, left.Weight, left.Color
            head.Value = LEDGER_CARD_HEADER
            body.ShrinkToFit = True
            body.HorizontalAlignment = -4131         # left
            # Charts and pictures keep their place relative to their blocks:
            # anything that started at K or to its right moves by the width K gained.
            for sh, left, top, width, height in before:
                sh.Left = left + delta if left >= k_left else left
                sh.Top, sh.Width, sh.Height = top, width, height
            log(f"  {m}: {col}{LEDGER_HEADER_ROW} TARJETA, column {col} {LEDGER_CARD_WIDTH} wide "
                f"(+{delta:.1f} pt), {len(before)} charts/pictures kept in place")
        dv = ws.Range(f"{col}{LEDGER_FIRST}:{col}{LEDGER_LAST}").Validation
        try:
            dv.Delete()
        except Exception:  # noqa: BLE001
            pass
        dv.Add(3, 1, 1, f"={LIST_NAME}")            # list, stop, between
        dv.IgnoreBlank = True
        dv.InCellDropdown = True
        dv.ErrorTitle = "Tarjeta"
        dv.ErrorMessage = "Elige una tarjeta de la lista (hoja Categorias, columna TARJETAS)."
        dv.ShowError = True
        xl.tick()


def _paint(rng, fill=None, ink=None, bold=False, size=9, font=None, fmt=None, align=None, border=True,
           wrap=False, italic=False):
    rng.Font.Name = font or LOOK["font"]
    rng.Font.Size = size
    rng.Font.Bold = bold
    rng.Font.Italic = italic
    rng.Font.Color = _rgb(ink or LOOK["ink"])
    rng.Interior.Color = _rgb(fill or LOOK["paper"])
    if fmt is not None:
        rng.NumberFormat = fmt
    if align is not None:
        rng.HorizontalAlignment = align
    rng.VerticalAlignment = -4108                   # centre
    rng.WrapText = wrap
    for edge in (7, 8, 9, 10, 11, 12):              # left, top, bottom, right, inside v, inside h
        try:
            b = rng.Borders(edge)
            if border:
                b.LineStyle, b.Weight, b.Color = 1, 2, _rgb(LOOK["border"])
            else:
                b.LineStyle = -4142
        except Exception:  # noqa: BLE001  (inside edges of a single cell)
            pass


def _note(cell, text):
    """A Spanish note on a cell, unless it has one (people may have written it)."""
    if cell.Comment is None and text:
        c = cell.AddComment(text)
        try:
            c.Shape.Width, c.Shape.Height = 240, 90
        except Exception:  # noqa: BLE001
            pass


def _letter(c):
    from openpyxl.utils import get_column_letter
    return get_column_letter(c)


def _money_fmt(currency):
    return f'"{"US$" if currency == "USD" else "RD$"}" #,##0.00'


def _serial(d):
    return (d - dt.date(1899, 12, 30)).days


def _delete_chart(ws, name):
    for co in list(ws.ChartObjects()):
        if co.Name == name:
            co.Delete()


def _new_chart(xl, ws, name, kind, left, top, width, height):
    """An empty chart of our own, named, with no series."""
    _delete_chart(ws, name)
    co = ws.ChartObjects().Add(left, top, width, height)
    co.Name = name
    ch = co.Chart
    ch.ChartType = kind
    while ch.SeriesCollection().Count:
        ch.SeriesCollection(1).Delete()
    ch.PlotVisibleOnly = False                       # the helpers are hidden
    co.Placement = 2                                 # move with cells, don't size
    xl.tick()
    return co, ch


def _style_chart(ch, title):
    ch.HasTitle = True
    ch.ChartTitle.Text = title
    f = ch.ChartTitle.Format.TextFrame2.TextRange.Font
    f.Name, f.Size, f.Bold = LOOK["title_font"], 12, False
    f.Fill.ForeColor.RGB = _rgb(LOOK["head_ink"])
    ch.ChartArea.Format.Fill.ForeColor.RGB = _rgb("FFFFFF")
    ch.ChartArea.Format.Line.ForeColor.RGB = _rgb(LOOK["border"])
    ch.ChartArea.Font.Name = LOOK["font"]
    ch.ChartArea.Font.Size = 8
    ch.ChartArea.Font.Color = _rgb(LOOK["head_ink"])


def _paint_points(series, n):
    for i in range(1, n + 1):
        try:
            p = series.Points(i)
        except Exception:  # noqa: BLE001  (fewer points than colours)
            break
        p.Format.Fill.ForeColor.RGB = _rgb(PASTEL[(i - 1) % len(PASTEL)])
        p.Format.Line.ForeColor.RGB = _rgb("FFFFFF")


def tarjetas_has_table(ws):
    """True when a Tarjetas sheet (Excel) carries the new table."""
    return norm(ws.Range(f"{COL['last4']}{TABLE_HEADER_ROW}").Value) == LAST4_HEADER


def apply_tarjetas(xl, cards, log=print):
    """The new Tarjetas sheet. The first time, the old table goes and the
    planned lines are typed in. Afterwards only what the script owns is
    redone (formulas, totals, helpers, names, charts, look): every input
    cell keeps what is in it."""
    wb = xl.wb
    ws = wb.Worksheets("Tarjetas")
    first = not tarjetas_has_table(ws)
    if first:
        lines = [(c, ln) for c in cards for ln in c["lines"]]
        if len(lines) > TABLE_LAST - TABLE_FIRST + 1:
            raise RuntimeError(f"{len(lines)} card lines do not fit in rows {TABLE_FIRST}-{TABLE_LAST}")
        # Anything below the old table's totals is someone's own arithmetic: kept, moved down.
        scratch, total_row = [], None
        for r in range(6, 41):
            if key(ws.Range(f"B{r}").Value).startswith("total"):
                total_row = r
                break
        if total_row:
            for r in range(total_row + 1, 41):
                for c in range(2, 13):
                    cell = ws.Cells(r, c)
                    if cell.Formula not in (None, ""):
                        scratch.append((r, c, cell.Formula))
        old = ws.Range("A6:AH60")
        old.UnMerge()
        try:
            old.Validation.Delete()
        except Exception:  # noqa: BLE001
            pass
        old.ClearComments()
        old.Clear()
        log(f"  Tarjetas: old table cleared ({len(scratch)} loose cells below it kept)")
    else:
        log("  Tarjetas: the new table is already there; its inputs are kept as they are")

    # The canvas, widths, heights, title and the words at the top.
    _paint(ws.Range("A1:AH60"), border=False)
    for col, w in WIDTHS.items():
        ws.Columns(col).ColumnWidth = w
    for r in range(6, 22):
        ws.Rows(r).RowHeight = 18
    ws.Rows(TABLE_HEADER_ROW).RowHeight = 36
    for r in range(TABLE_FIRST, TABLE_LAST + 1):
        ws.Rows(r).RowHeight = 20.1
    ws.Rows(TABLE_LAST + 1).RowHeight = 8
    for r in TOTAL_ROWS.values():
        ws.Rows(r).RowHeight = 20.1
    title = ws.Range(TITLE_CELL)
    _paint(title.MergeArea, fill=LOOK["head_fill"], ink=LOOK["head_ink"], size=20, font=LOOK["title_font"],
           align=-4108, border=False)
    intro = ws.Range(INTRO_CELL)
    if norm(intro.Value) != norm(INTRO):
        intro.Value = INTRO
    _paint(intro.MergeArea, ink=LOOK["ink"], size=10, font=LOOK["title_font"], wrap=True, border=False,
           align=-4131)
    ws.Rows(4).RowHeight = 30
    ws.Rows(5).RowHeight = 30

    # Group heads (row 21) and the header row.
    for a, b, text in TABLE_GROUPS:
        g = ws.Range(f"{a}{TABLE_HEADER_ROW - 1}:{b}{TABLE_HEADER_ROW - 1}")
        g.UnMerge()
        g.Merge()
        g.Cells(1, 1).Value = text
        _paint(g, ink=LOOK["head_ink"], size=11, font=LOOK["title_font"], align=-4131, border=False)
        g.Borders(9).LineStyle, g.Borders(9).Weight, g.Borders(9).Color = 1, 2, _rgb(LOOK["head_ink"])
    for col, header, field, _ in COLUMNS:
        h = ws.Range(f"{col}{TABLE_HEADER_ROW}")
        h.Value = header
        _paint(h, fill=LOOK["head_fill"], ink=LOOK["head_ink"], bold=True, size=9.5, align=-4108, wrap=True)
        _note(h, HEADER_NOTES.get(field))

    # The lines: inputs (first time only), then formulas and look every time.
    if first:
        r = TABLE_FIRST
        for card, line in lines:
            vals, why = line_inputs(card, line)
            for col, _, field, inp in COLUMNS:
                if not inp:
                    continue
                cell = ws.Range(f"{col}{r}")
                v = vals.get(field)
                if field == "last4":
                    cell.NumberFormat = "@"
                if v is None:
                    if field in why:
                        _note(cell, why[field])
                    continue
                if isinstance(v, dt.date):
                    cell.Value = _serial(v)
                else:
                    cell.Value = v
            r += 1
        for r0, c, f in scratch:
            ws.Cells(SCRATCH_ROW + 1 + r0 - scratch[0][0], c).Formula = f
        if scratch:
            ws.Range(f"B{SCRATCH_ROW}").Value = SCRATCH_LABEL
            _paint(ws.Range(f"B{SCRATCH_ROW}"), ink="3A2E29", italic=True, border=False)
            log(f"  Tarjetas: {len(scratch)} loose cells moved to rows {SCRATCH_ROW + 1}+: "
                + ", ".join(f"{_letter(c)}{SCRATCH_ROW + 1 + r0 - scratch[0][0]} {f}" for r0, c, f in scratch))
        xl.tick()

    for r in range(TABLE_FIRST, TABLE_LAST + 1):
        cur = "USD" if norm(ws.Range(f"G{r}").Value) == "USD" else "DOP"
        for col, f in line_formulas(r).items():
            ws.Range(f"{col}{r}").Formula = f
        for col, _, field, inp in COLUMNS:
            cell = ws.Range(f"{col}{r}")
            fmt = ("@" if field in ("last4", "label", "name", "bank", "owner", "currency", "note",
                                    "paymentCategory")
                   else _money_fmt(cur) if field in MONEY_FIELDS
                   else "dd/mm/yyyy" if field in DATE_FIELDS
                   else "0%" if field == "utilization"
                   else "0.0%" if field == "apr"
                   else '0 "días"' if field == "daysToDue"
                   else "0")
            if inp:
                _paint(cell, fill=LOOK["input_fill"], ink=LOOK["ink"], fmt=fmt,
                       align=-4131 if field in ("label", "name", "bank", "owner", "note", "paymentCategory")
                       else -4108 if field in ("last4", "currency", "cutDay", "dueDay") else -4152,
                       wrap=False)
            else:
                _paint(cell, fill=LOOK["calc_fill"], ink=LOOK["calc_ink"], fmt=fmt,
                       align=-4108 if field in ("utilization", "daysToDue", "nextDue") else -4152)
        ws.Range(f"Z{r}").ShrinkToFit = True
        xl.tick()
    ws.Range(f"B{TABLE_FIRST}:B{TABLE_LAST}").Font.Bold = True

    # Totals, pesos and dollars apart.
    for cur, row in TOTAL_ROWS.items():
        lab = ws.Range(f"B{row}")
        lab.Value = f"Total {'US$' if cur == 'USD' else 'RD$'}"
        _note(lab, "Disponible y % de uso suman solo las tarjetas cuyo balance se conoce.")
        _paint(ws.Range(f"B{row}:Z{row}"), border=False)
        for col, f in total_formulas(cur).items():
            c = ws.Range(f"{col}{row}")
            c.Formula = f
            _paint(c, fill=LOOK["head_fill"], ink=LOOK["calc_ink"], bold=True, size=9.5,
                   fmt="0%" if col == "K" else _money_fmt(cur), align=-4152)
        _paint(lab, fill=LOOK["head_fill"], ink=LOOK["calc_ink"], bold=True, size=9.5, align=-4131)

    # Dropdowns on the inputs that have a list.
    for rng, kind, f1, f2, title, msg in (
            (f"G{TABLE_FIRST}:G{TABLE_LAST}", 3, "DOP,USD", None, "Moneda", "DOP o USD."),
            (f"L{TABLE_FIRST}:M{TABLE_LAST}", 1, "1", "31", "Día", "Un día del mes, del 1 al 31."),
            (f"Y{TABLE_FIRST}:Y{TABLE_LAST}", 3, "=PF_Deudas", None, "Categoría de pago",
             "Elige una categoría de Abono a Deudas (hoja Categorias, columna DEUDAS).")):
        dv = ws.Range(rng).Validation
        try:
            dv.Delete()
        except Exception:  # noqa: BLE001
            pass
        if f2 is None:
            dv.Add(kind, 1, 1, f1)
        else:
            dv.Add(kind, 1, 1, f1, f2)
        dv.IgnoreBlank = True
        dv.ErrorTitle, dv.ErrorMessage, dv.ShowError = title, msg, True

    # Helpers, their names and the charts.
    for col, (header, f) in HELPERS.items():
        h = ws.Range(f"{col}{TABLE_HEADER_ROW}")
        h.Value = header
        _note(h, HELPER_NOTE)
        for r in range(TABLE_FIRST, TABLE_LAST + 1):
            ws.Range(f"{col}{r}").Formula = f.format(r=r)
        ws.Range(f"{col}{TABLE_FIRST}:{col}{TABLE_LAST}").NumberFormat = (
            "0%" if col == "AD" else "#,##0.00" if col == "AG" else "General")
    ws.Columns("AB:AG").Hidden = True
    for name in CHART_NAMES:
        for n in list(ws.Names):
            if n.Name.endswith("!" + name):
                n.Delete()
        ws.Names.Add(name, name_formula(name))
    top, bottom = ws.Range(f"B{CHART_BAND[0]}").Top, ws.Range(f"B{CHART_BAND[1] + 1}").Top
    left, mid, right = ws.Range("B1").Left, ws.Range("J1").Left, ws.Range("Q1").Left

    co, ch = _new_chart(xl, ws, CHART_USE, 57, left, top, mid - left - 8, bottom - top)   # xlBarClustered
    s = ch.SeriesCollection().NewSeries()
    s.Name = "% de uso"
    s.Values = "=Tarjetas!PF_UsoTarjetas"
    s.XValues = "=Tarjetas!PF_UsoNombres"
    _style_chart(ch, "% de uso por tarjeta")
    ch.HasLegend = False
    s.Format.Fill.ForeColor.RGB = _rgb(PASTEL[0])
    s.Format.Line.Visible = False
    s.HasDataLabels = True
    s.DataLabels().NumberFormat = "0%"
    s.DataLabels().Font.Color = _rgb(PASTEL_INK)
    ax = ch.Axes(2)                                  # values
    ax.MinimumScale = 0
    ax.TickLabels.NumberFormat = "0%"
    ax.HasMajorGridlines = True
    ax.MajorGridlines.Format.Line.ForeColor.RGB = _rgb(LOOK["border"])
    ch.Axes(1).ReversePlotOrder = True               # table order, top to bottom
    ch.Axes(1).Crosses = 2                           # ...with the % scale kept at the bottom
    ch.ChartGroups(1).GapWidth = 60

    co, ch = _new_chart(xl, ws, CHART_BALANCE, -4120, mid, top, right - mid - 8, bottom - top)  # xlDoughnut
    s = ch.SeriesCollection().NewSeries()
    s.Name = "Balance RD$"
    s.Values = "=Tarjetas!PF_BalanceTarjetas"
    s.XValues = "=Tarjetas!PF_BalanceNombres"
    _style_chart(ch, "Balance en pesos por tarjeta")
    ch.HasLegend = True
    ch.Legend.Position = -4152                       # right
    ch.ChartGroups(1).DoughnutHoleSize = 58
    _paint_points(s, len(PASTEL))
    s.HasDataLabels = True
    dl = s.DataLabels()
    dl.ShowValue, dl.ShowPercentage, dl.ShowCategoryName = False, True, False
    dl.NumberFormat = "0%"
    dl.Font.Color = _rgb(PASTEL_INK)

    try:
        ws.Activate()
        win = wb.Windows(1)
        win.FreezePanes = False
        win.DisplayGridlines = False
    except Exception:  # noqa: BLE001
        pass
    ws.Range("A1").Select()
    xl.tick()
    log(f"  Tarjetas: table B{TABLE_HEADER_ROW}:Z{TABLE_LAST}, totals rows {TOTAL_ROWS['DOP']} (RD$) and "
        f"{TOTAL_ROWS['USD']} (US$), charts '{CHART_USE}' and '{CHART_BALANCE}' in rows "
        f"{CHART_BAND[0]}-{CHART_BAND[1]}")


MONTH_TITLES = dict(zip(MONTHS, ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                                 "septiembre", "octubre", "noviembre", "diciembre")))


def month_has_block(ws):
    """True when a month sheet (Excel) carries the card block."""
    return norm(ws.Range(f"{BLOCK['cols'][0]}{BLOCK['head_row']}").Value) == BLOCK_HEADERS[0]


def apply_months(xl, log=print):
    """The card block at AJ1 of every month, and its doughnut."""
    a, z = BLOCK["cols"][0], BLOCK["chart"][1]
    for m in MONTHS:
        ws = xl.wb.Worksheets(m)
        area = ws.Range(f"{a}1:{z}{BLOCK['total']}")
        if not month_has_block(ws):
            typed = [f"{_letter(c.Column)}{c.Row}" for c in area if c.Formula not in (None, "")]
            if typed:
                raise RuntimeError(f"{m}!{a}1:{z}{BLOCK['total']} is not empty: {typed[:5]}")
        lo, hi = area.Left, area.Left + area.Width
        bottom = area.Top + area.Height
        for sh in ws.Shapes:
            if sh.Name == CHART_MONTH or sh.Type == 4:     # our own chart; notes (msoComment)
                continue
            if sh.Left < hi and sh.Left + sh.Width > lo + 1 and sh.Top < bottom:
                raise RuntimeError(f"{m}: '{sh.Name}' overlaps {a}1:{z}{BLOCK['total']}")
        ws.Columns(a).ColumnWidth = 20
        title_src, head_src, body_src = ws.Range("L12"), ws.Range("L14"), ws.Range("L15")
        t = ws.Range(f"{a}{BLOCK['title_row']}:{BLOCK['cols'][-1]}{BLOCK['title_row']}")
        t.UnMerge()
        t.Merge()
        t.Cells(1, 1).Value = f"💳 Tarjetas en {MONTH_TITLES[m]}"
        _copy_look(title_src, t)
        t.HorizontalAlignment = -4108
        for col, text in zip(BLOCK["cols"], BLOCK_HEADERS):
            h = ws.Range(f"{col}{BLOCK['head_row']}")
            h.Value = text
            _copy_look(head_src, h)
            h.WrapText = True
            h.VerticalAlignment = -4107               # bottom: row 2 is the tall title row
            _note(h, BLOCK_NOTES.get(col))
        for i in range(BLOCK["last"] - BLOCK["first"] + 1):
            r = BLOCK["first"] + i
            for col, f in block_formulas(i).items():
                c = ws.Range(f"{col}{r}")
                c.Formula = f
                _copy_look(body_src, c)
                if col != a:
                    c.NumberFormat = "#,##0.00;\\(#,##0.00\\)"
                    c.HorizontalAlignment = -4152
            ws.Range(f"{a}{r}").ShrinkToFit = True
        for col, f in block_total_formulas().items():
            c = ws.Range(f"{col}{BLOCK['total']}")
            c.Formula = f
            _copy_look(head_src, c)
            if col != a:
                c.NumberFormat = "#,##0.00;\\(#,##0.00\\)"
                c.HorizontalAlignment = -4152
        cl, cr = ws.Range(f"{BLOCK['chart'][0]}1"), ws.Range(f"{z}1")
        top = ws.Range("A1").Top
        co, ch = _new_chart(xl, ws, CHART_MONTH, -4120, cl.Left + 4, top + 2, cr.Left + cr.Width - cl.Left - 8,
                            bottom - top - 4)
        s = ch.SeriesCollection().NewSeries()
        s.Name = "Gastado en el mes"
        s.Values = f"='{m}'!$AK${BLOCK['first']}:$AK${BLOCK['last']}"
        s.XValues = f"='{m}'!${a}${BLOCK['first']}:${a}${BLOCK['last']}"
        _style_chart(ch, "Gasto del mes por tarjeta")
        ch.HasLegend = True
        ch.Legend.Position = -4152
        ch.ChartGroups(1).DoughnutHoleSize = 58
        _paint_points(s, BLOCK["last"] - BLOCK["first"] + 1)
        xl.tick()
        log(f"  {m}: card block {a}1:{BLOCK['cols'][-1]}{BLOCK['total']}, doughnut '{CHART_MONTH}' "
            f"in {BLOCK['chart'][0]}1:{z}{BLOCK['total']}")


# ------------------------------------------------------------------ run

STEPS = ("ledger", "tarjetas", "months")


def gather(path):
    """What the plan is built from: the workbook's old lines (read through a
    copy), the card map and the statements."""
    import openpyxl
    wb = openpyxl.load_workbook(read_copy(path), data_only=True)
    ws = wb["Tarjetas"] if "Tarjetas" in wb.sheetnames else None
    table = read_lines(ws) if ws is not None else []
    old = read_old_lines(ws) if ws is not None and not find_table(ws) else []
    existing = [lb for _, lb in card_list(wb)]
    wb.close()
    return old, existing, load_card_map(), load_statements(), table


def run(path, out=None, steps=STEPS, log=print):
    """Apply the steps to `path` (written to `out`, default in place, after a
    backup in BACKUPS/). Returns the output path."""
    out = out or path
    old, existing, card_map, statements, table = gather(path)
    if table:
        # The new table is the record now: re-running never re-plans it.
        cards = []
        for ln in table:
            if not cards or cards[-1]["label"] != ln["label"]:
                cards.append({"label": ln["label"], "owner": ln["owner"], "lines": []})
            cards[-1]["lines"].append({"currency": ln["currency"]})
    else:
        cards = plan_cards(old, card_map, statements)
    labels = existing or list_labels(cards)
    log(f"Cards ({len(cards)}{', from the Tarjetas table' if table else ''}): " + "; ".join(
        f"{c['label']} [{c['owner'] or '?'}; {', '.join(ln['currency'] for ln in c['lines'])}]" for c in cards))

    work = tempfile.mkdtemp(prefix="ymir_cards_")
    edit = os.path.join(work, "edit.xlsx")
    shutil.copy2(read_copy(path), edit)
    with Excel(edit, log=log) as xl:
        xl.app.Calculation = -4135                   # manual while editing
        if "ledger" in steps:
            log("Ledger column and card list:")
            apply_list(xl, labels, log)
            apply_ledger(xl, log)
        if "tarjetas" in steps:
            log("Tarjetas sheet:")
            apply_tarjetas(xl, cards, log)
        if "months" in steps:
            log("Card block in each month:")
            apply_months(xl, log)
        first = xl.wb.Worksheets(MONTHS[0])
        first.Activate()
        xl.save()
    if os.path.abspath(out) == os.path.abspath(path):
        kept = backup(path)
        log(f"  kept the file before the redesign: {kept}")
    shutil.copy2(edit, out)
    shutil.rmtree(work, ignore_errors=True)
    log(f"Wrote {out}")
    return out


def backup(path):
    """A copy in BACKUPS/ named outside build_data's 10-slot rotation."""
    folder = ymir_paths.backups_dir()
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, f"PRE-CARDS {dt.datetime.now():%Y-%m-%d %H%M%S} {os.path.basename(path)}")
    shutil.copy2(path, dest)
    return dest


# ------------------------------------------------------------------ what the redesign owns
# new_year.py's compare sets these apart when only the new file carries the
# redesign (the year it is first made), and checks them with check() instead.


def has_redesign(wb):
    """True when a workbook (openpyxl) carries the card list (2027 on)."""
    return bool(card_list(wb))


def owns(sheet, coord, value=None):
    """True for a cell the redesign writes: the whole of Tarjetas, a month's
    TARJETA header and card block, Categorias' TARJETAS list and its how-to."""
    from openpyxl.utils.cell import coordinate_from_string, column_index_from_string
    if sheet == "Tarjetas":
        return True
    col, row = coordinate_from_string(coord)
    if sheet in MONTHS:
        if coord == f"{LEDGER_CARD_COL}{LEDGER_HEADER_ROW}":
            return True
        lo, hi = (column_index_from_string(c) for c in (BLOCK["cols"][0], BLOCK["cols"][-1]))
        return lo <= column_index_from_string(col) <= hi and row <= BLOCK["total"]
    if sheet == LIST_SHEET:
        return col == LIST_COL or norm(value) == norm(LIST_HOWTO)
    return False


def owns_validation(sheet, dv):
    """dv as new_year._sheet_facts lists it: (sqref, type, formula1, formula2)."""
    return sheet in MONTHS and dv[2] == LIST_NAME


def owned_merges(sheet):
    return {f"{BLOCK['cols'][0]}{BLOCK['title_row']}:{BLOCK['cols'][-1]}{BLOCK['title_row']}"} \
        if sheet in MONTHS else set()


def charts_added(sheet):
    return 2 if sheet == "Tarjetas" else 1 if sheet in MONTHS else 0


def names_added():
    return {LIST_NAME}


# ------------------------------------------------------------------ check


def check(path):
    """[(ok, message)] for a redesigned workbook, read through a copy."""
    import openpyxl
    res = []

    def ok(cond, msg):
        res.append((bool(cond), msg))

    copy = read_copy(path)
    wf = openpyxl.load_workbook(copy)
    wv = openpyxl.load_workbook(copy, data_only=True)
    labels = [lb for _, lb in card_list(wf)]
    ok(labels and labels[-1] == CASH_LABEL and len(set(labels)) == len(labels),
       f"{LIST_NAME} list: {labels}")
    names = {n: d.attr_text for n, d in wf.defined_names.items()}
    ok(names.get(LIST_NAME) == LIST_FORMULA[1:], f"name {LIST_NAME}")
    for m in MONTHS:
        ws = wf[m]
        has = ledger_has_card_column(ws)
        dv = [d for d in ws.data_validations.dataValidation
              if d.formula1 == LIST_NAME and f"{LEDGER_CARD_COL}{LEDGER_FIRST}" in str(d.sqref)]
        ok(has and dv, f"{m}: TARJETA column with the {LIST_NAME} dropdown")
        stray = [f"{m}!{LEDGER_CARD_COL}{r}" for r in range(LEDGER_FIRST, LEDGER_LAST + 1)
                 if wv[m][f"{LEDGER_CARD_COL}{r}"].value not in (None, "")
                 and wv[m][f"{LEDGER_CARD_COL}{r}"].value not in labels]
        ok(not stray, f"{m}: every TARJETA value is on the list" + (f" -- {stray[:5]}" if stray else ""))
    if "Tarjetas" in wf.sheetnames and find_table(wf["Tarjetas"]):
        res += check_tarjetas(wf, wv, labels)
    if any(month_block_found(wf[m]) for m in MONTHS):
        res += check_months(wf, wv)
    errors = [f"{ws.title}!{c.coordinate}" for ws in wv.worksheets if ws.title in ("Tarjetas", *MONTHS)
              for row in ws.iter_rows() for c in row if is_error(c.value)
              and (ws.title == "Tarjetas" or c.column >= 36)]
    ok(not errors, "no #REF!/#VALUE!/#NAME?/#N/A in what the redesign owns"
       + (f" -- {errors[:5]}" if errors else ""))
    return res


ERRORS = ("#REF!", "#VALUE!", "#NAME?", "#N/A", "#DIV/0!", "#NUM!", "#NULL!", "#SPILL!", "#CALC!")


def is_error(v):
    return isinstance(v, str) and v in ERRORS


def _formula(v):
    """A cell's formula as text, without the file's _xlfn. prefixes."""
    t = v if isinstance(v, str) else getattr(v, "text", None)
    if not isinstance(t, str) or not t.startswith("="):
        return None
    return t.replace("_xlfn.", "")


def month_block_found(ws):
    """True when a month sheet (openpyxl) carries the card block."""
    return norm(ws[f"{BLOCK['cols'][0]}{BLOCK['head_row']}"].value) == BLOCK_HEADERS[0]


def check_tarjetas(wf, wv, labels):
    res = []

    def ok(cond, msg):
        res.append((bool(cond), msg))

    ws, vs = wf["Tarjetas"], wv["Tarjetas"]
    hr, heads = find_table(ws)
    ok(hr == TABLE_HEADER_ROW and all(norm(ws[f"{c}{hr}"].value) == h for c, h, _, _ in COLUMNS),
       f"Tarjetas: header row {hr} with {len(COLUMNS)} columns in place")
    lines = read_lines(vs)
    ok(lines, f"Tarjetas: {len(lines)} lines")
    cards = [lb for lb in labels if lb != CASH_LABEL]
    table_labels = {ln["label"] for ln in lines}
    ok(set(cards) <= table_labels and table_labels <= set(cards),
       "Tarjetas: one card per TARJETAS label, and no other"
       + ("" if set(cards) == table_labels else f" -- list {sorted(set(cards) ^ table_labels)}"))
    bad = []
    for r in range(TABLE_FIRST, TABLE_LAST + 1):
        for col, f in line_formulas(r).items():
            if _formula(ws[f"{col}{r}"].value) != f:
                bad.append(f"{col}{r}")
        for col, (_, f) in HELPERS.items():
            if _formula(ws[f"{col}{r}"].value) != f.format(r=r):
                bad.append(f"{col}{r}")
    for cur, row in TOTAL_ROWS.items():
        for col, f in total_formulas(cur).items():
            if _formula(ws[f"{col}{row}"].value) != f:
                bad.append(f"{col}{row}")
    ok(not bad, "Tarjetas: every line, total and chart helper has its formula" + (f" -- {bad[:6]}" if bad else ""))
    blank_in_zero_out = [f"I{ln['row']}" for ln in lines if ln["statementBalance"] is None
                         and ln["balance"] not in (None, "")]
    known = [f"I{ln['row']}" for ln in lines if isinstance(ln["statementBalance"], (int, float))
             and not isinstance(ln["balance"], (int, float))]
    ok(not blank_in_zero_out and not known,
       "Tarjetas: a balance only where a statement gives one" + (f" -- {(blank_in_zero_out + known)[:5]}"
                                                                 if blank_in_zero_out or known else ""))
    sheet_names = {n: d.attr_text for n, d in ws.defined_names.items()}
    ok(all(sheet_names.get(n) == name_formula(n)[1:] for n in CHART_NAMES),
       f"Tarjetas: chart names {', '.join(CHART_NAMES)}")
    ok(len(ws._charts) == 2, f"Tarjetas: {len(ws._charts)} charts (% de uso, balance en pesos)")
    dvs = {str(d.sqref): d.formula1 for d in ws.data_validations.dataValidation}
    ok(dvs.get(f"Y{TABLE_FIRST}:Y{TABLE_LAST}") == "PF_Deudas", "Tarjetas: Categoría de pago from PF_Deudas")
    return res


def check_months(wf, wv):
    res = []
    for m in MONTHS:
        ws, vs = wf[m], wv[m]
        bad = [f"{col}{BLOCK['first'] + i}" for i in range(BLOCK["last"] - BLOCK["first"] + 1)
               for col, f in block_formulas(i).items()
               if _formula(ws[f"{col}{BLOCK['first'] + i}"].value) != f]
        bad += [f"{col}{BLOCK['total']}" for col, f in block_total_formulas().items()
                if col != BLOCK["cols"][0] and _formula(ws[f"{col}{BLOCK['total']}"].value) != f]
        shown = [vs[f"{BLOCK['cols'][0]}{BLOCK['first'] + i}"].value
                 for i in range(BLOCK["last"] - BLOCK["first"] + 1)]
        res.append((month_block_found(ws) and not bad and len(ws._charts) == 5,
                    f"{m}: card block at {BLOCK['cols'][0]}1 ({len([s for s in shown if s])} cards), "
                    f"{len(ws._charts)} charts" + (f" -- formulas differ: {bad[:4]}" if bad else "")))
    return res


def report(results, log=print):
    for good, msg in results:
        log(f"  {'ok  ' if good else 'FAIL'} {msg}")
    bad = sum(1 for good, _ in results if not good)
    log(f"  {len(results) - bad}/{len(results)} checks pass" + ("" if not bad else f", {bad} FAIL"))
    return bad == 0


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if len(sys.argv) >= 2 and sys.argv[1] == "check":
        cp = argparse.ArgumentParser(prog="redesign_cards.py check")
        cp.add_argument("file")
        sys.exit(0 if report(check(cp.parse_args(sys.argv[2:]).file)) else 1)
    ap = argparse.ArgumentParser(description="The credit-card redesign (see the docstring).")
    ap.add_argument("year", type=int, nargs="?", help="the workbook's year, e.g. 2027")
    ap.add_argument("--file", help="a workbook by path instead of by year")
    ap.add_argument("--out", help="write here instead of in place")
    ap.add_argument("--steps", default=",".join(STEPS), help=f"comma-separated, of {', '.join(STEPS)}")
    a = ap.parse_args()
    path = a.file or (ymir_paths.workbook_for_year(a.year) if a.year else None)
    if not path or not os.path.exists(path):
        ap.error("name a year whose workbook exists, or --file")
    if (ymir_paths.workbook_year(path) or 9999) < 2027 and not a.out:
        ap.error(f"{os.path.basename(path)} is before 2027; its layout stays as it is (use --out for a copy)")
    steps = [s.strip() for s in a.steps.split(",") if s.strip()]
    bad = [s for s in steps if s not in STEPS]
    if bad:
        ap.error(f"unknown step(s): {bad}")
    out = run(path, a.out, steps)
    print("\nChecking:")
    sys.exit(0 if report(check(out)) else 1)


if __name__ == "__main__":
    main()
