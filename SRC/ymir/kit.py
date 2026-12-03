# -*- coding: utf-8 -*-
"""
The kit: Ymir builds a new agent, after a yes. No model runs here; Ymir (an
agent whose Edit and Write are denied) drives it by running these commands
(YMIR-AGENT.md, stage 2). Nothing here ever overwrites or modifies an
existing thing: every command refuses first.

    kit.py draft  <id>   a JSON spec on stdin -> DIVISIONS/ymir/kit/<id>.json
    kit.py plan   <id>   what apply would create, in plain English; refuses if any of it exists
    kit.py apply  <id>   creates it, then one local git commit of the repo files it made
    kit.py topic  <id>   makes the agent's topic in the household group with Ymir's bot
    kit.py link   <id>   the t.me link that adds the agent's bot to the household group with its rights
    kit.py enable <id>   enables its service, reloads Ymir, says hello in its topic
    kit.py status <id>   what is done and what comes next

Spec (all strings unless noted): id, name (display), description, model, rules
(markdown body of the agent file), command (markdown body of its slash
command), topic (the topic's name), bot_name, bot_username (a suggestion; ends
in "bot"), agent_exists (bool, default false). With agent_exists the agent
file must already be in .claude/agents/ and the kit never touches it (Joy's
case); rules and command are then omitted, and a tray or data folder that
already exists is left as it is.

The bot itself is made by the supervisor's factory job (`python ymir.py
factory <id> --to <user id>`): it needs Ymir's own session out of the way.
Its outcome lands in the same file, under "state", for `status` to show.

No token is ever printed, logged or put in a message: Ymir's is read from her
bot folder, the new bot's from its own, and both go only to Telegram.
"""

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(SRC)
sys.path.insert(0, SRC)  # so `ymir` is the package, not the repo's ymir.py
from ymir import botfactory as bf  # noqa: E402
from ymir import registry as reg  # noqa: E402

sys.path.append(ROOT)   # last, so `ymir` stays the package
import ymir_paths  # noqa: E402

_HOUSEHOLD = ymir_paths.household()                       # ymir.config.json, "household"
HOME_GROUP = _HOUSEHOLD["telegram_group"]                 # the household group
FAMILY = tuple(str(u) for u in _HOUSEHOLD["telegram_users"])  # strings, as the Telegram plugin compares them
ADMIN_RIGHTS = "delete_messages+pin_messages+manage_topics"
TOPIC_LINK = re.compile(r"t\.me/c/(\d+)/(\d+)/\d+")
BOT_USERNAME = re.compile(r"^(?=.{5,32}$)[A-Za-z][A-Za-z0-9_]*bot$", re.IGNORECASE)
MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\[\]-]*$")
ANCHOR = '    {NL      "id": "inventory",'  # new entries go before this one
SPEC_KEYS = {"id", "name", "description", "model", "rules", "command", "topic", "bot_name", "bot_username",
             "agent_exists"}


class KitError(Exception):
    pass


# ------------------------------------------------------------------ the kit file
def kit_dir():
    sys.path.append(ROOT)   # last, so `ymir` stays the package
    import ymir_paths
    return os.path.join(ymir_paths.division_dir("ymir"), "kit")


def doc_path(directory, agent_id):
    if not reg.ID.match(str(agent_id)):
        raise KitError(f"'{agent_id}' is not an agent id (lowercase letters, digits and hyphens)")
    return os.path.join(directory, agent_id + ".json")


def load_doc(directory, agent_id):
    path = doc_path(directory, agent_id)
    try:
        with open(path, encoding="utf-8-sig") as fh:
            doc = json.load(fh)
    except FileNotFoundError:
        raise KitError(f"no draft for '{agent_id}' yet: run `kit.py draft {agent_id}` first") from None
    except ValueError:
        raise KitError(f"{path} is not valid JSON") from None
    doc.setdefault("state", {})
    return doc


