"""change.py - plans change: take a booked post back, or move it to another time.

    factory.py change-post --brand <id> --day 2030-01-31                        what is booked that day
    factory.py change-post --brand <id> --post <post id> --pull-back            one post, or a whole --day
    factory.py change-post --brand <id> --post <post id> --already-removed      the person deleted it there
    factory.py change-post --brand <id> --post <post id> --move-to "2030-02-03 09:00"

All of it is a preview unless --confirm is given.

A POST SAVED TO PUT UP BY HAND (in a ready-to-post folder), and an approved post that is booked nowhere yet, are
listed and moved too, on this computer only: no scheduling service is needed, and only the planned time changes. The
person's yes was to its words and pictures, so it stays exactly as it was. The folder a post was saved in is never
rewritten, and keeps the old day in its name.

THE ORDER OF A REAL PULL-BACK (what makes a crash safe)
  check -> look -> claim -> last look -> ask the service to delete -> settle -> tidy up
CHECK: the posting record has this one booking, on this brand's own account, with the service's own
number for it. LOOK: that number is on the service's calendar, still waiting, with the words the
record says were sent. Never "a post like it". CLAIM: the record says `withdrawing` BEFORE anything
is asked, and from then on no version of the post can be sent. SETTLE: only a clear yes makes it
`withdrawn`. Anything unclear stays unclear, and blocks the post, until `settle` (part of every
results check) has read the calendar.

WHAT "NOT ON THE CALENDAR" PROVES
Nothing within a quarter of an hour, because a calendar lags. Nothing after the post's time, because
a post that went out may have left the calendar too. Nothing while another entry with the same words
is there, because a post edited in the service itself can come back under a new number. In those
cases the post is never freed by the Factory: it waits, or a person looks at the network itself.

A MOVE is a pull-back and then an ordinary send of that one post, never the other way round: booking
the new time first would leave the post booked twice if the run died in between. Every check of the
new booking is made before the old one is touched.

A NEW VERSION (first_comment.py) goes the same way at the same time: the only difference is its first
comment, and a person has approved exactly that version while the old booking stood. The claim carries
their approval, so whichever run finishes the pull-back puts that version, and no other, in the batch.

THE SAME ACCOUNT. A new booking goes only where the old one was: the same account, still pointing at the same
page or profile. When the brand's links changed since, the old booking stays and the person is told.

A POST THE NETWORK REFUSED still has its entry on the calendar, marked ERROR. It goes the same way, whatever
its time was: taking it back frees it for a new approval, and moving it books it again at the new time.
"""
from __future__ import annotations

import dataclasses
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from smf import brands
from smf.posting import accounts as A
from smf.posting import hand_posted as H
from smf.posting import promote as PR
from smf.posting import results as R
from smf.posting import send as SEND
from smf.posting import shorts as SH
from smf.posting import state as S
from smf.posting.ledger import (BY_HAND_ID, LOCK_STALE_SECONDS, NOT_FOUND_AFTER_SECONDS, OWNS_ENTRY, UNSETTLED,
                                WITHDRAWING, Ledger, _text_sha, network_unknown, operation_key, standing, words_sha)
from smf.posting.provider import DryRunViolation, ProviderError
from smf.studio import posts as P
from smf.studio.lint import Rules

WITHDRAWAL_LOG = "withdrawals.jsonl"      # apart from the sent log, whose every line means "this was sent"
BOOKED = ("sent", "confirmed")
STATUS_SAYS = {
    "PUBLISHED": "it has already gone out, so it can only be removed on the network itself",
    "PUBLISHING": "it is going out right now",
    "ERROR": "the network refused it, so it will not go out by itself. Give it a new time, or take it back",
    "AWAITING_CONFIRMATION": "it is waiting for someone to confirm it in the network's own app",
    "DRAFT": "someone turned it into a draft in the scheduling service, so look at it there",
}
DATED = re.compile(r"\b(?:today|tonight|tomorrow|yesterday|(?:this|next) (?:week(?:end)?|month|morning|afternoon|evening)"
                   r"|(?:mon|tues|wednes|thurs|fri|satur|sun)days?"
                   r"|(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?"
                   r"|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.? \d{1,2}"
                   r"|\d{1,2}(?:st|nd|rd|th)|\d{1,2}/\d{1,2}|\d{4}-\d{2}-\d{2})\b", re.I)


# What a person approved in a new version, carried from the claim to the batch.
NEW_VERSION_FIELDS = ("first_comment", "approved_at", "approved_text_sha", "sourcing", "facts_check", "feedback",
                      "lint_errors", "lint_warnings")


# A new version is booked again for the SAME time, so there has to be room for a slow upload, or for a results
# check when an answer is unclear.
NEW_VERSION_MARGIN_MIN = 120


class ChangeError(SEND.SendError):
    """This post was left exactly as it was. Worded for the person."""


# ----------------------------------------------------------------------------- small helpers
def _when(op):
    when = datetime.fromisoformat((op.get("scheduled_time_iso") or "").replace("Z", "+00:00"))
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _iso(when):
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _say(brand, when):
    return when.astimezone(ZoneInfo(brand.timezone)).strftime("%A %Y-%m-%d %H:%M")


