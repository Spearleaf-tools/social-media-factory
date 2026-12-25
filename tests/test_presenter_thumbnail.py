"""The presenter in their own thumbnails: only a listed photo that may be used, a made picture only
with a recorded yes and only of the presenter, words that never touch the marked face or prop, and
an A and a B on one sheet that leaves out whatever failed.

    python -m unittest tests.test_presenter_thumbnail -v

Every "person" in here is drawn from circles and boxes. The image maker and the face finder are
stand-ins. Nothing touches a network or a real key.
"""
from __future__ import annotations

import base64
import importlib.util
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
from smf.youtube import presenter as P                              # noqa: E402
from smf.youtube import thumbnail as TH                             # noqa: E402
from smf.youtube import video as V                                  # noqa: E402
from smf.youtube.youtube_cli import cli_youtube                     # noqa: E402
from tests.test_render import _Answer                               # noqa: E402
from tests.test_youtube import YouTubeCase, needs_browser, needs_pillow     # noqa: E402

KEY = "sk-test-0123456789abcdef"  # gitleaks:allow (a made-up value the test needs)
FACE = (300, 110, 200, 260)                                 # where the drawn face is, in the drawn photo
IDEA = "mouth open in surprise, both hands on cheeks, one large dense loaf beside, warm side light"
needs_cutter = unittest.skipUnless(importlib.util.find_spec("cv2"), "the video tools are not installed")


