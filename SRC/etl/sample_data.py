# -*- coding: utf-8 -*-
"""
A made-up year for the sample household, in the same shape build_data.py
writes, so the dashboards can be tried (and screenshotted) without a
workbook. Every figure, merchant amount and goal here is invented.

    python3 SRC/etl/sample_data.py            # writes SRC/data/financial.json
    python3 SRC/etl/build_html.py             # then HTML/Financial.html

It overwrites SRC/data/financial.json: run refresh.py afterwards to go back
to your own workbook's data.
"""

import argparse
import datetime as dt
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from build_data import build_derived  # noqa: E402

SRC_ROOT = os.path.dirname(HERE)
OUT = os.path.join(SRC_ROOT, "data", "financial.json")
YEAR = 2026
FILLED = 11  # January to November have movements; December is still open

MONTHS = [  # code, name, emoji, tint, accent, ink, quote (our own lines)
    ("Ene", "Enero", "❄️", "#E4EFFE", "#6FA8DC", "#1B3A57", "Un presupuesto no te quita libertad: te dice dónde está."),
    ("Feb", "Febrero", "💌", "#F4CCCC", "#CC4125", "#5C1A12", "Lo que se anota, se cuida."),
    ("Mar", "Marzo", "🌱", "#F3EBF7", "#9A86C4", "#3B2A56", "Los pequeños gastos también cuentan una historia."),
    ("Abr", "Abril", "🌧️", "#E3F2EE", "#4E9C8A", "#173D35", "Ahorrar primero, gastar después."),
    ("May", "Mayo", "🌸", "#FDEBD9", "#E08A3C", "#5A3110", "Cada peso con un nombre."),
    ("Jun", "Junio", "☀️", "#FFF4CC", "#D9A400", "#4D3A00", "La mitad del año: buen momento para mirar atrás."),
    ("Jul", "Julio", "🏖️", "#DDF1FA", "#2E8BC0", "#0F3348", "Viajar también se planifica."),
    ("Ago", "Agosto", "🌻", "#FCEFD5", "#C98A1B", "#4A3208", "Menos sorpresas, más tranquilidad."),
    ("Sep", "Septiembre", "📚", "#E9EDF6", "#5B6EAE", "#1F2A4D", "Volver a la rutina, volver al plan."),
    ("Oct", "Octubre", "🎃", "#FBE4D6", "#D2691E", "#4F240A", "Un mes ordenado empieza por una buena lista."),
    ("Nov", "Noviembre", "🍂", "#F1E6DA", "#A0703C", "#3E2914", "Agradecer también es revisar en qué se fue el dinero."),
    ("Dic", "Diciembre", "🎄", "#E2F0E6", "#3E8E5A", "#143823", "Cerrar el año con las cuentas claras."),
]

INCOME = [("💼 Salario Beto", 62000), ("💼 Salario Ana", 54000), ("💻 Freelance", 8000), ("💳 Cashback", 900)]
FIXED = [  # category, budget, merchants
    ("🏠 Renta", 28000, ["Pago de renta"]),
    ("💡 Electricidad", 4200, ["Edesur"]),
    ("💧 Agua, basura y gas", 1600, ["Propagas", "Ayuntamiento"]),
    ("📶 Internet", 2300, ["Altice"]),
    ("📱 Teléfono", 2100, ["Claro"]),
    ("🛒 Supermercado", 18000, ["Supermercado Nacional", "La Sirena", "Bravo", "Jumbo"]),
    ("📺 Suscripciones", 1500, ["Netflix", "Spotify", "iCloud"]),
    ("🩺 Salud", 3000, ["Farmacia Carol", "Consulta médica"]),
]
VARIABLE = [
    ("🌮 Comida callejera", 4500, ["PedidosYa", "Starbucks", "Pizzarelli"]),
    ("🚕 Uber / Taxi", 2500, ["Uber", "InDrive"]),
    ("🛵 Combustible y peajes", 5000, ["Shell", "Texaco", "Paso Rápido"]),
    ("🎉 Salidas", 4000, ["Cine", "Restaurante", "Bar"]),
    ("🛍️ Compras en línea", 3500, ["Amazon", "Shein", "Temu"]),
    ("👗 Ropa y accesorios", 3000, ["Zara", "Bershka"]),
    ("🎁 Regalos", 2000, ["Regalo cumpleaños", "Detalle"]),
    ("🥬 Verdulero", 2200, ["Verdulero del barrio"]),
    ("💇 Cuidado personal", 2500, ["Peluquería", "Barbería"]),
    ("🐾 Mascotas", 1800, ["Veterinaria", "Pet Shop"]),
]
SAVINGS = [  # name, category, currency, target, monthly
    ("Fondo de emergencia", "💰 Fondo de emergencia", "DOP", 150000, 6000),
    ("Viaje a México", "🧳 Viaje", "USD", 1500, 120),
    ("Ahorro para casa", "🏠 Ahorro para casa", "DOP", 400000, 8000),
]
DEBTS = [  # name, category, principal, annual rate, term, monthly payment
    ("Préstamo del carro", "🏦 Préstamo carro", 480000, 0.12, 48, 12640),
    ("Préstamo personal", "🏦 Préstamo personal", 90000, 0.18, 24, 4490),
]
CARDS = [  # name, bank, currency, limit, balance, cut, due, minimum, apr
    ("Visa Clásica", "Banco Uno", "DOP", 80000, 23450.5, 15, 10, 1500, 0.60),
    ("Mastercard Oro", "Banco Dos", "DOP", 120000, 41210.0, 25, 20, 2600, 0.62),
    ("Visa Dólares", "Banco Uno", "USD", 1500, 214.8, 15, 10, 25, 0.24),
]


