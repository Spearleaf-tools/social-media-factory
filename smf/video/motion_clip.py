"""motion_clip.py - designed graphics on the versions of a clip.

motion_plan.py says what a design means: which graphics, on which words. This file puts it on the
video, in the order variants.py asks for it:

    read        the design, checked against the clip as it is cut now. Any problem stops it here
    place       while planning: when each graphic is seen, and the room its words have
    standing    before making or checking a version: is the planned design still the one written?
    film        each graphic as a see-through video, kept and used again until something in it changes
    preview     a stamped video, a sheet of pictures and a list of every word, for a person to look at
    approve     that person's yes, to exactly those pictures and words
    on_version  those films on one version's own clock

WHAT IS NEVER COVERED. The words of a graphic stay inside overlays.stage: clear of every app's
buttons and above the captions, whose place is worked out once, in overlays.strip_and_band. An "over"
graphic also keeps its words above the head or below the chin, and its drawing off every face, from
the faces really found in the video during that graphic. A "split" graphic has the upper part of the
frame, and the speaker is cropped into a window under it so that the chin stays above the captions. When
that would make the face tiny the graphic is shown without the speaker, and the plan says so.

TIME TO READ. A graphic ends at its last quoted word, and its own words have to rest before that. When
they would not, it stays on longer, over whatever is said next. When the next graphic or the end of
the clip leaves no room for that, it is refused.

A PERSON SAYS YES FIRST. No version is made with graphics nobody approved. An approval names the person
and the seal of the plan (`place`), so any change to a picture, a word, the look or the framing ends it.
On a HOLD clip it has to be the person named to sign the brand's claims off. No code can see whether a
picture shows the idea, and a drawn amount is a claim, so the preview asks.

The films are in the recording's `motion/films` folder and are safe to delete: they are made again.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from smf.brands import replace_patiently
from smf.studio import grounding
from smf.studio.render import RenderError, Renderer, boards, checks, free, library
from smf.studio.render import motion as filming
from smf.studio.render.spec import _Check
from smf.video import edit_rules, gate, overlays, sounds
from smf.video import motion_plan as M
from smf.video import variants as V
from smf.video.common import (SAVING_AT_ONCE, Transcript, VideoError, as_brand, fmt_ts, locate, probe_duration, programs, read_json, run,
                              safe_name, several, tokens_of, usable_part, write_json_atomic)
from smf.video.describe import spoken_numbers

NOT_READY = "its graphics are not ready: %s. Put that right, or plan with --plain if the person wants it without them"
SOUND_GAP = 4.0                # seconds between two effects, at the least
SOUND_GAP_FULL = 1.5           # the same in a full edit, where the brand's rules say how many there are
OPENS_BY = 1.0                 # a graphic seen this early, with the opening card's words, takes the card's place
LATE_MOST = 1.0                # seconds after its word a change may land because the opening card was in the way
LATE_LEAST = 0.5               # seconds of its own words a graphic held back by that card still has to be seen with
HAIR = 0.35                    # of a face's height: the finder's box starts at the forehead
CHIN = 0.08                    # and stops a little short of the chin
FACE_LEAST = 110               # pixels: a face smaller than this on the frame is not worth a window
FACE_LOOKS = 4                 # times a second a face is looked for while a graphic is up
DRAWN_LEAST = 0.01             # with the words hidden, less than this is a card; up to free.WORDS_ONLY_BELOW it is a note
ROOM_LEAST = 200               # pixels of height that are worth giving to words
READ_SPEED = V.SPEED_RANGE[1]  # the fastest version leaves the least time to read
SETTLE = 2.0 / filming.FPS     # filmed in whole frames
RECT = [90, 800, 900, 860]     # where a "rect" graphic frames the speaker, unless it says: left, top, width, height
CORNER = 48                    # how round that frame's corners are


# ----------------------------------------------------------------------------- the design
def has_design(brand, recording, clip_id):
    try:
        return os.path.isfile(M.design_path(brand, recording, clip_id))
    except VideoError:
        return False                                        # a name no design could have been saved under


def read(brand, recording, report, clip_id):
    """One clip's design, checked against `report`: what motion_plan.check_clip found, with "clip", "words",
    "length", "rules" and, on each beat, "design": the beat as it was written.
    Raises with every reason it cannot be used."""
    data = M._Recording(brand, recording)
    data.report, data.policy = report, V.speaker_policy(data.brand, data.transcript, report)
    checked = M.check_clip(data.brand, recording, clip_id, data)
    problems = list(checked["problems"])
    written = read_json(M.design_path(data.brand, recording, checked["clip"]), "The graphics file")["beats"]
    beats = [dict(b, design=written[b["n"] - 1]) for b in checked["beats"]]
    for b in beats:
        if not b.get("board"):
            problems += ["Beat %d: %s" % (b["n"], p) for p in _page_problems(data.brand, b["design"])]
    if problems:
        raise M.MotionError(" ".join(problems))
    clip, words = data.clip(clip_id)
    return dict(checked, clip=clip, words=words, length=V.planned_length(clip), beats=beats, rules=data.rules)


def _page_problems(brand, beat):
    if not str(beat.get("html") or "").strip():
        return ["its picture has not been drawn yet."]
    c = _Check()
    free.check_slides(c, [{"html": beat["html"], "css": beat.get("css") or "", "source": beat.get("source")}], brand)
    if any("url(" in frames.lower() for frames in free._KEYFRAMES.findall(str(beat.get("css") or ""))):
        c.add("A movement swaps one picture file for another, which cannot be filmed reliably. Put both on the page and "
              "fade between them.")
    return c.problems


def _sha(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _look_of(brand, beats):
    """What a design is drawn with, besides its own page: the brand's colours, fonts and pictures."""
    kit = edit_rules.kit(brand)
    named = sorted({rel for b in beats for rel in free.pictures_named(b["design"])})
    return {"colours": kit.colours, "fonts": [V.sha256_of(str(p)) for p in kit.font_files()],
            "pictures": {rel: V.sha256_of(str(library.brand_image(brand, rel))) for rel in named}}


