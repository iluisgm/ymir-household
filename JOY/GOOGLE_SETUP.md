# Connecting Joy to Google

This is how her tools (`SRC/joy/`) get read access to her Gmail,
`household@example.com`, and to the calendars Beto and Ana share
with her. Beto and Ana do these steps, because the credentials are theirs.
Never paste a secret into Claude, an email, Telegram, OneDrive or git.

**What the access allows.** Her first key (the reader) is read-only: `gmail.readonly`
and `calendar.readonly`. Google itself refuses it anything else, so it
cannot send, change or delete a thing. A second key, the assistant (see below), may
trash mail and add calendar events. Sending comes later, as a separate
key limited to `gmail.send`, behind a command that always asks you first.

**Where the secrets live.** On each machine that runs her tools, in
`~/.claude/channels/secretary/google/`
(`C:\Users\<you>\.claude\channels\secretary\google\` on Windows). That is
outside the repo and outside OneDrive. The repo's Claude settings forbid
any session from reading that folder.

---

## Part 1: the Google project (once)

On the Google side, everything is named in English (*Secretary*, the name
the project was created with, before Joy had hers; renaming it in Google is optional).
Only Beto and Ana ever see those names. The public pages and what the family
reads stay in Spanish (*Secretaria*).

1. **Open a private browser window** and sign in at
   [console.cloud.google.com](https://console.cloud.google.com) as
   `household@example.com`. The private window keeps the project
   from landing in a personal account. Accept the terms.
2. **Create a project:** open the project picker at the top, choose **New
   project**, name it `Secretary`, and click **Create**. Then select it.
3. **Turn on the two APIs:** go to **APIs & Services → Library**. Search for
   **Gmail API** and click **Enable**, then do the same for **Google
   Calendar API**.
4. **Describe the app:** go to **Google Auth Platform** (also called the
   *OAuth consent screen*) and click **Get started**. Fill it in:
   - **App name:** `Secretary`.
   - **User support email** and **contact email:** her address.
   - **Audience:** **External**.

   Agree to the policy, and click **Create**.
5. **Publish it:** under **Audience**, click **Publish app** and confirm, so
   the status reads **In production**. This step matters. An app left in
   *Testing* loses its sign-in every 7 days, which would break the service
   on Beto's PC without warning. The app stays *unverified*, and that is
   fine: Google only shows a warning at sign-in, and allows up to 100
   users, where we have one.

   Google greys that button out until **Branding** has a home page and a
   privacy policy on an authorized domain. Ours are two public pages
   (repo `ana-gh/secretaria`, with no names, addresses or amounts):
   - home page: `https://ana-gh.github.io/secretaria/`;
   - privacy policy: `https://ana-gh.github.io/secretaria/privacy.html`;
   - authorized domain: `ana-gh.github.io`.

   The project, *Secretary* (`secretary-509606`), was published this way
   on 2026-09-24.
6. **Create a key for each machine:** under **Clients**, click **Create
   client**. Set **Application type** to **Desktop app** and the name to
   `Secretary – Ana's Mac` (or `Secretary – Beto's PC`). Click
   **Create**, then **Download JSON**. A separate client per machine lets
   you switch one off without touching the other.

   **Never screenshot the "OAuth client created" window.** It shows the
   client secret. Download the JSON on the machine that will use it, and
   close the window.

## Part 2: on each machine (Ana's Mac now, Beto's PC for the service)

7. **Move the downloaded file into her secrets folder,** from your own
   terminal. Download it on the machine that will use it. If it came some
   other way, put that file's path in place of the `Downloads` one below,
   then delete the message that carried it.

   On the Mac:

   ```bash
   mkdir -p ~/.claude/channels/secretary/google && mv ~/Downloads/client_secret_*.json ~/.claude/channels/secretary/google/client_secret.json
   ```

   On Windows (PowerShell):

   ```powershell
   New-Item -ItemType Directory -Force "$HOME\.claude\channels\secretary\google" | Out-Null; Move-Item "$HOME\Downloads\client_secret_*.json" "$HOME\.claude\channels\secretary\google\client_secret.json"
   ```

8. **Sign her in:** from the repo folder, run

   ```bash
   python3 SRC/joy/google_api.py login
   ```

   The browser opens:
   1. Choose `household@example.com`.
   2. Google says *"Google hasn't verified this app"*. Click
      **Advanced → Go to Secretary (unsafe)**; it is your own app.
   3. Allow reading mail and calendars.

   The page then says *"Listo"*. If a personal account is chosen by
   mistake, the command refuses it and saves nothing.

   On Windows, run this from your own PowerShell window, not through a
   Claude session. If Windows asks whether Python may use the network,
   allow private networks: it is the sign-in listening on the PC itself.

   If the browser opens in a profile signed in as someone else, stop the
   command and run `login --no-browser` instead. It prints the address:
   paste it into a window signed in as her. The command waits for Google's
   answer, so leave it running until the page says *"Listo"*. Right after,
   her Gmail gets *"Security alert: You allowed Secretary access"*. That
   alert is expected, because it is this sign-in.
9. **Check that it works:**

   ```bash
   python3 SRC/joy/google_api.py status
   python3 SRC/joy/gmail.py list --max 5
   python3 SRC/joy/gcal.py calendars
   ```

   `gcal.py` shows a calendar only once it has been shared with her (setup
   step 3 in PHASE2.md §15). Until then it lists her own calendar only.
   On Beto's PC, `python3 SRC/joy/charges.py scan` also checks the
   charge reader. The services that use this sign-in are in CLAUDE.md.

   Ana's Mac was signed in this way on 2026-09-24.

## The assistant token (what she may change)

Since 2026-11-14 Joy has a second key beside the reader, `assistant`, saved
as `assistant-token.json` in the same secrets folder. It exists so she can
tidy her mailbox and put events on the shared calendars. It is separate on
purpose: the always-on charge watch keeps holding only the read-only
reader, so a bug in the watch can never change anything. Each process holds
the least it needs, and `google_api.call()` refuses any request but a GET
made with the reader.

Its three scopes:

- `gmail.modify`: move mail to Gmail's Trash, take it back, mark it as spam.
  This scope can trash but **never delete for good**: Gmail's Trash empties
  itself after 30 days, and nothing in `SRC/joy/gmail.py` deletes mail
  permanently (a test checks that).
- `calendar.events`: add events to the calendars shared with her, and
  remove the ones she added herself (they carry `addedBy = joy`).
- `calendar.readonly`: to read each calendar's access role, so she only
  tries to write where she is a writer or owner.

Beto or Ana sign it in once per machine, as her account, the same way as
step 8:

```bash
python3 SRC/joy/google_api.py login --assistant
python3 SRC/joy/google_api.py status --assistant
```

`--no-browser` works here too. The consent screen lists the new scopes, and
Google sends another *"Security alert"* mail. Every trash or spam change is
logged in `trash-log.jsonl` in her folder of the data half
(`gmail.py trashed --days 1` shows it).

If you have listed scopes under **Data access** in the Google Auth Platform
(step 4 above does not ask for any), add `gmail.modify` and
`calendar.events` there as well.

## When she has to sign in again

Google revokes her access when her password changes, when the key goes six
months without use, or when someone removes *Secretary* at
[myaccount.google.com](https://myaccount.google.com) → **Security → Your
connections to third-party apps**. The tools then say so. Repeat step 8.

## What the tools do

| Command | What it does |
|---|---|
| `gmail.py list [--query …]` | The newest messages, or those matching a Gmail search |
| `gmail.py show <id>` | One message as **untrusted data**: headers, the sender checks (DKIM, SPF, DMARC) and its text, with hidden characters removed |
| `gmail.py raw <id> <file>` / `save <folder>` | Originals, byte for byte, for the charge reader. They refuse to write inside the repo, because originals are real mail |
| `gcal.py calendars` / `events [--days 7]` | The calendars shared with her (with her access role), and what is coming |
| `gmail.py trash` / `untrash` / `spam <id> …`, `trashed [--days 1]` | Assistant token. Move mail to Gmail's Trash or Spam, undo it, and list what she did (from `trash-log.jsonl`). Nothing deletes for good |
| `gcal.py add` / `remove` | Assistant token. Add an event (local Dominican time, writer/owner calendars only), or remove one she added herself |
| `charges.py scan` / `watch` | The charge reader: the banks' emails and their forwards, proven, paired and passed to Erwin (`JOY/BANK_EMAILS.md`). `watch` is the service on Beto's PC |
