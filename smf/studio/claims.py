"""claims.py - does a draft agree with everything the person is on record saying? What is decided, and where it stands.

grounding.py asks "is this number in the brand's files?". This asks the other question: does the draft say
something the person says the OPPOSITE of elsewhere, drop a condition they always attach, bring back
something they have taken back, or offer something they do not offer?

    claims.py          positions the person set, the decision log, where one text stands (this file)
    claims_record.py   everything the person said or wrote, as passages that can be searched and quoted
    claims_check.py    the packet their AI judges from, and the check of what it wrote

No AI is called from here. The person's own AI judges; code finds the passages, proves every quote and applies the rules.

POSITIONS live in Studio/positions.json, a short file a person can read. Nothing enters it without their yes and a
source. A retired statement and a service that is not offered are refused by code, on the exact terms saved there,
whether or not a check was ever run.

THE LOG (_state/claims-log.jsonl) only grows. Each entry is tied to a fingerprint of the exact words, so an edit
needs a new check and unchanged words never need a second one. When a person lets something through anyway, that is
written down as their decision with their reason. It is never called a pass, and words that needed one are never
used as evidence for the next draft.

FOR A REGULATED BRAND (health, finance, law) a problem that was FOUND holds the words until the person changes them or
decides: sending and the ready-to-post folder refuse them. A check nobody ran, or one from before an edit, is shown by
the compliance check and holds nothing. For any other brand a problem is shown and nothing is held.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import date, datetime

from smf.posting import state
from smf.posting.ledger import LedgerError
from smf.studio import grounding
from smf.studio.files import StudioError, as_brand, inside, read_json, write_json
from smf.video import gate

POSITIONS = ("Studio", "positions.json")
LOG = "claims-log.jsonl"
KINDS = {"no": "says no to", "retired": "no longer says", "service": "offers", "not-offered": "does not offer",
         "condition": "always adds a condition", "our-file": "whose words a file holds"}
NOT_RUN, STALE, PASSED, BLOCKED, OVERRIDDEN = "not run", "stale", "passed", "blocked", "let through"
WORST_FIRST = (BLOCKED, NOT_RUN, STALE, OVERRIDDEN, PASSED)
BLOCK, ASK = "block", "ask"             # ask: only the person can say
CHECK, YES, OVERRIDE = "check", "yes", "override"
MISSING = {NOT_RUN: "The claims check has not been run on these exact words.",
           STALE: "The words changed after the claims check, so it has to be run again."}

# shortcut: these lists are English. In another language the "may go against it" search is weaker (amounts still
# work), and the packet says so. Add a language's own words here when a brand needs it.
NO = re.compile(r"\b(?:no|not|never|nobody|none|nothing|nor|neither|without|cannot|stop|stopped|avoid|instead of|"
                r"rather than|used to|wrong|myth|mistake|dangerous|harmful|unsafe)\b|\b\w+n't\b", re.IGNORECASE)
CONDITION = re.compile(
    r"\b(?:only (?:if|when|for|after|on|with)|unless|except|as long as|provided|depends|until|at least|at most|be careful|"
    r"not (?:if|when|for|during|before|until|after|on your own)|supervis\w+|if you|"
    r"(?:talk|speak|check|ask|work)(?: first)? (?:to|with) (?:a|an|your|the) \w+)\b", re.IGNORECASE)
_OFFER = re.compile(r"\b(?:we|i|our \w+)\s+(?:now\s+|also\s+)?(?:offer|provide|sell)s?\b|\bbook\s+(?:a|an|your)\b|"
                    r"\bavailable (?:at|from|in) our\b", re.IGNORECASE)


# ----------------------------------------------------------------------------- small helpers
def straight(text):
    return str(text or "").replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')


def sentences(text):
    return [text[a:z].strip() for a, z in grounding._pieces(text)]


def fingerprint(text):
    """The exact words. Line breaks and double spaces are not words."""
    return hashlib.sha256(" ".join(str(text or "").split()).encode("utf-8")).hexdigest()


def regulated(brand):
    return ((brand.data.get("business") or {}).get("regulated") or "none") != "none"


def says(term, text):
    """The term in the text, from the start of a word, as the clip rules match a brand's own terms."""
    return gate._term_pattern(straight(term).strip()).search(straight(text))


