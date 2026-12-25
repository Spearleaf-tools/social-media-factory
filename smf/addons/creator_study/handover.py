"""handover.py - the shape goes to the normal script flow; the creator's words and claims do not.

`hand_over` starts an ordinary batch with `scripts new-batch`, so every check that flow has (own words,
facts, hook test, open loop, the person's yes) applies unchanged. The batch's source is the formula page.

`compare` then reads each written script against everything collected from the creator:

  * RUNS OF WORDS. RUN_WORDS in a row is the measure the private journal and the library checks use too. A
    run made mostly of small words ("if you want to do this") is common speech and passes, and so does one the
    brand's own person really said. An opening is short, so a whole opening sentence copied is refused from
    SHORT_LINE words up.
  * A LIGHT REWRITE. Changing a word here and there beats the first measure, so the share of a script that
    follows one video in order is measured as well.
  * WHAT BELONGS TO THEM. A number they state that the brand's own facts do not confirm; anything on a video's
    `theirs` list; and any line that gives the study as its source.

What it cannot see is a story retold in entirely new words, and it says so every time. There is no
near-copy setting, on purpose.
"""
from __future__ import annotations

import difflib
import os
import re

from smf.addons.creator_study import study
from smf.research import store
from smf.scripts import brief as B
from smf.scripts import manifest as M
from smf.scripts import phrases as PH
from smf.scripts import validate as V
from smf.studio import grounding, topics
from smf.studio.files import inside
from smf.video.common import tokens_of

RUN_WORDS = 6
LONG_RUN = 10                  # this many in a row is copied even when every word is a small one
MEANING = 3                    # words that carry meaning a shorter run must hold before it counts
SHORT_LINE = 4
FOLLOWS = 0.30                 # share of a script in the same order as one video, counted in stretches of 3+
_BACKED = ("fact", "proof", "journal", "audience", "file")
_END = re.compile(r"(?<=[.!?])\s+|\n+")


def _tokens(text):
    return tokens_of(text, keep_numbers=True)


def _meaning(tokens):
    return {V._stem(t) for t in tokens if t not in V._EMPTY_WORDS and len(t) > 2}


def _has(tokens, run):
    n = len(run)
    return any(tokens[i:i + n] == run for i in range(len(tokens) - n + 1))


# ----------------------------------------------------------------------------- everything of theirs
def sources(brand, folder, videos, choices):
    """[{"where", "text", "video"}]: the words of every video ever laid out, set aside or not, what was written on
    screen, and every caption pulled. A words file that cannot be read stops the check: unread is not clean."""
    out = []
    for v in videos:
        n = v["video"]
        if v.get("caption"):
            out.append({"where": "the caption of %s" % n, "text": str(v["caption"]), "video": n})
        note = _note(brand, folder, n)
        if note is None:
            continue
        words = store.read_json(brand, folder, os.path.join("videos", n, "words.json"))
        out.append({"where": n, "text": " ".join(s["text"] for s in words["segments"]), "video": n})
        shown = [note["opening"].get("written")] + [b.get("on_screen") for b in note["beats"]]
        out += [{"where": "the words on screen in %s" % n, "text": str(s), "video": n} for s in shown if s]
    return out


def _note(brand, folder, video):
    """One video's breakdown, or None when it was never laid out. One in an odd shape is an error, not a blank."""
    if not os.path.isfile(os.path.join(study.video_dir(folder, video), "words.json")):
        return None
    note = store.read_json(brand, folder, os.path.join("videos", video, "breakdown.json"))
    if not (isinstance(note, dict) and isinstance(note.get("opening"), dict) and isinstance(note.get("theirs"), list)
            and isinstance(note.get("beats"), list) and all(isinstance(b, dict) for b in note["beats"])):
        raise store.ResearchError("The notes on %s are not laid out as the starter file was, so nothing could be compared "
                                  "with that video. Fix them first." % video)
    return note


