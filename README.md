# Ymir ✨

![The Financial dashboard in its three skins: Editorial, Pastel and Rossonero](docs/images/hero-three-skins.png)

Ymir runs a household's finances with a small team of AI agents and two
dashboards. This repo holds the code; your data stays in your own OneDrive,
outside it. The finance division is **Financial**: two dashboards built on
top of the Financial workbook, `EXCEL DATA/Financial <year>.xlsx`, which is
the source of everything. Two agents work on it: **Erwin**, the accountant,
who keeps the workbook, and **Joy**, the secretary, who reads the banks'
emails and statements and passes the charges to Erwin. Every change to the
workbook is shown to a person first and goes in only after a yes.

> **The code lives in git; the data lives in OneDrive**, in a `Ymir` folder
> outside the repo, so one or two people can co-author the workbook in Excel.
> If you have just cloned this, read **`CLAUDE.md`** first: it explains how to
> point the scripts at the data (`ymir.config.json`) and what has to be built
> before anything shows up. A fresh clone does not come with the dashboards
> already compiled.

## What it looks like

All of these show the sample household's made-up year, never real data. The
dashboard has three skins, each with a light and a dark theme, switched from
the pill at the bottom right.

| | Light | Dark |
|---|---|---|
| **Editorial** | ![Editorial, light](docs/images/editorial-light-resumen.png) | ![Editorial, dark](docs/images/editorial-dark-resumen.png) |
| **Pastel** | ![Pastel, light](docs/images/pastel-light-resumen.png) | ![Pastel, dark](docs/images/pastel-dark-resumen.png) |
| **Rossonero** | ![Rossonero, light](docs/images/milan-light-resumen.png) | ![Rossonero, dark](docs/images/milan-dark-resumen.png) |

Seven tabs: Resumen, Mes, Categorías, Deudas, Ahorros, Tarjetas and Reportes.

| The month, with its budget bars | Where the money went |
|---|---|
| ![The Mes tab](docs/images/editorial-light-mes.png) | ![The Categorías tab](docs/images/pastel-light-categorias.png) |
| **Loans and what is left to pay** | **Savings goals** |
| ![The Deudas tab](docs/images/milan-light-deudas.png) | ![The Ahorros tab](docs/images/pastel-light-ahorros.png) |

It works on a phone too:

![The dashboard on a phone, in the three skins](docs/images/mobile.png)

**Try it without a workbook.** `SRC/etl/sample_data.py` writes a made-up
year for the sample household, so you can see the dashboard before setting
anything up:

```bash
python3 SRC/etl/sample_data.py   # writes SRC/data/financial.json
python3 SRC/etl/build_html.py    # writes HTML/Financial.html, open it in a browser
```

## Set it up for your household

1. **Your workbook.** Ymir reads one specific spreadsheet layout, the one of
   the *Planifesto* budget template for Google Sheets. That template is sold
   by its author and is **not included here**: get your own copy, fill in
   your accounts, cards and categories, and download it as Excel
   (*File > Download > Microsoft Excel*) into `<your OneDrive>/Ymir/ARCHIVE/`.
   `python3 refresh.py --from-google` turns that export into
   `EXCEL DATA/Financial <year>.xlsx` (Windows with Excel), and
   `python3 SRC/etl/restyle_workbook.py` gives it Financial's look.
   **Not yet tested on a fresh copy of the template:** the conversion was
   built and checked on one household's own export. From 2027 it also applies
   the 30 categories in `ERWIN/categories_2027.json`; edit that file first if
   yours are different.
2. **Your settings.** Copy `ymir.config.json.example` to `ymir.config.json`
   and fill in `data_root` and `household`: your first names, the Telegram
   group and user ids the bots answer, and the Gmail account Joy reads.
   Nothing personal goes in git; that file is ignored.
3. **Build.** `python3 setup.py --build` checks the tools and builds both
   dashboards.
4. **The agents (optional).** Erwin and Joy need Claude Code, a Telegram bot
   each and, for Joy, a Google project of your own (`JOY/GOOGLE_SETUP.md`).
   Joy's rules read the charge emails of two Dominican banks (BHD and Qik,
   `JOY/BANK_EMAILS.md`); another bank needs its own rules and tests.

The docs and the tests use a sample household, **Beto and Ana**. Every name,
id and address in them is made up.

The dashboard interface is in Spanish, and so is the workbook. Everything
around it — code, docs, commits — is in English. See the *Language* section of
`CLAUDE.md`.

## Getting started

**Version A — the easy one.** Double-click:

```
HTML/Financial.html
```

A single file. No server, nothing to install. The data and the charts are
inside it.

⚠️ **Fonts and icons load from the internet** (Google Fonts and unpkg). You
need a connection the first time you open it; without one the file still
opens, but with system fonts and no category icons.

**Version B — the interactive one.**

```bash
cd REACT
npm install
npm run dev
```

Same figures, same skins (Editorial, Pastel and Rossonero) and the same
colours as Version A, but each skin has its own animated design:
- Every figure counts up; Rossonero's roll into place like a scoreboard.
- Bars grow in, and glide to their new length when the month changes.
- Views slide in. The theme changes as a circle growing out of the button,
  and the skin as a wipe across the page.

