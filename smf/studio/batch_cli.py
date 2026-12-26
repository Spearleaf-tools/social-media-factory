"""batch_cli.py - from a checked draft to a batch someone can review.

    python factory.py posts add      --brand B --batch week-1 --identity person --platform linkedin --draft draft.txt
                                     [--run R --topic T] [--shape S] [--media a.png b.png] [--thread t.txt]
                                     [--alt-text "..."] [--first-comment "..."] [--link URL] [--lane evergreen]
                                     [--replaces <post id>]
    python factory.py posts attach   --brand B --batch week-1 --id <post id> --media 1.png 2.png [--replace]
    python factory.py posts check    --brand B --batch week-1
    python factory.py posts schedule --brand B --batch week-1 [--start 2026-10-05] [--days 7]
    python factory.py posts list     --brand B [--batch week-1]

A batch lives in the brand's Output/batches/ folder. `add` runs the full draft check first
(rules, facts, repeats, takeaway) and records the verdict on the post: sourcing is `passed`,
`unverified` or `blocked`, never assumed. The check reads every field that would publish
together, the first comment and the alt text included, so a claim cannot arrive in one of them
after the caption has been cleared. A draft with problems is refused with the reasons; use
--allow-problems to file it as a draft anyway so it can be fixed on the review page.
`--replaces` puts the new words in the place of a post that is in the batch: it keeps its id, its day and,
unless new ones are given, its pictures, link and first comment, and it needs a new yes.

`attach` adds pictures after the ones a post has; with `--replace` they take their place. A post that was
sent back for a new picture comes back for a yes. It reads what the Factory recorded about the words drawn INSIDE each picture. A picture
claim its files cannot confirm makes the whole post unverified, because a reader does not care
which part of a post a number was written on.

Pictures are also looked at together (smf/studio/render/referee.py). `add` and `attach` refuse a
first picture that is almost the same as another post's in the same batch, for the same identity
and platform, and print anything else worth knowing about how alike the batch looks. `check`
reports it for the whole batch.

Someone may press Approve or Turn down on the review page while one of these runs, and another run may
file a post. So every change goes through `_change`: the slow work holds nothing, and the save happens
under the lock every writer of a batch takes, only if the file is still the one that was read.
Nothing here sends anything anywhere.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from contextlib import nullcontext
from datetime import datetime
from zoneinfo import ZoneInfo

from smf import brands
from smf.studio import posts as P


def _batch_path(brand, name):
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,60}$", name or ""):
        raise brands.BrandError("a batch name is short and simple, for example week-1")
    if not name.endswith(".json"):
        name += ".json"
    path = brand.path("Output", "batches", name)
    if os.path.isfile(path):                                    # Mac and Windows open Week-1 for week-1: use its own spelling
        folder = os.path.dirname(path)
        names = os.listdir(folder)
        name = name if name in names else next((n for n in names if n.lower() == name.lower()), name)
        path = os.path.join(folder, name)
    return path


def _load(brand, name, new=False):
    """(path, posts, meta). A batch that is not there is refused, unless `new` says this may be the first post of one."""
    path = _batch_path(brand, name)
    if os.path.isfile(path):
        posts, meta = P.load_batch(path, brand.id)
    elif new:
        posts, meta = [], {"created": time.strftime("%Y-%m-%d %H:%M:%S")}
    else:
        from smf.studio.review_cli import all_batches
        raise brands.BrandError("%s has no batch called '%s'. Its batches: %s." % (
            brand.name, name, ", ".join(os.path.basename(p)[:-5] for p in all_batches(brand)) or "none yet"))
    return path, posts, meta


def _bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None


def _change(brand, name, work, new=False):
    """Read the batch, let `work(path, posts)` change the posts, and save. The work holds no lock, so nobody waits for it.
    If anyone saved the batch meanwhile, it starts again from what they saved, the last time holding the lock throughout.
    `work` returns (its answer, lines for the history file) and must be safe to run again on a fresh copy."""
    from smf.studio.review.store import append_history, batch_lock
    path = _batch_path(brand, name)
    if new:
        os.makedirs(os.path.dirname(path), exist_ok=True)
    for hold in (False, False, True):
        with batch_lock(path) if hold else nullcontext():
            before = _bytes(path)
            path, posts, meta = _load(brand, name, new)
            answer, lines = work(path, posts)
            with nullcontext() if hold else batch_lock(path):
                if _bytes(path) == before:
                    P.save_batch(posts, path, meta)
                    for line in lines:
                        append_history(path, line)
                    return answer
    raise brands.BrandError("The batch '%s' kept changing while this ran, so nothing was saved. Try again in a moment." % name)


def _line(post, action, note, **more):
    from smf.studio.review.store import now_iso
    return dict({"post_id": post.id, "at": now_iso(), "action": action, "actor": "posts", "note": note, "rev": post.rev}, **more)


def _find(posts, batch, post_id):
    hit = next((p for p in posts if p.id == post_id), None)
    if hit is None:
        raise brands.BrandError("the batch '%s' has no post with the id %s" % (batch, post_id))
    return hit


def _in_flight(brand, path, posts):
    """{post id: what the posting record says stands in its way} (see ledger.standing), for the posts it says it of.
    A send belongs to the post it was made for: one with the same words, files and time is another post, and may be
    changed or given another time. A send still refuses it as it is."""
    from smf.posting.ledger import Ledger, standing
    record = Ledger(brand).all()

    def its_own(p):
        return {k: op for k, op in record.items() if op.get("post_id") in (None, "", p.id)}

    codes = {p.id: standing(its_own(p), p, os.path.basename(path))[0] for p in posts}
    return {pid: code for pid, code in codes.items() if code}


def _media(brand, paths):
    """Store media as paths relative to the brand folder when they are inside it. A file that
    does not exist is refused now, not at posting time, and so is one that belongs to another brand."""
    from smf.studio.review.store import other_brand_of
    out = []
    home = os.path.abspath(brand.home) + os.sep
    for m in paths or []:
        full = os.path.abspath(m if os.path.isabs(m) else os.path.join(os.getcwd(), m))
        if not os.path.isfile(full):
            alt = brand.path(*m.replace("\\", "/").split("/"))
            if os.path.isfile(alt):
                full = os.path.abspath(alt)
            else:
                raise brands.BrandError("that picture or video could not be found: %s" % os.path.basename(m))
        other = other_brand_of(brand, full)
        if other:
            raise brands.BrandError("'%s' is in the folder of another brand (%s), so it does not go on a post for %s. Nothing was "
                                    "saved. Use a picture of %s's own." % (os.path.basename(m), other, brand.name, brand.name))
        out.append(full[len(home):].replace(os.sep, "/") if full.startswith(home) else full)
    return out


def _read(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return f.read().strip()
    except UnicodeDecodeError:
        raise brands.BrandError("'%s' is not saved as UTF-8 text, so some of its letters cannot be read. Nothing was added. "
                                "Save it again as UTF-8, then add it." % os.path.basename(path))


def _ids_in_use(brand):
    """The id of every post in any of the brand's batches that can be read."""
    from smf.studio.review_cli import all_batches
    found = set()
    for path in all_batches(brand):
        try:
            found |= {p.id for p in P.load_batch(path, brand.id)[0]}
        except (OSError, ValueError, TypeError, AttributeError):
            pass                                            # damaged: Home and the review page say so
    return found


