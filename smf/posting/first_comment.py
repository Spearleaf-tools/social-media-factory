"""first_comment.py - one first comment per platform, saved once and added to every new post there.

    factory.py first-comment --brand <id>                                          what is saved, and what lacks it
    factory.py first-comment --brand <id> --platform facebook --text "..."         check and preview; --confirm saves
    factory.py first-comment --brand <id> --platform facebook --clear --confirm    no more first comment there
    factory.py first-comment --brand <id> --booked [--limit 1] [--confirm]         posts that are already booked

The words live in the brand's settings (`accounts.first_comments`). `posts.new_post` puts them on a post
as it is made, so they are checked, shown and approved with it. Nothing here touches a post that exists,
except `--booked`.

A POST THAT IS ALREADY BOOKED
The first comment is part of what a person approves, so their yes to the booked post does not cover it, and
code never makes up a yes. So it takes two confirmed runs with the review page in between:
  1. the first puts a NEW VERSION on the review page: the same post with the comment, in a file of its own
     under Output/batches/first-comments. The booking is not touched, and goes out as it is if nobody answers.
  2. once a person has approved that version there, the next run replaces the booking. change.py does that part
     with its own order of work: every check first, then the old booking off, then the approved version on,
     at the same time. If the run dies in between, the approval is in the posting record, so the next results
     check puts the approved version in the batch and the next run here books it.
"""
from __future__ import annotations

import dataclasses
import os
import re
import time
from datetime import datetime, timezone

from smf import brands
from smf.posting import accounts as A
from smf.posting import change as CH
from smf.posting import results as R
from smf.posting import send as SEND
from smf.posting import state as S
from smf.posting.ledger import LedgerError, Ledger, operation_key
from smf.posting.provider import ProviderError
from smf.studio import claims, contract, grounding, journal
from smf.studio import posts as P
from smf.studio.files import StudioError
from smf.studio.links import tag_comment, untagged
from smf.studio.lint import Rules
from smf.studio.review.store import batch_lock

SAVED_LOG = "first-comments.jsonl"       # every wording that was ever saved, so an old one can be told from a person's own
LINK = re.compile(r"https?://|www\.|\b[\w-]+\.[a-z]{2,}/|\b[\w-]+\.(?:com|org|net|co|io|shop|info|biz)\b", re.I)
NO_TAP = ("instagram", "tiktok")
APPROVED, WAITING, NEW, DECLINED = "approved", "waiting", "new", "declined"
PLAIN = (SEND.SendError, ProviderError, LedgerError, S.StateError, R.ResultsError)


# ----------------------------------------------------------------------------- the words
def saved(brand):
    """{platform: words} as the settings have them."""
    kept = (brand.data.get("accounts") or {}).get("first_comments") or {}
    return {p: str(words).strip() for p, words in sorted(kept.items()) if str(words or "").strip()}


def check_words(brand, platform, words):
    """(problems, warnings, facts are the brand's own). The checks a post meets, on the comment alone."""
    problem = P.first_comment_problem(platform, words)
    if problem:
        return [problem[:1].upper() + problem[1:] + "."], [], False
    probe = P.Post(id="first-comment", brand=brand.id, identity=brand.identities[0], platform=platform, text="",
                   first_comment=words)
    findings = probe.lint(Rules.for_brand(brand))
    said = {s: [f.detail + (" (\"%s\")" % f.excerpt if f.excerpt else "") for f in findings if f.severity == s]
            for s in ("ERROR", "WARN")}
    problems, warnings = said["ERROR"], said["WARN"]
    problems += ["It repeats words from a private journal entry (%s)." % e for e in journal.private_overlap(brand, words)]
    problems += ["It names '%s', which is another brand set up on this computer." % n
                 for n in contract.other_brand_names(brand, words)]
    held = claims.hold(brand, words)
    problems += [held[:1].upper() + held[1:] + "."] if held else []
    ground = grounding.ground_draft(words, brand)
    problems += [ground["explanation"]] if ground["ungrounded"] else []
    unsure = ground["unconfirmed"] + grounding.check_wording(words, brand)["unconfirmed"]
    if platform in NO_TAP and LINK.search(words):
        warnings.append("A link in a comment on %s cannot be tapped. People would have to type it, so a short address or "
                        "\"link in our profile\" works better there." % platform)
    if platform == "tiktok":
        warnings.append("The scheduling service only adds first comments on TikTok for professional accounts.")
    if platform not in {t["platform"] for t in brand.targets()}:
        warnings.append("%s has no %s account linked yet, so nothing uses this until it has." % (brand.name, platform))
    return problems, warnings + unsure, not (ground["ungrounded"] or unsure)