def _label(brand, op):
    return "%s  %s as '%s'  %s  [%s]" % (_say(brand, _when(op)), op["platform"], op["identity"],
                                         SEND._first_words(op.get("text_start")), op["post_id"])


def _same_words(op, text):
    if words_sha(op):
        return _text_sha(text) == words_sha(op)
    return text.strip().startswith((op.get("text_start") or "").strip()[:60])      # an older record


def _too_late(*times, margin=P.FUTURE_SLOT_BUFFER_MIN):
    for when in times:
        late = P.future_time_problem(SimpleNamespace(scheduled_time_iso=_iso(when)), margin)
        if late:
            return late
    return None


def _in_batch(brand, op):
    """(batch path, the post as the batch has it now, or None when the batch or the post is gone)."""
    if not op.get("batch"):
        return "", None
    path = brand.path("Output", "batches", op["batch"])
    if not os.path.isfile(path):
        return path, None
    return path, next((p for p in P.load_batch(path, brand.id)[0] if p.id == op["post_id"]), None)


# ----------------------------------------------------------------------------- which booking
def booked(brand, day=None, post_id=None, batch=None):
    """[(key, send)] the posting record says are booked, by time. Reads this computer only."""
    out = []
    for key, op in Ledger(brand).all().items():
        if op["state"] not in BOOKED or (post_id and op["post_id"] != post_id) or (batch and op.get("batch") != batch):
            continue
        if day and _when(op).astimezone(ZoneInfo(brand.timezone)).date() != day:
            continue
        out.append((key, op))
    return sorted(out, key=lambda item: (_when(item[1]), item[0]))


def _find(brand, post_id, batch=None):
    found = booked(brand, post_id=post_id, batch=batch)
    if len(found) > 1:
        raise ChangeError("More than one booking is called '%s'. Say which batch with --batch: %s. Nothing was changed."
                          % (post_id, ", ".join(sorted({op.get("batch") or "no batch" for _k, op in found}))))
    if found:
        return found
    states = {op["state"] for op in Ledger(brand).all().values() if op["post_id"] == post_id}
    if states & UNSETTLED:
        raise ChangeError("Nobody knows yet whether '%s' is booked. Run a results check first." % post_id)
    if "withdrawn" in states:
        raise ChangeError("'%s' was already taken back, and it is not booked." % post_id)
    raise ChangeError("The posting record of %s has no booked post called '%s'." % (brand.name, post_id))


# ----------------------------------------------------------------------------- check and look
def _check(brand, provider, op):
    R._require_provider_matches(brand, provider)
    if op.get("provider") != provider.name:
        raise ChangeError("it was booked through %s, which this brand does not use now" % op.get("provider"))
    pbid, platform = op.get("provider_brand_id"), op["platform"]
    if platform not in R._accounts(brand).get(pbid, {}):
        raise ChangeError("it was booked on an account that is not linked to this brand now")
    others = SEND.other_brand_claims(brand, provider.name).get((platform, str(pbid)))
    if others:
        raise ChangeError("its account is also linked to another brand on this computer (%s). Fix the settings first"
                          % ", ".join(others))
    for clip in PR.state_file(brand).read()["clips"].values():
        if op["post_id"] in ((clip.get("test") or {}).get("posts") or {}) and not clip.get("winner"):
            raise ChangeError("it is part of a test-and-promote test that is still running, and the test would wait for "
                              "its numbers forever")


def _on_calendar(brand, provider, op, operations):
    """(its own entry or None, [entries with its exact words that belong to no other send]). The
    entry is only ever found by the service's number for it. ProviderError when any part could not
    be read. "Not near its time" is not "gone": someone may have moved it there by hand.
    shortcut: a post moved by hand more than 180 days ahead is not seen; widen it if anyone does."""
    when, today = _when(op), datetime.now(timezone.utc)
    near, far = timedelta(hours=36), timedelta(days=180)
    entries = []
    for start, end in ((when - near, when + near), (min(when, today) - timedelta(days=30), max(when, today) + far)):
        entries = R._calendar(provider, op["provider_brand_id"], start, end, brand.timezone)
        for e in entries:
            if e["id"] == str(op["provider_post_id"]):
                return e, []
    owned = {str(o.get("provider_post_id")) for o in operations.values() if o["state"] in OWNS_ENTRY}
    return None, [e for e in entries if e["id"] not in owned and (op["platform"][:4] in e["network"] or network_unknown(e))
                  and _same_words(op, e["text"])]


def _account_moved(brand, op):
    """Why a new booking of this send would not go where the old one went, or ""."""
    try:
        now = brand.target(op["identity"], op["platform"])
    except brands.BrandError as e:
        return str(e)
    was, is_now = str(op.get("destination") or ""), str(now.get("destination") or "")
    if now.get("provider_brand_id") == op.get("provider_brand_id") and (not was or not is_now or was == is_now):
        return ""                                       # a send from before December 2026 did not note the page
    return ("the %s account of '%s' is not the one it was booked on any more, so the new booking would go somewhere else. If "
            "that is what you want, take it back, approve it and schedule it again" % (op["platform"], op["identity"]))


