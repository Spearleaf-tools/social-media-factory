"""pattern.py - the notes on each video, and what repeats across them.

The assistant LOOKS at a video's stills and fills its breakdown.json. Code cannot tell whether a reading of
a picture is right, so it checks what it can: every still sheet is named as opened, every time is inside
the video, no part is empty, and a study done from words alone says so and claims nothing about pictures.

What repeats is COUNTED here, never described from memory. The assistant then writes the shape to borrow
(shape.json), naming the videos each step was seen in, and the count comes from those names.
"""
from __future__ import annotations

import os
import re

from smf.addons.creator_study import study
from smf.addons.creator_study.study import FILL
from smf.research import numbers, store
from smf.scripts import menu

NOT_SEEN = "not seen"
CHANGING_PICTURE = "the picture keeps changing"
OTHER = "other: "
# What is counted. One choice each, or "other: " and a few words. `made_as` uses the script menu's own names,
# so the shape can be handed to a batch of that type.
KINDS = {
    "opens_on": ("How it opens", ("the result", "the problem", "a question", "a claim", "a number", "a thing being done",
                                  "a story", "something odd")),
    "made_as": ("What kind of video it is", tuple(menu.names()) + ("acted scene", "two people talking")),
    "camera": ("What the camera does", ("stays still", "held in the hand", "moves in and out", "changes with every cut",
                                        "is only a screen")),
    "keeps_watching": ("What keeps people watching", ("a result held back", "a question left open", "a list being counted",
                                                      "steps to follow", CHANGING_PICTURE, "nothing clear")),
    "ends_on": ("How it ends", ("asks for a comment", "asks for a follow", "asks for a save or a send",
                                "points to something to get or buy", "leads back to the opening",
                                "stops when the point is made")),
}
# Free words, for searching across studies (cards.py). Optional: notes made before these existed have none of them.
EXTRAS = {"topic": "the topic", "angle": "the angle", "sound": "what the sound does", "missed": "what it missed"}
PICTURE_KINDS = ("made_as", "camera")                     # cannot be answered from words alone
_NEVER_SAY = re.compile(r"\b(?:always|never|every (?:single )?(?:video|one|time)|all of (?:them|the videos))\b", re.I)


def _path(folder, video, name):
    return os.path.join(study.video_dir(folder, video), name)


# ----------------------------------------------------------------------------- the empty notes
def blank(video, words):
    from smf.research.video_miner import said_between
    out = {"video": video["video"], "link": video.get("url") or "",
           "_how": "Open every picture in this video's pictures folder, then fill this in from what you SEE and from "
                   "words.json. looked_at: the names of the pictures you opened. If you cannot see pictures, set "
                   "words_only to true, leave looked_at empty and write \"%s\" for every part about the picture. For "
                   "the five counted parts pick one from _choices, or write \"%sa few words\"." % (NOT_SEEN, OTHER),
           "_choices": {k: list(options) for k, (_name, options) in KINDS.items()},
           "looked_at": [], "words_only": False,
           "opening": {"seen": FILL, "written": FILL,
                       "said": said_between(words, 0, study.OPENING_SECONDS) or "nothing is said"},
           "beats": [{"from": 0, "to": 0, "what": FILL, "does": FILL, "camera": FILL, "on_screen": FILL}],
           "cuts_seen": FILL, "ending": FILL}
    out.update({k: FILL for k in KINDS})
    out.update({"one_person_can_film_it": FILL, "needs": FILL,
                "theirs": [FILL], "_theirs": "Every claim, number, story, result, product and name in it that belongs to "
                                             "this creator, one short line each. An empty list if there is none.",
                "why_it_probably_worked": FILL, "_why": "Your opinion, in a sentence or two. The page says it is one."})
    out.update({k: FILL for k in EXTRAS})
    out["_extras"] = ("In your own words, never theirs. topic: three to five words (\"bread\" is a category, \"why sourdough "
                      "comes out flat\" is a topic). angle: why this one and not the ten others on it. sound: what the sound "
                      "does (voice only, music under the voice, a sound that marks a cut). You cannot hear it from stills "
                      "and words, so say what was not heard. missed: what it left out, or what a viewer would still wonder.")
    return out


# ----------------------------------------------------------------------------- checking them
def _filled(value):
    return isinstance(value, str) and bool(value.strip()) and FILL not in value


