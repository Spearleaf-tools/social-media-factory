"""thumbnail.py - a thumbnail as a three-second read, drawn in the brand's colours, checked small.

A thumbnail is seen for a moment, at the size of a postage stamp, beside a dozen others. So it
holds ONE subject (one face or one object), THREE TO FIVE WORDS at most, and ONE contrast. It is
drawn at 1280x720 by the Factory's own picture renderer: the brand's colours, the fonts that ship
with the Factory (or the brand's own), offline, with text that is made to fit.

A spec is a small dict (save it as JSON and a person can edit it):

    {"name": "a", "layout": "photo-right", "text": "Looked ready.\\nWas not.", "accent": "not",
     "photo": "Brand/brand-kit/photos/dense-loaf.jpg", "ground": "bold"}

LAYOUTS
    words         the words alone, as large as they will go
    photo-right   words on the left, the brand's photo filling the right
    photo-left    the mirror of it
    photo-full    the brand's photo edge to edge, darkened on one side, words over the dark side
    versus        two halves, a word or two on each, an optional photo behind each
    number        one very large number and up to four words. The number must trace to the
                  brand's facts, like any number a viewer can read
    scene         a made scene edge to edge, words over the side it leaves empty. The scene is
                  made first with `make_scene`, and never holds a person
    presenter     the person who presents, cut out of their own real photo and placed large, with
                  one prop, over a plain colour or a made `background` scene
    presenter-scene   a made picture that shows the presenter, edge to edge. Only with their
                  recorded yes. Both rules, and the cut-out, are in presenter.py

THE PRESENTER LAYOUTS take these as well:

    {"name": "a", "layout": "presenter", "text": "Looked ready.\\nWas not.", "accent": "not",
     "photo": "<the cut-out>", "side": "right", "zoom": 1.2, "prop": "<a picture of one object>",
     "protect": {"face": [860, 60, 260, 330], "prop": [650, 420, 250, 260]}}

`protect` holds what the words may never touch, as [left, top, width, height] on the 1280x720
picture. Whoever LOOKED at the picture writes it, from the grid copy that is saved for this
(`thumb-<name>-grid.png`). Until the face and the prop are both marked, the thumbnail fails.

`ground` picks the background from the brand's own colours: bold (its headline colour, words
reversed), main, soft, accent or black. `face` is `poster` (condensed capitals, the default) or
`display`. `focus` says which part of a photo to keep when it is cropped: top, centre, bottom,
left or right.

PHOTOS COME FROM THE BRAND'S OWN FOLDER
A photo is only ever a file in the brand kit's photos folder. It is used as it is; only the
`presenter` layout needs a cut-out. That folder may hold the brand's own photos, stock photos filed
there, and images generated for the brand at the person's request (smf/studio/render/library.py
records which is which). Nothing is generated or fetched here. A brand with no photos uses
`words`, `versus` or `number`, which need none.

THE SMALL-SIZE CHECK
Every drawn thumbnail is also saved at 320 pixels wide, which is about how it is met in a feed,
and measured there, from the pixels: how strongly the words stand out from what is behind them
(a contrast of at least 4.5 to 1), and how tall the smallest line of words is (at least 12
pixels). A thumbnail that fails is still saved, so a person can see why, and is reported as
not legible with what to change. Then LOOK at the small one. The measurement catches faint and
tiny; only eyes catch confusing.

THE WORD CHECKS
Each thumbnail is drawn a second time without its words. The difference between the two pictures
is exactly where the words are, so this too is measured on the finished picture: how much of the
frame the words take up (about a third is right), and whether any of them sit on a face. Faces are
looked for by the video tools' face finder, in the copy without words, because words across a face
can hide it from the finder. Without the video tools the answer is "could not check", never "fine".

The bottom right corner is kept clear, because the platform draws the running time there, and that
is measured too.

A AND B
When two or more thumbnails pass every check they are put on one sheet, each large and at feed size
(`thumbnails-side-by-side.png`), to choose from. One that fails is left off, and cannot be chosen.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path

from smf.studio import grounding
from smf.studio.posts import file_sha256
from smf.studio.render import layout as L
from smf.studio.render import library
from smf.studio.render.engine import RenderError, Renderer
from smf.brands import contrast, replace_patiently
from smf.studio.render.kit import ensure_contrast, resolve
from smf.youtube import YouTubeError, as_brand, slugify
from smf.youtube import canvas as C
from smf.youtube import presenter as P
from smf.youtube import titles as T

SIZE = C.THUMBNAIL
SMALL_WIDTH = 320
MAX_WORDS = 5
MIN_CONTRAST = 4.5
MIN_TEXT_HEIGHT = 12            # pixels, in the 320-wide copy
FLOOR_PX = 72                   # the words are never drawn smaller than this at full size
REPORT_NAME = "thumbnails-report.json"
SHEET_NAME = "thumbnails-side-by-side.png"

PRESENTER = ("presenter", "presenter-scene")
LAYOUTS = ("words", "photo-right", "photo-left", "photo-full", "versus", "number", "scene") + PRESENTER
GROUNDS = ("bold", "main", "soft", "accent", "black")
FACES = ("poster", "display")
FOCUS = {"top": "center 12%", "centre": "center center", "center": "center center", "bottom": "center 88%",
         "left": "18% center", "right": "82% center"}
KEYS = {"name", "layout", "text", "accent", "photo", "ground", "face", "focus", "left", "right", "number", "source"}
PRESENTER_KEYS = {"protect"}
CUTOUT_KEYS = {"background", "prop", "side", "zoom"}
SIDE_KEYS = {"text", "photo", "focus"}

# Where the words sit, per layout: (x, y, width, height) at 1280x720. The small-size check
# measures inside these, scaled down. Every box stops short of the bottom right corner.
TEXT_BOXES = {
    "words": [(72, 56, 1136, 560)],
    "photo-right": [(64, 56, 640, 608)],
    "photo-left": [(576, 56, 640, 540)],
    "photo-full": [(64, 56, 600, 608)],
    "versus": [(40, 190, 510, 410), (730, 190, 510, 410)],
    "number": [(72, 40, 1136, 370), (72, 430, 1000, 230)],
    "scene": [(48, 48, 656, 624)],
    "presenter": [(40, 36, 610, 648)],
    "presenter-left": [(640, 28, 604, 604)],               # the person on the left: words stop above the running time
    "presenter-scene": [(40, 36, 640, 648)],
}
# In `photo-full` the photo fills everything to the right of the words and fades into the
# background beneath them, so a subject in the middle of the photo stays in view.
PHOTO_BOXES = {"photo-right": (768, 0, 512, 720), "photo-left": (0, 0, 512, 720), "photo-full": (400, 0, 880, 720),
               "scene": (0, 0, 1280, 720), "presenter-scene": (0, 0, 1280, 720)}
PERSON = {"right": 990, "left": 290}                        # the middle of the cut-out person, across the frame
PROP_BOXES = {"right": (650, 400, 270, 300), "left": (360, 400, 270, 300)}
CLOCK = (1100, 640, 180, 80)                                # where the platform draws the running time
TARGET_CONTRAST = MIN_CONTRAST + 0.4       # aimed a little high: soft edges cost some contrast when shrunk

# The share of the frame the words take up, as a tight rectangle round each block of words. About a
# third is the aim. Under a quarter they are lost at the size of a stamp; over 45 in a hundred they
# crowd out the picture they are there to finish (so the most only counts where there is a picture).
MIN_WORDS_SHARE = 0.25
MAX_WORDS_SHARE = 0.45
PRESENTER_WORDS_SHARE = 1 / 3.0  # with a person and a prop beside them, smaller words are lost
MIN_FACE_HEIGHT = 170           # of 720: a face smaller than this says nothing at the size of a stamp
WORD_PIXEL = 24                 # how far a pixel must change, of 255, to count as part of a word

# Sent after the person's own description, every time. The left 55 in a hundred is the `scene` text box.
SCENE_RULES = (
    "This is the background of a video thumbnail. Put the one main object large on the right side. Leave the left "
    "55 percent of the frame empty: only plain, soft, out-of-focus background there, because words are added later. "
    "Keep everything that matters away from the top and bottom edges, which are trimmed. "
    "There is nobody in this picture: no people, no faces, no hands, no figures, and no photo, painting, statue or "
    "screen that shows a person. Never show a real person, living or dead, even if one is named above. "
    "No words, letters, numbers, logos or brand marks.")
# The same picture when the presenter's own cut-out will stand on the right of it.
BACKDROP_RULES = SCENE_RULES.replace(
    "Put the one main object large on the right side.",
    "Put the one main object large, low, and just right of the middle. Keep the right third plain and out of focus: "
    "something else is placed there later.")
_PEOPLE = re.compile(r"(?<![\w-])(me|myself|us|person|people|m[ae]n|wom[ae]n|boys?|girls?|child|children|kids?|bab(?:y|ies)|"
                     r"owners?|founders?|customers?|clients?|patients?|staff|team|crowd|family|portraits?|selfie|hands?)(?![\w-])", re.I)

CSS = """
.scrim{position:absolute;inset:0;}
.edge{position:absolute;left:0;top:0;bottom:0;width:14px;background:var(--accent);}
.half{position:absolute;top:0;bottom:0;width:640px;overflow:hidden;}
.half.one{left:0;background:var(--bg);}
.half.two{left:640px;background:var(--panel);}
.divide{position:absolute;left:634px;top:0;bottom:0;width:12px;background:var(--accent);}
.badge{position:absolute;left:575px;top:295px;width:130px;height:130px;border:10px solid var(--bg);
  border-radius:50%;background:var(--accent);
  color:var(--pill-fg);display:flex;align-items:center;justify-content:center;font-family:"smf-poster",sans-serif;
  font-size:64px;text-transform:uppercase;line-height:1;}
