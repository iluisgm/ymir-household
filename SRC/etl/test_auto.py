# -*- coding: utf-8 -*-
"""
Tests for the announcer's automatic recording (auto.py, announce.py). Telegram
and write.py are faked, the tray and the data half are a throwaway folder,
and the workbook is the made-up one from test_intake.py. Nothing is posted
or written anywhere:

    python3 SRC/etl/test_auto.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import datetime as dt
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "center")]
import announce  # noqa: E402
import auto  # noqa: E402
import test_announce as ta  # noqa: E402
import test_intake as ti  # noqa: E402
import tray  # noqa: E402

AST = ti.intake.AST
CLARO = {"name": "Claro, internet", "match": r"^CLARO\b.*0130$", "concepto": "Claro",
         "category": {"2026": ti.SUPER, "2027": ti.SUPER}, "currency": "DOP", "min": 3000, "max": 3500,
         "same": ["claro"]}
NETFLIX = {"name": "Netflix", "match": "NETFLIX", "concepto": "Netflix", "category": {"2026": ti.SUPER},
           "currency": "DOP", "min": 500, "max": 1000, "same": ["netflix"]}
CLAUDE = {"name": "Claude", "match": "ANTHROPIC.*CLAUDE", "concepto": "Claude US ${amount:g} @ {rate:g}",
          "category": {"2026": ti.DELIVERY}, "currency": "USD", "min": 18, "max": 25, "rate": 57.0,
          "same": ["claude"]}
RULES = [CLARO, NETFLIX, CLAUDE]
STOP_EXCEL = "STOP -- Excel has the workbook open in Excel here. Close it."


class Writer:
    """write.py, faked: records each plan and, on success, types its row
    into the test's workbook as the real write would."""

    def __init__(self, book, results=()):
        self.book, self.results, self.calls = book, list(results), []

    def __call__(self, plan_path):
        with open(plan_path, encoding="utf-8") as fh:
            plan = json.load(fh)
        self.calls.append(plan)
        ok, error = self.results.pop(0) if self.results else (True, "")
        if ok:
            cells = {}
            for op in plan["ops"]:
                if op["op"] == "set":
                    sheet, ref = op["cell"].split("!")
                    cells.setdefault((sheet, int(ref[1:])), {})[ref[0]] = (
                        op.get("category") or op.get("number") or op.get("text") or op.get("date"))
            for (sheet, row), c in cells.items():
                self.book["sheets"][sheet]["rows"][row] = c
                self.book["sheets"][sheet]["last"] = max(self.book["sheets"][sheet]["last"], row)
        return ok, error


class AutoBase(ta.Base):

    def setUp(self):
        super().setUp()
        self.t = dt.datetime(2026, 9, 23, 17, 0, tzinfo=AST)
        self.writer = Writer(self.book)

    def at(self, minutes):
        self.t = dt.datetime(2026, 9, 23, 17, 0, tzinfo=AST) + dt.timedelta(minutes=minutes)

    def bill(self, merchant="CLARO DOMINICANA 0130", amount=3200.0, currency="DOP", identity="c",
             when="2026-09-23T16:49:00-04:00"):
        n = tray.card_charge(tray.ref_of(identity), ta.RECEIVED, "Qik", "1234", amount, currency, merchant, when,
                             created=dt.datetime.fromisoformat(when) + dt.timedelta(minutes=1))
        tray.put(n)
        return n

    def go(self, rules=RULES, writer=None):
        return announce.announce_once(ta.TOPIC, post=self.telegram, read_book=lambda: self.book,
                                      merchant_list=ti.merchant_list(), cards=ti.CARDS, windows=False,
                                      defaults=[], trip_list=[], rules=rules, writer=writer or self.writer,
                                      now=lambda: self.t)

    def texts(self):
        return [p[0] for p in self.telegram.posts]


