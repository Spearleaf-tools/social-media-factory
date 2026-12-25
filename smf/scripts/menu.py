"""menu.py - what a batch of scripts can be made of, and a brand's usual mix.

A script is three separate choices, each picked on its own:

    style     how it is filmed              talk, screen show, asked ...
    shape     how the content is laid out   one point, ranking, side by side ...
    job       what it is for                reach, trust, leads

They live in one file beside this one, script_types.json. Rename or add one there and nowhere else.

A mix says how many scripts of each kind a batch holds, as "name=number" pairs. A name is any one of
the three choices, or several joined with a plus. What a mix leaves open is chosen script by script:

    talk + ranking=2, screen show=1, trust=2

The eight types from before the three choices ("talking to camera", "hands in frame" ...) are still
names. A batch or a saved mix that uses them means exactly what it always did.

`point` and `characters` are used only when the person names them: never in a usual mix, and refused
in a batch whose own mix does not name them.

A brand's usual mix is a setting, so it lives in the brand's brand-master.json (scripts.usual_mix),
in that same form. It is changed there, with `update-brand`, never in a batch.
"""
from __future__ import annotations

import json
import os

from smf.scripts import ScriptsError
from smf.studio.files import as_brand

TYPES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "script_types.json")
KINDS = ("style", "shape", "job")
JOIN = " + "


