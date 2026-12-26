"""calendar_view.py - what went out and what is booked for one brand, from what is saved on this computer.

Nothing here calls the scheduling service: its calendar is only seen as the last channel check saved it.
mission.py draws the calendar and counts the days left from `entries`. Reads only."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from smf.posting import channels as CH
from smf.posting import hand_posted as H
from smf.posting import overview as O
from smf.posting import past_posts as PAST
from smf.posting import results as R
from smf.posting.ledger import UNSETTLED, WITHDRAWING, _text_sha
from smf.posting.send import text_sha

# state -> the words on the page
SAYS = {"failed": "Did not go out", "unsure": "Not sure it went out", "out": "Went out",
        "due": "Booked, its time has passed", "booked": "Booked", "by-hand": "To post by hand"}
PLANNED = "Approved, not booked yet"                        # planned on this computer only, so it is in no record below
WAITING = "waiting for confirmation"
START = 80                                                  # the posting record and the saved calendar keep this much of a caption


def page_names(brand):
    """{identity id: the name people know it by}"""
    return {i["id"]: i.get("display_name") or i["id"] for i in brand.data.get("identities") or []}


def entries(brand, now):
    """(rows, sentences about what could not be read, what the saved calendar is from). A row is
    {day, when, platform, identity, page, text, title, state, note, source, over, caption, whole, piece}. Days and times are on the brand's clock.
    `over` marks a refused send that is history: the post went out since, was sent again, or no longer waits."""
    tz = ZoneInfo(brand.timezone)
    here = now.astimezone(tz).strftime("%Y-%m-%d %H:%M")
    rows, bad, by_id = [], [], {}
    names = page_names(brand)

    def add(when, platform, identity, text, state, source, note="", ref=None, title="", over=False, post=None, sha="", made_with=text_sha):
        if not when:
            return
        text = text or ""
        # The batch file holds the whole caption. Words changed since it was sent are not what went out, so it is shown only when
        # it still has the fingerprint of what was sent; otherwise, or in a record too old to have one, what the record kept is.
        # The two records make theirs differently (`made_with`): the posting record's counts line breaks, the by-hand one's does not.
        whole = post and (made_with(post.text) == sha if sha else post.text == text)
        caption = post.text if whole else text + ("…" if len(text) == START else "")
        row = {"day": when[:10], "when": when[11:16], "platform": platform or "", "identity": identity or "",
               "page": names.get(identity, identity or ""),
               "text": " ".join((text or "").split())[:80],
               "title": " ".join((title or (text or "").strip().split("\n")[0]).split())[:100], "state": state, "note": note, "source": source, "over": over,
               "caption": caption, "whole": bool(whole) or len(text) < START, "piece": post.topic_id if post else ""}
        rows.append(row)
        if ref:
            by_id[ref] = row

    def local(iso):
        t = O._when(iso)
        return t.astimezone(tz).strftime("%Y-%m-%d %H:%M") if t else ""

    def part(what, read):
        try:
            read()
        except Exception:                               # one damaged record hides no other
            bad.append("%s could not be read." % what)

    withdrawn = set()

    def ledger():
        ops = list(O._records(brand)[0].values())
        # The overview's rule for a refused send, but a post it cannot find (a short, a lost batch file) still counts.
        posts, last = O._batches(brand)[0], {}
        written = {(b, p.id): p for b, p in posts}
        done = {op.get("post_id") for op in ops if op.get("state") in O.WENT}
        done |= {p.id for _b, p in posts} - {p.id for _b, p in posts if p.status in O.WAITING | {"blocked"}}
        for op in sorted(ops, key=lambda o: o.get("updated_at_ts") or 0):
            last[(op.get("batch"), op.get("post_id"))] = op
        for op in ops:
            state, ppid = op.get("state"), str(op.get("provider_post_id") or "")
            if state == "withdrawn":
                withdrawn.add((ppid, op.get("platform")))
                continue
            when = local(op.get("scheduled_time_iso"))
            if state == "failed":
                shown = "failed"
            elif state in UNSETTLED or state in WITHDRAWING:
                shown = "unsure"
            else:
                shown = "due" if when <= here else "booked"
            add(when, op.get("platform"), op.get("identity"), op.get("text_start"), shown, "factory",
                ref=(ppid, op.get("platform")) if ppid else None, post=written.get((op.get("batch"), op.get("post_id"))), sha=op.get("text_sha"), made_with=_text_sha,
                over=state == "failed" and (op.get("post_id") in done or last[(op.get("batch"), op.get("post_id"))] is not op))

    def by_hand():
        marks, unreadable = H.read_marks(brand)
        if unreadable:
            bad.append("Some of the record of posts put up by hand could not be read.")
        posts, broken = O._batches(brand)
        written = {(batch, p.id): p for batch, p in posts}
        for key, m in marks.items():
            add(m.get("when_local"), m.get("platform"), m.get("identity"), m.get("text"), "out", "by-hand", post=written.get(key), sha=m.get("text_sha256"))
        bad.extend("The batch file %s could not be read." % name for name in broken)
        for batch, p in posts:
            if p.status == "exported" and (batch, p.id) not in marks:
                add(local(p.scheduled_time_iso), p.platform, p.identity, p.text, "by-hand", "batch", post=p)

    saved = {"said": ""}

    def calendar():
        last = CH.last_result(brand)
        if not last:
            saved["said"] = "The scheduling service's calendar has not been read and saved yet."
            return
        saved["said"] = "The scheduling service's calendar was last read %s (%s)." % (last["checked_local"], brand.timezone)
        if "calendar" not in last:
            saved["said"] += " That check did not keep the posts, so run the channel check again to see them here."
        if last.get("could_not_read"):
            bad.append("The last channel check could not read: %s."
                       % "; ".join(c["channels"] for c in last["could_not_read"]))
        for e in last.get("calendar") or []:
            for on in e["on"]:
                ref = (e["id"], on["platform"])
                if ref in withdrawn:
                    continue
                state = "failed" if e["problem"] else "out" if e["published"] else "due" if e["when"] <= here else "booked"
                note = WAITING if e.get("kind") == "needs-confirmation" else e["problem"]
                ours = by_id.get(ref)
                if ours:                                # the service has seen more than the record of the send
                    ours.update(state=state, note=note, over=False, day=e["when"][:10], when=e["when"][11:16])
                else:
                    add(e["when"], on["platform"], on["identity"], e["text_start"], state, "calendar", note, ref, e.get("title", ""))

    def brought_in():
        found, unreadable = PAST.read(brand)
        if unreadable:
            bad.append("Some of the record of earlier posts could not be read.")
        def key(r):
            return (r["platform"], r["identity"], r["day"], PAST.words_key(r["text"])[:60])
        seen, once = {key(r) for r in rows}, set()
        for r in found:
            words = PAST.words_key(r.get("text") or r.get("title") or "")
            same = (r.get("platform"), r.get("identity"), r.get("when"), words)
            if words and same in once:
                continue                                # one post, saved twice: the same page, minute and words
            once.add(same)
            before = len(rows)
            add(r.get("when"), r.get("platform"), r.get("identity"), r.get("text"), "out", "earlier")
            if len(rows) > before and key(rows[-1]) in seen:
                rows.pop()                              # the same post, already listed from another record

    def results():
        """What the networks themselves report. It is the only record of a post nobody told the Factory about.

        One result is one post, and stands for one row. A booking whose time has passed is only called out when the result is
        surely its own: the network's id is the scheduling service's (an id that was itself found by the words proves nothing),
        or the same account, every word the same, and not out before the booking's time. The same opening words are enough to
        not list a post twice, never to say a booking went out; `more_out` on that row is the day of a result it may not be about."""
        def keys(platform, day, *texts):
            near = [(datetime.strptime(day, "%Y-%m-%d") + timedelta(days=d)).strftime("%Y-%m-%d") for d in (-1, 0, 1)]
            return {(platform, d, k) for d in near for k in (PAST.words_key(t)[:40] for t in texts) if k}
        known, seen, used = [r for r in rows if r["state"] in ("out", "due")], {}, set()
        same_words = {}                                     # every row by its account and all its words, so none is read twice
        for row in known:
            if row["whole"]:
                same_words.setdefault((row["platform"], row["identity"], PAST.words_key(row["caption"])), []).append(row)
            for k in keys(row["platform"], row["day"], row["text"], row["title"]):
                seen.setdefault(k, []).append(row)

        def too_early(x, when):                             # a booked post never goes out well before its time
            booked = x["source"] in ("factory", "calendar") and x["when"] and datetime.strptime("%s %s" % (x["day"], x["when"]), "%Y-%m-%d %H:%M")
            return bool(booked) and datetime.strptime(when, "%Y-%m-%d %H:%M") < booked - timedelta(hours=1)

        def by_its_id(r, when, text):
            row = by_id.get((str(r.get("provider_post_id") or ""), r.get("platform"))) if r.get("linked_by") == "id" else None
            return row if row and row["state"] in ("out", "due") and row["identity"] == (r.get("identity") or "") and id(row) not in used else None

        def by_its_words(r, when, text, same_day):
            words = PAST.words_key(text)
            same = [x for x in same_words.get((r.get("platform"), r.get("identity") or "", words), ()) if when and words and id(x) not in used and not too_early(x, when)
                    and (x["day"] == when[:10] if same_day else (x["platform"], when[:10], PAST.words_key(text)[:40]) in keys(x["platform"], x["day"], x["caption"]))]
            return same[0] if len(same) == 1 else None
        archive, unreadable, _ids = R.latest_saved(brand)
        if unreadable:
            bad.append("Some of the saved results could not be read.")
        # Typed results are for posts recorded as put up by hand, so those are listed above. The surest matches come first.
        left = sorted(((r, local(r.get("published_at")), r.get("text") or "") for r in archive if r.get("source") != "typed"), key=lambda x: x[1])
        for its_own in (by_its_id, lambda *a: by_its_words(*a, True), lambda *a: by_its_words(*a, False)):
            rest = []
            for one in left:
                row = its_own(*one)
                if row:
                    row["state"] = "out"
                    used.add(id(row))
                else:
                    rest.append(one)
            left = rest
        for r, when, text in left:
            if not when:
                continue
            alike = [x for t in dict.fromkeys((text, text.strip().split("\n")[0])) for x in seen.get((r.get("platform"), when[:10], PAST.words_key(t)[:40]), [])
                     if not too_early(x, when)]
            free = next((x for x in alike if x["state"] == "out" and id(x) not in used), None)
            unsure = next((x for x in alike if id(x) not in used or x["day"] == when[:10]), None)
            if free:
                used.add(id(free))
            elif unsure:
                unsure.setdefault("more_out", []).append(when[:10])
            else:
                add(when, r.get("platform"), r.get("identity"), text, "out", "results")

    part("The record of what has been posted", ledger)
    part("The posts saved to post by hand", by_hand)
    part("The saved calendar", calendar)
    part("The record of earlier posts", brought_in)
    part("The saved results", results)
    return rows, bad, saved["said"]
