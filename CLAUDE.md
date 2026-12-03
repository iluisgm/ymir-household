# Ymir — working notes

Ymir is built for one household, run by one or two people. The docs use a
sample household: **Beto on Windows** and **Ana on macOS**, who rarely work at
the same time. Set your own people, Telegram group and Gmail account in
`ymir.config.json` (`household`, see `ymir.config.json.example`). Anything
true for only one machine is marked as such under *Machine-specific*.

**Ymir** is the whole system that looks after the household: every agent,
the code and the data. Its charter is `YMIR.md`: read it before adding an
agent. **Financial** is the finance division's dashboards and workbook.
What it does is in `README.md`. This file is about *how to work on it*.

- **Erwin**, the accountant, keeps the Financial workbook. Talk to him with
  `/erwin`. His rules are `.claude/agents/erwin.md` and his map of the
  workbook is `ERWIN/WORKBOOK.md`. Two things in it will save you a day:
  writing the workbook with openpyxl wipes every cached formula value, and
  a per-month category list hides real spending that no category catches.
- **Ymir**, the admin, watches the services and the trays (`/ymir`,
  `.claude/agents/ymir.md`, plan in `YMIR-AGENT.md`). Stage 1 is read-only: no
  writes, no commands that change a service. Her two services are in
  `ymir.services.json`, disabled until her bot exists.
- **Joy**, the secretary, keeps the household mailbox and calendar (`/joy`,
  `.claude/agents/joy.md`). Her Google secrets live per machine in
  `~/.claude/channels/secretary/google/`, never in the repo or OneDrive
  (`JOY/GOOGLE_SETUP.md`).

---

## Language

We live in the Dominican Republic. The product speaks Spanish; the work around
it happens in English. Both of us are comfortable in both, so this is a
convention, not a limitation.

**English — the default for everything.** Talking to Claude, code,
identifiers, comments, commit messages, console output, `README.md`,
`CLAUDE.md`, `HANDOFF.md`. If you
are writing it, write it in English.

**Spanish (es-DO) — three exceptions, and only these three:**

1. **The dashboard UI.** Every on-screen label stays Spanish, and the HTML
   stays `lang="es-DO"`. The labels sit directly on top of Spanish category
   names from the workbook; English chrome over Spanish rows reads as
   half-translated.
2. **The workbook and everything in it** — sheet names (`Tarjetas`, `Categorias`,
   `Consolidado Manual`, `Ene`…`Dic`), column headers, category names, and the
   expenses and income typed into it. That is where our financial life is
   recorded, and it is recorded in Spanish.
3. **The strings in the ETL that match the workbook.** `MONTHS = ["Ene",
   "Feb", ...]`, `key(v) == "categoría"`, `pick("día de corte", ...)`,
   `by("interés anual")`. These are not prose — they are parser input read out
   of the Excel. Translating one breaks parsing **silently**: no error, just
   missing data.

Three things that follow, and that a well-meaning session gets wrong:

- **Never translate a matcher.** Before changing any Spanish string in
  `SRC/etl/`, work out whether it is a message or a matcher. If a cell value is
  compared against it, it is a matcher and it stays.
- **Never translate the UI "for consistency."** If a label reads *Movimientos*,
  it stays *Movimientos*.
- **Never write Spanish code comments** to match the data a function handles.
  The parser reads Spanish month names; its comments are still English.

`meta.warnings` in `financial.json` is **developer-facing today** — it is
written into the embedded JSON but no template renders it, so it is English.
If anyone ever displays those warnings in the UI, they become user-facing and
go back to Spanish.

---

## The layout, and why it is split

| What | Where | Why |
|---|---|---|
| Code | this git repo, **outside** OneDrive | Git merges; OneDrive does not. |
| `EXCEL DATA/`, `BACKUPS/`, `ARCHIVE/`, `DIVISIONS/`, `TRAY/`, `INVENTORY/` | OneDrive, in the `Ymir` folder, **outside** this repo | `.xlsx` is binary — git cannot merge it. OneDrive gives real Excel co-authoring, so both people can edit the plan live. The rest holds amounts and names, so it never goes in git |

