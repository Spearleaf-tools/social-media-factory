"""dm_funnel.py - optional add-on: someone comments a word on a post and gets what was promised by message.

    factory.py funnel new      --brand <id> [--tool gohighlevel|manychat]   start a plan from the brand's own offers
    factory.py funnel check    --brand <id>        what would break, what still needs a yes
    factory.py funnel review   --brand <id>        every message on one page, with a page code
    factory.py funnel approve  --brand <id> --code <page code> --by "Name" [--only opener,stop]
    factory.py funnel build    --brand <id>        the build sheet, the test script and a results sheet
    factory.py funnel ready    --brand <id> [--word WORD]   the gates; with a word, posts may then ask for it
    factory.py funnel post     --brand <id> --word WORD --post <link> --published "2027-01-04 09:00"
    factory.py funnel retire   --brand <id> --word WORD
    factory.py funnel numbers  --brand <id> [--word WORD --week 2027-01-04 --comments 40 --taps 22 --emails 15]

Nothing here signs in to anything, sends anything or changes an outside service. It plans, checks and
writes the instructions; a person (or their AI in their own signed-in browser) builds from those, and
every live change on the way needs its own yes.

One plan per brand, in Client/<brand>/Studio/dm-funnel/plan.json. The SHAPE of the flow is fixed here,
not in the plan, because the shape is what keeps an account out of trouble: one message after a comment,
and nothing more unless the person taps or writes. A plan can change every word and no step.

A yes belongs to the exact words, buttons, link and file it was given for (approvals.json). Change any of
them and that piece waits for a new yes.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from smf import brands
from smf.brands import BrandError, write_text_atomic
from smf.posting.compliance import signer
from smf.posting.hand_posted import DOMAINS
from smf.scripts.brief import text_sha
from smf.studio import cta, grounding
from smf.studio.files import StudioError, inside, read_json, relative, write_json
from smf.studio.lint import Rules, lint_caption
from smf.studio.posts import file_sha256
from smf.video import gate
from smf.video.common import VideoError

FOLDER = ("Studio", "dm-funnel")
# No amounts here: neither tool is in smf/services.json, so no price of theirs has been checked.
COSTS = ("Planning costs nothing. To run it you need ManyChat or GoHighLevel (both paid tools), a professional Instagram "
         "account and a second account to test from. Open each tool's own pricing page before anyone pays.")
TOOLS = {"gohighlevel": "GoHighLevel", "manychat": "ManyChat"}

# The strictest number of the two tools and Instagram itself, so one plan can be built in either. Each
# one's page and the date it was read are in playbooks/dm-funnel.md.
LABEL_MAX = 20                  # characters on a button or a quick reply
TEXT_MAX = 640                  # characters in a message that has buttons; used for all, so any can gain one
TEXT_MAX_BYTES = 1000           # Instagram counts a message in bytes, and an emoji is four
CHOICES_MAX = 3                 # ours, not a platform's: more than three offers is a menu, not a next step
PRIVATE_REPLY_DAYS = 7
ENOUGH = 20                     # ours: under this many comments, a word's rates are "too few to say"
QUIET_WEEKS = 4

# The only tags this flow uses. A tag must never say anything about a person, so there is no free text:
# these fixed names, or a code whose meaning lives in the plan.
FIXED_TAGS = ("dm-funnel", "dm-needs-person", "dm-stopped")
CODE_TAG = re.compile(r"^(?:gw|kw)\d{2,3}$")
GIVEAWAY_CODE = re.compile(r"^gw\d{2,3}$")
WORD = re.compile(r"^[A-Z0-9]{3,10}$")
STATES = ("planned", "live", "retired")

# message id -> (title, when it is sent, the parts it is made of, in order)
MESSAGES = {
    "opener": ("First message", "Straight after the comment. Whoever does not tap its button gets nothing more, ever.",
               ("text", "automated")),
    "email_ask": ("Asking for the email", "After the tap, when we do not have their email yet.",
                  ("text", "reason", "consent", "skip")),
    "already_subscriber": ("We already have their email", "After the tap, instead of asking again.", ("text",)),
    "email_wrong": ("That is not an email address", "Once, after a reply that is not an address. The second time they "
                    "get the giveaway anyway.", ("text",)),
    "follow_ask": ("Follow ask (optional)", "After they have the giveaway. Nothing waits for it.", ("text",)),
    "next_step": ("What next", "After the giveaway.", ("text",)),
    "person": ("Talk to a person", "When they ask for a person. The named person is told straight away.", ("text",)),
    "stop": ("Stop", "When they ask to stop, at any point. Nothing automatic is sent after it.", ("text",)),
}
SILENT_RULES = (
    ("They do not tap", "Nothing more is sent. One comment allows one private message."),
    ("They type something else", "No automatic answer. The named person is told and replies."),
    ("24 hours after their last tap or message", "Nothing automatic. The named person may still answer a question for "
     "up to 7 days, to help and not to sell. After that, only email, and only to those who gave theirs."),
)

_BUTTONS = [str]
SHAPE = {
    "version": int, "brand": str, "tool": str, "account": str,
    "replies": {"person": str, "backup": str, "within": str},
    "words": {"skip": str, "person": str, "stop": [str]},
    "tags": [str],
    "giveaways": [{"code": str, "name": str, "offer": str, "link": str, "file": str, "text": str, "button": str}],
    "public_replies": [str],
    "messages": dict([(k, dict([(p, str) for p in parts])) for k, (_t, _w, parts) in MESSAGES.items()]),
    "choices": [{"offer": str, "label": str, "text": str, "button": str}],
    "person_choice": str,
    "keywords": [{"word": str, "giveaway": str, "state": str, "retired_on": str,
                  "posts": [{"url": str, "published": str, "watching_from": str, "caught_up": bool}]}],
}
SHAPE["messages"]["opener"]["buttons"] = _BUTTONS
SHAPE["messages"]["follow_ask"]["use"] = bool


# ----------------------------------------------------------------------------- the plan file
def path(brand, *parts):
    return brand.path(*(FOLDER + parts))


def _fit(value, shape, where):
    """The value with every missing part filled in empty. A wrong kind of value, or a part the flow does not
    have, stops here: an unknown part would be silently left out of the build, or be a step that breaks a rule."""
    if isinstance(shape, dict):
        value = {} if value is None else value
        if not isinstance(value, dict):
            raise StudioError("The plan's '%s' should be a group of settings." % where)
        extra = sorted(set(value) - set(shape))
        if extra and where == "messages":
            raise StudioError("The plan has a message called '%s', and the flow has no such step. After a comment only "
                              "one message may go out until the person taps or writes, so reminders and extra "
                              "messages are not possible here. Take it out." % extra[0])
        if extra:
            raise StudioError("The plan's %s has '%s', which the flow has no place for. Take it out."
                              % ("'%s'" % where if where else "first level", extra[0]))
        return {k: _fit(value.get(k), s, k if not where else "%s.%s" % (where, k)) if where != "messages"
                else _fit(value.get(k), s, k) for k, s in shape.items()}
    if isinstance(shape, list):
        value = [] if value is None else value
        if not isinstance(value, list):
            raise StudioError("The plan's '%s' should be a list." % where)
        return [_fit(v, shape[0], where) for v in value]
    if value is None:
        return shape()
    if type(value) is not shape:
        raise StudioError("The plan's '%s' holds the wrong kind of value (%s)." % (where, json.dumps(value)[:40]))
    return value.strip() if shape is str else value


def load(brand):
    if not os.path.isfile(path(brand, "plan.json")):
        raise StudioError("%s has no message funnel plan yet. Start one with: python factory.py funnel new --brand %s"
                          % (brand.name, brand.id))
    plan = _fit(read_json(path(brand, "plan.json"), "The message funnel plan"), SHAPE, "")
    if plan["brand"] != brand.id:
        raise StudioError("This plan belongs to '%s', not to %s. One brand's messages never go out for another."
                          % (plan["brand"], brand.id))
    return plan


def _save(brand, plan):
    write_json(path(brand, "plan.json"), plan)


def _offers(brand):
    return [o for o in brand.data.get("offers") or [] if isinstance(o, dict)]


def _offer(brand, offer_id):
    return next((o for o in _offers(brand) if o.get("id") == offer_id), None)


def new(brand, tool=""):
    """A first plan, from the brand's own offers. What the brand has not said is left empty, for the person."""
    if os.path.exists(path(brand, "plan.json")):
        raise StudioError("%s already has a message funnel plan. Nothing was changed." % brand.name)
    ladder = ["entry", "main", "premium"]
    free = [o for o in _offers(brand) if o.get("rung") == "free"]
    paid = sorted((o for o in _offers(brand) if o.get("rung") in ladder), key=lambda o: ladder.index(o["rung"]))
    handles = [i.get("handle") for i in brand.data["identities"]
               if i.get("handle") and any(t["platform"] == "instagram" for t in brand.targets(i["id"]))]
    giveaways = [{"code": "gw%02d" % n, "name": o["name"], "offer": o["id"], "link": o.get("link") or "", "file": "",
                  "text": "Here it is: %s 👇" % o["name"], "button": "Open it"} for n, o in enumerate(free, 1)]
    plan = {
        "version": 1, "brand": brand.id, "tool": tool, "account": handles[0] if len(handles) == 1 else "",
        "replies": {"person": "", "backup": "", "within": ""},
        "words": {"skip": "SKIP", "person": "PERSON", "stop": ["STOP", "UNSUBSCRIBE"]},
        "tags": list(FIXED_TAGS), "giveaways": giveaways,
        "public_replies": ["Thanks for asking! Have a look at your messages 😊",
                           "On its way. Check your messages 👋",
                           "Sent! If you can't see it, look in your message requests."],
        "messages": {
            "opener": {"text": "Hi, thanks for your comment! What you asked for is ready.\n\nTap below and it's yours 👇",
                       "automated": "This is an automatic message from %s." % brand.name, "buttons": ["Send it to me"]},
            "email_ask": {"text": "What's your best email? Type it below 👇", "reason": "", "consent": "",
                          "skip": "Rather not? Type SKIP and you'll still get it here."},
            "already_subscriber": {"text": "We already have your email, so here you go 👇"},
            "email_wrong": {"text": "That doesn't look like an email address. Could you type just the address?\n\n"
                                    "Or type SKIP and you'll get it here."},
            "follow_ask": {"use": False, "text": "If it's useful, there's more on our page. Follow along if you like."},
            "next_step": {"text": "What would you like next? Tap one, or type your question and a person will answer."},
            "person": {"text": "Thanks. A person from %s will read this and reply here." % brand.name},
            "stop": {"text": "Done. You won't get any more automatic messages from us here."}},
        # A name that does not fit on a button is left empty, never cut short.
        "choices": [{"offer": o["id"], "label": next((w for w in (o.get("call_to_action"), o["name"])
                                                      if w and _units(w) <= LABEL_MAX), ""),
                     "text": o.get("what") or "", "button": "See the details"} for o in paid[:CHOICES_MAX]],
        "person_choice": "Talk to a person",
        "keywords": [{"word": o["keyword"], "giveaway": g["code"], "state": "planned", "retired_on": "", "posts": []}
                     for o, g in zip(free, giveaways) if o.get("keyword")],
    }
    os.makedirs(path(brand), exist_ok=True)
    _save(brand, plan)
    return load(brand)