def extra(note, key):
    """One of the EXTRAS, or "" when it was never written."""
    return note[key].strip() if _filled(note.get(key)) else ""


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def problems_in(note, words):
    """Everything wrong with one video's notes, in plain sentences."""
    if not isinstance(note, dict):
        return ["the notes are not laid out as the starter file was"]
    out, seconds = [], words["seconds"]
    only_words = note.get("words_only") is True
    if note.get("video") != words["video"]:
        out.append("the notes say they are about %s" % note.get("video"))
    looked = note.get("looked_at") if isinstance(note.get("looked_at"), list) else []
    if only_words:
        if looked:
            out.append("it says words only, and also that pictures were opened. It is one or the other")
        if not words["segments"]:
            out.append("nothing is said in it, so it cannot be studied from words alone. Set it aside, or look at it")
    else:
        missing = [p for p in words["pictures"] if p not in looked]
        if missing:
            out.append("these pictures have not been opened: %s" % ", ".join(missing))

    def part(holder, key, label, picture=False):
        value = holder.get(key)
        if not _filled(value):
            out.append("%s is empty" % label)
        elif picture and only_words and value.strip().lower() != NOT_SEEN:
            out.append("%s describes a picture, but this one was studied from words only. Write \"%s\"" % (label, NOT_SEEN))

    opening = note.get("opening") if isinstance(note.get("opening"), dict) else {}
    part(opening, "seen", "what is seen first", picture=True)
    part(opening, "written", "what is written on screen first", picture=True)
    part(opening, "said", "what is said first")
    beats = note.get("beats") if isinstance(note.get("beats"), list) else []
    if not beats:
        out.append("it has no beats")
    last = 0.0
    for n, beat in enumerate(beats, 1):
        beat = beat if isinstance(beat, dict) else {}
        a, z = beat.get("from"), beat.get("to")
        if not _number(a) or not _number(z):
            out.append("beat %d needs its times in seconds" % n)
        elif not 0 <= a < z or z > seconds + 0.5:
            out.append("beat %d runs %g to %g, which is not inside a video of %g seconds" % (n, a, z, seconds))
        elif a < last - 0.01:
            out.append("beat %d starts before the one above it ends" % n)
        else:
            last = z
        part(beat, "what", "beat %d, what happens," % n)
        for key, label in (("does", "what the person does"), ("camera", "the camera"), ("on_screen", "words on screen")):
            part(beat, key, "beat %d, %s," % (n, label), picture=True)
    cuts = note.get("cuts_seen")
    if only_words and cuts != NOT_SEEN:
        out.append("the cuts were not seen. Write \"%s\"" % NOT_SEEN)
    elif not only_words and not (_number(cuts) and cuts >= 0):
        out.append("cuts_seen needs a number: how many cuts the stills show")
    part(note, "ending", "how it ends")
    for key, (label, options) in KINDS.items():
        value = note.get(key)
        if only_words and key in PICTURE_KINDS:
            part(note, key, label.lower(), picture=True)
        elif value not in options and not (_filled(value) and value.startswith(OTHER) and value[len(OTHER):].strip()):
            out.append("%s has to be one of the choices, or \"%sa few words\"" % (key, OTHER))
        elif only_words and value == CHANGING_PICTURE:
            out.append("%s says the picture keeps changing, but nobody looked at it" % key)
    if note.get("one_person_can_film_it") not in (True, False):
        out.append("one_person_can_film_it is true or false")
    part(note, "needs", "what is needed to film it")
    theirs = note.get("theirs")
    if not isinstance(theirs, list) or not all(_filled(t) for t in theirs):
        out.append("theirs lists what belongs to the creator, one line each (an empty list if there is nothing)")
    part(note, "why_it_probably_worked", "why it probably worked")
    for key, label in EXTRAS.items():
        if note.get(key, FILL) != FILL:
            part(note, key, label)
    if extra(note, "topic") and not 3 <= numbers.word_count(note["topic"]) <= 5:
        out.append("the topic is three to five words: \"bread\" is a category, \"why sourdough comes out flat\" is a topic")
    return out