def line(category, budget, actual, currency="DOP"):
    return {"category": category, "budget": float(budget), "actual": round(float(actual), 2), "currency": currency}


def total(items, currency="DOP"):
    keep = [i for i in items if i["currency"] == currency]
    return {"budget": round(sum(i["budget"] for i in keep), 2), "actual": round(sum(i["actual"] for i in keep), 2)}


def month(index, rnd):
    code, name, emoji, tint, accent, ink, quote = MONTHS[index]
    filled = index < FILLED
    txs, fixed, variable = [], [], []
    for group, out in ((FIXED, fixed), (VARIABLE, variable)):
        for category, budget, merchants in group:
            spent = 0.0
            if filled:
                parts = 1 if len(merchants) == 1 and group is FIXED and category != "🛒 Supermercado" else rnd.randint(2, 6)
                target = budget * rnd.uniform(0.7, 1.12)
                for _ in range(parts):
                    amount = round(target / parts * rnd.uniform(0.6, 1.4), 2)
                    day = rnd.randint(1, 28)
                    txs.append({"category": category, "amount": amount,
                                "date": dt.date(YEAR, index + 1, day).isoformat(),
                                "concept": rnd.choice(merchants)})
                    spent += amount
            out.append(line(category, budget, spent))
    income = [line(c, b, b * (rnd.uniform(0.6, 1.4) if "Freelance" in c else 1) if filled else 0) for c, b in INCOME]
    savings = [line(cat, monthly, monthly if filled else 0, cur) for _, cat, cur, _, monthly in SAVINGS]
    debts = [line(cat, pay, pay if filled else 0) for _, cat, _, _, _, pay in DEBTS]
    totals = {"fixed": total(fixed), "variable": total(variable), "savings": total(savings),
              "debtPayments": total(debts), "income": total(income)}
    spent = totals["fixed"]["actual"] + totals["variable"]["actual"]
    totals["spent"] = round(spent, 2)
    totals["balance"] = round(totals["income"]["actual"] - spent - totals["savings"]["actual"]
                              - totals["debtPayments"]["actual"], 2)
    txs.sort(key=lambda t: t["date"])
    return {"code": code, "name": name, "emoji": emoji, "theme": {"tint": tint, "accent": accent, "ink": ink},
            "quote": quote, "income": income, "fixed": fixed, "variable": variable, "savings": savings,
            "debtPayments": debts, "transactions": txs, "totals": totals, "orphanCategories": [], "orphanTotal": 0}