def _replaceable(brand, a, path, posts):
    """The post `--replaces` names, when new words may take its place."""
    from smf.studio.review.store import IN_FLIGHT
    old = _find(posts, a.batch, a.replaces)
    if (old.identity, old.platform) != (a.identity, a.platform):
        raise brands.BrandError("%s is for %s on %s. Only a post for the same account can take its place; add this one without "
                                "--replaces." % (old.id, old.identity, old.platform))
    if old.youtube:
        raise brands.BrandError("That is a long YouTube video. Change its words where the video is prepared (factory.py youtube).")
    if old.status in ("scheduled", "posted", "exported"):
        raise brands.BrandError("that post has already gone out or been exported, so it is not changed")
    if old.status == "approved" and P.approval_is_current(old):
        raise brands.BrandError("That post is approved, so its words are not replaced behind their back. Ask them to press Ask for "
                                "a remake on the review page first.")
    code = _in_flight(brand, path, [old]).get(old.id)
    if code:
        raise brands.BrandError(IN_FLIGHT[code])
    return old


def _new_id(brand, platform, identity, text, existing):
    base = hashlib.sha256(("%s|%s|%s|%s" % (brand.id, identity, platform, text)).encode("utf-8")).hexdigest()[:8]
    pid, n = "%s-%s" % (platform[:2], base), 1
    while pid in existing:
        n += 1
        pid = "%s-%s-%d" % (platform[:2], base, n)
    return pid


