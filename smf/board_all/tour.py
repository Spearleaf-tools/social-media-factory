"""tour.py - the guided tour: its stops (tour_stops.json) and the made-up work its screens are filled with.

Everything here is invented, for the made-up bakery, and none of it is a file in anybody's brand: it is built in memory for
the page, which shows it marked as an example and only while the tour is open. KEY is the name of no brand, so a press
that somehow left the tour would be refused by the server as well. Where a card, a batch or a task has a shape, the
functions Mission Control uses for real work make it, so the example cannot drift away from the real screens.
"""
from __future__ import annotations

import json
import os
from collections import Counter
from datetime import timedelta

from smf.board_all import mission as M
from smf.board_all import path as PA
from smf.board_all import plan_view as PV

STOPS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tour_stops.json")
KEY, NAME = "tour-example", "Maple and Main"
SCRIPT = ("Your loaf went flat overnight? Don't add more flour yet.\n\nWarm dough can't hold its shape. It's like butter left "
          "out on the counter.\n\nSo shape it, then put it in the fridge overnight. Bake it straight from the cold.\n\n"
          "Flat or dense: which one is yours?")

# title, stage, flag, days since it changed
SCRIPTS = (("Why your loaf goes flat overnight", "draft", "", 1), ("Three signs your oven runs hot", "approved", "", 2),
           ("The one tool we reach for first", "approved", "", 2), ("A walk round the bakery at 5am", "recorded", "", 4))
POSTS = (("The rye is out at seven", "draft", "look over", 0), ("What to do with yesterday's bread", "draft", "look over", 0),
         ("Saturday class: bring your own starter", "draft", "look over", 1), ("Why we don't slice it for you", "finished", "", 1),
         ("The cinnamon buns are back", "scheduled", "", 1), ("Order your holiday loaf", "scheduled", "", 1),
         ("Meet the oven", "posted", "", 5), ("What sourdough really means", "posted", "", 6))
CLIPS = (("Can you freeze the dough?", "recorded", "", 0), ("The windowpane test", "recorded", "", 0))
# The overview's own small steps, as they would stand for this work.
STEPS = (("Brand set up", "done", ""), ("Topics approved", "waiting on you", "6 chosen, 3 to choose in the chat"),
         ("Posts written", "done", "8 posts"), ("Script words approved", "waiting on you", "1 script to read"),
         ("Filmed or recorded", "waiting on you", "2 scripts to film"), ("Reviewed and approved", "waiting on you", "3 posts to look over"),
         ("Scheduled, or saved to post by hand", "done", "2 posts scheduled"), ("Results in", "done", "Numbers saved for 14 posts"))
# title, status, where it came from, what it is for, what it will look like, where, where it stands
TOPICS = ((("Why your loaf goes flat overnight", "approved", "A question customers ask", "New people", "Short video", (), "1 script to read"),
           ("Saturday class: bring your own starter", "approved", "Something you sell", "Enquiries", "Bold text card",
            (("facebook", "Five Questions"),), "1 post to look over"),
           ("What to do with yesterday's bread", "approved", "Something in your journal", "Trust", "Teaching carousel",
            (("instagram", "Three Tips"),), "1 post to look over")),
          (("Three signs your oven runs hot", "approved", "A question customers ask", "New people", "Short video", (), "1 script ready to film"),
           ("The one tool we reach for first", "approved", "One of your subjects", "Trust", "Short video", (), "1 script ready to film")),
          (("Can you freeze the dough?", "approved", "A question customers ask", "New people", "Teaching carousel",
            (("instagram", "Myth vs Reality"),), "Ready to write"),
           ("Is a bread machine cheating?", "proposed", "A question customers ask", "", "", (), "")),
          (("How we choose our flour", "proposed", "One of your subjects", "", "", (), ""),
           ("The Saturday class, hour by hour", "proposed", "Something you sell", "", "", (), "")))
# day from today, time, network, title, views (None: still booked)
CALENDAR = ((-6, "08:00", "instagram", "What sourdough really means", 420), (-5, "12:00", "facebook", "Meet the oven", 310),
            (-3, "08:00", "instagram", "The five o'clock shift", 1890), (-1, "09:00", "facebook", "What's in the window today", 260),
            (1, "08:00", "instagram", "The cinnamon buns are back", None), (2, "12:00", "instagram", "Order your holiday loaf", None))


def stops():
    with open(STOPS, encoding="utf-8") as f:
        return json.load(f)


