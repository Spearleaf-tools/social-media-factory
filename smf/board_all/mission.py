"""mission.py - Mission Control: every brand's work in one picture, and the buttons on it.

The page (web/) asks for one picture of everything (`snapshot`), one item's words (`read`), what happened
(`history`) and the calendar (`calendar`), and sends back what a person pressed (`act`, `edit`, `undo`).

NOTHING HERE IS A SECOND RECORD OF THE WORK. Items come from the brand's own files through the board
(studio/review/board.py), the work brought in from before (studio/earlier.py) and the finished videos
(videos.py), and a press goes to the same function that already decides that kind of work, with its checks.
What is kept here is one line per press, in the brand's _state/mission-control.jsonl: it is what History shows,
what Undo undoes, and the only home of two small things: how a video gets made, and take notes on set.

Looking writes nothing. A press is a person's: the AI never sends one for them.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import statistics
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Response, jsonify, request, send_file, send_from_directory

from smf import bootstrap, brands, status
from smf.board_all import calendar_view as CV
from smf.board_all import going_out as GO
from smf.board_all import history as HI
from smf.board_all import map_view as MV
from smf.board_all import path as PA
from smf.board_all import pillars as PI
from smf.board_all import plan_view as PV
from smf.board_all import videos as V
from smf.onboarding_page import session as onboarding
from smf.posting import accounts as A
from smf.posting import change as CHANGE
from smf.posting import channels as CH
from smf.posting import finished as FIN
from smf.posting import flow as F
from smf.posting import overview as O
from smf.posting import past_posts as PAST
from smf.posting import results as R
from smf.posting import send as SEND
from smf.scripts import manifest as SM
from smf.scripts import paths as SP
from smf.shoot import cli as SH
from smf.studio import earlier as E
from smf.studio import posts as P
from smf.studio import readers
from smf.studio import topics as T
from smf.studio.files import StudioError
from smf.studio.review import board as B
from smf.studio.review.store import Refusal

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
# This computer only: {"helper": "your AI by name", "logo": "a file.svg", "brands": {"<id>": "the line under its name"},
# "hidden": ["<id>"]}.
# Brands named there come first, in that order.
LOOK = os.path.join(".factory", "mission-control.json")
LOG = "mission-control.jsonl"
STAGES = ("idea", "draft", "approved", "recorded", "finished", "scheduled", "posted")
MADE = {"filmed": "Filmed by you", "long": "Long-form, filmed by you", "client": "Filmed by the client",
        "conv": "AI conversation", "solo": "AI solo", "stills": "AI stills", "clip": "Clips", "post": "Posts"}
_MADE_OF = {name: key for key, name in MADE.items()}
_MADE_BY_KIND = {"youtube": "long", "clips": "clip", "post": "post", "film": "stills"}
FILMED, MOVABLE = ("filmed", "long", "client"), ("filmed", "long", "conv", "solo", "stills")    # the page's madeBar offers the same
OPS = ("approve", "changes", "recorded", "made", "ok", "reopen", "drop", "note")
# Where the board's own answers go on this page. A flag says who has the next move.
_SCRIPT = {"pitched": ("idea", "your yes"), "approved": ("idea", ""), "draft": ("draft", "being written"),
           "changed": ("draft", "being written"), "sent_back": ("draft", "needs changes"), "needs_yes": ("draft", ""),
           "validated": ("approved", ""), "recorded": ("recorded", "")}
_POST = {"yours": ("draft", "look over"), "making": ("draft", "being written"), "ready": ("finished", ""),
         "scheduled": ("scheduled", ""), "out": ("posted", "")}
_OTHER = {"ideas": "idea", "making": "recorded", "yours": "draft", "ready": "approved", "made": "recorded",
          "scheduled": "scheduled", "out": "posted"}
_WITH_AI = ("needs changes", "being written", "stale")
STALE_DAYS, WINDOW_DAYS, FAILED_DAYS = 45, 60, 60
MIN_PER_SCRIPT, MIN_PER_FILM = 3, 8
NETWORKS = ("youtube", "instagram", "tiktok", "linkedin", "facebook", "twitter")
NAMES = {"youtube": "YouTube", "instagram": "Instagram", "tiktok": "TikTok", "linkedin": "LinkedIn",
         "facebook": "Facebook", "twitter": "X", "threads": "Threads"}


def _now():
    return datetime.now(timezone.utc)


def _iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


def _mtime(path):
    try:
        return _iso(os.stat(path).st_mtime)
    except OSError:
        return None


def _rel(path):
    return os.path.relpath(path, os.path.dirname(brands.CLIENT_DIR)).replace(os.sep, "/")


# ----------------------------------------------------------------------------- one line per press
def _log_path(brand):
    return os.path.join(brand.state_dir, LOG)


def _is_event(e):
    return (isinstance(e, dict) and all(isinstance(e.get(k), str) for k in ("id", "ts", "op", "note"))
            and isinstance(e.get("items"), list) and O._when(e["ts"]) is not None)


def events(brand):
    path = _log_path(brand)
    if not os.path.lexists(path):
        return []
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f.read().split("\n"):
                if line.strip():
                    out.append(json.loads(line))
    except (OSError, ValueError):
        out = [None]
    if not all(_is_event(e) for e in out):
        raise StudioError("The record of what was pressed on these pages (%s in the brand's _state folder) is "
                          "damaged. Nothing was changed. Ask your AI to repair it." % LOG)
    return out


def _in_force(evs):
    undone = {e.get("undoes") for e in evs}
    return [e for e in evs if e["op"] != "undo" and e["id"] not in undone]


def _log(brand, op, ids, titles, note="", **extra):
    now = _now()
    ev = {"id": "ev_" + now.strftime("%Y%m%d%H%M%S") + secrets.token_hex(3), "ts": now.isoformat(timespec="seconds"),
          "op": op, "items": ids, "titles": titles, "note": note, **extra}
    with E._Lock(brand):
        with open(_log_path(brand), "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    return dict(ev, client=brand.id)


# ----------------------------------------------------------------------------- every item
def _item(id, made, batch, title, stage, updated=None, source="", flags=(), **detail):
    return {"id": id, "made": made, "batch": batch or "Everything else", "title": title or "(no title)", "stage": stage,
            "updated": updated or None, "source": source, "flags": [f for f in flags if f], "detail": detail}


def _earlier(brand, now):
    out = []
    for one in E.items(brand):
        if one["dropped"]:
            continue
        made = _MADE_OF.get(one.get("made")) or _MADE_BY_KIND.get(one["kind"], "filmed")
        when = O._when(one.get("updated"))
        # Only posts go stale: a script waits as long as it takes.
        draft_post = made == "post" and one["stage"] == "draft"
        stale = draft_post and when and now - when > timedelta(days=STALE_DAYS)
        # Some of it carries the day it is booked for. A day still to come is not when it changed.
        updated = max((t for t in (one.get("updated"), one.get("approved_at")) if t and (O._when(t) or now) <= now), default=None)
        out.append(_item("earlier:" + one["id"], made, one["batch"], one["title"], one["stage"], updated, one.get("from", ""),
                         ("needs changes" if one["is_sent_back"] else "", "stale" if stale else "",
                          "look over" if draft_post and not one["is_sent_back"] and not stale else ""),
                         reason=one["sent_back"] if one["is_sent_back"] else ""))
    return out


def _script_files(brand):
    out = {}
    for batch in SP.list_batches(brand):
        try:
            for e in SM.load(brand, batch)["scripts"]:
                out[(batch, e["id"])] = SP.file_in_batch(brand, batch, e["script_file"])
        except (OSError, StudioError):
            continue                                        # the board has already said it could not be read
    return out


def _planned_as_posts(brand):
    """The titles of the topics that planning gave to a network to read, not to watch."""
    try:
        topics = T.load_bank(brand) + [t for run in T.list_runs(brand) for t in T.load_run(brand, run)]
        return {" ".join(str(t.get("title") or t.get("topic_id")).split()) for t in topics for plan in (t.get("plans") or {}).values()
                if set(plan.get("platform_shapes") or {}) - {"youtube", "tiktok"}}
    except (OSError, ValueError, TypeError, AttributeError, StudioError):
        return set()                                        # the board has already said it could not be read


def _card_id(i):
    """One id for a card on the board and for the item made from it."""
    if "earlier" in i:
        return "earlier:" + i["earlier"]["id"]
    if i["kind"] == "script":
        return "script:%s|%s" % (i["script"]["batch"], i["script"]["id"])
    return "%s:%s" % (i["kind"], i.get("ref") or i["title"])


def items(brand, now=None, in_review=()):
    """(every item as it stands, what could not be read, the board it came from)."""
    now = now or _now()
    data = B.board(brand, in_review, now)
    bad = [why for k in data["kinds"] for why in k["could_not_read"]]
    seen, bad_videos = [], []
    try:
        looked = V.build(brand, now)
        seen, bad_videos = [v for v in looked["videos"] if v["playable"]], looked["could_not_read"]
    except (OSError, ValueError, StudioError):
        bad_videos = ["The finished videos could not be read."]
    bad += bad_videos
    has_video = {(v["kind"], v["ref"]) for v in seen}
    files, as_posts, out = _script_files(brand), _planned_as_posts(brand), []
    for stage in data["stages"]:
        for i in stage["items"]:
            kind, at = i["kind"], stage["key"]
            if "earlier" in i:
                continue
            if kind == "script":
                ref = i["script"]
                where, flag = _SCRIPT[ref["where"]]
                path = files.get((ref["batch"], ref["id"]), "")
                out.append(_item(_card_id(i), "filmed", ref["batch"], i["title"], where,
                                 _mtime(path) if path else None, _rel(path) if path else "", (flag,), state=i["state"]))
            elif kind == "post":
                where, flag = _POST[at]
                name = i["ref"].split("|")[0]
                path = brand.path("Output", "batches", name)
                out.append(_item(_card_id(i), "post", os.path.splitext(name)[0], i["title"], where, _mtime(path),
                                 _rel(path), (flag, "by hand" if i["state"] == B.POST_STAGE["exported"][1] else ""), state=i["state"], text=i["title"]))
            elif kind == "youtube":
                if ("Long video", i["ref"]) in has_video and at != "out":
                    continue
                out.append(_item(_card_id(i), "long", "YouTube long-form", i["title"],
                                 "idea" if at == "making" else _OTHER[at], state=i["state"]))
            elif kind == "clips":
                # A recording clipped before it came here is no work to do; a delivered one shows as its videos.
                if at != "made":
                    out.append(_item(_card_id(i), "clip", "Recordings", i["title"], "recorded", state=i["state"]))
            elif kind == "film":
                if ("Film", i["title"]) not in has_video and at != "made":
                    out.append(_item(_card_id(i), "stills", "Films", i["title"], "recorded", state=i["state"]))
            else:
                out.append(_item(_card_id(i), "post" if i["title"] in as_posts else "filmed", "Topic ideas", i["title"], _OTHER[at], state=i["state"]))
    for v in seen:
        flag = {FIN.OK: "ok to post", FIN.BACK: "needs changes"}.get(v["state"], "to check")
        path = os.path.join(brand.home, v["file"])
        batch = {"Clip": v["ref"], "Film": "Films"}.get(v["kind"], "YouTube long-form")
        out.append(_item("video:" + v["file"], {"Clip": "clip", "Film": "stills"}.get(v["kind"], "long"), batch, v["title"],
                         "scheduled" if v["sent"] else "finished", _mtime(path), _rel(path), ("" if v["sent"] else flag,),
                         file=v["file"], sha256=v["sha256"], approval=v["approval"], reason=v["note"]))
    out += _earlier(brand, now)
    made = {i: e["made"] for e in _in_force(events(brand)) if e["op"] == "made" for i in e["items"]}
    for one in out:
        one["made"] = made.get(one["id"], one["made"])
    return out, bad, data


def _find(brand, item_id):
    one = next((i for i in items(brand)[0] if i["id"] == item_id), None)
    if not one:
        raise Refusal("That one is not on the board any more. Refresh the page.", 404)
    return one


# ----------------------------------------------------------------------------- one item's words
def _script_ref(item_id):
    batch, _, sid = item_id[len("script:"):].rpartition("|")
    return batch, sid


def _said(script):
    """[(part, words)] for the parts of a script that are said, in order."""
    return [(s["key"], " ".join(f["value"].split())) for s in script["sections"] for f in s["fields"]
            if f["name"] == "say" and f["value"].strip()]


def _checker(brand, source):
    """What the fact checker and the cold reader said about these exact words. "" when neither has read them."""
    rel = source.split("/", 2)[-1]
    try:
        rows = [r["reading"] for r in readers.readings(brand, rel, "", "") if r["current"]] if source else []
        said = []
        for x in rows:
            a, facts = x["answer"], x["reader"] == readers.FACTS
            flagged = [c for c in a["claims"] if c["verdict"] not in ("supported", "not a claim")] + a["misleading"] if facts else a["unclear"]
            said.append("%s flagged %s" % ("The fact checker" if facts else "The cold reader", O._n(len(flagged), "line")))
        return ". ".join(said)
    except (OSError, ValueError, KeyError, TypeError, StudioError):
        return "What the second readers found could not be read"


def _words(kind, was):
    """(the words, what is seen first) as the page shows them, of earlier.item's or board.script's answer."""
    if kind == "earlier":
        return was["words"], was.get("opening", "")
    if not was["text"]:                                     # an idea: what they say yes or no to
        return "\n\n".join("%s: %s" % (p["name"], p["value"]) for p in was["pitch"]), ""
    return "\n\n".join(words for _part, words in _said(was)), \
        next((f["value"] for part in was["sections"] if part["key"] == "opening" for f in part["fields"] if f["name"] == "show"), "")


def _digest(title, text, visual):
    return hashlib.sha256("\0".join([title, text, visual]).encode("utf-8")).hexdigest()[:16]


def read(brand, one):
    """The item with its words: {"script": {"text", "visual"}, "digest", ...}. The digest is of exactly what is shown, and
    `rev` is the version it was read from: a decision that carries it is refused once there is a newer one."""
    text, visual, rev, detail = "", "", "", dict(one["detail"])
    kind, _, ref = one["id"].partition(":")
    if kind == "earlier":
        was = E.item(brand, ref)
        (text, visual), rev, detail["notes"] = _words(kind, was), was["rev"], was.get("notes", "")
        detail.update(keyword=was.get("search", ""), volume=was.get("searches", ""), check_note=was.get("check", ""))
    elif kind == "script":
        batch, sid = _script_ref(one["id"])
        s = B.script(brand, batch, sid)
        (text, visual), rev = _words(kind, s), s["rev"]
        detail.update(pitch=not s["text"], reason=(s["note"] or {}).get("text", ""),
                      check_note="\n".join(s["fixes"] + s["notes"]),
                      details=True, checker=_checker(brand, one["source"]) if s["text"] else "")     # an idea has no words to read
    elif kind == "post":
        text = detail.pop("text", "")
    return dict(one, client=brand.id, detail=detail, digest=_digest(one["title"], text, visual), rev=rev,
                script={"text": text, "visual": visual})


# ----------------------------------------------------------------------------- what a person pressed
_EARLIER_OP = {"approve": "approve", "changes": "send_back", "recorded": "filmed", "reopen": "reopen", "drop": "drop"}
_WHAT_NEXT = "Nothing was changed."


def _press(brand, one, op, note, rev=None):
    """One press on one item, through the function that decides that kind of work. `rev` is the version it was read from,
    or a video's fingerprint: whatever is newer than that is refused there, while it is locked."""
    kind, _, ref = one["id"].partition(":")
    if kind == "earlier" and op in _EARLIER_OP:
        return E.decide(brand, ref, rev or E.item(brand, ref)["rev"], _EARLIER_OP[op], note=note)
    if kind == "script":
        batch, sid = _script_ref(one["id"])
        s = B.script(brand, batch, sid)
        if op == "changes":
            return B.send_back(brand, batch, sid, rev or s["rev"], [], note)
        pitch = s["where"] in ("pitched", "approved")
        do = {"approve": "approve" if s["where"] == "pitched" else "words_yes", "recorded": "filmed",
              "reopen": "undo" if pitch else "undo_yes", "drop": "cut"}.get(op)
        if do:
            return B.decide(brand, batch, sid, rev or s["rev"], do)
    if kind == "video" and op in ("ok", "changes"):
        why = V.decide(brand, one["detail"]["file"], rev or one["detail"]["sha256"], FIN.OK if op == "ok" else FIN.BACK, note)
        if why:
            raise Refusal(why, 409)
        return None
    raise Refusal("That is not something you can do with this one here. " + _WHAT_NEXT, 409)


