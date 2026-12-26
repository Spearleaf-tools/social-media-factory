"""settings.py - Mission Control's Settings: which outside services have a key, and whether each one works.

    GET  /api/settings             every service, in plain words, with the STATE of its key
    PUT  /api/settings/check       {}   ask each service whether its key works (uses the internet), then the same answer
    PUT  /api/settings/open-file   {}   open the keys file in this person's own text editor
    GET, PUT /api/settings/install      is it installed on this computer, and install it (install.py)

NO KEY, OR ANY PART OF ONE, IS EVER IN AN ANSWER: a state, where it comes from, and fixed sentences. Nothing here
accepts a key either. The rule for who may ask is stricter than the rest of Mission Control (`only_this_page`).

READ ONLY: a request with the header X-Factory-Read-Only is refused by every address here that does something. The
page sends it while Settings is switched to read-only (settings.js, `MCSettings.readOnly(true)`), as in the tour.
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading

from flask import jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge

from smf import bootstrap, brands, keys, services, status, verify_keys
from smf.board_all import mission
from smf.board_all import path as PA
from smf.board_all.appicon import HOST
from smf.studio.review.store import Refusal

READ_ONLY = "X-Factory-Read-Only"
LONGEST = 4096                          # bytes in one request
SHAPE = "That did not arrive in the shape the Settings page sends. Nothing was changed."
CHECKED = [name for name, _keys, _check in verify_keys.SERVICES]        # the ones with a free check
FIND = "Find your key: "                # how services.json starts the step that says where the key is
ELSEWHERE = {
    "environment": "%s: set on this computer itself, outside your keys file. That one is used first, so a key in the file "
                   "is not used until the other one is taken away.",
    "doppler": "%s: comes from Doppler. A key in your keys file would be used before it."}
# One at a time: a check uses the loaded keys for as long as the services take, and reading them again swaps them.
_ONE_AT_A_TIME = threading.Lock()


# ----------------------------------------------------------------------------- who may ask, and in what shape
def only_this_page():
    """Exactly this Mission Control: its own address and port in Host, and in Origin. A browser always sends Origin
    with a change; it leaves it out only when this same page is reading."""
    here = "%s:%s" % (HOST, request.environ.get("SERVER_PORT"))
    origin = request.headers.get("Origin")
    if request.host != here or (origin != "http://" + here and not (origin is None and request.method in ("GET", "HEAD"))):
        raise Refusal("Settings only answers to the Social Media Factory's own page, at http://%s/. Open it there." % here, 403)


def sent():
    """The JSON object a change came with. PUT and JSON are each something a page elsewhere cannot send without the
    browser asking here first, and nothing here says yes to that."""
    only_this_page()
    if not request.is_json:
        raise Refusal(SHAPE, 415)
    if request.headers.get(READ_ONLY):
        raise Refusal("Settings is only for looking at right now, so nothing was changed.", 403)
    request.max_content_length = LONGEST
    try:
        raw = request.get_data(cache=False)
    except RequestEntityTooLarge:
        raise Refusal("That was too long to be from the Settings page. Nothing was changed.", 413)
    try:
        data = json.loads(raw)
    except ValueError:                  # the refusal is raised outside: this error holds everything that was sent
        data = None
    if not isinstance(data, dict):
        raise Refusal(SHAPE)
    return data


# ----------------------------------------------------------------------------- what the page shows
def _service(s, state, unreached):
    states = {k: verify_keys.key_state(k, state) for k in s["keys"]}
    # A result is about all of a service's keys together, so one that is new makes the whole service unchecked.
    now = next(x for x in ("missing", "unverified", "not_working", "verified") if x in states.values())
    notes = []
    absent = [keys.SPOKEN[k] for k in s["keys"] if states[k] == "missing"]
    if absent and len(absent) < len(s["keys"]):
        notes.append("One part is still missing: the %s." % " and the ".join(absent))
    elif now != "missing" and s["name"] in unreached:
        notes.append("Could not reach %s just now, so its key was not checked. Check the internet connection and try "
                     "again in a few minutes." % s["name"])
    elif now == "not_working":          # verify_keys saves fixed sentences only, never what a service answered
        notes += list(dict.fromkeys(verify_keys.checked(k, state)["reason"] for k in s["keys"] if states[k] == now))
    elif now == "unverified" and s.get("key_note"):
        notes.append(s["key_note"])
    for source, words in ELSEWHERE.items():
        there = [keys.SPOKEN[k] for k in s["keys"] if keys.source(k) == source]
        if there:
            notes.append(words % " and ".join(there))
    stale = services.is_stale(s)
    return {"id": s["id"], "name": s["name"], "for": s["for"], "state": now, "notes": notes,
            "cost": services.cost_line(s), "checked": "" if stale else services.checked_words(s), "prices": s["source"],
            "get": s["signup"], "find": next((x[len(FIND):] for x in s["steps"] if x.startswith(FIND)), ""),
            "lines": [{"name": k, "what": (s.get("key_words") or {}).get(k, "the key")} for k in s["keys"]],
            "say": ("Help me set up %s. First check my setup and tell me what this service would let me do, "
                    "what it costs and how the charges work. Wait for my yes before I sign up or pay. Take me "
                    "through it one step at a time, and wait until I'm done with each. I'll sign in on their "
                    "website myself and paste the key into my keys file, never in the chat. Then check what's "
                    "ready, tell me what still needs checking, and explain how I can remove access later.") % s["name"].split(" (")[0]}


def _own_brands():
    """The names of this person's brands: not the example, and not one this computer keeps off Mission Control."""
    hidden = mission._look().get("hidden")
    out = []
    for brand_id in brands.list_brands():
        if brand_id in status.EXAMPLE_BRANDS or (isinstance(hidden, list) and brand_id in hidden):
            continue
        try:
            out.append({"id": brand_id, "name": brands.load(brand_id, allow_invalid=True).name})
        except (brands.BrandError, OSError):
            out.append({"id": brand_id, "name": brand_id})
    return out


