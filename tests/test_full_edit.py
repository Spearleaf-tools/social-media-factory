"""Tests for a clip edited from its first frame to its last: the brand's rules, the tight cut and the design's checks.

Invented bakery recording only; no network, no browser, no media.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from smf.brands import BrandError                                         # noqa: E402
from smf.studio.render import library, motion                          # noqa: E402
from smf.video import edit_rules, fine_cut, overlays                      # noqa: E402
from smf.video import motion_clip as MC                                   # noqa: E402
from smf.video import motion_plan as M                                    # noqa: E402
from smf.video import variants as V                                       # noqa: E402
from smf.video.common import VideoError, probe_duration                             # noqa: E402
from tests import test_motion_plan as TP                                  # noqa: E402

FULL = {"style": "full", "close_seconds": [2, 3], "face_share": [0.1, 0.3], "effects": [0, 2], "change_every": 3}


def beat(start, end, layout, way, words="", **more):
    return dict({"from": start, "to": end, "layout": layout, "way": way, "screen_words": words, "cues": {},
                 "html": "<p>%s</p>" % words}, **more)


WHOLE = [beat("Most dense", "underproofed", "split", "crossed-out", "dense loaves", cues={"dense": "dense"}),
         beat("People trust", "recipe time", "screen", "matched-pair", "trust the recipe", cues={"recipe": "recipe"}),
         beat("the kitchen", "is cold", "rect", "real-thing", "kitchen is cold"),
         beat("and the dough", "gets there", "screen", "amount-moves", "never gets there", cues={"never": "never"}),
         beat("I tell", "same thing", "rect", "mid-action", "the same thing")]


class FullCase(TP.MotionCase):
    def setUp(self):
        super().setUp()
        self.set(**FULL)

    def set(self, **edit):
        self.bakery.data.setdefault("video", {})["edit"] = edit

    def whole(self, *beats, **extra):
        self.design(*(beats or WHOLE), **dict({"idea": "Cold dough is slow", "signature": "The dough under its cloth"}, **extra))
        return M.check(self.bakery, TP.REC, ["A1"])[0]

    def problems(self, *beats, **extra):
        return " ".join(self.whole(*beats, **extra)["problems"])


class TestTheRules(FullCase):
    def test_a_brand_that_asks_for_nothing_is_edited_as_before(self):
        self.set()
        self.assertFalse(edit_rules.is_full(self.bakery))
        self.assertIs(edit_rules.dressed(self.bakery), self.bakery)
        r = self.one(TP.OPENING, TP.CLOCK)
        self.assertEqual((r["ok"], r["full"], r["punches"]), (True, False, []))

    def test_a_number_that_makes_no_sense_is_refused(self):
        for bad in ({"face_share": [0.5, 0.2]}, {"music": 0.9}, {"effects": 3}, {"still_most": True}):
            self.set(**bad)
            with self.assertRaises(VideoError):
                edit_rules.rules(self.bakery)

    def test_the_rulebook_is_read_only_from_the_brands_own_folder(self):
        self.set(rulebook="Brand/video-look.md")
        Path(self.bakery.path("Brand", "video-look.md")).write_text("Flour on everything.", "utf-8")
        self.assertEqual(edit_rules.rulebook(self.bakery), "Flour on everything.")
        for elsewhere in ("../other/Brand/video-look.md", "Brand/not-there.md"):
            self.set(rulebook=elsewhere)
            with self.assertRaises(VideoError):
                edit_rules.rulebook(self.bakery)


class TestTheDesign(FullCase):
    def test_a_whole_design_passes_with_no_hole_between_its_pictures(self):
        r = self.whole(punch=[{"from": "Watch the", "to": "dough", "zoom": 1.2}])
        self.assertTrue(r["ok"], r["problems"])
        self.assertTrue(r["full"])
        self.assertEqual(len(r["punches"]), 1)
        for a, b in zip(r["beats"], r["beats"][1:4]):
            self.assertEqual(a["end"], b["start"])

    def test_what_keeps_it_from_being_a_full_edit_is_said(self):
        self.assertIn("\"idea\" is missing", self.problems(idea=""))
        self.assertIn("opens on frame one", self.problems(*WHOLE[1:]))
        self.assertIn("alone for the last", self.problems(*WHOLE[:3]))
        self.assertIn("same layout", self.problems(WHOLE[0], dict(WHOLE[1], layout="split"), *WHOLE[2:]))
        self.assertIn("need a \"way\"", self.problems(dict(WHOLE[0], way=None), *WHOLE[1:]))
        self.assertIn("use the same way", self.problems(*[dict(b, way="crowd") for b in WHOLE]))
        self.assertIn("not said in the clip", self.problems(dict(WHOLE[0], html="<p>dense bricks</p>"), *WHOLE[1:]))

    def test_a_close_up_stays_off_the_graphics(self):
        self.assertIn("already covers", self.problems(punch=[{"from": "trust the", "to": "recipe", "zoom": 1.2}]))
        self.assertIn("zoom", self.problems(punch=[{"from": "Watch the", "to": "dough", "zoom": 2}]))


class TestTheSpeakersWindow(unittest.TestCase):
    WIDE = {"width": 1920, "height": 1080}

    def test_with_the_captions_resting_the_footage_fills_the_window(self):
        for frame in ((0, overlays.SPLIT_TOP, 1080, 1160), (90, 800, 900, 860)):
            w = MC._window([0.4, 0.2, 0.55, 0.55], self.WIDE, {"found": False}, 1210, frame, fills=True)
            self.assertEqual(w["size"], list(frame[2:]))
            x, y, wide, high = w["crop"]
            self.assertAlmostEqual(wide / high, frame[2] / frame[3], delta=0.01)        # never stretched
            self.assertTrue(x <= 0.4 * 1920 and x + wide >= 0.55 * 1920 and y <= 0.2 * 1080 and y + high >= 0.55 * 1080)

    def test_a_head_that_would_not_fit_goes_back_to_the_smaller_window(self):
        shape, box = {"width": 1080, "height": 1920}, [0.1, 0.1, 0.9, 0.9]
        self.assertEqual(MC._window(box, shape, {"found": False}, 1210, fills=True), MC._window(box, shape, {"found": False}, 1210))


class TestTheTightCut(unittest.TestCase):
    @staticmethod
    def words(*said):
        return [{"word": w, "start": a, "end": b} for w, a, b in said]

    def test_a_false_start_goes_and_a_word_said_twice_on_purpose_stays(self):
        def gone(text):
            return [w["word"] for w in fine_cut.stutters([{"word": w} for w in text.split()])]
        self.assertEqual(gone("we bake we bake bread"), ["we", "bake"])
        self.assertEqual(gone("the the dough"), ["the"])
        self.assertEqual(gone("it is very very cold"), [])

    def test_only_a_tight_brand_loses_its_short_pauses(self):
        words = self.words(("Watch", 1.0, 1.3), ("the", 1.9, 2.1), ("dough", 2.15, 2.6))
        natural, none = fine_cut.plan_segment(0.8, 3.0, words)
        tight, some = fine_cut.plan_segment(0.8, 3.0, words, settings=fine_cut.TIGHT)
        self.assertEqual((len(natural), len(none)), (1, 0))
        self.assertEqual((len(tight), len(some)), (2, 1))
        self.assertAlmostEqual(some[0][1] - some[0][0], 0.6 - 0.15, delta=0.01)


@unittest.skipUnless(TP.VT.TV.HAS_VIDEO, TP.VT.TV.NEEDS_VIDEO)
class TestTheTightFile(TP.VT.RealClipsCase):
    def test_many_joins_do_not_make_it_longer(self):
        source, out = os.path.join(self.tmp.name, "in.mp4"), os.path.join(self.tmp.name, "out.mp4")
        self.ffmpeg("-f", "lavfi", "-i", "testsrc=s=160x90:r=25:d=6", "-f", "lavfi", "-i", "sine=d=6", "-c:v", "libx264", "-c:a", "aac",
                    "-shortest", source)
        pieces = [[i * 0.4, i * 0.4 + 0.28] for i in range(14)]
        fine_cut.encode_whole(source, pieces, out, 25.0)
        self.assertAlmostEqual(probe_duration(out), 14 * 0.28, delta=0.06)


class TestReadingSpokenWords(unittest.TestCase):
    def test_words_that_are_heard_need_less_rest(self):
        arrivals = [(0.5, 2), (1.0, 1)]
        self.assertLess(motion.read_by(arrivals, motion.SPOKEN_HOLD, motion.SPOKEN_WORDS), motion.read_by(arrivals))


class TestWhatIsDrawnOverTheFootage(FullCase):
    def composed(self, scratch, **more):
        words = [{"word": w, "start": i * 0.4, "end": i * 0.4 + 0.3} for i, w in enumerate("the dough never gets there".split())]
        return overlays.compose(overlays.look_for(self.bakery), "fullbleed", scratch, duration=4.0,
                                lines=overlays.caption_lines(words), **more)

    @TP.VT.draws
    def test_a_design_is_not_hidden_by_the_stamp_and_the_stamp_is_still_there(self):
        with tempfile.TemporaryDirectory() as tmp:
            low, high = (self.composed(tmp, preview_for="", stamp_low=s).layer("preview").rect for s in (True, False))
        self.assertGreater(low[1], high[3])
        self.assertLessEqual(low[3], overlays.CANVAS_H)

    @TP.VT.draws
    def test_captions_rest_only_while_a_graphic_speaks(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = {"recipe": V.effective(V.RECIPES[0]), "crop": {"x": 0, "y": 0, "w": 404, "h": 720}, "overlays": self.composed(tmp),
                   "fps": 25.0, "head": 0.0, "tail": 0.0, "kept": 4.0, "length_out": 4.0, "need_disclaimer": False, "preview": False,
                   "bed": ""}
            g = {"n": 1, "layout": "screen", "start": 1.0, "end": 2.0, "file": "g.mov"}
            speaking, silent = (" ".join(V.build_command("ffmpeg", "in.mp4", "out.mp4", dict(job, graphics=[dict(g, speaks=s)])))
                                for s in (True, False))
        self.assertIn("enable='not(between(t,1.000,1.999))'", speaking)
        self.assertNotIn("not(between", silent)

    def test_the_brands_logos_can_be_drawn_and_nothing_outside_its_folder(self):
        logo = Path(self.bakery.kit_dir) / "logos" / "sheaf.png"
        logo.parent.mkdir(parents=True, exist_ok=True)
        logo.write_bytes(b"x")
        self.assertEqual(library.brand_image(self.bakery, "Brand/brand-kit/logos/sheaf.png"), logo)
        with self.assertRaises(BrandError):
            library.brand_image(self.bakery, "Brand/brand-kit/logos/../../voice.png")


if __name__ == "__main__":
    unittest.main()