It is also more interactive:
- Hover a bar, a chart or a day to read it.
- Click a month anywhere (a tile, a chart bar) to open it. ← and → change
  the month on *Mes* and *Reportes*.
- A credit card turns over when clicked.
- *Resumen* adds the months as tiles and a heatmap of every day. *Categorías*
  adds where the money went, by merchant.

It remembers the skin and theme you last chose, in that browser. Printing
shows everything at its final value. `?still` at the end of the address shows
every animation at its end state, for screenshots.

If you have just cloned the repo, run `python3 refresh.py` **first**: the data
does not come with the clone, it is generated from the Excel workbook. Without
that there is nothing to show.

**Share it on your WiFi (both versions at once):** `./serve-lan.sh`, on
port 9192.

**The workbook:** `EXCEL DATA/Financial <year>.xlsx`. The dashboards show
this calendar year's (2026 until Jan 1), and their labels take the year
from the file's name. The browser tab's title is fixed at *Financial 2027*.

## On a phone

Both versions adapt on their own when the screen width drops below **560px** —
a phone held upright. In Version A, the five things that change:

- The header figures go from four columns to two, and shrink.
- The **Pastel** skin's sidebar stops being a 236px column and becomes a
  header, with the menu scrolling horizontally.
- The **Rossonero** skin's header keeps its two rows, the emblem and name
  above and the menu below; the name gets smaller and the menu scrolls
  sideways.
- Two- and three-column grids stack; movements go from a five-column row to
  three lines.
- Small-caps labels grow and tighten: they were 10px with a lot of letter
  spacing, which is exactly what does not read on a phone.

It works in every skin and in both themes of each. Above 560px none of this
applies.

All of it lives in the `@media (max-width:560px)` block of
`HTML/template.html`. Version B has its own responsive design, in
`REACT/src/ui/ui.css`: its grids answer to the width the page area actually
gets (container queries), so Pastel's sidebar never squeezes them, and it
has been checked at 375, 800, 1024 and 1280px in every skin and view.

In Version A, between 561px and ~900px (a tablet held upright) the dashboard is unchanged,
except that the four *Mes* cards stack there (below 890px, or below 980px in
Pastel), because their bar rows no longer fit two to a row. Pastel keeps its
236px sidebar in that band, so below 660px its bar rows also use the phone's
narrow column for the figures.

**Every budget bar lines up.** In *Mes*, each bar starts and ends at the same
place in every card and in every month, and the bars of the *Categorías*
ranking do the same. The figures to the right of a bar sit in a cell that also
holds an invisible copy of the widest figure of the whole year, so every one of
those cells is exactly as wide, and a short or long number can no longer push
its bar around (`amtCell` in the templates). On a phone the figures already sit
in a fixed-width column, so there the copy is left out. Version B lines its
bars up the same way in Rossonero; in Editorial and Pastel each bar sits under
its label at full width, so they line up by construction.

## The Excel workbook is the source ⭐

`EXCEL DATA/Financial <year>.xlsx` is where everything comes from. You edit
it; the dashboard reads it. Each year has its own file, side by side in
`EXCEL DATA/`: `Financial 2027.xlsx` from 2027, and 2026's, which may keep
its old name. In early December `python3 SRC/etl/new_year.py <year>` makes
next year's, with the same format and empty months.

**Day to day — there is no command to run:**

1. Open the workbook and type whatever you want (you can leave it open)
2. Save with Ctrl+S
3. Reload the dashboard page

The server notices the file changed and rebuilds on its own. The first reload
after saving takes ~20 seconds; the rest are instant. If you would rather do it
by hand, `python3 refresh.py` does the same thing.

The same goes for new dashboard code: after a `git pull`, restart the server or
just reload the page, and it rebuilds because the code is newer than the build.

**Card charges come in by themselves.** Joy reads the banks' charge emails,
and the announcer posts each charge in the *Finance* topic on Telegram. A
«sí» there, and Erwin writes it into the workbook, with a snapshot first and
checks after (`CLAUDE.md`, rule 6). Once a month Joy reads each card's
statement too, and Erwin compares it with the ledger.

**Careful:** `HTML/Financial.html` opened by double-click (no server) shows
the data from the last rebuild, because it is embedded inside the file. To see
recent changes there, run `python3 refresh.py` first.

## When the Google sheet changes

Only if the workbook changed **in Google** and you want to bring it over:

1. Export the updated sheet to `ARCHIVE/` (replacing the `.xlsx`)
2. Run:

```bash
python3 refresh.py --from-google
```

It will ask you to type **REPLACE** to confirm, and it saves a copy of your
current workbook in `BACKUPS/` (marked *before reimport*) before touching
anything.

⚠️ That **replaces** the workbook with a fresh conversion: everything typed
into Excel since the last import is lost, and so is everything built in
Excel since, such as the `Categorias` sheet and the designed look (re-run
the restyle, `CLAUDE.md` rule 5). The old-style **Tarjetas** sheet's typed
figures are carried over. Since the workbook lives in Excel, this is an
emergency button, not part of the normal flow.

