"""overview.py - "where am I, and what is the one next step?" for one brand.

    factory.py posting --brand <id>
    factory.py posting --brand <id> --json

It reads this computer's files and nothing else: no key, no internet. It writes nothing and
creates nothing. `Ledger(brand)` would create the brand's _state folder, so the posting record is
only opened when its file is already there.

What it says, in order: each stage of the content flow (`flow.py` holds the one order) as done / not
yet / waiting on you / could not check; the posts by where they stand; what is going out in the next 7 days as far as this
computer knows (a post booked directly in the scheduling service is seen as the last channel check saved it);
anything stuck; and ONE next step, the first rule in `overview` that applies.

A record that cannot be read is never counted as empty. If the posting record or the shorts plan
is damaged, the answer is that sentence and nothing else: no counts, and never "nothing scheduled".
A step that could not be read is "could not check", never "done".
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from smf import brands
from smf.posting import accounts as A
from smf.posting import channels as CH
from smf.posting import compliance as C
from smf.posting import finished as FIN
from smf.posting import flow as F
from smf.posting import hand_posted as H
from smf.posting import promote as PR
from smf.posting import results as R
from smf.posting import send as SEND
from smf.posting import shorts as SH
from smf.posting.ledger import LEDGER_FILE, LOCK_STALE_SECONDS, Ledger, LedgerError
from smf.posting.flow import DONE, NOT_YET, UNKNOWN, YOURS
from smf.posting.state import StateError
from smf.research import store as RS
from smf.scripts import manifest as SM
from smf.scripts import paths as SP
from smf.studio import earlier as EARLIER
from smf.studio import posts as P
from smf.studio import topics as T
from smf.studio.export import NETWORK_NAMES
from smf.studio.files import StudioError
from smf.video import common as VC
from smf.video import deliver as VD

COUNTS = ("waiting_review", "drafts_to_fix", "remake", "approved_ready", "approved_time_passed", "unclear",
          "held_back", "scheduled", "exported", "posted", "turned_down")
WAITING = frozenset({"approved", "draft", "lint_pass", "regen_queued"})
WENT = ("sent", "confirmed")
# A next step with one of these codes is a problem to deal with (exit code 1); the rest are routine.
PROBLEM_CODES = frozenset({"record-damaged", "batch-unreadable", "settle-unclear", "fix-refused", "link-accounts",
                           "retime-approved", "check-results"})
# What only the person can do. It is said even when posts are booked: a full calendar never hides it.
WAITS_ON_THEM = frozenset({"approve-topics", "approve-scripts", "record", "check-videos", "sign-off"})
HELP = "the help page (HELP.md, \"Something not working?\")"
KIND_WORDS = {"factory": "scheduled through the Factory", "by-hand": "for you to post by hand",
              "short": "daily short, planned and not sent yet", "calendar": "booked in the scheduling service"}
NEXT_UP = {"factory": "The next post goes out %s.", "by-hand": "The next post for you to put up by hand is due %s.",
           "short": "The next daily short is planned for %s.", "calendar": "The next post goes out %s."}
SETUP = "Brand set up"
# The two answers set-up needs that can still be a placeholder. Any other is optional, and never makes a brand "not set up".
NEEDED = tuple("the setting %s " % s for s in ("business.what_we_do", "audience.who"))
# Steps read from the batches of posts: never "done" while a batch cannot be read.
FROM_POSTS = frozenset({"Posts checked", "Pictures attached", "Pictures finished", "Compliance checked",
                        "Reviewed and approved", "Scheduled, or saved to post by hand"})


_UNREADABLE = (OSError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error, StudioError, VC.VideoError,
               RS.ResearchError, brands.BrandError)


def _n(n, one, many=None):
    return "%d %s" % (n, one if n == 1 else (many or one + "s"))


def _when(iso):
    try:
        when = datetime.fromisoformat((iso or "").replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def booked_elsewhere(brand, ops):
    """(when the calendar was read, [(time, entry)]): what the scheduling service holds that the Factory did not send,
    known only as the last channel check saved it. Raises StateError when that cannot be read."""
    checked, tz = CH.last_result(brand) or {}, ZoneInfo(brand.timezone)
    if "calendar" not in checked:
        return "", []
    ours = {str(op.get("provider_post_id")) for op in ops if op.get("provider_post_id")}
    return checked["checked_local"], [(datetime.strptime(e["when"], "%Y-%m-%d %H:%M").replace(tzinfo=tz), e)
                                      for e in checked["calendar"]
                                      if e["on"] and not e["published"] and not e["problem"] and e["id"] not in ours]


def _say_day(day):
    return "%s %d %s" % (day.strftime("%A"), day.day, day.strftime("%b"))      # no %-d: Windows has none


def _say(when, tz):
    local = when.astimezone(tz)
    return "%s at %d:%02d" % (_say_day(local), local.hour, local.minute)


def _words(text):
    return " ".join((text or "").split())[:60]


def _account_problems(brand, identity, platform, target, reasons):
    """The preview's own reasons, with the network and the voice called by their names. Not linked yet is said once."""
    who = next((i.get("display_name") for i in brand.data["identities"] if i["id"] == identity), "") or identity
    network = NETWORK_NAMES.get(platform, platform)
    if reasons and not (target or {}).get("provider_brand_id"):
        shared = any(t["platform"] == platform and t["identity"] != identity for t in brand.targets())
        return ["Your %s account%s isn't linked yet, so posts can't go there." % (network, " for %s" % who if shared else "")]
    said = [r.replace("'%s'" % identity, who).replace(" %s account" % platform, " %s account" % network) for r in reasons]
    return [s[:1].upper() + s[1:] for s in said]


