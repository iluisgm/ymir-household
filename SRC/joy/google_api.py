#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Joy's connection to Google: her Gmail, and the calendars Beto and
Ana share with her. Standard library only, so no third-party code ever
touches her credentials: OAuth 2.0 for installed apps (a loopback redirect
with PKCE), token refresh, and JSON over HTTPS.

    python3 SRC/joy/google_api.py login    # once per machine, done by Beto or Ana
    python3 SRC/joy/google_api.py login --no-browser   # print the address instead, to
                                                             # paste into the browser signed in as her
    python3 SRC/joy/google_api.py status   # signed in? as whom? with which access?
    python3 SRC/joy/google_api.py login --assistant     # the second token (see below)
    python3 SRC/joy/google_api.py status --assistant

How to set it up, and why each choice, is in JOY/GOOGLE_SETUP.md.

The secrets live on each machine, never in the repo or OneDrive, in
~/.claude/channels/secretary/google/ ($SECRETARY_GOOGLE_DIR overrides it):

    client_secret.json   the Desktop client downloaded from Google Cloud
    reader-token.json    written by `login`
    assistant-token.json written by `login --assistant`

The reader token is read-only (gmail.readonly and calendar.readonly), so it
cannot send, change or delete anything; Google refuses it. Sending will get a
token of its own, gmail.send only, behind a command that always asks Beto or
Ana first.

The assistant token is the one that may change things, and only these: move
mail to Gmail's Trash or mark it as spam (gmail.modify; Gmail's Trash empties
itself after 30 days, and no code here deletes mail for good), and add
events to the shared calendars (calendar.events). It also reads the
calendar list (calendar.readonly) to learn where she may write. It is kept
apart from the reader so that the always-on charge watch keeps read-only
access: each process holds the least it needs. call() refuses any request
but GET with the reader token.
"""

import base64
import hashlib
import http.server
import json
import os
import secrets
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

# The repo root, last on the path, for ymir_paths (the household settings).
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import ymir_paths  # noqa: E402

ACCOUNT = ymir_paths.household()["google_account"].lower()  # ymir.config.json, "household"
READER = "reader"
ASSISTANT = "assistant"
SCOPES = {READER: ["https://www.googleapis.com/auth/gmail.readonly",
                   "https://www.googleapis.com/auth/calendar.readonly"],
          ASSISTANT: ["https://www.googleapis.com/auth/gmail.modify",
                      "https://www.googleapis.com/auth/calendar.events",
                      "https://www.googleapis.com/auth/calendar.readonly"]}
AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
CALENDAR = "https://www.googleapis.com/calendar/v3"
LOGIN_WAIT = 300

# The pages the browser shows at the end of the sign-in; they are UI, so Spanish.
DONE_PAGE = ("<!doctype html><meta charset='utf-8'><title>Listo</title>"
             "<p style='font:18px sans-serif;margin:3em'>Listo: Joy ya tiene acceso a su cuenta. "
             "Puedes cerrar esta pestaña.</p>")
FAILED_PAGE = ("<!doctype html><meta charset='utf-8'><title>No funcionó</title>"
               "<p style='font:18px sans-serif;margin:3em'>No funcionó. Mira la terminal para saber por qué.</p>")


class GoogleError(RuntimeError):
    pass


def _http(method, url, headers=None, data=None, timeout=30):
    """(status, body): the one place that goes to the network."""
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except urllib.error.URLError as e:
        raise GoogleError(f"could not reach Google: {e.reason}")


HTTP = [_http]  # the tests replace it


# --------------------------------------------------------------------------
# Secrets on this machine
# --------------------------------------------------------------------------

def secrets_dir():
    return os.path.expanduser(os.environ.get("SECRETARY_GOOGLE_DIR")
                              or os.path.join("~", ".claude", "channels", "secretary", "google"))


def token_path(name):
    return os.path.join(secrets_dir(), f"{name}-token.json")


def client():
    path = os.path.join(secrets_dir(), "client_secret.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        raise GoogleError(f"no client_secret.json in {secrets_dir()}; see JOY/GOOGLE_SETUP.md, step 5")
    except ValueError:
        raise GoogleError(f"{path} is not valid JSON; download it again (JOY/GOOGLE_SETUP.md, step 5)")
    if "installed" not in data:
        raise GoogleError("client_secret.json is not a Desktop app client (JOY/GOOGLE_SETUP.md, step 5)")
    return data["installed"]


def _save_private(path, data):
    """Written beside its final name and renamed into place, readable by this
    user only."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".partial-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1)
        if os.name != "nt":
            os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def login_command(name):
    """The command that signs this token in, for the messages."""
    return "python3 SRC/joy/google_api.py login" + (" --assistant" if name == ASSISTANT else "")