def save(brand, platform, words):
    """Into the brand's settings, through the same validation as every other change. "" takes it out."""
    updated = brands.update(brand.id, {"accounts": {"first_comments": {platform: words}}})
    brands.sync(updated)
    if words:
        S.append_lines(os.path.join(brand.state_dir, SAVED_LOG),
                       [{"at": time.strftime("%Y-%m-%d %H:%M:%S"), "brand": brand.id, "platform": platform, "text": words}])
    return updated


# ----------------------------------------------------------------------------- what is booked (this computer only)
def survey(brand):
    """{"lacking": [(key, send, post, words)], "again": [(key, send, post)], "left": [(label, why)]}. `again`: taken
    off for its comment and never booked again. Reads only this computer, and says when that is not enough."""
    out, standing_words = {"lacking": [], "again": [], "left": []}, saved(brand)
    rows, _bad = S.read_lines(os.path.join(brand.state_dir, SAVED_LOG))
    ours = {(r.get("platform"), r.get("text")) for r in rows}
    now = datetime.now(timezone.utc)
    for key, op in sorted(Ledger(brand).all().items(), key=lambda item: item[1].get("scheduled_time_iso") or ""):
        words, before = standing_words.get(op["platform"]), (op.get("history") or [{}])[-1]
        stranded = op["state"] == "withdrawn" and op.get("withdraw_new") or op["state"] == "failed" and before.get("withdraw_new")
        booked = op["state"] in CH.BOOKED and words and CH._when(op) > now
        if not (stranded or booked):
            continue
        try:
            post = CH._in_batch(brand, op)[1]
        except (OSError, ValueError, TypeError):
            post = None
        if post is None or operation_key(post) != key:
            if booked:
                out["left"].append((CH._label(brand, op), "its batch does not have it as it was sent, so what it says there "
                                                          "is not known"))
        elif stranded:
            if post.status == "approved" or (post.status == "scheduled" and not op.get("withdraw_finished")):
                out["again"].append((key, op, post))
        elif untagged(post.first_comment).strip() == words or P.first_comment_problem(post.platform, words, post.media_type):
            continue
        elif post.youtube:
            out["left"].append((CH._label(brand, op), "a long video keeps what was approved with it. Change it on YouTube"))
        elif post.first_comment.strip() and (post.platform, untagged(post.first_comment).strip()) not in ours:
            out["left"].append((CH._label(brand, op), "it has a first comment of its own"))
        else:
            out["lacking"].append((key, op, post, words))
    return out


# ----------------------------------------------------------------------------- the new versions, waiting for a yes
def _versions(brand, op):
    """(path, posts, meta) of the new versions for the batch a send came from."""
    path = brand.path("Output", "batches", P.NEW_VERSIONS, op["batch"])
    posts, meta = P.load_batch(path, brand.id) if os.path.isfile(path) else ([], {})
    return path, posts, meta


def _version(brand, key, op, words):
    """(where it stands, the version). A version made for another booking or other saved words does not count."""
    _path, posts, meta = _versions(brand, op)
    new = next((p for p in posts if p.id == op["post_id"]), None)
    if new is None or new.status == "scheduled" or (meta.get("offered") or {}).get(new.id) != [key, words]:
        return NEW, None
    if new.status == "rejected" or (new.status == "approved" and not new.first_comment.strip()):
        return DECLINED, new
    return (APPROVED if new.status == "approved" else WAITING), new


def _offer(brand, key, op, post, words):
    """Put the new version on the review page. The booked post and its batch are not touched."""
    new = dataclasses.replace(post, first_comment=tag_comment(brand, post, words)[0], status="lint_pass", approved_at="", approved_text_sha="",
                              provider_post_id="", feedback="", facts_check=dict(post.facts_check or {}))
    stale = new.facts_check.get("words_sha") not in (None, "", P.publishable_sha(post))
    if post.sourcing == "passed" and not stale and check_words(brand, post.platform, words)[2]:
        new.facts_check.update(words="passed", words_sha=P.publishable_sha(new))      # both halves were checked
    else:
        new.facts_check.update(words="unverified", words_sha="")
    P.check_batch([new], brand)
    os.makedirs(brand.path("Output", "batches", P.NEW_VERSIONS), exist_ok=True)
    with batch_lock(brand.path("Output", "batches", P.NEW_VERSIONS, op["batch"])):
        path, posts, meta = _versions(brand, op)
        new.rev = max([p.rev for p in posts if p.id == new.id] or [0]) + 1
        meta["kind"], meta["offered"] = "first-comments", dict(meta.get("offered") or {}, **{new.id: [key, words]})
        P.save_batch([p for p in posts if p.id != new.id] + [new], path, meta)


