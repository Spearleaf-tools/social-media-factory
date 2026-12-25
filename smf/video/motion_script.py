"""motion_script.py - the pictures for a script, planned before anyone films it.

    motion plan --brand <id> --batch <name> --script 03

The plan is one file beside the script, `03.pictures.json`. The script itself is never changed.

    {"schema": 1, "brand": "maple-and-main", "batch": "october-week-1", "script": "03", "pictures": [
      {"part": "opening", "for": "5f0c...", "layout": "face", "way": "", "look": "", "seen": "",
       "screen_words": "", "from": "A dense loaf", "to": "is the proof.", "film": "", "source": ""},
      {"part": "line-2", "for": "91ab...", "layout": "screen", "way": "cut-open", "look": "scene",
       "seen": "A loaf sliced in half, the crumb tight at the bottom", "screen_words": "Tight at the base",
       "from": "Cut it open", "to": "at the bottom.", "film": "The cut loaf, close, turned to the window",
       "source": ""}]}

    part          "opening", "line-<n>" or "cta": one row for every part of the script that is spoken, in order
    for           a fingerprint of the words and the editor's column this row was planned for
    layout        "face" (the person, nothing added), or a beat's layout: "screen", "split", "over"
    way, look     names from playbooks/words-to-pictures.md
    seen          one sentence: what the viewer sees. It starts as the script's own `Editor:` line
    screen_words  words to read, 8 at most. They are the script's `On screen:` words where it has any
    from, to      words of that line, quoted: where the picture starts and ends
    film          what the person films for this picture besides the line itself; "" for nothing
    source        a pointer ("fact:<id>") for a figure in the picture that the line does not say

No row holds a copy of the script. READ A PLAN WITH `load`, which puts the script's words, as they are
now, beside each row and groups the rows by how they are filmed:

    from smf.video.motion_script import load
    load(brand, "october-week-1", "03")      -> None when no pictures were planned, otherwise
    {"script": "03", "title": "...", "current": True, "setups": [
      {"style": "talk", "how": "how to set it up, in one or two sentences", "rows": [
        {"part": "line-2", "name": "Line 2", "say": "...", "show": "...", "editor": "...", "on_screen": "...",
         "current": True, "layout": ..., "way": ..., "look": ..., "seen": ..., "screen_words": ...,
         "from": ..., "to": ..., "film": ..., "source": ...}]}]}

`style` and `how` are "" for a script that does not say how it is filmed. `current` is False on a row when
its line changed after the picture was planned, or has no picture planned yet, and on the whole plan when
any row is. `load` reads only. It does not say the plan passes its checks: `check` does.

After filming, `in_clip` finds each picture's words in the finished clip and gives them back as beats,
ready for the clip's own graphics file (motion_plan.py). It lists the ones that were said differently.
"""
from __future__ import annotations

import argparse
import json
import os

from smf import brands
from smf.scripts import ScriptsError
from smf.scripts import brief as B
from smf.scripts import manifest as SM
from smf.scripts import menu
from smf.scripts import paths as P
from smf.scripts import teleprompter as T
from smf.studio.files import as_brand, read_json, write_json
from smf.video.common import stream_of, tokens_of

FACE = "face"
CHOICES = ("layout", "way", "look", "seen", "screen_words", "from", "to", "film", "source")


# ----------------------------------------------------------------------------- the script and its plan
def _script(brand, batch, script_id):
    """(its record, the parsed script, [(key, part)] for every spoken part)."""
    entry = SM.find(SM.load(brand, batch), script_id)
    text = SM.script_text(brand, batch, entry)
    brief = B.parse(text) if text is not None else None
    if brief is None or brief.unwritten or entry["status"] in ("pitched", SM.CUT):
        raise ScriptsError("Script %s has not been written yet, so there are no lines to plan pictures for." % entry["id"])
    parts = [(key, part) for key, part in B.sections(brief) if B.is_filled(part.say)]
    if len(dict(parts)) != len(parts):
        raise ScriptsError("Two parts of script %s have the same number. Number each line once first." % entry["id"])
    return entry, brief, parts


def _name(key):
    return B.place(key)[0].upper() + B.place(key)[1:]


def _in_order(plan):
    """Every row of a loaded plan, in the order the script is said."""
    def place(row):
        n = row["part"].partition("-")[2]
        return int(n) if n else -1 if row["part"] == "opening" else 1000
    return sorted((r for s in plan["setups"] for r in s["rows"]), key=place)


