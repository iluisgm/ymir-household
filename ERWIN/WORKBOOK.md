# The Financial workbook, cell by cell

Erwin's working knowledge of the Financial workbook
(`EXCEL DATA/Planifesto 2026.xlsx`, named `Financial <year>.xlsx` from 2027): where
everything is, what each figure means, where each kind of entry goes, and the
traps. Erwin is defined in `.claude/agents/erwin.md`; this is
the map it reads at the start of every session.

Everything here was measured against the live workbook on **2026-09-22**, on
a copy, with the file untouched (the card redesign of 2027, *Cards in the
ledger* and *The other sheets*, was measured on 2026-10-31). The workbook is the source of truth: if a
coordinate here stops matching its label, trust the label, say so, and fix
this file. The ETL (`SRC/etl/build_data.py`) anchors on labels rather than
coordinates for exactly that reason, because the template has drifted before.

---

## Reading it safely

```python
import sys, openpyxl
sys.path[:0] = [".", "SRC/etl"]            # run from the repo root
import ymir_paths
from build_data import read_copy           # copies to a temp file and checks the copy is whole
path = read_copy(ymir_paths.current_workbook())   # another year's: workbook_for_year(2027)
values   = openpyxl.load_workbook(path, data_only=True)    # what Excel last computed
formulas = openpyxl.load_workbook(path, data_only=False)   # the formulas themselves
# Never call .save() on either. See Traps, 3.
```

- **Always go through a copy.** OneDrive can hand back a truncated file
  mid-sync, and on Windows Excel locks the original (CLAUDE.md, *Gotchas*).
- `data_only=True` gives the **cached** results, which are what Excel computed
  at its last save. They are current as long as the file was last saved by
  Excel.
- `SRC/data/financial.json` (after `python3 SRC/etl/build_data.py`) is the
  same data, normalized and reconciled against RESUMEN. It is the easier
  place for totals, trends and rollups. It drops dates stored as text (none
  since 2026-09-23; see *Known issues*, 1), and it shows the savings total as 10,000 where
  `Ahorros!C8` says 10,400 (*Traps*, 4).

## The sheets

| Sheet | What it is | Writable by Erwin |
|---|---|---|
| `Tutorial` | The template's instructions. `B6` holds `RD$`, the currency label every marker cell points at | Never. Changing `B6` relabels the whole workbook |
| `PLAN` | Goals: short, medium and long term (`M5:O12`), an action plan (`F26:J…`), goals already met (`M29:O…`, with a checkbox in `M`) | When asked |
| `Ene` … `Dic` | Twelve budget cycles (below) | Yes, through the procedure |
| `Deudas` | One band per loan: terms, payments pulled in from the month sheets, progress | Loan terms only, when asked |
| `Tarjetas` | Credit cards, one row each: limit, balance, cut and due days, minimum, rate. From 2027 one table per card and currency, with the latest statement, today's balance, available, % de uso, the next due date and two charts (*The other sheets*) | The typed figures only, when they give them: never a formula column |
| `Ahorros` | One band per savings goal: target, contributions pulled from the month sheets | Targets only, when asked |
| `RESUMEN` | The year: income, expenses, balance, month by month | Never. All formulas |
| `Consolidado Manual` | Hidden. Column A is one live `UNIQUE(FILTER(VSTACK(…)))` over every month's blocks | Never touch `A2` |
| `Categorias` | Every dropdown's list: `A` GASTOS, `B` GRUPO, `D` DEUDAS, `F` AHORROS, `H` how-to, and from 2027 `J` TARJETAS | Append only (below) |
| `Sheet1` | Empty. Harmless leftover | Ask before removing it |

## A month sheet

The layout is **identical in all twelve months** (checked 2026-09-22). The
only exception is the small Ingresos/Gastos summary, which sits at `S6:U7`
everywhere except `Ago` (`T4:V5`).

