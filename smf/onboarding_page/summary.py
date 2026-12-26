"""summary.py - the one-page brand summary (spec 14.5), saved as brand-summary.html in the brand's folder.

It opens in any browser, prints to one or two pages, and loads nothing from anywhere. The saved file is for opening
from the folder: the app never sends it, it makes the page again from the brand each time (`served`). It is built
from the brand's own settings, its voice samples and the brand check, in this order:

    1 name and date set up      2 what you do and where    3 who you reach, what's in their way, their questions
    4 what you sell             5 who speaks               6 how you sound
    7 colours                   8 rules (private)          9 what you chose
   10 where you'll post, and what a win looks like        11 still open
   12 next steps and the accounts your choices need, with costs

Never in it: keys, passwords, account details, raw transcripts. Every value is escaped.
"""
from __future__ import annotations

import colorsys
import html
import os
import re
import time
from datetime import datetime

from smf import brands, checklist, status
from smf.board_all import door
from smf.onboarding_page import secrets_check, session as S
from smf.brands import replace_patiently
from smf.studio.export import NETWORK_NAMES

SAMPLES_TO_SHOW = 3
GOAL_NAMES = {"reach": "More people seeing it", "leads": "More inquiries", "authority": "Being the trusted name"}
# Every answer that can still be open, in the owner's words. The key is the answers file's.
OPEN_NAMES = {
    "name": "Your brand's name", "what_you_do": "What you do, and for whom", "audience": "Who you're trying to reach",
    "identities": "Who speaks in your posts", "voice_samples": "A few things you've written or said",
    "colours": "Your colours", "rules": "Any rules your posts must follow", "make": "What you want to make",
    "why_started": "Why you started", "voice": "How you sound, and what you always or never do",
    "positioning": "What you stand for", "teach": "What you teach: what customers get wrong, their mistakes and the steps",
    "ladder": "What you sell", "goal": "What a win looks like for you", "platforms": "Where you'll post",
    "capacity": "How much you can keep up each week", "show": "What you can show: real work, results or examples",
}
# A setting that still holds a placeholder, and the answer it waits for.
OPEN_SETTINGS = {"business.what_we_do": "what_you_do", "audience.": "audience", "voice.": "voice",
                 "positioning.": "positioning", "offers[": "ladder", "person.": "why_started"}


def colour_name(hex_colour):
    """A plain name a person would use: 'Cream', 'Dark brown', 'Orange'."""
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, light, sat = colorsys.rgb_to_hls(r, g, b)
    if light > 0.92:                                            # very pale: people say white or cream
        return "Cream" if r > b + 0.02 else "White"
    if sat < 0.12:
        return "Black" if light < 0.12 else "Dark grey" if light < 0.4 else "Grey" if light < 0.75 else "Light grey"
    deg = h * 360
    if 36 <= deg < 52 and 0.3 <= light < 0.6 and sat >= 0.4:
        return "Gold"
    hue = ("Red" if deg < 15 or deg >= 345 else "Orange" if deg < 40 else "Yellow" if deg < 65 else
           "Green" if deg < 165 else "Teal" if deg < 195 else "Blue" if deg < 255 else
           "Purple" if deg < 290 else "Pink")
    if hue == "Orange" and light < 0.3:
        hue = "Brown"
    return ("Dark " + hue.lower()) if light < 0.3 else ("Light " + hue.lower()) if light > 0.8 else hue


def _samples(brand):
    """The voice samples, with where they came from, read from Brand/voice-samples.md."""
    path = brands.own_file(brand.home, os.path.join("Brand", "voice-samples.md")) or ""
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            text = f.read()
    except OSError:
        return []
    out = []
    for m in re.finditer(r"^## Sample \d+ \(([^)]*)\)\n\n(.*?)(?=^## |\Z)", text, re.M | re.S):
        body = m.group(2).strip()
        if body and not secrets_check.looks_secret(body):
            out.append((body, m.group(1)))
    return out


def _still_open(d, placeholders):
    """The answers still to come, by name: skipped or unconfirmed ones the brand doesn't have from anywhere else, and
    settings that still hold a placeholder. Returns (names, True when a placeholder has no name here)."""
    said = lambda group, k: brands.answered((d.get(group) or {}).get(k))      # noqa: E731
    plat = d.get("intended_platforms") or {}
    given = {"name": d.get("name"), "what_you_do": said("business", "what_we_do"), "audience": said("audience", "who"),
             "ladder": d.get("offers"), "goal": d.get("goal"), "platforms": any((plat.get("by_speaker") or {}).values()) or plat.get("other"),
             "make": d.get("wants")}
    keys, unnamed = [k for k in placeholders if not given.get(k)], False
    for path, text in brands._strings_with_paths(d, ""):
        if brands.TODO.search(text) and path != "business.industry":      # optional, on the first screen: nothing to nag about
            key = next((k for start, k in OPEN_SETTINGS.items() if path.startswith(start)), None)
            keys.append(key)
            unnamed = unnamed or key is None
    return [name for k, name in OPEN_NAMES.items() if k in keys], unnamed