.big{font-family:"smf-display",sans-serif;font-weight:800;letter-spacing:-0.05em;line-height:.92;
  font-variant-numeric:tabular-nums;color:var(--number);white-space:nowrap;}
.disp{font-family:"smf-display",sans-serif;font-weight:800;letter-spacing:-0.035em;line-height:1.0;color:var(--head);
  text-wrap:balance;}
.disp .mark{color:var(--accent);}
.line{white-space:nowrap;line-height:1;}
.person{position:absolute;top:28px;max-width:none;transform:translateX(-50%);filter:drop-shadow(3px 0 0 var(--head))
  drop-shadow(-3px 0 0 var(--head)) drop-shadow(0 -3px 0 var(--head));}
.prop{position:absolute;object-fit:contain;object-position:center bottom;filter:drop-shadow(0 6px 14px rgba(0,0,0,.45));}
"""
NO_WORDS = ".box *{color:transparent !important;}"      # the same page with only its words taken away


def _words(*parts):
    return sum(len(re.findall(r"\S+", str(p or ""))) for p in parts)


def _side_of(spec, side):
    """One side of a 'versus' thumbnail as a group of settings. A side written as plain words is
    reported by the check; everywhere else it is simply treated as empty rather than crashing."""
    part = (spec or {}).get(side)
    return part if isinstance(part, dict) else {}


def text_boxes(spec):
    layout = spec["layout"]
    return TEXT_BOXES["presenter-left" if layout == "presenter" and spec.get("side") == "left" else layout]


def all_text(spec):
    bits = [spec.get("text"), spec.get("number")]
    bits += [_side_of(spec, side).get("text") for side in ("left", "right")]
    return " ".join(str(b) for b in bits if b)


# ----------------------------------------------------------------------------- a made scene
def scene_request(brand, description, beside_person=False):
    """The exact words that would be sent for a made scene. Refuses a description that asks for a
    person, before anything is spent: a real person only ever comes from the brand's own photo."""
    brand = as_brand(brand)
    text = " ".join(str(description or "").split()).rstrip(".")
    if not text:
        raise YouTubeError("Say what the scene should show: one object or place, and the light.")
    names = [i.get("display_name") for i in brand.data["identities"] if i.get("kind") == "person"]
    names += (brand.data.get("video") or {}).get("host_names") or []
    found = _PEOPLE.search(text)
    named = [n for n in names if n and (re.search(r"\b%s\b" % re.escape(n), text, re.I) or any(
        len(part) > 2 and re.search(r"\b%s\b" % re.escape(part), text) for part in n.split()))]
    if found or named:
        raise YouTubeError("A made scene never shows a person, and this description mentions '%s'. Nothing was made or "
                           "spent. Describe the object or the place only (the request already says nobody is in it). To "
                           "show the presenter, use their own photo (the presenter, photo-right, photo-left or "
                           "photo-full layout)."
                           % (named[0] if named else found.group(0)))
    return "%s. %s" % (text, BACKDROP_RULES if beside_person else SCENE_RULES)


