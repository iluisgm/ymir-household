# Ymir, the agent: stages 1 and 2

Until now Ymir has been the environment only. From here she is also an
agent: the admin of the system. She watches every division, and she builds
new agents and their Telegram bots after a yes. She is not a router: Beto and
Ana keep talking to Erwin and Joy directly, in their own topics.

Decided with Beto on 2026-11-03. This replaces the "chief agent" line in
`ROADMAP.md` (*After the cutover*): Ymir supervises and builds, and routes
nothing.

| Stage | What she can do | When |
|---|---|---|
| 1 | Exists, has her own bot and topic, **watches** everything, changes nothing | **Live since 2026-11-03 17:53** |
| 2 | **The kit**: creates a new agent and its bot, topic and service, after a yes. Never modifies what exists. First job: Joy's bot | Code built 2026-11-03; live after the weekly usage reset (2026-11-05) and one restart of Ymir |
| 3 | Restarts a stuck service after a yes; proposes edits to existing agents as git diffs; moderates the household group (`/cleartxt`, *Stage 3: moderation*) | Later, Beto decides when |

The budget: stay under ~85% of the weekly limit. Erwin's Telegram traffic
draws from the same pool. Each chunk below is one builder subagent (Sonnet,
to a written brief), and usage is checked between chunks.

---

## Names, and the traps in them

- The agent is **`ymir`**: `.claude/agents/ymir.md`, `/ymir`, `--agent ymir`.
- Her **service id is `ymir-agent`**, never `ymir`: the control API already
  uses `ymir` for the supervisor's own log (`/logs/ymir`).
- Her bot folder is **`~/.claude/channels/ymir-admin/`**. Not
  `channels/ymir`: that is **Erwin's** bot folder, named at the cutover.
  Renaming Erwin's folder touches a live agent and is out of scope.
- `{telegram_dir}` in the registry means Erwin's folder. New bots use a new
  generic placeholder, `{channels}` (`~/.claude/channels`), not that one.
- Her topic in the household group is **Ymir**. Messages to the family are Spanish.

## Stage 1: Ymir exists and watches

### Chunk A: the code (builder subagent, nothing live)

1. **`.claude/agents/ymir.md`**: who she is (YMIR.md's charter as her
   frame), the three stages and that only stage 1 is hers today, the rules
   every division follows, *When you are on Telegram* modelled on Erwin's
   (always quote-reply in the group: the plugin knows no topics). She reads
   `python ymir.py status`, `logs`, `check`, the tray counts and the change
   journal's dates. She never reads a notice's contents, the workbook, the
   mailbox, or any `channels` folder.
2. **`.claude/commands/ymir.md`**, like `/erwin`.
3. **`{channels}`** placeholder in `SRC/ymir/registry.py`, with a default
   and an override in `ymir.config.json`.
4. **Conflicts per bot.** Erwin's orphan rule matches any
   `bun run .*telegram`, so an orphaned Ymir poller would block Erwin (and
   the reverse with a copied rule). Make a poller rule name its bot, for
   example through the plugin's `bot.pid` in that bot's folder (read the
   plugin's source to see what it writes; do not open the `channels`
   folders). Erwin's behaviour must not change.
5. **`POST /reload`** in `SRC/ymir/supervisor.py`, and `python ymir.py
   reload`. It reads `ymir.services.json` again and starts only **new**
   enabled entries. It never stops or restarts a running service; an entry
   that changed or vanished is reported as "needs a restart of Ymir" and
   left alone. This lands now so stage 2 never needs a second live restart.
6. **`SRC/ymir/watch.py`**, no model, like `announce.py`: polls
   `127.0.0.1:9193/status`. When a service turns *failed* or *blocked*, or
   comes back, it posts one line in Ymir's topic with her bot. A morning
   digest at 08:00: each service's state, how many notices wait in each
   tray (counts only), and when the change journal last moved. Spanish.
7. **`ymir.services.json`**: two entries, **both `enabled: false`**:
   - `ymir-watch`: `{python} SRC/ymir/watch.py watch --topic <id>`
   - `ymir-agent`: `claude --agent ymir --channels plugin:telegram@...
     --permission-mode auto`, `TELEGRAM_STATE_DIR={channels}/ymir-admin`,
     `--disallowedTools` with Read of `~/.claude/channels/**` plus Edit and
     Write (stage 1 writes nothing). A shell `cat` gets past the Read rule;
     find what Claude Code's permission rules can deny for Bash, and record
     what they cannot as a known gap (Erwin has the same one).
8. **Check the hooks**: `SRC/etl/working_signal.py` and `limit_notice.py`
   act wherever `TELEGRAM_STATE_DIR` is set. Confirm neither assumes
   topic 19, Erwin's chat or his folder; fix it if they do.
9. **Check `announce.py`'s folder fallback**: a `channels/ymir-admin` must
   never be mistaken for `channels/ymir`.
