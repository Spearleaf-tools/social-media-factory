"""phrases.py - what the brand's own person has already said about a subject, word for word.

A script starts from their own striking phrases, so this finds what they said and where they said
it. It reads three places and changes nothing:

    Inputs/Recordings/*/Transcriptions/   their own voice only, never an interviewer or a customer
    Brand/voice-samples.md                what they wrote or said
    Brand/journal.md                      the owner's own words. Private entries are never read out

It does not judge. Which phrase is striking is for the AI and the person. Every passage comes back
exactly as it was said, with the place, and nothing found is said plainly: a phrase is never made up.

    find(brand, about="dense loaf, proofing")     passages that touch the subject, closest first
    find(brand, exact="watch the dough")          only where these very words were said
"""
from __future__ import annotations

import os
import re

from smf.scripts import ScriptsError
from smf.scripts import validate as V
from smf.studio import journal
from smf.studio.files import as_brand, own_lines, read_text
from smf.video import common, gate

AROUND = 2                  # sentences kept either side: the vivid one is often next to the one that names the subject
MOST = 40                   # passages shown. The rest are counted, never dropped in silence
SAMPLES = ("Brand", "voice-samples.md")
_LABEL = re.compile(r"^(?:#{1,6}\s+(.+?)|\*\*(.+?)\*\*)\s*$")


def _subjects(text):
    """The words that could be a subject, as rough stems. Accented letters count as letters."""
    return {V._stem(t) for t in common.tokens_of(text, keep_numbers=True) if t not in V._EMPTY_WORDS and len(t) > 2}


# ----------------------------------------------------------------------------- the three places
# Each gives runs: {"where", "source", "parts": [(sentence, time or None)]}, one unbroken stretch of one voice.
def _is_theirs(brand, transcript):
    """A test for one voice. With people on record, only their voices count: a customer or an
    interviewer is never quoted as the brand. An unnamed voice counts only when it is the only one."""
    people = [set(common.tokens_of(i.get("display_name"))) for i in brand.data["identities"] if i.get("kind") == "person"]
    policy = gate.SpeakerPolicy.for_transcript(brand, transcript)

    def test(voice):
        if not policy.labelled or policy.is_unnamed(voice) or not any(people):
            return policy.may_publish(voice)
        said = set(common.tokens_of(voice))
        return any(p and (p <= said or said <= p) for p in people)
    return test


def _recordings(brand, notes):
    runs = []
    for name in common.list_recordings(brand):
        try:
            transcript = common.Transcript.load(brand, name)
        except common.VideoError as e:
            notes.append("The recording '%s' was not searched. %s" % (name, e))
            continue
        theirs, left_out, last = _is_theirs(brand, transcript), set(), None
        for s in transcript.segments:
            if not theirs(s["speaker"]):
                left_out.add(s["speaker"] or "a voice with no label")
                last = None
                continue
            if last != s["speaker"]:
                who = "" if transcript.labelled else ", voice not labelled, so check who said it"
                runs.append({"where": "the recording '%s'%s" % (name, who), "parts": [],
                             "source": "Inputs/Recordings/%s/Transcriptions/%s" % (name, common.TRANSCRIPT_FILE)})
                last = s["speaker"]
            runs[-1]["parts"].append((s["text"], s["start"]))
        if left_out:
            notes.append("In the recording '%s', these voices were left out because they are not on record as %s's own: "
                         "%s. If one of them is, name the voice first." % (name, brand.name, ", ".join(sorted(left_out))))
    return runs


def _samples(brand):
    path = brand.path(*SAMPLES)
    if not os.path.isfile(path):
        return []
    rel = "/".join(SAMPLES)
    text, _cut = read_text(path)
    theirs = set(own_lines(brand, rel, text))
    runs, label, block = [], "", []
    for line in text.splitlines() + [""]:
        s = line.strip()
        heading = _LABEL.match(s)
        if s in theirs and not heading:
            block.append(s)
            continue
        if block:
            runs.append({"where": "the voice samples%s" % (", under '%s'" % label if label else ""), "source": rel,
                         "title": label,             # "a customer whose loaf was a brick" is about the subject too
                         "parts": [(x, None) for x in V._sentences(" ".join(block))]})
            block = []
        if heading:
            label = heading.group(1) or heading.group(2)
    return runs