def _menu():
    with open(TYPES_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def types():
    """Every ready-made type: [{"name", "means", "for", "shape"}]."""
    return _menu()["types"]


def styles():
    """Every way of filming: [{"name", "for", "setup"}], some with "only_when_asked"."""
    return _menu()["styles"]


def names():
    return [t["name"] for t in types()]


def _plain(name):
    return " ".join(str(name or "").lower().split())


def style_name(name):
    """The menu's own spelling of a style, or None when it is not one."""
    return next((s["name"] for s in styles() if s["name"] == _plain(name)), None)


def parts(name):
    """What a name on the menu stands for: {"style", "shape", "job"}, holding only what it says.
    {} when it is not a name on the menu."""
    from smf.scripts.brief import normalise_job
    menu, out = _menu(), {}
    means = {t["name"]: t["means"] for t in menu["types"]}
    means.update({s["name"]: {"shape": s["name"]} for s in menu["shapes"]})
    means.update({s["name"]: {"style": s["name"]} for s in menu["styles"]})
    for piece in _plain(name).split("+"):
        job = normalise_job(piece)
        said = {"job": job} if job else means.get(piece.strip())
        if not said or set(said) & set(out):                 # unknown, or two of the same kind
            return {}
        out.update(said)
    return out


def join(chosen):
    """{"style": "talk", "shape": "ranking"} -> "talk + ranking"."""
    from smf.scripts.brief import JOB_NAMES
    return JOIN.join(JOB_NAMES.get(chosen[k], chosen[k]) for k in KINDS if chosen.get(k))


def pick(name):
    """The menu's own spelling of a name (capitals do not matter), or a plain refusal."""
    wanted = _plain(name)
    if wanted in names():
        return wanted
    found = parts(wanted)
    if found:
        return join(found)
    menu = _menu()
    raise ScriptsError("'%s' is not a script type on the menu. Name a style (%s), a shape (%s), a job (%s), or one of "
                       "each joined with a plus, such as 'talk + ranking'. The ready-made types are: %s."
                       % (str(name or "").strip(), ", ".join(s["name"] for s in menu["styles"]),
                          ", ".join(s["name"] for s in menu["shapes"]), ", ".join(j["name"] for j in menu["jobs"]),
                          ", ".join(names())))


def only_when_asked():
    return {s["name"] for s in styles() if s.get("only_when_asked")}


def asked_for(mix):
    """The styles a batch's mix names that are used only when the person asks for them."""
    return {parts(name).get("style") for name in mix or {}} & only_when_asked()


def choose(title, kind, style, shape, job, mix):
    """What one pitch is: (its name, its style, its shape). A ready-made type is kept exactly as it is, with no
    style or shape of its own. Anything else says both. Raises ScriptsError when the choices do not fit."""
    kind = pick(kind) if _plain(kind) else ""
    said = [(k, _plain(v)) for k, v in (("style", style), ("shape", shape)) if _plain(v)]
    if not said and (not kind or kind in names()):
        return kind, "", ""
    chosen = parts(kind) if kind else {}
    for what, value in said + [("job", join({"job": job}))]:
        found = parts(value)
        if set(found) != {what}:
            pick(value)                                     # not on the menu at all: say what is
            raise ScriptsError("The pitch '%s' gives '%s' as its %s, and it is not one. Nothing was saved."
                               % (title, value, what))
        if chosen.get(what, found[what]) != found[what]:
            raise ScriptsError("The pitch '%s' names two different choices for its %s. Keep one. Nothing was saved."
                               % (title, what))
        chosen[what] = found[what]
    for what, words in (("style", "how it is filmed ('style')"), ("shape", "how it is laid out ('shape')")):
        if not chosen.get(what):
            raise ScriptsError("The pitch '%s' does not say %s. A script has a style, a shape and a job. "
                               "Nothing was saved." % (title, words))
    if chosen["style"] in only_when_asked() - asked_for(mix):
        raise ScriptsError("The pitch '%s' is filmed as '%s', which is used only when the person asks for it by name, "
                           "and this batch's mix does not name it. Choose another style. Nothing was saved."
                           % (title, chosen["style"]))
    return join({k: chosen[k] for k in ("style", "shape")}), chosen["style"], chosen["shape"]


def parse_mix(text):
    """'Talk + ranking=3, side by side=2' -> {"talk + ranking": 3, "side by side": 2}."""
    out = {}
    for part in [p.strip() for p in str(text or "").split(",") if p.strip()]:
        name, _, count = part.rpartition("=")
        if not name.strip() or not count.strip().isdigit() or int(count) < 1:
            raise ScriptsError("Write each part of a mix as a type and how many, for example "
                               "'talking to camera=3'. '%s' cannot be read that way." % part)
        name = pick(name)
        out[name] = out.get(name, 0) + int(count)
    if not out:
        raise ScriptsError("A mix names at least one script type and how many, for example 'talk + ranking=3'.")
    return out


def say_mix(mix):
    total = sum(mix.values())
    return "%s (%d script%s)" % (", ".join("%d %s" % (n, name) for name, n in mix.items()), total,
                                 "" if total == 1 else "s")


def usual_mix(brand):
    """The brand's saved usual mix, or {} when none is saved. A saved mix that can no longer be
    read (a name was changed) is an error, never an empty mix."""
    saved = (as_brand(brand).data.get("scripts") or {}).get("usual_mix")
    mix = parse_mix(saved) if saved else {}
    if asked_for(mix):
        raise ScriptsError("The usual mix names '%s', which is used only when the person asks for it, batch by batch. "
                           "Take it out of the usual mix, and name it in the mix for the batch that wants it."
                           % "' and '".join(sorted(asked_for(mix))))
    return mix


def hook_sheet_on(brand):
    """Is this brand trying the sheet of example openings (opening_sheet.py)? Off unless its settings say so."""
    return (as_brand(brand).data.get("scripts") or {}).get("hook_sheet") is True


def menu_text(brand):
    """The menu a person chooses from, in plain words."""
    brand, menu = as_brand(brand), _menu()
    out = ["What a script can be, for %s. Three separate choices, and a batch can hold any mix of them." % brand.name, ""]
    asked = [s for s in menu["styles"] if s.get("only_when_asked")]
    for title, rows in (("How it is filmed (the style):", [s for s in menu["styles"] if s not in asked]),
                        ("How it is laid out (the shape):", menu["shapes"]), ("What it is for (the job):", menu["jobs"])):
        out += [title] + ["  %s: %s" % (r["name"], r["for"]) for r in rows] + [""]
    out += ["Two more styles, used only when the person asks for them by name. Never suggest them:"]
    out += ["  %s: %s" % (s["name"], s["for"]) for s in asked] + [""]
    out += ["Ready-made types, which can be used in a mix too:", ""]
    for t in menu["types"]:
        out += ["  %s" % t["name"], "      What it is for: %s" % t["for"], "      Its shape: %s" % t["shape"], ""]
    usual = usual_mix(brand)
    if usual:
        out.append("%s's usual mix: %s." % (brand.name, say_mix(usual)))
    else:
        out.append("%s has no usual mix saved yet. Once a mix is chosen it can be saved as the usual." % brand.name)
    return "\n".join(out)


def _fits(entry, name):
    """Does this script count towards this part of a mix?"""
    kind = entry.get("type")
    if kind == name or (kind in names() and name in names()):
        return kind == name                                 # two ready-made types compare by name, as they always did
    want, has = parts(name), dict(parts(kind), job=entry.get("job"))
    return bool(want) and all(has.get(k) == v for k, v in want.items())


def gaps(data):
    """Where the scripts a person has said yes to differ from the mix the batch was started
    from, as plain sentences. A note for the person, never a refusal: they may change their mind."""
    mix = data.get("mix") or {}
    if not mix:
        return []
    kept = [s for s in data["scripts"] if s["status"] not in ("pitched", "cut") and s.get("type")]
    # A script can fit two parts ("talk" and "trust"), so places are handed out so that as many as possible fill.
    places, held = [name for name, n in mix.items() for _ in range(n)], {}

    def seat(i, tried):
        for p, name in enumerate(places):
            if p not in tried and _fits(kept[i], name):
                tried.add(p)
                if p not in held or seat(held[p], tried):
                    held[p] = i
                    return True
        return False
    spare = [kept[i] for i in range(len(kept)) if not seat(i, set())]
    have = {name: 0 for name in mix}
    for p in held:
        have[places[p]] += 1
    extra = {}
    for s in spare:
        name = next((n for n in mix if _fits(s, n)), None)
        if name:
            have[name] += 1
        else:
            extra[s["type"]] = extra.get(s["type"], 0) + 1
    out = []
    for name, n in list(have.items()) + sorted(extra.items()):
        if mix.get(name, 0) != n:
            out.append("The mix asks for %d %s and %d %s approved." % (mix.get(name, 0), name, n, "is" if n == 1 else "are"))
    return out
