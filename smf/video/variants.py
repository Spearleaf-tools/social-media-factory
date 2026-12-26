"""variants.py - one finished clip in, several versions out that look and sound different.

A brand with more than one account, on more than one app, wants to post the same clip in each
place without every copy being the same file. A version is the same clip, the same words, the
same person, made again with a different frame, pace, colour and sound, and with its on-screen
text, captions and any disclaimer drawn on.

    plan_variants(brand, recording, clip_ids, n)     decide, and write the manifest. Makes no video.
    render_variants(brand, recording, ...)           make the files the manifest describes.

NO MODEL IS IN THE LOOP. Planning is arithmetic on the clip report. Rendering is the bundled
video program plus pictures of text drawn by overlays.py. A hundred versions cost no more to
think about than one, and the same inputs always give the same plan.

RECIPES ARE DATA (`RECIPES` below). A recipe sets these dials, and nothing else changes a clip:

    format    full frame (1080 x 1920) or a square picture in a vertical frame with its caption under it
    speed     a few percent faster at most; speech still sounds natural
    pitch     a percent or two, and eq a decibel or two. Pace alone leaves the voice's tone exactly
              as it was, so these two change the tone. If either can be heard it is set too high
    zoom, grade, vignette       the look
    mirror    OFF unless the brand's settings allow it AND a person has said nothing readable is
              in the picture. Mirrored writing, a logo or a clock reads backwards, and a tool
              cannot be trusted to notice. The text this engine draws is added after the flip
    trim      up to a second off the head or the tail, and only out of silence the clip report
              shows is there. Never a word
    music     a bed quietly under the voice: the brand's own (`video.music_folder`), or, when it
              has none, the starter beds its settings name (`video.starter_music`). Neither is
              there until somebody says so, and then there is no music

`plan_variants` picks n recipes per clip, in an order fixed by a seed, so that every two versions
of a clip differ on at least three dials AS THEY WILL REALLY BE APPLIED: a dial that is switched
off for this brand or this clip (mirror, music, trim) does not count as a difference.

THE MANIFEST IS WRITTEN BEFORE ANYTHING IS RENDERED, from the clip report, and it is the only thing
the renderer reads. Which clip a file came from, its gate, its disclaimer and its sign-off are
recorded at the moment they are known. They are never worked out afterwards from file names.

EVERY VERSION COMES OUT EQUALLY LOUD (`LOUDNESS`). The finished sound, voice and any bed together,
is measured first, then moved up or down by one fixed amount with a peak limiter behind it. One fixed
amount rather than a live leveller, so a quiet pause is never pumped up. A clip measuring below
`SILENT_BELOW` is left as it is: turning silence up only makes hiss.

TEXT GOES ON LAST. Flip, crop, zoom, colour and pace are applied to the picture first and the
text is laid over the result, so no dial can stretch, flip or tint a word.

A CLIP ON HOLD. By default it carries the brand's disclaimer for its whole length; no recipe dial
changes that and the overlays cannot be built without it (overlays.compose). A finished file only
gets its real name after the disclaimer has been found in its pixels. The ONE way to a clean
picture is the brand's own setting `compliance.disclaimer_on_screen: false`: then the disclaimer
moves to the words under the video, which must open with it (describe.py checks that, and
deliver.py will not hand over the video without such words). Until the person named in
the brand's settings has signed the clip off, it can only be made as a PREVIEW: stamped, in its
own folder, under a name that is not the delivery name.

Every file is written under a working name and renamed when it is complete and checked. What was
really applied to each file is written to `variant-log.json`. Making the versions again leaves
finished files alone unless asked to make them again.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time

from smf.video import cutlist, edit_rules, gate, overlays, sounds
from smf.video.common import (SAVING_AT_ONCE, TRANSCRIPT_FILE, Transcript, VideoError, as_brand, fmt_ts, has_audio, locate, one_by_one, outrun, output_dir,
                              probe_duration, probe_fps, probe_shape, programs, read_json, resolve, run,
                              transcriptions_dir, words_in_clip, write_json_atomic)
from smf.brands import replace_patiently

MANIFEST_FILE = "manifest.json"
LOG_FILE = "variant-log.json"
SIGNED_FILE = "sign-offs.json"   # beside the cut list: what each signed-off clip was when it was signed
VERSION_MARK = "__"            # the same mark the posting tools read: <clip>__<version>.mp4
MAX_VERSIONS = 6
MIN_AXES_APART = 3
AXES = ("format", "speed", "pitch", "eq", "zoom", "grade", "vignette", "mirror", "trim", "music")

TRIM_MOST = 1.0                # never more than a second
TRIM_KEEP = {"head": 0.15, "tail": 0.25}     # silence left in place around the first and last word
TRIM_LEAST = 0.12              # less than this is not worth doing
SPEED_RANGE = (1.0, 1.08)
PITCH_RANGE = (0.98, 1.02)
ZOOM_RANGE = (1.0, 1.06)
MUSIC_MOST = 0.18
MUSIC_FADE = 0.5               # seconds the music takes to leave at the end of a full edit
# shortcut: one level for every effect, against a voice of ordinary loudness (playbooks/sound.md); measure the
# voice first and set it from that if effects ever come out loud over a quiet recording.
EFFECT_LEVEL = 0.08
AUDIO_RATE = 48000
LOUDNESS = {"lufs": -14.0, "true_peak": -1.5}     # what every finished version is levelled to
SILENT_BELOW = -50.0           # LUFS. Quieter than this is no speech at all, and is not turned up
PEAK_ROOM = 0.5                # dB the limiter first holds under true_peak, for what packing the sound adds back
PEAK_TRIES = 4                 # how many times the limiter is set lower before a version is given up
LIMITER_WAIT = 0.005           # seconds the limiter looks ahead
SOUND_BITRATE = "192k"         # at 160k the packing itself pushed limited peaks over full, by up to 3 dB
ENCODE = {"preset": "veryfast", "crf": "19"}

EQ = {"none": "", "air": "highshelf=f=7000:g=1.5", "presence": "equalizer=f=3000:t=q:w=1.2:g=1.2",
      "warmth": "lowshelf=f=200:g=1.5"}
GRADE = {"none": "", "warm": "colorbalance=rs=0.04:gs=0.01:bs=-0.04,eq=saturation=1.05",
         "cool": "colorbalance=rs=-0.03:bs=0.04,eq=saturation=1.03"}
VIGNETTE = "vignette=angle=PI/5"

# A clip report's `made_with` when each short is already laid out for the whole upright frame, a shared screen and
# a face in one picture. Any crop cuts one of them, and a flipped screen reads backwards.
FACE_AND_SCREEN = "face and screen"

RECIPES = [
    {"id": "clean", "format": "fullbleed", "speed": 1.00, "pitch": 1.000, "eq": "none", "zoom": 1.00,
     "grade": "none", "vignette": False, "mirror": False, "trim": "none", "music": 0.0},
    {"id": "framed", "format": "square", "speed": 1.03, "pitch": 0.988, "eq": "presence", "zoom": 1.00,
     "grade": "none", "vignette": False, "mirror": False, "trim": "none", "music": 0.12},
    {"id": "warm", "format": "fullbleed", "speed": 1.05, "pitch": 1.012, "eq": "warmth", "zoom": 1.03,
     "grade": "warm", "vignette": True, "mirror": False, "trim": "tail", "music": 0.0},
    {"id": "cool", "format": "fullbleed", "speed": 1.03, "pitch": 1.020, "eq": "air", "zoom": 1.05,
     "grade": "cool", "vignette": False, "mirror": True, "trim": "head", "music": 0.14},
    {"id": "brisk", "format": "square", "speed": 1.07, "pitch": 1.012, "eq": "air", "zoom": 1.03,
     "grade": "warm", "vignette": False, "mirror": False, "trim": "tail", "music": 0.0},
    {"id": "close", "format": "fullbleed", "speed": 1.07, "pitch": 0.988, "eq": "none", "zoom": 1.05,
     "grade": "none", "vignette": True, "mirror": False, "trim": "head", "music": 0.12},
    {"id": "soft", "format": "square", "speed": 1.05, "pitch": 1.020, "eq": "warmth", "zoom": 1.00,
     "grade": "cool", "vignette": True, "mirror": True, "trim": "none", "music": 0.16},
    {"id": "steady", "format": "square", "speed": 1.00, "pitch": 1.012, "eq": "presence", "zoom": 1.05,
     "grade": "warm", "vignette": True, "mirror": False, "trim": "head", "music": 0.0},
]

# The face finder uses the detector built into the video tier's imaging library. That detector
# needs a small model file, which is not part of this copy of the Factory. When it is absent the
# picture is cropped around its centre and the report says so in plain words.
FACE_MODEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "face_detection_yunet_2023mar.onnx")
FACE_SAMPLES = 9
HEAD_AT = 0.40                 # where the head should sit in a square picture, from the top
NO_FINDER = ("This copy of the Factory cannot look for faces, so the picture was cropped around its centre. "
             "Watch the framing. If the person is off to one side, say where they are and plan again.")
NO_FACE = "No face was found, so the picture was cropped around its centre. Watch the framing."


# ----------------------------------------------------------------------------- where things live
def variants_dir(brand, recording, *parts):
    return output_dir(brand, recording, "variants", *parts)


def manifest_path(brand, recording):
    return variants_dir(brand, recording, MANIFEST_FILE)


def log_path(brand, recording):
    return variants_dir(brand, recording, LOG_FILE)


def load_manifest(brand, recording):
    path = manifest_path(brand, recording)
    if not os.path.isfile(path):
        raise VideoError("No versions have been planned for '%s' yet. Plan them first." % recording)
    data = read_json(path, "The versions plan for '%s'" % recording)
    if data.get("brand") != brand.id:
        raise VideoError("The versions plan in this folder belongs to '%s', not to %s. Nothing was done."
                         % (data.get("brand"), brand.name))
    return data


def load_log(brand, recording):
    path = log_path(brand, recording)
    if not os.path.isfile(path):
        return []
    data = read_json(path, "The record of what was made for '%s'" % recording)
    return data.get("files", []) if isinstance(data, dict) else []


def _save_log(brand, recording, fresh):
    """Fold new entries into the record. Making one clip again must not erase the record of all
    the others, so entries are replaced by (clip, version, preview) and everything else is kept."""
    def key(e):
        return (e.get("clip"), e.get("version"), bool(e.get("preview")))
    touched = {key(e) for e in fresh}
    kept = [e for e in load_log(brand, recording) if key(e) not in touched]
    write_json_atomic(log_path(brand, recording), {"schema": 1, "brand": brand.id, "recording": recording,
                                                   "files": kept + list(fresh)})


def version_file(clip, version, preview=False):
    stem = os.path.splitext(clip["file"])[0]
    return "%s%s%s%s.mp4" % (stem, VERSION_MARK, version, ".preview" if preview else "")


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ----------------------------------------------------------------------------- the clip report
def load_report(brand, recording, which="auto"):
    """(report, folder, kind): the fine cuts when there are any, otherwise the rough cuts. Clips made again from two
    cameras have no fine cut, so then it is the rough cuts that count."""
    for kind in (["fine", "rough"] if which == "auto" else [which]):
        folder = output_dir(brand, recording, kind)
        path = os.path.join(folder, "%s-cut-report.json" % kind)
        if os.path.isfile(path):
            report = read_json(path, "The %s-cut report for '%s'" % (kind, recording))
            if report.get("brand") not in (None, brand.id):
                raise VideoError("The cut report in this folder belongs to '%s', not to %s. Nothing was done."
                                 % (report.get("brand"), brand.name))
            if which == "auto" and kind == "fine" and outrun(brand, recording, report) and _rough_only(brand, recording):
                continue
            return report, folder, kind
    raise VideoError("There are no finished clips for '%s' yet. Make the rough cuts (and fine cuts) first." % recording)


def _rough_only(brand, recording):
    return bool(read_json(output_dir(brand, recording, "rough", "rough-cut-report.json"), "The rough-cut report").get("made_with"))


def _cut_list_now(brand, recording, report):
    path = resolve(brand, recording, report.get("cut_list"))
    try:
        return cutlist.load(path) if path else None
    except VideoError:
        return None


def gate_now(brand, recording, report, clip_id):
    """The strictest gate this clip has TODAY, in the cut report or the cut list, or "" when neither knows it. A clip
    marked DROP after its versions were planned or made must not go out."""
    cut_list = _cut_list_now(brand, recording, report)
    said = [c.gate for c in cut_list.clips() if c.id == clip_id] if cut_list else []
    said += [gate.DROP if c.get("status") == "skipped-drop" else str(c.get("gate") or "").upper()
             for c in report.get("clips", []) if c.get("id") == clip_id]
    return next((g for g in (gate.DROP, gate.HOLD, cutlist.SHIP) if g in said), "")


def _said_in(brand, recording, report, pieces):
    """The words the transcript has TODAY for these stretches, or None when it cannot be read."""
    try:
        words, _kept_out = clip_words({"pieces": pieces}, Transcript.load(brand, recording), float(report.get("offset") or 0.0))
    except VideoError:
        return None
    return " ".join(w["word"] for w in words)


def _saved_after(stamp, *paths):
    """Was one of these files saved after the moment a record was written? No moment, or no file, says nothing."""
    try:
        then = time.mktime(time.strptime(stamp, "%Y-%m-%d %H:%M:%S")) + 1
    except (TypeError, ValueError, OverflowError):
        return False
    return any(os.path.getmtime(p) > then for p in paths if p and os.path.isfile(p))


def _footage_bytes(brand, recording, report, clip):
    """How large the footage was when this clip was cut. A report from before that was kept: how large it is, unless the
    footage was saved after the cut was made; then -1, which no later cut can match."""
    if "source_bytes" in report:
        return report["source_bytes"]
    source, cut = resolve(brand, recording, report.get("source")), output_dir(brand, recording, str(report.get("kind")), clip.get("file") or "")
    if not source or not os.path.isfile(cut):
        return None
    return os.path.getsize(source) if os.path.getmtime(source) <= os.path.getmtime(cut) else -1


def _as_watched(brand, recording, report, clip):
    """What somebody who signs this clip off has watched. None is "not known", and is never held against them."""
    return {"kind": report.get("kind"), "mark": clip.get("mark"), "pieces": clip.get("pieces"),
            "words": _said_in(brand, recording, report, clip.get("pieces")),
            "footage_bytes": _footage_bytes(brand, recording, report, clip),
            **{k: " ".join(str(clip.get(k) or "").split()) for k in ("on_screen_text", "lower_third", "disclaimer")}}


def _only_tightened(then, now, clip, passage):
    """Is this fine cut the rough cut they watched, with nothing but pauses and fillers out? It has to be made from that
    very cut, lie inside it, and hold its words in their order; and `passage`, what the transcript says today for the
    stretch they watched, has to be what it said then, or a caption was corrected since."""
    if clip.get("retakes") or then.get("mark") != clip.get("rough_mark") or None in (then.get("words"), now.get("words")):
        return False
    inside = all(any(a - 1.0 <= x and y <= b + 1.0 for a, b in then.get("pieces") or []) for x, y in now.get("pieces") or [])
    watched = iter(then["words"].split())
    return passage == then["words"] and inside and all(word in watched for word in now["words"].split())


def _still_as_watched(then, now, clip, passage=None):
    if [k for k in ("footage_bytes", "on_screen_text", "lower_third", "disclaimer")
            if None not in (then.get(k), now.get(k)) and then[k] != now[k]]:
        return False
    if (then.get("kind"), now.get("kind")) == ("rough", "fine"):
        return _only_tightened(then, now, clip, passage)
    if None not in (then.get("words"), now.get("words")) and then["words"] != now["words"]:
        return False
    a, b = then.get("pieces") or [], now.get("pieces") or []
    return len(a) == len(b) and all(abs(x - y) <= 0.05 for p, q in zip(a, b) for x, y in zip(p, q))


def _newest_cut(brand, recording, clip_id):
    """(report, clip) of the cut that is there to watch now: the fine cut, or the rough cut made again after it."""
    for kind in ("fine", "rough"):
        try:
            report, _folder, _kind = load_report(brand, recording, kind)
        except VideoError:
            continue
        clip = next((c for c in report.get("clips", []) if c.get("id") == clip_id and c.get("status") == "ok"), None)
        if clip and not (kind == "fine" and clip_id in outrun(brand, recording, report)):
            return report, clip
    return None, None


def _what_was_watched(brand, recording, written, cid):
    """The clip a sign-off that was never seen before is a yes to, or None when nothing tells."""
    plan = load_manifest(brand, recording) if os.path.isfile(manifest_path(brand, recording)) else {"clips": []}
    planned = next((c for c in plan["clips"] if c["id"] == cid), None)
    log = [e for e in load_log(brand, recording) if e.get("clip") == cid and e.get("status") == "ok"]

    def of_the_plan(when):
        kind, clip = str(plan.get("made_from")), planned["report_entry"]
        report = load_report(brand, recording, kind)[0]
        seen = _as_watched(brand, recording, dict(report, offset=plan.get("offset")), clip)
        words, cut = os.path.join(transcriptions_dir(brand, recording), TRANSCRIPT_FILE), output_dir(brand, recording, kind, clip["file"])
        # Saved again since, and nothing kept what was in it then: that cannot be shown to be what they said yes to.
        return dict(seen, words="(saved again since)") if _saved_after(when, words, cut) else seen
    prints = {v["fingerprint"] for v in planned["versions"]} if planned else set()
    # An earlier version of these tools used it without keeping what it was for: it was for the plan it was used with.
    used = [e.get("made_at") for e in log if not e.get("preview") and e.get("signed_off") == written and e.get("fingerprint") in prints]
    if planned and (used or planned.get("signed_off") == written):
        return of_the_plan(used[0] if used else plan.get("planned_at"))
    previews = [e for e in log if e.get("preview")]                 # made for this person to watch, so that is what they watched
    if previews:
        last = max(previews, key=lambda e: str(e.get("made_at") or ""))
        if last.get("shown"):
            return last["shown"]
        if last.get("fingerprint") in prints:
            return of_the_plan(last.get("made_at"))
    report, clip = _newest_cut(brand, recording, cid)
    return _as_watched(brand, recording, report, clip) if clip else None


def current_sign_off(brand, recording, report, clip, keep=False):
    """Who signed this clip off, read NOW, or "". A sign-off is normally written into the cut list once somebody has
    watched the clip, so the cut list is what counts; the report is for a cut list that is gone.

    It is a yes to what they watched: the last preview, or else the cut that is there now. Whoever makes something of it
    keeps what that was (`keep`); reading alone writes nothing. Once the cut, the words, the text on it or the footage is
    not what they watched, the clip waits again until a new sign-off is written."""
    written = str(clip.get("signed_off") or "").strip()
    cut_list = _cut_list_now(brand, recording, report)
    body = next((b for b in cut_list.bodies if b.key == str(clip.get("body") or "").upper()), None) if cut_list else None
    if body:
        written = body.signed_off.strip()
    if not written:
        return ""
    cid, path, kept = str(clip.get("id")), output_dir(brand, recording, SIGNED_FILE), {}
    if os.path.isfile(path):
        kept = read_json(path, "The record of what was signed off for '%s'" % recording)
    now, then = _as_watched(brand, recording, report, clip), kept.get(cid) or {}
    if then.get("sign_off") != written:
        then = {"sign_off": written, "clip": _what_was_watched(brand, recording, written, cid) or now}
        if keep:
            write_json_atomic(path, dict(kept, **{cid: then}))
    passage = _said_in(brand, recording, report, then["clip"].get("pieces"))
    return written if _still_as_watched(then["clip"], now, clip, passage) else ""


def keep_sign_offs(brand, recording):
    """Called before the clips are cut again. A sign-off written so far is a yes to the clip as it is until now, and a new
    cut must not be taken for the one they watched."""
    try:
        report, _folder, _kind = load_report(brand, recording)
    except VideoError:
        return                                                      # nothing was cut yet
    for clip in report.get("clips", []):
        if clip.get("status") == "ok":
            current_sign_off(brand, recording, report, clip, keep=True)


def speaker_policy(brand, transcript, report):
    return gate.SpeakerPolicy.for_transcript(brand, transcript, report.get("speaker_check") == gate.ATTESTED)


def clip_words(clip, transcript, offset, policy=None):
    """The clip's words, timed from the clip's start, each marked with the piece it sits in.

    The arithmetic is common.words_in_clip, one piece at a time so the piece is known. `pieces`
    are what was REALLY cut (the fine cut's removals are already out of them). A word from a voice
    that may not appear is left out and counted: it should not be there at all, and the check
    before delivery looks for it, but it must never be printed as a caption meanwhile."""
    out, kept_out, elapsed = [], 0, 0.0
    for index, (start, end) in enumerate(clip.get("pieces") or []):
        for w in words_in_clip([[start, end]], transcript.words, offset):
            if policy is not None and policy.labelled and not policy.may_publish(w.get("speaker")):
                kept_out += 1
                continue
            out.append(dict(w, start=round(w["start"] + elapsed, 3), end=round(w["end"] + elapsed, 3), piece=index))
        elapsed += end - start
    return out, kept_out


def piece_joins(clip):
    joins, elapsed = [], 0.0
    for start, end in (clip.get("pieces") or [])[:-1]:
        elapsed += end - start
        joins.append(round(elapsed, 3))
    return joins


def disclaimer_place(clip):
    """Where a planned clip's disclaimer goes: gate.ON_SCREEN, gate.IN_WORDS, or "" when it needs
    none. A plan made before the setting existed has no answer written, and that means on screen."""
    if not clip.get("needs_disclaimer"):
        return ""
    return gate.IN_WORDS if clip.get("disclaimer_where") == gate.IN_WORDS else gate.ON_SCREEN


def place_for_brand(brand):
    """Where the brand's settings put a HOLD clip's disclaimer TODAY. The check and delivery compare
    a plan with this, so a setting changed after planning cannot slip a file through."""
    return gate.ON_SCREEN if gate.GateRules.for_brand(brand).disclaimer_on_screen else gate.IN_WORDS


def once(make):
    """A value worked out the first time it is asked for, and kept."""
    kept = []

    def get():
        if not kept:
            kept.append(make())
        return kept[0]
    return get


def _graphics():
    """The part that puts designed graphics on a clip. It reads this file, so it is loaded when asked for."""
    from smf.video import motion_clip
    return motion_clip


def planned_length(clip):
    return round(sum(end - start for start, end in clip.get("pieces") or []), 3)


# ----------------------------------------------------------------------------- the brand's own settings
def mirror_allowed(brand):
    return (brand.data.get("video") or {}).get("allow_mirror") is True


def music_beds(brand):
    """(files, note): the brand's own music, or the starter beds its settings ask for (sounds.py has the rule)."""
    return sounds.clip_beds(brand)


# ----------------------------------------------------------------------------- recipes
def check_recipe(recipe):
    """A recipe somebody edited must still be inside the ranges that keep a clip sounding natural."""
    rid = recipe.get("id", "?")
    if recipe.get("format") not in overlays.FORMATS:
        raise VideoError("The recipe '%s' has a format that does not exist: %s." % (rid, recipe.get("format")))
    for name, (low, high) in (("speed", SPEED_RANGE), ("pitch", PITCH_RANGE), ("zoom", ZOOM_RANGE)):
        if not low <= float(recipe.get(name, 1.0)) <= high:
            raise VideoError("The recipe '%s' sets %s to %s. It has to stay between %s and %s, or people hear and "
                             "see the difference." % (rid, name, recipe.get(name), low, high))
    if recipe.get("eq", "none") not in EQ or recipe.get("grade", "none") not in GRADE:
        raise VideoError("The recipe '%s' names a sound or colour setting that does not exist." % rid)
    if recipe.get("trim", "none") not in ("none", "head", "tail"):
        raise VideoError("The recipe '%s' can trim the 'head', the 'tail' or 'none'." % rid)
    if not 0.0 <= float(recipe.get("music", 0.0)) <= MUSIC_MOST:
        raise VideoError("The recipe '%s' sets music louder than %s, which would fight the voice." % (rid, MUSIC_MOST))
    return recipe


def slack_of(words, length):
    """Seconds of silence before the first word and after the last, as the clip report shows them."""
    if not words:
        return {"head": 0.0, "tail": 0.0}
    return {"head": round(max(0.0, words[0]["start"]), 3), "tail": round(max(0.0, length - words[-1]["end"]), 3)}


def effective(recipe, mirror_ok=False, beds=(), slack=None):
    """The recipe as it will REALLY be applied to one clip. A dial that cannot apply is switched
    off here, in the open, so the plan, the distance between versions and the log all agree."""
    r = dict(check_recipe(recipe))
    r["mirror"] = bool(r.get("mirror")) and bool(mirror_ok)
    where = r.get("trim", "none")
    seconds = 0.0
    if where != "none":
        seconds = min(TRIM_MOST, (slack or {}).get(where, 0.0) - TRIM_KEEP[where])
        if seconds < TRIM_LEAST:
            where, seconds = "none", 0.0
    r["trim"], r["trim_seconds"] = where, round(max(0.0, seconds), 3)
    r["music"] = float(r.get("music", 0.0)) if beds else 0.0
    return r


def axes_apart(a, b):
    return [axis for axis in AXES if (bool(a[axis]) if axis == "music" else a[axis]) !=
            (bool(b[axis]) if axis == "music" else b[axis])]


def full_edit_library(E):
    """The recipes for a clip that has a full edit: music under every version, the voice left alone when the brand says
    so, and the plain one first, because the edit already is the look."""
    voice = {"pitch": 1.0, "eq": "none"} if E["voice"] == "as recorded" else {}
    return [dict(r, format="fullbleed", music=E["music"], **voice) for r in RECIPES]


def choose_recipes(n, seed_text, mirror_ok=False, beds=(), slack=None, library=None, first=""):
    """n recipes in an order fixed by `seed_text`, every two of them at least MIN_AXES_APART dials
    apart as they will really be applied. The same seed always gives the same answer."""
    library = list(library or RECIPES)
    if not 1 <= n <= MAX_VERSIONS:
        raise VideoError("Ask for between 1 and %d versions of a clip." % MAX_VERSIONS)

    def order(recipe):
        return recipe["id"] != first, hashlib.sha256(("%s|%s" % (seed_text, recipe["id"])).encode("utf-8")).hexdigest()
    chosen = []
    for recipe in sorted(library, key=order):
        candidate = effective(recipe, mirror_ok, beds, slack)
        if all(len(axes_apart(candidate, other)) >= MIN_AXES_APART for other in chosen):
            chosen.append(candidate)
        if len(chosen) == n:
            return chosen
    raise VideoError("Only %d version%s of this clip can be made that differ enough from each other. Ask for %d or fewer."
                     % (len(chosen), "" if len(chosen) == 1 else "s", len(chosen)))


# ----------------------------------------------------------------------------- where the person is
def find_face(path, shape, duration, samples=FACE_SAMPLES, window=None):
    """{"found", "x", "y", "h", "seen_in", "looked_at", "by", "note"}: the middle of the largest face, as
    shares of the picture as it is SHOWN, taken as the median over frames spread through the clip.
    One frame can catch a turned head or a hand across the face; the median of several does not
    care. A face seen in fewer than half the frames counts as not found.

    `window` (from, to) looks at that stretch only, and adds "box": the smallest (left, top, right,
    bottom), in shares, that holds EVERY face seen in it, for keeping something off all of them."""
    nothing = {"found": False, "x": 0.5, "y": 0.5, "h": 0.0, "seen_in": 0, "looked_at": 0, "by": "", "note": NO_FINDER}
    if not os.path.isfile(FACE_MODEL) or duration <= 0.5:
        return nothing                                              # and the imaging library is never even loaded
    os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")              # its start-up chatter is not for the person
    try:
        import cv2
        import numpy as np
    except ImportError:
        return nothing
    if not hasattr(cv2, "FaceDetectorYN"):
        return nothing
    try:
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
    except Exception:
        pass
    ff, _fp = programs()
    begin, span = (window[0], window[1] - window[0]) if window else (duration * 0.06, duration * 0.88)
    width = 640
    height = int(round(width * shape["height"] / float(shape["width"]) / 2.0)) * 2
    r = run([ff, "-v", "error", "-ss", "%.3f" % begin, "-i", path, "-t", "%.3f" % span,
             "-vf", "fps=%.5f,scale=%d:%d" % (samples / span, width, height),
             "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], "look for a face in '%s'" % os.path.basename(path), binary=True)
    size = width * height * 3
    frames = [np.frombuffer(r.stdout[i:i + size], dtype="uint8").reshape(height, width, 3)
              for i in range(0, len(r.stdout) - size + 1, size)]
    if not frames:
        return dict(nothing, note=NO_FACE)
    xs, ys, hs, boxes = [], [], [], []
    try:
        detector = cv2.FaceDetectorYN.create(FACE_MODEL, "", (width, height), 0.6, 0.3, 5000)
        for frame in frames:
            _n, faces = detector.detect(frame)
            if faces is None or not len(faces):
                continue
            fx, fy, fw, fh = [float(v) for v in max(faces, key=lambda f: f[2] * f[3])[:4]]     # the largest face
            xs.append((fx + fw / 2.0) / width)
            ys.append((fy + fh / 2.0) / height)
            hs.append(fh / height)
            boxes += [(f[0] / width, f[1] / height, (f[0] + f[2]) / width, (f[1] + f[3]) / height) for f in faces]
    except Exception:                                               # a damaged model file must not stop a plan
        return dict(nothing, looked_at=len(frames))
    found = len(xs) * 2 >= len(frames)
    if not found:
        return dict(nothing, seen_in=len(xs), looked_at=len(frames), note=NO_FACE)
    mid = lambda v: float(sorted(v)[len(v) // 2])                   # noqa: E731
    out = {"found": True, "x": round(mid(xs), 4), "y": round(mid(ys), 4), "h": round(mid(hs), 4),
           "seen_in": len(xs), "looked_at": len(frames), "by": "the face finder", "note": ""}
    if window:
        out["box"] = [round(float(best(side)), 4) for best, side in zip((min, min, max, max), zip(*boxes))]
    return out


def crop_for(shape, fmt, framing, zoom=1.0):
    """Which part of the source picture a version uses: {"x", "y", "w", "h", "face", "around"}.

    A full-frame version needs a 9:16 upright slice and a square version needs a square one. From a
    horizontal video that is a column, and WHICH column is the whole question: the person is often
    not in the middle. So it is centred on the face when one was found, and on the middle of the
    picture when not. `face` is where the face lands inside the slice (centre and height, as shares
    of the slice's height), for keeping the opening card off it."""
    W, H = int(shape["width"]), int(shape["height"])
    aspect = 9.0 / 16.0 if fmt == "fullbleed" else 1.0
    w = min(W, H * aspect)
    h = w / aspect
    w, h = w / max(1.0, zoom), h / max(1.0, zoom)
    known = bool(framing and framing.get("found"))
    cx = framing["x"] * W if known else W / 2.0
    if known and framing.get("h"):
        top = framing["y"] * H - HEAD_AT * h
    elif fmt == "square" and H > W:
        top = 0.30 * (H - h)                                        # people sit above the middle of an upright frame
    else:
        top = (H - h) / 2.0
    x = min(max(0.0, cx - w / 2.0), W - w)
    y = min(max(0.0, top), H - h)
    w2, h2 = int(w) - int(w) % 2, int(h) - int(h) % 2
    face = None
    if known and framing.get("h"):
        face = (round((framing["y"] * H - y) / h, 4), round(framing["h"] * H / h, 4))
    return {"x": int(x), "y": int(y), "w": w2, "h": h2, "face": face,
            "around": ("the face" if known and framing.get("by") != "a person" else
                       "where a person said they are" if known else "the centre")}


# ----------------------------------------------------------------------------- planning
def _gate_of(clip, rules, brand):
    """(gate, reasons). The report's gate, made stricter when the words that will be drawn on screen
    would themselves be stopped by the brand's rules. Never looser."""
    declared = str(clip.get("gate") or "").upper()
    if declared not in cutlist.GATES:
        return gate.DROP, ["its gate cannot be read from the clip report"]
    status, reasons = declared, []
    for label, text in (("on-screen text", clip.get("on_screen_text")), ("lower-third line", clip.get("lower_third"))):
        verdict = gate.check(text or "", rules)
        if verdict.status == gate.DROP:
            return gate.DROP, ["its %s carries a claim %s never publishes (%s)"
                               % (label, brand.name, "; ".join(verdict.reasons))]
        if verdict.status == gate.HOLD and status == cutlist.SHIP:
            status = gate.HOLD
            reasons.append("its %s needs the disclaimer and a sign-off (%s)" % (label, "; ".join(verdict.reasons)))
    return status, reasons


def plan_variants(brand, recording, clip_ids=None, n=3, seed="", no_text_in_footage=False, centre_on=None,
                  which="auto", face_finder=None, say=None, plain=False):
    """Decide the versions of each clip and write the manifest. Nothing is rendered.

    no_text_in_footage   a person's statement about THIS recording: nothing readable is in the
                         picture (no sign, label, logo, screen or clock). Mirroring needs this AND
                         the brand's `video.allow_mirror`. It is never worked out by the tool.
    centre_on            {clip id: 0..1}: where the person is, left to right, when a person says so.
    face_finder          replaces the built-in finder: f(path, shape, duration) -> framing dict.
                         Pass False to skip looking.
    plain                leave a clip's designed graphics off. Only ever a person's choice; without it
                         a clip whose graphics cannot be used is left out and says why.
    """
    say = say or (lambda _t: None)
    brand = as_brand(brand)
    report, folder, kind = load_report(brand, recording, which)
    rules = gate.GateRules.for_brand(brand)
    transcript = Transcript.load(brand, recording)
    policy = speaker_policy(brand, transcript, report)
    offset = float(report.get("offset") or 0.0)
    shape = report.get("shape") or {}
    if not shape.get("width") or not shape.get("height"):
        raise VideoError("The clip report does not say what size the video is, so versions cannot be planned. "
                         "Make the rough cuts again.")
    beds, music_note = music_beds(brand)
    E = edit_rules.rules(brand)
    laid_out = report.get("made_with") == FACE_AND_SCREEN
    mirror_ok = mirror_allowed(brand) and bool(no_text_in_footage) and not laid_out
    centre_on = {str(k).upper(): float(v) for k, v in (centre_on or {}).items()}
    for cid, where in centre_on.items():
        if not 0.0 <= where <= 1.0:
            raise VideoError("Say where the person in %s is as a number from 0 (far left) to 1 (far right)." % cid)

    wanted = {c.upper() for c in clip_ids} if clip_ids else None
    known = {str(c.get("id", "")).upper() for c in report.get("clips", [])}
    if wanted is not None and wanted - known:
        raise VideoError("There is no clip called %s in the %s cuts. The clips are: %s."
                         % (", ".join(sorted(wanted - known)), kind, ", ".join(sorted(known)) or "none"))

    behind = sorted(outrun(brand, recording, report)) if which == "auto" and kind == "fine" else []
    behind = [c for c in behind if wanted is None or c.upper() in wanted]
    if behind:
        raise VideoError("The rough cut of %s was made again after the fine cut, so the fine cut still shows the old one. Make "
                         "the fine cut again first, or add --which rough to use the new rough cut as it is." % ", ".join(behind))

    look = overlays.look_for(brand)                                 # a brand with no colours stops here, in plain words
    clips, refused = [], []
    for clip in report.get("clips", []):
        cid = str(clip.get("id", ""))
        if wanted is not None and cid.upper() not in wanted:
            continue
        source = os.path.join(folder, clip.get("file") or "")
        if clip.get("status") != "ok" or not clip.get("file") or not os.path.isfile(source):
            refused.append({"id": cid, "why": "it has no finished %s cut to work from" % kind})
            continue
        status, gate_reasons = _gate_of(clip, rules, brand)
        today = gate_now(brand, recording, report, cid)
        if today in (gate.HOLD, gate.DROP) and gate.stricter(status, today) != status:
            status, gate_reasons = today, ["the cut list now marks it %s" % today]
        if status == gate.DROP:
            refused.append({"id": cid, "why": "; ".join(gate_reasons) or "it is marked DROP: this brand never publishes it"})
            continue
        designed, design = _graphics().has_design(brand, recording, cid), None
        if designed and not plain:
            try:
                design = _graphics().read(brand, recording, report, cid)
            except VideoError as e:
                refused.append({"id": cid, "why": _graphics().NOT_READY % str(e).rstrip(".")})
                continue
            # Words on a graphic can need a disclaimer that nothing else in the clip does.
            status, gate_reasons = gate.stricter(status, design["gate"]), design["gate_reasons"]
        if E["style"] == edit_rules.FULL and not designed and not plain:
            refused.append({"id": cid, "why": "it is only trimmed, not edited, and this brand's clips get a full edit. Write it "
                                              "(motion contract gives the page to work from), or plan with --plain if the person "
                                              "wants this one as it is"})
            continue
        disclaimer = (clip.get("disclaimer") or "").strip() or (rules.disclaimer if status == gate.HOLD else "")
        sign_off_by = (clip.get("sign_off_by") or "").strip() or (rules.sign_off_by if status == gate.HOLD else "")
        if status == gate.HOLD and not disclaimer:
            refused.append({"id": cid, "why": "it is on HOLD and %s has no disclaimer written, so it cannot be shown. "
                                              "Add the disclaimer in the brand's settings" % brand.name})
            continue
        where = "" if status != gate.HOLD else (gate.ON_SCREEN if rules.disclaimer_on_screen else gate.IN_WORDS)
        if where == gate.ON_SCREEN:
            try:
                overlays.disclaimer_band(look, disclaimer)          # too long to read on a phone: say so now, not mid-render
            except ImportError:
                pass                                                # nothing to draw with yet; the same check runs at render

        length = planned_length(clip)
        if length <= 0:
            refused.append({"id": cid, "why": "the clip report does not say which stretches it was cut from"})
            continue
        words, kept_out = clip_words(clip, transcript, offset, policy)
        printed, left_out, caption_note = overlays.printable_words(words)
        notes = list(gate_reasons)
        if where == gate.IN_WORDS:
            notes.append("%s's settings keep the disclaimer off the picture, so nothing is drawn over this clip. The "
                         "words under it must START with the disclaimer, word for word, or it is not delivered."
                         % brand.name)
        if not transcript.word_level:
            notes.append("This recording's transcript has sentence times only, so the versions have no captions and "
                         "nothing is trimmed.")
        if kept_out:
            notes.append("%d word(s) inside this clip belong to someone who stays off camera. They are not captioned. "
                         "The check before delivery will look at this clip closely." % kept_out)
        if caption_note:
            notes.append(caption_note)
        text_note = overlays.check_words(clip.get("on_screen_text"))
        if text_note:
            notes.append(text_note)
        if cid.upper() in centre_on:
            framing = {"found": True, "x": centre_on[cid.upper()], "y": 0.0, "h": 0.0, "seen_in": 0, "looked_at": 0,
                       "by": "a person", "note": ""}
        elif face_finder is False:
            framing = {"found": False, "x": 0.5, "y": 0.5, "h": 0.0, "seen_in": 0, "looked_at": 0, "by": "",
                       "note": "Nobody looked for a face, so the picture is cropped around its centre."}
        else:
            framing = (face_finder or find_face)(source, shape, float(clip.get("actual_duration") or length))
        if not framing.get("found") and shape.get("orientation") != "vertical":
            notes.append(framing.get("note") or NO_FACE)

        motion = None
        if design:
            try:
                motion = _graphics().place(brand, design, source, shape, framing,
                                           disclaimer if where == gate.ON_SCREEN else "")
            except VideoError as e:
                refused.append({"id": cid, "why": _graphics().NOT_READY % str(e).rstrip(".")})
                continue
            notes += motion["notes"]
        elif designed:
            notes.append("%s has designed graphics, and they are left off because that was asked for." % cid)

        opens = (motion or {}).get("opens")                         # a graphic with the card's words replaces card and credit
        try:
            overlays.check_letters(look, "" if text_note or opens else str(clip.get("on_screen_text") or ""),
                                   "" if opens else str(clip.get("lower_third") or ""), " ".join(w["word"] for w in printed))
        except ImportError:
            pass                                                    # nothing to draw with yet; the same check runs at render
        except overlays.OverlayError as e:
            refused.append({"id": cid, "why": str(e).rstrip(".")})
            continue

        signed = current_sign_off(brand, recording, report, clip, keep=True)
        # A designed graphic is drawn for the whole frame, so every version of such a clip is full frame.
        # With the format the same for all, the library still keeps every two MIN_AXES_APART dials apart.
        library = None
        if laid_out:
            library = [dict(r, format="fullbleed", zoom=1.0) for r in RECIPES]
        elif motion:
            library = full_edit_library(E) if motion.get("full") else [dict(r, format="fullbleed") for r in RECIPES]
        recipes = choose_recipes(n, "%s|%s|%s|%s" % (brand.id, recording, cid, seed), mirror_ok, beds,
                                 slack_of(words, length), library, "clean" if motion and motion.get("full") else "")
        entry = {"id": cid, "source": {"file": locate(brand, source), "cut": kind,
                                       "duration": float(clip.get("actual_duration") or length), "shape": shape},
                 "report_entry": clip, "gate": status, "needs_disclaimer": status == gate.HOLD,
                 "disclaimer": disclaimer if status == gate.HOLD else "", "disclaimer_where": where,
                 "sign_off_by": sign_off_by, "source_sha256": sha256_of(source),
                 "signed_off": signed, "may_be_delivered": status != gate.HOLD or bool(signed),
                 "on_screen_text": "" if text_note else " ".join(str(clip.get("on_screen_text") or "").split()),
                 "lower_third": " ".join(str(clip.get("lower_third") or "").split()),
                 "framing": framing, "captions": {"words": len(printed), "left_out": left_out},
                 "notes": notes, "versions": []}
        if motion:
            entry["motion"] = motion
        elif designed:
            entry["plain"] = True
        hashed = int(hashlib.sha256(cid.encode("utf-8")).hexdigest(), 16)
        for index, recipe in enumerate(recipes):
            version = "v%d" % (index + 1)
            recipe = dict(recipe, music_bed=(sounds.written(brand, beds[(hashed + index) % len(beds)])
                                             if recipe["music"] and beds else ""))
            body = {"recipe": recipe, "source": entry["source"], "gate": status, "disclaimer": entry["disclaimer"],
                    "on_screen_text": entry["on_screen_text"], "lower_third": entry["lower_third"],
                    "framing": {k: framing.get(k) for k in ("found", "x", "y", "h")}, "pieces": clip.get("pieces")}
            if where == gate.IN_WORDS:
                # Changing the setting changes what the file holds, so it changes the fingerprint and
                # the file is made again. Left out otherwise, so every plan made before stays as it was.
                body["disclaimer_where"] = where
            if motion:
                body["motion"] = motion["seal"]
            sealed = json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")
            entry["versions"].append({
                "version": version, "recipe": recipe, "fingerprint": hashlib.sha256(sealed).hexdigest()[:16],
                "output": locate(brand, variants_dir(brand, recording, version_file(clip, version))),
                "preview_output": locate(brand, variants_dir(brand, recording, "previews",
                                                             version_file(clip, version, True)))})
        clips.append(entry)
        chosen = ", ".join("%s=%s" % (v["version"], v["recipe"]["id"]) for v in entry["versions"])
        say("%s  %s  %s%s" % (cid, status, chosen, "" if entry["may_be_delivered"] else
                              "  (waiting for sign-off by %s)" % (sign_off_by or "a named person")))
    if not clips:
        why = "; ".join("%s: %s" % (r["id"], r["why"]) for r in refused) or "there are no clips in the report"
        _withdraw(brand, recording, {r["id"] for r in refused})
        raise VideoError("No versions could be planned (%s)." % why)

    manifest = {"schema": 1, "kind": "variants", "brand": brand.id, "recording": recording, "made_from": kind,
                "report": locate(brand, os.path.join(folder, "%s-cut-report.json" % kind)),
                "cut_list": report.get("cut_list"), "offset": offset, "speaker_check": report.get("speaker_check"),
                "planned_at": time.strftime("%Y-%m-%d %H:%M:%S"), "seed": seed, "versions_per_clip": n,
                "frame": {"width": overlays.CANVAS_W, "height": overlays.CANVAS_H},
                "clear_area": {"box": list(overlays.design_box()), "as_of": overlays.SAFE_MARGINS_AS_OF},
                "mirror": {"brand_allows": mirror_allowed(brand),
                           "a_person_said_no_text_in_picture": bool(no_text_in_footage), "used": mirror_ok},
                "music": {"beds": [os.path.basename(b) for b in beds], "note": music_note},
                "clips": clips, "refused": refused}
    path = manifest_path(brand, recording)
    saved = manifest
    if clip_ids and os.path.isfile(path):                           # planning one clip again keeps the others' plans
        try:
            old = read_json(path, "The earlier plan")
            fresh, gone = {c["id"]: c for c in clips}, {r["id"] for r in refused}
            if old.get("brand") == brand.id and old.get("made_from") == kind:
                saved = dict(manifest, clips=[fresh.pop(c["id"], c) for c in old.get("clips", []) if c["id"] not in gone]
                             + list(fresh.values()))
        except VideoError:
            pass
    write_json_atomic(path, saved)
    return manifest                                                 # what THIS run planned; the file holds everything


def _withdraw(brand, recording, ids):
    """Take clips that were just refused out of the plan, so an earlier plan for them cannot still be made or delivered."""
    if os.path.isfile(manifest_path(brand, recording)):
        old = load_manifest(brand, recording)
        write_json_atomic(manifest_path(brand, recording), dict(old, clips=[c for c in old["clips"] if c["id"] not in ids]))


# ----------------------------------------------------------------------------- is a finished file still the right one
def _mark(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _words_mark(printed):
    return _mark([[w["word"], w["start"], w["end"]] for w in printed])


def made_of(source, printed, look):
    """What goes into a version besides its plan: the clip's own file, the words printed on it, the brand's look."""
    colours = [getattr(look, k) for k in ("card_bg", "card_fg", "tag_bg", "tag_fg", "canvas_bg", "canvas_fg", "accent_on_plate")]
    fonts = {role: os.path.basename(p) for role, p in look.faces.paths.items()}
    return {"clip": sha256_of(source), "words": _words_mark(printed), "look": _mark([colours, fonts])}


def _cannot_tell(entry, transcript, source):
    """True for a version from before `made_of` was kept whose cut or transcript was saved after it was made. Its record
    cannot show that they are still the same, so it is made again. A project that was only copied is made again once."""
    return not entry.get("made_of") and _saved_after(entry.get("made_at"), transcript.path, source)


def cut_again(brand, recording, report, clip):
    """Why a planned clip is not the clip that is there now, or "". The plan holds the words, the text and the sign-off of
    ONE cut, so nothing is made or delivered from it once that clip has been cut again to something else."""
    why = "it was cut again after its versions were planned. Plan it again first"
    planned, now = clip["report_entry"], next((c for c in report.get("clips", []) if c.get("id") == clip["id"]), None)
    if now and (now.get("status") != "ok" or any((now.get(k) or "") != (planned.get(k) or "") for k in
                                                 ("file", "pieces", "on_screen_text", "lower_third", "disclaimer"))):
        return why
    source = resolve(brand, recording, clip["source"]["file"])
    if clip.get("source_sha256"):
        return why if source and sha256_of(source) != clip["source_sha256"] else ""
    # A plan from before that was kept: a cut made since then carries a mark the plan does not know.
    return why if now and any(k in now and k not in planned for k in ("mark", "rough_mark")) else ""


def out_of_date(brand, recording, manifest, report, clip, version, entry, transcript, policy):
    """Why a finished file is not the version that is planned now, in plain words, or "". What an older record does not
    say is not held against it."""
    if entry.get("fingerprint") != version["fingerprint"]:
        return "it was planned again after it was made. Make it again"
    if manifest.get("made_from") == "fine" and clip["id"] in outrun(brand, recording, report):
        return "its rough cut was made again after it was planned. Make the fine cut, the plan and the version again"
    old = cut_again(brand, recording, report, clip)
    if old:
        return old
    was, source = entry.get("made_of"), resolve(brand, recording, clip["source"]["file"])
    if _cannot_tell(entry, transcript, source):
        return ("its cut or its transcript was saved after it was made, and its record is too old to show that nothing changed. "
                "Make it again")
    if not was or not source:
        return ""
    if was["clip"] != sha256_of(source):
        return "the clip it is made from was cut again. Make it again"
    words, _kept_out = clip_words(clip["report_entry"], transcript, float(manifest.get("offset") or 0.0), policy)
    return "" if was["words"] == _words_mark(overlays.printable_words(words)[0]) else \
        "the transcript was corrected after it was made. Make it again"


# ----------------------------------------------------------------------------- building the render
def retimed(words, head, speed, length_out):
    """The clip's words on the VERSION's clock: a trimmed head moves everything earlier, a faster
    pace squeezes it. Captions are timed on this clock, so they need no correction afterwards."""
    out = []
    for w in words:
        start, end = (w["start"] - head) / speed, (w["end"] - head) / speed
        if end <= 0 or start >= length_out:
            continue
        out.append(dict(w, start=round(max(0.0, start), 3), end=round(min(length_out, end), 3)))
    return out


def effects_of(graphics):
    """[{"name", "file", "at"}]: the sounds of a version's graphics, at their moments on its own clock.
    The pace of a version moves an effect and never squeezes it."""
    return [{"name": e["name"], "file": e["file"],
             "at": round(max(0.0, g["start"] + g["cues"][e["cue"]] - (e["seconds"] if e["ends"] else 0.0)), 3)}
            for g in graphics for e in g.get("sounds") or ()]


def _sound_inputs(job):
    """The input files after the clip itself that hold its music and effects, as arguments."""
    cmd = ["-stream_loop", "-1", "-i", job["bed"]] if job.get("bed") else []
    for e in job.get("effects") or ():
        cmd += ["-i", e["file"]]
    return cmd


def sound_graph(recipe, bed_index, effects=(), first_effect=0):
    """(filter lines, the label the sound comes out on): the voice with the recipe's pitch, pace and
    tone, the music bed under it when `bed_index` says which input that is, and the `effects`, whose
    files are the inputs from `first_effect` on."""
    voice = ["aresample=%d" % AUDIO_RATE]
    if abs(recipe["pitch"] - 1.0) > 1e-6:
        # Changing the rate moves pitch and pace together; the pace is then put back, so only the
        # pitch has changed. The resample FIRST is what makes the amount right for any source.
        voice += ["asetrate=%d" % int(round(AUDIO_RATE * recipe["pitch"])), "aresample=%d" % AUDIO_RATE,
                  "atempo=%.6f" % (1.0 / recipe["pitch"])]
    if abs(recipe["speed"] - 1.0) > 1e-6:
        voice.append("atempo=%.4f" % recipe["speed"])
    if EQ[recipe["eq"]]:
        voice.append(EQ[recipe["eq"]])
    graph, parts = ["[0:a]%s[voice]" % ",".join(voice)], ["[voice]"]
    if bed_index is not None:
        leaves = ",afade=t=out:st=%.3f:d=%.3f" % (recipe["music_leaves"], MUSIC_FADE) if recipe.get("music_leaves") else ""
        graph.append("[%d:a]aresample=%d,volume=%.3f%s[bed]" % (bed_index, AUDIO_RATE, recipe["music"], leaves))
        parts.append("[bed]")
    for n, e in enumerate(effects):
        graph.append("[%d:a]aresample=%d,adelay=%d:all=1,volume=%.3f[e%d]"
                     % (first_effect + n, AUDIO_RATE, int(round(e["at"] * 1000)), EFFECT_LEVEL, n))
        parts.append("[e%d]" % n)
    if len(parts) == 1:
        return graph, "[voice]"
    graph.append("%samix=inputs=%d:duration=first:dropout_transition=0:normalize=0[mix]" % ("".join(parts), len(parts)))
    return graph, "[mix]"


def _trim_args(job):
    return ["-ss", "%.3f" % job["head"], "-t", "%.3f" % job["kept"]] if job["head"] > 0 or job["tail"] > 0 else []


def _levelled(gain_db, ceiling_db):
    """The last filters of the sound: the one fixed move in volume, then the peak limiter. The limiter
    works at four times the rate so that it sees the peaks between samples. It also holds the sound
    back by LIMITER_WAIT, so that much is added at the end and then taken off the front."""
    wait = int(round(AUDIO_RATE * 4 * LIMITER_WAIT))
    return ("volume=%.2fdB,aresample=%d,apad=pad_len=%d,alimiter=limit=%.4f:attack=%g:level=false,"
            "atrim=start_sample=%d,asetpts=PTS-STARTPTS,aresample=%d"
            % (gain_db, AUDIO_RATE * 4, wait, 10 ** (ceiling_db / 20.0), LIMITER_WAIT * 1000, wait, AUDIO_RATE))


def _loudness_of(ff, source, job, filters, out):
    """Run this version's sound alone, on the same chain the render uses, with `filters` on the end."""
    bed = job.get("bed")
    graph, sound = sound_graph(job["recipe"], 1 if bed else None, job.get("effects") or (), 2 if bed else 1)
    graph.append("%s%s[out]" % (sound, filters))
    cmd = [ff, "-y", "-hide_banner", "-nostats"] + _trim_args(job) + ["-i", source] + _sound_inputs(job)
    cmd += ["-filter_complex", ";".join(graph), "-map", "[out]", "-map_metadata", "-1",
            "-t", "%.3f" % (job["length_out"] + 0.04)] + out
    return run(cmd, "measure how loud the clip is")


def _report(done, name):
    # The LAST one: a file's own comments are printed first and may say anything.
    found = re.findall(r'"%s"\s*:\s*"(-?(?:inf|[0-9.]+))"' % name, done.stderr)
    if not found:
        raise VideoError("How loud the clip is could not be measured.")
    return float(found[-1])


def level_sound(ff, source, job, scratch):
    """(gain_db, ceiling_db) that bring this version's finished sound to LOUDNESS, or (None, None) to
    leave it alone because there is nothing but silence.

    Packing the sound can push a limited peak back over, by how much depends on the sound itself. So
    it is packed once on its own, measured, and the limiter is set lower until the peaks hold."""
    listen = ["-f", "null", "-"]
    heard = _report(_loudness_of(ff, source, job, "loudnorm=print_format=json", listen), "input_i")
    if heard < SILENT_BELOW:                                        # "-inf" for pure silence
        return None, None
    gain, ceiling = round(LOUDNESS["lufs"] - heard, 2), LOUDNESS["true_peak"] - PEAK_ROOM
    trial = os.path.join(scratch, "sound.m4a")
    for _again in range(PEAK_TRIES):
        _loudness_of(ff, source, job, _levelled(gain, ceiling), ["-c:a", "aac", "-b:a", SOUND_BITRATE, "-ar",
                                                                 str(AUDIO_RATE), trial])
        done = run([ff, "-hide_banner", "-nostats", "-i", trial, "-af", "loudnorm=print_format=json"] + listen,
                   "measure how loud the clip is")
        over = _report(done, "input_tp") - LOUDNESS["true_peak"]
        if over <= 0:
            return gain, ceiling
        ceiling = round(ceiling - over - PEAK_ROOM, 2)
    raise VideoError("the sound could not be levelled without its peaks distorting")


def _sized(recipe, have, want):
    """The filters that bring a crop to its size, and its colours. The colours are half the work of a version, so they are done
    while the picture is small: before it is enlarged, or after it is made smaller. Nobody can see the difference."""
    size, grade = ["scale=%d:%d:flags=lanczos" % want, "setsar=1"], [GRADE[recipe["grade"]]] if GRADE[recipe["grade"]] else []
    return grade + size if have[0] * have[1] < want[0] * want[1] else size + grade


def build_command(ff, source, working, job):
    """The video program's arguments for ONE version, as a list (paths are never pasted into a
    string). `job` holds everything already decided: the slice, the dials, the overlays.

    Two rules are enforced here as well as where the overlays are made, because this is the last
    place a mistake could slip in: a clip that needs its disclaimer gets no command without one,
    and the disclaimer is laid on after every other piece of text so nothing can sit on top of it."""
    recipe, crop, ov, fps = job["recipe"], job["crop"], job["overlays"], job["fps"]
    kinds = [layer.kind for layer in ov.layers]
    if job["need_disclaimer"]:
        if "disclaimer" not in kinds:
            raise VideoError("This clip may only be shown with its disclaimer, and the disclaimer is missing from "
                             "the version being made. Nothing was made.")
        if [k for k in kinds if k != "preview"][-1] != "disclaimer":
            raise VideoError("The disclaimer has to be the last thing laid over the picture. Nothing was made.")
    if job["preview"] and "preview" not in kinds:
        raise VideoError("A preview has to carry the PREVIEW stamp. Nothing was made.")

    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error"]
    cmd += _trim_args(job) + ["-i", source]
    vx, vy, vw, vh = ov.video_rect
    chain = ["crop=%d:%d:%d:%d" % (crop["w"], crop["h"], crop["x"], crop["y"])]
    if recipe["mirror"]:
        chain.append("hflip")
    chain += _sized(recipe, (crop["w"], crop["h"]), (vw, vh))
    if recipe["vignette"]:
        chain.append(VIGNETTE)
    if (vw, vh) != (overlays.CANVAS_W, overlays.CANVAS_H):
        chain.append("pad=%d:%d:%d:%d:color=0x%s" % (overlays.CANVAS_W, overlays.CANVAS_H, vx, vy,
                                                     ov.canvas_colour.lstrip("#")))
    if abs(recipe["speed"] - 1.0) > 1e-6:
        chain.append("setpts=PTS/%.4f" % recipe["speed"])
    chain.append("fps=%.5f" % fps)
    graph, label, index = ["[0:v]%s[v0]" % ",".join(chain)], "[v0]", 1
    for p in job.get("punches") or ():                              # closer on the speaker: the same footage, a tighter crop
        inputs, line = _footage_again(source, job, p, p["crop"], (overlays.CANVAS_W, overlays.CANVAS_H), index)
        cmd += inputs
        graph += [line, "%s[w%d]overlay=0:0:enable='gte(t,%.3f)*lt(t,%.3f)'[p%d]" % (label, index, p["start"], p["end"], index)]
        label, index = "[p%d]" % index, index + 1
    for g in job.get("graphics") or ():                             # over the footage, under every other word
        shown = "enable='gte(t,%.3f)*lt(t,%.3f)'" % (g["start"], g["end"])
        if g["layout"] in ("split", "rect"):
            inputs, lines, label, index = _under_graphic(source, job, g, label, index, shown)
            cmd += inputs
            graph += lines
        cmd += ["-i", g["file"]]
        graph.append("[%d:v]setpts=(PTS-STARTPTS)/%.4f+%.3f/TB[g%d]" % (index, recipe["speed"], g["start"], index))
        graph.append("%s[g%d]overlay=0:0:%s[v%d]" % (label, index, shown, index))
        label, index = "[v%d]" % index, index + 1
    for layer in ov.layers:
        if layer.kind == "captions":
            cmd += ["-f", "concat", "-safe", "0", "-i", layer.path]
            how = "overlay=%d:%d" % (layer.x, layer.y)
            quiet = ["between(t,%.3f,%.3f)" % (g["start"], g["end"] - 0.001) for g in job.get("graphics") or () if g.get("speaks")]
            if quiet:                                       # a line may not linger into a graphic that has its own words
                how += ":enable='not(%s)'" % "+".join(quiet)
            feed = "[%d:v]" % index
        elif layer.end is not None:
            # A picture shown for a while and then faded out. It is looped for just long enough, so
            # it is never an endless input that something later has to remember to stop.
            cmd += ["-f", "image2", "-pattern_type", "none", "-loop", "1", "-framerate", "%.5f" % fps,
                    "-t", "%.3f" % (layer.end + 0.25), "-i", layer.path]
            graph.append("[%d:v]format=rgba,fade=t=out:st=%.3f:d=%.3f:alpha=1[f%d]"
                         % (index, max(0.0, layer.end - layer.fade), layer.fade, index))
            how = "overlay=%d:%d:eof_action=pass:enable='lt(t,%.3f)'" % (layer.x, layer.y, layer.end)
            feed = "[f%d]" % index
        else:
            cmd += ["-f", "image2", "-pattern_type", "none", "-i", layer.path]     # one frame, held to the end
            how = "overlay=%d:%d" % (layer.x, layer.y)
            feed = "[%d:v]" % index
        graph.append("%s%s%s[v%d]" % (label, feed, how, index))
        label, index = "[v%d]" % index, index + 1

    cmd += _sound_inputs(job)
    lines, sound = sound_graph(recipe, index if job.get("bed") else None, job.get("effects") or (),
                               index + 1 if job.get("bed") else index)
    graph += lines
    if job.get("gain_db") is not None:
        # Last in the chain.
        # shortcut: a very peaky voice lands a little under target (what the limiter took off is not
        # added back); measure the limited sound again if clips ever come out noticeably quiet.
        graph.append("%s%s[level]" % (sound, _levelled(job["gain_db"], job["ceiling_db"])))
        sound = "[level]"
    cmd += ["-filter_complex", ";".join(graph), "-map", label, "-map", sound, "-map_metadata", "-1",
            "-c:v", "libx264", "-preset", ENCODE["preset"], "-crf", ENCODE["crf"], "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", SOUND_BITRATE, "-ar", str(AUDIO_RATE), "-movflags", "+faststart",
            "-t", "%.3f" % (job["length_out"] + 0.04), working]     # a hard stop, whatever the inputs do
    return cmd


def _footage_again(source, job, g, crop, size, index, high=0):
    """(input arguments, filter line): the footage once more, only while `g` is on, cropped to `crop` and made `size`,
    as [w<index>]. The file is opened a second time at that moment: splitting the footage would make the program hold
    every frame up to it in memory. `high` is the height it should fill; a small shortfall is mirrored."""
    recipe, (x, y, w, h), (ww, wh) = job["recipe"], crop, size
    begin = max(0.0, g["start"] * recipe["speed"] + job["head"] - 0.1)
    seconds = g["end"] * recipe["speed"] + job["head"] + 0.2 - begin
    chain = ["crop=%d:%d:%d:%d" % (w, h, x, y)] + (["hflip"] if recipe["mirror"] else [])
    chain += _sized(recipe, (w, h), (ww, wh))
    gap = high - wh
    if 0 < gap <= wh // 3:              # the footage ends a little too soon: its last part is mirrored, not left as a bar
        chain.append("pad=%d:%d,fillborders=bottom=%d:mode=mirror" % (ww, wh + gap, gap))
    chain.append("setpts=PTS/%.4f+%.4f/TB" % (recipe["speed"], (begin - job["head"]) / recipe["speed"]))
    return (["-ss", "%.3f" % begin, "-t", "%.3f" % seconds, "-i", source], "[%d:v]%s[w%d]" % (index, ",".join(chain), index))


def _under_graphic(source, job, g, label, index, shown):
    """(inputs, filter lines, label, next input) that put the speaker under a "split" graphic, or in the frame of a
    "rect" one: the brand's colour over that part of the picture, then their window on it when the plan has one."""
    left, top, wide, high = (g["window"] or {}).get("frame") or (0, overlays.SPLIT_TOP, overlays.CANVAS_W,
                                                                 overlays.CANVAS_H - overlays.SPLIT_TOP)
    lines = ["%sdrawbox=x=%d:y=%d:w=%d:h=%d:color=0x%s:t=fill:%s[u%d]"
             % (label, left, top, wide, high, job["overlays"].canvas_colour.lstrip("#"), shown, index)]
    if not g["window"]:
        return [], lines, "[u%d]" % index, index
    size = g["window"]["size"]
    inputs, line = _footage_again(source, job, g, g["window"]["crop"], size, index, high)
    lines += [line, "[u%d][w%d]overlay=%d:%d:%s[s%d]" % (index, index, left + (wide - size[0]) // 2, top, shown, index)]
    return inputs, lines, "[s%d]" % index, index + 1


def stillest(path):
    """(seconds, where it starts) of the longest stretch of a finished video in which nothing really moves."""
    import numpy as np
    done = run([programs()[0], "-v", "error", "-i", path, "-vf", "fps=10,scale=72:128,format=gray", "-f", "rawvideo", "-"],
               "look for a part that stands still", binary=True)
    frames = np.frombuffer(done.stdout, np.uint8).reshape(-1, 128, 72).astype(np.int16)
    longest = begins = now = 0
    for i, moved in enumerate(np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))):
        now = now + 1 if moved < 1.0 else 0
        if now > longest:
            longest, begins = now, i + 1 - now
    return longest / 10.0, begins / 10.0


def grab_frame(path, at, shape=None):
    """One frame of a video as an image, without writing anything to disk."""
    from PIL import Image
    shape = shape or probe_shape(path)
    ff, _fp = programs()
    r = run([ff, "-v", "error", "-ss", "%.3f" % max(0.0, at), "-i", path, "-frames:v", "1", "-f", "rawvideo",
             "-pix_fmt", "rgb24", "-"], "look at a frame of '%s'" % os.path.basename(path), binary=True)
    need = shape["width"] * shape["height"] * 3
    if len(r.stdout) < need:
        return None
    return Image.frombytes("RGB", (shape["width"], shape["height"]), r.stdout[:need])


def disclaimer_in_pixels(path, facts, length, shape=None):
    """(frames looked at, problems). The start, the middle and the end of a finished file."""
    looked, problems = 0, []
    for at in sorted({round(min(0.2, length / 4.0), 2), round(length / 2.0, 2), round(max(0.0, length - 0.35), 2)}):
        frame = grab_frame(path, at, shape)
        if frame is None:
            continue
        looked += 1
        ok, why = overlays.band_present(frame, facts)
        if not ok:
            problems.append("at %s %s" % (fmt_ts(at), why))
    return looked, problems


def graphics_in_pixels(brand, path, graphics, shape=None):
    """(graphics looked for, problems) in a finished file: each one at the end of its moment, when all
    of its words are there, compared with the picture kept from when it was drawn."""
    from PIL import Image
    looked, problems = 0, []
    for g in graphics:
        kept = brand.path(*g["still"].split("/"))
        if not os.path.isfile(kept):
            problems.append("the picture of graphic %d that it is compared with is gone. Make the version again" % g["n"])
            continue
        frame = grab_frame(path, g["end"] - 0.06, shape)            # one of the graphic's last two frames
        if frame is None:
            problems.append("at %s no frame could be read" % fmt_ts(g["end"]))
            continue
        looked += 1
        with Image.open(kept) as still:
            ok, why = overlays.graphic_present(frame, still, g["covered"])
        if not ok:
            problems.append("at %s, graphic %d: %s" % (fmt_ts(g["end"]), g["n"], why))
    return looked, problems


def _may_render(clip, signed, preview):
    """("deliver" | "preview" | "wait", why). The one place that decides what a HOLD clip may become."""
    if clip["gate"] != gate.HOLD or signed:
        return "deliver", ""
    who = clip.get("sign_off_by") or "the person named in the brand's settings"
    if preview:
        return "preview", "waiting for sign-off by %s" % who
    return "wait", ("%s is on HOLD and %s has not signed it off as it is now, so it cannot be made for posting. Make a "
                    "preview for them to watch, then write their sign-off, with the date and time, into the cut list."
                    % (clip["id"], who))


def render_variants(brand, recording, clip_ids=None, versions=None, preview=False, again=False, say=None,
                    keep_scratch=False):
    """Make the files the manifest describes. Returns {"made", "already", "waiting", "failed"}.

    preview   also make stamped previews, in their own folder, of clips still waiting for sign-off.
              Without it those clips are listed under "waiting" and nothing is made of them.
    again     make finished files again. Without it a finished file that still matches the plan
              is left exactly as it is.
    A clip whose designed graphics are not approved, or not the ones that were planned, is under "waiting"
    too, marked "graphics". It is never made without them unless it was planned that way.
    """
    say = say or (lambda _t: None)
    brand = as_brand(brand)
    manifest = load_manifest(brand, recording)
    report, _folder, _kind = load_report(brand, recording, manifest.get("made_from") or "auto")
    transcript = Transcript.load(brand, recording)
    policy = speaker_policy(brand, transcript, report)
    look = overlays.look_for(brand)
    ff, _fp = programs()
    wanted = {c.upper() for c in clip_ids} if clip_ids else None
    known = {c["id"].upper() for c in manifest["clips"]}
    if wanted is not None and wanted - known:
        raise VideoError("The plan has no clip called %s. It has: %s." % (", ".join(sorted(wanted - known)),
                                                                        ", ".join(sorted(known))))
    only_versions = {v.lower() for v in versions} if versions else None
    logged = {(e.get("clip"), e.get("version"), bool(e.get("preview"))): e for e in load_log(brand, recording)}
    result, to_make = {"made": [], "already": [], "waiting": [], "failed": []}, []

    for clip in manifest["clips"]:
        if wanted is not None and clip["id"].upper() not in wanted:
            continue
        old = cut_again(brand, recording, report, clip)
        if old:                                                     # its captions and its sign-off belong to the cut before
            result["failed"].append({"clip": clip["id"], "version": "", "why": old})
            say("%s  was not made: %s." % (clip["id"], old))
            continue
        signed = current_sign_off(brand, recording, report, clip["report_entry"], keep=True)
        what, why = _may_render(clip, signed, preview)
        if what == "wait":
            result["waiting"].append({"clip": clip["id"], "why": why})
            say(why)
            continue
        why = _graphics().standing(brand, recording, clip, report)
        if why:
            result["waiting"].append({"clip": clip["id"], "why": why, "graphics": True})
            say(why)
            continue
        films = once(lambda c=clip: _graphics().film(brand, recording, c, report)) if clip.get("motion") else None
        as_preview = what == "preview"
        try:
            source, shape, length, fps, printed, left_out = _footage(brand, recording, manifest, clip, transcript, policy)
        except _CannotStart as e:
            result["failed"].append({"clip": clip["id"], "version": "", "why": str(e)})
            continue
        now = made_of(source, printed, look)

        for v in clip["versions"]:
            if only_versions is not None and v["version"].lower() not in only_versions:
                continue
            final = brand.path(*(v["preview_output"] if as_preview else v["output"]).split("/"))
            key = (clip["id"], v["version"], as_preview)
            before = logged.get(key)
            if (not again and before and before.get("status") == "ok" and before.get("fingerprint") == v["fingerprint"]
                    and os.path.isfile(final) and before.get("made_of", now) == now
                    and not _cannot_tell(before, transcript, source)):
                result["already"].append(locate(brand, final))
                say("%s %s  already made" % (clip["id"], v["version"]))
                continue
            try:
                graphics = _graphics().on_version(films(), v["recipe"], length) if films else ()
            except VideoError as e:                                 # no version of this clip can be made; the others go on
                result["failed"].append({"clip": clip["id"], "version": "", "why": str(e)})
                say("%s  could not be made: %s" % (clip["id"], e))
                break
            to_make.append((clip, v, now, as_preview, (source, shape, length, fps, printed, left_out, look, final, as_preview, signed,
                                                       keep_scratch, graphics)))

    def make(job):
        clip, v, now, as_preview, how = job
        entry = _render_one(brand, ff, clip, v, *how)
        shown = {"shown": _as_watched(brand, recording, report, clip["report_entry"])} if as_preview else {}
        with _RECORDING:                                            # at once: a run that is stopped leaves no new file beside its old record
            _save_log(brand, recording, [dict(entry, made_of=now, **shown)])
        return entry
    for (clip, v, _now, as_preview, _how), entry in zip(to_make, one_by_one(make, to_make, SAVING_AT_ONCE)):
        if entry["status"] == "ok":
            result["made"].append(entry["file"])
            say("%s %s  %s  %s%s" % (clip["id"], v["version"], v["recipe"]["id"], fmt_ts(entry["duration"]),
                                     "  PREVIEW" if as_preview else ""))
        else:
            result["failed"].append({"clip": clip["id"], "version": v["version"], "why": entry["why"]})
            say("%s %s  could not be made: %s" % (clip["id"], v["version"], entry["why"]))
    if not (result["made"] or result["already"] or result["waiting"] or result["failed"]):
        raise VideoError("Nothing matched what was asked for, so nothing was made.")
    return result


# Versions are made a few at a time. The brand's fonts and the record of what was made are shared by all of them.
_DRAWING, _RECORDING = threading.Lock(), threading.Lock()


class _CannotStart(VideoError):
    """The clip a version is made from is not usable."""


def _footage(brand, recording, manifest, clip, transcript, policy):
    """(source file, shape, length, frame rate, words to print, words left out) of one planned clip."""
    source = resolve(brand, recording, clip["source"]["file"])
    if not source:
        raise _CannotStart("the clip it is made from cannot be found any more")
    shape = probe_shape(source)
    if not has_audio(source):
        raise _CannotStart("the clip has no sound")
    words, _kept_out = clip_words(clip["report_entry"], transcript, float(manifest.get("offset") or 0.0), policy)
    printed, left_out, _note = overlays.printable_words(words)
    return source, shape, probe_duration(source), probe_fps(source), printed, left_out


def _render_one(brand, ff, clip, v, source, shape, length, fps, printed, left_out, look, final, as_preview, signed,
                keep_scratch, graphics=()):
    recipe = v["recipe"]
    head = recipe["trim_seconds"] if recipe["trim"] == "head" else 0.0
    tail = recipe["trim_seconds"] if recipe["trim"] == "tail" else 0.0
    kept = max(0.5, length - head - tail)
    length_out = kept / recipe["speed"]
    where = disclaimer_place(clip)
    on_screen = where == gate.ON_SCREEN
    entry = {"clip": clip["id"], "version": v["version"], "preview": as_preview, "file": locate(brand, final),
             "status": "failed", "made_at": time.strftime("%Y-%m-%d %H:%M:%S"), "fingerprint": v["fingerprint"],
             "source": clip["source"]["file"], "recipe": recipe, "gate": clip["gate"], "signed_off": signed,
             "disclaimer": {"required": bool(clip["needs_disclaimer"]), "present": False, "text": clip["disclaimer"]}}
    if where == gate.IN_WORDS:
        entry["disclaimer"]["where"] = gate.IN_WORDS                # "present" stays False: it is not in the picture
    scratch = tempfile.mkdtemp(prefix="smf-version-")
    working = os.path.splitext(final)[0] + ".working.mp4"
    try:
        words = [w for w in retimed(printed, head, recipe["speed"], length_out)      # a graphic with its own words speaks for itself
                 if not any(g.get("speaks") and g["start"] <= (w["start"] + w["end"]) / 2.0 < g["end"] for g in graphics)]
        with _DRAWING:
            lines = overlays.caption_lines(words, fits=overlays.caption_fits(look)) if words else []
        joins = [round((j - head) / recipe["speed"], 3) for j in piece_joins(clip["report_entry"])
                 if head < j < length - tail]
        crop = crop_for(shape, recipe["format"], clip["framing"], recipe["zoom"])
        card = not (clip.get("motion") or {}).get("opens")           # a graphic that carries the card's words replaces it
        with _DRAWING:
            ov = overlays.compose(look, recipe["format"], scratch, on_screen_text=clip["on_screen_text"] if card else "",
                                  lower_third=clip["lower_third"] if card else "", disclaimer=clip["disclaimer"] if on_screen else "",
                                  need_disclaimer=on_screen,
                                  preview_for=(clip.get("sign_off_by") or "") if as_preview else None,
                                  lines=lines, duration=length_out, joins=joins, face=crop["face"],
                                  hook_hold=overlays.GRAPHICS_HOOK_HOLD if graphics else overlays.HOOK_HOLD,
                                  stamp_low=bool((clip.get("motion") or {}).get("full")))
        strip = ov.layer("captions")
        if strip and any(g["stage"][3] > strip.y - overlays.GAP for g in graphics):
            raise VideoError("the captions would sit over the words of a graphic. Plan it again")
        bed = resolve_bed(brand, recipe)
        motion = clip.get("motion") or {}
        if bed and motion.get("full"):
            recipe = dict(recipe, music_leaves=round(max(0.0, length_out - MUSIC_FADE), 3))
        punches = retimed(motion.get("punches") or (), head, recipe["speed"], length_out)
        job = {"recipe": recipe, "punches": punches, "crop": crop, "overlays": ov, "fps": fps, "head": head, "tail": tail, "kept": kept,
               "length_out": length_out, "need_disclaimer": on_screen, "preview": as_preview,
               "bed": bed, "graphics": graphics, "effects": effects_of(graphics)}
        job["gain_db"], job["ceiling_db"] = level_sound(ff, source, job, scratch)
        os.makedirs(os.path.dirname(final), exist_ok=True)
        run(build_command(ff, source, working, job), "make %s of clip %s" % (v["version"], clip["id"]))

        made = probe_shape(working)
        actual = probe_duration(working)
        if (made["width"], made["height"]) != (overlays.CANVAS_W, overlays.CANVAS_H) or not has_audio(working):
            raise VideoError("the finished file is not an upright video with sound")
        if abs(actual - length_out) > 0.5:
            raise VideoError("the finished file is %s long and should be %s" % (fmt_ts(actual), fmt_ts(length_out)))
        if on_screen:
            looked, problems = disclaimer_in_pixels(working, ov.disclaimer, actual, made)
            entry["disclaimer"].update(ov.disclaimer, frames_checked=looked)
            if not looked:
                raise VideoError("the finished file could not be looked at, so the disclaimer could not be confirmed")
            if problems:
                raise VideoError("the disclaimer could not be seen in the finished picture (%s)" % "; ".join(problems))
            entry["disclaimer"]["present"] = True
        if graphics:
            covered = [[0, strip.y, overlays.CANVAS_W, strip.y + overlays.CAPTION_STRIP_H]] if strip else []
            covered += [ov.disclaimer["rect"]] if on_screen else []
            entry["design"] = clip["motion"]["seal"]
            entry["effects"] = [{"name": e["name"], "at": e["at"]} for e in job["effects"]]
            entry["graphics"] = [{"n": g["n"], "layout": g["layout"], "start": g["start"], "end": g["end"],
                                  "still": locate(brand, g["still"]), "covered": covered} for g in graphics]
            if not as_preview:                                      # the PREVIEW stamp lies across them, and nobody posts it
                looked, problems = graphics_in_pixels(brand, working, entry["graphics"], made)
                if problems or not looked:
                    raise VideoError("the graphics could not be seen in the finished picture (%s)" % "; ".join(problems))
        replace_patiently(working, final)                                  # only a complete, checked file gets the real name
        hook = ov.layer("hook")
        entry.update({
            "status": "ok", "duration": round(actual, 2), "expected_duration": round(length_out, 2),
            "frame": [made["width"], made["height"]], "bytes": os.path.getsize(final), "sha256": sha256_of(final),
            "applied": {"slice_of_source": {k: crop[k] for k in ("x", "y", "w", "h")}, "framed_around": crop["around"],
                        "picture_on_frame": list(ov.video_rect), "mirror": recipe["mirror"], "speed": recipe["speed"],
                        "pitch": recipe["pitch"], "eq": recipe["eq"], "zoom": recipe["zoom"], "grade": recipe["grade"],
                        "vignette": recipe["vignette"], "trim": {"where": recipe["trim"], "seconds": recipe["trim_seconds"]},
                        "music": {"bed": os.path.basename(bed), "level": recipe["music"]} if bed else None,
                        "loudness_gain_db": job["gain_db"]},
            "on_screen": {"text": clip["on_screen_text"],
                          "shown_for": hook.end if hook else (round(actual, 2) if ov.layer("under") else 0.0),
                          "lower_third": clip["lower_third"],
                          "captions": {"lines": ov.caption_lines, "words": len(words), "left_out": left_out,
                                       "spoken_word_colour": look.accent_on_plate},
                          "preview_stamp": as_preview},
            "notes": list(ov.notes)})
    except VideoError as e:
        entry["why"] = str(e)
    finally:
        if os.path.exists(working):
            os.remove(working)
        if not keep_scratch:
            shutil.rmtree(scratch, ignore_errors=True)
    return entry


def resolve_bed(brand, recipe):
    """The music file for a version, or "". It has to be where the plan said and still be music
    this brand's settings allow; a plan that points anywhere else is ignored rather than followed."""
    if not recipe.get("music") or not recipe.get("music_bed"):
        return ""
    beds, _note = music_beds(brand)
    for bed in beds:
        if sounds.written(brand, bed) == recipe["music_bed"]:
            return bed
    return ""


# ----------------------------------------------------------------------------- where things stand
def status(brand, recording):
    """One row per clip: what is planned, made, waiting, checked and delivered."""
    brand = as_brand(brand)
    manifest = load_manifest(brand, recording)
    report, _folder, _kind = load_report(brand, recording, manifest.get("made_from") or "auto")
    finished = [e for e in load_log(brand, recording) if e.get("status") == "ok"]
    made = {(e["clip"], e["version"]): e for e in finished if not e.get("preview")}
    previews = {(e["clip"], e["version"]) for e in finished if e.get("preview")}
    rows = []
    for clip in manifest["clips"]:
        now = next((c for c in report.get("clips", []) if c.get("id") == clip["id"] and c.get("status") == "ok"), None)
        signed = current_sign_off(brand, recording, report, now or clip["report_entry"])
        names = [v["version"] for v in clip["versions"]]
        rows.append({"clip": clip["id"], "gate": clip["gate"], "signed_off": signed,
                     "sign_off_by": clip.get("sign_off_by", ""),
                     "may_be_delivered": clip["gate"] != gate.HOLD or bool(signed), "planned": names,
                     "made": [n for n in names if (clip["id"], n) in made
                              and os.path.isfile(brand.path(*made[(clip["id"], n)]["file"].split("/")))],
                     "previews": [n for n in names if (clip["id"], n) in previews], "notes": clip.get("notes", []),
                     "graphics": _graphics().standing(brand, recording, clip, report),
                     "edit": "full edit" if (clip.get("motion") or {}).get("full") else
                             "trimmed, with graphics" if clip.get("motion") else "trimmed only, not edited"})
    return rows