def _batches(brand):
    """([(batch file name, post)], [names of batch files that could not be read])."""
    found, unreadable = [], []
    for path in R.batch_files(brand):
        try:
            posts, _meta = P.load_batch(path, brand.id)
        except (json.JSONDecodeError, UnicodeDecodeError, OSError, TypeError, AttributeError):
            unreadable.append(os.path.basename(path))
        except ValueError:
            continue                                    # another brand's batch: not ours, and not damaged
        else:
            found.extend((os.path.basename(path), p) for p in posts)
    return found, unreadable


def _records(brand):
    """(the posting record's sends, the shorts plan's bookings). Raises LedgerError or StateError
    when either cannot be read. Creates nothing."""
    operations = {}
    if os.path.isfile(os.path.join(brand.state_dir, LEDGER_FILE)):
        operations = Ledger(brand).all()
    bookings = SH.state_file(brand).read()["bookings"]
    for post_id, b in bookings.items():
        try:
            date.fromisoformat(b["day"])
        except (TypeError, KeyError, ValueError):
            raise StateError("The record of which shorts are booked has an entry that cannot be understood (%s)."
                             % post_id)
    return operations, bookings


def _bucket(post, by_hand, now):
    s = post.status
    if s in ("draft", "lint_pass"):
        return "waiting_review"
    if s == "regen_queued":
        return "remake"
    if s == "approved":
        # A ready-to-post folder needs no time ahead. A preview refuses a time that has passed.
        return "approved_ready" if by_hand or not P.future_time_problem(post, now=now) else "approved_time_passed"
    if s == "blocked":
        return "unclear" if SEND.UNCLEAR_MARK in (post.feedback or "") else "held_back"
    return {"rejected": "turned_down"}.get(s, s)


def _topics_made(runs, posts, scripts):
    """{(run, topic id)} for the approved topics that have a post or a script. A post does not say which run its topic
    came from, and before December 2026 two runs could give one id to the same title. Then every batch stands for one
    run: the run it is named after, else the one nearest in time, else the earliest. So a question that comes back every
    month is offered again, and one written once is never called written twice."""
    homes, made = {}, set()
    for batch, p in posts:
        days = homes.setdefault(p.topic_id, {}).setdefault(("posts", os.path.splitext(batch)[0]), [])
        if p.scheduled_time_local:
            days.append(p.scheduled_time_local[:10])
    for e in scripts:
        homes.setdefault(e.get("topic_id"), {}).setdefault(("scripts", e["batch"]), [])
    has = {}
    for run, rows in runs:
        for t in rows:
            if t.get("status") == "approved" and run not in has.setdefault(t["topic_id"], []):
                has[t["topic_id"]].append(run)

    def starts(run):
        m = T.WEEK.fullmatch(run)
        try:
            return date(int(m[1]), int(m[2]), min(int(m[3]) * 7 - 6, 28)) if m else None
        except ValueError:
            return None

    for topic, open_runs in has.items():
        named = [b for b in homes.get(topic, {}) if b[1] in open_runs]
        made |= {(b[1], topic) for b in named}
        left = [r for r in open_runs if (r, topic) not in made]
        for b, days in sorted(homes.get(topic, {}).items(), key=lambda item: (min(item[1] or ["9999"]), item[0])):
            if b in named or not left:
                continue
            try:
                day = date.fromisoformat(min(days)) if days else None
            except ValueError:
                day = None
            run = min(left, key=lambda r: (abs((starts(r) - day).days) if day and starts(r) else 9999, left.index(r)))
            made.add((run, topic))
            left.remove(run)
    return made


def _videos_to_check(brand, recordings, posts):
    """How many delivered clips nobody has said yes or no to on the page of finished videos. One that is in a post that
    went out, or is booked or saved, needs no look any more. Read from the records: no video is opened."""
    rows, bad = FIN.read(brand)
    if bad:
        return 0                                        # what was decided cannot be read: Home says so
    answered = set(FIN.latest(rows))
    used = {os.path.basename(str(m).replace("\\", "/")) for _b, p in posts if p.status in ("scheduled", "posted", "exported")
            for m in p.media_paths}
    waiting = set()
    for r in recordings:
        newest = {v["from"]: v for d in VD._earlier(brand, r) for v in d["videos"] if v.get("outcome") in ("delivered", "already")}
        waiting |= {v["sha256"] for rel, v in newest.items() if v["sha256"] not in answered and v["file"] not in used
                    and os.path.isfile(brand.path(*rel.split("/")))}
    return len(waiting)