def load_token(name=READER):
    try:
        with open(token_path(name), encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        raise GoogleError(f"not signed in on this machine; run: {login_command(name)}")


# --------------------------------------------------------------------------
# Signing in
# --------------------------------------------------------------------------

def _b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def pkce():
    """(verifier, challenge): the proof that the answer comes back to the
    program that asked (RFC 7636, S256)."""
    verifier = _b64url(secrets.token_bytes(48))
    return verifier, _b64url(hashlib.sha256(verifier.encode("ascii")).digest())


def auth_url(client_id, redirect_uri, scopes, challenge, state):
    return AUTH_URI + "?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code",
        "scope": " ".join(scopes), "code_challenge": challenge, "code_challenge_method": "S256",
        "access_type": "offline", "prompt": "consent", "state": state, "login_hint": ACCOUNT})


def is_redirect(path):
    """Whether a request to the loopback server is Google's answer, not the
    browser asking for something else, such as a favicon."""
    return urllib.parse.urlsplit(path).path in ("", "/")


def parse_redirect(path, state):
    """The authorization code in Google's answer."""
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)
    if q.get("state", [None])[0] != state:
        raise GoogleError("the answer does not belong to this sign-in (state mismatch); nothing was saved")
    if "error" in q:
        raise GoogleError(f"Google said: {q['error'][0]}")
    code = q.get("code", [None])[0]
    if not code:
        raise GoogleError("Google's answer carries no code")
    return code


def _post_form(url, fields):
    status, body = HTTP[0]("POST", url, {"Content-Type": "application/x-www-form-urlencoded"},
                           urllib.parse.urlencode(fields).encode("ascii"))
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        data = {}
    if status != 200:
        raise GoogleError(f"{data.get('error', status)}: {data.get('error_description', '')}".rstrip(": "))
    return data


def finish_login(c, code, verifier, redirect, name=READER):
    """Trade the code for tokens, and save them only if they belong to the
    Joy's account: a personal account signed in by mistake would have
    her read the wrong mailbox."""
    t = _post_form(c.get("token_uri", TOKEN_URI), {
        "client_id": c["client_id"], "client_secret": c.get("client_secret", ""), "code": code,
        "code_verifier": verifier, "grant_type": "authorization_code", "redirect_uri": redirect})
    if "refresh_token" not in t:
        raise GoogleError("Google gave no refresh token; sign in again")
    status, body = HTTP[0]("GET", f"{GMAIL}/profile", {"Authorization": f"Bearer {t['access_token']}"})
    if status != 200:
        raise GoogleError(f"could not read the account's profile ({status}); nothing was saved")
    email = json.loads(body).get("emailAddress", "")
    if email.lower() != ACCOUNT:
        raise GoogleError(f"that was {email}, not Joy's {ACCOUNT}; nothing was saved. "
                          "Sign in again and choose her account.")
    token = {"account": email, "scope": t.get("scope", ""), "refresh_token": t["refresh_token"],
             "access_token": t["access_token"], "expires_at": time.time() + t.get("expires_in", 3600)}
    _save_private(token_path(name), token)
    return token