def save_doc(directory, agent_id, doc):
    """Atomic: the supervisor's factory job writes this file too."""
    path = doc_path(directory, agent_id)
    os.makedirs(directory, exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def now_iso():
    return dt.datetime.now().isoformat(timespec="seconds")


# ------------------------------------------------------------------ the spec
def validate(spec, agents_dir):
    """The spec cleaned, or a KitError listing every mistake."""
    if not isinstance(spec, dict):
        raise KitError("the spec must be a JSON object")
    errors = []
    unknown = set(spec) - SPEC_KEYS
    if unknown:
        errors.append(f"unknown field(s) {sorted(unknown)}")
    exists = spec.get("agent_exists", False)
    if not isinstance(exists, bool):
        errors.append("agent_exists must be true or false")
        exists = False
    needed = ["id", "name", "description", "model", "topic", "bot_name", "bot_username"]
    needed += [] if exists else ["rules", "command"]
    out = {"agent_exists": exists}
    for key in needed:
        v = spec.get(key)
        if not isinstance(v, str) or not v.strip():
            errors.append(f"{key} is required (text)")
        else:
            out[key] = v.strip()
    if exists:
        for key in ("rules", "command"):
            if key in spec:
                errors.append(f"omit {key}: the agent already exists and the kit never touches it")
    aid = out.get("id")
    if aid and not reg.ID.match(aid):
        errors.append("id must be lowercase letters, digits and hyphens, starting with a letter")
    if out.get("model") and not MODEL.match(out["model"]):
        errors.append("model looks wrong (letters, digits, dots, dashes)")
    if out.get("bot_username"):
        out["bot_username"] = out["bot_username"].lstrip("@")
        if not BOT_USERNAME.match(out["bot_username"]):
            errors.append("bot_username must be 5-32 letters, digits or _, and end in 'bot'")
    if out.get("topic") and len(out["topic"]) > 128:
        errors.append("topic is longer than Telegram allows (128)")
    if exists and aid and reg.ID.match(aid) and not os.path.isfile(os.path.join(agents_dir, aid + ".md")):
        errors.append(f"agent_exists, but .claude/agents/{aid}.md is not there")
    if errors:
        raise KitError("The spec is not valid:\n  - " + "\n  - ".join(errors))
    if not exists:
        out["rules"], out["command"] = spec["rules"].strip(), spec["command"].strip()
    return out


def agent_text(spec):
    return (f"---\nname: {spec['id']}\ndescription: {json.dumps(spec['description'], ensure_ascii=False)}\n"
            f"model: {spec['model']}\n---\n\n{spec['rules']}\n")


def command_text(spec):
    return f"---\ndescription: {json.dumps(spec['description'], ensure_ascii=False)}\n---\n\n{spec['command']}\n"


def access_text():
    ids = list(FAMILY)
    access = {"dmPolicy": "allowlist", "allowFrom": ids,
              "groups": {str(HOME_GROUP): {"requireMention": True, "allowFrom": ids}},
              "pending": {}, "ackReaction": "👀"}
    return json.dumps(access, ensure_ascii=False, indent=2) + "\n"


def entry_text(spec, sid):
    """The service entry, hand-formatted like its neighbours (ymir-agent is the template)."""
    j = lambda v: json.dumps(v, ensure_ascii=False)  # noqa: E731
    note = (f"{spec['name']} on Telegram, with its own bot. Made by the kit (SRC/ymir/kit.py); "
            f"disabled until `kit.py enable {spec['id']}`.")
    return r'''    {
      "id": @SID@,
      "name": @NAME@,
      "enabled": false,
      "argv": ["{claude}", "--agent", "@ID@", "--channels", "plugin:telegram@claude-plugins-official",
               "--permission-mode", "auto", "--disallowedTools", "Read(~/.claude/channels/**)",
               "Bash(*channels*)", "PowerShell(*channels*)"],
      "env": {"TELEGRAM_STATE_DIR": "{channels}/@ID@"},
      "conflicts": ["^claude\\.exe .*--agent @ID@\\s.*plugin:telegram",
                    {"match": "^bun\\.exe bun run .*telegram", "orphan": true, "bot": "{channels}/@ID@"}],
      "stop_grace_s": 8,
      "ctrl_c_twice": true,
      "max_restarts_per_hour": 4,
      "note": @NOTE@
    }'''.replace("@SID@", j(sid)).replace("@NAME@", j(spec["name"])).replace("@NOTE@", j(note)) \
        .replace("@ID@", spec["id"])


# ------------------------------------------------------------------ git, the control API
def run_git(repo, *args):
    p = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", stdin=subprocess.DEVNULL)
    return p.returncode, (p.stdout + p.stderr).strip()


def post_reload(port, timeout=20):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/reload", data=b"", method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise KitError(f"Ymir refused the reload (HTTP {e.code})") from None
    except (urllib.error.URLError, OSError, ValueError):
        raise KitError(f"Ymir did not answer the reload on 127.0.0.1:{port}: is it running?") from None


# ------------------------------------------------------------------ the kit
class Kit:
    """Every root is a parameter: tests point them all at a temp folder."""

    def __init__(self, repo=None, directory=None, tray_for=None, division_for=None, channels=None,
                 services_path=None, api=None, git=None, reload_fn=None, control_port=None):
        self.repo = repo or ROOT
        if tray_for is None or division_for is None:
            sys.path.append(ROOT)
            import ymir_paths
            tray_for, division_for = tray_for or ymir_paths.tray_division_dir, division_for or ymir_paths.division_dir
        self.tray_for, self.division_for = tray_for, division_for
        self.dir = directory or os.path.join(division_for("ymir"), "kit")
        self.channels = channels or reg.places(reg.read_config())["channels"]
        self.services_path = services_path or reg.REGISTRY
        self.api = api or bf.BotApi()
        self.git = git or run_git
        port = control_port or bf._control_port()
        self.reload = reload_fn or (lambda: post_reload(port))

    # ---------------------------------------------------------------- places
    @property
    def agents_dir(self):
        return os.path.join(self.repo, ".claude", "agents")

    def doc(self, agent_id):
        return load_doc(self.dir, agent_id)

    def service_ids(self):
        try:
            with open(self.services_path, encoding="utf-8") as fh:
                return [s.get("id") for s in json.load(fh)["services"]]
        except (OSError, ValueError, KeyError, TypeError):
            raise KitError(f"cannot read the services list {self.services_path}") from None

    def service_id(self, agent_id):
        return agent_id + "-agent" if agent_id in self.service_ids() else agent_id

    def rel(self, path):
        return os.path.relpath(path, self.repo).replace(os.sep, "/")

    def steps(self, spec):
        """What apply creates: (kind, path, shown name, what it is, content)."""
        a, sid = spec["id"], self.service_id(spec["id"])
        steps = []
        if not spec["agent_exists"]:
            steps.append(("file", os.path.join(self.agents_dir, a + ".md"), f".claude/agents/{a}.md",
                          "the agent's rules", agent_text(spec)))
            steps.append(("file", os.path.join(self.repo, ".claude", "commands", a + ".md"),
                          f".claude/commands/{a}.md", "its slash command", command_text(spec)))
        for kind, path, shown, what in (
                ("dir", self.tray_for(a), f"TRAY/{a} (data half)", "its folder for notices"),
                ("dir", self.division_for(a), f"DIVISIONS/{a} (data half)", "its own data folder")):
            if not (spec["agent_exists"] and os.path.isdir(path)):   # Joy's folders are already there
                steps.append((kind, path, shown, what, None))
        steps.append(("access", os.path.join(self.channels, a, "access.json"), f"{{channels}}/{a}/access.json",
                      "who may talk to its bot (no secret in it)", access_text()))
        steps.append(("service", self.services_path, self.rel(self.services_path),
                      f"a service entry '{sid}', disabled", None))
        return steps

    def problems(self, spec):
        found = []
        agent = os.path.join(self.agents_dir, spec["id"] + ".md")
        if spec["agent_exists"] and not os.path.isfile(agent):
            found.append(f"{self.rel(agent)} does not exist, but the spec says the agent does")
        for kind, path, shown, _what, _content in self.steps(spec):
            if kind in ("file", "dir", "access") and os.path.exists(path):
                found.append(f"{shown} already exists")
        sid = self.service_id(spec["id"])
        if sid in self.service_ids():
            found.append(f"a service '{sid}' already exists")
        try:
            with open(self.services_path, encoding="utf-8", newline="") as fh:
                text = fh.read()
            if ANCHOR.replace("NL", "\r\n" if "\r\n" in text else "\n") not in text:
                found.append(f"{self.rel(self.services_path)} has no 'inventory' entry to insert before")
        except OSError:
            found.append(f"{self.services_path} cannot be read")
        rc, out = self.git(self.repo, "status", "--porcelain", "--", self.rel(self.services_path))
        if rc != 0:
            found.append("the repo is not a git repository the kit can use")
        elif out:
            found.append(f"{self.rel(self.services_path)} has uncommitted changes; commit or undo them first")
        return found

    # ---------------------------------------------------------------- commands
    def draft(self, agent_id, raw):
        try:
            spec = json.loads(raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw)
        except ValueError:
            raise KitError("the spec on stdin is not valid JSON") from None
        if isinstance(spec, dict) and spec.get("id") != agent_id:
            raise KitError(f"the spec's id must be '{agent_id}'")
        spec = validate(spec, self.agents_dir)
        path = doc_path(self.dir, agent_id)
        if os.path.exists(path) and self.doc(agent_id)["state"]:
            raise KitError(f"{agent_id} is already being built (see `kit.py status {agent_id}`); "
                           "a draft is only replaced while nothing has been done with it")
        save_doc(self.dir, agent_id, {"spec": spec, "state": {}})
        return f"Draft saved for '{agent_id}'. Next: `kit.py plan {agent_id}`."

    def plan(self, agent_id):
        spec = self.doc(agent_id)["spec"]
        found = self.problems(spec)
        if found:
            raise KitError("Refused, nothing was changed:\n  - " + "\n  - ".join(found))
        lines = [f"For '{agent_id}' ({spec['name']}) apply would:"]
        for kind, _path, shown, what, _c in self.steps(spec):
            verb = {"file": "create the file", "access": "create the file", "dir": "create the folder",
                    "service": "add to"}[kind]
            lines.append(f"  - {verb} {shown}: {what}")
        if spec["agent_exists"]:
            lines.append(f"  - leave .claude/agents/{agent_id}.md exactly as it is (the agent already exists)")
        repo_files = [s[2] for s in self.steps(spec) if s[0] in ("file", "service")]
        lines.append(f"  - make one local git commit of: {', '.join(repo_files)}. Nothing is pushed.")
        lines.append("It does not make the bot, the topic or the link, and it enables nothing.")
        return "\n".join(lines)

    def apply(self, agent_id):
        doc = self.doc(agent_id)
        spec, state = doc["spec"], doc["state"]
        if state.get("applied"):
            raise KitError(f"'{agent_id}' was already applied")
        found = self.problems(spec)
        if found:
            raise KitError("Refused, nothing was changed:\n  - " + "\n  - ".join(found))
        sid = self.service_id(agent_id)
        created = state["created"] = {"files": [], "dirs": [], "access": None, "service": None, "commit": None}
        committed = []
        try:
            for kind, path, shown, _what, content in self.steps(spec):
                if kind in ("file", "access"):
                    folder = os.path.dirname(path)
                    if kind == "access" and not os.path.isdir(folder):
                        created["dirs"].append(folder)
                    os.makedirs(folder, exist_ok=True)
                    with open(path, "x", encoding="utf-8", newline="\n") as fh:   # "x": never over anything
                        fh.write(content)
                    if kind == "access":
                        created["access"] = path
                    else:
                        created["files"].append(path)
                        committed.append(self.rel(path))
                elif kind == "dir":
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    os.mkdir(path)
                    created["dirs"].append(path)
                else:
                    self._edit_services(lambda text: self._insert(text, spec, sid))
                    created["service"] = sid
                    committed.append(self.rel(path))
                save_doc(self.dir, agent_id, doc)
            self._commit(committed, f"Kit: add agent {agent_id} ({spec['name']}), service {sid} disabled",
                         created)
        except (OSError, KitError) as e:
            save_doc(self.dir, agent_id, doc)
            raise KitError(f"Stopped part-way: {e}. What was made is listed in {doc_path(self.dir, agent_id)} "
                           f"under created; nothing was undone.") from None
        state["applied"] = True
        save_doc(self.dir, agent_id, doc)
        return (f"Done: created {len(created['files'])} file(s), {len(created['dirs'])} folder(s), the bot folder's "
                f"access.json and the service '{sid}' (disabled), in one local commit {created['commit']}. "
                f"Nothing is pushed. Next: the bot (`python ymir.py factory {agent_id} --to <user id>`).")

    def _commit(self, paths, message, created):
        rc, out = self.git(self.repo, "add", "--", *paths)
        if rc == 0:
            rc, out = self.git(self.repo, "commit", "-m", message, "--", *paths)   # only these paths
        if rc != 0:
            raise KitError("git commit failed: " + out[-300:])
        rc, out = self.git(self.repo, "rev-parse", "--short", "HEAD")
        created["commit"] = out if rc == 0 else None

    def _edit_services(self, change):
        with open(self.services_path, encoding="utf-8", newline="") as fh:
            old = fh.read()
        new = change(old)
        reg.parse(json.loads(new), reg.places({}), self.services_path)   # never write a list Ymir cannot read
        tmp = f"{self.services_path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8", newline="") as fh:
            fh.write(new)
        os.replace(tmp, self.services_path)

    @staticmethod
    def _insert(text, spec, sid):
        nl = "\r\n" if "\r\n" in text else "\n"
        i = text.find(ANCHOR.replace("NL", nl))
        if i < 0:
            raise KitError("no 'inventory' entry to insert before")
        return text[:i] + entry_text(spec, sid).replace("\n", nl) + "," + nl + text[i:]

    def topic(self, agent_id, link=None):
        """Record the agent's topic from a message link copied in it
        (t.me/c/<group>/<topic>/<message>). Beto or Ana make the topic by
        hand: in a topic, every message counts as a reply to the one that
        opened it, so a topic Ymir's bot opened would wake Ymir for every
        message in it (found 2026-11-14)."""
        doc = self.doc(agent_id)
        state = doc["state"]
        if not link:
            raise KitError(f"ask them to create the topic «{doc['spec']['topic']}» in the household group, send a message in it "
                           f"and paste its link here; then `kit.py topic {agent_id} <link>`")
        m = TOPIC_LINK.search(link)
        if not m or f"-100{m.group(1)}" != str(HOME_GROUP):
            raise KitError("that is not a link to a message in a the household group topic (t.me/c/<group>/<topic>/<message>)")
        old, state["topic_id"] = state.get("topic_id"), int(m.group(2))
        save_doc(self.dir, agent_id, doc)
        return str(state["topic_id"]) + (f" (was {old})" if old and old != state["topic_id"] else "")

    def link(self, agent_id):
        bot = self.doc(agent_id)["state"].get("bot")
        if not bot:
            raise KitError(f"'{agent_id}' has no bot yet: see `kit.py status {agent_id}`")
        return f"https://t.me/{bot['username']}?startgroup=ymir&admin={ADMIN_RIGHTS}"

    def enable(self, agent_id):
        doc = self.doc(agent_id)
        spec, state = doc["spec"], doc["state"]
        sid = (state.get("created") or {}).get("service")
        if not sid:
            raise KitError(f"the service for '{agent_id}' was not made by the kit; the kit enables only its own")
        if not state.get("bot") or not state.get("topic_id"):
            raise KitError(f"'{agent_id}' needs its bot and its topic first: see `kit.py status {agent_id}`")
        env = os.path.join(self.channels, agent_id, ".env")
        token = bf.read_token(env)
        self.api.secrets.add(token)
        out = []
        if not state.get("enabled"):
            self._edit_services(lambda text: self._switch_on(text, sid))
            rel = self.rel(self.services_path)
            created = {}
            self._commit([rel], f"Kit: enable {sid}", created)
            state["enabled"] = True
            save_doc(self.dir, agent_id, doc)
            out.append(f"Enabled '{sid}' in {rel} (commit {created['commit']}, not pushed).")
        try:
            result = self.reload()
        except KitError as e:
            raise KitError(f"{e} The service is enabled and committed: when Ymir is up run `python ymir.py reload`, "
                           f"then `kit.py enable {agent_id}` again for the hello.") from None
        out.append("Ymir reloaded; started: " + (", ".join(result.get("started", [])) or "nothing new") + ".")
        if not state.get("hello"):
            self.api.call(token, "sendMessage", {
                "chat_id": HOME_GROUP, "message_thread_id": state["topic_id"],
                "text": f"Hola, soy {spec['name']}. Este es mi tema: escríbeme aquí cuando quieras."})
            state["hello"] = True
            save_doc(self.dir, agent_id, doc)
            out.append("Said hello in its topic.")
        return "\n".join(out)

    @staticmethod
    def _switch_on(text, sid):
        pattern = re.compile(r'("id": "%s",\r?\n\s+"name": [^\r\n]*\r?\n\s+"enabled": )false' % re.escape(sid))
        if len(pattern.findall(text)) != 1:
            raise KitError(f"the entry '{sid}' is not in the shape the kit wrote (or is already enabled)")
        return pattern.sub(r"\1true", text, count=1)

    def status(self, agent_id):
        doc = self.doc(agent_id)
        spec, state = doc["spec"], doc["state"]
        created, fac, bot = state.get("created") or {}, state.get("factory") or {}, state.get("bot")
        a = agent_id
        mark = lambda ok: "[x]" if ok else "[ ]"  # noqa: E731
        lines = [f"'{a}' ({spec['name']}), service '{(created.get('service') or self.service_id(a))}'",
                 f"  [x] draft saved",
                 f"  {mark(state.get('applied'))} applied" + (f", commit {created.get('commit')}" if state.get("applied")
                                                           else ""),
                 f"  {mark(bot)} bot" + (f" @{bot['username']} (id {bot['id']})" if bot else ""),
                 f"  {mark(state.get('topic_id'))} topic" + (f" {state['topic_id']}" if state.get("topic_id") else ""),
                 f"  {mark(state.get('enabled'))} enabled" + (", hello sent" if state.get("hello") else "")]
        if not state.get("applied"):
            nxt = f"show `kit.py plan {a}`, and after a yes run `kit.py apply {a}`"
        elif fac.get("running"):
            nxt = (f"the bot factory has been running since {fac.get('since')}: the button was sent and Ymir's "
                   "own session is away. Wait for it, then run `status` again")
        elif not bot:
            nxt = (f"the last factory run failed: {fac['error']}. After a yes, `python ymir.py factory {a} --to <id>`"
                   if fac.get("ok") is False else f"after a yes, `python ymir.py factory {a} --to <user id>`")
        elif not state.get("topic_id"):
            nxt = (f"ask them to create the topic «{spec['topic']}» in the household group and paste a message link from it; "
                   f"then `kit.py topic {a} <link>`")
        elif not state.get("enabled"):
            nxt = f"send `kit.py link {a}`; when they confirm the bot is in the group, `kit.py enable {a}` after a yes"
        else:
            nxt = "nothing: it is built"
        lines.append("Next: " + nxt + ".")
        return "\n".join(lines)


# ------------------------------------------------------------------ command line
def main(argv=None, kit=None, stdin=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Build a new agent: see the module docstring.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("draft", "plan", "apply", "topic", "link", "enable", "status"):
        p = sub.add_parser(name)
        p.add_argument("id")
        if name == "topic":
            p.add_argument("link", nargs="?", help="a message link copied in the topic they made")
    a = ap.parse_args(argv)
    try:
        k = kit or Kit()
        if a.cmd == "draft":
            raw = stdin if stdin is not None else sys.stdin.buffer.read()
            print(k.draft(a.id, raw))
        elif a.cmd == "topic":
            print(k.topic(a.id, a.link))
        else:
            print(getattr(k, a.cmd)(a.id))
    except (KitError, bf.FactoryError) as e:
        print(f"kit: {bf.scrub(e)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
