"""edit_rules.py - how ONE brand's talking clips are edited: its rules, and what its videos look like.

A brand's settings hold them under `video.edit`. Without `"style": "full"` nothing here applies: clips are
trimmed and may carry a few designed graphics, as before.

    "video": {"edit": {"style": "full", "rulebook": "Brand/video-look.md",
                       "colors": {"ground": "#101820", "ink": "#F5F1E8", "accent": "#E0A030"},
                       "pauses": "tight", "face_share": [0.1, 0.25], "effects": [4, 6]}}

A FULL EDIT covers a clip from its first frame to its last: the title at once, a new picture every few
seconds, close-ups, the speaker alone at the end, a few sounds and quiet music. motion_plan.py holds a
design to these numbers. What a brand leaves out keeps the careful value below, which suits a health,
legal or money brand; a faster brand sets its own.

`rulebook` is the brand's own page, in words, and goes whole into the page its clips are designed from.
"""
from __future__ import annotations

import copy
import os

from smf.brands import Brand
from smf.studio.render import kit as KIT
from smf.video.common import VideoError, as_brand

FULL = "full"
CAREFUL = {"style": "light", "rulebook": "", "pauses": "natural", "voice": "may vary",
           "face_share": [0.15, 0.40], "close_seconds": [3.0, 4.5], "picture_share": 0.35,
           "picture_most": 3.5, "change_every": 3.0, "still_most": 1.5, "effects": [0, 8], "music": 0.12}
LIMITS = {"face_share": (0, 1), "close_seconds": (1, 10), "effects": (0, 12), "picture_share": (0, 1),
          "picture_most": (1, 8), "change_every": (0.5, 8), "still_most": (0.3, 5), "music": (0, 0.18)}


def rules(brand):
    """Every rule for this brand's clips, its own where it has set one. Refuses a value that makes no sense."""
    brand = as_brand(brand)
    own = (brand.data.get("video") or {}).get("edit") or {}
    out = dict(CAREFUL, **{k: v for k, v in own.items() if v is not None})
    for name, (low, high) in LIMITS.items():
        pair = isinstance(CAREFUL[name], list)
        values = out[name] if isinstance(out[name], list) else [out[name]]
        if (len(values) != (2 if pair else 1)
                or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in values)
                or not low <= values[0] <= values[-1] <= high):
            raise VideoError("%s's setting video.edit.%s has to be %s from %g to %g."
                             % (brand.name, name, "two numbers, the smaller first," if pair else "a number", low, high))
    return out


def is_full(brand):
    return rules(brand)["style"] == FULL


def rulebook(brand):
    """The brand's own page about its videos, or ""."""
    brand = as_brand(brand)
    name = rules(brand)["rulebook"]
    if not name:
        return ""
    home, path = os.path.realpath(str(brand.home)), os.path.realpath(brand.path(*name.replace("\\", "/").split("/")))
    if not path.startswith(home + os.sep) or not os.path.isfile(path):
        raise VideoError("%s's settings name a video rulebook that is not in its folder (%s)." % (brand.name, name))
    with open(path, encoding="utf-8-sig") as f:
        return f.read().strip()


def dressed(brand):
    """The brand as its videos show it: the same brand, in the colours and fonts it keeps for video."""
    brand = as_brand(brand)
    own = (brand.data.get("video") or {}).get("edit") or {}
    if not own.get("colors") and not own.get("fonts"):
        return brand
    data = copy.deepcopy(brand.data)
    if own.get("colors"):
        data["visual"]["colors"] = dict(own["colors"])
    if own.get("fonts"):
        data["visual"]["fonts"] = dict(data["visual"].get("fonts") or {}, **own["fonts"])
    return Brand(brand.id, brand.home, data)


def kit(brand):
    """The fonts and colours a brand's videos are drawn with."""
    return KIT.resolve(dressed(brand))
