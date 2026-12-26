"""Pillars: one table a person edits, that posts are sorted under and every new post and script follows.

    python -m unittest tests.test_pillars -v

Every brand and post here is invented.
"""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from smf import brands
from smf.board_all import map_view as MV
from smf.board_all import pillars as PI
from smf.scripts import brief as SB
from smf.studio import topics as T
from smf.studio.files import StudioError
from tests.test_map import MapCase
from tests.test_mission import BAKERY, CLINIC
from tests.test_overview import snapshot

WEB = Path(__file__).resolve().parent.parent / "smf" / "board_all" / "web"


class PillarCase(MapCase):
    def setUp(self):
        MapCase.setUp(self)
        MV.save(self.bakery, {"topics": {"Rye": self.subject, "Holidays": "other"}, "filed": {self.rye: ["Rye"], self.dense: ["Rye", "Holidays"]}})

    def now(self):
        return PI.read(brands.load(BAKERY))

    def put(self, rows, seen=None):
        return PI.save(brands.load(BAKERY), rows, seen)

    def filed(self):
        return MV.load(brands.load(BAKERY))["filed"]


class TestSaving(PillarCase):
    def test_a_new_name_is_the_same_pillar_and_its_posts_stay(self):
        rows = self.now()["rows"]
        rows[0].update(name="Bread", topics=["rye", "Starters"], focus=True, words="The one-loaf rule")
        self.put(rows + [{"name": "Hiring & Training", "topics": ["First week"]}])
        after = self.now()["rows"]
        self.assertEqual([(r["id"], r["name"], r["focus"]) for r in after],
                         [("bread-at-home", "Bread", True), ("behind-the-counter", "Behind the Counter", False), ("hiring-training", "Hiring & Training", False)])
        self.assertEqual(after[0]["topics"], ["rye", "Starters"])
        self.assertEqual(self.filed(), {self.rye: ["rye"], self.dense: ["rye", "Holidays"]})           # other capitals are the same topic

    def test_a_topic_taken_out_leaves_its_posts_to_be_sorted_again_and_other_news_stays(self):
        rows = self.now()["rows"]
        rows[0]["topics"] = ["Starters"]
        self.put(rows)
        self.assertEqual(self.filed(), {self.dense: ["Holidays"]})
        self.assertEqual(MV.load(brands.load(BAKERY))["topics"], {"Starters": "bread-at-home", "Holidays": "other"})

    def test_a_pillar_that_is_gone_takes_nothing_else_with_it(self):
        before = json.loads(Path(self.bakery.home, "brand-master.json").read_text(encoding="utf-8"))
        self.put(self.now()["rows"][1:])
        after = json.loads(Path(self.bakery.home, "brand-master.json").read_text(encoding="utf-8"))
        self.assertEqual([p["id"] for p in after.pop("pillars")], ["behind-the-counter"])
        before.pop("pillars")
        self.assertEqual(after, before)

    def test_a_mistake_is_named_and_nothing_is_saved(self):
        good, before = self.now()["rows"], snapshot(self.bakery.home)
        for rows, words in (([dict(good[0], name="")], "no name"), ([good[0], dict(good[1], name=good[0]["name"].upper())], "two pillars"),
                            ([good[0], dict(good[1], topics=["RYE"])], "Keep it in one"), ([dict(good[0], topics=["x" * 90])], "comma"),
                            ([good[0], good[0]], "twice|two pillars"), ([dict(good[0], never="x" * 2000)], "too long"), ("rows", "table"), ([1], "table")):
            with self.assertRaisesRegex(StudioError, words):
                self.put(rows)
        same = lambda d: {k: v for k, v in d.items() if not k.endswith(".lock")}
        self.assertEqual(same(snapshot(self.bakery.home)), same(before))

    def test_an_older_page_never_wins_over_a_newer_save(self):
        old = self.now()
        self.put([dict(old["rows"][0], name="Bread")] + old["rows"][1:])
        with self.assertRaisesRegex(PI.Changed, "changed somewhere else"):
            self.put(old["rows"], old["seen"])
        self.assertEqual(self.now()["rows"][0]["name"], "Bread")

    def test_an_empty_row_is_left_out_and_two_new_names_get_two_ids(self):
        self.put(self.now()["rows"] + [{"name": " ", "topics": []}, {"name": "Rye!", "topics": []}, {"name": "Rye?", "topics": []}])
        self.assertEqual([r["id"] for r in self.now()["rows"]][2:], ["rye", "rye-2"])

    def test_a_name_with_a_comma_from_before_stays_one_topic(self):
        MV.save(self.bakery, {"topics": {"Light, heat and steam": self.subject}, "filed": {self.dense: ["Light, heat and steam"]}})
        rows = self.now()["rows"]
        self.assertIn("Light / heat and steam", rows[0]["topics"])
        self.put(rows)
        self.assertEqual(self.filed()[self.dense], ["Light / heat and steam"])