def _look(brand, provider, op, operations, comment=None):
    """(when the calendar says it goes out, why the network refused it or ""). ChangeError unless its entry is
    exactly what was sent, and either still waiting and far enough away, or refused by the network. `comment`
    is given when a new version is to take its place: the first comment that was sent."""
    if op["provider_post_id"] in ("", BY_HAND_ID):
        raise ChangeError("the record has no number for it on the scheduling service, so it cannot be found there for "
                          "certain. Remove it in the service, then record that with --already-removed")
    entry, _alike = _on_calendar(brand, provider, op, operations)
    if entry is None:
        raise ChangeError("it is not on the scheduling service's calendar. If someone removed it there, record that with "
                          "--already-removed")
    status = "DRAFT" if entry["draft"] else entry["status"]
    refused = status == "ERROR" and comment is None
    if status != "PENDING" and not refused:
        raise ChangeError(STATUS_SAYS.get(status, "the scheduling service calls it '%s', not waiting to go out" % status))
    if "," in entry["network"] or op["platform"][:4] not in entry["network"]:
        raise ChangeError("the scheduling service now has it going to %s, not just %s, so someone changed it there"
                          % (entry["network"] or "no network", op["platform"]))
    if not words_sha(op):
        raise ChangeError("this old record holds only the start of its words, so nobody can say for certain that the one on "
                          "the scheduling service is it. Change it there, then record that with --already-removed")
    if _text_sha(entry["text"]) != words_sha(op):
        raise ChangeError("its words on the scheduling service are not the words that were sent, so someone changed it "
                          "there. Look at it there and decide which is right")
    if comment is not None and entry.get("first_comment") and SEND._norm(entry["first_comment"]) != SEND._norm(comment):
        raise ChangeError("someone gave it another first comment on the scheduling service, so that one stays")
    try:
        when = datetime.fromisoformat(entry["when"][:19]).replace(tzinfo=ZoneInfo(entry.get("timezone") or brand.timezone))
    except (ValueError, KeyError):
        raise ChangeError("the scheduling service gave no time for it that could be read")
    late = _too_late(_when(op), when, margin=P.FUTURE_SLOT_BUFFER_MIN if comment is None else NEW_VERSION_MARGIN_MIN)
    if late and not refused:
        raise ChangeError("%s, too close to stop safely" % late)
    return when, (entry.get("detail") or "no reason given") if refused else ""


def _gone_already(brand, provider, op, operations, not_on_network):
    """How a post the person removed by hand is recorded. ChangeError when it cannot be."""
    if time.time() - op.get("updated_at_ts", 0) < NOT_FOUND_AFTER_SECONDS:
        raise ChangeError("it was booked only minutes ago, and the calendar can lag. Try again in a quarter of an hour")
    if op["provider_post_id"] in ("", BY_HAND_ID):
        op = dict(op, provider_post_id="none")          # found by its exact words, or not at all
    entry, alike = _on_calendar(brand, provider, op, operations)
    if entry and entry["status"] == "PUBLISHED":
        raise ChangeError(STATUS_SAYS["PUBLISHED"])
    if entry:
        raise ChangeError("the scheduling service still shows it. If you just deleted it, wait a few minutes and ask again")
    if alike:
        raise ChangeError("the scheduling service still shows a post with exactly these words (%s). It may be this one, "
                          "edited or moved there. Remove that one too, then ask again" % alike[0]["when"])
    if _when(op) > datetime.now(timezone.utc):
        return "already-removed"
    if not_on_network:
        return "by-hand"
    raise ChangeError("its time has passed, so not being on the calendar does not prove it never went out. Look on the "
                      "network itself. If it is not there, run this again with --not-on-network")


# ----------------------------------------------------------------------------- the pull-back itself
def _pull(brand, provider, key, op, seen_when, new=None, refused=False):
    """(the record, "") when it is certainly gone, (None, why) when nobody knows. ChangeError when
    it is certainly still booked. Everything else that can go wrong leaves the claim behind."""
    led = Ledger(brand)
    claim = led.set_if(key, op, "withdrawing", withdraw_was=op["state"], withdraw_seen_when=_iso(seen_when), note="",
                       withdraw_new=new and {k: getattr(new, k) for k in NEW_VERSION_FIELDS})
    if claim is None:
        raise ChangeError("its record changed a moment ago. Look at that day again first")

    def release(why):
        if led.set_if(key, claim, op["state"], note=("not taken back: " + why)[:300]):
            raise ChangeError(why)
        return None, "its record changed meanwhile"

    late = "" if refused else _too_late(_when(op), seen_when)     # the lock and the calendar both took time
    if late:
        return release("%s by now, too close to stop safely" % late)
    try:
        provider.withdraw(op["provider_post_id"], op["provider_brand_id"])
    except DryRunViolation:
        return release("this run was not allowed to change anything")
    except Exception as e:                              # the request may have left: nobody knows
        why = str(e) if isinstance(e, ProviderError) else "something unexpected happened (%s)" % type(e).__name__
        if getattr(e, "definitive", False):
            return release("the scheduling service would not do it: %s" % why)
        led.set_if(key, claim, "withdraw-unclear", note=why[:300])
        return None, why
    gone = led.set_if(key, claim, "withdrawn", withdraw_how="clear-yes")
    return gone, "" if gone else "its record changed while the service was answering"


