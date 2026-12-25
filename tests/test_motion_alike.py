"""No two clips with the same main picture. Pictures are drawn here with the imaging library; no browser.

    python -m unittest tests.test_motion_alike -v
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from smf.video import motion_plan as M                                    # noqa: E402
from tests.test_render import needs_pillow                                # noqa: E402

LOAF = [(200, 300, 700, 500), (260, 560, 640, 640)]
OVEN = [(100, 900, 980, 1700), (400, 200, 500, 860)]


@needs_pillow
class TestLookalikes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ava's caf\u00e9 ")
        self.addCleanup(self.tmp.cleanup)

    def picture(self, clip, boxes, body=None, ground=(247, 240, 228), ink=(58, 42, 28), stripe=20):
        from PIL import Image, ImageDraw
        im = Image.new("RGBA", (1080, 1920), ground + (255,))
        for left, top, right, bottom in boxes:                # stripes, so there is something drawn inside each box
            for x in range(left, right, 2 * stripe):
                ImageDraw.Draw(im).rectangle((x, top, x + stripe - 1, bottom), fill=ink + (255,))
        path = Path(self.tmp.name) / (clip + ".png")
        im.save(str(path))
        return {"clip": clip, "body": body or clip, "file": path}

    def test_one_design_on_two_clips_is_refused(self):
        r = M.lookalikes([self.picture("A1", LOAF), self.picture("B1", LOAF), self.picture("C1", OVEN)])
        self.assertEqual((len(r["must_fix"]), r["compared"], r["ok"]), (1, 3, False))
        self.assertIn("A1 and B1", r["must_fix"][0])

    def test_two_different_pictures_pass(self):
        r = M.lookalikes([self.picture("A1", LOAF), self.picture("B1", OVEN, ground=(20, 30, 60), ink=(250, 220, 90))])
        self.assertEqual((r["must_fix"], r["notes"], r["not_compared"], r["ok"]), ([], [], [], True))

    def test_the_same_layout_and_colours_is_only_a_note(self):
        faint = {"ink": (225, 215, 200)}
        r = M.lookalikes([self.picture("A1", LOAF, **faint), self.picture("B1", LOAF, stripe=28, **faint)])
        self.assertEqual((r["must_fix"], len(r["notes"]), r["ok"]), ([], 1, True))

    def test_an_earlier_approved_clip_counts_and_earlier_ones_are_not_compared_with_each_other(self):
        old = [self.picture("last week's A1", LOAF), self.picture("last week's B1", LOAF)]
        r = M.lookalikes([self.picture("A1", LOAF)], old)
        self.assertEqual((len(r["must_fix"]), r["compared"]), (2, 2))

    def test_clips_of_one_body_share_a_picture_on_purpose(self):
        r = M.lookalikes([self.picture("A1", LOAF, "talk/A"), self.picture("A2", LOAF, "talk/A"),
                          self.picture("B1", OVEN, "talk/B")], [self.picture("A1 as approved", LOAF, "talk/A")])
        self.assertEqual((r["must_fix"], r["ok"]), ([], True))

    def test_nothing_to_compare_or_a_picture_that_will_not_open_is_not_a_pass(self):
        for pictures in ([], [self.picture("A1", LOAF)]):
            r = M.lookalikes(pictures)
            self.assertFalse(r["ok"])
            self.assertIn("not a pass", r["not_compared"][-1])
        r = M.lookalikes([self.picture("A1", LOAF), self.picture("B1", OVEN),
                          {"clip": "C1", "body": "C", "file": Path(self.tmp.name) / "missing.png"}])
        self.assertFalse(r["ok"])
        self.assertIn("C1 could not be opened", r["not_compared"][0])


class TestTheMainPicture(unittest.TestCase):
    def test_it_is_the_one_seen_longest(self):
        placed = [{"n": 1, "start": 0.2, "end": 2.2}, {"n": 2, "start": 3.0, "end": 8.0}, {"n": 3, "start": 9.0, "end": 14.0}]
        self.assertEqual(M.main_beat(placed)["n"], 2)


if __name__ == "__main__":
    unittest.main()
