"""help_view.py - what the Help tab shows. Everything comes from files the Factory already keeps:

    GET /api/help        every skill, every kind of content, the filming styles, and any videos
    GET /help/<guide>    one of the two guide pages in guides/, by exact name and no other file

Only what those files do not hold is in help_content.json beside this file: the big asks to start with, the questions
Help answers, and one made-up bakery video written once for each content style. Looking changes nothing, and nothing here asks another computer for anything.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re

from flask import Response, jsonify

from smf import bootstrap, guide as G, status
from smf.board_all import path as PA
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
BACK = '<p style="margin:0;padding:10px 20px"><a href="../#help">Back to the Social Media Factory</a></p>\n'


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


NEW = {"id": "new", "name": "Just added", "about": "New skills land here by themselves. Your AI can move one to its step in the process."}
SPELLED = {"dm": "DM", "x": "X", "youtube": "YouTube", "whats": "what's"}


def _about(folder):
    """(what it does, the phrases that start it, its step) from the top of a skill's own file; empty where it says nothing."""
    try:
        with open(os.path.join(G.SKILLS, folder, "SKILL.md"), "r", encoding="utf-8") as f:
            head = f.read().split("\n---", 1)[0]
    except (OSError, UnicodeError):
        return "", [], ""
    found = re.search(r"^description:[ \t]*(?:[>|][+-]?[ \t]*$)?(.*(?:\n[ \t]+.*)*)", head, re.M)
    text = " ".join(found[1].split()) if found else ""
    if text[:1] in "\"'" and text[-1:] == text[:1]:
        text = text[1:-1].replace('\\"', '"')
    step = re.search(r"^\s*step:\s*([\w-]+)", head, re.M)
    what = re.split(r"\s+Use (?:this |it )?(?:skill )?(?:when|for|at|to)\b", text)[0]
    return what[:400], re.findall(r'"([^"]{3,60})"', text)[:4], step[1] if step else ""


def skills(ready):
    """Every skill in the folder, under the step of the process it belongs to. The folder is read each time, so a skill
    added a minute ago has its card. Its step comes from its row in features.json, or a `step:` line in its own file."""
    table = status.load_features()
    groups = {s["id"]: dict({k: s[k] for k in ("id", "name", "about")}, skills=[]) for s in [NEW] + table["sections"]}
    names = [n for n in sorted(os.listdir(G.SKILLS)) if os.path.isfile(os.path.join(G.SKILLS, n, "SKILL.md"))]
    order = {f["skill"]: n for n, f in reversed(list(enumerate(table["features"])))}
    for name in sorted(names, key=lambda n: order.get(n, len(order) + 99)):
        rows = [f for f in table["features"] if f["skill"] == name and f.get("built")]
        what, phrases, step = _about(name)
        step = rows[0].get("step") or rows[0]["section"] if rows else step
        title = " ".join(SPELLED.get(w, w) for w in name.replace("_", "-").split("-"))
        groups.get(step, groups["new"])["skills"].append({
            "id": name, "name": title[:1].upper() + title[1:], "what": what, "extra": any(f["section"] == "addons" for f in rows),
            "gives": [{"name": f["name"], "output": f["output"], "needs": G._needs_line(f), "not_ready": _not_ready(ready[f["id"]][0])} for f in rows],
            "phrases": [f["say"][0] for f in rows if f.get("say")][:4] if len(rows) > 1 else (rows[0].get("say") or phrases)[:4] if rows else phrases,
            "say": PA.ASKS["use_skill_here" if step == "setup" else "use_skill"].replace("[skill]", name)})
    return [g for g in groups.values() if g["skills"]]


def everything():
    ready = whats_next.readiness()
    cat = whats_next.catalogue()
    by_id = {i["id"]: i for i in cat["items"]}
    with open(menu.TYPES_FILE, "r", encoding="utf-8") as f:
        types = json.load(f)
    with open(CONTENT, "r", encoding="utf-8") as f:
        ours = json.load(f)
    stops = _stops()
    return {
        "starters": [dict(s, say=PA.ASKS[s["ask"]]) for s in ours["starters"]],
        "answers": [dict(a, say=a.get("say") or PA.ASKS[a["ask"]]) for a in ours["answers"]], **{k: ours[k] for k in ("looks", "blend", "mixes", "ideas")},
        "skills": skills(ready),
        "kinds": [{"name": name, "hint": hint, "items": [
            dict({k: by_id[i][k] for k in ("id", "label", "when", "needs", "gives", "note", "prompt")},
                 not_ready=_not_ready(whats_next.option_state(by_id[i], ready))) for i in ids]}
            for name, ids, hint in cat["kinds"]],
        "styles": types["styles"], "shapes": types["shapes"], "jobs": types["jobs"],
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
