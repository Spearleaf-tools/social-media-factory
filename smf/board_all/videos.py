"""videos.py - one brand's finished videos, to watch and to mark "OK to post" or "send back".

Listed: delivered clips (the copy in Output), finished films, and long videos. Only a file inside the
brand's own Output folder is ever played; a path or a link that leads out of it is refused. What a
person pressed is kept by posting/finished.py. The sign-offs the other tools keep are shown beside
each video and never written here."""
from __future__ import annotations

import os
import re

from smf.posting import compliance as C
from smf.posting import finished as FIN
from smf.posting import send as SEND
from smf.posting import state as S
from smf.studio import claims
from smf.studio import posts as P
from smf.video import common as VC
from smf.video import montage as MO
from smf.video import variants as VV
from smf.youtube import approvals as AP
from smf.youtube import video as Y

NOTE_LIMIT = 1000


def playable(brand, rel):
    """The real path of a video inside this brand's Output folder, or None. Checked after links are followed."""
    if not isinstance(rel, str) or os.path.isabs(rel) or re.match(r"^[\\/]|^[A-Za-z]:", rel):
        return None
    home = os.path.realpath(brand.home)
    output = os.path.realpath(brand.path("Output"))
    real = os.path.realpath(os.path.join(brand.home, *[p for p in re.split(r"[\\/]+", rel) if p not in ("", ".")]))
    inside = lambda path, folder: os.path.normcase(path).startswith(os.path.normcase(folder) + os.sep)
    if not (inside(output, home) and inside(real, output)):
        return None
    if os.path.splitext(real)[1].lower() not in FIN.VIDEO_EXTENSIONS or not os.path.isfile(real):
        return None
    return real


def _clips(brand, bad):
    out = []
    for rec in VC.list_recordings(brand):
        path = VV.variants_dir(brand, rec, "deliveries.json")
        if not os.path.isfile(path):
            continue
        try:
            found = {}
            for delivery in VC.read_json(path, "The record of deliveries")["deliveries"]:
                for v in delivery["videos"]:
                    if v.get("outcome") in ("delivered", "already"):
                        found[v["from"]] = v
            for rel, v in sorted(found.items()):
                said = ["Delivered: %s." % v.get("cleared", "no note of how it was cleared")]
                if v.get("signed_off"):
                    said.append("Signed off by %s." % v["signed_off"])
                out.append({"file": rel, "title": "%s, %s %s" % (rec, v["clip"], v["version"]), "kind": "Clip", "ref": rec,
                            "approval": " ".join(said)})
        except Exception:
            bad.append("The delivered clips of '%s' could not be read." % rec)
    return out


def _films(brand, bad):
    root = os.path.dirname(MO.film_dir(brand, "any"))
    out = []
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        film = os.path.join(root, name, MO.FILM_FILE)
        if not name.startswith(".") and os.path.lexists(film):
            out.append({"file": os.path.relpath(film, brand.home).replace(os.sep, "/"), "title": name,
                        "kind": "Film", "ref": name, "approval": ""})
    return out


def _long(brand, bad):
    out = []
    for video_id in Y.list_ids(brand):
        try:
            brief = Y.load(brand, video_id)
            rel = brief["release"].get("video")
            if not rel:
                continue
            final = next(r for r in AP.states(brand, brief) if r["step"] == "final")
            said = {AP.APPROVED: "You said yes to the final video on %s." % (final["record"].get("at", "")[:10]),
                    AP.CHANGED: "You said yes to it once, but it has changed since, so it needs a new yes.",
                    AP.WAITING: "Not approved as the final video yet."}[final["state"]]
            out.append({"file": rel, "title": brief.get("chosen_title") or video_id, "kind": "Long video", "ref": video_id,
                        "approval": said})
        except Exception:
            bad.append("The long video '%s' could not be read." % video_id)
    return out


def _sent(brand):
    """Fingerprints of videos the Factory has already handed to the scheduling service."""
    rows, _bad = S.read_lines(SEND.sent_log_path(brand))
    return {d for r in rows for d in r.get("media_sha256") or []}


_SHAS = {}


def _sha(real):
    """The page looks again and again: a file that has not changed is not read through each time."""
    s = os.stat(real)
    key = (real, s.st_mtime_ns, s.st_size)
    if key not in _SHAS:
        _SHAS[key] = P.file_sha256(real)
    return _SHAS[key]


def build(brand, now):
    bad, found = [], []
    for what, read in (("The delivered clips", _clips), ("The films", _films), ("The long videos", _long)):
        try:
            found += read(brand, bad)
        except Exception:
            bad.append("%s could not be read." % what)
    rows, standing, sent, record_ok = [], {}, set(), True
    try:
        rows, unreadable = FIN.read(brand)
        record_ok = not unreadable
        standing = FIN.latest(rows)
        sent = _sent(brand)
    except OSError:
        record_ok = False
    if not record_ok:
        bad.append("The record of what you pressed here could not be read, so nothing below says what you decided. "
                   "Videos are held from going out until it is repaired.")
        standing = {}
    for v in found:
        real = playable(brand, v["file"])
        v.update(playable=False, sha256="", state="", note="", changed=False, sent=False, why="")
        if not real:
            v["why"] = "It cannot be played here: the file is missing or is not inside this brand's Output folder."
            continue
        try:
            v["sha256"] = _sha(real)
        except OSError:
            v["why"] = "The file could not be opened."
            continue
        v["playable"] = True
        row = standing.get(v["sha256"])
        if row:
            v["state"], v["note"] = row["action"], row.get("note", "")
        else:
            v["changed"] = any(r.get("file") == v["file"] and r.get("sha256") != v["sha256"] for r in standing.values())
        v["sent"] = v["sha256"] in sent
    sign_off = ""
    if claims.regulated(brand):
        sign_off = "OK here does not replace the sign-off from %s." % C.signer(brand)
    return {"videos": found, "sign_off": sign_off, "can_decide": record_ok, "could_not_read": bad}


def decide(brand, file, sha256, action, note, now=None):
    """A person's button. Returns "" when saved, else why not. The video must still be the one they watched. An undo takes
    back what was said about that one video, also when a new one has its name by now."""
    note = " ".join(str(note or "").split())[:NOTE_LIMIT]
    if action not in (FIN.OK, FIN.BACK, FIN.UNDO):
        return "The page does not know that button. Nothing was saved."
    if action == FIN.BACK and not note:
        return "Say in a few words what is wrong, then send it back."
    real = playable(brand, file)
    if not real:
        return "That video is not in this brand's Output folder. Nothing was saved."
    if action != FIN.UNDO and P.file_sha256(real) != sha256:
        return "This video changed after the page showed it to you. Watch it again. Nothing was saved."
    rows, unreadable = FIN.read(brand)
    if unreadable:
        return "The record of finished videos could not be read, so nothing was saved. Ask your AI to repair it."
    if action == FIN.UNDO and sha256 not in FIN.latest(rows):
        return "This video was made again since then, so there is nothing to take back. Nothing was changed."
    name = os.path.basename(real)
    if name == MO.FILM_FILE:                        # every film file has the same name; its folder is the film's
        name = os.path.basename(os.path.dirname(real))
    FIN.add(brand, file, sha256, action, note if action == FIN.BACK else "", name, now)
    return ""
