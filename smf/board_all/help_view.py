"""help_view.py - what the Help tab shows. Everything comes from files the Factory already keeps:

    GET /api/help        the features, every kind of content, the filming styles, and any videos
    GET /help/<guide>    one of the two guide pages in guides/, by exact name and no other file

Only what those files do not hold is in help_content.json beside this file: the big asks to start with, and one
made-up bakery video written six ways. Looking changes nothing, and nothing here asks another computer for anything.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re

from flask import Response, jsonify

from smf import bootstrap, status
from smf.onboarding_page import whats_next
from smf.scripts import menu
from smf.studio.review.store import Refusal

HERE = os.path.dirname(os.path.abspath(__file__))
CONTENT = os.path.join(HERE, "help_content.json")
STOPS = os.path.join(HERE, "tour_stops.json")
GUIDES = ("start-here.html", "playbook.html")
# A guide keeps its own inline styles, runs only the scripts it is served with, and can reach nothing but the font.
GUIDE_POLICY = ("default-src 'none'; style-src 'unsafe-inline'; font-src 'self'; script-src %s; base-uri 'none'; "
                "form-action 'none'; frame-ancestors 'none'")
OUTSIDE_LINK = re.compile(r"<link\b[^>]*\bhttps?://[^>]*>\s*", re.I)
SCRIPT = re.compile(r"<script>(.*?)</script>", re.S)
# The app's font, and the app's light or dark, in place of the guide's web font and the computer's own setting.
# It goes in first, because the guides never close their head; html:root outranks the guide's own :root below it.
IN_APP = """
<style>
@font-face{font-family:"Instrument Sans";src:url(../mc/instrument-sans.woff2) format("woff2");font-weight:400 700;font-display:swap}
html:root{--sans:"Instrument Sans",-apple-system,"Helvetica Neue",Arial,sans-serif;--display:var(--sans);--body:var(--sans)}
</style>
<script>var look="light";try{if(localStorage.getItem("mc-theme")==="dark")look="dark"}catch(e){}document.documentElement.dataset.theme=look</script>
"""
BAR = '<header class="bar">'                               # where both guides start
BACK = '<p style="margin:0;padding:10px 20px"><a href="../#help">Back to Mission Control</a></p>\n'


def guide(name):
    """(the page, its content policy) for one guide."""
    with open(os.path.join(bootstrap.ROOT, "guides", name), "r", encoding="utf-8") as f:
        page = OUTSIDE_LINK.sub("", f.read()).replace("<head>", "<head>" + IN_APP, 1).replace(BAR, BACK + BAR, 1)
    allowed = " ".join("'sha256-%s'" % base64.b64encode(hashlib.sha256(s.encode("utf-8")).digest()).decode("ascii")
                       for s in SCRIPT.findall(page))
    return page, GUIDE_POLICY % allowed


def _stops():
    """The tour's stops, or none: that file may be missing or half edited, and Help still opens."""
    try:
        with open(STOPS, "r", encoding="utf-8") as f:
            stops = json.load(f)
    except (OSError, ValueError):
        return []
    return [s for s in stops if isinstance(s, dict)] if isinstance(stops, list) else []


def _not_ready(state):
    return "" if state == "ready" else whats_next.STATE_WORDS.get(state, state)


def everything():
    ready = whats_next.readiness()
    table, cat = status.load_features(), whats_next.catalogue()
    by_id = {i["id"]: i for i in cat["items"]}
    with open(menu.TYPES_FILE, "r", encoding="utf-8") as f:
        types = json.load(f)
    with open(CONTENT, "r", encoding="utf-8") as f:
        ours = json.load(f)
    stops = _stops()
    return {
        "starters": ours["starters"],
        "features": [{"name": s["name"], "items": [{"name": f["name"], "not_ready": _not_ready(ready[f["id"]][0])}
                                                   for f in table["features"] if f["section"] == s["id"] and f.get("built")]}
                     for s in table["sections"]],
        "kinds": [{"name": name, "hint": hint, "items": [
            dict({k: by_id[i][k] for k in ("id", "label", "when", "needs", "gives", "note", "prompt")},
                 not_ready=_not_ready(whats_next.option_state(by_id[i], ready))) for i in ids]}
            for name, ids, hint in cat["kinds"]],
        "styles": types["styles"], "shapes": types["shapes"], "jobs": types["jobs"], "sample": ours["sample"],
        "stops": len(stops),
        "videos": [{"title": str(s.get("title") or ""), "url": s["video"]} for s in stops
                   if str(s.get("video") or "").startswith("https://")],
    }


def add_routes(app):
    @app.get("/api/help")
    def help_data():
        return jsonify(everything())

    @app.get("/help/<name>")
    def help_guide(name):
        if name not in GUIDES:
            raise Refusal("There is nothing at that address.", 404)
        page, policy = guide(name)
        return Response(page, mimetype="text/html", headers={"Content-Security-Policy": policy})