def _steps(brand, posts, unreadable, c, archive, archive_bad, now):
    """(steps, asks, has posts, has video). One row per step, in flow order, read from what each tool
    stores. `asks` is what could come next, as (code, sentence), in the same order. A step that does
    not apply gives None: a brand that only posts is never told it is missing a recording."""
    live = [p for _b, p in posts if p.status != "rejected"]
    asks = []
    held = []                                           # compliance rows, kept for the next step
    try:
        batches, scripts_bad = SP.list_batches(brand), False
        scripts = [dict(e, batch=b) for b in batches for e in SM.load(brand, b)["scripts"] if e["status"] != SM.CUT]
        for e in scripts:
            e["where"] = SM.where(e, SM.file_sha(SM.script_text(brand, e["batch"], e)))
    except _UNREADABLE:
        scripts, scripts_bad = [], True
    recordings = VC.list_recordings(brand)
    has_posts, has_video = bool(live or unreadable), bool(scripts or scripts_bad or recordings)
    video_only = has_video and not has_posts
    status = [{"changed": "draft", "sent_back": "draft"}.get(e["where"], e["where"]) for e in scripts]

    def ask(code, sentence):
        asks.append((code, sentence))

    def for_scripts(read):
        """A step about scripts: absent when the brand has none, and never guessed at when they cannot be read."""
        return lambda: (UNKNOWN, "a set of scripts could not be read") if scripts_bad else read() if scripts else (None, "")

    def for_posts(read):
        return lambda: (None, "") if video_only else read()

    def setup():
        left = brands.placeholder_notes(brand)
        needed = [n for n in left if n.startswith(NEEDED)]
        if needed:
            return NOT_YET, "%s still to fill in" % _n(len(needed), "answer")
        return DONE, "%s you can add any time: say \u201cmake my brand better\u201d" % _n(len(left), "optional answer") if left else ""

    def research():
        r = RS.freshness(brand, now.astimezone(ZoneInfo(brand.timezone)).date())
        lost = "%s could not be read" % _n(r["unreadable"], "saved run") if r["unreadable"] else ""
        if r["recent"]:
            age = "the newest is from today" if not r["days"] else "the newest is %s old" % _n(r["days"], "day")
            return DONE, age + ("; " + lost if lost else "")
        if lost:
            return UNKNOWN, lost
        if r["days"] is None and any(RS.read_run(brand, run).get("returned") for run in RS.list_runs(brand, "questions")):
            return NOT_YET, "a question list is saved, but no research yet; you can skip it"
        if r["days"] is None:
            return NOT_YET, "none saved yet; you can skip it"
        return NOT_YET, "the newest is %d days old, and older than %d is worth doing again" % (r["days"], RS.RECENT_DAYS)

    def topics():
        runs = [(run, T.load_run(brand, run)) for run in T.list_runs(brand)]       # by name, so weeks are in order
        found = T.load_bank(brand) + [t for _run, rows in runs for t in rows]
        approved = {t.get("topic_id") for t in found if t.get("status") == "approved"}
        waiting = {t.get("topic_id") for t in found if t.get("status") == "proposed"} - approved
        today = now.astimezone(ZoneInfo(brand.timezone)).date()                     # counted as the Plan page counts: the next 30 days
        soon = [t.get("status") for run, rows in runs if (T.week_of(run, today) or {}).get("soon") for t in rows]
        chosen, choose = soon.count("approved"), soon.count("proposed")
        if approved:
            if not posts and not unreadable and not has_video:
                ask("write", "Topics are approved and no posts are written yet. Shall I write them?")
            elif not unreadable and not scripts_bad:
                made = _topics_made(runs, posts, scripts)
                left = [(run, len({t["topic_id"] for t in rows if t.get("status") == "approved" and (run, t["topic_id"]) not in made}))
                        for run, rows in runs]
                run, n = next((r for r in left if r[1]), ("", 0))
                if n:
                    ask("write", "%s in '%s' %s not written yet. Shall I write %s?"
                        % (_n(n, "approved topic"), run, "is" if n == 1 else "are", "it" if n == 1 else "them"))
            if choose:
                ask("approve-topics", "%s waiting for your yes. Shall I show %s to you?"
                    % (_n(choose, "topic idea is", "topic ideas are"), "it" if choose == 1 else "them"))
                return YOURS, "%d chosen, %d to choose in the chat" % (chosen, choose)
            return DONE, "%s chosen" % _n(chosen or len(approved), "topic")
        if waiting:
            ask("approve-topics", "Topic ideas are waiting for your yes. Shall I show them to you?")
        if choose:
            return YOURS, "%s waiting for your yes" % _n(choose, "topic idea")
        return (None, "") if live or has_video else (NOT_YET, "")

    def written():
        if posts:
            return DONE, _n(len(posts), "post")
        return (UNKNOWN, "a file of posts could not be read") if unreadable else (NOT_YET, "nothing written yet")

    def scripts_written():
        pitched, todo = status.count("pitched"), status.count("approved")
        if pitched:
            ask("approve-scripts", "%s waiting for your yes. Shall I show you the ideas?"
                % _n(pitched, "script idea is", "script ideas are"))
            return YOURS, "%s waiting for your yes" % _n(pitched, "script idea")
        if todo:
            ask("write-scripts", "%s approved and not written yet. Shall I write %s?"
                % (_n(todo, "script is", "scripts are"), "it" if todo == 1 else "them"))
            return NOT_YET, "%s still to write" % _n(todo, "script")
        return DONE, "%s written" % _n(len(scripts), "script")

    def posts_checked():
        remakes = sum(1 for p in live if p.status == "regen_queued" and not (p.feedback or "").startswith("[image]"))
        if c["drafts_to_fix"] or remakes:
            return NOT_YET, "%s to fix or rewrite" % _n(c["drafts_to_fix"] + remakes, "post")
        return (DONE, "") if live else (NOT_YET, "")

    def scripts_checked():
        fix = status.count("draft")
        if fix:
            ask("write-scripts", "%s fixing or checking again before %s filmed. Shall I do that now?"
                % (_n(fix, "script needs", "scripts need"), "it is" if fix == 1 else "they are"))
            return NOT_YET, "%s to fix or check again" % _n(fix, "script")
        passed = status.count("needs_yes") + status.count("validated") + status.count("recorded")
        return (DONE, "%s passed the check" % _n(passed, "script")) if passed else (NOT_YET, "")

    def scripts_read():
        n = status.count("needs_yes")
        if n:
            ask("approve-scripts", "%s written and waiting for your yes to the exact words. Shall I open the board so you "
                "can read %s?" % (_n(n, "script is", "scripts are"), "it" if n == 1 else "them"))
            return YOURS, "%s to read and say yes to" % _n(n, "script")
        return (DONE, "") if status.count("validated") + status.count("recorded") == len(status) else (NOT_YET, "")

    def pictures():
        if not live:
            return NOT_YET, ""
        missing = sum(1 for p in live if p.platform in P.MEDIA_REQUIRED and not p.media_paths)
        if missing:
            return NOT_YET, "%s that must have a picture or video still without one" % _n(missing, "post")
        return DONE, "%d of %d posts, and no other post needs one" % (sum(1 for p in live if p.media_paths), len(live))

    def filmed():
        if scripts_bad and not recordings:
            return UNKNOWN, "a set of scripts could not be read"
        ready = status.count("validated")
        if ready:
            ask("record", "%s ready to film. Shall I bring up the words to read from?" % _n(ready, "script is", "scripts are"))
            return YOURS, "%s ready to film" % _n(ready, "script")
        if scripts and status.count("recorded") < len(scripts):
            return NOT_YET, ""
        if scripts or recordings:
            return DONE, "%s filmed" % _n(len(scripts), "script") if scripts else _n(len(recordings), "recording")
        return None, ""

    def pictures_finished():
        remakes = sum(1 for p in live if p.status == "regen_queued" and (p.feedback or "").startswith("[image]"))
        if remakes:
            return NOT_YET, "%s being redrawn" % _n(remakes, "picture")
        return (DONE, "") if live and pictures()[0] == DONE else (NOT_YET, "")

    def clips():
        if not recordings:
            return ((NOT_YET, "nothing in the Recordings folder yet") if scripts else (None, ""))
        made = [VC.output_dir(brand, r) for r in recordings]
        started = sum(1 for folder in made if os.path.isdir(folder) and os.listdir(folder))
        delivered = sum(1 for r in recordings if os.path.isfile(os.path.join(VD.inbox_for(brand, r), VD.MANIFEST_FILE))
                        or os.path.isfile(os.path.join(VC.recording_dir(brand, r), VC.CLIPPED_BEFORE)))
        left, look = len(recordings) - delivered, _videos_to_check(brand, recordings, posts)
        if look:
            ask("check-videos", "%s waiting for you to watch. Shall I open the page where you say yes or send %s back?"
                % (_n(look, "finished video is", "finished videos are"), "it" if look == 1 else "them"))
        if left:
            ask("make-clips", "%s not been made into finished clips yet. Shall I carry on with %s?"
                % (_n(left, "recording has", "recordings have"), "it" if left == 1 else "them"))
        return (NOT_YET if left else DONE, "%s: clips started for %d, delivered for posting for %d"
                % (_n(len(recordings), "recording"), started, delivered))

    def compliance():
        rows, _left = C.check_posts(brand, posts)
        held.extend(r for r in rows if r["outcome"] == C.HELD)
        signing = [(r["id"], r["sign_off_by"]) for r in rows if r["outcome"] == C.WAITING and r["sign_off_by"]]
        for r in recordings:
            if not os.path.isfile(os.path.join(VD.inbox_for(brand, r), VD.MANIFEST_FILE)):
                found = C.on_hold(brand, r)
                signing += found
                if found:
                    ask("sign-off", "%s on hold until %s signs off. Shall I show you what needs watching?"
                        % (_n(len(found), "clip is", "clips are"), found[0][1]))
        signing += [(e["id"], C.signer(brand)) for e in scripts if e["status"] == "validated" and e.get("needs_sign_off")]
        unsure = [r for r in rows if r["outcome"] == C.UNKNOWN]
        if unsure:
            return UNKNOWN, unsure[0]["why"][0].rstrip(".")
        if held:
            return NOT_YET, "%s held by a check" % _n(len(held), "post")
        if signing:
            return YOURS, "%s a sign-off from %s" % (_n(len(signing), "item needs", "items need"), signing[0][1])
        if rows:
            return DONE, "%s checked against the brand's rules" % _n(len(rows), "post")
        return (DONE, "") if live else (NOT_YET, "")

    def reviewed():
        if c["waiting_review"] + c["held_back"]:
            return YOURS, "%s to look over" % _n(c["waiting_review"] + c["held_back"], "post")
        if c["remake"]:
            return NOT_YET, "%s being remade" % _n(c["remake"], "post")
        return (DONE, "") if live else (NOT_YET, "")

    def sent():
        ready = c["approved_ready"] + c["approved_time_passed"]
        if ready:
            return YOURS, "%s approved and not out yet; sending needs your yes" % _n(ready, "post")
        out = c["scheduled"] + c["exported"] + c["posted"]
        return (DONE, "%s booked, out or in a ready-to-post folder" % _n(out, "post")) if out else (NOT_YET, "")

    def results():
        if archive:
            return DONE, "numbers saved for %s" % _n(len(R.latest_by_post(archive)), "post")
        return (UNKNOWN, "the saved results could not be read") if archive_bad else (NOT_YET, "")

    steps = []
    for stage, name, read in (("setup", SETUP, setup), ("research", "Research on file", research),
                              ("writing", "Topics approved", topics), ("writing", "Posts written", for_posts(written)),
                              ("writing", "Scripts written", for_scripts(scripts_written)),
                              ("words", "Posts checked", for_posts(posts_checked)),
                              ("words", "Scripts checked", for_scripts(scripts_checked)),
                              ("words", "Script words approved", for_scripts(scripts_read)),
                              ("make", "Pictures attached", for_posts(pictures)), ("make", "Filmed or recorded", filmed),
                              ("edit", "Pictures finished", for_posts(pictures_finished)),
                              ("edit", "Clips from recordings", clips), ("compliance", "Compliance checked", compliance),
                              ("compliance", "Reviewed and approved", for_posts(reviewed)),
                              ("publish", "Scheduled, or saved to post by hand", sent), ("results", "Results in", results)):
        try:
            state, detail = read()
        except _UNREADABLE:
            state, detail = UNKNOWN, "its files could not be read"
        if state == DONE and unreadable and name in FROM_POSTS:
            state, detail = UNKNOWN, "a file of posts could not be read, so this may not be the whole picture"
        if state:
            steps.append({"step": name, "stage": stage, "state": state, "detail": detail})
    if has_video:
        asks.sort(key=lambda a: a[0] == "write")        # scripts and recordings in hand come before new writing
    return steps, asks, held, has_posts, has_video