def draw_person(path, wall=(205, 210, 215)):
    """A stand-in: an oval head with hair and two eyes on square shoulders. With wall=None there is no wall."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (800, 900), (0, 0, 0, 0) if wall is None else wall + (255,))
    pen = ImageDraw.Draw(im)
    pen.rounded_rectangle((130, 440, 670, 960), 90, fill=(30, 70, 120, 255))
    pen.rectangle((350, 340, 450, 470), fill=(200, 140, 105, 255))
    pen.ellipse((280, 70, 520, 330), fill=(60, 35, 25, 255))
    pen.ellipse((300, 110, 500, 370), fill=(215, 155, 120, 255))
    for x in (350, 430):
        pen.ellipse((x, 210, x + 24, 234), fill=(20, 20, 20, 255))
    im.save(path)
    return path


def draw_loaf(path):
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (400, 300), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((10, 40, 390, 290), fill=(190, 120, 50, 255))
    im.save(path)


@needs_pillow
class PresenterCase(YouTubeCase):
    def setUp(self):
        YouTubeCase.setUp(self)
        self.sent = []
        extra = [mock.patch.dict(os.environ, {imagegen.KEY_NAME: KEY}), mock.patch("urllib.request.urlopen", self.image_maker)]
        for p in extra:
            p.start()
        self.patches += extra
        self.bakery.data["identities"] = [
            {"id": "person", "kind": "person", "display_name": "Wrenna Oakes"},
            {"id": "helper", "kind": "person", "display_name": "Tib Marlow"},
            {"id": "company", "kind": "company", "display_name": "Maple & Main"}]
        self.patches.append(mock.patch("smf.youtube.youtube_cli.brands.load", return_value=self.bakery))
        self.patches[-1].start()
        self.video = V.new_video(self.bakery, topic="Proofing", identity="person", today="2026-06-11")["video_id"]
        self.photos = Path(self.bakery.kit_dir) / "photos"
        self.photos.mkdir(parents=True, exist_ok=True)
        draw_loaf(self.photos / "prop.png")

    def image_maker(self, request, timeout=None):
        self.sent.append(request)
        made = draw_person(self.files / "made.png").read_bytes()
        return _Answer({"data": [{"b64_json": base64.b64encode(made).decode("ascii")}],
                        "usage": {"input_tokens_details": {"image_tokens": 1000, "text_tokens": 200}, "output_tokens": 1372}})

    def run_cli(self, step, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = cli_youtube([step, "--brand", "maple-and-main"] + (["--video", self.video] if step == "thumbnail" else [])
                             + list(args))
        return rc, out.getvalue()

    def add(self, who="person", may_use="made-scenes", wall=None, name="calm.png"):
        return P.add_photo(self.bakery, draw_person(self.files / name, wall), who, "calm, mouth closed", "camera", may_use)

    def agree(self):
        P.record_answer(self.bakery, "person", "yes", "Yes, go ahead", adult=True)


class TestOnlyAPhotoThatMayBeUsed(PresenterCase):
    def spec(self, rel, **more):
        return dict({"layout": "presenter", "text": "Looked ready.\nWas not.", "photo": rel}, **more)

    def test_a_listed_cut_out_can_be_drawn_and_a_no_stops_it_and_every_cut_out_of_it(self):
        rel = self.add(may_use="thumbnails")
        cut, ours = P.cut_out(self.bakery, rel)
        self.assertFalse(ours, "a picture with a see-through background is used as it is")
        self.assertEqual(TH.validate_spec(self.bakery, self.spec(cut)), [])
        self.assertEqual(P.add_photo(self.bakery, rel, "person", "calm", "camera", "no"), rel, "it was copied, not changed")
        self.assertIn("not agreed", TH.validate_spec(self.bakery, self.spec(cut))[0])
        self.assertIn("not agreed", TH.validate_spec(self.bakery, {"layout": "photo-right", "text": "Ready?", "photo": rel})[0])
        with self.assertRaises(YouTubeError):
            P.cut_out(self.bakery, rel)

    def test_an_unlisted_photo_a_whole_photo_and_a_stranger_are_refused(self):
        draw_person(self.photos / "someone.png", None)
        self.assertIn("not on the list", TH.validate_spec(self.bakery, self.spec("Brand/brand-kit/photos/someone.png"))[0])
        self.assertIn("still has its background", TH.validate_spec(self.bakery, self.spec(self.add(wall=(200, 200, 200))))[0])
        with self.assertRaises(YouTubeError):
            self.add(who="company")
        with self.assertRaises(YouTubeError):
            self.add(who="somebody famous")

    def test_someone_who_does_not_present_this_video_is_refused(self):
        rel = self.add(who="helper")
        rc, said = self.run_cli("thumbnail", "--spec", self.put("t.json", [self.spec(rel)]), "--check")
        self.assertEqual(rc, 1)
        self.assertIn("not presenting this video", said)

    def test_a_real_place_or_a_person_is_not_a_background_or_a_prop(self):
        rel = self.add()
        self.assertIn("nobody in it", TH.validate_spec(self.bakery, self.spec(rel, background="Brand/brand-kit/photos/prop.png"))[0])
        made = library.file_image(self.bakery, draw_person(self.files / "x.png"), "generated", "a request", shows_person=True)
        self.assertIn("never a person", TH.validate_spec(self.bakery, self.spec(rel, prop=made))[0])
        self.assertIn("inside a picture", TH.validate_spec(self.bakery, self.spec(rel, protect={"face": [1200, 0, 200, 200]}))[0])

    def test_a_damaged_list_is_never_read_as_a_yes(self):
        rel = self.add()
        (self.photos / P.LIST_NAME).write_text("[]", encoding="utf-8")
        self.assertIn("damaged", TH.validate_spec(self.bakery, self.spec(rel))[0])
        with self.assertRaises(YouTubeError):
            P.made_scene(self.bakery, "person", rel, IDEA, confirm=True)
        self.assertEqual(self.sent, [])


class TestCuttingAPersonOut(PresenterCase):
    @needs_cutter
    def test_a_person_on_a_plain_wall_is_cut_out_whole(self):
        from PIL import Image
        with mock.patch.object(TH, "find_faces", return_value=[FACE]):
            cut, ours = P.cut_out(self.bakery, self.add(wall=(205, 210, 215)))
        self.assertTrue(ours)
        with Image.open(Path(self.bakery.home) / cut) as im:
            alpha = im.getchannel("A")
            w, h = im.size
            self.assertTrue(530 <= w <= 560 and 815 <= h <= 840, im.size)      # hair to waist, shoulder to shoulder
            self.assertEqual(alpha.getpixel((5, 5)), 0, "the wall is still there")
            self.assertEqual([alpha.getpixel((w // 2, y)) for y in (40, 200, 700)], [255] * 3)

    def test_it_says_so_instead_of_guessing(self):
        rel = self.add(wall=(205, 210, 215))
        for faces, says in ((None, "not installed"), ([], "no clear face"), ([FACE, FACE], "2 faces")):
            with mock.patch.object(TH, "find_faces", return_value=faces), self.assertRaises(YouTubeError) as cm:
                P.cut_out(self.bakery, rel)
            self.assertIn(says, str(cm.exception))
            self.assertIn("iPhone", str(cm.exception), "the free way round it is always given")
        self.assertEqual(len(P.read(self.bakery)["photos"]), 1)


class TestAMadePictureNeedsTheirYes(PresenterCase):
    def make(self, *more, photo=None, idea=IDEA):
        return self.run_cli("thumbnail", "--person-scene", idea, "--photo", photo or self.rel, *more)

    def setUp(self):
        PresenterCase.setUp(self)
        self.rel = self.add()

    def test_no_yes_a_no_a_child_and_the_wrong_photo_all_stop_it_before_anything_is_sent(self):
        self.assertIn(P.THE_QUESTION, self.make("--confirm")[1])
        with self.assertRaises(YouTubeError):
            P.record_answer(self.bakery, "person", "yes", "", adult=True)
        with self.assertRaises(YouTubeError):
            P.record_answer(self.bakery, "person", "yes", "Yes", adult=False)
        self.agree()
        self.assertIn("not marked", self.make("--confirm", photo=self.add(may_use="thumbnails", name="b.png"))[1])
        self.assertIn("has not said yes", self.make("--confirm", photo=self.add(who="helper", name="c.png"))[1])
        P.record_answer(self.bakery, "helper", "yes", "Fine by me", adult=True)
        self.assertIn("not presenting this video", self.make("--confirm", photo=self.add(who="helper", name="d.png"))[1])
        P.record_answer(self.bakery, "person", "no", "")
        self.assertEqual(self.make("--confirm")[0], 1)
        self.assertEqual(self.sent, [])

    def test_the_description_names_nobody_and_leaves_body_and_clothes_alone(self):
        self.agree()
        for bad in ("standing with a crowd", "holding a child", "wearing a doctor's coat", "in a bikini", "looking thinner",
                    "smiling at the Eiffel Tower", "shaking hands with Mara Quill", "being arrested", ""):
            self.assertEqual(self.make("--confirm", idea=bad)[0], 1, bad)
        self.assertEqual(self.sent, [])
        asked = P.scene_request(self.bakery, IDEA)
        for part in (IDEA, "clothes exactly", "Nobody else", "never a real place, event", "left 55 percent", "No words"):
            self.assertIn(part, asked)

    def test_price_and_photo_first_then_one_request_that_carries_the_photo(self):
        self.agree()
        rc, said = self.make()
        self.assertEqual((rc, self.sent), (0, []))
        for part in ("nothing was spent", "about 9.6 cents in all", "estimate", "calm.png' would be sent to OpenAI", P.SCENE_RULES):
            self.assertIn(part, said)
        rc, said = self.make("--confirm")
        self.assertEqual((rc, len(self.sent)), (0, 1), said)
        request = self.sent[0]
        self.assertEqual(request.full_url, "https://api.openai.com/v1/images/edits")
        self.assertIn("multipart/form-data; boundary=", request.get_header("Content-type"))
        self.assertIn(b'name="image[]"; filename="reference.png"', request.data)
        self.assertIn(b"\x89PNG", request.data)
        self.assertNotIn(KEY.encode(), request.data)
        row = [r for r in library.list_images(self.bakery) if r["source"] == "generated"][0]
        record = library.read_record(Path(self.bakery.home) / row["image"])
        self.assertEqual((record["presenter"], record["reference"], record["shows_person"]), ("person", self.rel, True))
        self.assertEqual(record["cost_usd"], 0.0502, "the record keeps what was used, not the estimate")

        spec = {"layout": "presenter-scene", "text": "Looked ready.\nWas not.", "photo": row["image"]}
        self.assertEqual(TH.validate_spec(self.bakery, spec), [])
        self.assertIn("only goes on", TH.validate_spec(self.bakery, dict(spec, layout="photo-full"))[0])
        self.assertIn("only takes a picture", TH.validate_spec(self.bakery, dict(spec, photo=self.rel))[0])
        P.record_answer(self.bakery, "person", "no", "I changed my mind")
        self.assertIn("cannot be used", TH.validate_spec(self.bakery, spec)[0], "a withdrawn yes must stop it")


class TestWordsNeverTouchTheFaceOrTheProp(PresenterCase):
    THIRD = (44, 60, 640, 620)                              # 36% of the picture

    def check(self, block=THIRD, faces=(), **spec):
        from PIL import Image, ImageDraw
        bare, drawn = self.files / "bare.png", self.files / "drawn.png"
        im = Image.new("RGB", (1280, 720), (20, 20, 20))
        im.save(bare)
        ImageDraw.Draw(im).rectangle(block, fill=(240, 240, 240))
        im.save(drawn)
        spec = dict({"layout": "presenter", "text": "Ready?", "protect": {"face": [860, 60, 260, 330], "prop": [660, 420, 250, 260]}},
                    **spec)
        with mock.patch.object(TH, "find_faces", return_value=list(faces)):
            return " / ".join(TH.check_words(drawn, bare, spec, [{"source": "own"}])["word_problems"])

    def test_each_rule(self):
        self.assertEqual(self.check(faces=[(900, 100, 180, 240)]), "")
        self.assertIn("cover the prop", self.check((44, 60, 700, 620)))
        self.assertIn("cover the face", self.check(protect={"face": [600, 60, 260, 330], "prop": [660, 420, 250, 260]}))
        self.assertIn("marked the face and the prop", self.check(protect={}))
        self.assertIn("at least 33%", self.check((44, 60, 500, 500)))
        self.assertIn("face is small", self.check(protect={"face": [900, 60, 90, 120], "prop": [660, 420, 250, 260]}))
        self.assertIn("not where it was marked", self.check(faces=[(700, 100, 100, 140)]))
        self.assertIn("more than one face", self.check(faces=[(900, 100, 180, 240), (700, 100, 100, 140)]))
        self.assertIn("running time", self.check((900, 500, 1270, 710), layout="words"))


@needs_browser
class TestAAndB(PresenterCase):
    def test_two_versions_are_drawn_marked_compared_and_only_a_passing_one_can_be_chosen(self):
        rel = self.add()
        a = {"name": "a", "layout": "presenter", "text": "Looked\nready.\nWas not.", "accent": "not", "photo": rel,
             "prop": "Brand/brand-kit/photos/prop.png"}
        b = dict(a, name="b", text="Dense?\nPoke it\nfirst", accent="Poke", side="left")
        folder = Path(V.video_dir(self.bakery, self.video)) / "thumbnails"

        def draw(specs, face=()):
            with mock.patch.object(TH, "find_faces", return_value=list(face)):
                return self.run_cli("thumbnail", "--spec", self.put("t.json", specs))

        rc, said = draw([a, b])
        self.assertEqual(rc, 1)
        self.assertIn("nobody has marked the face and the prop", said)
        self.assertTrue((folder / "thumb-a-grid.png").is_file())
        self.assertFalse((folder / TH.SHEET_NAME).exists(), "an unchecked thumbnail was offered")
        rc, said = self.run_cli("thumbnail", "--choose", "a")
        self.assertEqual(rc, 1)
        self.assertIn("did not pass", said)

        a["protect"] = {"face": [900, 60, 180, 260], "prop": [655, 500, 260, 200]}
        b["protect"] = {"face": [200, 60, 180, 260], "prop": [365, 500, 260, 200]}
        brief = V.load(self.bakery, self.video)
        brief["thumbnails"] = [a, b]
        V.save(self.bakery, brief)
        self.assertIn("Draw it first", self.run_cli("thumbnail", "--choose", "a")[1], "changed since it was checked")
        rc, said = draw([a, b])
        self.assertEqual(rc, 0, said)
        self.assertIn(TH.SHEET_NAME, said)
        self.assertTrue((folder / TH.SHEET_NAME).is_file())
        report = json.loads((folder / TH.REPORT_NAME).read_text(encoding="utf-8"))
        for row in report["thumbnails"]:
            self.assertGreaterEqual(row["words_share"], 0.33)
        self.assertEqual(report["network_requests"], [])
        self.assertEqual(self.run_cli("thumbnail", "--choose", "b")[0], 0)
        self.assertEqual(V.load(self.bakery, self.video)["chosen_thumbnail"], "b")

    def test_a_made_background_and_a_made_picture_of_the_presenter_draw_too(self):
        rel = self.add()
        self.agree()
        _rc, said = self.run_cli("thumbnail", "--scene", "a dark oven glowing orange", "--beside-person", "--confirm")
        self.assertIn('"layout": "presenter", "background"', said)
        self.assertIn("right third plain", json.loads(self.sent[0].data.decode("utf-8"))["prompt"])
        self.run_cli("thumbnail", "--person-scene", IDEA, "--photo", rel, "--confirm")
        made = {r["shows_person"]: r["image"] for r in library.list_images(self.bakery) if r["source"] == "generated"}
        words = {"text": "Looked\nready.\nWas not.", "protect": {"face": [900, 60, 180, 260], "prop": [700, 500, 200, 200]}}
        specs = [dict(words, name="a", layout="presenter", photo=rel, background=made[False]),
                 dict(words, name="b", layout="presenter-scene", photo=made[True])]
        with mock.patch.object(TH, "find_faces", return_value=[]):
            rc, said = self.run_cli("thumbnail", "--spec", self.put("t.json", specs))
        self.assertEqual(rc, 0, said)
        self.assertIn("a generated image", said)


if __name__ == "__main__":
    unittest.main()
