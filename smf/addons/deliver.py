"""deliver.py - copy finished, approved work into a folder a client, an editor or a team can open.

    deliver setup    find or choose the shared folder for one brand, on this computer
    deliver preview  exactly what would be copied, and what is left out and why. Copies nothing
    deliver send     the same, and with --confirm it copies
    deliver check    compare what was delivered with what is in the folder now
    deliver watch    keep the Google Drive app open on this computer (drive_app.py; off until turned on)

The folder is an ordinary folder on this computer that an app keeps in step with the internet (Google
Drive for desktop, Dropbox, OneDrive). No key, no sign-in and no project is needed here.

WHAT LANDS THERE, the same shape every time:

    <shared folder>/<shoot or batch>/
        What is in this folder.txt                the list, in plain words
        0 FOR REVIEW - not approved yet/          only when asked for with --for-review
        1 Scripts/                                approved scripts and their teleprompter files
        2 Short videos/                           finished versions, each with its words beside it
        3 Long videos/                            a finished film or full edit
        4 Ready to post/                          one folder per approved post, with the order to post in

RULES
  * Only this brand's own approved work. Approval is worked out again now, from the same records the rest
    of the Social Media Factory uses, and never taken from an old list.
  * Copies only. Nothing is moved, deleted or shared, and a different file that is already there is never
    replaced: the new one is saved beside it as "(version 2)".
  * Copied is not online. The app uploads in its own time and this program cannot see when it is done.
  * Every delivery is written down before the first copy, in _state/deliveries/.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import unicodedata

from smf import bootstrap, brands, timers
from smf.addons import shared_folder as SF
from smf.posting import compliance as C
from smf.posting import hand_posted as H
from smf.posting.ledger import LedgerError, Lock
from smf.posting.shorts import ShortsError
from smf.posting.state import StateError
from smf.scripts import brief as B
from smf.scripts import manifest as SM
from smf.scripts import paths as SP
from smf.scripts import teleprompter as TP
from smf.studio import export as X
from smf.studio import posts as P
from smf.studio.files import StudioError, read_json
from smf.video import common as VC
from smf.video import deliver as VD
from smf.video import describe as D
from smf.video import gate as G
from smf.video import montage as MO
from smf.video import multicam as MC
from smf.video import multicam_verify as MV
from smf.video import variants as V

STATE_FILE = "delivery-folder.json"
RECEIPTS = "deliveries"
LIST_FILE = "What is in this folder.txt"
REVIEW = "0 FOR REVIEW - not approved yet"
STEPS = {"scripts": "1 Scripts", "clips": "2 Short videos", "long": "3 Long videos", "posts": "4 Ready to post"}
HOLDS = {REVIEW: "Waiting for a yes. Do not post or publish anything in here.",
         STEPS["scripts"]: "The approved words of each script, and the same words to read on camera (teleprompter).",
         STEPS["clips"]: "Finished short videos. Under each .txt file it says which video its words are for.",
         STEPS["long"]: "Finished long videos.",
         STEPS["posts"]: "One folder per approved post. Read README.txt first: it has the order to post in."}
NAME_MAX = 90
LONGEST = 190                       # leaves about 70 characters of Windows' 260 for where the folder sits there
ROOM_TO_SPARE = 1 << 30             # a drive app keeps its own copy on this disk while it uploads
NOT_FILES = {"desktop.ini", "thumbs.db", "icon\r"}
_POST_FILE = re.compile(r"\d+\.\w+|(?:post|alt-text|first-comment|link)\.txt", re.IGNORECASE)  # export.py's names
HERE = ("copied", "already", "version")
STUCK = ("Quit %s from its own menu, open it again, wait until it says it is up to date, then do this again. It "
         "carries on where it stopped.")


class DeliverError(StudioError):
    """Worded for the person."""


def _size(n):
    for unit in ("bytes", "KB", "MB"):
        if n < 1000:
            return "%d %s" % (n, unit)
        n /= 1000.0
    return "%.1f GB" % n


def _n(n, one):
    return "%d %s%s" % (n, one, "" if n == 1 else "s")


# ----------------------------------------------------------------------------- which folder
def _computer():
    """This computer's own mark. Its network name is no mark: a Mac's can change when it joins another network."""
    return timers.Computer().id


def _network_name():
    return platform.node() or "this computer"


def _state(brand_id, home):
    path = os.path.join(home, "_state", STATE_FILE)
    if not os.path.isfile(path):
        return {}
    data = read_json(path, "The note of where %s's work is delivered" % brand_id)
    if not isinstance(data, dict) or data.get("brand") != brand_id or not isinstance(data.get("computers"), dict):
        raise DeliverError("The note of where %s's work is delivered is not one of its own, so it was not used. Choose "
                           "the folder again with setup." % brand_id)
    computers, me, was = data["computers"], _computer(), _network_name()
    if me not in computers and isinstance(computers.get(was), dict):     # saved when a computer went by its name
        computers[me] = dict(computers[was], earlier_name=was)
    return computers


def saved_folder(brand):
    """The folder chosen for this brand on THIS computer, or None. Never one from another computer."""
    return (_state(brand.id, brand.home).get(_computer()) or {}).get("folder")


def _need_folder(brand):
    folder = saved_folder(brand)
    if not folder:
        raise DeliverError("No shared folder has been chosen for %s on this computer yet. Do setup first." % brand.name)
    return folder


def _app(folder):
    low = folder.replace("\\", "/").lower()
    if "/googledrive-" in low or "/google drive" in low or "/my drive" in low or "/shared drives" in low:
        return "Google Drive"
    return "Dropbox" if "/dropbox" in low else "OneDrive" if "/onedrive" in low else ""


def _app_running(folder):
    """True, False, or None when it was not or could not be looked at (only Google Drive's app is known here)."""
    if _app(folder) != "Google Drive":
        return None
    try:
        if sys.platform == "darwin":
            return subprocess.run(["pgrep", "-f", "/Google Drive.app/Contents/MacOS/Google Drive"],
                                  capture_output=True, timeout=10).returncode == 0
        if sys.platform == "win32":
            seen = subprocess.run(["tasklist", "/FI", "IMAGENAME eq GoogleDriveFS.exe"], capture_output=True, timeout=20)
            return b"googledrivefs.exe" in seen.stdout.lower() if seen.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def _app_notes(folder):
    running = _app_running(folder)
    if running is False:
        return ["The Google Drive app does not look like it is running on this computer. Nothing put in the folder goes "
                "online until it is open."]
    if running is None and _app(folder):
        return ["Not checked: whether the %s app is running on this computer." % _app(folder)]
    return []


def _upload_words(folder):
    app = _app(folder)
    return ("Copied into the shared folder on this computer. %s; this program cannot see when that is finished. Look at "
            "the app's own menu before you tell anyone it is there."
            % ("%s uploads it in its own time" % app if app
               else "If an app keeps that folder online, it uploads in its own time"))


def _is_top(path):
    """The folder is a whole drive, a whole account or a whole shared drive, not a folder inside one."""
    parts = [p for p in re.split(r"[\\/]+", path) if p]
    low = [p.lower() for p in parts]
    if len(low) < 2 or os.path.dirname(path) == path or (low[0] == "volumes" and len(low) == 2):
        return True
    if "cloudstorage" in low:
        inside = low[low.index("cloudstorage") + 1:]
        if len(inside) <= 1 or (len(inside) == 2 and inside[0].startswith("googledrive")):
            return True
    return (low[-1] in ("my drive", "shared drives", "google drive", "dropbox") or low[-1].startswith("onedrive")
            or low[-2] == "shared drives" or os.path.normcase(path) == os.path.normcase(os.path.expanduser("~")))


def _within(path, folder):
    path, folder = os.path.normcase(os.path.abspath(path)), os.path.normcase(os.path.abspath(folder))
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def warnings_for(brand, folder):
    """What the person should hear before this folder is saved for this brand."""
    out = []
    if _is_top(folder):
        out.append("That is the top of a whole drive, not a folder inside it. Everyone who can see the drive would see "
                   "this brand's work, mixed with everything else there. A folder of its own is safer.")
    for other in brands.list_brands():
        if other == brand.id:
            continue
        try:
            theirs = dict.fromkeys(c.get("folder") or "" for c in
                                   _state(other, os.path.join(brands.CLIENT_DIR, other)).values())
        except (StudioError, AttributeError):
            out.append("Could not read where %s's work is delivered, so nobody can say these two are kept apart." % other)
            continue
        for t in filter(None, theirs):
            if _within(folder, t):
                out.append("That folder is %s %s's delivery folder, so the people %s shares it with would see this "
                           "brand's work." % ("the same as" if _within(t, folder) else "inside", other, other))
            elif _within(t, folder):
                out.append("%s's delivery folder is inside that folder, so people given this one would see their work too."
                           % other)
    return out


def _likely_places():
    """(folder to look inside, look one level deeper) for the usual homes of a shared folder."""
    home = os.path.expanduser("~")
    if sys.platform == "win32":
        out = [(os.path.join("%s:\\" % c, name), False) for c in "DEFGHIJKLMNOPQRSTUVWXYZ"
               for name in ("My Drive", "Shared drives")]
    else:
        cloud = os.path.join(home, "Library", "CloudStorage")
        try:
            accounts = sorted(n for n in os.listdir(cloud) if not n.startswith("."))
        except OSError:
            accounts = []
        out = [(os.path.join(cloud, a), a.lower().startswith("googledrive")) for a in accounts] + [("/Volumes", False)]
    return out + [(os.path.join(home, n), False) for n in ("Google Drive", "My Drive", "Dropbox", "OneDrive")]


def find_folders():
    """(folders that look shared, notes). One helper per place, so one that hangs hides only itself."""
    found, notes = [], []
    for place, deeper in _likely_places():
        # A place that is missing costs nothing. shortcut: a disconnected Windows network drive can make this
        # look slow for some seconds; move it into the helper if that turns out to matter.
        if not os.path.lexists(place):
            continue
        try:
            said = SF.ask({"do": "folders", "path": place, "deeper": deeper})
        except SF.Stalled:
            said = {"error": "it did not answer"}
        if said.get("error"):
            notes.append("Could not look inside %s (%s)." % (place, said["error"]))
        found += [f for f in said.get("folders") or [] if f not in found and os.path.realpath(f) != os.sep
                  and not f.startswith(("/Volumes/com.apple.", "/Volumes/Recovery"))]     # the Mac's own
    return found, notes


def choose_folder(brand, folder, even_so=False, confirm=False):
    """Save the folder for this brand on this computer. Returns (saved, lines)."""
    folder = os.path.abspath(os.path.expanduser(folder))
    look = SF.ask({"do": "look", "path": folder})
    if look.get("error") or not look["ok"]:
        raise DeliverError("There is no folder at %s that this computer can open. Make it first, or check that the app "
                           "that keeps it in step is open. Nothing was saved." % folder)
    folder = look["real"]                               # a shortcut is followed, so two names cannot hide one folder
    factory, clients = os.path.realpath(bootstrap.ROOT), os.path.realpath(brands.CLIENT_DIR)
    if _within(folder, factory) or _within(folder, clients) or _within(clients, folder):
        raise DeliverError("That folder is part of the Social Media Factory's own files. Choose one outside it. Nothing "
                           "was saved.")
    warnings = warnings_for(brand, folder)
    lines = ["%s's finished work would go into: %s" % (brand.name, folder)] + ["Careful: " + w for w in warnings]
    lines += _app_notes(folder)
    if not confirm:
        return False, lines + ["Nothing was saved. Show this to the person, then run it again with --confirm."]
    if warnings and not even_so:
        return False, lines + ["Not saved because of the warning above. If the person has heard it and still wants this "
                               "folder, add --even-so."]
    test = SF.ask({"do": "probe", "path": folder})
    if test.get("error") or not test["ok"]:
        raise DeliverError("A small test file could not be written there (%s). If someone else shared the folder, ask "
                           "them for permission to edit. Nothing was saved." % test.get("error", "it came back wrong"))
    computers = dict(_state(brand.id, brand.home))
    computers[_computer()] = dict(computers.get(_computer()) or {}, folder=folder,
                                  chosen_at=time.strftime("%Y-%m-%d %H:%M:%S"))
    _save(os.path.join(brand.state_dir, STATE_FILE), {"brand": brand.id, "computers": computers})
    return True, lines + ["Saved for this computer. A small test file was written there and taken away again."]


def _save(path, data):
    brands.write_text_atomic(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n", newline="\n")


# ----------------------------------------------------------------------------- what may be delivered
class Plan(object):
    def __init__(self, brand):
        self.brand, self.items, self.left_out, self.notes, self.posts = brand, [], [], [], None

    def skip(self, what, why):
        self.left_out.append({"what": what, "why": why.rstrip(".")})

    def file(self, step, names, path, about, sha=None):
        """A file of this brand. One that leads anywhere else, by a link or a changed record, is refused."""
        if not _within(os.path.realpath(path), os.path.realpath(self.brand.home)):
            return self.skip(names[-1], "the file is not inside %s's own folder, so it may be another brand's"
                             % self.brand.name)
        now = V.sha256_of(path)
        if sha and now != sha:
            return self.skip(names[-1], "the file is not the one that was approved any more")
        self.items.append({"step": step, "names": names, "source": path, "from": VC.locate(self.brand, path),
                           "size": os.path.getsize(path), "sha256": now, "about": about})

    def words(self, step, names, text, about, origin, encoding="utf-8"):
        data = text.encode(encoding)
        self.items.append({"step": step, "names": names, "data": data, "from": origin, "size": len(data),
                           "sha256": hashlib.sha256(data).hexdigest(), "about": about})


def _plan_clips(plan, recording, review):
    """Versions that every check still lets out today AND that were put in the brand's video inbox, which is
    the step a person says yes to. With `review`, the ones that are made and not that far."""
    brand, step = plan.brand, STEPS["clips"]
    # Every gate is asked again by the tool that owns it. A person's "I watched it" is looked up below, never given here.
    said = VD.deliver(brand, recording, dry_run=True, watched_by="an earlier delivery", allow_unverified_words=True)
    path, earlier = V.variants_dir(brand, recording, "deliveries.json"), []
    if os.path.isfile(path):
        earlier = [d for d in read_json(path, "The record of which clips were finished").get("deliveries", [])
                   if d.get("brand") == brand.id]
    was = {(v["clip"], v["version"], v["sha256"]): v for d in earlier for v in d["videos"] if v["outcome"] in HERE + ("delivered",)}
    let_through = {(w["clip"], w["version"], w["platform"]) for d in earlier for w in d["words"]
                   if w.get("let_through_by_a_person")}
    verdicts = D.verdicts(brand, recording)
    approved = {(v["clip"], v["version"]): v for v in said["videos"] if (v["clip"], v["version"], v["sha256"]) in was}
    why_not = {(r["clip"], r["version"]): r["why"] for r in said["refused"]}

    if review:
        for e in V.load_log(brand, recording):
            key, name = (e["clip"], e["version"]), os.path.basename(e.get("file") or "")
            if e.get("status") != "ok" or (key in approved and not e.get("preview")):
                continue
            real = brand.path(*e["file"].split("/"))
            if e.get("gate") not in ("SHIP", G.HOLD) or not os.path.isfile(real):
                plan.skip(name, "it is marked as not for posting" if os.path.isfile(real) else "the file is missing")
                continue
            plan.file(step, [name], real, "NOT approved: %s" % why_not.get(key, "nobody has said yes to it yet"), e.get("sha256"))
        if approved:
            plan.notes.append("%s already approved, so left out of the review folder." % _n(len(approved), "version"))
        return
    for key, why in why_not.items():
        plan.skip("%s %s" % key, why)
    for v in said["videos"]:
        key = (v["clip"], v["version"])
        if key not in approved:
            plan.skip(v["file"], "it has not been put in the brand's video inbox yet, which is where a person says yes to it")
            continue
        stem, texts = os.path.splitext(v["file"])[0], []
        for (clip, version, network), w in sorted(verdicts.items()):
            if (clip, version) != key:
                continue
            name = "%s%s.txt" % (stem, "." + network if network else "")
            if w["sourcing"] == "unverified" and (clip, version, network) in let_through:
                beside = os.path.join(VD.inbox_for(brand, recording), name)      # let through means THESE words
                ok = os.path.isfile(beside) and SP.read_text(beside, name).strip() == w["text"].strip()
            else:
                ok = w["sourcing"] == "passed"
            if ok:
                texts.append((name, w["text"].strip() + "\n"))
            else:
                plan.skip(name, "these words have not passed their check")
        if v["disclaimer_in_words"] and not texts:
            plan.skip(v["file"], "its disclaimer belongs in the words under it, and none are ready")
            continue
        about = was[key + (v["sha256"],)]["cleared"] + (", signed off by %s" % v["signed_off"] if v["gate"] == G.HOLD else "")
        plan.file(step, [v["file"]], brand.path(*v["from"].split("/")), about, v["sha256"])
        for name, text in texts:
            plan.words(step, [name], text, "words for %s" % v["file"], "the checked words for %s" % recording)
        if not texts:
            plan.notes.append("%s has no checked words to go with it." % v["file"])


def _named(title, ending):
    """A file name whose ending survives, however long the title is (`_safe_file` cuts the end off a long one)."""
    return X.safe_name(title, NAME_MAX - len(os.path.splitext(ending)[0])) + ending


def _plan_scripts(plan, batch, review):
    brand, step = plan.brand, STEPS["scripts"]
    for e in SM.load(brand, batch)["scripts"]:
        if e["status"] in ("pitched", SM.CUT):
            continue
        name = "%s %s" % (e["id"], e.get("title") or e.get("slug") or "script")
        text = SM.script_text(brand, batch, e)
        if text is None or B.parse(text).unwritten:
            plan.skip(name, "it is not written yet")
            continue
        sha = SM.file_sha(text)
        yes = SM.where(e, sha) in ("validated", "recorded") and (e.get("words_yes") or {}).get("sha") == sha
        if yes == review:
            plan.skip(name, "it is already approved, so it is not for review" if yes
                      else "nobody has said yes to these exact words yet")
            continue
        about = "its exact words were approved" if yes else "NOT approved yet"
        if e.get("needs_sign_off"):
            about += "; the video also needs a sign-off from %s before it goes out" % C.signer(brand)
        plan.file(step, [name + ".txt"], SP.file_in_batch(brand, batch, e["script_file"]), about)
        state, why = TP.state(brand, batch, e, B.parse(text))
        if state == "current":
            plan.file(step, [_named(name, " - teleprompter.txt")], SP.file_in_batch(brand, batch, e["teleprompter_file"]),
                      "the same words, to read on camera")
        else:
            plan.notes.append("%s goes without a teleprompter file. %s" % (name, why))


def _plan_long(plan, name, review, approved_by):
    """A film, or a full two-camera edit. The Factory checks how they were made but keeps no record of a yes to
    one, so a person's name is asked for and written on the receipt."""
    brand, found = plan.brand, False
    film, edit = os.path.join(MO.film_dir(brand, name), MO.FILM_FILE), MC.multicam_dir(brand, name, MC.EDIT_NAME + ".mp4")
    for video, report, label, good in (
            (film, os.path.join(os.path.dirname(film), MO.REPORT_FILE), name, lambda r: r.get("dry_run") is False),
            (edit, os.path.splitext(edit)[0] + MV.REPORT_SUFFIX, name + " - full edit",
             lambda r: r.get("pass") is True and r.get("brand") == brand.id)):
        if not os.path.isfile(video):
            continue
        found = True
        # The report is written after the video it describes. Two seconds allow for disks that round times.
        if not os.path.isfile(report) or os.path.getmtime(report) + 2 < os.path.getmtime(video) \
                or not good(read_json(report, "The check of '%s'" % label)):
            plan.skip(label, "it has not passed its check since it was last made")
            continue
        if not review:
            who = (brand.data.get("compliance") or {}).get("sign_off_by") or ""
            regulated = (brand.data.get("business") or {}).get("regulated") or "none"
            if not approved_by:
                plan.skip(label, "nobody has said they watched it and it is ready. Ask, then add --approved-by with their name")
                continue
            if regulated != "none" and " ".join(who.split()).lower() != approved_by.lower():
                plan.skip(label, "%s works in a regulated field, so the yes has to come from %s"
                          % (brand.name, who or "the person who signs off, and the brand's settings name nobody"))
                continue
        plan.file(STEPS["long"], [label + ".mp4"], video,
                  "NOT approved yet" if review else "%s said it is ready" % approved_by)
        credits = os.path.join(os.path.dirname(video), MO.CREDITS_FILE)
        if video == film and os.path.isfile(credits):
            plan.file(STEPS["long"], [_named(label, " - credits.txt")], credits, "who to credit for the footage")
    if not found:
        raise DeliverError("%s has no finished film or full two-camera edit called '%s'." % (brand.name, name))


def _plan_posts(plan, run):
    """The posts in one ready-to-post folder that are still exactly what was approved, and not out already."""
    brand, step = plan.brand, STEPS["posts"]
    home = brand.path("Output", "ready-to-post", VC.safe_name(run, "ready-to-post folder"))
    if not os.path.isfile(os.path.join(home, X.MANIFEST)):
        raise DeliverError("%s has no ready-to-post folder called '%s'. Save the approved posts to one first."
                           % (brand.name, run))
    listed = read_json(os.path.join(home, X.MANIFEST), "The list of posts in '%s'" % run)
    if not isinstance(listed, dict) or listed.get("brand") != brand.id or not isinstance(listed.get("posts"), list):
        raise DeliverError("The ready-to-post folder '%s' does not belong to %s. Nothing was read from it." % (run, brand.name))
    marks, bad = H.read_marks(brand)
    if bad:
        plan.notes.append("%s of the record of posts put up by hand could not be read, so a post that is already up may "
                          "be listed here." % _n(bad, "line"))
    good = []
    for e in listed["posts"]:
        label = str(e.get("folder") or "")
        problem, files, when = _post_files(brand, home, e, marks)
        if problem:
            plan.skip(label or "a post", problem)
            continue
        day, _space, clock = when.partition(" ")
        good.append(dict(e, date=day, time=clock))          # it may have been moved since the folder was saved
        for name, sha in files:
            plan.file(step, [label, name], os.path.join(home, label, name), "approved on the review page", sha)
    if good:
        plan.posts = (run, good)
        plan.words(step, ["README.txt"], X._readme(brand, run, good), "the order to post in", "made for this delivery")
        plan.words(step, ["schedule.csv"], X._schedule_csv(brand, good), "the same order as a table", "made for this delivery",
                   "utf-8-sig")


def _post_files(brand, home, e, marks):
    """(why it may not go, None, "") or (None, [(file name, fingerprint it must have)], the time it is planned for now)."""
    folder, batch = str(e.get("folder") or ""), os.path.basename(str(e.get("batch") or ""))
    if not folder or folder != X.safe_name(folder):
        return "its folder name in the list is not one the Factory makes", None, ""
    try:
        posts, _meta = P.load_batch(brand.path("Output", "batches", batch), brand.id)
        post = next((p for p in posts if p.id == e.get("post_id")), None)
    except (OSError, ValueError, TypeError, AttributeError):
        return "its batch could not be read as one of %s's, so nobody can say it is approved" % brand.name, None, ""
    if post is None:
        return "it is no longer in its batch", None, ""
    if (batch, post.id) in marks:
        return "it is already recorded as put up by hand", None, ""
    if post.status not in ("approved", "exported"):
        return "it is marked '%s' now, so it is not one to post by hand" % post.status, None, ""
    digests = P.media_digests(post)
    if P.approval_sha(post, digests) != e.get("sha"):
        return "the post or its pictures changed after it was saved to this folder", None, ""
    files = [("%d%s" % (n, os.path.splitext(raw)[1].lower()), d) for n, (raw, d) in enumerate(zip(post.media_paths, digests), 1)]
    for name, text in (("post.txt", X.post_text(post)), ("alt-text.txt", post.alt_text),
                       ("first-comment.txt", post.first_comment), ("link.txt", post.link)):
        if text and text.strip():
            files.append((name, hashlib.sha256(text.encode("utf-8")).hexdigest()))
    for name, sha in files:
        path = os.path.join(home, folder, name)
        if not os.path.isfile(path) or V.sha256_of(path) != sha:
            return "%s in its folder is not what was approved" % name, None, ""
    return None, files, post.scheduled_time_local or ""


def _safe_file(name):
    stem, ext = os.path.splitext(name)
    return X.safe_name(stem, NAME_MAX) + re.sub(r"[^.A-Za-z0-9]", "", ext)


def make_plan(brand, clips=None, scripts=None, long_video=None, posts=None, into=None, review=False, approved_by=""):
    """Everything asked for, as a Plan whose items each have `rel`, their place under the shared folder."""
    if not (clips or scripts or long_video or posts):
        raise DeliverError("Say what to deliver.\n" + "\n".join(whats_there(brand)))
    if review and posts:
        raise DeliverError("Posts are looked over on the review page, not in a shared folder. Leave the posts out, or "
                           "deliver them once they are approved.")
    plan, approved_by = Plan(brand), " ".join((approved_by or "").split())
    if scripts:
        _plan_scripts(plan, scripts, review)
    if clips:
        _plan_clips(plan, clips, review)
    if long_video:
        _plan_long(plan, long_video, review, approved_by)
    if posts:
        _plan_posts(plan, posts)
    plan.into = X.safe_name(into or clips or long_video or scripts or "Posts %s" % posts, 60)
    plan.review = review
    taken, keep = set(), []
    for i in plan.items:
        names = [X.safe_name(n) for n in i["names"][:-1]] + [_safe_file(i["names"][-1])]
        i["rel"] = "/".join([plan.into] + ([REVIEW] if review else []) + [i["step"]] + names)
        same = unicodedata.normalize("NFC", i["rel"]).casefold()        # one name to Windows and to a Mac
        if same in taken:
            stem, ext = os.path.splitext(i["rel"])
            i["rel"] = "%s %s%s" % (stem, hashlib.sha256(i["from"].encode("utf-8")).hexdigest()[:6], ext)
            same = i["rel"].casefold()
        if len(i["rel"]) > LONGEST:
            plan.skip(i["names"][-1], "its name and folders are too long for a Windows computer. Use a shorter folder name "
                      "with --into")
            continue
        taken.add(same)
        keep.append(i)
    plan.items = keep
    return plan


def whats_there(brand):
    """What this brand has that could be asked for, by name. Says nothing about what is approved."""
    def inside(*parts):
        folder = brand.path(*parts)
        return sorted(n for n in os.listdir(folder) if not n.startswith(".")) if os.path.isdir(folder) else []
    recordings = VC.list_recordings(brand)
    rows = (("Short videos (--clips)", [r for r in recordings if os.path.isfile(V.manifest_path(brand, r))]),
            ("Scripts (--scripts)", SP.list_batches(brand)),
            ("Long videos (--long-video)",
             [n for n in inside("Output", "video", "films") if os.path.isfile(brand.path("Output", "video", "films", n, MO.FILM_FILE))]
             + [r for r in recordings if os.path.isfile(MC.multicam_dir(brand, r, MC.EDIT_NAME + ".mp4"))]),
            ("Ready-to-post folders (--posts)", inside("Output", "ready-to-post")))
    return ["  %s: %s" % (name, ", ".join(have) or "none yet") for name, have in rows]


# ----------------------------------------------------------------------------- receipts
def _receipts(brand):
    """Every delivery of this brand, oldest first. One that cannot be read stops the work: it is never "no delivery"."""
    folder, out, me = os.path.join(brand.state_dir, RECEIPTS), [], _computer()
    was = (_network_name(), (_state(brand.id, brand.home).get(me) or {}).get("earlier_name"))
    # by the second, then "X.json" before "X 2.json", which is how `send` names two within one second
    for name in sorted(os.listdir(folder), key=lambda n: (n[:17], len(n), n)) if os.path.isdir(folder) else []:
        if name.startswith(".") or not name.endswith(".json"):
            continue
        r = read_json(os.path.join(folder, name), "The receipt '%s'" % name)
        if not isinstance(r, dict) or r.get("brand") != brand.id or not isinstance(r.get("items"), list):
            raise DeliverError("The receipt '%s' is not one of %s's. Nothing was done. Look at it before going on."
                               % (name, brand.name))
        if r.get("computer") in was:
            r["computer"] = me
        out.append(r)
    return out


def _delivered(receipts, folder):
    """{name in the shared folder: item} of what the receipts say was put in THIS folder. The newest wins.
    `delivered_at` is when it was copied; `sent` is the last delivery it was part of, by its place in `receipts`."""
    out = {}
    for n, r in enumerate(receipts):
        if r["computer"] == _computer() and r["folder"] == folder:
            for i in r["items"]:
                if i["outcome"] in HERE:
                    first = out.get(i["rel"], {}).get("delivered_at") if i["outcome"] == "already" else None
                    out[i["rel"]] = dict(i, delivered_at=first or r["started_at"], into=r["into"], sent=n)
    return out


def _list_text(brand, into, items):
    lines = [into, "", "Work from: %s" % brand.name, "Brand id: %s" % brand.id, "",
             "These are copies. Changing or deleting one here does not change the original.", ""]
    mine = sorted((i for i in items.values() if i["into"] == into), key=lambda i: i["rel"])
    newest = {}
    for i in sorted(mine, key=lambda i: i["sent"]):
        newest[i["asked"]] = i["rel"]

    def now(place, name):
        """What the newest file asked for under this name is called in the folder `place`."""
        return newest.get("%s/%s" % (place, name), name).rsplit("/", 1)[-1]
    step = None
    for i in mine:
        parts = i["rel"].split("/")[1:]
        top = parts[0]
        if top != step:
            lines += ["", top, "  " + HOLDS.get(top, "").replace("README.txt", now("%s/%s" % (into, top), "README.txt")), ""]
            step = top
        lines.append("  %s  (%s, copied %s)" % ("/".join(parts[1:]), _size(i["size"]), i["delivered_at"][:10]))
        about, use = i["about"], newest[i["asked"]]
        if about.startswith("words for ") and use == i["rel"]:
            about = "words for %s" % now(i["asked"].rpartition("/")[0], about[len("words for "):])
        lines.append("      %s" % about)
        if use != i["rel"]:
            same_name = use.rsplit("/", 1)[-1] == parts[-1]                 # then it is their folders that differ
            lines.append("      OLDER. Use %s instead." % "/".join(use.split("/")[-2 if same_name else -1:]))
    return "\n".join(lines) + "\n"


# ----------------------------------------------------------------------------- preview and send
def _place_jobs(items, folder, known, scratch=None):
    jobs = []
    for n, i in enumerate(items):
        source = i.get("source")
        if scratch and source is None:
            source = os.path.join(scratch, str(n))
            with open(source, "wb") as f:
                f.write(i["data"])
        jobs.append({"do": "place", "root": folder, "rel": i["rel"], "size": i["size"], "sha256": i["sha256"],
                     "source": source, "dry": scratch is None,
                     "known": [rel for rel, k in known.items() if k["sha256"] == i["sha256"]]})
    return jobs


def _settle_posts(brand, plan, folder, known):
    """A post's folder goes there whole. The README sends a person to "post.txt" and to the pictures by number, so
    when something else already has one of those names, the whole post goes into "<its folder> (version 2)", and the
    README and the table name the folders really used."""
    left, placed = {}, {}
    for i in plan.items:
        if i["step"] == STEPS["posts"] and len(i["names"]) == 2:
            i.setdefault("asked", i["rel"])
            left.setdefault(i["asked"].rpartition("/")[0], []).append(i)
    for n in range(1, 100):
        if not left:
            break
        homes = {asked: asked + (" (version %d)" % n if n > 1 else "") for asked in left}
        for asked, items in left.items():
            placed[asked.rsplit("/", 1)[-1]] = homes[asked].rsplit("/", 1)[-1]
            for i in items:
                i["rel"] = "%s/%s" % (homes[asked], i["asked"].rsplit("/", 1)[-1])
        tries = _place_jobs([i for items in left.values() for i in items], folder, known)
        clash = {job["rel"].rpartition("/")[0] for job, said in SF.run(tries) if said.get("outcome") == "version"}
        scans = [{"do": "scan", "root": folder, "rel": homes[asked]} for asked in left]
        for asked, (_job, said) in zip(list(left), SF.run(scans)):
            own = {i["rel"].rsplit("/", 1)[-1].casefold() for i in left[asked]}
            if any(_POST_FILE.fullmatch(f) and f.casefold() not in own for f in said.get("files") or []):
                clash.add(homes[asked])                     # a picture or a comment left from another version of it
        left = {asked: items for asked, items in left.items() if homes[asked] in clash}
    if plan.posts:
        run, posts = plan.posts
        posts = [dict(e, folder=placed.get(e["folder"], e["folder"])) for e in posts]
        guides = {"README.txt": X._readme(brand, run, posts).encode("utf-8"),
                  "schedule.csv": X._schedule_csv(brand, posts).encode("utf-8-sig")}
        for i in plan.items:
            if i["step"] == STEPS["posts"] and len(i["names"]) == 1:
                data = guides[i["names"][0]]
                i.update(data=data, size=len(data), sha256=hashlib.sha256(data).hexdigest())


def _outcome(item, said):
    """A copy that went into another folder than the one asked for is a new version, whatever its own name."""
    out = said.get("outcome", "failed")
    return "version" if out == "copied" and item.get("asked", item["rel"]) != item["rel"] else out


def _open_folder(brand, plan, folder):
    """Stop unless the folder is there and its `into` folder is free or this brand's."""
    if SF.ask({"do": "look", "path": folder}).get("ok") is not True:
        raise DeliverError("The shared folder is not there right now (%s), so nothing was copied and nothing can be said "
                           "about what is in it. Open the app that keeps it in step, or choose the folder again with setup."
                           % folder)
    said = SF.ask({"do": "read", "root": folder, "rel": "%s/%s" % (plan.into, LIST_FILE)})
    if said.get("error"):
        raise DeliverError("The list in '%s' could not be read (%s), so nobody can say whose folder it is. Nothing was "
                           "copied." % (plan.into, said["error"]))
    owner = re.search(r"^Brand id: (\S+)$", said["text"] or "", re.M)
    if owner and owner.group(1) != brand.id:
        raise DeliverError("The folder '%s' there holds %s's work. Nothing was copied. Choose another name with --into."
                           % (plan.into, owner.group(1)))


def preview(brand, plan, folder):
    """What sending would do, item by item. Fills in each item's outcome. Writes nothing."""
    _open_folder(brand, plan, folder)
    known = _delivered(_receipts(brand), folder)
    _settle_posts(brand, plan, folder, known)
    for i, (_job, said) in zip(plan.items, SF.run(_place_jobs(plan.items, folder, known))):
        i["outcome"], i["to"] = _outcome(i, said), said.get("rel", i["rel"])
        i["why"] = said.get("error", "")
    return plan


def _room(folder, need):
    said = SF.ask({"do": "free", "paths": [folder, os.path.expanduser("~")]})
    if said.get("error"):
        raise DeliverError("How much room is left could not be found out (%s), so nothing was copied." % said["error"])
    if said["free"] < need + ROOM_TO_SPARE:
        raise DeliverError("There is not enough room: this needs %s plus 1 GB to spare, and %s is free. A drive app keeps its "
                           "own copy on this computer while it uploads. Nothing was copied."
                           % (_size(need), _size(said["free"])))


def send(brand, plan, folder, say=None):
    """Copy the plan. Returns the receipt. Safe to repeat and to stop at any moment: what is already there is
    recognised by its contents, and a half-made copy never has a real name."""
    say = say or (lambda _t: None)
    if not plan.items:
        raise DeliverError("There is nothing approved to copy, so nothing was copied.")
    os.makedirs(brand.state_dir, exist_ok=True)
    lock = Lock(os.path.join(brand.state_dir, "delivery.lock"), wait_seconds=2)
    try:
        lock.__enter__()
    except LedgerError:
        raise DeliverError("Another delivery for %s is still running. Wait for it to finish, then try again." % brand.name)
    beaten = [time.time()]

    def beat():                                         # a long copy keeps its lock fresh, or it would be taken over
        if time.time() - beaten[0] > 30:
            beaten[0] = time.time()
            os.utime(lock.path)
    try:
        preview(brand, plan, folder)
        _room(folder, sum(i["size"] for i in plan.items if i["outcome"] != "already"))
        receipts, computers = _receipts(brand), _state(brand.id, brand.home)
        known = _delivered(receipts, folder)
        if (computers.get(_computer()) or {}).get("earlier_name"):       # kept, for when that name changes too
            _save(os.path.join(brand.state_dir, STATE_FILE), {"brand": brand.id, "computers": computers})
        record = {"schema": 1, "brand": brand.id, "computer": _computer(), "folder": folder, "into": plan.into,
                  "for_review": plan.review, "started_at": time.strftime("%Y-%m-%d %H:%M:%S"), "state": "started",
                  "items": [dict({k: i[k] for k in ("rel", "from", "size", "sha256", "about")}, asked=i.get("asked", i["rel"]),
                                 outcome="planned") for i in plan.items],
                  "left_out": plan.left_out}
        stem = os.path.join(brand.state_dir, RECEIPTS, "%s %s" % (time.strftime("%Y-%m-%d %H%M%S"), plan.into))
        path, n = stem + ".json", 2
        while os.path.exists(path):
            path, n = "%s %d.json" % (stem, n), n + 1
        _save(path, record)
        try:
            with tempfile.TemporaryDirectory(prefix="smf-deliver-") as scratch:
                jobs = _place_jobs(plan.items, folder, known, scratch)
                for i, (_job, said) in zip(record["items"], SF.run(jobs, beat=beat)):
                    i["outcome"] = _outcome(i, said)
                    i["rel"] = said.get("rel", i["rel"])
                    if said.get("error"):
                        i["why"] = said["error"]
                    say("  %-14s %s%s" % ({"copied": "copied", "version": "new version", "already": "already there"}.get(
                        i["outcome"], "NOT COPIED"), i["rel"], ": " + i["why"] if i.get("why") else ""))
                _write_list(brand, plan.into, folder, receipts, record, scratch, beat)
            record["state"] = "failed in part" if any(i["outcome"] == "failed" for i in record["items"]) \
                or record["list"].get("why") else "done"
        finally:
            if record["state"] == "started":
                record["state"] = "stopped"
            record["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            _save(path, record)
        return record
    finally:
        lock.__exit__()


def _write_list(brand, into, folder, receipts, record, scratch, beat):
    data = _list_text(brand, into, _delivered(receipts + [record], folder)).encode("utf-8")
    source = os.path.join(scratch, "list")
    with open(source, "wb") as f:
        f.write(data)
    last = [r["list"]["sha256"] for r in receipts
            if r["computer"] == record["computer"] and r["folder"] == folder and r["into"] == into and (r.get("list") or {}).get("rel")]
    mine = {"asked": "%s/%s" % (into, LIST_FILE), "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    for _job, said in SF.run([{"do": "place", "root": folder, "rel": mine["asked"], "size": mine["size"], "source": source,
                               "sha256": mine["sha256"], "replaces": last[-1] if last else None}], beat=beat):
        mine.update({"why": said["error"]} if said.get("error") else {"rel": said["rel"]})
    record["list"] = mine


# ----------------------------------------------------------------------------- check
def check(brand, folder):
    """{"same", "size_only", "missing", "changed", "unread", "extra", "notes"}: the receipts against the folder now."""
    out = {k: [] for k in ("same", "size_only", "missing", "changed", "unread", "extra", "notes")}
    receipts = _receipts(brand)
    items = _delivered(receipts, folder)
    lists = {}
    for n, r in enumerate(receipts):
        if r["computer"] != _computer() or r["folder"] != folder:
            out["notes"].append("Not checked: the delivery '%s' of %s went to another folder or from another computer."
                                % (r["into"], r["started_at"][:10]))
            continue
        lost = [i for i in r["items"] if i["outcome"] not in HERE
                and not any(k["asked"] == i["asked"] and (k["sent"] > n or k["sha256"] == i["sha256"])
                            for k in items.values())]
        if lost:
            out["notes"].append("The delivery '%s' of %s did not finish: %s never copied. Send it again; it carries on."
                                % (r["into"], r["started_at"], _n(len(lost), "file")))
        if (r.get("list") or {}).get("rel"):
            lists[r["into"]] = r["list"]
    expected = dict(items, **{x["rel"]: x for x in lists.values()})
    if not expected:
        return out
    look = SF.ask({"do": "look", "path": folder})
    if not look.get("ok"):
        raise DeliverError("The shared folder is not there right now (%s). Nothing was checked, and that does not mean the "
                           "work is missing. Open the app that keeps it in step, then check again." % folder)
    word = {"same": "same", "same-size": "size_only", "missing": "missing", "different": "changed"}
    left = sorted(expected)
    try:
        jobs = [{"do": "compare", "root": folder, "rel": rel, "size": expected[rel]["size"], "sha256": expected[rel]["sha256"]}
                for rel in left]
        for job, said in SF.run(jobs):
            out[word.get(said.get("state"), "unread")].append(job["rel"])
            left.remove(job["rel"])
        there = {unicodedata.normalize("NFC", rel).casefold() for rel in expected}
        for into in sorted({r.split("/")[0] for r in expected}):
            said = SF.ask({"do": "scan", "root": folder, "rel": into})
            if said.get("error") or said["unreadable"]:
                out["notes"].append("Part of '%s' could not be looked through, so extra files there may be missed." % into)
            for f in said.get("files", []):
                name = f.rsplit("/", 1)[-1]
                if not name.startswith(".") and name.lower() not in NOT_FILES \
                        and unicodedata.normalize("NFC", "%s/%s" % (into, f)).casefold() not in there:
                    out["extra"].append("%s/%s" % (into, f))
    except SF.Stalled:
        out["unread"] += left
        out["notes"].append("The folder stopped answering part way, so this is not the whole picture. "
                            + STUCK % (_app(folder) or "the app that keeps it in step"))
    gone = [rel for rel in out["missing"] if rel.split("/")[1] == REVIEW]
    if gone:
        out["missing"] = [rel for rel in out["missing"] if rel not in gone]
        out["notes"].append("%s that went there for review: not there any more. That is fine if somebody took them away "
                            "after looking." % _n(len(gone), "file"))
    return out


# ----------------------------------------------------------------------------- the command
USAGE = """
python factory.py deliver setup --brand ID                         show likely shared folders, and the one in use
python factory.py deliver setup --brand ID --folder "PATH"         look at one folder (add --confirm to save it)
python factory.py deliver preview --brand ID WHAT                  what would be copied, and what is left out and why
python factory.py deliver send --brand ID WHAT --confirm           copy it (without --confirm: the preview)
python factory.py deliver check --brand ID                         is everything that was delivered still there
python factory.py deliver watch --all --always on|off|show        keep the Google Drive app open (a preview without --confirm)

WHAT is one or more of:
  --clips RECORDING       finished versions of a recording's clips, with their words
  --scripts BATCH         approved scripts and their teleprompter files
  --long-video NAME       a film or a full two-camera edit; needs --approved-by "NAME OF THE PERSON"
  --posts FOLDER          one ready-to-post folder, by its date
Also:
  --into "NAME"           the folder's name there (default: the recording's or batch's own name)
  --for-review            the ones NOT approved yet, into a folder that says so
  --even-so               with setup: save a folder after the person heard the warning about it
"""
WHAT = ("--clips", "--scripts", "--long-video", "--posts", "--into", "--approved-by")
OPTIONS = {"setup": (("--confirm", "--even-so"), ("--folder",)), "preview": (("--for-review",), WHAT),
           "send": (("--for-review", "--confirm"), WHAT), "check": ((), ())}


def cli_deliver(args):
    action = args[0] if args else ""
    if action == "watch" or "--service" in args:        # --service is how the automatic job runs it
        from smf.addons import drive_app                # it reads this module too, so it is imported when used
        return drive_app.cli(args)
    if action not in OPTIONS:
        asked = action in ("--help", "-h")
        print(USAGE.strip() if asked else "Say what to do: setup, preview, send, check or watch.\nFor help: python factory.py deliver --help")
        return 0 if asked else 2
    flags, values = OPTIONS[action]
    opts, _words, code = bootstrap.read_options(args[1:], "deliver", USAGE, flags, ("--brand",) + values)
    if code is not None:
        return code
    folder = None
    try:
        brand = brands.load(opts.get("--brand"))
        if action == "setup":
            return _setup(brand, opts)
        folder = _need_folder(brand) if action != "preview" else saved_folder(brand)
        if action == "check":
            return _check(brand, folder)
        plan = make_plan(brand, opts.get("--clips"), opts.get("--scripts"), opts.get("--long-video"), opts.get("--posts"),
                         opts.get("--into"), bool(opts.get("--for-review")), opts.get("--approved-by"))
        if opts.get("--confirm"):
            return _send(brand, plan, folder)
        return _preview(brand, plan, folder)
    except SF.Stalled as e:
        print("The shared folder stopped answering, so this was given up. %s Nothing can be said about what was not reached."
              % e)
        print(STUCK % (_app(folder or "") or "the app that keeps the folder in step"))
    except (brands.BrandError, StudioError, VC.VideoError, ShortsError, LedgerError, StateError) as e:
        print(str(e))
    except OSError as e:
        print("A file could not be read or written (%s). Nothing was replaced." % (e.strerror or "unknown reason"))
    return 1


def _setup(brand, opts):
    if opts.get("--folder"):
        saved, lines = choose_folder(brand, opts["--folder"], bool(opts.get("--even-so")), bool(opts.get("--confirm")))
        print("\n".join(lines))
        return 0 if saved or not opts.get("--confirm") else 1
    now = saved_folder(brand)
    print("In use for %s on this computer: %s" % (brand.name, now or "none chosen yet"))
    found, notes = find_folders()
    print("\nFolders that look shared:" if found else "\nNo shared folder was found in the usual places. If one is there, "
          "ask the person where it is and pass it with --folder. If not, it needs an app such as Google Drive, Dropbox "
          "or OneDrive, installed and signed in. Storage plans vary: check the provider's own pricing page.")
    for f in found[:60]:
        print("  " + f)
    if len(found) > 60:
        print("  ... and %d more" % (len(found) - 60))
    for n in notes:
        print(n)
    print("\nNothing was saved. The person picks one; it can also be a folder inside one of these.")
    return 0


def _left_out(plan):
    for n in plan.notes:
        print("Note: " + n)
    if plan.left_out:
        print("\nLeft out:")
        for x in plan.left_out:
            print("  %s: %s." % (x["what"], x["why"]))


def _preview(brand, plan, folder):
    if not plan.items:
        print("Nothing of this can be delivered.")
        _left_out(plan)
        return 1
    if folder:
        preview(brand, plan, folder)
    words = {"copied": "", "already": "  (already there)", "failed": "  (cannot be copied)",
             "version": "  (a different file has this name there; this one is saved beside it)"}
    print("%s for %s, in %s:" % ("FOR REVIEW, not approved" if plan.review else "Finished work", brand.name,
                               os.path.join(folder, plan.into) if folder else "a folder called '%s'" % plan.into))
    step = None
    for i in plan.items:
        if i["step"] != step:
            step = i["step"]
            print("\n  %s" % step)
        shown = (i.get("to") or i["rel"]).split(step + "/", 1)[1]
        print("    %s  %s, %s%s" % (shown, _size(i["size"]), i["about"], words.get(i.get("outcome"), "")))
        if i.get("why"):
            print("        " + i["why"])
    _left_out(plan)
    new = [i for i in plan.items if i.get("outcome") != "already"]
    print("\n%s to copy (%s), %d already there. Nothing was copied." % (_n(len(new), "file"), _size(sum(i["size"] for i in new)),
                                                                     len(plan.items) - len(new)))
    if not folder:
        print("No shared folder has been chosen for %s on this computer yet. Do setup first." % brand.name)
        return 1
    for n in _app_notes(folder):
        print(n)
    print("Show this to the person. After a yes: the same with send and --confirm.")
    return 1 if any(i["outcome"] == "failed" for i in plan.items) else 0


def _send(brand, plan, folder):
    if not plan.items:
        print("Nothing of this can be delivered, so nothing was copied.")
        _left_out(plan)
        return 1
    record = send(brand, plan, folder, say=print)
    count = {k: sum(1 for i in record["items"] if i["outcome"] == k) for k in HERE + ("failed",)}
    print("\n%s copied, %d already there, %d saved as a new version, %d not copied."
          % (_n(count["copied"], "file"), count["already"], count["version"], count["failed"]))
    if record["list"].get("why"):
        print("The list beside the work could not be written: %s." % record["list"]["why"])
    _left_out(plan)
    if count["copied"] + count["version"]:
        print(_upload_words(folder))
    for n in _app_notes(folder):
        print(n)
    return 0 if record["state"] == "done" else 1


def _check(brand, folder):
    out = check(brand, folder)
    looked = sum(len(out[k]) for k in ("same", "size_only", "missing", "changed", "unread"))
    if not looked:
        print("NOTHING WAS CHECKED. There is no record of anything copied into this folder from this computer.")
    else:
        print("%s: %s delivered into %s" % (brand.name, _n(looked, "file"), folder))
        for key, words in (("same", "still there and unchanged"), ("size_only", "there with the right size, but stored online "
                           "only, so their contents were not read"), ("missing", "MISSING"), ("changed", "CHANGED since they were copied"),
                           ("unread", "COULD NOT BE LOOKED AT"), ("extra", "also there, not put there by the Social Media Factory")):
            if out[key]:
                print("  %d %s" % (len(out[key]), words))
                if key not in ("same", "size_only"):
                    for rel in out[key]:
                        print("      " + rel)
    for n in out["notes"]:
        print(n)
    for n in _app_notes(folder):
        print(n)
    print("This looked at the folder on this computer. Whether the online copy is finished only the app itself can say.")
    return 0 if looked and not (out["missing"] or out["changed"] or out["unread"]) \
        and not any(n.startswith("The delivery") for n in out["notes"]) else 1