# ----------------------------------------------------------------------------- what the person set
def load_positions(brand):
    path = brand.path(*POSITIONS)
    if not os.path.isfile(path):
        return []
    what = "%s's positions file (Studio/positions.json)" % brand.name
    data = read_json(path, what)
    rows = data.get("positions") if isinstance(data, dict) else None
    if not isinstance(rows, list) or data.get("brand") != brand.id:
        raise StudioError("%s is not laid out as it should be, so nothing can be checked against it." % what)
    for row in rows:
        wrong = _position_problem(brand, row)
        if wrong:
            raise StudioError("%s has an entry that cannot be used: %s" % (what, wrong))
    return rows


def _position_problem(brand, p):
    if not isinstance(p, dict) or p.get("kind") not in KINDS:
        return "it is not one of these kinds: %s." % ", ".join(KINDS)
    if not all(isinstance(p.get(k), str) and p[k].strip() for k in ("id", "says", "source", "by")):
        return "it needs the statement itself, a source, and who said yes to it."
    if not all(isinstance(p.get(k, []), list) and all(isinstance(t, str) and t.strip() for t in p.get(k, []))
               for k in ("terms", "must")):
        return "its terms are not a list of words."
    if p["kind"] in ("retired", "not-offered", "condition") and not p.get("terms"):
        return "it needs at least one exact term to look for."
    if p["kind"] == "condition" and not p.get("must"):
        return "it needs the words that have to travel with the claim."
    if p["kind"] == "our-file" and not (inside(brand, p["says"]) and os.path.isfile(inside(brand, p["says"]))):
        return "'%s' is not a file in this brand's folder." % p["says"]
    return ""


def add_position(brand, kind, statement, source, by, terms=(), must=(), now="", confirm=False, today=None):
    """One position, with the person's yes. Without `confirm` nothing is saved: it is what to read back to them."""
    brand = as_brand(brand)
    rows = load_positions(brand)
    n = 1 + max([int(r["id"].rsplit("-", 1)[-1]) for r in rows if r["id"].rsplit("-", 1)[-1].isdigit()] or [0])
    row = {"id": "pos-%03d" % n, "kind": kind, "says": " ".join(str(statement or "").split()),
           "terms": [" ".join(t.split()) for t in terms], "must": [" ".join(t.split()) for t in must],
           "now": " ".join(str(now or "").split()), "source": " ".join(str(source or "").split()),
           "by": " ".join(str(by or "").split()), "on": (today or date.today()).isoformat()}
    wrong = _position_problem(brand, row)
    if wrong:
        raise StudioError("That position cannot be saved: %s" % wrong)
    if confirm:
        write_json(brand.path(*POSITIONS), {"brand": brand.id, "positions": rows + [row]})
    return row


def position_line(p):
    more = [" Looks for: %s." % "; ".join(p["terms"]) if p.get("terms") else "",
            " Must travel with it: %s." % " or ".join(p["must"]) if p.get("must") else "",
            " Now: %s" % p["now"] if p.get("now") else ""]
    return "%s %s: \"%s\"%s (%s; yes from %s, %s)" % (p["id"], KINDS[p["kind"]], p["says"], "".join(more), p["source"],
                                                       p["by"], p.get("on") or "no date")


def services(brand, positions):
    """Every name the brand's services go by, from its settings and from what the person set."""
    names = [o.get("name") for o in brand.data.get("offers") or [] if isinstance(o, dict)]
    for p in positions:
        if p["kind"] == "service":
            names += [p["says"]] + list(p.get("terms") or [])
    return [n for n in names if n]


def refusals(brand, text, positions):
    """What code can say by itself, from the exact terms the person saved: [{"level", "text"}]."""
    out, said = [], sentences(straight(text))
    for p in positions:
        hits = [(s, m) for s in said for m in [next(filter(None, (says(t, s) for t in p.get("terms") or [])), None)] if m]
        if p["kind"] in ("retired", "not-offered"):
            for s, m in hits:
                # "We don't make wedding cakes" names the cakes to say no. Only a "no" in the same breath counts.
                turned_down = NO.search(re.split(r"[,;:]", s[:m.start()])[-1])
                what = ("%s no longer says this" if p["kind"] == "retired" else "%s does not offer this") % brand.name
                out.append({"level": ASK if turned_down else BLOCK, "text": "%s (%s): \"%s\"%s" % (
                    what, p["id"], s, " Now: %s" % p["now"] if p.get("now") else "")})
        elif p["kind"] == "condition" and hits and not any(says(m, text) for m in p["must"]):
            out.append({"level": BLOCK, "text": "This always needs its condition (%s): \"%s\" Add: %s."
                                                % (p["id"], hits[0][0], " or ".join(p["must"]))})
    if any(p["kind"] == "service" for p in positions):          # only once the person has set the exact list
        names = services(brand, positions)
        out += [{"level": ASK, "text": "This seems to offer something that is not on the list of services: \"%s\"" % s}
                for s in said if _OFFER.search(s) and not NO.search(s) and not any(says(n, s) for n in names)]
    return out


