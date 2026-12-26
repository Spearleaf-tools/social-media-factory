"""board.py - everything one brand is making, on one page, read straight from its files.

    from smf.studio.review import board
    board.board(brand)                          every piece of work, sorted into stages (the page gets it through
                                                mission.board_details, which puts what Home counts under "Waiting on you")
    board.script(brand, "week 1", "01")         one script's exact words, and its teleprompter text
    board.decide(brand, "week 1", "01", rev, "approve")     a person's yes, no, "I filmed this" or undo
    board.edit(brand, "week 1", "01", rev, {"line-1": {"say": "..."}})      their own change to the words
    board.send_back(brand, "week 1", "01", rev, ["Too long"], "a note")     back to be written again

There is no web server in this file. server.py puts these behind /board.

THE BOARD KEEPS NO RECORD OF ITS OWN
Each kind of work is read from the record its own tool already keeps: posts from their batches,
scripts from each batch's record, long videos from their records, clips from what each recording
has on disk, films from their plans, topic ideas from the topic bank, and work brought in from another
system from earlier.py's record (marked "from before"; posting tools never read it). The lines at the top (the
content flow, the one next step, what needs attention, tomorrow) are the overview's own answer, shown
as given. Reading
the board changes nothing and creates nothing.

COULD NOT READ IS NEVER EMPTY
A kind of work whose record cannot be read is listed as "could not read", with the reason. It is
never shown as "none".

DECISIONS
Scripts are the one kind of work decided here: a yes or no to the idea, then a yes to the exact words
(or a change to them, or a note sending them back), then "I filmed this", and an undo for each. All of
it goes through the functions the `scripts` command runs (scripts_cli.do_approve, scripts/words.py), so
the same checks apply and the same files are written. Every change names the `rev` the person was
looking at. It covers the script's record and its file, and it is compared while holding the
batch's lock: if the script has moved on, nothing is written.

A decision is a person's click on the page. The AI never sends one for them.
"""
from __future__ import annotations

import contextlib
import io
import os
import re
from datetime import date, datetime, timezone
from types import SimpleNamespace
from urllib.parse import quote
from zoneinfo import ZoneInfo

from smf import brands
from smf.posting import compliance as C
from smf.posting import hand_posted as H
from smf.posting import overview as O
from smf.scripts import brief as B
from smf.scripts import index as I
from smf.scripts import manifest as SM
from smf.scripts import paths as SP
from smf.scripts import teleprompter as TP
from smf.scripts import words as W
from smf.studio import earlier as E
from smf.studio import topics as T
from smf.studio.files import StudioError, as_brand
from smf.studio.review.store import Refusal
from smf.video import common as VC
from smf.video import deliver as VD
from smf.video import montage as MO
from smf.video import variants as VV
from smf.youtube import video as Y

STAGES = (("ideas", "Ideas and topics"), ("making", "Being written or made"), ("yours", "Waiting on you"),
          ("ready", "Ready to make or send"), ("made", "Filmed or made"),
          ("scheduled", "Scheduled, or saved to post by hand"), ("out", "Out"))
KINDS = (("post", "post", "Posts"), ("script", "script", "Scripts"), ("clips", "clips", "Clips from recordings"),
         ("youtube", "YouTube video", "YouTube videos"), ("film", "film", "Films"),
         ("topic", "topic idea", "Topic ideas"))
LABEL = {key: one for key, one, _many in KINDS}
DOWN = "down"                                  # turned down or cut: listed apart, never in a stage

# Where a post stands is the overview's own sorting (its `_bucket`); these only say which column.
POST_STAGE = {"waiting_review": ("yours", "waiting for you to look over"),
              "remake": ("making", "being remade"),
              "approved_ready": ("ready", "approved and ready to send"),
              "approved_time_passed": ("ready", "approved, but its time has passed, so it needs a new time"),
              "unclear": ("yours", "parked: nobody knows whether it went out"),
              "held_back": ("yours", "held back"),
              "scheduled": ("scheduled", "scheduled"),
              "exported": ("scheduled", "saved for you to post by hand"),
              "posted": ("out", "posted"),
              "turned_down": (DOWN, "turned down")}
# Where a script stands is the scripts tool's own answer (manifest.where); these only say which column.
SCRIPT_STAGE = {"pitched": "yours", "approved": "making", "draft": "making", "changed": "making", "sent_back": "making",
                "needs_yes": "yours", "validated": "ready", "recorded": "made", SM.CUT: DOWN}