⚠️ **Never put this repo inside a OneDrive-synced folder.** Two machines
syncing one `.git` directory corrupts it. That is the whole reason for the
split.

`ymir_paths.py` is the only file that knows where the data half lives.
It resolves, first hit wins:

1. `$YMIR_DATA_ROOT`
2. `ymir.config.json` (gitignored — copy from `.example`)
3. the repo itself, for a self-contained checkout

Check it any time with `python3 ymir_paths.py`, which prints the
resolved root and every year's workbook it found.

Two people usually have **different paths** for the same OneDrive folder, and
whoever reaches it as a folder shared with them rather than one they own — on macOS that
usually lands under `~/Library/CloudStorage/`, not `~/OneDrive`. That is
exactly why this is a per-machine setting and why `ymir.config.json` is
gitignored. Do not "fix" someone else's path into the repo.

### Two years at once

Each year has its own workbook, found by its name, never by alphabetical
order: `Financial <year>.xlsx`, or `Planifesto 2026.xlsx` while 2026's file
keeps its old name (`ymir_paths.workbooks()`). The tools open this calendar
year's, or the newest one present. A card charge goes to its cycle's year:
from Dec 8 (Premia) and Dec 16 (Qik) that is next year's `Ene`, and the
charge waits in the tray while that file does not exist. `python3
SRC/etl/new_year.py <year>` makes next year's workbook, in early December.

### What in `.claude/` is shared

`launch.json`, `settings.json` and anything you add under `commands/` or
`agents/` are committed, so we both get the same slash commands, the same
agents and the same run configurations. `settings.local.json` is gitignored —
that is where per-machine permissions and hooks go, and it should stay out of
the repo.

Claude's own memory does **not** travel: it is stored per-machine, keyed by the
local path. Anything you want the other person's Claude to know has to be
written into this file or `HANDOFF.md`. That is the whole point of both.

---

## First time on a new machine

Generated files are gitignored, so a fresh clone has no dashboard until you
build one. That is expected, not a broken clone.

**Step 1 — clone somewhere that is NOT inside OneDrive.** This is the one step
with no default: you are choosing a folder, and choosing a synced one breaks
everything (see the warning above). `~/Projects` on macOS,
`C:\Users\<you>\Projects` on Windows. What matters is only that OneDrive does
not sync it.

```bash
mkdir -p ~/Projects && cd ~/Projects
git clone https://github.com/<you>/ymir
cd Ymir
```

**Step 2 — run the setup script.** It finds the `Ymir` folder wherever
OneDrive put it, writes `ymir.config.json`, checks that the tools are
installed, and builds both dashboards:

```bash
python3 setup.py --build
```

It modifies nothing outside the repo and never touches the workbook. If
anything is missing it says exactly what to run, and it is safe to re-run as
many times as you like — the config it already wrote is kept.

Only if auto-detection fails (it prints instructions in that case):

```bash
python3 setup.py --data-root "/path/to/your/Ymir" --build
```

When it prints **Ready**, `HTML/Financial.html` opens by double-click and
`./serve-lan.sh` serves both versions.

`npm install` — which `setup.py` will tell you to run if it is needed — is
per-machine and must never be committed: esbuild and rollup ship different
compiled binaries for Windows and macOS. Expect ~54 MB the first time.

---

## If you reformat, or move to a new machine

Everything this project needs is either in git or in OneDrive, so a wiped
machine costs you nothing but setup time. GitHub holds every version ever
committed, off your machine entirely, and the other person's clone is a
third copy.

1. Install git, the GitHub CLI, Python 3 and Node.
2. `gh auth login`
3. Clone into `~/Projects` (or anywhere **not** synced by OneDrive).
4. `python3 setup.py --build`
5. The workbook comes back on its own when OneDrive finishes syncing.

Nothing else is authored by hand. `ymir.config.json`, `node_modules/`,
the built dashboards and `SRC/data/` are all regenerated by those steps.

### The one thing with no backup: Ymir's MicroTerminal Manager entry