class WrittenTest(AutoBase):

    def test_a_charge_in_band_is_written_without_asking(self):
        n = self.bill()
        self.assertEqual(self.go(), [n["id"]])
        self.assertEqual(len(self.writer.calls), 1)
        self.assertEqual(len(self.telegram.posts), 1)
        text = self.texts()[0]
        self.assertEqual(text, "🤖 Anotado automático: Claro · RD$3,200.00 → 🛒 Supermercado (Oct)\n"
                               f"Ref. {n['id'][-6:]}")
        self.assertNotIn("fila", text)
        self.assertNotIn("Responde", text)
        self.assertEqual(tray.find("erwin", n["id"])[0], "done")
        self.assertEqual(auto.load_state()[n["id"]]["status"], "written")
        self.assertEqual(self.go(), [])
        self.assertEqual(len(self.writer.calls), 1)

    def test_a_charge_out_of_band_is_proposed_normally(self):
        n = self.bill(amount=4200.0)
        self.assertEqual(self.go(), [n["id"]])
        self.assertEqual(self.writer.calls, [])
        self.assertIn("No conozco este comercio", self.texts()[0])
        self.assertEqual(tray.find("erwin", n["id"])[0], "new")

    def test_a_second_one_in_the_month_is_looked_at_by_a_person(self):
        self.book["sheets"]["Oct"]["rows"][51] = {"B": ti.SUPER, "E": 3100.0, "F": dt.datetime(2026, 9, 5),
                                                 "H": "  CLARO   internet", "J": None}
        self.book["sheets"]["Oct"]["last"] = 51
        n = self.bill()
        self.assertEqual(self.go(), [n["id"]])
        self.assertEqual(self.writer.calls, [])
        self.assertIn("No conozco este comercio", self.texts()[0])

    def test_a_year_missing_in_the_rule_is_proposed_normally(self):
        n = self.bill()
        rule = dict(CLARO, category={"2027": ti.SUPER})
        self.go(rules=[rule])
        self.assertEqual(self.writer.calls, [])
        self.assertEqual(len(self.telegram.posts), 1)
        self.assertEqual(tray.find("erwin", n["id"])[0], "new")

    def test_a_dollar_rule_says_the_rate(self):
        self.bill(merchant="ANTHROPIC, CLAUDE.AI SUBSCRIPTION", amount=20.0, currency="USD")
        self.go()
        self.assertEqual(len(self.writer.calls), 1)
        h = [o for o in self.writer.calls[0]["ops"] if o["op"] == "set" and o["cell"].startswith("Oct!H")][0]
        self.assertEqual(h["text"], "Claude US $20 @ 57")
        text = self.texts()[0]
        self.assertIn("🤖 Anotado automático: Claude US $20 @ 57 · US$20.00 × 57 = RD$1,140.00 → 🚗 Delivery (Oct)",
                      text)

    def test_two_in_one_round_are_written_one_per_round(self):
        a = self.bill(identity="c1")
        b = self.bill(merchant="NETFLIX.COM", amount=700.0, identity="c2", when="2026-09-23T16:55:00-04:00")
        self.assertEqual(self.go(), [a["id"]])
        self.assertEqual(len(self.writer.calls), 1)
        self.assertEqual(len(self.telegram.posts), 1)
        self.assertEqual(tray.find("erwin", b["id"])[0], "new")
        self.at(1)
        self.assertEqual(self.go(), [b["id"]])
        self.assertEqual(len(self.writer.calls), 2)
        self.assertIn("Netflix", self.texts()[1])
        # The second row came after the first, with no gap.
        rows = sorted(self.book["sheets"]["Oct"]["rows"])
        self.assertEqual(rows[-2:], [51, 52])


class RecheckTest(AutoBase):

    def test_an_entry_still_there_five_minutes_later_is_silent(self):
        n = self.bill()
        self.go()
        self.at(4)
        self.go()
        self.assertEqual(auto.load_state()[n["id"]]["status"], "written")
        self.at(5)
        self.assertEqual(self.go(), [])
        self.assertEqual(auto.load_state()[n["id"]]["status"], "checked")
        self.assertEqual(len(self.telegram.posts), 1)
        self.at(30)
        self.go()
        self.assertEqual(len(self.telegram.posts), 1)

    def test_a_write_by_someone_else_in_between_is_no_alarm(self):
        n = self.bill()
        self.go()
        self.book["sheets"]["Oct"]["rows"][99] = {"B": ti.SUPER, "E": 1.0, "H": "otro", "J": None}
        self.at(6)
        self.go()
        self.assertEqual(auto.load_state()[n["id"]]["status"], "checked")
        self.assertEqual(len(self.telegram.posts), 1)

    def test_an_entry_that_is_gone_is_said_once(self):
        n = self.bill()
        self.go()
        self.book["sheets"]["Oct"]["rows"].pop(51)
        self.at(5)
        self.go()
        self.assertEqual(len(self.telegram.posts), 2)
        text, _, reply_to = self.telegram.posts[1]
        self.assertEqual(reply_to, 101)
        self.assertIn("⚠️ La anotación automática de Claro · RD$3,200.00 ya no está en el libro", text)
        self.assertTrue(text.endswith(f"Ref. {n['id'][-6:]}"))
        self.assertEqual(auto.load_state()[n["id"]]["status"], "lost")
        self.at(20)
        self.go()
        self.assertEqual(len(self.telegram.posts), 2)


