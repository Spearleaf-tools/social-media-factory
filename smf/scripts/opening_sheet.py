"""opening_sheet.py - a few example first lines to borrow a SHAPE from, and whether that helps. A trial.

OFF unless the brand's settings say `scripts.hook_sheet: true`. It never stops a batch: a source that cannot be
read is named and left out, and the check for copied lines only ever warns.

    sheet_text(brand, idea)   up to six examples: the brand's own posted first lines with their results, first lines
                              the person saved in their library, and shapes from playbooks/hooks.md
    verdict(brand)            did scripts written with the sheet do better? Often the answer is "too early to tell"

The idea decides which examples come up, so a batch does not lean on the same few and asking twice gives the same
sheet. No shape appears twice, and a short sheet stays short: nothing is added to fill it.
"""
from __future__ import annotations

import os
import random
import re
import textwrap
from collections import defaultdict

from smf.scripts import audit as A
from smf.scripts import brief as B
from smf.scripts import manifest as M
from smf.scripts import paths as P
from smf.studio import craft_library
from smf.studio.files import StudioError, as_brand, read_text

PLAYBOOK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "playbooks", "hooks.md")
EACH = 2                        # examples from each of the three places
ENOUGH = 12                     # scripts with results on EACH side before the sheet is judged
MEASURES = ("held_3s", "views")     # the number an opening moves most comes first
SHUFFLES = 2000
BY_CHANCE = 5                   # in 100: a gap that luck makes more often than this is not called a difference
UNREADABLE = (StudioError, OSError, ValueError)


# ----------------------------------------------------------------------------- the three places
def shapes():
    """The spoken shapes in the playbook: [{"shape", "frame", "line"}]. `line` is one of its made-up examples."""
    text = read_text(PLAYBOOK)[0].partition("## A. Spoken hooks")[2].partition("\n## ")[0]
    out = []
    for block in re.split(r"(?m)^(?=\*\*\d+\. )", text)[1:]:
        flat = " ".join(block.split())
        name, frame = re.match(r"\*\*\d+\. (.+?)\*\*", flat), re.search(r"`([^`]+)`", flat)
        line = re.search(r'(?:- |Said: )"([^"]+)"', flat)
        if name and frame and line:
            out.append({"shape": name.group(1), "frame": frame.group(1), "line": line.group(1)})
    return out


def posted(brand):
    """(every script of this brand that has published numbers, what could not be read)."""
    brand, rows, notes = as_brand(brand), [], []
    for batch in P.list_batches(brand):
        try:
            data = M.load(brand, batch)
            archive, trouble = A.read_archive(brand, batch, data)
            notes += [n for n in trouble if n not in notes]
            for e in data["scripts"]:
                numbers = dict(archive.get(e["id"], {}), **(e.get("numbers") or {}))
                if numbers and e["status"] != M.CUT:
                    text = M.script_text(brand, batch, e)
                    rows.append({"batch": batch, "id": e["id"], "numbers": numbers, "sheet": bool(e.get("hook_sheet")),
                                 "shape": e.get("hook_pattern") or "", "line": B.parse(text).opening.say if text else ""})
        except UNREADABLE as e:
            notes.append("The batch '%s' was left out. %s" % (batch, e))
    return rows, notes


def _results(numbers):
    return ", ".join("%s %s" % (A._fmt(numbers[m]), A.MEASURE_WORDS[m]) for m in ("views", "held_3s") if m in numbers) or "No views saved"


def _own(brand, notes):
    rows, trouble = posted(brand)
    notes += trouble
    views = [r["numbers"]["views"] for r in rows if "views" in r["numbers"]]
    if not rows:
        notes.append("None of %s's own scripts has results saved yet, so none is shown." % brand.name)
    elif len(views) < A.MIN_SCRIPTS:
        notes.append("Only %d of %s's own scripts have views saved: too few to mean anything. Read those results as facts "
                     "about one video, not as proof of a shape." % (len(views), brand.name))
    else:
        usual = A.typical(views)
        notes.append("%s's usual is %s views (the middle of %d scripts). Its own lines here did at least that. One "
                     "video's result is as much its subject as its opening." % (brand.name, A._fmt(usual), len(views)))
        rows = [r for r in rows if r["numbers"].get("views", -1) >= usual]
    return [dict(r, source="%s's own script %s in the batch '%s'. %s" % (brand.name, r["id"], r["batch"], _results(r["numbers"])))
            for r in rows if r["line"] and r["shape"]]


