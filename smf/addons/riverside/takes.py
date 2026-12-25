"""takes.py - find the tracks somebody downloaded from Riverside, pair them, and file copies.

Riverside gives one video file per person and one for a shared screen. Downloaded as "Aligned video" they share
one timeline, which is what lets the picture switch between them. A file name seen in December 2026:
`<name>-<long id>-2-CFR.mp4`, where CFR marks the aligned kind and the number counts the takes in that studio
session; a shared screen's name starts with `screenshare`. Riverside does not promise these names, so a name only
ever helps to PROPOSE a pair. The person can always name the files themselves.

Originals are only read. A copy is made in a hidden folder and gets its real name when it is complete, so a
stopped copy never looks like a filed recording. What was filed is remembered inside each recording's own folder
(riverside-take.json) by the contents of the files, so a renamed or twice-downloaded file is still recognised.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import time

from smf import brands
from smf.video.common import (VideoError, as_brand, has_audio, probe_duration, probe_shape, read_json,
                              recording_dir, write_json_atomic)

RECORD = "riverside-take.json"
VIDEO = (".mp4", ".mov", ".mkv", ".webm", ".m4v")
UNFINISHED = (".crdownload", ".part", ".partial", ".download", ".opdownload")
LOOKS_LIKE = re.compile(r"riverside|screen[ _-]?share|\bcfr\b|aligned|"
                        r"-[0-9a-f]{8}(?:-[0-9a-f]{4,12}){3,4}-\d+", re.I)
ALIGNED = re.compile(r"(?<![a-z])cfr(?![a-z])|aligned", re.I)
SCREEN = re.compile(r"screen[ _-]?share|(?<![a-z])screen(?![a-z])", re.I)
TAKE_NUMBER = re.compile(r"-[0-9a-f]{8}(?:-[0-9a-f]{4,12}){3,4}-(\d+)(?!\d)", re.I)
SAME_LENGTH = 1.0             # seconds
SAME_VISIT = 6 * 3600.0       # tracks of one take are normally downloaded together
STILL_CHANGING = 120.0        # a file touched this recently is measured twice
CHUNK = 1 << 20


def fingerprint(path):
    """The file's size and its first and last megabyte: enough to know a recording again, without reading
    many gigabytes every time somebody asks whether anything is new."""
    size = os.path.getsize(path)
    h = hashlib.sha256(str(size).encode("ascii"))
    with open(path, "rb") as f:
        h.update(f.read(CHUNK))
        f.seek(max(0, size - CHUNK))
        h.update(f.read(CHUNK))
    return h.hexdigest()


def filed():
    """{fingerprint: (brand folder, recording)} for every brand, so one company's recording is not filed with another."""
    out = {}
    for name in brands.list_brands():
        root = os.path.join(brands.CLIENT_DIR, name, "Inputs", "Recordings")
        for recording in sorted(os.listdir(root)) if os.path.isdir(root) else []:
            path = os.path.join(root, recording, RECORD)
            if not recording.startswith(".") and os.path.isfile(path):
                for t in read_json(path, "The note of what was filed in '%s'" % recording).get("tracks", []):
                    out[t["fingerprint"]] = (name, recording)
    return out


def track(path):
    """What one downloaded file is."""
    name = os.path.basename(path)
    if probe_shape(path)["orientation"] == "unknown":
        raise VideoError("'%s' has no picture in it. Download the video track, not only the sound." % name)
    number = TAKE_NUMBER.search(name)
    return {"path": os.path.abspath(path), "name": name, "role": "screen" if SCREEN.search(name) else "face",
            "seconds": round(probe_duration(path), 3), "aligned": bool(ALIGNED.search(name)),
            "number": int(number.group(1)) if number else None, "downloaded": os.path.getmtime(path),
            "fingerprint": fingerprint(path)}


def _still_downloading(path, wait):
    if any(os.path.exists(path + end) for end in UNFINISHED):
        return True
    before = os.stat(path)
    if not before.st_size:
        return True
    if time.time() - before.st_mtime < STILL_CHANGING:
        time.sleep(wait)
        after = os.stat(path)
        return (after.st_size, after.st_mtime) != (before.st_size, before.st_mtime)
    return False


def downloads():
    return os.path.join(os.path.expanduser("~"), "Downloads")