def _effects(brand, beat):
    """[({"cue", "name", "seconds", "ends"}, its file)] for each sound of a beat, in the order they are heard. A
    riser leads up to its moment, so it `ends` there; every other effect starts there."""
    out = []
    for cue, wanted in sorted((beat["design"].get("sound") or {}).items(), key=lambda s: beat["cues"][s[0]]):
        row = sounds.effect(brand, wanted)
        seconds = row["seconds"] if row["seconds"] is not None else probe_duration(row["path"])
        out.append(({"cue": cue, "name": row["name"], "seconds": seconds, "ends": row["kind"] == "riser"}, row["path"]))
    return out


def _made_from(brand, design, source):
    """One fingerprint of everything the graphics, and the words around them, come from. Whatever a
    person would see or read differently changes it, another take in the same place included."""
    clip, rules, held = design["clip"], design["rules"], design["gate"] == gate.HOLD
    full = {"full": True, "punches": design["punches"]} if design["full"] or design["punches"] else {}
    return _sha({**full, "beats": [[b["n"], b["start"], b["end"], b["cues"], b["design"]] for b in design["beats"]],
                 "look": _look_of(brand, design["beats"]), "style": free.brand_style(brand),
                 "sounds": [V.sha256_of(path) for b in design["beats"] for _e, path in _effects(brand, b)],
                 "said": [w["word"] for w in design["words"]], "pieces": clip.get("pieces"), "gate": design["gate"],
                 "disclaimer": ((clip.get("disclaimer") or "").strip() or rules.disclaimer) if held else "",
                 "on_screen": bool(rules.disclaimer_on_screen), "card": clip.get("on_screen_text"),
                 "credit": clip.get("lower_third"), "footage": V.sha256_of(source)})


def _seal(planned, framing):
    return _sha([planned["made_from"], planned["opens"], planned["beats"],
                 {k: framing.get(k) for k in ("found", "x", "y", "h")}]
                + [planned[k] for k in ("full", "punches") if planned.get(k)])[:16]


# ----------------------------------------------------------------------------- when each one is seen
def _name(beat):
    texts = M.shown_texts(beat["design"])
    return "Beat %d%s" % (beat["n"], " (\"%s\")" % checks._short(texts[0], 40) if texts else "")


def _needed(beat, full=False):
    """Seconds this beat has to run from its start for its words to be read in every version."""
    if beat.get("board"):
        return filming.read_by(boards.arrivals(beat["design"], beat["cues"])) + SETTLE
    texts = M.shown_texts(beat["design"])
    if not texts:
        return 0.0
    if full:                                                # heard as they are read; filming measures the rest
        return max(beat["cues"].values(), default=0.0) + SETTLE + READ_SPEED * filming.SPOKEN_HOLD
    longest = max(texts, key=lambda t: len(t.split()))      # what the page holds and what it says it holds: one text
    return (max(beat["cues"].values(), default=0.0) + SETTLE
            + READ_SPEED * filming.hold_needed([longest], filming.BEAT_HOLD_LEAST))


def _timed(design):
    """(beats with their final times, whether the first one takes the opening card's place, notes). The
    times hold for every version, so planning again with other versions changes no graphic."""
    clip, notes = design["clip"], []
    card = "" if overlays.check_words(clip.get("on_screen_text")) else " ".join(str(clip["on_screen_text"]).split())
    credit = " ".join(str(clip.get("lower_third") or "").split())
    slack = V.slack_of(design["words"], design["length"])
    trimmed = {side: min(V.TRIM_MOST, max(0.0, slack[side] - V.TRIM_KEEP[side])) for side in slack}      # at the most
    card_gone = trimmed["head"] + overlays.GRAPHICS_HOOK_HOLD * V.SPEED_RANGE[1] if card or credit else 0.0
    beats = [dict(b) for b in design["beats"]]
    shown = set(tokens_of(" ".join(M.shown_texts(beats[0]["design"])), keep_numbers=True))
    opens = bool(card) and beats[0]["start"] <= OPENS_BY and set(tokens_of(card, keep_numbers=True)) <= shown
    if opens:
        notes.append("The first graphic carries the opening card's words, so no card is drawn%s."
                     % (", and the credit line (\"%s\") that goes with it is left off too" % credit if credit else ""))

    def hidden(b):
        return M.MotionError("%s would be under the opening card until %s, and too little of it is left after that. Quote "
                             "later words, or let it say the card's own words (\"%s\") at the very start, and it takes the "
                             "card's place." % (_name(b), fmt_ts(card_gone), card or credit))
    late = set()
    for b in beats:
        if not opens and b["start"] < card_gone:            # it would be under the opening card: it starts after it
            if b["end"] < card_gone + LATE_LEAST:
                raise hidden(b)
            moved = card_gone - b["start"]
            if any(moved - at > LATE_MOST for at in b["cues"].values()):
                raise M.MotionError("%s changes on words that are said while the opening card is still up, until %s. Quote "
                                    "later words, or let it say the card's own words (\"%s\") at the very start, and it takes "
                                    "the card's place." % (_name(b), fmt_ts(card_gone), card or credit))
            b["start"], b["cues"] = card_gone, {k: max(0.0, at - moved) for k, at in b["cues"].items()}
            late.add(b["n"])
            notes.append("Graphic %d starts at %s, once the opening card is gone." % (b["n"], fmt_ts(card_gone)))
    full = design["full"]
    if full and not opens:
        raise M.MotionError("The first graphic has to be the title: put the words of the opening card (\"%s\") on it from the "
                            "first frame. A full edit has no separate card." % (card or "it has none in the cut list yet"))
    for i, b in enumerate(beats):
        following = beats[i + 1]["start"] if i + 1 < len(beats) else None
        room = min(following if following is not None else design["length"] - trimmed["tail"],
                   b["start"] + (filming.BOARD_MAX if b.get("board") else M.LONGEST))
        needed = max(filming.SPOKEN_MIN if full else M.SHORTEST, _needed(b, full))
        end = max(min(b["end"], room), min(b["start"] + needed, room))
        if full and following is not None and following - end < M.FLASH:
            end = room
        if end - b["start"] < needed - 0.001:
            if b["n"] in late:
                raise hidden(b)
            raise M.MotionError("%s needs %.1f seconds on screen for its words to be read after its last change, and only "
                                "%.1f are free before %s. Let the change land on an earlier word, use fewer words, or %s."
                                % (_name(b), needed, max(0.0, room - b["start"]),
                                   "the next graphic" if room == following else "it has to end",
                                   "start the next graphic later" if room == following else "start it sooner"))
        # In a full edit the last frame is made longer than it needs to be, so no sliver of the speaker shows between two.
        frames = int((end - b["start"]) * filming.FPS + (1 - 1e-6 if full and end == following else 1e-6))
        b["seconds"] = round(frames / float(filming.FPS), 4)
        b["start"], b["end"] = round(b["start"], 3), round(end if full and end == following else b["start"] + b["seconds"], 3)
        b["cues"] = {k: round(at, 3) for k, at in b["cues"].items()}
    return beats, opens, notes