def _saved():
    return [dict(h, source="saved in the library: %s" % (", ".join(x for x in (h["by"], h["link"]) if x) or "no name given"))
            for h in craft_library.hooks()]


def _playbook():
    return [dict(s, source="playbooks/hooks.md. The line is a made-up example") for s in shapes()]


# ----------------------------------------------------------------------------- the sheet
def examples(brand, idea):
    """(up to six examples, notes)."""
    brand, rng, seen, out, notes = as_brand(brand), random.Random(" ".join(idea.lower().split())), set(), [], []
    for what, read in (("own results", lambda: _own(brand, notes)), ("library", _saved), ("playbook", _playbook)):
        try:
            rows = read()
        except UNREADABLE as e:
            notes.append("The %s could not be read, so nothing from there is shown. %s" % (what, e))
            continue
        rng.shuffle(rows)
        taken = 0
        for r in rows:
            if taken < EACH and r["shape"].lower() not in seen:
                seen.add(r["shape"].lower())
                out.append(r)
                taken += 1
    return out, notes


def sheet_text(brand, idea):
    brand = as_brand(brand)
    found, notes = examples(brand, idea)
    out = ["Example first lines for \"%s\". Borrow a shape or none, never the words, a claim or a number." % idea,
           "Start from what %s really said, then the picture. A shape comes last, and only if it suits both." % brand.name]
    for n, r in enumerate(found, 1):
        out += ["", "%d. \"%s\"" % (n, textwrap.shorten(r["line"], 200, placeholder=" ...")), "   Shape: %s" % r["shape"]]
        out += ["   Frame: %s" % r["frame"]] if r.get("frame") else []
        out += ["   From: %s" % r["source"]]
    return "\n".join(out + [""] + ["note: %s" % n for n in notes])


# ----------------------------------------------------------------------------- does it help?
def _against_usual(rows, measure):
    """Each script's number divided by its own batch's middle one, as (with the sheet, without). Only batches that
    hold both kinds count: otherwise a good month would look like a good sheet."""
    batches, used, plain = defaultdict(list), [], []
    for r in rows:
        if measure in r["numbers"]:
            batches[r["batch"]].append(r)
    for group in batches.values():
        middle = A.typical([r["numbers"][measure] for r in group])
        if middle > 0 and len({r["sheet"] for r in group}) == 2:
            for r in group:
                (used if r["sheet"] else plain).append(r["numbers"][measure] / middle)
    return used, plain


def _luck(used, plain):
    """How often, in 100, shuffling the scripts at random gives a gap at least this big."""
    gap, both, rng, hits = abs(A.typical(used) - A.typical(plain)), used + plain, random.Random(0), 0
    for _ in range(SHUFFLES):
        rng.shuffle(both)
        hits += abs(A.typical(both[:len(used)]) - A.typical(both[len(used):])) >= gap - 1e-9
    return 100.0 * hits / SHUFFLES


def verdict(brand):
    """One plain sentence or two for the audit's notes."""
    rows, notes = posted(brand)
    missing = " Not counted: %s" % " ".join(notes) if notes else ""
    sides = [(m,) + _against_usual(rows, m) for m in MEASURES]
    ready = next((s for s in sides if min(len(s[1]), len(s[2])) >= ENOUGH), None)
    if ready is None:
        _m, used, plain = max(sides, key=lambda s: min(len(s[1]), len(s[2])))
        return ("The opening sheet: too early to tell. In batches that hold both kinds, %d script(s) written with it and %d "
                "without have results. It takes %d of each.%s" % (len(used), len(plain), ENOUGH, missing))
    measure, used, plain = ready
    luck = _luck(used, plain)
    better = A.typical(used) > A.typical(plain)
    said = ("no clear difference" if luck > BY_CHANCE else
            "scripts written with it did %s" % ("better" if better else "worse"))
    return ("The opening sheet: %s. By %s, against their own batch's usual: %.2f times with it (%d scripts), %.2f times "
            "without (%d). Luck alone gives a gap this big about %d times in 100.%s"
            % (said, A.MEASURE_WORDS[measure], A.typical(used), len(used), A.typical(plain), len(plain), round(luck), missing))