Windows, Beto only. Everything Ymir runs (the dashboard, Erwin, Joy's watch,
the announcer, and later the new agents) is listed in **`ymir.services.json`**
in this repo, and started by **one** MicroTerminal Manager service, *Ymir*,
which runs `python ymir.py run` (`SRC/ymir/supervisor.py`). Adding an agent
is one entry in that file, then a restart of *Ymir*; MTM is not touched.

The MTM entry itself lives in `%LOCALAPPDATA%\MicroTerminalManager\services.json`,
outside this repo **and** outside OneDrive, so a format wipes it. It is
written down here, the only place it survives:

```json
{
  "id": "ymir",
  "name": "Ymir",
  "argv": ["C:\Users\<you>\\AppData\\Local\\Programs\\Python\\Python314\\python.exe", "ymir.py", "run"],
  "cwd": "C:\Users\<you>\\Projects\\Ymir",
  "autostart": true,
  "env": {"PYTHONIOENCODING": "utf-8"},
  "port": 9193,
  "url": null,
  "stop_grace_ms": 30000,
  "stop_countdown_s": 10,
  "note": "Runs everything in ymir.services.json. Green means its control port answers; `python ymir.py status` shows each service."
}
```

- `port` 9193 is Ymir's control API (127.0.0.1 only). MTM's green dot means
  it answers; it also stops MTM from starting a second Ymir.
- `stop_grace_ms` is 30 s because MTM's Stop is a Ctrl+C that Ymir passes on
  to each service, last first, waiting up to each one's `stop_grace_s`
  before ending its process tree.
- `stop_countdown_s` keeps MTM's 10-second Cancel window before a Stop or
  Restart, so a misclick cannot cut off one of Erwin's workbook writes.

**Control, from a terminal in the repo** (Windows only):

```powershell
python ymir.py status            # each service: running, waiting, blocked, failed...
python ymir.py restart erwin     # Erwin re-reads his rules; no Cancel window, so not mid-write
python ymir.py stop joy-watch    # stays stopped until `start` or a restart of Ymir
python ymir.py logs erwin -n 80  # logs/<id>.log, ANSI stripped, rotated at 5 MB
python ymir.py factory sol --to 111111111  # the kit's job: makes a new agent's bot; ymir-agent steps aside for the minutes it takes (YMIR-AGENT.md)
python ymir.py check             # read-only: would each one start right now?
```

`http://<this PC>:9192/ymir` shows the same states in Spanish, read-only,
for anyone on the WiFi.

**What Ymir does for each service** (rules from MTM's runner, measured on
this PC): its own WinPTY terminal (Erwin's `claude.exe` needs one; ConPTY
would swallow Ctrl+C); the whole environment plus its `env`; a
kill-on-close job, so a stop or a crash takes the whole tree, Erwin's `bun`
poller included. One that exits on its own is started again after 5, 15,
30, 60, then 120 s, up to `max_restarts_per_hour`, then it is *failed* until
`ymir start`. One whose `conflicts` match a running process, or whose port
is taken, is *blocked* and looks again every 30 s: **Ymir never starts a
second Erwin**, nor a second watch or announcer, and a Telegram poller left
behind counts.

Choices in the list that are deliberate:
- Erwin runs `claude.exe` itself, never the `claude.cmd` wrapper: under
  `cmd` a Ctrl+C hits "Terminate batch job?" instead of reaching Claude.
- `--permission-mode auto`, because nobody can type into his terminal: a
  permission prompt would hang the bot.
- `{claude}`, `{bash}` and `{telegram_dir}` are this machine's paths, with
  defaults in `SRC/ymir/registry.py` and overrides in the git-ignored
  `ymir.config.json` (`"telegram_dir"` is `channels\erwin` since Erwin's
  own bot, 2026-11-14). `{python}` is the Python that runs Ymir: the one in the
  MTM entry. A bare `python3` can resolve to the Microsoft Store alias,
  which a service may not start; check the path after reinstalling Python.