def look(folder=None, wait=1.0):
    """{"takes", "filed", "waiting", "unreadable", "others"} for one folder (not the folders inside it)."""
    folder = os.path.abspath(folder or downloads())
    if not os.path.isdir(folder):
        raise VideoError("There is no folder at '%s', so nothing was looked at. Say which folder the Riverside "
                         "downloads are in." % folder)
    known, tracks = filed(), []
    out = {"folder": folder, "takes": [], "filed": [], "waiting": [], "unreadable": [], "others": 0}
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if name.lower().endswith(UNFINISHED):
            out["waiting"].append(name)
            continue
        if name.startswith(".") or not name.lower().endswith(VIDEO) or not os.path.isfile(path):
            continue
        if not LOOKS_LIKE.search(name):
            out["others"] += 1
            continue
        try:
            if _still_downloading(path, wait):
                out["waiting"].append(name)
                continue
            t = track(path)
        except (OSError, VideoError) as e:
            out["unreadable"].append((name, str(e) if isinstance(e, VideoError) else "it could not be opened"))
            continue
        if t["fingerprint"] in known:
            out["filed"].append((name,) + known[t["fingerprint"]])
        elif t["fingerprint"] not in {x["fingerprint"] for x in tracks}:      # the same file downloaded twice
            tracks.append(t)
    out["takes"] = pair(tracks)
    return out


def how_alike(a, b):
    """0 when two tracks are not the same take, 1 when they may be, 2 when name, time and length all agree."""
    if a["number"] is not None and b["number"] is not None and a["number"] != b["number"]:
        return 0
    if abs(a["downloaded"] - b["downloaded"]) > SAME_VISIT:
        return 0
    if abs(a["seconds"] - b["seconds"]) <= SAME_LENGTH:
        return 2
    # An aligned track is filled in at the front, not at the end: a screen that stopped being shared is shorter.
    screens = [t for t in (a, b) if t["role"] == "screen"]
    if len(screens) == 1 and a["aligned"] and b["aligned"]:
        face = b if screens[0] is a else a
        return 1 if screens[0]["seconds"] < face["seconds"] else 0
    return 0


def pair(tracks):
    """Tracks -> takes, newest first. A take that could be put together in more than one way says so."""
    takes = []
    for t in sorted(tracks, key=lambda t: (t["role"] == "screen", t["downloaded"])):
        fits = []
        for take in takes:
            if t["role"] == "screen" and any(x["role"] == "screen" for x in take["tracks"]):
                continue
            score = min(how_alike(t, x) for x in take["tracks"])
            if score:
                fits.append((score, -abs(t["downloaded"] - take["tracks"][0]["downloaded"]), take))
        if not fits:
            takes.append({"id": t["fingerprint"][:6], "tracks": [t], "unsure": []})
            continue
        fits.sort(key=lambda f: f[:2], reverse=True)
        score, _near, take = fits[0]
        if score == 1:
            take["unsure"].append("'%s' is shorter than the face video. That is normal if the sharing stopped early."
                                  % t["name"])
        if len([f for f in fits if f[0] == score]) > 1:
            take["unsure"].append("'%s' would fit more than one recording equally well." % t["name"])
        take["tracks"].append(t)
    return sorted(takes, key=lambda k: -max(t["downloaded"] for t in k["tracks"]))


def _windows_safe(name):
    if re.search(r'[<>"|?*]', name) or name.rstrip(". ") != name:
        raise VideoError("A recording's name cannot contain any of < > \" | ? * or end in a full stop, because some "
                         "computers refuse such a folder. Choose a simpler name.")
    return name


