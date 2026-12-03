# -*- coding: utf-8 -*-
"""
Tests for the credit-card redesign (redesign_cards.py) and for the parts of
the write path that know about it: the TARJETA column in a plan (write.py),
and the gates that check a card label and leave shares and dates out of
"every total moved by exactly the amount" (write_gates.py). Excel is not
needed: the workbooks are small ones made on the spot, and nothing real is
read or written:

    python3 SRC/etl/test_redesign_cards.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import datetime as dt
import os
import shutil
import sys
import tempfile
import unittest

import openpyxl

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(os.path.dirname(HERE))]
import redesign_cards as rc  # noqa: E402
import write  # noqa: E402
import write_gates  # noqa: E402


def old(name, bank, currency, limit, balance, cut, due, minimum, rate=0.6, row=8):
    return {"row": row, "name": name, "bank": bank, "currency": currency, "limit": limit, "balance": balance,
            "cut": cut, "due": due, "minimum": minimum, "rate": rate}


OLD = [old("Jetblue", "Popular", "USD", 1000, 400.00, 10, 4, 50.00),
       old("Mastercard 1", "Qik", "DOP", 100000, 30000.00, 15, 10, 0),
       old("Jetblue", "Popular", "DOP", 30000, 15000.00, 10, 4, 1200.00),
       old("Mastercard 2", "Qik", "DOP", 25000, 20000.00, 25, 21, 1500),
       old("Visa Mi Pais", "BHD", "DOP", 15000, 16000, 7, 1, 5600.0),
       old("Visa Mi Pais", "BHD", "USD", 1200, 30.00, 7, 1, 3.0),
       old("Visa Premia", "BHD", "DOP", 40000, 0, 7, 1, 0),
       old("Visa Premia", "BHD", "USD", 1000, 0, 7, 1, 0)]
CARD_MAP = [{"bank": "Qik", "last4": "1111", "cycle": "qik", "owner": "Ana"},
            {"bank": "BHD", "last4": "2222", "cycle": "premia", "owner": "Ana"},
            {"bank": "Qik", "last4": "3333", "cycle": "off", "owner": "Beto"}]


def statement(bank, card, cut, due, **currencies):
    return {"bank": bank, "card": card, "cut": cut, "due": due,
            "currencies": {c: {"previous": "0.00", "closing": f"{v[0]:.2f}", "minimum": f"{v[1]:.2f}",
                               "limit": f"{v[2]:.2f}"} for c, v in currencies.items()}}


STATEMENTS = {("BHD", "2222"): statement("BHD", "2222", "2026-10-07", "2026-11-02",
                                         DOP=(17000.00, 500.00, 40000), USD=(250.00, 7.50, 1000)),
              ("Qik", "1111"): statement("Qik", "1111", "2026-10-15", "2026-11-10", DOP=(33000.00, 1000.00, 100000)),
              ("Qik", "3333"): statement("Qik", "3333", "2026-10-25", "2026-11-20", DOP=(21000.00, 3700.00, 25000))}


def by_label(cards):
    return {c["label"]: c for c in cards}


class PlanTest(unittest.TestCase):

    def test_labels_are_bank_and_last_four_or_bank_and_name(self):
        self.assertEqual(rc.card_label("Qik", "Mastercard 1", "1111"), "Qik ···1111")
        self.assertEqual(rc.card_label("APAP", "Visa Gold", None), "APAP Visa Gold")

    def test_each_statement_finds_its_old_line_and_its_owner(self):
        cards = by_label(rc.plan_cards(OLD, CARD_MAP, STATEMENTS))
        self.assertEqual(cards["Qik ···1111"]["name"], "Mastercard 1")
        self.assertEqual(cards["BHD ···2222"]["name"], "Visa Premia")   # not Mi Pais: the limit decides
        self.assertEqual(cards["Qik ···3333"]["name"], "Mastercard 2")  # the cut day decides
        self.assertEqual(cards["Qik ···3333"]["owner"], "Beto")
        self.assertEqual(cards["BHD ···2222"]["owner"], "Ana")

    def test_a_statement_fills_its_lines_and_never_invents_the_rest(self):
        premia = by_label(rc.plan_cards(OLD, CARD_MAP, STATEMENTS))["BHD ···2222"]
        self.assertEqual([ln["currency"] for ln in premia["lines"]], ["DOP", "USD"])
        dop = premia["lines"][0]
        self.assertEqual((dop["limit"], dop["cutDay"], dop["dueDay"]), (40000, 7, 2))
        self.assertEqual(dop["statement"], {"cut": dt.date(2026, 10, 7), "due": dt.date(2026, 11, 2),
                                            "balance": 17000.00, "minimum": 500.00})
        self.assertEqual(dop["rate"], 0.6)                       # carried from the old sheet, and said so
        self.assertIn("Tasa: la de la hoja de 2026", dop["note"])
        self.assertIn("Pago para no generar intereses: el estado leído no lo trae", dop["note"])
        self.assertNotIn("noInterest", dop)

    def test_a_card_without_a_statement_keeps_its_terms_and_notes_its_old_balance(self):
        mi_pais = by_label(rc.plan_cards(OLD, CARD_MAP, STATEMENTS))["BHD Visa Mi Pais"]
        dop = mi_pais["lines"][0]
        self.assertIsNone(dop["statement"])
        self.assertEqual((dop["limit"], dop["cutDay"], dop["dueDay"]), (15000, 7, 1))
        self.assertTrue(dop["note"].startswith(rc.NO_STATEMENT))
        self.assertIn("balance RD$16,000.00", dop["note"])
        self.assertIsNone(mi_pais["owner"])
        self.assertIsNone(mi_pais["last4"])

    def test_cards_in_the_ledger_come_first_and_the_retired_one_last(self):
        labels = rc.list_labels(rc.plan_cards(OLD, CARD_MAP, STATEMENTS))
        self.assertEqual(labels[:2], ["Qik ···1111", "BHD ···2222"])
        self.assertEqual(labels[2], "Qik ···3333")
        self.assertEqual(labels[-2:], ["Popular Jetblue", rc.CASH_LABEL])

    def test_two_statements_claiming_one_line_tie_neither(self):
        sts = {("Qik", "1111"): STATEMENTS[("Qik", "1111")],
               ("Qik", "9999"): statement("Qik", "9999", "2026-10-15", "2026-11-10", DOP=(5.0, 1.0, 100000))}
        cards = by_label(rc.plan_cards(OLD, CARD_MAP, sts))
        self.assertIn("Qik Mastercard 1", cards)               # untied, by its name
        self.assertIn("Qik ···1111", cards)                    # each statement becomes a card of its own
        self.assertIn("Qik ···9999", cards)

    def test_a_card_only_in_the_map_gets_a_blank_line(self):
        cards = by_label(rc.plan_cards([], [{"bank": "Qik", "last4": "7777", "cycle": "qik", "owner": "Ana"}], {}))
        line = cards["Qik ···7777"]["lines"][0]
        self.assertEqual((line["currency"], line["limit"], line["statement"]), ("DOP", None, None))
        self.assertEqual(line["note"], rc.NO_STATEMENT + ".")


def new_layout_book():
    """A workbook with the redesign's card list, ledger column and table."""
    wb = openpyxl.Workbook()
    wb.active.title = "Categorias"
    cat = wb["Categorias"]
    cat["A1"], cat["A2"] = "GASTOS", "🛒 Supermercado"
    cat["J1"] = rc.LIST_HEADER
    for i, label in enumerate(["Qik ···1111", "BHD ···2222", rc.CASH_LABEL], 2):
        cat[f"J{i}"] = label
    t = wb.create_sheet("Tarjetas")
    for col, header, _, _ in rc.COLUMNS:
        t[f"{col}{rc.TABLE_HEADER_ROW}"] = header
    r = rc.TABLE_FIRST
    for label, bank, last4, cur in (("Qik ···1111", "Qik", "1111", "DOP"), ("BHD ···2222", "BHD", 2222, "DOP"),
                                    ("BHD ···2222", "BHD", "2222", "USD"), ("APAP Visa Gold", "APAP", None, "DOP")):
        t[f"B{r}"], t[f"D{r}"], t[f"E{r}"], t[f"G{r}"] = label, bank, last4, cur
        r += 1
    t["B38"] = "Total RD$"
    ws = wb.create_sheet("Oct")
    ws["K31"] = rc.LEDGER_CARD_HEADER
    return wb