def act(brand, op, ids, note="", made=None, seen=None, listed=None):
    """One press, on one item or many. If one of many cannot be done, the ones before it are saved and logged, and
    the answer says so. `seen` is {id: fingerprint} of what was on screen, `listed` the same for scripts whose titles were:
    either way, one that is different now gets no yes."""
    if op not in OPS or not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids) \
            or not isinstance(note, str) or not isinstance(seen or {}, dict) or not isinstance(listed or {}, dict):
        raise Refusal("That did not arrive in the shape the page sends. " + _WHAT_NEXT)
    if op == "made" and made not in MOVABLE:
        raise Refusal("Only a scripted video can change how it is made. " + _WHAT_NEXT)
    here = {i["id"]: i for i in items(brand)[0]}
    if any(i not in here for i in ids):
        raise Refusal("One of those is not on the board any more. Refresh the page. " + _WHAT_NEXT, 409)
    todo = [here[i] for i in dict.fromkeys(ids)]
    if op == "made" and any(i["made"] not in MOVABLE for i in todo):
        raise Refusal("Only a scripted video can change how it is made. " + _WHAT_NEXT)
    shown, digests, revs = dict(listed or {}, **(seen or {})), {}, {}
    if op == "approve":
        for i in todo:
            now = read(brand, i)
            digests[i["id"]], revs[i["id"]] = now["digest"], now["rev"]
        other = next((i for i in todo if shown and shown.get(i["id"]) != digests[i["id"]]), None)
        if other:
            raise Refusal("The words of \"%s\" changed after the page showed them to you, so nothing was approved. Read them again."
                          % other["title"], 409)
    elif op in ("ok", "changes"):
        revs = {i["id"]: str(shown.get(i["id"]) or i["detail"]["sha256"]) for i in todo if i["id"].startswith("video:")}
    done, stopped = [], None
    for one in todo:
        try:
            if op not in ("made", "note"):
                _press(brand, one, op, note.strip(), revs.get(one["id"]))
        except (Refusal, StudioError) as e:
            stopped = (one, getattr(e, "message", str(e)))
            break
        done.append(one)
    if stopped and not done:
        raise Refusal(stopped[1], 409)
    extra = {"digests": digests} if digests else {}
    if made and op == "made":
        extra["made"] = made
    if seen and all(i["id"] in seen for i in done):
        extra["reviewed"] = True                            # their words were on screen when it was pressed
    if op not in ("made", "note"):                          # a script made here: only where an undo could touch newer words
        extra["stands"] = {i["id"]: revs[i["id"]] if i["id"].startswith("video:") else _stands(brand, i["id"]) for i in done
                           if not i["id"].startswith("script:") or op in ("approve", "reopen")}
    ev = _log(brand, op, [i["id"] for i in done], [i["title"] for i in done], note.strip(), **extra)
    if stopped:
        raise Refusal("%d of %d were saved. It stopped at \"%s\": %s" % (len(done), len(todo), stopped[0]["title"], stopped[1].replace(_WHAT_NEXT, "").strip()), 409)
    return ev