# ----------------------------------------------------------------------------- the pieces a person approves
def _units(text):
    """Length the way the platforms count it: an emoji is two."""
    return len((text or "").encode("utf-16-le")) // 2


def pieces(brand, plan):
    """Everything somebody will see, in the order they see it: [{key, title, when, text, buttons, quick, link, file}]."""
    out = []

    def add(key, title, when, text, buttons=(), quick=(), link="", file=""):
        out.append({"key": key, "title": title, "when": when, "text": text, "buttons": list(buttons),
                    "quick": list(quick), "link": link, "file": file})

    for n, text in enumerate(plan["public_replies"], 1):
        add("public-reply-%d" % n, "Public reply, version %d" % n, "Under their comment, where everyone can read it. "
            "The versions take turns.", text)

    def message(key):
        title, when, parts = MESSAGES[key]
        m = plan["messages"][key]
        add(key.replace("_", "-"), title, when, "\n\n".join(m[p] for p in parts if m[p]), m.get("buttons") or (),
            [c["label"] for c in plan["choices"]] + [plan["person_choice"]] if key == "next_step" else ())

    for key in ("opener", "email_ask", "already_subscriber", "email_wrong"):
        message(key)
    for g in plan["giveaways"]:
        add("giveaway-%s" % g["code"], "The giveaway: %s" % g["name"], "After a good email, SKIP, a second wrong email, "
            "or straight away when we already have their email.", g["text"], [g["button"]], link=g["link"], file=g["file"])
    if plan["messages"]["follow_ask"]["use"]:
        message("follow_ask")
    message("next_step")
    for c in plan["choices"]:
        offer = _offer(brand, c["offer"]) or {}
        add("choice-%s" % c["offer"], "They tapped: %s" % (c["label"] or c["offer"]), "Straight after that tap.",
            c["text"], [c["button"]], link=offer.get("link") or "")
    message("person")
    message("stop")
    return out


def _file_mark(brand, rel):
    full = inside(brand, rel) if rel else None
    return file_sha256(full) if full and os.path.isfile(full) else "missing" if rel else ""


def piece_sha(brand, piece):
    """One fingerprint of all a person sees: the words, the buttons, where they lead, and what is in the file."""
    return text_sha(json.dumps([piece[k] for k in ("key", "text", "buttons", "quick", "link", "file")]
                               + [_file_mark(brand, piece["file"])], ensure_ascii=False))


def consent_code(brand, plan):
    """The start of the approved email question's fingerprint, saved on the contact: which consent wording they saw."""
    return piece_sha(brand, next(p for p in pieces(brand, plan) if p["key"] == "email-ask"))[:8]


