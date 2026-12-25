"""Designed graphics on the versions of a clip: when they are seen, where, and that they are really there.

    python -m unittest tests.test_motion_render -v

Invented bakery recording only. The last class films a graphic and makes a version, and is skipped, with
the reason, without the page renderer and the video tools.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from smf import brands                                                    # noqa: E402
from smf.video import common, gate                                        # noqa: E402
from smf.video import motion_clip as MC                                   # noqa: E402
from smf.video import overlays as O                                       # noqa: E402
from smf.video import variants as V                                       # noqa: E402
from smf.video import verify as VF                                        # noqa: E402
from tests import test_motion_plan as TP                                  # noqa: E402
from tests import test_render as TR                                       # noqa: E402
from tests import test_variants as VT                                     # noqa: E402

REC, TV = VT.REC, VT.TV
HTML = ("<svg width='1080' height='1920'><rect class='wall' width='1080' height='1920'/><g class='loaf'>"
        + "".join("<circle cx='%d' cy='%d' r='40'/>" % (180 + 120 * (i % 7), 700 + 120 * (i // 7)) for i in range(28))
        + "</g></svg><div class='say'>Cold</div>")
CSS = (".wall{fill:#103a60}.loaf{fill:#f4d9a0;animation:rise .4s linear calc(var(--cold) - .4s) both}"
       ".say{position:absolute;left:var(--stage-left);top:var(--stage-top);font:800 120px/1.2 'smf-display';color:#ffffff}"
       "@keyframes rise{from{transform:translateY(120px)}to{transform:none}}")
COLD = {"from": "the kitchen is cold", "to": "the kitchen is cold", "layout": "screen", "cues": {"cold": "cold"},
        "screen_words": "Cold", "html": HTML, "css": CSS}
FACE = {"found": True, "looked_at": 9, "box": [0.42, 0.38, 0.58, 0.56]}
CLOSE_UP = dict(FACE, box=[0.40, 0.30, 0.60, 0.60])


class ClipCase(TP.MotionCase):
    def planned(self, *beats, **kw):
        self.design(*beats)
        return self.plan(clip_ids=["A1"], **kw)["clips"][0]

    def left_out(self, words, *beats):
        self.design(*beats)
        with self.assertRaises(common.VideoError) as why:
            self.plan(clip_ids=["A1"])
        self.assertIn(words, str(why.exception))

    def approved(self, clip, by="Ava Lindqvist"):
        common.write_json_atomic(MC.M.motion_dir(self.bakery, REC, "approvals", clip["id"] + ".json"),
                                 {"seal": clip["motion"]["seal"], "by": by, "body": "A"})

    def standing(self, clip):
        return MC.standing(self.bakery, REC, clip, V.load_report(self.bakery, REC)[0])


class TestPlanning(ClipCase):
    def test_a_graphic_stays_on_until_its_words_can_be_read(self):
        written = self.one(COLD)["beats"][0]
        beat = self.planned(COLD)["motion"]["beats"][0]
        self.assertEqual(beat["start"], written["start"])
        self.assertGreater(beat["end"], written["end"])
        self.assertGreaterEqual(beat["seconds"] - beat["cues"]["cold"], V.SPEED_RANGE[1] * 1.0)
        self.assertAlmostEqual(beat["seconds"] * 30, round(beat["seconds"] * 30), delta=0.01)

    def test_no_room_to_read_is_refused_in_plain_words(self):
        clock = dict(TP.CLOCK, layout="screen", html=HTML, css=CSS.replace("--cold", "--clock"))
        self.left_out("seconds on screen for its words to be read", clock)
        self.left_out("under the opening card", dict(TP.OPENING, html=HTML, css=CSS.replace("--cold", "--loaf")))

    def test_a_first_graphic_with_the_cards_words_takes_its_place(self):
        first = dict(TP.OPENING, screen_words="Your loaf is not broken", html=HTML.replace("Cold", "Your loaf is not broken"),
                     css=CSS.replace("--cold", "--loaf"), to="People trust the recipe", cues={"loaf": "loaves"})
        motion = self.planned(first)["motion"]
        self.assertTrue(motion["opens"])
        self.assertLess(motion["beats"][0]["start"], 1.0)
        self.assertIn("credit line", " ".join(motion["notes"]))
        self.bakery_clips[0]["lower_third"] = "\u5c71\u7530"                # a credit nobody will see needs no font of its own
        self.write_report(self.bakery, self.bakery_clips)
        self.assertTrue(self.planned(first)["motion"]["opens"])

    def test_a_change_that_would_land_long_after_its_word_is_refused(self):
        beat = dict(COLD, **{"from": "Most dense loaves", "to": "trust the recipe", "cues": {"cold": "Most"}})
        self.left_out("changes on words that are said while the opening card is still up", beat)

    def test_versions_are_full_frame_and_still_far_enough_apart(self):
        full = [dict(r, format="fullbleed") for r in V.RECIPES]
        for slack in ({"head": 0.0, "tail": 0.0}, {"head": 2.0, "tail": 2.0}):
            self.assertEqual(len(V.choose_recipes(V.MAX_VERSIONS, "x", slack=slack, library=full)), V.MAX_VERSIONS)
        self.assertEqual({v["recipe"]["format"] for v in self.planned(COLD, n=6)["versions"]}, {"fullbleed"})

    def test_a_clip_with_no_design_is_planned_as_before(self):
        clip = self.plan(clip_ids=["B1"])["clips"][0]
        self.assertFalse({"motion", "plain"} & set(clip))
        self.assertEqual(self.standing(clip), "")

    @VT.draws
    def test_words_on_a_graphic_can_put_the_clip_on_hold(self):
        self.bakery = brands.update("maple-and-main", {"compliance": {
            "hold_terms": ["allergen"], "disclaimer": "Ask us about allergens.", "sign_off_by": "Ava Lindqvist"}})
        clip = self.planned(dict(COLD, screen_words="Allergen free", html=HTML.replace("Cold", "Allergen free")))
        self.assertEqual((clip["gate"], clip["disclaimer"], clip["may_be_delivered"]), ("HOLD", "Ask us about allergens.", False))
        room = O.stage(O.look_for(self.bakery), clip["disclaimer"])
        self.assertEqual(clip["motion"]["beats"][0]["stage"], list(room))              # room is left for the disclaimer

    def test_a_bold_simple_drawing_is_a_note_and_not_a_refusal(self):
        design = {"beats": [{"n": 1, "design": COLD}]}
        for drawn, notes in ((0.03, 1), (0.2, 0)):
            said = MC._picture_notes(self.bakery, design, [{"n": 1, "texts": ["Cold"], "drawing": drawn}])
            self.assertEqual(len([n for n in said if "little besides its words" in n]), notes)

    def test_a_bad_page_is_left_out_and_never_made_plain(self):
        self.left_out("graphics are not ready", dict(COLD, html="<script>1</script>"))
        self.left_out("has not been drawn yet", dict(COLD, html=""))
        clip = self.plan(clip_ids=["A1"], plain=True)["clips"][0]
        self.assertTrue(clip["plain"])
        self.assertNotIn("motion", clip)
        self.assertEqual(self.standing(clip), "")


class TestStanding(ClipCase):
    def test_any_change_after_planning_is_waiting(self):
        clip = self.planned(COLD)
        self.approved(clip)
        self.assertEqual(self.standing(clip), "")
        self.design(dict(COLD, css=CSS.replace("#103a60", "#20204a")))
        self.assertIn("have changed", self.standing(clip))
        Path(MC.M.design_path(self.bakery, REC, "A1")).unlink()
        self.assertIn("not there any more", self.standing(clip))

    def test_a_plan_changed_by_hand_or_marked_plain_as_well_is_waiting(self):
        clip = self.planned(COLD)
        self.approved(clip)
        self.assertEqual(self.standing(clip), "")
        beat = clip["motion"]["beats"][0]
        moved = dict(clip, motion=dict(clip["motion"], beats=[dict(beat, start=beat["start"] + 1)]))
        self.assertIn("was changed after it was made", self.standing(moved))
        self.assertIn("was changed after it was made", self.standing(dict(moved, plain=True)))

    def test_another_take_in_the_same_place_is_waiting(self):
        clip = self.planned(COLD)
        self.approved(clip)
        with open(V.resolve(self.bakery, REC, clip["source"]["file"]), "ab") as f:
            f.write(b"another take")
        self.assertIn("footage", self.standing(clip))

    def test_a_design_written_after_planning_is_waiting_and_nothing_is_made(self):
        self.plan(clip_ids=["A1"])
        self.design(COLD)
        with mock.patch.object(V, "programs", return_value=("ffmpeg", "ffprobe")), \
                mock.patch.object(V, "_render_one", side_effect=AssertionError("made without its graphics")):
            r = V.render_variants(self.bakery, REC)
        self.assertTrue(r["waiting"][0]["graphics"])
        self.assertIn("--plain", r["waiting"][0]["why"])

    def test_the_seal_follows_the_framing_and_not_the_seed(self):
        a, b = self.planned(COLD), self.planned(COLD, seed="other")
        self.assertEqual(a["motion"]["seal"], b["motion"]["seal"])
        self.assertNotEqual(a["motion"]["seal"], self.planned(COLD, centre_on={"A1": 0.2})["motion"]["seal"])


class TestOverTheFootage(ClipCase):
    OVER = dict(COLD, layout="over")

    def test_words_keep_off_the_face_in_every_framing(self):
        with mock.patch.object(V, "find_face", return_value=FACE) as look:
            beat = self.planned(self.OVER)["motion"]["beats"][0]
            long = {"n": 1, "layout": "over", "design": {}, "start": 2.0, "end": 12.0}
            MC._faces_during(long, "x.mp4", {})
        self.assertEqual(look.call_args.kwargs["samples"], 40)                         # a long one is looked at more
        stage, face = beat["stage"], beat["keep_clear"]
        self.assertTrue(stage[3] <= face[1] or stage[1] >= face[3], beat)
        self.assertGreaterEqual(stage[3] - stage[1], MC.ROOM_LEAST)
        with mock.patch.object(V, "find_face", return_value=CLOSE_UP):
            self.left_out("no room for words above the head", self.OVER)
            bare = dict(self.OVER, html=HTML.replace("Cold", ""), css=CSS)
            bare.pop("screen_words")
            self.assertTrue(self.planned(bare)["motion"]["beats"][0]["keep_clear"])      # a picture alone needs no such room

    def test_no_face_and_no_finder_are_both_refused(self):
        for looked, words in ((9, "no face was found"), (0, "cannot look for faces")):
            with mock.patch.object(V, "find_face", return_value={"found": False, "looked_at": looked}):
                self.left_out(words, self.OVER)

    def test_a_mirrored_brand_keeps_both_sides_clear(self):
        shape, framing = {"width": 1280, "height": 720}, {"found": False}
        beat = {"n": 1, "layout": "over", "design": {}}
        _s, face = MC._over(beat, [0.45, 0.4, 0.5, 0.6], shape, framing, O.stage(None), True)
        self.assertAlmostEqual(face[0], O.CANVAS_W - face[2], delta=2)


class TestOnePlaceForTheNumbers(unittest.TestCase):
    def test_a_cut_lists_ship_can_be_compared(self):
        self.assertEqual(gate.stricter("SHIP", gate.HOLD), gate.HOLD)
        self.assertEqual(gate.stricter("SHIP", gate.PASS), "SHIP")

    def test_the_stage_ends_above_the_caption_strip_with_and_without_a_disclaimer(self):
        for band in (0, 150, 260):
            strip, top = O.strip_and_band(band)
            self.assertLessEqual(strip + O.CAPTION_STRIP_H, top)
        self.assertEqual(O.stage(None)[3], O.strip_and_band()[0] - O.GAP)


@VT.draws
class TestLookingForAGraphic(unittest.TestCase):
    def test_present_missing_and_flat(self):
        from PIL import Image, ImageDraw
        still = Image.new("RGBA", (O.CANVAS_W, O.CANVAS_H), (0, 0, 0, 0))
        pen = ImageDraw.Draw(still)
        pen.rectangle([100, 300, 900, 900], fill=(20, 20, 60, 255))
        pen.ellipse([300, 400, 600, 700], fill=(240, 220, 160, 255))
        footage = Image.new("RGB", still.size, (90, 120, 80))
        shown = footage.copy()
        shown.paste(still, (0, 0), still)
        self.assertTrue(O.graphic_present(shown, still)[0])
        self.assertFalse(O.graphic_present(footage, still)[0])
        self.assertFalse(O.graphic_present(Image.new("RGB", still.size, (20, 20, 60)), still)[0])
        self.assertFalse(O.graphic_present(shown, still, [[0, 0, O.CANVAS_W, O.CANVAS_H]])[0])


@unittest.skipUnless(TV.HAS_VIDEO, TV.NEEDS_VIDEO)
@TR.needs_browser
@TR.needs_pillow
class TestAFinishedVersion(VT.RealClipsCase):
    def test_the_graphic_is_filmed_once_is_in_the_file_and_is_checked(self):
        common.write_json_atomic(MC.M.design_path(self.bakery, REC, "A1"), {"clip": "A1", "beats": [COLD]})
        plan = self.plan(clip_ids=["A1"], n=2)
        ClipCase.approved(self, plan["clips"][0])
        r = V.render_variants(self.bakery, REC)
        self.assertEqual((len(r["made"]), r["failed"], r["waiting"]), (2, [], []))
        films = Path(MC.M.motion_dir(self.bakery, REC, "films"))
        self.assertEqual(len(list(films.glob("*.mov"))), 1)
        clip = plan["clips"][0]
        made = [e for e in V.load_log(self.bakery, REC) if e["version"] == "v1"][0]
        path = self.bakery.path(*made["file"].split("/"))
        self.assertEqual(VF.judge_graphics(self.bakery, path, clip, made, None), ([], 1))
        film = str(next(films.glob("*.mov")))[:-4]
        self.assertTrue(MC._kept_film(film, clip["motion"]["beats"][0]["seconds"]))
        with open(film + ".png", "ab") as f:
            f.write(b"x")
        self.assertIsNone(MC._kept_film(film, clip["motion"]["beats"][0]["seconds"]))  # it is made again
        wrong = [dict(made["graphics"][0], end=2.0)]                      # a moment when the footage is showing
        self.assertTrue(V.graphics_in_pixels(self.bakery, path, wrong)[1])
        self.assertTrue(VF.judge_graphics(self.bakery, path, clip, dict(made, design="other"), None)[0])


if __name__ == "__main__":
    unittest.main()