# ----------------------------------------------------------------------------- copied words
def copied_runs(text, theirs, opening=False):
    """[{"words", "where"}]: stretches of `text` that are the creator's wording."""
    out, mine = [], _tokens(text)
    for source in theirs:
        their = _tokens(source["text"])
        known = {tuple(their[i:i + RUN_WORDS]) for i in range(len(their) - RUN_WORDS + 1)}
        i = 0
        while i <= len(mine) - RUN_WORDS:
            if tuple(mine[i:i + RUN_WORDS]) not in known:
                i += 1
                continue
            end = i + RUN_WORDS
            while end < len(mine) and tuple(mine[end - RUN_WORDS + 1:end + 1]) in known:
                end += 1
            run = mine[i:end]
            if len(run) >= LONG_RUN or len(_meaning(run)) >= MEANING:
                out.append({"words": " ".join(run), "where": source["where"]})
            i = end
        if opening:
            for sentence in _END.split(text or ""):
                run = _tokens(sentence)
                if SHORT_LINE <= len(run) < RUN_WORDS and len(_meaning(run)) >= 2 and _has(their, run):
                    out.append({"words": " ".join(run), "where": source["where"]})
    seen, unique = set(), []
    for r in out:
        if r["words"] not in seen:
            seen.add(r["words"])
            unique.append(r)
    return unique


def follows(text, their_text):
    """How much of `text` runs in the same order as one of their videos, 0 to 1."""
    mine, their = _tokens(text), _tokens(their_text)
    if not mine or not their:
        return 0.0
    blocks = difflib.SequenceMatcher(None, mine, their, autojunk=False).get_matching_blocks()
    return sum(b.size for b in blocks if b.size >= 3) / float(len(mine))


# ----------------------------------------------------------------------------- numbers and stories
def _in_the_study(ref):
    flat = str(ref or "").replace("\\", "/").lower()
    return any("inputs/research/%s" % job in flat for job in (study.JOB, "creator-study", "video"))


def _backed(brand, source):
    """Does this line's own Source: point at something of the brand's?"""
    if not (source or "").strip() or _in_the_study(source):
        return False
    found = topics.resolve_source_ref(brand, source)
    return bool(found["ok"]) and found["kind"] in _BACKED


def _about(text, start):
    """What the sentence around a number is about."""
    before, after = _END.split(text[:start])[-1], _END.split(text[start:])[0]
    return set(grounding.key_terms(before + after))


def _same_number(a, b):
    """The same figure measuring the same thing. Two bare counts also have to be about the same subject:
    "5 loaves" is not somebody's "5 clients"."""
    if a["value"] != b["value"] or bool(a["units"]) != bool(b["units"]):
        return False
    return bool(set(a["units"]) & set(b["units"])) if a["units"] else bool(a["about"] & b["about"])


def their_numbers(brand, text, proof_ids, theirs, corpus, backed=False):
    """Numbers in `text` that the creator states and the brand's own facts do not confirm. `backed`: the line names
    a source of the brand's, so the figure only has to be on record, not in the same words."""
    report = grounding.ground_draft(text, brand, proof_ids=proof_ids, corpus=corpus)
    open_ones = [dict(n, about=_about(text, n["start"])) for n in report["numbers"]
                 if not n["structural"] and not n["confirmed"] and not (backed and n["grounded"])]
    stated = [dict(n, about=_about(s["text"], n["start"])) for s in theirs
              for n in grounding.evidence_numbers(s["text"])] if open_ones else []
    return sorted({n["shown"] for n in open_ones if any(_same_number(n, t) for t in stated)})


def _tells(text, item):
    """Does this line carry one of their claims or stories? Most of the words it turns on are there."""
    turns_on, here = _meaning(_tokens(item)), _meaning(_tokens(text))
    shared = turns_on & here
    return bool(turns_on) and (shared == turns_on if len(turns_on) < 3 else len(shared) >= max(3, 0.6 * len(turns_on)))


