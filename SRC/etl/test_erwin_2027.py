# -*- coding: utf-8 -*-
"""
Erwin across two years (CATEGORIES-2027.md, phase 5): the merchant list
read in 2027's categories (merchants.resolve), Beto's defaults, a 2027
teaching, not-expenses, and the intake proposing with the year a charge's
cycle lands in (cycles.py), trips included. Made-up data and a throwaway
data root; nothing real is read or written:

    python3 SRC/etl/test_erwin_2027.py

Category names are never retyped: they are taken from
ERWIN/categories_2027.json (new names, and the map's keys for old ones).
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "center")]
import categories as cats  # noqa: E402
import cycles  # noqa: E402
import intake  # noqa: E402
import merchants as m  # noqa: E402
import tray  # noqa: E402
from build_data import MONTHS  # noqa: E402

D = dt.date


def new(part):
    """The one 2027 name containing `part`."""
    found = [n for n in cats.categories() if part in n]
    assert len(found) == 1, (part, found)
    return found[0]


def old(part):
    """The one 2026 name (a key of the map) containing `part`."""
    found = [n for n in cats._data()["map"] if part in n]
    assert len(found) == 1, (part, found)
    return found[0]


SUPER = old("Supermercado")
VITAMINAS, ANIVERSARIO, COMPRAS = old("Vitaminas"), old("Aniversario"), old("🛍️ Compras")
DELIVERY, SALIDAS, VET, VIAJES = old("Delivery"), old("Salidas"), old("Veterinaria"), old("Viajes")
OLD_NAMES = list(cats._data()["map"])

EN_LINEA, VERDULERO, CALLEJERA = new("Compras en línea"), new("Verdulero"), new("Comida callejera")
UBER_TAXI, VUELOS, ALOJAMIENTO = new("Uber / Taxi"), new("Vuelos"), new("Alojamiento")
GASTOS_VIAJE, FARMACIA = new("Gastos de viaje"), new("Farmacia")

ROWS = ([(VITAMINAS, "Amazon", D(2026, 1, 2)), (ANIVERSARIO, "Amazon", D(2026, 2, 14))]
        + [(SUPER, "MJ", D(2026, 9, 7))] * 5 + [(old("Verdulero"), "MJ", D(2026, 9, 8))] * 3
        + [(SALIDAS, "Starbucks", D(2026, 1, 26))]
        + [(VET, "Patitas", D(2026, 5, 1))] * 3
        + [(SUPER, "La Sirena", D(2026, 9, 4))] * 5)

DEFAULTS = {"about": "made up for the tests", "defaults": [
    {"category": EN_LINEA, "merchants": ["AMAZON", "EBAY"]},
    {"category": VERDULERO, "merchants": ["MJ"]},
    {"category": CALLEJERA, "merchants": ["STARBUCKS", "UBER EATS"]},
    {"category": UBER_TAXI, "merchants": ["UBER"]},
    {"category": VUELOS, "merchants": ["ARAJET"]},
    {"category": ALOJAMIENTO, "merchants": ["AIRBNB"]}],
    "not_expenses": {"concepto_words": ["DESEMBOLSO", "AVANCE", "COMISION AVANCE", "INTERES"]}}

CARDS = [{"bank": "BHD", "last4": "5678", "cycle": "premia", "owner": "Ana"},
         {"bank": "Qik", "last4": "1234", "cycle": "qik", "owner": "Ana"}]


def merchant_list():
    brands, problems = m.brands(OLD_NAMES)
    assert not problems, problems
    return m.reseed([], ROWS, brands)


def blocks(names):
    return {c: [{"cell": f"W{15 + i}", "first": 32, "last": 274, "actual": 0.0, "budget": 1000.0}]
            for i, c in enumerate(names)}


def books():
    """2026 in its 74 names (Dic block), 2027 in its 30 (Ene block)."""
    s26 = {s: {"rows": {}, "last": 31, "blocks": {}} for s in MONTHS}
    s26["Dic"]["blocks"] = blocks(OLD_NAMES)
    s27 = {s: {"rows": {}, "last": 31, "blocks": {}} for s in MONTHS}
    s27["Ene"]["blocks"] = blocks(cats.categories())
    return {2026: {"year": 2026, "categories": OLD_NAMES, "sheets": s26},
            2027: {"year": 2027, "categories": cats.categories(), "sheets": s27}}


def notice(merchant, when, bank="BHD", card="5678", amount=1500.0, mid=None):
    created = dt.datetime(2026, 12, 1, 9, 0, tzinfo=intake.AST)
    return tray.card_charge(tray.ref_of(mid or f"<{merchant}-{when}@bank.example>"), "2026-12-01T09:00:00-04:00",
                            bank, card, amount, "DOP", merchant, when, created=created)


class Erwin2027Test(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="erwin2027_test_")
        self.saved = os.environ.get("YMIR_DATA_ROOT")
        os.environ["YMIR_DATA_ROOT"] = self.root
        path = os.path.join(self.root, "defaults.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(DEFAULTS, fh, ensure_ascii=False)
        self.defaults = m.read_defaults(path)
        self.list = merchant_list()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        if self.saved is None:
            os.environ.pop("YMIR_DATA_ROOT", None)
        else:
            os.environ["YMIR_DATA_ROOT"] = self.saved

    def propose(self, n, trips=None, **kw):
        return intake.propose(n, books(), self.list, CARDS, windows=False, defaults=self.defaults,
                              trips=trips, **kw)

    # -- the cycle decides the year -------------------------------------------

    def test_the_cycles_put_dec_5_in_2026_and_dec_10_in_2027(self):
        self.assertEqual(cycles.place("premia", D(2026, 12, 5))[:2], (2026, "Dic"))
        self.assertEqual(cycles.place("premia", D(2026, 12, 10))[:2], (2027, "Ene"))

    def test_a_dec_5_premia_amazon_charge_goes_to_2026_in_the_old_names_as_today(self):
        n = notice("AMAZON MKTPL*2K3J45", "2026-12-05T10:00:00-04:00")
        p = self.propose(n)
        self.assertEqual((p["year"], p["sheet"], p["questions"]), (2026, "Dic", ["category"]))
        self.assertEqual([c for c, _ in p["options"]][:2], [VITAMINAS, ANIVERSARIO])
        self.assertIn(COMPRAS, [c for c, _ in p["options"]])
        self.assertFalse(set(c for c, _ in p["options"]) - set(OLD_NAMES))
        # The defaults and a trip change nothing in 2026: the same proposal as without them.
        bare = intake.propose(n, books(), self.list, CARDS, windows=False)
        trip = [{"name": "Casa", "from": "2026-12-01", "to": "2026-12-31"}]
        self.assertEqual(self.propose(n, trips=trip), bare)
        self.assertEqual(p, bare)

    def test_a_dec_10_premia_amazon_charge_goes_to_2027_compras_en_linea(self):
        p = self.propose(notice("AMAZON MKTPL*2K3J45", "2026-12-10T10:00:00-04:00"))
        self.assertTrue(intake.complete(p))
        self.assertEqual((p["year"], p["sheet"], p["row"], p["category"], p["concepto"], p["source"]),
                         (2027, "Ene", 32, EN_LINEA, "Amazon", "defaults"))
        self.assertIn(f"→ Ene · {EN_LINEA}", intake.message(p))
        plan = intake.write_plan(p)
        self.assertEqual(plan["year"], 2027)
        self.assertIn({"op": "set", "cell": "Ene!B32", "category": EN_LINEA}, plan["ops"])

    def test_mj_is_verdulero_and_starbucks_comida_callejera_in_2027(self):
        mj = self.propose(notice("MJ COLMADO", "2026-12-12T10:00:00-04:00"))
        self.assertEqual((mj["year"], mj["category"], mj["concepto"]), (2027, VERDULERO, "MJ"))
        self.assertTrue(intake.complete(mj))
        sb = self.propose(notice("STARBUCKS BLUE MALL", "2026-12-12T11:00:00-04:00"))
        self.assertEqual((sb["category"], sb["concepto"]), (CALLEJERA, "Starbucks"))
        # In 2026, MJ is still asked about (its category varies) and Starbucks is Salidas.
        mj26 = self.propose(notice("MJ COLMADO", "2026-12-05T10:00:00-04:00"))
        self.assertEqual((mj26["year"], mj26["questions"]), (2026, ["category"]))
        self.assertEqual(self.propose(notice("STARBUCKS BLUE MALL", "2026-12-05T10:00:00-04:00"))["category"],
                         SALIDAS)

    def test_a_charge_during_a_trip_goes_to_a_travel_category(self):
        trip = [{"name": "México", "from": "2026-12-20", "to": "2026-12-28", "by": "Beto", "when": "2026-12-01"}]
        sb = self.propose(notice("STARBUCKS CANCUN", "2026-12-22T09:00:00-04:00"), trips=trip)
        self.assertEqual((sb["year"], sb["category"], sb["trip"]["name"]), (2027, GASTOS_VIAJE, "México"))
        self.assertTrue(intake.complete(sb))
        text = intake.message(sb)
        self.assertIn("🧳 Es del viaje «México» (del 20 dic al 28 dic), así que va en los gastos de viaje.", text)
        self.assertIn(f"→ Ene · {GASTOS_VIAJE}", text)
        stay = self.propose(notice("AIRBNB * HMXYZ", "2026-12-21T09:00:00-04:00"), trips=trip)
        self.assertEqual(stay["category"], ALOJAMIENTO)
        flight = self.propose(notice("ARAJET WEB", "2026-12-28T20:00:00-04:00"), trips=trip)
        self.assertEqual(flight["category"], VUELOS)
        # An unknown shop on the trip still gets the travel category; only the concepto is asked.
        unknown = self.propose(notice("TIENDA PLAYA", "2026-12-23T09:00:00-04:00"), trips=trip)
        self.assertEqual((unknown["category"], unknown["questions"]), (GASTOS_VIAJE, ["concepto"]))
        # Back home: the default again. Their own answer wins over the trip.
        after = self.propose(notice("STARBUCKS BLUE MALL", "2026-12-29T09:00:00-04:00"), trips=trip)
        self.assertEqual((after["category"], after.get("trip")), (CALLEJERA, None))
        said = self.propose(notice("STARBUCKS CANCUN", "2026-12-22T09:00:00-04:00"), trips=trip,
                            category=CALLEJERA)
        self.assertEqual(said["category"], CALLEJERA)

    def test_a_2026_cycle_ignores_a_trip(self):
        trip = [{"name": "Samaná", "from": "2026-12-08", "to": "2026-12-12"}]
        p = self.propose(notice("STARBUCKS", "2026-12-10T09:00:00-04:00", bank="Qik", card="1234"), trips=trip)
        self.assertEqual((p["year"], p["sheet"], p["category"]), (2026, "Dic", SALIDAS))
        self.assertNotIn("trip", p)

    def test_a_desembolso_is_not_an_expense_in_2027(self):
        n = notice("DESEMBOLSO AVANCE EFECTIVO", "2026-12-15T09:00:00-04:00", amount=20000.0)
        p = self.propose(n)
        self.assertEqual((p["year"], p["questions"], p["not_expense"]), (2027, ["not_expense"], "DESEMBOLSO"))
        self.assertFalse(intake.complete(p))
        with self.assertRaises(intake.IntakeError):
            intake.write_plan(p)
        text = intake.message(p)
        self.assertIn("Esto no parece un gasto (dice «desembolso»)", text)
        self.assertIn("va en Abono a Deudas (🏦Préstamo 1–3, 💳Tarjeta 1–5)", text)
        self.assertIn("si son intereses o comisiones, no se anotan", text)
        # INTERES starts INTERESES; a concepto they give is checked too.
        self.assertEqual(self.propose(notice("BHD INTERESES FINANC", "2026-12-15T10:00:00-04:00"))["questions"],
                         ["not_expense"])
        self.assertEqual(self.propose(notice("TIENDA XYZ", "2026-12-15T11:00:00-04:00"),
                                      concepto="Avance de efectivo")["questions"], ["not_expense"])
        # 2026 is as today: no such rule.
        self.assertNotIn("not_expense", self.propose(
            notice("DESEMBOLSO AVANCE EFECTIVO", "2026-12-05T09:00:00-04:00"))["questions"])

    def test_an_old_category_that_is_gone_in_2027_is_asked_about(self):
        self.assertIsNone(cats.map_old(VET))
        p = self.propose(notice("PATITAS VET CENTER", "2026-12-12T10:00:00-04:00"))
        self.assertEqual((p["year"], p["questions"], p["gone"], p["concepto"]), (2027, ["category"], VET, "Patitas"))
        self.assertNotIn("category", p)
        text = intake.message(p)
        self.assertIn(f"Antes iba en {VET}, que ya no existe en el Financial 2027.", text)
        self.assertIn("Responde con el nombre de la categoría.", text)
        best, others = m.resolve(self.list, "PATITAS VET CENTER", 2027, self.defaults)
        self.assertTrue(m.doubtful(best, others))
        self.assertIn("gone in 2027", m.line(best))
        # In 2026 it is a clear Veterinaria, as today.
        self.assertEqual(self.propose(notice("PATITAS VET CENTER", "2026-12-05T10:00:00-04:00"))["category"], VET)

    # -- the merchant list, read for a year -----------------------------------

    def test_the_longest_default_key_wins(self):
        eats, _ = m.resolve(self.list, "UBER EATS 1234", 2027, self.defaults)
        ride, _ = m.resolve(self.list, "UBER *TRIP 5KD8H", 2027, self.defaults)
        self.assertEqual((eats["category"], ride["category"]), (CALLEJERA, UBER_TAXI))

    def test_a_default_key_matches_only_whole_words(self):
        best, _ = m.resolve(self.list, "TUBERIAS DEL CARIBE", 2027, self.defaults)
        self.assertIsNone(best)
        best, _ = m.resolve(self.list, "NUBERA SHOP", 2027, self.defaults)
        self.assertIsNone(best)

    def test_before_2027_resolve_is_find(self):
        for d in ("AMAZON MKTPL", "MJ COLMADO", "STARBUCKS", "PATITAS", "LA SIRENA J CONTRERAS", "NOTHING"):
            self.assertEqual(m.resolve(self.list, d, 2026, self.defaults), m.find(self.list, d), d)

    def test_old_names_are_translated_and_new_ones_kept(self):
        best, _ = m.resolve(self.list, "LA SIRENA J CONTRERAS", 2027, self.defaults)
        self.assertEqual((best["source"], best["category"]), ("ledger", cats.map_old(SUPER)))
        seeded_in_2027 = m.seed([(EN_LINEA, "Temu", D(2027, 1, 3))] * 2)
        best, _ = m.resolve(seeded_in_2027, "TEMU", 2027)
        self.assertEqual(best["category"], EN_LINEA)
        added = m.seed([("🐶 Mascotas", "Petshop", D(2027, 1, 3))] * 2)
        self.assertIsNone(m.resolve(added, "PETSHOP", 2027)[0]["category"])
        self.assertEqual(m.resolve(added, "PETSHOP", 2027, known=["🐶 Mascotas"])[0]["category"], "🐶 Mascotas")

    def test_a_brand_is_translated_with_its_alternatives(self):
        brand = next(e for e in self.list if e["source"] == "brands" and e["concepto"] == "Amazon")
        t = m._in_year(brand, 2027, ())
        self.assertEqual(t["category"], EN_LINEA)
        self.assertNotIn(None, t["or"])
        self.assertTrue(set(t["or"]) <= set(cats.categories()))
        self.assertEqual(t["was"], COMPRAS)

    def test_an_old_teaching_yields_to_a_default_that_names_the_merchant(self):
        told = m.taught("STARBUCKS BLUE MALL", "Starbucks", SALIDAS, "Beto", OLD_NAMES, key="STARBUCKS")
        merged = m.add_taught(self.list, told)
        self.assertEqual(m.resolve(merged, "STARBUCKS BLUE MALL", 2027, self.defaults)[0]["category"], CALLEJERA)
        self.assertEqual(m.resolve(merged, "STARBUCKS BLUE MALL", 2026, self.defaults)[0]["source"], "told")
        # A longer taught key is a more specific merchant than the default names.
        market = m.taught("UBER EATS MARKET", "Uber Eats Market", SUPER, "Ana", OLD_NAMES, key="UBER EATS MARKET")
        best, _ = m.resolve(m.add_taught(self.list, market), "UBER EATS MARKET 77", 2027, self.defaults)
        self.assertEqual((best["source"], best["category"]), ("told", cats.map_old(SUPER)))

    def test_a_2027_teaching_is_kept_apart_and_beats_the_defaults(self):
        old_answer = m.taught("MJ COLMADO", "MJ", SUPER, "Ana", OLD_NAMES, key="MJ", today=D(2026, 9, 1))
        listed = m.add_taught(self.list, old_answer)
        with self.assertRaisesRegex(m.MerchantError, "byte for byte"):
            m.taught("MJ COLMADO", "MJ", SUPER + " x", "Beto", cats.categories(), key="MJ", year=2027)
        new_answer = m.taught("MJ COLMADO", "MJ", CALLEJERA, "Beto", cats.categories(), key="MJ", year=2027,
                              today=D(2027, 1, 5))
        listed = m.add_taught(listed, new_answer)
        told = [e for e in listed if e["source"] == "told"]
        self.assertEqual(len(told), 1)
        self.assertEqual((told[0]["category"], told[0]["by"], told[0]["category_2027"], told[0]["by_2027"]),
                         (SUPER, "Ana", CALLEJERA, "Beto"))
        self.assertEqual(m.resolve(listed, "MJ COLMADO", 2027, self.defaults)[0]["category"], CALLEJERA)
        self.assertEqual(m.resolve(listed, "MJ COLMADO", 2026, self.defaults)[0]["category"], SUPER)
        # A later 2026 answer keeps the 2027 one; a rebuild keeps both; the file round-trips.
        again = m.add_taught(listed, m.taught("MJ COLMADO", "MJ", old("Verdulero"), "Ana", OLD_NAMES, key="MJ"))
        told = [e for e in again if e["source"] == "told"][0]
        self.assertEqual((told["category"], told["category_2027"]), (old("Verdulero"), CALLEJERA))
        rebuilt = m.reseed(again, ROWS)
        m.save(rebuilt)
        self.assertEqual([e for e in m.load() if e["source"] == "told"], [told])

    def test_a_merchant_taught_only_for_2027_is_invisible_to_2026(self):
        entry = m.taught("ARAJET WEB", "Arajet", VUELOS, "Beto", cats.categories(), key="ARAJET", year=2027)
        self.assertEqual((entry["category"], entry["category_2027"]), (None, VUELOS))
        listed = m.add_taught([], entry)
        self.assertEqual(m.resolve(listed, "ARAJET WEB", 2026), (None, []))
        self.assertEqual(m.resolve(listed, "ARAJET WEB", 2027)[0]["category"], VUELOS)
        self.assertIn("2027: " + VUELOS, m.line(entry))

    def test_a_2027_teaching_does_not_touch_a_2026_proposal(self):
        n = notice("STARBUCKS BLUE MALL", "2026-12-10T09:00:00-04:00", bank="Qik", card="1234")
        before = self.propose(n)
        self.assertEqual((before["year"], before["category"]), (2026, SALIDAS))
        entry = m.taught("STARBUCKS BLUE MALL", "Starbucks Café", VUELOS, "Beto", cats.categories(),
                         key="STARBUCKS", year=2027)
        self.list = m.add_taught(self.list, entry)
        self.assertEqual(self.propose(n), before)
        ene = self.propose(notice("STARBUCKS BLUE MALL", "2026-12-10T09:00:00-04:00"))
        self.assertEqual((ene["year"], ene["category"], ene["concepto"]), (2027, VUELOS, "Starbucks Café"))

    def test_the_defaults_file_missing_broken_or_wrong(self):
        self.assertEqual(m.read_defaults(os.path.join(self.root, "none.json")), m.no_defaults())
        broken = os.path.join(self.root, "broken.json")
        with open(broken, "w", encoding="utf-8") as fh:
            fh.write("{ not json")
        d = m.read_defaults(broken)
        self.assertEqual((d["entries"], len(d["problems"])), ([], 1))
        wrong = os.path.join(self.root, "wrong.json")
        with open(wrong, "w", encoding="utf-8") as fh:
            json.dump({"defaults": [{"category": SUPER + "!", "merchants": ["X"]},
                                    {"category": "ask", "merchants": ["PEDIDOSYA"]}]}, fh, ensure_ascii=False)
        d = m.read_defaults(wrong)
        self.assertEqual(len(d["problems"]), 1)
        self.assertEqual(d["entries"], [{"keys": ["PEDIDOSYA"], "category": None, "ask": True, "source": "defaults"}])
        self.assertEqual(m.read_defaults(), m.no_defaults())        # nothing in this data root

    def test_not_expense_words(self):
        self.assertEqual(m.not_expense("Desembolso préstamo", self.defaults), "DESEMBOLSO")
        self.assertEqual(m.not_expense("COMISION X AVANCE", self.defaults), "AVANCE")
        self.assertIsNone(m.not_expense("SUPERMERCADO NACIONAL", self.defaults))
        self.assertIsNone(m.not_expense("DESEMBOLSO", m.no_defaults()))
        self.assertIsNone(m.not_expense(None, self.defaults))

    def test_find_on_the_command_line(self):
        m.save(self.list)
        with open(m.defaults_path(), "w", encoding="utf-8") as fh:
            json.dump(DEFAULTS, fh, ensure_ascii=False)
        env = dict(os.environ, YMIR_DATA_ROOT=self.root, PYTHONIOENCODING="utf-8")
        run = lambda *a: subprocess.run([sys.executable, os.path.join(HERE, "merchants.py"), "find", *a],  # noqa
                                        capture_output=True, text=True, encoding="utf-8", env=env).stdout
        self.assertTrue(run("AMAZON MKTPL", "--year", "2027").startswith(f"Amazon -> {EN_LINEA}  (Beto's default"))
        self.assertTrue(run("AMAZON MKTPL", "--year", "2026").startswith(f"ASK: Amazon -> {VITAMINAS}"))
        self.assertIn("NOT AN EXPENSE in 2027: 'DESEMBOLSO'", run("DESEMBOLSO", "--year", "2027"))
        self.assertTrue(run("PATITAS", "--year", "2027").startswith("ASK: Patitas -> (no 2027 category: ask)"))


class AnnouncerTest(unittest.TestCase):
    """The announcer posts a 2027 charge as `intake.py propose` proposes it:
    with the defaults and the trips it reads from the data half."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="erwin2027_announce_")
        self.saved = {k: os.environ.get(k) for k in ("YMIR_DATA_ROOT", "TELEGRAM_STATE_DIR")}
        os.environ["YMIR_DATA_ROOT"] = self.root
        os.environ["TELEGRAM_STATE_DIR"] = os.path.join(self.root, "bot")
        self.posts = []

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def post(self, text, topic, reply_to=None):
        self.posts.append(text)
        return len(self.posts)

    def test_defaults_and_trips_come_from_the_data_half(self):
        import announce
        import trips
        os.makedirs(os.path.dirname(m.defaults_path()), exist_ok=True)
        with open(m.defaults_path(), "w", encoding="utf-8") as fh:
            json.dump(DEFAULTS, fh, ensure_ascii=False)
        trips.save(trips.add([], "México", "2026-12-20", "2026-12-28"))
        tray.put(notice("AMAZON MKTPL*2K3J45", "2026-12-10T10:00:00-04:00"))
        tray.put(notice("STARBUCKS CANCUN", "2026-12-22T09:00:00-04:00"))
        announce.announce_once(7, post=self.post, read_book=books, merchant_list=merchant_list(),
                               cards=CARDS, windows=False)
        self.assertEqual(len(self.posts), 2)
        self.assertIn(f"→ Ene · {EN_LINEA}", self.posts[0])
        self.assertIn("🧳 Es del viaje «México»", self.posts[1])
        self.assertIn(f"→ Ene · {GASTOS_VIAJE}", self.posts[1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