def login(name=READER, open_browser=True):
    c = client()
    verifier, challenge = pkce()
    state = secrets.token_urlsafe(16)
    result = {}

    class Answer(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if not is_redirect(self.path):
                self.send_response(404)
                self.end_headers()
                return
            try:
                result["code"] = parse_redirect(self.path, state)
                page = DONE_PAGE
            except GoogleError as e:
                result["error"] = str(e)
                page = FAILED_PAGE
            body = page.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Answer)
    server.timeout = 5
    redirect = f"http://127.0.0.1:{server.server_port}"
    url = auth_url(c["client_id"], redirect, SCOPES[name], challenge, state)
    print(f"Sign in as {ACCOUNT} in the browser. If it does not open, paste this address into it:\n\n{url}\n")
    if open_browser:
        webbrowser.open(url)
    deadline = time.time() + LOGIN_WAIT
    try:
        while "code" not in result and "error" not in result and time.time() < deadline:
            server.handle_request()
    finally:
        server.server_close()
    if "error" in result:
        raise GoogleError(result["error"])
    if "code" not in result:
        raise GoogleError(f"no answer from the browser within {LOGIN_WAIT // 60} minutes; nothing was saved")
    return finish_login(c, result["code"], verifier, redirect, name)


# --------------------------------------------------------------------------
# Calling Google
# --------------------------------------------------------------------------

def access_token(name=READER):
    """A valid access token, refreshed when it is about to expire."""
    tok = load_token(name)
    if tok.get("expires_at", 0) - 60 > time.time():
        return tok["access_token"]
    c = client()
    try:
        t = _post_form(c.get("token_uri", TOKEN_URI), {
            "client_id": c["client_id"], "client_secret": c.get("client_secret", ""),
            "refresh_token": tok["refresh_token"], "grant_type": "refresh_token"})
    except GoogleError as e:
        if "invalid_grant" in str(e):
            raise GoogleError("her Google access was revoked or has expired (changing her password does it); "
                              f"sign in again: {login_command(name)}")
        raise
    tok.update(access_token=t["access_token"], expires_at=time.time() + t.get("expires_in", 3600))
    _save_private(token_path(name), tok)
    return tok["access_token"]


def call(url, params=None, name=READER, method="GET", body=None):
    """JSON from a Google API with her token. A token Google calls expired is
    refreshed once. Anything but a GET needs the assistant token: the reader
    never tries to write, even by mistake. `body` is a dict, sent as JSON."""
    method = method.upper()
    if method != "GET" and name != ASSISTANT:
        raise GoogleError(f"{method} needs the assistant token; the {name} token only reads")
    full = url + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
    data_out = json.dumps(body).encode("utf-8") if body is not None else (b"" if method != "GET" else None)
    for attempt in (1, 2):
        headers = {"Authorization": f"Bearer {access_token(name)}"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        status, resp = HTTP[0](method, full, headers, data_out)
        if status == 401 and attempt == 1:
            tok = load_token(name)
            tok["expires_at"] = 0
            _save_private(token_path(name), tok)
            continue
        try:
            data = json.loads(resp or b"{}")
        except ValueError:
            data = {}
        if status >= 400:
            message = data.get("error", {}).get("message") if isinstance(data.get("error"), dict) else None
            raise GoogleError(f"Google answered {status}: {message or resp[:200]!r}")
        return data


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        name = ASSISTANT if "--assistant" in sys.argv[2:] else READER
        if cmd == "login":
            token = login(name, open_browser="--no-browser" not in sys.argv[2:])
            print(f"SIGNED IN as {token['account']}. Access: {token['scope']}")
            print(f"Token saved in {secrets_dir()} (this machine only).")
        elif cmd == "status":
            token = load_token(name)
            profile = call(f"{GMAIL}/profile", name=name)
            print(f"signed in as {profile['emailAddress']}, {profile.get('messagesTotal', '?')} messages")
            print(f"access: {token.get('scope')}")
            print(f"secrets: {secrets_dir()}")
        else:
            print(__doc__)
            sys.exit(2)
    except GoogleError as e:
        print(f"STOP -- {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