def build(brand, placeholders=(), when=None, ready=None):
    """Write brand-summary.html for `brand` (a Brand or an id), and the menu beside it. Returns its path."""
    from smf.onboarding_page import whats_next
    brand = brand if isinstance(brand, brands.Brand) else brands.load(brand)
    ready = whats_next.readiness() if ready is None else ready
    path = brand.path("brand-summary.html")
    made = page(brand, placeholders, when, ready)
    for to, text in ((path, made), (brand.path(whats_next.MENU_NAME), whats_next.menu_html(brand, ready))):
        with open(to + ".tmp", "w", encoding="utf-8") as f:
            f.write(text)
        replace_patiently(to + ".tmp", to)
    return path


def served(brand, saved):
    """The page the app sends where the brand's saved page `saved` is: made now, from the brand and the Factory's own
    templates. Nothing written in the saved file is used, so changing that file changes nothing anybody reads or copies."""
    from smf.onboarding_page import whats_next
    try:
        if os.path.basename(saved) == whats_next.MENU_NAME:
            return whats_next.menu_html(brand)
        left, day = [], datetime.fromtimestamp(os.path.getmtime(saved))
        try:                                            # what was skipped, and when, from the brand's own kept answers
            kept = S.read_json(S.brand_answers_path(brand))
            left = S.placeholders(kept, S.CORE_KEYS)
            day = datetime.fromisoformat(kept["kept_at"]).astimezone()      # kept in UTC, said in this computer's own time
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass                                        # a brand set up without them, or before they were kept
        return page(brand, left, day.strftime("%d %B %Y").lstrip("0"))
    except (ValueError, KeyError, TypeError, AttributeError):
        raise brands.BrandError("something in this brand's settings needs fixing. Say \"check my brand\" in the chat.")