# ----------------------------------------------------------------------------- one script
def problems_in(brand, script, theirs, claims, creator="", corpus=None):
    """(what must change, what to ask about) for one parsed script."""
    out, notes = [], []
    corpus = grounding.build_corpus(brand, script.proof_ids) if corpus is None else corpus
    parts = [("The opening", script.opening, [script.opening.promise, script.opening.on_screen, script.opening.say])]
    parts += [("Line %d" % ln.number, ln, [ln.on_screen, ln.say]) for ln in script.lines]
    parts.append(("The call to action", script.cta, [script.cta.on_screen, script.cta.say]))
    if _in_the_study(script.header.get("comes from")):
        out.append("The script says it comes from the creator study. It has to come from the brand's own material.")
    for where, part, texts in parts + [("The title and idea", None, [script.title, script.idea])]:
        text = "\n".join(t for t in texts if t)
        source = getattr(part, "source", "")
        if _in_the_study(source):
            out.append("%s gives the creator study as its source. Their claims are not the brand's facts." % where)
        for run in copied_runs(text, theirs, opening=where == "The opening"):
            if not PH.find(brand, exact=run["words"])["passages"]:
                out.append("%s copies \"%s\" from %s. Say it the brand's own way." % (where, run["words"], run["where"]))
        backed = _backed(brand, source)
        for shown in their_numbers(brand, text, script.proof_ids, theirs, corpus, backed):
            out.append("%s uses %s, which is the creator's number. If it is true for %s too, record it as a fact with "
                       "its source. If not, take it out." % (where, shown, brand.name))
        if not backed:
            for video, item in claims:
                if _tells(text, item):
                    out.append("%s carries something that belongs to the creator (%s, %s). Use the brand's own, or take "
                               "it out." % (where, item, video))
        name = _tokens(creator)
        if name and _has(_tokens(text), name):
            notes.append("%s names the creator. Only with the person's own decision." % where)
    spoken = " ".join(text for _where, text in script.spoken())
    for s in theirs:
        share = follows(spoken, s["text"])
        if share >= FOLLOWS:
            out.append("%d%% of what is said runs in the same order as %s. That is a light rewrite, not a new script. "
                       "Start again from the brand's own words." % (round(100 * share), s["where"]))
    return out, notes


# ----------------------------------------------------------------------------- the two steps
def hand_over(brand, name, batch, mix="", usual=False):
    """Start a normal script batch with the shape attached. Returns the scripts command's own exit code."""
    from smf.addons.creator_study import pattern
    from smf.scripts.scripts_cli import cli_scripts
    page = pattern.formula(brand, name)
    if page["problems"] or page["shape"] == "missing":
        raise store.ResearchError("The formula page is not finished, so there is no shape to hand over yet. Fill in the "
                                  "shape and make the page again first.")
    args = ["new-batch", "--brand", brand.id, "--name", batch, "--source", store.rel(brand, page["path"]),
            "--note", "Built on a studied shape. Borrow the shape only: the words, facts and stories are %s's own. Run "
            "`study compare` on every script before it is shown." % brand.name]
    return cli_scripts(args + (["--mix", mix] if mix else []) + (["--usual"] if usual else []))


def compare(brand, batch, only=""):
    """[{"id", "title", "problems", "notes"}] for the written scripts of a batch made by hand_over."""
    brand = store.as_brand(brand)
    data = M.load(brand, batch)
    page = inside(brand, data.get("source") or "")
    if not page or not _in_the_study(data["source"]) or os.path.basename(page) != "formula.md":
        raise store.ResearchError("The batch '%s' was not started from a creator study, so there is nothing to compare "
                                  "it with." % batch)
    folder, rec, videos, choices = study.open_study(brand, os.path.basename(os.path.dirname(page)))
    theirs = sources(brand, folder, videos, choices)
    claims = []
    for v in videos:
        note = _note(brand, folder, v["video"])
        claims += [(v["video"], str(t)) for t in (note or {}).get("theirs", []) if study.FILL not in str(t)]
    entries = [M.find(data, only)] if only else [s for s in data["scripts"] if s["status"] not in ("pitched", "cut")]
    out = []
    for entry in entries:
        text = M.script_text(brand, batch, entry)
        script = B.parse(text) if text else None
        if script is None or script.unwritten:
            out.append({"id": entry["id"], "title": entry["title"], "notes": [],
                        "problems": ["It has not been written yet, so it was not compared."]})
            continue
        problems, notes = problems_in(brand, script, theirs, claims, creator=rec["asked"]["creator"])
        if _in_the_study(entry.get("source_ref")):
            problems.append("Its pitch gives the creator study as where it comes from. Pitch it again from the brand's "
                            "own material.")
        out.append({"id": entry["id"], "title": entry["title"], "problems": list(dict.fromkeys(problems)), "notes": notes})
    return out