# ----------------------------------------------------------------------------- where its words may be
def _faces_during(beat, source, shape):
    """The box (shares of the source picture) round every face seen while this beat is on."""
    seen = V.find_face(source, shape, beat["end"], window=(beat["start"], beat["end"]),
                       samples=max(V.FACE_SAMPLES, int(FACE_LOOKS * (beat["end"] - beat["start"]))))
    if seen.get("found") and seen.get("box"):
        return seen["box"]
    why = ("no face was found in the video while it is on screen" if seen.get("looked_at") else
           "this copy of the Factory cannot look for faces")
    raise M.MotionError("%s uses the \"%s\" layout, which has to know where the speaker's face is, and %s. The \"screen\" "
                        "layout works without that." % (_name(beat), beat["layout"], why))


def _over(beat, box, shape, framing, stage, may_flip):
    """Room for an "over" graphic: (the stage for its words, the face, which nothing may be drawn on)."""
    left, top, right, bottom = [], [], [], []
    for zoom in V.ZOOM_RANGE:                               # the widest and the closest any version is framed
        crop = V.crop_for(shape, "fullbleed", framing, zoom)
        k = overlays.CANVAS_H / float(crop["h"])
        left.append((box[0] * shape["width"] - crop["x"]) * k)
        top.append((box[1] * shape["height"] - crop["y"]) * k)
        right.append((box[2] * shape["width"] - crop["x"]) * k)
        bottom.append((box[3] * shape["height"] - crop["y"]) * k)
    x0, y0, x1, y1 = min(left), min(top), max(right), max(bottom)
    if may_flip:
        x0, x1 = min(x0, overlays.CANVAS_W - x1), max(x1, overlays.CANVAS_W - x0)
    pad = overlays.HEAD_CLEARANCE * overlays.CANVAS_H
    crown, chin = y0 - max(pad, HAIR * (y1 - y0)), y1 + pad
    above, below = (stage[1], min(crown, stage[3])), (max(chin, stage[1]), stage[3])
    room = max((above, below), key=lambda r: r[1] - r[0])
    face = [max(0, int(x0)), max(0, int(y0)), min(overlays.CANVAS_W, int(x1) + 1), min(overlays.CANVAS_H, int(y1) + 1)]
    if face[2] - face[0] < 4 or face[3] - face[1] < 4:
        raise M.MotionError("%s uses the \"over\" layout, and the speaker's face is outside the upright picture then. Say "
                            "where the person is and plan again, or use \"screen\"." % _name(beat))
    if room[1] - room[0] < ROOM_LEAST:
        if not M.shown_texts(beat["design"]):
            return stage, face                              # no words, so only the face has to stay clear
        raise M.MotionError("%s has no room for words above the head or below the chin. Take its words out and keep a small "
                            "picture beside the speaker, or use the \"screen\" layout for it." % _name(beat))
    return [stage[0], int(room[0]), stage[2], int(room[1])], face


def _window(box, shape, framing, bottom, frame=(0, overlays.SPLIT_TOP, overlays.CANVAS_W, overlays.CANVAS_H - overlays.SPLIT_TOP), fills=False):
    """The speaker's window under a "split" graphic, or inside the `frame` of a "rect" one: {"crop": [x, y, w, h]
    of the source, "size": [w, h] on the frame}, or None when the face would be too small in it. The whole head,
    for as long as the graphic is on, fits between the frame's top and `bottom`, where the captions begin. `fills`: no captions are up then, so the
    footage fills the whole frame, as long as the head is still in it."""
    W, H = shape["width"], shape["height"]
    wide, high = frame[2], frame[3]
    tall = (box[3] - box[1]) * H
    top, chin = box[1] * H - HAIR * tall, box[3] * H + CHIN * tall
    room = min(bottom, frame[1] + high) - frame[1]
    if fills:
        scale = max(wide / float(W), high / float(H))
        w, h = min(W, wide / scale), min(H, high / scale)
        y = min(max(0.0, top), H - h)
        if chin <= y + h and (box[2] - box[0]) * W <= w and tall * scale >= FACE_LEAST:
            x = min(max(0.0, (box[0] + box[2]) / 2.0 * W - w / 2.0), W - w)
            return {"crop": [int(x), int(y), int(w) - int(w) % 2, int(h) - int(h) % 2], "size": [wide, high]}
    # Never closer than the full-frame picture around it: a face that jumps in size looks like a mistake.
    scale = min(room / (chin - top), overlays.CANVAS_H / float(V.crop_for(shape, "fullbleed", framing)["h"]),
                wide / ((box[2] - box[0]) * W))
    if tall * scale < FACE_LEAST:
        return None
    w = min(W, wide / scale)
    x = min(max(0.0, (box[0] + box[2]) / 2.0 * W - w / 2.0), W - w)
    y = max(0.0, chin - room / scale)
    h = min(H - y, high / scale)
    x, y, w, h = int(x), int(y), int(w) - int(w) % 2, int(h) - int(h) % 2
    return {"crop": [x, y, w, h], "size": [min(wide, 2 * int(round(w * scale / 2.0))), 2 * int(h * scale / 2.0)]}


