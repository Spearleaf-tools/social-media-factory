"""Explore: Going out counts what the Calendar counts, and a post only ever gets its own views.

    python -m unittest tests.test_explore -v

Every brand, post and number here is invented.
"""
from __future__ import annotations

import json
import re
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from smf.board_all import calendar_view as CV
from smf.board_all import going_out as GO
from smf.posting import past_posts as PAST
from smf.posting import results as R
from tests.test_mission import BAKERY, MissionCase
from tests.test_one_door import needs_flask
from tests.test_overview import snapshot

WEB = Path(__file__).resolve().parent.parent / "smf" / "board_all" / "web"
NOW = datetime(2030, 1, 10, 15, tzinfo=timezone.utc)


def row(text, platform="instagram", day="2030-01-02", when="09:00", state="out", identity="person"):
    return {"caption": text, "title": text[:100], "text": text[:80], "platform": platform, "identity": identity, "page": identity, "day": day, "when": when, "state": state}


def saved(text, views, platform="instagram", day="2030-01-02", post_id="1", identity="person"):
    return {"platform": platform, "post_id": post_id, "identity": identity, "published_at": day + "T15:00:00Z", "text": text,
            "metrics": {} if views is None else {"views": views}, "captured_at": day + "T20:00:00Z"}


@needs_flask
class GoingOutCase(MissionCase):
    def build(self, rows, results=()):
        with mock.patch.object(CV, "entries", lambda brand, now: (list(rows), [], "Read today.")), \
                mock.patch.object(R, "highest_views", lambda brand: list(R._highest(results).values())):
            return GO.build(self.bakery, NOW)


class TestTheViews(GoingOutCase):
    def views(self, rows, results):
        return [p[3] for p in self.build(rows, results)["posts"]]

    def test_the_highest_number_ever_saved_counts_and_none_is_said_as_none(self):
        loaf = "Why is my loaf dense?"
        self.assertEqual(self.views([row(loaf)], [saved(loaf, 900), saved(loaf, 0)]), [900])        # a network sent a zero later
        self.assertEqual(self.views([row(loaf)], [saved(loaf, 0)]), [0])
        self.assertEqual(self.views([row(loaf)], [saved(loaf, None)]), [-1])
        self.assertEqual(self.views([row("")], [saved("", 50)]), [-1])                              # no words: nobody can say it is the same post

    def test_a_post_never_gets_another_posts_views(self):
        loaf = "Why is my loaf dense?"
        self.assertEqual(self.views([row(loaf)], [saved(loaf, 70, "facebook")]), [-1])
        self.assertEqual(self.views([row(loaf)], [saved(loaf, 70, day="2030-01-05")]), [-1])
        self.assertEqual(self.views([row(loaf), row(loaf, day="2030-01-03")], [saved(loaf, 70)]), [70, -1])      # used once
        two = [saved(loaf, 70, post_id="1", identity="company"), saved(loaf, 5, post_id="2", identity="person")]
        self.assertEqual(self.views([row(loaf, identity="person"), row(loaf, when="10:00", identity="company")], two), [5, 70])

    def test_the_story_covers_its_last_months_and_the_rest_is_there_before_it(self):
        d = self.build([row("Old", day="2028-05-01"), row("New", day="2030-01-02", when="12:00"), row("Next", day="2030-02-01", state="booked"), row("Refused", state="failed")])
        self.assertEqual((d["span"], len(d["posts"]), len(d["booked"])), (GO.STORY_DAYS, 2, 1))
        self.assertLess(d["posts"][0][0], 0)
        self.assertEqual(d["posts"][1][0], GO.STORY_DAYS - .5)
        self.assertEqual(self.build([row("Only one")])["span"], 7)

    def test_the_same_idea_on_two_networks_is_one_idea_and_long_words_end_whole(self):
        d = self.build([row("Rye at seven!"), row("RYE at seven", "facebook"), row("word " * 60, "tiktok")])
        self.assertEqual((d["networks"], len({p[2] for p in d["posts"]})), (["facebook", "instagram", "tiktok"], 2))
        self.assertTrue(max((p[4] for p in d["posts"]), key=len).endswith("word\u2026"))

    def test_nothing_out_yet_is_an_empty_page_not_an_error(self):
        self.assertEqual(self.build([row("Next", state="booked")])["posts"], [])