def cmd_add(a, brand):
    from smf.studio import contract, dedup, links, topics as topics_mod
    from smf.studio.review.store import REPLACEABLE, REPLACED, before_state
    a.platform = a.platform.strip().lower()
    text = _read(a.draft)
    thread = [seg.strip() for seg in re.split(r"\n\s*---+\s*\n", _read(a.thread)) if seg.strip()] if a.thread else []
    topic = topics_mod.get_topic(brand, a.run, a.topic) if (a.run and a.topic) else {}
    if (a.run or a.topic) and not topic:
        raise brands.BrandError("name both the run and the topic, or neither")
    old = _replaceable(brand, a, *_load(brand, a.batch)[:2]) if a.replaces else None
    was = lambda name, blank="": getattr(old, name) if old else blank      # what is not given stays as it was
    media = _media(brand, a.media) or list(was("media_paths", []))
    pid = old.id if old else _new_id(brand, a.platform, a.identity, text, _ids_in_use(brand))
    alt_text = a.alt_text if a.alt_text is not None else "" if a.media else was("alt_text")
    link = a.link if a.link is not None else links.untagged(was("link"))
    media_type = a.media_type or was("media_type")
    proof_ids = list(topic.get("proof_ids") or []) if topic else list(was("proof_ids", []))
    comment = a.first_comment if a.first_comment is not None else links.untagged(old.first_comment) if old \
        else P.standing_comment(brand, a.platform, media_type)
    wrong = P.first_comment_problem(a.platform, comment, media_type) if comment and a.platform in P.FIRST_COMMENT_MAX else ""
    if wrong and not a.allow_problems:
        raise brands.BrandError("Not added: %s. Change the first comment or leave it out." % wrong)
    report = contract.validate_draft(text, brand, a.identity, a.platform, topic, thread=thread, post_id=pid,
                                     first_comment=comment, alt_text=alt_text, link=link, proof_ids=proof_ids)
    print(contract.format_report(report))
    if comment and a.first_comment is None and not old:
        print("\nIts first comment is the one saved for every %s post: \"%s\"" % (a.platform, comment))
    if not report["ok"] and not a.allow_problems:
        print("\nNot added. Fix the draft and add it again, or use --allow-problems to file it as a draft to fix later.")
        return 1

    def work(path, posts):
        post = P.new_post(brand, id=pid, identity=a.identity, platform=a.platform, text=text, media_paths=list(media),
                          thread=list(thread), topic_id=(topic.get("id") or a.topic or was("topic_id")), shape=a.shape or was("shape"),
                          source_ref=(topic.get("source_ref") or "") if topic else was("source_ref"),
                          pillar=topic.get("pillar", "") if topic else was("pillar"),
                          lane=a.lane or (topic.get("lane") if topic else "") or was("lane", "evergreen"),
                          proof_ids=list(proof_ids), alt_text=alt_text, first_comment=comment, link=link, media_type=media_type)
        lines = []
        if old:
            now = _replaceable(brand, a, path, posts)
            if now.rev != old.rev or now.media_paths != old.media_paths:
                raise brands.BrandError("That post was changed while the new words were being checked. Nothing was saved. Run it again.")
            post.rev = now.rev + 1
            # Its day as it is now: planning may have given the old one to another post while these words were checked.
            post.drip_day, post.scheduled_time_local, post.scheduled_time_iso, post.chosen_day = \
                now.drip_day, now.scheduled_time_local, now.scheduled_time_iso, now.chosen_day
            lines = [_line(post, REPLACED, "new words in its place", prev=before_state(now, REPLACEABLE))]
            posts[posts.index(now)] = post
        elif pid in {p.id for p in posts}:
            raise brands.BrandError("This same post was just added to the batch '%s'. It was not added twice." % a.batch)
        else:
            posts.append(post)
        contract.apply_to_post(post, report)
        said = links.tag_post(brand, post) + _fold_in_picture_claims(brand, post) + _referee(brand, a.batch, posts, post)
        P.check_batch(posts, brand)
        return (post, said), lines

    post, said = _change(brand, a.batch, work, new=not old)
    for line in said:
        print(line)
    try:
        dedup.record(brand, post)
    except Exception:                                   # the library is a convenience; never lose a post over it
        pass
    if old:
        print("\nThe new words are in the place of the old ones, still %s in the batch '%s' (%s, sourcing: %s). They need a yes "
              "on the review page." % (pid, a.batch, post.status.replace("_", " "), post.sourcing))
    else:
        print("\nAdded to the batch '%s' as %s (%s, sourcing: %s)." % (a.batch, pid, post.status.replace("_", " "), post.sourcing))
    return 0


