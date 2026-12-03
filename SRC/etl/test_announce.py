# -*- coding: utf-8 -*-
"""
Tests for Erwin's announcer (announce.py). Telegram is faked, the
tray and the data half are a throwaway folder, and the workbook is the
made-up one from test_intake.py. Nothing is posted anywhere:

    python3 SRC/etl/test_announce.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import datetime as dt
import os
import shutil
import sys
import tempfile
import unittest
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "center")]
import announce  # noqa: E402
import test_intake as ti  # noqa: E402
import tray  # noqa: E402

TOPIC = 7
RECEIVED = "2026-09-23T16:50:00-04:00"


class Telegram:
    """Telegram, faked: records each post and gives it the next id."""

    def __init__(self):
        self.posts = []

    def __call__(self, text, topic, reply_to=None):
        self.posts.append((text, topic, reply_to))
        return 100 + len(self.posts)


class Base(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="announce_test_")
        self.saved = {k: os.environ.get(k) for k in ("YMIR_DATA_ROOT", "TELEGRAM_STATE_DIR")}
        os.environ["YMIR_DATA_ROOT"] = self.root
        os.environ["TELEGRAM_STATE_DIR"] = os.path.join(self.root, "bot")
        self.telegram = Telegram()
        self.book = ti.book()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def charge(self, amount=366.0, when="2026-09-23T16:49:00-04:00", identity="a"):
        n = tray.card_charge(tray.ref_of(identity), RECEIVED, "Qik", "1234", amount, "DOP", "PedidosYa*Market",
                             when, created=dt.datetime.fromisoformat(when) + dt.timedelta(minutes=1))
        tray.put(n)
        return n

    def reversal(self, cancels, identity="r"):
        n = tray.card_reversal(tray.ref_of(identity), RECEIVED, "Qik", "1234", 366.0, "DOP", "PedidosYa*Market",
                               "2026-09-23T17:30:00-04:00", cancels,
                               created=dt.datetime(2026, 9, 23, 17, 31, tzinfo=ti.intake.AST))
        tray.put(n)
        return n

    def run_once(self):
        return announce.announce_once(TOPIC, post=self.telegram, read_book=lambda: self.book,
                                      merchant_list=ti.merchant_list(), cards=ti.CARDS, windows=False)


class ChargeTest(Base):

    def test_a_waiting_charge_is_announced_once(self):
        n = self.charge()
        self.assertEqual(self.run_once(), [n["id"]])
        text, topic, reply_to = self.telegram.posts[0]
        self.assertEqual((topic, reply_to), (TOPIC, None))
        self.assertIn("💳 Qik de Ana · RD$366.00", text)
        self.assertIn("→ Oct · 🛒 Supermercado", text)
        self.assertTrue(text.endswith(f"Ref. {n['id'][-6:]}"))
        self.assertEqual(self.run_once(), [])
        self.assertEqual(len(self.telegram.posts), 1)

    def test_charges_waiting_together_are_announced_without_their_rows(self):
        # The rows still follow each other (test_intake.py); they are just not shown.
        self.charge(identity="a")
        self.charge(amount=500.0, when="2026-09-23T18:00:00-04:00", identity="b")
        self.run_once()
        self.assertEqual(len(self.telegram.posts), 2)
        for text, *_ in self.telegram.posts:
            self.assertIn("→ Oct · 🛒 Supermercado", text)
            self.assertNotIn("fila", text)

    def test_a_charge_waiting_on_windows_asks_about_the_mac(self):
        self.charge()
        announce.announce_once(TOPIC, post=self.telegram, read_book=lambda: self.book,
                               merchant_list=ti.merchant_list(), cards=ti.CARDS, windows=True)
        self.assertIn("Ana, ¿tienes el Excel cerrado en la Mac?", self.telegram.posts[0][0])


class ReversalTest(Base):

    def test_a_reversal_of_a_waiting_charge_closes_both(self):
        n = self.charge()
        self.run_once()
        r = self.reversal(n["id"])
        self.assertEqual(self.run_once(), [r["id"]])
        text, _, reply_to = self.telegram.posts[1]
        self.assertEqual(reply_to, 101)
        self.assertIn("↩️ Qik de Ana · RD$366.00 reversado", text)
        self.assertIn("no lo anoto", text)
        self.assertEqual(tray.find("erwin", n["id"])[0], "rejected")
        self.assertEqual(tray.find("erwin", r["id"])[0], "done")

    def test_a_reversal_of_a_recorded_charge_asks_to_take_it_out(self):
        n = self.charge()
        tray.close("erwin", n["id"], "done", "Oct row 51")
        self.book["sheets"]["Oct"]["rows"][51] = {"B": ti.SUPER, "E": 366.0, "F": dt.datetime(2026, 9, 23),
                                                 "H": "PedidosYa Market", "J": n["source"]["ref"]}
        r = self.reversal(n["id"])
        self.run_once()
        self.assertIn("ya está anotado en Oct, fila 51. ¿Lo quito?", self.telegram.posts[0][0])
        self.assertEqual(tray.find("erwin", r["id"])[0], "new")
        self.assertEqual(self.run_once(), [])

    def test_a_reversal_with_no_charge_says_so(self):
        r = self.reversal(None)
        self.run_once()
        self.assertIn("No encuentro el cargo", self.telegram.posts[0][0])
        self.assertEqual(tray.find("erwin", r["id"])[0], "done")


class UnreadTest(Base):

    def test_an_unread_email_is_announced_and_closed(self):
        n = tray.unread_email(tray.ref_of("email|m1"), RECEIVED, "BHD", "unreadable",
                              created=dt.datetime(2026, 9, 23, 16, 51, tzinfo=ti.intake.AST))
        tray.put(n)
        self.run_once()
        self.assertIn("⚠️ Llegó un correo de BHD que no pude leer (23 sep, 4:50 p. m.)", self.telegram.posts[0][0])
        self.assertEqual(tray.find("erwin", n["id"])[0], "done")


class StatementTest(Base):

    def statement(self, card="1234", rows=()):
        stem = f"Qik-{card}-2026-10-15"
        announce.statements.charges._write_json(announce.statements.statement_path(stem), {
            "bank": "Qik", "card": card, "start": "2026-09-16", "cut": "2026-10-15", "due": "2026-11-10",
            "currencies": {"DOP": {"previous": "500.00", "closing": "1530.00", "minimum": "100.00",
                                   "limit": "10000.00"}}, "rows": list(rows)})
        n = tray.card_statement(tray.ref_of("statement|" + stem), RECEIVED, "Qik", card, "2026-10-15", "2026-11-10",
                                {"DOP": {"previous": 500.0, "closing": 1530.0, "minimum": 100.0}}, stem,
                                created=dt.datetime(2026, 10, 16, 9, 0, tzinfo=ti.intake.AST))
        tray.put(n)
        return n

    def run_once(self, compare=None):
        return announce.announce_once(TOPIC, post=self.telegram, read_book=lambda: self.book,
                                      merchant_list=ti.merchant_list(), cards=ti.CARDS, windows=False,
                                      compare=compare)

    def test_a_statement_is_told_and_left_waiting(self):
        fee = {"when": "2026-10-04", "posted": "2026-10-04", "description": "Cargo Por Mora", "amount": "750.00",
               "currency": "DOP", "kind": "fee"}
        n = self.statement(rows=[fee])
        found = {"matched": 30, "differs": 1, "missing": 3, "unmatched": 0, "recorded_returns": 0}
        self.run_once(compare=lambda st: found)
        text = self.telegram.posts[0][0]
        self.assertIn("📄 Estado de cuenta · Qik de Ana (···1234)", text)
        self.assertIn("Corte 15 oct · pagar a más tardar el 10 nov", text)
        self.assertIn("Balance RD$1,530.00 · mínimo RD$100.00", text)
        self.assertIn("⚠️ Comisiones, mora e intereses: RD$750.00", text)
        self.assertIn("30 cargos cuadran, 1 tiene otro monto, 3 no están anotados.", text)
        self.assertNotIn("sí", text)
        self.assertEqual(tray.find("erwin", n["id"])[0], "new")
        self.assertEqual(self.run_once(), [])

    def test_a_comparison_that_fails_still_tells_the_statement(self):
        self.statement()

        def broken(st):
            raise OSError("the workbook is open")
        self.run_once(compare=broken)
        self.assertIn("Balance RD$1,530.00", self.telegram.posts[0][0])
        self.assertNotIn("Comparado", self.telegram.posts[0][0])

    def test_a_card_outside_the_ledger_is_not_compared(self):
        self.statement(card="4321")
        self.run_once(compare=lambda st: None)
        self.assertIn("Esta tarjeta no está en el Excel", self.telegram.posts[0][0])


class TokenTest(Base):

    def test_ymirs_bot_folder_is_never_mistaken_for_erwins(self):
        """With no TELEGRAM_STATE_DIR the announcer reads channels/ymir, or
        channels/planifesto: never channels/ymir-admin, which is Ymir's own bot."""
        home = os.path.join(self.root, "home")
        channels = os.path.join(home, ".claude", "channels")
        saved = {k: os.environ.get(k) for k in ("HOME", "USERPROFILE")}
        os.environ.pop("TELEGRAM_STATE_DIR")
        os.environ["HOME"] = os.environ["USERPROFILE"] = home

        def bot(name, secret):
            os.makedirs(os.path.join(channels, name), exist_ok=True)
            with open(os.path.join(channels, name, ".env"), "w", encoding="utf-8") as fh:
                fh.write(f"TELEGRAM_BOT_TOKEN={secret}\n")
        try:
            bot("ymir-admin", "ymirs-token")
            with self.assertRaises(announce.AnnounceError):
                announce.token()
            bot("planifesto", "old-erwin")
            self.assertEqual(announce.token(), "old-erwin")
            bot("ymir", "garriségu")
            self.assertEqual(announce.token(), "garriségu")
            bot("erwin", "erwin")
            self.assertEqual(announce.token(), "erwin")
        finally:
            os.environ["TELEGRAM_STATE_DIR"] = os.path.join(self.root, "bot")
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_the_token_is_read_and_never_shown(self):
        with self.assertRaisesRegex(announce.AnnounceError, "no TELEGRAM_BOT_TOKEN"):
            announce.token()
        os.makedirs(os.environ["TELEGRAM_STATE_DIR"])
        with open(os.path.join(os.environ["TELEGRAM_STATE_DIR"], ".env"), "w", encoding="utf-8") as fh:
            fh.write("TELEGRAM_BOT_TOKEN=123:made-up-secret\n")
        self.assertEqual(announce.token(), "123:made-up-secret")
        real = announce.urllib.request.urlopen

        def refuse(request, timeout=30):
            raise urllib.error.URLError(f"no route to {request.full_url}")
        announce.urllib.request.urlopen = refuse
        try:
            with self.assertRaises(announce.AnnounceError) as caught:
                announce.send("hola", TOPIC)
        finally:
            announce.urllib.request.urlopen = real
        self.assertNotIn("made-up-secret", str(caught.exception))
        self.assertIn("<token>", str(caught.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
