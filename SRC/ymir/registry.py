# -*- coding: utf-8 -*-
"""
The list of what Ymir runs: ymir.services.json, read and checked.

Each entry is one service (an agent, a watch, the dashboard). Its argv, cwd
and env may name a few places by placeholder, so the file says the same thing
on every machine:

    {python}        the Python running Ymir
    {repo}          the repo's folder
    {home}          the user's folder
    {claude}        Claude Code's claude.exe   (ymir.config.json "claude")
    {bash}          Git Bash                   (ymir.config.json "bash")
    {telegram_dir}  Erwin's bot folder         (ymir.config.json "telegram_dir")
    {channels}      the folder that holds the bot folders, where a new agent's own
                    bot lives, e.g. {channels}/ymir-admin (ymir.config.json "channels")

The last four have defaults below and can be set per machine in
ymir.config.json, beside data_root. claude.exe is named directly, never
claude.cmd: cmd swallows Ctrl+C with "Terminate batch job?".

Pure apart from reading the two files: nothing is started here.
"""

import json
import os
import re
import sys
from dataclasses import dataclass, field

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REGISTRY = os.path.join(REPO, "ymir.services.json")
CONFIG = os.path.join(REPO, "ymir.config.json")

HOME = os.path.expanduser("~")
DEFAULTS = {
    "claude": os.path.join(os.environ.get("APPDATA", os.path.join(HOME, "AppData", "Roaming")),
                           "npm", "node_modules", "@anthropic-ai", "claude-code", "bin", "claude.exe"),
    "bash": r"C:\Program Files\Git\bin\bash.exe",
    # Becomes channels\ymir at the cutover (CUTOVER.md step 9), in ymir.config.json.
    "telegram_dir": os.path.join(HOME, ".claude", "channels", "planifesto"),
    # Where the bot folders live. {telegram_dir} stays Erwin's; a new bot is {channels}/<name>.
    "channels": os.path.join(HOME, ".claude", "channels"),
}

DEFAULT_CONTROL_PORT = 9193
DEFAULT_GRACE_S = 6
DEFAULT_MAX_RESTARTS = 6

ID = re.compile(r"^[a-z][a-z0-9-]*$")
PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
SERVICE_KEYS = {"id", "name", "enabled", "argv", "cwd", "env", "port", "conflicts", "stop_grace_s",
                "max_restarts_per_hour", "ctrl_c_twice", "note"}


class RegistryError(ValueError):
    pass


@dataclass(frozen=True)
class Conflict:
    """Another process that must not run beside this service. `pattern` is
    matched against "<exe name> <command line>"; with `orphan`, only a match
    whose parent has died counts (a Telegram poller left behind). With `bot`
    (that bot's folder), an orphan counts only when it is that bot's poller
    (winproc.find_conflicts), so one bot's leftover never blocks another's."""
    pattern: re.Pattern
    orphan: bool = False
    bot: str = None

    def matches(self, name, cmdline):
        return bool(self.pattern.search(f"{name} {cmdline}".strip()))


@dataclass(frozen=True)
class Service:
    id: str
    name: str
    enabled: bool
    argv: tuple
    cwd: str
    env: dict = field(default_factory=dict)          # only what changes; full_env() adds the rest
    port: int = None
    conflicts: tuple = ()
    stop_grace_s: float = DEFAULT_GRACE_S
    max_restarts_per_hour: int = DEFAULT_MAX_RESTARTS
    ctrl_c_twice: bool = False       # claude.exe asks for a second Ctrl+C before it exits
    note: str = ""

    def full_env(self, base=None):
        """The whole environment, never the bare delta: a child given only
        its delta loses PATH, APPDATA and the rest (MTM's runner, same rule)."""
        env = dict(os.environ if base is None else base)
        env.update(self.env)
        return env


@dataclass(frozen=True)
class Registry:
    control_port: int
    services: tuple
    path: str

    def get(self, sid):
        return next((s for s in self.services if s.id == sid), None)

    def enabled(self):
        return [s for s in self.services if s.enabled]

    def bot_folders(self):
        return bot_folders(self.services)


def bot_folders(services):
    """Every bot folder the services name: the TELEGRAM_STATE_DIR of one, and
    the `bot` of a conflict."""
    out = {s.env["TELEGRAM_STATE_DIR"] for s in services if s.env.get("TELEGRAM_STATE_DIR")}
    out.update(c.bot for s in services for c in s.conflicts if c.bot)
    return sorted(out)


def places(config=None, python=None):
    """{placeholder: value} for this machine."""
    cfg = config or {}
    out = {"python": python or sys.executable, "repo": REPO, "home": HOME}
    for k, v in DEFAULTS.items():
        out[k] = os.path.expanduser(os.path.expandvars(cfg.get(k) or v))
    return out


