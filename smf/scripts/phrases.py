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
    take(brand, "This pitch", words, ref)         their own words on a subject, or a refusal that says what to ask them
"""
from __future__ import annotations

import os
import re

from smf.scripts import ScriptsError
from smf.scripts import validate as V
from smf.studio import journal, topics
from smf.studio.files import as_brand, own_lines, read_text
from smf.video import common, gate

AROUND = 2                  # sentences kept either side: the vivid one is often next to the one that names the subject
MOST = 40                   # passages shown. The rest are counted, never dropped in silence
SAMPLES = ("Brand", "voice-samples.md")
ASK = "What do you believe about this that most people would disagree with?"
_ENDED = re.compile(r"(?<!\.\.)[.!?\u3002\uff01\uff1f][\"'\u201d\u2019\u00bb)\]]*$")      # a sentence is over; "..." is a pause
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


def _recordings(brand, notes, only=""):
    runs = []
    for name in [only] if only else common.list_recordings(brand):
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
                runs.append({"where": "the recording '%s'%s" % (name, who), "parts": [], "named": bool(s["speaker"]),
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


# ----------------------------------------------------------------------------- their take
def _theirs_at(brand, ref):
    """(runs, why there are none): the stretches of the brand's own voice at the place one pointer leads to."""
    found, notes = topics.resolve_source_ref(brand, ref), []
    if not found["ok"]:
        return [], found["detail"]
    if found["kind"] == "journal":
        runs = [r for r in _journal(brand, notes) if r["source"] == "journal:%s" % found["entry"]["id"]]
        if runs and not found["entry"]["private_lines"]:                # one answer, read straight through its paragraphs
            runs = [{"parts": [part for r in runs for part in r["parts"]]}]
        return runs, "that entry is a note from your AI, not their words"
    parts = found["detail"].split("/") if found["kind"] == "file" else []
    if parts == list(SAMPLES):
        return _samples(brand), "the voice samples hold nothing of theirs yet"
    if len(parts) > 3 and parts[:2] in (["Inputs", "Recordings"], ["Output", "video"]) and (
            parts[3] == "Transcriptions" or parts[3:] == [common.CUT_LIST_FILE]):
        return _recordings(brand, notes, only=parts[2]), " ".join(["no voice in that recording is on record as theirs."] + notes)
    return [], "that is not their journal, a recording of them or their voice samples"


def _passage(runs, words):
    """The first place `words` were said, as the whole sentences they stand in. "" when they were not said in one
    unbroken stretch, or when another voice breaks into the sentence, so nobody can tell what was meant."""
    wanted = common.tokens_of(words, keep_numbers=True)
    for n, run in enumerate(runs):
        parts = [text for text, _at in run["parts"]]
        # A recording that does not say who is speaking can suggest a phrase. It cannot prove whose words they are.
        at = sorted(_said_exactly(run["parts"], wanted)) if wanted and run.get("named", True) else []
        if not at:
            continue
        first = at[0]
        last = next(i for i in at if i + 1 not in at)
        while first and not _ENDED.search(parts[first - 1]):            # a pause splits a sentence in a recording
            first -= 1
        while last + 1 < len(parts) and not _ENDED.search(parts[last]):
            last += 1
        if "named" in run and ((first == 0 and n and not _ENDED.search(runs[n - 1]["parts"][-1][0]))
                               or (n + 1 < len(runs) and not _ENDED.search(parts[last]))):
            continue
        return " ".join(re.sub(r"\[[^\]]*\]", " ", " ".join(parts[first:last + 1])).split())     # [an editor's note] is not speech
    return ""


def take(brand, what, words="", ref="", source_ref=""):
    """(take, take_ref): the owner's own words on a subject and where they are. What comes back is read from that place,
    whole sentences at a time, never the words that were typed in. `what` names the pitch or the video in a refusal.

    `source_ref` is where the subject itself comes from. When that is already their own words it counts, and nothing
    more is asked: a journal entry is the take, and for a recording or the voice samples the take may stay empty."""
    brand = as_brand(brand)
    words, ref, source_ref = str(words or "").strip(), str(ref or "").strip(), str(source_ref or "").strip()

    def refuse(why):
        raise ScriptsError("%s %s. Nothing was saved. Ask them: \"%s\" Save the answer word for word in their journal "
                           "(factory.py journal add), and give that entry as 'take_ref' (journal:<id>)."
                           % (what, why.rstrip("."), ASK))

    place = ref or source_ref
    runs, why = _theirs_at(brand, place) if place else ([], "")
    if not runs:
        if ref:
            refuse("gives '%s' as where their take was said, but %s" % (ref, why))
        refuse("gives a take and does not say where they said it" if words else
               "does not have %s's own take on the subject yet" % brand.name)
    if not words:
        if place.lower().startswith("journal:"):
            return journal.get(brand, place[8:])["text"], place
        if place != source_ref:
            refuse("points to '%s' and does not say which words there are the take" % place)
        return "", place
    said = _passage(runs, words)
    if not said:
        refuse("gives a take that was not said in those words, in one unbroken passage and by a voice known to be theirs, in "
               "'%s'" % place)
    return said, place