- *Finance* is topic **360**, the middle number of a message link copied from
  it (`t.me/c/1234567890/360/<message>`). Ymir's
  *Staff Management* is topic **357**.
- `cwd` defaults to the repo: `serve-lan.sh` and the scripts are named
  relative to it.

Each process holds only its own division's secret: the watch holds Joy's
Google key, the announcer and Erwin the bot token, and Ymir's two services
(`ymir-agent`, `ymir-watch`) hold only hers.

**Bots, one folder each** (`~/.claude/channels/`, never read by a session):

| Agent | Bot folder | Placeholder |
|---|---|---|
| Erwin | `erwin` (`ymir` held the old @old_household_bot) | `{telegram_dir}` |
| Ymir | `ymir-admin` | `{channels}/ymir-admin` |
| Joy | `joy` | `{channels}/joy` |

`{channels}` is `~/.claude/channels` (override in `ymir.config.json`, key
`"channels"`). A new bot always gets a new folder; `{telegram_dir}` stays
Erwin's. A Telegram poller left behind is matched to its bot through that
folder's `bot.pid` (the Telegram plugin writes it), so an orphaned Ymir poller
never blocks Erwin, nor the reverse (`bot` in a `conflicts` entry).

**Adding a service without a restart:** `python ymir.py reload` reads
`ymir.services.json` again and starts only the **new** enabled entries. It
never stops or restarts a running service; a changed or removed entry is
reported as needing a restart of Ymir. Ports are unchanged (9192, 9193).

**Known gap, Erwin's and Ymir's.** `--disallowedTools Read(~/.claude/channels/**)`
also covers the shell commands Claude Code recognises (`cat`, `head`, `sed`...),
and Ymir's entry adds `Bash(*channels*)` and `PowerShell(*channels*)`. Rules
match command text, not what a program opens: `python -c`, `grep -r` from
inside the folder, or a path built in a variable gets past them. Claude
Code's sandbox is the OS-level fix and has not been tried here. Erwin
and Ymir are told in their rules never to look there; a rule file is not a
lock.

⚠️ That file cannot be edited from a Claude session with ordinary file writes.
Claude runs as an MSIX app here, so writes under `%LOCALAPPDATA%` are silently
redirected into a package container: the write reports success, a read back
returns what was written, and the real file never changes. Reads are affected
too — a normal read can return a stale container copy rather than the live
file. Use an extended-length path, `\\?\C:\Users\<you>\AppData\Local\...`,
with PowerShell's `[System.IO.File]`, and write UTF-8 without a BOM: MTM
refuses a BOM. MTM reads the file only when it starts, so close it before
the edit and start it again after; from a Claude session, start it with
`Invoke-CimMethod`, never as a child process.

### Also with no backup: Erwin's Telegram channel

Windows, Beto only. Erwin answers in our Telegram group through Claude
Code's official Telegram plugin. The bot is `@erwin_household_bot`
(made by Ymir's factory on 2026-11-14; it replaced `@old_household_bot`, which
nothing polls any more), the group is
the household group (`-1001234567890`), and it is used in the *Finance* topic. Its state
lives outside the repo and outside OneDrive:

| What | Where |
|---|---|
| Plugin | `telegram@claude-plugins-official`, **user** scope (never project scope: it needs Bun and the token, which the Mac does not have) |
| Bot token | `~/.claude/channels/erwin/.env`, one line `TELEGRAM_BOT_TOKEN=…`, LF, no BOM |
| Who may talk to it | `~/.claude/channels/erwin/access.json` |
| Runtime | Bun (`winget install Oven-sh.Bun`) |

`channels/ymir` still holds the old bot's token; nothing reads it now.
Run by hand without `TELEGRAM_STATE_DIR`, `announce.py` tries `channels/erwin`,
then `channels/ymir`, then `channels/planifesto`.

**Deliberately not the plugin's default folder** (`~/.claude/channels/telegram/`).
The plugin is enabled for every Claude Code session on this machine, and every
session that finds a token starts polling the bot. Telegram allows one poller
per token, so a second session would fight Erwin for his messages.
With the token in its own folder, only Erwin's launch finds it.

