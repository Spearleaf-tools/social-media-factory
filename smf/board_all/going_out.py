"""going_out.py - Going out: every post of one brand leaving for its network, and the views it got there.

The posts are the calendar's own (calendar_view.entries), as in map_view, so Topics, Going out and the Calendar agree.
A post's views are the highest number ever saved for it: a network sometimes sends a zero later. A post is only given the
views of a saved result with the same opening words, on the same network, at most a day away; otherwise it has none, and the
page says so. Reads only.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from smf.board_all import calendar_view as CV
from smf.board_all.map_view import _cut, _piece_id
from smf.posting import channels as CH
from smf.posting import results as R

STORY_DAYS = 146                                            # the story covers this much; what went out before is in place when it starts
WORDS = 110
ORDER = ("facebook", "instagram", "tiktok", "youtube", "linkedin", "twitter")


def _views(brand):
    """{(network, piece): [[day, page id, views], ...]} of every saved result that has a view count."""
    out = defaultdict(list)
    for views, r in R.highest_views(brand):
        day = R.as_iso(r.get("published_at"), brand.timezone)[:10]
        if day:
            out[(r.get("platform"), _piece_id(r.get("text") or ""))].append([day, r.get("identity") or "", views])
    return out


def _take(saved, row, key):
    """The views of the saved result that is this post, taken out so no other post gets them too. -1 when there is none."""
    day = date.fromisoformat(row["day"])
    near = [x for x in saved.get((row["platform"], key), ()) if key and abs((date.fromisoformat(x[0]) - day).days) <= 1]
    if not near:
        return -1
    best = min(near, key=lambda x: (x[1] != row["identity"], abs((date.fromisoformat(x[0]) - day).days)))
    saved[(row["platform"], key)].remove(best)
    return best[2]


def build(brand, now=None):
    """What the page draws. Times are days since `start`, on the brand's clock; below 0 is before the story begins."""
    rows, bad, said = CV.entries(brand, now or datetime.now(timezone.utc))
    rows = [r for r in rows if r["platform"] and r["day"]]
    out = sorted((r for r in rows if r["state"] == "out"), key=lambda r: (r["day"], r["when"]))
    booked = sorted((r for r in rows if r["state"] == "booked"), key=lambda r: (r["day"], r["when"]))
    here = {r["platform"] for r in out + booked}
    networks = [n for n in ORDER if n in here] + sorted(here - set(ORDER))
    last_read = CH.last_result(brand) or {}
    empty = {"name": brand.name, "updated": last_read.get("checked_at") or "", "networks": networks, "said": said, "could_not_read": bad, "posts": [], "booked": []}
    if not out:
        return empty
    first, last = date.fromisoformat(out[0]["day"]), date.fromisoformat(out[-1]["day"])
    start = max(first, last - timedelta(days=STORY_DAYS - 1))

    def when(r):
        hour, _, minute = (r["when"] or "12:00").partition(":")
        return round((date.fromisoformat(r["day"]) - start).days + (int(hour) * 60 + int(minute[:2] or 0)) / 1440, 3)

    def words(r):
        said_here = " ".join((r["caption"] or r["title"]).split())
        return _cut(said_here[:WORDS]) if len(said_here) > WORDS else said_here

    saved, ids, posts = _views(brand), {}, []
    pages = sorted({r["page"] for r in out})
    for i, r in enumerate(out):
        key = _piece_id(r["caption"] or r["title"])
        piece = ids.setdefault(key or "no words %d" % i, len(ids))
        posts.append([when(r), networks.index(r["platform"]), piece, _take(saved, r, key), words(r), pages.index(r["page"])])
    return dict(empty, start=start.isoformat(), span=max(7, (last - start).days + 1), pages=pages, posts=posts,
                booked=[[when(r), networks.index(r["platform"])] for r in booked])