def finish(brand, key, op, move_to=None):
    """Everything that follows from a record that says `withdrawn`: the log, the batch, the shorts
    plan. Safe to run again after a crash, and every results check does (`results.heal_batches`).
    Returns the post as the batch has it now, or None."""
    log = os.path.join(brand.state_dir, WITHDRAWAL_LOG)
    line = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "brand": brand.id, "operation": key, "how": op["withdraw_how"]}
    line.update({k: op.get(k) for k in ("post_id", "identity", "platform", "provider_brand_id", "provider_post_id",
                                        "scheduled_time_iso", "text_sha", "batch")})
    if not any((r.get("operation"), r.get("provider_post_id")) == (key, line["provider_post_id"])
               for r in S.read_lines(log)[0]):
        S.append_lines(log, [line])

    def update(p):
        if p.status != "scheduled":
            return                                      # already done, or approved again since
        p.provider_post_id = ""
        if move_to:
            p.status, p.scheduled_time_local, p.scheduled_time_iso = ("approved",) + move_to
            return
        new = op.get("withdraw_new")
        if new:                                         # a person approved this version before the booking was touched
            for k in NEW_VERSION_FIELDS:
                setattr(p, k, new[k] or getattr(p, k) if k == "feedback" else new[k])
            if P.approval_is_current(p):
                p.status = "approved"
                return
        p.status, p.approved_at, p.approved_text_sha = "lint_pass", "", ""
        p.feedback = (p.feedback + " | " if p.feedback else "") + (
            "Taken back on %s, so that booking is gone. It needs approving again before it can go out." % line["at"][:10])

    path, post = _in_batch(brand, op)
    if post is None:                                    # someone gave the batch file another name
        path, post = next(((p, found) for p, found in SEND.all_posts(brand)
                           if found.id == op["post_id"] and operation_key(found) == key), (path, None))
    if post is not None and operation_key(post) == key:
        SEND._save_post_outcome(brand, path, post, update)
        post = next((p for p in P.load_batch(path, brand.id)[0] if p.id == op["post_id"]), None)
    store = SH.state_file(brand)
    booking = store.read()["bookings"].get(op["post_id"])
    if booking and booking.get("batch") == (op.get("batch") or os.path.basename(path)):
        with store.edit() as data:
            b = data["bookings"][op["post_id"]]
            if post is not None and operation_key(post) != key:             # moved: it holds its new day now
                b["day"] = SH._local_day(post.scheduled_time_iso, brand.timezone)
                b.pop("pulled_back", None)
            else:
                b["pulled_back"] = True
    Ledger(brand).set_if(key, op, "withdrawn", withdraw_finished=True)
    return post


def settle(brand, provider, report, now=None):
    """Settle every pull-back that never got a clear answer. For a send the question is "did it
    arrive?"; here it is "is that entry still booked?", and the module notes say what an answer
    proves. Adds to a results check's report: withdrawn, still_booked [(post id, why)], ask_person,
    too_soon, could_not_check, and book_again: gone, with a new version approved. Reads only from the
    service. `now` is for tests."""
    report.update({"withdrawn": [], "book_again": [], "still_booked": [], "ask_person": []})
    led = Ledger(brand)
    for key, op in sorted(led.unresolved().items()):
        asked = time.time() if now is None else now
        waited = asked - op.get("updated_at_ts", 0)
        if op["state"] not in WITHDRAWING or (op["state"] == "withdrawing" and waited < LOCK_STALE_SECONDS):
            continue                                    # a send, or a run is taking it back right now
        try:
            entry, alike = _on_calendar(brand, provider, op, led.all())
        except ProviderError as e:
            report["could_not_check"].append({"post_id": op["post_id"], "why": str(e)})
            continue
        read_at = time.time() if now is None else now
        due = min(_when(op), _when({"scheduled_time_iso": op["withdraw_seen_when"]})).timestamp()
        status = set(filter(None, entry["status"].split(","))) if entry else set()
        if entry and (status - {"PENDING", "DRAFT"} or waited >= NOT_FOUND_AFTER_SECONDS):
            why = "the scheduling service still has it booked" if not status - {"PENDING"} else \
                STATUS_SAYS.get(entry["status"], "the scheduling service calls it '%s'" % entry["status"])
            if led.set_if(key, op, op["withdraw_was"], note="not taken back: " + why):
                report["still_booked"].append((op["post_id"], why))
        elif waited < NOT_FOUND_AFTER_SECONDS:
            report["too_soon"].append(op["post_id"])
        elif alike or read_at >= due:
            report["ask_person"].append(op["post_id"])
        elif led.set_if(key, op, "withdrawn", withdraw_how="calendar"):
            # results.heal_batches does the rest
            report["book_again" if op.get("withdraw_new") else "withdrawn"].append(op["post_id"])


# ----------------------------------------------------------------------------- the second half of a move
def _new_time(brand, text, op):
    """(local "YYYY-MM-DD HH:MM", UTC iso) on the brand's own clock. A date alone keeps the post's
    time of day."""
    text = text.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        text += _when(op).astimezone(ZoneInfo(brand.timezone)).strftime(" %H:%M")
    try:
        local = datetime.strptime(text, "%Y-%m-%d %H:%M")
    except ValueError:
        raise ChangeError("write the new time like 2030-01-31 09:00, or just the date to keep its time of day")
    zone = ZoneInfo(brand.timezone)
    if local.replace(tzinfo=zone).utcoffset() != local.replace(tzinfo=zone, fold=1).utcoffset():
        raise ChangeError("the clocks change that night, so %s does not exist or happens twice. Pick another time" % text)
    text = local.strftime("%Y-%m-%d %H:%M")
    return text, P._local_to_utc_iso(text[:10], text[11:], brand.timezone)


