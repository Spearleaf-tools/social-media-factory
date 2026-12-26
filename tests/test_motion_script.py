"""Pictures planned before filming: the plan beside a script, its checks, what to film, and finding it again after.

    python -m unittest tests.test_motion_script -v

Invented bakery script and recording only; no network, no browser, no media.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from smf.scripts import ScriptsError                                      # noqa: E402
from smf.scripts import manifest as M                                     # noqa: E402
from smf.scripts import paths as P                                        # noqa: E402
from smf.video import motion_cli                                          # noqa: E402
from smf.video import motion_script as S                                  # noqa: E402
from tests import test_variants as VT                                     # noqa: E402

BATCH = "week 1"
SCRIPT = """# Why loaves come out dense

- Brand: maple-and-main
- Batch: week 1
- Script: 01
- Format: talk + one point
- Styles: talk, then prop or place at line 1, then talk at line 2

## Opening

Promise: why loaves come out dense
Style: talk
On screen: Dense loaf?
Show: Ava holds up a flat loaf.
Say: Most dense loaves are simply underproofed.

## Line 1

Style: prop or place
Say: People trust the recipe time, the kitchen is cold, and the dough never gets there.
Show: Ava leans on the cold bench.
Editor: The dough waits at a snowy bus stop in a scarf.

## Line 2

Style: talk
Say: I tell every class the same thing. Watch the dough, not the clock.
Show: Ava looks up from the bowl.
On screen: Watch the dough

## Call to action