def notes_of(brand, folder, videos, choices):
    """({video: (note, words)}, problems, hints) for every video in play that was laid out."""
    good, problems, hints = {}, [], []
    for v in study.studied(folder, videos, choices):
        n = v["video"]
        try:
            words = store.read_json(brand, folder, os.path.join("videos", n, "words.json"))
            note = store.read_json(brand, folder, os.path.join("videos", n, "breakdown.json"))
        except store.ResearchError as e:
            problems.append("%s: %s" % (n, e))
            continue
        found = problems_in(note, words)
        problems += ["%s: %s." % (n, p.rstrip(".")) for p in found]
        if not found:
            good[n] = (note, words)
            if not note["one_person_can_film_it"]:
                hints.append("%s needs more than one person (%s). Set it aside unless they can film that." % (n, note["needs"]))
            if note["words_only"]:
                hints.append("%s was studied from its words only. Nobody looked at the picture." % n)
            empty = [label for key, label in EXTRAS.items() if note.get(key) == FILL]
            if empty:
                hints.append("%s does not say %s yet." % (n, ", ".join(empty)))
    if not good and not problems:
        problems.append("Nothing has been laid out to study yet. Look at some videos first.")
    return good, problems, hints


def check(brand, name):
    brand = store.as_brand(brand)
    folder, _rec, videos, choices = study.open_study(brand, name)
    good, problems, hints = notes_of(brand, folder, videos, choices)
    return {"ok": not problems, "checked": sorted(good), "problems": problems, "hints": hints}


# ----------------------------------------------------------------------------- the shape to borrow
def blank_shape():
    step = {"when": FILL, "say": FILL, "do": FILL, "camera": FILL, "seen_in": []}
    return {"_how": "The shape that repeats, as steps someone else could film on another subject. say: the KIND of thing "
                    "that is said, never their words. do: what the person physically does. camera: where it points and "
                    "how it moves. seen_in: every video you saw this step in, two or more. The page does the counting.",
            "in_one_line": FILL, "steps": [dict(step), dict(step)],
            "leave_behind": FILL, "_leave_behind": "What not to take: their claims, their stories, whatever would not "
                                                   "suit this brand."}


def shape_problems(shape, good, sources):
    from smf.addons.creator_study import handover
    if not isinstance(shape, dict) or not isinstance(shape.get("steps"), list):
        return ["The shape is not laid out as the starter file was."]
    out, texts = [], []

    def words(value, label):
        if not _filled(value):
            out.append("%s is empty." % label)
            return
        texts.append((label, value))
        if _NEVER_SAY.search(value):
            out.append("%s says \"%s\". The page gives the count instead." % (label, _NEVER_SAY.search(value).group(0)))

    words(shape.get("in_one_line"), "The shape in one line")
    words(shape.get("leave_behind"), "What to leave behind")
    if len(shape["steps"]) < 2:
        out.append("A shape has two steps or more.")
    for n, step in enumerate(shape["steps"], 1):
        step = step if isinstance(step, dict) else {}
        for key in ("when", "say", "do", "camera"):
            words(step.get(key), "Step %d, %s" % (n, key))
        seen = step.get("seen_in") if isinstance(step.get("seen_in"), list) else []
        wrong = [str(s) for s in seen if not isinstance(s, str) or s not in good]
        if wrong:
            out.append("Step %d names %s, which is not among the videos studied." % (n, ", ".join(wrong)))
        elif len(set(seen)) < 2:
            out.append("Step %d was seen in fewer than two videos, so it is not a pattern. Drop it or name the others." % n)
    for label, value in texts:
        for run in handover.copied_runs(value, sources):
            out.append("%s uses the creator's own words (\"%s\"). Describe the kind of line instead." % (label, run["words"]))
    return out


# ----------------------------------------------------------------------------- the formula page
def _tally(good, side, key):
    count = {}
    for n in side:
        value = good[n][0][key]
        if value.lower() != NOT_SEEN:
            count[value] = count.get(value, 0) + 1
    return sorted(count.items(), key=lambda kv: (-kv[1], kv[0]))