class RetryTest(AutoBase):

    def fail(self, times):
        return Writer(self.book, [(False, STOP_EXCEL)] * times)

    def test_three_failures_ten_minutes_apart_end_in_the_normal_proposal(self):
        n = self.bill()
        w = self.fail(3)
        self.assertEqual(self.go(writer=w), [])
        self.assertEqual(self.telegram.posts, [])
        self.assertEqual(auto.load_state()[n["id"]]["status"], "retrying")
        self.at(5)
        self.go(writer=w)
        self.assertEqual(len(w.calls), 1)  # before next_at: no attempt, and not proposed either
        self.assertEqual(self.telegram.posts, [])
        self.at(10)
        self.go(writer=w)
        self.assertEqual(len(w.calls), 2)
        self.assertEqual(self.telegram.posts, [])
        self.assertEqual(auto.load_state()[n["id"]]["attempts"], 2)
        self.at(20)
        self.assertEqual(self.go(writer=w), [n["id"]])
        self.assertEqual(len(w.calls), 3)
        self.assertEqual(len(self.telegram.posts), 1)
        text = self.texts()[0]
        self.assertTrue(text.startswith("⚠️ No pude anotarlo solo (3 intentos): el Excel está abierto.\n"))
        self.assertIn("¿Lo agrego?", text)
        self.assertIn("Claro", text)
        self.assertTrue(text.endswith(f"Ref. {n['id'][-6:]}"))
        self.assertEqual(tray.find("erwin", n["id"])[0], "new")
        self.assertEqual(auto.load_state()[n["id"]]["status"], "gave_up")
        self.at(40)
        self.go(writer=w)
        self.assertEqual((len(w.calls), len(self.telegram.posts)), (3, 1))

    def test_a_restart_resumes_the_attempt_count(self):
        n = self.bill()
        self.go(writer=self.fail(1))
        with open(auto.state_path(), encoding="utf-8") as fh:
            saved = json.load(fh)["notices"][n["id"]]
        self.assertEqual((saved["status"], saved["attempts"]), ("retrying", 1))
        self.at(10)
        self.go(writer=self.fail(1))  # a new call: only the files on disk carry over
        self.assertEqual(auto.load_state()[n["id"]]["attempts"], 2)

    def test_a_success_after_a_failure_is_just_a_success(self):
        n = self.bill()
        self.go(writer=self.fail(1))
        self.at(10)
        self.assertEqual(self.go(), [n["id"]])
        self.assertEqual(len(self.telegram.posts), 1)
        self.assertIn("🤖 Anotado automático", self.texts()[0])

    def test_a_writer_that_crashes_is_a_failed_attempt(self):
        n = self.bill()

        def boom(path):
            raise OSError("disk")
        self.go(writer=boom)
        self.assertEqual(auto.load_state()[n["id"]]["status"], "retrying")

    def test_reasons(self):
        self.assertEqual(auto.reason_es("STOP -- OneDrive is not running"), "OneDrive no está corriendo")
        self.assertEqual(auto.reason_es("STOP -- the workbook changed after the snapshot (someone saved it?)"),
                         "el libro cambió mientras lo escribía")
        self.assertEqual(auto.reason_es("STOP -- the copy failed its gates"), "el libro no aceptó el cambio")


class RulesTest(AutoBase):

    def test_no_rules_file_changes_nothing(self):
        n = self.bill()
        self.assertEqual(auto.load_rules(), [])
        self.assertEqual(self.go(rules=None), [n["id"]])
        self.assertEqual(self.writer.calls, [])
        self.assertIn("No conozco este comercio", self.texts()[0])

    def test_bad_rules_are_skipped_not_fatal(self):
        os.makedirs(os.path.dirname(auto.rules_path()), exist_ok=True)
        with open(auto.rules_path(), "w", encoding="utf-8") as fh:
            json.dump({"rules": [CLARO, dict(NETFLIX, match="(["), {"name": "empty"}, dict(CLAUDE, rate=None)]}, fh)
        self.assertEqual([r["name"] for r in auto.load_rules()], ["Claro, internet"])

    def test_the_rule_must_match_the_currency(self):
        n = self.bill(merchant="CLARO DOMINICANA 0130", amount=20.0, currency="USD")
        self.assertIsNone(auto.rule_for(n, RULES))


if __name__ == "__main__":
    unittest.main(verbosity=2)
