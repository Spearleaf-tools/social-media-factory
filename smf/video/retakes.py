"""retakes.py - find the takes a speaker got wrong, so a person can say yes to cutting them.

This only FINDS, from the word times of the transcript. The cutting is the fine cut's job (fine_cut.py),
with the same measured boundaries as every other cut there. Two things are looked for, in one voice at a time:

CALLED OUT. A short phrase about the take ("scratch that", "let me start over") that is SET OFF from the words
on both sides by punctuation or a pause, so "take two eggs" is just a recipe. What goes is the wrong line
through the end of that phrase. The wrong line starts, in this order:
  1. where the speaker first said the three or more opening words they say again right after the phrase;
  2. at the start of the sentence just before the phrase, when the phrase itself ends a sentence.
Otherwise the start is not known. That includes "start over" with no repeated words (how far back?), a
correction in mid-sentence, and a sentence broken by a long pause.

RESTARTED. A sentence is begun, dropped, and begun again with the same three opening words (three different
words, so "very, very, very" never counts). The earlier try goes when every word of it is repeated by the next
one, or when it stops without finishing: a pause and no sentence ending. Each try is compared with the next, so
of several in a row only the last stays. Limits: a stutter of one or two words, a try longer than one sentence,
and a new try that opens with different words are not found.

NOT SURE MEANS NOT CUT. Anything that looks like a mistake but fails a rule is listed for the person instead.
"""
from __future__ import annotations

from smf.video.common import TURN_GAP, fmt_ts, lcs, norm_token
from smf.video.fine_cut import is_filler

START_OVER = ("start over", "start again", "let me start over", "let me start again", "take two", "take 2",
              "take three", "take 3")
CUES = START_OVER + ("cut that", "cut that out", "erase that", "scratch that", "strike that", "delete that",
                     "let me say that again", "let me do that again", "let me try that again", "let me redo that")
_CUES = sorted((tuple(c.split()) for c in CUES), key=len, reverse=True)       # the longest phrase wins
LEAD_INS = frozenset("no wait sorry oops okay ok actually".split())           # "no, wait, scratch that"
TRAILERS = frozenset("please sorry okay ok".split())

OPENING = 3            # this many of the same opening words make it the same sentence
PAUSE = 0.25           # a pause this long sets a phrase off from its neighbours
MAX_GAP = 6.0          # longer than this between two tries, and they are not taken for the same moment
MAX_WORDS = 40         # a wrong take longer than this is for a person to judge
SAME_LINE = 0.8


def _mark(word):
    """How the transcript ends this word: 'end' of a sentence, 'broken' off, 'comma', or nothing."""
    t = word["word"].rstrip("\"')\u201d\u2019")
    if t.endswith(("...", "\u2026", "-", "\u2013", "\u2014")):
        return "broken"
    return "end" if t[-1:] in tuple(".?!") else "comma" if t[-1:] in tuple(",;:") else ""


def _gap(a, b):
    return b["start"] - a["end"]


def _set_off(a, b):
    """Is there a break between these neighbours? Either may be None: the edge of the clip."""
    return a is None or b is None or a["speaker"] != b["speaker"] or bool(_mark(a)) or _gap(a, b) >= PAUSE


def _same_opening(one, two):
    """How many opening words two passages share, or 0 when that is too few to mean anything."""
    n = 0
    while n < min(len(one), len(two)) and one[n] == two[n]:
        n += 1
    return n if n >= OPENING and len(set(one[:OPENING])) == OPENING else 0


