"""words.py - what a person does with a written script: change its words, say yes to them, send it back
with a note, mark it filmed, and undo each of these.

The board and the `scripts` command both come through here, so there is one set of rules:

  * A yes belongs to the EXACT words. It is stored with a fingerprint of the file, and any later change,
    on the board or in the file, ends it.
  * Every yes and every saved change runs the same check as `scripts validate`. A change that fails is
    still saved, because losing someone's words is worse than a script that needs a fix. A yes to
    words that fail is not recorded.
  * Everything is read, compared and written while holding the batch's lock. A page also says which
    version of the script it was showing (`seen`). If the script has moved on, nothing is written.

A yes is always a person's. The board records it when they press the button, and the command records it when
they said so in the chat. Which of the two it was is kept with it.
"""
from __future__ import annotations

import os

from smf.scripts import ScriptsError
from smf.scripts import brief as B
from smf.scripts import index as I
from smf.scripts import manifest as M
from smf.scripts import menu
from smf.scripts import paths as P
from smf.scripts import teleprompter as T
from smf.scripts import validate as V
from smf.studio import edits
from smf.studio.files import as_brand

NOTE_LIMIT = 1000


def _act(brand, batch, script_id, seen, work):
    """Do one thing to one script under the lock, then rebuild the page a person films from."""
    brand = as_brand(brand)

    def change(data):
        entry = M.find(data, script_id)
        M.check_rev(brand, batch, entry, seen)
        return work(brand, data, entry, M.script_text(brand, batch, entry))
    result = M.update(brand, batch, change)
    I.write(brand, batch)
    return result


def _written(entry, text):
    """The parsed script, when it is one whose words can still be worked on."""
    brief = B.parse(text) if text is not None else None
    if entry["status"] == "recorded":
        raise ScriptsError("Script %s is marked as filmed. Undo that first. Nothing was changed." % entry["id"])
    if entry["status"] in ("pitched", M.CUT) or brief is None or brief.unwritten:
        raise ScriptsError("Script %s has not been written yet, so there are no words to work on." % entry["id"])
    return brief


def _details_from(brief):
    # A placeholder nobody filled in is not a pattern: left empty, the pitch's own answer stands.
    patterns = {k: v if B.is_filled(v) else "" for k, v in (("hook_pattern", brief.header.get("hook pattern")),
                                                            ("picture_pattern", brief.header.get("picture pattern")))}
    return {"format": (brief.header.get("format") or "").strip(), **patterns,
            "cta_kind": brief.cta.kind, "length": brief.length_seconds, "pillar": (brief.header.get("pillar") or "").strip()}


def report_on(brand, data, entry, brief):
    """The check itself, with nothing written."""
    return V.check_brief(brief, brand, batch=data["batch"], script_id=entry["id"], stated=bool(data.get("mix")),
                         styled=bool(entry.get("style")), asked=menu.asked_for(data.get("mix")))


def _check(brand, data, entry, text):
    brief = B.parse(text)
    report = report_on(brand, data, entry, brief)
    M.apply_check(entry, report, B.text_sha(text))
    if report["ok"]:
        entry.update({k: v for k, v in _details_from(brief).items() if v not in (None, "")})
        entry["teleprompter"] = T.write_for(brand, data["batch"], entry, brief)
    return report


def check(brand, batch, script_id):
    """`scripts validate` for one script. Returns the report, or None when it is not written yet. A
    script that was sent back, has changed since and now passes has answered its note. The caller
    rebuilds the index, once, however many scripts it checks."""
    brand = as_brand(brand)

    def change(data):
        entry = M.find(data, script_id)
        text = M.script_text(brand, batch, entry)
        if text is None or B.parse(text).unwritten:
            return None
        report = _check(brand, data, entry, text)
        note = M.open_note(entry)
        if note and report["ok"] and note.get("sha") != B.text_sha(text):
            note["answered_at"] = M._now()
        return report
    return M.update(brand, batch, change)


def approve(brand, batch, script_id, seen=None):
    """A person's yes to the exact words. Returns the check's report: the yes is on record only when
    report["ok"]. A page passes `seen`. Without it (the command) the words must be the ones that passed
    the last check, because those are the ones the person was shown in the chat."""
    def work(brand, data, entry, text):
        _written(entry, text)
        sha = B.text_sha(text)
        if seen is None and (entry["status"] != "validated" or sha != entry.get("checked_sha")):
            raise ScriptsError("Script %s has not passed a check as it stands now. Check it, show the person these "
                               "exact words, and ask again. No yes was recorded." % entry["id"])
        report = _check(brand, data, entry, text)
        if report["ok"]:
            entry["words_yes"] = {"sha": sha, "at": M._now(), "from": "chat" if seen is None else "board"}
            if M.open_note(entry):
                entry["note"]["answered_at"] = M._now()
        return report
    return _act(brand, batch, script_id, seen, work)