SCRIPT_WORDS = dict(I._STATUS_WORDS, pitched="an idea waiting for your yes or no",
                    needs_yes="written: read it and say yes to the words",
                    changed="changed since it was checked, so it needs checking again",
                    sent_back="you sent it back with a note")
VIDEO_STAGE = {"idea": ("ideas", "an idea: no title or thumbnail chosen yet"),
               "packaged": ("making", "title and thumbnail chosen, script not finished"),
               "scripted": ("ready", "scripted and ready to film"),
               "filmed": ("made", "filmed, not published yet"),
               "published": ("out", "published")}
TOPIC_STAGE = {"proposed": ("ideas", "waiting for your yes"), "approved": ("ideas", "approved, nothing made from it yet"),
               "revise": ("ideas", "sent back to be reworked"), "cut": (DOWN, "turned down")}
# What a person may do with a script, by where it stands. Nothing else is offered. A yes to the words is
# offered on top of these whenever the words pass their check as they are.
CAN = {"pitched": ["approve", "cut"], "approved": ["undo"], SM.CUT: ["undo"],
       "draft": ["edit", "send_back"], "changed": ["edit", "send_back"], "needs_yes": ["edit", "send_back"],
       "sent_back": ["edit", "undo_note"], "validated": ["filmed", "edit", "send_back", "undo_yes"],
       "recorded": ["undo_filmed"]}

_UNREADABLE = (OSError, ValueError, KeyError, TypeError, AttributeError, StudioError, VC.VideoError, brands.BrandError)


def _why(e):
    """One sentence saying why something could not be read. The tools' own errors are already
    written for a person; anything else gets a plain line and never a programmer's message."""
    if isinstance(e, (StudioError, VC.VideoError, brands.BrandError)) and str(e).strip():
        return str(e).strip()
    return "Its files could not be opened or are not in the shape the Factory writes."


def _item(kind, title, stage, state, detail="", **more):
    out = {"kind": kind, "label": LABEL[kind], "title": " ".join(str(title or "").split()) or "(no title)",
           "stage": stage, "state": state, "detail": detail}
    out.update(more)
    return out


# ----------------------------------------------------------------------------- posts
def _posts(brand, o, bad, now, in_review):
    if o["next_step"]["code"] == "record-damaged":
        raise StudioError("The record of what has been posted is damaged, so nobody can say where each post stands.")
    posts, unreadable = O._batches(brand)
    bad.extend(("post", "The batch file %s could not be read, so its posts are missing here." % n) for n in unreadable)
    marks, _lines = H.read_marks(brand)
    tz = ZoneInfo(brand.timezone)
    out = []
    for batch, p in posts:
        key = O._bucket(p, o["by_hand"], now)
        if key == "exported" and (batch, p.id) in marks:
            key = "posted"                              # the overview's rule: put up by hand already
        stage, state = POST_STAGE[key]
        if key == "held_back" and O._words(p.feedback):
            state += ": " + O._words(p.feedback)
        if key == "waiting_review" and p.status == "draft":
            state += ", with something to fix first"
        by_hand = marks.get((batch, p.id)) if key == "posted" else None
        when = O._when((by_hand or {}).get("published_at") or p.scheduled_time_iso)     # put up by hand: the day it really went up
        detail = ", ".join(x for x in (O.NETWORK_NAMES.get(p.platform, p.platform), O._say(when, tz) if when else "", "batch " + os.path.splitext(batch)[0]) if x)
        out.append(_item("post", O._words(p.text), stage, state, detail, topic_id=p.topic_id,
                         link="/#" + quote(p.id, safe="") if batch in in_review else "", ref="%s|%s" % (batch, p.id)))
    return out


# ----------------------------------------------------------------------------- scripts
def _script_state(brand, entry, sha):
    """(where it stands, stage, plain words)."""
    where = SM.where(entry, sha)
    state = SCRIPT_WORDS[where]
    if where == "draft":
        n = entry.get("open_findings") or 0
        state = "written, with %s to fix" % O._n(n, "thing") if n else "written, needs checking again"
    if where in ("needs_yes", "validated", "recorded") and entry.get("needs_sign_off"):
        state += ". Before it is posted it needs a sign-off from %s" % C.signer(brand)
    return where, SCRIPT_STAGE[where], state