**It runs under Ymir** (the previous section) and starts with it at login.
Do not also launch it from a terminal while Ymir runs it: that makes two
pollers (Ymir refuses to start a second one, but a terminal does not ask).
The terminal launch below is only for when it needs a keyboard, such as
pairing or answering a prompt: `python ymir.py stop erwin` first, and
`python ymir.py start erwin` afterwards:

```powershell
cd C:\Users\<you>\Projects\Ymir; $env:TELEGRAM_STATE_DIR="$HOME\.claude\channels\erwin"; claude --agent erwin --channels plugin:telegram@claude-plugins-official --disallowedTools "Read(~/.claude/channels/**)"
```

`--disallowedTools` keeps the session from reading its own token.

`access.json` allows our two numeric Telegram IDs in DMs, `111111111` (Beto)
and `222222222` (Ana). Its DM policy is `allowlist`, so anyone else gets no
reply at all, not even a pairing code. To add a person later, use
`/telegram:access allow <id>`. It also has the group, answering only when
`@erwin_household_bot` is mentioned or replied to, and only to those two IDs. Groups
are off until added by ID, and a dropped group message is not logged, so the
ID comes from a message link: `t.me/c/<N>/…` means the group is `-100<N>`.

**To recreate it:** install Bun and the plugin. Write the `.env` from your own
terminal with `Read-Host -AsSecureString`, never through a Claude session or
`/telegram:configure <token>`, which would put the token in a transcript.
Launch from a terminal as above, DM the bot, and run `/telegram:access pair <code>` in the
Claude window (not in Telegram). Then add the group with
`/telegram:access group add -1001234567890 --allow 111111111,222222222`.

**Traps we already hit.** The token is read only when a session starts, so
write it before launching. Telegram commands like `/telegram:access` are typed
into Claude, not into the chat. The group uses topics and the plugin does not
know about them: a reply without `reply_to` lands in the General topic (*Chat*).
Erwin's own rules tell him to always quote-reply in the group
(`.claude/agents/erwin.md`, *When you are on Telegram*). A failed Telegram
start in any other session can leave `plugin:telegram:telegram` in
`~/.claude/mcp-needs-auth-cache.json`, and Erwin then starts deaf: delete
that key and restart him.

**He shows he is working, and says when he is out of usage.** There is no
model in either signal. Both come from hooks registered only on this PC, in
the clone's git-ignored `.claude/settings.local.json`, with an absolute path
to Python 3.14 and to the clone. Recreate them there after a format, or
after moving the clone.
- The bot's reaction on the message he is answering moves from 👀 to ✍ to 👌,
  or to 😴 when usage is out.
  - 👀 is the plugin's own `ackReaction` in `access.json`, set on arrival.
  - The rest come from `SRC/etl/working_signal.py`, as async `PreToolUse`,
    `Stop` and `StopFailure` hooks. It acts only where `TELEGRAM_STATE_DIR`
    is set, which is Erwin's service alone.
- When Claude's usage limit stops the session, `SRC/etl/limit_notice.py`
  (`StopFailure`, matcher `rate_limit|billing_error`) answers the message and
  says when Erwin will be back. The session answers for real once the
  limit resets.

A session reads its rules and hooks at startup, so restart Erwin after
changing either.

## Daily workflow

**Start of a session:** `git pull`, then read the top entry of `HANDOFF.md`.
**End of a session:** commit, `git push`, and add a `HANDOFF.md` entry (or run
`/handoff`).

Because the two of us rarely work at the same time, the risk is not merge
conflicts — it is picking up a half-finished thought with no idea what the
other person was mid-way through. `HANDOFF.md` is for exactly that. Git
history says *what changed*; the handoff entry says *what I was in the middle
of and what I would do next*.

If you are Claude and you are ending a session in which anything changed,
write the handoff entry without being asked.

---

## Rules git cannot enforce

These are the things that break silently when two people work in parallel.

