"""A made scene behind a thumbnail's words, and the checks on the words themselves: nothing is
spent without a yes, the request never asks for a person, the words fill about a third of the
picture, and they never sit on a face. When nobody can look for a face, it says so.

    python -m unittest tests.test_thumbnail_scene -v

The image maker and the face finder are stand-ins. Nothing touches a network or a real key.
"""
from __future__ import annotations

import base64
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf.studio.render import imagegen, library                     # noqa: E402
from smf.youtube import YouTubeError                                # noqa: E402
from smf.youtube import thumbnail as TH                             # noqa: E402
from smf.youtube import video as V                                  # noqa: E402
from smf.youtube.youtube_cli import cli_youtube                     # noqa: E402
from tests.test_render import _Answer                               # noqa: E402
from tests.test_youtube import YouTubeCase, needs_browser, needs_pillow, write_png     # noqa: E402

KEY = "sk-test-0123456789abcdef"  # gitleaks:allow (a made-up value the test needs)
OVEN = "a dark oven glowing orange, one loaf on the rack"


class SceneCase(YouTubeCase):
    def setUp(self):
        YouTubeCase.setUp(self)
        self.calls = []
        self.patches += [mock.patch.dict(os.environ, {imagegen.KEY_NAME: KEY}),
                         mock.patch("urllib.request.urlopen", self.image_maker)]
        for p in self.patches[-2:]:
            p.start()
        self.video = V.new_video(self.bakery, topic="Proofing", identity="person", today="2026-06-11")["video_id"]

    def image_maker(self, request, timeout=None):
        self.calls.append(json.loads(request.data.decode("utf-8")))
        png = write_png(self.files / "made.png", (1536, 1024), (200, 150, 90))
        return _Answer({"data": [{"b64_json": base64.b64encode(png.read_bytes()).decode("ascii")}]})

    def run_cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = cli_youtube(["thumbnail", "--brand", "maple-and-main", "--video", self.video] + list(args))
        return rc, out.getvalue()

    def own_photo(self):
        write_png(Path(self.bakery.kit_dir) / "photos" / "loaf.png", (1280, 720), (150, 90, 40))
        return "Brand/brand-kit/photos/loaf.png"


class TestASceneIsMadeOnlyAfterAYesAndNeverShowsAPerson(SceneCase):
    def test_the_price_and_the_request_come_first_and_nothing_is_spent(self):
        rc, said = self.run_cli("--scene", OVEN)
        self.assertEqual((rc, self.calls), (0, []))
        self.assertIn("nothing was spent", said)
        self.assertIn("about 3.4 cents", said)
        self.assertIn(OVEN, said)
        self.assertIn(TH.SCENE_RULES, said, "the person sees the whole request")
        self.assertEqual(library.list_images(self.bakery), [])

    @needs_pillow
    def test_a_yes_makes_one_scene_with_its_record_and_it_only_fits_the_scene_layout(self):
        rc, said = self.run_cli("--scene", OVEN, "--confirm")
        self.assertEqual((rc, len(self.calls)), (0, 1), said)
        self.assertEqual(self.calls[0]["size"], "1536x1024")
        self.assertIn("generated image", said)
        row = library.list_images(self.bakery)[0]
        self.assertIn(row["image"], said)
        record = library.read_record(Path(self.bakery.home) / row["image"])
        self.assertEqual((record["source"], record["shows_person"], record["cost_usd"]), ("generated", False, 0.034))
        self.assertEqual(record["from"], self.calls[0]["prompt"])
        spec = {"layout": "scene", "text": "Looked ready.\nWas not.", "photo": row["image"]}
        self.assertEqual(TH.validate_spec(self.bakery, spec), [])
        self.assertTrue(TH.validate_spec(self.bakery, dict(spec, text="")))
        self.assertIn("made scene", TH.validate_spec(self.bakery, {"layout": "scene", "text": "Ready?"})[0])
        self.assertIn("only takes a scene", TH.validate_spec(self.bakery, dict(spec, photo=self.own_photo()))[0])

    def test_the_request_leaves_room_for_words_and_refuses_a_person(self):
        asked = TH.scene_request(self.bakery, OVEN)
        for part in (OVEN, "left 55 percent", "empty", "no people, no faces", "Never show a real person", "No words"):
            self.assertIn(part, asked)
        self.bakery.data["identities"] = [{"id": "person", "kind": "person", "display_name": "Wrenna Oakes"}]
        for bad in ("a woman holding a loaf", "me at the oven", "our customers in the shop", "Wrenna beside the oven",
                    "a portrait of wrenna oakes", "a hand pressing dough", ""):
            with self.assertRaises(YouTubeError, msg=bad):
                TH.make_scene(self.bakery, bad, confirm=True)
        self.assertEqual(self.calls, [], "a refused description was paid for")
        for fine in ("a hand-made bowl of flour", "many loaves on a shelf", "a mended oven door"):
            self.assertIn(fine, TH.scene_request(self.bakery, fine))

    def test_a_scene_is_made_on_its_own(self):
        self.assertEqual(self.run_cli("--scene", OVEN, "--choose", "a", "--confirm")[0], 1)
        self.assertEqual(self.run_cli("--scene", "", "--confirm")[0], 1)
        self.assertEqual(self.calls, [])