def plan_path(brand, batch, script_id):
    return P.file_in_batch(brand, batch, "%s.pictures.json" % script_id)


def _read(brand, batch, script_id):
    """{part: row} as saved, or None when nothing was planned."""
    path = plan_path(brand, batch, script_id)
    if not os.path.isfile(path):
        return None
    what = "The picture plan for script %s" % script_id
    plan = read_json(path, what)
    rows = plan.get("pictures") if isinstance(plan, dict) else None
    if not isinstance(rows, list) or not all(isinstance(r, dict) and all(isinstance(v, str) for v in r.values())
                                             and r.get("part") for r in rows):
        raise ScriptsError("%s is not in the expected shape. Nothing was changed. Ask your AI to repair it." % what)
    if (plan.get("brand"), plan.get("batch"), plan.get("script")) != (brand.id, batch, script_id):
        raise ScriptsError("%s says it belongs to another script. Nothing was changed." % what)
    if len({r["part"] for r in rows}) != len(rows):
        raise ScriptsError("%s plans the same part twice. Keep one row for each." % what)
    return {r["part"]: r for r in rows}


def _mark(part):
    return B.text_sha("\n".join((part.say, part.editor, part.on_screen)))


def load(brand, batch, script_id):
    """The plan beside the script's own words, grouped by filming setup. The shape is at the top of this file."""
    brand = as_brand(brand)
    entry, brief, _parts = _script(brand, batch, script_id)
    saved = _read(brand, batch, entry["id"])
    if saved is None:
        return None
    how = {s["name"]: s["setup"] for s in menu.styles()}
    setups = []
    for style, parts in B.setups(brief):
        rows = []
        for key, part in parts:
            row = saved.get(key, {})
            rows.append(dict({c: row.get(c, "") for c in CHOICES}, part=key, name=_name(key), say=T.strip_markings(part.say),
                             show=part.show, editor=part.editor, on_screen=part.on_screen,
                             current=row.get("for") == _mark(part) and bool(row.get("layout"))))
        setups.append({"style": style, "how": how.get(style, ""), "rows": rows})
    return {"script": entry["id"], "title": entry.get("title") or brief.title,
            "current": all(r["current"] for s in setups for r in s["rows"]), "setups": setups}


# ----------------------------------------------------------------------------- starting one, and keeping up with the script
def _quote(words, said, last=False):
    """The first (or last) words of a line, as few as it takes to be said only once in the whole script."""
    for n in range(3, len(words)):
        text = " ".join(words[-n:] if last else words[:n])
        want = tokens_of(text, keep_numbers=True)
        if want and sum(said[i:i + len(want)] == want for i in range(len(said))) == 1:
            return text
    return " ".join(words)


def _fresh(key, part, said):
    words = T.strip_markings(part.say).split()
    planned = part.editor or (part.on_screen and key != "opening")      # the opening's words are its own card
    return {"part": key, "for": _mark(part), "layout": "" if planned else FACE, "way": "", "look": "",
            "seen": part.editor, "screen_words": part.on_screen if key != "opening" else "",
            "from": _quote(words, said), "to": _quote(words, said, last=True), "film": "", "source": part.source}


def start(brand, batch, script_id):
    """Write the plan, or bring it up to date with the script. A row whose line has not changed is kept as it is.
    Where the line changed, the ideas are kept and the layout is asked for again. Returns (is it new, what changed)."""
    brand = as_brand(brand)
    entry, _brief, parts = _script(brand, batch, script_id)
    saved, changed, rows = _read(brand, batch, entry["id"]), [], []
    said = tokens_of(" ".join(T.strip_markings(part.say) for _key, part in parts), keep_numbers=True)
    for key, part in parts:
        row, old = _fresh(key, part, said), (saved or {}).get(key)
        if old and old.get("for") == row["for"]:
            row = old
        elif old and old.get("layout") != FACE:
            kept = {c: old[c] for c in ("way", "look", "film") if old.get(c)}
            row.update(kept, layout="", seen=part.editor or old.get("seen", ""))
            changed.append("%s changed since its picture was planned. Look at the picture again and choose its layout."
                           % _name(key))
        rows.append(row)
    for key, old in (saved or {}).items():
        if key not in dict(parts):
            changed.append("%s is no longer in the script, so its picture is out of the plan%s." % (
                _name(key), " (it was: %s)" % old["seen"] if old.get("seen") else ""))
    if saved is None or rows != list(saved.values()):
        write_json(plan_path(brand, batch, entry["id"]), {"schema": 1, "brand": brand.id, "batch": batch,
                                                          "script": entry["id"], "pictures": rows})
    return saved is None, changed