def place(brand, design, source, shape, framing, disclaimer=""):
    """What the plan of versions holds about a clip's graphics: {"seal", "made_from", "opens", "beats":
    [{n, layout, start, end, seconds, cues, stage, keep_clear}], "notes"}. A "split" one also has "window". `disclaimer` is its text when
    it is drawn on the picture. The seal changes with anything that changes what a person would see."""
    stage = list(overlays.stage(overlays.look_for(brand) if disclaimer else None, disclaimer))
    timed, opens, notes = _timed(design)
    beats, heard = [], None
    for b in timed:
        row = {k: b[k] for k in ("n", "layout", "start", "end", "seconds", "cues")}
        row.update(stage=stage, keep_clear=None)
        if design["full"] and M.shown_texts(b["design"]):
            row["speaks"] = True                            # its own words are the ones said, so the captions rest
        if b.get("board"):
            row["board"] = b["board"]
        row["sounds"] = [e for e, _path in _effects(brand, b)]
        for e in row["sounds"]:
            at = b["start"] + b["cues"][e["cue"]]
            least = SOUND_GAP_FULL if design["full"] else SOUND_GAP
            if heard is not None and at - heard < least:
                raise M.MotionError("%s has a sound only %.1f seconds after the one before it. Leave at least %g, or take one "
                                    "out: a sound that marks everything marks nothing." % (_name(b), at - heard, least))
            heard = at
            notes.append("Graphic %d has the sound \"%s\" on \"%s\"." % (b["n"], e["name"], e["cue"]))
        if b["layout"] == "over":
            row["stage"], row["keep_clear"] = _over(b, _faces_during(b, source, shape), shape, framing, stage,
                                                    V.mirror_allowed(brand))
        elif b["layout"] == "split":
            row["window"] = _window(_faces_during(b, source, shape), shape, framing, stage[3], fills=row.get("speaks", False))
            row["stage"] = [stage[0], stage[1], stage[2], overlays.SPLIT_TOP - overlays.GAP]
            row["keep_clear"] = [0, overlays.SPLIT_TOP + 2, overlays.CANVAS_W, overlays.CANVAS_H]
            if not row["window"]:
                notes.append("Graphic %d is shown without the speaker: under it, above the captions, their face would be too "
                             "small to see." % b["n"])
        elif b["layout"] == "rect":
            frame = list(b["design"].get("window") or RECT)
            row["window"] = _window(_faces_during(b, source, shape), shape, framing, stage[3], frame, row.get("speaks", False))
            if not row["window"]:
                raise M.MotionError("%s frames the speaker, and their face would be too small in that frame. Make the frame "
                                    "larger, or use \"screen\"." % _name(b))
            row["window"]["frame"] = frame
            row["stage"] = [stage[0], stage[1], stage[2], min(stage[3], frame[1] - overlays.GAP)]
        beats.append(row)
    planned = {"made_from": _made_from(brand, design, source), "opens": opens, "beats": beats}
    if design["full"]:
        planned["full"] = True
    if design["punches"]:
        planned["punches"] = [dict(p, crop=[V.crop_for(shape, "fullbleed", framing, p["zoom"])[k] for k in "xywh"])
                              for p in design["punches"]]
    return dict(planned, seal=_seal(planned, framing), notes=notes + design["dropped"])


def standing(brand, recording, clip, report):
    """Why a planned clip may not be made or used as far as its graphics go, in plain words, or "".
    A clip with no design, and one a person asked for without it, always get ""."""
    if not clip.get("motion") and (clip.get("plain") or not has_design(brand, recording, clip["id"])):
        return ""
    brand = as_brand(brand)
    why, design = _planned_design(brand, recording, clip, report)
    return why or _unapproved(brand, recording, clip, design)


def _planned_design(brand, recording, clip, report):
    """(why the planned graphics are not the ones written now, the design as `read` gives it)."""
    planned = clip.get("motion")
    if not planned:
        return ("Graphics were written for %s after its versions were planned. Plan it again to use them, or plan it with "
                "--plain if the person wants it without them." % clip["id"]), None
    if not has_design(brand, recording, clip["id"]):
        return "The graphics that were planned for %s are not there any more. Plan it again." % clip["id"], None
    if planned["seal"] != _seal(planned, clip["framing"]):
        return "The plan for the graphics of %s was changed after it was made. Plan it again." % clip["id"], None
    source = V.resolve(brand, recording, clip["source"]["file"])
    if not source:
        return "The clip that %s is made from cannot be found any more." % clip["id"], None
    try:
        design = read(brand, recording, report, clip["id"])
        now = _made_from(brand, design, source)
    except VideoError as e:
        return "The graphics of %s cannot be used as they are: %s" % (clip["id"], e), None
    if now != planned["made_from"]:
        return ("The graphics of %s, or the words or footage they belong to, have changed since its versions were planned. "
                "Plan it again." % clip["id"]), None
    return "", design


def _kept_file(brand, recording, folder, clip_id, ending):
    return M.motion_dir(brand, recording, folder, safe_name(str(clip_id), "clip") + ending)


