"""manifest.py - the record of one batch of scripts: what was pitched, what a person approved,
what has been written and checked, and what has been filmed.

    Client/<brand>/Studio/scripts/<batch>/manifest.json

A script moves forward one step at a time:

    pitched -> approved -> draft -> validated -> recorded          (and `cut` for a pitch that was turned down)

    pitched     an idea on the pitch sheet. Nothing is written until a person says yes.
    approved    a person said yes to the pitch. A starter script file is waiting to be filled in.
    draft       the script has been written, and the checker still finds something to fix
                (or the script changed after it last passed).
    validated   the script passes every check, exactly as it stands now.
    recorded    it has been filmed. Only a script whose exact words a person said yes to gets here.

Two things a person says about a written script sit beside its status: a yes to its exact words
(`words_yes`, tied to a fingerprint of the file) and a note sending it back (`note`). `where` puts
status, file, yes and note together into the one answer every screen and command uses.

Three behaviours matter more than the rest:

  * Several writers may finish at the same moment. Every change is read, changed and written
    back while holding a lock file, and the write itself is atomic. The lock is a file that must
    not already exist, which behaves the same on Windows, Mac and Linux.
  * A manifest that cannot be read STOPS the work. It is never treated as an empty batch,
    because an empty batch says "nothing has been pitched or filmed yet" and the next step would
    happily pitch the same subjects again or write over finished scripts.
  * A batch belongs to one brand. A manifest that names another brand is refused.

A batch started from the menu also carries its `mix`: how many scripts of each type it was planned
to hold. Every pitch in such a batch names its type, or its style and its shape (menu.py), and every script in it states its hook test,
its open loop and its last line before it can pass. A batch with no mix (every batch from before the menu) is
left exactly as it was.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time

from smf.scripts import ScriptsError
from smf.scripts import menu
from smf.scripts import paths as P
from smf.studio import grounding
from smf.studio.files import StudioError, as_brand, read_json, write_json

STEPS = ("pitched", "approved", "draft", "validated", "recorded")
CUT = "cut"
STATUSES = STEPS + (CUT,)
TRACKS = ("topics", "recording")

# From each status, where a script may go next. Forward one step at a time; `draft` and
# `validated` are only ever set by the checker, never by hand.
_MOVES = {
    "pitched": ("approved", CUT),
    "approved": ("draft", "validated", "pitched", CUT),
    "draft": ("validated", "draft"),
    "validated": ("recorded", "draft", "validated"),
    "recorded": ("validated",),
    CUT: ("pitched",),
}
_SET_BY_THE_CHECKER = ("draft", "validated")

LOCK_NAME = "manifest.lock"
LOCK_WAIT_SECONDS = 20
LOCK_STALE_SECONDS = 120          # a change takes milliseconds; a lock this old was left by a crash


class ManifestError(ScriptsError):
    """The batch record cannot be used as it stands."""


class ManifestBusy(ManifestError):
    """Someone else is changing this batch right now."""


class Moved(ManifestError):
    """The script is no longer the one the person was looking at."""


# ----------------------------------------------------------------------------- the lock
class Lock(object):
    """Hold this while reading, changing and writing a manifest.

    Creating a file with "fail if it already exists" is atomic on every operating system, so
    whoever creates the lock file owns the batch until they remove it. A lock file older than
    LOCK_STALE_SECONDS was left behind by something that crashed, and is taken over."""

    def __init__(self, folder, wait_seconds=LOCK_WAIT_SECONDS):
        self.path = os.path.join(folder, LOCK_NAME)
        self.wait = wait_seconds
        self.fd = None

    def __enter__(self):
        deadline = time.time() + self.wait
        while True:
            try:
                self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self.fd, ("%d %f" % (os.getpid(), time.time())).encode("ascii"))
                return self
            except PermissionError:
                # Windows says this while another run is deleting the lock file: wait, as for a lock that is held.
                if time.time() > deadline:
                    raise ManifestBusy("The lock file of this batch of scripts could not be opened (permission denied). "
                                       "Close any other Social Media Factory run for this brand and run the same command "
                                       "again. Nothing was changed.")
                time.sleep(0.05)
            except FileExistsError:
                try:
                    age = time.time() - os.path.getmtime(self.path)
                except OSError:
                    continue                                    # it was released between the two calls
                if age > LOCK_STALE_SECONDS:
                    try:
                        os.unlink(self.path)
                    except OSError:
                        pass
                    continue
                if time.time() > deadline:
                    raise ManifestBusy("Another task is updating this batch of scripts right now. Wait a moment "
                                       "and run the same command again. Nothing was changed.")
                time.sleep(0.05)

    def __exit__(self, *exc):
        try:
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None
            os.unlink(self.path)
        except OSError:
            pass


# ----------------------------------------------------------------------------- reading
def _what(brand, batch):
    return "The record of %s's script batch '%s'" % (brand.name, batch)


def _check_shape(data, brand, batch):
    what = _what(brand, batch)
    if not isinstance(data, dict) or not isinstance(data.get("scripts"), list):
        raise ManifestError("%s is not in the expected shape, so nothing was read from it and nothing was "
                            "changed. Ask your AI to repair it." % what)
    if data.get("brand") != brand.id:
        raise ManifestError("This batch of scripts belongs to '%s', not to %s. Nothing was loaded."
                            % (data.get("brand"), brand.id))
    if data.get("batch") != batch:
        raise ManifestError("The folder is called '%s' but its record says the batch is '%s'. They must match. "
                            "Nothing was changed." % (batch, data.get("batch")))
    seen = set()
    for s in data["scripts"]:
        if not isinstance(s, dict) or not isinstance(s.get("id"), str) or not s["id"].strip():
            raise ManifestError("%s holds an entry with no id. Nothing was changed. Ask your AI to repair it." % what)
        if s["id"] in seen:
            raise ManifestError("%s holds two scripts with the id '%s'. Nothing was changed." % (what, s["id"]))
        seen.add(s["id"])
        if s.get("status") not in STATUSES:
            raise ManifestError("%s gives script %s the status '%s'. A script is one of: %s."
                                % (what, s["id"], s.get("status"), ", ".join(STATUSES)))
    return data


def exists(brand, batch):
    return os.path.isfile(P.manifest_path(as_brand(brand), batch))


def load(brand, batch):
    """The batch record, or a ManifestError. A missing or damaged record is an error, never an
    empty batch."""
    brand = as_brand(brand)
    path = P.manifest_path(brand, batch)
    if not os.path.isfile(path):
        have = P.list_batches(brand)
        raise ManifestError("%s has no batch of scripts called '%s'. It has: %s."
                            % (brand.name, batch, ", ".join(have) or "none yet"))
    try:
        data = read_json(path, _what(brand, batch))
    except ManifestError:
        raise
    except StudioError as e:
        raise ManifestError("%s Work on this batch is stopped so nothing is pitched twice or written over."
                            % str(e))
    return _check_shape(data, brand, batch)


def update(brand, batch, change, wait_seconds=LOCK_WAIT_SECONDS):
    """Read, change and write the record while holding the lock. `change(data)` edits the dict in
    place; whatever it returns is returned. If it raises, nothing is written."""
    brand = as_brand(brand)
    folder = P.batch_dir(brand, batch)
    if not os.path.isdir(folder):
        load(brand, batch)                                      # raises the plain "no such batch"
    with Lock(folder, wait_seconds):
        data = load(brand, batch)
        result = change(data)
        _check_shape(data, brand, batch)
        write_json(P.manifest_path(brand, batch), data)
        return result


def find(data, script_id):
    wanted = normalise_id(script_id)
    for s in data["scripts"]:
        if s["id"] == wanted:
            return s
    raise ManifestError("The batch '%s' has no script with the id '%s'. It has: %s."
                        % (data.get("batch"), script_id, ", ".join(s["id"] for s in data["scripts"]) or "none yet"))


def normalise_id(script_id):
    """'3', 3 and '03' all name the same script."""
    text = str(script_id).strip()
    return "%02d" % int(text) if text.isdigit() else text


# ----------------------------------------------------------------------------- where a script stands
def script_text(brand, batch, entry):
    """The script file as it is on disk now, or None when there is none."""
    name = entry.get("script_file") or ""
    path = P.file_in_batch(brand, batch, name) if name else ""
    return P.read_text(path, "The script file for script %s" % entry["id"]) if path and os.path.isfile(path) else None


def file_sha(text):
    from smf.scripts.brief import text_sha
    return None if text is None else text_sha(text)


def open_note(entry):
    """The note a person sent the script back with, while nobody has answered it yet."""
    note = entry.get("note")
    return note if isinstance(note, dict) and not note.get("answered_at") else None


def where(entry, sha):
    """Where a script really stands. `sha` is the fingerprint of its file as it is now. The status, except:

    sent_back   a person sent it back with a note
    changed     it passed its check and was changed afterwards
    needs_yes   it passes, and nobody has said yes to these exact words

    so "validated" from here means ready to film."""
    status = entry["status"]
    if status in ("approved", "draft", "validated") and open_note(entry):
        return "sent_back"
    if status != "validated":
        return status
    if sha is None or sha != entry.get("checked_sha"):
        return "changed"
    return "validated" if (entry.get("words_yes") or {}).get("sha") == sha else "needs_yes"


def rev(entry, sha):
    """A fingerprint of a script's record and its file together. It moves whenever anything about the
    script does, so a decision made on an old view of it is refused."""
    return hashlib.sha256(json.dumps([entry, sha], sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def check_rev(brand, batch, entry, wanted):
    """Call this holding the lock. `wanted` is the rev a page was showing, or None for a command."""
    if wanted is not None and wanted != rev(entry, file_sha(script_text(brand, batch, entry))):
        raise Moved("This script changed after the page showed it to you, so nothing was saved. "
                    "Here it is as it stands now.")


# ----------------------------------------------------------------------------- a new batch
def create_batch(brand, batch, track="topics", source="", note="", mix=None):
    """Start an empty batch. Refuses to touch a batch that already exists. `mix` is how many
    scripts of each type the batch was planned to hold: {type name: number}."""
    brand = as_brand(brand)
    P.check_batch_name(batch)
    if track not in TRACKS:
        raise ManifestError("A batch is made from one of: %s." % ", ".join(TRACKS))
    folder = P.batch_dir(brand, batch)
    os.makedirs(folder, exist_ok=True)
    with Lock(folder):
        path = P.manifest_path(brand, batch)
        if os.path.exists(path):
            raise ManifestError("%s already has a batch of scripts called '%s'. Nothing was changed. "
                                "Choose another name, or carry on with that batch." % (brand.name, batch))
        data = {"brand": brand.id, "batch": batch, "created": time.strftime("%Y-%m-%d"), "track": track,
                "source": str(source or ""), "note": str(note or ""), "scripts": []}
        if mix:
            data["mix"] = dict(mix)
        write_json(path, data)
    return data


# ----------------------------------------------------------------------------- what has been made before
def already_made(brand, except_batch=None):
    """Every subject this brand has pitched or made in ANY batch: {key: "batch/id title"}.
    Keys are the topic id, the recording body and the whole title. A pitch that was cut does not
    count. A damaged record in any batch stops this, because skipping it would report its
    subjects as new."""
    brand = as_brand(brand)
    out = {}
    for name in P.list_batches(brand):
        if name == except_batch:
            continue
        for s in load(brand, name)["scripts"]:
            if s.get("status") == CUT:
                continue
            label = "%s/%s %s" % (name, s["id"], s.get("title", ""))
            for key in _subject_keys(s):
                out.setdefault(key, label)
    return out


def _subject_keys(entry):
    keys = []
    if entry.get("topic_id"):
        keys.append("topic:%s" % entry["topic_id"])
    if entry.get("body"):
        keys.append("body:%s|%s" % (entry.get("source_ref", ""), entry["body"]))
    title = " ".join(re.findall(r"[^\W_]+", grounding.fold(entry.get("title"))))      # the file name is cut short, the title is not
    if title:
        keys.append("title:%s" % title)
    return keys


def made_again(brand, name):
    """(the marks a repeat carries, the subject keys it may share). `name` is the brand's own earlier piece: a script as
    "batch/number", or a topic by its id. A name nothing answers to is refused, and so is an idea nobody said yes to."""
    from smf.studio import topics
    brand, name = as_brand(brand), str(name).strip()
    batch, is_script, number = name.rpartition("/")
    scripts = [(b, s) for b in P.list_batches(brand) for s in load(brand, b)["scripts"] if s["status"] not in ("pitched", CUT)]
    if is_script:
        pieces = [s for b, s in scripts if b == batch and s["id"] == normalise_id(number)]
        where = " (script %s of %s)" % (normalise_id(number), batch)
    else:
        pieces = [t for run in topics.list_runs(brand) for t in topics.load_run(brand, run)
                  if t.get("topic_id") == name and t.get("status") == "approved"]
        where = ""
    if not pieces:
        raise ManifestError("This was marked as made again from '%s', but %s has no earlier script or topic by that name that "
                            "somebody said yes to. Name a script by its batch and number, like 'october-week-1/01', or a "
                            "topic by its id. Nothing was saved." % (name, brand.name))
    title = pieces[0].get("title", "")
    if not is_script:                                               # the scripts made from that topic are the same subject
        pieces += [s for _b, s in scripts if s.get("topic_id") == name]
    return ({"repeat_of": name, "made_again": '"%s"%s, with a new example' % (title, where)},
            {key for piece in pieces for key in _subject_keys(piece)})


# ----------------------------------------------------------------------------- pitches
def add_pitches(brand, batch, pitches):
    """Record pitches at status `pitched`. One pitch per topic, or one per body of a recording's
    cut list. Ids are given out here, inside the lock, in the order the pitches arrive, so they
    come out the same however many writers start afterwards.

    A subject an earlier batch covered is left out, unless the pitch names that earlier piece in `repeat_of`.

    Returns (added_entries, skipped) where skipped is [(title, why)]."""
    brand = as_brand(brand)
    made = already_made(brand, except_batch=batch)

    def change(data):
        added, skipped = [], []
        taken = {}
        for s in data["scripts"]:
            if s.get("status") != CUT:
                for key in _subject_keys(s):
                    taken[key] = "this batch, script %s" % s["id"]
        numbers = [int(s["id"]) for s in data["scripts"] if s["id"].isdigit()]
        next_number = (max(numbers) + 1) if numbers else 1
        for p in pitches:
            entry, shared = _pitch_entry(brand, data, p), ()
            if str(p.get("repeat_of") or "").strip():
                marks, shared = made_again(brand, p["repeat_of"])
                entry.update(marks)
            clash = next((taken.get(k) or made.get(k) for k in _subject_keys(entry)
                          if k in taken or (k in made and k not in shared)), None)
            if clash:
                skipped.append((entry["title"], "already covered in %s" % clash))
                continue
            entry["id"] = "%02d" % next_number
            next_number += 1
            entry["script_file"] = "%s-%s.md" % (entry["id"], entry["slug"])
            entry["teleprompter_file"] = "%s-%s%s" % (entry["id"], entry["slug"], P.TELEPROMPTER_SUFFIX)
            for key in _subject_keys(entry):
                taken[key] = "this batch, script %s" % entry["id"]
            data["scripts"].append(entry)
            added.append(entry)
        return added, skipped

    return update(brand, batch, change)


# What a pitch must say about its opening when the batch was started from the menu.
OPENING_FIELDS = (("opening_picture", "what is seen first ('opening_picture')"),
                  ("picture_pattern", "which kind of picture that is ('picture_pattern')"),
                  ("hook", "the words on screen ('hook')"),
                  ("hook_pattern", "which opening pattern it uses ('hook_pattern')"))


def _surprises(brand, title, given):
    """The facts that beat what a viewer expects: [{"fact", "source"}]. Each needs a source somebody can open."""
    from smf.studio import topics
    out = []
    for row in given if isinstance(given, list) else [given] if given else []:
        row = row if isinstance(row, dict) else {"fact": row}
        fact, source = (" ".join(str(row.get(k) or "").split()) for k in ("fact", "source"))
        found = topics.resolve_source_ref(brand, source)
        if not fact or not found["ok"] or found["kind"] == "note":
            raise ManifestError("The pitch '%s' has a surprising fact ('%s') that does not point to where it is recorded. "
                                "Each one is a 'fact' and its 'source' (fact:<id>, proof:<id> or a file in the brand's "
                                "folder), or it is left out. Nothing was saved." % (title, fact))
        out.append({"fact": fact, "source": source})
    return out


def _pitch_entry(brand, data, pitch):
    from smf.scripts import phrases                          # late: it brings the checker and the video tools with it
    from smf.scripts.brief import as_lines, normalise_job
    from smf.studio import topics

    if not isinstance(pitch, dict) or not str(pitch.get("title") or "").strip():
        raise ManifestError("A pitch needs a title: the subject in a few words. Nothing was saved.")
    title = str(pitch["title"]).strip()
    job = normalise_job(pitch.get("job"))
    if job is None:
        raise ManifestError("The pitch '%s' needs a job: reach, leads or trust. The job decides how the video "
                            "ends and how it is judged later. Nothing was saved." % title)
    speaker = str(pitch.get("speaker") or pitch.get("identity") or "").strip()
    brand.identity(speaker)                                  # unknown speaker is an error, never a guess
    source_ref = str(pitch.get("source_ref") or "").strip()
    if not source_ref:
        raise ManifestError("The pitch '%s' does not say where in %s's own material it comes from. Every pitch "
                            "needs a source, so a script is never written from thin air. Nothing was saved."
                            % (title, brand.name))
    found = topics.resolve_source_ref(brand, source_ref)
    if not found["ok"]:
        raise ManifestError("The pitch '%s' points to '%s', but %s. Nothing was saved."
                            % (title, source_ref, found["detail"]))
    # Only a NEW pitch is asked for this. Nothing that reads, approves or writes a saved one looks for it.
    take, take_ref = phrases.take(brand, "The pitch '%s'" % title, pitch.get("take"), pitch.get("take_ref"), source_ref)
    track = data.get("track")
    topic_id, body = str(pitch.get("topic_id") or "").strip(), str(pitch.get("body") or "").strip()
    if track == "recording" and not body:
        raise ManifestError("This batch is made from a recording, so the pitch '%s' must say which body of the "
                            "cut list it comes from ('body'). One pitch per body. Nothing was saved." % title)
    kind, style, shape = menu.choose(title, pitch.get("type"), pitch.get("style"), pitch.get("shape"), job, data.get("mix"))
    if not kind and data.get("mix"):
        raise ManifestError("This batch was started from a mix of script types, so the pitch '%s' must say which "
                            "type it is ('type'), or its style and its shape. The ready-made types are: %s. Nothing "
                            "was saved." % (title, ", ".join(menu.names())))
    if data.get("mix"):
        absent = [words for key, words in OPENING_FIELDS if not str(pitch.get(key) or "").strip()]
        if absent:
            raise ManifestError("The pitch '%s' does not say %s. Work the opening out first (playbooks/hooks.md, \"How to "
                                "build one opening\"), so the person approves what will be seen as well as said. "
                                "Nothing was saved." % (title, ", or ".join(absent)))
    try:
        length = int(pitch.get("length") or 45)
    except (TypeError, ValueError):
        raise ManifestError("The pitch '%s' has a length that is not a number of seconds." % title)
    chosen = {"style": style, "shape": shape} if style else {}      # a ready-made type has neither, as before
    if pitch.get("hook_sheet") is True and menu.hook_sheet_on(brand):
        chosen["hook_sheet"] = True                                 # so opening_sheet.verdict can compare the two kinds
    return {"id": "", "slug": P.slugify(pitch.get("slug") or title), "title": title, "status": "pitched",
            "job": job, "speaker": speaker, "type": kind, **chosen, "pillar": str(pitch.get("pillar") or ""),
            "topic_id": topic_id, "body": body, "source_ref": source_ref,
            "source_is_checkable": found["kind"] != "note", "proof_ids": as_lines(pitch.get("proof_ids")),
            "take": take, "take_ref": take_ref, "learn_from": as_lines(pitch.get("learn_from")),
            "testing": " ".join(str(pitch.get("testing") or "").split()),
            "surprises": _surprises(brand, title, pitch.get("surprises")),
            "hook": str(pitch.get("hook") or "").strip(), "angle": str(pitch.get("angle") or "").strip(),
            "hook_pattern": str(pitch.get("hook_pattern") or "").strip(),
            "opening_picture": " ".join(str(pitch.get("opening_picture") or "").split()),    # becomes one Show: line
            "picture_pattern": str(pitch.get("picture_pattern") or "").strip(),
            "length": length, "script_file": "", "teleprompter_file": "",
            "pitched_at": _now(), "approved_at": "", "checked_at": "", "checked_sha": "", "sourcing": "unverified",
            "open_findings": 0, "needs_sign_off": False, "teleprompter": {}, "recorded_at": "", "numbers": {}}


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ----------------------------------------------------------------------------- moving a script on
def _move(entry, status, by_checker=False):
    now = entry["status"]
    if status not in STATUSES:
        raise ManifestError("A script is one of: %s." % ", ".join(STATUSES))
    if status in _SET_BY_THE_CHECKER and not by_checker:
        raise ManifestError("Only the checker marks a script '%s'. Run the check on script %s instead."
                            % (status, entry["id"]))
    if status not in _MOVES[now]:
        raise ManifestError(_why_not(entry, status))
    entry["status"] = status


def _why_not(entry, status):
    now, sid = entry["status"], entry["id"]
    if now == "pitched" and status != "approved":
        return ("Script %s is still only a pitch. A person has to approve the pitch before anything is "
                "written, checked or filmed." % sid)
    if status == "recorded":
        return ("Script %s cannot be marked as filmed yet: it is '%s', and only a script that passes every "
                "check is filmed." % (sid, now))
    if now == CUT:
        return "Script %s was cut from this batch. Put it back on the pitch sheet first." % sid
    return "Script %s is '%s', so it cannot go straight to '%s'. The steps are: %s." % (sid, now, status, " -> ".join(STEPS))


_NOT_FILMED = {
    "needs_yes": "Script %s passes its checks, but nobody has said yes to its exact words yet. The person reads it "
                 "and says yes first, on the board or in the chat. Nothing was changed.",
    "sent_back": "Script %s was sent back with a note, so it cannot be marked as filmed. Nothing was changed.",
    "changed": "Script %s was changed after its last check, so it cannot be marked as filmed. Check it again, then "
               "the person says yes to the new words. Nothing was changed.",
}


def set_status(brand, batch, script_ids, status, seen=None):
    """Move one or more scripts to a status a PERSON decides: approved, cut, pitched, recorded. `seen` is
    the rev a page was showing; the command has none."""
    def change(data):
        moved = []
        for sid in script_ids:
            entry = find(data, sid)
            check_rev(brand, batch, entry, seen)
            stands = where(entry, file_sha(script_text(brand, batch, entry)))
            _move(entry, status)
            if status == "recorded" and stands in _NOT_FILMED:
                raise ManifestError(_NOT_FILMED[stands] % entry["id"])
            if status == "approved":
                entry["approved_at"] = _now()
            if status == "recorded":
                entry["recorded_at"] = _now()
            moved.append(entry)
        return moved
    return update(brand, batch, change)


def not_recorded(brand, batch, script_ids, seen=None):
    """Undo "filmed". The script goes back to where its words put it: ready to film, waiting for a yes, or
    needing a check when the file is no longer the one that passed."""
    def change(data):
        back = []
        for sid in script_ids:
            entry = find(data, sid)
            check_rev(brand, batch, entry, seen)
            if entry["status"] != "recorded":
                raise ManifestError("Script %s is not marked as filmed, so there is nothing to undo." % entry["id"])
            sha = file_sha(script_text(brand, batch, entry))
            passed = sha is not None and sha == entry.get("checked_sha")
            entry.update({"status": "validated" if passed else "draft", "recorded_at": ""})
            if not passed:
                entry.update({"checked_sha": "", "open_findings": 0})
                entry.pop("words_yes", None)
            back.append(entry)
        return back
    return update(brand, batch, change)


def apply_check(entry, report, sha):
    """Put the result of checking one script on its record, and move it to draft or validated. A yes given
    to other words than these is over."""
    if entry["status"] in ("pitched", CUT):
        raise ManifestError(_why_not(entry, "draft"))
    if entry["status"] != "recorded":
        _move(entry, "validated" if report["ok"] else "draft", by_checker=True)
    entry.update({"checked_at": _now(), "checked_sha": sha if report["ok"] else "",
                  "sourcing": report["sourcing"], "open_findings": len(report["errors"]),
                  "needs_sign_off": bool(report["needs_sign_off"]), "spoken_words": report["spoken_words"]})
    if (entry.get("words_yes") or {}).get("sha") != sha:
        entry.pop("words_yes", None)


def record_check(brand, batch, script_id, report, sha):
    """Store the result of checking one script."""
    def change(data):
        entry = find(data, script_id)
        apply_check(entry, report, sha)
        return dict(entry)
    return update(brand, batch, change)


def record_teleprompter(brand, batch, script_id, stamp):
    def change(data):
        find(data, script_id)["teleprompter"] = dict(stamp)
    return update(brand, batch, change)


def record_details(brand, batch, script_id, details):
    """Details read from the finished script (its format, hook and picture patterns, call to action), kept so
    the audit can compare scripts without opening every file."""
    def change(data):
        find(data, script_id).update({k: v for k, v in details.items() if v not in (None, "")})
    return update(brand, batch, change)


def record_numbers(brand, batch, numbers_by_id):
    """Store a person's published numbers against their scripts. Only numbers are kept."""
    def change(data):
        stored = []
        for sid, numbers in numbers_by_id.items():
            entry = find(data, sid)
            clean = {k: v for k, v in numbers.items()
                     if isinstance(v, (int, float)) and not isinstance(v, bool)}
            if clean:
                entry.setdefault("numbers", {}).update(clean)
                stored.append(entry["id"])
        return stored
    return update(brand, batch, change)


def demote_changed(brand, batch, current_shas):
    """A script that changed after it passed is a draft again. `current_shas` is {id: sha of the
    file as it is now}. Returns the ids that went back to draft."""
    def change(data):
        back = []
        for entry in data["scripts"]:
            now = current_shas.get(entry["id"])
            if entry["status"] == "validated" and now is not None and now != entry.get("checked_sha"):
                _move(entry, "draft", by_checker=True)
                entry.update({"checked_sha": "", "open_findings": 0})      # not checked yet, so no count is known
                entry.pop("words_yes", None)
                back.append(entry["id"])
        return back
    return update(brand, batch, change)
