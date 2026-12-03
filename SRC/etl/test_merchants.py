# -*- coding: utf-8 -*-
"""
Tests for the merchant list (merchants.py), on made-up rows and a throwaway
data root:

    python3 SRC/etl/test_merchants.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import merchants as m  # noqa: E402

D = dt.date
SUPER, DELIVERY, SALIDAS, UBER = "🛒 Supermercado", "🚗 Delivery", "🎉 Salidas", "🚕 Uber"
CATEGORIAS = [SUPER, DELIVERY, SALIDAS, UBER, "📺 Suscripciones"]

ROWS = ([(SUPER, "Nacional", D(2026, 9, 1))] * 39 + [(SALIDAS, "Nacional", D(2026, 8, 1))]
        + [(SUPER, "PedidosYa", D(2026, 9, 2))] * 4 + [(DELIVERY, "PedidosYa - almuerzo", D(2026, 9, 3))] * 3
        + [(DELIVERY, "UberEats", D(2026, 9, 4)), (DELIVERY, "Uber Eats - Kerby's", D(2026, 9, 5))]
        + [(UBER, "Uber - Casa de Genesis", D(2026, 9, 6))] * 4
        + [(SUPER, "MJ", D(2026, 9, 7))] * 2)


class MerchantsTest(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="merchants_test_")
        self.saved = os.environ.get("YMIR_DATA_ROOT")
        os.environ["YMIR_DATA_ROOT"] = self.root
        self.list = m.seed(ROWS)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        if self.saved is None:
            os.environ.pop("YMIR_DATA_ROOT", None)
        else:
            os.environ["YMIR_DATA_ROOT"] = self.saved

    def entry(self, concepto):
        return next(e for e in self.list if e["concepto"] == concepto)

    def test_names_are_made_comparable(self):
        self.assertEqual(m.words("Wendy's"), "WENDY S")
        self.assertEqual(m.words("PedidosYa*Market"), "PEDIDOSYA MARKET")
        self.assertEqual(m.words("Farmacía Ñame"), "FARMACIA NAME")
        self.assertEqual(m.compact("Uber Eats"), m.compact("UberEats"))

    def test_what_follows_a_dash_is_a_note(self):
        self.assertEqual(m.head("Uber - Casa de Genesis"), "Uber")
        self.assertEqual(m.head("Nacional"), "Nacional")

    def test_spellings_of_one_merchant_become_one_entry(self):
        eats = self.entry("UberEats")
        self.assertEqual(eats["seen"], 2)
        self.assertEqual(eats["keys"], ["UBER EATS", "UBEREATS"])

    def test_a_clear_category_and_one_to_ask_about(self):
        nacional = self.entry("Nacional")
        self.assertEqual((nacional["category"], nacional["seen"], nacional["ask"]), (SUPER, 40, False))
        self.assertEqual(nacional["also"], {SALIDAS: 1})
        self.assertEqual(nacional["last"], "2026-09-01")
        pedidos = self.entry("PedidosYa")
        self.assertTrue(pedidos["ask"])
        self.assertEqual(pedidos["also"], {DELIVERY: 3})

    def test_a_bank_name_finds_its_merchant(self):
        best, _ = m.find(self.list, "SUPERMERCADO NACIONAL")
        self.assertEqual(best["concepto"], "Nacional")

    def test_the_longest_key_wins(self):
        self.assertEqual(m.find(self.list, "UBER EATS 1234")[0]["concepto"], "UberEats")
        self.assertEqual(m.find(self.list, "UBER *TRIP 5KD8H")[0]["concepto"], "Uber")

    def test_a_short_key_matches_only_as_the_first_word(self):
        self.assertEqual(m.find(self.list, "MJ COLMADO")[0]["concepto"], "MJ")
        self.assertIsNone(m.find(self.list, "AMJ STORE")[0])
        self.assertIsNone(m.find(self.list, "SHEIN.COM")[0])

    def test_codes_are_dropped_from_a_taught_key(self):
        self.assertEqual(m.default_key("UBER *TRIP 5KD8H"), "UBER TRIP")
        self.assertEqual(m.default_key("AMAZON MKTPL*2K3J45"), "AMAZON MKTPL")
        self.assertEqual(m.default_key("LA SIRENA J CONTRERAS"), "LA SIRENA J CONTRERAS")

    def test_what_they_teach_wins_and_survives_a_rebuild(self):
        market = m.taught("PedidosYa*Market", "PedidosYa Market", SUPER, "Ana", CATEGORIAS, today=D(2026, 9, 24))
        plus = m.taught("PedidosYa*Plus", "PedidosYa Plus", "📺 Suscripciones", "Ana", CATEGORIAS)
        self.list = m.add_taught(m.add_taught(self.list, market), plus)
        self.assertEqual(m.find(self.list, "PedidosYa*Market")[0]["concepto"], "PedidosYa Market")
        self.assertEqual(m.find(self.list, "PedidosYa*Plus")[0]["category"], "📺 Suscripciones")
        self.assertEqual(m.find(self.list, "PEDIDOSYA")[0]["concepto"], "PedidosYa")
        rebuilt = m.reseed(self.list, ROWS)
        self.assertEqual(m.find(rebuilt, "PedidosYa*Market")[0]["concepto"], "PedidosYa Market")
        self.assertEqual(len([e for e in rebuilt if e["source"] == "told"]), 2)

    def test_a_newer_answer_replaces_an_older_one(self):
        first = m.taught("PedidosYa*Market", "PedidosYa", DELIVERY, "Beto", CATEGORIAS)
        second = m.taught("PedidosYa*Market", "PedidosYa Market", SUPER, "Ana", CATEGORIAS)
        taught = [e for e in m.add_taught(m.add_taught(self.list, first), second) if e["source"] == "told"]
        self.assertEqual([(e["category"], e["by"]) for e in taught], [(SUPER, "Ana")])

    def test_a_category_must_match_categorias_byte_for_byte(self):
        with self.assertRaisesRegex(m.MerchantError, "byte for byte"):
            m.taught("PedidosYa*Market", "PedidosYa Market", "Supermercado", "Ana", CATEGORIAS)
        with self.assertRaisesRegex(m.MerchantError, "one line"):
            m.taught("X SHOP", "Line one\nline two", SUPER, "Ana", CATEGORIAS)

    def test_the_file_lives_in_the_data_half(self):
        p = m.save(self.list)
        self.assertEqual(p, os.path.join(self.root, "DIVISIONS", "erwin", "merchants.json"))
        self.assertEqual(m.load(), self.list)

    def test_the_old_folder_name_is_used_until_the_cutover(self):
        os.makedirs(os.path.join(self.root, "DIVISIONS", "accountant"))
        p = m.save(self.list)
        self.assertEqual(p, os.path.join(self.root, "DIVISIONS", "accountant", "merchants.json"))
        self.assertEqual(m.load(), self.list)

    # -- the brand list ----------------------------------------------------

    def brand_list(self, brands, categories=None):
        path = os.path.join(self.root, "brands.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"brands": brands}, fh, ensure_ascii=False)
        return m.brands(categories, source=path)

    def test_a_brand_matches_only_whole_words(self):
        entries, _ = self.brand_list([
            {"concepto": "Olé", "keys": ["OLE"], "category": SUPER, "kind": "supermarket"},
            {"concepto": "Super Pola", "keys": ["POLA"], "category": SUPER, "kind": "supermarket"}])
        self.assertEqual(m.find(entries, "HIPER OLE NACO")[0]["concepto"], "Olé")
        self.assertIsNone(m.find(entries, "SOLE BOUTIQUE")[0])
        self.assertIsNone(m.find(entries, "POLARIS STORE")[0])

    def test_their_ledger_beats_a_brand_and_their_answers_beat_both(self):
        entries, _ = self.brand_list([
            {"concepto": "Nacional (brand)", "keys": ["NACIONAL"], "category": SALIDAS, "kind": "test"}])
        merged = m.reseed([], ROWS, entries)
        self.assertEqual(m.find(merged, "SUPERMERCADO NACIONAL")[0]["concepto"], "Nacional")
        told = m.taught("SUPERMERCADO NACIONAL", "Nacional Naco", SALIDAS, "Beto", CATEGORIAS)
        self.assertEqual(m.find(m.add_taught(merged, told), "SUPERMERCADO NACIONAL")[0]["concepto"],
                         "Nacional Naco")

    def test_a_more_specific_brand_beats_a_shorter_ledger_key(self):
        entries, _ = self.brand_list([
            {"concepto": "Lotería Nacional", "keys": ["LOTERIA NACIONAL"], "category": SALIDAS, "kind": "test"}])
        merged = m.reseed([], ROWS, entries)
        self.assertEqual(m.find(merged, "LOTERIA NACIONAL")[0]["concepto"], "Lotería Nacional")

    def test_a_brand_with_an_unknown_category_is_left_out(self):
        entries, problems = self.brand_list([
            {"concepto": "Texaco", "keys": ["TEXACO"], "category": "Gasolina", "kind": "fuel station"},
            {"concepto": "Bravo", "keys": ["BRAVO"], "category": SUPER, "kind": "supermarket",
             "or": ["🛍️ Compras"]}], categories=CATEGORIAS)
        self.assertEqual(entries, [])
        self.assertEqual(len(problems), 2)
        self.assertIn("Gasolina", problems[0])

    def test_a_brand_with_alternatives_is_offered_with_them(self):
        entries, _ = self.brand_list([
            {"concepto": "Farmacia X", "keys": ["FARMACIA X"], "category": SUPER, "kind": "pharmacy",
             "or": [DELIVERY]}])
        self.assertTrue(entries[0]["ask"])
        self.assertIn("a guess from the brand; or " + DELIVERY, m.line(entries[0]))

    def test_one_ledger_row_that_disagrees_with_a_brand_is_asked_about(self):
        entries, _ = self.brand_list([
            {"concepto": "Burger King", "keys": ["BURGER KING"], "category": "🍕 Fast Food",
             "kind": "fast food"}])
        merged = m.reseed([], ROWS + [(SUPER, "Burger King", D(2026, 5, 1))], entries)
        best, others = m.find(merged, "BURGER KING 27 FEB")
        self.assertEqual((best["source"], best["category"]), ("ledger", SUPER))
        self.assertTrue(m.doubtful(best, others))
        nacional, rest = m.find(merged, "SUPERMERCADO NACIONAL")
        self.assertFalse(m.doubtful(nacional, rest))
        self.assertIn("(an electricity company:", m.line(
            {"concepto": "Edesur", "category": "💡 Electricidad", "kind": "electricity company",
             "source": "brands"}))

    def test_the_repo_brand_list_loads(self):
        entries, problems = m.brands()
        self.assertGreater(len(entries), 50)
        self.assertEqual(problems, [])
        for e in entries:
            self.assertTrue(all(k == m.words(k) for k in e["keys"]), e["concepto"])
            self.assertEqual(e["source"], "brands")


if __name__ == "__main__":
    unittest.main(verbosity=2)