**1. The figures and the colours are duplicated on purpose; the looks are
not.** `HTML/template.html` and `REACT/src/financial-core.js` must stay
identical except for the `export` line: both versions compute their figures
with that code (`computeVM()`). The skins' colour tokens, the `[data-skin]`
blocks, are duplicated in `HTML/template.html` and `REACT/src/theme.css`.
Touch one, touch the other — git will happily merge a change to one and not
the other and say nothing. This must print `SHARED SECTION IDENTICAL`
(it is also in `.claude/agents/dashboard-builder.md`):

```bash
diff <(sed -n '/^const nf0 = /,/^function render() {/p' HTML/template.html | sed '$d' | grep -v '^function set(patch)') <(sed -n '/^const nf0 = /,/^export function setData/p' REACT/src/financial-core.js | sed '$d') && echo "SHARED SECTION IDENTICAL"
```

What is *not* duplicated is Version B's look. Since 2026-09-27 it draws its
own components (`REACT/src/ui/`) instead of the core's HTML strings: its
layouts, motion and phone design have no HTML twin, and a layout change to
one version is not owed to the other.

**2. The workbook is the source of truth.** `EXCEL DATA/Financial <year>.xlsx`
is the input; the dashboards are output. Never hand-edit
`HTML/Financial.html`, `SRC/data/financial.json` or `REACT/dist` — the next
`refresh.py` overwrites them. They are gitignored for that reason.

**3. `refresh.py --from-google` destroys work.** It replaces the workbook from
the Google export in `ARCHIVE/`, discarding anything typed into Excel since.
It asks first, and keeps a copy in `BACKUPS/`. Do not run it on someone
else's behalf.

**4. Never change a port in only one file.** See *Ports* below.

**5. The workbook's look is generated, not hand-made.** `SRC/etl/restyle_workbook.py`
applies it. Anything that rebuilds the workbook from Google
(`refresh.py --from-google`, `build_excel.py`) brings back the old look — re-run
the restyle afterwards. It is also the Mac's write path for *presentation*:
restyling edits the package XML and runs anywhere. Anything that changes a
*value* still needs Excel (COM or AppleScript), never openpyxl.

**6. Backup first, then change.** A Claude session changes the workbook's data
through the write path, `python3 SRC/etl/write.py <plan.json>`. It
snapshots, tests the plan on a copy, gates the result, restores on failure
and journals, on the Mac and on Windows. A plan for another year's workbook
says so (`"year": 2027`). A change typed by hand still starts with
`python3 SRC/etl/snapshot.py take` and ends with `diff` and `done`.
Snapshots, their plans and the journal live in `BACKUPS/PRE-CHANGE/`, which
the 10-slot rotation never touches. Nothing deletes them during the
governance period, which runs until at least 2027-03-22
(`.claude/agents/erwin.md`).

**7. From 2027, every expense says which card paid.** The ledger's column
`K`, `TARJETA`, takes a label from the `PF_Tarjetas` dropdown (the
`TARJETAS` list in `Categorias!J`): a card, or `Efectivo/Transferencia`. The
`Tarjetas` sheet and each month's card block (`AJ1:AM11`) add it up with
`SUMIFS`, so a row without it moves no card's balance. The amount's colour
stays too: `cycles.py` and `reconcile.py` still read it. In `Tarjetas` only
the white columns are typed; the shaded ones are formulas. A blank is a
figure nobody has, never a zero. Pesos and dollars stay apart. Removing a
row copies `B:K`, never `B:J`. The details are in `ERWIN/WORKBOOK.md`
(*Cards in the ledger*, and *Tarjetas from 2027* under *The other sheets*).

---

## Ports

Four ways to serve this thing, each port owned by a different file:

