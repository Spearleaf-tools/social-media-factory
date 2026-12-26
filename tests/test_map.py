"""The Map: every post filed by what it is about, and nothing saved that does not fit.

    python -m unittest tests.test_map -v

Every brand and post here is invented.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from smf import brands
from smf.board_all import calendar_view as CV
from smf.board_all import map_view as MV
from smf.studio.files import StudioError
from tests.test_mission import BAKERY, MissionCase
from tests.test_one_door import needs_flask
from tests.test_overview import snapshot

WEB = Path(__file__).resolve().parent.parent / "smf" / "board_all" / "web"
NOW = datetime(2030, 1, 10, 15, tzinfo=timezone.utc)


def row(text, platform="instagram", day="2030-01-02", state="out", title="", piece=""):
    return {"caption": text, "title": title or text.split("\n")[0][:100], "platform": platform, "page": "The shop", "day": day, "state": state, "piece": piece}


@needs_flask
class MapCase(MissionCase):
    def setUp(self):
        MissionCase.setUp(self)
        settings = Path(self.bakery.home, "brand-master.json")
        data = json.loads(settings.read_text(encoding="utf-8"))
        data["pillars"] = [{"id": "bread-at-home", "name": "Bread at Home"}, {"id": "behind-the-counter", "name": "Behind the Counter"}]
        settings.write_text(json.dumps(data), encoding="utf-8")
        self.bakery, self.subject = brands.load(BAKERY), "bread-at-home"
        self.rows = [row("Rye is out at seven. Come early."), row("RYE is out at seven!  Come early. https://example.com/x", "facebook", "2030-01-04"),
                     row("Why is my loaf dense?", day="2030-01-20", state="booked"), row("", "youtube")]
        fake = mock.patch.object(CV, "entries", lambda brand, now: (list(self.rows) if brand.id == BAKERY else [], [], "Read today."))
        fake.start()
        self.addCleanup(fake.stop)
        self.rye, self.dense = (MV._piece_id(t) for t in ("Rye is out at seven. Come early.", "Why is my loaf dense?"))

    def file(self, **more):
        return MV.save(self.bakery, dict({"topics": {"Rye": self.subject}, "filed": {self.rye: ["Rye"]}}, **more))


class TestThePosts(MapCase):
    def test_the_same_words_on_two_networks_are_one_piece_and_every_post_is_counted(self):
        d = MV.build(self.bakery, NOW)
        self.assertEqual([p["t"] for p in d["pieces"]], ["Why is my loaf dense?", "RYE is out at seven!  Come early. https://example.com/x"])      # newest first, by its fullest title
        self.assertEqual({r[0] for r in d["pieces"][1]["r"]}, {"instagram", "facebook"})
        self.assertEqual((d["out"], d["booked"], d["wordless"], d["unsorted"]), (3, 1, 1, 2))       # the one with no words went out too
        self.assertEqual(d["pieces"][0]["next"], ["instagram"])

    def test_words_in_any_language_keep_their_own_piece(self):
        ids = [MV._piece_id(t) for t in ("Хлеб в семь утра", "Булки в восемь", "パンは七時です", "🍞🍞", "")]
        self.assertEqual(len(set(ids[:3])), 3)
        self.assertEqual(ids[3:], ["", ""])

    def test_a_title_never_stops_in_the_middle_of_a_word(self):
        long = "The starter needs feeding twice a day when the kitchen is warm and once when it is cold outside and dark"
        self.rows = [row(long, title=long[:100]), row("Salt goes in last, after the flour has had its rest and the water is all taken up by it…", title="Salt goes in last. Then rest.")]
        titles = [p["t"] for p in MV.build(self.bakery, NOW)["pieces"]]
        self.assertTrue(any(t.endswith("cold outside…") or t.endswith("outside and…") for t in titles), titles)
        self.assertIn("Salt goes in last. Then rest.", titles)

    def test_a_post_the_factory_wrote_goes_under_its_own_subject_until_somebody_files_it(self):
        self.batch(self.bakery, [self.post(self.bakery, "r1", text="Why is my loaf dense?", topic_id="dense", pillar=self.subject)], "w.json")
        self.rows[2]["piece"] = "dense"
        d = MV.build(self.bakery, NOW)
        self.assertEqual((d["pieces"][0]["s"], d["pieces"][0]["k"], d["unsorted"]), (self.subject, [], 1))


class TestTheSorting(MapCase):
    def test_what_is_filed_is_kept_and_added_to(self):
        self.assertEqual(self.file(), {"filed": 1, "left": 1})
        self.assertEqual(MV.save(self.bakery, {"topics": {"Loaves": "other"}, "other": "The shop", "filed": {self.dense: ["Loaves", "Rye"]}}), {"filed": 1, "left": 0})
        d = MV.build(self.bakery, NOW)
        self.assertEqual([(p["s"], p["k"]) for p in d["pieces"]], [("other", ["Loaves", "Rye"]), (self.subject, ["Rye"])])
        self.assertEqual(d["subjects"][-1], {"id": "other", "name": "The shop"})

    def test_one_mistake_and_nothing_is_saved(self):
        self.file()
        before = snapshot(self.bakery.home)
        for wrong in ({"topics": {"Pies": "no-such-subject"}}, {"filed": {"0000000000": ["Rye"]}}, {"filed": {self.dense: ["Pies"]}}, {"filed": {self.dense: []}},
                      {"filed": {self.dense: ["Rye", "Rye"]}}, {"filed": {self.dense: "Rye"}}, {"filed": []}, []):
            with self.assertRaisesRegex(StudioError, "Nothing was saved"):
                MV.save(self.bakery, wrong)
        self.assertEqual({k: v for k, v in snapshot(self.bakery.home).items() if not k.endswith(".lock")}, {k: v for k, v in before.items() if not k.endswith(".lock")})

    def test_another_brands_sorting_is_never_used(self):
        self.file()
        path = self.clinic.path(*MV.FILE)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(self.bakery.path(*MV.FILE), encoding="utf-8") as f, open(path, "w", encoding="utf-8") as g:
            g.write(f.read())
        with self.assertRaisesRegex(StudioError, "belongs to"):
            MV.load(self.clinic)
        self.assertIn("belongs to", " ".join(MV.build(self.clinic, NOW)["could_not_read"]))

    def test_damaged_sorting_is_said_and_the_posts_still_show(self):
        self.write(self.bakery, MV.FILE, "{ not json")
        d = MV.build(self.bakery, NOW)
        self.assertEqual((len(d["pieces"]), d["unsorted"]), (2, 2))
        self.assertIn("damaged", d["could_not_read"][0])

    def test_topics_of_a_subject_the_brand_dropped_are_sorted_again(self):
        self.file()
        self.bakery.data["pillars"] = self.bakery.data["pillars"][1:]
        self.assertEqual(MV.build(self.bakery, NOW)["unsorted"], 2)


class TestTheCommandAndThePage(MapCase):
    def run_it(self, *args):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            code = MV.cli_map(["--brand", BAKERY, *args])
        return code, said.getvalue()

    def test_the_list_to_read_the_file_to_save_and_what_is_left(self):
        code, said = self.run_it("--to-sort")
        self.assertEqual(code, 0)
        self.assertIn("%s  Why is my loaf dense?" % self.dense, said)
        self.assertIn(self.subject, said)
        new = Path(self.tmp.name, "new.json")
        new.write_text(json.dumps({"topics": {"Rye": self.subject}, "filed": {self.rye: ["Rye"], self.dense: ["Rye"]}}), encoding="utf-8")
        self.assertIn("Every piece is sorted.", self.run_it("--save", str(new))[1])
        self.assertEqual(self.run_it("--to-sort"), (0, "Every piece is sorted.\n"))
        self.assertEqual(self.run_it("--save", str(new) + ".gone")[0], 1)

    def test_the_page_gets_one_named_brand_and_looking_writes_nothing(self):
        self.file()
        before = snapshot(self.tmp.name)
        got = self.get("/api/map?client=" + BAKERY)
        self.assertEqual((got["name"], len(got["pieces"])), (self.bakery.name, 2))
        self.get("/api/map", 404)
        self.get("/api/map?client=all", 404)
        self.assertEqual(snapshot(self.tmp.name), before)

    def test_the_3d_library_is_only_fetched_when_explore_is_opened_and_carries_its_licence(self):
        self.assertNotIn("three.min.js", (WEB / "index.html").read_text(encoding="utf-8"))
        self.assertEqual([p.name for p in sorted(WEB.glob("*.js")) if "'mc/three.min.js'" in p.read_text(encoding="utf-8")], ["explore.js"])     # fetched in one place
        self.assertIn("MIT", (WEB / "three.min.js").read_text(encoding="utf-8")[:400])
        self.assertIn("three.js authors", (WEB / "three-LICENSE.txt").read_text(encoding="utf-8"))

    def test_it_follows_the_apps_light_and_dark_and_its_words_can_be_read_on_white(self):
        page, css = ((WEB / name).read_text(encoding="utf-8") for name in ("map.js", "map.css"))
        self.assertIn("mode.observe(document.documentElement", page)
        self.assertIn(":root.mc-dark .cm{", css)
        hues = re.findall(r"\['(#\w{6})', '(#\w{6})', '(#\w{6})'\]", page)
        self.assertEqual(len(hues), 12)                                     # ten subjects, everything else, and not sorted yet
        def light(colour):
            parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            return sum(w * (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4) for w, p in zip((0.2126, 0.7152, 0.0722), parts))
        for _night, _day, word in hues:
            self.assertGreaterEqual(1.05 / (light(word) + 0.05), 4.5, word)


if __name__ == "__main__":
    unittest.main()