def undo_approve(brand, batch, script_id, seen=None):
    def work(brand, data, entry, text):
        if entry["status"] == "recorded" or not entry.pop("words_yes", None):
            raise ScriptsError("There is no yes to take back on script %s." % entry["id"])
    return _act(brand, batch, script_id, seen, work)


def _save(brand, data, entry, text):
    P.write_text(P.file_in_batch(brand, data["batch"], entry["script_file"]), text)
    note = M.open_note(entry)
    if note:
        note["sha"] = B.text_sha(text)              # their own change is not the answer to their note
    return _check(brand, data, entry, text)


def _learn(brand, batch, entry, before, after):
    """Keep the person's change for whoever writes next: the words said and the words on screen, not the directions."""
    words = ["\n".join(x for _key, part in B.sections(B.parse(text)) for x in
                       (part.say, "On screen: " + part.on_screen if part.on_screen else "") if B.is_filled(x))
             for text in (before, after)]
    edits.record(brand, "script", "batch %s, script %s, %s speaking" % (batch, entry["id"], entry.get("speaker")), *words)


def _backup(brand, batch, entry):
    return P.file_in_batch(brand, batch, os.path.splitext(entry["script_file"])[0] + P.BEFORE_EDIT_SUFFIX)


def edit(brand, batch, script_id, changes, seen=None):
    """Save a person's own changes to the words (see brief.edit) and check them. The version before is
    kept beside the script, so the last change can be undone. Returns the check's report."""
    def work(brand, data, entry, text):
        brief = _written(entry, text)
        new = B.edit(text, changes)
        if B.parse(new).unwritten:
            raise ScriptsError("That would leave the script with no words at all, so nothing was saved.")
        if new == text:
            return report_on(brand, data, entry, brief)
        P.write_text(_backup(brand, batch, entry), text)
        entry["edited"] = {"at": M._now(), "sha": B.text_sha(new)}
        report = _save(brand, data, entry, new)
        _learn(brand, batch, entry, text, new)
        return report
    return _act(brand, batch, script_id, seen, work)


def can_undo_edit(brand, batch, entry, sha):
    """Only while the file still holds that change: undoing over newer words would lose them."""
    return ((entry.get("edited") or {}).get("sha") == sha and sha is not None
            and os.path.isfile(_backup(brand, batch, entry)))


def undo_edit(brand, batch, script_id, seen=None):
    def work(brand, data, entry, text):
        _written(entry, text)
        if not can_undo_edit(brand, batch, entry, B.text_sha(text)):
            raise ScriptsError("There is no change to undo on script %s, or it was changed again since." % entry["id"])
        before = P.read_text(_backup(brand, batch, entry), "The version of the script from before the change")
        entry.pop("edited")
        entry.pop("words_yes", None)
        report = _save(brand, data, entry, before)
        _learn(brand, batch, entry, text, before)
        return report
    return _act(brand, batch, script_id, seen, work)


def send_back(brand, batch, script_id, reasons=(), text="", seen=None):
    """Leave a note asking for the script to be written again. It is not ready to film until the note is
    answered. The words themselves, and any yes to them, are untouched, so undo puts it all back."""
    said = [" ".join("".join(c if c.isprintable() else " " for c in str(x)).split()) for x in list(reasons) + [text]]
    note = ". ".join(x.rstrip(".") for x in said if x)
    if not note:
        raise ScriptsError("Say what should be different, or pick a reason. Nothing was sent back.")
    if len(note) > NOTE_LIMIT:
        raise ScriptsError("That note is too long to keep. Say it in under %d characters." % NOTE_LIMIT)

    def work(brand, data, entry, body):
        _written(entry, body)
        entry["note"] = {"text": note, "at": M._now(), "sha": B.text_sha(body)}
    return _act(brand, batch, script_id, seen, work)


def undo_send_back(brand, batch, script_id, seen=None):
    def work(brand, data, entry, text):
        if not M.open_note(entry):
            raise ScriptsError("There is no note to take back on script %s." % entry["id"])
        entry.pop("note")
    return _act(brand, batch, script_id, seen, work)


def filmed(brand, batch, script_ids, seen=None):
    M.set_status(brand, batch, script_ids, "recorded", seen=seen)
    I.write(brand, batch)


def undo_filmed(brand, batch, script_ids, seen=None):
    M.not_recorded(brand, batch, script_ids, seen=seen)
    I.write(brand, batch)