def page_code(brand, plan):
    """A short code for the whole flow as it is now. An approval names it, so nobody approves words that changed
    after the page was made, and a test counts only for the flow it was run on. Keywords and posts are not in it:
    adding a post changes no message."""
    return text_sha(json.dumps([plan["tool"], plan["account"], plan["replies"], plan["words"], plan["tags"]]
                               + [piece_sha(brand, p) for p in pieces(brand, plan)], ensure_ascii=False))[:8]


def approvals(brand):
    p = path(brand, "approvals.json")
    if not os.path.isfile(p):
        return {}
    got = read_json(p, "The record of approved messages")
    if not isinstance(got, dict) or not all(isinstance(v, dict) for v in got.values()):
        raise StudioError("The record of approved messages is not in the expected shape, so nothing counts as approved "
                          "until it is repaired. Nothing was changed.")
    return got


def waiting(brand, plan):
    """[(piece, "new" | "changed")] for everything without a yes to its words as they are now."""
    yes = approvals(brand)
    return [(p, "changed" if p["key"] in yes else "new") for p in pieces(brand, plan)
            if (yes.get(p["key"]) or {}).get("sha") != piece_sha(brand, p)]


# ----------------------------------------------------------------------------- the check
_LINK = re.compile(r"https?://|\bwww\.|\b[a-z0-9-]+\.(?:com|org|net|co|io|me|ly|shop|store|link|app|uk|ca|au|eu|de|fr|es|ai)\b", re.I)
_BLANK = re.compile(r"\{\{?[^{}]*\}?\}|\[[^\[\]]*\]|<[^<>]*>|\bTODO\b|\bTBC\b")
_FOLLOW_GATE = re.compile(
    r"\b(?:only|just|exclusive(?:ly)?) (?:for|to) (?:my |our |the )?followers\b|\bfollowers[- ]only\b"
    r"|\b(?:must|need to|have to|got to|please) follow\b[^.!?\n]*\b(?:to|before|first|then)\b"
    r"|\bfollow\b[^.!?\n]{0,40}\b(?:to (?:get|unlock|receive|see|access|claim)|first|and then|before)\b"
    r"|\bonce you(?:'ve| have)? follow", re.I)
_AMOUNT = r"(?:[$£€]\s?\d|\d[\d,.]*\s?(?:k|dollars|pounds|euros)\b)"
_MONEY = re.compile(
    r"\b(?:make|makes|made|earn|earns|earned|earning|bring in|brought in)\b[^.!?\n]{0,40}" + _AMOUNT +
    r"|\b(?:double|triple|multiply|\d+x|(?:grow|increase|boost)[^.!?\n]{0,20}by \d+)\b[^.!?\n]{0,30}"
    r"\b(?:income|revenue|sales|profits?|money|clients|customers|leads|returns?)\b"
    r"|\b(?:passive income|financial freedom|quit your job|get rich|risk[- ]free|guaranteed? (?:returns?|results?|income))\b", re.I)
_NEVER_ANYWHERE = ("a cure claim", "telling people to go without their usual care")
_ASKS_CONDITION = re.compile(
    r"\bdo you (?:have|suffer|struggle|live)\b|\bare you (?:suffering|struggling|living|dealing|recovering)\b"
    r"|\byour (?:symptoms?|diagnosis|condition|illness|medications?|treatment|pain|debts?|income|case|injury)\b"
    r"|\b(?:diagnosed|what (?:condition|symptoms?|medication))\b", re.I)
_SIGNED = re.compile(r"\b(?:i'?m|i am|this is|it'?s)\s+(?:dr|doctor|attorney|nurse)\b(?![^.!?\n]*\b(?:team|office)\b)"
                     r"|^\s*[-~]?\s*(?:dr|doctor)\.?\s+[A-Z]\w+\s*$", re.I | re.M)
_AUTOMATIC = re.compile(r"automat|\bbots?\b|\brobot", re.I)
_CAN_STOP = re.compile(r"unsubscri|opt[- ]?out|stop|cancel|leave (?:the list )?(?:at )?any ?time|abmeld|d[ée]sabonn|d[ée]sinscri|"
                       r"darse de baja|disiscri", re.I)


def _regulated(brand):
    return (brand.data.get("business") or {}).get("regulated") not in (None, "", "none")


def _known_numbers(brand, plan):
    """Numbers the brand states itself in its offers, on top of its facts, research and proof."""
    own = json.dumps([_offers(brand), plan["replies"], [g["name"] for g in plan["giveaways"]]], ensure_ascii=False)
    return {n["value"] for n in grounding.evidence_numbers(own)}


def _text_problems(brand, piece, rules, gates, corpus, known):
    """What is wrong with the words of one piece, as ends of a sentence."""
    text = "\n".join([piece["text"]] + piece["buttons"] + piece["quick"]).replace("’", "'")
    out = []
    if not piece["text"]:
        return ["has no words yet"]
    if _units(piece["text"]) > TEXT_MAX or len(piece["text"].encode("utf-8")) > TEXT_MAX_BYTES:
        out.append("is too long: %d characters (the most is %d, and %d bytes)" % (_units(piece["text"]), TEXT_MAX, TEXT_MAX_BYTES))
    if _BLANK.search(text):
        out.append("still has a blank to fill in: %s" % _BLANK.search(text).group(0))
    out += [f.detail[:1].lower() + f.detail[1:].rstrip(".") for f in lint_caption(text, "instagram", rules)
            if (f.severity == "ERROR" and f.rule not in ("never-publish", "never-mention")) or f.rule == "overpromise"]
    verdict = gate.check(text, gates)
    # A bakery may not promise a cure either; the rest of the health rules ("fix your loaf", "100% rye") are for health.
    plain = [] if gates.pack == "health" else [why for _s, why, rx in gate.HEALTH_PACK
                                               if why in _NEVER_ANYWHERE and re.search(rx, text, re.I)]
    for why in verdict.reasons + plain:
        out.append("makes a claim (%s). A message delivers; it does not promise or advise" % why)
    if _MONEY.search(text):
        out.append("promises money or results (\"%s\")" % _MONEY.search(text).group(0))
    if _FOLLOW_GATE.search(text):
        out.append("makes following a condition (\"%s\"). Instagram's owner counts that as spam. Ask after they have the "
                   "giveaway, with nothing depending on it" % _FOLLOW_GATE.search(text).group(0))
    if _regulated(brand):
        if _ASKS_CONDITION.search(text):
            out.append("asks about, or assumes, something private (\"%s\"). In a regulated field a message never does"
                       % _ASKS_CONDITION.search(text).group(0))
        if _SIGNED.search(text):
            out.append("sounds as if a licensed professional wrote it. An automatic message comes from the team")
    for n in grounding.ground_draft(text, brand, corpus=corpus)["numbers"]:
        if not (n["structural"] or n["grounded"] or n["value"] in known):
            out.append("has a number (%s) that is nowhere in the brand's own files" % n["raw"])
    return out