def _scripts(brand, bad):
    out = []
    for batch in SP.list_batches(brand):
        try:
            rows = []
            for e in SM.load(brand, batch)["scripts"]:
                sha = SM.file_sha(SM.script_text(brand, batch, e))
                where, stage, state = _script_state(brand, e, sha)
                rows.append(_item("script", e.get("title"), stage, state, "batch %s, script %s" % (batch, e["id"]),
                                  topic_id=e.get("topic_id") or "",
                                  script={"batch": batch, "id": e["id"], "rev": SM.rev(e, sha), "where": where}))
        except _UNREADABLE as e:
            bad.append(("script", "The script batch '%s' could not be read. %s" % (batch, _why(e))))
        else:
            out += rows
    return out


# ---- a script as a person reads it
FIELD_WORDS = {"promise": "What the opening promises (a note to keep it honest: not said or shown)", "say": "What you say", "show": "What people see",
               "on_screen": "Words on screen", "editor": "What the editor puts on screen"}
_POINTERS = (("fact:", "a fact you recorded (%s)"), ("proof:", "proof you gave (%s)"), ("offer:", "your offer (%s)"),
             ("pillar:", "your subject (%s)"), ("audience.questions_they_ask", "a question your customers ask"),
             ("audience.", "what you said about your customers"))


def _source_words(source):
    """Where something comes from, without the pointer the tools use."""
    source = (source or "").strip()
    for start, words in _POINTERS:
        if source.startswith(start):
            return words % source[len(start):].strip() if "%s" in words else words
    return source


def _sections(brief):
    """The script in the order it is filmed: [{"key", "name", "style", "fields", "source"}]. `style` is how the part
    is filmed, to read and never to type over; it is "" in a script from before the styles."""
    out, words = [], dict(FIELD_WORDS, show="What you do") if B.is_styled(brief) else FIELD_WORDS
    for key, part in B.sections(brief):
        kind = key.split("-")[0]
        fields = [{"name": f, "label": words[f], "value": getattr(part, f) if B.is_filled(getattr(part, f)) else ""}
                  for f in B.EDITABLE[kind]]
        if kind != "cta" or any(f["value"] for f in fields) or part.kind != "none":
            out.append({"key": key, "name": {"opening": "The opening", "cta": "The ending"}.get(key) or "Line %d" % part.number,
                        "style": part.style, "fields": fields, "source": _source_words(part.source)})
    return out


# The checks speak to whoever writes the file. Where one asks for something a person cannot see on the page,
# they get it in their own terms, and a way out.
_OWNER_WORDS = {
    "no-source": "%s states a fact that nothing in your files backs up yet. Take the fact out, or send the script back "
                 "and say where the fact comes from.",
    "source-missing": "%s leans on something in your files that is not there. Send it back so your AI can put that right.",
    "no-picture": "%s has no picture yet. Say what people see while the words are said.",
}
_FOR_THE_AI = dict.fromkeys(("hook-test", "open-loop", "last-line"),
                            "The notes on how the opening and the ending work are not finished. Send it back so your AI "
                            "can finish them.")
_FOR_THE_AI.update(dict.fromkeys(("format", "wrong-brand", "wrong-batch", "wrong-script", "speaker", "job", "style"),
                                 "Part of the script is not written down the way the Factory needs it. Send it back so "
                                 "your AI can put that right."))
_LABEL_WORDS = (("'Say:'", "what you say"), ("'Say'", "what you say"), ("'Show:'", "what people see"),
                ("'Show'", "what people see"), ("'On screen'", "the words on screen"), ("'Promise'", "what it promises"))


def _findings(found):
    out = []
    for f in found:
        said = _FOR_THE_AI.get(f.rule)
        if not said and f.rule in _OWNER_WORDS:
            said = _OWNER_WORDS[f.rule] % re.split(r" (?:states|points to|has) ", f.detail)[0]
        if not said:
            said = C._plain([str(f)])[0]
            for label, words in _LABEL_WORDS:
                said = said.replace(label, words)
        if said not in out:
            out.append(said)
    return out