def fill(text, values, where):
    def one(m):
        if m.group(1) not in values:
            raise RegistryError(f"{where}: unknown placeholder {{{m.group(1)}}}")
        return values[m.group(1)]
    return PLACEHOLDER.sub(one, text)


def _conflict(raw, where, values):
    if isinstance(raw, str):
        raw = {"match": raw}
    if (not isinstance(raw, dict) or not isinstance(raw.get("match"), str) or set(raw) - {"match", "orphan", "bot"}
            or not isinstance(raw.get("bot", ""), str)):
        raise RegistryError(f"{where}: a conflict is a pattern, or "
                            f"{{\"match\": ..., \"orphan\": true, \"bot\": \"<bot folder>\"}}")
    try:
        bot = fill(raw["bot"], values, where) if raw.get("bot") else None
        return Conflict(re.compile(raw["match"], re.IGNORECASE), bool(raw.get("orphan")), bot)
    except re.error as e:
        raise RegistryError(f"{where}: bad pattern {raw['match']!r}: {e}") from None


def parse(data, values, path="ymir.services.json"):
    """A Registry from the file's JSON. Every mistake is reported with the
    entry it is in, and nothing half-read is returned."""
    if not isinstance(data, dict) or not isinstance(data.get("services"), list):
        raise RegistryError(f"{path}: needs a \"services\" list")
    port = data.get("control_port", DEFAULT_CONTROL_PORT)
    if not isinstance(port, int) or not 1024 <= port <= 65535:
        raise RegistryError(f"{path}: control_port must be a port number")
    services, seen = [], set()
    for i, raw in enumerate(data["services"]):
        where = f"{path}, service {i + 1}"
        if not isinstance(raw, dict):
            raise RegistryError(f"{where}: not an object")
        sid = raw.get("id")
        if not isinstance(sid, str) or not ID.match(sid):
            raise RegistryError(f"{where}: id must be lowercase letters, digits and dashes")
        where = f"{path}, {sid}"
        if sid in seen:
            raise RegistryError(f"{where}: two services share this id")
        seen.add(sid)
        unknown = set(raw) - SERVICE_KEYS
        if unknown:
            raise RegistryError(f"{where}: unknown field(s) {sorted(unknown)}")
        enabled = raw.get("enabled", True)
        argv = raw.get("argv") or []
        if not isinstance(argv, list) or not all(isinstance(a, str) for a in argv):
            raise RegistryError(f"{where}: argv must be a list of strings")
        if enabled and not argv:
            raise RegistryError(f"{where}: enabled, but argv is empty")
        env = raw.get("env") or {}
        if not isinstance(env, dict) or not all(isinstance(v, str) for v in env.values()):
            raise RegistryError(f"{where}: env must map names to strings")
        sport = raw.get("port")
        if sport is not None and (not isinstance(sport, int) or not 1 <= sport <= 65535):
            raise RegistryError(f"{where}: port must be a port number")
        if sport is not None and sport == port:
            raise RegistryError(f"{where}: port {sport} is Ymir's own control port")
        grace = raw.get("stop_grace_s", DEFAULT_GRACE_S)
        cap = raw.get("max_restarts_per_hour", DEFAULT_MAX_RESTARTS)
        if not isinstance(grace, (int, float)) or grace <= 0 or not isinstance(cap, int) or cap < 0:
            raise RegistryError(f"{where}: stop_grace_s must be > 0 and max_restarts_per_hour >= 0")
        services.append(Service(
            id=sid, name=raw.get("name") or sid, enabled=bool(enabled),
            argv=tuple(fill(a, values, where) for a in argv),
            cwd=fill(raw.get("cwd", "{repo}"), values, where),
            env={k: fill(v, values, where) for k, v in env.items()},
            port=sport,
            conflicts=tuple(_conflict(c, where, values) for c in raw.get("conflicts") or []),
            stop_grace_s=float(grace), max_restarts_per_hour=cap, ctrl_c_twice=bool(raw.get("ctrl_c_twice")),
            note=raw.get("note") or ""))
    ports = [s.port for s in services if s.port]
    if len(ports) != len(set(ports)):
        raise RegistryError(f"{path}: two services share a port")
    return Registry(control_port=port, services=tuple(services), path=path)


def read_config(path=CONFIG):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load(path=REGISTRY, config_path=CONFIG, python=None):
    with open(path, encoding="utf-8") as fh:
        try:
            data = json.load(fh)
        except ValueError as e:
            raise RegistryError(f"{path}: not valid JSON: {e}") from None
    return parse(data, places(read_config(config_path), python), path)