def make_scene(brand, description, confirm=False, beside_person=False):
    """Make one background scene through the Factory's one image road (smf/studio/render/imagegen.py):
    the price and the exact request first, nothing spent without confirm=True, a record saved
    beside the picture. Returns its path, for "photo" in a `scene` thumbnail, or with
    `beside_person` for "background" in a `presenter` one."""
    from smf.studio.render import imagegen
    brand = as_brand(brand)
    return imagegen.generate(brand, scene_request(brand, description, beside_person), shape="wide", shows_person=False, confirm=confirm)


def _picture_records(brand, spec):
    """Where each picture on this thumbnail came from, from the record beside it."""
    rels = [spec.get(key) for key in ("photo", "background", "prop")] + [_side_of(spec, side).get("photo") for side in ("left", "right")]
    return [library.read_record(C.brand_picture(brand, rel)) for rel in rels if rel]


# ----------------------------------------------------------------------------- checking a spec
def _presenter_problems(brand, spec):
    """What is wrong with the settings only the two presenter layouts have."""
    out = []
    if spec["layout"] == "presenter":
        if spec.get("side") not in (None, "left", "right"):
            out.append("The person stands on the left or on the right.")
        zoom = spec.get("zoom", 1)
        if isinstance(zoom, bool) or not isinstance(zoom, (int, float)) or not 1 <= zoom <= 4:
            out.append("'zoom' is a number from 1 to 4 (1 shows the whole cut-out, more brings the face closer).")
        for key, says in (("background", "background"), ("prop", "prop")):
            if not spec.get(key):
                continue
            try:
                record = library.read_record(C.brand_picture(brand, spec[key], says))
            except YouTubeError as e:
                out.append(str(e))
                continue
            if key == "background" and (record["source"] != "generated" or record["shows_person"] is not False):
                out.append("The background is a scene made for a thumbnail, with nobody in it. A real place behind a cut-out "
                           "person would say they were there. Leave it out for a plain colour.")
            elif key == "prop" and (record["shows_person"] is True or record.get("presenter")):
                out.append("The prop is one object, never a person.")
    protect = spec.get("protect")
    if protect is not None:
        if not isinstance(protect, dict):
            return out + ["'protect' is a group of boxes, each with a name: face, prop."]
        for name, box in protect.items():
            numbers = isinstance(box, (list, tuple)) and len(box) == 4 and all(
                isinstance(v, (int, float)) and not isinstance(v, bool) for v in box)
            if not numbers or min(box) < 0 or min(box[2:]) < 20 or box[0] + box[2] > SIZE[0] or box[1] + box[3] > SIZE[1]:
                out.append("The box round the %s must be [left, top, width, height], inside a picture of 1280 by 720." % name)
    return out