def _would_be_accepted(brand, provider, key, op, operations, new):
    """The gates of a real send, for the booking that is to replace this one. ChangeError when any says
    no. Returns every other send."""
    reasons, _target, _paths, digests = SEND.gate(brand, new, Rules.for_brand(brand), provider.name,
                                                  SEND.live_accounts(provider))
    reasons = [r for _g, r in reasons]
    path, _post = _in_batch(brand, op)
    off = SEND.testing_is_off(brand, P.load_batch(path, brand.id)[1])
    reasons += [r for r in (_account_moved(brand, op), off) if r]
    try:
        provider.build_body(new, [], brand.timezone)
    except ProviderError as e:
        reasons.append(str(e))
    without = {k: o for k, o in operations.items() if k != key}
    twin = SEND._twin(without.get(operation_key(new)), new)
    if twin:
        reasons.append(SEND.TWIN % twin)
    in_the_way, _op = standing(without, new, op.get("batch"))
    if in_the_way:
        reasons.append("another version of it is booked, went out, or never got a clear answer")
    from smf.posting import past_posts as PAST       # it reads the results module too, so it is imported when used
    outside, problems = PAST.outside_bookings(brand, provider, operations, SEND._today(brand), {(new.identity, new.platform)})
    reasons.extend("the calendar could not be read: " + why for why in problems)
    held = PAST.Past(brand, operations, outside).check_post(new, digests, op.get("batch") or "")["held"]
    if held:
        reasons.append(PAST.HELD % held)
    if reasons:
        raise ChangeError("the new booking would be stopped: %s" % "; ".join(reasons))
    return without


def _check_new_version(brand, provider, key, op, operations, new):
    """The post as it is booked. ChangeError unless `new` is that post with another first comment and
    nothing else, approved by a person, and every gate lets it through."""
    _path, post = _in_batch(brand, op)
    if post is None or operation_key(post) != key or post.status != "scheduled":
        raise ChangeError("the batch it came from does not have it as it was sent, so it cannot be booked again from here")
    if not SEND._same_version(dataclasses.replace(new, first_comment=post.first_comment), post):
        raise ChangeError("more than its first comment was changed on the review page. For that, take the post back, edit "
                          "it, approve it and schedule it again")
    if new.approved_text_sha.partition(".")[2] != post.approved_text_sha.partition(".")[2]:
        raise ChangeError("a picture or video on it is not the one that was booked")
    problem = P.first_comment_problem(new.platform, new.first_comment, new.media_type)
    if problem:
        raise ChangeError(problem)
    _would_be_accepted(brand, provider, key, op, operations, new)
    return post


def _dated_words(post):
    out = []
    for part in [post.text, post.first_comment] + list(post.thread):
        for m in DATED.finditer(part or ""):
            around = " ".join(part[max(0, m.start() - 25):m.end() + 15].split())
            out.append("It says \"...%s...\". Is that still right at the new time?" % around)
    return out


def _check_move(brand, provider, key, op, operations, new_time):
    """([warnings]). Every check the new booking will face, made while the old one still stands."""
    local, iso = new_time
    if _when({"scheduled_time_iso": iso}) == _when(op):
        raise ChangeError("it is already booked for that time")
    path, post = _in_batch(brand, op)
    if post is None or operation_key(post) != key:
        raise ChangeError("the batch it came from does not have it as it was sent, so it cannot be booked again from here")
    moved = dataclasses.replace(post, status="approved", scheduled_time_local=local, scheduled_time_iso=iso)
    without = _would_be_accepted(brand, provider, key, op, operations, moved)
    warnings = _dated_words(post)
    if any(o["state"] in BOOKED and (o["provider_brand_id"], o["platform"]) == (op["provider_brand_id"], op["platform"])
           and _when(o) == _when({"scheduled_time_iso": iso}) for o in without.values()):
        warnings.append("Another post is already booked on that account at exactly that time.")
    return warnings


def _book_again(brand, provider, op, new_time, post, done=("moved", "Moved to %s.")):
    """(outcome, sentence) for the new booking, once the old one is certainly gone."""
    left = "Its old booking is gone, but the new one was NOT made: %s."
    if post is None or (post.status, post.scheduled_time_iso) != ("approved", new_time[1]):
        return "half-done", left % "the post changed meanwhile. Look at it on the review page"
    moved = _account_moved(brand, op)
    if moved:
        return "half-done", left % moved
    try:
        report = SEND.schedule_batch(brand, op["batch"], provider, confirm=True, only_ids={post.id})
        row = next(r for r in report["posts"] if r["id"] == post.id)
    except Exception as e:
        why = str(e) if isinstance(e, (SEND.SendError, SEND.LedgerError)) else type(e).__name__
        return "half-done", ("Its old booking is gone, and the new one stopped part way (%s). Run a results check before "
                             "anything else." % why.rstrip("."))
    if row["outcome"] == "sent":
        return done[0], done[1] % new_time[0]
    if row["outcome"] == "unknown":
        return "unclear", ("Its old booking is gone, and nobody knows yet whether the new one was made. Run a results "
                           "check in a quarter of an hour.")
    return "half-done", (left % "; ".join(row["reasons"]).rstrip(".")) + (
        " It is approved for %s and goes out the next time you schedule that batch." % new_time[0])