def _label_problem(label, what):
    if not label:
        return "%s has no words yet (up to %d characters)" % (what, LABEL_MAX)
    if _units(label) > LABEL_MAX:
        return "%s is %d characters; the most is %d, and Instagram cuts off the rest: \"%s\"" % (what, _units(label), LABEL_MAX, label)
    return ""


def _repeats(values):
    seen, twice = set(), []
    for v in values:
        if v.casefold() in seen and v not in twice:
            twice.append(v)
        seen.add(v.casefold())
    return twice


def good_link(link):
    parts = urlsplit(link)
    return parts.scheme == "https" and "." in (parts.hostname or "") and not re.search(r"\s", link)


def check(brand, plan):
    """{"problems": what must be fixed, "notes": worth knowing}. Every line says which piece and what to do."""
    bad, notes = [], []
    rules, corpus, known = Rules.for_brand(brand), grounding.build_corpus(brand), _known_numbers(brand, plan)
    try:
        gates = gate.GateRules.for_brand(brand)
    except VideoError as e:
        raise StudioError("The claims in these messages could not be checked, so none of them can be approved. "
                          "%s has no usable claim rules in its settings: say which claims must never be published and "
                          "which need a sign-off." % brand.name) from e
    all_pieces, m = pieces(brand, plan), plan["messages"]
    for p in all_pieces:
        bad += ["%s %s." % (p["title"], why) for why in _text_problems(brand, p, rules, gates, corpus, known)]
        bad += ["%s: %s." % (p["title"], why) for why in
                (_label_problem(b, "the button") for b in p["buttons"]) if why]
        if p["text"]:
            notes += ["%s: is this true? %s" % (p["title"], said) for said in
                      grounding.check_wording(p["text"], brand, corpus=corpus)["unconfirmed"]]

    # the first message, and who is speaking
    if not plan["public_replies"]:
        bad.append("There is no public reply yet. Write three or four short versions.")
    for p in all_pieces:
        if (p["key"] == "opener" or p["key"].startswith("public-reply")) and _LINK.search("\n".join([p["text"]] + p["buttons"])):
            bad.append("%s has a link in it. The first message has a button to tap and no link: the tap is what allows "
                       "the next message." % p["title"])
    if len(m["opener"]["buttons"]) != 1:
        bad.append("The first message needs exactly one button to tap; it has %d. (GoHighLevel shows 2 at most on "
                   "Instagram, and a second one here is a wrong turn.)" % len(m["opener"]["buttons"]))
    if not _AUTOMATIC.search(m["opener"]["automated"]):
        if _regulated(brand):
            bad.append("The first message does not say it is automatic, and %s works in a regulated field. Add a line such "
                       "as: This is an automatic message from the %s team." % (brand.name, brand.name))
        else:
            notes.append("The first message does not say it is automatic. Instagram's owner recommends saying so, and some "
                         "places require it by law.")

    # the email
    ask = m["email_ask"]
    if not ask["reason"]:
        bad.append("The email message does not say why you ask. Say what they get by email, only if it is really sent.")
    if not ask["consent"]:
        bad.append("The email message has no consent line. Say who will email them, what, how often, and that they can "
                   "unsubscribe at any time.")
    else:
        if not any(n.casefold() in ask["consent"].casefold() for n in [brand.name] + list(brand.data.get("own_brands") or [])):
            bad.append("The consent line does not name the brand that will email them.")
        if not _CAN_STOP.search(ask["consent"]):
            bad.append("The consent line does not say they can unsubscribe.")
    skip = plan["words"]["skip"]
    if not skip or skip not in ask["skip"]:
        bad.append("The email message must say how to get the giveaway without an email (type %s). The post promised it."
                   % (skip or "SKIP"))
    if "STOP" not in plan["words"]["stop"]:
        bad.append("STOP must always be one of the words that stops the messages.")
    if not plan["words"]["person"]:
        bad.append("There is no word that brings a person in.")

    # who answers
    if not plan["replies"]["person"]:
        bad.append("Nobody is named to answer replies. Name the person who reads them. Without one, this cannot go live.")
    if not plan["replies"]["within"]:
        bad.append("Say how soon %s answers, for example within one working day." % (plan["replies"]["person"] or "that person"))
    if _regulated(brand) and not ((brand.data.get("compliance") or {}).get("sign_off_by") or "").strip():
        bad.append("%s works in a regulated field and its settings name nobody who signs off. Add that name first." % brand.name)
    if not plan["account"]:
        bad.append("Say which Instagram account this runs on.")
    if not plan["tool"]:
        notes.append("No tool is chosen yet. The build sheet needs one: GoHighLevel or ManyChat.")
    elif plan["tool"] not in TOOLS:
        bad.append("The tool '%s' is not one this can write a build sheet for. Choose gohighlevel or manychat." % plan["tool"])

    # tags
    for tag in plan["tags"]:
        if tag not in FIXED_TAGS and not CODE_TAG.match(tag):
            bad.append("The tag '%s' could say something about a person. Use only plain codes (gw01, kw01) and keep what "
                       "they mean in the plan." % tag)
    bad += ["The tag '%s' is missing, and the flow uses it." % t for t in FIXED_TAGS if t not in plan["tags"]]

    # the giveaways
    codes = [g["code"] for g in plan["giveaways"]]
    if not codes:
        bad.append("There is no giveaway yet. It has to be something real the brand already has.")
    bad += ["Two giveaways share the code %s." % c for c in _repeats(codes)]
    for g in plan["giveaways"]:
        who = "The giveaway '%s'" % (g["name"] or g["code"] or "without a name")
        if not GIVEAWAY_CODE.match(g["code"]):
            bad.append("%s needs a plain code such as gw01." % who)
        if g["offer"] and not _offer(brand, g["offer"]):
            bad.append("%s points at an offer called '%s', which is not in the brand's settings." % (who, g["offer"]))
        if not g["name"]:
            bad.append("%s has no name." % who)
        if g["link"] and g["file"]:
            bad.append("%s has both a link and a file. Keep the one people should get." % who)
        elif g["link"]:
            if not good_link(g["link"]):
                bad.append("%s has a link that will not open for people: it has to start with https://." % who)
        elif not g["file"]:
            bad.append("%s has no file and no link, so there is nothing to send." % who)
        else:
            full = inside(brand, g["file"])
            if not full or not os.path.isfile(full) or not os.path.getsize(full):
                bad.append("%s: its file is not there, or is empty (%s, inside the brand's folder)." % (who, g["file"]))

    # the next step
    if len(plan["choices"]) > CHOICES_MAX:
        bad.append("There are %d next steps to choose from; the most is %d, plus talking to a person." % (len(plan["choices"]), CHOICES_MAX))
    if not plan["choices"]:
        notes.append("There is no next step to choose except talking to a person.")
    bad += [w + "." for w in (_label_problem(c["label"], "The choice for '%s'" % c["offer"]) for c in plan["choices"]) if w]
    bad += [w + "." for w in [_label_problem(plan["person_choice"], "The choice to talk to a person")] if w]
    bad += ["Two choices say '%s'." % t for t in _repeats([c["label"] for c in plan["choices"] if c["label"]] + [plan["person_choice"]])]
    bad += ["The offer '%s' is there twice as a next step." % t for t in _repeats([c["offer"] for c in plan["choices"]])]
    for c in plan["choices"]:
        offer = _offer(brand, c["offer"])
        if offer is None:
            bad.append("The choice '%s' points at an offer that is not in the brand's settings. Only real offers can be "
                       "a next step." % (c["offer"] or c["label"]))
        elif not good_link(offer.get("link") or ""):
            bad.append("'%s' has no working https link in the brand's settings, so that choice leads nowhere." % offer["name"])

    # the words
    stops = {w.upper() for w in plan["words"]["stop"] + [skip, plan["words"]["person"]]}
    for k in plan["keywords"]:
        w = k["word"]
        if not WORD.match(w):
            bad.append("The word '%s' will not work: one word, 3 to 10 capital letters or numbers." % w)
        elif w in brands.COMMON_WORDS or w in stops:
            bad.append("'%s' is a word people type anyway, or one the flow already uses. Pick one that is yours." % w)
        if k["giveaway"] not in codes and k["state"] != "retired":      # an old word may outlive what it gave
            bad.append("The word %s promises a giveaway (%s) that is not on the shelf." % (w, k["giveaway"] or "none named"))
        if k["state"] not in STATES:
            bad.append("The word %s is marked '%s'. It is planned, live or retired." % (w, k["state"]))
        if k["state"] == "live" and not any(p["watching_from"] for p in k["posts"]):
            bad.append("The word %s is marked live, but no post is recorded as watched. Use the post command to add one." % w)
        if k["state"] == "live":
            notes += ["%s: comments on %s from before %s have not been answered by hand yet." % (w, p["url"], p["watching_from"])
                      for p in k["posts"] if p["watching_from"] and not p["caught_up"]]
    bad += ["The word %s is in use twice. One live row per word; add the new post to the row it already has." % w
            for w in _repeats([k["word"] for k in plan["keywords"] if k["state"] != "retired"])]
    return {"problems": list(dict.fromkeys(bad)), "notes": list(dict.fromkeys(notes))}


