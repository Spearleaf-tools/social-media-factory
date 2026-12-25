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
from smf.posting.ledger import UNSETTLED, WITHDRAWING

# state -> the words on the page
SAYS = {"failed": "Did not go out", "unsure": "Not sure it went out", "out": "Went out",
        "due": "Booked, its time has passed", "booked": "Booked", "by-hand": "To post by hand"}
WAITING = "waiting for confirmation"


def page_names(brand):
    """{identity id: the name people know it by}"""
    return {i["id"]: i.get("display_name") or i["id"] for i in brand.data.get("identities") or []}


def entries(brand, now):
    """(rows, sentences about what could not be read, what the saved calendar is from). A row is
    {day, when, platform, identity, page, text, state, note, source, over}. Days and times are on the brand's clock.
    `over` marks a refused send that is history: the post went out since, was sent again, or no longer waits."""
    tz = ZoneInfo(brand.timezone)
    here = now.astimezone(tz).strftime("%Y-%m-%d %H:%M")
    rows, bad, by_id = [], [], {}
    names = page_names(brand)

    def add(when, platform, identity, text, state, source, note="", ref=None, title="", over=False):
        if not when:
            return
        row = {"day": when[:10], "when": when[11:16], "platform": platform or "", "identity": identity or "",
               "page": names.get(identity, identity or ""),
               "text": " ".join((text or "").split())[:80],
               "title": " ".join((title or (text or "").strip().split("\n")[0]).split())[:100], "state": state, "note": note, "source": source, "over": over}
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
                ref=(ppid, op.get("platform")) if ppid else None,
                over=state == "failed" and (op.get("post_id") in done or last[(op.get("batch"), op.get("post_id"))] is not op))

    def by_hand():
        marks, unreadable = H.read_marks(brand)
        if unreadable:
            bad.append("Some of the record of posts put up by hand could not be read.")
        for m in marks.values():
            add(m.get("when_local"), m.get("platform"), m.get("identity"), m.get("text"), "out", "by-hand")
        posts, broken = O._batches(brand)
        bad.extend("The batch file %s could not be read." % name for name in broken)
        for batch, p in posts:
            if p.status == "exported" and (batch, p.id) not in marks:
                add(local(p.scheduled_time_iso), p.platform, p.identity, p.text, "by-hand", "batch")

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
        seen = {key(r) for r in rows}
        for r in found:
            before = len(rows)
            add(r.get("when"), r.get("platform"), r.get("identity"), r.get("text"), "out", "earlier")
            if len(rows) > before and key(rows[-1]) in seen:
                rows.pop()                              # the same post, already listed from another record

    def results():
        """What the networks themselves report. It is the only record of a post nobody told the Factory about."""
        def keys(platform, day, *texts):
            near = [(datetime.strptime(day, "%Y-%m-%d") + timedelta(days=d)).strftime("%Y-%m-%d") for d in (-1, 0, 1)]
            return {(platform, d, k) for d in near for k in (PAST.words_key(t)[:40] for t in texts) if k}
        seen = set()
        for r in rows:
            if r["state"] in ("out", "due"):
                seen |= keys(r["platform"], r["day"], r["text"], r["title"])
        archive, unreadable = R.load_archive(brand)
        if unreadable:
            bad.append("Some of the saved results could not be read.")
        for r in R.latest_by_post(archive):
            when, text = local(r.get("published_at")), r.get("text") or ""
            if when and not seen & {(r.get("platform"), when[:10], PAST.words_key(t)[:40]) for t in (text, text.strip().split("\n")[0])}:
                add(when, r.get("platform"), r.get("identity"), text, "out", "results")

    part("The record of what has been posted", ledger)
    part("The posts saved to post by hand", by_hand)
    part("The saved calendar", calendar)
    part("The record of earlier posts", brought_in)
    part("The saved results", results)
    return rows, bad, saved["said"]