# ----------------------------------------------------------------------------- a run
WITH_NEW_VERSION = ("changed", "Booked again for %s, the same time as before, now with its first comment.")


def _one(brand, provider, key, confirm, move_to, removed, not_on_network, approved_version=None):
    """(outcome, sentence, warnings) for one booking."""
    operations = Ledger(brand).all()
    op = operations[key]
    warnings, new_time, how, seen_when, new, refused = [], None, "", None, None, ""
    try:
        if op["state"] not in BOOKED:
            raise ChangeError("its record changed a moment ago. Look at that day again first")
        _check(brand, provider, op)
        if removed:
            how = _gone_already(brand, provider, op, operations, not_on_network)
        else:
            if confirm and SEND.can_write(provider) is False:
                raise ChangeError("this run was set up as a preview, so it may not change anything")
            if move_to:
                new_time = _new_time(brand, move_to, op)
                warnings = _check_move(brand, provider, key, op, operations, new_time)
            if approved_version:
                new = approved_version()
                post = _check_new_version(brand, provider, key, op, operations, new)
                new_time = post.scheduled_time_local, post.scheduled_time_iso
            seen_when, refused = _look(brand, provider, op, operations, post.first_comment if new else None)
            if refused:
                warnings.append("The network refused this post (%s). Look on the network itself that it really is not there, "
                                "and fix the cause first." % refused.rstrip("."))
            if new and approved_version() != new:       # all of that took time
                raise ChangeError("its new version changed on the review page a moment ago")
    except Exception as e:                              # only reads so far
        why = str(e) if isinstance(e, (SEND.SendError, ProviderError, SEND.LedgerError, S.StateError, R.ResultsError)) \
            else "something the Factory did not expect (%s)" % type(e).__name__
        return "refused", "Left as it is: %s." % why.rstrip("."), warnings
    if not confirm:
        return "would", ("Would be recorded as removed." if removed else
                         "Would move to %s: this booking is removed, then the new one goes through the usual checks."
                         % new_time[0] if move_to else
                         "Would be booked again for the same time with this first comment: \"%s\"" % new.first_comment
                         if new else "Would be taken back."), warnings
    try:
        if removed:
            gone = Ledger(brand).set_if(key, op, "withdrawn", withdraw_how=how, withdraw_new=None)
            why = "its record changed a moment ago"
        else:
            gone, why = _pull(brand, provider, key, op, seen_when, new, bool(refused))
    except ChangeError as e:
        return "refused", "Still booked as before: %s." % str(e).rstrip("."), warnings
    except Exception as e:
        gone, why = None, type(e).__name__
    if gone is None:
        return "unclear", ("Nobody knows yet whether it is still booked (%s). It will not be sent again until that is "
                           "settled. Run a results check in a quarter of an hour." % why.rstrip(".")), warnings
    try:
        post = finish(brand, key, gone, new_time if move_to else None)
    except Exception as e:
        return "half-done", ("It is not booked any more, but this computer's files are not up to date (%s). Run a results "
                             "check, which finishes the job." % type(e).__name__), warnings
    if move_to or new:
        return _book_again(brand, provider, op, new_time, post, *([WITH_NEW_VERSION] if new else [])) + (warnings,)
    return "taken-back", "Not booked any more. It needs approving again before it can go out.", warnings


NOT_REACHED = "Not touched, because the one before it has to be settled first."


def change_posts(brand, provider, picked, confirm=False, move_to=None, removed=False, not_on_network=False,
                 approved_version=None):
    """Take back, or with `move_to` move, each of `picked` (from `booked`), one at a time. Every post
    is settled on its own, and a problem with one never hides the others. A move stops at the first
    post nobody is sure about. `approved_version()` reads the version of ONE picked post that a person
    approved to replace it at the same time, or raises ChangeError. Returns
    [{"post_id", "label", "outcome", "say", "warnings"}]."""
    if confirm:
        R.heal_batches(brand)                           # a batch that lags the record would keep its old approval
    rows, stopped = [], False
    for key, op in picked:
        row = {"post_id": op["post_id"], "label": _label(brand, op), "outcome": "not-reached", "warnings": [],
               "say": NOT_REACHED}
        rows.append(row)
        if not stopped:
            row["outcome"], row["say"], row["warnings"] = _one(brand, provider, key, confirm, move_to, removed,
                                                               not_on_network, approved_version)
            stopped = bool(move_to) and row["outcome"] == "unclear"
    return rows


# ----------------------------------------------------------------------------- saved to put up by hand
def saved(brand, day=None, post_id=None, batch=None):
    """[(batch path, post)] in a ready-to-post folder and not recorded as put up yet, by time."""
    marks, _bad = H.read_marks(brand)
    out = [(path, p) for path, p in SEND.all_posts(brand)
           if p.status == "exported" and (os.path.basename(path), p.id) not in marks and post_id in (None, p.id)
           and batch in (None, os.path.basename(path)) and (day is None or SEND.local_time(p, brand)[:10] == day.isoformat())]
    return sorted(out, key=lambda item: (item[1].scheduled_time_iso, item[1].id))