def _approved_version(brand, key, op, words):
    def read():
        where, new = _version(brand, key, op, words)
        if where != APPROVED:
            raise CH.ChangeError("its new version is not approved on the review page")
        return new
    return read


# ----------------------------------------------------------------------------- a run over booked posts
def _still_as_booked(brand, provider, op, post):
    CH._check(brand, provider, op)
    if P.approval_state(post) != "current":
        raise CH.ChangeError("a picture, a video or its words changed on this computer after it was booked")
    CH._look(brand, provider, op, Ledger(brand).all(), post.first_comment)


def _one(brand, provider, key, op, post, words, where, confirm):
    """(outcome, sentence) for one booked post that lacks the saved comment."""
    if where == APPROVED:
        row = CH.change_posts(brand, provider, [(key, op)], confirm,
                              approved_version=_approved_version(brand, key, op, words))[0]
        return row["outcome"], row["say"]
    try:
        _still_as_booked(brand, provider, op, post)
        if where == WAITING:
            return WAITING, "Its new version is waiting for a yes on the review page. The booking stands as it is."
        if confirm:
            _offer(brand, key, op, post, words)
    except PLAIN as e:
        return "refused", "Left as it is: %s." % str(e).rstrip(".")
    return ("offered", "Its new version is on the review page now. The booking stands until a person approves that one.") \
        if confirm else ("would", "Would go on the review page with the comment first, because nobody has approved it yet.")


def _finish_version(brand, key):
    """Lock the version that is now booked, so the review page does not go on offering it."""
    op = Ledger(brand).get(key)
    path, posts, _meta = _versions(brand, op)
    for new in posts:
        if new.id == op["post_id"] and operation_key(new) == key:
            SEND._save_post_outcome(brand, path, new, lambda p: SEND._mark_scheduled(p, op["provider_post_id"]))


def run_booked(brand, provider, confirm=False, limit=None):
    """{"rows": [{"label", "outcome", "say"}], "left": [(label, why)], "more": how many were not reached,
    "review": [batches to open on the review page]}. The posts a person has approved come first. Stops at
    the first one that is off the calendar and not certainly back on, so one fault never empties a week."""
    if confirm:
        if SEND.can_write(provider) is False:
            raise CH.ChangeError("This run was set up as a preview, so it may not change anything.")
        R.heal_batches(brand)                           # puts an interrupted one's approved version in its batch
    found = survey(brand)
    out, todo = {"rows": [], "left": found["left"], "more": 0, "review": []}, []
    for key, op, post in found["again"]:
        todo.append((0, key, op, post, "", ""))
    for key, op, post, words in found["lacking"]:
        where, _new = _version(brand, key, op, words)
        if where == DECLINED:
            out["left"].append((CH._label(brand, op), "the comment was turned down for this post"))
        else:
            todo.append(((APPROVED, WAITING, NEW).index(where) + 1, key, op, post, words, where))
    todo.sort(key=lambda t: t[0])                       # a steady sort: by time within each group
    counted = 0
    for i, (_order, key, op, post, words, where) in enumerate(todo):
        if limit is not None and counted >= limit:
            out["more"] = len(todo) - i
            break
        if where:
            outcome, say = _one(brand, provider, key, op, post, words, where, confirm)
        elif confirm:
            outcome, say = CH._book_again(brand, provider, op, (post.scheduled_time_local, post.scheduled_time_iso), post,
                                          CH.WITH_NEW_VERSION)
        else:
            outcome, say = "would", "It is off the calendar and approved with its first comment. Would be booked again."
        out["rows"].append({"post_id": op["post_id"], "label": CH._label(brand, op), "outcome": outcome, "say": say})
        counted += outcome != "refused"
        if outcome == "changed":
            _finish_version(brand, key)
        if outcome in (WAITING, "offered"):
            out["review"] = sorted(set(out["review"]) | {"%s/%s" % (P.NEW_VERSIONS, op["batch"])})
        if outcome in ("unclear", "half-done"):
            out["more"] = len(todo) - i - 1
            break
    return out


# ----------------------------------------------------------------------------- the command
def _show(brand):
    words = saved(brand)
    print("The first comment %s puts on every new post:" % brand.name if words else
          "%s has no first comment saved. It can have one for each of: %s." % (brand.name, ", ".join(sorted(P.FIRST_COMMENT_MAX))))
    for platform, text in words.items():
        print("  %s: \"%s\"" % (platform, text))
        problem = P.first_comment_problem(platform, text)
        if problem:
            print("    NOT USED: %s." % problem)
    found = survey(brand)
    if words:
        print("Booked posts without it, from this computer's record: %d." % len(found["lacking"]))
    _left(found["left"])
    if found["again"]:
        print("%d post(s) came off the calendar for their first comment and are NOT booked again yet. Preview that with "
              "--booked." % len(found["again"]))
    elif found["lacking"]:
        print("To see which would change, run this with --booked.")
    return 0


