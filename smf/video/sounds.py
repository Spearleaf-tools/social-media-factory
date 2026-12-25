"""sounds.py - the starter music and effects, and a brand's own beside them.

    sounds list   every sound this brand can use: what it is, its mood, its length, its licence
    sounds add    bring in a file of the person's own: a levelled copy goes in the brand's folder, with
                  a note of where it came from. The original is never touched

THE STARTER SET ships with the Factory (sound_library/, listed in its manifest.json): original music
beds and short effects that anyone may use. A brand adds to it; it never changes it.

WHICH MUSIC GOES UNDER A CLIP
  1. The brand has music of its own (`video.music_folder`): only that is used.
  2. It has none, and its settings name starter beds (`video.starter_music`, a list such as
     ["calm", "hopeful"]): those beds are used.
  3. Otherwise there is no music. A brand that was never asked has no `starter_music` at all, and
     nothing is added to its clips until a person says yes. An empty list means they said no.

A film names its bed in its plan instead: {"bed": "calm"}.
"""
from __future__ import annotations

import argparse
import os
import re
import tempfile
import time

from smf import brands
from smf.brands import replace_patiently
from smf.video.common import (VideoError, as_brand, fmt_ts, has_audio, locate, own_or_outside, probe_duration, programs, read_json, run,
                              slug, write_json_atomic)

LIBRARY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sound_library")
AUDIO_FILES = (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg")
EFFECT_KINDS = ("whoosh", "swipe", "shimmer", "riser", "flash", "grit", "thud", "paper", "pop", "click")
MUSIC_LUFS = -20.0             # how loud a bed is as a file, so one volume suits them all
MUSIC_PEAK = -1.5              # a bed is never turned up past this, so nothing has to be squashed
EFFECT_PEAK = -3.0
STARTER = "starter/"           # how a starter bed is written in a plan: the Factory's folder can move
OWN_MUSIC = ("Brand", "sounds", "music")
OWN_EFFECTS = ("Brand", "sounds", "effects")
NOTES_FILE = "sounds.json"     # in Brand/sounds: where each of the brand's own sounds came from


# ----------------------------------------------------------------------------- the starter set
def starter(kind=None):
    """The starter sounds as the manifest lists them, each with the "path" of its file."""
    rows = read_json(os.path.join(LIBRARY, "manifest.json"), "The list of starter sounds")["sounds"]
    return [dict(r, path=os.path.join(LIBRARY, *r["file"].split("/"))) for r in rows if kind in (None, r["kind"])]


def starter_bed(name):
    """The file of the starter bed with this name, or None."""
    return next((r["path"] for r in starter("music") if r["name"] == name), None)


# ----------------------------------------------------------------------------- the brand's own
def own_music(brand):
    """(folder, files, note). The brand's OWN music folder: inside the brand, or a full path the brand
    wrote down. Never another brand's folder. `folder` is None when there is not a usable one."""
    raw = str((brand.data.get("video") or {}).get("music_folder") or "").strip()
    if not raw:
        return None, [], ""
    expanded = os.path.expanduser(raw)
    if os.path.isabs(expanded) or re.match(r"^[A-Za-z]:[\\/]", expanded):
        folder = expanded
    else:
        parts = [p for p in re.split(r"[\\/]+", raw) if p not in ("", ".")]
        if not parts or any(p == ".." for p in parts):
            return None, [], ("The music folder in %s's settings climbs out of the brand folder, so no music was used."
                              % brand.name)
        folder = os.path.join(brand.home, *parts)
    real, home, clients = (os.path.normcase(os.path.realpath(p)) for p in (folder, brand.home, brands.CLIENT_DIR))
    inside_brand = real == home or real.startswith(home + os.sep)
    if not inside_brand and (real == clients or real.startswith(clients + os.sep)):
        return None, [], "That music folder belongs to another brand, so no music was used."
    if not os.path.isdir(folder):
        return None, [], ("The music folder in %s's settings could not be found, so the versions have no music."
                          % brand.name)
    effects = os.path.normcase(os.path.realpath(brand.path(*OWN_EFFECTS)))
    beds = []
    for root, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".")
                         and os.path.normcase(os.path.realpath(os.path.join(root, d))) != effects)
        beds += [os.path.join(root, n) for n in sorted(names)
                 if not n.startswith(".") and os.path.splitext(n)[1].lower() in AUDIO_FILES]
    return folder, beds, ("" if beds else "The music folder is empty, so the versions have no music.")


def clip_beds(brand):
    """(files, note): the music clip versions may use, by the rule at the top of this file."""
    folder, beds, note = own_music(brand)
    chosen = (brand.data.get("video") or {}).get("starter_music") or []
    if beds or not chosen or (note and not folder):         # a folder setting that is wrong is put right, not papered over
        return beds, note
    return [r["path"] for r in starter("music") if r["name"] in chosen], ""