def _must_be_clean(brand, plan):
    found = check(brand, plan)["problems"]
    if found:
        raise StudioError("Not yet. First fix:\n  - " + "\n  - ".join(found))


# ----------------------------------------------------------------------------- the page, and the yes
def _fence(text):
    return "```text\n%s\n```" % text


def shown(piece, brand):
    """One piece as it will look, for the page and the build sheets."""
    out = [_fence(piece["text"])]
    if piece["buttons"]:
        out.append("Button: `%s`%s" % (piece["buttons"][0], " opens %s" % (piece["link"] or "the file " + piece["file"])
                                       if piece["link"] or piece["file"] else " (a tap, not a link)"))
        out += ["Button: `%s`" % b for b in piece["buttons"][1:]]
    if piece["quick"]:
        out.append("Choices to tap: " + ", ".join("`%s`" % q for q in piece["quick"]))
    return "\n\n".join(out)


def review(brand, plan):
    """The page a person reads before saying yes. Written beside the plan and returned."""
    found, open_ = check(brand, plan), {p["key"]: why for p, why in waiting(brand, plan)}
    said = {"new": "waiting for a yes", "changed": "changed since the last yes, so it needs a new one"}
    out = ["# %s: every message, word for word" % brand.name, "", "Page code: **%s**" % page_code(brand, plan), "",
           "On %s. Replies are read by %s. Time to answer: %s." % (plan["account"] or "(no account named yet)",
            plan["replies"]["person"] or "(nobody named yet)", plan["replies"]["within"] or "(no time given yet)"), ""]
    if found["problems"]:
        out += ["## Fix before anyone can say yes", ""] + ["- " + p for p in found["problems"]] + [""]
    out += ["## The offers this leads to", ""]
    out += ["- %s: %s%s, %s" % (o.get("rung") or "not on the ladder", o["name"], " (%s)" % o["price"] if o.get("price") else "",
                                o.get("link") or "no link yet") for o in _offers(brand)] or ["- none in the brand's settings yet"]
    out += ["", "## The words people comment", ""]
    names = {g["code"]: g["name"] for g in plan["giveaways"]}
    out += ["- %s (%s): gets %s" % (k["word"], k["state"], names.get(k["giveaway"], "nothing yet")) for k in plan["keywords"]] or ["- none yet"]
    out += ["", "## The messages", ""]
    for p in pieces(brand, plan):
        out += ["### %s" % p["title"], "", "`%s`: %s" % (p["key"], said.get(open_.get(p["key"]), "approved")), "",
                p["when"], "", shown(p, brand), ""]
    out += ["## When nothing automatic is sent", ""] + ["- **%s:** %s" % r for r in SILENT_RULES]
    if found["notes"]:
        out += ["", "## Worth knowing", ""] + ["- " + n for n in found["notes"]]
    text = "\n".join(out) + "\n"
    write_text_atomic(path(brand, "messages-to-approve.md"), text, newline="\n")
    return text


def approve(brand, plan, code, by, only=()):
    """Record a yes to the exact words on the page with this code. Returns the keys approved."""
    _must_be_clean(brand, plan)
    by = " ".join((by or "").split())
    if not by:
        raise StudioError("Say who approved these messages.")
    if _regulated(brand) and by.casefold() != signer(brand).casefold():
        raise StudioError("%s works in a regulated field, so only %s can approve its messages. Nothing was approved."
                          % (brand.name, signer(brand)))
    if code != page_code(brand, plan):
        raise StudioError("Something changed after that page was made, so nothing was approved. Make the page again, "
                          "read it, and use its new code.")
    all_pieces = {p["key"]: p for p in pieces(brand, plan)}
    unknown = [k for k in only if k not in all_pieces]
    if unknown:
        raise StudioError("There is no message called '%s'. Nothing was approved." % unknown[0])
    yes, now = approvals(brand), _now(brand).isoformat(timespec="minutes")
    keys = list(only) or [p["key"] for p, _why in waiting(brand, plan)]
    for k in keys:
        p = all_pieces[k]
        old = yes.get(k)
        # Earlier wordings stay: a contact's consent code points at the words they saw, even after an edit.
        earlier = (old.pop("earlier", []) + [old]) if old else []
        yes[k] = {"sha": piece_sha(brand, p), "by": by, "at": now, "words": p["text"], "earlier": earlier}
    write_json(path(brand, "approvals.json"), yes)
    return keys


def _must_be_approved(brand, plan):
    _must_be_clean(brand, plan)
    left = waiting(brand, plan)
    if left:
        raise StudioError("Not yet. These still need a yes to their exact words: %s." % ", ".join(
            p["title"] + (" (changed)" if why == "changed" else "") for p, why in left))