Kind: none
"""
GOOD = {"line-1": {"layout": "screen", "way": "borrowed-scene", "look": "scene", "film": "The cold window, close"},
        "line-2": {"layout": "over", "way": "crossed-out", "look": "flat-shapes", "seen": "A clock slides under a tea towel."}}


class PlanCase(VT.VariantCase):
    def setUp(self):
        super().setUp()
        M.create_batch(self.bakery, BATCH)
        M.add_pitches(self.bakery, BATCH, [{"title": "Why loaves come out dense", "job": "trust", "speaker": "person",
                                            "source_ref": "what Ava says at the counter",
                                            "take": "Watch the dough, not the clock.",
                                            "take_ref": "Inputs/Recordings/%s/Transcriptions/transcript.json" % VT.REC}])
        M.set_status(self.bakery, BATCH, ["01"], "approved")
        self.script = Path(P.file_in_batch(self.bakery, BATCH, M.load(self.bakery, BATCH)["scripts"][0]["script_file"]))
        self.script.write_text(SCRIPT, encoding="utf-8")
        self.file = Path(S.plan_path(self.bakery, BATCH, "01"))

    def saved(self):
        return json.loads(self.file.read_text(encoding="utf-8"))

    def fill(self, **more):
        S.start(self.bakery, BATCH, "01")
        plan = self.saved()
        for row in plan["pictures"]:
            row.update(GOOD.get(row["part"], {}), **more.get(row["part"].replace("-", "_"), {}))
        self.file.write_text(json.dumps(plan), encoding="utf-8")

    def check(self):
        return S.check(self.bakery, BATCH, "01")

    def refused(self, words, **more):
        self.fill(**more)
        self.assertIn(words, " ".join(self.check()["problems"]))

    def run_cli(self, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = motion_cli.cli_motion(["plan", "--brand", "maple-and-main", "--batch", BATCH, "--script", "1"] + list(extra))
        return code, out.getvalue()


class TestThePlan(PlanCase):
    def test_it_starts_from_the_editors_column_and_the_script_never_changes(self):
        self.assertIsNone(S.load(self.bakery, BATCH, "01"))
        self.assertEqual(S.start(self.bakery, BATCH, "01"), (True, []))
        rows = {r["part"]: r for r in self.saved()["pictures"]}
        self.assertEqual(self.file.name, "01.pictures.json")
        self.assertEqual(list(rows), ["opening", "line-1", "line-2"])
        self.assertEqual((rows["opening"]["layout"], rows["line-1"]["layout"], rows["line-2"]["layout"]), ("face", "", ""))
        self.assertEqual(rows["line-1"]["seen"], "The dough waits at a snowy bus stop in a scarf.")
        self.assertEqual(rows["line-2"]["screen_words"], "Watch the dough")
        self.assertEqual(self.script.read_text(encoding="utf-8"), SCRIPT)

    def test_a_filled_plan_passes_and_reads_back_grouped_by_setup(self):
        self.fill()
        self.assertEqual(self.check()["problems"], [])
        plan = S.load(self.bakery, BATCH, "01")
        self.assertTrue(plan["current"])
        self.assertEqual([(s["style"], [r["part"] for r in s["rows"]]) for s in plan["setups"]],
                         [("talk", ["opening", "line-2"]), ("prop or place", ["line-1"])])
        self.assertTrue(all(s["how"] for s in plan["setups"]))
        row = plan["setups"][1]["rows"][0]
        self.assertEqual((row["show"], row["film"], row["name"]), ("Ava leans on the cold bench.", "The cold window, close", "Line 1"))

    def test_a_changed_line_is_asked_about_again_and_the_others_are_kept(self):
        self.fill()
        self.script.write_text(SCRIPT.replace("the kitchen is cold", "the kitchen is freezing"), encoding="utf-8")
        self.assertFalse(S.load(self.bakery, BATCH, "01")["current"])
        self.assertIn("Line 1 changed", " ".join(self.check()["problems"]))
        _new, changed = S.start(self.bakery, BATCH, "01")
        self.assertIn("Line 1 changed", changed[0])
        rows = {r["part"]: r for r in self.saved()["pictures"]}
        self.assertEqual((rows["line-1"]["layout"], rows["line-1"]["way"], rows["line-2"]["layout"]), ("", "borrowed-scene", "over"))

    def test_a_damaged_or_borrowed_plan_is_an_error_and_never_an_empty_one(self):
        for text in ("{not json", '{"pictures": {}}', '{"brand": "stride-physio", "batch": "week 1", "script": "01", "pictures": []}'):
            self.file.write_text(text, encoding="utf-8")
            with self.assertRaises(ScriptsError if "{not" not in text else Exception):
                S.load(self.bakery, BATCH, "01")
            with self.assertRaises(Exception):
                S.start(self.bakery, BATCH, "01")
            self.assertEqual(self.file.read_text(encoding="utf-8"), text)

    def test_checking_nothing_is_not_a_pass(self):
        with self.assertRaises(ScriptsError):
            self.check()


class TestTheChecks(PlanCase):
    def test_what_is_refused(self):
        self.refused("choose its \"layout\"", line_1={"layout": ""})
        self.refused("shows only the person", line_1={"layout": "face"})
        self.refused("say what is seen", line_1={"seen": ""})
        self.refused("words-to-pictures.md", line_1={"way": "sparkles"})
        self.refused("more than 8 words", line_1={"screen_words": "one two three four five six seven eight nine"})
        self.refused("Use those, or change the script", line_2={"screen_words": "Forget the clock"})
        self.refused("are not said there", line_1={"from": "People trust the oven"})
        self.refused("the number 40", line_1={"seen": "A shelf of 40 flat loaves."})

    def test_one_way_on_most_of_the_pictures_is_refused(self):
        more = {"layout": "screen", "way": "crowd", "look": "scene", "seen": "Loaves everywhere."}
        self.refused("use the same way (crowd)", opening=more, line_1=more, line_2=more)


class TestTheCommand(PlanCase):
    def test_it_starts_the_plan_then_says_what_is_left_then_what_to_film(self):
        code, out = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn("to fill in: Line 1", out)
        code, out = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("to fix: Line 1", out)
        self.fill()
        code, out = self.run_cli()
        self.assertEqual(code, 0, out)
        said, _, film = out.partition("What to film")
        self.assertLess(said.index("Line 1"), said.index("Line 2"))            # in the order it is said
        self.assertLess(film.index("Line 2"), film.index("Line 1"))            # and in the order it is filmed
        self.assertIn("Also film: The cold window, close", film)


class TestAfterFilming(PlanCase):
    def test_the_pictures_find_their_own_place_in_the_clip(self):
        self.fill()
        found = S.in_clip(self.bakery, BATCH, "01", VT.REC, "A1")
        self.assertEqual(found["said_differently"], [])
        self.assertEqual([b["way"] for b in found["beats"]], ["borrowed-scene", "crossed-out"])
        self.assertNotIn("film", found["beats"][0])
        times = [at for _name, at in found["placed"]]
        self.assertEqual(times, sorted(times))

    def test_a_line_said_differently_is_named(self):
        self.script.write_text(SCRIPT.replace("People trust the recipe time", "Folk believe the recipe card"), encoding="utf-8")
        self.fill()
        found = S.in_clip(self.bakery, BATCH, "01", VT.REC, "A1")
        self.assertEqual(len(found["beats"]), 1)
        self.assertIn("Line 1 was said differently", found["said_differently"][0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