def unbooked(brand, day=None, post_id=None, batch=None):
    """[(batch path, post)] approved, and not booked, saved or sent anywhere yet, by planned time. Whether the yes still
    counts is looked at when one is moved: that reads every picture and video."""
    from smf.studio.batch_cli import _in_flight
    found = {}
    for path, p in SEND.all_posts(brand):
        if p.status == "approved" and post_id in (None, p.id) and batch in (None, os.path.basename(path)) \
                and (day is None or SEND.local_time(p, brand)[:10] == day.isoformat()):
            found.setdefault(path, []).append(p)
    out = []
    for path, posts in found.items():
        stuck = _in_flight(brand, path, posts)
        out += [(path, p) for p in posts if p.id not in stuck]
    return sorted(out, key=lambda item: (item[1].scheduled_time_iso, item[1].id))


def _same_minute(brand, path, post, iso):
    """Is another post planned or booked on that account at exactly that time?"""
    return any((p.identity, p.platform, p.scheduled_time_iso) == (post.identity, post.platform, iso) and (at, p.id) != (path, post.id)
               and p.status not in P.NOT_GOING_OUT for at, p in SEND.all_posts(brand)) \
        or any(op["state"] in BOOKED and (op.get("identity"), op.get("platform")) == (post.identity, post.platform)
               and _when(op) == _when({"scheduled_time_iso": iso}) for op in Ledger(brand).all().values())


def _free_time(brand, path, post, day):
    """"YYYY-MM-DD HH:MM" on that day: the post's own time of day when nothing else on its account has it, else the first of
    the brand's posting times that is free. Never one that is gone, or minutes away."""
    from smf.studio.batch_cli import _already_booked
    ahead = lambda hhmm: not P.future_time_problem(SimpleNamespace(scheduled_time_iso=P._local_to_utc_iso(day, hhmm, brand.timezone)))
    others = [p for p in P.load_batch(path, brand.id)[0] if p.id != post.id and p.status not in P.NOT_GOING_OUT]
    busy = {(i, pf, int(w[11:13]) * 60 + int(w[14:16])) for i, pf, w in _already_booked(brand, path, others)[1] if w[:10] == day}
    own = SEND.local_time(post, brand)[11:16]
    if own and ahead(own) and (post.identity, post.platform, int(own[:2]) * 60 + int(own[3:])) not in busy:
        return "%s %s" % (day, own)
    trial = dataclasses.replace(post, scheduled_time_local="", scheduled_time_iso="")
    P._assign_one_day([trial], day, [w for w in brand.posting_windows if ahead(w)], brand.timezone, busy)
    if not trial.scheduled_time_local or not ahead(trial.scheduled_time_local[11:]):
        raise ChangeError("none of the brand's posting times is left on %s. Choose another day, or give a time" % day)
    return trial.scheduled_time_local


def saved_label(brand, post):
    when = SEND.local_time(post, brand)
    return "%s  %s as '%s'  %s  [%s]  %s" % (
        _say(brand, _when({"scheduled_time_iso": post.scheduled_time_iso})) if post.scheduled_time_iso else when or "no time yet",
        post.platform, post.identity, SEND._first_words(post.text), post.id,
        "approved, not booked yet" if post.status == "approved" else "for you to post by hand")


def move_saved(brand, path, post, move_to, confirm=False):
    """One row, as `change_posts` gives them, for giving a saved post, or an approved one that is not booked, another planned time."""
    from smf.studio.batch_cli import _in_flight
    row = {"post_id": post.id, "label": saved_label(brand, post), "outcome": "refused", "warnings": []}
    try:
        only_day = re.fullmatch(r"\d{4}-\d{2}-\d{2}", move_to.strip())
        if post.status == "approved":
            stands = P.approval_state(post)
            if stands != "current":
                raise ChangeError("it " + P.APPROVAL_VOID_WORDS.get(stands, "needs a yes on the review page first"))
            if only_day:
                move_to = _free_time(brand, path, post, _new_time(brand, move_to.strip() + " 12:00", {})[0][:10])
        elif only_day and not post.scheduled_time_iso:
            raise ChangeError("it has no time of day yet, so write the new time like 2030-01-31 09:00")
        local, iso = _new_time(brand, move_to, {"scheduled_time_iso": post.scheduled_time_iso})
        if iso == post.scheduled_time_iso:
            raise ChangeError("it is already planned for that time")
        late = P.future_time_problem(SimpleNamespace(scheduled_time_iso=iso), 0)
        if late:
            raise ChangeError(late.replace("its scheduled time", "that time"))
        row["warnings"] = _dated_words(post)
        if _same_minute(brand, path, post, iso):
            if post.status == "approved":
                raise ChangeError("another post is already planned on that account at exactly that time. Choose another time")
            row["warnings"].append("Another post is already planned on that account at exactly that time.")
        if not confirm:
            return dict(row, outcome="would", say="Would move to %s. Your yes to it stays as it is." % local)
        moved = []

        def change(p):
            # Under the batch's lock: a run that began to send it meanwhile has claimed it in the posting record.
            if p.status == post.status and not (p.status == "approved" and _in_flight(brand, path, [p])):
                p.scheduled_time_local, p.scheduled_time_iso = local, iso
                p.chosen_day = p.status == "approved"
                moved.append(True)

        SEND._save_post_outcome(brand, path, post, change)
        if not moved:
            raise ChangeError("it changed a moment ago. Look at that day again first")
    except (SEND.SendError, SEND.LedgerError, ValueError, OSError) as e:
        return dict(row, say="Left as it is: %s." % (str(e) if isinstance(e, (SEND.SendError, SEND.LedgerError)) else
                                                     "its batch could not be read").rstrip("."))
    SH.follow_batch(brand, os.path.basename(path))
    if post.status == "approved":
        return dict(row, outcome="moved", when=local, say="Planned for %s, and planning the batch again leaves it there. It is not "
                                                          "booked yet: that still takes the usual preview and a yes." % local)
    return dict(row, outcome="moved", say="Moved to %s, in the plan and on the calendar. Its ready-to-post folder still has "
                                          "the old day in its name; what is inside is unchanged." % local)


