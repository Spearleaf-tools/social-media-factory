"""edit.py - the layout editor: a face and a shared screen, switched where the edit plan says.

THE PLAN is a JSON file the assistant writes after reading the transcript (Output/video/<recording>/riverside/
edit-plan.json). Times are the transcript's, as seconds or "MM:SS".

    {"brand": "maple-and-main", "recording": "2026-09-12 Dense loaves",
     "screen_area": [0, 0.08, 1, 0.92],                     optional: the part of the shared screen worth showing,
                                                            as shares of its picture (left, top, width, height)
     "face_at": 0.5,                                        optional: where the face is, 0 left to 1 right
     "wide": {"title": "Why loaves come out dense",
              "keep": [["00:00", "05:12.4"], ["05:31", "14:02"]],
              "layouts": [{"from": "00:00", "show": "face"}, {"from": "00:41", "show": "side"}]},
     "shorts": [{"clip": "A1", "layouts": [{"from": "02:14", "show": "both"}]}]}

A layout holds until the next one. In the wide video: `face`, `screen`, `corner` (the screen, with the face in the
bottom right corner) or `side` (next to each other). In a short: `face`, `screen` or `both` (screen above, face below).

THE WIDE VIDEO is everything in `keep`. What lies between two kept ranges is a mistake somebody called out, or
anything else that should go; it is listed word for word. Long pauses and fillers come out by the fine cut's own rules.

THE SHORTS are clips from the recording's cut list, already through the rough cut and the fine cut. So the hooks,
the off-camera rule, the compliance gate and the person's yes to a list of wrong takes are the Factory's usual ones.
Only the picture is made again here. The finished shorts take the place of the plain fine cuts in the fine-cut
report, so the word check, the captions and the delivery that follow read them like any other clip. The plain report
is kept beside it, and is what a second render starts from.

SOUND AND PICTURE are both laid out from one list of whole frames: every shot is given an exact number of frames,
and the sound is copied sample by sample over the same frames. So they cannot drift apart, however many cuts.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import wave

from smf import services
from smf.addons.riverside import takes
from smf.brands import replace_patiently
from smf.video import fine_cut, gate, multicam, retakes, rough_cut, variants
from smf.video.common import (SAVING_AT_ONCE, TRANSCRIPT_FILE, TURN_GAP, Transcript, VideoError, as_brand, fmt_ts, join_parts, locate, one_by_one, output_dir,
                              parse_ts, probe_duration, probe_shape, programs, read_json, resolve, run, slug,
                              transcriptions_dir, usable_part, write_json_atomic)
from smf.video.sync import same_file

PLAN_FILE, REPORT_FILE = "edit-plan.json", "edit-report.json"
FINE_REPORT, PLAIN_REPORT = "fine-cut-report.json", "plain-fine-cut-report.json"
MADE_WITH = variants.FACE_AND_SCREEN
SIZE = {"wide": (1920, 1080), "tall": (1080, 1920)}
SHOWS = {"wide": ("face", "screen", "corner", "side"), "tall": ("face", "screen", "both")}
SHORTEST_LAYOUT = 2.0         # seconds in the finished video; shorter reads as a glitch
SHORTEST_SHORT = 8.0
NEAR_A_SENTENCE = 1.5         # a written layout time this close to a sentence's start means that sentence
EDGE = 0.5                    # a cut leaves up to this much air beside a word, which belongs to that word's layout
BACKDROP = "0x0D0D0D"
RATE = 48000
FADE = 0.012                  # the sound at each join, so it never clicks


# ----------------------------------------------------------------------------- the plan file
def folder(brand, recording, *parts):
    return output_dir(brand, recording, "riverside", *parts)


def _only(data, allowed, where, needs=()):
    if not isinstance(data, dict):
        raise VideoError("%s in the edit plan is not written the way it should be." % where)
    odd = sorted(set(data) - set(allowed))
    if odd:
        raise VideoError("The edit plan has something it should not in %s: %s. It can hold: %s."
                         % (where, ", ".join(odd), ", ".join(allowed)))
    for key in needs:
        if not data.get(key):
            raise VideoError("The edit plan says nothing under '%s' in %s." % (key, where))


def _layouts(items, shape, where):
    if not isinstance(items, list) or not items:
        raise VideoError("The edit plan has no layouts for %s." % where)
    out = []
    for item in items:
        _only(item, ("from", "show"), "a layout of %s" % where)
        if item.get("show") not in SHOWS[shape]:
            raise VideoError("'%s' is not something %s can show. It can show: %s."
                             % (item.get("show"), where, ", ".join(SHOWS[shape])))
        out.append((parse_ts(item.get("from", 0)), item["show"]))
    if [t for t, _s in out] != sorted({t for t, _s in out}):
        raise VideoError("The layouts of %s are not in order of time, or two begin at the same moment." % where)
    return out


def load_plan(brand, recording):
    brand = as_brand(brand)
    path = folder(brand, recording, PLAN_FILE)
    if not os.path.isfile(path):
        raise VideoError("'%s' has no edit plan yet. It is written after reading the transcript and saved as %s."
                         % (recording, locate(brand, path)))
    raw = read_json(path, "The edit plan for '%s'" % recording)
    _only(raw, ("brand", "recording", "screen_area", "face_at", "wide", "shorts"), "the plan")
    if raw.get("brand") != brand.id or raw.get("recording") != recording:
        raise VideoError("The edit plan names a different brand or recording ('%s', '%s'). Nothing was done."
                         % (raw.get("brand"), raw.get("recording")))
    plan = {"wide": None, "shorts": [], "area": [0.0, 0.0, 1.0, 1.0], "face_at": None}
    number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)                    # noqa: E731
    if raw.get("screen_area") is not None:
        a = raw["screen_area"]
        if not (isinstance(a, list) and len(a) == 4 and all(number(v) and 0 <= v <= 1 for v in a)
                and a[2] >= 0.1 and a[3] >= 0.1 and a[0] + a[2] <= 1.001 and a[1] + a[3] <= 1.001):
            raise VideoError("'screen_area' is four shares from 0 to 1: left, top, width, height, staying inside the picture.")
        plan["area"] = [float(v) for v in a]
    if raw.get("face_at") is not None:
        if not number(raw["face_at"]) or not 0 <= raw["face_at"] <= 1:
            raise VideoError("'face_at' is a number from 0 (far left) to 1 (far right).")
        plan["face_at"] = float(raw["face_at"])
    if raw.get("wide"):
        w = raw["wide"]
        _only(w, ("title", "keep", "layouts"), "the wide video", ("title", "keep"))
        try:
            keep = [(parse_ts(a), parse_ts(b)) for a, b in w["keep"]]
        except (TypeError, ValueError):
            raise VideoError("'keep' is a list of pairs: where a kept stretch begins and where it ends.")
        for i, (a, b) in enumerate(keep):
            if b <= a or (i and a < keep[i - 1][1]):
                raise VideoError("The kept stretch %s - %s ends before it begins, or overlaps the one before it."
                                 % (fmt_ts(a), fmt_ts(b)))
        plan["wide"] = {"title": str(w["title"]), "keep": keep, "layouts": _layouts(w.get("layouts"), "wide", "the wide video")}
    for s in raw.get("shorts") or []:
        _only(s, ("clip", "layouts", "start_agreed"), "a short", ("clip",))
        cid = str(s["clip"]).upper()
        if cid in {x["clip"] for x in plan["shorts"]}:
            raise VideoError("The edit plan lists the short %s twice." % cid)
        plan["shorts"].append({"clip": cid, "layouts": _layouts(s.get("layouts"), "tall", "short " + cid),
                               "start_agreed": str(s.get("start_agreed") or "").strip()})
    if not plan["wide"] and not plan["shorts"]:
        raise VideoError("The edit plan asks for nothing: no wide video and no shorts.")
    return plan


def mark_of(plan, part):
    """Changes whenever anything in the plan that shapes this one video changes."""
    return hashlib.sha1(json.dumps([plan["area"], plan["face_at"], part], sort_keys=True).encode("utf-8")).hexdigest()


# ----------------------------------------------------------------------------- what is being edited
def _price():
    """What a transcript costs, in one sentence without its full stop: from the one list, or where to look once it is old."""
    return services.cost_line(services.by_id("elevenlabs")).split(". ")[0].rstrip(".")


class Ready(object):
    """One filed take, its transcript, and everything measured once."""

    def __init__(self, brand, recording):
        self.brand, self.recording = as_brand(brand), recording
        self.take = takes.load(self.brand, recording)
        if not os.path.isfile(os.path.join(transcriptions_dir(self.brand, recording), TRANSCRIPT_FILE)):
            raise VideoError("'%s' has no transcript yet. Transcribe it first: that needs an ElevenLabs key. %s. "
                             "A subtitle file is not enough here, because this editor needs the time of every word."
                             % (recording, _price()))
        self.transcript = Transcript.load(self.brand, recording)
        here = lambda t: os.path.join(takes.recording_dir(self.brand, recording), t["file"])      # noqa: E731
        faces = [t for t in self.take["tracks"] if t["role"] == "face"]
        if len(faces) > 1:
            raise VideoError("This take has %d people on their own cameras, so it is a job for the two-camera tools "
                             "(sync, then multicam), which show whoever is talking. This editor is for one face and a "
                             "shared screen." % len(faces))
        self.face = here(faces[0])
        self.screen = next((here(t) for t in self.take["tracks"] if t["role"] == "screen"), None)
        for path in filter(None, (self.face, self.screen)):
            if not os.path.isfile(path):
                raise VideoError("'%s' is no longer in the recording's folder. Put it back and try again."
                                 % os.path.basename(path))
        if not self.transcript.word_level:
            raise VideoError("This transcript has sentence times only. The editor needs the time of every word, so "
                             "transcribe the face video. That needs an ElevenLabs key. %s." % _price())
        self.duration = probe_duration(self.face)
        heard = float(self.transcript.source.get("duration") or self.duration)
        if abs(heard - self.duration) > rough_cut.SAME_FILE_TOLERANCE:
            raise VideoError("The transcript was made from a file %s long, and the face video is %s long. Transcribe "
                             "'%s' itself." % (fmt_ts(heard), fmt_ts(self.duration), os.path.basename(self.face)))
        self.shape = probe_shape(self.face)
        self.screen_shape = probe_shape(self.screen) if self.screen else None
        self.screen_late = float(self.take.get("screen_late") or 0.0)
        self.screen_length = probe_duration(self.screen) if self.screen else 0.0
        self.fps_text, self.fps = multicam.frame_rate(self.face)
        self.policy = gate.SpeakerPolicy.for_transcript(self.brand, self.transcript)
        self._loudness = None

    @property
    def loudness(self):
        if self._loudness is None:
            self._loudness = fine_cut.Envelope.measure(self.face)
        return self._loudness


# ----------------------------------------------------------------------------- where layouts change
def on_sentences(layouts, segments, where):
    """([(time, show)], problems): every change moved onto the start of the sentence it was meant for."""
    out, problems = [], []
    for at, show in layouts:
        if at <= segments[0]["start"]:
            out.append((0.0, show))
            continue
        i = min(range(len(segments)), key=lambda k: abs(segments[k]["start"] - at))
        start = segments[i]["start"]
        if abs(start - at) > NEAR_A_SENTENCE:
            around = [s for s in segments if s["start"] <= at][-1:] + [s for s in segments if s["start"] > at][:1]
            problems.append("%s: the change to '%s' at %s is in the middle of a sentence. Nearest sentence starts: %s."
                            % (where, show, fmt_ts(at), " or ".join("%s (\"%s\")" % (
                                fmt_ts(s["start"]), " ".join(s["text"].split()[:5])) for s in around)))
        before = segments[i - 1]["end"] if i else 0.0
        out.append((max(before, start - 0.1), show))
    return out, problems


def shots_of(pieces, layouts, fps):
    """The kept stretches split where the layout changes, in whole frames:
    [{"first", "frames", "show", "at"}], `first` a frame of the face video and `at` one of the finished video."""
    shots, at = [], 0
    for a, b in pieces:
        first, last = int(round(a * fps)), int(round(b * fps))
        marks = [int(round(t * fps)) for t, _s in layouts if a + EDGE < t < b - EDGE]
        for x, y in zip([first] + marks, marks + [last]):
            if y <= x:
                continue
            # Judged a little way in: the air left before a sentence belongs to that sentence.
            t = min(x / fps + EDGE, (x + y) / 2.0 / fps)
            show = ([s for when, s in layouts if when <= t] or [layouts[0][1]])[-1]
            if shots and shots[-1]["show"] == show and shots[-1]["first"] + shots[-1]["frames"] == x:
                shots[-1]["frames"] += y - x
            else:
                shots.append({"first": x, "frames": y - x, "show": show, "at": at})
            at += y - x
    return shots


def runs_of(shots):
    """Neighbouring shots that show the same layout, as the viewer sees them: [(show, at, frames)]."""
    out = []
    for s in shots:
        if out and out[-1][0] == s["show"]:
            out[-1][2] += s["frames"]
        else:
            out.append([s["show"], s["at"], s["frames"]])
    return out


# ----------------------------------------------------------------------------- where things sit
def _even(v):
    return max(2, int(round(v / 2.0)) * 2)


def _fit(aspect, box):
    """The largest picture of this shape inside a box, in its middle."""
    x, y, w, h = box
    pw, ph = (w, w / aspect) if w / aspect <= h else (h * aspect, h)
    pw, ph = _even(pw), _even(ph)
    return x + (w - pw) // 2, y + (h - ph) // 2, pw, ph


def places(show, shape, screen_aspect):
    """{"screen": (x, y, w, h), "face": (x, y, w, h)} in the finished picture. Drawn in that order."""
    W, H = SIZE[shape]
    if show == "face":
        return {"face": (0, 0, W, H)}
    if show == "screen":
        return {"screen": _fit(screen_aspect, (0, 0, W, H))}
    if show == "corner":
        return {"screen": _fit(screen_aspect, (0, 0, W, H)), "face": (W - 400, H - 400, 360, 360)}
    if show == "side":
        return {"screen": _fit(screen_aspect, (40, 40, 1240, H - 80)), "face": (1320, 190, 560, 700)}
    screen_h = min(_even(W / screen_aspect), 960)
    return {"screen": _fit(screen_aspect, (0, 0, W, screen_h)), "face": (0, screen_h, W, H - screen_h)}


def face_window(shape, box, face):
    """The slice of the face video that fills `box` without stretching anybody, centred on the face."""
    W, H = shape["width"], shape["height"]
    aspect = box[2] / float(box[3])
    w = min(W, H * aspect)
    h = w / aspect
    x = min(max(0.0, face["x"] * W - w / 2.0), W - w)
    top = face["y"] * H - variants.HEAD_AT * h if face.get("h") else (H - h) / 2.0
    y = min(max(0.0, top), H - h)
    return int(x) // 2 * 2, int(y) // 2 * 2, int(w) // 2 * 2, int(h) // 2 * 2


def face_fits(shape, window, face):
    """Is the whole head inside the slice? A face finder's box is about three quarters as wide as it is tall."""
    x, y, w, h = window
    cx, cy, half = face["x"] * shape["width"], face["y"] * shape["height"], face["h"] * shape["height"] / 2.0
    return cx - 0.75 * half >= x and cx + 0.75 * half <= x + w and cy - half >= y and cy + half <= y + h