# ----------------------------------------------------------------------------- the check
def check(brand, batch, script_id):
    """{"problems", "notes"} for a plan, in plain sentences. No problems means it can be filmed from."""
    from smf.scripts import validate as V
    from smf.studio import journal
    from smf.studio.lint import Rules
    from smf.studio.render import free
    from smf.video import motion_plan as MP
    brand = as_brand(brand)
    entry, _brief, parts = _script(brand, batch, script_id)
    saved = _read(brand, batch, entry["id"])
    if saved is None:
        raise ScriptsError("No pictures are planned for script %s yet, so there was nothing to check. That is not a pass."
                           % entry["id"])
    rules, problems, notes, pictures = Rules.for_brand(brand), [], [], []
    problems += ["%s is planned, and the script has no such part." % _name(key) for key in saved if key not in dict(parts)]
    for key, part in parts:
        row, name = saved.get(key), _name(key)
        if row is None or row.get("for") != _mark(part):
            problems.append("%s changed after the pictures were planned. Run the plan again." % name)
            continue
        unknown = sorted(set(row) - set(CHOICES) - {"part", "for"})
        if unknown:
            problems.append("%s: \"%s\" is not something a picture can have." % (name, "\", \"".join(unknown)))
        layout, seen, shown = (row.get(k, "").strip() for k in ("layout", "seen", "screen_words"))
        if layout not in (FACE,) + MP.LAYOUTS:
            problems.append("%s: choose its \"layout\": \"face\" for the person with nothing added, or one of %s."
                            % (name, ", ".join(MP.LAYOUTS)))
            continue
        if layout == FACE:
            if part.editor or (part.on_screen and key != "opening"):
                problems.append("%s: the script has the editor put something on screen here, and the plan shows only the "
                                "person. Plan the picture, or take it out of the script." % name)
            continue
        pictures.append(row)
        if not seen:
            problems.append("%s: say what is seen, in one sentence (\"seen\")." % name)
        for what, allowed in (("way", free.WAYS), ("look", free.LOOKS)):
            if row.get(what) not in allowed:
                problems.append("%s: its \"%s\" has to be a name from playbooks/words-to-pictures.md: %s."
                                % (name, what, ", ".join(allowed)))
        if len([w for w in shown.split() if any(c.isalnum() for c in w)]) > MP.MOST_WORDS:
            problems.append("%s: more than %d words on screen. Cut them down%s." % (
                name, MP.MOST_WORDS, " in the script" if part.on_screen else ""))
        if part.on_screen and key != "opening" and shown != part.on_screen:
            problems.append("%s: the script says the words on screen are \"%s\". Use those, or change the script first."
                            % (name, part.on_screen))
        words = T.strip_markings(part.say).split()
        try:
            first, last, _cues = MP._place(row, words, stream_of(words, keep_numbers=True))
            if last - first + 1 > MP.LONGEST * V.FAST_PACE:
                notes.append("%s: that picture is up for longer than %g seconds even for a fast talker. Quote a shorter "
                             "stretch of the line." % (name, MP.LONGEST))
        except MP._Anchor as e:
            problems.append("%s: %s" % (name, e))
        # A drawn figure is a claim too, so what is seen is held to the same numbers as what is read.
        texts = [t for t in (shown, seen if V.states_a_fact(seen) else "") if t]
        problems += ["%s: %s" % (name, p) for p in MP._word_problems(brand, texts, T.strip_markings(part.say), row.get("source"))]
        for text in (shown, seen, row.get("film", "")):
            for f in V._brand_rule_findings(name, text, rules, False) if text else []:
                if f.severity == "ERROR":
                    problems.append(f.detail)
                elif f.rule == "needs-sign-off":
                    notes.append(f.detail)
    for leaked in journal.private_overlap(brand, "\n".join(r.get(k, "") for r in pictures for k in ("seen", "screen_words", "film"))):
        problems.append("The plan repeats words from a private journal entry (%s). Take them out." % leaked)
    for what, into in (("way", problems), ("look", notes)):     # one look can be the brand's own style; one way is a habit
        into += MP.too_often([r.get(what) for r in pictures], what)
    return {"problems": problems, "notes": notes}