def script(brand, batch, script_id):
    """One script for reading: its pitch, its words part by part, what the check finds in them right now, and
    what a person may do with it. Reads only."""
    brand = as_brand(brand)
    data = SM.load(brand, batch)
    e = SM.find(data, script_id)
    text = SM.script_text(brand, batch, e)
    sha = SM.file_sha(text)
    where, stage, state = _script_state(brand, e, sha)
    brief = B.parse(text) if text is not None else None
    written = brief is not None and not brief.unwritten
    can = list(CAN[where])
    tele, tele_note, fixes, notes = None, "", [], []
    if written:
        tele_state, tele_note = TP.state(brand, batch, e, brief)
        if tele_state in ("current", "stale", "edited"):
            tele = SP.read_text(SP.file_in_batch(brand, batch, e["teleprompter_file"]), "The teleprompter file")
        if tele_state == "current":
            tele_note = ""
        if where == "approved":
            can += ["edit", "send_back"]
        if where in ("approved", "draft", "changed", "needs_yes", "sent_back"):
            report = W.report_on(brand, data, e, brief)
            fixes = _findings([f for f in report["findings"] if f.severity == "ERROR"])
            notes = _findings([f for f in report["findings"] if f.severity == "WARN"])
            if report["ok"]:
                can.insert(0, "words_yes")
            if W.can_undo_edit(brand, batch, e, sha):
                can.append("undo_edit")
    source = _source_words(e.get("source_ref"))
    if e.get("body"):
        source = "part %s of %s" % (e["body"], source)
    pitch = [("Made again on purpose", e.get("made_again")), ("What is seen first", e.get("opening_picture")),
             ("Words on screen at the start", e.get("hook")), ("The angle", e.get("angle")),
             ("Their take", e.get("take")),                  # whoever approves a pitch sees the words it rests on
             ("Type", e.get("type")), ("Job", B.JOB_NAMES.get(e.get("job"), e.get("job"))),
             ("Who speaks", e.get("speaker")), ("Seconds", e.get("length")), ("Where it comes from", source)]
    note, yes = e.get("note") or {}, e.get("words_yes") or {}
    return {"batch": batch, "id": e["id"], "title": e.get("title") or "", "status": e["status"], "stage": stage,
            "where": where, "state": state, "rev": SM.rev(e, sha), "can": can,
            "pitch": [{"name": name, "value": str(value)} for name, value in pitch if value not in (None, "")],
            "text": text if written else None, "teleprompter": tele, "teleprompter_note": tele_note,
            "idea": brief.idea if written and B.is_filled(brief.idea) else "", "sections": _sections(brief) if written else [],
            "styles": B.strip(brief) if written else "",
            "bring": [n for n in brief.shoot_notes if B.is_filled(n)] if written else [],
            "film": {"first": brief.opening.show, "words": TP.render(brief).rstrip("\n")} if where == "validated" else None,
            "fixes": fixes, "notes": notes,
            "note": {"text": note["text"], "answered": bool(note.get("answered_at"))} if note.get("text") else None,
            "yes": {"at": yes["at"], "from": yes.get("from")} if where == "validated" else None}


# ---- changing one
_DO = {"words_yes": W.approve, "undo_yes": W.undo_approve, "undo_note": W.undo_send_back, "undo_edit": W.undo_edit,
       "filmed": lambda brand, batch, sid, seen: W.filmed(brand, batch, [sid], seen=seen),
       "undo_filmed": lambda brand, batch, sid, seen: W.undo_filmed(brand, batch, [sid], seen=seen)}


def _pitch_decision(brand, batch, sid, seen, decision):
    if decision == "undo":
        SM.set_status(brand, batch, [sid], "pitched", seen=seen)
        I.pitch_sheet(brand, batch)
        I.write(brand, batch)
        return
    from smf.scripts.scripts_cli import do_approve      # the function the `scripts approve` command runs
    asked = SimpleNamespace(batch=batch, all=False, scripts=[sid] if decision == "approve" else None,
                            cut=[sid] if decision == "cut" else None, seen=seen)
    with contextlib.redirect_stdout(io.StringIO()):     # its printed lines are for the AI; the page has its own
        do_approve(brand, asked)


def _change(brand, batch, script_id, rev, action, work):
    """Do one thing a person pressed, and return the script as it now stands. Raises Refusal, with the
    fresh script, when `rev` is not what is on disk or the action is not on offer."""
    brand = as_brand(brand)
    now = script(brand, batch, script_id)
    if not isinstance(rev, str) or rev != now["rev"]:
        raise Refusal("This script changed after the page showed it to you, so nothing was saved. "
                      "Here it is as it stands now.", 409, script=now)
    if action not in now["can"]:
        raise Refusal("That is not something you can do with this script right now: it is %s. "
                      "Nothing was changed." % now["state"], 409, script=now)
    try:
        work(brand, now["id"])                          # compares `rev` again, holding the lock
    except StudioError as e:
        raise Refusal(str(e), 409, script=script(brand, batch, script_id))
    return script(brand, batch, script_id)


