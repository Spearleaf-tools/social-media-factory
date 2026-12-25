"""A person's yes to designed graphics: what they are shown, what a yes covers, and what ends it.

    python -m unittest tests.test_motion_approve -v

Invented bakery recording only. Filming and rendering are stood in for, except in the last class, which is
skipped, with the reason, without the page renderer and the video tools.
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from smf import brands                                                    # noqa: E402
from smf.studio import grounding                                          # noqa: E402
from smf.video import common, motion_cli                                  # noqa: E402
from smf.video import deliver as DL                                       # noqa: E402
from smf.video import motion_clip as MC                                   # noqa: E402
from smf.video import variants as V                                       # noqa: E402
from tests import test_motion_render as TM                                # noqa: E402
from tests import test_render as TR                                       # noqa: E402
from tests import test_variants as VT                                     # noqa: E402

REC, TV, COLD = VT.REC, VT.TV, TM.COLD
HOLDS = {"compliance": {"hold_terms": ["allergen"], "disclaimer": "Ask us about allergens.", "sign_off_by": "Ava Lindqvist"}}


def picture(path, dots):
    """A main picture: a dark frame with a pattern of light squares, one bit of `dots` for each."""
    from PIL import Image, ImageDraw
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im = Image.new("RGBA", (1080, 1920), (16, 40, 70, 255))
    pen = ImageDraw.Draw(im)
    for i in range(24):
        if dots >> i & 1:
            x, y = 90 + 230 * (i % 4), 150 + 280 * (i // 4)
            pen.rectangle([x, y, x + 200, y + 240], fill=(240, 220, 170, 255))
    im.save(path)
    return path


class PreviewCase(TM.ClipCase):
    """film, _render_one and _storyboard are replaced, so only what surrounds them is tested."""
    dots = {"A1": 0b101010010101101010010101, "B1": 0b000000000000111111111111}

    def setUp(self):
        super().setUp()

        def film(brand, recording, clip, report, say=None):
            still = picture(MC.M.motion_dir(self.bakery, REC, "films", clip["id"] + ".png"), self.dots[clip["id"]])
            return [dict(b, file="x.mov", still=still, texts=["Cold"]) for b in clip["motion"]["beats"]]

        def render(*_a, final, as_preview, **_kw):
            Path(final).write_bytes(b"preview" if as_preview else b"clean")
            return {"status": "ok", "graphics": []}
        for name, stand_in in (("film", film), ("_storyboard", lambda *a: None)):
            self.replace(MC, name, stand_in)
        self.replace(V, "_render_one", render)
        self.replace(V, "_footage", lambda *a: ("clip.mp4", {}, 14.0, 30.0, [], 0))
        self.replace(MC, "programs", lambda: ("ffmpeg", "ffprobe"))
        os.makedirs(MC.M.motion_dir(self.bakery, REC, "previews"), exist_ok=True)

    def replace(self, where, name, stand_in):
        patch = mock.patch.object(where, name, stand_in)
        patch.start()
        self.addCleanup(patch.stop)

    def both(self):
        self.design(COLD)
        flour = dict(COLD, **{"from": "cheap flour is not the problem", "to": "cheap flour is not the problem",
                              "cues": {"cold": "cheap"}, "screen_words": "Cheap flour"})
        flour["html"] = COLD["html"].replace("Cold", "Cheap flour")
        common.write_json_atomic(MC.M.design_path(self.bakery, REC, "B1"), {"clip": "B1", "beats": [flour]})
        return self.plan()

    def yes(self, clip="A1", by="Ava Lindqvist"):
        return MC.approve(self.bakery, REC, [clip], by)

    def refusal(self, words, result):
        self.assertFalse(result.get("approved") or result.get("ready"), result)
        self.assertIn(words, result["refused"][0]["why"])


@VT.draws
class TestAYes(PreviewCase):
    def test_nothing_is_approved_without_a_preview_and_a_name(self):
        clip = self.planned(COLD)
        self.assertIn("not been approved", self.standing(clip))
        self.refusal("Make the preview first", self.yes())
        with self.assertRaises(common.VideoError):
            self.yes(by="  ")

    def test_a_yes_lets_the_clip_through_and_any_change_ends_it(self):
        clip = self.planned(COLD)
        ready = MC.preview(self.bakery, REC)["ready"][0]
        self.assertIn("no other clip to compare", " ".join(ready["notes"]))
        self.assertEqual(self.yes()["approved"], ["A1"])
        self.assertEqual(self.standing(clip), "")
        for changed in (dict(COLD, screen_words="The kitchen is cold"), dict(COLD, css=TM.CSS.replace("#103a60", "#20204a")),
                        dict(COLD, cues={"cold": "kitchen"})):
            again = self.planned(changed)
            self.assertIn("not the ones Ava Lindqvist approved", self.standing(again))
            self.refusal("changed since its preview", self.yes())
        moved = self.planned(COLD, centre_on={"A1": 0.2})
        self.assertIn("in the framing", self.standing(moved))

    def test_a_preview_file_somebody_swapped_is_not_approved(self):
        self.planned(COLD)
        MC.preview(self.bakery, REC)
        Path(MC.M.motion_dir(self.bakery, REC, "previews", "A1.preview.mp4")).write_bytes(b"another")
        self.refusal("changed since its preview", self.yes())

    def test_a_hold_clip_needs_the_named_person(self):
        self.bakery = brands.update("maple-and-main", HOLDS)
        self.planned(dict(COLD, screen_words="Allergen free", html=TM.HTML.replace("Cold", "Allergen free")))
        self.assertEqual(MC.preview(self.bakery, REC)["ready"][0]["sign_off_by"], "Ava Lindqvist")
        self.refusal("only be approved by Ava Lindqvist", self.yes(by="Jonah Pell"))
        self.assertEqual(self.yes(by="Ava Lindqvist, 14 September")["approved"], ["A1"])


@VT.draws
class TestLookingAlike(PreviewCase):
    def test_two_that_differ_are_offered_and_two_that_match_are_not(self):
        self.both()
        r = MC.preview(self.bakery, REC)
        self.assertEqual(([row["clip"] for row in r["ready"]], r["refused"]), (["A1", "B1"], []))
        self.dots = dict(self.dots, B1=self.dots["A1"])
        r = MC.preview(self.bakery, REC)
        self.assertEqual([row["clip"] for row in r["refused"]], ["A1", "B1"])
        self.assertIn("almost the same main picture", r["refused"][0]["why"])
        self.refusal("Make the preview first", self.yes())

    def test_one_approved_earlier_is_compared_and_an_unreadable_one_blocks(self):
        self.both()
        MC.preview(self.bakery, REC, ["A1"])
        self.yes()
        self.dots = dict(self.dots, B1=self.dots["A1"])
        self.refusal("almost the same main picture", MC.preview(self.bakery, REC, ["B1"]))
        Path(MC.M.motion_dir(self.bakery, REC, "approvals", "A1.png")).write_bytes(b"not a picture")
        self.refusal("could not be opened", MC.preview(self.bakery, REC, ["B1"]))

    def test_one_clip_that_fails_does_not_stop_the_other(self):
        self.both()
        self.design(dict(COLD, screen_words="The kitchen is cold"))        # A1 changed after planning
        r = MC.preview(self.bakery, REC)
        self.assertEqual(([x["clip"] for x in r["ready"]], [x["clip"] for x in r["refused"]]), (["B1"], ["A1"]))


class TestWhatThePersonIsTold(TM.ClipCase):
    def test_every_word_is_marked(self):
        fact = grounding.add_fact(self.bakery, "We bake 40 loaves every morning.", "the bake log")
        design = {"words": [{"word": w} for w in "the kitchen is cold".split()],
                  "beats": [{"n": 1, "design": {"source": "fact:" + fact["id"]}}]}
        words = MC._word_list(self.bakery, design, [{"n": 1, "texts": ["Cold: 40 today"]}])
        self.assertEqual(words, [(1, "Cold:", "said"), (1, "40", "from your facts"), (1, "today", "new")])

    def test_check_prints_where_a_board_puts_each_item(self):
        found = {"clip": "A1", "ok": True, "beats": [], "problems": [], "dropped": [], "not_said": [], "gate": "SHIP",
                 "placements": ["Beat 1: \"bread lame\" is in tier A"]}
        said = io.StringIO()
        with mock.patch.object(MC.M, "check", return_value=[found]), contextlib.redirect_stdout(said):
            self.assertEqual(motion_cli.cli_motion(["check", "--brand", "maple-and-main", "--recording", REC]), 0)
        self.assertIn("bread lame", said.getvalue())
        self.assertIn("agree", said.getvalue())


class TestDelivery(TM.ClipCase):
    def deliver(self, clip, **entry):
        path = V.variants_dir(self.bakery, REC, "A1.mp4")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        Path(path).write_bytes(b"video")
        V._save_log(self.bakery, REC, [dict({"clip": "A1", "version": "v1", "status": "ok", "sha256": V.sha256_of(path), "recipe": {"id": "clean"},
                                             "fingerprint": clip["versions"][0]["fingerprint"],
                                             "file": common.locate(self.bakery, path)}, **entry)])
        return DL.deliver(self.bakery, REC, clip_ids=["A1"], versions=["v1"], watched_by="Ava Lindqvist", dry_run=True)

    def test_unapproved_graphics_and_files_from_before_them_stay_here(self):
        clip = self.planned(COLD)
        self.assertIn("not been approved", self.deliver(clip, design=clip["motion"]["seal"])["refused"][0]["why"])
        self.approved(clip)
        self.assertIn("before the graphics", self.deliver(clip)["refused"][0]["why"])
        self.assertEqual(self.deliver(clip, design=clip["motion"]["seal"])["refused"], [])


@unittest.skipUnless(TV.HAS_VIDEO, TV.NEEDS_VIDEO)
@TR.needs_browser
@TR.needs_pillow
class TestThePreviewItself(VT.RealClipsCase):
    def test_from_design_to_a_finished_version(self):
        common.write_json_atomic(MC.M.design_path(self.bakery, REC, "A1"), {"clip": "A1", "beats": [COLD]})
        self.plan(clip_ids=["A1"], n=2)
        self.assertTrue(V.render_variants(self.bakery, REC)["waiting"][0]["graphics"])
        r = MC.preview(self.bakery, REC)
        self.assertEqual(r["refused"], [])
        for key in ("video", "sheet"):
            self.assertTrue(os.path.getsize(self.bakery.path(*r["ready"][0][key].split("/"))))
        self.assertEqual(MC.approve(self.bakery, REC, ["A1"], "Ava Lindqvist")["approved"], ["A1"])
        self.assertEqual(len(V.render_variants(self.bakery, REC)["made"]), 2)


if __name__ == "__main__":
    unittest.main()
