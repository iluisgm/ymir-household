# -*- coding: utf-8 -*-
"""
Tests for the intake (intake.py), on a made-up workbook, merchant list and
card map. Nothing real is read or written:

    python3 SRC/etl/test_intake.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import datetime as dt
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "center")]
import intake  # noqa: E402
import merchants as m  # noqa: E402
import tray  # noqa: E402
from build_data import MONTHS  # noqa: E402

SUPER, DELIVERY, ROPA = "🛒 Supermercado", "🚗 Delivery", "👗 Ropa / Accesorios"
CATEGORIAS = [SUPER, DELIVERY, ROPA, "📺 Suscripciones", "🍕 Fast Food"]
CARDS = [{"bank": "Qik", "last4": "1234", "cycle": "qik", "owner": "Ana"},
         {"bank": "BHD", "last4": "5678", "cycle": "premia", "owner": "Ana"},
         {"bank": "Qik", "last4": "4321", "cycle": "off", "owner": "Beto"}]
D = dt.date


def block(cell, actual, budget):
    return [{"cell": cell, "first": 32, "last": 274, "actual": actual, "budget": budget}]


def book():
    sheets = {s: {"rows": {}, "last": 31, "blocks": {}} for s in MONTHS}
    sheets["Oct"] = {
        "rows": {r: {"B": SUPER, "E": 100.0, "F": dt.datetime(2026, 9, 10), "H": "Nacional", "J": None}
                 for r in range(32, 51)},
        "last": 50,
        "blocks": {SUPER: block("P18", 12000.0, 20000.0), DELIVERY: block("W18", 900.0, 1000.0),
                   ROPA: block("W20", 0.0, None)}}
    sheets["Nov"]["blocks"] = {SUPER: block("P18", 0.0, 20000.0), DELIVERY: block("W18", 0.0, 1000.0)}
    return {"year": 2026, "categories": CATEGORIAS, "sheets": sheets}


def books():
    """2026 with a Dic block, and 2027 empty but for its Ene block."""
    old = book()
    old["sheets"]["Dic"]["blocks"] = {SUPER: block("P18", 1000.0, 20000.0)}
    sheets = {s: {"rows": {}, "last": 31, "blocks": {}} for s in MONTHS}
    sheets["Ene"]["blocks"] = {SUPER: block("P18", 0.0, 20000.0)}
    return {2026: old, 2027: {"year": 2027, "categories": CATEGORIAS, "sheets": sheets}}


def merchant_list():
    rows = ([(SUPER, "PedidosYa", D(2026, 9, 2))] * 4 + [(DELIVERY, "PedidosYa", D(2026, 9, 3))] * 3
            + [(SUPER, "La Sirena", D(2026, 9, 4))] * 5)
    entries = m.seed(rows)
    entries = m.add_taught(entries, m.taught("PedidosYa*Market", "PedidosYa Market", SUPER, "Ana", CATEGORIAS))
    entries = m.add_taught(entries, m.taught("SHEIN.COM", "Shein", ROPA, "Ana", CATEGORIAS, key="SHEIN"))
    return entries


def notice(amount=366.0, merchant="PedidosYa*Market", bank="Qik", card="1234", currency="DOP",
           when="2026-09-23T16:49:00-04:00", message_id="<made-up@qik.example>"):
    created = dt.datetime(2026, 9, 23, 16, 50, 12, tzinfo=intake.AST)
    return tray.card_charge(tray.ref_of(message_id), "2026-09-23T16:50:00-04:00", bank, card, amount,
                            currency, merchant, when, created=created)


def propose(n, b=None, **kw):
    kw.setdefault("windows", False)
    return intake.propose(n, b or book(), merchant_list(), CARDS, **kw)


class IntakeTest(unittest.TestCase):

    def test_a_known_merchant_becomes_a_complete_proposal(self):
        p = propose(notice())
        self.assertTrue(intake.complete(p))
        self.assertEqual((p["sheet"], p["row"], p["category"], p["concepto"]), ("Oct", 51, SUPER, "PedidosYa Market"))
        self.assertEqual(p["effect"], {"before": 12000.0, "after": 12366.0, "budget": 20000.0})
        text = intake.message(p)
        self.assertIn("💳 Qik de Ana · RD$366.00", text)
        self.assertIn("PedidosYa Market · 23 sep, 4:49 p. m.", text)
        self.assertIn("→ Oct · 🛒 Supermercado", text)
        self.assertIn("RD$12,000.00 → RD$12,366.00 de RD$20,000.00 (quedan RD$7,634.00)", text)
        self.assertIn("¿Lo agrego? Responde «sí» a este mensaje.", text)
        plan = intake.write_plan(p)
        self.assertEqual(plan["expect"], ["Oct!B51", "Oct!E51", "Oct!F51", "Oct!H51", "Oct!J51"])
        self.assertEqual(plan["moves"], 366.0)
        ops = {(o["op"], o["cell"]): o for o in plan["ops"]}
        self.assertEqual(ops[("color", "Oct!E51")]["rgb"], "417596")
        self.assertEqual(ops[("set", "Oct!F51")]["date"], "2026-09-23")
        self.assertEqual(ops[("set", "Oct!J51")]["text"], p["ref"])
        self.assertEqual(ops[("set", "Oct!B51")]["category"], SUPER)

    def test_the_card_decides_the_sheet(self):
        p = propose(notice(bank="BHD", card="5678", merchant="LA SIRENA J CONTRERAS",
                           when="2026-10-09T11:00:00-04:00"))
        self.assertEqual((p["sheet"], p["row"], p["rgb"]), ("Nov", 32, "5D7946"))

    def test_dollars_ask_the_rate_first(self):
        n = notice(bank="BHD", card="5678", currency="USD", amount=45.0, merchant="SHEIN.COM",
                   when="2026-09-15T16:08:00-04:00")
        p = propose(n)
        self.assertEqual(p["questions"], ["rate"])
        self.assertIn("Es en dólares. ¿A qué tasa lo cobró el banco?", intake.message(p))
        with self.assertRaises(intake.IntakeError):
            intake.write_plan(p)
        p = propose(n, rate=58.90)
        self.assertTrue(intake.complete(p))
        self.assertEqual(p["amount_dop"], 2650.5)
        self.assertIn("US$45.00 × 58.90 = RD$2,650.50", intake.message(p))
        self.assertEqual(intake.write_plan(p)["ops"][9]["text"], "Shein US$45.00 @ 58.90")

    def test_a_merchant_whose_category_varies_offers_the_options(self):
        p = propose(notice(merchant="PEDIDOSYA", amount=1250.0))
        self.assertEqual(p["questions"], ["category"])
        self.assertEqual(p["options"], [(SUPER, "4 de 7 veces"), (DELIVERY, "3 de 7")])
        text = intake.message(p)
        self.assertIn("1. 🛒 Supermercado (4 de 7 veces)", text)
        self.assertIn("2. 🚗 Delivery (3 de 7)", text)
        self.assertTrue(intake.complete(propose(notice(merchant="PEDIDOSYA", amount=1250.0), category=DELIVERY)))

    def test_an_unknown_merchant_is_asked_about(self):
        p = propose(notice(merchant="TIENDA XYZ"))
        self.assertEqual(p["questions"], ["category", "concepto"])
        self.assertIn("No conozco este comercio.", intake.message(p))
        self.assertEqual(propose(notice(merchant="TIENDA XYZ"), category=SUPER)["questions"], ["concepto"])
        done = propose(notice(merchant="TIENDA XYZ"), category=SUPER, concepto="Tienda XYZ")
        self.assertEqual(intake.write_plan(done)["ops"][9]["text"], "Tienda XYZ")

    def test_an_unknown_card_is_asked_about(self):
        p = propose(notice(card="9999"))
        self.assertEqual(p["questions"], ["card"])
        self.assertIn("No conozco la tarjeta Qik ···9999", intake.message(p))

    def test_a_card_not_in_the_workbook_is_named_and_asked_about(self):
        p = propose(notice(card="4321"))
        self.assertEqual(p["questions"], ["off"])
        self.assertFalse(intake.complete(p))
        text = intake.message(p)
        self.assertIn("💳 Qik de Beto · RD$366.00", text)
        self.assertIn("no está en el Financial", text)

    def test_a_cycle_in_next_years_workbook_waits(self):
        p = propose(notice(bank="BHD", card="5678", merchant="LA SIRENA", when="2026-12-10T10:00:00-04:00"))
        self.assertEqual(p["questions"], ["year"])
        self.assertIn("Ene 2027, y el libro de 2027 todavía no existe. Lo dejo pendiente.", intake.message(p))

    def test_a_cycle_in_next_years_workbook_goes_there_once_it_exists(self):
        p = propose(notice(bank="BHD", card="5678", merchant="LA SIRENA", when="2026-12-10T10:00:00-04:00"),
                    books())
        self.assertTrue(intake.complete(p))
        self.assertEqual((p["year"], p["sheet"], p["row"]), (2027, "Ene", 32))
        self.assertEqual(p["effect"], {"before": 0.0, "after": 366.0, "budget": 20000.0})
        plan = intake.write_plan(p)
        self.assertEqual(plan["year"], 2027)
        self.assertTrue(plan["what"].startswith("Ene 2027: "))
        self.assertEqual(plan["expect"][0], "Ene!B32")

    def test_this_years_cycle_stays_in_this_years_workbook(self):
        p = propose(notice(merchant="LA SIRENA", when="2026-12-10T10:00:00-04:00"), books())
        self.assertEqual((p["year"], p["sheet"], p["row"]), (2026, "Dic", 32))
        self.assertEqual(intake.write_plan(p)["year"], 2026)

    def test_a_review_across_the_year_keeps_each_workbook_apart(self):
        dic = notice(merchant="LA SIRENA", when="2026-12-10T10:00:00-04:00", message_id="<a@qik.example>")
        ene = notice(bank="BHD", card="5678", merchant="LA SIRENA", when="2026-12-10T11:00:00-04:00",
                     message_id="<b@bhd.example>")
        ene2 = notice(bank="BHD", card="5678", merchant="LA SIRENA", amount=100.0,
                      when="2026-12-11T11:00:00-04:00", message_id="<c@bhd.example>")
        b = books()
        props = intake.review([ene2, ene, dic], b, merchant_list(), CARDS, windows=False)
        self.assertEqual([(p["year"], p["sheet"], p["row"]) for p in props],
                         [(2026, "Dic", 32), (2027, "Ene", 32), (2027, "Ene", 33)])
        self.assertEqual(props[0]["effect"]["after"], 1366.0)
        self.assertEqual(props[2]["effect"], {"before": 366.0, "after": 466.0, "budget": 20000.0})
        self.assertEqual((b[2026]["sheets"]["Dic"]["last"], b[2027]["sheets"]["Ene"]["last"]), (31, 31))

    def test_an_email_already_in_next_years_ledger_is_found(self):
        b = books()
        n = notice(bank="BHD", card="5678", merchant="LA SIRENA", when="2026-12-10T10:00:00-04:00")
        b[2027]["sheets"]["Ene"]["rows"][32] = {"B": SUPER, "E": 366.0, "F": dt.datetime(2026, 12, 10),
                                                "H": "La Sirena", "J": n["source"]["ref"]}
        self.assertEqual(propose(n, b)["recorded"], {"sheet": "Ene", "row": 32})

    def test_only_the_years_the_charges_need_are_read(self):
        read = []

        def fake_read(path):
            read.append(path)
            return {"year": int(path[-4:]), "categories": [], "sheets": {}}

        both = {2026: "book 2026", 2027: "book 2027"}
        dec = notice(bank="BHD", card="5678", when="2026-12-10T10:00:00-04:00")
        with mock.patch.object(intake.ymir_paths, "workbooks", return_value=both),                 mock.patch.object(intake.ymir_paths, "current_year", return_value=2026),                 mock.patch.object(intake, "read_book", side_effect=fake_read):
            self.assertEqual(sorted(intake.read_books([notice()], CARDS)), [2026])
            self.assertEqual(sorted(intake.read_books([notice(), dec], CARDS)), [2026, 2027])
            self.assertEqual(read, ["book 2026", "book 2026", "book 2027"])
        with mock.patch.object(intake.ymir_paths, "workbooks", return_value={2026: "book 2026"}),                 mock.patch.object(intake.ymir_paths, "current_year", return_value=2026),                 mock.patch.object(intake, "read_book", side_effect=fake_read):
            self.assertEqual(sorted(intake.read_books([dec], CARDS)), [2026])
        with mock.patch.object(intake.ymir_paths, "workbooks", return_value={}),                 self.assertRaisesRegex(intake.IntakeError, "named for its year"):
            intake.read_books([dec], CARDS)

    def test_an_email_already_in_the_ledger_is_not_proposed_again(self):
        b = book()
        b["sheets"]["Oct"]["rows"][48]["J"] = notice()["source"]["ref"]
        p = propose(notice(), b)
        self.assertEqual(p["recorded"], {"sheet": "Oct", "row": 48})
        text = intake.message(p)
        self.assertIn("parece estar anotado ya en Oct, fila 48", text)
        self.assertIn("¿Lo dejo así? Responde «sí»", text)
        self.assertIn("💳 Qik de Ana · RD$366.00\nPedidosYa Market", text)
        self.assertFalse(intake.complete(p))

    def test_a_similar_entry_is_pointed_out(self):
        b = book()
        b["sheets"]["Oct"]["rows"][49] = {"B": SUPER, "E": 366.0, "F": dt.datetime(2026, 9, 22),
                                          "H": "PedidosYa Market", "J": None}
        p = propose(notice(), b)
        self.assertTrue(intake.complete(p))
        self.assertIn("⚠️ Ojo: se parece a Oct, fila 49: RD$366.00, PedidosYa Market, 22 sep.", intake.message(p))

    def test_a_category_with_no_row_that_month_stops(self):
        p = propose(notice(bank="BHD", card="5678", merchant="SHEIN.COM", when="2026-10-09T10:00:00-04:00"))
        self.assertEqual(p["questions"], ["block"])
        self.assertIn("no tiene fila en Nov", intake.message(p))

    def test_on_windows_the_confirmation_asks_about_the_mac(self):
        self.assertIn("¿Lo agrego? Ana, ¿tienes el Excel cerrado en la Mac?",
                      intake.message(propose(notice(), windows=True)))

    def test_going_over_budget_is_said_plainly(self):
        p = propose(notice(merchant="PEDIDOSYA", amount=300.0), category=DELIVERY)
        self.assertIn("(se pasa por RD$200.00)", intake.message(p))

    def test_a_category_must_be_a_categorias_string(self):
        with self.assertRaisesRegex(intake.IntakeError, "byte for byte"):
            propose(notice(merchant="TIENDA XYZ"), category="Supermercado")

    def test_the_card_map(self):
        cards = intake.add_card([], "Qik", "1234", "qik", "Ana")
        cards = intake.add_card(cards, "Qik", "1234", "off", "Beto")
        self.assertEqual(cards, [{"bank": "Qik", "last4": "1234", "cycle": "off", "owner": "Beto"}])
        for args in (("Chase", "1234", "qik", "Ana"), ("Qik", "12a4", "qik", "Ana"),
                     ("Qik", "1234", "cash", "Ana"), ("Qik", "1234", "qik", "Pedro")):
            with self.subTest(args), self.assertRaises(intake.IntakeError):
                intake.add_card([], *args)

    def test_a_review_proposes_each_as_if_the_ones_before_were_written(self):
        first = notice(amount=366.0, when="2026-09-23T16:49:00-04:00", message_id="<a@qik.example>")
        doubt = notice(merchant="PEDIDOSYA", amount=1250.0, when="2026-09-23T17:10:00-04:00",
                       message_id="<b@qik.example>")
        last = notice(merchant="LA SIRENA", amount=500.0, when="2026-09-23T18:00:00-04:00",
                      message_id="<c@qik.example>")
        b = book()
        props = intake.review([last, doubt, first], b, merchant_list(), CARDS, windows=False)
        self.assertEqual([p["notice"] for p in props], [first["id"], doubt["id"], last["id"]])
        self.assertEqual([(p["row"], intake.complete(p)) for p in props], [(51, True), (52, False), (52, True)])
        self.assertEqual(props[2]["effect"], {"before": 12366.0, "after": 12866.0, "budget": 20000.0})
        self.assertEqual(b["sheets"]["Oct"]["last"], 50)
        props = intake.review([last, doubt, first], b, merchant_list(), CARDS, windows=False,
                              answers={doubt["id"]: {"category": DELIVERY}})
        self.assertEqual([p["row"] for p in props], [51, 52, 53])

    def test_from_2027_the_ledger_says_which_card_paid(self):
        b = books()
        b[2027]["card_list"] = ["BHD ···5678", "Qik ···1234", "Efectivo/Transferencia"]
        b[2027]["card_labels"] = {("BHD", "5678"): "BHD ···5678", ("Qik", "1234"): "Qik ···1234"}
        for sheet in b[2027]["sheets"].values():
            sheet["card_col"] = True
        p = propose(notice(bank="BHD", card="5678", merchant="LA SIRENA", when="2026-12-10T10:00:00-04:00"), b)
        self.assertTrue(intake.complete(p))
        self.assertEqual(p["card_label"], "BHD ···5678")
        self.assertIn("→ Ene · 🛒 Supermercado · BHD ···5678", intake.message(p))
        plan = intake.write_plan(p)
        self.assertEqual(plan["expect"], [f"Ene!{c}32" for c in "BEFHJK"])
        self.assertIn({"op": "guard", "cell": "Ene!K32", "empty": True}, plan["ops"])
        self.assertEqual(plan["ops"][-1], {"op": "set", "cell": "Ene!K32", "card": "BHD ···5678"})
        self.assertIn("BHD ···5678", plan["what"])
        intake.apply(b, p)
        self.assertEqual(b[2027]["sheets"]["Ene"]["rows"][32]["K"], "BHD ···5678")

    def test_a_card_missing_from_the_list_is_asked_about_and_never_typed(self):
        b = books()
        b[2027]["card_list"] = ["Qik ···1234", "Efectivo/Transferencia"]
        b[2027]["card_labels"] = {("BHD", "5678"): "BHD ···5678"}       # in the table, not on the list
        b[2027]["sheets"]["Ene"]["card_col"] = True
        p = propose(notice(bank="BHD", card="5678", merchant="LA SIRENA", when="2026-12-10T10:00:00-04:00"), b)
        self.assertEqual(p["questions"], ["cardlabel"])
        self.assertIn("no está en la lista de tarjetas del Financial 2027", intake.message(p))
        with self.assertRaises(intake.IntakeError):
            intake.write_plan(p)

    def test_a_2026_ledger_has_no_card_column_and_gets_none(self):
        p = propose(notice(merchant="LA SIRENA", when="2026-12-10T10:00:00-04:00"), books())
        self.assertNotIn("card_label", p)
        self.assertNotIn("Dic!K32", intake.write_plan(p)["expect"])

    def test_dates_read_the_dominican_way(self):
        self.assertEqual(intake.fecha(dt.datetime(2026, 9, 23, 0, 5, tzinfo=intake.AST)), "23 sep, 12:05 a. m.")
        self.assertEqual(intake.fecha(dt.datetime(2026, 1, 2, 12, 30, tzinfo=intake.AST)), "2 ene, 12:30 p. m.")


if __name__ == "__main__":
    unittest.main(verbosity=2)