@needs_pillow
class TestTheWordsAreMeasuredOnTheFinishedPicture(SceneCase):
    """The 'words' are a plain block of a known size, so the right answer is known."""

    def check(self, block, layout="photo-full", faces=(), own=True, text="Ready?"):
        from PIL import Image, ImageDraw
        bare, drawn = self.files / "bare.png", self.files / "drawn.png"
        im = Image.new("RGB", (1280, 720), (20, 20, 20))
        im.save(bare)
        if block:
            ImageDraw.Draw(im).rectangle(block, fill=(240, 240, 240))
        im.save(drawn)
        with mock.patch.object(TH, "find_faces", return_value=None if faces is None else list(faces)) as finder:
            got = TH.check_words(drawn, bare, {"layout": layout, "text": text}, [{"source": "own"}] if own else [])
        if finder.called:
            finder.assert_called_with(bare)               # words across a face would hide it
        return got

    THIRD = (64, 100, 603, 659)                           # 540 x 560: 33% of the picture

    def test_about_a_third_passes_and_too_small_does_not(self):
        got = self.check(self.THIRD, "scene")
        self.assertEqual((got["words_share"], got["word_problems"], got["please_look"]), (0.33, [], ""))
        got = self.check((64, 100, 263, 199), "scene")
        self.assertIn("cover 2%", got["word_problems"][0])
        got = self.check((64, 100, 263, 199), "photo-full")
        self.assertEqual(got["word_problems"], [], "few words over the brand's own photo can be a choice")
        self.assertIn("about a third", got["word_notes"][0])

    def test_words_that_crowd_out_a_picture_are_a_problem_and_words_alone_are_not(self):
        big = (72, 56, 1207, 615)
        with mock.patch.dict(TH.TEXT_BOXES, {"photo-full": TH.TEXT_BOXES["words"]}):
            self.assertIn("crowds it out", self.check(big)["word_problems"][0])
        self.assertEqual(self.check(big, "words", own=False)["word_problems"], [])

    def test_words_that_cannot_be_seen_have_failed(self):
        self.assertIn("cannot be seen", self.check(None)["word_problems"][0])
        self.assertEqual(self.check(None, text="")["word_problems"], [], "a photo with no words is allowed")

    def test_words_over_a_face_are_a_problem(self):
        self.assertIn("sit on a face", self.check(self.THIRD, faces=[(500, 300, 200, 250)])["word_problems"][0])
        got = self.check(self.THIRD, faces=[(800, 300, 200, 250)])
        self.assertEqual((got["word_problems"], got["please_look"]), ([], ""))
        self.assertIn("saw no face", self.check(self.THIRD)["please_look"])

    def test_a_face_in_a_made_scene_is_a_problem_wherever_it_is(self):
        self.assertIn("never shows a person", self.check(self.THIRD, "scene", [(900, 100, 200, 250)])["word_problems"][0])

    def test_no_face_finder_means_could_not_check_never_fine(self):
        for layout in ("photo-full", "scene"):
            self.assertIn("could not check for a face", self.check(self.THIRD, layout, faces=None)["please_look"])
        with mock.patch.dict(sys.modules, {"cv2": None}):
            self.assertIsNone(TH.find_faces(write_png(self.files / "x.png", (64, 36), (9, 9, 9))))


@needs_browser
@needs_pillow
class TestASceneThumbnailReallyDraws(SceneCase):
    def draw(self, specs, faces):
        with mock.patch.object(TH, "find_faces", return_value=faces):
            return self.run_cli("--spec", self.put("thumbs.json", specs))

    def test_a_scene_is_drawn_measured_and_labelled(self):
        self.run_cli("--scene", OVEN, "--confirm")
        scene = {"layout": "scene", "text": "Looked ready.\nWas not.", "accent": "not",
                 "photo": library.list_images(self.bakery)[0]["image"]}
        rc, said = self.draw([scene], [])
        self.assertEqual(rc, 0, said)
        self.assertIn("reads at feed size", said)
        self.assertIn("a generated image", said)
        folder = Path(V.video_dir(self.bakery, self.video)) / "thumbnails"
        report = json.loads((folder / TH.REPORT_NAME).read_text(encoding="utf-8"))
        row = report["thumbnails"][0]
        self.assertTrue(TH.MIN_WORDS_SHARE <= row["words_share"] <= TH.MAX_WORDS_SHARE, row)
        self.assertEqual((report["words_pass"], report["network_requests"]), (True, []))
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["thumb-a-small.png", "thumb-a.png", TH.REPORT_NAME])

        rc, said = self.draw([dict(scene, text="Hm")], None)
        self.assertEqual(rc, 1)
        self.assertIn("FIX THIS: the words cover", said)
        self.assertIn("LOOK: could not check for a face", said)
        self.assertEqual(len(self.calls), 1, "drawing again is free")

    def test_words_on_a_face_in_the_brands_own_photo_stop_it(self):
        spec = {"layout": "photo-full", "text": "Looked ready.\nWas not.", "photo": self.own_photo()}
        rc, said = self.draw([spec], [(300, 200, 200, 300)])
        self.assertEqual(rc, 1)
        self.assertIn("FIX THIS: the words sit on a face", said)
        self.assertEqual(self.draw([spec], [(900, 200, 200, 300)])[0], 0)


if __name__ == "__main__":
    unittest.main()