def overview(brand, now=None):
    """Where one brand stands, as a dictionary: `flow` (one row per stage), `steps`, `counts`, `next_7_days`, `tomorrow`, `problems`,
    `warnings`, `notes`, `next_step` ({"code", "sentence"}) and `lines` (the same, in plain words).
    Reads only; `now` is for tests."""
    now = now or datetime.now(timezone.utc)
    now = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    tz = ZoneInfo(brand.timezone)
    provider = A.provider_name(brand)
    by_hand = provider == "none"
    out = {"brand": brand.id, "name": brand.name, "by_hand": by_hand, "timezone": brand.timezone, "times": brand.times_note,
           "timezone_differs": now.astimezone(tz).utcoffset() != now.astimezone().utcoffset(),
           "flow": [], "steps": [], "counts": {}, "held_back": [], "next_7_days": [], "tomorrow": None, "problems": [],
           "warnings": [], "notes": [], "next_step": None}

    def finish(code, sentence):
        out["next_step"] = {"code": code, "sentence": sentence}
        out["lines"] = describe(out)
        return out

    try:
        operations, bookings = _records(brand)
    except (LedgerError, StateError) as e:
        what = "The record of what has been posted" if isinstance(e, LedgerError) else "The plan of which shorts are booked"
        out["problems"].append({"code": "record-damaged", "what": str(e)})
        return finish("record-damaged", "%s for %s is damaged and could not be read, so nothing was counted and nothing "
                      "will be sent until it is sorted out. Nothing was changed. Do not delete or overwrite it: the next "
                      "step is %s." % (what, brand.name, HELP))

    posts, unreadable = _batches(brand)
    marks, marks_bad = H.read_marks(brand)
    archive, archive_bad = R.load_archive(brand)
    c = dict.fromkeys(COUNTS, 0)
    for batch, p in posts:
        key = _bucket(p, by_hand, now)
        if key == "exported" and (batch, p.id) in marks:
            key = "posted"                              # put up by hand already: out, not waiting
        c[key] = c.get(key, 0) + 1
        # a post that only lacks its picture is counted by the pictures step, never as words to rewrite
        c["drafts_to_fix"] += p.status == "draft" and not (
            p.lint_errors and all("media-required" in e for e in p.lint_errors))
        if key == "held_back":
            out["held_back"].append({"post_id": p.id, "platform": p.platform, "why": _words(p.feedback)})
    out["counts"] = c
    out["steps"], asks, held, has_posts, has_video = _steps(brand, posts, unreadable, c, archive, archive_bad, now)
    out["flow"] = F.roll_up(out["steps"], has_posts, has_video)

    # ---- what is stuck
    if unreadable:
        out["warnings"].append("The counts leave out %s that could not be read: %s."
                               % (_n(len(unreadable), "batch file"), ", ".join(unreadable)))
    if archive_bad:
        out["warnings"].append("%s of the saved results could not be read and %s left out."
                               % (_n(archive_bad, "line"), "was" if archive_bad == 1 else "were"))
    if marks_bad:
        out["warnings"].append("%s of the record of posts put up by hand could not be read and %s left out."
                               % (_n(marks_bad, "line"), "was" if marks_bad == 1 else "were"))
    if not by_hand:
        try:
            looked = CH.last_result(brand)
            if looked:
                out["warnings" if CH.code(looked) else "notes"].append(
                    "The last channel check (%s) said: %s." % (looked["checked_local"], CH.headline(looked)))
        except (StateError, KeyError, TypeError, AttributeError):
            out["warnings"].append("The last channel check could not be read, so it is left out.")
    ops = list(operations.values())
    stale = now.timestamp() - LOCK_STALE_SECONDS
    unclear = {op.get("post_id") for op in ops if op.get("state") == "unknown"
               or (op.get("state") == "reserved" and op.get("reserved_at_ts", 0) < stale)}
    unclear |= {p.id for _b, p in posts if p.status == "blocked" and SEND.UNCLEAR_MARK in (p.feedback or "")}
    for post_id in sorted(unclear):
        out["problems"].append({"code": "settle-unclear", "what": "Nobody knows whether the send of '%s' went out." % post_id})
    pulled = {op.get("post_id") for op in ops if op.get("state") == "withdraw-unclear"
              or (op.get("state") == "withdrawing" and op.get("updated_at_ts", 0) < stale)}
    for post_id in sorted(pulled):
        out["problems"].append({"code": "settle-unclear", "what": "Nobody knows whether '%s' is still booked: taking it "
                                "back never got a clear answer." % post_id})

    # A refused send is only a to-do while no other version of that post went out and the post is
    # still waiting in its batch. Every older refusal stays in the record as history.
    went = {op.get("post_id") for op in ops if op.get("state") in WENT}
    still = {(b, p.id) for b, p in posts if p.status in WAITING}
    still_ids = {post_id for _b, post_id in still}
    refused = {}
    for op in sorted(ops, key=lambda o: o.get("updated_at_ts") or 0):
        post_id = op.get("post_id")
        waiting = (op.get("batch"), post_id) in still if op.get("batch") else post_id in still_ids
        if op.get("state") == "failed" and post_id not in went and waiting:
            refused[(op.get("batch"), post_id)] = op
    for op in refused.values():
        out["problems"].append({"code": "fix-refused", "what": "A post for %s was refused and is still waiting: \"%s\": %s."
                                % (NETWORK_NAMES.get(op.get("platform"), op.get("platform")), _words(op.get("text_start")),
                                   (op.get("note") or "no reason was given").rstrip("."))})

    if not by_hand:
        claims = SEND.other_brand_claims(brand, provider)
        pairs = {(t["identity"], t["platform"]) for t in brand.targets()}
        pairs |= {(p.identity, p.platform) for _b, p in posts if _bucket(p, by_hand, now) != "unclear"
                  and p.status in WAITING | {"blocked"}}
        for identity, platform in sorted(pairs):
            # The preview's own account gate, offline: it reads the settings and sends nothing.
            found, reasons = SEND.resolve_target(brand, SimpleNamespace(identity=identity, platform=platform),
                                                   provider, live=None, claims=claims)
            out["problems"].extend({"code": "link-accounts", "what": what} for what in _account_problems(brand, identity, platform, found, reasons))

    have_results = {str(r.get("provider_post_id")) for r in archive if r.get("provider_post_id")}
    no_results = [op for op in ops if op.get("state") in WENT and _when(op.get("scheduled_time_iso"))
                  and now - timedelta(days=14) < _when(op["scheduled_time_iso"]) < now - timedelta(hours=24)
                  and str(op.get("provider_post_id") or "") not in have_results]

    # ---- the next 7 days
    end, today = now + timedelta(days=7), now.astimezone(tz).date()
    rows, seen = [], set()

    def row(kind, when, platform, identity, post_id, words):
        if when and now < when <= end and post_id not in seen:
            seen.add(post_id)
            rows.append({"kind": kind, "when": when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                         "day": when.astimezone(tz).date().isoformat(), "local": _say(when, tz), "platform": platform,
                         "identity": identity, "post_id": post_id, "words": _words(words)})

    for op in ops:
        if op.get("state") in WENT:
            row("factory", _when(op.get("scheduled_time_iso")), op.get("platform"), op.get("identity"),
                op.get("post_id"), op.get("text_start"))
    post_at = {(b, p.id): p for b, p in posts}
    for (batch, _id), p in post_at.items():
        if p.status == "exported" and (batch, p.id) not in marks:
            row("by-hand", _when(p.scheduled_time_iso), p.platform, p.identity, p.id, p.text)
    last_short = None
    for post_id, b in bookings.items():
        p = post_at.get((b.get("batch") or "", post_id))
        if p is None or not SH.holds_its_day(b, p.status):
            continue                                    # the planner frees that day too
        last_short = max(last_short or b["day"], b["day"])
        row("short", _when(p.scheduled_time_iso), p.platform, p.identity, post_id, p.text)
    try:
        out["calendar_read"], elsewhere = booked_elsewhere(brand, ops)
    except StateError:
        out["calendar_read"], elsewhere = "", []        # the channel check's own line says it could not be read
    for when, e in elsewhere:
        for on in e["on"]:
            row("calendar", when, on["platform"], on["identity"], "%s:%s" % (e["id"], on["platform"]), e["text_start"])
    rows.sort(key=lambda r: r["when"])
    out["next_7_days"] = rows
    tomorrow = today + timedelta(days=1)
    out["tomorrow"] = {"day": tomorrow.isoformat(), "count": sum(1 for r in rows if r["day"] == tomorrow.isoformat())}

    # ---- shown without taking the next step
    last_short = date.fromisoformat(last_short) if last_short else None
    if last_short and abs((last_short - today).days) <= 14:
        out["notes"].append("The daily shorts plan %s %s." % ("ran out on" if last_short < today else "is booked up to",
                                                              _say_day(last_short)))
    if PR.is_on(brand) and os.path.isfile(PR.state_file(brand).path):
        try:
            for clip in PR.status(brand)["clips"]:
                if not clip["winner"] and clip["versions"] and all(v["measured"] for v in clip["versions"]):
                    out["notes"].append("The test of the clip '%s' has results for every version and is ready for a "
                                        "decision." % clip["clip"])
        except (StateError, LedgerError, PR.PromoteError):
            out["warnings"].append("The test-and-promote record could not be read, so it is left out.")

    # ---- ONE next step: the first rule that applies, because the earlier ones block the later ones
    state = {s["step"]: s["state"] for s in out["steps"]}

    def first(code):
        found = [p["what"] for p in out["problems"] if p["code"] == code]
        return found and found[0] + (" (%d more like it.)" % (len(found) - 1) if len(found) > 1 else "")

    review = c["waiting_review"] + c["held_back"]
    if unreadable:
        return finish("batch-unreadable", "A file of posts, %s, could not be read, so the counts leave it out. Do not delete "
                      "or change it: the next step is %s." % (", ".join(unreadable), HELP))
    if unclear:
        return finish("settle-unclear", "%s sent without a clear answer, so nobody knows whether %s went out. Shall I run "
                      "a results check to settle it?" % (_n(len(unclear), "post was", "posts were"), "it" if len(unclear) == 1 else "they"))
    if pulled:
        return finish("settle-unclear", "%s taken back without a clear answer, so nobody knows whether %s still booked. "
                      "Shall I run a results check to settle it?" % (_n(len(pulled), "post was", "posts were"),
                                                                     "it is" if len(pulled) == 1 else "they are"))
    if refused:
        return finish("fix-refused", "%s Shall I fix what stopped it and show you a new preview?" % first("fix-refused"))
    if first("link-accounts"):
        return finish("link-accounts", "%s Shall I link the accounts now?" % first("link-accounts"))
    if c["approved_time_passed"]:
        return finish("retime-approved", "%s a new time: the old one has passed or is too close. Shall I give new times?"
                      % _n(c["approved_time_passed"], "approved post needs", "approved posts need"))
    if no_results:
        return finish("check-results", "%s out through the Factory in the last two weeks and %s no results saved yet. "
                      "Shall I run a results check?" % (_n(len(no_results), "post went", "posts went"),
                                                        "has" if len(no_results) == 1 else "have"))
    status = {(b, p.id): p.status for b, p in posts}
    stopped = [r for r in held if status[(r["where"], r["id"])] == "approved"]
    if stopped:
        return finish("compliance", "%s held by a check and will not go out: %s Shall I sort that out first?"
                      % (_n(len(stopped), "approved post is", "approved posts are"), stopped[0]["why"][0]))
    if c["approved_ready"] and by_hand:
        return finish("export", "%s ready. Shall I save %s to a ready-to-post folder for you to post by hand?"
                      % (_n(c["approved_ready"], "approved post is", "approved posts are"),
                         "it" if c["approved_ready"] == 1 else "them"))
    if c["approved_ready"]:
        return finish("preview", "%s ready to schedule. Shall I show you a preview? A preview sends nothing."
                      % _n(c["approved_ready"], "approved post is", "approved posts are"))
    if c["remake"]:
        return finish("remake", "%s sent back to be remade. Shall I remake %s?"
                      % (_n(c["remake"], "post was", "posts were"), "it" if c["remake"] == 1 else "them"))
    if review:
        return finish("review", "%s waiting for you to look over. Shall I open the review page?"
                      % _n(review, "post is", "posts are"))
    if last_short and today <= last_short < today + timedelta(days=7):
        return finish("more-shorts", "The daily shorts plan runs out on %s. Shall I bring in more shorts?"
                      % _say_day(last_short))

    def from_before():
        try:
            before = [i for i in EARLIER.items(brand) if i["stage"] == "draft" and "approve" in i["can"] and not i["is_sent_back"]]
        except StudioError:
            before = []                                 # the board says that record could not be read
        return before and ("read-earlier", "%s from before waiting for your yes. Shall I open the board so you can read %s?"
                           % (_n(len(before), "draft is", "drafts are"), "it" if len(before) == 1 else "them"))

    if rows:
        theirs = next((a for a in asks if a[0] in WAITS_ON_THEM), None) or from_before()
        up_next = NEXT_UP[rows[0]["kind"]] % rows[0]["local"]
        if theirs:
            return finish(theirs[0], "%s %s" % (up_next, theirs[1]))
        more = [sentence for _code, sentence in asks[:1]]                       # what the Factory can carry on with meanwhile
        return finish("all-set", " ".join(["All set.", up_next] + more))
    if state.get(SETUP) == NOT_YET:
        return finish("onboard", "%s is not fully set up yet. Shall we finish setting up the brand?" % brand.name)
    if asks:                                            # work in hand comes before starting something new
        return finish(*asks[0])
    if from_before():
        return finish(*from_before())
    if state["Research on file"] != DONE:
        return finish("research", "Research comes first: shall I look at what people are asking (free from your saved files "
                      "and a web search; anything paid shows its price first), or skip it and plan now?")
    return finish("plan", "Nothing is coming up in the next 7 days. Shall I plan the next batch of content?")