**Two layouts, by year.** Gastos Fijos and Gastos Variables have 19 rows in
2026 (rows 15–33, totals in row 34) and 25 rows from 2027 (rows 15–39,
totals in row 40; CATEGORIES-2027.md). Only columns `L:X` moved: the ledger,
Ingresos, Ahorros/Deudas (`Z:AD`) and the card block are where they were,
and what sits below the two blocks is six rows lower. Below, *T* is the
blocks' total row: 34 in 2026, 40 from 2027. The code never assumes it: it
reads the rows from the month itself, the first row below the `Categoría`
header to the row whose `=SUM` totals them (`SRC/etl/block_layout.py`;
`python3 SRC/etl/block_layout.py <file>` prints each month's).

| Block | Where | What the columns hold |
|---|---|---|
| Title and quote | `B2`, `B4` | |
| Copy last month's budget | `B9`, a checkbox | Drives every `=IF($B$9=TRUE, <prev>!…, 0)` budget cell |
| **Ingresos** | rows 14–18 | `B` source · `G` Estimado (expected) · `I` Actual (received). `F`/`H` are currency markers |
| Income totals | row 22 | `D22` received `=SUM(I14:I18)` · `G22` total budgeted `=N<T>+U<T>+AB22+AB34` (`=N34+U34+…` in 2026, `=N40+U40+…` from 2027; `AB34` is Deudas and never moves) · `I22` **Pendiente por presupuestar** `=D22-G22` |
| Month summary | row 26 | `C26` saved `=AD22` · `E26` paid on loans `=AD34` · `G26` **Disponible para gastar** `=D22-I26` · `I26` **Gastado hasta ahora** `=P<T>+W<T>+C26+E26` |
| **Gastos Fijos** | header `L14`, rows 15–33, total row 34 (2026); rows 15–39, total row 40 (2027 on) | `L` category · `N` Presupuestado · `P` Actual, a `SUMIF` over the ledger |
| **Gastos Variables** | header `S14`, rows 15–33, total row 34 (2026); rows 15–39, total row 40 (2027 on) | `S` category · `U` Presupuestado · `W` Actual, a `SUMIF` over the ledger |
| **Abono a Ahorros** | header `Z14`, rows 15–21, total row 22 | `Z` goal · `AA` currency marker (`USD$` for `🧳 Viaje` in some months) · `AB` Presupuestado · `AD` Actual, **typed** |
| **Abono a Deudas** | header `Z26`, rows 27–33, total row 34 | `Z` loan · `AB` Presupuestado · `AD` Actual, **typed** |
| **Ledger** (TRANSACCIONES) | header row 31, entries from row 32 | `B` CATEGORÍA · `D` the `RD$` marker, a formula already filled down to about row 270, so never type in `D` · `E` the amount (the `MONTO` header sits over `D`, but the number goes in `E`) · `F` FECHA · `H` CONCEPTO · `J` REF. BOT, reserved for the bot · `K` TARJETA, **2027 on**: which card paid, from the `PF_Tarjetas` dropdown (*Cards in the ledger*) |
| **Tarjetas este mes** (2027 on) | `AJ1:AM11`, beside the charts | Row 2 headers; rows 4–10 one card each, its label read from `Categorias!J2:J8` (`AJ`); `AK` *Gastado en el mes*, a `SUMIFS` of `E` by `K`; `AL` *Pagado en el mes*, a `SUMIF` of Abono a Deudas (`Z27:Z33`/`AD27:AD33`) by the card's `Tarjetas!Y` category, blank while that is not chosen; `AM` *Disponible hoy*, the card's peso line in `Tarjetas!J`; row 11 totals. All formulas: never type here. The doughnut *Gasto del mes por tarjeta* sits in `AO1:AR11` |
| Below the blocks | row 36 on (2026), row 42 on (2027 on) for `L` and `S`; `Z36` for Notas in both | `L` Libro de <mes> and the shopping list · `S` Gastos NO planificados (Artículo / Emoción Generada) · `Z` Notas. Not financial; leave them alone unless asked |

The income sources in rows 14–18 are `🎧Music`, `🏦Inversiones`,
`💳Cashbacks`, `💵Intereses ` (with a trailing space) and `🤑Extra` in every
month except `Abr`, whose row 17 reads `🍃Cashbacks `.

**What the three headline figures mean.** Every "how much is left" question
comes back to one of them, so be exact about which:

- **Gastado hasta ahora** (`I26`) = fijos + variables + savings contributions
  + loan payments. In this template, saving and paying down debt count as
  "spent". RESUMEN's *Gastos* is this figure.
- **Disponible para gastar** (`G26`) = income **received** − gastado. It is
  negative early in a cycle simply because no income has been recorded yet.
  That is timing, not overspending.
- **Pendiente por presupuestar** (`I22`) = income received − everything
  budgeted. It is a zero-based budget: every peso of income should end up
  assigned to something.

## Cycles: which sheet an entry belongs to

**Month sheets follow the credit cards' statement cycles, not calendar
months.** Ana explained it on 2026-09-22, and every ledger row of the year
agrees. **The font colour of an amount says which card paid it**, and each card
has its own cycle. A sheet takes each card's charges from the cycle that
**ends** in that month:

| Colour of the amount (`E`) | Card | Cycle | So the `Oct` sheet holds |
|---|---|---|---|
| Green, `FF5D7946` | BHD Visa Premia (`Tarjetas` row 15, cut day 7) | the 8th to the 7th of the next month | Sep 8 – Oct 7 |
| Blue, `FF5E6C9E` in Ene–Ago, `FF417596` in Sep–Oct | Qik Mastercard 1 (`Tarjetas` row 9, cut day 15) | the 16th to the 15th of the next month | Sep 16 – Oct 15 |
| Terracotta, `FF9B5E31` | **Cash** | none: the **calendar month** it was spent in (confirmed 2026-09-23) | September's cash goes in `Sep`, October's in `Oct` |
| Mauve, `FF925A7A` | The Popular JetBlue card, **no longer used**. Its dates fit a cut on the 10th | | Last used in `Ago` |

The colours are the softened ones from the redesign (PHASE2.md §10), which is
why blue has two shades. When writing, use the shade that sheet already uses.
`Ene` also has black and purple amounts from before the system settled.

**For an expense, "which card, or cash?" is therefore part of the entry.** It
decides the sheet (the cycle that contains the date) and the colour of the
amount. A
charge on the 10th of October goes to `Nov` if it was paid with Premia (cycle
Oct 8 – Nov 7), but to `Oct` if it was paid with Qik (cycle Sep 16 – Oct 15).

The open cycle for each card follows from today's date, and cash goes in the
sheet of the calendar month it was spent in. Nothing has been entered in
`Nov` or `Dic` yet.

**`SRC/etl/cycles.py` does this arithmetic.** For example,
`python3 SRC/etl/cycles.py premia 2026-10-09` gives the sheet (`Nov`), the
colour (`5D7946`) and the cycle (Oct 8 to Nov 7). It warns when a cycle
falls outside the current workbook's year: Premia charges from Dec 8 and Qik
charges from Dec 16 belong to the next year's `Ene`, and it names that
year's workbook or says it does not exist yet. `cycles.py check` puts
every dated ledger row through it (`--year 2027` for another year's). On 2026-09-24, 390 rows sat where their
card's cycle says. Four did not: `Ene!F99`, `Jun!F34`, `Ago!F39` and
`Ago!F49`, which are real dates and were left alone. The 34 amounts in
`Ene` with no card colour were not checked.

## A new year's workbook

`python3 SRC/etl/new_year.py 2027` makes `Financial 2027.xlsx` from 2026's
workbook, in early December, before the first charge of 2027's `Ene`. It
keeps the format, categories, budgets, cards and terms. It empties the
twelve months' entries: the ledger, the actuals, the lists below the blocks,
and their notes. The opening balances (`Deudas` row 8 and `Ahorros` row 9 of
each real loan and goal) are left blank, with a note saying to fill them on
January 1. From 2027 it also applies the card redesign
(`SRC/etl/redesign_cards.py`): the `TARJETA` column, the new `Tarjetas`
table and charts, and the card block of every month, built from the old
`Tarjetas` lines, the card map and Joy's statements. Excel itself makes the
edits, and the script then compares the new file with the old one
(`new_year.py check <old> <new>`); the cells the redesign owns are set apart
there and checked by `redesign_cards.py check` instead.

## Recording entries: where each kind goes

| They say | It goes to | How |
|---|---|---|
| An expense | The sheet whose cycle, for the card that paid, contains the date (see *Cycles*; cash goes by calendar month), in the row after the last used one | `B` category from the dropdown · `E` amount, in the colour of the card or of cash · `F` date · `H` concepto · `J` left empty · `K` (2027 on) the card's label, or `Efectivo/Transferencia` for cash and transfers |
| Income received | `I14:I18`, the source's row | `=amount` if the cell is empty, otherwise append `+amount` to its sum: `=22000+23000.50` becomes `=22000+23000.50+24000` |
| Income expected | `G14:G18` | A plain number |
| A savings contribution | `AD15:AD21`, the goal's row | Same `=a+b` convention |
| A loan payment | `AD27:AD33`, the loan's row | Same convention. `Deudas` picks it up by itself |
| A budget amount | `N` Fijos · `U` Variables · `AB` Ahorros and Deudas · `G` income | A plain number. If the cell holds `=IF($B$9=TRUE,…)`, a number stops it following the previous month, so say so |
| A new expense category | `Categorias!A`, the first empty row, plus its GRUPO in `B` | **2026:** then, as a second change, give it a row in the month's Variables block: write the name in a free `S` cell (rows 15–33). Its `W` formula is already there (PHASE2.md §8.10), but check where that formula starts (*Traps*, 2). Fijos is full in ten months (PHASE2.md §8.11). **2027 on:** *A new category, 2027 on*, below |
| "We paid the card" | **Not an expense** | The charges it pays were the expenses. In 2026, interest and fees are expenses (`💳 Tarjeta de crédito`); from 2027 they are not recorded (*2027's categories*). Ask when unsure: how card balances relate to the ledger is still open (PHASE2.md §6) |
| A cash advance or a loan disbursement (2027 on) | **Not an expense** | Used to pay a loan, it is a payment in *Abono a Deudas* (`AD27:AD33`, the loan's or card's row), proposed as a change of its own. In 2026 how to record one is undecided: ask |
| A card statement | `Tarjetas`, that card's row: bank **and** currency | Only the figures they give you |
| A new loan or savings goal | A `Deudas`/`Ahorros` band, the `Categorias` `D`/`F` list, and the month blocks | Structural. Plan it step by step with them |

**House conventions**

- **Running sums.** The Actual cells in the income, savings and debt blocks
  are `=a+b+c`, one term per deposit or payment, so each stays visible. Never
  collapse a sum into its total.
- **Concepto** is the merchant as they would say it, plus a note when it
  helps: `La Sirena`, `Renta Octubre`, `Uber - Casa de Genesis`,
  `Regalo - Bday Nadeige`.
- **Dates are real dates, never text.** Type them as `2026-09-21`, which
  Excel reads the same way on every machine (see *Known issues*, 1).
- **Amounts** are positive, in pesos.
- **Dollars.** The ledger has no currency column, so a dollar charge is
  converted to pesos, with the original kept in the concepto
  (`Amazon US$45.00 @ 58.90`). It is never recorded as if it were pesos.
  **Always ask them for the rate** the bank applied; they look it up and tell
  you (decided 2026-09-22). Never pick a rate yourself. The house precedent is
  `Sep!AB16`, `=400*57` (US$400 at 57).
- **An unexpected category can be deliberate.** They sometimes file a
  purchase under another category to stay within the month's budget
  (*What they have told us*, 2026-09-24). Never correct a past entry's
  category for consistency. In a confirmation, suggest a category and take
  their choice.
- **Template formulas are never overwritten.** The template says it itself:
  *"Si una celda tiene fórmula, NO escribas en ella"* (`Tutorial!B19`). The
  only formulas you extend are the house's own `=a+b+c` sums.

**Checks before an expense row goes in**

1. **The exact category string.** It comes from `Categorias!A` of the
   entry's own workbook (2026's names in 2026, 2027's from 2027), through the
   dropdown, and is never retyped. Many categories carry invisible
   characters (VS16, ZWJ) that a retyped copy will not reproduce, and the
   `SUMIF` compares bytes (PHASE2.md §8.1).
2. **It has a row this month** in `L15:L33` or `S15:S33` (2026), `L15:L39`
   or `S15:S39` (2027 on). If it does not, the
   money is invisible to the month's totals (PHASE2.md §4.5). Adding the row
   is a separate change.
3. **The ledger row is inside that category's `SUMIF`.** Read the `P` or `W`
   formula on the category's row. The ledger row must fall inside its
   `B<start>:B<end>`, at both ends (*Traps*, 2).
4. **Not a duplicate.** The same amount within a few days, in this cycle or a
   neighbouring one, or the same concepto and amount: ask before adding.
5. **The row** goes directly after the last used ledger row, never into a gap,
   and never past the end of its category's range (PHASE2.md §4.4).

`write.py` makes checks 1–3, and the range in 5, again by itself, and stops
the plan if one fails (PHASE2.md §14). Make them anyway, so that the
confirmation you show is right the first time.

## Writing a plan

`SRC/etl/write.py` takes a JSON plan (its docstring has the full format).
First guard every cell you will touch, with what is in it now, then list the
changes. `expect` lists the cells whose content changes. `moves` is the
amount every dependent total moves by; use `null` when nothing may move
(dates, conceptos) and `"any"` for several amounts in one change. The
card colours are Premia `5D7946`, Qik `417596` (the shade Sep–Oct use) and
cash `9B5E31`.

**An expense**, in the first free ledger row:

```json
{"what": "Oct: 🛒 Supermercado 2,348.00, La Sirena, 2026-09-21, Qik",
 "expect": ["Oct!B51", "Oct!E51", "Oct!F51", "Oct!H51"], "moves": 2348.00,
 "ops": [
  {"op": "guard", "cell": "Oct!B51", "empty": true}, {"op": "guard", "cell": "Oct!E51", "empty": true},
  {"op": "guard", "cell": "Oct!F51", "empty": true}, {"op": "guard", "cell": "Oct!H51", "empty": true},
  {"op": "set", "cell": "Oct!B51", "category": "🛒 Supermercado"},
  {"op": "set", "cell": "Oct!E51", "number": 2348.00},
  {"op": "color", "cell": "Oct!E51", "rgb": "417596"},
  {"op": "set", "cell": "Oct!F51", "date": "2026-09-21", "format": "mm/dd/yyyy"},
  {"op": "set", "cell": "Oct!H51", "text": "La Sirena"}]}
```

**From 2027, the same expense also says which card paid**, in `K`: one
more guard (`{"op": "guard", "cell": "Ene!K32", "empty": true}`), `K` in
`expect`, and `{"op": "set", "cell": "Ene!K32", "card": "Qik ···1111"}`.
`card` copies the label from the `TARJETAS` list inside Excel, like
`category`; a label not on the list, byte for byte, stops the plan. The
plan's `"year": 2027` names the workbook. Cash and transfers take
`"card": "Efectivo/Transferencia"`. A 2026 plan has no `K`.

**Renaming a label** (a replaced card, 2026-11-15): guard and set the cells
that hold it (`Categorias!J`, `Tarjetas!B` and `E`), `"moves": null`, and
add `"relabel": {"Qik ···2222": "Qik ···1111", "2222": "1111"}`. Every
month's card block (`AJ`) and the charts' helper columns show the label
through formulas; without `relabel` the gates count each of them as a
moved total and stop. A label the ledger's `K` already uses needs those
rows in the same plan.

**Income, or a savings or loan payment**, appended to a running sum. Guard
the cell with its current *value*, then write the whole sum again with the new
term: `{"op": "guard", "cell": "Oct!I14", "number": 46072.24}` then
`{"op": "set", "cell": "Oct!I14", "formula": "=22000+23000.50+24000"}`, with
`"moves": 24000`. An empty cell takes `"formula": "=24000"`.

**Removing an entry without leaving a gap.** Copy each row below it one row
up, then copy an empty row onto the last one:
`{"op": "copy", "from": "Oct!B51:J51", "to": "Oct!B50"}`, then
`{"op": "copy", "from": "Oct!B52:J52", "to": "Oct!B51"}`. `copy` carries the
value, colour and dropdown together. `"moves"` is the removed amount. In a
workbook with the TARJETA column (2027 on) the rows are `B:K`, never `B:J`,
or the card labels stay behind on the wrong rows.

**Fixing a date**: guard the cell as it is (`"text": "09/19/2026"`, or
`"date": "2026-08-09"` for a swapped one), then `set` the real date. Use
`"moves": null`, because no total depends on a date.

**A plan that would hide money stops before anything happens.** `write.py`
refuses a ledger amount that no total would count. That covers an amount
with no category, a category with no row in that month's blocks, one listed
twice, and a row outside its category's `SUMIF` range. The message names the
cell and the range. Tell them why; the fix is a change of its own.

`category` copies the string from `Categorias` inside Excel, so it is never
retyped. A category that is not there, byte for byte, stops the plan before
anything happens.

## Cards in the ledger (2027 on)

From the 2027 workbook, every month's ledger has a `TARJETA` column, `K`,
beside `REF. BOT`. Its dropdown is `PF_Tarjetas`, the `TARJETAS` list in
`Categorias` (column `J`): one label per card, then
`Efectivo/Transferencia`. A label is the bank and the last four
(`Qik ···1111`, `BHD ···5050`), or the bank and the card's name when the
last four are not known (`BHD Visa Mi Pais`). **Fill it for every
expense**: the card that paid, or `Efectivo/Transferencia`. The month's card
block (`AJ1:AM11`) and the `Tarjetas` sheet (`W`, *Cargos desde el corte*)
add it up with `SUMIFS`, so a row without it is spent but on no card, and the
card's balance and available do not move. A charge in dollars keeps `US$` in
its concepto, and `Tarjetas!W` leaves it out of the peso line. The amount's colour stays as well: `cycles.py` and
`reconcile.py` still read it. The 2026 workbook has no `K`; nothing changes
there. `SRC/etl/redesign_cards.py` builds all of this (*A new year's
workbook*).

## The merchant list

`SRC/etl/merchants.py` keeps which category each merchant's charges go to,
and how the house writes the merchant's name. It is seeded from the ledger,
and it lives in the data half (`DIVISIONS/erwin/merchants.json`),
never in git, because it is built from their spending.

- `python3 SRC/etl/merchants.py find "<merchant as the bank writes it>"
  --year <year>` suggests the concepto and the category, in that year's
  names (the year the charge's cycle lands in; default this year). `ASK:`
  means the category varies for that merchant, so offer the options
  instead of one. `UNKNOWN` means the list has never seen it, so ask them
  what it is. `NOT AN EXPENSE` (2027 on) is below.
- When they answer, record it:
  `merchants.py teach "<the bank's name>" --concepto "…" --category "…"
  --by Ana [--year 2027]`. What they taught wins over the ledger and survives a
  rebuild. The category must be that year's `Categorias` string, byte for
  byte.
- After new entries, `merchants.py build` reseeds the list from the ledger.

For a 2026 charge it has three sources, in this order:

1. what they taught;
2. their own ledger;
3. `ERWIN/brands.json`, 66 well-known Dominican and online merchants
   (fuel stations, pharmacies, supermarkets, couriers, utilities,
   subscriptions, fast food, travel).

The brand list is researched public knowledge, kept in the repo. A brand
is used only when the first two do not know the merchant, and its keys
match only whole words. `ASK:` also appears when the suggestion rests on a
single ledger row that another match disagrees with. For example, one
"Burger King" was filed under `🛒 Supermercado`, but the brand says fast
food.

**For a 2027 charge** (CATEGORIES-2027.md §4) the list is the same, still
in 2026's names, and each old name is translated through the map in
`ERWIN/categories_2027.json`. The order is:

1. what they taught for 2027 (`teach --year 2027`, kept on the entry as
   `category_2027`, beside its 2026 `category`; a merchant taught only for
   2027 has `"category": null` and 2026 never sees it);
2. what they taught before, unless Beto's defaults name the merchant with a
   key at least as long (a longer taught key, `UBER EATS MARKET`, is a more
   specific merchant than the default `UBER EATS`);
3. Beto's defaults, `DIVISIONS/erwin/merchant_defaults_2027.json` in the
   data half (it names people). Their keys match as whole words, like the
   brands, and the longest key wins: `UBER EATS` is Comida callejera, `UBER`
   is Uber / Taxi. A missing file means no defaults; a broken one is
   reported (`DEFAULTS:`) and ignored;
4. the ledger and the brands, ranked against each other as for 2026.

A translation that lands on `null` (a category gone in 2027, such as
`🐾 Veterinaria`) makes the suggestion an `ASK:`. A bank name with one of
the defaults' `not_expenses` words (`DESEMBOLSO`, `AVANCE`, `COMISION
AVANCE`, `INTERES`, each matching the start of a word, so `INTERESES` too)
is `NOT AN EXPENSE`: never proposed as an expense in 2027. `merchants.json`
is never migrated: it stays in 2026's names.

A suggestion is never a decision: the category goes in the confirmation,
and they say yes to it. Built on 2026-09-24 from 427 rows: 161 merchants,
of which 14 have a category that varies (Dragon de Oro, PedidosYa, MJ and
others). BHD's `LA SIRENA J CONTRERAS` already finds La Sirena. Ana taught
`PedidosYa*Market`, `PedidosYa*Plus` and `SHEIN` the same day.

## From a notice to an entry

`SRC/etl/intake.py` turns a card-charge notice from Joy into the
message they approve in *Finance*, and into the plan `write.py` runs. It
never writes the workbook itself.

- **Whose card:** from the card map, `DIVISIONS/erwin/cards.json` in
  the data half. It holds Ana's Qik and BHD Premia cards, and Beto's Qik
  card with the cycle `off`: his cards are not in the Financial workbook, so a
  charge on one is asked about, never proposed as an entry
  (`intake.py cards add <bank> <last4> --cycle off --owner Beto`). An
  unknown card is asked about.
- **The sheet and colour** come from that card's cycle (*Cycles*), in the
  workbook of that cycle's year. A cycle whose year has no workbook yet
  waits.
- **The concepto and category** come from the merchant list (*The merchant
  list*), in the names of the year the cycle lands in: options when it says
  `ASK`, a question when it does not know. From 2027 also:
  - **a trip** (`DIVISIONS/erwin/trips.json`, `SRC/etl/trips.py`): a charge
    dated inside one, both ends included, is proposed in `✈️ Vuelos`,
    `🏨 Alojamiento` or `🚙 Renta de vehículo` when that is the merchant's own
    category, otherwise in `🧳 Gastos de viaje`, with a line saying which
    trip. A category they give wins over the trip;
  - **a not-expense** (a `not_expenses` word in the bank's name or the
    concepto) is not proposed: `WAITING FOR: not_expense`, and the message
    points to *Abono a Deudas* or says it is not recorded;
  - **a gone category** asks, naming the old category («Antes iba en …, que
    ya no existe en el Financial 2027»).
  `intake.py` and the announcer read the defaults file and the trips from
  the data half themselves.
- **The row** is the one after the sheet's last used row. **The effect**
  is the category's actual before and after, against its budget.
- **Duplicates:** the same charge already in `REF. BOT` (column `J`)
  means it is probably recorded. The reference is made from the charge
  itself, so it matches however the charge arrived. The message asks them, and the notice is closed
  only after their yes (2026-09-24). The same peso amount within
  three days, in the sheet or its neighbours, is pointed out.
- **December:** Premia charges from Dec 8, and Qik charges from Dec 16,
  belong to the `Ene` sheet of next year's workbook. Once that workbook
  exists they are proposed there, and their plan carries `"year": 2027`, so
  `write.py` writes that year's file. Until then they wait in the tray, so
  it must be ready by Dec 7.
- **Dollars:** the rate question comes before everything else.

A complete proposal saves its plan in `DIVISIONS/erwin/plans/`. Every
approved charge takes its own snapshot of about 2.7 MB, kept through the
governance period: around 40 charges a month is roughly 110 MB a month.
Tested 2026-09-24 end to end on a scratch copy, with a real Qik charge:

1. the notice was put in the tray;
2. the message was proposed;
3. `write.py` passed 16/16 on the copy and on the live stand-in;
4. the notice was closed;
5. the same email, proposed again, answered "ya está anotado".

**Several charges at once** go through `intake.py review` first
(`.claude/agents/erwin.md`, *Notices from Joy*). It
proposes them in a row, as if each earlier one were written, and saves
nothing. Then each is proposed again and written on its own, oldest first.

**The first live run, 2026-09-24.** Ana forwarded six Qik emails from
Sep 23, which had come in before her redirect rule existed. The reader
found five charges and one reversal. It paired the reversal with the
supermarket charge it cancelled, and passed the other four on. They were
reviewed together, then written one at a time with Ana's yes, each at
16/16, to `Oct` rows 51–54. The journals are `2026-09-24_090408`,
`_090628`, `_090859` and `_091124`, and they hold the amounts. Only one
needed a question: a pharmacy, whose category Ana chose from its options.

## The other sheets

**`Deudas`.** One five-column band per loan, starting at `G`, `L`, `Q`, `V`, …

| Band | Name (`row 2`) | Category it matches (`row 6`) |
|---|---|---|
| `G` | SCOTIABANK | `🏦Préstamo 1` |
| `L` | BHD | `🏦Préstamo 2 ` (**with a trailing space**) |
| `Q` | QIK (Luifer) | `🏦Préstamo 3` |
| `V` … `AZ` | `Deuda 4💫` … | `EJEMPLO` placeholders |

In each band: amount outstanding at the start (row 8), start month (9),
annual rate (10), term in months (11), monthly payment `=PMT(…)` (12),
interest (13–14), total to pay (15), progress (18), paid and remaining (24),
and the payment for each month in rows 29–40. Those are
`SUMIF(<Mes>!Z27:Z33, <category>, <Mes>!AD27:AD33)`, so a payment typed into
a month's *Abono a Deudas* shows up here by itself, as long as the category
string matches exactly. Row 43 gives the months left at the current pace.
The totals: `B4` owed, `B8` paid, `D8` remaining.

**`Ahorros`.** Bands start at `I`, `N`, `S`, `X`, `AC`, …

| Band | Goal (`row 2`) | Category (`row 6`) |
|---|---|---|
| `I` | Emergency 🚨💰 | `💰 Fondo de emergencia` |
| `N` | Madore 🏋️‍♀️💕 | `🧸 Ahorro para compras del próximo mes` |
| `S` | A&A Wedding - Tulum, MX 🇲🇽 | `🧳 Viaje`, **in US$** |
| `X` | A&LF Anniversary | `🎂 Aniversario` |
| `AC` | Ahorro Compartido | `🏠 Ahorro para casa` |

In each band: target (`Meta`, row 8, two columns right), the month's
contributions in rows 29–40 (pulled from each month's *Abono a Ahorros* by
`SUMIF`), and the total in row 41 (🎯). Madore and A&LF have no target.

**`Tarjetas` from 2027** (`redesign_cards.py`). Title `B2`, how-to `B4`,
two charts in rows 7–19 (*% de uso por tarjeta*, bars; *Balance en pesos por
tarjeta*, doughnut), group heads in row 21, **header row 22**, one line per
card and currency in rows 23–36 (pesos first), totals in **row 38 (RD$)** and
**row 39 (US$)**, never added together. White columns are typed, shaded ones
are formulas:

| Col | Header | Typed? | What |
|---|---|---|---|
| `B` | Tarjeta | yes | The card's label, as in `PF_Tarjetas` and the ledger's `K` |
| `C`–`G` | Nombre, Banco, Últimos 4, Titular, Moneda | yes | `E` is text; `F` from the card map, blank when it does not know |
| `H` | Límite | yes | |
| `I` | Balance actual | no | `S` + `W` − `X`; blank without a statement |
| `J`, `K` | Disponible, % de uso | no | `H` − `I`, `I` ÷ `H`; blank while `I` is |
| `L`, `M` | Día de corte, Día de pago | yes | 1–31 |
| `N`, `O` | Próximo pago, Días para pagar | no | `R` while it is ahead, else the next `M`; reads `TODAY()` |
| `Q`–`V` | Corte del estado, Fecha límite de pago, Balance del estado, Pago mínimo, Pago para no generar intereses, Tasa anual | yes | From the latest statement. Joy's statements carry no rate and no *pago para no generar intereses*: those stay blank or carry 2026's 60%, with a note |
| `W` | Cargos desde el corte | no | Every month's ledger amounts with this label in `K`, dated after `Q`, pesos only (a concepto with `US$` is left out). Only this workbook: charges of a 2026 cycle made in 2026 are not here |
| `X` | Pagos desde el corte | yes | What was paid since the cut; clear it with a new statement |
| `Y` | Categoría de pago | yes | The *Abono a Deudas* category (`💳Tarjeta 1–4`, `PF_Deudas`) that pays this card. |
| `Z` | Notas | yes | Where each figure came from |

Hidden helper columns `AB:AG` and the sheet's names `PF_UsoTarjetas`,
`PF_UsoNombres`, `PF_BalanceTarjetas`, `PF_BalanceNombres` feed the charts:
leave them alone. A blank typed cell is a figure nobody has, with a note
saying why; never fill it with a zero. A statement updates `H`, `L`, `M`
and `Q`–`T` of its line (by bank, last four and currency) and clears `X`.
The two cells someone had typed below the old table are at `E43`/`C44`.

**`Tarjetas` in 2026.** Header in row 7, one card per row from row 8: `B` card ·
`C` bank · `D` currency · `E` limit · `F` balance · `G` cut day · `H` due
day · `I` minimum · `J` annual rate · `K` utilization · `L` available. The
same card appears twice when it has a peso line and a dollar line (Visa Mi
Pais, Visa Premia, Visa Gold, Jetblue): match on bank **and** currency. The
totals in row 23 add pesos and dollars together (*Traps*, 4). `E31` and
`C32` are someone's scratch arithmetic; leave them.

**`RESUMEN`.** `F4` income, `F6` expenses, `F8` annual balance. One row per
month at rows 13, 15, …, 35: `K` income, `M` expenses, `O` loan payments,
`Q` savings. `D30`/`D32` are loan payments budgeted and made; `G30`/`G32` are
savings budgeted and made.

**`Categorias`.** Three lists, each behind a name that measures itself:
`PF_Categorias` (`A`, 74 expense categories in 2026, 30 from 2027 in
`A2:A31`), `PF_Deudas` (`D`, 29) and `PF_Ahorros` (`F`, 23). Anything typed under the last item appears in every
dropdown at once, so add at the bottom and never leave a gap. `B` (GRUPO) is
only a label for sorting. **Never rename a category that already has
entries.** `H12` warns the humans about the same thing.

## 2027's categories

From the 2027 workbook there are 30 expense categories instead of 74
(CATEGORIES-2027.md §3; `ERWIN/categories_2027.json` is the one source, and
`python3 SRC/etl/categories.py map` shows where each old name went). The
2026 workbook keeps its 74. What moved with them:

| | 2026 | 2027 on |
|---|---|---|
| Categories | 74 in `Categorias!A2:A75` | 30 in `Categorias!A2:A31`, in the blocks' order, GRUPO in `B` |
| Fijos / Variables rows | 15–33 (19 each), totals row 34 | 15–39 (25 each), totals row 40 |
| Names in the blocks | carried forward from `Ene` by formula in some months | **typed in every month**: 13 Fijos in `L15:L27`, 17 Variables in `S15:S31`, the rest blank |
| Free rows | Fijos full in ten months | Fijos `L28:L39` (12), Variables `S32:S39` (8), in every month, each with its `SUMIF` and budget already in place |
| Budgets of a free row | | `Ene` blank; Feb–Dic `=IF($B$9=TRUE,<month before>!N/U<r>,0)`, the same row of the month before |
| Fees, interest | `💳 Tarjeta de crédito` | not recorded |
| A cash advance to pay a loan | undecided: ask | *Abono a Deudas* |

**The rules for a 2027 entry** (Beto and 2026-11-02;
`.claude/agents/erwin.md`, *2027's categories*): the category is what was
bought, not how it arrived; the occasion goes in the concepto («Cena -
Aniversario» is `🌮 Comida callejera`); online shops are `🛍️ Compras en
línea`, with the item in the concepto («Amazon - Vitamina D»); everything
spent on a trip goes to the four travel categories; a merchant's default
is proposed and written on a «sí», and a different category for one charge
never changes the default; loan and card payments are *Abono a Deudas*
(`🏦Préstamo 1–3`, `💳Tarjeta 1–5`), never a category.

### A new category, 2027 on

«Crea la categoría Mascotas». Settle with them the exact name (emoji, one
space, the words; VS16 where the emoji has one), the block (Fijos for a
fixed monthly cost, otherwise Variables) and the GRUPO. It is one change
for them, with one yes, and **two plans for `write.py`, run one after the
other**. `write.py` checks a `category` against `Categorias` as it is
before the plan runs, so the name must be there before a plan copies it.

1. **The list.** The first empty row of `Categorias!A` (`A32` while there
   are 30), never leaving a gap. `PF_Categorias` measures itself, so every
   dropdown has it at once.

   ```json
   {"what": "Categorias: new category 🐾 Mascotas (Variables, Mascotas)", "year": 2027,
    "expect": ["Categorias!A32", "Categorias!B32"], "moves": null,
    "ops": [
     {"op": "guard", "cell": "Categorias!A32", "empty": true},
     {"op": "guard", "cell": "Categorias!B32", "empty": true},
     {"op": "set", "cell": "Categorias!A32", "text": "🐾 Mascotas"},
     {"op": "set", "cell": "Categorias!B32", "text": "Mascotas"}]}
   ```

2. **Its row in the month.** The first free row of its block (`L` for
   Fijos, `S` for Variables), copied from `Categorias` with `category`.
   Read the row's `P` or `W` first: it must be
   `=SUMIF(B32:B<end>, <its own name cell>, E32:E<end>)` like the rows
   above it (*Traps*, 2).

   ```json
   {"what": "Ene: 🐾 Mascotas gets Variables row 32", "year": 2027,
    "expect": ["Ene!S32"], "moves": null,
    "ops": [
     {"op": "guard", "cell": "Ene!S32", "empty": true},
     {"op": "set", "cell": "Ene!S32", "category": "🐾 Mascotas"}]}
   ```

   **Since 2027 the names do not carry forward**, so a category written in
   one month is in that month only. Write it in the month the entry goes
   in, say so, and offer the months after it. Use **the same row in every
   month**: Feb–Dic copy their budget from the same row of the month
   before. More months are more guards and sets in the same plan. Its
   budget is a third, optional change (`N`/`U` of the row: a number in
   `Ene`, or in the month they want it to start).

3. **Tell them** how many free rows the block has left in that month
   (count the blank `L` or `S` cells in rows 15–39).

A category added this way is in that year's `Categorias` only: the merchant
list and `teach --year 2027` accept it, and the intake proposes it once
they teach a merchant to it.

*Run through the gates on a test copy, 2026-11-03* (CATEGORIES-2027.md,
phase 6): `Categorias!A32/B32` and then a Variables row, 17/17 gates each, and
then two ledger entries (one on the new category in row 34, one on an old
category), totals moving by exactly their amounts (`W34`, `P22`, `P40`, `W40`,
`I26`, RESUMEN, the card block, Consolidado). The new name also adds a row
to the hidden `Consolidado Manual` list; the gates expect that and nothing
else there. Two things the test showed:

- A free row need not be the first: the test used Variables row 34, inside
  the six added rows, and its `W34` counted like any other.
- **Removing a category goes the other way round** and in this order, each a
  plan of its own: (1) the entries in that category, with the removal
  recipe above; (2) its name cell in each month, `{"op": "clear", "cell":
  "Ene!S34"}` (`clear` keeps the dropdown); (3) its `Categorias` row,
  `{"op": "copy", "from": "Categorias!A33:B33", "to": "Categorias!A32"}`
  from the empty row below, which also restores its look. `write.py` does not
  stop (3) while a month still names the category, so the order is yours to
  keep.

## How to answer the common questions

| Question | Where the answer is |
|---|---|
| How much can we still spend this cycle? | `G26` as it stands, and projected with expected income: `SUM(G14:G18)` − `I26`. Also per category: `N`−`P` and `U`−`W` on each row |
| How much is still unbudgeted? | `I22`, and projected: `SUM(G14:G18)` − `G22`. A negative projection means the budget is bigger than the income they expect |
| How are we doing on X? | That category's row this cycle, and its history in the JSON (`derived.categories[].byMonth`) |
| Can we afford X? | The category's remaining budget, then what falls due before the next income (rent, loan rows `AB27:AB33`, card minimums and due days), then the effect on savings. Give the trade-off, not only a yes or no |
| How much do we owe? | `Deudas!D8` for the loans; card balances from `Tarjetas!F` (2026) or `Tarjetas!I`, totals `I38` RD$ / `I39` US$ (2027), **pesos and dollars kept apart**. A blank `I` is a card with no statement yet: say so |
| When do the cards cut and fall due? | `Tarjetas!G`/`H` (2026), the next occurrence counted from today; in 2027 `Tarjetas!N`/`O` already say it |
| How much did we put on each card this month? | 2027: the month's card block, `AK4:AK10`, and what is still available, `AM4:AM10` |
| How much have we saved? | Each goal's row 41 on `Ahorros`. The true total is the sum of the goals, not `C8` |
| How is the year going? | `RESUMEN!F4`/`F6`/`F8` and the month rows. Say that *Gastos* includes savings and loan payments |

## Traps

1. **A wrong entry does not fail. It hides.** Three ways, all silent: a
   category string that is not byte-identical to its budget row, a category
   with no row in that month, and a ledger row outside the category's `SUMIF`
   range. Each leaves the money out of every total, and no error appears
   anywhere.
2. **A `SUMIF` range can start late or end early.** An entry outside its
   category's range counts in no total, and nothing notices. The ETL's orphan
   check compares category names, not rows. Until 2026-09-23 the gates missed
   it too, because such an entry moves no total. It happened in `Oct`, `Nov`
   and `Dic`: their formulas had been filled down with relative references,
   so each row's range slid one row further. All 42 were fixed on 2026-09-23
   (*Known issues*, 2), and `write.py` now refuses such an entry. Whenever a
   block formula is copied or filled again, check its range.
3. **openpyxl must never save this workbook.** A save wipes every cached
   result (7,338 cells, measured) and alters the charts (PHASE2.md §4.2).
   It dropped the dropdowns too while they were x14 rules (§8.5); since
   `Categorias` they survive, but the rest is reason enough.
   `snapshot.py diff` reports lost results as `LOST`, and
   `SRC/etl/write_gates.py` catches the charts as well.
4. **Pesos and dollars are added together in three places**: the totals row
   of the 2026 `Tarjetas` (`E23`, `F23`, `I23`; 2027 keeps them apart); `Ahorros!C8`, which counts the dollar
   goal twice (10,400 against a true 10,000); and the Jul and Oct *Abono a
   Ahorros* blocks, where `🧳 Viaje` is marked `USD$` inside a peso total.
   Never copy the pattern.
5. **Some copy-forward budget formulas skip a month.** `Oct!N15`, `N16`,
   `AB27` and `AB28` copy from `Ago`, not `Sep`. It is a template quirk:
   mention it when a budget looks stale, and do not "fix" it silently.
6. **"Gastos" includes savings and loan payments**, so RESUMEN's *Balance
   Anual* is income minus every outflow, including money saved and debt
   repaid. Never present it as money lost.
7. **Pending income looks like overspending.** Early in a cycle, `G26` and
   `I22` are negative until income is typed in. Check `I14:I18` before you
   raise an alarm.

## Known issues (open, not fixed)

None recorded yet. When Erwin finds something wrong in the workbook that he
must not fix on his own, he adds it here, numbered and dated, with what was
found and the plan to fix it. A fixed issue is struck through and keeps its
journal reference.

## Open questions to ask them

None yet. A reminder someone asked for goes here until it is answered.

## What they have told us

Dated, newest first. Written by Erwin when someone in the household answers
something above, so the other machine's Erwin knows it too.