def decide(brand, batch, script_id, rev, decision):
    """A person's button: "approve", "cut" or "undo" on a pitch; "words_yes", "filmed" and their undos on a
    written script."""
    if decision in ("approve", "cut", "undo"):
        return _change(brand, batch, script_id, rev, decision,
                       lambda b, sid: _pitch_decision(b, batch, sid, rev, decision))
    if not isinstance(decision, str) or decision not in _DO:
        raise Refusal("The board does not know that decision. Nothing was changed.")
    return _change(brand, batch, script_id, rev, decision, lambda b, sid: _DO[decision](b, batch, sid, seen=rev))


def edit(brand, batch, script_id, rev, changes):
    return _change(brand, batch, script_id, rev, "edit", lambda b, sid: W.edit(b, batch, sid, changes, seen=rev))


def send_back(brand, batch, script_id, rev, reasons, note):
    if not isinstance(reasons, list) or not isinstance(note, str):
        raise Refusal("That note did not arrive in the shape the board sends. Nothing was changed.")
    return _change(brand, batch, script_id, rev, "send_back",
                   lambda b, sid: W.send_back(b, batch, sid, reasons, note, seen=rev))


# ----------------------------------------------------------------------------- long videos, clips, films, topics
def _videos(brand, bad):
    out = []
    for video_id in Y.list_ids(brand):
        try:
            b = Y.load(brand, video_id)
            stage, state = VIDEO_STAGE[b.get("status")]
            out.append(_item("youtube", b.get("chosen_title") or b.get("topic"), stage, state, "started %s" % b.get("created", ""), ref=video_id))
        except _UNREADABLE as e:
            bad.append(("youtube", "The video '%s' could not be read. %s" % (video_id, _why(e))))
    return out


def _count(folder):
    return sum(1 for n in os.listdir(folder) if n.lower().endswith(".mp4")) if os.path.isdir(folder) else 0


def _clips(brand, bad):
    out = []
    for rec in VC.list_recordings(brand):
        try:
            fine, rough = _count(VC.output_dir(brand, rec, "fine")), _count(VC.output_dir(brand, rec, "rough"))
            if os.path.isfile(os.path.join(VD.inbox_for(brand, rec), VD.MANIFEST_FILE)):
                stage, state = "made", "clips delivered for posting"
            elif os.path.isfile(os.path.join(VC.recording_dir(brand, rec), VC.CLIPPED_BEFORE)):
                stage, state = "made", "already clipped before it was brought here"
            elif os.path.isfile(VV.manifest_path(brand, rec)):
                stage, state = "making", "clips cut, versions being made"
            elif fine or rough:
                stage, state = "making", ("%s cut and tidied" % O._n(fine, "clip") if fine else "%s made" % O._n(rough, "rough cut"))
            elif os.path.isfile(VC.output_dir(brand, rec, VC.CUT_LIST_FILE)):
                stage, state = "making", "clips chosen, not cut yet"
            elif os.path.isfile(os.path.join(VC.transcriptions_dir(brand, rec), VC.TRANSCRIPT_FILE)):
                stage, state = "making", "transcribed, clips not chosen yet"
            else:
                stage, state = "ideas", "a recording, not transcribed yet"
            out.append(_item("clips", rec, stage, state))
        except _UNREADABLE as e:
            bad.append(("clips", "The recording '%s' could not be read. %s" % (rec, _why(e))))
    return out


def _films(brand, bad):
    root = os.path.dirname(MO.film_dir(brand, "any"))
    out = []
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        folder = os.path.join(root, name)
        if name.startswith(".") or not os.path.isfile(os.path.join(folder, MO.PLAN_FILE)):
            continue
        try:
            plan = MO.load(brand, name)
            done = os.path.isfile(os.path.join(folder, MO.FILM_FILE))
            out.append(_item("film", plan.get("title") or name, "made" if done else "making",
                             "the film is made" if done else "planned, the film is not made yet"))
        except _UNREADABLE as e:
            bad.append(("film", "The film '%s' could not be read. %s" % (name, _why(e))))
    return out


def _topics(brand, moved_on):
    found = {}
    for t in T.load_bank(brand) + [t for run in T.list_runs(brand) for t in T.load_run(brand, run)]:
        if t.get("status") == "approved" or t.get("topic_id") not in found:     # a yes anywhere counts, as in the overview
            found[t.get("topic_id")] = t
    out = []
    for topic_id, t in found.items():
        stage, state = TOPIC_STAGE[t.get("status")]
        if not (t.get("status") == "approved" and topic_id in moved_on):       # it is a post or a script now
            out.append(_item("topic", t.get("title") or topic_id, stage, state))
    return out