def page(brand, placeholders=(), when=None, ready=None):
    """The summary as a page, with every value from the brand escaped. Writes nothing."""
    d = brand.data
    e = lambda s: html.escape(str(s or ""), quote=True)        # noqa: E731
    todo = lambda s: not s or bool(brands.TODO.search(str(s)))                  # noqa: E731
    open_note = '<span class="open">Still open</span>'
    when = when or time.strftime("%d %B %Y").lstrip("0")

    biz, aud, voice, comp = d.get("business", {}), d.get("audience", {}), d.get("voice", {}), d.get("compliance", {})
    colours = d.get("visual", {}).get("colors", {})
    parts = []

    parts.append('<header><p class="kicker">Brand summary</p><h1>%s</h1><p class="small">Set up %s</p></header>'
                 % (e(d.get("name")), e(when)))
    parts.append("<section><h2>What you do</h2><p>%s</p>%s</section>"
                 % (open_note if todo(biz.get("what_we_do")) else e(biz["what_we_do"]),
                    "" if todo(biz.get("location")) else "<p class='small'>Where: %s</p>" % e(biz["location"])))
    way = "".join("<li>%s</li>" % e(p) for p in aud.get("problems") or [] if not todo(p))
    qs = "".join("<li>%s</li>" % e(q) for q in aud.get("questions_they_ask", []))
    parts.append("<section><h2>Who you reach</h2><p>%s</p>%s%s</section>"
                 % (open_note if todo(aud.get("who")) else e(aud["who"]),
                    ("<p class='small'>What's in their way</p><ul>%s</ul>" % way) if way else "",
                    ("<p class='small'>The questions they ask</p><ul>%s</ul>" % qs) if qs else ""))
    sell = "".join("<li><b>%s</b>%s%s</li>" % (e(o["name"]), "" if todo(o.get("price")) else " · " + e(o["price"]),
                                               "" if todo(o.get("what")) else "<br>" + e(o["what"]))
                   for o in d.get("offers") or [] if isinstance(o, dict) and not todo(o.get("name")))
    parts.append("<section><h2>What you sell</h2>%s</section>"
                 % ("<ul>%s</ul>" % sell if sell else "<p>%s</p>" % (open_note if "ladder" in placeholders else "Nothing added yet.")))
    who = "".join("<li><b>%s</b>%s%s</li>" % (e(i.get("display_name")), (" · " + e(i["role"])) if i.get("role") else "",
                                              (" · " + e(i["handle"])) if i.get("handle") else "")
                  for i in d.get("identities", []))
    parts.append("<section><h2>Who speaks</h2><ul>%s</ul></section>" % who)
    given_samples = _samples(brand)
    samples = "".join('<blockquote>%s<footer>%s</footer></blockquote>' % (e(t).replace("\n", "<br>"), e(src))
                      for t, src in given_samples[:SAMPLES_TO_SHOW])
    more = len(given_samples) - SAMPLES_TO_SHOW
    if more > 0:
        samples += "<p class='small'>And %d more, saved word for word in your brand.</p>" % more
    do = "".join("<li>%s</li>" % e(x) for x in voice.get("do", []))
    dont = "".join("<li>%s</li>" % e(x) for x in voice.get("dont", []))
    # Who inspires them: a name on its own or {name, why}; nothing at all when there are none.
    people = [(x, "") if isinstance(x, str) else (x.get("name"), x.get("why")) for x in d.get("influences") or []
              if isinstance(x, (str, dict))]
    inspires = "".join("<li>%s%s</li>" % (e(n), (": " + e(w)) if w else "") for n, w in people if n and str(n).strip())
    # Their own words answer this step; the register (Make it better) is only "open" when there are none either.
    register = e(voice["register"]) if not todo(voice.get("register")) else "" if samples else open_note
    parts.append("<section><h2>How you sound</h2>%s%s%s%s%s</section>"
                 % ("<p>%s</p>" % register if register else "",
                    ("<p class='small'>Do</p><ul>%s</ul>" % do) if do else "",
                    ("<p class='small'>Don't</p><ul>%s</ul>" % dont) if dont else "",
                    samples or "<p class='small'>No voice samples yet.</p>",
                    ("<p class='small'>Who inspires you (how they shape a piece, never their words)</p><ul>%s</ul>"
                     % inspires) if inspires else ""))
    starter = brands.blank_master("", "")["visual"]["colors"]         # never shown as the owner's choice
    unchosen = all(str(colours.get(k)).upper() == starter[k].upper() for k in ("ground", "ink", "accent"))
    sw = "".join('<div class="sw"><span style="background:%s"></span><b>%s</b><span class="small">%s</span></div>'
                 % (e(colours[k]), e(colour_name(colours[k])), label)
                 for k, label in (("ground", "Background"), ("ink", "Main text"),
                                  ("accent", "Accent" if unchosen else "The colour people remember"))
                 if re.match(r"^#[0-9A-Fa-f]{6}$", colours.get(k) or ""))
    parts.append('<section><h2>Colours</h2>%s<div class="sws">%s</div></section>'
                 % ('<p class="small">These are the starter colours until you pick yours.</p>' if unchosen else "", sw))
    rules = []
    if comp.get("drop_terms"):
        rules.append("<li><b>Never claim:</b> %s</li>" % e(", ".join(comp["drop_terms"])))
    if comp.get("sign_off_by"):
        rules.append("<li><b>Sign-off by:</b> %s</li>" % e(comp["sign_off_by"]))
    if d.get("never_mention"):
        rules.append("<li><b>Never name:</b> %s</li>" % e(", ".join(d["never_mention"])))
    banned = (d.get("style") or {}).get("banned_words") or []
    if banned:
        rules.append("<li><b>Words to avoid:</b> %s</li>" % e(", ".join(banned)))
    parts.append('<section class="private"><h2>Rules <span class="open">Private: don\'t share this page</span></h2>'
                 "<ul>%s</ul></section>" % ("".join(rules) or "<li>None given.</li>"))
    pos = d.get("positioning") or {}
    stands = [v for v in (pos.get("known_for"), pos.get("core_belief")) if isinstance(v, dict) and v.get("value")
              and not todo(v.get("value"))] + [x for k in ("contrarian", "non_negotiables", "differentiation")
                                                         for x in pos.get(k) or [] if isinstance(x, dict)]
    if stands:
        parts.append("<section><h2>What you stand for</h2><p>Saved in your brand: what you're known for, what you "
                     "believe and what every post must show.</p></section>")
    wants = d.get("wants") or []
    parts.append("<section><h2>What you chose to make</h2><ul>%s</ul></section>"
                 % ("".join("<li>%s</li>" % e(checklist.WANT_NAMES.get(w, w)) for w in wants) or "<li>Nothing chosen yet.</li>"))
    plat = d.get("intended_platforms") or {}
    names = {i.get("id"): i.get("display_name") for i in d.get("identities", [])}
    post = "".join("<li><b>%s</b>: %s</li>" % (e(names.get(sid) or sid), e(", ".join(NETWORK_NAMES.get(p, p) for p in on)))
                   for sid, on in (plat.get("by_speaker") or {}).items() if on)
    if not todo(plat.get("other")):
        post += "<li>Also: %s</li>" % e(plat["other"])
    parts.append("<section><h2>Where you'll post</h2>%s<p class='small'>%s</p></section>"
                 % ("<ul>%s</ul>" % post if post else "<p>%s</p>" % open_note, e(brand.times_note)))
    parts.append("<section><h2>What a win looks like</h2><p>%s</p></section>"
                 % (e(GOAL_NAMES.get(d.get("goal"), d.get("goal"))) or open_note))
    problems, warnings = brands.validate(d)
    still, unnamed = _still_open(d, placeholders)
    # The brand check speaks to the assistant, in the settings' own names; the owner only hears that it needs a look.
    look = ["Something in your brand's settings needs fixing. Say “check my brand” in the chat."] if problems else []
    look += [w for w in warnings if unnamed or not w.startswith("some answers")]      # named above instead
    parts.append("<section><h2>Still open</h2>%s%s%s</section>"
                 % (("<p class='small'>Skipped, or not confirmed yet. Say “make my brand better” in the chat to add any of "
                     "these.</p><ul>%s</ul>" % "".join("<li>%s</li>" % e(s) for s in still)) if still else "",
                    ("<p class='small'>Worth a look</p><ul>%s</ul>" % "".join("<li>%s</li>" % e(s[:1].upper() + s[1:]) for s in look))
                    if look else "", "" if still or look else "<ul><li>Nothing. Every answer is in.</li></ul>"))
    services = checklist.needed_services(wants, status.load_features()["features"])
    acct = "".join("<li><b>%s</b>: for %s. %s</li>" % (e(s["name"]), e(s["for"]), e(s["cost"])) for s in services)
    from smf.onboarding_page import whats_next
    say = "Let me review my posts." if whats_next.to_look_over(brand) else "Write my first post."      # as the card below has it
    parts.append("<section><h2>Next steps</h2><ul><li>Say in the chat: <b>“%s”</b></li>%s</ul>"
                 "<p class='small'>Writing, visuals and review need no accounts at all.</p></section>"
                 % (say, ("<li>Accounts your choices need:<ul>%s</ul></li>" % acct) if acct else
                    "<li>No accounts needed for what you chose.</li>"))

    # Rev 12 N7 / rev 13 M7: "What's next" cards, the menu of everything it can do, and adding more any time.
    ready = whats_next.readiness() if ready is None else ready
    parts.append(whats_next.cards_html(brand, ready))

    body = "\n".join(parts)
    if secrets_check.looks_secret(html.unescape(re.sub(r"<[^>]+>", " ", body))):
        raise brands.BrandError("the summary would hold something that looks like a key, so it was not made. "
                                "Check the brand's files for a pasted key.")
    return PAGE % {"title": e(d.get("name")), "body": body, "style": whats_next.look() + whats_next.CARD_STYLE + STYLE,
                   "script": whats_next.SCRIPT, "theme": door.THEME, "bar": door.BAR_HERE}


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; font-src data:">
<title>%(title)s: brand summary</title>
<script id="theme">%(theme)s</script>
<style>%(style)s</style></head><body>%(bar)s<main>
%(body)s
</main><script>%(script)s</script></body></html>
"""

# What this page adds to Mission Control's look: the band at the top, then one box for each part of the brand.
STYLE = """
main{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}
main>header,.next{grid-column:1/-1}
main>header{margin-bottom:14px}
section{border:1px solid var(--line);border-radius:var(--r);padding:18px 20px;overflow-wrap:anywhere;font-size:14px;break-inside:avoid}
section h2{font-size:17px;margin-bottom:8px;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
section .small{margin:10px 0 2px}
section ul{margin:4px 0;padding-left:18px}section li{margin-top:3px}
blockquote{margin:10px 0 0;padding:2px 0 2px 14px;border-left:3px solid var(--orange);font-size:15px;line-height:1.5}
blockquote footer{font-size:12px;color:var(--muted);margin-top:4px}
.sws{display:flex;flex-wrap:wrap;gap:14px}.sw{display:flex;flex-direction:column;gap:2px;min-width:100px}
.sw span:first-child{width:52px;height:52px;border-radius:10px;border:1px solid var(--line)}
.sw .small{margin:0}
.open{font-size:11.5px;font-weight:600;color:#1B1714;background:var(--orange);border-radius:999px;padding:3px 10px;letter-spacing:0}
.next{border:0;padding:18px 0 0}
.next>h2{font-size:24px}.next h3.sub{font-size:17px;margin:24px 0 0}
.card.more{margin-top:16px;background:var(--paper)}.next p a.menu{margin:8px 0 4px}
@media (max-width:980px){main{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:700px){main{grid-template-columns:minmax(0,1fr)}}
@media print{main{display:block}section{margin-top:10px}body{font-size:11pt}}
"""
