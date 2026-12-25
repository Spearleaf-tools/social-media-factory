"""presenter.py - the person who presents, in their own thumbnails: which photos may be used, cut out
of their background, and (only with a recorded yes) a made picture that shows them.

THE LIST    Brand/brand-kit/photos/presenters.json

    {"photos": {"Brand/brand-kit/photos/ava-calm.png": {"who": "person", "expression": "calm, mouth closed",
                                                        "facing": "camera", "may_use": "thumbnails"}},
     "made_scenes": {"person": {"answer": "yes", "said": "<their own words>", "adult": true, "on": "2026-06-11"}}}

`who` is one of the brand's own people: an identity of kind "person", or a name in its
`video.host_names`. Nobody else can be listed. `facing` is as a viewer sees it. `may_use` is `no`,
`thumbnails` (the real photo, cut out or whole) or `made-scenes` (that, and as the model for a made
picture). A cut-out follows the photo it was cut from: withdraw one and both stop.

ROUTE 1, THE REAL PHOTO (free). `cut_out` takes the person out of the background. A picture that
already has a see-through background always works, on any computer, and is the best route: phones
and computers do it well by themselves (see BY_HAND). With the video tools installed, a photo of one
person can also be cut out here. That is simple work: a plain wall gives a clean edge, loose hair
and busy rooms do not, so the result is always looked at.

ROUTE 2, A MADE PICTURE (costs money, asks first). The image service is given the real photo and
asked for a scene. `made_scene` refuses unless the photo is on the list for it, the person it shows
has said yes in their own words to "may we make pictures that show you in scenes that did not
happen", and they are an adult. The description may set the expression, the light and one object. It
may not name anyone or anywhere, add a person, or touch clothes or body. A withdrawn yes stops the
pictures already made from being drawn, too.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path

from smf import brands
from smf.studio.render import library
from smf.youtube import YouTubeError, as_brand, inside_folder
from smf.youtube import canvas as C

LIST_NAME = "presenters.json"
FACING = ("left", "right", "camera")
MAY_USE = ("no", "thumbnails", "made-scenes")
THE_QUESTION = "May we make pictures that show you in scenes that did not happen?"
BY_HAND = ("Take the background off on a phone or computer, save it as a PNG, and add that instead. iPhone: hold a finger on "
           "the person in Photos, then share or copy the cut-out. Mac: open the photo in Preview, Remove Background. "
           "Windows 11: open it in Paint, Remove background. All are free")

SCENE_RULES = (
    "This is a video thumbnail. The only person in it is the adult in the reference photo. Keep their face, age, skin, hair, "
    "body shape and clothes exactly as they are there. Show them from the chest up, large, on the right side, with the one "
    "object large and obvious beside them. Leave the left 55 percent of the frame empty: only plain, soft, out-of-focus "
    "background there, because words are added later. Keep their whole head away from the top edge, which is trimmed. "
    "The setting is plain and invented: never a real place, event, business or news scene. Nobody else is in the picture, not "
    "even in a photo or on a screen. Nothing sexual, violent or demeaning. No words, letters, numbers, logos or brand marks.")
_OTHERS = re.compile(r"(?<![\w-])(people|persons|crowd|audience|team|staff|family|customers?|clients?|patients?|friends?|"
                     r"child|children|kids?|bab(?:y|ies)|toddlers?|boys?|girls?|teen(?:ager)?s?|celebrit(?:y|ies)|president|"
                     r"politicians?|police|soldiers?|wife|husband|son|daughter|look ?alikes?)(?![\w-])", re.I)
_LOOKS = re.compile(r"(?<![\w-])(wear(?:s|ing)?|dressed|undress\w*|outfits?|costumes?|uniforms?|cloth(?:es|ing)|shirtless|topless|"
                    r"naked|nude|nudity|bikinis?|swim(?:suit|wear)s?|lingerie|underwear|sex\w*|seductive\w*|cleavage|"
                    r"thinner|slim(?:mer)?|fat(?:ter)?|muscular|overweight|young(?:er)?|older|handcuff\w*|arrest\w*|jail|prison|"
                    r"blood\w*|bruis\w*|beaten|wounded|humiliat\w*|begging)(?![\w-])", re.I)
_NAME = re.compile(r"(?<=[\w,;:'\"] )(?!I\b)[A-Z]\w+")            # a capital that does not open a sentence


# ----------------------------------------------------------------------------- the list
def people(brand):
    """{id: spoken name} of everyone who may be shown as this brand's presenter."""
    found = {i["id"]: i["display_name"] for i in brand.data["identities"] if i.get("kind") == "person"}
    for name in (brand.data.get("video") or {}).get("host_names") or []:
        if name and name not in found.values():
            found[name] = name
    return found