class LayoutTest(unittest.TestCase):

    def test_the_new_table_is_read_by_its_headers(self):
        wb = new_layout_book()
        lines = rc.read_lines(wb["Tarjetas"])
        self.assertEqual([(ln["label"], ln["currency"], ln["last4"]) for ln in lines],
                         [("Qik ···1111", "DOP", "1111"), ("BHD ···2222", "DOP", "2222"),
                          ("BHD ···2222", "USD", "2222"), ("APAP Visa Gold", "DOP", None)])
        self.assertEqual(rc.card_labels(wb), {("Qik", "1111"): "Qik ···1111", ("BHD", "2222"): "BHD ···2222"})
        self.assertEqual(rc.card_list(wb), [("J2", "Qik ···1111"), ("J3", "BHD ···2222"), ("J4", rc.CASH_LABEL)])
        self.assertTrue(rc.ledger_has_card_column(wb["Oct"]))

    def test_the_old_layout_has_no_table_and_no_list(self):
        wb = openpyxl.Workbook()
        wb.active.title = "Tarjetas"
        wb["Tarjetas"]["B7"], wb["Tarjetas"]["C7"] = "Tarjeta", "Banco"
        wb.create_sheet("Categorias")["A1"] = "GASTOS"
        self.assertEqual(rc.read_lines(wb["Tarjetas"]), [])
        self.assertEqual(rc.card_labels(wb), {})
        self.assertEqual(rc.card_list(wb), [])
        self.assertFalse(rc.ledger_has_card_column(wb.create_sheet("Oct")))

    def test_the_old_sheet_is_read_line_by_line(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        for c, h in zip("BCDEFGHIJ", ["Tarjeta", "Banco", "Moneda", "Límite", "Balance", "Día de corte",
                                      "Día de pago", "Mínimo", "Tasa anual"]):
            ws[f"{c}7"] = h
        ws["B8"], ws["C8"], ws["D8"], ws["E8"], ws["G8"] = "Visa Premia", "BHD", "DOP", 40000, 7
        ws["B23"] = "Totales"
        lines = rc.read_old_lines(ws)
        self.assertEqual(len(lines), 1)
        self.assertEqual((lines[0]["name"], lines[0]["bank"], lines[0]["limit"], lines[0]["cut"]),
                         ("Visa Premia", "BHD", 40000, 7))


class IntakeReadTest(unittest.TestCase):

    def test_the_intake_reads_the_column_the_list_and_the_labels(self):
        import intake
        from build_data import MONTHS
        tmp = tempfile.mkdtemp()
        try:
            wb = new_layout_book()
            for m in MONTHS:
                ws = wb[m] if m in wb.sheetnames else wb.create_sheet(m)
                ws["K31"] = rc.LEDGER_CARD_HEADER
                ws["L14"] = ws["S14"] = "Categoría"           # the blocks, rows 15-39 (block_layout.py)
                for c in "NPUW":
                    ws[f"{c}40"] = f"=SUM({c}15:{c}39)"
            wb["Oct"]["B32"], wb["Oct"]["E32"], wb["Oct"]["K32"] = "🛒 Supermercado", 50, "Qik ···1111"
            path = os.path.join(tmp, "Financial 2027.xlsx")
            wb.save(path)                                     # a made-up file, not the workbook
            book = intake.read_book(path)
            self.assertEqual(book["card_list"], ["Qik ···1111", "BHD ···2222", rc.CASH_LABEL])
            self.assertEqual(book["card_labels"][("BHD", "2222")], "BHD ···2222")
            self.assertTrue(book["sheets"]["Ene"]["card_col"])
            self.assertEqual(book["sheets"]["Oct"]["rows"][32]["K"], "Qik ···1111")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class WritePathTest(unittest.TestCase):

    def test_a_card_op_counts_as_a_set_and_moves_no_ledger_check(self):
        cells = {(r, c): None for r in range(32, 40) for c in (2, 5)}
        blocks = {"🛒 Supermercado": [("P15", 32, 270)]}
        ops = [{"op": "set", "cell": "Oct!B32", "category": "🛒 Supermercado"},
               {"op": "set", "cell": "Oct!E32", "number": 100},
               {"op": "set", "cell": "Oct!K32", "card": "Qik ···1111"}]
        write.check_ledger(ops, {"Oct": (cells, blocks)})       # raises nothing

    def test_the_gates_know_shares_and_dates_from_totals(self):
        tmp = tempfile.mkdtemp()
        try:
            wb = new_layout_book()
            t = wb["Tarjetas"]
            t["K23"] = "=I23/H23"
            t["K23"].number_format = "0.0%"
            t["N23"] = "=TODAY()+3"
            t["O23"] = "=N23-TODAY()"
            t["O23"].number_format = '0 "días"'
            t["Q23"] = dt.datetime(2026, 10, 15)
            t["Q23"].number_format = "dd/mm/yyyy"
            t["I23"] = "=S23+N(W23)"
            path = os.path.join(tmp, "book.xlsx")
            wb.save(path)                                     # a made-up file, not the workbook
            got = write_gates.derived(path, {("Tarjetas", a) for a in ("K23", "N23", "O23", "Q23", "I23")})
            self.assertEqual(got, {("Tarjetas", "K23"), ("Tarjetas", "N23"), ("Tarjetas", "O23"),
                                   ("Tarjetas", "Q23")})
            self.assertEqual(write_gates.card_strings(path), {"Qik ···1111", "BHD ···2222", rc.CASH_LABEL})
            wb2 = openpyxl.Workbook()
            wb2.active.title = "Categorias"
            p2 = os.path.join(tmp, "old.xlsx")
            wb2.save(p2)
            self.assertIsNone(write_gates.card_strings(p2))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TarjetasSheetTest(unittest.TestCase):
    """The new Tarjetas table's formulas and typed inputs (step tarjetas)."""

    def test_a_missing_figure_stays_blank_through_every_formula(self):
        f = rc.line_formulas(23)
        self.assertEqual(f["I"], '=IF(ISNUMBER($S23),$S23+N($W23)-N($X23),"")')
        self.assertTrue(f["J"].startswith('=IF(AND(ISNUMBER($H23),ISNUMBER($I23))'))
        self.assertIn('IF($H23>0,$I23/$H23,"")', f["K"])
        self.assertIn("TODAY()", f["O"])

    def test_charges_since_the_cut_add_up_every_month_by_card_in_pesos_only(self):
        w = rc.charges_formula(30)
        self.assertTrue(w.startswith('=IF(AND($G30="DOP",ISNUMBER($Q30)),'))
        for m in ("Ene", "Jun", "Dic"):
            self.assertIn(f"SUMIFS({m}!$E$32:$E$270,{m}!$K$32:$K$270,$B30,{m}!$F$32:$F$270,\">\"&$Q30,"
                          f"{m}!$H$32:$H$270,\"<>*US$*\")", w)
        self.assertEqual(w.count("SUMIFS("), 12)

    def test_the_next_due_date_is_the_statements_then_the_due_day(self):
        n = rc.next_due_formula(24)
        self.assertTrue(n.startswith("=IF(AND(ISNUMBER($R24),$R24>=TODAY()),$R24,IF(ISNUMBER($M24),"))
        self.assertIn("MIN($M24,DAY(EOMONTH(TODAY(),1)))", n)          # a 31 in a short month

    def test_totals_keep_currencies_apart_and_share_only_known_balances(self):
        t = rc.total_formulas("USD")
        self.assertEqual(t["I"], '=SUMIFS($I$23:$I$36,$G$23:$G$36,"USD")')
        self.assertIn("ISNUMBER($I$23:$I$36)", t["K"])
        self.assertTrue(t["K"].startswith(f"=IFERROR(I{rc.TOTAL_ROWS['USD']}/SUMPRODUCT("))

    def test_chart_helpers_use_aggregate_and_offset_never_a_spill(self):
        for _, f in rc.HELPERS.values():
            self.assertNotIn("FILTER", f.upper())
            self.assertNotIn("SORT", f.upper())
        self.assertIn("AGGREGATE(15,6,", rc.HELPERS["AB"][1])
        self.assertEqual(rc.name_formula("PF_BalanceTarjetas"),
                         "=OFFSET(Tarjetas!$AG$23,0,0,MAX(1,COUNT(Tarjetas!$AE$23:$AE$36)),1)")

    def test_a_statement_line_is_typed_and_its_gaps_say_why(self):
        premia = by_label(rc.plan_cards(OLD, CARD_MAP, STATEMENTS))["BHD ···2222"]
        vals, why = rc.line_inputs(premia, premia["lines"][0])
        self.assertEqual((vals["statementBalance"], vals["minimum"], vals["statementCut"]),
                         (17000.00, 500.00, dt.date(2026, 10, 7)))
        self.assertIsNone(vals["noInterestPayment"])
        self.assertIn("no lo trae", why["noInterestPayment"])
        self.assertNotIn("statementBalance", why)
        self.assertEqual(set(vals) - set(rc.INPUT_FIELDS), set())        # inputs only

    def test_a_line_without_statement_types_no_balance_and_notes_each_gap(self):
        mi_pais = by_label(rc.plan_cards(OLD, CARD_MAP, STATEMENTS))["BHD Visa Mi Pais"]
        vals, why = rc.line_inputs(mi_pais, mi_pais["lines"][0])
        for f in ("statementBalance", "minimum", "statementCut", "statementDue"):
            self.assertIsNone(vals[f])
            self.assertTrue(why[f].startswith(rc.NO_STATEMENT))
        self.assertIn("RD$16,000.00", why["statementBalance"])          # the 2026 figure, in the note only
        self.assertIn("owner", why)
        self.assertIn("last4", why)
        self.assertEqual(vals["limit"], 15000)

    def test_every_label_and_header_is_spanish(self):
        for _, header, _, _ in rc.COLUMNS:
            self.assertNotRegex(header, r"\b(Card|Balance due|Limit|Owner)\b")
        self.assertEqual(rc.BLOCK_HEADERS, ("Tarjeta", "Gastado en el mes", "Pagado en el mes", "Disponible hoy"))


class MonthBlockTest(unittest.TestCase):

    def test_each_row_follows_the_list_and_adds_up_the_ledger_by_card(self):
        f = rc.block_formulas(0)
        self.assertEqual(f["AJ"], '=IF(Categorias!$J$2="","",Categorias!$J$2)')
        self.assertEqual(f["AK"], '=IF($AJ4="","",SUMIFS($E$32:$E$270,$K$32:$K$270,$AJ4))')
        self.assertEqual(rc.block_formulas(6)["AJ"], '=IF(Categorias!$J$8="","",Categorias!$J$8)')

    def test_payments_stay_blank_until_a_pay_category_is_chosen(self):
        al = rc.block_formulas(2)["AL"]
        self.assertIn('IF(INDEX(Tarjetas!$Y$23:$Y$36,MATCH($AJ6,Tarjetas!$B$23:$B$36,0))="",""', al)
        self.assertIn("SUMIF($Z$27:$Z$33,", al)
        self.assertIn("$AD$27:$AD$33", al)

    def test_available_is_the_peso_line_of_the_card(self):
        am = rc.block_formulas(1)["AM"]
        self.assertIn('(Tarjetas!$G$23:$G$36="DOP")', am)
        self.assertIn("INDEX(Tarjetas!$J$23:$J$36,", am)
        self.assertEqual(rc.block_total_formulas()["AM"], '=IF(COUNT(AM4:AM10)=0,"",SUM(AM4:AM10))')


def table_book(balance=33000.00, limit=100000):
    """new_layout_book with figures on its first line, as Excel would cache them."""
    wb = new_layout_book()
    t = wb["Tarjetas"]
    t["H23"], t["I23"], t["L23"], t["M23"], t["S23"], t["T23"] = limit, balance, 15, 10, 33000.00, 1000.00
    t["H24"], t["L24"], t["M24"] = 40000, 7, 2
    return wb


class GatesAndReconcileTest(unittest.TestCase):

    def test_the_gates_compare_only_the_inputs_of_the_new_table(self):
        a, b = write_gates.card_inputs(table_book()), write_gates.card_inputs(table_book(balance=34000))
        self.assertEqual(a, b)                                     # a charge moves the balance by itself
        self.assertNotEqual(a, write_gates.card_inputs(table_book(limit=120000)))
        self.assertNotIn("balance", a[0])
        self.assertEqual(a[0]["label"], "Qik ···1111")

    def test_the_gates_still_compare_every_figure_of_the_old_sheet(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Tarjetas"
        for c, h in zip("BCDEF", ["Tarjeta", "Banco", "Moneda", "Límite", "Balance"]):
            ws[f"{c}7"] = h
        ws["B8"], ws["C8"], ws["D8"], ws["E8"], ws["F8"] = "Visa Premia", "BHD", "DOP", 40000, 10
        self.assertEqual(write_gates.card_inputs(wb)[0]["balance"], 10)

    def test_reconcile_reads_both_layouts(self):
        import reconcile
        new = reconcile.tarjetas(table_book())
        self.assertEqual((new[0]["card"], new[0]["last4"], new[0]["cut"], new[0]["statementBalance"]),
                         ("Qik ···1111", "1111", 15, 33000.00))
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Tarjetas"
        ws["B9"], ws["C9"], ws["D9"], ws["E9"], ws["F9"], ws["G9"] = "Mastercard 1", "Qik", "DOP", 100000, 5.0, 15
        old_rows = reconcile.tarjetas(wb)
        self.assertEqual((old_rows[0]["card"], old_rows[0]["cut"], old_rows[0]["balance"]), ("Mastercard 1", 15, 5.0))

    def test_reconcile_finds_the_line_by_its_last_four(self):
        import reconcile
        rows = reconcile.tarjetas(table_book())
        st = STATEMENTS[("Qik", "1111")]
        self.assertEqual(reconcile.tarjetas_row(rows, st, "DOP")["row"], 23)
        other = dict(st, card="9999")
        self.assertIsNone(reconcile.tarjetas_row(rows, other, "DOP"))   # 23 is ···1111's, never 9999's
        apap = {"bank": "APAP", "card": "4444", "cut": "2026-10-19", "due": "2026-11-10",
                "currencies": {"DOP": {"limit": "58000.00"}}}
        self.assertEqual(reconcile.tarjetas_row(rows, apap, "DOP")["row"], 26)    # no last four: bank and cut


class ParserTest(unittest.TestCase):
    """build_data.read_cards on both layouts (Phase 5d)."""

    def test_the_new_table_keeps_the_old_shape_and_adds_the_new_fields(self):
        import build_data as bd
        wb = table_book()
        t = wb["Tarjetas"]
        t["C23"], t["F23"], t["J23"], t["K23"], t["V23"] = "Mastercard 1", "Ana", 80000.00, 0.29993, 0.6
        t["Q23"], t["R23"] = dt.datetime(2026, 10, 15), dt.datetime(2026, 11, 10)
        ene = wb.create_sheet("Ene")
        ene["K31"] = rc.LEDGER_CARD_HEADER
        ene["E32"], ene["K32"] = 2500, "Qik ···1111"
        ene["E33"], ene["K33"] = 100.5, "Qik ···1111"
        wb["Oct"]["E40"], wb["Oct"]["K40"] = 70, "BHD ···2222"
        cards = bd.read_card_table(wb, t, today=dt.date(2026, 11, 1))
        qik = cards[0]
        old_shape = {"name", "isExample", "bank", "limit", "balance", "cutDay", "dueDay", "minimum", "apr",
                     "currency"}
        self.assertTrue(old_shape <= set(qik))
        self.assertEqual((qik["name"], qik["bank"], qik["limit"], qik["balance"], qik["currency"]),
                         ("Mastercard 1", "Qik", 100000, 33000.00, "DOP"))
        self.assertEqual((qik["label"], qik["last4"], qik["owner"], qik["available"], qik["utilization"]),
                         ("Qik ···1111", "1111", "Ana", 80000.00, 0.3))
        self.assertEqual((qik["statementCut"], qik["statementDue"], qik["nextDue"], qik["daysToDue"]),
                         ("2026-10-15", "2026-11-10", "2026-11-10", 9))
        self.assertEqual(qik["spendByMonth"], {"Ene": 2600.5})
        premia = cards[1:3]
        self.assertEqual(premia[0]["spendByMonth"], {"Oct": 70})
        self.assertIsNone(premia[1]["spendByMonth"])              # the dollar line: counted once, on pesos
        self.assertEqual(premia[0]["name"], "BHD ···2222")         # no name typed: the label
        self.assertIsNone(premia[0]["balance"])                   # unknown, never 0
        self.assertIsNone(premia[0]["available"])

    def test_read_cards_picks_the_layout(self):
        import build_data as bd
        self.assertEqual(bd.read_cards(table_book())[0]["label"], "Qik ···1111")
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Tarjetas"
        for c, h in zip("BCDE", ["Tarjeta", "Banco", "Moneda", "Límite"]):
            ws[f"{c}7"] = h
        ws["B8"], ws["C8"], ws["D8"], ws["E8"] = "Visa Premia", "BHD", "DOP", 40000
        self.assertEqual(bd.read_cards(wb), [{"name": "Visa Premia", "isExample": False, "bank": "BHD",
                                              "limit": 40000, "currency": "DOP"}])

    def test_the_next_due_date(self):
        import build_data as bd
        today = dt.date(2027, 1, 20)
        self.assertEqual(bd.next_due(dt.date(2027, 1, 25), 10, today), dt.date(2027, 1, 25))
        self.assertEqual(bd.next_due(dt.date(2027, 1, 2), 10, today), dt.date(2027, 2, 10))
        self.assertEqual(bd.next_due(None, 31, dt.date(2027, 2, 3)), dt.date(2027, 2, 28))
        self.assertEqual(bd.next_due(None, 5, dt.date(2027, 12, 20)), dt.date(2028, 1, 5))
        self.assertIsNone(bd.next_due(None, None, today))


class OwnedTest(unittest.TestCase):
    """What new_year.py's compare sets apart the year the redesign is made."""

    def test_the_redesign_owns_its_cells_and_nothing_else(self):
        self.assertTrue(rc.owns("Tarjetas", "A1"))
        self.assertTrue(rc.owns("Ene", "K31"))
        self.assertFalse(rc.owns("Ene", "K32"))                      # the ledger is emptied, not owned
        for a in ("AJ1", "AK4", "AM11"):
            self.assertTrue(rc.owns("Dic", a))
        for a in ("AN5", "AJ12", "AI1", "Z29", "Z32"):
            self.assertFalse(rc.owns("Oct", a))                     # the pay categories stay template
        self.assertTrue(rc.owns("Categorias", "J5", "BHD ···5050"))
        self.assertTrue(rc.owns("Categorias", "H6", rc.LIST_HOWTO))
        self.assertFalse(rc.owns("Categorias", "H7", "AÑADIR: ..."))
        self.assertFalse(rc.owns("RESUMEN", "F4"))
        self.assertTrue(rc.owns_validation("Ene", ("K32:K270", "list", "PF_Tarjetas", None)))
        self.assertFalse(rc.owns_validation("Ene", ("B32:B270", "list", "PF_Categorias", None)))
        self.assertEqual(rc.owned_merges("Feb"), {"AJ1:AM1"})
        self.assertEqual((rc.charts_added("Tarjetas"), rc.charts_added("Ene"), rc.charts_added("Deudas")), (2, 1, 0))


if __name__ == "__main__":
    unittest.main()