def build(seed=7):
    rnd = random.Random(seed)
    months = [month(i, rnd) for i in range(12)]
    codes = [m["code"].upper() for m in months]

    summary_months = [{"code": m["code"], "label": m["emoji"] + m["name"], "income": m["totals"]["income"]["actual"],
                       "expenses": m["totals"]["spent"], "debt": m["totals"]["debtPayments"]["actual"],
                       "savings": m["totals"]["savings"]["actual"]} for m in months]
    inc = sum(m["income"] for m in summary_months)
    exp = sum(m["expenses"] for m in summary_months)
    debt_actual = sum(m["debt"] for m in summary_months)
    sav_actual = sum(m["savings"] for m in summary_months)
    summary = {"totalIncome": round(inc, 2), "totalExpenses": round(exp, 2),
               "annualBalance": round(inc - exp - debt_actual - sav_actual, 2),
               "savingsBudgeted": float(sum(s[4] for s in SAVINGS if s[2] == "DOP") * 12),
               "savingsActual": round(sav_actual, 2),
               "debtBudgeted": float(sum(d[5] for d in DEBTS) * 12), "debtActual": round(debt_actual, 2),
               "months": summary_months}

    debts = []
    for name, cat, principal, rate, term, pay in DEBTS:
        paid = pay * FILLED + pay * 6  # six payments made the year before
        total_to_pay = pay * term
        remaining = total_to_pay - paid
        debts.append({"name": name, "category": cat, "principal": float(principal), "startMonth": "JUL",
                      "annualRate": rate, "termMonths": float(term), "monthlyPayment": float(pay),
                      "interestByTerm": round(total_to_pay - principal, 2),
                      "interestByPayments": round(total_to_pay - principal, 2), "totalToPay": float(total_to_pay),
                      "paid": float(paid), "remaining": float(remaining), "progress": round(paid / total_to_pay, 4),
                      "remainingPct": round(remaining / total_to_pay, 4),
                      "monthsAtCurrentRate": round(remaining / pay, 1),
                      "schedule": [{"month": c, "amount": float(pay if i < FILLED else 0)} for i, c in enumerate(codes)]})
    owed = sum(d["totalToPay"] for d in debts)
    paid = sum(d["paid"] for d in debts)
    debt_summary = {"totalOwed": owed, "paid": paid, "remaining": owed - paid}

    savings = []
    for name, cat, cur, target, monthly in SAVINGS:
        saved = monthly * FILLED + (monthly * 4 if cur == "DOP" else 0)
        savings.append({"name": name, "category": cat, "currency": cur, "target": float(target), "saved": float(saved),
                        "remaining": float(target - saved), "progress": round(saved / target, 4),
                        "monthsToGoal": round((target - saved) / monthly, 1),
                        "schedule": [{"month": c, "amount": float(monthly if i < FILLED else 0)} for i, c in enumerate(codes)]})
    dop = [s for s in savings if s["currency"] == "DOP"]
    savings_summary = {"totalSaved": sum(s["saved"] for s in dop), "totalRemaining": sum(s["remaining"] for s in dop),
                       "sheetTotalSaved": sum(s["saved"] for s in dop), "sheetTotalRemaining": sum(s["remaining"] for s in dop)}

    rollup_totals = {}
    for m in months:
        for block in ("fixed", "variable"):
            for item in m[block]:
                r = rollup_totals.setdefault(item["category"], {"fixed": 0.0, "variable": 0.0})
                r[block] += item["actual"]
    grand = sum(r["fixed"] + r["variable"] for r in rollup_totals.values()) or 1
    rollup = sorted(({"category": c, "fixed": round(r["fixed"], 2), "variable": round(r["variable"], 2),
                      "total": round(r["fixed"] + r["variable"], 2),
                      "share": round((r["fixed"] + r["variable"]) / grand, 4)} for c, r in rollup_totals.items()),
                    key=lambda x: -x["total"])

    cards = [{"name": n, "isExample": False, "bank": b, "limit": float(lim), "balance": bal, "cutDay": float(cut),
              "dueDay": float(due), "minimum": float(mn), "apr": apr, "currency": cur}
             for n, b, cur, lim, bal, cut, due, mn, apr in CARDS]

    return {
        "meta": {"generatedAt": dt.datetime.now().isoformat(timespec="seconds"), "source": "sample (sample_data.py)",
                 "currency": "RD$", "locale": "es-DO", "year": YEAR, "warnings": []},
        "summary": summary, "months": months, "debts": debts, "debtSummary": debt_summary,
        "savings": savings, "savingsSummary": savings_summary, "categoryRollup": rollup, "cards": cards,
        "derived": build_derived(months),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args()
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(build(), fh, ensure_ascii=False, indent=1)
    print(f"sample data written: {a.out}")


if __name__ == "__main__":
    main()
