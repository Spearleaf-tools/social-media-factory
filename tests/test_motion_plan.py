"""Tests for the graphics a talking clip carries: the beat file, its quoted words and its checks.

Invented bakery recording only; no network, no browser, no media.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from smf.studio import grounding                                          # noqa: E402
from smf.video import common, motion_cli                                  # noqa: E402
from smf.video import motion_plan as M                                    # noqa: E402
from smf.video.common import VideoError                                   # noqa: E402
from tests import test_variants as VT                                     # noqa: E402

REC = VT.REC                                     # a space, an apostrophe and an accent in the folder name
OPENING = {"from": "Most dense loaves", "to": "underproofed", "layout": "screen", "cues": {"loaf": "underproofed"},
           "screen_words": "Underproofed"}
CLOCK = {"from": "Watch the dough", "to": "not the clock", "layout": "over", "cues": {"clock": "clock"},
         "screen_words": "Watch the dough"}


class MotionCase(VT.VariantCase):
    def design(self, *beats, **extra):
        path = M.design_path(self.bakery, REC, "A1")
        common.write_json_atomic(path, dict({"clip": "A1", "beats": list(beats)}, **extra))
        return path

    def one(self, *beats):
        if beats:
            self.design(*beats)
        return M.check(self.bakery, REC, ["A1"])[0]

    def refused(self, beat, *expected):
        r = self.one(beat)
        self.assertFalse(r["ok"], r)
        for words in expected:
            self.assertIn(words, " ".join(r["problems"]))

    def recut(self, pieces):
        self.bakery_clips[0] = dict(self.bakery_clips[0], pieces=pieces)
        self.write_report(self.bakery, self.bakery_clips)


class TestAnchors(MotionCase):
    def test_a_good_design_passes_and_the_times_come_from_the_words(self):
        r = self.one(OPENING, CLOCK)
        self.assertTrue(r["ok"], r["problems"])
        first, second = r["beats"]
        self.assertEqual(first["start"], 0.2)                    # 0.3 of silence, less the tenth it leads by
        self.assertAlmostEqual(first["cues"]["loaf"], 5 * 0.38, delta=0.02)
        self.assertGreater(second["start"], first["end"])
        self.assertNotIn("start", json.loads(Path(M.design_path(self.bakery, REC, "A1")).read_text("utf-8"))["beats"][0])

    def test_a_recut_moves_the_times_with_no_edit_to_the_file(self):
        before = self.one(CLOCK)["beats"][0]
        saved = Path(M.design_path(self.bakery, REC, "A1")).read_bytes()
        pieces = self.bakery_clips[0]["pieces"]
        self.recut([[pieces[0][0] + 1.14, pieces[0][1]], pieces[1]])     # three words off the front
        after = self.one()["beats"][0]
        self.assertAlmostEqual(before["start"] - after["start"], 1.14, delta=0.02)
        self.assertEqual(Path(M.design_path(self.bakery, REC, "A1")).read_bytes(), saved)

    def test_a_beat_a_recut_removed_is_reported_and_left_out_every_time(self):
        self.assertTrue(self.one(OPENING, CLOCK)["ok"])
        self.recut(self.bakery_clips[0]["pieces"][1:])
        for _again in range(2):
            r = self.one()
            self.assertTrue(r["ok"], r["problems"])
            self.assertEqual([b["n"] for b in r["beats"]], [2])
            self.assertIn("Beat 1", r["dropped"][0])
            self.assertIn("opens differently", r["dropped"][0])

    def test_losing_every_beat_is_not_a_pass(self):
        self.assertTrue(self.one(OPENING)["ok"])
        self.recut(self.bakery_clips[0]["pieces"][1:])
        r = self.one()
        self.assertFalse(r["ok"])
        self.assertIn("nothing to check", r["problems"][0])

    def test_missing_repeated_and_overlapping_are_refused(self):
        self.refused(dict(CLOCK, **{"from": "Feed the starter"}), "are not said there")
        self.refused(dict(CLOCK, **{"from": "the dough"}), "are said 2 times")
        self.refused(dict(CLOCK, **{"from": {"words": "the dough", "nth": 3}}), "from 1 to 2")
        self.refused(dict(CLOCK, cues={"clock": "banana"}), "banana")
        self.assertTrue(self.one(dict(CLOCK, **{"from": {"words": "the dough", "nth": 2}}))["ok"])
        r = self.one(CLOCK, CLOCK)
        self.assertIn("may not overlap", " ".join(r["problems"]))

    def test_length_shape_and_typos_are_refused(self):
        self.refused(dict(CLOCK, **{"from": "clock", "to": "clock", "cues": {}}), "A beat lasts")
        self.refused(dict(CLOCK, layout="sideways"), "layout")
        self.refused(dict(CLOCK, screenwords="Nine"), "screenwords")
        self.refused(dict(CLOCK, cues={"accent": "clock"}), "cannot be a cue name")

    def test_sentence_times_only_is_refused_plainly(self):
        path = os.path.join(common.transcriptions_dir(self.bakery, REC), common.TRANSCRIPT_FILE)
        common.write_json_atomic(path, {"segments": [{"start": 0, "end": 4, "text": "Watch the dough."}]})
        self.design(CLOCK)
        with self.assertRaises(VideoError) as cm:
            M.check(self.bakery, REC)
        self.assertIn("sentence times only", str(cm.exception))

    def test_nothing_written_is_not_a_pass(self):
        with self.assertRaises(VideoError):
            M.check(self.bakery, REC)
        self.assertFalse(M.check(self.bakery, REC, ["A1"])[0]["ok"])
        self.design()
        self.assertFalse(M.check(self.bakery, REC)[0]["ok"])

    def test_version_speed_and_trim_move_the_beats_and_their_cues(self):
        beats = self.one(CLOCK)["beats"]
        recipe = {"trim": "head", "trim_seconds": 0.2, "speed": 1.05}
        moved = M.on_version(beats, recipe, 20.0)[0]
        self.assertAlmostEqual(moved["start"], (beats[0]["start"] - 0.2) / 1.05, delta=0.002)
        self.assertAlmostEqual(moved["cues"]["clock"], beats[0]["cues"]["clock"] / 1.05, delta=0.002)


class TestWords(MotionCase):
    def test_nine_words_are_refused_and_eight_are_not(self):
        eight = "watch the dough not the clock the dough"
        self.assertTrue(self.one(dict(CLOCK, screen_words=eight))["ok"])
        self.refused(dict(CLOCK, screen_words=eight + " clock"), "9 words")
        self.refused(dict(CLOCK, html="<p>%s</p><p>clock</p>" % eight), "9 words")

    def test_a_number_has_to_be_said_or_come_from_a_named_fact(self):
        self.refused(dict(CLOCK, screen_words="40 loaves"), "number 40")
        self.refused(dict(CLOCK, screen_words="Twelve loaves"), "number 12")
        self.refused(dict(CLOCK, html="<svg><text>18%</text></svg>"), "number 18")
        self.refused(dict(CLOCK, css=".x::after{content:'7 days'}"), "number 7")
        self.refused(dict(CLOCK, screen_words="40 loaves", source="fact:nope"), "does not point at anything")
        fact = grounding.add_fact(self.bakery, "We bake 40 loaves every morning.", "the bake log")
        self.assertTrue(self.one(dict(CLOCK, screen_words="40 loaves", source="fact:" + fact["id"]))["ok"])
        self.refused(dict(CLOCK, screen_words="40 loaves"), "number 40")       # in the files is not enough: name it

    def test_words_not_said_are_listed_for_the_person(self):
        r = self.one(dict(CLOCK, screen_words="Before: the clock"))
        self.assertTrue(r["ok"], r["problems"])
        self.assertEqual(r["not_said"], ["Before:"])

    def test_the_brands_banned_words_and_claims_reach_the_screen_words(self):
        self.bakery = VT.brands.update("maple-and-main", {"never_mention": ["Rival Ovens"],
                                                          "compliance": {"drop_terms": ["miracle"],
                                                                         "hold_terms": ["allergen"],
                                                                         "disclaimer": "Ask us about allergens.",
                                                                         "sign_off_by": "Ava Lindqvist"}})
        self.refused(dict(CLOCK, screen_words="Miracle dough"), "never publishes")
        self.refused(dict(CLOCK, screen_words="Rival Ovens"), "Rival Ovens")
        r = self.one(dict(CLOCK, screen_words="Allergen free"))
        self.assertEqual((r["gate"], r["sign_off_by"]), ("HOLD", "Ava Lindqvist"))


class TestTheContractAndTheCommand(MotionCase):
    def test_the_contract_carries_the_words_the_stage_and_the_look(self):
        grounding.add_fact(self.bakery, "We bake 40 loaves every morning.", "the bake log")
        page = Path(M.write_contract(self.bakery, REC, "A1")).read_text("utf-8")
        for words in ("Watch the dough, not the clock.", "--stage-bottom", "fact:", "--accent", "nth", "your page"):
            self.assertIn(words, page)
        self.assertNotIn("\u2014", page)
        left, top, right, bottom = M.stage_for(self.bakery, self.bakery_clips[0], M.gate.GateRules.for_brand(self.bakery),
                                               "SHIP")
        self.assertTrue(left < right and top < bottom < 1300)

    def test_the_command_says_what_is_wrong_and_returns_one(self):
        self.design(dict(CLOCK, screen_words="40 loaves"))
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            code = motion_cli.cli_motion(["check", "--brand", "maple-and-main", "--recording", REC])
            made = motion_cli.cli_motion(["contract", "--brand", "maple-and-main", "--recording", REC])
        self.assertEqual((code, made), (1, 0))
        self.assertIn("to fix: Beat 1", said.getvalue())


if __name__ == "__main__":
    unittest.main()
