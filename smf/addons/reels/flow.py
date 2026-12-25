"""flow.py - one filmed take into a finished Reel, step by step.

    new      copy the recording, make a project in Edits, put the copy in it
    takes    the words, as numbered sentences, with the takes that look repeated
    cut      keep the chosen words, drop the rest, print the text that is left
    drop     a note such as "cut that bit": take words out of the edit as it stands
    finish   sound, captions, title, export, level, and a picture of frames from the FINISHED file

WHERE THINGS ARE. The app may only read and write under the Movies folder, so a copy of the recording works
there. The original is opened for reading once and never again. What was decided is kept in the brand's
Studio/reels folder, one file for each Reel; the finished video goes to the brand's Output/reels folder.

CUTS NEVER REACH INTO A DROPPED WORD. The app finds the quietest moment near a cut; that moment is then held
between the last kept word and its neighbour, so no scrap of a wrong take is left on either side of a join.

ONE EDIT AT A TIME. The app has one project open at once, so every step holds one lock for the whole
computer, and a project this add-on did not make is never edited, closed or deleted.
"""
from __future__ import annotations

import contextlib
import difflib
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from smf import bootstrap
from smf.addons.reels import app as A
from smf.addons.reels.app import ReelsError
from smf.brands import replace_patiently
from smf.posting.ledger import LOCK_STALE_SECONDS, LedgerError, Lock
from smf.studio import grounding as G
from smf.video import gate, retakes, sounds
from smf.video import variants as V
from smf.video.common import (fmt_ts, probe_duration, probe_shape, programs, read_json, run, slug, words_in_clip,
                              write_json_atomic)

MARK = " (Social Media Factory)"       # ends the name of every project made here
PAUSE = 0.5                            # a pause this long starts a new numbered line
BEFORE, AFTER = 0.10, 0.12             # room asked for around a kept piece
EDGE = 0.02                            # closer to an end than this is not worth a cut
TITLE_WORDS = 8
TITLE_SECONDS = 3.0
TITLE_HEIGHT = 22                      # percent from the top, clear of the app's own buttons
CLEAN = {"reduceNoise": 50, "enhanceVoice": 50}
LEAD_INS = re.compile(r"^(?:so|and|but|or|because|also|again|like i said|as i said|as i mentioned|anyway)\b", re.I)


# ----------------------------------------------------------------------------- the record of one Reel
def folder(brand):
    return brand.path("Studio", "reels")


def record_path(brand, name):
    return os.path.join(folder(brand), name + ".json")


def names(brand):
    here = folder(brand)
    return sorted(f[:-5] for f in os.listdir(here) if f.endswith(".json") and f[0] != ".") if os.path.isdir(here) else []


def load(brand, name=None):
    """One Reel's record. With several and no name, it asks: it never guesses which video."""
    there = names(brand)
    if not there:
        raise ReelsError("%s has no Reels started yet. Start one with a video: reels new." % brand.name)
    if not name:
        if len(there) > 1:
            raise ReelsError("Several videos are in progress, so say which with --name: %s." % ", ".join(there))
        name = there[0]
    if name not in there:
        raise ReelsError("There is no Reel called '%s'. There is: %s." % (name, ", ".join(there)))
    rec = read_json(record_path(brand, name), "The record of the Reel '%s'" % name)
    if not isinstance(rec, dict) or rec.get("brand") != brand.id or rec.get("name") != name:
        raise ReelsError("The record of the Reel '%s' does not belong to %s. Nothing was changed." % (name, brand.name))
    return rec


def save(brand, rec):
    write_json_atomic(record_path(brand, rec["name"]), rec)


def project_title(brand, name):
    return "%s - %s%s" % (brand.id, name, MARK)


# ----------------------------------------------------------------------------- one edit at a time
class _Busy(object):
    def __init__(self, path):
        self.path = path

    def beat(self):
        """Long work says it is still alive, so the lock is not taken for one left by a crash."""
        os.utime(self.path)