def validate_spec(brand, spec, proof_ids=()):
    """Problems with one thumbnail spec, as plain sentences. An empty list means it can be drawn."""
    brand = as_brand(brand)
    if not isinstance(spec, dict):
        return ["A thumbnail is described by a group of settings (layout, text and so on)."]
    problems = []
    layout = spec.get("layout")
    if layout not in LAYOUTS:
        return ["'%s' is not a thumbnail layout. Choose from: %s." % (layout, ", ".join(LAYOUTS))]
    known = KEYS | (PRESENTER_KEYS if layout in PRESENTER else set()) | (CUTOUT_KEYS if layout == "presenter" else set())
    for key in sorted(set(spec) - known):
        problems.append("'%s' is not a thumbnail setting. The settings are: %s." % (key, ", ".join(sorted(known))))
    if layout in PRESENTER:
        problems += _presenter_problems(brand, spec)
    if spec.get("ground") not in (None,) + GROUNDS:
        problems.append("The background is one of: %s." % ", ".join(GROUNDS))
    if spec.get("face") not in (None,) + FACES:
        problems.append("The lettering is one of: %s." % ", ".join(FACES))
    if spec.get("focus") not in (None,) + tuple(FOCUS):
        problems.append("The part of the photo to keep is one of: top, centre, bottom, left, right.")

    if layout == "versus":
        for side in ("left", "right"):
            part = spec.get(side)
            if not isinstance(part, dict) or not str(part.get("text") or "").strip():
                problems.append("A 'versus' thumbnail needs a word or two on the %s side." % side)
                continue
            for key in sorted(set(part) - SIDE_KEYS):
                problems.append("'%s' is not a setting for one side. A side takes: %s." % (key, ", ".join(sorted(SIDE_KEYS))))
        if spec.get("text"):
            problems.append("A 'versus' thumbnail has its words on the two sides, not in 'text'.")
    elif layout == "number":
        if not str(spec.get("number") or "").strip():
            problems.append("A 'number' thumbnail needs the number.")
        elif len(str(spec["number"]).strip()) > 7:
            problems.append("The number is %d characters. At most 7 read at a glance (for example 18h, 72%%, 4,420)."
                            % len(str(spec["number"]).strip()))
    elif not str(spec.get("text") or "").strip() and layout in ("words", "scene") + PRESENTER:
        problems.append("A '%s' thumbnail needs its words." % layout)

    # A side written as plain words instead of a group of settings has already been reported
    # above; it must not crash the check on the way past.
    count = _words(spec.get("text"), *[_side_of(spec, s).get("text") for s in ("left", "right")])
    if count > MAX_WORDS:
        problems.append("There are %d words. A thumbnail is read in under three seconds at the size of a stamp: "
                        "%d words at most. The title carries the rest." % (count, MAX_WORDS))
    if str(spec.get("text") or "").count("\n") > 2:
        problems.append("The words are on %d lines. Three lines at most." % (str(spec["text"]).count("\n") + 1))

    needs_photo = layout in PHOTO_BOXES or layout == "presenter"
    if layout == "scene" and not spec.get("photo"):
        problems.append("The 'scene' layout needs a made scene. Make one first (its price is shown before anything is "
                        "spent), then name it as the photo.")
    elif layout in PRESENTER and not spec.get("photo"):
        problems.append("The '%s' layout needs a picture of the presenter: %s." % (
            layout, "their own photo, cut out" if layout == "presenter" else "one made for it, after they have said yes"))
    elif needs_photo and not spec.get("photo"):
        problems.append("The '%s' layout needs one of %s's own photos (from its brand kit's photos folder). With no "
                        "photo, use 'words', 'versus' or 'number'." % (layout, brand.name))
    photos = [("photo", spec.get("photo"))] + [("%s photo" % s, _side_of(spec, s).get("photo")) for s in ("left", "right")
                                               if isinstance(spec.get(s), dict)]
    for what, rel in photos:
        if rel:
            try:
                C.brand_picture(brand, rel, what)
            except YouTubeError as e:
                problems.append(str(e))
            else:
                try:
                    why = P.photo_problem(brand, layout, rel)
                except YouTubeError as e:
                    why = str(e)
                if why:
                    problems.append(why)
                elif layout == "scene" and any(r["source"] != "generated" or r["shows_person"] is not False
                                             for r in _picture_records(brand, {"photo": rel})):
                    problems.append("The 'scene' layout only takes a scene made for it, with nobody in it. For a photo, "
                                    "or a picture of a person, use photo-right, photo-left or photo-full.")
    if spec.get("photo") and not needs_photo and layout != "versus":
        problems.append("The '%s' layout has no place for a photo. Use photo-right, photo-left or photo-full." % layout)

    text = all_text(spec)
    if text.strip():
        report = grounding.ground_draft(T.claims_only(text), brand, proof_ids=proof_ids)
        if report["ungrounded"]:
            problems.append("It shows %s, which does not trace to anything in %s's facts, research or linked proof. "
                            "A number on a thumbnail is a claim like any other." % (", ".join(report["ungrounded"]), brand.name))
        found, _warnings = T.brand_findings(brand, text)
        problems.extend(found)
    return problems


def advice(spec, title=""):
    """Warnings that do not stop a thumbnail being drawn."""
    out = []
    mine = set(re.findall(r"[a-z0-9']+", all_text(spec).lower()))
    theirs = set(re.findall(r"[a-z0-9']+", str(title or "").lower()))
    small = {"the", "a", "an", "and", "or", "of", "to", "in", "is", "it", "my", "your", "for", "vs"}
    mine, theirs = mine - small, theirs - small
    if mine and theirs and len(mine & theirs) >= max(2, int(round(len(mine) * 0.6))):
        out.append("the words repeat the title. The thumbnail and the title are read together, so let the "
                   "thumbnail add something the title does not say")
    if not mine and (spec or {}).get("layout") in PHOTO_BOXES:
        out.append("there are no words, which can work when the photo says it all. Draw a version with words too, "
                   "and compare them small")
    return out


# ----------------------------------------------------------------------------- building the page
def _img(path, focus):
    return ('<img src="%s" alt="" style="object-position:%s">' % (L.esc(Path(path).as_uri()), FOCUS.get(focus or "centre")))


def _headline(spec, field, text, accent, warnings, designed, lead, group=""):
    face = spec.get("face") or "poster"
    cls = ("poster tall" if L.marked_capitals(text) else "poster") if face == "poster" else "disp"
    return L.fit(field, L.rich(text, accent, warnings, "the words"), designed, FLOOR_PX, cls, group=group, lead=lead)


def _stacked(kit, spec, rect, warnings):
    """The words as a tight stack of lines that each fill the width on their own, so a short line grows.
    That is what makes a few words cover a third of the frame."""
    from PIL import ImageFont
    lines = [line.strip() for line in str(spec["text"]).split("\n") if line.strip()]
    if spec.get("accent") and not any(str(spec["accent"]).lower() in line.lower() for line in lines):
        warnings.append("The words to highlight, '%s', are not on one line of the words, so nothing was coloured." % spec["accent"])
    poster = (spec.get("face") or "poster") == "poster"
    try:                                                    # everything per pixel of type size
        font = ImageFont.truetype(str(next(f.path for f in kit.faces if f.role == ("poster" if poster else "display"))), 100)
        wide = [font.getlength(line.upper() if poster else line) / 100 for line in lines]
        rise, drop = (v / 100 for v in font.getmetrics())
        tall = -font.getbbox("H", anchor="ls")[1] / 100
    except (OSError, StopIteration):                        # a font that cannot be measured here: a fair guess; L.fit has the last word
        wide, rise, drop, tall = [0.55 * len(line) for line in lines], 1.0, 0.3, 0.75
    x, y, w, h = rect
    sizes = [0.97 * w / each for each in wide]
    sizes = [min(size, 1.8 * min(sizes)) for size in sizes]                      # a tiny word never shouts down the rest
    step = tall + (0.1 if poster else 0.3)                  # small letters hang below the line, capitals do not
    marks = 0.34 if poster and L.marked_capitals(spec["text"]) else 0      # room above each line for what stands on it
    step += marks
    most = max(sizes)
    while step * sum(sizes) > h and most > min(sizes):      # too tall: the biggest lines give way first, so the stack stays wide
        most *= 0.98
        sizes = [min(size, max(most, min(sizes))) for size in sizes]
    sizes = [max(FLOOR_PX, int(size * min(1.0, h / (step * sum(sizes))))) for size in sizes]
    top, out = y + max(0, h - step * sum(sizes)) / 2, ""
    for i, (line, size) in enumerate(zip(lines, sizes), 1):
        name = "line %d of the words" % i
        top += marks * size
        room = (rise + drop) * 1.1 * size                   # the box holds the font's own full height; the letters are smaller
        letters_top = room / 2 + ((rise - drop) / 2 - tall) * size
        out += C.box(name, (x, round(top - letters_top), w, round(room)), L.fit(
            name, L.rich(line, spec.get("accent")), size, FLOOR_PX, ("poster" if poster else "disp") + " line"))
        top += (step - marks) * size
    return out