def formula(brand, name):
    """Write formula.md. Refuses while any notes are unfinished. The first run also leaves shape.json to fill;
    once that is filled and passes, the page holds the shape with its counts.
    Returns {"path", "problems", "shape": "missing" | "in the page"}."""
    from smf.addons.creator_study import handover
    brand = store.as_brand(brand)
    folder, rec, videos, choices = study.open_study(brand, name)
    good, problems, _hints = notes_of(brand, folder, videos, choices)
    if problems:
        return {"path": None, "problems": problems, "shape": "missing"}
    shape_file, shape = os.path.join(folder, "shape.json"), None
    if os.path.isfile(shape_file):
        shape = store.read_json(brand, folder, "shape.json")
        if shape != blank_shape():
            problems = shape_problems(shape, good, handover.sources(brand, folder, videos, choices))
            if problems:
                return {"path": None, "problems": problems, "shape": "missing"}
        else:
            shape = None
    else:
        store.write_json(brand, shape_file, blank_shape())

    by_name = {v["video"]: v for v in videos}
    weak = [n for n in sorted(good) if n in choices["weak"]]
    strong = [n for n in sorted(good) if n not in weak]
    unseen = [n for n in sorted(good) if good[n][0]["words_only"]]
    lines = ["# What repeats: %s on %s" % (rec["asked"]["creator"], rec["asked"]["platform"]), "",
             "For **%s**. %d of their stronger videos studied%s, out of %d pulled."
             % (brand.name, len(strong), ", with %d weak ones beside them" % len(weak) if weak else "", len(videos)), "",
             store.RULES_OF_USE, ""]
    if unseen:
        lines += ["**WORDS ONLY for %s: nobody looked at the picture.** Nothing on this page about what is seen, done "
                  "or filmed comes from %s." % (", ".join(unseen), "it" if len(unseen) == 1 else "them"), ""]
    if any(by_name[n].get("outlier_score") is None for n in good):
        lines += ["**These could not all be ranked against the creator's normal,** so a big number may only mean a big "
                  "audience. See list.md.", ""]
    lines += ["These are counts from %d videos by one creator. They show what this creator does, not what makes a "
              "video work." % len(good), "", "## What repeats, counted", ""]
    heads, rows = ["", "Stronger videos"] + (["Weak videos"] if weak else []), []

    def cell(side, key, value=None):
        seen = [n for n in side if good[n][0][key].lower() != NOT_SEEN]
        picks = _tally(good, side, key)
        if value is not None:
            return "%d of %d" % (dict(picks).get(value, 0), len(seen))
        return picks, len(seen)

    for key, (label, _options) in KINDS.items():
        picks, _n = cell(strong + weak, key)
        for value, _count in picks:
            rows.append(["%s: %s" % (label, value), cell(strong, key, value)] + ([cell(weak, key, value)] if weak else []))
    lines += [store.md_table(heads, rows), "", "## Length and pace", ""]
    pace = []
    for n in sorted(good):
        note, words = good[n]
        said = sum(numbers.word_count(s["text"]) for s in words["segments"])
        pace.append((words["seconds"], said / words["seconds"] * 60 if said and words["seconds"] else None,
                     note["cuts_seen"] if _number(note["cuts_seen"]) else None))
    middle = [numbers.median(column) for column in zip(*pace)]
    lines.append("- Middle length: %d seconds (shortest %d, longest %d)."
                 % (middle[0], min(p[0] for p in pace), max(p[0] for p in pace)))
    if middle[1]:
        lines.append("- Middle speaking pace: %d words a minute, from the ones where somebody talks." % middle[1])
    if middle[2] is not None:
        lines.append("- Middle number of cuts seen on the stills: %g. Quick cuts can fall between stills, so read it as "
                     "\"at least\"." % middle[2])
    lines += ["", "## The shape to borrow", ""]
    if shape is None:
        lines += ["Not written yet.", ""]
    else:
        lines += [shape["in_one_line"], ""]
        for i, step in enumerate(shape["steps"], 1):
            seen = sorted(set(step["seen_in"]))
            lines += ["%d. **%s** (in %d of %d videos: %s)" % (i, step["when"], len(seen), len(good), ", ".join(seen)),
                      "   - Say: %s" % step["say"], "   - Do: %s" % step["do"], "   - Camera: %s" % step["camera"]]
        lines += ["", "**Leave behind:** %s" % shape["leave_behind"], ""]
    lines += ["## Why each one probably worked (an opinion, not a finding)", "",
              store.md_table(["Video", "Score", "Why, probably", "Link"],
                             [[n, "%sx" % by_name[n]["outlier_score"] if by_name[n].get("outlier_score") is not None else "-",
                               good[n][0]["why_it_probably_worked"], by_name[n].get("url") or "-"] for n in strong]), ""]
    paid = [n for n in sorted(good) if by_name[n].get("likely_paid")]
    if paid:
        lines += ["**Likely paid reach, still counted above:** %s. Their views may have been bought." % ", ".join(paid), ""]
    if choices["aside"]:
        lines += ["## Set aside", ""] + ["- %s: %s" % kv for kv in sorted(choices["aside"].items())] + [""]
    path = os.path.join(folder, "formula.md")
    store.write_text(brand, path, "\n".join(lines))
    return {"path": path, "problems": [], "shape": "in the page" if shape else "missing"}