def _journal(brand, notes):
    book = journal.load(brand)
    if any(e["private"] for e in book["entries"]) or book["private_older"]:
        notes.append("Private journal entries were left out.")
    if book["older"]:
        notes.append("Older journal notes were left out: they do not say which words are the owner's own.")
    return [{"where": "the journal, %s" % e["date"], "source": "journal:%s" % e["id"],
             "parts": [(x, None) for x in V._sentences(re.sub(r"\s+", " ", block))]}
            for e in book["entries"] if e["kind"] == "owner" and not e["private"]
            for block in re.split(r"\n\s*\n", e["text"]) if block.strip()]


# ----------------------------------------------------------------------------- finding
def _said_exactly(parts, wanted):
    """The sentences a run of words covers, matched without capitals or punctuation."""
    stream = common.stream_of([text for text, _at in parts], keep_numbers=True)
    tokens, n = [t for _i, t in stream], len(wanted)
    return {stream[k][0] for at in range(len(tokens) - n + 1) if tokens[at:at + n] == wanted
            for k in range(at, at + n)}


def find(brand, about="", exact=""):
    """{"passages": [{"text", "where", "source", "at"}], "searched": {place: how many}, "notes": [...]}.
    `source` is a pointer a script's own `Source:` line can use."""
    brand = as_brand(brand)
    wanted = common.tokens_of(exact, keep_numbers=True) if exact else _subjects(about)
    if not wanted:
        raise ScriptsError("Say what to look for: the subject in a few plain words, for example 'dense loaf'.")
    notes = []
    places = {"recordings": _recordings(brand, notes), "voice samples": _samples(brand), "journal": _journal(brand, notes)}
    found = []
    for run in [r for runs in places.values() for r in runs]:
        parts = run["parts"]
        hits = (_said_exactly(parts, wanted) if exact
                else {i for i, (text, _at) in enumerate(parts)
                      if (_subjects(text) | _subjects(run.get("title"))) & wanted})
        keep = sorted({j for i in hits for j in range(max(0, i - AROUND), min(len(parts), i + AROUND + 1))})
        groups = []
        for j in keep:
            if groups and j == groups[-1][-1] + 1:
                groups[-1].append(j)
            else:
                groups.append([j])
        for g in groups:
            text = " ".join(parts[j][0] for j in g)
            at = parts[g[0]][1]
            found.append({"text": text, "where": run["where"] + (" at %s" % common.fmt_ts(at, 0) if at is not None else ""),
                          "source": run["source"], "at": at, "_close": 0 if exact else len(_subjects(text) & wanted)})
    found.sort(key=lambda p: -p.pop("_close"))
    if len(found) > MOST:
        notes.append("%d more passages were found and are not shown. Name the subject more closely to see them."
                     % (len(found) - MOST))
    return {"passages": found[:MOST], "searched": {k: len({r["source"] for r in v}) for k, v in places.items()},
            "notes": notes}


def explain(result, brand, about="", exact=""):
    what = "'%s'" % (exact or about)
    s = result["searched"]
    out = []
    if result["passages"]:
        out.append("%s, word for word, on %s. %d passage(s):" % (brand.name, what, len(result["passages"])))
        for n, p in enumerate(result["passages"], 1):
            out += ["", "  %d. \"%s\"" % (n, p["text"]), "     Said in: %s" % p["where"], "     Source: %s" % p["source"]]
        out.append("")
    elif exact:
        out.append("%s was not said in these words anywhere that was searched. Do not use it as %s's own words."
                   % (what, brand.name))
    else:
        out.append("%s has not said anything about %s yet, in anything that was searched. Ask them to talk about it for "
                   "a minute and save their words to the journal. Never write a phrase for them." % (brand.name, what))
    out.append("Searched: %d recording(s), %s, %d journal entr%s."
               % (s["recordings"], "the voice samples" if s["voice samples"] else "no voice samples (there are none yet)",
                  s["journal"], "y" if s["journal"] == 1 else "ies"))
    return "\n".join(out + ["  note: %s" % n for n in result["notes"]])