def build(brand, kit, spec):
    """One thumbnail spec -> a Slide the renderer can draw."""
    layout = spec["layout"]
    ground = spec.get("ground") or ("black" if layout in ("photo-full", "scene", "presenter-scene") or spec.get("background")
                                    else kit.strong())
    pal = dict(kit.palette(ground))
    # Card-sized type may use a highlight at 3 to 1. At the size of a stamp that is too faint, so
    # the highlight and the number are moved toward the headline colour until they read.
    for slot in ("accent", "number"):
        pal[slot] = ensure_contrast(pal[slot], pal["bg"], TARGET_CONTRAST, [pal["head"]])
    warnings = []
    if spec.get("accent") and contrast(pal["accent"], pal["head"]) < 1.25:
        warnings.append("On this background no second colour stays readable, so the highlighted word is drawn in the "
                        "same colour as the rest. Use the bold or main background if the highlight matters.")
    boxes, side = text_boxes(spec), spec.get("side") or "right"
    inner = ""

    if layout in PHOTO_BOXES:
        x, y, w, h = PHOTO_BOXES[layout]
        photo = C.brand_picture(brand, spec["photo"], "photo")
        inner += '<div class="photo" style="left:%dpx;top:%dpx;width:%dpx;height:%dpx;">%s</div>' % (
            x, y, w, h, _img(photo, spec.get("focus")))
        if layout == "photo-full":
            inner += ('<div class="scrim" style="background:linear-gradient(90deg,%s 0px,%s 400px,%s 580px,'
                      'transparent 820px);"></div>' % (pal["bg"], pal["bg"], _rgba(pal["bg"], .74)))
        elif layout in ("scene", "presenter-scene"):       # an even shade under the words, gone before the object
            inner += ('<div class="scrim" style="background:linear-gradient(90deg,%s 0px,%s 560px,transparent 860px);">'
                      '</div>' % (_rgba(pal["bg"], .72), _rgba(pal["bg"], .72)))
    if layout == "presenter":
        if spec.get("background"):
            inner += '<div class="photo" style="inset:0;">%s</div><div class="scrim" style="background:linear-gradient(%s,%s 0px,' \
                     '%s 560px,transparent 860px);"></div>' % (
                         _img(C.brand_picture(brand, spec["background"], "background"), None),
                         "90deg" if side == "right" else "270deg", _rgba(pal["bg"], .72), _rgba(pal["bg"], .72))
        inner += '<img class="person" src="%s" alt="" style="left:%dpx;height:%dpx;">' % (
            L.esc(C.brand_picture(brand, spec["photo"], "photo").as_uri()), PERSON[side], round(692 * spec.get("zoom", 1)))
        if spec.get("prop"):
            inner += '<img class="prop" src="%s" alt="" style="left:%dpx;top:%dpx;width:%dpx;height:%dpx;">' % (
                (L.esc(C.brand_picture(brand, spec["prop"], "prop").as_uri()),) + PROP_BOXES[side])
    if layout not in ("versus", "photo-left") + PRESENTER:            # the brand's edge: only where the left is not a photo
        inner += '<div class="edge"></div>'

    if layout == "versus":
        sides = []
        for cls, side in (("one", "left"), ("two", "right")):
            part = spec[side]
            behind = ""
            if part.get("photo"):
                behind = ('<div class="photo" style="inset:0;">%s</div><div class="scrim" style="background:%s;"></div>'
                          % (_img(C.brand_picture(brand, part["photo"], "%s photo" % side), part.get("focus")),
                             _rgba(pal["bg"], .80)))
            sides.append('<div class="half %s">%s</div>' % (cls, behind))
        inner += "".join(sides) + '<div class="divide"></div><div class="badge">vs</div>'
        for rect, side in zip(boxes, ("left", "right")):          # one group: both sides end the same size
            inner += C.box(side, rect, _headline(spec, "the %s words" % side, spec[side]["text"], spec.get("accent"),
                                                 warnings, 150, 1.8, group="versus"), "box centre")
    elif layout == "number":
        inner += C.box("number", boxes[0], L.fit("the number", L.esc(spec["number"]), 330, 150, "big"), "box")
        if spec.get("text"):
            inner += C.box("words", boxes[1], _headline(spec, "the words", spec["text"], spec.get("accent"), warnings, 110, 1.4),
                           "box top")
    elif layout in PRESENTER:
        inner += _stacked(kit, spec, boxes[0], warnings)
    elif spec.get("text"):
        inner += C.box("words", boxes[0], _headline(spec, "the words", spec["text"], spec.get("accent"), warnings,
                                                    150 if layout == "words" else 130, 2.4 if layout == "words" else 1.9))
    return L.Slide(name=file_names(spec)[0][len("thumb-"):-len(".png")], html=C.page(kit, pal, SIZE, inner, CSS), size=SIZE,
                   label="Thumbnail '%s'" % (spec.get("name") or layout), warnings=warnings), pal