def _wrong_person(clip_id, design, by):
    """Why `by` may not say yes to this clip's graphics, or ""."""
    if design["gate"] != gate.HOLD:
        return ""
    who = design["sign_off_by"]
    if not who:
        return "%s is on HOLD, and the brand's settings name nobody to sign it off. Add that person first." % clip_id
    if not set(gate._name_tokens(who)) <= set(gate._name_tokens(by)):
        return "%s is on HOLD, so its graphics can only be approved by %s." % (clip_id, who)
    return ""


def _unapproved(brand, recording, clip, design):
    path, cid = _kept_file(brand, recording, "approvals", clip["id"], ".json"), clip["id"]
    if not os.path.isfile(path):
        return ("The graphics of %s have not been approved yet. Make a motion preview, show it to the person, and record "
                "their yes with motion approve." % cid)
    try:
        held = read_json(path, "The approval of clip %s's graphics" % cid)
    except VideoError as e:
        return str(e)
    if held.get("seal") != clip["motion"]["seal"]:
        return ("The graphics of %s are not the ones %s approved: something in them, or in the framing, has changed. Make a "
                "new motion preview and ask again." % (cid, held.get("by") or "a person"))
    return _wrong_person(cid, design, str(held.get("by") or ""))


# ----------------------------------------------------------------------------- filming
def _page(brand, kit, beat):
    """(the whole page one beat is filmed from, the brand's pictures it opens)."""
    html, css = M.page_parts(kit, beat["design"])
    pictures = [library.brand_image(brand, rel) for rel in free.pictures_named({"html": html, "css": css})]

    def address(match):
        return Path(library.brand_image(brand, match.group(1))).resolve().as_uri()
    html, css = free.BRAND_REF.sub(address, html), free.BRAND_REF.sub(address, css)
    if beat["layout"] == "split":                           # the speaker's part of the frame is left see-through
        css += ("\n:root{--window-top:%dpx}html,body{background:transparent !important}.canvas{background:"
                "linear-gradient(var(--ground) 0 %dpx,transparent %dpx) !important}" % ((overlays.SPLIT_TOP,) * 3))
    elif beat["layout"] == "rect":                          # and so is the frame the speaker is in, with round corners
        x, y, w, h = beat["design"].get("window") or RECT
        c = CORNER
        hole = "M%d %dh%dq%d 0 %d %dv%dq0 %d %d %dh%dq%d 0 %d %dv%dq0 %d %d %dz" % (
            x + c, y, w - 2 * c, c, c, c, h - 2 * c, c, -c, c, 2 * c - w, -c, -c, -c, 2 * c - h, -c, c, -c)
        css += ("\n:root{--window-left:%dpx;--window-top:%dpx;--window-right:%dpx;--window-bottom:%dpx}html,body{background:"
                "transparent !important}.canvas{clip-path:path(evenodd,'M0 0H%dV%dH0z%s') !important}"
                % (x, y, x + w, y + h, overlays.CANVAS_W, overlays.CANVAS_H, hole))
    return free.page(kit, filming.BEAT_SIZE, html, css), pictures


def _drawn_on(path, box):
    """Whether any frame of a filmed graphic draws anything inside `box`."""
    ff, _fp = programs()
    x0, y0, x1, y1 = box
    look = "alphaextract,crop=%d:%d:%d:%d,scale=ceil(iw/4):ceil(ih/4):flags=area,format=gray" % (x1 - x0, y1 - y0, x0, y0)
    done = run([ff, "-v", "error", "-i", str(path), "-vf", look, "-f", "rawvideo", "-"],
               "look at where a graphic is see-through", binary=True)
    if not done.stdout:
        raise M.MotionError("Where a graphic is see-through could not be looked at, so it was not used.")
    return max(done.stdout) > 8


def _bare_share(info, layout):
    """How much of a graphic is drawing once its words are hidden, 0 to 1. A see-through one is judged
    on the part of the frame it takes up."""
    if layout == "screen":
        return checks.drawing_share(info["bare"])
    from PIL import Image
    with Image.open(io.BytesIO(info["bare"])) as im:
        im = im.convert("RGBA")
        box = im.getchannel("A").getbbox()
        if not box or min(box[2] - box[0], box[3] - box[1]) < 2 * checks.DRAWING_SQUARE:
            return 0.0
        held = io.BytesIO()
        im.crop(box).save(held, "PNG")
    return checks.drawing_share(held.getvalue())


def _drawn_problems(brand, design, beat, row, info, path):
    """What only the drawn picture can show. A board is built by code from words already checked: the
    numbers and letters it adds are nobody's claim, and it is words on a background on purpose."""
    out = []
    if row["keep_clear"] and _drawn_on(path, row["keep_clear"]):
        out.append("part of it is drawn below --window-top, where the speaker is" if row["layout"] == "split" else
                   "part of it is drawn over the speaker's face. Keep it above, below or to the sides")
    if beat.get("board"):
        return out
    texts, said = info["texts"], " ".join(w["word"] for w in design["words"])
    count = len([w for w in " ".join(texts).split() if any(c.isalnum() for c in w)])
    if count > M.MOST_WORDS:
        out.append("it draws %d words. The most is %d" % (count, M.MOST_WORDS))
    if texts:
        out += [p.rstrip(".") for p in M._word_problems(brand, texts, said, beat["design"].get("source"))]
        if gate.stricter(design["gate"], gate.check("\n".join(texts), design["rules"]).status) != design["gate"]:
            out.append("the words it draws make a claim the check did not see. Write them in \"screen_words\" too")
        try:
            M._brand_rules_on(brand, _name(beat), texts)
        except RenderError as e:
            out.append(str(e).rstrip("."))
    row["drawing"] = round(_bare_share(info, row["layout"]), 3)
    if row["drawing"] < DRAWN_LEAST:
        out.append("with its words hidden almost nothing is left. Draw the idea, not a card with words on it")
    return out