# ----------------------------------------------------------------------------- brought in from before
EARLIER_STAGE = {"idea": ("ideas", "an idea"), "draft": ("yours", "a draft: read it and say yes or send it back"),
                 "approved": ("ready", "approved"), "recorded": ("made", "filmed"), "finished": ("made", "finished"),
                 "scheduled": ("scheduled", "scheduled in the earlier system, not by the Factory"),
                 "posted": ("out", "posted, by the earlier system's record")}


def _earlier_stage(one):
    if one["dropped"]:
        return DOWN, "you took it off the board"
    if one["is_sent_back"]:
        return "making", "sent back to be changed"
    return EARLIER_STAGE[one["stage"]]


def earlier_view(brand, one):
    """One brought-in item for reading: earlier.py's item with its stage and state in the board's words."""
    stage, state = _earlier_stage(one)
    film = one["stage"] == "approved" and not one["dropped"] and one["kind"] in ("script", "youtube") and one["words"].strip()
    where = {"approved": "validated", "recorded": "recorded"}.get(one["stage"], one["stage"])
    return {"earlier": True, "id": one["id"], "rev": one["rev"], "label": LABEL[one["kind"]], "title": one["title"] or "(no title)",
            "batch": one["batch"], "stage": stage, "state": state, "where": where, "can": one["can"], "last": one["last"],
            "words": one["words"], "opening": one.get("opening", ""), "notes": one.get("notes", ""),
            "made": one.get("made", ""), "from": one.get("from", ""), "sent_back": one["sent_back"] if one["is_sent_back"] else "",
            "film": {"first": one.get("opening", ""), "words": one["words"]} if film else None, "bring": []}


def _earlier(brand):
    out = []
    for one in E.items(brand):
        stage, state = _earlier_stage(one)
        out.append(_item(one["kind"], one["title"], stage, state, "batch " + one["batch"] if one["batch"] else "",
                         earlier={"id": one["id"], "rev": one["rev"], "batch": one["batch"]}))
    return out


# ----------------------------------------------------------------------------- the whole board
def _tomorrow(o):
    if not o.get("tomorrow"):
        return "Could not check what is scheduled for tomorrow."
    day = O._say_day(date.fromisoformat(o["tomorrow"]["day"]))
    n = o["tomorrow"]["count"]
    if not n:
        return "Nothing is scheduled for tomorrow (%s)." % day
    return "%s tomorrow (%s)." % (O._n(n, "post goes out", "posts go out"), day)


def board(brand, in_review=(), now=None):
    """Everything this brand is making, as data for the page. `in_review` is the names of the
    batch files the review page beside the board has open, so a post can link to its card there.
    Reads only; `now` is for tests."""
    brand = as_brand(brand)
    now = now or datetime.now(timezone.utc)
    now = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    o = O.overview(brand, now=now)
    items, bad = [], []
    readers = (("post", lambda: _posts(brand, o, bad, now, set(in_review))), ("script", lambda: _scripts(brand, bad)),
               ("clips", lambda: _clips(brand, bad)), ("youtube", lambda: _videos(brand, bad)),
               ("film", lambda: _films(brand, bad)),
               ("topic", lambda: _topics(brand, {i.get("topic_id") for i in items if i.get("topic_id")})))
    for kind, read in readers:
        try:
            items += read()
        except _UNREADABLE as e:
            bad.append((kind, _why(e)))
    try:
        items += _earlier(brand)                     # after the topics, so it takes no part in what "moved on"
    except _UNREADABLE as e:
        bad.append(("script", _why(e)))
    kinds = [{"kind": key, "name": many, "count": sum(1 for i in items if i["kind"] == key and i["stage"] != DOWN),
              "could_not_read": [why for k, why in bad if k == key]} for key, _one, many in KINDS]
    return {"brand": {"id": brand.id, "name": brand.name},
            "top": {"flow": o["flow"], "steps": o["steps"], "code": o["next_step"]["code"],
                    "next_step": o["next_step"]["sentence"], "problem": o["next_step"]["code"] in O.PROBLEM_CODES,
                    "attention": [p["what"] for p in o["problems"]] + list(o["warnings"]), "tomorrow": _tomorrow(o)},
            "kinds": kinds,
            "stages": [{"key": key, "title": title, "items": [i for i in items if i["stage"] == key]}
                       for key, title in STAGES],
            "turned_down": [i for i in items if i["stage"] == DOWN]}