def _rgba(hex_colour, alpha):
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return "rgba(%d,%d,%d,%.2f)" % (r, g, b, alpha)


# ----------------------------------------------------------------------------- the small-size check
_LINEAR = [(v / 255.0) / 12.92 if v / 255.0 <= 0.03928 else ((v / 255.0 + 0.055) / 1.055) ** 2.4 for v in range(256)]


def _luminance(rgb):
    return 0.2126 * _LINEAR[rgb[0]] + 0.7152 * _LINEAR[rgb[1]] + 0.0722 * _LINEAR[rgb[2]]


def _median(values):
    ordered = sorted(values)
    return ordered[len(ordered) // 2] if ordered else 0.0


def _split_point(lums):
    """The luminance that best separates a region into two groups (the method is the classic one
    for separating ink from paper: choose the cut that makes the two groups most different)."""
    bins = 64
    hist = [0] * bins
    for v in lums:
        hist[min(bins - 1, int(v * bins))] += 1
    total, sum_all = float(len(lums)), sum(i * h for i, h in enumerate(hist))
    best, cut, w0, sum0 = -1.0, 0, 0.0, 0.0
    for i in range(bins):
        w0 += hist[i]
        if not w0 or w0 == total:
            continue
        sum0 += i * hist[i]
        m0, m1 = sum0 / w0, (sum_all - sum0) / (total - w0)
        between = w0 * (total - w0) * (m0 - m1) ** 2
        if between > best:
            best, cut = between, i
    return (cut + 1) / float(bins)


def measure_small(png_path, boxes, small_path=None):
    """Save a 320-wide copy and measure the words inside `boxes` (given at full size).

    Returns {"contrast", "text_height", "legible", "why"}. The words are taken to be the smaller
    of the two groups of pixels in each box; what is behind them is the larger."""
    from PIL import Image

    with Image.open(png_path) as im:
        full = im.convert("RGB")
    scale = SMALL_WIDTH / float(full.size[0])
    small = full.resize((SMALL_WIDTH, int(round(full.size[1] * scale))), Image.LANCZOS)
    if small_path:
        small.save(small_path, "PNG")

    contrasts, heights = [], []
    for x, y, w, h in boxes:
        region = small.crop((int(x * scale), int(y * scale), int((x + w) * scale), int((y + h) * scale)))
        width, height = region.size
        raw = region.tobytes()                              # three bytes a pixel, row after row
        lums = [_luminance(raw[i:i + 3]) for i in range(0, len(raw), 3)]
        if not lums or max(lums) - min(lums) < 0.02:
            continue                                        # an empty box: nothing was written here
        cut = _split_point(lums)
        dark = [v for v in lums if v < cut]
        light = [v for v in lums if v >= cut]
        if not dark or not light:
            continue
        ink_is_dark = len(dark) <= len(light)
        ink, paper = (dark, light) if ink_is_dark else (light, dark)
        if len(ink) < 0.004 * len(lums):
            continue
        a, b = sorted((_median(ink), _median(paper)), reverse=True)
        contrasts.append((a + 0.05) / (b + 0.05))
        rows, need = [], max(2, int(width * 0.012))
        for r in range(height):
            row = lums[r * width:(r + 1) * width]
            rows.append(sum(1 for v in row if (v < cut) == ink_is_dark) >= need)
        run, runs = 0, []
        for r, inked in enumerate(rows + [False]):
            if inked:
                run += 1
            elif run:
                runs.append((r - run, run))                 # where this line of ink starts, and how tall it is
                run = 0
        # The dots of \u00d6 and the dot under \u1ed8 stand apart from their letters. They belong to the line they sit against.
        runs = [n for at, n in runs if n >= 4 and not any(
            tall >= 2 * n and max(top - at - n, at - top - tall) <= tall / 2 for top, tall in runs)]
        if runs:
            heights.append(min(runs))

    if not contrasts:
        return {"contrast": None, "text_height": None, "legible": True,
                "why": "There are no words on this one, so there was nothing to measure."}
    contrast, text_height = round(min(contrasts), 1), (min(heights) if heights else 0)
    reasons = []
    if contrast < MIN_CONTRAST:
        reasons.append("the words only stand out %.1f to 1 from what is behind them (%.1f is the least that reads "
                       "at this size). Choose a different background, or a plainer part of the photo" % (contrast, MIN_CONTRAST))
    if text_height < MIN_TEXT_HEIGHT:
        reasons.append("the smallest line of words is %d pixels tall at feed size (%d is the least that reads). "
                       "Use fewer words" % (text_height, MIN_TEXT_HEIGHT))
    return {"contrast": contrast, "text_height": text_height, "legible": not reasons,
            "why": "; ".join(reasons) or "The words read at feed size."}


# ----------------------------------------------------------------------------- the word checks
def find_faces(png_path):
    """Every face in a picture as (x, y, width, height) in its own pixels, or None when nobody can
    look: the face finder comes with the video tools, which a thumbnail does not need."""
    os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
    try:
        import cv2
        import numpy as np
        from PIL import Image
        from smf.video.variants import FACE_MODEL

        with Image.open(png_path) as im:
            scale = im.size[0] / 640.0
            small = im.convert("RGB").resize((640, int(round(im.size[1] / scale))))
        finder = cv2.FaceDetectorYN.create(FACE_MODEL, "", small.size, 0.6, 0.3, 5000)
        _n, faces = finder.detect(np.ascontiguousarray(np.asarray(small)[:, :, ::-1]))
    except Exception:                                       # not installed, too old, or a damaged model file
        return None
    return [tuple(int(round(float(v) * scale)) for v in face[:4]) for face in (faces if faces is not None else [])]


def check_words(png_path, bare_path, spec, records=()):
    """Measure the words on a finished thumbnail against the same picture drawn without them.

    Returns {"words_share", "word_problems", "word_notes", "please_look"}. A problem has to be
    fixed. `please_look` is what could not be settled here, for a person's own eyes."""
    from PIL import Image, ImageChops

    out = {"words_share": 0.0, "word_problems": [], "word_notes": [], "please_look": ""}
    problems, scene, with_person = out["word_problems"], spec["layout"] == "scene", spec["layout"] in PRESENTER
    least = PRESENTER_WORDS_SHARE if with_person else MIN_WORDS_SHARE
    has_words = bool(all_text(spec).strip())
    with Image.open(png_path) as drawn, Image.open(bare_path) as bare:
        words = ImageChops.difference(drawn.convert("RGB"), bare.convert("RGB")).convert("L").point(
            lambda v: 255 if v > WORD_PIXEL else 0)
    blocks = [words.crop((x, y, x + w, y + h)).getbbox() for x, y, w, h in text_boxes(spec)]
    share = sum((b[2] - b[0]) * (b[3] - b[1]) for b in blocks if b) / float(words.size[0] * words.size[1])
    out["words_share"] = round(share, 2)
    if has_words and not share:
        problems.append("the words cannot be seen on the finished picture. Choose a different background")
    elif has_words and share < least:
        # Only a made scene and the presenter are built round the words. Elsewhere few words can be a choice.
        (problems if scene or with_person else out["word_notes"]).append(
            "the words cover %d%% of the picture, and about a third is right (at least %d%%). Use two or three short "
            "lines of similar length%s" % (round(share * 100), round(least * 100),
                                          ", four to seven letters each" if with_person else ""))
    elif records and share > MAX_WORDS_SHARE:
        problems.append("the words cover %d%% of the picture, which crowds it out (%d%% at most). Use fewer words"
                        % (round(share * 100), MAX_WORDS_SHARE * 100))

    def touched(x, y, w, h):
        return bool(words.crop((int(x), int(y), int(x + w), int(y + h))).getbbox())

    if touched(CLOCK[0], CLOCK[1], CLOCK[2], CLOCK[3]):
        problems.append("the words run under the running time in the bottom right corner. Use fewer or shorter words")
    protect = spec.get("protect") or {}
    if with_person:
        missing = [name for name in ("face", "prop") if name not in protect]
        if missing:
            problems.append("nobody has marked the %s yet. Open the copy with the grid, read off the box and add it to "
                            "'protect'. A thumbnail with a person needs one clear prop too" % " and the ".join(missing))
        problems += ["the words cover the %s. Use shorter lines, or move the picture" % name
                     for name, box in protect.items() if touched(*box)]
        if "face" in protect and protect["face"][3] < MIN_FACE_HEIGHT:
            problems.append("the face is small (%d of 720 high, and %d is the least). Raise the zoom, or make a closer picture"
                            % (protect["face"][3], MIN_FACE_HEIGHT))

    if records and (has_words or scene):
        faces = find_faces(bare_path)
        if faces is None:
            out["please_look"] = ("could not check for a face (the face finder comes with the video tools, which are not "
                                  "installed). Look yourself: %s" % ("nobody may be in a made scene" if scene else
                                                                    "no word may sit on a face"))
        elif scene and faces:
            problems.append("the made scene seems to show a face. A made scene never shows a person, so make another")
        elif with_person and len(faces) > 1:
            problems.append("there seems to be more than one face. Only the presenter is ever shown")
        elif with_person and "face" in protect and any(
                not (protect["face"][0] <= x + w / 2 <= protect["face"][0] + protect["face"][2]
                     and protect["face"][1] <= y + h / 2 <= protect["face"][1] + protect["face"][3]) for x, y, w, h in faces):
            problems.append("the face is not where it was marked. Look at the grid copy again and mark it where it is now")
        elif any(touched(*face) for face in faces):
            problems.append("the words sit on a face. Move the words to the other side, or use a photo with more room")
        elif not faces and not scene:
            out["please_look"] = ("the face finder saw no face. It can miss one that is turned away or small, so look: no "
                                  "word may sit on a face")
    return out


# ----------------------------------------------------------------------------- to look at
def _grid_copy(bare_path, out_path):
    """The picture without its words under numbered lines every 80 pixels, to read a box off."""
    from PIL import Image, ImageDraw, ImageFont
    with Image.open(bare_path) as im:
        page = im.convert("RGB")
    pen, font = ImageDraw.Draw(page), ImageFont.load_default(18)
    for at in range(0, SIZE[0], 80):
        for line, place in (((at, 0, at, SIZE[1]), (at + 3, 2)), ((0, at, SIZE[0], at), (3, at + 2))):
            pen.line(line, fill=(255, 0, 200), width=1)
            pen.text(place, str(at), fill=(255, 255, 255), font=font, stroke_width=2, stroke_fill=(0, 0, 0))
    page.save(out_path, "PNG")


def _passed(row):
    return row["legible"] and not row.get("word_problems")


def _side_by_side(rows, out_dir):
    """One sheet with every thumbnail that passed, large, and at feed size under it."""
    from PIL import Image, ImageDraw, ImageFont
    path = out_dir / SHEET_NAME
    rows = [row for row in rows if _passed(row)]
    if len(rows) < 2:
        return None
    page = Image.new("RGB", (40 + 680 * len(rows), 680), (255, 255, 255))
    pen, font = ImageDraw.Draw(page), ImageFont.load_default(34)
    for i, row in enumerate(rows):
        x = 40 + 680 * i
        pen.text((x, 18), str(row["name"]).upper(), fill=(20, 20, 20), font=font)
        with Image.open(out_dir / row["file"]) as big, Image.open(out_dir / row["small"]) as small:
            page.paste(big.convert("RGB").resize((640, 360), Image.LANCZOS), (x, 70))
            page.paste(small.convert("RGB"), (x, 460))
    page.save(path, "PNG")
    return path


def file_names(spec):
    """What drawing this concept writes: the picture, its small copy and, with a presenter, the copy with the grid."""
    stem = "thumb-" + slugify(spec.get("name") or spec.get("layout"), "thumbnail", 24)
    return [stem + ".png", stem + "-small.png"] + ([stem + "-grid.png"] if spec.get("layout") in PRESENTER else [])


def why_not_choose(out_dir, spec):
    """Why this concept cannot be picked or approved, from the last drawing, or "". A failing one is not offered, and
    neither is a picture that is not the one its words were checked on."""
    not_drawn = "it has not been drawn and checked as it is now. Draw it first"
    picture, rows = Path(out_dir) / file_names(spec)[0], None
    try:
        with open(Path(out_dir) / REPORT_NAME, "r", encoding="utf-8") as f:
            rows = {row["name"]: row for row in json.load(f)["thumbnails"]}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    row = (rows or {}).get(spec.get("name"))
    if row is None:                                         # with a report, a picture it does not name is an old one
        return not_drawn if spec.get("layout") in PRESENTER or (rows is not None and picture.is_file()) else ""
    if row.get("drawn_from", spec) != spec:
        return not_drawn
    if row.get("sha") and (not picture.is_file() or file_sha256(picture) != row["sha"]):
        return "its picture is not the one that was drawn and checked. Draw it again"
    return "" if _passed(row) else "it did not pass its checks: %s" % "; ".join(
        ([] if row["legible"] else [row["why"]]) + (row.get("word_problems") or []))


# ----------------------------------------------------------------------------- drawing
def _write_json_atomic(path, data):
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(Path(path).parent))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    replace_patiently(tmp, str(path))