# ----------------------------------------------------------------------------- build sheets and tests
RESULT_COLUMNS = ("id", "what to do", "what must happen", "account used", "date", "result (pass or fail)", "notes")


def results_path(brand, plan):
    return path(brand, "test-results-%s.csv" % page_code(brand, plan))


def build(brand, plan):
    """Write the build sheet, the test script and an empty results sheet. Returns their paths."""
    from smf.addons import dm_funnel_sheets as sheets
    if not plan["tool"]:
        raise StudioError("Choose the tool first: GoHighLevel or ManyChat.")
    _must_be_approved(brand, plan)
    code = page_code(brand, plan)
    done = [path(brand, "build-%s.md" % plan["tool"]), path(brand, "test-script.md"), results_path(brand, plan)]
    write_text_atomic(done[0], sheets.build_sheet(brand, plan, code), newline="\n")
    write_text_atomic(done[1], sheets.test_script(brand, plan, code), newline="\n")
    if not os.path.exists(done[2]):                       # it may already hold somebody's results
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(RESULT_COLUMNS)
        w.writerows([i, do, must, "", "", "", ""] for i, do, must in sheets.tests(brand, plan) + sheets.gates(brand, plan))
        write_text_atomic(done[2], "\ufeff" + buf.getvalue(), newline="\n")   # the mark lets Excel read emoji
    return done


def ready(brand, plan):
    """[what still stands in the way of telling people to comment the word]. Empty means go."""
    left = list(check(brand, plan)["problems"])
    left += ["%s still needs a yes to its exact words." % p["title"] for p, _why in waiting(brand, plan)]
    if not plan["tool"]:
        left.append("No tool is chosen yet.")
    return left or _untested(brand, plan, results_path(brand, plan))


def _untested(brand, plan, p):
    """What a results sheet does not show as passed. Empty when every test and gate is."""
    from smf.addons import dm_funnel_sheets as sheets
    left = []
    if not os.path.isfile(p):
        return ["There are no test results for the flow as it is now. Make the test script, run it from a second account and "
                "fill in the results sheet. After any change to the messages it has to be run again."]
    try:
        with open(p, "r", encoding="utf-8-sig", newline="") as f:
            rows = {(r.get("id") or "").strip(): (r.get(RESULT_COLUMNS[5]) or "").strip().lower() for r in csv.DictReader(f)}
    except (OSError, csv.Error, UnicodeDecodeError):
        return ["The results sheet could not be read, so nothing in it counts. Save it again as CSV (UTF-8)."]
    for i, do, _must in sheets.tests(brand, plan) + sheets.gates(brand, plan):
        got = rows.get(i, "")
        if got != "pass":
            left.append("%s %s: %s" % (i, "failed" if got == "fail" else "is not marked pass yet", do))
    return left


# ----------------------------------------------------------------------------- each post, and the weekly numbers
def _now(brand):
    return datetime.now(ZoneInfo(brand.timezone))