## Automatic backups

Every time the dashboard rebuilds and the workbook had changed, a dated copy is
saved to `BACKUPS/`:

```
BACKUPS/2026-12-10_1724 Financial 2027.xlsx
```

The **last 10** are kept and older ones delete themselves. If you changed
nothing, nothing is duplicated.

To roll back: close Excel, copy whichever backup you want into `EXCEL DATA/`
replacing the file, and reload the dashboard. They are complete, working copies
— dropdowns, charts and all.

Every change Erwin makes has its own snapshot as well, in
`BACKUPS/PRE-CHANGE/`, which the rotation never touches.

## Recording your credit cards

The **Tarjetas** sheet holds the cards. From 2027 it is one table, a line per
card and currency: its limit, today's balance, what is available, the
*% de uso*, the cut and due days, the next payment, and the latest statement.
Two charts sit above it, and every month's sheet has a card block at the top
with what each card spent that month.

Type only the white columns; the shaded ones are formulas. Every expense in
a month's ledger says which card paid in its **TARJETA** column (`K`), or
`Efectivo/Transferencia`, so the card totals move on their own. Erwin fills
it for the charges he records. Where each figure comes from is in
`ERWIN/WORKBOOK.md`.

## The Consolidado Manual sheet

Column A (the list of categories with their totals) is a live Excel 365
formula — `UNIQUE(FILTER(...))` across the twelve months. If you record a new
category in any month, it appears there by itself and its totals compute
themselves. Do not delete the formula in `A2`.

## The Categorias sheet

The **Categorias** sheet holds the options for every dropdown: the expense
categories (`A`, with a group in `B`), the loans (`D`), the savings goals
(`F`) and, from 2027, the cards (`J`). There is one list for the whole year,
so a category added there appears in every month at once.

**To add one:** type it in the first empty cell below the last one in its
column. That is it — it shows up in the dropdown right away. Each list sits
behind a name that measures itself, so there is nothing else to touch and
nothing to rebuild. A new expense category also needs a row in the month's
*Gastos Variables* block before its spending counts; Erwin does both.

Do not leave gaps in the middle of a column, and **never rename a category
that already has entries**: its past rows would stop counting.

## La Oficina

A live illustrated office where Ymir's agents work: a glass room above a
seaside town, drawn in code (`OFFICE/`). Erwin, Joy and Ymir go about their
day (coffee, plants, the sofa, chatting) and hurry to their desk when a real
order reaches them on Telegram; day and night follow Santo Domingo's clock.
Click an agent for its card and a link to its bot.

- On the WiFi: `http://<this PC>:9192/oficina` (the LAN server; its state
  comes from `/oficina/estado.json`: states and times only).
- To work on it: the `office` preview in `.claude/launch.json` (port 1993),
  which runs a demo. `?hora=21` forces the hour, `?demo=1` the demo,
  `?rapido=1` speeds everything up, `?ficha=erwin` opens a card.
- The look: `OFFICE/STYLE.md`.

## Requirements

- Python 3 with `openpyxl` — `pip install openpyxl`
- `pywin32` as well, **on Windows only**, for anything that writes through
  Excel — `pip install pywin32`
- `pymupdf`, for Joy to read the card statements — `pip install pymupdf`
  (`setup.py` checks for it)
- Node 18+ and npm (only for Version B)
- Microsoft Excel, for any change to the workbook's data: openpyxl never
  saves it

## Structure

The code and the data live apart on purpose — see `CLAUDE.md`.

```
Ymir/                    <- this repo, in git, OUTSIDE OneDrive
├── HTML/                Version A (template.html + Financial.html)
├── REACT/               Version B (Vite + React project)
├── SRC/                 the ETL and the tools (etl/), Joy's code (joy/), the tray (center/)
├── ERWIN/  JOY/         each agent's working notes
├── .claude/             the agents, the slash commands, the run configurations
├── ymir_paths.py        finds the data below
├── refresh.py           regenerates everything
├── serve-lan.sh         shares both versions on your WiFi
├── CLAUDE.md            how to work on this
└── README.md

<your OneDrive>/Ymir/    <- the data, NOT in git
├── EXCEL DATA/  ⭐ the source: Financial <year>.xlsx, what you edit
├── BACKUPS/     the last 10 versions, plus every change's snapshot
├── ARCHIVE/     the original Google export, in case of a rebuild
├── DIVISIONS/   each agent's own data (the merchant list, the card map, statements)
├── TRAY/        the notices the agents pass each other
└── INVENTORY/   scanned receipts, for the Home inventory division
```

## More

- `YMIR.md` — the charter: the divisions, their rules, how they talk
- `HANDOFF.md` — what the last session did and what comes next
- `ERWIN/WORKBOOK.md` — the workbook, cell by cell

## License

[MIT](LICENSE). The Planifesto template the workbook is built from belongs to its author and is not covered.
Nothing here is financial advice.