def _plan(today):
    runs = []
    for n, topics in enumerate(TOPICS):
        day = today + timedelta(days=7 * n)
        run = "%d-%02d-week%d" % (day.year, day.month, (day.day - 1) // 7 + 1)
        runs.append({"run": run, "week": PV.week_of(run, today), "topics": [
            {"title": title, "status": status, "from": source, "for": [job] if job else [], "looks": [looks] if looks else [],
             "where": [{"who": "", "platform": p, "as": shape} for p, shape in where], "note": "",
             "stand": {"words": stand, "go": ""} if stand else None}
            for title, status, source, job, looks, where, stand in topics]})
    return {"clients": [{"client": KEY, "name": NAME, "runs": runs, "later": ["Why the crust sings"], "turned_down": ["Our favorite songs"],
                         "could_not_read": []}]}


def _history(now, found):
    ids = {i["title"]: i["id"] for i in found}
    rows = ((0, 2, "approve", "Why we don't slice it for you", "person"), (0, 3, "edit", "What to do with yesterday's bread", "person"),
            (1, 1, "changes", "The rye is out at seven", "person"), (1, 5, "said", "Order your holiday loaf", "tool"),
            (2, 2, "approve", "Three signs your oven runs hot", "person"), (4, 3, "recorded", "A walk round the bakery at 5am", "person"))
    return [{"id": "example-%d" % n, "ts": (now - timedelta(days=days, hours=hours)).isoformat(timespec="seconds"), "client": KEY,
             "client_name": NAME, "op": op, "what": "Sent to the scheduling service", "items": [ids[title]], "titles": [title],
             "note": "The first line is weak" if op == "changes" else "", "can_undo": op != "said", "by": {"kind": by, "name": ""}}
            for n, (days, hours, op, title, by) in enumerate(rows)]


def _calendar(today):
    posts = [{"client": KEY, "day": day.isoformat(), "time": "%sT%s:00" % (day.isoformat(), time), "platform": platform, "title": title,
              "brand": "", "status": "scheduled" if views is None else "posted", "says": "Booked" if views is None else "Went out",
              **({} if views is None else {"views": views, "url": ""})}
             for away, time, platform, title, views in CALENDAR for day in [today + timedelta(days=away)]]
    return {"start": (today - timedelta(days=7)).isoformat(), "days": 21, "today": today.isoformat(), "posts": posts, "failed": [],
            "failed_checked": None, "could_not_read": []}


def build(now=None):
    """{"stops", "example": {everything the page would ask the server for}}. Nothing is read from a brand or written."""
    now = now or M._now()
    today = now.astimezone().date()
    ago = lambda days: (now - timedelta(days=days, hours=2)).isoformat(timespec="seconds")
    found = [M._item("%s:%s|%02d" % (kind, batch, n + 1), made, batch, title, stage, ago(days), "", (flag,))
             for kind, made, batch, rows in (("script", "filmed", "Oven basics", SCRIPTS), ("post", "post", "This week", POSTS),
                                             ("clips", "clip", "Baking class talk", CLIPS))
             for n, (title, stage, flag, days) in enumerate(rows)]
    batches, counts = M._batches(found), Counter(i["stage"] for i in found)
    runway = [{"platform": "instagram", "days": 2, "next": None, "until": None}, {"platform": "facebook", "days": 0, "next": None, "until": None}]
    client = {"key": KEY, "name": NAME, "kind": "Example", "ini": "MM", "connected": True, "mission": None,
              "counts": {s: counts[s] for s in M.STAGES}, "items_total": len(found), "batches": batches,
              "path": PA.rows([{"step": step, "state": state, "detail": detail} for step, state, detail in STEPS]),
              "next": PA.next_step("review", "3 posts are waiting for you to look over."), "from_topics": {},
              "tasks": M._tasks(batches, now), "failed": [], "runway": runway,
              "week": {"approved": 3, "sent back": 1, "filmed": 1, "scheduled": 2, "posted": 4}, "since": ago(30),
              "results": {"posted_total": 14, "posted_this_month": 9, "posted_30d": 11, "median_views": 340, "window_days": M.WINDOW_DAYS,
                          "window_posts": 11, "winners": [{"title": "The five o'clock shift", "network": "instagram", "views": 1890,
                                                           "multiple": 6, "published_at": ago(3), "url": ""}]},
              "sources": []}
    words = {"script": {"text": SCRIPT, "visual": "Hold the flat loaf up to the lens"}, "digest": "example"}
    return {"stops": stops(), "example": {
        "snapshot": dict(M.snapshot([]), clients=[client], own=True, setup_open=True),
        "items": {i["id"]: dict(i, client=KEY, **words) for i in found},
        "history": _history(now, found), "calendar": _calendar(today), "plan": _plan(today)}}
