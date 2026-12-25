"""history.py - what each of a brand's own records says happened. mission.py puts them in order. Reads only.

Each source is a function of the brand that returns [{"at", "what", "title", "who", "note"}], and may add "op" and
"undone_at". A time with no zone is this computer's own clock, which is what the tools write. Another source is one line in SOURCES."""
from __future__ import annotations

import glob
from datetime import datetime

from smf import brands
from smf.posting import finished as FIN
from smf.posting import hand_posted as H
from smf.posting import results as R
from smf.posting import send as SEND
from smf.posting import state as S
from smf.scripts import manifest as SM
from smf.scripts import paths as SP
from smf.studio import earlier
from smf.studio import posts as P
from smf.studio.export import NETWORK_NAMES
from smf.studio.review import store as RS


def _event(at, what, title="", who="", note=""):
    return {"at": at, "what": what, "title": " ".join(str(title or "").split())[:80], "who": who or "", "note": note or ""}


def _scripts(brand):
    out = []
    for batch in SP.list_batches(brand):
        for e in SM.load(brand, batch)["scripts"]:
            yes, note = e.get("words_yes") or {}, e.get("note") or {}
            for at, what, said in ((e.get("approved_at"), "Script idea approved", ""),
                                   (yes.get("at"), "Script words approved", ""),
                                   ((e.get("edited") or {}).get("at"), "Script words changed by you", ""),
                                   (note.get("at"), "Script sent back", note.get("text")),
                                   (e.get("recorded_at"), "Script filmed", "")):
                if at:
                    out.append(_event(at, what, e.get("title"), note=said))
    return out


# What the review page wrote down: what it is to Mission Control, in words, and in words when it is taken back.
_ON_A_POST = {"approve": ("approve", "approved", "the approval"), "approve-all": ("approve", "approved", "the approval"),
              "edit": ("edit", "edited", "the edit"), "reject": ("drop", "turned down", "turning down"),
              "remake": ("changes", "sent back", "sending back")}


def _posts(brand):
    """What was decided on the review page, from the history file it keeps beside each batch. The words are the post's
    as they stood when it was decided, so a yes is never shown on words that came later."""
    out = []
    versions = glob.escape(brand.path("Output", "batches", P.NEW_VERSIONS))
    for path in R.batch_files(brand) + sorted(p for p in glob.glob(versions + "/*.json") if brands.own_file(brand.home, p)):
        try:
            on = {p.id: "Post on " + NETWORK_NAMES.get(p.platform, p.platform) for p in P.load_batch(path, brand.id)[0]}
            log, rows = RS.read_history(path), {}
        except (OSError, ValueError, TypeError, AttributeError):
            continue                                        # another brand's, or damaged, which Home says
        for n, e in enumerate(log):
            pid, did, prev = e.get("post_id"), e.get("action"), e.get("prev")
            if e.get("actor") != RS.ACTOR or not isinstance(prev, dict):
                continue                                    # only looked at, or saved for posting by hand
            post = on.get(pid, "Post")                      # one no longer in its batch
            words = prev.get("text") or " ".join(prev.get("thread") or [])
            if did == "undo":
                was = (RS.undo_stack(log[:n], pid) or [{}])[-1]
                if id(was) in rows:
                    rows[id(was)]["undone_at"] = e.get("at")
                row = _event(e.get("at"), post + ": decision undone", words)
                row.update(op="undo", note="Undid %s. %s: %s" % (_ON_A_POST.get(was.get("action"), ("", "", "a change"))[2], post, row["title"]))
            elif did in _ON_A_POST:
                op, said, _back = _ON_A_POST[did]
                note = str(e.get("note") or "") if did in ("reject", "remake") else ""
                if did == "remake":
                    kind, _, note = note.partition("] ")
                    said += " for a new picture" if kind == "[image" else " for new words"
                row = dict(_event(e.get("at"), "%s %s" % (post, said), words, note=note), op=op)
            else:
                continue
            rows[id(e)] = row
        out += rows.values()
    return out[::-1]                                        # two in the same second: the later one first


def _sent(brand):
    rows, _bad = S.read_lines(SEND.sent_log_path(brand))
    out = [_event(r.get("at"), "Sent to the scheduling service for %s" % NETWORK_NAMES.get(r.get("platform"), r.get("platform")), r.get("text"))
           for r in rows if r.get("brand") == brand.id]
    marks, _bad = H.read_marks(brand)
    return out + [_event(m.get("recorded_at"), "Recorded as put up by hand on %s" % NETWORK_NAMES.get(m.get("platform"), m.get("platform")), m.get("text"))
                  for m in marks.values()]


def _finished(brand):
    rows, bad = FIN.read(brand)
    if bad:
        raise ValueError("damaged")
    words = {FIN.OK: "Video marked OK to post", FIN.BACK: "Video sent back", FIN.UNDO: "Video decision undone"}
    return [_event(r.get("at"), words.get(r.get("action"), "Video"), r.get("title"), note=r.get("note")) for r in rows]


EARLIER = {"approve": "Approved", "reopen": "Approval taken back", "send_back": "Sent back", "filmed": "Filmed", "undo": "Decision undone",
           "edit": "Words changed", "drop": "Taken off the board", "note": "Note", "other": "Noted", "restore": "Put back"}


def _earlier(brand):
    """One from before the move keeps its own id, items and author ("before"), so it reads as it did there."""
    return [dict(_event(e["at"], EARLIER.get(e["what"], "Noted"), e["title"], e["who"], e["note"]),
                 **({"before": e} if e.get("id") else {})) for e in earlier.events(brand)]


SOURCES = (("The script records", _scripts), ("The review page", _posts), ("The work brought in from before", _earlier), ("The record of posts sent", _sent), ("The finished-video checks", _finished))


def _moment(text):
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).astimezone()
    except ValueError:
        return None