def file_take(brand, recording, faces, screen=None, screen_late=None, say=None):
    """Copy one take into the brand's Recordings folder. `faces` and `screen` are paths. Returns the record.

    screen_late   seconds the shared screen's file started after the face's, when a person measured it.
                  Needed only for tracks that are not on one timeline."""
    say = say or (lambda _t: None)
    brand = as_brand(brand)
    dest = recording_dir(brand, _windows_safe(recording))
    if os.path.exists(dest):
        raise VideoError("There is already a recording called '%s'. Nothing was copied. Choose another name." % recording)
    tracks = []
    for role, path in [("face", p) for p in faces] + ([("screen", screen)] if screen else []):
        if not path or not os.path.isfile(path):
            raise VideoError("'%s' could not be found, so nothing was copied." % (path or "that file"))
        if _still_downloading(path, 1.0):
            raise VideoError("'%s' is still downloading. Nothing was copied. Try again when it has finished."
                             % os.path.basename(path))
        tracks.append(dict(track(path), role=role))
    if not faces:
        raise VideoError("A take needs at least one video of a person. Only a shared screen was given.")
    if len({t["fingerprint"] for t in tracks}) != len(tracks):
        raise VideoError("The same file was given twice, so nothing was copied.")
    known = filed()
    for t in tracks:
        if t["fingerprint"] in known:
            raise VideoError("'%s' was already filed, as '%s' in %s. Nothing was copied."
                             % ((t["name"],) + known[t["fingerprint"]][::-1]))
        if t["role"] == "face" and not has_audio(t["path"]):
            raise VideoError("'%s' has no sound in it, so it cannot be the video of a person talking. If it is the "
                             "shared screen, give it as the screen." % t["name"])

    notes = []
    if screen and screen_late is None:
        face, shared = tracks[0], tracks[-1]
        if len(faces) == 1 and not how_alike(face, dict(shared, downloaded=face["downloaded"])):
            raise VideoError("'%s' and '%s' are not on one timeline as far as can be told: they are %.1f and %.1f seconds "
                             "long. Download both again as \"Aligned video\". If Riverside does not offer that, find a "
                             "moment that shows in both and say how many seconds later the screen file started, with "
                             "--screen-late. Nothing was copied."
                             % (face["name"], shared["name"], face["seconds"], shared["seconds"]))
        if not (face["aligned"] and shared["aligned"]):
            notes.append("These do not carry the name of Aligned downloads. Watch one moment where something is "
                         "clicked on the screen, to be sure the two run together.")

    need = sum(os.path.getsize(t["path"]) for t in tracks)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if shutil.disk_usage(os.path.dirname(dest)).free < need * 1.1:
        raise VideoError("The copies need %.1f GB and this disk does not have that much room. Nothing was copied."
                         % (need / 1e9))
    working = os.path.join(os.path.dirname(dest), ".filing-" + tracks[0]["fingerprint"][:12])
    shutil.rmtree(working, ignore_errors=True)               # what an earlier, stopped copy left: copies only
    os.makedirs(working)
    try:
        entries, seen = [], 0
        for t in tracks:
            seen += t["role"] == "face"
            clean = "Screen" if t["role"] == "screen" else "Face" if len(faces) == 1 else "Camera %s" % chr(64 + seen)
            clean += os.path.splitext(t["name"])[1].lower()
            say("Copying '%s' as '%s' (%.1f GB)..." % (t["name"], clean, os.path.getsize(t["path"]) / 1e9))
            shutil.copy2(t["path"], os.path.join(working, clean))
            if fingerprint(os.path.join(working, clean)) != t["fingerprint"]:
                raise VideoError("The copy of '%s' is not the same as the original, so nothing was filed. Is it still "
                                 "downloading?" % t["name"])
            entries.append({"role": t["role"], "file": clean, "original": t["name"], "seconds": t["seconds"],
                            "aligned": t["aligned"], "fingerprint": t["fingerprint"]})
        sound = ""
        if len(faces) > 1:                                   # each track holds one voice, so no single one will do
            people = [t for t in tracks if t["role"] == "face"]
            lengths = [t["seconds"] for t in people]
            if all(t["aligned"] for t in people) or max(lengths) - min(lengths) <= SAME_LENGTH:
                from smf.addons.riverside import voices
                say("Putting everybody's voice into '%s'..." % voices.EVERYONE)
                voices.mix([os.path.join(working, e["file"]) for e in entries if e["role"] == "face"],
                           os.path.join(working, voices.EVERYONE))
                sound = voices.EVERYONE
            else:
                notes.append("These cameras are not on one timeline as far as can be told, so their voices were not put "
                             "into one file. Download each person again as \"Aligned video\" and file them again under "
                             "another name.")
        record = {"schema": 1, "kind": "riverside take", "brand": brand.id, "recording": recording,
                  "filed_at": time.strftime("%Y-%m-%d %H:%M:%S"), "screen_late": float(screen_late or 0.0),
                  "tracks": entries, "sound": sound, "notes": notes}
        write_json_atomic(os.path.join(working, RECORD), record)
        brands.replace_patiently(working, dest)
    finally:
        shutil.rmtree(working, ignore_errors=True)
    return record


def load(brand, recording):
    brand = as_brand(brand)
    path = os.path.join(recording_dir(brand, recording), RECORD)
    if not os.path.isfile(path):
        raise VideoError("'%s' was not filed from Riverside. File the take first." % recording)
    record = read_json(path, "The note of what was filed in '%s'" % recording)
    if record.get("brand") != brand.id:
        raise VideoError("The recording in this folder was filed for '%s', not for %s. Nothing was done."
                         % (record.get("brand"), brand.name))
    return record