class TestSuggestions(PillarCase):
    def setUp(self):
        PillarCase.setUp(self)
        pieces = self.pieces = [p["id"] for p in MV.pieces(self.bakery)[0]]
        MV.write(self.bakery, dict(MV.load(self.bakery), topics={}, filed={}))
        MV.save(brands.load(BAKERY), {"under": {i: self.subject for i in pieces}, "suggested": {"Ovens": {"pillar": self.subject, "pieces": pieces}}}, only_new=True)

    def test_one_they_take_brings_its_posts(self):
        d = PI.view(brands.load(BAKERY))
        self.assertEqual(d["suggested"], {self.subject: [{"name": "Ovens", "posts": len(self.pieces)}]})
        d["rows"][0]["topics"].append("Ovens")
        self.put(d["rows"])
        kept = MV.load(brands.load(BAKERY))
        self.assertEqual(kept["filed"], {i: ["Ovens"] for i in self.pieces})
        self.assertEqual((kept["suggested"], kept["under"]), ({}, {}))

    def test_one_they_say_no_to_does_not_come_back(self):
        PI.save(brands.load(BAKERY), self.now()["rows"], declined=["Ovens"])
        MV.save(brands.load(BAKERY), {"under": {self.rye: self.subject}, "suggested": {"ovens": {"pillar": self.subject, "pieces": [self.rye]}}}, only_new=True)
        self.assertEqual(MV.load(brands.load(BAKERY))["suggested"], {})


class TestItIsFollowed(PillarCase):
    def setUp(self):
        PillarCase.setUp(self)
        rows = self.now()["rows"]
        rows[0].update(focus=True, words="The one-loaf rule", never="Say it is easy", note="Rye: show the crumb")
        self.brand = self.put(rows)
        rules = Path(brands.ROOT, "playbooks", "profiles.json")
        rules.parent.mkdir(parents=True, exist_ok=True)
        rules.write_text((Path(__file__).resolve().parent.parent / "playbooks" / "profiles.json").read_text(encoding="utf-8"), encoding="utf-8")

    def test_planning_reads_the_focus_the_topics_and_the_instructions(self):
        page = T.planning_brief(self.brand)
        self.assertRegex(page, r"pillar:bread-at-home  Bread at Home  FOCUS")
        for words in ("Topics inside it: Rye", "Phrases to use: The one-loaf rule", "Never: Say it is easy"):
            self.assertIn(words, page)

    def test_a_scripts_starter_carries_them_and_one_without_a_pillar_does_not(self):
        with_it = SB.starter("Why rye", BAKERY, "w", "s1", "person", "reach", pillar=self.subject, pillar_says=T.pillar_says(self.brand, self.subject))
        self.assertIn("Never: Say it is easy", with_it)
        self.assertNotIn("HOW THEY TALK", SB.starter("Why rye", BAKERY, "w", "s1", "person", "reach"))
        self.assertEqual(T.pillar_says(self.brand, "no-such"), [])

    def test_the_brief_a_post_is_written_from_carries_them(self):
        from smf.studio import contract as K
        topic = dict(T.new_topic("Why rye keeps", source_ref="pillar:" + self.subject, pillar=self.subject), status="approved")
        brief = K.build_contract(self.brand, "person", "instagram", topic, "three-tips", "reach").markdown
        self.assertIn("How they talk about this pillar", brief)
        self.assertIn("Never: Say it is easy", brief)


