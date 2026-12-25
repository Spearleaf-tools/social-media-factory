"""The "split" layout: a graphic above, the speaker in a window below it with their chin above the captions.

    python -m unittest tests.test_motion_split -v

Invented bakery recording only. The last class makes a version from a hand-made graphic and is skipped, with
the reason, without the video tools.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from smf.video import motion_clip as MC                                   # noqa: E402
from smf.video import overlays as O                                       # noqa: E402
from smf.video import variants as V                                       # noqa: E402
from tests import test_motion_render as TM                                # noqa: E402
from tests import test_variants as VT                                     # noqa: E402

TV, REC = VT.TV, VT.REC
SPLIT = dict(TM.COLD, layout="split")
WIDE, TALL = {"width": 1280, "height": 720}, {"width": 1080, "height": 1920}


class TestTheWindow(unittest.TestCase):
    def on_frame(self, box, shape, bottom, framing=None):
        """(crown, chin, left, right, face height) of the face on the finished frame."""
        w = MC._window(box, shape, framing or {"found": False}, bottom)
        x, y, cw, ch = w["crop"]
        self.assertTrue(x >= 0 and y >= 0 and x + cw <= shape["width"] and y + ch <= shape["height"], w)
        self.assertTrue(w["size"][0] <= O.CANVAS_W and O.SPLIT_TOP + w["size"][1] <= O.CANVAS_H, w)
        k = w["size"][1] / float(ch)
        self.assertAlmostEqual(w["size"][0] / float(cw), k, delta=0.02)           # nobody is stretched
        left = (O.CANVAS_W - w["size"][0]) / 2.0
        tall = (box[3] - box[1]) * shape["height"] * k
        return (O.SPLIT_TOP + (box[1] * shape["height"] - y) * k, O.SPLIT_TOP + (box[3] * shape["height"] - y) * k,
                left + (box[0] * shape["width"] - x) * k, left + (box[2] * shape["width"] - x) * k, tall)

    def test_the_whole_head_is_above_the_captions_on_wide_and_upright_sources(self):
        plain = O.stage(None)[3]
        for bottom in (plain, plain - 110):                                       # with room taken by a disclaimer too
            for shape in (WIDE, TALL):
                for box in ([0.4, 0.2, 0.55, 0.5], [0.05, 0.1, 0.2, 0.3], [0.8, 0.5, 0.98, 0.8]):
                    crown, chin, left, right, tall = self.on_frame(box, shape, bottom)
                    self.assertGreaterEqual(crown, O.SPLIT_TOP - 2)
                    self.assertLessEqual(chin, bottom + 2)
                    self.assertTrue(-2 <= left and right <= O.CANVAS_W + 2, (left, right))
                    self.assertGreaterEqual(tall, MC.FACE_LEAST - 2)

    def test_somebody_who_walks_about_gets_no_window(self):
        self.assertIsNone(MC._window([0.0, 0.0, 1.0, 0.05], WIDE, {"found": False}, 1210))


class TestPlanningASplit(TM.ClipCase):
    def test_the_graphic_keeps_to_its_part_and_the_plan_holds_the_window(self):
        with mock.patch.object(V, "find_face", return_value=TM.FACE):
            beat = self.planned(SPLIT)["motion"]["beats"][0]
        self.assertEqual(beat["stage"][3], O.SPLIT_TOP - O.GAP)
        self.assertGreater(beat["keep_clear"][1], O.SPLIT_TOP)
        self.assertTrue(beat["window"]["crop"])

    def test_no_face_is_refused_and_a_tiny_one_is_told(self):
        with mock.patch.object(V, "find_face", return_value={"found": False, "looked_at": 9}):
            self.left_out("no face was found", SPLIT)
        with mock.patch.object(V, "find_face", return_value=dict(TM.FACE, box=[0.0, 0.5, 1.0, 0.55])):
            motion = self.planned(SPLIT)["motion"]
        self.assertIsNone(motion["beats"][0]["window"])
        self.assertIn("without the speaker", " ".join(motion["notes"]))

    def test_a_clip_that_already_shows_a_screen_and_a_face_is_never_split(self):
        path = os.path.join(TV.common.output_dir(self.bakery, REC, "fine"), "fine-cut-report.json")
        TV.common.write_json_atomic(path, dict(TV.common.read_json(path, "The report"), made_with=V.FACE_AND_SCREEN))
        self.left_out("already shows a screen and a face", SPLIT)

    def test_the_contract_says_where_the_page_ends(self):
        page = Path(MC.M.write_contract(self.bakery, REC, "A1")).read_text("utf-8")
        self.assertIn("--window-top (%d" % O.SPLIT_TOP, page)
        self.refused(dict(TM.COLD, cues={"window-top": "cold"}), "cannot be a cue name")


@unittest.skipUnless(TV.HAS_VIDEO, TV.NEEDS_VIDEO)
@VT.draws
class TestASplitInAVersion(VT.RealClipsCase):
    def test_graphic_window_and_colour_are_each_in_their_place(self):
        clip = self.plan(clip_ids=["B1"], n=1)["clips"][0]
        clip["versions"][0]["recipe"].update(format="fullbleed", speed=1.05, trim="none", trim_seconds=0.0, mirror=False,
                                             grade="none", vignette=False)
        brand, source = self.bakery, self.bakery.path(*clip["source"]["file"].split("/"))
        film = os.path.join(self.tmp.name, "split.mov")
        self.ffmpeg("-f", "lavfi", "-i", "color=c=0x103a60:s=1080x760:r=30:d=2,"
                    "drawbox=x=300:y=200:w=300:h=300:color=0xf4d9a0:t=fill,format=argb,pad=1080:1920:0:0:color=black@0",
                    "-c:v", "qtrle", "-pix_fmt", "argb", film)
        still = brand.path("Output", "split.png")             # a finished file is compared with a picture in the brand
        os.makedirs(os.path.dirname(still), exist_ok=True)
        self.ffmpeg("-i", film, "-frames:v", "1", still)
        window = MC._window([0.45, 0.4, 0.55, 0.6], {"width": 640, "height": 360}, {"found": False}, O.stage(None)[3])
        self.assertLess(O.SPLIT_TOP + window["size"][1], O.CANVAS_H - 20)     # the footage ends above the frame's foot
        g = {"n": 1, "layout": "split", "start": 2.0, "end": 3.8, "file": film, "still": still, "window": window,
             "stage": [140, 250, 940, O.SPLIT_TOP - O.GAP]}
        clip["motion"] = {"seal": "x", "opens": False, "beats": [g]}
        look, final = O.look_for(brand), os.path.join(self.tmp.name, "out.mp4")
        made = V._render_one(brand, self.ff, clip, clip["versions"][0], source, V.probe_shape(source), V.probe_duration(source),
                             25.0, [], 0, look, final, False, "", False, [g])
        self.assertEqual(made["status"], "ok", made.get("why"))           # which also looked for the graphic
        during, after = V.grab_frame(final, 3.0), V.grab_frame(final, 5.0)
        self.assertLess(max(abs(a - b) for a, b in zip(during.getpixel((50, 100)), (0x10, 0x3a, 0x60))), 30)
        self.assertGreater(max(abs(a - b) for a, b in zip(after.getpixel((50, 100)), (0x10, 0x3a, 0x60))), 30)
        under = during.crop((200, O.SPLIT_TOP + 40, 880, O.SPLIT_TOP + 340)).convert("L")
        self.assertGreater(under.getextrema()[1] - under.getextrema()[0], 60)      # the footage, not a flat colour
        foot = during.crop((200, O.CANVAS_H - 15, 880, O.CANVAS_H - 2)).convert("L")
        self.assertGreater(foot.getextrema()[1] - foot.getextrema()[0], 60)        # and no bar of colour under it


if __name__ == "__main__":
    unittest.main()