def written(brand, bed):
    """How a bed is written in a plan of clip versions."""
    name = next((r["name"] for r in starter("music") if r["path"] == bed), None)
    return STARTER + name if name else locate(brand, bed)


def _notes_path(brand):
    return brand.path("Brand", "sounds", NOTES_FILE)


def notes(brand):
    path = _notes_path(brand)
    return read_json(path, "The notes on this brand's own sounds")["sounds"] if os.path.isfile(path) else []


def own(brand):
    """The brand's own sounds: every noted one that is still there, and every track in its music
    folder, noted or not."""
    noted = {r["file"]: r for r in notes(brand)}
    rows = [r for r in noted.values() if os.path.isfile(os.path.join(brand.home, r["file"]))]   # a full path stays itself
    for bed in own_music(brand)[1]:
        if locate(brand, bed) not in noted:
            rows.append({"name": os.path.basename(bed), "file": locate(brand, bed), "kind": "music", "mood": [],
                         "seconds": None, "source": "", "licence": ""})
    return rows


def effect(brand, wanted):
    """The effect called `wanted`, or the first of that kind, with the "path" of its file; None when there is
    none. The brand's own come before the starter ones, and a name before a kind. Never music."""
    rows = [dict(r, path=os.path.join(brand.home, r["file"])) for r in own(brand)] + starter()
    rows = [r for r in rows if r["kind"] != "music"]
    return next((r for key in ("name", "kind") for r in rows if r[key] == wanted), None)


# ----------------------------------------------------------------------------- levelling
def loudness(path):
    """(LUFS, true peak in dB), measured over the whole file."""
    ff, _fp = programs()
    done = run([ff, "-hide_banner", "-nostats", "-i", path, "-map", "0:a:0", "-af", "loudnorm=print_format=json",
                "-f", "null", "-"], "measure how loud '%s' is" % os.path.basename(path))
    found = [re.findall(r'"%s"\s*:\s*"(-?(?:inf|[0-9.]+))"' % k, done.stderr) for k in ("input_i", "input_tp")]
    if not all(found):
        raise VideoError("How loud '%s' is could not be measured." % os.path.basename(path))
    return float(found[0][-1]), float(found[1][-1])


def _copy_at(source, target, gain, codec):
    """A copy of `source` moved up or down by one fixed amount. Only a finished copy gets the name."""
    ff, _fp = programs()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    fd, working = tempfile.mkstemp(prefix=".tmp-", suffix=os.path.splitext(target)[1], dir=os.path.dirname(target))
    os.close(fd)
    try:
        run([ff, "-y", "-v", "error", "-i", source, "-map", "0:a:0", "-map_metadata", "-1", "-af", "volume=%.2fdB" % gain,
             "-ar", "48000"] + codec + [working], "make a levelled copy of '%s'" % os.path.basename(source))
        replace_patiently(working, target)
    finally:
        if os.path.exists(working):
            os.remove(working)


def level_music(source, target, bitrate="192k"):
    """Write `source` to `target` as an mp3 at MUSIC_LUFS, or as near as its peaks allow. One fixed
    move, so quiet passages stay quiet. Returns the loudness it was given."""
    heard, peak = loudness(source)
    if heard < -50.0:                                       # "-inf" for pure silence
        raise VideoError("There is no music to hear in '%s', so it was not added." % os.path.basename(source))
    gain = 0.0
    for _again in range(2):                                 # packing an mp3 can itself turn it down a little
        gain += min(MUSIC_LUFS - heard, MUSIC_PEAK - peak)
        _copy_at(source, target, gain, ["-c:a", "libmp3lame", "-b:a", bitrate])
        heard, peak = loudness(target)
    return heard


def level_effect(source, target):
    peak = loudness(source)[1]
    if peak < -60.0:
        raise VideoError("There is nothing to hear in '%s', so it was not added." % os.path.basename(source))
    _copy_at(source, target, EFFECT_PEAK - peak, ["-c:a", "pcm_s16le"])


