"""tour.py - the guided tour's stops (tour_stops.json), and the example plan a person can look at before they have their own.

The tour runs on the person's own screens. The plan is invented, for the made-up bakery, and is in nobody's brand: it is built
in memory, and Plan shows it marked as an example.
"""
from __future__ import annotations

import json
import os
from datetime import timedelta

from smf.board_all import plan_view as PV

STOPS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tour_stops.json")
KEY, NAME = "tour-example", "Maple and Main"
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


def stops():
    with open(STOPS, encoding="utf-8") as f:
        return json.load(f)


def example_plan(today):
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