@contextlib.contextmanager
def one_at_a_time():
    os.makedirs(bootstrap.STATE_DIR, exist_ok=True)
    path = os.path.join(bootstrap.STATE_DIR, "edits-app.lock")
    lock = Lock(path, wait_seconds=0)
    try:
        lock.__enter__()
    except LedgerError:
        raise ReelsError("Another Reel is being worked on in Edits right now, and the app can only do one at a time. Wait "
                         "for it to finish, then try again. (If nothing is running, an earlier run was stopped: this "
                         "clears by itself after %d minutes.)" % (LOCK_STALE_SECONDS // 60))
    try:
        yield _Busy(path)
    finally:
        lock.__exit__(None, None, None)


def _open_title(app):
    """The name of the project open in the app, or "" when none is."""
    screen = app.ask("appState", "screen")
    if screen != "editor":
        return ""
    title = str(app.ask("title", "title"))
    if not title.endswith(MARK):
        raise ReelsError("Edits has another project open (\"%s\"), and this add-on never touches a project it did not "
                         "make. Save and close it in the app, then try again." % title)
    return title


def _open_project(app, brand, rec):
    want = project_title(brand, rec["name"])
    if _open_title(app) != want:
        app.call("openProject", id=rec["project"])
        if _open_title(app) != want:
            raise ReelsError("The project for '%s' did not open in Edits. If it was deleted or renamed there, start this "
                             "video again: reels remove, then reels new." % rec["name"])
    app.require(A.EDITOR_TOOLS)


def _clips(app):
    rows = app.ask("clips", "clips", fields=["id", "startTime", "endTime", "sourceInPoint", "sourceOutPoint"])
    try:
        clips = [{"id": r["id"], **{k: float(r[k]) for k in ("startTime", "endTime", "sourceInPoint", "sourceOutPoint")}}
                 for r in rows]
    except (KeyError, TypeError, ValueError):
        raise A._changed("the pieces on the timeline came back in another shape")
    if not clips:
        raise ReelsError("The project is empty in Edits. Start this video again: reels remove, then reels new.")
    return sorted(clips, key=lambda c: c["startTime"])


def _length(clips):
    return clips[-1]["endTime"]


def _select_and_delete(app, ids):
    for i, one in enumerate(ids):
        app.call("selectById", id=one, addToSelection=i > 0)
    if ids:
        app.call("delete")


# ----------------------------------------------------------------------------- new
def new(brand, video, name=None, say=print):
    video = os.path.abspath(os.path.expanduser(video))
    if not os.path.isfile(video):
        raise ReelsError("That video could not be found. Check where it was saved after it was sent to this Mac.")
    if A.movies().resolve() in Path(video).resolve().parents:
        raise ReelsError("That is this add-on's own working folder, which it clears. Keep the original recording somewhere "
                         "else, then try again.")
    name = slug(name or os.path.splitext(os.path.basename(video))[0])
    if not name:
        raise ReelsError("Give this Reel a short plain name with --name, for example rye-loaf.")
    if name in names(brand):
        raise ReelsError("There is already a Reel called '%s'. Use another --name, or remove it first: reels remove." % name)
    shape = probe_shape(video)
    if shape["orientation"] != "vertical":
        raise ReelsError("This video is not upright (it is %s), and this add-on only makes upright Reels. %s"
                         % (shape["orientation"], A.OTHER_WAY))
    app = A.App()
    with one_at_a_time():
        app.connect(say)
        app.require(A.HOME_TOOLS)
        _open_title(app)                                # stops here when someone else's project is open
        work = A.movies() / brand.id / name
        work.mkdir(parents=True, exist_ok=True)
        copy = work / ("recording" + os.path.splitext(video)[1].lower())
        part = work / "recording.part"
        shutil.copyfile(video, part)
        replace_patiently(part, copy)
        rec = {"schema": 1, "brand": brand.id, "name": name, "original": video, "copy": str(copy), "file": "",
               "project": app.ask("newProject", "id"), "started": time.strftime("%Y-%m-%d %H:%M:%S")}
        save(brand, rec)                                # before anything else, so the project is never orphaned
        app.require(A.EDITOR_TOOLS)
        app.call("setTitle", name=project_title(brand, name))
        app.ask("addMedia", "id", path=str(copy))
        app.call("saveProject")
        rec["ready"] = True
        save(brand, rec)
    return rec


def _ready(rec, need_words=False, need_cut=False):
    if not rec.get("ready"):
        raise ReelsError("Starting '%s' did not finish. Start it again: reels remove, then reels new." % rec["name"])
    if need_words and not rec.get("words"):
        raise ReelsError("The words of '%s' have not been read yet. Run reels takes first." % rec["name"])
    if need_cut and not rec.get("kept"):
        raise ReelsError("The takes of '%s' have not been chosen yet. Run reels cut first." % rec["name"])


# ----------------------------------------------------------------------------- takes
def read_words(got):
    """The app's words in the Factory's own shape, or a stop: a cut made on half-read words is worse than none."""
    rows = got.get("words") if isinstance(got, dict) else None
    try:
        words = [{"word": str(w["text"]).strip(), "start": float(w["start"]), "end": float(w["end"]), "speaker": ""}
                 for w in rows or []]
    except (KeyError, TypeError, ValueError):
        raise A._changed("the words came back in another shape")
    words = [w for w in words if w["word"]]
    if not words:
        raise ReelsError("No words were heard in this video, so there is nothing to choose takes from. Is there sound in it?")
    if any(b["start"] < a["start"] for a, b in zip(words, words[1:])) or any(w["end"] < w["start"] for w in words):
        raise A._changed("the times of the words are out of order")
    return words


def lines(words):
    """[(first, last, seconds of pause before it, text)]: a new line after a sentence or a pause."""
    out, first = [], 0
    for i, w in enumerate(words):
        if i + 1 == len(words) or w["word"][-1] in ".?!" or words[i + 1]["start"] - w["end"] > PAUSE:
            pause = words[first]["start"] - words[first - 1]["end"] if first else 0.0
            out.append((first, i, pause, text_of(words, [(first, i)])))
            first = i + 1
    return out


def text_of(words, ranges):
    return " ".join(w["word"] for a, b in ranges for w in words[a:b + 1])


def without(ranges, gone):
    """`ranges` of word numbers with the `gone` ranges taken out."""
    left = sorted({i for a, b in ranges for i in range(a, b + 1)} - {i for a, b in gone for i in range(a, b + 1)})
    return grouped(left)


def grouped(numbers):
    out = []
    for i in sorted(numbers):
        if out and i == out[-1][1] + 1:
            out[-1] = (out[-1][0], i)
        else:
            out.append((i, i))
    return out


def written(ranges):
    return ",".join("%d-%d" % r for r in ranges)


def takes(brand, rec, language="en", say=print):
    _ready(rec)
    if rec.get("kept"):
        raise ReelsError("'%s' has already been cut. For a small change use reels drop. To choose again: reels remove, then "
                         "reels new." % rec["name"])
    app = A.App()
    with one_at_a_time() as busy:
        app.connect(say)
        _open_project(app, brand, rec)
        clip = _clips(app)[0]["id"]
        got = app.finish_job(app.call("transcribeClip", id=clip, language=language, mergeSplitWords=True), busy.beat)
        rec["words"], rec["language"] = read_words(got), language
        save(brand, rec)
    cuts, looks = retakes.find(rec["words"])
    return {"lines": lines(rec["words"]), "cuts": cuts, "looks": looks,
            "suggested": without([(0, len(rec["words"]) - 1)], [(c["lo"], c["hi"]) for c in cuts])}


# ----------------------------------------------------------------------------- cut and drop: the arithmetic
def parse_ranges(text, count):
    """"14-124,141" -> [(14, 124), (141, 141)], in order, touching ones joined."""
    found = set()
    for part in (text or "").replace(" ", "").split(","):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        a, b = (int(m.group(1)), int(m.group(2) or m.group(1))) if m else (1, 0)
        if a > b or b >= count:
            raise ReelsError("'%s' is not a range of word numbers. Use the numbers from reels takes, 0 to %d, for example "
                             "14-124,141-270." % (part, count - 1))
        found |= set(range(a, b + 1))
    if not found:
        raise ReelsError("No words were named. Use the numbers from reels takes, for example 14-124,141-270.")
    return grouped(found)


def _hold(t, lo, hi):
    return min(max(t, lo), max(lo, hi))


def spans_for(words, ranges, duration, quiet=lambda t: t):
    """The seconds to keep for each range of words. The cut goes to a quiet moment, but never past the kept word
    on one side or the neighbouring word on the other."""
    out = []
    for a, b in ranges:
        start, end = words[a]["start"], words[b]["end"]
        lo = min(words[a - 1]["end"], start) if a else 0.0
        hi = max(words[b + 1]["start"], end) if b + 1 < len(words) else duration
        out.append((_hold(quiet(max(0.0, start - BEFORE)), lo, start), min(duration, _hold(quiet(end + AFTER), end, hi))))
    return out


def removals(clips, words, kept, gone):
    """What to take out of the timeline for the `gone` ranges: [(clip, t0, t1, word before, word after)] in the
    RECORDING's own seconds. A None neighbour means nothing kept lies between there and that piece's edge."""
    kept = {i for a, b in kept for i in range(a, b + 1)}
    out = []
    for clip in clips:
        inside = [i for i in sorted(kept)
                  if clip["sourceInPoint"] <= (words[i]["start"] + words[i]["end"]) / 2 <= clip["sourceOutPoint"]]
        for a, b in gone:
            mine = [i for i in inside if a <= i <= b]
            if not mine:
                continue
            before = max((i for i in inside if i < mine[0]), default=None)
            after = min((i for i in inside if i > mine[-1]), default=None)
            out.append((clip, words[mine[0]]["start"], words[mine[-1]]["end"], before, after))
    return out


def joins(words, ranges):
    """The words either side of every join, and what looks wrong about it."""
    out = []
    for (a, b), (c, d) in zip(ranges, ranges[1:]):
        after = text_of(words, [(c, min(d, c + 5))])
        why = []
        if words[b]["word"][-1] not in ".?!" and words[c]["word"][:1].isupper():
            why.append("the sentence before the join may not finish")
        if LEAD_INS.match(after):
            why.append("it opens with a lead-in, which may now point at nothing")
        out.append((text_of(words, [(max(a, b - 5), b)]), after, "; ".join(why)))
    return out


def still_repeated(words, ranges):
    """Lines that look said twice in the text that is LEFT, timed as the finished video plays them."""
    pieces = spans_for(words, ranges, words[-1]["end"] + 1)
    left = words_in_clip(pieces, words)
    cuts, looks = retakes.find(left)
    return [(" ".join(w["word"] for w in left[c["lo"]:c["hi"] + 1]), c["why"]) for c in cuts + looks]


def _as_planned(clips, want_length, pieces, what):
    if abs(_length(clips) - want_length) > 0.1 + 0.05 * pieces:
        raise ReelsError("%s did not come out the length it was planned to be (%.1f seconds, not %.1f), so do not use it. "
                         "Start this video again: reels remove, then reels new." % (what, _length(clips), want_length))


def cut(brand, rec, keep, say=print):
    _ready(rec, need_words=True)
    words = rec["words"]
    ranges = parse_ranges(keep, len(words))
    if rec.get("kept"):
        raise ReelsError("'%s' has already been cut. For a small change use reels drop. To choose again: reels remove, then "
                         "reels new." % rec["name"])
    app = A.App()
    with one_at_a_time():
        app.connect(say)
        _open_project(app, brand, rec)
        clips = _clips(app)
        if len(clips) != 1 or clips[0]["sourceInPoint"] > EDGE:
            raise ReelsError("The project for '%s' is already in pieces, so an earlier cut was stopped or it was edited by "
                             "hand. Start it again: reels remove, then reels new." % rec["name"])
        whole, duration = clips[0]["id"], clips[0]["endTime"]
        spans = spans_for(words, ranges, duration, lambda t: float(app.ask(
            "quietPoint", "seconds", id=whole, seconds=min(max(t, 0.0), duration), window=0.2)))
        times = sorted({t for s in spans for t in s if EDGE < t < duration - EDGE})
        if times:
            app.call("splitAt", id=whole, times=times)
        _select_and_delete(app, [c["id"] for c in _clips(app)
                                 if not any(a <= (c["startTime"] + c["endTime"]) / 2 <= b for a, b in spans)])
        after = _clips(app)
        _as_planned(after, sum(b - a for a, b in spans), len(spans), "The cut")
        app.call("saveProject")
        rec["kept"], rec["was"], rec["seconds"] = ranges, round(duration, 1), round(_length(after), 1)
        save(brand, rec)
    return rec


def drop(brand, rec, which, say=print):
    """Take words out of the edit as it stands. The captions do not move when a gap closes, so they are cleared
    and made afresh by `finish`."""
    _ready(rec, need_words=True, need_cut=True)
    words, kept = rec["words"], [tuple(r) for r in rec["kept"]]
    gone = parse_ranges(which, len(words))
    left = without(kept, gone)
    if left == kept:
        raise ReelsError("Those words are already out of the edit, so nothing was changed.")
    if not left:
        raise ReelsError("That would take everything out, so nothing was changed.")
    app = A.App()
    with one_at_a_time():
        app.connect(say)
        _open_project(app, brand, rec)
        clips, taken = _clips(app), 0.0
        before_length = _length(clips)
        # First of all, so a run that is stopped half way can never leave old captions on a new cut.
        rec["captions"] = rec["finished"] = False
        save(brand, rec)
        _clear_captions(app)
        for clip, start, end, before, after in reversed(removals(clips, words, kept, gone)):
            # From the end backwards, so earlier pieces stay where they were. The piece is looked up again each time:
            # a split may have given it another number.
            clip = next(c for c in _clips(app) if abs(c["startTime"] - clip["startTime"]) < EDGE)

            def quiet(source, _clip=clip):
                at = _clip["startTime"] + source - _clip["sourceInPoint"]
                got = float(app.ask("quietPoint", "seconds", id=_clip["id"], window=0.15,
                                    seconds=min(max(at, _clip["startTime"]), _clip["endTime"])))
                return _clip["sourceInPoint"] + got - _clip["startTime"]
            t0 = clip["sourceInPoint"] if before is None else _hold(quiet(start - 0.05), min(words[before]["end"], start), start)
            t1 = clip["sourceOutPoint"] if after is None else _hold(quiet(end + 0.08), end, max(words[after]["start"], end))
            a, b = (clip["startTime"] + t - clip["sourceInPoint"] for t in (t0, t1))
            times = [t for t in (a, b) if clip["startTime"] + EDGE < t < clip["endTime"] - EDGE]
            if times:
                app.call("splitAt", id=clip["id"], times=times)
            _select_and_delete(app, [c["id"] for c in _clips(app) if a - EDGE <= c["startTime"] and c["endTime"] <= b + EDGE])
            taken += b - a
        now = _clips(app)
        _as_planned(now, before_length - taken, 2, "The change")
        app.call("saveProject")
        rec["kept"], rec["seconds"] = left, round(_length(now), 1)
        save(brand, rec)
    return rec


# ----------------------------------------------------------------------------- the title and the names
def _kept_text(rec):
    return text_of(rec["words"], rec["kept"])


def title_problems(title, said, brand):
    """Why this title may not go on the video. Every number has to be said in it AND be one of the brand's facts."""
    title = " ".join((title or "").split())
    if not title:
        return ["there is no title"]
    out = []
    if len(title.split()) > TITLE_WORDS:
        out.append("it has %d words, and %d is the most that can be read in time" % (len(title.split()), TITLE_WORDS))
    # "7 days" and "seven days" are both claims; "one thing" is not.
    small = [n for n in G.spelled_numbers(title, every_size=True) if n["value"] >= G.SPELLED_CLAIM_FROM or G.COUNT not in n["units"]]
    numbers = G.extract_numbers(title) + small + G.quantity_numbers(title)
    heard, facts = G.evidence_numbers(said), G.build_corpus(brand).items if numbers else []
    for n in numbers:
        if not any(h["value"] == n["value"] and G.same_kind(h["units"], n["units"]) for h in heard):
            out.append("it says %s, which is not said in the video" % n["shown"])
        elif not n["structural"] and not any(f.value == n["value"] and G.same_kind(f.units, n["units"]) and not f.weak
                                             for f in facts):
            out.append("it says %s, which is not recorded as one of the brand's facts. If it is true, add the fact with "
                       "where it comes from; if not, take it out" % n["shown"])
    return out


def own_names(brand):
    """The names this brand writes itself: the only list a misheard name is corrected from."""
    d = brand.data
    found = [brand.name] + list(d.get("own_brands") or []) + [i.get("display_name") for i in d.get("identities") or []]
    found += [o.get("name") for o in d.get("offers") or []]
    return sorted({" ".join(str(n).split()) for n in found if n and len(str(n)) >= 4})


def _bare(text):
    return re.sub(r"[^a-z0-9]", "", text.lower().replace("&", "and"))


def misheard(text, wanted):
    """[(as written, the brand's own name)]: near misses only, never something that already reads right."""
    words, seen_at = text.split(), []
    right = {_bare(n) for n in wanted}
    for name in wanted:
        for size in {len(name.split()), max(1, len(name.split()) - 1), len(name.split()) + 1}:
            for i in range(len(words) - size + 1):
                seen = " ".join(words[i:i + size]).strip(".,;:!?\"'")
                bare = _bare(seen)
                near = difflib.SequenceMatcher(None, bare, _bare(name)).ratio()
                if near >= 0.8 and not any(r in bare or bare in r for r in right):
                    seen_at.append((near, i, i + size, seen, name))
    out, taken = set(), set()
    for _near, a, b, seen, name in sorted(seen_at, key=lambda s: -s[0]):       # the closest reading of each spot wins
        if not taken & set(range(a, b)):
            taken |= set(range(a, b))
            out.add((seen, name))
    return sorted(out)


def parse_fixes(text):
    """"Mapel=Maple, Eva=Ava" -> {"Mapel": "Maple", "Eva": "Ava"}"""
    out = {}
    for part in re.split(r",(?=[^,]*=)", text or ""):          # a comma inside a name is not a new correction
        if part.strip():
            wrong, eq, right = (p.strip() for p in part.partition("="))
            if not (wrong and eq and right):
                raise ReelsError("Write a correction as \"what it says=what it should say\", with a comma between several.")
            out[wrong] = right
    return out


def apply_fixes(text, fixes):
    for wrong, right in fixes.items():
        # A spot that already reads right is stepped over, so "Main=Main Street" is safe to apply twice.
        parts = text.split(right)
        text = right.join(re.sub(r"(?<!\w)%s(?!\w)" % re.escape(wrong), lambda _m, r=right: r, p, flags=re.I) for p in parts)
    return text


# ----------------------------------------------------------------------------- finish
def _captions(app):
    got = app.call("captions")
    rows = got.get("captions") if isinstance(got, dict) else got
    try:
        return [{"id": c["id"], "text": " ".join(str(t["text"]).strip() for t in c.get("tokens") or [])} for c in rows]
    except (KeyError, TypeError, AttributeError):
        raise A._changed("the captions came back in another shape")


def _clear_captions(app):
    if _captions(app):
        app.call("deleteCaptions")


def _look(brand):
    got = ((brand.data.get("video") or {}).get("reels") or {})
    return {k: got[k] for k in ("caption_style", "title_style", "title_colour", "title_box", "title_height") if k in got}


def _put_title(app, brand, rec, title, look, length):
    wanted = [title, look]
    if rec.get("title") == wanted:
        return
    if rec.get("title_id"):
        before = _length(_clips(app))
        _select_and_delete(app, [rec["title_id"]])
        _as_planned(_clips(app), before, 0, "Changing the title")
        rec["title_id"] = rec["title"] = None
        save(brand, rec)
    made = app.ask("addText", "id", text=title, duration=min(TITLE_SECONDS, length), atSeconds=0)
    rec["title_id"] = made
    save(brand, rec)                                    # known at once, so a stopped run never leaves two titles
    if look.get("title_style"):
        app.call("applyTextPreset", name=look["title_style"], ids=made)
    if look.get("title_colour"):
        app.call("setTextStyle", id=made, color=look["title_colour"])
    app.call("setTextPosition", id=made, x=0.5, y=look.get("title_height", TITLE_HEIGHT) / 100.0)
    if look.get("title_box", True):
        app.call("setEmphasis", id=made, style="backgroundPill")
    rec["title"] = wanted
    save(brand, rec)


def _export(app, raw, length, busy):
    if raw.exists():
        raw.unlink()                                    # so an old export can never pass for this one
    app.call("export", path=str(raw))
    deadline = time.time() + A.JOB_WAIT
    while True:
        state = app.ask("exportStatus", "state")
        if state in ("failed", "cancelled", "idle"):
            raise ReelsError("Edits did not finish the export (%s). Look at the app, then run reels finish again." % state)
        if state == "complete" and raw.exists():
            break
        if time.time() > deadline:
            raise ReelsError("The export has been running for 20 minutes without finishing. Look at the app, then run reels "
                             "finish again.")
        time.sleep(0.5)
        busy.beat()
    if abs(probe_duration(str(raw)) - length) > 1.0:
        raise ReelsError("The exported file is not the length of the edit, so it was not used. Run reels finish again.")


def level(raw, out, length):
    """The export as every platform takes it: upright 1080x1920, H.264, at the Factory's own loudness."""
    shape = probe_shape(raw)
    if shape["orientation"] != "vertical" or abs(shape["width"] * 16 - shape["height"] * 9) > shape["height"] * 0.2:
        raise ReelsError("The export is not an upright 9 by 16 picture (%dx%d). Set the project to 9:16 in Edits, then run "
                         "reels finish again." % (shape["width"], shape["height"]))
    ff, _fp = programs()
    os.makedirs(os.path.dirname(out), exist_ok=True)
    plain = {"recipe": {"pitch": 1.0, "speed": 1.0, "eq": "none"}, "head": 0, "tail": 0, "length_out": length}
    with tempfile.TemporaryDirectory(prefix=".levelling-", dir=os.path.dirname(out)) as scratch:
        gain, ceiling = V.level_sound(ff, raw, plain, scratch)
        if gain is None:
            raise ReelsError("The exported video is silent, so it was not used. Check the sound in Edits.")
        working = os.path.join(scratch, "reel.mp4")
        run([ff, "-y", "-hide_banner", "-loglevel", "error", "-i", raw, "-map", "0:v:0", "-map", "0:a:0", "-map_metadata", "-1",
             "-vf", "scale=1080:1920:flags=lanczos,setsar=1", "-af", V._levelled(gain, ceiling),
             "-c:v", "libx264", "-preset", V.ENCODE["preset"], "-crf", V.ENCODE["crf"], "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", V.SOUND_BITRATE, "-ar", str(V.AUDIO_RATE), "-movflags", "+faststart", working],
            "level the finished video")
        replace_patiently(working, out)
    return sounds.loudness(out)


def frame_sheet(video, picture, length):
    """Six frames of the FINISHED file side by side: the title once it has settled, then through to the end."""
    from PIL import Image
    times = [min(TITLE_SECONDS, length) - 0.4] + [length * f for f in (0.2, 0.4, 0.6, 0.8)] + [length - 0.4]
    frames = [V.grab_frame(video, max(0.0, t)) for t in times]
    if not all(frames):
        raise ReelsError("The finished video could not be looked at frame by frame, so do not use it yet.")
    sheet = Image.new("RGB", (270 * len(frames), 480))
    for i, frame in enumerate(frames):
        sheet.paste(frame.resize((270, 480)), (270 * i, 0))
    sheet.save(picture, quality=88)


def _own_file(brand, rec):
    """Where this Reel's finished video goes. The same place each time it is finished again, and never where another
    video lies, or where another Reel in progress has its own or will want to."""
    def at(name):
        return brand.path("Output", "reels", name)
    if rec.get("file"):
        return at(rec["file"])
    others = [load(brand, name) for name in names(brand) if name != rec["name"]]
    claimed = {f.casefold() for o in others for f in (o["name"] + ".mp4", o.get("file") or "")}
    file, n = rec["name"] + ".mp4", 2
    # An earlier version kept no note of the file ("file" is not there at all), so its age has to say.
    if "file" not in rec and "finished" in rec and file.casefold() not in claimed and os.path.isfile(at(file)) \
            and os.path.getmtime(at(file)) > time.mktime(time.strptime(rec["started"], "%Y-%m-%d %H:%M:%S")):
        return at(file)
    while file.casefold() in claimed or os.path.lexists(at(file)):
        file, n = "%s-%d.mp4" % (rec["name"], n), n + 1
    return at(file)


def finish(brand, rec, title, fixes="", say=print):
    _ready(rec, need_words=True, need_cut=True)
    said, title = _kept_text(rec), " ".join((title or "").split())
    wrong = title_problems(title, said, brand)
    if wrong:
        raise ReelsError("That title cannot go on the video: %s." % "; ".join(wrong))
    verdict = gate.check("%s\n%s" % (title, said), gate.GateRules.for_brand(brand))
    if verdict.status == gate.DROP:
        raise ReelsError("This may not be published: %s. Take those words out with reels drop, or leave this video."
                         % "; ".join(verdict.reasons))
    if verdict.status == gate.HOLD:
        raise ReelsError("This needs a disclaimer or a sign-off first (%s), and this add-on cannot put a disclaimer on the "
                         "picture or record who signed. Use the make-clips workflow for this video: it does both."
                         % "; ".join(verdict.reasons))
    rec["fixes"] = dict(rec.get("fixes") or {}, **parse_fixes(fixes))
    look = _look(brand)
    app = A.App()
    with one_at_a_time() as busy:
        app.connect(say)
        _open_project(app, brand, rec)
        out = _own_file(brand, rec)
        rec["finished"] = False
        save(brand, rec)
        clips = _clips(app)
        length = _length(clips)
        for c in clips:
            app.call("setSound", id=c["id"], volumeDb=0, **CLEAN)
        if not rec.get("captions"):
            _clear_captions(app)
            app.finish_job(app.call("generateCaptions", source="all", language=rec.get("language", "en"), curseWords=False),
                           busy.beat)
            rec["captions"] = True
            save(brand, rec)
        if look.get("caption_style"):
            app.call("setCaptionStyle", style=look["caption_style"])
        for c in _captions(app):
            better = apply_fixes(c["text"], rec["fixes"])
            if better != c["text"]:
                app.call("editCaption", id=c["id"], text=better)
        captions = [c["text"] for c in _captions(app)]
        if not captions:
            raise ReelsError("Edits made no captions for this video, so it was not exported. Look at the app, then run reels "
                             "finish again.")
        _put_title(app, brand, rec, title, look, length)
        app.call("saveProject")
        say("Exporting %s of video. This can take a few minutes..." % fmt_ts(length, 0))
        raw = A.movies() / brand.id / rec["name"] / "export.mp4"
        _export(app, raw, length, busy)
        rec["file"] = os.path.basename(out)
        save(brand, rec)                                # before it is written, so a stopped run finds its own file again
        loud, peak = level(str(raw), out, length)
        raw.unlink()
        picture = os.path.splitext(out)[0] + "-frames.jpg"
        frame_sheet(out, picture, length)
        rec["finished"] = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "seconds": round(length, 1), "lufs": loud, "peak": peak}
        save(brand, rec)
    return {"file": out, "picture": picture, "seconds": length, "lufs": loud, "peak": peak, "captions": captions,
            "names": misheard(" ".join(captions), own_names(brand)), "look": look,
            "missed": [w for w, r in rec["fixes"].items() if apply_fixes(" ".join(captions), {w: r}) != " ".join(captions)]}


# ----------------------------------------------------------------------------- remove
def remove(brand, rec, confirm=False, say=print):
    """Delete the project THIS add-on made for one Reel, its working copy and its record. The original
    recording and the finished video stay."""
    if not confirm:
        return False
    app = A.App()
    with one_at_a_time():
        app.connect(say)
        app.require({"projects", "deleteProject"})
        want = project_title(brand, rec["name"])
        rows = app.ask("projects", "projects")
        there = [p for p in rows if isinstance(p, dict) and p.get("id") == rec["project"]] if isinstance(rows, list) else None
        if there is None or any(not (p.get("name") or p.get("title")) for p in there):
            raise A._changed("its list of projects came back in another shape")
        if there:
            title = there[0].get("name") or there[0].get("title")
            if title != want and rec.get("ready"):
                raise ReelsError("The project in Edits is now called \"%s\", not the name this add-on gave it, so it was left "
                                 "alone. Delete it in the app yourself if you no longer want it." % title)
            if _open_title(app) == want:
                app.call("closeProject")
            app.call("deleteProject", id=rec["project"])
    shutil.rmtree(A.movies() / brand.id / rec["name"], ignore_errors=True)      # only ever holds our own copies
    os.remove(record_path(brand, rec["name"]))
    return True