def _stands(brand, item_id):
    """What a press on a script left it as. Undo compares it, so it never takes back, or says yes to, something newer."""
    kind, _, ref = item_id.partition(":")
    if kind == "earlier":
        left = E._standing([d for d in E._record(brand, E.DECISIONS, E._decision_problem, unique=False) if d["item"] == ref])
    else:
        s = B.script(brand, *_script_ref(item_id))
        left = [s["where"], s["text"] or ([s["title"], s["pitch"]] if s["where"] == "pitched" else "")]
    return hashlib.sha256(json.dumps(left, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _yes_again(brand, one, rev):
    """An approved script the person changed with their own hands stays approved, unless its checks say no. `rev` is the
    version their change made: a yes never goes to words somebody else wrote since."""
    try:
        _press(brand, one, "approve", "", rev)
        return True
    except (Refusal, StudioError):
        return False


def edit(brand, item_id, text, visual=None, seen=None):
    """Words a person typed over the version whose fingerprint is `seen`. Over any other version they are refused, so what
    somebody else saved meanwhile is never lost."""
    if not isinstance(text, str) or not isinstance(visual, (str, type(None))):
        raise Refusal("That change did not arrive in the shape the page sends. " + _WHAT_NEXT)
    if seen is None:                                        # a page opened before this was asked for, and never loaded again
        raise Refusal("This page is from before the last update. Copy your words, reload the page, and put them in again. " + _WHAT_NEXT, 409)
    one = _find(brand, item_id)
    here = read(brand, one)
    was, kind, _, ref = here["script"], *item_id.partition(":")
    if seen != here["digest"]:
        raise Refusal("This script was changed after the page showed it to you, so nothing was saved over it.", 409)
    if kind == "earlier":
        after = E.decide(brand, ref, here["rev"], "edit", words=text, opening=visual)
    elif kind == "script":
        batch, sid = _script_ref(item_id)
        s = B.script(brand, batch, sid)
        said, now = _said(s), [" ".join(p.split()) for p in re.split(r"\n\s*\n", text) if p.strip()]
        if not said or len(said) != len(now):
            raise Refusal("This script has %d parts and what you typed has %d, so nothing was saved. Keep one paragraph for "
                          "each part, or change it part by part in \"Every part of this script\"." % (len(said), len(now)))
        changes = {part: {"say": new} for (part, old), new in zip(said, now) if new != old}
        if visual is not None and visual != was["visual"]:
            changes.setdefault("opening", {})["show"] = visual
        if not changes:
            raise Refusal(_WHAT_NEXT)
        after = B.edit(brand, batch, sid, here["rev"], changes)
    else:
        raise Refusal("The words of this one are not changed here. " + _WHAT_NEXT, 409)
    kept = one["stage"] == "approved" and _yes_again(brand, one, after["rev"])
    extra = {} if visual is None or visual == was["visual"] else {"visual": visual, "visual_before": was["visual"]}
    ev = _log(brand, "edit", [item_id], [one["title"]], before=was["text"], text=text, kept=kept,
              stands={item_id: _stands(brand, item_id)}, **extra)
    return dict(ev, digest=_digest(one["title"], *_words(kind, after)))        # what the page's next change is typed over


def _newer(brand, item_id, ev, now):
    """Whether a script is no longer as this press left it. `now` is the script as it stands. A line from before `stands`
    was kept has only the words of an edit to go by."""
    was = (ev.get("stands") or {}).get(item_id)
    if was:
        return was != _stands(brand, item_id)
    kind = item_id.partition(":")[0]
    return ("text" in ev and " ".join(ev["text"].split()) != " ".join(_words(kind, now)[0].split())
            or kind == "script" and ev["op"] == "reopen")


def _unpress(brand, item_id, ev):
    kind, _, ref = item_id.partition(":")
    op, newer = ev["op"], "Something newer was decided on this one. Undo that first. " + _WHAT_NEXT
    now = None if kind == "video" else E.item(brand, ref) if kind == "earlier" else B.script(brand, *_script_ref(item_id))
    if now and _newer(brand, item_id, ev, now):
        raise Refusal("Nobody can say these are still the words you said yes to, so the yes was not put back. Read it and approve it "
                      "in Script review. " + _WHAT_NEXT if op == "reopen" else newer, 409)
    if ev.get("kept"):                                       # the edit and the yes that came with it go back together
        _unpress(brand, item_id, {"op": "approve"})
        after = _unpress(brand, item_id, {"op": "edit"})
        if kind == "script":
            _yes_again(brand, {"id": item_id}, after["rev"])
        return None
    if kind == "earlier":
        if now["last"] != {**_EARLIER_OP, "edit": "edit"}[op]:
            raise Refusal(newer, 409)
        return E.decide(brand, ref, now["rev"], "undo")
    if kind == "script":
        do = {"changes": "undo_note", "recorded": "undo_filmed", "drop": "undo", "edit": "undo_edit"}.get(op)
        if op == "approve":
            do = "undo" if now["where"] == "approved" else "undo_yes"
        elif op == "reopen":
            do = "approve" if now["where"] == "pitched" else "words_yes"
        return B.decide(brand, now["batch"], now["id"], now["rev"], do)
    one = _find(brand, item_id)["detail"]                    # the video that was decided on, even when a new one has its name
    why = V.decide(brand, one["file"], (ev.get("stands") or {}).get(item_id) or one["sha256"], FIN.UNDO, "")
    if why:
        raise Refusal(why, 409)
    return None


_UNDID = {"approve": "the approval", "changes": "sending back", "recorded": "marking as filmed", "made": "the change of how it is made",
          "edit": "the edit", "note": "the take note", "ok": "the OK to post", "reopen": "taking back the approval",
          "drop": "taking it off the board", "added": "adding"}


def _undid(op, titles):
    """The line History shows for an undo, in a person's words."""
    return "Undid %s: %s" % (_UNDID.get(op, "a change"), titles[0] if len(titles) == 1 else "%d items" % len(titles))


def undo(brand, event_id):
    evs = events(brand)
    ev = next((e for e in evs if e["id"] == event_id and e["op"] != "undo"), None)
    if isinstance(event_id, str) and event_id.startswith(_BEFORE):       # from before the work was brought here
        if any(e.get("undoes") == event_id for e in evs):
            raise Refusal("That is already undone.", 409)
        old = E.take_back(brand, event_id[len(_BEFORE):])
        titles = {i["id"]: i["title"] for i in E.items(brand)}
        return _log(brand, "undo", ["earlier:" + i for i in old["items"]], [titles.get(i, i) for i in old["items"]],
                    _undid(_OP_BEFORE.get(old["what"], old["what"]), [titles.get(i, i) for i in old["items"]]), undoes=event_id)
    if not ev:
        raise Refusal("That is not something that can be undone here. " + _WHAT_NEXT, 404)
    live = _in_force(evs)
    if ev not in live:
        raise Refusal("That is already undone.", 409)
    if ev["op"] not in ("made", "note"):
        later = live[live.index(ev) + 1:]
        if any(e["op"] not in ("made", "note") and set(e["items"]) & set(ev["items"]) for e in later):
            raise Refusal("Something newer was decided on this one. Undo that first. " + _WHAT_NEXT, 409)
        done = []
        for item_id in ev["items"]:
            try:
                _unpress(brand, item_id, ev)
            except (Refusal, StudioError) as e:
                if not done:
                    raise
                # What went back is logged by name, so History never says less than what happened.
                titles = dict(zip(ev["items"], ev["titles"]))
                _log(brand, "undo", done, [titles[i] for i in done], "Only partly. " + _undid(ev["op"], [titles[i] for i in done]))
                raise Refusal("%d of %d were undone, then it stopped: %s" % (len(done), len(ev["items"]),
                                                                              getattr(e, "message", str(e))), 409)
            done.append(item_id)
    return _log(brand, "undo", ev["items"], ev["titles"], _undid(ev["op"], ev["titles"]), undoes=event_id)


# ----------------------------------------------------------------------------- history
_OP_OF = {"Approved": "approve", "Approval taken back": "reopen", "Sent back": "changes", "Filmed": "recorded",
          "Words changed": "edit", "Taken off the board": "drop", "Script idea approved": "approve",
          "Script words approved": "approve", "Script words changed by you": "edit", "Script sent back": "changes",
          "Script filmed": "recorded", "Video marked OK to post": "ok", "Video sent back": "changes"}


_BEFORE = "before:"
_OP_BEFORE = {"send_back": "changes", "filmed": "recorded", "other": "said"}


def _who(who):
    said = (who or "").lower()
    kind = ("person" if not said or said == "person" or said.startswith("you") else
            "tool" if "seen in the files" in said or "tool" in said else "chat")
    return {"kind": kind, "name": who if kind != "person" else ""}


def history(brand):
    """Every press here, plus what the brand's own records say happened. The same press is never listed twice."""
    evs = events(brand)
    undone = {e["undoes"]: e["ts"] for e in evs if e.get("undoes")}
    out = [dict(e, client=brand.id, client_name=brand.name, by={"kind": "person", "name": ""}, can_undo=e["op"] not in ("undo", "day"),
                **({"undone_at": undone[e["id"]]} if e["id"] in undone else {})) for e in evs]
    pressed = defaultdict(list)
    for e in evs:
        for title in e.get("titles", []) if e["op"] != "day" else ():       # no other record says that one, so it hides none
            pressed[" ".join(title.split())[:80]].append(O._when(e["ts"]))
    for _what, source in HI.SOURCES:
        try:
            found = source(brand)
        except Exception:                                   # one damaged record hides no other
            continue
        for n, x in enumerate(found):
            when = HI._moment(x["at"])
            if not when:
                continue
            was = x.get("before")
            if was:
                key, op = _BEFORE + was["id"], _OP_BEFORE.get(was["what"], was["what"])
                if was["undoes"]:
                    undone[_BEFORE + was["undoes"]] = x["at"]
                out.append({"id": key, "ts": when.astimezone(timezone.utc).isoformat(timespec="seconds"), "client": brand.id,
                            "client_name": brand.name, "op": op, "what": x["what"], "items": was["items"], "titles": was["titles"],
                            "note": x["note"], "can_undo": op in ("approve", "changes", "recorded", "reopen", "drop", "note"),   # the rest put nothing back
                            "by": {"kind": was["by"], "name": x["who"]} if was["by"] else _who(x["who"])})
                continue
            # A press saves its line within moments of the record it changed; a long batch takes a little longer.
            if any(timedelta(0) <= t - when + timedelta(seconds=1) < timedelta(seconds=60) for t in pressed.get(x["title"], [])):
                continue
            op = x.get("op") or _OP_OF.get(x["what"], "said")
            out.append({"id": "%s:%s:%d" % (source.__name__, x["at"], n), "ts": when.astimezone(timezone.utc).isoformat(timespec="seconds"),
                        "client": brand.id, "client_name": brand.name, "op": op, "what": x["what"], "items": [x["title"]],
                        "titles": [x["title"]], "note": x["note"], "can_undo": False,
                        "by": {"kind": "tool", "name": ""} if source is HI._sent else _who(x["who"]),
                        **({"undone_at": x["undone_at"]} if x.get("undone_at") else {})})
    for e in out:
        if e["id"] in undone:
            e["undone_at"] = undone[e["id"]]
    out.reverse()                                           # of two in one second, the later one is on top as well
    out.sort(key=lambda e: e["ts"], reverse=True)
    return out


# ----------------------------------------------------------------------------- the picture of one brand
def _batches(found):
    groups = defaultdict(list)
    for i in found:
        groups[(i["made"], i["batch"])].append(i)
    order, out = list(MADE), []
    for (made, name), its in groups.items():
        c = Counter(i["stage"] for i in its)
        out.append({"made": made, "batch": name, "n": len(its), "stages": {s: c[s] for s in STAGES if c[s]},
                    "stale": sum("stale" in i["flags"] for i in its), "updated": max((i["updated"] or "" for i in its), default=""),
                    "items": [dict({k: i[k] for k in ("id", "title", "stage", "updated", "source", "flags")},
                                   **({"sha256": i["detail"]["sha256"]} if i["id"].startswith("video:") else {})) for i in its]})
    return sorted(out, key=lambda b: (order.index(b["made"]), b["batch"]))


def _age(ts, now):
    when = O._when(ts)
    return (now - when).days if when else None


def _booked(runway, ready, unchecked, brand):
    """What is not booked, in one plain line, with the one sentence that does something about it: [] or [{"text", "say"}]."""
    empty = defaultdict(list)
    for r in runway:
        nxt = O._when(r["next"])
        if r["days"] <= 2:
            empty["What is booked for %%s runs out in %s." % O._n(r["days"], "day") if r["days"] else
                  "Nothing is booked for %%s until %s %d." % (nxt.strftime("%b"), nxt.day) if nxt else
                  "Nothing is booked for %s yet."].append(NAMES.get(r["platform"], r["platform"]))
    said = [line % (", ".join(names[:-1]) + " or " + names[-1] if len(names) > 1 else names[0]) for line, names in empty.items()]
    if unchecked and any(r["next"] for r in runway):
        said.append(unchecked)
    say = "post" if empty and ready else "stuck" if unchecked in said else ""
    return [{"text": " ".join(said), "say": say and PA.ask(say, brand)}] if said else []


def _tasks(bs, now):
    """Who has the next move. THE ONE COUNT of what waits on the person: Home's headline, Pipeline, the path and Board
    details all take it from `you`, and each item in it is marked with its verb (`waits`)."""
    you, others = [], []

    def one_or_many(n, what):                               # "1 approved script", not "1 approved scripts"
        return re.sub(r"\b(script|idea|post|video|item|clip)s\b", r"\1", what) if n == 1 else what

    def mine(verb, some, what, b, minutes, **more):
        for i in some:
            i["waits"] = verb
        if some:
            oldest = min((i["updated"] for i in some if i["updated"]), default=None)
            you.append(dict({"verb": verb, "step": PA.step_of(verb), "n": len(some), "what": "%s · %s" % (one_or_many(len(some), what), b["batch"]), "made": b["made"],
                             "batch": b["batch"], "minutes": len(some) * minutes, "age_days": _age(oldest, now)}, **more))

    def theirs(owner, verb, n, what, b):
        if n:
            others.append({"owner": owner, "verb": verb, "n": n, "what": "%s · %s" % (one_or_many(n, what), b["batch"])})

    for b in bs:
        by = lambda stage, flag=None: [i for i in b["items"] if i["stage"] == stage and
                                       (flag in i["flags"] if flag else not set(_WITH_AI) & set(i["flags"]))]
        post = b["made"] == "post"
        for stage, what in (("idea", "ideas"), ("draft", "posts" if post else "scripts"), ("finished", "videos")):
            theirs("helper", "Fix", len(by(stage, "needs changes")), what + " sent back", b)
        theirs("helper", "Write", sum(i["id"].startswith("script:") and not i["flags"] for i in by("idea")), "approved ideas", b)
        theirs("helper", "Write", len(by("draft", "being written")), "being written or checked", b)
        mine("Approve", by("idea", "your yes"), "script ideas", b, 1)
        look = by("draft", "look over")                      # a brought-in post is decided on the brand's own board
        mine("Look over", [i for i in look if not i["id"].startswith("earlier:")], "posts", b, 1, review=True)
        mine("Look over", [i for i in look if i["id"].startswith("earlier:")], "posts", b, 1, review="board-details")
        if not post:
            mine("Approve", by("draft"), "scripts", b, MIN_PER_SCRIPT)
        ready = by("approved")
        if b["made"] in FILMED:
            mine("Film", ready, "approved scripts", b, MIN_PER_FILM, **{"age_days": None})
        elif b["made"] not in ("post", "clip"):
            theirs("helper", "Render", len(ready), "approved AI videos", b)
        cut = len(by("recorded"))
        theirs(*(("Editor", "Cut", cut, "filmed videos", b) if b["made"] in FILMED else ("helper", "Finish", cut, "posts", b) if post
                 else ("helper", "Render", cut, "cut clips" if b["made"] == "clip" else "AI videos", b)))
        mine("Check", by("finished", "to check"), "finished videos", b, 1)
        theirs("helper", "", sum("to check" not in i["flags"] for i in by("finished")) + (len(ready) if b["made"] in ("post", "clip") else 0),
               "approved by you, ready to post", b)
        if b["stale"]:
            others.append({"owner": "Parked", "verb": "Decide on", "n": b["stale"],
                           "what": "stale %s · %s (untouched for %s days)" % ("item" if b["stale"] == 1 else "items", b["batch"], _age(b["updated"], now))})
    you.sort(key=lambda t: (t["verb"] != "Film", t["verb"] != "Check", -(t["age_days"] or 0)))       # the page's own order
    return {"you": you, "others": others, "alerts": []}


def _runway(brand, rows, today):
    """Per platform: how many days in a row from today (or from tomorrow, when today's are out) have something booked."""
    days = {t["platform"]: set() for t in brand.targets()}
    for r in rows:
        if r["state"] in ("booked", "by-hand", "due") and r["day"] >= today.isoformat():
            days.setdefault(r["platform"], set()).add(r["day"])
    out, order = [], {n: i for i, n in enumerate(NETWORKS)}
    for name, ds in sorted(days.items(), key=lambda kv: (order.get(kv[0], 99), kv[0])):
        start = today if today.isoformat() in ds else today + timedelta(days=1)
        run = 0
        while (start + timedelta(days=run)).isoformat() in ds:
            run += 1
        out.append({"platform": name, "days": run, "next": min(ds) if ds else None, "until": max(ds) if ds else None})
    return out


def _results(brand, rows, now, tz):
    """What went out and how it did. What went out is counted from every record there is (calendar_view.entries lists each
    post once): saving the results of some posts never takes away the others."""
    today = now.astimezone(tz).date()
    since = (now - timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    posts, unreadable, _ids = R.latest_saved(brand)
    out = [r["day"] for r in rows if r["state"] == "out"] + [day for r in rows for day in r.get("more_out", ())]
    undated = sum(not O._when(r.get("published_at")) and r.get("source") != "typed" for r in posts)
    recent = [(max(R._number(r, "views"), 0) or R._number(r, "reach"), r) for r in posts
              if (r.get("published_at") or "") >= since]
    median = statistics.median([v for v, _r in recent]) if recent else 0
    top = sorted(recent, key=lambda x: x[0], reverse=True)[:3]
    return {"posted_total": len(out) + undated, "posted_this_month": sum(d[:7] == today.isoformat()[:7] for d in out),
            "posted_30d": sum(d > (today - timedelta(days=30)).isoformat() for d in out),
            "median_views": median, "window_days": WINDOW_DAYS, "window_posts": len(recent),
            "winners": [{"title": (r.get("text") or "").strip().split("\n")[0][:90], "network": r.get("platform"), "views": int(v),
                         "multiple": round(v / median), "published_at": r.get("published_at"), "url": r.get("url") or ""}
                        for v, r in top if median and v >= 3 * median]}, unreadable


def _week(past, rows, now, today):
    since = (now - timedelta(days=7)).isoformat()
    word = {"approve": "approved", "recorded": "filmed", "ok": "ok to post", "changes": "sent back"}
    out = Counter()
    for e in past:
        if e["ts"] >= since and not e.get("undone_at"):
            if e["op"] in word:
                out[word[e["op"]]] += len(e["items"])
            elif e.get("what", "").startswith("Sent to the scheduling service"):
                out["scheduled"] += 1
            elif e["op"] == "detected" and re.match(r"\d+ scheduled\b", e["note"]):       # seen by the system before this one
                out["scheduled"] += len(e["items"])
    # One piece on five networks is one piece that went out.
    out["posted"] = len({PAST.words_key(r["title"] or r["text"])[:40] for r in rows if r["state"] == "out"
                         and (today - timedelta(days=7)).isoformat() < r["day"] <= today.isoformat()})
    return dict(out)


def _mission(brand):
    """The headline and purpose at the top of Strategy/MISSION.md, when the brand has one."""
    try:
        with open(brand.path("Strategy", "MISSION.md"), encoding="utf-8") as f:
            top = re.match(r"^---\r?\n(.*?)\n---", f.read(), re.S)
    except (OSError, UnicodeError):
        return None
    pairs = (line.partition(":") for line in (top.group(1).splitlines() if top else ()))
    return {k.strip(): v.strip().strip('"') for k, _, v in pairs if v.strip()}


def _sources(brand, evs, saved, bad):
    state = lambda name: os.path.join(brand.state_dir, name)
    rows = [("Brand details", brand.path(brands.MASTER), ""), ("Scripts", brand.path("Studio", "scripts"), ""),
            ("Work brought in from before", state(E.WORK), ""), ("What you pressed here", _log_path(brand), O._n(len(evs), "entry", "entries")),
            ("Posts from before", state("past-posts.jsonl"), ""), ("Channel check", state("channel-check.json"), saved),
            ("Saved results", R.metrics_dir(brand), "")]
    return [{"name": name, "path": _rel(path), "ok": True, "updated": _mtime(path), "note": note}
            for name, path, note in rows if os.path.exists(path)] + \
           [{"name": "Could not read", "path": "", "ok": False, "updated": None, "note": why} for why in bad]


def _initials(name):
    return "".join(w[0] for w in re.findall(r"\w+", name)[:2]).upper() or "?"


def _next(brand, top, tasks, path):
    """The one next step. An account that is not linked only comes first once a yes was given to a post for it: until
    then nothing is held up by it, and the first task is next."""
    if top["code"] == "check-videos" and not any(t["verb"] == "Check" for t in tasks):
        return PA.first_task(tasks, path, brand.name)
    if top["code"] != "link-accounts":
        return PA.next_step(top["code"], top["next_step"], brand.name)
    provider = A.provider_name(brand)
    claims = SEND.other_brand_claims(brand, provider)
    for p in sorted((p for _batch, p in O._batches(brand)[0] if p.status == "approved"), key=lambda p: (p.platform, p.identity)):
        said = O._account_problems(brand, p.identity, p.platform, *SEND.resolve_target(brand, p, provider, live=None, claims=claims))
        if said:                                            # the overview's own words, about the account this post waits for
            return PA.next_step(top["code"], said[0], brand.name)
    return PA.first_task(tasks, path, brand.name)


def _one_number(top, you):
    """The overview names finished videos as the next step and knows of delivered clips only. Home's tasks have the films and
    long videos too, so the sentence gets their number."""
    n = sum(t["n"] for t in you if t["verb"] == "Check")
    if top["code"] == "check-videos" and n:
        said = re.sub(r"^\d+ finished videos? (is|are)", O._n(n, "finished video is", "finished videos are"), top["next_step"])
        top["next_step"] = said.replace("send it back", "send them back") if n > 1 else said


def _sheet(brand, today, bad):
    """The filming sheet for the next filming day, today's included: {"day", "ids"}, or None."""
    found = []
    for name in SH._names(brand):
        try:
            data = SH._load(brand, name)
            found.append((datetime.strptime(str(data.get("date")), "%Y-%m-%d").date().isoformat(), name,
                          ["script:%s|%s" % (r["batch"], r["id"]) for r in data["scripts"]]))
        except (OSError, ValueError, StudioError):
            bad.append("The filming sheet \"%s\" could not be read." % name)
    day, _name, ids = min((f for f in found if f[0] >= today.isoformat()), default=(None, "", []))
    return {"day": day, "ids": ids} if day else None


def _row(brand, r):
    """One line of the calendar, as the pages get it."""
    when = datetime.strptime("%s %s" % (r["day"], r["when"] or "00:00"), "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(brand.timezone))
    return {"client": brand.id, "day": r["day"], "time": when.isoformat(), "at": r["when"], "platform": r["platform"], "title": r["title"],
            "brand": r["page"] if r["page"] != brand.name else ""}


def _failed(brand, rows, today):
    """The posts that did not go out, or that nobody saw go out, in the last FAILED_DAYS days."""
    since = (today - timedelta(days=FAILED_DAYS)).isoformat()
    return [dict(_row(brand, r), status="WAITING" if r["note"] == CV.WAITING else "ERROR" if r["state"] == "failed" else "UNSURE",
                 note=r["note"], over=r["over"]) for r in rows if r["state"] in ("failed", "unsure") and r["day"] >= since]


def _build(brand_id, now=None):
    now = now or _now()
    brand = brands.load(brand_id)
    tz = ZoneInfo(brand.timezone)
    today = now.astimezone(tz).date()
    found, bad, data = items(brand, now)
    rows, bad_rows, saved = CV.entries(brand, now)
    bad = bad + bad_rows
    bs, past = _batches(found), history(brand)
    runway = _runway(brand, rows, today)
    tasks, unchecked = _tasks(bs, now), ""
    last = CH.last_result(brand) if A.provider_name(brand) != "none" else None
    if A.provider_name(brand) != "none" and (not last or now - O._when(last["checked_at"]) > timedelta(hours=30)):
        when = O._when(last["checked_at"]).astimezone(tz) if last else None
        unchecked = "What is booked has not been checked since %s %d." % (when.strftime("%b"), when.day) if when else "What is booked was never checked."
    if found or rows:                                        # with no work yet there is nothing to run out of
        tasks["alerts"] = _booked(runway, any(i["made"] == "post" and i["stage"] == "finished" for i in found), unchecked, brand.name)
    path = PA.rows(PA.with_tasks(data["top"]["steps"], tasks["you"]))
    _one_number(data["top"], tasks["you"])
    upnext = _next(brand, data["top"], tasks["you"], path)
    sheet = _sheet(brand, today, bad)
    if bad:                                                 # any other problem is what comes next, which Home says first
        tasks["alerts"].insert(0, {"text": "Some of %s's files could not be read, so this is not the whole picture" % brand.name,
                                   "say": PA.ask("unreadable", brand.name), "wrong": True})
    counts = Counter(i["stage"] for i in found)
    results, unreadable = _results(brand, rows, now, tz)
    if unreadable:
        bad.append("%s of the saved results could not be read." % O._n(unreadable, "line"))
    return {"key": brand.id, "name": brand.name, "kind": "Client", "ini": _initials(brand.name), "connected": True,
            "path": path, "next": upnext, "sheet": sheet,
            "from_topics": None if any(k["could_not_read"] for k in data["kinds"]) else PV.made_from(data),
            "mission": _mission(brand), "counts": {s: counts[s] for s in STAGES}, "items_total": len(found), "batches": bs,
            "tasks": tasks, "failed": [f for f in _failed(brand, rows, today) if not f["over"]], "runway": runway, "week": _week(past, rows, now, today),
            "since": past[-1]["ts"] if past else None, "results": results, "sources": _sources(brand, events(brand), saved, bad)}


def board_details(brand, in_review=()):
    """The board (studio/review/board.py) as its page shows it: what Home counts, and nothing else, waits on the person."""
    now = _now()
    try:
        found, bad, data = items(brand, now, in_review)
        bs = _batches(found)
    except StudioError as e:                                # Home cannot count either; the rest of the board still shows
        found, bad, data, bs = [], [str(e).strip()], B.board(brand, in_review, now), None
    top = data["top"]
    said = {why for k in data["kinds"] for why in k["could_not_read"]}
    top["attention"] += [why for why in bad if why not in said]
    if bs is None:
        top["waiting"] = None
        return data
    you = _tasks(bs, now)["you"]
    _one_number(top, you)
    waits = {i["id"]: i["waits"] for b in bs for i in b["items"] if i.get("waits")}
    stages = {s["key"]: [] for s in data["stages"]}
    for s in data["stages"]:
        for i in s["items"]:
            i["waits"], i["stage"] = waits.get(_card_id(i), ""), s["key"]
            if i["waits"]:
                i["stage"] = "yours"
            elif i["stage"] == "yours":                     # Home parks a post from before that nobody touched for so long
                i.update(stage="making", state="parked: untouched for more than %d days" % STALE_DAYS)
            stages[i["stage"]].append(i)
    for i in found:                                         # the board has a recording; its finished videos are Home's
        if i["id"].startswith("video:") and i["id"] in waits:
            stages["yours"].append({"kind": {"clip": "clips", "stills": "film"}.get(i["made"], "youtube"), "label": "finished video",
                                    "title": i["title"], "stage": "yours", "state": "finished: watch it, then say OK or send it back",
                                    "detail": i["batch"], "waits": waits[i["id"]], "link": "/board#final", "go": "Watch it and decide"})
    for s in data["stages"]:
        s["items"] = stages[s["key"]]
    for k in data["kinds"]:                                 # the finished videos were added above, so count what is shown
        k["count"] = sum(i["kind"] == k["kind"] for s in data["stages"] for i in s["items"])
    top["waiting"] = sum(t["n"] for t in you)
    names = {s["stage"]: s["name"] for s in top["flow"]}
    top["steps"] = PA.with_tasks(top["steps"], you)
    top["flow"] = [dict(s, name=names[s["stage"]]) for s in F.roll_up(top["steps"], True, True) if s["stage"] in names]
    return data


def _card(brand_id):
    """One brand's picture, or one card that says why it could not be read. It never takes the others down."""
    try:
        return _build(brand_id)
    except (brands.BrandError, StudioError) as e:
        why = " ".join(str(e).split())
    except Exception:
        why = "Its files could not be opened or are not in the shape the Factory writes. Your AI can find out why."
    return {"key": brand_id, "name": brand_id, "kind": "Client", "ini": _initials(brand_id), "connected": False, "error": why}


# ----------------------------------------------------------------------------- kept for a few seconds
MAX_AGE = 30                                                # files changed by a tool show within this many seconds
_KEPT, _KEEP, _KEEP_PICTURES = {}, threading.Lock(), threading.Lock()


def _signature(brand_id, places=(brands.MASTER, "_state", os.path.join("Studio", "scripts"), os.path.join("Output", "batches"))):
    """Changes when a decision was saved, here or by a tool."""
    home = os.path.join(brands.CLIENT_DIR, brand_id)
    out = []
    for name in places:
        path = os.path.join(home, name)
        for folder, _dirs, files in os.walk(path) if os.path.isdir(path) else [(home, [], [name])]:
            for f in files:
                try:
                    out.append(os.stat(os.path.join(folder, f)).st_mtime_ns)
                except OSError:
                    out.append(0)
    return "%d-%d-%d" % (len(out), max(out, default=0), sum(out) % 10 ** 12)


def card(brand_id, fresh=False):
    with _KEEP:
        sig = (brands.CLIENT_DIR, _signature(brand_id))
        kept = _KEPT.get(brand_id)
        if fresh or not kept or kept[0] != sig or time.time() - kept[1] > MAX_AGE:
            kept = _KEPT[brand_id] = (sig, time.time(), _card(brand_id))
        return kept[2]


PICTURE_AGE = 300                                           # a booked post whose time passes moves within this many seconds
_PICTURES = {}


def picture(kind, brand, build):
    """What Explore draws, as the text that is sent. Made again only when something was saved for the brand, or after PICTURE_AGE."""
    sig, key = _signature(brand.id) + _signature(brand.id, (os.path.join(*MV.FILE),)), (brands.CLIENT_DIR, brand.id, kind)
    with _KEEP_PICTURES:
        kept = _PICTURES.get(key)
        if not kept or kept[0] != sig or time.time() - kept[1] > PICTURE_AGE:
            kept = _PICTURES[key] = (sig, time.time(), json.dumps(build(brand, _now()), ensure_ascii=False, separators=(",", ":")))
        return kept[2]


def _look():
    try:
        with open(os.path.join(bootstrap.ROOT, LOOK), encoding="utf-8") as f:
            said = json.load(f)
        return said if isinstance(said, dict) else {}
    except (OSError, ValueError):
        return {}


def _named():
    said = _look().get("brands")
    return said if isinstance(said, dict) else {}


UNREAD_DAYS = 30
_NOT_A_SCRIPT = re.compile(r"(?:^|(?<=[-_. ]))(readme|brief|plan|notes|check|facts|index|research|package|validation|manifest)(?=$|[-_. ])", re.I)


def unread(brand_id):
    """Folders in Studio/scripts with script-like files, new this month, that belong to no batch: saved, but on no board."""
    home = os.path.join(brands.CLIENT_DIR, brand_id, *SP.SCRIPTS_DIR)
    since, found = time.time() - UNREAD_DAYS * 86400, defaultdict(list)
    for folder, dirs, files in os.walk(home):
        if SP.MANIFEST_NAME in files:                                # a batch: the board reads it
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if not d.startswith((".", "_"))]
        for name in files:
            stem, ext = os.path.splitext(name)
            if ext.lower() not in (".md", ".txt", ".docx", ".csv", ".json") or name.startswith(".") or _NOT_A_SCRIPT.search(stem):
                continue
            try:
                when = os.stat(os.path.join(folder, name)).st_mtime
            except OSError:
                continue
            if when >= since:
                found[folder].append((when, name))
    return [{"client": brand_id, "folder": _rel(f), "files": len(x), "example": min(n for _w, n in x), "updated": _iso(max(x)[0])}
            for f, x in sorted(found.items())]


def open_setup():
    """The onboarding session a person can open inside Mission Control right now, or None."""
    try:
        session = onboarding.load_session()
    except onboarding.SessionError:
        return None
    return session if session and onboarding.in_app(session) and not session.get("stop") \
        and onboarding.server_answers(session, timeout=1) else None


def snapshot(ids, fresh=""):
    """`fresh` is "1" to read every brand's files again, or the one brand to read again. The others are read again when something
    was saved for them, or what is kept is older than MAX_AGE."""
    helper, named = _look().get("helper"), _named()
    ids = [i for i in named if i in ids] + [i for i in ids if i not in named]
    return {"generated": _now().isoformat(timespec="seconds"), "stages": STAGES, "made": MADE,
            "helper": helper if isinstance(helper, str) and helper.strip() else "Your AI",
            "clients": [dict(c, kind=str(named.get(c["key"]) or c["kind"])) for c in (card(i, fresh in ("1", i)) for i in ids)], "unread": [u for i in ids for u in unread(i)],
            "path": PA.names(), "asks": PA.ASKS}


# ----------------------------------------------------------------------------- the plan
def plans(ids, now=None):
    out = []
    for brand_id in ids:
        c = card(brand_id)
        if not c["connected"]:                              # its own card says why
            continue
        try:
            brand = brands.load(brand_id)
            said = PV.build(brand, c["from_topics"], (now or _now()).astimezone(ZoneInfo(brand.timezone)).date())
        except (brands.BrandError, StudioError, OSError):
            said = {"runs": [], "later": [], "turned_down": [], "could_not_read": ["The plans could not be read."]}
        out.append(dict({"client": brand_id, "name": c["name"]}, **said))
    return {"clients": out}


# ----------------------------------------------------------------------------- the calendar
def month_days(month):
    """(the Sunday its first week starts on, how many days its whole weeks have) for "YYYY-MM"."""
    try:
        first = datetime.strptime(month, "%Y-%m").date()
        start = first - timedelta(days=first.isoweekday() % 7)
        past = (first + timedelta(days=31)).replace(day=1)
    except (ValueError, OverflowError):
        raise Refusal("That is not a month the calendar can open.")
    return start, -(-(past - start).days // 7) * 7


def _unbooked(brand, now):
    """Approved posts that are booked nowhere yet, as lines of the calendar. "day" is "" when no time is planned, or it has passed.
    One that was changed since the yes is left out: it waits on the review page, not for a day."""
    names, out = CV.page_names(brand), []
    here = now.astimezone(ZoneInfo(brand.timezone)).strftime("%Y-%m-%d %H:%M")
    for path, p in CHANGE.unbooked(brand):
        if P.approval_state(p) != "current":
            continue
        when = "" if P.future_time_problem(p, 0, now) else SEND.local_time(p, brand)
        title = (p.youtube or {}).get("title") or next((line for line in p.text.splitlines() if line.strip()), "")
        r = {"day": when[:10] or here[:10], "when": when[11:16], "platform": p.platform, "title": " ".join(title.split())[:100],
             "page": names.get(p.identity, p.identity)}
        out.append(dict(_row(brand, r), day=when[:10], status="planned", says=CV.PLANNED, caption=p.text, piece=p.topic_id,
                        batch=os.path.basename(path), id=p.id, rev=p.rev))
    return out


def give_day(brand, batch, post_id, day, at="", rev=None):
    """Plan one approved post for a day, and a time when the person chose one. On this computer only: nothing is booked or sent."""
    if not all(isinstance(x, str) for x in (batch, post_id, day, at)) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) \
            or not re.fullmatch(r"(\d{2}:\d{2})?", at):
        raise Refusal("That did not arrive in the shape the page sends. " + _WHAT_NEXT)
    found = CHANGE.unbooked(brand, post_id=post_id, batch=batch)
    if len(found) != 1 or found[0][1].rev != rev:           # another tab, a run or the chat was there first
        raise Refusal("That post changed after this page showed it, so nothing was moved. Look at the calendar again. " + _WHAT_NEXT, 409)
    path, post = found[0]
    row = CHANGE.move_saved(brand, path, post, " ".join((day, at)).strip(), confirm=True)
    if row["outcome"] != "moved":
        raise Refusal(row["say"], 409)
    return dict(_log(brand, "day", ["day:" + post.id], [" ".join(post.text.split())[:80]], "Planned for %s" % row["when"]),
                when=row["when"], check=row["warnings"])


def calendar(ids, month="", now=None):
    """One month, in whole weeks, for every brand on the page, and how much is still to come in each month. Where it is already
    tomorrow for one of the brands, "today" is the earliest of their days: a post that still goes out today is never shown as past."""
    now = now or _now()
    posts, failed, checked, bad, found, waiting, ahead = [], [], [], [], [], [], Counter()
    for brand_id in ids:
        try:
            brand = brands.load(brand_id)
            rows, unread, _saved = CV.entries(brand, now)
        except Exception:                                   # its own card says why
            bad.append(brand_id)
            continue
        try:
            waiting += _unbooked(brand, now)
        except Exception:                                   # one damaged record hides no other
            unread = unread + ["The approved posts that are not booked yet could not be read."]
        bad += ["%s: %s" % (brand.name, why) for why in unread]
        found.append((brand, rows, now.astimezone(ZoneInfo(brand.timezone)).date()))
    today = min((t for _b, _r, t in found), default=now.date())
    month = month or today.isoformat()[:7]
    first, days = month_days(month)
    start, end = first.isoformat(), (first + timedelta(days=days)).isoformat()
    for brand, rows, its_today in found:
        links = {(r.get("platform"), PAST.words_key(r.get("text"))[:60]): r for r in R.latest_saved(brand)[0]}
        last = CH.last_result(brand) if A.provider_name(brand) != "none" else None
        if last:
            checked.append(last["checked_at"])
        failed += _failed(brand, rows, its_today)
        ahead.update(r["day"][:7] for r in rows if r["state"] in ("booked", "by-hand") and r["day"] >= its_today.isoformat())
        for r in rows:
            if r["state"] not in ("failed", "unsure") and start <= r["day"] < end:
                seen = links.get((r["platform"], PAST.words_key(r["text"])[:60])) if r["state"] == "out" else None
                more = {"url": seen.get("url") or "", "views": int(R._number(seen, "views"))} if seen else {}
                posts.append(dict(_row(brand, r), status={"out": "posted", "by-hand": "by-hand"}.get(r["state"], "scheduled"),
                                  says=CV.SAYS[r["state"]], caption=r["caption"], piece=r["piece"], **more))
    ahead.update(p["day"][:7] for p in waiting if p["day"])
    posts += [p for p in waiting if start <= p["day"] < end]
    posts.sort(key=lambda p: p["time"])
    return {"month": month, "start": start, "days": days, "today": today.isoformat(), "posts": posts, "waiting": waiting,
            "ahead": [{"month": m, "posts": n} for m, n in sorted(ahead.items())], "failed": failed, "failed_checked": min(checked) if checked else None, "could_not_read": bad}


# ----------------------------------------------------------------------------- the addresses
PATHS = ("/api/snapshot", "/api/version", "/api/item", "/api/history", "/api/calendar", "/api/plan", "/api/map", "/api/pillars", "/api/going-out", "/api/tour", "/api/action", "/api/edit", "/api/undo", "/api/day")
WEB_POLICY = ("default-src 'none'; img-src 'self' data:; media-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; "
              "script-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def page():
    resp = send_file(os.path.join(WEB, "index.html"), mimetype="text/html", max_age=0)
    resp.headers["Content-Security-Policy"] = WEB_POLICY    # words from a file can never become page code
    return resp


def add_routes(app, ids):
    """Put Mission Control on a page's server. `ids()` is the brands it may show and change."""
    def shown():
        """Every brand but the ones this computer hides; a hidden brand still opens at its own address."""
        hidden = _look().get("hidden")
        return [i for i in ids() if not (isinstance(hidden, list) and i in hidden)] or ids()

    def known(brand_id):
        if not isinstance(brand_id, str) or brand_id not in ids():     # also keeps "..", and the like, out of any path
            raise Refusal("That brand is not here any more.", 404)
        try:
            return brands.load(brand_id)
        except brands.BrandError as e:                      # its own card says it too
            raise Refusal(" ".join(str(e).split()), 409)

    def asked():
        one = request.args.get("client", "all")
        if one != "all" and one not in ids():
            raise Refusal("That brand is not here any more.", 404)
        return shown() if one == "all" else [one]             # one that cannot be read is skipped below, like among all

    def number(name, default, most):
        try:
            return max(1, min(most, int(request.args.get(name, default))))
        except ValueError:
            return default

    def saved(work):
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise Refusal("That change did not arrive in the shape the page sends.")
        brand = known(data.get("client"))
        try:
            return jsonify(work(brand, data))
        except Refusal as e:
            raise Refusal(e.message, e.status)              # its own sentence; the page reads the item again itself
        except StudioError as e:
            raise Refusal(str(e), 409)

    app.json.sort_keys = False                              # the page shows things in the order they are sent

    @app.get("/mc/<name>")
    def mc_file(name):
        # Named here, not guessed: a Windows PC can call .js plain text, and the browser then refuses to run it.
        kind = {".js": "text/javascript", ".css": "text/css"}.get(os.path.splitext(name)[1].lower())
        return send_from_directory(WEB, name, max_age=0, mimetype=kind)

    @app.get("/mc-logo")
    def mc_logo():
        """This computer's own logo, when it has one. The Factory ships none."""
        path = _look().get("logo")
        path = brands.own_file(os.path.join(bootstrap.ROOT, ".factory"), os.path.basename(path)) if isinstance(path, str) else None
        if not path or not path.lower().endswith(".svg"):
            return "", 204
        resp = send_file(path, mimetype="image/svg+xml", max_age=0)
        resp.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"   # opened by itself, it runs nothing
        return resp

    @app.get("/api/snapshot")
    def mc_snapshot():
        # `own` counts hidden brands too: somebody who has one is never told they have none.
        now = open_setup()
        return jsonify(dict(snapshot(shown(), request.args.get("refresh", "")), setup_open=bool(now),
                            setup_brand=now.get("brand") if now else None, setups=onboarding.setups(),
                            own=any(i not in status.EXAMPLE_BRANDS for i in ids()), examples=list(status.EXAMPLE_BRANDS)))

    @app.get("/api/version")
    def mc_version():
        return jsonify({"sig": [_signature(i) + _signature(i, (os.path.join(*MV.FILE),)) for i in asked()]})

    @app.get("/api/item")
    def mc_item():
        brand = known(request.args.get("client"))
        return jsonify(read(brand, _find(brand, request.args.get("id", ""))))

    @app.get("/api/history")
    def mc_history():
        out = []
        for brand_id in asked():
            try:
                out += history(brands.load(brand_id))
            except (brands.BrandError, StudioError):
                continue                                    # its own card says why
        out.sort(key=lambda e: e["ts"], reverse=True)
        return jsonify(out[:number("limit", 300, 2000)])

    @app.get("/api/calendar")
    def mc_calendar():
        return jsonify(calendar(asked(), request.args.get("month", "")))

    @app.get("/api/plan")
    def mc_plan():
        return jsonify(plans(asked()))

    @app.get("/api/pillars")
    def mc_pillars():
        try:
            return jsonify(PI.view(known(request.args.get("client"))))
        except StudioError as e:
            raise Refusal(str(e), 409)

    @app.post("/api/pillars")
    def mc_save_pillars():
        def work(brand, data):
            if not isinstance(data.get("seen"), str):
                raise Refusal("That change does not say which version it was made on. Reload the page.")
            return PI.view(PI.save(brand, data.get("rows"), data["seen"], data.get("declined") or ()))
        return saved(work)

    @app.get("/api/map")
    def mc_map():
        return Response(picture("map", known(request.args.get("client")), MV.build), mimetype="application/json")

    @app.get("/api/going-out")
    def mc_going_out():
        return Response(picture("going-out", known(request.args.get("client")), GO.build), mimetype="application/json")

    @app.get("/api/tour")
    def mc_tour():
        from smf.board_all import tour
        return jsonify({"stops": tour.stops(), "plan": tour.example_plan(_now().astimezone().date())})

    @app.get("/video/<brand_id>")
    def mc_video(brand_id):
        real = V.playable(known(brand_id), request.args.get("file", ""))
        if not real:
            raise Refusal("That video is not in this brand's Output folder.", 404)
        return send_file(real, conditional=True, max_age=0)

    @app.post("/api/action")
    def mc_action():
        return saved(lambda b, d: act(b, d.get("op"), d.get("ids"), d.get("note") or "", d.get("made"), d.get("seen"), d.get("listed")))

    @app.post("/api/edit")
    def mc_edit():
        return saved(lambda b, d: edit(b, d.get("id"), d.get("text"), d.get("visual"), d.get("seen")))

    @app.post("/api/day")
    def mc_day():
        return saved(lambda b, d: give_day(b, d.get("batch"), d.get("id"), d.get("day"), d.get("at") or "", d.get("rev")))

    @app.post("/api/undo")
    def mc_undo():
        return saved(lambda b, d: undo(b, d.get("event")))