def describe(o):
    """The overview in plain lines, ending with the one next step."""
    if o["next_step"]["code"] == "record-damaged":
        return [o["next_step"]["sentence"]]
    c, lines = o["counts"], ["%s: where things stand" % o["name"], "", "The content flow, in order:"]
    lines += ["  %-16s %s%s" % (s["state"], s["name"], " (%s)" % s["detail"] if s["detail"] else "") for s in o["flow"]]
    ready = "approved and ready for a ready-to-post folder" if o["by_hand"] else "approved and ready to schedule"
    said = [("waiting_review", "waiting for you to look over" + (" (%d with copy problems to fix first)" % c["drafts_to_fix"]
                                                                  if c["drafts_to_fix"] else "")),
            ("remake", "being remade (waiting on the Factory, not on you)"), ("approved_ready", ready),
            ("approved_time_passed", "approved, but the time has passed or is too close, so a new time comes first"),
            ("unclear", "parked, because nobody knows whether the send went out"),
            ("held_back", "held back: " + "; ".join("%s (%s)" % (h["post_id"], h["why"] or "no reason given")
                                                     for h in o["held_back"])),
            ("scheduled", "scheduled through the Factory"), ("exported", "in a ready-to-post folder, to post by hand"),
            ("posted", "posted"), ("turned_down", "turned down")]
    counted = ["  %d %s" % (c[k], words) for k, words in said if c[k]]
    lines += ["", "Posts:"] + (counted or ["  None written yet."])
    if o["problems"] or o["warnings"]:
        lines += ["", "Needs attention:"] + ["  " + p["what"] for p in o["problems"]] + ["  " + w for w in o["warnings"]]
    lines += ["", "The next 7 days, from this computer's records%s:"
              % ("" if o["by_hand"] else " and the scheduling service's calendar as read %s" % o["calendar_read"] if o["calendar_read"]
                 else " (a post booked directly in the scheduling service is not shown until a channel check)")]
    lines += ["  %s  %s  %s  \"%s\"" % (r["local"], r["platform"], KIND_WORDS[r["kind"]], r["words"])
              for r in o["next_7_days"]]
    day = _say_day(date.fromisoformat(o["tomorrow"]["day"]))
    if not o["next_7_days"]:
        lines.append("  Nothing is scheduled for tomorrow (%s), or for the rest of the next 7 days." % day)
    elif not o["tomorrow"]["count"]:
        lines.append("  Nothing is scheduled for tomorrow (%s)." % day)
    if o["next_7_days"] and o["timezone_differs"]:
        lines.append("  " + o["times"])
    lines += ["  " + n for n in o["notes"]]
    return lines + ["", "Next step: " + o["next_step"]["sentence"]]


def cli_posting(args):
    from smf.posting.posting_cli import _parser, _run
    ap = _parser("posting", "Where this brand stands and the one next step. Reads only this computer: no key, no "
                            "internet, and it changes nothing.")
    ap.add_argument("--json", action="store_true", help="the same answer as data")
    a = ap.parse_args(args)

    def work():
        o = overview(brands.load(a.brand))
        print(json.dumps(o, indent=2, ensure_ascii=False) if a.json else "\n".join(o["lines"]))
        return 1 if o["next_step"]["code"] in PROBLEM_CODES else 0
    return _run(work)
