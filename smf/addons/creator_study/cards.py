"""cards.py - the notes on every video, read together across every study of ONE brand.

A finished breakdown is a card. Its address is `<study name>/vNN`. `formula` counts inside one study; this counts
across all of them, with the winners beside the rest, because what both sides share explains nothing.
"""
from __future__ import annotations

import os
import re

from smf.addons.creator_study import pattern, study
from smf.research import numbers, store

ENOUGH = 25                    # fewer cards than this and a count is a note, not a pattern
LAYOUTS = tuple(option for key in pattern.PICTURE_KINDS for option in pattern.KINDS[key][1])


def _words(text):
    return re.findall(r"\w+", str(text or "").lower())


def read_all(brand):
    """({address: card}, what was left out). A video studied twice is one card, from the newest study."""
    brand = store.as_brand(brand)
    cards, links = {}, set()
    left = {"unfinished": 0, "aside": 0, "twice": 0, "unreadable": []}
    for folder in store.list_runs(brand, study.JOB):
        name = os.path.basename(folder)
        try:
            _folder, _rec, videos, choices = study.open_study(brand, name)
            good, _problems, _hints = pattern.notes_of(brand, folder, videos, choices)
            laid_out = len(study.studied(folder, videos, choices))
        except (store.ResearchError, KeyError, TypeError, ValueError, AttributeError):
            left["unreadable"].append(name)        # one damaged study must not hide the others, and it is named
            continue
        left["unfinished"] += laid_out - len(good)
        left["aside"] += len(choices["aside"])
        for v in videos:
            if v["video"] not in good:
                continue
            link, score = v.get("url"), v.get("outlier_score")
            if link and link in links:
                left["twice"] += 1
                continue
            links.add(link)
            cards["%s/%s" % (name, v["video"])] = {
                "link": link or "no link", "account": v.get("creator") or "account not known", "score": score,
                "winner": score is not None and score >= numbers.OUTLIER_AT, "paid": bool(v.get("likely_paid")),
                "note": good[v["video"]][0]}
    return cards, left


def _fits(note, asked, layout):
    has = _words(pattern.extra(note, "topic"))
    return (all(any(h.startswith(w) for h in has) for w in asked)
            and (not layout or layout in [note[key] for key in pattern.PICTURE_KINDS]))


def _counts(cards, won, rest):
    """Each choice, with how many winners and how many of the others have it. "Not seen" is left out of both totals."""
    good, rows = {a: (c["note"],) for a, c in cards.items()}, []
    for key, (label, _options) in pattern.KINDS.items():
        w, r = dict(pattern._tally(good, won, key)), dict(pattern._tally(good, rest, key))
        for value in sorted(set(w) | set(r), key=lambda x: (-w.get(x, 0), -r.get(x, 0), x)):
            rows.append(["%s: %s" % (label, value), "%d of %d" % (w.get(value, 0), sum(w.values())),
                         "%d of %d" % (r.get(value, 0), sum(r.values()))])
    return store.md_table(["", "Winners", "The other videos"], rows)


def page(brand, topic="", layout=""):
    """What keeps winning across every study of this brand, counted, then the cards themselves. Text to read."""
    everything, left = read_all(brand)
    asked = _words(topic)
    cards = {a: c for a, c in everything.items() if _fits(c["note"], asked, layout)}
    won = [a for a, c in cards.items() if c["winner"]]
    rest = [a for a, c in cards.items() if c["score"] is not None and not c["winner"]]
    out = ["Looked at %d video(s) from %d account(s). %d of them were winners (%g times their account's usual views, or "
           "more)." % (len(cards), len({c["account"] for c in cards.values()}), len(won), numbers.OUTLIER_AT)]
    if asked or layout:
        out.append("These are the ones that match, out of %d studied in all." % len(everything))
    no_topic = sum(not pattern.extra(c["note"], "topic") for c in everything.values()) if asked else 0
    for count, says in ((no_topic, "have no topic written, so a search by topic cannot find them"),
                        (len(cards) - len(won) - len(rest), "could not be scored, so they are in neither column"),
                        (left["unfinished"], "left out: their notes are not finished"),
                        (left["aside"], "left out: set aside in their study"),
                        (left["twice"], "left out: the same video is in a newer study")):
        if count:
            out.append("NOTE: %d %s." % (count, says))
    if left["unreadable"]:
        out.append("NOTE: could not be read, so nothing in them is counted: %s." % ", ".join(left["unreadable"]))
    if len(cards) < ENOUGH:
        out.append("TOO FEW TO SEE A PATTERN: %d, and it takes about %d. Read them one by one, not as what works."
                   % (len(cards), ENOUGH))
    if not cards:
        return "\n".join(out)
    if won:
        out += ["", _counts(cards, won, rest), "",
                "These are counts, not rates: they cover the videos somebody chose to study, not everything these "
                "accounts posted. What both columns share explains nothing."]
    else:
        out.append("None of these is a winner, so there is nothing to count yet.")
    out += ["", "The cards, best first:"]
    for a in sorted(cards, key=lambda a: (cards[a]["score"] is None, -(cards[a]["score"] or 0), a)):
        c = cards[a]
        out += ["- %s: %s%s%s, %s, %s" % (a, "no score" if c["score"] is None else "%sx" % c["score"],
                                          " WINNER" if c["winner"] else "", " (likely paid reach)" if c["paid"] else "",
                                          c["account"], c["link"]),
                "    topic: %s" % (pattern.extra(c["note"], "topic") or "not written"),
                "    missed: %s" % (pattern.extra(c["note"], "missed") or "not written")]
    out += ["", "A card teaches the topic and the shape. Never use its words, its title or its examples."]
    return "\n".join(out)
