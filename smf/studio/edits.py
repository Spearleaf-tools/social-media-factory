"""edits.py - what a person changed in the drafts, kept as before and after, for whoever writes next.

    from smf.studio import edits
    edits.record(brand, "script", "batch week 1, script 01", before, after)     a person's own change was just saved
    edits.latest(brand)                                                         the newest changes, newest first
    edits.lines(edits.latest(brand))                                            the same, as lines to read

THE FILE: their-edits.jsonl in the brand's _state folder, one line added per saved change, never rewritten.

Only the paths a person's own hands go through call `record`: words changed on the review page, on the board and in
Mission Control. A rewrite by the AI is not a lesson. Neither is a file changed outside those pages, because nobody
can tell who changed it.

Each line holds the whole piece, before and after. Reading joins one person's saves in a row on one piece into one
change (the prompter saves while they type), drops a change they undid, and gives only the lines that differ. They are
shown as they are. Nothing here describes, sums up or scores how somebody writes.
"""
from __future__ import annotations

import difflib
import json
import os
from datetime import datetime, timezone

from smf.studio import journal
from smf.studio.files import as_brand

FILE = "their-edits.jsonl"
MOST = 12           # shortcut: counts changes, not their length; add a length limit if whole rewrites crowd a contract
KEYS = ("at", "kind", "piece", "before", "after")
TITLE = "What they changed in earlier drafts"
RULE = ("The person changed these drafts themselves. Newest first, exactly as they are. Write the way the \"After\" side "
        "reads. They are about other pieces, so take no fact, number, name or story from them.")


def _said(text):
    """The lines that hold words. Blank lines and spacing are not a change."""
    return "\n".join(" ".join(line.split()) for line in str(text or "").splitlines() if line.strip())


def record(brand, kind, piece, before, after):
    """Keep one change a person made. Their words are saved already, so whatever goes wrong here stops nothing."""
    try:
        before, after = _said(before), _said(after)
        if before == after:
            return
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        line = json.dumps(dict(zip(KEYS, (now, kind, piece, before, after))), ensure_ascii=False) + "\n"
        os.makedirs(brand.state_dir, exist_ok=True)
        with open(os.path.join(brand.state_dir, FILE), "a", encoding="utf-8", newline="\n") as f:
            f.write(line)
    except Exception:                                           # never the reason a person's own words are refused
        pass


def _kept(brand):
    """Every line that can be read, oldest first. A missing file is none, and a damaged line is passed over."""
    out = []
    try:
        with open(os.path.join(brand.state_dir, FILE), "r", encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                if isinstance(row, dict) and all(isinstance(row.get(k), str) for k in KEYS):
                    out.append(row)
    except OSError:
        pass
    return out


def _differ(before, after):
    """(the lines that were changed or taken out, the lines that stand there now)."""
    a, b, old, new = before.split("\n"), after.split("\n"), [], []
    for what, a1, a2, b1, b2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if what != "equal":
            old += a[a1:a2]
            new += b[b1:b2]
    return "\n".join(old), "\n".join(new)


def latest(brand, most=MOST):
    """[{"at", "kind", "piece", "before", "after"}], newest first: only the lines that differ. One that repeats a private
    journal entry is left out, as it is everywhere a writer reads."""
    brand = as_brand(brand)
    standing = []
    for row in _kept(brand):
        was = next((s for s in reversed(standing) if (s["kind"], s["piece"], s["after"])
                    == (row["kind"], row["piece"], row["before"])), None)
        if was:                                                 # carried on from words they had already changed
            standing.remove(was)
            row = dict(row, before=was["before"])
        if row["before"] != row["after"]:                       # the same again: they undid it
            standing.append(row)
    out = []
    for row in reversed(standing):
        if len(out) == most:
            break
        before, after = _differ(row["before"], row["after"])
        if not journal.private_overlap(brand, before + "\n" + after):
            out.append(dict({k: row[k] for k in KEYS}, before=before, after=after))
    return out


def lines(changes):
    """The changes as lines to read. Nothing at all when there are none."""
    out = [RULE] if changes else []
    for n, c in enumerate(changes, 1):
        out += ["", "%d. A %s (%s), %s" % (n, c["kind"], c["piece"], c["at"][:10]),
                "Before:", c["before"] or "(nothing: they added this)", "After:", c["after"] or "(they took it out)"]
    return out