def film(brand, recording, clip, report, say=None):
    """The planned graphics of one clip as files: its beats, each with "file" (a see-through video),
    "still" (its last picture) and "texts" (the words really drawn). One that is still right is used
    again. A graphic that fails stops the clip and says which and why."""
    brand = as_brand(brand)
    design = read(brand, recording, report, clip["id"])
    kit, wanted = edit_rules.kit(brand), {b["n"]: b for b in design["beats"]}
    folder, stem = M.motion_dir(brand, recording, "films"), safe_name(str(clip["id"]), "clip")
    out, missing, twins = [], [], {}
    for row in clip["motion"]["beats"]:
        beat = wanted[row["n"]]
        page, pictures = _page(brand, kit, beat)
        drawn = {k: row.get(k) for k in ("layout", "seconds", "cues", "stage", "keep_clear", "board")}
        if design["full"]:
            drawn["full"] = True
        base = os.path.join(folder, "%s-%s" % (stem, _sha([drawn, page, _look_of(brand, [beat])])[:16]))
        ready = dict(row, file=base + ".mov", still=base + ".png",
                     sounds=[dict(e, file=path) for e, path in _effects(brand, beat)])
        out.append(ready)
        kept = _kept_film(base, row["seconds"])
        if kept:
            ready.update(texts=kept["texts"], drawing=kept.get("drawing"), at_once=kept.get("at_once") or [])
        elif base in twins:
            twins[base].append(ready)
        else:
            twins[base] = [ready]
            missing.append((beat, ready, base, page, free.lock_for(kit, filming.BEAT_SIZE, pictures)["allow"]))
    if missing:
        if say:
            say("%s  drawing %d graphic(s)" % (clip["id"], len(missing)))
        def draw(some):                                     # each with a browser of its own: one browser draws one graphic at a time
            with Renderer() as renderer:
                for beat, row, base, page, allow in some:
                    row["texts"] = _film_one(renderer, brand, design, beat, row, base, page, allow)

        hands = min(SAVING_AT_ONCE, len(missing))
        try:
            several(draw, [missing[n::hands] for n in range(hands)], hands)
        except RenderError as e:
            raise M.MotionError(str(e))
        for first, *others in twins.values():
            for row in others:
                row.update({k: first.get(k) for k in ("texts", "drawing", "at_once")})
    if design["full"]:
        title = str(clip.get("on_screen_text") or "")
        if not set(tokens_of(title, keep_numbers=True)) <= set(tokens_of(" ".join(out[0]["at_once"]), keep_numbers=True)):
            raise M.MotionError("The title (\"%s\") is not all on screen in the first %.1f seconds. Show every word of it from the "
                                "first frame: colour or size can still change as it is said." % (title, filming.AT_ONCE))
    _clear_old(folder, stem, {os.path.basename(r["file"])[:-4] for r in out})
    return out


def _kept_film(base, seconds):
    """The record of a film made earlier, or None when it has to be made again: a part of it is missing, or is
    not the file that passed the checks."""
    if not (os.path.isfile(base + ".json") and os.path.isfile(base + ".png") and usable_part(base + ".mov", seconds, 0.05)):
        return None
    kept = read_json(base + ".json", "The record of a filmed graphic")
    return kept if kept.get("files") == [V.sha256_of(base + end) for end in (".mov", ".png")] else None


def _film_one(renderer, brand, design, beat, row, base, page, allow):
    try:
        info = renderer.beat(page, base + ".mov", row["layout"], row["stage"], row["cues"], row["seconds"], allow=allow,
                             board=bool(beat.get("board")), spoken=design["full"] and not beat.get("board"), label=_name(beat))
    except RenderError as e:
        raise M.MotionError("%s Its words have the room from %d to %d pixels across and %d to %d down, given to the page as "
                            "the --stage values." % (e, row["stage"][0], row["stage"][2], row["stage"][1], row["stage"][3]))
    problems = _drawn_problems(brand, design, beat, row, info, base + ".mov")
    if problems:
        os.remove(base + ".mov")
        raise M.MotionError("%s: %s." % (_name(beat), ". Also: ".join(problems)))
    with open(base + ".png", "wb") as f:
        f.write(info["still"])
    row["at_once"] = info["at_once"]
    write_json_atomic(base + ".json", {"texts": info["texts"], "drawing": row.get("drawing"), "at_once": info["at_once"],      # last: without it, made again
                                       "files": [V.sha256_of(base + end) for end in (".mov", ".png")]})
    return info["texts"]


def _clear_old(folder, stem, keep):
    """Films of this clip that nothing uses any more. They are large, and only ever made by `film`."""
    ours = re.compile(re.escape(stem) + r"-[0-9a-f]{16}\.(?:mov|png|json)$")
    for name in os.listdir(folder) if os.path.isdir(folder) else ():
        if ours.match(name) and os.path.splitext(name)[0] not in keep:
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass                                        # open in another program: it only takes up room


def on_version(films, recipe, length):
    """The filmed graphics on one version's own clock."""
    return M.on_version(films, recipe, length)

# ----------------------------------------------------------------------------- does it look like another clip?
def _row(recording, clip_id, body, still, here):
    return {"clip": clip_id if recording == here else "%s from '%s'" % (clip_id, recording),
            "body": "%s/%s" % (recording, body), "file": still}