def view(unreached=()):
    """Everything Settings shows, read afresh: a key added to, replaced in or taken out of the file shows at once."""
    keys.load(force=True)
    state = bootstrap.load_state()
    return {"services": [_service(s, state, unreached) for s in services.load()["services"]], "problems": keys.problems(),
            "can_check": CHECKED, "brands": _own_brands(), "asks": {k: PA.ASKS[k] for k in ("setup", "add_brand")}}


def check():
    """Ask each service that has a free check. What was not reached is said, and never saved as a key that fails."""
    keys.load(force=True)
    unreached = [r["service"] for r in verify_keys.verify() if not r["checked"]]
    out = view(unreached)
    found = {"Working": [], "Not working": [], "Could not be reached": []}
    for s in out["services"]:
        if s["name"] in CHECKED and s["state"] != "missing":
            found["Could not be reached" if s["name"] in unreached else
                  "Working" if s["state"] == "verified" else "Not working"].append(s["name"])
    said = ["%s: %s." % (what, ", ".join(names)) for what, names in found.items() if names]
    out["said"] = " ".join(["Checked just now."] + said) if said else "There is no key here to check yet."
    return out


def open_in_editor(path):
    """Hand one file to the computer's own text editor. True when the computer took the request."""
    command = (["notepad.exe", path] if sys.platform == "win32" else
               ["open", "-t", path] if sys.platform == "darwin" else ["xdg-open", path])
    try:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


# ----------------------------------------------------------------------------- the addresses
def add_routes(app):
    @app.get("/api/settings")
    def settings_view():
        only_this_page()
        with _ONE_AT_A_TIME:
            return jsonify(view())

    @app.put("/api/settings/check")
    def settings_check():
        sent()
        with _ONE_AT_A_TIME:
            return jsonify(check())

    @app.put("/api/settings/open-file")
    def settings_open_file():
        """Always the one keys file: nothing in the request has a say in what is opened."""
        sent()
        bootstrap.ensure_keys_file()
        if not open_in_editor(keys.KEYS_FILE):
            raise Refusal("The keys file could not be opened from here. Say \"open my keys file\" to your AI.", 500)
        return jsonify({"said": "Your keys file is opening in your text editor. Paste the key, save the file, then come back "
                                "here and press Check my keys."})
