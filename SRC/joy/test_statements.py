# -*- coding: utf-8 -*-
"""
Tests for the statement reader (statements.py) and the reconciliation
(SRC/etl/reconcile.py). The PDFs are drawn here, in the banks' layouts,
with made-up cards, amounts and a made-up cédula; the data half and the
cédulas are throwaway folders. Nothing real is read:

    python3 SRC/joy/test_statements.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import datetime as dt
import email
import email.policy
import json
import os
import shutil
import sys
import tempfile
import unittest
from email.message import EmailMessage

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(HERE)
sys.path[:0] = [HERE, os.path.join(SRC, "center"), os.path.join(SRC, "etl")]
import pymupdf  # noqa: E402
import reconcile  # noqa: E402
import statements as s  # noqa: E402
import tray  # noqa: E402

CEDULA = "00000000001"
AST = s.AST


def pdf(pages, password=None):
    """A PDF whose pages hold these lines: each (x, y, text), or a plain
    string for the next line down at the left margin."""
    doc = pymupdf.open()
    for lines in pages:
        page, y = doc.new_page(width=612, height=1000), 40
        for line in lines:
            if isinstance(line, str):
                page.insert_text((40, y), line, fontsize=8)
                y += 12
            else:
                x, at, text = line
                page.insert_text((x, at), text, fontsize=8)
    if password:
        return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password + "x")
    return doc.tobytes()


def qik_pdf(rows=None, closing="1,530.00", previous="500.00"):
    rows = rows if rows is not None else [
        ("16/09/2026", "17/09/2026", ["Supermercado Prueba Santo Domingododom"], "RD$ 1,000.00"),
        ("18/09/2026", "18/09/2026", ["Payment Return/prepaid Activation And Load/prepaid Load -",
                                      "Recompensas Qik Rebate Modom"], "- RD$ 20.00"),
        ("20/09/2026", "21/09/2026", ["Farmacia Prueba Santo Domingododom"], "RD$ 100.00"),
        ("21/09/2026", "21/09/2026", ["Purchase Returns - Farmacia Prueba Santo Domingododom"], "- RD$ 100.00"),
        ("30/09/2026", "30/09/2026", ["Pago A Tarjeta - Cuenta De Ahorro Qik"], "- RD$ 500.00"),
        ("04/10/2026", "04/10/2026", ["Fee Banco Prueba Dist Nac Dom"], "RD$ 50.00"),
        ("10/10/2026", "11/10/2026", ["Tienda Prueba Santo Domingododom"], "RD$ 500.00"),
    ]
    first = ["Hola, Nombre De Prueba", "Período: 16 sep - 15 oct 2026", "Fecha de corte: 15 oct 2026",
             "Límite Aprobado: RD$ 10,000.00", "Número de tarjeta:", "************1234", "Fecha Límite de Pago",
             "10 nov 2026", "Balance al corte", f"RD$ {closing}", "Monto mínimo a pagar", "RD$ 100.00",
             "Balance al corte anterior", previous, "Fecha", "Entrada", "Descripción", "Monto"]
    for when, posted, description, amount in rows:
        first += [when, posted] + description + [amount]
    return pdf([first + ["www.qik.com.do"]])


def bhd_pdf(password=CEDULA, debit_pesos="1,250.00", stated=("1,250.00", "1,000.00")):
    debit_x1, credit_x1 = 492.0, 570.0

    def right(x1, y, text):
        return (x1 - pymupdf.get_text_length(text, fontsize=8), y, text)

    first = [(40, 100, "ESTADOS DE CUENTA DE: TARJETA DE CRÉDITO"), (400, 120, "Número de tarjeta 400000******9999"),
             (400, 140, "Límite de crédito RD$ 20,000.00 y US$ 500.00"), (400, 160, "07/10/2026"),
             (500, 160, "02/11/2026"), (40, 200, "Balance anterior"), right(200, 200, "1,000.00"),
             right(300, 200, "10.00"), (40, 220, "Compras y créditos"), right(200, 220, "1,000.00"),
             right(300, 220, "10.00"), (40, 240, "Compras y débitos"), right(200, 240, "1,250.00"),
             right(300, 240, "25.00"), (40, 260, "Pago mínimo total"), right(200, 260, "125.00"),
             right(300, 260, "2.50"), (40, 300, "BHD")]
    second = [(40, 60, "Fecha"), (90, 60, "Fecha"), (160, 60, "Número"), (338, 60, "Concepto"),
              right(debit_x1, 60, "Débito"), right(credit_x1, 60, "Crédito"),
              (200, 80, "TRANSACCIONES EN PESOS RD$"),
              (40, 100, "07/09"), (90, 100, "09/09"), (160, 100, "9999"), (250, 100, "SUPERMERCADO PRUEBA SANTO DOMINGO-DO"),
              right(debit_x1, 100, "1,000.00"),
              (40, 115, "25/09"), (90, 115, "25/09"), (250, 115, "CANJE DE ESTRELLAS"), right(credit_x1, 115, "200.00"),
              (40, 130, "29/09"), (90, 130, "29/09"), (250, 130, "PAGO DEBITO A CUENTA MBP"),
              right(credit_x1, 130, "800.00"),
              (40, 145, "05/10"), (90, 145, "06/10"), (160, 145, "9999"), (250, 145, "TIENDA PRUEBA SANTO DOMINGO-DO"),
              right(debit_x1, 145, "250.00"),
              (150, 165, "** TOTAL TRANSACCIONES EN RD$ PESOS **"), right(debit_x1, 165, stated[0]),
              right(credit_x1, 165, stated[1]),
              (200, 185, "TRANSACCIONES EN DOLARES US$"),
              (40, 200, "15/09"), (90, 200, "16/09"), (160, 200, "9999"), (250, 200, "SHOP.EXAMPLE US"),
              right(debit_x1, 200, "25.00"),
              (40, 215, "29/09"), (90, 215, "29/09"), (250, 215, "PAGO DEBITO A CUENTA MBP"), right(credit_x1, 215, "10.00"),
              (150, 235, "** TOTAL TRANSACCIONES EN US$ DOLAR **"), right(debit_x1, 235, "25.00"),
              right(credit_x1, 235, "10.00"),
              (40, 300, "Pesos"), (80, 300, "0.00 0.00 125.00 0.00 125.00"), right(400, 300, debit_pesos),
              (420, 300, "0.00"), (480, 300, "1,250.00"),
              (40, 320, "0.00 0.00 2.50 0.00 2.50 25.00 0.00 25.00")]
    return pdf([first, second], password)


class Holders(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="statements_test_")
        self.saved = {k: os.environ.get(k) for k in ("YMIR_DATA_ROOT", "SECRETARY_STATEMENTS_DIR")}
        os.environ["YMIR_DATA_ROOT"] = os.path.join(self.root, "data")
        os.environ["SECRETARY_STATEMENTS_DIR"] = os.path.join(self.root, "secrets")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class QikTest(Holders):

    def test_the_rows_and_balances_are_read(self):
        st = s.parse(s.open_pdf(qik_pdf())[0])
        self.assertEqual((st["bank"], st["card"], st["start"], st["cut"], st["due"]),
                         ("Qik", "1234", "2026-09-16", "2026-10-15", "2026-11-10"))
        self.assertEqual(st["currencies"]["DOP"], {"previous": "500.00", "closing": "1530.00", "minimum": "100.00",
                                                   "limit": "10000.00"})
        self.assertEqual([(r["kind"], r["amount"]) for r in st["rows"]],
                         [("purchase", "1000.00"), ("reward", "-20.00"), ("purchase", "100.00"),
                          ("return", "-100.00"), ("payment", "-500.00"), ("fee", "50.00"), ("purchase", "500.00")])
        self.assertEqual(st["rows"][0]["description"], "Supermercado Prueba")
        self.assertEqual(st["rows"][1]["description"], "Recompensas Qik (cashback)")

    def test_a_statement_that_does_not_add_up_is_not_read(self):
        with self.assertRaisesRegex(s.Unreadable, "do not give the closing balance"):
            s.parse(s.open_pdf(qik_pdf(closing="1,531.00"))[0])

    def test_a_dollar_row_is_not_guessed(self):
        rows = [("16/09/2026", "17/09/2026", ["Tienda Prueba"], "US$ 10.00")]
        with self.assertRaisesRegex(s.Unreadable, "dollar"):
            s.parse(s.open_pdf(qik_pdf(rows))[0])


class BhdTest(Holders):

    def test_a_locked_statement_opens_with_the_holders_cedula(self):
        with self.assertRaisesRegex(s.Unreadable, "no cédula on this machine"):
            s.open_pdf(bhd_pdf())
        s.add_holder("Ana", "000-0000000-2")
        s.add_holder("Beto", "000-0000000-1")
        doc, who = s.open_pdf(bhd_pdf())
        self.assertEqual(who, "Beto")
        st = s.parse(doc)
        self.assertEqual((st["card"], st["cut"], st["due"]), ("9999", "2026-10-07", "2026-11-02"))
        self.assertEqual(st["currencies"]["USD"]["closing"], "25.00")
        self.assertEqual([(r["when"], r["kind"], r["amount"], r["currency"]) for r in st["rows"]],
                         [("2026-09-07", "purchase", "1000.00", "DOP"), ("2026-09-25", "reward", "-200.00", "DOP"),
                          ("2026-09-29", "payment", "-800.00", "DOP"), ("2026-10-05", "purchase", "250.00", "DOP"),
                          ("2026-09-15", "purchase", "25.00", "USD"), ("2026-09-29", "payment", "-10.00", "USD")])
        self.assertEqual(st["rows"][0]["description"], "SUPERMERCADO PRUEBA")

    def test_the_cedula_is_kept_on_this_machine_only(self):
        s.add_holder("Beto", "000-0000000-1")
        with open(s.passwords_path(), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["holders"], [{"name": "Beto", "cedula": CEDULA}])
        self.assertFalse(s.passwords_path().startswith(os.environ["YMIR_DATA_ROOT"]))
        with self.assertRaises(ValueError):
            s.add_holder("Beto", "123")

    def test_rows_that_disagree_with_the_totals_are_not_read(self):
        s.add_holder("Beto", CEDULA)
        with self.assertRaisesRegex(s.Unreadable, "not to the totals"):
            s.parse(s.open_pdf(bhd_pdf(stated=("1,250.00", "999.00")))[0])


def statement_email(sender, data, subject="Estado de cuenta de tu Tarjeta de Crédito QIK",
                    results="mx.google.com; dkim=pass header.i=@qik.com.do header.s=s1"):
    m = EmailMessage()
    m["From"], m["Subject"], m["Authentication-Results"] = sender, subject, results
    m.set_content("Hola,\nTe enviamos tu estado de cuenta.")
    m.add_attachment(data, maintype="application", subtype="pdf", filename="estado.pdf")
    return email.message_from_bytes(m.as_bytes(), policy=email.policy.default)


class EmailTest(Holders):

    def test_a_signed_statement_is_filed_and_passed_on_once(self):
        received = dt.datetime(2026, 10, 16, 9, 0, tzinfo=AST)
        msg = statement_email("no-reply-qik@qik.com.do", qik_pdf())
        ((_, _, proof, (r,)),) = s.handle([("m1", msg, received, [])], {}, put=True)
        self.assertEqual((proof, r["stem"]), (("bank", "Qik"), "Qik-1234-2026-10-15"))
        (path, n, bad), = tray.pending("erwin")
        self.assertEqual((n["kind"], bad, n["data"]["statement"]), ("card_statement", [], "Qik-1234-2026-10-15"))
        self.assertEqual(n["data"]["balances"], {"DOP": {"previous": 500.0, "closing": 1530.0, "minimum": 100.0}})
        self.assertTrue(os.path.exists(os.path.join(s.statements_dir(), "Qik-1234-2026-10-15.pdf")))
        self.assertNotIn("Nombre", json.dumps(s.load_statement("Qik-1234-2026-10-15")))
        ((_, _, _, (again,)),) = s.handle([("m2", msg, received, [])], {}, put=True)
        self.assertIn("already", again)
        self.assertEqual(len(tray.pending("erwin")), 1)

    def test_an_unproven_statement_is_not_read(self):
        msg = statement_email("no-reply-qik@qik.com.do", qik_pdf(), results="mx.google.com; dkim=fail")
        ((_, _, proof, (r,)),) = s.handle([("m1", msg, dt.datetime.now(AST), [])], {}, put=True)
        self.assertEqual((proof, r["problem"]), (None, "not proven to come from the bank"))
        (_, n, _), = tray.pending("erwin")
        self.assertEqual((n["kind"], n["data"]), ("unread_email", {"bank": "Qik", "problem": "not_proven"}))

    def test_a_statement_that_cannot_be_read_is_kept_and_named(self):
        msg = statement_email("no-reply-qik@qik.com.do", qik_pdf(closing="9.99"))
        ((_, _, _, (r,)),) = s.handle([("m1", msg, dt.datetime.now(AST), [])], {}, put=True)
        self.assertIn("closing balance", r["problem"])
        self.assertTrue(os.path.exists(r["filed"]))
        (_, n, _), = tray.pending("erwin")
        self.assertEqual((n["kind"], n["data"]), ("unread_email", {"bank": "Qik", "problem": "unreadable"}))
        s.handle([("m1", msg, dt.datetime.now(AST), [])], {}, put=True)
        self.assertEqual(len(tray.pending("erwin")), 1)

    def test_a_savings_statement_is_filed_and_told_to_nobody(self):
        savings = pdf([["Número de cuenta", "XXXXXXX-000-1", "Balance inicial", "7.63"]], password=CEDULA)
        s.add_holder("Beto", CEDULA)
        msg = statement_email("servicios@bhd.com.do", savings, subject="Estado de cuenta de tu cuenta de ahorro",
                              results="mx.google.com; dkim=pass header.i=@bhd.com.do header.s=s1")
        ((_, _, _, (r,)),) = s.handle([("m1", msg, dt.datetime.now(AST), [])], {}, put=True)
        self.assertIn("savings", r["problem"])
        self.assertTrue(os.path.exists(r["filed"]))
        self.assertEqual(tray.pending("erwin"), [])

    def test_only_statement_emails_are_read(self):
        msg = statement_email("no-reply-qik@qik.com.do", qik_pdf(), subject="Tu factura")
        self.assertEqual(s.handle([("m1", msg, dt.datetime.now(AST), [])], {}), [])


class TrayTest(Holders):

    def test_a_statement_notice_is_checked(self):
        n = tray.card_statement(tray.ref_of("statement|x"), "2026-10-16T09:00:00-04:00", "Qik", "1234",
                                "2026-10-15", "2026-11-10", {"DOP": {"previous": -5.0, "closing": 1530.0,
                                                                     "minimum": 0.0}}, "Qik-1234-2026-10-15")
        self.assertEqual(tray.problems(n), [])
        n["data"]["statement"] = "../../secrets"
        self.assertEqual(tray.problems(n), ["data.statement is not a statement's name, like Qik-1234-2026-10-15"])
        n["data"]["statement"] = "Qik-9999-2026-10-15"
        self.assertEqual(tray.problems(n), ["data.statement does not name this bank, card and cut"])
        n["data"].update(statement="Qik-1234-2026-10-15", due="2026-10-01")
        self.assertEqual(tray.problems(n), ["data.due is not after data.cut"])


def entry(sheet, row, amount, day, concepto):
    return {"sheet": sheet, "row": row, "amount": reconcile.Decimal(amount), "date": dt.date.fromisoformat(day),
            "concepto": concepto, "category": None}


class ReconcileTest(Holders):

    def test_each_row_lands_where_it_belongs(self):
        st = s.parse(s.open_pdf(qik_pdf())[0])
        book = [entry("Sep", 60, "1000.00", "2026-09-15", "Supermercado"),   # a day before, previous sheet
                entry("Oct", 40, "490.00", "2026-10-10", "Tienda Prueba"),    # same merchant, another amount
                entry("Oct", 43, "100.00", "2026-10-04", "Gasolina"),         # same day as the fee, not it
                entry("Oct", 41, "75.00", "2026-10-01", "Cine"),              # not on the statement
                entry("Oct", 42, "60.00", "2026-10-14", "Pizza")]             # the day before the cut
        out = reconcile.reconcile(st, book, "qik")
        self.assertEqual([(r["description"], e["row"]) for r, e in out["matched"]], [("Supermercado Prueba", 60)])
        self.assertEqual([(r["amount"], e["row"]) for r, e in out["differs"]], [(reconcile.Decimal("500.00"), 40)])
        self.assertEqual(out["missing"], [])
        self.assertEqual([r["description"] for r in out["fees"]], ["Fee Banco Prueba"])
        self.assertEqual(sorted(e["row"] for e in out["unmatched"]), [41, 43])
        self.assertEqual([e["row"] for e in out["next"]], [42])
        self.assertEqual(len(out["payments"]) + len(out["rewards"]), 2)
        ((ret, recorded),) = out["returns"]
        self.assertEqual((ret["cancels"]["description"], recorded), ("Farmacia Prueba", None))

    def test_a_charge_still_waiting_in_the_tray_is_not_proposed_again(self):
        st = s.parse(s.open_pdf(qik_pdf())[0])
        waiting = tray.card_charge(tray.ref_of("a"), "2026-10-10T18:00:00-04:00", "Qik", "1234", 500.0, "DOP",
                                   "TIENDA", "2026-10-10T17:00:00-04:00",
                                   created=dt.datetime(2026, 10, 10, 18, 0, tzinfo=AST))
        out = reconcile.reconcile(st, [entry("Sep", 60, "1000.00", "2026-09-16", "Supermercado")], "qik",
                                  [("new", waiting)])
        self.assertEqual(out["missing"], [])
        self.assertEqual([(r["description"], w) for r, w in out["in_tray"]],
                         [("Tienda Prueba", ("new", waiting["id"]))])
        far = reconcile.reconcile(st, [], "qik", [("rejected", dict(waiting, data=dict(waiting["data"], card="9999")))])
        self.assertEqual(len(far["in_tray"]), 0)

    def test_a_different_amount_needs_the_same_merchant_and_a_near_amount(self):
        st = s.parse(s.open_pdf(qik_pdf())[0])
        out = reconcile.reconcile(st, [entry("Oct", 40, "1100.00", "2026-09-16", "Supermercado"),
                                       entry("Oct", 41, "300.00", "2026-10-10", "Tienda Prueba")], "qik")
        self.assertEqual([e["row"] for _, e in out["differs"]], [40])
        self.assertEqual([r["description"] for r in out["missing"]], ["Tienda Prueba"])

    def test_dollars_match_the_dollars_kept_in_the_concepto(self):
        s.add_holder("Beto", CEDULA)
        st = s.parse(s.open_pdf(bhd_pdf())[0])
        book = [entry("Sep", 50, "1425.00", "2026-09-15", "Shop US$25.00 @ 57.00"),
                entry("Sep", 51, "1000.00", "2026-09-08", "Supermercado")]
        out = reconcile.reconcile(st, book, "premia")
        self.assertEqual(sorted(e["row"] for _, e in out["matched"]), [50, 51])
        self.assertEqual([r["description"] for r in out["missing"]], ["TIENDA PRUEBA"])
        self.assertEqual(out["start"], dt.date(2026, 9, 8))

    def test_a_return_of_a_recorded_charge_is_flagged(self):
        st = s.parse(s.open_pdf(qik_pdf())[0])
        out = reconcile.reconcile(st, [entry("Oct", 45, "100.00", "2026-09-20", "Farmacia")], "qik")
        ((_, recorded),) = out["returns"]
        self.assertEqual(recorded["row"], 45)
        self.assertIn("RECORDED in Oct row 45", reconcile.returned(out["returns"][0][0], recorded))


if __name__ == "__main__":
    unittest.main()