def _flub_start(span, toks, lo, hi, floor, start_over):
    """(index, "") where the wrong line starts, or (None, why it is not known). The phrase is lo..hi."""
    voice = span[lo]["speaker"]
    first = lo
    while first > floor and span[first - 1]["speaker"] == voice:
        first -= 1
    if first == lo or _gap(span[lo - 1], span[lo]) > MAX_GAP:
        return None, "nothing they said just before it is in this clip"

    def said(a, b):
        return [toks[k] for k in range(a, b) if toks[k] and not is_filler(toks[k])]

    after = hi + 1
    while after < len(span) and span[after]["speaker"] == voice:
        after += 1
    again = said(hi + 1, min(after, hi + 1 + MAX_WORDS))
    best, start = 0, None
    for p in range(max(first, lo - MAX_WORDS), lo):
        if not is_filler(toks[p]) and _set_off(span[p - 1] if p else None, span[p]):
            shared = _same_opening(said(p, lo), again)
            if shared and shared >= best:                       # a tie goes to the later one: cut less
                best, start = shared, p
    if start is not None:
        return start, ""
    if start_over:
        return None, "it is not clear how far back they wanted to start over"
    if not (hi + 1 == len(span) or span[hi + 1]["speaker"] != voice or _mark(span[hi]) == "end"
            or _gap(span[hi], span[hi + 1]) > TURN_GAP):
        return None, "they carried on in the same sentence, so it is not clear how much of it was wrong"
    s = lo - 1
    while s > first and _mark(span[s - 1]) != "end":
        if _gap(span[s - 1], span[s]) > TURN_GAP:
            return None, "there is a long pause in the sentence before it, so it is not clear where the mistake began"
        s -= 1
    if lo - s > MAX_WORDS:
        return None, "the sentence before it is very long, so it is not clear where the mistake began"
    return s, ""


def _called_out(span, toks, usable):
    cuts, looks, i, floor = [], [], 0, 0
    while i < len(span):
        cue = next((c for c in _CUES if tuple(toks[i:i + len(c)]) == c
                    and all(usable[i:i + len(c)]) and len({w["speaker"] for w in span[i:i + len(c)]}) == 1), None)
        if cue is None:
            i += 1
            continue
        lo, hi, voice = i, i + len(cue) - 1, span[i]["speaker"]
        while lo > floor and span[lo - 1]["speaker"] == voice and (toks[lo - 1] in LEAD_INS or is_filler(toks[lo - 1])):
            lo -= 1
        while hi + 1 < len(span) and span[hi + 1]["speaker"] == voice and toks[hi + 1] in TRAILERS:
            hi += 1
        i = hi + 1
        before = _set_off(span[lo - 1] if lo else None, span[lo])
        after = _set_off(span[hi], span[hi + 1] if hi + 1 < len(span) else None)
        if not after and (not before or len(cue) < 3):
            continue                                            # "take two eggs": ordinary speech
        phrase = " ".join(cue)
        if before and after:
            start, why = _flub_start(span, toks, lo, hi, floor, phrase in START_OVER)
        else:
            start, why = None, "it runs straight into the words around it, so it may be ordinary speech"
        if start is None:
            looks.append({"lo": lo, "hi": hi, "why": "they said \"%s\", but %s" % (phrase, why)})
        else:
            cuts.append({"lo": start, "hi": hi, "why": "a mistake they called out (\"%s\")" % phrase})
        floor = hi + 1
    return cuts, looks


def _restarted(span, toks, usable, called, asides):
    """Tries that were dropped and begun again. Words a called-out cut already takes are read past; a
    phrase that is only listed for the person stops the comparison."""
    gone = {k for c in called for k in range(c["lo"], c["hi"] + 1)}
    stop = {k for c in asides for k in range(c["lo"], c["hi"] + 1)}
    real = [k for k in range(len(span)) if toks[k] and not is_filler(toks[k]) and k not in gone]
    cuts, looks = [], []
    for a, i in enumerate(real):
        if not _set_off(span[i - 1] if i else None, span[i]):
            continue
        for b in range(a + 1, min(len(real), a + 1 + MAX_WORDS)):
            j, prev = real[b], real[b - 1]
            if not usable[prev] or prev in stop or span[j]["speaker"] != span[i]["speaker"]:
                break
            mark, end = _mark(span[prev]), b
            while end + 1 < min(len(real), b + MAX_WORDS) and _mark(span[real[end]]) != "end" \
                    and span[real[end + 1]]["speaker"] == span[i]["speaker"]:
                end += 1
            one, two = [toks[k] for k in real[a:b]], [toks[k] for k in real[b:end + 1]]
            shared = _same_opening(one, two)
            if shared:
                pause = _gap(span[prev], span[prev + 1])
                item = {"lo": i, "hi": prev}
                if pause > MAX_GAP or stop & set(range(i, real[end] + 1)):
                    break
                repeated = shared == len(one) and len(two) > len(one)
                if repeated or (mark in ("", "broken") and pause >= PAUSE):
                    unfinished = _mark(span[real[end]]) == "broken" or (len(two) < len(one) and shared == len(two))
                    if unfinished:
                        looks.append(dict(item, why="they began this line again, but the last try does not finish either"))
                    else:
                        cuts.append(dict(item, why="a line they stopped and began again"))
                elif (mark == "end" and lcs(one, two) >= SAME_LINE * len(one)) or (mark == "comma" and pause >= PAUSE):
                    looks.append(dict(item, why="they said this again in nearly the same words, which may be on purpose"))
                break
            if mark == "end":
                break                                           # that sentence was finished
    return cuts, looks