def _look_for_face(ready, times, finder):
    """The Factory's face finder, on frames taken at these moments. Handing it the whole recording would mean
    decoding an hour of video to look at nine frames, so the frames are first put into a tiny video."""
    ff, _fp = programs()
    with tempfile.TemporaryDirectory(prefix="smf-face-") as scratch:
        for i, t in enumerate(times):
            run([ff, "-y", "-v", "error", "-ss", "%.3f" % t, "-i", ready.face, "-frames:v", "1", "-vf", "scale=640:-2",
                 os.path.join(scratch, "f%03d.png" % i)], "look at a frame of the face video")
        tiny = os.path.join(scratch, "faces.mp4")
        run([ff, "-y", "-v", "error", "-framerate", "1", "-i", os.path.join(scratch, "f%03d.png"), "-r", "5",
             "-pix_fmt", "yuv420p", tiny], "put the frames together")
        return finder(tiny, ready.shape, float(len(times)))


def faces_in(ready, shots, finder):
    """Where the face is through one video: one answer for each part of it that shows the face."""
    frames = [(s["first"] + k) / ready.fps for s in shots if s["show"] != "screen"
              for k in range(0, s["frames"], max(1, int(ready.fps / 2)))]
    if not frames:
        return []
    groups = min(6, max(1, len(frames) // 20))
    size = len(frames) / float(groups)
    out = []
    for g in range(groups):
        part = frames[int(g * size):int((g + 1) * size)]
        picked = [part[int((k + 0.5) * len(part) / 5.0)] for k in range(5)]
        out.append(dict(_look_for_face(ready, picked, finder), near=picked[2]))
    return out


# ----------------------------------------------------------------------------- planning one video
def _finish(ready, plan, out, layouts, finder):
    """What both kinds of video share: the shots, and everything that can be wrong with them."""
    shape, where = out["shape"], out["name"]
    changes, problems = on_sentences(layouts, ready.transcript.segments, where)
    out["problems"] += problems
    shots = out["shots"] = shots_of(out["pieces"], changes, ready.fps)
    out["frames"] = sum(s["frames"] for s in shots)
    out["seconds"] = round(out["frames"] / ready.fps, 3)
    out["area"] = plan["area"]
    for show, at, frames in runs_of(shots):
        if frames / ready.fps < SHORTEST_LAYOUT - 0.5 / ready.fps and frames < out["frames"]:
            out["problems"].append("%s: '%s' at %s stays up for only %.1f seconds. Give it at least %.0f, or leave it out."
                                   % (where, show, fmt_ts(at / ready.fps), frames / ready.fps, SHORTEST_LAYOUT))
    needs_screen = [s for s in shots if s["show"] != "face"]
    if needs_screen and not ready.screen:
        out["problems"].append("%s: it asks to show the screen, but this take has no shared screen." % where)
        return out
    lo, hi = ready.screen_late, ready.screen_late + ready.screen_length
    for s in needs_screen:
        a, b = s["first"] / ready.fps, (s["first"] + s["frames"]) / ready.fps
        if a < lo - 0.1 or b > hi + 0.1:
            out["problems"].append("%s: the screen is asked for at %s - %s, but the shared screen only runs from %s to %s."
                                   % (where, fmt_ts(a), fmt_ts(b), fmt_ts(lo), fmt_ts(hi)))
            break

    out["face"] = {"x": 0.5, "y": 0.5, "h": 0.0}
    if not any(s["show"] != "screen" for s in shots):
        return out
    if plan["face_at"] is not None:
        out["face"]["x"] = plan["face_at"]
        out["notes"].append("%s: the face was placed by hand, so nothing checked that it is not cut off. Look at it." % where)
        return out
    looked = faces_in(ready, shots, finder)
    seen = [f for f in looked if f.get("found")]
    if not seen:
        out["notes"].append("%s: %s" % (where, looked[0].get("note") or variants.NO_FACE))
        return out
    mid = lambda key: sorted(f[key] for f in seen)[len(seen) // 2]                                # noqa: E731
    out["face"] = {"x": mid("x"), "y": mid("y"), "h": mid("h")}
    if len(seen) < len(looked):
        out["notes"].append("%s: no face was seen around %s. Look at that part."
                            % (where, ", ".join(fmt_ts(f["near"], 0) for f in looked if not f.get("found"))))
    for show in sorted({s["show"] for s in shots} - {"screen"}):
        window = face_window(ready.shape, places(show, shape, screen_aspect(ready, plan["area"]))["face"], out["face"])
        cut = [f for f in seen if not face_fits(ready.shape, window, f)]
        if cut:
            out["problems"].append("%s: in '%s' the face would be cut off around %s. Show something else there, or say "
                                   "where the face is with 'face_at'." % (where, show, ", ".join(fmt_ts(f["near"], 0) for f in cut)))
    return out


def screen_aspect(ready, area):
    if not ready.screen_shape:
        return 16.0 / 9.0
    return ready.screen_shape["width"] * area[2] / float(ready.screen_shape["height"] * area[3])


def _inside(words, a, b):
    return [w for w in words if a <= (w["start"] + w["end"]) / 2.0 < b]


def _text(words, most=40):
    said = [w["word"] for w in words]
    return " ".join(said) if len(said) <= most else "%s ... %s" % (" ".join(said[:most // 2]), " ".join(said[-most // 2:]))


def plan_wide(ready, plan, finder):
    ready.policy.require_checkable()
    words, turns = ready.transcript.words, ready.transcript.turns()
    wide = plan["wide"]
    out = {"name": "The wide video", "shape": "wide", "title": wide["title"], "pieces": [], "problems": [], "notes": [],
           "cuts": [], "still_in": [], "tightened": 0}
    spans, at = [], 0.0
    for a, b in wide["keep"] + [(ready.duration, None)]:
        gone = _inside(words, at, a)
        if gone:
            out["cuts"].append({"from": round(at, 2), "to": round(a, 2), "words": _text(gone)})
        if b is None:
            break
        at = b
        whole = {"start": a, "end": min(b, ready.duration), "starts_with": "", "ends_with": ""}
        for p in gate.publishable_pieces(whole, turns, ready.policy) if ready.policy.labelled else [dict(whole, wall_lo=None, wall_hi=None)]:
            said = _inside(words, p["start"], p["end"])
            if not said:
                continue
            spans.append(("wide", len(spans), said))
            # Times are the first and last kept word's own, so a neighbour that is being cut is never touched.
            keeps, removed = fine_cut.plan_segment(said[0]["start"], said[-1]["end"], words, envelope=ready.loudness,
                                                   walls=(p["wall_lo"], p["wall_hi"]))
            out["pieces"] += [(x, min(y, ready.duration)) for x, y in keeps]
            out["tightened"] += len(removed)
    if not out["pieces"]:
        raise VideoError("Nothing is said in the stretches the wide video keeps, so there is no video to make.")
    # Anything that still looks like a called-out mistake is listed, never cut here: `keep` is where it is decided.
    found = retakes.gather(spans, ready.policy.may_publish, ready.loudness.quiet_between)
    out["still_in"] = [{"from": c["from"], "words": c["words"], "why": c["why"]} for c in found["cuts"] + found["look"]]
    kept = " ".join(w["word"] for a, b in out["pieces"] for w in _inside(words, a, b))
    verdict = gate.check(kept, gate.GateRules.for_brand(ready.brand))
    out["gate"] = verdict.status
    if verdict.status == gate.DROP:
        out["problems"].append("The wide video: it says something %s never publishes (%s). Cut that part."
                               % (ready.brand.name, "; ".join(verdict.reasons)))
    elif verdict.status == gate.HOLD:
        out["notes"].append("The wide video is on HOLD: it needs %s's disclaimer and a sign-off before it goes out (%s). "
                            "Nothing is drawn on it here." % (ready.brand.name, "; ".join(verdict.reasons)))
    return _finish(ready, plan, out, wide["layouts"], finder)


def base_report(brand, recording):
    """The plain fine cuts the shorts are made from, whichever of the two reports holds them now."""
    here = output_dir(brand, recording, "fine")
    for name in (FINE_REPORT, PLAIN_REPORT):
        path = os.path.join(here, name)
        if os.path.isfile(path):
            report = read_json(path, "The fine-cut report")
            if report.get("made_with") != MADE_WITH:
                return report
    raise VideoError("The shorts start from fine cuts, and '%s' has none yet. Write the cut list, then run the rough cut "
                     "and the fine cut." % recording)


def whole_thought(clip, pieces, transcript, start_agreed=False):
    """What is wrong with this clip as a complete thought, in words, or []. It can only see sentences: whether the
    idea makes sense by itself is for a person, so a person may agree to a start part-way through a sentence."""
    words, heard, elapsed = transcript.words, [], 0.0
    for a, b in pieces:
        for i, w in enumerate(words):
            if a <= (w["start"] + w["end"]) / 2.0 < b:
                heard.append((elapsed + w["start"] - a, i))
        elapsed += b - a
    body = 0.0
    for seg in clip.get("segments") or []:
        if seg.get("role") == "body":
            break
        body += float(seg.get("duration") or 0.0)
    after = [i for t, i in heard if t >= body - 0.05]
    if not after:
        return ["nothing is said in it"]

    def breaks(i, j):
        """Does a sentence end between these neighbouring words?"""
        if i < 0 or j >= len(words):
            return True
        return (words[i]["word"].rstrip("\"')\u201d\u2019")[-1:] in tuple(".?!") or words[j]["start"] - words[i]["end"] > TURN_GAP
                or words[i]["speaker"] != words[j]["speaker"])
    out = []
    if not start_agreed and not breaks(after[0] - 1, after[0]):
        out.append("it begins in the middle of a sentence (\"%s\"). Start it earlier. If the person has heard this opening "
                   "and wants it, write what they said as \"start_agreed\" on this short in the edit plan"
                   % _text([words[i] for i in after[:6]]))
    if not breaks(after[-1], after[-1] + 1):
        out.append("it stops in the middle of a sentence (\"%s\")" % _text([words[i] for i in after[-6:]]))
    if elapsed < SHORTEST_SHORT:
        out.append("it is only %.1f seconds long, too short to hold a complete thought" % elapsed)
    return out


def plan_short(ready, plan, base, short, finder):
    clip = next((c for c in base.get("clips", []) if str(c.get("id", "")).upper() == short["clip"]), None)
    if not clip or clip.get("status") != "ok":
        raise VideoError("There is no finished fine cut called %s. The fine cuts are: %s."
                         % (short["clip"], ", ".join(c["id"] for c in base.get("clips", []) if c.get("status") == "ok") or "none"))
    offset = float(base.get("offset") or 0.0)
    pieces = [(float(a), float(b)) for a, b in clip["pieces"]]
    if abs(offset) > 0.001:
        raise VideoError("The fine cuts were made with an offset of %+.3f seconds. Cut them from the face video itself." % offset)
    out = {"name": "Short " + clip["id"], "shape": "tall", "title": clip.get("title", ""), "clip": clip, "pieces": pieces,
           "problems": [], "notes": [], "gate": clip.get("gate", "")}
    out["problems"] += ["%s: %s." % (out["name"], why)
                        for why in whole_thought(clip, pieces, ready.transcript, short["start_agreed"])]
    layouts = list(short["layouts"])
    if layouts and abs(layouts[0][0] - pieces[0][0]) <= NEAR_A_SENTENCE:      # the clip's own first word, wherever that is
        layouts[0] = (0.0, layouts[0][1])
    return _finish(ready, plan, out, layouts, finder)


def prepare(brand, recording, only=None, finder=None):
    """(ready, plan, videos): every video the plan asks for, worked out and checked. Makes nothing."""
    ready = Ready(brand, recording)
    plan = load_plan(ready.brand, recording)
    finder = finder or variants.find_face
    wanted = {o.upper() for o in only} if only else None
    known = {s["clip"] for s in plan["shorts"]} | ({"WIDE"} if plan["wide"] else set())
    if wanted and wanted - known:
        raise VideoError("The edit plan has nothing called %s. It has: %s." % (", ".join(sorted(wanted - known)),
                                                                               ", ".join(sorted(known))))
    videos = []
    if plan["wide"] and (not wanted or "WIDE" in wanted):
        videos.append(plan_wide(ready, plan, finder))
    shorts = [s for s in plan["shorts"] if not wanted or s["clip"] in wanted]
    if shorts:
        base = base_report(ready.brand, recording)
        source = resolve(ready.brand, recording, base.get("source"))
        if not source or not same_file(source, ready.face):
            raise VideoError("The fine cuts were made from '%s', not from this take's face video. Name '%s' under 'Cut "
                             "from' in the cut list and cut again." % (base.get("source"), os.path.basename(ready.face)))
        videos += [plan_short(ready, plan, base, s, finder) for s in shorts]
    return ready, plan, videos


# ----------------------------------------------------------------------------- rendering
def picture_graph(ready, show, shape, area, face):
    """(filter description, does it need the screen). Input 0 is the face video, input 1 the shared screen."""
    W, H = SIZE[shape]
    at = places(show, shape, screen_aspect(ready, area))
    # Held on its last frame if a file ends a moment early, so a shot always gets all of its frames.
    steady = "fps=%s:start_time=0,tpad=stop_mode=clone:stop_duration=1" % ready.fps_text
    parts = []
    if "screen" in at:
        x, y, w, h = at["screen"]
        sw, sh = ready.screen_shape["width"], ready.screen_shape["height"]
        crop = "crop=%d:%d:%d:%d" % (int(area[2] * sw) // 2 * 2, int(area[3] * sh) // 2 * 2, int(area[0] * sw), int(area[1] * sh))
        parts.append("[1:v]%s,%s,scale=%d:%d:flags=lanczos,setsar=1,pad=%d:%d:%d:%d:color=%s[screen]"
                     % (steady, crop, w, h, W, H, x, y, BACKDROP))
    if "face" in at:
        x, y, w, h = at["face"]
        cx, cy, cw, ch = face_window(ready.shape, at["face"], face)
        parts.append("[0:v]%s,crop=%d:%d:%d:%d,scale=%d:%d:flags=lanczos,setsar=1[face]" % (steady, cw, ch, cx, cy, w, h))
    if len(at) == 2:
        parts.append("[screen][face]overlay=%d:%d,format=yuv420p[v]" % at["face"][:2])
    else:
        parts.append("[%s]format=yuv420p[v]" % next(iter(at)))
    return ";".join(parts), "screen" in at


def _shot_file(ready, video, shot, encoder, parts_dir):
    graph, needs_screen = picture_graph(ready, shot["show"], video["shape"], video["area"], video["face"])
    recipe = json.dumps([graph, encoder, ready.screen_late, [t["fingerprint"] for t in ready.take["tracks"]]])
    path = os.path.join(parts_dir, "%s-%08d-%06d-%s.mp4" % (shot["show"], shot["first"], shot["frames"],
                                                           hashlib.sha1(recipe.encode("utf-8")).hexdigest()[:10]))
    if usable_part(path, shot["frames"] / ready.fps, 0.5 / ready.fps):
        return path
    ff, _fp = programs()
    start = shot["first"] / ready.fps
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error", "-ss", "%.4f" % start, "-i", ready.face]
    if needs_screen:
        cmd += ["-ss", "%.4f" % max(0.0, start - ready.screen_late), "-i", ready.screen]
    working = path[:-4] + ".working.mp4"
    cmd += ["-filter_complex", graph, "-map", "[v]", "-an", "-frames:v", str(shot["frames"])]
    cmd += multicam.encoder_args(encoder, SIZE[video["shape"]], ready.fps) + ["-video_track_timescale", "90000", working]
    try:
        run(cmd, "make the shot at %s" % fmt_ts(start))
        replace_patiently(working, path)
    finally:
        if os.path.exists(working):
            os.remove(working)
    return path


def _sound_file(ready, shots, whole, out_path):
    """The kept sound, copied out of the decoded recording sample by sample over the shots' own frames."""
    import numpy as np
    sample = lambda frame: int(round(frame / ready.fps * RATE))                                   # noqa: E731
    fade = int(FADE * RATE)
    with wave.open(whole, "rb") as src, wave.open(out_path, "wb") as dst:
        dst.setparams(src.getparams())
        length, channels = src.getnframes(), src.getnchannels()
        joined = []
        for s in shots:                                                  # a layout change is not a join in the sound
            if joined and joined[-1][0] + joined[-1][1] == s["first"]:
                joined[-1][1] += s["frames"]
            else:
                joined.append([s["first"], s["frames"], s["at"]])
        for first, frames, at in joined:
            want = sample(at + frames) - sample(at)
            src.setpos(min(sample(first), length))
            data = np.frombuffer(src.readframes(want), dtype="<i2").reshape(-1, channels).astype("float32")
            data = np.concatenate([data, np.zeros((want - len(data), channels), "float32")])
            ramp = np.linspace(0.0, 1.0, min(fade, want // 2), dtype="float32")[:, None]
            if len(ramp):
                data[:len(ramp)] *= ramp
                data[-len(ramp):] *= ramp[::-1]
            dst.writeframes(data.astype("<i2").tobytes())


def decode_sound(ready, scratch):
    ff, _fp = programs()
    path = os.path.join(scratch, "whole.wav")
    # Silence is put in front when the sound starts later than the picture, so both begin at zero.
    run([ff, "-y", "-hide_banner", "-loglevel", "error", "-i", ready.face, "-vn", "-ac", "2", "-af",
         "aresample=%d:async=1:first_pts=0" % RATE, "-c:a", "pcm_s16le", path], "read the recording's sound")
    return path


def measure(path):
    """(picture frames, picture seconds, sound seconds) of a finished file."""
    _ff, fp = programs()
    r = run([fp, "-v", "error", "-show_entries", "stream=codec_type,duration,nb_frames", "-of", "json", path],
            "measure '%s'" % os.path.basename(path))
    got = {s.get("codec_type"): s for s in json.loads(r.stdout).get("streams", [])}
    try:
        return int(got["video"]["nb_frames"]), float(got["video"]["duration"]), float(got["audio"]["duration"])
    except (KeyError, ValueError):
        raise VideoError("'%s' could not be measured, so it was not kept." % os.path.basename(path))


def render_video(ready, video, whole, out_path, encoder, level=False, say=None):
    """Make one finished video. It only gets its name when its picture and its sound are the planned length."""
    say = say or (lambda _t: None)
    parts_dir = folder(ready.brand, ready.recording, "parts")
    os.makedirs(parts_dir, exist_ok=True)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    ff, _fp = programs()
    which = lambda s: (s["show"], s["first"], s["frames"])                                        # noqa: E731
    shots, made, said = {which(s): s for s in video["shots"]}, {}, 0                                # the same stretch is saved once
    for path in one_by_one(lambda s: _shot_file(ready, video, s, encoder, parts_dir), shots.values(), SAVING_AT_ONCE):
        made[list(shots)[len(made)]] = path
        tenth = 10 * len(made) // len(shots)
        if len(shots) >= 20 and said < tenth < 10:
            said = tenth
            say("  %d%% of the shots made" % (tenth * 10))
    parts = [made[which(s)] for s in video["shots"]]
    with tempfile.TemporaryDirectory(prefix=".join-", dir=parts_dir) as scratch:
        silent, sound = os.path.join(scratch, "picture.mp4"), os.path.join(scratch, "sound.wav")
        working = os.path.join(scratch, "finished.mp4")
        join_parts(parts, silent, "join %s" % video["name"].lower())
        _sound_file(ready, video["shots"], whole, sound)
        louder = []
        if level:
            job = {"recipe": variants.RECIPES[0], "head": 0.0, "tail": 0.0, "kept": video["seconds"],
                   "length_out": video["seconds"]}
            gain, ceiling = variants.level_sound(ff, sound, job, scratch)
            if gain is not None:
                louder = ["-af", variants._levelled(gain, ceiling)]
        run([ff, "-y", "-hide_banner", "-loglevel", "error", "-i", silent, "-i", sound] + louder
            + ["-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", variants.SOUND_BITRATE, "-ar", str(RATE),
               "-movflags", "+faststart", working], "put the sound on %s" % video["name"].lower())
        frames, picture, heard = measure(working)
        if frames != video["frames"] or abs(picture - heard) > 0.05:
            raise VideoError("%s came out with %.2f seconds of picture and %.2f of sound, and the plan was %.2f. It was not "
                             "kept. Delete the 'parts' folder inside the riverside folder and render again."
                             % (video["name"], picture, heard, video["seconds"]))
        replace_patiently(working, out_path)
    return picture


def contact_sheet(ready, video, path):
    """One small picture from the middle of up to twelve shots, so somebody can look before watching."""
    from PIL import Image
    shots = video["shots"]
    picked = [shots[int((k + 0.5) * len(shots) / min(12, len(shots)))] for k in range(min(12, len(shots)))]
    shape = probe_shape(path)
    size = (480, 270) if video["shape"] == "wide" else (216, 384)
    sheet = Image.new("RGB", (size[0] * 4, size[1] * ((len(picked) + 3) // 4)), "white")
    for i, s in enumerate(picked):
        frame = variants.grab_frame(path, (s["at"] + s["frames"] / 2.0) / ready.fps, shape)
        if frame is not None:
            sheet.paste(frame.resize(size), (size[0] * (i % 4), size[1] * (i // 4)))
    out = folder(ready.brand, ready.recording, "look-%s.jpg" % os.path.splitext(os.path.basename(path))[0])
    sheet.save(out, quality=85)
    return out


def _save_short(ready, video, name, seconds):
    """Put the finished short into the fine-cut report, where every later step looks for clips."""
    here = output_dir(ready.brand, ready.recording, "fine")
    path = os.path.join(here, FINE_REPORT)
    now = read_json(path, "The fine-cut report") if os.path.isfile(path) else {}
    if now and now.get("made_with") != MADE_WITH:
        write_json_atomic(os.path.join(here, PLAIN_REPORT), now)
        now = {}
    base = base_report(ready.brand, ready.recording)
    width, height = SIZE["tall"]
    entry = dict(video["clip"], file=name, status="ok", actual_duration=round(seconds, 2),
                 shots=[dict(s, seconds=round(s["frames"] / ready.fps, 2)) for s in video["shots"]])
    clips = [c for c in now.get("clips", []) if c["id"] != entry["id"]] + [entry]
    variants.keep_sign_offs(ready.brand, ready.recording)        # a yes so far was to the short as it is until now
    # `source` names no single file on purpose: a later single-camera re-cut must not mix its clips in with these.
    write_json_atomic(path, dict(base, made_with=MADE_WITH, source="face and screen (see 'cut_from' in this report)",
                                 cut_from=base.get("source"), clips=sorted(clips, key=lambda c: c["id"]),
                                 shape={"orientation": "vertical", "width": width, "height": height}))


def load_edit_report(brand, recording):
    path = folder(brand, recording, REPORT_FILE)
    return read_json(path, "The record of what was edited") if os.path.isfile(path) else {"videos": {}}


def render(brand, recording, only=None, finder=None, say=None):
    """Make what the plan asks for. Nothing at all is made while the plan has a problem."""
    say = say or (lambda _t: None)
    ready, plan, videos = prepare(brand, recording, only, finder)
    problems = [p for v in videos for p in v["problems"]]
    if problems:
        raise PlanProblems(problems)
    report = dict(load_edit_report(ready.brand, recording), schema=1, kind="riverside edit", brand=ready.brand.id,
                  recording=recording)
    made = []
    with tempfile.TemporaryDirectory(prefix="smf-sound-") as scratch:
        whole = decode_sound(ready, scratch)
        for v in videos:
            say("Making %s (%s)..." % (v["name"].lower(), fmt_ts(v["seconds"], 0)))
            if v["shape"] == "wide":
                key, part = "WIDE", plan["wide"]
                out_path = folder(ready.brand, recording, "%s.mp4" % (slug(v["title"]) or "wide-video"))
                encoder = multicam.pick_encoder("auto")
            else:
                key = v["clip"]["id"].upper()
                part = next(s for s in plan["shorts"] if s["clip"] == key)
                plain = os.path.splitext(v["clip"]["file"])[0]
                out_path = output_dir(ready.brand, recording, "fine", plain + "-face-and-screen.mp4")
                encoder = multicam.SOFTWARE
            seconds = render_video(ready, v, whole, out_path, encoder, level=v["shape"] == "wide", say=say)
            if v["shape"] == "tall":
                _save_short(ready, v, os.path.basename(out_path), seconds)
            sheet = contact_sheet(ready, v, out_path)
            report["videos"][key] = {"file": locate(ready.brand, out_path), "sheet": locate(ready.brand, sheet),
                                     "title": v["title"], "seconds": round(seconds, 2), "gate": v["gate"],
                                     "plan": mark_of(plan, part), "cuts": v.get("cuts", []), "shots": v["shots"],
                                     "pieces": [list(p) for p in v["pieces"]]}
            write_json_atomic(folder(ready.brand, recording, REPORT_FILE), report)       # after each: a stop loses nothing
            made.append((v, report["videos"][key]))
    return ready, made


class PlanProblems(VideoError):
    """The plan has things to fix. Shown one per line by the command."""

    def __init__(self, problems):
        self.findings = problems
        VideoError.__init__(self, "The edit plan has %d thing%s to fix. Nothing was made."
                            % (len(problems), "" if len(problems) == 1 else "s"))


# ----------------------------------------------------------------------------- where a take stands
def standing(brand, recording):
    """(one plain sentence, the next step) for a filed take. Reads files; measures nothing."""
    brand = as_brand(brand)
    record = takes.load(brand, recording)
    try:
        transcript = Transcript.load(brand, recording)
    except VideoError as e:
        if os.path.isfile(os.path.join(takes.recording_dir(brand, recording), "Transcriptions", "transcript.json")):
            return "its transcript cannot be read: %s" % e, "repair the transcript"
        return "filed, not transcribed yet", "transcribe (it shows the cost first)"
    if not transcript.word_level:
        return ("its transcript has sentence times only, and the edit needs the time of every word",
                "transcribe it with ElevenLabs (it shows the cost first). %s" % _price())
    if len([t for t in record["tracks"] if t["role"] == "face"]) > 1:
        return "filed and transcribed, with more than one person on camera", "sync, then multicam"
    if not os.path.isfile(folder(brand, recording, PLAN_FILE)):
        return "transcribed, no edit plan yet", "write the edit plan"
    plan = load_plan(brand, recording)
    done = load_edit_report(brand, recording)["videos"]
    parts = ([("WIDE", plan["wide"])] if plan["wide"] else []) + [(s["clip"], s) for s in plan["shorts"]]
    fine = os.path.join(output_dir(brand, recording, "fine"), FINE_REPORT)
    in_place = {c["id"].upper() for c in read_json(fine, "The fine-cut report").get("clips", [])
                if c.get("shots")} if os.path.isfile(fine) else set()
    todo = []
    for key, part in parts:
        entry = done.get(key)
        if (not entry or entry["plan"] != mark_of(plan, part) or not os.path.isfile(brand.path(*entry["file"].split("/")))
                or (key != "WIDE" and key not in in_place)):
            todo.append(key)
    if todo:
        return "planned; still to make, or changed since: %s" % ", ".join(todo), "riverside plan-check, then riverside render"
    return "%d video(s) made, waiting for somebody to watch them" % len(parts), "watch them, then captions and versions"