class TestCloseOrWide(PillarCase):
    """One mark on each pillar, theirs alone, and a note that stops nothing."""
    def settings(self, brand_id=BAKERY):
        return json.loads(Path(brands.load(brand_id).home, "brand-master.json").read_text(encoding="utf-8"))["pillars"]

    def mark(self, brand_id, *marks):
        """Give a brand one pillar for each (focus, mark)."""
        return PI.save(brands.load(brand_id), [{"name": "Subject %d" % i, "topics": [], "focus": f, "circle": m} for i, (f, m) in enumerate(marks)])

    def test_pillars_from_before_load_unmarked_and_are_written_back_unchanged(self):
        before, d = self.settings(), self.now()
        self.assertEqual([r["circle"] for r in d["rows"]], ["", ""])
        self.put(d["rows"], d["seen"])
        self.assertEqual(self.settings(), before)

    def test_a_mark_saves_comes_back_and_can_be_taken_off(self):
        for brand_id in (BAKERY, CLINIC):
            self.mark(brand_id, (True, "close"), (False, "wide"), (False, ""))
            self.assertEqual([r["circle"] for r in PI.read(brands.load(brand_id))["rows"]], ["close", "wide", ""])
            self.assertNotIn("circle", self.settings(brand_id)[2])
        rows = self.now()["rows"]
        rows[0]["circle"] = ""
        rows[1].pop("circle")                                                    # a table from the chat that does not speak of it
        self.put(rows)
        self.assertEqual([p.get("circle") for p in self.settings()], [None, "wide", None])

    def test_a_mark_nobody_knows_is_ignored_and_left_alone(self):
        for odd in ("medium", 7, ["wide"], None):
            brands.update(BAKERY, {"pillars": [{"id": "rye", "name": "Rye", "focus": True, "circle": odd}, {"id": "ovens", "name": "Ovens", "focus": True, "circle": "wide"}]})
            before, rows = self.settings(), self.now()["rows"]
            self.assertEqual([r["circle"] for r in rows], ["", "wide"])
            self.put(rows)
            self.assertEqual(self.settings(), before)
            inputs = T.planning_inputs(brands.load(BAKERY))
            self.assertNotIn("circle", inputs["pillars"][0])
            self.assertEqual(inputs["pillar_mix_note"], "")
        with self.assertRaisesRegex(StudioError, "close, wide or empty"):
            self.put([dict(rows[0], circle="medium")])

    def test_planning_gets_each_mark_and_the_note_only_when_most_marked_focus_pillars_are_wide(self):
        C, W = (True, "close"), (True, "wide")
        for brand_id in (BAKERY, CLINIC):
            for marks, noted in (((W,), False), ((W, (True, "")), False), ((W, (False, "wide")), False), ((W, C), False), ((W, C, C), False), ((W, W, C, C), False),
                                 ((W, W), True), ((W, W, C), True), ((W, W, (True, ""), (True, ""), (False, "close")), True)):
                page = T.planning_brief(self.mark(brand_id, *marks))
                self.assertEqual(T.MOSTLY_WIDE in page, noted, marks)
                self.assertEqual((page.count("Reaches: likely buyers (close)"), page.count("Reaches: more people (wide)")),
                                 tuple(sum(m == k for _f, m in marks) for k in ("close", "wide")))

    def test_the_command_shows_the_mark_and_a_suggested_table_never_carries_one(self):
        self.mark(BAKERY, (True, "wide"), (True, "wide"))
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            PI.cli_pillars(["--brand", BAKERY])
        self.assertIn("reaches: more people (wide)", said.getvalue())
        self.assertIn("A note, never a stop: " + T.MOSTLY_WIDE, said.getvalue())
        brands.update(BAKERY, {"pillars": []})
        PI.suggest(brands.load(BAKERY), [{"name": "Sourdough", "topics": [], "circle": "wide"}])
        self.assertEqual([r["circle"] for r in PI.view(brands.load(BAKERY))["rows"]], [""])

    def test_the_page_shows_the_note_the_moment_it_is_true(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node isn't installed here")
        self.mark(BAKERY, (True, "wide"), (True, "close"))
        run = """(async () => { scope = '%s'; await go('#pillars'); const b = document.querySelector('#view-pillars'), out = [showing(b)];
          const pick = (i, v) => { const s = b.querySelectorAll('[data-pl="circle"]')[i]; s.value = v; document.heard.input.forEach(f => f({target: s})); out.push(showing(b)); };
          pick(1, 'wide'); pick(1, ''); return out; })()""" % BAKERY
        given = {"web": str(WEB), "hash": "#home", "steps": [], "run": run,
                 "answers": {"api/snapshot": self.get("/api/snapshot"), "api/pillars?client=" + BAKERY: self.get("/api/pillars?client=" + BAKERY)}}
        out = subprocess.run([node, str(Path(__file__).with_name("mini_page.js"))], input=json.dumps(given), capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr[-1500:])
        first, wide, off = json.loads(out.stdout)[0]
        self.assertIn('aria-label="Who Subject 0 reaches"', first)
        self.assertRegex(first, r'<option value="wide" selected>More people')
        self.assertEqual([T.MOSTLY_WIDE in x for x in (first, wide, off)], [False, True, False])
        self.assertIn(">Not saved yet</span>", wide)


class TestASuggestedTable(PillarCase):
    """The AI puts a first table on the page; only the person's Save makes it theirs."""
    ROWS = [{"name": "Sourdough", "topics": ["Flat loaves", "Starters"], "focus": True, "never": "Say it is easy"}, {"name": "Ovens", "topics": ["Steam"]}]

    def setUp(self):
        PillarCase.setUp(self)
        brands.update(BAKERY, {"pillars": []})
        self.at = Path(self.bakery.path(*PI.SUGGESTED))
        self.new = Path(self.tmp.name, "p.json")
        self.new.write_text(json.dumps({"rows": self.ROWS}), encoding="utf-8")

    def run_it(self, *args):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            code = PI.cli_pillars(["--brand", BAKERY] + list(args))
        return code, said.getvalue()

    def page(self):
        return self.get("/api/pillars?client=" + BAKERY)

    def test_it_is_on_the_page_as_a_draft_and_the_command_says_where(self):
        empty = self.page()
        self.assertNotIn("draft", empty)
        with mock.patch.object(PI.door, "PORT", 8649):
            code, said = self.run_it("--suggest", str(self.new))
        self.assertEqual((code, said.count("\n")), (0, 1))
        self.assertIn("Put 2 suggested pillars on the page", said)
        self.assertIn("Nothing is saved until they press Save there: http://127.0.0.1:8649/?client=%s#pillars" % BAKERY, said)
        d = self.page()
        self.assertEqual((d["draft"], d["seen"]), (True, empty["seen"]))                         # still the saved table's mark
        self.assertEqual([(r["name"], r["topics"], r["focus"], r["never"]) for r in d["rows"]],
                         [("Sourdough", ["Flat loaves", "Starters"], True, "Say it is easy"), ("Ovens", ["Steam"], False, "")])
        code, said = self.run_it()
        self.assertIn("has no pillars yet", said)
        self.assertNotIn("Sourdough", said)                                                      # the chat never takes it for saved

    def test_saving_it_on_the_page_makes_it_theirs_and_the_suggestion_is_gone(self):
        self.run_it("--suggest", str(self.new))
        d = self.page()
        d["rows"][0]["name"] = "Bread"
        got = self.client.post("/api/pillars", json={"client": BAKERY, "seen": d["seen"], "rows": d["rows"]})
        self.assertEqual((got.status_code, [r["id"] for r in got.get_json()["rows"]]), (200, ["bread", "ovens"]))
        self.assertNotIn("draft", got.get_json())
        self.assertFalse(self.at.exists())
        self.assertEqual([p["name"] for p in brands.load(BAKERY).data["pillars"]], ["Bread", "Ovens"])

    def test_a_save_from_the_chat_takes_it_away_and_a_refused_one_leaves_it(self):
        self.run_it("--suggest", str(self.new))
        with self.assertRaises(StudioError):
            self.put([{"name": "", "topics": ["Steam"]}])
        self.assertTrue(self.at.exists())
        self.assertEqual(self.run_it("--save", str(self.new))[0], 0)
        self.assertFalse(self.at.exists())

    def test_a_brand_with_pillars_is_refused_and_never_shown_one(self):
        self.run_it("--suggest", str(self.new))
        brands.update(BAKERY, {"pillars": [{"id": "rye", "name": "Rye"}]})
        self.assertEqual([r["name"] for r in self.page()["rows"]], ["Rye"])
        self.assertNotIn("draft", self.page())
        self.at.unlink()
        code, said = self.run_it("--suggest", str(self.new))
        self.assertEqual((code, self.at.exists()), (1, False))
        self.assertIn("has pillars already", said)

    def test_a_table_that_could_not_be_saved_is_never_shown(self):
        for rows in ([{"name": "", "topics": ["Steam"]}], [{"name": "Rye", "topics": ["a"]}, {"name": "Oven", "topics": ["A"]}], [], "rows"):
            self.new.write_text(json.dumps({"rows": rows}), encoding="utf-8")
            self.assertEqual((self.run_it("--suggest", str(self.new))[0], self.at.exists()), (1, False), rows)
        for kept in ("{", "[]", json.dumps({"brand": "stride-physio", "rows": self.ROWS}), json.dumps({"brand": BAKERY, "rows": [{"name": "x" * 90}]})):
            self.at.write_text(kept, encoding="utf-8")                                            # changed by hand, or another brand's
            self.assertNotIn("draft", self.page(), kept)

    def test_nothing_else_reads_it(self):
        from smf.studio import contract as K
        rules = Path(brands.ROOT, "playbooks", "profiles.json")
        rules.parent.mkdir(parents=True, exist_ok=True)
        rules.write_text((WEB.parents[2] / "playbooks" / "profiles.json").read_text(encoding="utf-8"), encoding="utf-8")

        def seen():
            brand = brands.load(BAKERY)
            topic = dict(T.new_topic("Why rye keeps", source_ref="pillar:sourdough", pillar="sourdough"), status="approved")
            return {"settings": brand.data, "planning": T.planning_brief(brand), "says": T.pillar_says(brand, "sourdough"), "table": PI.read(brand),
                    "brief": K.build_contract(brand, "person", "instagram", topic, "three-tips", "reach").markdown,
                    "check": brands.placeholder_notes(brand), "map": {k: v for k, v in MV.build(brand).items() if k != "updated"}}
        before = seen()
        self.run_it("--suggest", str(self.new))
        self.assertTrue(self.at.exists())
        self.assertEqual(seen(), before)
        named = [p.name for p in (WEB.parents[1]).rglob("*.py") if "pillars-suggested" in p.read_text(encoding="utf-8")]
        self.assertEqual(named, ["pillars.py"])

    def test_the_page_opens_it_ready_to_save(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node isn't installed here")
        self.run_it("--suggest", str(self.new))
        snap, there = self.get("/api/snapshot"), "api/pillars?client=" + BAKERY
        saved = {k: v for k, v in self.page().items() if k != "draft"}
        run = """(async () => { scope = '%s'; await go('#pillars'); const b = document.querySelector('#view-pillars'), look = () => showing(b), first = look();
          document.heard.click.forEach(f => f({target: b.querySelector('[data-pl-save]'), preventDefault() {}})); await go('#pillars'); return [first, look()]; })()""" % BAKERY
        given = {"web": str(WEB), "hash": "#home", "steps": [], "run": run, "answers": {"api/snapshot": snap, there: self.page(), "api/pillars": saved}}
        out = subprocess.run([node, str(Path(__file__).with_name("mini_page.js"))], input=json.dumps(given), capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr[-1500:])
        first, after = json.loads(out.stdout)[0]
        self.assertIn("Worked out from your answers. Change anything, then press Save. Nothing is used until you do.", first)
        self.assertIn("Sourdough", first)
        self.assertIn(">Not saved yet</span>", first)
        self.assertRegex(first, r"data-pl-save>Save<")
        self.assertNotIn("You have none yet", first)
        self.assertRegex(after, r"data-pl-save disabled>Save<")
        self.assertNotIn("Worked out from your answers", after)


class TestThePageAndTheCommand(PillarCase):
    def test_the_page_reads_saves_and_is_refused_in_words(self):
        d = self.get("/api/pillars?client=" + BAKERY)
        self.assertEqual((d["posts"]["bread-at-home"], len(d["rows"])), (2, 2))
        d["rows"][0]["name"] = "Bread"
        send = lambda **more: self.client.post("/api/pillars", json=dict({"client": BAKERY, "seen": d["seen"], "rows": d["rows"]}, **more))
        got = send()
        self.assertEqual((got.status_code, got.get_json()["rows"][0]["name"]), (200, "Bread"))
        self.assertEqual(send().status_code, 409)                               # the same page again: it is the older one now
        self.assertIn("which version", send(seen=None).get_json()["error"])
        self.assertEqual(send(client="nobody").status_code, 404)

    def test_looking_writes_nothing(self):
        before = snapshot(self.tmp.name)
        self.get("/api/pillars?client=" + BAKERY)
        self.assertEqual(snapshot(self.tmp.name), before)

    def test_the_command_shows_and_saves(self):
        new = Path(self.tmp.name, "p.json")
        new.write_text(json.dumps({"rows": [{"name": "Sourdough", "topics": ["Flat loaves"], "focus": True}]}), encoding="utf-8")
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            self.assertEqual(PI.cli_pillars(["--brand", BAKERY, "--save", str(new)]), 0)
            self.assertEqual(PI.cli_pillars(["--brand", BAKERY, "--save", str(new) + ".gone"]), 1)
        self.assertRegex(said.getvalue(), r"\* Sourdough  \[sourdough\]")

    def test_it_has_a_tab_under_plan_and_two_shortcuts(self):
        read = lambda n: (WEB / n).read_text(encoding="utf-8")
        self.assertIn("pillars: 'Pillars'", read("plan.js"))
        for page in ("settings.js", "map.js"):
            self.assertIn("#pillars", read(page), page)
        self.assertNotRegex(read("pillars.js"), r"method:|sendBeacon|XMLHttpRequest")


if __name__ == "__main__":
    unittest.main()