def _left(rows):
    if rows:
        print("Left as they are:")
        for label, why in rows:
            print("  %s\n    %s." % (label, why))


def _set(brand, platform, text, clear, confirm):
    if clear:
        old = saved(brand).get(platform)
        if not old:
            print("Nothing is saved for %s." % platform)
            return 0
        print("%s for %s: \"%s\"" % ("Removed" if confirm else "This would be removed", platform, old))
        if confirm:
            save(brand, platform, "")
        print("New posts there get no first comment. Posts that already have it keep it." if confirm else
              "Nothing was changed. Run this again with --confirm to remove it.")
        return 0
    words = (text or "").strip()
    if not words:
        raise SEND.SendError("There are no words to save. To take a first comment away, use --clear.")
    problems, warnings, _own = check_words(brand, platform, words)
    print("The first comment for every new %s post by %s:\n  \"%s\"" % (platform, brand.name, words))
    for title, lines in (("To fix first:", problems), ("Worth a look:", warnings)):
        if lines:
            print("\n".join([title] + ["  - " + line for line in lines]))
    if problems:
        print("Nothing was saved.")
        return 1
    if not confirm:
        print("Nothing was saved. When the person says yes to these words, run this again with --confirm.")
        return 0
    save(brand, platform, words)
    print("Saved. Every new %s post gets it, and shows it on the review page before anyone approves it. Posts that already "
          "exist are not changed: --booked is for the ones already scheduled." % platform)
    return 0


def _booked(brand, confirm, limit):
    if not saved(brand) and not survey(brand)["again"]:
        raise SEND.SendError("No first comment is saved for %s, so there is nothing to add." % brand.name)
    report = run_booked(brand, A.open_provider(brand, allow_writes=confirm), confirm, limit)
    if not confirm:
        print("PREVIEW. Nothing was changed.")
    if not report["rows"]:
        print("No booked post needs its first comment changed.")
    for row in report["rows"]:
        print("  %s\n    %s" % (row["label"], row["say"]))
    if report["more"]:
        print("%d more were not looked at in this run." % report["more"])
    _left(report["left"])
    unclear = len(Ledger(brand).unresolved())
    if unclear:
        print("%d earlier send(s) or pull-back(s) never got a clear answer, so they were left alone. Run a results check." % unclear)
    if report["review"]:
        print("The person approves them here: factory.py review --brand %s %s" % (
            brand.id, " ".join('"%s"' % name for name in report["review"])))
        print("Then run this again: only what they approved is changed on the calendar.")
    if not confirm and any(r["outcome"] == "would" for r in report["rows"]):
        print("To really do it, run this again with --confirm.")
    return 0 if all(r["outcome"] in ("would", "changed", "offered", WAITING) for r in report["rows"]) else 1


def cli_first_comment(args):
    from smf.posting.posting_cli import _parser, _run
    ap = _parser("first-comment", "One first comment per platform, added to every new post. A preview unless --confirm is given.")
    ap.add_argument("--platform", type=str.lower, help="which platform: " + ", ".join(sorted(P.FIRST_COMMENT_MAX)))
    what = ap.add_mutually_exclusive_group()
    what.add_argument("--text", help="with --platform: the words, exactly as they should appear")
    what.add_argument("--clear", action="store_true", help="with --platform: no first comment there any more")
    what.add_argument("--booked", action="store_true", help="put it on posts that are already booked, once a person approved each")
    ap.add_argument("--limit", type=int, help="with --booked: only this many posts")
    ap.add_argument("--confirm", action="store_true", help="really do it")
    a = ap.parse_args(args)

    def work():
        brand = brands.load(a.brand)
        if a.booked:
            if a.platform:
                raise SEND.SendError("--booked looks at every platform with a saved first comment. Leave --platform out.")
            if a.limit is not None and a.limit < 1:
                raise SEND.SendError("--limit is a whole number from 1.")
            return _booked(brand, a.confirm, a.limit)
        if a.limit is not None:
            raise SEND.SendError("--limit goes with --booked.")
        if a.platform and (a.clear or a.text is not None):
            return _set(brand, a.platform, a.text, a.clear, a.confirm)
        if a.platform or a.clear or a.text is not None or a.confirm:
            raise SEND.SendError("Name the platform with --platform, and give its words with --text or remove it with --clear.")
        return _show(brand)

    def plainly():
        try:
            return work()
        except StudioError as e:
            print(str(e))
            return 1

    return _run(plainly)