def _kept_rows(brand, folder, here, only=None):
    """{(recording, clip id): row} of the main pictures kept in every recording's `folder` ("approvals" or
    "previews"). One that cannot be read stays in the list, so that it is reported and never passed over."""
    out, root = {}, brand.path("Output", "video")
    for recording in [only] if only else sorted(os.listdir(root)) if os.path.isdir(root) else []:
        where = os.path.join(root, recording, "motion", folder)
        for name in sorted(os.listdir(where)) if os.path.isdir(where) else []:
            if not name.endswith(".json"):
                continue
            cid, body = name[:-len(".json")], "?"
            try:
                body = read_json(os.path.join(where, name), "A kept picture").get("body")
            except VideoError:
                pass
            out[(recording, cid.upper())] = _row(recording, cid, body, os.path.join(where, cid + ".png"), here)
    return out


def _too_alike(row, others):
    """(reasons to stop, notes) for one clip's main picture beside every other clip's."""
    others = [o for o in others if o["body"] != row["body"]]
    found = M.lookalikes([row], others)
    # Its last line says that no two were compared. Before that come the pictures that could not be opened.
    unread = found["not_compared"] if found["compared"] else found["not_compared"][:-1]
    notes = found["notes"]
    if not others:                                          # said, and not a fault of this clip: a person's yes settles it
        notes = notes + ["There is no other clip to compare %s with yet, so nobody has checked whether it looks like one."
                         % row["clip"]]
    return found["must_fix"] + unread, notes


# ----------------------------------------------------------------------------- preview
def _mark(word, said, fact):
    """Where one word on screen comes from, for the person."""
    numbers, tokens = spoken_numbers(word), set(tokens_of(word, keep_numbers=True))
    for text, mark in ((said, "said"), (fact, "from your facts")):
        if numbers and numbers <= spoken_numbers(text) or not numbers and tokens <= set(tokens_of(text, keep_numbers=True)):
            return mark
    return "new"


def _word_list(brand, design, films):
    """[(graphic number, word, "said", "from your facts" or "new")] for every word drawn."""
    said, wanted = " ".join(w["word"] for w in design["words"]), {b["n"]: b["design"] for b in design["beats"]}
    facts = {"fact:%s" % f["id"]: f["claim"] for f in grounding.load_facts(brand)[0]}
    out = []
    for row in films:
        beat = wanted[row["n"]]
        texts = M.shown_texts(beat) if "board" in beat else row["texts"]
        fact = facts.get(str(beat.get("source") or ""), "")
        out += [(row["n"], word, _mark(word, said, fact)) for word in " ".join(texts).split() if any(c.isalnum() for c in word)]
    return out


def _picture_notes(brand, design, films):
    """Which stock or generated pictures the graphics use, and any person shown beside a claim."""
    beats, drawn = [b["design"] for b in design["beats"]], {r["n"]: r["texts"] for r in films}
    texts = [drawn[b["n"]] for b in design["beats"]]
    claims = [{"checked": bool(t) and grounding.check_drawn_text(brand, t, b.get("source"))} for t, b in zip(texts, beats)]
    return free.picture_notes(brand, ["Graphic %d" % b["n"] for b in design["beats"]],
                              free.images_used(brand, {"slides": beats}), claims, texts) + [
        "Graphic %d draws little besides its words. Does the picture show the idea with them covered?" % r["n"]
        for r in films if r.get("drawing") is not None and r["drawing"] < free.WORDS_ONLY_BELOW]