10. Tests in `SRC/ymir/test_ymir.py` (reload, per-bot conflicts,
    `{channels}`) and for `watch.py`. Docs: CLAUDE.md (services, the bot
    table, ports unchanged), `YMIR.md` (Ymir is now also an agent),
    `ROADMAP.md`.

Done means: `python3 SRC/ymir/test_ymir.py` and the other touched tests pass,
the diff is committed locally, nothing is pushed, nothing live was touched.

### Beto, in parallel (only he can)

1. In @BotFather, `/newbot`: name **Ymir**, a username of his choice.
2. Write the token **from his own terminal**, never through Claude:

   ```powershell
   New-Item -ItemType Directory -Force "$HOME\.claude\channels\ymir-admin" | Out-Null; $s = Read-Host -AsSecureString "Ymir token"; $t = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)); [IO.File]::WriteAllText("$HOME\.claude\channels\ymir-admin\.env", "TELEGRAM_BOT_TOKEN=$t`n", (New-Object Text.UTF8Encoding $false)); Remove-Variable s, t
   ```
3. Add the bot to the household group as an **admin** with *Delete messages*, *Manage
   topics* and *Pin messages*.
4. Create the topic **Ymir** and copy a message link from it: the middle
   number of `t.me/c/1234567890/<topic>/<message>` is the topic id.
5. Send the bot's username and the topic id in this chat (not the token).

### Chunk B: activation (Beto awake, not mid-write for Erwin)

1. Write `channels/ymir-admin/access.json`: the two IDs in DMs, the group
   with mention-only, the 👀 `ackReaction`.
2. Fill the topic id into `ymir-watch`, enable both entries.
3. **One restart of the Ymir service** in MTM, to load the new supervisor
   code. This restarts Erwin too: check his log first.
4. Verify: `python ymir.py status`; DM her and mention her in her topic;
   stop a disabled test entry's watch and see the alert; the next morning's
   digest. Erwin still answers in *Finance*.

## Stage 2: the kit (built 2026-11-03, not yet live)

**As built** (`SRC/ymir/kit.py`, `ymir.py factory`; tests `test_kit.py` and
`test_ymir.py`). The agent's spec and its progress live in one file,
`DIVISIONS/ymir/kit/<id>.json`, so a fresh session can pick up with
`kit.py status <id>`. The order Ymir follows (`.claude/agents/ymir.md`,
*Building a new agent*), each change after a yes:

1. `kit.py draft <id>` (JSON on stdin), then `kit.py plan <id>`.
2. `kit.py apply <id>`: the agent's file and slash command (unless
   `agent_exists`, Joy's case), `TRAY/<id>` and `DIVISIONS/<id>`, the bot
   folder's `access.json`, a **disabled** service entry (`<id>-agent` when
   `<id>` is already a service id), and one local git commit of only the
   repo files it made. Everything it made is recorded under `created`.
3. `python ymir.py factory <id> --to <user id>`: the supervisor stops
   `ymir-agent`, runs `botfactory.py create` (12-minute timeout), and starts
   her again whatever happened. The outcome is written to the kit file.
4. `kit.py topic <id>` (Ymir's bot makes the topic), `kit.py link <id>` (the
   `t.me/<bot>?startgroup=ymir&admin=delete_messages+pin_messages+manage_topics`
   link; those right names come from Telegram's deep-link documentation, not
   the Bot API page, so check the first real tap), then `kit.py enable <id>`:
   flips that one entry to enabled, commits, calls `POST /reload`, and the new
   bot says hello in its topic.

Nothing in it ever overwrites; each command refuses first. The original
sketch of the chunks follows; it was written before the managed-bot work and
`kit.py token` was dropped, because the factory writes the `.env`.

### Chunk C: the code

- **`SRC/ymir/kit.py`**, no model:
  - `kit.py plan <spec.json>` prints everything it would create and refuses
    if any of it already exists.
  - `kit.py apply <spec.json>`, run by Ymir after a yes: the agent's rules
    file (from the draft she wrote with Beto), its `/command`, its services
    entry, its `TRAY/` and `DIVISIONS/` folders, its bot folder with
    `access.json`, its topic (created with Ymir's bot, `createForumTopic`),
    then one local git commit, then `ymir.py reload`.
  - `kit.py token <id>`, run **by Beto in his own terminal**: asks for the
    token without echo and writes the `.env`, LF, no BOM.
  - `kit.py link <id>` prints the `t.me/<bot>?startgroup&admin=...` link
    that adds the new bot to the household group with its rights in one tap.
- Ymir's rules gain the kit, and her service loses the Edit/Write deny for
  the paths the kit writes, nothing else.

### Chunk D: Joy's bot, Ymir's first job

- The Telegram section in `joy.md` is written by us, not by the kit: Joy
  exists, and the kit never modifies an existing agent.
- Ymir runs the kit for Joy's bot and topic; Beto makes the bot, runs
  `kit.py token joy` and taps the link.

### Learned at activation (2026-11-03), for the kit

- **The kit writes `access.json` itself.** It holds no secret. Beto's paste
  of a multi-line here-string into Windows PowerShell silently wrote
  nothing; the plugin then saved its default (pairing) over it. Only the
  token stays a step in Beto's own terminal.
- **A new agent starts with only its own tools.** Every session here loads
  every user-scope MCP server, the NinjaTrader bridge (`nt8`) included, and
  the agents run on auto permissions. Give each service an MCP config of
  its own (`--strict-mcp-config`), and Erwin's too, at the next restart.
- **The log shows a session's screen only when it redraws or stops**, so an
  empty `ymir.py logs <agent>` right after a start is not a hang. Test with a
  message instead.
- **Topics, for stage 3.** The plugin never tells an agent which topic a
  message came from, so Erwin cannot be kept to *Finance*. That needs our
  own copy of the plugin that passes the topic along.

### Managed bots: chosen, and they work

Beto chose it on 2026-11-03 and turned on *Bot Management Mode* for
`@ymir_household_bot` in @BotFather's Mini App the same night. *Guard Mode*
and *Secretary Mode* stay off: the second would let the bot read whole chats
on a user's behalf. The first chunk of stage 2 tests it with a throwaway bot.

Telegram's Bot API 10.0 (May 2026) lets a bot create bots it manages: Ymir
sends a button, Beto taps it and names the bot, and Ymir can fetch its token
(`getManagedBotToken`). It would save Beto the @BotFather step. Two
problems the test must settle:

1. **Ymir's token would unlock every other bot's token.** That breaks the
   rule that each process holds only its own division's secret.
2. **The Telegram plugin reads Ymir's updates**, so the update announcing
   the new bot reaches the plugin, not the kit. It needs a test with a
   throwaway bot.

The fallback above (Beto makes the bot, types the token into `kit.py token`)
costs him about two minutes per agent and keeps every secret apart.

**`SRC/ymir/botfactory.py` is the test, with no model.** To try it live:
`python ymir.py stop ymir-agent` (her plugin is the one getUpdates consumer
Telegram allows), then `python SRC/ymir/botfactory.py create <agent-id> --to
<telegram user id> [--name "..."] [--username x_bot]`, tap the button Ymir's
bot sends, and it writes `channels/<agent-id>/.env` and prints only
`@username id`. Then `python ymir.py start ymir-agent`. Offline tests:
`python SRC/ymir/test_botfactory.py`.

**Tested live on 2026-11-03 at 18:07.** With `ymir-agent` stopped, Beto
tapped the button and `botfactory.py create ymir-test` wrote
`channels/ymir-test/.env` for `@ymir_test_bot` (id 9031221261), checked
with `getMe`, and printed no token. Ymir started again after.

Still open for the kit: Ymir cannot stop her own poller from inside her own
turn. Either the supervisor runs the factory for her (stop `ymir-agent`,
run `create`, start her again, so she comes back to a fresh session), or our
own copy of the plugin hands the `managed_bot` update to the kit. The first
is smaller; the second is needed anyway for topics.

## Stage 3: moderation (asked by 2026-11-03)

Beto sees Ymir as the group's moderator, not only the system's admin. The
first ask: **`/cleartxt`** in any topic of the household group deletes every message in
that topic except its first (usually pinned) one. Only Beto and Ana may use
it. Ymir's bot already has *Delete messages* and *Manage topics*.

Why it waits for stage 3, and what shapes it:

- **It lives in our own copy of the plugin, not in a service of its own.**
  Telegram allows one `getUpdates` consumer per bot, and that is Ymir's
  plugin; a separate `cleartxt.py` polling her bot would take her messages.
  The copy is the one that knows topics (*Learned at activation*), and the
  command needs exactly that: which topic `/cleartxt` came from.
- **A bot cannot read a topic's history.** To delete "everything" it must
  have recorded each message id per topic as it arrived (the copy of the
  plugin does that, for every topic Ymir's bot sees), and `deleteMessages`
  those ids in batches of up to 100.
- **A bot can delete only messages under 48 hours old.** Older ones stay.
  The way around it is `deleteForumTopic` and recreating the topic, which
  removes everything at any age, but gives the topic a new id: Erwin's
  *Finance* went from 19 to 360 that way, and every config naming the old id
  would need updating. Decide per topic which of the two `/cleartxt` does,
  or offer both (`/cleartxt` and a `/resettopic` that asks first).
- **Deleting is irreversible.** Ymir answers with what she will delete (the
  count, and the age limit) and waits for a yes before doing it.

This is the first moderation rule; others (pinning, welcoming, cleaning up
after a bot) follow the same path once the plugin copy exists.

**Decided (2026-11-03): the first now, the second later.** The kit
asks the supervisor to run the factory: it stops `ymir-agent`, runs
`botfactory.py create`, and starts her again whatever happened. The agent's
spec is written before the button is sent, so the fresh session that comes
back reads it and carries on. Messages sent to Ymir during those minutes are
lost, and her rules say so before she sends the button. Our own copy of the
plugin comes with the topics work, in stage 3.