# ----------------------------------------------------------------------------- the decision log
def log_path(brand):
    return os.path.join(brand.state_dir, LOG)


def read_log(brand):
    path = log_path(brand)
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            rows = [json.loads(line) for line in f if line.strip()]
        if not all(r["brand"] == brand.id and r["kind"] in (CHECK, YES, OVERRIDE) and isinstance(r["fingerprint"], str)
                   and isinstance(r["reasons"], list) for r in rows):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        raise StudioError("%s's record of claims checks is damaged, so nobody can say what was checked. Nothing was "
                          "changed. Ask your AI assistant to look at it." % brand.name)
    return rows


def append(brand, row):
    row = dict(row, brand=brand.id, at=datetime.now().astimezone().isoformat(timespec="seconds"))
    try:
        state.append_lines(log_path(brand), [row])
    except LedgerError:
        raise StudioError("Another run is writing to this brand's record of claims checks. Wait a moment and try again.")
    return row


# ----------------------------------------------------------------------------- where one text stands
def open_book(brand):
    """The positions and the log, read once for many texts."""
    return load_positions(brand), read_log(brand)


def standing(brand, text, about="", book=None, own=False):
    """{"state", "why", "left", "code"} for these exact words, now. The positions are read fresh each time, so
    something retired this morning stops a post that passed last week.

    `own` is for the words they really said in a clip. Those need no check to back them, and nothing in them is
    refused by code: what they no longer say, or do not offer, is shown and they decide."""
    code = fingerprint(text)
    if not str(text or "").strip():
        return {"state": PASSED, "why": [], "left": [], "code": code}
    positions, log = book or open_book(brand)
    mine = [r for r in log if r["fingerprint"] == code]
    checked = next((r for r in reversed(mine) if r["kind"] == CHECK), None)
    decided = {t: r for r in mine if r["kind"] != CHECK for t in r["reasons"]}
    reasons = refusals(brand, text, positions)
    if own:
        reasons = [dict(r, level=ASK) for r in reasons]
    reasons += checked["reasons"] if checked else []
    left = [r for r in reasons if r["text"] not in decided]
    why = [r["text"] for r in left]
    why += ["%s decided this on %s (\"%s\"): %s" % (d["by"], d["at"][:10], d["why"], r["text"])
            for r in reasons for d in [decided.get(r["text"])] if d]
    if any(r["level"] == BLOCK for r in left) or ((checked or own) and left and regulated(brand)):
        now = BLOCKED
    elif not checked and not own:
        now = STALE if about and any(r["kind"] == CHECK and r.get("about") == about for r in log) else NOT_RUN
    else:
        now = OVERRIDDEN if any(r["level"] == BLOCK for r in reasons) else PASSED
    return {"state": now, "why": why, "left": left, "code": code}


def hold(brand, text):
    """Why these words may not go out yet, or "". Only a regulated brand is ever held, and only by something that was
    found: a check that has not been run is for the compliance check to show, never a reason to stop a post."""
    if not regulated(brand):
        return ""
    try:
        s = standing(brand, text)
    except StudioError as e:
        return str(e)
    return "the claims check holds it: %s" % s["why"][0] if s["state"] == BLOCKED else ""


def decide(brand, code, by, why):
    """The person lets something through. An override when a rule blocked it, a yes when only they could say."""
    brand = as_brand(brand)
    by, why = " ".join(str(by or "").split()), " ".join(str(why or "").split())
    if not by or not why:
        raise StudioError("A decision needs the name of the person who made it and their reason.")
    found = {r["fingerprint"]: r for r in read_log(brand) if r["kind"] == CHECK and len(code) >= 8
             and r["fingerprint"].startswith(code)}
    if len(found) != 1:
        raise StudioError("There is no checked text with the code '%s'. A decision comes after a check." % code)
    row = next(iter(found.values()))
    left = standing(brand, row["text"], own=bool(row.get("own")))["left"]
    if not left:
        raise StudioError("Nothing about these words is waiting for a decision.")
    return append(brand, {"kind": OVERRIDE if any(r["level"] == BLOCK for r in left) else YES, "about": row["about"],
                          "fingerprint": row["fingerprint"], "text": row["text"], "by": by, "why": why,
                          "reasons": [r["text"] for r in left]})