# ----------------------------------------------------------------------------- after filming
def in_clip(brand, batch, script_id, recording, clip_id):
    """Each planned picture found in a finished clip by its quoted words.

    {"beats": [{"from", "to", "layout", "way", "look", "screen_words", "source"}], "placed": [(name, seconds)],
     "said_differently": [sentence]}. The beats have no "html" yet: that is designed from here."""
    from smf.video import motion_plan as MP
    brand = as_brand(brand)
    plan = load(brand, batch, script_id)
    if plan is None or not plan["current"]:
        raise ScriptsError("The pictures for this script are not planned, or the script changed since. Run the plan first.")
    rows = [r for r in _in_order(plan) if r["layout"] != FACE]
    _clip, words = MP._Recording(brand, recording).clip(clip_id)
    stream = stream_of([w["word"] for w in words], keep_numbers=True)
    out = {"beats": [], "placed": [], "said_differently": []}
    for row in rows:
        beat = {k: row[k] for k in ("from", "to", "layout", "way", "look", "screen_words", "source") if row[k]}
        try:
            first, _last, _cues = MP._place(beat, words, stream)
        except MP._Anchor as e:
            out["said_differently"].append("%s was said differently: %s" % (row["name"], e))
            continue
        out["beats"].append(beat)
        out["placed"].append((row["name"], words[first]["start"]))
    return out


# ----------------------------------------------------------------------------- the command
def _show(plan):
    print("Script %s, %s" % (plan["script"], plan["title"]))
    for row in _in_order(plan):
        print("  %s: \"%s\"" % (row["name"], row["say"]))
        if row["layout"] == FACE:
            print("      the person, nothing added")
        else:
            print("      picture (%s): %s%s" % (", ".join(x for x in (row["layout"], row["way"], row["look"]) if x) or "not chosen yet",
                                               row["seen"] or "not written yet",
                                               ". Words: \"%s\"" % row["screen_words"] if row["screen_words"] else ""))
    print("What to film, one setup at a time:")
    for s in plan["setups"]:
        print("  %s%s" % (s["style"][:1].upper() + s["style"][1:] or "The way you usually film", ": " + s["how"] if s["how"] else ""))
        for row in s["rows"]:
            print("    - %s: %s%s" % (row["name"], row["show"], " Also film: %s" % row["film"] if row["film"] else ""))


def cli(args):
    ap = argparse.ArgumentParser(prog="factory.py motion plan", description="Plan a script's pictures before filming.")
    ap.add_argument("--brand", required=True, help="which brand this is for (there is no default)")
    ap.add_argument("--batch", required=True, help="the batch's name")
    ap.add_argument("--script", required=True, help="the script's number, for example 03")
    ap.add_argument("--recording", default="", help="after filming: the recording's folder name")
    ap.add_argument("--clip", default="", help="after filming: the clip this script became, for example A1")
    a = ap.parse_args(args)
    brand = brands.load(a.brand)
    if bool(a.recording) != bool(a.clip):
        raise ScriptsError("To find the pictures in a finished clip, give both the recording and the clip.")
    if a.recording:
        found = in_clip(brand, a.batch, a.script, a.recording, a.clip)
        for name, at in found["placed"]:
            print("  %s: its picture starts at %.1f seconds" % (name, at))
        for sentence in found["said_differently"]:
            print("  " + sentence)
        if not found["beats"]:
            print("None of the planned pictures were found in this clip.")
            return 1
        print("The beats to design from:")
        print(json.dumps(found["beats"], indent=2, ensure_ascii=False))
        return 0
    new, changed = start(brand, a.batch, a.script)
    result = check(brand, a.batch, a.script)
    plan = load(brand, a.batch, a.script)
    _show(plan)
    for sentence in changed + result["notes"]:
        print("  note: " + sentence)
    for problem in result["problems"]:
        print("  %s: %s" % ("to fill in" if new else "to fix", problem))
    print("The plan is the file %s.pictures.json beside the script. %s" % (
        plan["script"], "Fill it in and run this again." if result["problems"] else "It is complete."))
    return 0 if new or not result["problems"] else 1