def _storyboard(look, video, graphics, out_path):
    """Each graphic at the end of its moment, on the real footage, side by side on one sheet."""
    from PIL import Image, ImageDraw
    w, h, gap, line = 360, 640, 24, 48
    across = min(4, len(graphics))
    down = (len(graphics) + across - 1) // across
    sheet = Image.new("RGB", (gap + across * (w + gap), gap + down * (h + line + gap)), (255, 255, 255))
    pen, font = ImageDraw.Draw(sheet), look.faces.get("body", 28, 600)
    for i, g in enumerate(graphics):
        frame = V.grab_frame(video, g["end"] - 0.06)
        if frame is None:
            raise M.MotionError("The picture sheet could not be made: graphic %d could not be read from the video." % g["n"])
        x, y = gap + (i % across) * (w + gap), gap + (i // across) * (h + line + gap)
        sheet.paste(frame.resize((w, h), Image.LANCZOS), (x, y))
        pen.text((x, y + h + 8), "%d.  %s to %s" % (g["n"], fmt_ts(g["start"]), fmt_ts(g["end"])), font=font, fill=(20, 20, 20))
    working = out_path + ".part.png"
    sheet.save(working)
    replace_patiently(working, out_path)


def _chosen(manifest, clip_ids):
    known = {str(c["id"]).upper(): c for c in manifest["clips"]}
    if not clip_ids:
        return [c for c in manifest["clips"] if c.get("motion")]
    missing = [c for c in clip_ids if c.upper() not in known]
    if missing:
        raise M.MotionError("The plan has no clip called %s. Plan its versions first; if it was left out of the plan, planning "
                            "says why." % ", ".join(missing))
    return [known[c] for c in dict.fromkeys(c.upper() for c in clip_ids)]


def preview(brand, recording, clip_ids=None, say=None):
    """Make what a person looks at before saying yes. {"ready": [{clip, video, sheet, words, placements, notes,
    sign_off_by}], "refused": [{clip, why}]}. All the clips are drawn first, because two that look alike are
    refused before anything is offered. One that fails never stops the others."""
    say = say or (lambda _t: None)
    brand = as_brand(brand)
    manifest = V.load_manifest(brand, recording)
    report, _folder, _kind = V.load_report(brand, recording, manifest.get("made_from") or "auto")
    transcript = Transcript.load(brand, recording)
    policy, look, ff = V.speaker_policy(brand, transcript, report), overlays.look_for(brand), programs()[0]
    ready, refused, drawn = [], [], []
    clips = _chosen(manifest, clip_ids)
    if not clips:
        raise M.MotionError("No clip in the plan has designed graphics, so there is nothing to look at. Write them, then "
                            "plan the versions again.")
    # Whatever was looked at before is, from here on, nobody's to approve.
    for clip in clips:
        old = _kept_file(brand, recording, "previews", clip["id"], ".json")
        if os.path.isfile(old):
            os.remove(old)
        try:
            why, design = _planned_design(brand, recording, clip, report)
            if why:
                raise M.MotionError(why)
            drawn.append((clip, design, film(brand, recording, clip, report, say)))
        except VideoError as e:
            refused.append({"clip": clip["id"], "why": str(e)})

    rows = _kept_rows(brand, "previews", recording, only=recording)
    rows.update(_kept_rows(brand, "approvals", recording))
    for clip, _design, films in drawn:
        rows[(recording, str(clip["id"]).upper())] = _row(recording, str(clip["id"]), clip["report_entry"].get("body"),
                                                          M.main_beat(films)["still"], recording)
    for clip, design, films in drawn:
        cid = str(clip["id"])
        here = (recording, cid.upper())
        scratch = tempfile.mkdtemp(prefix="smf-preview-")
        try:
            stop, notes = _too_alike(rows[here], [r for key, r in rows.items() if key != here])
            if stop:
                raise M.MotionError(" ".join(stop))
            say("%s  making the preview" % cid)
            v, footage = clip["versions"][0], V._footage(brand, recording, manifest, clip, transcript, policy)
            graphics = on_version(films, v["recipe"], footage[2])
            clean = os.path.join(scratch, "clean.mp4")
            video, sheet = (_kept_file(brand, recording, "previews", cid, end) for end in (".preview.mp4", ".storyboard.png"))
            # Once without the stamp: it proves the graphics are in the pixels, and the picture sheet comes from it.
            for made in several(lambda one: V._render_one(brand, ff, clip, v, *footage, look=look, final=one[0], as_preview=one[1], signed="",
                                                          keep_scratch=False, graphics=graphics), ((clean, False), (video, True)), SAVING_AT_ONCE):
                if made["status"] != "ok":
                    raise M.MotionError("The preview could not be made: %s." % made["why"].rstrip("."))
            if design["full"]:
                still, at = V.stillest(clean)
                most = edit_rules.rules(brand)["still_most"]
                if still > most:
                    raise M.MotionError("Nothing moves for %.1f seconds from %s, and this brand's videos never stand still for more "
                                        "than %g. Keep something moving there." % (still, fmt_ts(at), most))
            _storyboard(look, clean, graphics, sheet)
            shutil.copyfile(rows[here]["file"], _kept_file(brand, recording, "previews", cid, ".png"))
            words = _word_list(brand, design, films)
            row = {"clip": cid, "video": locate(brand, video), "sheet": locate(brand, sheet), "words": words,
                   "placements": design["placements"], "sign_off_by": design["sign_off_by"] if design["gate"] == gate.HOLD else "",
                   "notes": clip["motion"]["notes"] + notes + _picture_notes(brand, design, films)}
            write_json_atomic(_kept_file(brand, recording, "previews", cid, ".json"),
                              {"schema": 1, "clip": cid, "body": clip["report_entry"].get("body"),
                               "seal": clip["motion"]["seal"], "video_sha256": V.sha256_of(video),
                               "made_at": time.strftime("%Y-%m-%d %H:%M:%S"), "words": words,
                               "placements": design["placements"]})
            ready.append(row)
        except VideoError as e:
            refused.append({"clip": cid, "why": str(e)})
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    return {"ready": ready, "refused": refused}


# ----------------------------------------------------------------------------- a person's yes
def approve(brand, recording, clip_ids, by):
    """Record that `by` said yes to the previews of these clips. {"approved": [ids], "refused": [{clip, why}]}."""
    brand, by = as_brand(brand), " ".join(str(by or "").split())
    if not gate._name_tokens(by):
        raise M.MotionError("Say who approved these graphics, by name. Only a person who has looked at the preview can.")
    if not clip_ids:
        raise M.MotionError("Say which clips were approved, for example --clip A1.")
    manifest = V.load_manifest(brand, recording)
    report, _folder, _kind = V.load_report(brand, recording, manifest.get("made_from") or "auto")
    done, refused = [], []
    for clip in _chosen(manifest, clip_ids):
        cid, body = str(clip["id"]), clip["report_entry"].get("body")
        record, video, still = (_kept_file(brand, recording, "previews", cid, end) for end in (".json", ".preview.mp4", ".png"))
        try:
            why, design = _planned_design(brand, recording, clip, report)
            if not why and not os.path.isfile(record):
                why = "%s has no finished preview, so nobody can have looked at it. Make the preview first." % cid
            if why:
                raise M.MotionError(why)
            seen = read_json(record, "The preview's record")
            if seen.get("seal") != clip["motion"]["seal"] or not os.path.isfile(video) \
                    or V.sha256_of(video) != seen.get("video_sha256"):
                raise M.MotionError("%s has changed since its preview was made. Make a new preview and show that one." % cid)
            others = _kept_rows(brand, "approvals", recording)      # one may have been approved since the preview was made
            others.pop((recording, cid.upper()), None)
            stop, _notes = _too_alike(_row(recording, cid, body, still, recording), list(others.values()))
            why = _wrong_person(cid, design, by) or " ".join(stop)
            if why:
                raise M.MotionError(why)
            kept = _kept_file(brand, recording, "approvals", cid, ".png")
            os.makedirs(os.path.dirname(kept), exist_ok=True)
            shutil.copyfile(still, kept)                    # later clips are compared with it, whatever happens to the films
            write_json_atomic(_kept_file(brand, recording, "approvals", cid, ".json"),
                              {"schema": 1, "clip": cid, "body": body, "seal": seen["seal"], "by": by,
                               "at": time.strftime("%Y-%m-%d %H:%M:%S")})
            done.append(cid)
        except VideoError as e:
            refused.append({"clip": cid, "why": str(e)})
    return {"approved": done, "refused": refused}