| Server | Port | Owned by |
|---|---|---|
| HTML dev server | 1991 | `.claude/launch.json` (`financial-html`) — **two spots**: the `http.server` positional arg *and* the `port` field |
| React dev (vite, hot reload) | 1992 | `.claude/launch.json` (`financial-react`) `port` field **and** `REACT/package.json` `dev` script |
| LAN server (both versions, one port) | 9192 | `serve_lan.py` `DEFAULT_PORT` **and** `serve-lan.sh` `PORT` default, plus the `dashboard` entry's `argv` and `port` in `ymir.services.json` |
| Ymir's control API (127.0.0.1 only) | 9193 | `ymir.services.json` `control_port` **and** the MTM *Ymir* entry's `port` |
| React preview (built bundle) | 9696 | `REACT/package.json` `preview` script |
| Office preview (static `OFFICE/`, no live state) | 1993 | `.claude/launch.json` (`office`) — **two spots**: the `http.server` positional arg *and* the `port` field |

The launch.json `port` field only tells the harness where to point the browser;
vite's `--port` decides what it binds. They drift apart easily, and
`--strictPort` turns a mismatch into a hard failure that looks like a crash.

**Grep for the old number before declaring a port change done, and verify by
starting the server — not by reading the config back.**

The LAN server's path whitelist is load-bearing: it is what keeps
`EXCEL DATA/`, `ARCHIVE/` and `BACKUPS/` off the WiFi. Anything outside `/`,
`/react/`, `/ymir` and `/oficina/` must stay a 404, and `/oficina/` serves
only `OFFICE/` files with the extensions `.html .css .js .svg .png .webp
.jpg .woff2` (never `OFFICE/refs/`, `OFFICE/shots/`, `.md` or `.py`) plus
`/oficina/estado.json`, which carries states and times only, never a chat or
message id (`test_serve_lan.py`).

`vite preview` binds IPv6 `::1` only — `http://127.0.0.1:<port>` is refused
while `http://localhost:<port>` works. Probe it with `localhost`. (Observed on
Windows; it is vite's default, so expect the same on macOS. The `vite` dev
server does not behave this way — only `preview`.)

---

## Gotchas that cost us time already

**Reading the workbook can return a truncated file.** OneDrive rewrites the
file as it syncs, and hydrating a cloud-only placeholder is itself a rewrite,
so a copy can land mid-swap. `shutil.copy2` reports success and hands back a
short zip; openpyxl then fails with an opaque *"File is not a zip file"*.
`read_copy()` in `SRC/etl/build_data.py` now verifies size and zip validity
before trusting the copy. Do not "simplify" that check away.

**OneDrive can undo a write that verified.** Check that OneDrive is running,
and started before the write, then check the file again minutes later.

**Files in `BACKUPS/` and `ARCHIVE/` are often cloud-only placeholders.** They
show a full size in a directory listing but hold no local bytes until opened.
Touching all of them pulls everything down. They are gitignored — leave them
to OneDrive.

**Use `python3`, not `python`.** macOS generally has no `python` binary.
`serve-lan.sh` probes for `python3`, `python`, then `py`; `.claude/launch.json`
uses `python3`, which exists on both our machines.

**Run `refresh.py`, not the ETL scripts directly — on Windows.** The scripts
print accented Spanish, and a Windows console is cp1252, so running
`python SRC/etl/build_data.py` by hand dies with `UnicodeEncodeError: 'charmap'
codec can't encode`. `refresh.py` sets `PYTHONIOENCODING` for its children,
which is why it works. macOS is UTF-8 by default and will not hit this, so it
is a trap only one of us can fall into. (The hint printed by
`REACT/scripts/sync-data.mjs` suggests the bare command — prefer
`python3 refresh.py`, or set `PYTHONIOENCODING=utf-8` first.)

---

## Machine-specific — do NOT assume these apply to you

These were true on **Beto's Windows machine** and are recorded so they are not
rediscovered. They are almost certainly wrong for the Mac.

- The services run under Ymir (`python ymir.py run`), one MicroTerminal
  Manager service whose entry lives outside this repo. Windows only: Ymir
  needs WinPTY, and MTM is not installed on the Mac.
- Ports 8080 and others were already taken on the Windows box. That allocation is
  per-machine: check your own before assigning a port, and remember a port
  free on one machine may be taken on the other.
- `%LOCALAPPDATA%` writes are redirected on that machine because Claude runs
  as an MSIX app; the real file needs an extended-length path.