def find(span, may_use=None, quiet_between=None):
    """(cuts, looks) in one stretch of words, each {"lo", "hi", "why"} by position in `span`.

    `may_use(speaker)` says whose words count (on-camera voices only). `quiet_between(a, b)` says whether
    the recording really goes quiet between two neighbours; a cut with no quiet to land on is listed."""
    toks = [norm_token(w["word"]) for w in span]
    usable = [may_use is None or may_use(w["speaker"]) for w in span]
    cuts, looks = _called_out(span, toks, usable)
    more, asides = _restarted(span, toks, usable, cuts, looks)
    looks += asides
    good = []
    for c in cuts + more:
        while c["lo"] > 0 and is_filler(toks[c["lo"] - 1]):
            c["lo"] -= 1
        while c["hi"] + 1 < len(span) and is_filler(toks[c["hi"] + 1]):
            c["hi"] += 1
        edges = [(k, k + 1) for k in (c["lo"] - 1, c["hi"]) if 0 <= k < len(span) - 1]
        if c["lo"] == 0 and c["hi"] == len(span) - 1:
            looks.append(dict(c, why=c["why"] + ", but nothing else is in this part of the clip"))
        elif quiet_between is not None and not all(quiet_between(span[x], span[y]) for x, y in edges):
            looks.append(dict(c, why=c["why"] + ", but the words run together there with no quiet moment to cut on"))
        else:
            good.append(c)
    return good, looks


def gather(stretches, may_use=None, quiet_between=None):
    """The one list a person reads. `stretches` is [(clip id, segment number, span)]. A mistake inside a body
    that several clips share is listed once, with every place it would be cut from."""
    found = {"cuts": {}, "look": {}}
    for clip_id, number, span in stretches:
        cuts, looks = find(span, may_use, quiet_between)
        gone = {k for c in cuts for k in range(c["lo"], c["hi"] + 1)}
        for kind, items in (("cuts", cuts), ("look", looks)):
            for c in items:
                words = span[c["lo"]:c["hi"] + 1]
                before = [w["word"] for k, w in enumerate(span[:c["lo"]]) if k not in gone]
                after = [w["word"] for k, w in enumerate(span) if k > c["hi"] and k not in gone]
                key = (words[0]["start"], words[-1]["end"], c["why"])
                item = found[kind].setdefault(key, {
                    "from": words[0]["start"], "to": words[-1]["end"], "words": " ".join(w["word"] for w in words),
                    "before": " ".join(before[-6:]), "after": " ".join(after[:6]), "why": c["why"], "places": []})
                item["places"].append([clip_id, number])
    return {"cuts": [dict(found["cuts"][k], n=n) for n, k in enumerate(sorted(found["cuts"]), 1)],
            "look": [found["look"][k] for k in sorted(found["look"])]}


def describe(found):
    """The list in plain words, one line per string."""
    def where(item):
        return "%s at %s" % (", ".join(sorted({p[0] for p in item["places"]})), fmt_ts(item["from"], 0))

    out = []
    for c in found["cuts"]:
        out += ["%d. %s: %s" % (c["n"], where(c), c["why"]),
                "   goes:         \"%s\"" % c["words"],
                "   stays before: %s" % ("\"%s\"" % c["before"] if c["before"] else "(nothing, the clip part starts here)"),
                "   stays after:  %s" % ("\"%s\"" % c["after"] if c["after"] else "(nothing, the clip part ends here)"),
                "   saves:        %.1f seconds" % c["saves"]]
    if found["look"]:
        out.append("Not cut, because it is not certain. Listen to these yourself:")
        out += ["- %s: \"%s\" (%s)" % (where(c), c["words"], c["why"]) for c in found["look"]]
    return out