def cli_change_post(args):
    from smf.posting.posting_cli import _parser, _run
    ap = _parser("change-post", "Take a booked post back, or move it. A preview unless --confirm is given.")
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--day", help="every post booked on that day, like 2030-01-31 (on its own: just list them)")
    which.add_argument("--post", metavar="POST_ID", help="one post, by the id shown in the list")
    ap.add_argument("--batch", help="with --post: the batch file, when two batches share a post id")
    what = ap.add_mutually_exclusive_group()
    what.add_argument("--pull-back", action="store_true", help="remove it from the scheduling service")
    what.add_argument("--move-to", metavar="WHEN", help="\"YYYY-MM-DD HH:MM\" on the brand's clock, or just the date to "
                                                        "keep the time of day")
    what.add_argument("--already-removed", action="store_true",
                      help="with --post: the person already deleted it in the service; checks, then records that")
    ap.add_argument("--not-on-network", action="store_true",
                    help="with --already-removed, after its time: the person looked on the network and it is not there")
    ap.add_argument("--confirm", action="store_true", help="really do it")
    a = ap.parse_args(args)

    def work():
        brand = brands.load(a.brand)
        day = None
        if a.day:
            try:
                day = date.fromisoformat(a.day)
            except ValueError:
                raise ChangeError("Write the day like 2030-01-31.")
            if a.already_removed:
                raise ChangeError("Record posts that were already removed one at a time, with --post.")
            if a.move_to and len(a.move_to.strip()) > 10:
                raise ChangeError("For a whole day give only the new date. Each post keeps its time of day.")
        batch = a.batch and os.path.basename(a.batch if a.batch.endswith(".json") else a.batch + ".json")
        by_hand = saved(brand, day, a.post, batch) + unbooked(brand, day, a.post, batch)       # planned on this computer only
        if a.post and len(by_hand) + (len(booked(brand, post_id=a.post, batch=batch)) if by_hand else 0) > 1:
            raise ChangeError("More than one post is called '%s'. Say which batch with --batch. Nothing was changed." % a.post)
        picked = booked(brand, day=day) if day else [] if by_hand else _find(brand, a.post, batch)
        if not (a.pull_back or a.move_to or a.already_removed):
            print("Planned%s, from this computer's record (times on the clock of %s):"
                  % (" on " + a.day if day else "", brand.timezone) if picked or by_hand else "Nothing is booked on %s." % a.day)
            print("\n".join(["  " + _label(brand, op) for _k, op in picked] + ["  " + saved_label(brand, p) for _path, p in by_hand]))
            return 0
        if not picked and not by_hand:
            print("Nothing is booked on %s, so there is nothing to change." % a.day)
            return 0
        rows = []
        if picked:
            provider = A.open_provider(brand, allow_writes=a.confirm and not a.already_removed)
            rows = change_posts(brand, provider, picked, a.confirm, a.move_to, a.already_removed, a.not_on_network)
        stopped = a.move_to and any(r["outcome"] in ("unclear", "not-reached") for r in rows)
        rows += [{"label": saved_label(brand, p), "outcome": "not-reached", "warnings": [], "say": NOT_REACHED}
                 if stopped else move_saved(brand, path, p, a.move_to, a.confirm) if a.move_to else {
            "label": saved_label(brand, p), "outcome": "refused", "warnings": [], "say":
            "Left as it is: it is not booked anywhere, so there is nothing to take back." if p.status == "approved" else
            "Left as it is: it is saved for you to post by hand, so nothing is booked anywhere. If it should not go out, "
            "do not post it."} for path, p in by_hand]
        if not a.confirm:
            print("PREVIEW. Nothing was changed.")
        for row in rows:
            print("  %s\n    %s" % (row["label"], row["say"]))
            for warning in row["warnings"]:
                print("    Check: %s" % warning)
        if not a.confirm and any(r["outcome"] == "would" for r in rows):
            print("To really do it, run this again with --confirm.")
        return 0 if all(r["outcome"] in ("would", "taken-back", "moved") for r in rows) else 1

    return _run(work)