def _person(brand, who):
    known = people(brand)
    if who not in known:
        raise YouTubeError("Say whose photo this is. Only the people who present for %s can be shown: %s."
                           % (brand.name, ", ".join(known) or "none are in its settings yet (add the person as an identity first)"))
    return known[who]


def read(brand):
    path = library.photos_dir(brand) / LIST_NAME
    if not path.is_file():
        return {"photos": {}, "made_scenes": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        ok = isinstance(data["photos"], dict) and isinstance(data["made_scenes"], dict) and all(
            isinstance(v, dict) for part in (data["photos"], data["made_scenes"]) for v in part.values())
    except (OSError, ValueError, KeyError, TypeError):
        ok = False
    if not ok:                                               # "could not read who said yes" is never a yes
        raise YouTubeError("The list of %s's presenter photos is damaged, so no photo of a person was used. Nothing was "
                           "changed. Repair %s in the brand kit's photos folder." % (brand.name, LIST_NAME))
    return data


def _save(brand, data):
    brands.write_text_atomic(str(library.photos_dir(brand) / LIST_NAME),
                             json.dumps(data, indent=2, ensure_ascii=False) + "\n", newline="\n")


def _rel(brand, path):
    return os.path.relpath(os.path.realpath(path), os.path.realpath(brand.home)).replace(os.sep, "/")


def _entry(brand, data, rel):
    """(name in the list, its entry or None) for a photo, however its path was written."""
    key = _rel(brand, C.brand_picture(brand, rel, "photo"))
    return key, data["photos"].get(key)


def allowed(data, entry):
    """What this photo may be used for, never more than the photo it was cut from allows."""
    says, seen = [], 0
    while entry and seen < 10:
        says.append(entry.get("may_use") if entry.get("may_use") in MAY_USE else "no")
        parent = entry.get("cut_from")
        entry, seen = (data["photos"].get(parent) or {"may_use": "no"}) if parent else None, seen + 1
    return min(says, key=MAY_USE.index) if says else "no"


def add_photo(brand, file, who, expression, facing, may_use):
    """Put one real photo on the list (copied into the photos folder unless it is there already).
    Adding a photo that is on the list changes what it says. Returns its path."""
    brand = as_brand(brand)
    _person(brand, who)
    if facing not in FACING or may_use not in MAY_USE or not str(expression or "").strip():
        raise YouTubeError("Say what the face is doing (for example: calm, mouth closed), which way it faces as you look at "
                           "it (%s), and whether it may be used (%s)." % (", ".join(FACING), ", ".join(MAY_USE)))
    data = read(brand)
    path = Path(file) if Path(file).is_absolute() or not (Path(brand.home) / file).is_file() else Path(brand.home) / file
    if inside_folder(path, library.photos_dir(brand)):
        rel = _entry(brand, data, path)[0]
        if library.read_record(path)["source"] != "own":
            raise YouTubeError("That is a stock or generated picture. A presenter's photo is a real photo of them.")
    else:
        rel = library.file_image(brand, path, "own")
    data["photos"].setdefault(rel, {}).update(who=who, expression=str(expression).strip(), facing=facing, may_use=may_use)
    _save(brand, data)
    return rel


def record_answer(brand, who, answer, said, adult=False):
    """Keep what a person answered to THE_QUESTION, in their own words."""
    brand = as_brand(brand)
    name, said = _person(brand, who), " ".join(str(said or "").split())
    if answer == "yes" and not said:
        raise YouTubeError("Write down the words %s used to say yes. Ask them: \"%s\"" % (name, THE_QUESTION))
    if answer == "yes" and not adult:
        raise YouTubeError("Pictures are never made of anyone under 18. Record a yes only when %s is an adult." % name)
    data = read(brand)
    data["made_scenes"][who] = {"answer": "yes" if answer == "yes" else "no", "said": said, "adult": bool(adult),
                                "on": time.strftime("%Y-%m-%d")}
    _save(brand, data)


def _scene_refusal(brand, data, rel):
    """Why this photo may not be the model for a made picture, or ""."""
    _key, entry = _entry(brand, data, rel)
    if not entry:
        return "that photo is not on the list of presenter photos"
    if entry.get("who") not in people(brand):
        return "the person in it is not one of %s's presenters" % brand.name
    if allowed(data, entry) != "made-scenes":
        return "that photo is not marked as one that may be used for made pictures"
    yes = data["made_scenes"].get(entry["who"]) or {}
    if yes.get("answer") != "yes" or not yes.get("said") or yes.get("adult") is not True:
        return "%s has not said yes to: \"%s\"" % (people(brand)[entry["who"]], THE_QUESTION)
    return ""


def shows_someone_else(brand, video_identity, rel):
    """True when a listed photo shows a different person than the one presenting this video."""
    key = library.read_record(C.brand_picture(brand, rel, "photo")).get("reference") or rel
    who = (_entry(brand, read(brand), key)[1] or {}).get("who")
    presenting = people(brand)
    return bool(who) and video_identity in presenting and who != video_identity


# ----------------------------------------------------------------------------- checking a thumbnail's people
def photo_problem(brand, layout, rel):
    """What stops this picture being used on this layout, as a sentence, or ""."""
    record = library.read_record(C.brand_picture(brand, rel, "photo"))
    data = read(brand)
    if record.get("presenter"):                              # a made picture of the presenter
        if layout != "presenter-scene":
            return "That is a made picture of the presenter. It only goes on the 'presenter-scene' layout."
        try:
            why = _scene_refusal(brand, data, record.get("reference"))
        except YouTubeError:
            why = "the real photo it was made from is gone"
        return "This made picture cannot be used: %s." % why if why else ""
    if layout == "presenter-scene":
        return ("The 'presenter-scene' layout only takes a picture made for it from the presenter's own photo. For a real "
                "photo use 'presenter'.")
    _key, entry = _entry(brand, data, rel)
    if entry and allowed(data, entry) == "no":
        return "The presenter has not agreed to that photo being used. Choose another."
    if layout == "presenter":
        if not entry or entry.get("who") not in people(brand) or record["source"] != "own":
            return ("That photo is not on the list of %s's presenter photos. Ask whether it may be used, then add it to "
                    "the list." % brand.name)
        if not is_cut_out(C.brand_picture(brand, rel, "photo")):
            return "That photo still has its background. Cut the person out first, then name the cut-out."
    return ""


def facing_note(brand, spec):
    """Advice when the person looks out of the frame, away from the words."""
    entry = _entry(brand, read(brand), spec["photo"])[1] or {}
    if entry.get("facing") == (spec.get("side") or "right"):
        return ["the person looks away from the words, out of the picture. Put them on the other side, or use a photo that "
                "faces the words or the camera"]
    return []


# ----------------------------------------------------------------------------- cutting a person out
def _see_through(im):
    if "A" not in im.getbands():
        return False
    counts, pixels = im.getchannel("A").histogram(), im.size[0] * im.size[1]
    return sum(counts[:16]) >= 0.05 * pixels and sum(counts[240:]) >= 0.03 * pixels


def is_cut_out(path):
    from PIL import Image
    try:
        with Image.open(str(path)) as im:
            return _see_through(im.convert("RGBA") if "transparency" in im.info else im)
    except (OSError, ValueError):
        return False


def _find_edge(im, face):
    """The person as a soft mask (an "L" picture), from one known face, or None when it went wrong."""
    import cv2
    import numpy as np
    from PIL import Image

    scale = min(1.0, 900.0 / max(im.size))
    small = im.resize((max(1, round(im.size[0] * scale)), max(1, round(im.size[1] * scale))))
    w, h = small.size
    fx, fy, fw, fh = (v * scale for v in face)
    cx, cy = fx + fw / 2, fy + fh / 2
    mask = np.full((h, w), cv2.GC_BGD, np.uint8)

    def block(x0, y0, x1, y1, kind):
        mask[max(0, int(y0)):max(0, int(y1)), max(0, int(x0)):max(0, int(x1))] = kind

    def oval(size, kind):
        cv2.ellipse(mask, (int(cx), int(cy)), (max(1, int(fw * size)), max(1, int(fh * size))), 0, 0, 360, int(kind), -1)

    block(cx - 3.2 * fw, fy - 0.9 * fh, cx + 3.2 * fw, h, cv2.GC_PR_BGD)          # where a person could be
    block(cx - 1.5 * fw, fy + 1.4 * fh, cx + 1.5 * fw, h, cv2.GC_PR_FGD)          # probably shoulders and chest
    oval(0.8, cv2.GC_PR_FGD)
    block(cx - 0.4 * fw, fy + 1.6 * fh, cx + 0.4 * fw, h, cv2.GC_FGD)             # certainly chest
    oval(0.4, cv2.GC_FGD)
    pixels = np.ascontiguousarray(np.asarray(small)[:, :, ::-1])
    cv2.grabCut(pixels, mask, None, np.zeros((1, 65)), np.zeros((1, 65)), 6, cv2.GC_INIT_WITH_MASK)
    person = ((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD)).astype(np.uint8)
    person = cv2.morphologyEx(person, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    _n, parts = cv2.connectedComponents(person)
    here = parts[min(h - 1, max(0, int(cy))), min(w - 1, max(0, int(cx)))]
    if not here:
        return None
    person = (parts == here).astype(np.uint8)                                     # only the piece the face is part of
    share = float(person.mean())
    if not 0.04 <= share <= 0.85 or person[0].mean() > 0.5:                       # nearly nothing, or the wall came too
        return None
    soft = cv2.GaussianBlur(cv2.erode(person * 255, np.ones((3, 3), np.uint8)), (0, 0), 1.0)
    return Image.fromarray(soft).resize(im.size, Image.LANCZOS)


def cut_out(brand, rel):
    """Make a cut-out of a listed photo and put it on the list. Returns (its path, True when it was
    cut here and not by the person). Always look at the result."""
    from PIL import Image, ImageOps
    from smf.youtube import thumbnail                       # late: it uses this file

    brand = as_brand(brand)
    data = read(brand)
    key, entry = _entry(brand, data, rel)
    if not entry or allowed(data, entry) == "no":
        raise YouTubeError("That photo is not on the list of presenter photos that may be used. Add it to the list first.")
    path = C.brand_picture(brand, rel, "photo")
    try:
        with Image.open(str(path)) as raw:
            im = ImageOps.exif_transpose(raw).convert("RGBA")
    except (OSError, ValueError):
        raise YouTubeError("The photo '%s' could not be opened." % path.name)
    ours = not _see_through(im)
    with tempfile.TemporaryDirectory(prefix="smf-cut-") as tmp:
        if ours:
            plain = im.convert("RGB")
            upright = Path(tmp) / "upright.png"
            plain.save(str(upright))
            faces = thumbnail.find_faces(upright)
            if faces is None:
                raise YouTubeError("Cutting a person out needs the video tools, which are not installed. %s." % BY_HAND)
            if len(faces) != 1:
                raise YouTubeError("This photo seems to show %s, so nobody was cut out. Use a photo of one person facing the "
                                   "camera. Or: %s." % ("%d faces" % len(faces) if faces else "no clear face", BY_HAND))
            try:
                edge = _find_edge(plain, faces[0])
            except Exception:                                # a damaged or older picture tool: say so, never half a person
                edge = None
            if edge is None:
                raise YouTubeError("The person could not be told apart from the background. A plain wall works best. Or: %s."
                                   % BY_HAND)
            im = plain.convert("RGBA")
            im.putalpha(edge)
        im = im.crop(im.getchannel("A").point(lambda v: 255 if v > 16 else 0).getbbox())      # no empty margin
        done = Path(tmp) / "cut.png"
        im.save(str(done))
        new = library.file_image(brand, done, "own", name=path.stem + "-cutout")
    data["photos"][new] = {k: entry[k] for k in ("who", "expression", "facing", "may_use") if k in entry}
    data["photos"][new]["cut_from"] = key
    _save(brand, data)
    return new, ours


# ----------------------------------------------------------------------------- a made picture of the presenter
def scene_request(brand, description):
    """The exact words that would be sent. Refuses, before anything is spent, what must not be made."""
    text = " ".join(str(description or "").split()).rstrip(".")
    if not text:
        raise YouTubeError("Say what the picture should show: the expression, the one object, and the light.")
    for pattern, why in ((_OTHERS, "Nobody but the presenter is ever in a made picture"),
                         (_LOOKS, "Clothes, body and age stay exactly as in the photo, and nobody is shown hurt or degraded"),
                         (_NAME, "A made picture never names a person, a place, an event or a brand")):
        found = pattern.search(text)
        if found:
            raise YouTubeError("%s, and this description says '%s'. Nothing was made or spent. Describe the expression, one "
                               "object and the light, with no names." % (why, found.group(0)))
    return "%s. %s" % (text, SCENE_RULES)


def made_scene(brand, video_identity, rel, description, confirm=False):
    """Make one picture of the presenter through the Factory's one image road: price and request
    first, nothing sent or spent without confirm=True. Returns its path, for `presenter-scene`."""
    from smf.studio.render import imagegen
    brand = as_brand(brand)
    data = read(brand)
    why = _scene_refusal(brand, data, rel)
    if not why and shows_someone_else(brand, video_identity, rel):
        why = "it shows someone who is not presenting this video"
    if why:
        raise YouTubeError("No picture was made and nothing was spent: %s." % why)
    key, entry = _entry(brand, data, rel)
    while entry.get("cut_from") in data["photos"]:           # the whole photo is a better likeness than its cut-out
        key, entry = entry["cut_from"], data["photos"][entry["cut_from"]]
    return imagegen.generate(brand, scene_request(brand, description), shape="wide", quality="high", shows_person=True,
                             name="presenter scene", confirm=confirm, reference=C.brand_picture(brand, key, "photo"),
                             extra={"presenter": entry["who"], "reference": key})