# ----------------------------------------------------------------------------- adding one
def add(brand, path, source, licence, may_use=False, kind="music", mood=""):
    """Bring in one file of the person's own. Returns its note. A track already in the brand's music
    folder is only noted, as it stands: a second, levelled copy beside it would be played as well."""
    brand = as_brand(brand)
    if not path or not os.path.isfile(path):
        raise VideoError("That file could not be found. Nothing was added.")
    own_or_outside(brand, path)
    if not source.strip() or not licence.strip():
        raise VideoError("Ask the person where this sound came from, and what the licence lets them do (or that they "
                         "made it themselves). Put their answers in --source and --licence. Nothing was added.")
    if not may_use:
        raise VideoError("Ask the person: \"Do you have the right to use this in videos you publish?\" Only after a yes, "
                         "run it again with --may-use. Nothing was added.")
    if not has_audio(path):
        raise VideoError("There is no sound in '%s'. Nothing was added." % os.path.basename(path))
    rows = notes(brand)                                     # read first: damaged notes stop this before a file is written
    folder, beds, trouble = own_music(brand)
    music = kind == "music"
    first = music and not folder
    if first and trouble:
        raise VideoError("%s Put that setting right first. Nothing was added." % trouble)
    here = os.path.normcase(os.path.realpath(path))
    target = next((b for b in beds if os.path.normcase(os.path.realpath(b)) == here), None) if music else None
    if not target:
        into = (folder or brand.path(*OWN_MUSIC)) if music else brand.path(*OWN_EFFECTS)
        stem, end, n = slug(os.path.splitext(os.path.basename(path))[0]) or "sound", ".mp3" if music else ".wav", 2
        target = os.path.join(into, stem + end)
        while os.path.exists(target):
            target, n = os.path.join(into, "%s-%d%s" % (stem, n, end)), n + 1
        (level_music if music else level_effect)(path, target)
    row = {"name": os.path.splitext(os.path.basename(target))[0], "file": locate(brand, target), "kind": kind,
           "mood": mood.split(), "seconds": round(probe_duration(target), 3), "source": source.strip(),
           "licence": licence.strip(), "added_at": time.strftime("%Y-%m-%d")}
    write_json_atomic(_notes_path(brand), {"sounds": [r for r in rows if r["file"] != row["file"]] + [row]})
    if first:
        brands.update(brand.id, {"video": {"music_folder": "/".join(OWN_MUSIC)}})
    return row


# ----------------------------------------------------------------------------- the verb
def _music_line(brand):
    """One sentence: what clip versions do for music today."""
    folder, beds, note = own_music(brand)
    asked = (brand.data.get("video") or {}).get("starter_music")
    if beds:
        return "Clip versions use this brand's own music (%d track%s)." % (len(beds), "" if len(beds) == 1 else "s")
    if note and not folder:
        return note
    if asked:
        return "Clip versions use this starter music: %s." % ", ".join(asked)
    if asked is None:
        return "Clip versions have no music. Nobody has asked yet whether this brand wants the starter music."
    return "Clip versions have no music, as this brand chose."


def _print_rows(rows):
    for r in rows:
        length = "" if r["seconds"] is None else fmt_ts(r["seconds"]) if r["seconds"] >= 10 else "%.2f s" % r["seconds"]
        print("  %-22s %-8s %-15s %-8s %s" % (r["name"], r["kind"], ", ".join(r["mood"]) or "-", length,
                                              r["licence"] or "NO NOTE of where this came from: ask, then sounds add"))


def _list(brand):
    print("Starter sounds (every brand has these):")
    _print_rows(starter())
    mine = own(brand)
    print("\n%s's own sounds:%s" % (brand.name, "" if mine else " none yet."))
    _print_rows(mine)
    print("\n" + _music_line(brand))
    return 0


def cli_sounds(args):
    if args[:1] != ["--help"] and (not args or args[0].startswith("--")):
        args = ["list"] + list(args)                        # `sounds --brand x` lists; so does `sounds list`
    ap = argparse.ArgumentParser(prog="factory.py sounds", description="The music and effects a brand can use. "
                                 "With just --brand <id>, it lists them.")
    sub = ap.add_subparsers(dest="action", required=True)
    for name, about in (("list", "every sound this brand can use"), ("add", "bring in a file of the person's own")):
        p = sub.add_parser(name, help=about, description=about)
        p.add_argument("--brand", required=True, help="which brand this is for (there is no default)")
    p.add_argument("--file", required=True, help="the sound file; it is copied, never moved or changed")
    p.add_argument("--source", default="", help="where it came from: a site, a person, a shop, or 'I made it'")
    p.add_argument("--licence", default="", help="what the licence allows, in a few words")
    p.add_argument("--may-use", action="store_true", help="the person said they have the right to use it in published videos")
    p.add_argument("--kind", default="music", choices=("music",) + EFFECT_KINDS)
    p.add_argument("--mood", default="", help="a word or two, such as calm")
    a = ap.parse_args(args)
    try:
        brand = brands.load(a.brand)
        if a.action == "list":
            return _list(brand)
        row = add(brand, a.file, a.source, a.licence, a.may_use, a.kind, a.mood)
        print("Added %s (%s). The original file was not changed." % (row["name"], row["kind"]))
        if row["kind"] == "music":
            print(_music_line(brands.load(a.brand)))
            print("To use it in a film, the plan's music is {\"file\": \"%s\"}." % row["file"])
        return 0
    except (brands.BrandError, VideoError) as e:
        print(str(e))
        return 1
    except OSError as e:
        print("A file could not be read or written (%s). Check that the disk has room and that the brand's folder is "
              "not open in another program." % (e.strerror or "unknown reason"))
        return 1
