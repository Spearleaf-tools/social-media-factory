"""app.py - the small client for the automation server inside Instagram's Edits app for Mac.

The app speaks a published standard (JSON-RPC, the Model Context Protocol), but Instagram does not
document which controls it offers, and they can change without notice. So nothing here is taken on trust:
the controls the add-on needs are looked for before anything is touched, and an answer in another shape
stops the work with a plain message.

THIS COMPUTER ONLY. The key opens the person's whole video app, so it is sent nowhere else: the address must be
127.0.0.1 or localhost, no proxy is used, and a redirect is refused. Neither value is ever shown.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from smf import keys, verify_keys
from smf.posting.provider import ProviderError, Transport
from smf.video.common import VideoError

ADDRESS, KEY = "INSTAGRAM_EDITS_ADDRESS", "INSTAGRAM_EDITS_KEY"
TRIED_WITH = "2026.10.19-1"            # the version of the controls this was worked out on
PROTOCOL = "2025-06-18"
APP_PLACES = ("/Applications/Edits.app", "~/Applications/Edits.app")
OPEN_WAIT = 20                         # seconds given to the app to start answering after it is opened
JOB_WAIT = 20 * 60

# With no project open the app may offer only the first group, so the second is looked for once one is.
HOME_TOOLS = frozenset("appState newProject openProject projects".split())
EDITOR_TOOLS = HOME_TOOLS | frozenset(
    "title setTitle saveProject closeProject deleteProject addMedia clips transcribeClip jobStatus quietPoint splitAt "
    "selectById delete setSound generateCaptions setCaptionStyle captions editCaption deleteCaptions addText "
    "applyTextPreset setTextPosition setEmphasis setTextStyle export exportStatus".split())

OTHER_WAY = ("The same video can be finished without this app: use the make-clips workflow (fine cut with wrong takes "
             "out, captions, versions).")
TURN_ON = ("In Edits, open Settings, then Automation, and turn on the automation server. The address and the access "
           "token are in the line it offers to copy for an AI app.")


class ReelsError(VideoError):
    """Something the person can act on, in plain words."""


def local_address(value):
    """`value` when it is an address on this computer. Anything else is refused, without repeating it."""
    value = (value or "").strip()
    try:
        parts = urllib.parse.urlsplit(value)
        ok = (parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost") and parts.port
              and parts.username is None and parts.password is None and not re.search(r"[\s\\]", value))
    except ValueError:
        ok = False
    if not ok:
        raise ReelsError("The Edits address in your keys file is not an address on this computer, so nothing was sent. It "
                         "has to start with http://127.0.0.1: or http://localhost: followed by a number. " + TURN_ON)
    return value


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args):
        return None


def _transport():
    # The computer's proxy settings are ignored on purpose: the key must not pass through another machine.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)
    return Transport(allow_writes=True, opener=opener.open)


def _changed(what):
    return ReelsError("The Edits app answered differently from what this add-on knows (%s), so it stopped. Instagram can "
                      "change this part of the app without notice. %s" % (what, OTHER_WAY))


class App(object):
    def __init__(self):
        keys.load()
        missing = [k for k in (ADDRESS, KEY) if not keys.has(k)]
        if missing:
            raise ReelsError("The Edits app is not connected yet: your keys file has nothing after %s. %s"
                             % (" and ".join(missing), TURN_ON))
        self.address = local_address(os.environ[ADDRESS])
        self.secret = re.sub(r"(?i)^bearer\s+", "", os.environ[KEY].strip())
        broken = keys.damaged(self.secret, KEY)
        if broken:
            raise ReelsError(broken)
        self.transport = _transport()
        self.session = None
        self.version = ""

    def scrub(self, text):
        text = keys.redact(text)                       # the whole saved value first, then the token inside it
        return text.replace(self.secret, "[key hidden]") if len(self.secret) >= 6 else text

    # ------------------------------------------------------------------------- the wire
    def _post(self, method, params=None, number=None, timeout=60):
        body = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            body["params"] = params
        if number is not None:
            body["id"] = number
        headers = {"Authorization": "Bearer " + self.secret, "Accept": "application/json, text/event-stream"}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        _status, got, raw = self.transport.request("POST", self.address, headers, body, timeout=timeout)
        self.session = {k.lower(): v for k, v in got.items()}.get("mcp-session-id") or self.session
        if number is None:
            return None
        text = raw.decode("utf-8", "replace")
        found = [ln[5:] for ln in text.splitlines() if ln.startswith("data:")] or [text]
        for piece in found:                            # an event stream may carry notes before the answer
            try:
                answer = json.loads(piece)
            except ValueError:
                continue
            if isinstance(answer, dict) and answer.get("id") == number:
                if "error" in answer:
                    said = answer["error"].get("message") if isinstance(answer["error"], dict) else answer["error"]
                    raise ReelsError("The Edits app refused a step (%s)." % self.scrub(str(said))[:300])
                if isinstance(answer.get("result"), dict):
                    return answer["result"]
        raise _changed("no readable answer to '%s'" % method)

    def _hello(self):
        got = self._post("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                        "clientInfo": {"name": "social-media-factory", "version": "1"}}, 0, timeout=15)
        about = got.get("serverInfo")
        if not isinstance(about, dict) or not got.get("protocolVersion"):
            raise _changed("it did not say what it is")
        self.version = str(about.get("version") or "")
        self._post("notifications/initialized", timeout=15)

    def connect(self, say=lambda _t: None):
        """Say hello; when nobody answers, open the app and try once more."""
        try:
            try:
                self._hello()
            except ProviderError as e:
                if e.kind != "network":
                    raise
                place = installed()
                if not place:
                    raise ReelsError("Instagram's Edits app is not on this Mac (looked in Applications). It is free: "
                                     "https://edits.instagram.com/desktop/. " + OTHER_WAY)
                say("Edits is not answering. Opening it...")
                self._open_and_wait(place)
        except ProviderError as e:
            if e.kind == "unauthorized":
                reason = "The Edits app refused the key. Copy the access token again into your keys file. " + TURN_ON
                verify_keys.record([ADDRESS, KEY], False, reason)
                raise ReelsError(reason)
            if e.kind == "network":
                raise ReelsError("Edits was opened, but its automation server is not answering at the address in your keys "
                                 "file. Either the switch is off, or the address has changed. " + TURN_ON)
            if e.kind == "not-configured":
                raise ReelsError(str(e))
            raise _changed(self.scrub(str(e))[:200])
        if any(verify_keys.key_state(k) != "verified" for k in (ADDRESS, KEY)):
            verify_keys.record([ADDRESS, KEY], True)
        return self

    def _open_and_wait(self, place):
        subprocess.run(["open", "-g", "-a", place], capture_output=True)
        deadline = time.time() + OPEN_WAIT
        while True:
            time.sleep(1)
            try:
                return self._hello()
            except ProviderError as e:
                if e.kind != "network" or time.time() >= deadline:
                    raise

    # ------------------------------------------------------------------------- the controls
    def tools(self):
        names, cursor = set(), None
        while True:
            got = self._post("tools/list", {"cursor": cursor} if cursor else {}, 1)
            rows = got.get("tools")
            if not isinstance(rows, list):
                raise _changed("it did not list its controls")
            names |= {t.get("name") for t in rows if isinstance(t, dict)}
            cursor = got.get("nextCursor")
            if not cursor:
                return names

    def require(self, wanted):
        gone = sorted(wanted - self.tools())
        if gone:
            raise _changed("it no longer offers: %s" % ", ".join(gone))

    def call(self, tool, timeout=600, **args):
        """One control. Returns what it answered; a refusal is always raised, never passed over."""
        try:
            got = self._post("tools/call", {"name": tool, "arguments": args}, 2, timeout)
        except ProviderError as e:
            raise ReelsError("The Edits app stopped answering during '%s' (%s). Check the app is still open, then run the "
                             "same step again." % (tool, self.scrub(str(e))[:200]))
        raw = "\n".join(str(c.get("text", "")) for c in got.get("content") or []
                        if isinstance(c, dict) and c.get("type") == "text")
        try:
            out = json.loads(raw)
        except ValueError:
            out = raw
        if got.get("isError") or (isinstance(out, dict) and out.get("ok") is False):
            raise ReelsError("The Edits app could not do '%s': %s" % (tool, self.scrub(raw)[:300]))
        return out

    def ask(self, tool, field, **args):
        """One control whose answer must hold `field`."""
        got = self.call(tool, **args)
        if not isinstance(got, dict) or got.get(field) is None:
            raise _changed("'%s' came back without '%s'" % (tool, field))
        return got[field]

    def finish_job(self, got, beat=lambda: None):
        """Long work hands back a job number; ask until it is done."""
        job, deadline = got.get("jobId") if isinstance(got, dict) else None, time.time() + JOB_WAIT
        while isinstance(got, dict) and got.get("status") == "running":
            if not job:
                raise _changed("a running job has no number")
            if time.time() > deadline:
                raise ReelsError("The Edits app has been working for 20 minutes without finishing. Look at the app, then "
                                 "run the same step again.")
            time.sleep(0.2)
            beat()
            got = self.call("jobStatus", id=job)
        return got


def installed():
    return next((p for p in (os.path.expanduser(p) for p in APP_PLACES) if os.path.isdir(p)), None)


def on_a_mac():
    return sys.platform == "darwin"


def movies():
    """The one folder the app may read and write."""
    return Path.home() / "Movies" / "Social Media Factory"