NOT_OURS = ("The words inside %s were not checked, because it was not drawn here. Read them yourself before this "
            "goes out.")


def _picture_report(brand, rel):
    """What the Factory recorded about the picture at `rel`, or None when it drew no such picture.
    The record sits beside the file, so a picture that was moved or made elsewhere has none."""
    from smf.studio.render import REPORT_NAME
    full = rel if os.path.isabs(rel) else brand.path(*rel.replace("\\", "/").split("/"))
    beside = os.path.join(os.path.dirname(full), REPORT_NAME)
    if not os.path.isfile(beside):
        return None
    try:
        with open(beside, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("brand") != brand.id:
        return None
    name = os.path.basename(full)
    claims = data.get("picture_claims") or []
    if name == data.get("pdf"):                             # the PDF is the slides bound together: their words are its words
        parts = [e for e in claims if e.get("file") in (data.get("files") or [])]
        return {"file": name, "texts": [t for e in parts for t in e.get("texts") or []], "parts": parts} if parts else None
    return next((e for e in claims if e.get("file") == name), None)


def _fold_in_picture_claims(brand, post):
    """Check the words drawn inside this post's pictures and fold the answer into its sourcing.

    A reader does not care which part of a post a claim was written on, so an unconfirmed claim
    in a picture leaves the whole post unverified. The claims are checked again here, against the
    brand's files as they stand now, so adding the missing fact and attaching again is enough."""
    from smf.studio import grounding
    notes, verdict, corpus = [], "passed", None
    for rel in post.media_paths:
        entry = _picture_report(brand, rel)
        if entry is None:
            notes.append(NOT_OURS % os.path.basename(str(rel)))
            continue
        if corpus is None:                                  # only read the brand's files if a picture claims something
            corpus = grounding.build_corpus(brand, post.proof_ids)
        for part in entry.get("parts") or [entry]:
            for claim in grounding.check_drawn_text(brand, part.get("texts") or [], source=part.get("source") or "",
                                                    proof_ids=post.proof_ids, corpus=corpus):
                if not claim["confirmed"]:
                    verdict = "unverified"
                    notes.append("%s shows \"%s\", and nothing in %s's files confirms it. Record the fact with its "
                                 "source, or change the picture."
                                 % (part.get("slide") or os.path.basename(str(rel)), claim["phrase"], brand.name))
    post.facts_check = dict(post.facts_check or {}, pictures=verdict, picture_notes=notes,
                            media=list(post.media_paths))
    P.settle_sourcing(post)
    return notes


def _referee(brand, batch, posts, post):
    """What the picture referee says about `post` among the batch's `posts`, as lines to print.
    A first picture that is almost the same as another post's stops here, before anything is saved.
    How much of the batch is in one format is left to `check`: a batch still being put together
    is not yet a mix to judge."""
    from smf.studio.render import referee
    found = referee.judge_batch(brand, batch, posts)
    mine = lambda key: [f["text"] for f in found[key]
                        if (post.id in f["posts"] or not f["posts"]) and f["kind"] != "share"]
    if mine("must_fix"):
        raise brands.BrandError("Not saved. " + " ".join(mine("must_fix")))
    return mine("notes") + mine("not_compared")


def cmd_attach(a, brand):
    from smf.studio.review.store import ATTACHED, IN_FLIGHT

    def work(path, posts):
        post, said = _find(posts, a.batch, a.id), []
        if post.status in ("scheduled", "posted", "exported"):
            raise brands.BrandError("that post has already gone out or been exported, so it is not changed")
        code = _in_flight(brand, path, [post]).get(post.id)
        if code and code != "sent-before":
            raise brands.BrandError(IN_FLIGHT[code])
        had = [] if a.replace else post.media_paths
        post.media_paths = had + _media(brand, a.media)
        if post.approved_at and not P.approval_is_current(post):
            post.approved_at, post.approved_text_sha, post.status = "", "", "lint_pass"
            said.append("The pictures changed after it was approved, so it needs approving again.")
        if post.status == "regen_queued" and post.feedback.startswith("[image]"):
            post.status, post.feedback = "lint_pass", ""        # check_batch settles which of the two it is
            said.append("This is the new picture they asked for, so the post is back on the review page for a yes.")
        elif post.status == "regen_queued":
            said.append("They asked for new words on this post, so it still waits for those (posts add --replaces %s)." % post.id)
        if had:
            said.append("Added after the %d it already had. If this is a new version of one of them, run it again with --replace "
                        "and every picture the post should have." % len(had))
        post.rev += 1                                           # a page that is open must show the new pictures first
        notes = _fold_in_picture_claims(brand, post) + _referee(brand, a.batch, posts, post)
        P.check_batch(posts, brand)
        return (post, said, notes), [_line(post, ATTACHED, "pictures replaced" if a.replace else "pictures added")]

    post, said, notes = _change(brand, a.batch, work)
    for line in said:
        print(line)
    print("%s now has %d picture(s) or video(s)." % (post.id, len(post.media_paths)))
    for line in notes:
        print("  " + line)
    if post.sourcing != "passed":
        print("The post is marked %s until that is sorted out." % post.sourcing)
    return 0


def cmd_check(a, brand):
    rep, posts = _change(brand, a.batch, lambda _path, posts: ((P.check_batch(posts, brand), posts), []))
    print("%d posts: %d ready for review, %d need fixing." % (rep["total"], rep["clean"], rep["blocked"]))
    for p in posts:
        for e in p.lint_errors:
            print("  %s (%s/%s): %s" % (p.id, p.identity, p.platform, e))
    from smf.studio.render import referee
    found = referee.judge_batch(brand, a.batch, posts)
    if found["compared"] or found["not_compared"]:
        print("Pictures: the first picture of %d post(s) was compared with the others and with earlier batches."
              % found["compared"])
    for title, key in (("Fix before review:", "must_fix"), ("Not compared:", "not_compared"), ("Worth knowing:", "notes")):
        if found[key]:
            print(title)
            for f in found[key]:
                print("  - " + f["text"])
    return 0 if not rep["blocked"] and not found["must_fix"] else 1


def _first_day(brand, text):
    if not text:
        return None
    try:
        day = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise brands.BrandError("Write the first day as year, month, day, for example 2030-01-31.")
    today = P.today_for(brand)
    if day < today:
        raise brands.BrandError("%s has already passed: it is %s for %s. Nothing was planned. Pick a later first day."
                                % (text, today, brand.name))
    return day.strftime("%Y-%m-%d")


def _already_booked(brand, path, staying):
    """(taken, busy) for assign_drip_slots: the posts of this batch that stay where they are, the brand's other batches,
    whether a person has said yes to them yet or not, and every send in the posting record. A short or a long video holds
    only its own minute: a feed that carries one every day still has room for a post."""
    from smf.posting.ledger import ACTIVE, Ledger
    from smf.posting.send import local_time
    from smf.studio.review_cli import all_batches
    held = [(p, p.topic_id) for p in staying]
    for other in all_batches(brand):
        if os.path.abspath(other) == os.path.abspath(path):
            continue
        try:
            held += [(p, "") for p in P.load_batch(other, brand.id)[0] if p.status not in P.NOT_GOING_OUT]
        except (OSError, ValueError, TypeError, AttributeError):
            pass                                                # damaged: what it had booked is still in the posting record
    taken, busy = [], []
    for p, topic in held:
        when = local_time(p, brand)                             # on the brand's clock as it is set now
        if when:
            busy.append((p.identity, p.platform, when))
            if p.shape not in ("short-video", "long-video"):
                taken.append((p.identity, p.platform, topic, when))
            elif topic:
                taken.append((p.identity, "", topic, when))         # its subject is taken that day, its account is not
    for op in Ledger(brand).all().values():
        if op.get("state") in ACTIVE and op.get("scheduled_time_iso"):
            when = datetime.fromisoformat(op["scheduled_time_iso"].replace("Z", "+00:00")).astimezone(ZoneInfo(brand.timezone))
            busy.append((op.get("identity"), op.get("platform"), when.strftime("%Y-%m-%d %H:%M")))
    return taken, busy


def cmd_schedule(a, brand):
    start = _first_day(brand, a.start)

    def work(path, posts):
        if not posts:
            raise brands.BrandError("the batch '%s' is empty" % a.batch)
        in_flight = _in_flight(brand, path, posts)
        idle = [p for p in posts if p.status in P.NOT_GOING_OUT and p.id not in in_flight]
        live = [p for p in posts if p not in idle]
        open_ones = [p for p in live if p.status not in ("scheduled", "posted", "exported") and p.id not in in_flight]
        chosen = [p for p in open_ones if p.chosen_day and not P.future_time_problem(p, 0)]
        movable = [p for p in open_ones if p not in chosen]
        lapsed = ["%s (%s)" % (p.id, p.scheduled_time_local) for p in movable if p.chosen_day]
        moving = {p.id for p in movable}
        taken, busy = _already_booked(brand, path, [p for p in live if p.id not in moving])
        cal = P.assign_drip_slots(movable, brand, start_date=start, days=a.days, taken=taken, busy=busy)
        P.assert_drip([p for p in live if p not in chosen])
        for p in movable:
            p.chosen_day = False
        for p in open_ones:
            if p.approved_at and not P.approval_is_current(p):
                p.approved_at, p.approved_text_sha, p.status = "", "", "lint_pass"
        gone = {(p.identity, p.platform, p.scheduled_time_local[:10]) for p in movable}
        for p in idle:
            if (p.identity, p.platform, p.scheduled_time_local[:10]) in gone:      # its old day went to another post
                p.drip_day, p.scheduled_time_local, p.scheduled_time_iso = -1, "", ""
        accounts = {(p.identity, p.platform) for p in movable}
        around = sorted({w[:10] for i, pf, _t, w in taken if (i, pf) in accounts and cal["calendar"]
                         and (start or str(P.today_for(brand))) <= w[:10] <= max(cal["calendar"])})
        waiting = [p.id for p in posts if p.status == "regen_queued"]
        unclear = [p.id for p in posts if p.id in in_flight and p.status not in ("scheduled", "posted", "exported", "rejected")]
        held = [p.id for p in idle if p.status == "blocked"]
        return (cal, around, waiting, unclear, held, ["%s (%s)" % (p.id, p.scheduled_time_local) for p in chosen], lapsed), []

    cal, around, waiting, unclear, held, chosen, lapsed = _change(brand, a.batch, work)
    from smf.posting import shorts
    shorts.follow_batch(brand, os.path.basename(_batch_path(brand, a.batch)))
    if unclear:
        print("Left as they were: %s. The posting record says an earlier send of them went out, or never got a clear answer. "
              "Run a results check (factory.py results --brand %s) before anything else." % (", ".join(unclear), brand.id))
    if waiting:
        print("Not planned yet, because they are being remade: %s. Plan again once they are back." % ", ".join(waiting))
    if held:
        print("Not planned, because they are held back: %s. Their note says why." % ", ".join(held))
    if chosen:
        print("Left on the day that was chosen for them: %s. To move one: factory.py change-post --brand %s --post <id> --move-to <day>."
              % (", ".join(chosen), brand.id))
    if lapsed:
        print("The day that was chosen for these has passed without them being booked, so they have a new one below. Tell the person: %s."
              % ", ".join(lapsed))
    if not cal["calendar"]:
        print("There was no other post to plan.")
        return 0
    print("Planned across %d day(s). One subject, one account per day; nothing repeats." % cal["span_days"])
    if around:
        print("Another post is already planned or booked on one of these accounts on %s, so this plan goes around it."
              % ", ".join(around))
    for day, entries in cal["calendar"].items():
        print("\n%s" % day)
        for e in entries:
            print("  %s  %-10s %-10s %s" % (e["time"], e["platform"], e["identity"], e["topic_id"] or e["id"]))
    if cal["overflow"]:
        print("\n%d post(s) fall after the %d-day window you asked for." % (len(cal["overflow"]), a.days))
    print("\nNothing has been sent. These are planned times only.")
    return 0


def cmd_list(a, brand):
    folder = brand.path("Output", "batches")
    names = [a.batch] if a.batch else sorted(f[:-5] for f in (os.listdir(folder) if os.path.isdir(folder) else [])
                                             if f.endswith(".json") and not f.startswith("."))
    if not names:
        print("No batches yet.")
        return 0
    for name in names:
        _path, posts, _meta = _load(brand, name)
        by = {}
        for p in posts:
            by[p.status] = by.get(p.status, 0) + 1
        print("%s: %d posts (%s)" % (name, len(posts), ", ".join("%d %s" % (n, s.replace("_", " ")) for s, n in sorted(by.items())) or "empty"))
        if a.batch:
            for p in posts:
                if p.status == "regen_queued" and p.feedback:
                    print("  %s, their note: %s" % (p.id, " ".join(p.feedback.split())))
                print("  %-14s %-9s %-10s %-10s %-16s %s" % (p.id, p.platform, p.identity, p.status, p.scheduled_time_local or "-",
                                                             (p.text or "").splitlines()[0][:60] if p.text else ""))
    return 0


def main(args):
    ap = argparse.ArgumentParser(prog="factory.py posts")
    sub = ap.add_subparsers(dest="action", required=True)
    add = sub.add_parser("add")
    attach = sub.add_parser("attach")
    check = sub.add_parser("check")
    schedule = sub.add_parser("schedule")
    lst = sub.add_parser("list")
    for p in (add, attach, check, schedule, lst):
        p.add_argument("--brand", required=True)
    for p in (add, attach, check, schedule):
        p.add_argument("--batch", required=True)
    lst.add_argument("--batch")
    add.add_argument("--identity", required=True)
    add.add_argument("--platform", required=True)
    add.add_argument("--draft", required=True, help="a text file holding the post")
    add.add_argument("--thread", help="a text file of the following tweets, separated by a line of ---")
    add.add_argument("--run")
    add.add_argument("--topic")
    add.add_argument("--shape")
    add.add_argument("--lane", choices=("evergreen", "news", "opinion"))
    add.add_argument("--media", nargs="*", default=[])
    add.add_argument("--media-type", choices=("reel", "story", "video"))
    add.add_argument("--alt-text")
    add.add_argument("--first-comment", help="left out, the one saved for that platform is used (factory.py first-comment); "
                                             "\"\" means none")
    add.add_argument("--link")
    add.add_argument("--replaces", metavar="POST_ID", help="put these words in the place of this post in the batch, for example "
                     "after a remake was asked for; it keeps its id and day, and needs a new yes")
    add.add_argument("--allow-problems", action="store_true")
    attach.add_argument("--id", required=True)
    attach.add_argument("--media", nargs="+", required=True)
    attach.add_argument("--replace", action="store_true", help="take the post's pictures off and put these in their place. Use it "
                        "for every redraw; without it these are added after the ones it has")
    schedule.add_argument("--start", help="first day, YYYY-MM-DD (default: tomorrow)")
    schedule.add_argument("--days", type=int)
    a = ap.parse_args(args)
    try:
        brand = brands.load(a.brand)
        if a.batch:
            a.batch = os.path.basename(_batch_path(brand, a.batch))[:-5]
        return {"add": cmd_add, "attach": cmd_attach, "check": cmd_check, "schedule": cmd_schedule,
                "list": cmd_list}[a.action](a, brand)
    except (brands.BrandError, ValueError, OSError, P.DripError) as e:
        print(str(e))
        return 1
    except Exception as e:                              # the writing engine's own plain errors
        if e.__class__.__name__.endswith("Error"):
            print(str(e))
            return 1
        raise