class TestThePage(GoingOutCase):
    def test_one_named_brand_and_looking_writes_nothing(self):
        before = snapshot(self.tmp.name)
        self.assertEqual(self.get("/api/going-out?client=" + BAKERY)["name"], self.bakery.name)
        self.get("/api/going-out", 404)
        self.get("/api/going-out?client=all", 404)
        self.assertEqual(snapshot(self.tmp.name), before)

    def test_a_record_saved_twice_is_one_post_and_two_pages_are_two(self):
        one = {"platform": "facebook", "identity": "person", "when": "2030-01-02 09:00", "text": "Rye at seven"}
        found = [one, dict(one), dict(one, identity="company"), dict(one, when="2030-01-02 17:00"), dict(one, text=""), dict(one, text="")]
        with mock.patch.object(PAST, "read", lambda brand: (found, [])):
            rows = [r for r in CV.entries(self.bakery, NOW)[0] if r["source"] == "earlier"]
        self.assertEqual(len(rows), 5)                          # words are needed to say two are the same

    def test_a_page_left_open_can_tell_when_the_morning_pull_saved_something(self):
        sig = lambda brand: self.get("/api/version?client=" + brand)["sig"]
        ours, theirs = sig(BAKERY), sig(self.clinic.id)
        self.write(self.bakery, ("_state", "metrics", "2030-01.jsonl"), "{}\n")
        self.assertNotEqual(sig(BAKERY), ours)
        self.assertEqual(sig(self.clinic.id), theirs)           # another brand's news is not this page's

    def test_an_answer_is_kept_until_something_is_saved_for_that_brand(self):
        made = []
        def build(brand, now):
            made.append(brand.id)
            return {"n": len(made)}
        ask = lambda brand: self.M.picture("going-out", brand, build)
        self.M._PICTURES.clear()
        self.assertEqual([ask(self.bakery), ask(self.bakery), ask(self.clinic)], ['{"n":1}', '{"n":1}', '{"n":2}'])
        self.write(self.bakery, ("_state", "metrics", "2030-01.jsonl"), "{}\n")
        self.assertEqual([ask(self.bakery), ask(self.clinic)], ['{"n":3}', '{"n":2}'])
        self.write(self.bakery, ("Studio", "content-map.json"), "{}")                   # sorted again: Topics must show it
        self.assertEqual(ask(self.bakery), '{"n":4}')

    def test_the_highest_views_are_found_across_months_and_only_the_brands_own(self):
        line = lambda views, brand=BAKERY, post="1": {"brand": brand, "platform": "tiktok", "post_id": post, "metrics": {} if views is None else {"views": views}}
        for month, rows in (("2029-12", [line(900), line(5, post="2")]), ("2030-01", [line(0), line(None, post="3"), line(99999, brand="another-brand")])):
            self.write(self.bakery, ("_state", "metrics", month + ".jsonl"), "".join(json.dumps(r) + "\n" for r in rows))
        self.assertEqual(sorted(v for v, _r in R.highest_views(self.bakery)), [5, 900])

    def test_explore_is_one_menu_item_and_nothing_of_it_runs_elsewhere(self):
        page, app = (WEB / "index.html").read_text(encoding="utf-8"), (WEB / "app.js").read_text(encoding="utf-8")
        nav = re.search(r'<nav aria-label="Main".*?</nav>', page, re.S).group(0)
        self.assertEqual((nav.count("#explore"), nav.count("#map"), nav.count("#going-out")), (1, 0, 0))
        self.assertIn("view === 'explore' ? MCExplore.show(id) : MCExplore.close()", app)
        for picture in ("explore-topics", "explore-going-out"):
            for mode in ("light", "dark"):
                self.assertLess((WEB / ("%s-%s.jpg" % (picture, mode))).stat().st_size, 60000)

    def test_both_tabs_follow_the_apps_light_or_dark_mode_while_they_are_open(self):
        for name in ("map.js", "going-out.js"):
            page = (WEB / name).read_text(encoding="utf-8")
            self.assertIn("mc-dark", page)
            self.assertEqual((page.count("new MutationObserver"), page.count(".disconnect()")), (1, 1), name)       # and stops watching when it is closed


if __name__ == "__main__":
    unittest.main()