def render(brand, specs, out_dir, proof_ids=(), title="", renderer=None):
    """Draw several thumbnail concepts for ONE brand with one browser. Returns (files, report).

    For each concept two files are written: `thumb-<name>.png` at 1280x720 and
    `thumb-<name>-small.png` at 320 wide, which is the one to look at. The report says how each
    one measured. Raises YouTubeError before any browser starts when a spec is wrong. The set replaces the last
    one only when every picture in it could be drawn."""
    brand = as_brand(brand)
    specs = [dict(s) for s in (specs or [])]
    if not specs:
        raise YouTubeError("There are no thumbnail concepts to draw.")
    problems, seen, taken = [], set(), {}
    for i, spec in enumerate(specs, 1):
        spec.setdefault("name", chr(96 + i) if i <= 26 else str(i))
        label = "Thumbnail '%s'" % spec["name"]
        if slugify(spec["name"], "x", 24) in seen:
            problems.append("%s: two concepts share that name." % label)
        elif any(name in taken for name in file_names(spec)):
            problems.append("%s: its files would be named like those of '%s'. Give it a different name."
                            % (label, next(taken[name] for name in file_names(spec) if name in taken)))
        seen.add(slugify(spec["name"], "x", 24))
        taken.update({name: spec["name"] for name in file_names(spec)})
        problems += ["%s: %s" % (label, p) for p in validate_spec(brand, spec, proof_ids)]
    if problems:
        raise YouTubeError("These thumbnails cannot be drawn yet:\n  - " + "\n  - ".join(problems))

    kit = resolve(brand)
    out_dir = Path(os.path.abspath(str(out_dir)))
    out_dir.mkdir(parents=True, exist_ok=True)
    files, rows = [], []

    def draw(r, folder):
        before = len(r.refused)
        for spec in specs:
            slide, _pal = build(brand, kit, spec)
            names = file_names(spec)
            path, small = folder / names[0], folder / names[1]
            info = r.render(slide.html, path, slide.size, slide.label)
            measured = measure_small(path, text_boxes(spec), small)
            records = _picture_records(brand, spec)
            with tempfile.TemporaryDirectory(prefix="smf-thumb-") as tmp:
                bare = Path(tmp) / "bare.png"
                r.render(slide.html.replace("</style>", NO_WORDS + "</style>", 1), bare, slide.size, slide.label)
                checked = check_words(path, bare, spec, records)
                if spec["layout"] in PRESENTER:
                    _grid_copy(bare, folder / names[2])
            files.extend([out_dir / names[0], out_dir / names[1]])
            if spec["layout"] == "presenter":
                slide.warnings.extend(P.facing_note(brand, spec))
            rows.append({"name": spec["name"], "layout": spec["layout"], "file": path.name, "small": small.name,
                         "sha": file_sha256(path),
                         "drawn_from": spec, "words": _words(all_text(spec)), "shrunk_to_fit": info["shrunk"],
                         "pictures": [library.SPOKEN[record["source"]] for record in records],
                         "notes": list(slide.warnings) + advice(spec, title) + checked.pop("word_notes"),
                         **checked, **measured})
        return r.refused[before:]

    with C.staged(out_dir) as (staging, place):
        try:
            if renderer is not None:
                asked = draw(renderer, staging)
            else:
                with Renderer() as r:
                    asked = draw(r, staging)
        except RenderError as e:
            raise YouTubeError("%s Nothing was changed: any thumbnails drawn before are still as they were." % e)
        sheet = _side_by_side(rows, staging)
        report = {"brand": brand.id, "side_by_side": sheet.name if sheet else "", "size": list(SIZE), "small_width": SMALL_WIDTH, "folder": str(out_dir),
                  "thumbnails": rows, "fonts": {f.role: "%s (%s)" % (f.path.name, f.origin) for f in kit.faces},
                  "notes": list(kit.notes), "network_requests": asked,
                  "all_legible": all(row["legible"] for row in rows),
                  "words_pass": not any(row["word_problems"] for row in rows),
                  "made_at": time.strftime("%Y-%m-%d %H:%M:%S")}
        _write_json_atomic(staging / REPORT_NAME, report)
        place([name for spec in specs for name in file_names(spec)] + ([sheet.name] if sheet else []) + [REPORT_NAME])
    if not sheet:
        (out_dir / SHEET_NAME).unlink(missing_ok=True)      # an old sheet would offer what no longer passes
    return files, report