def _when(text, what):
    try:
        return datetime.strptime(text.strip().replace("T", " ")[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        raise StudioError("Write %s as a date and a time, for example 2027-01-04 09:30." % what)


def _row(plan, word):
    row = next((k for k in plan["keywords"] if k["word"] == word.strip().upper() and k["state"] != "retired"), None)
    if row is None:
        raise StudioError("The word %s is not in the plan. Add it there first, with the giveaway it promises." % word.strip().upper())
    return row


def _post_link(url):
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not any(host == d or host.endswith("." + d) for d in DOMAINS["instagram"]) \
            or not parts.path.strip("/"):
        raise StudioError("That is not a link to an Instagram post. Open the post, copy its link and use that.")
    return "https://%s/%s" % (host, parts.path.strip("/"))


def add_post(brand, plan, word, url, published, watching="", caught_up=False, confirm=False):
    """Record a post for a word, and say what to do next. Returns lines for the person."""
    left = ready(brand, plan)
    if left:
        raise StudioError("Not yet. Nobody should be told to comment until this is done:\n  - " + "\n  - ".join(left))
    row, link, now = _row(plan, word), _post_link(url), _now(brand).replace(tzinfo=None)
    out_at = _when(published, "when it was published")
    seen_from = _when(watching, "when the automation started watching") if watching else None
    if out_at > now + timedelta(minutes=5) or (seen_from and seen_from > now + timedelta(minutes=5)):
        raise StudioError("That time has not come yet. A post can only be added once it is published.")
    if seen_from and seen_from < out_at:
        raise StudioError("The automation cannot have started watching before the post was published. Check both times.")
    old = next((p for p in row["posts"] if p["url"] == link), None)
    if caught_up and not (seen_from or (old and old["watching_from"])):
        raise StudioError("First add the post to the automation and say when. Then catch up on the earlier comments.")
    entry = old or {"url": link, "published": "", "watching_from": "", "caught_up": False}
    entry["published"] = out_at.strftime("%Y-%m-%d %H:%M")
    if seen_from:
        entry["watching_from"] = seen_from.strftime("%Y-%m-%d %H:%M")
    entry["caught_up"] = entry["caught_up"] or caught_up
    last = (out_at + timedelta(days=PRIVATE_REPLY_DAYS)).strftime("%Y-%m-%d %H:%M")
    if not entry["watching_from"]:
        say = ["Next, in %s: add this post to the comment automation for %s (the build sheet, \"Each new post\"). "
               "That is a live change, so it needs its own yes." % (TOOLS[plan["tool"]], row["word"]),
               "Then record it again with the time it started watching."]
    else:
        row["state"] = "live"
        say = ["%s is live on this post since %s." % (row["word"], entry["watching_from"])]
        if entry["caught_up"]:
            say.append("The earlier comments are recorded as answered.")
        else:
            say.append("Comments with the word from between %s and %s got nothing. Answer each one by hand: a public reply, and "
                       "one private message with the approved words. Instagram allows that for 7 days after each comment, so "
                       "start before %s. Then record that you have caught up." % (entry["published"], entry["watching_from"], last))
    if confirm:
        if old is None:
            row["posts"].append(entry)
        _save(brand, plan)
    return say


def _promise(word, name):
    return "Comment %s and we'll send you this: %s." % (word, name)


def _giveaway(plan, row):
    return next((g for g in plan["giveaways"] if g["code"] == row["giveaway"]), {"name": "", "offer": ""})


def let_posts_ask(brand, plan, word, on):
    """Tell the writing tools whether a post may say "comment WORD". They only ever use a word marked ready, so this
    is the one switch between a promise in a caption and something that keeps it. The sentence they use names what the
    word gives now."""
    row = _row(plan, word)
    g = _giveaway(plan, row)
    cta.seed_library(brand)                               # keeps every entry already there
    library, key = read_json(cta.library_path(brand), "The call-to-action library"), "kw-%s" % row["word"].lower()
    entry = next((c for c in library["ctas"] if c.get("id") == key), None)
    if entry is None:
        entry = {"id": key, "kind": "keyword", "keyword": row["word"], "delivers": g["name"], "active": True,
                 "text": _promise(row["word"], g["name"]), "platforms": ["instagram"]}
        library["ctas"].append(entry)
    if on:
        gave, text = str(entry.get("delivers") or ""), str(entry.get("text") or "")
        if not text or text == _promise(row["word"], gave):
            entry["text"] = _promise(row["word"], g["name"])
        elif gave and g["name"].casefold() not in (gave + "\n" + text).casefold():
            raise StudioError("The sentence posts use for %s was written by hand, for \"%s\": \"%s\" The word now gives "
                              "\"%s\", so nothing was switched on. In the call-to-action library (%s), change that sentence, "
                              "and change \"delivers\" to the new name. Then do this again."
                              % (row["word"], gave, text, g["name"], relative(brand, cta.library_path(brand))))
        entry.update(delivers=g["name"], tested_as=page_code(brand, plan))
    entry["ready"] = on
    write_json(cta.library_path(brand), library)
    if (_offer(brand, g["offer"]) or {}).get("keyword") == row["word"]:
        brands.update(brand.id, {"offers": [{"id": g["offer"], "keyword_ready": on}]})


def hold_changed_words(brand, plan):
    """Take back "comment WORD" from posts wherever what was approved and tested is not what the plan says now. The
    writing tools read only the library, so each job here looks first. Returns lines for the person.

    `tested_as` marks a word that was switched on here. An earlier version left no such mark, so there the sentence it
    always wrote, or a results sheet of any kind, is enough: unless that word can be shown to match the flow as it is
    now, it is taken back. A word a brand set up by hand, with no flow ever built here, is left alone."""
    if not os.path.isfile(cta.library_path(brand)):
        return []
    library = read_json(cta.library_path(brand), "The call-to-action library")
    rows = {"kw-%s" % k["word"].lower(): k for k in plan["keywords"] if k["state"] != "retired"}
    on = [c for c in library.get("ctas") or [] if isinstance(c, dict) and c.get("kind") == "keyword" and c.get("ready")
          and ("tested_as" in c or c.get("id") in rows)]
    if not on:
        return []
    changed = bool(waiting(brand, plan) or _untested(brand, plan, results_path(brand, plan)))
    built = any(f.startswith("test-results-") and f.endswith(".csv") for f in os.listdir(path(brand)))
    held, said = [], []
    for c in on:
        row, word, gave, text = (rows.get(c.get("id")), str(c.get("keyword") or ""), str(c.get("delivers") or ""),
                                 str(c.get("text") or ""))
        name, marked, standard = _giveaway(plan, row or {"giveaway": ""})["name"], "tested_as" in c, text == _promise(word, gave)
        if not (marked or standard or built):
            continue
        same_gift = gave == name or bool(name) and not (marked or standard) and name.casefold() in (gave + "\n" + text).casefold()
        if changed or row is None or not same_gift:
            c["ready"] = False
            held.append(word)
            said.append("New posts may no longer say \"comment %s\": %s. Posts already out still promise it. Once it is approved "
                        "and tested again: funnel ready --word %s --confirm."
                        % (word, "what it sends was changed after it was approved and tested" if marked else
                           "it was switched on by an earlier version, and nothing shows that what it promises is what was "
                           "approved and tested in the plan as it is now", word))
    if held:
        write_json(cta.library_path(brand), library)
        flags = [{"id": o["id"], "keyword_ready": False} for o in _offers(brand)
                 if o.get("keyword") in held and o.get("keyword_ready")]
        if flags:
            brands.update(brand.id, {"offers": flags})
    return said


def retire(brand, plan, word, confirm=False):
    row = _row(plan, word)
    if confirm:
        let_posts_ask(brand, plan, word, False)           # first: no new post may promise it
    row["state"], row["retired_on"] = "retired", _now(brand).date().isoformat()
    if confirm:
        _save(brand, plan)
    return ["%s is retired in the plan." % row["word"],
            "In the tool, take its %d post(s) out of the comment automation. That is a live change, so it needs its own yes." % len(row["posts"]),
            "People can still comment %s on the old posts. Edit those captions, or answer by hand." % row["word"]]


MEASURES = ("comments", "taps", "emails")


def numbers(brand):
    """{word: {week: {measure: number}}}. The newest number typed in for a word, a week and a measure wins: one typed in
    later on its own leaves the others as they were."""
    p, out = path(brand, "weekly-numbers.jsonl"), {}
    if not os.path.isfile(p):
        return out
    try:
        with open(p, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    out.setdefault(r["word"], {}).setdefault(r["week"], {}).update(
                        {m: int(r[m]) for m in MEASURES if r.get(m) is not None})
    except (OSError, ValueError, KeyError, TypeError):
        raise StudioError("The weekly numbers could not be read, so nothing is reported. Nothing was changed.")
    return out


def type_in(brand, plan, word, week, given, confirm=False):
    """Save what the person read off their tool for one word and one week. A number not given stays unknown."""
    word = word.strip().upper()
    if word not in {k["word"] for k in plan["keywords"]}:
        raise StudioError("The word %s is not in the plan, so its numbers were not saved." % word)
    given = {m: n for m, n in given.items() if n is not None}
    if not given:
        raise StudioError("Give at least one number: comments, taps or emails.")
    if any(n < 0 for n in given.values()):
        raise StudioError("A count cannot be less than zero.")
    try:
        day = date.fromisoformat(week.strip())
    except ValueError:
        raise StudioError("Write the week as a date in it, for example 2027-01-04.")
    if day > _now(brand).date():
        raise StudioError("That week has not started yet.")
    monday = (day - timedelta(days=day.weekday())).isoformat()
    if confirm:
        line = dict({"word": word, "week": monday, "typed_at": _now(brand).isoformat(timespec="seconds")}, **given)
        with open(path(brand, "weekly-numbers.jsonl"), "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    return monday, given


def _total(weeks, measure):
    got = [w[measure] for w in weeks.values() if measure in w]
    return sum(got) if got else None


def _rate(weeks_of_words):
    """(emails, comments) over the weeks where both were typed in. A week with one missing says nothing about a rate."""
    both = [w for weeks in weeks_of_words for w in weeks.values() if "comments" in w and "emails" in w]
    return sum(w["emails"] for w in both), sum(w["comments"] for w in both)


def report(brand, plan):
    """What the typed numbers say, one line per word. Never a rate from a handful of comments."""
    data = numbers(brand)
    if not data:
        return ["No numbers have been typed in yet."]
    out = []
    state = {k["word"]: k["state"] for k in plan["keywords"]}
    for word in sorted(data):
        weeks = data[word]
        said = ", ".join("%s %s" % ("unknown" if _total(weeks, m) is None else _total(weeks, m), m) for m in MEASURES)
        short = [m for m in MEASURES if 0 < sum(m in w for w in weeks.values()) < len(weeks)]
        line = "%s (%s): %s, over %d week%s" % (word, state.get(word, "not in the plan"), said, len(weeks), "" if len(weeks) == 1 else "s")
        if short:
            line += " (%s missing for some weeks)" % " and ".join(short)
        last = [weeks[w].get("comments") for w in sorted(weeks)[-QUIET_WEEKS:]]
        emails, comments = _rate([weeks])
        rest = _rate([d for w, d in data.items() if w != word])
        if state.get(word) == "retired":
            verdict = "already retired."
        elif len(last) == QUIET_WEEKS and not any(n != 0 for n in last):
            verdict = "no comments in its last %d typed weeks. Consider retiring it." % QUIET_WEEKS
        elif comments < ENOUGH:
            verdict = "too few to say."
        else:
            verdict = "%d of %d comments became an email." % (emails, comments)
            if rest[1] < ENOUGH:
                verdict += " Too few on the other words to compare."
            elif emails / comments < 0.5 * rest[0] / rest[1]:
                verdict += " That is under half of what the other words do together (%d of %d). Consider retiring it, or a " \
                           "different giveaway." % rest
            else:
                verdict += " Keep it."
        out.append("%s: %s" % (line, verdict))
    return out + ["These are the numbers typed in, not fetched. \"Too few\" means under %d comments, a rule of thumb." % ENOUGH]


# ----------------------------------------------------------------------------- the command
def _parser():
    ap = argparse.ArgumentParser(prog="factory.py funnel", description="Comment a word, get a message: plan it, check it, "
                                 "approve it, and get the sheets to build and test it. It never signs in or sends anything.")
    sub = ap.add_subparsers(dest="job", metavar="<job>", required=True)

    def add(name, about):
        p = sub.add_parser(name, help=about, description=about)
        p.add_argument("--brand", required=True, help="the brand id; there is no default brand")
        return p
    confirm = "save it; without this it only shows what would be saved"

    add("new", "start a plan from the brand's own offers").add_argument("--tool", choices=sorted(TOOLS), default="")
    add("check", "what would break, and what still needs a yes").add_argument("--json", action="store_true")
    add("review", "every message on one page, with its page code")
    p = add("approve", "record a yes to the exact words on that page")
    p.add_argument("--code", required=True, help="the page code on the page they read")
    p.add_argument("--by", required=True, help="who said yes")
    p.add_argument("--only", default="", help="only these messages, separated by commas")
    add("build", "write the build sheet, the test script and the results sheet")
    p = add("ready", "what still stands in the way of telling people to comment")
    p.add_argument("--word", default="", help="once nothing does, let posts ask people to comment this word")
    p.add_argument("--confirm", action="store_true", help=confirm)
    p = add("post", "record a published post for a word, and what to do about earlier comments")
    p.add_argument("--word", required=True)
    p.add_argument("--post", required=True, help="the link to the published Instagram post")
    p.add_argument("--published", required=True, help="when it went out, for example \"2027-01-04 09:00\"")
    p.add_argument("--watching-from", default="", help="when the automation started watching it")
    p.add_argument("--caught-up", action="store_true", help="the comments from before that were answered by hand")
    p.add_argument("--confirm", action="store_true", help=confirm)
    p = add("retire", "stop using a word")
    p.add_argument("--word", required=True)
    p.add_argument("--confirm", action="store_true", help=confirm)
    p = add("numbers", "type in a week's numbers for a word; with no word, what they say so far")
    p.add_argument("--word", default="")
    p.add_argument("--week", default="", help="any date in that week")
    for measure in MEASURES:
        p.add_argument("--" + measure, type=int)
    p.add_argument("--confirm", action="store_true", help=confirm)
    return ap


def _run(a):
    brand = brands.load(a.brand)
    if a.job == "new":
        plan = new(brand, a.tool)
        print("A plan is started in %s. Everything in it came from the brand's settings; what is still missing:"
              % relative(brand, path(brand, "plan.json")))
        print("\n".join("  - " + p for p in check(brand, plan)["problems"]) or "  nothing")
        if not plan["tool"]:
            print("No tool is chosen yet: GoHighLevel or ManyChat.")
        print(COSTS)
        return 0
    plan = load(brand)
    held = hold_changed_words(brand, plan)
    if held and a.job != "check":
        print("\n".join(held))
    if a.job == "check":
        found = check(brand, plan)
        found["notes"] = held + found["notes"]
        found["waiting"] = [p["title"] for p, _why in waiting(brand, plan)]
        if a.json:
            print(json.dumps(found, indent=2, ensure_ascii=False))
        else:
            for title, rows in (("Fix first:", found["problems"]), ("Waiting for a yes:", found["waiting"]),
                                ("Worth knowing:", found["notes"])):
                if rows:
                    print("\n".join([title] + ["  - " + r for r in rows]))
            if not found["problems"]:
                print("Nothing here would break. Links and files still have to be opened by a person: this cannot see whether they work.")
        return 1 if found["problems"] else 0
    if a.job == "review":
        print(review(brand, plan))
        return 0
    if a.job == "approve":
        keys = approve(brand, plan, a.code, a.by, [k.strip() for k in a.only.split(",") if k.strip()])
        left = len(waiting(brand, plan))
        print("%d approved by %s, for these exact words. %s" % (len(keys), a.by,
              "%d still waiting." % left if left else "Everything is approved. Nothing is built or live yet."))
        return 0
    if a.job == "build":
        written = build(brand, plan)                   # first: it refuses, and then nothing was written
        print("Written, from the approved words only:")
        print("\n".join("  " + relative(brand, p) for p in written))
        print("Nothing is live. Each live change in the build sheet needs its own yes.")
        return 0
    if a.job == "ready":
        left = ready(brand, plan)
        print("\n".join(["Not yet:"] + ["  - " + x for x in left]) if left else
              "Every check, approval, test and gate is done. People can be told to comment.")
        if left or not a.word:
            return 1 if left else 0
        word = _row(plan, a.word)["word"]
        if a.confirm:
            let_posts_ask(brand, plan, word, True)
        print("New posts %s say \"comment %s\"." % ("may now" if a.confirm else "could then", word))
    elif a.job == "numbers" and not a.word:
        print("\n".join(report(brand, plan)))
        return 0
    elif a.job == "numbers":
        monday, given = type_in(brand, plan, a.word, a.week, {m: getattr(a, m) for m in MEASURES}, a.confirm)
        print("%s, week of %s: %s." % (a.word.upper(), monday, ", ".join("%d %s" % (n, m) for m, n in given.items())))
    elif a.job == "post":
        print("\n".join(add_post(brand, plan, a.word, a.post, a.published, a.watching_from, a.caught_up, a.confirm)))
    else:
        print("\n".join(retire(brand, plan, a.word, a.confirm)))
    print("Saved." if a.confirm else "Nothing was saved. Add --confirm once they say yes.")
    return 0


def cli_funnel(args):
    a = _parser().parse_args(args)
    try:
        return _run(a)
    except (StudioError, BrandError) as e:
        print(str(e))
        return 1
    except OSError as e:
        print("A file could not be read or saved (%s). Nothing was sent anywhere." % type(e).__name__)
        return 1
