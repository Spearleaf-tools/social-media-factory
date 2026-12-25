"""Styles in the person's own words, and free designs that move.

    python -m unittest tests.test_animated_styles -v

A brand's style is its own, a one-off request leaves it alone, a batch kept in one style is not
scolded for it, and a film is refused unless it can be read, really moves, does not flash and plays on
a phone. The filming tests need the page renderer and ffmpeg, and are skipped, with the reason, without them.
"""
from __future__ import annotations

import contextlib
import copy
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands                                               # noqa: E402
from smf.studio import batch_cli, render, render_cli                 # noqa: E402
from smf.studio.render import free, library, motion, referee         # noqa: E402
from smf.studio.render.spec import validate_spec                     # noqa: E402
from tests.test_picture_plan import PLAN, DrawnRenderer              # noqa: E402
from tests.test_render import GOOD_CSS, GOOD_HTML, RenderCase, free_spec, needs_browser, needs_pillow      # noqa: E402
from tests.test_render_referee import RefereeCase, picture           # noqa: E402

PAPER = "Warm cut paper with visible grain. Few things, big."
NEON = "a rainy neon city at night"

try:
    motion.encoder()
    needs_ffmpeg = lambda test: test                                 # noqa: E731
except RuntimeError as why:
    needs_ffmpeg = unittest.skip("films cannot be made here: %s" % why)


@needs_pillow
class TestABrandsOwnStyle(RenderCase):
    def setUp(self):
        super().setUp()
        self.bakery = brands.update(self.bakery.id, {"visual": {"picture_style": PAPER}})

    def draw(self, brand=None, **plan):
        return render.render_with_report(brand or self.bakery, free_spec(GOOD_HTML, GOOD_CSS, plan=dict(PLAN, **plan)),
                                         renderer=DrawnRenderer())[1]

    def settings(self, brand):
        return json.loads((Path(brand.home) / "brand-master.json").read_text(encoding="utf-8"))["visual"]

    def printed(self, brand):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(render_cli.cli_visuals(["--brand", brand.id, "--looks"]), 0)
        return out.getvalue()

    def test_a_new_graphic_starts_from_it_without_being_asked(self):
        report = self.draw()
        self.assertEqual(report["style"], {"words": PAPER, "from": "brand"})
        design = json.loads((Path(report["folder"]) / report["design"]).read_text(encoding="utf-8"))
        self.assertEqual(design["plan"], dict(PLAN, style=PAPER))
        self.assertIn('Style: "%s"' % PAPER, (Path(report["folder"]) / report["words_sheet"]).read_text(encoding="utf-8"))
        self.assertIn("own style (start every picture from this unless the person asks for another): " + PAPER,
                      self.printed(self.bakery))

    def test_a_different_style_asked_for_once_changes_nothing_that_is_saved(self):
        before = self.settings(self.bakery)
        self.assertEqual(self.draw(style=NEON)["style"], {"words": NEON, "from": "request"})
        self.assertEqual(self.settings(self.bakery), before)
        self.assertEqual(self.draw()["style"], {"words": PAPER, "from": "brand"})

    def test_one_brands_style_never_reaches_another(self):
        self.draw()
        self.assertIsNone(self.draw(self.clinic)["style"])
        self.assertNotIn("style", library.recent_designs(self.clinic)[0]["plan"])
        self.assertNotIn(PAPER, self.printed(self.clinic))
        self.assertIn("no style of its own in words yet", self.printed(self.clinic))
        self.assertNotIn("picture_style", self.settings(self.clinic))

    def test_drawing_does_not_write_into_the_spec_it_was_given(self):
        spec = free_spec(GOOD_HTML, GOOD_CSS, plan=dict(PLAN))
        was = copy.deepcopy(spec)
        render.render_with_report(self.bakery, spec, renderer=DrawnRenderer())
        self.assertEqual(spec, was)

    def test_a_kept_look_still_says_what_style_it_was_drawn_in(self):
        report = self.draw(style=NEON)
        library.save_look(self.bakery, "night", Path(report["folder"]) / report["design"])
        self.assertEqual([r["style"] for r in library.list_looks(self.bakery)], [NEON])

    def test_a_style_is_free_text_with_a_limit(self):
        said = lambda style: " ".join(validate_spec(self.bakery, free_spec(GOOD_HTML, GOOD_CSS, plan=dict(PLAN, style=style))))
        self.assertEqual(said("a 1970s cookbook, but sadder"), "")
        self.assertIn("at most 600", said("word " * 200))
        self.assertIn("should be text", said(["neon"]))


class TestABatchInOneStyle(RefereeCase):
    def styled(self, pid, style, way="crowd", **kw):
        path = picture(self.visuals / pid / (pid + "-01-picture.png"), **kw)
        (path.parent / render.REPORT_NAME).write_text(json.dumps(
            {"brand": self.bakery.id, "format": "free", "files": [path.name], "picture_claims": [],
             "plan": dict(PLAN, way=way, look="scene", style=style)}), encoding="utf-8")
        self.post(pid, path)

    # Three dark pictures with a few faint marks: the same colours, each with its own layout.
    LAYOUTS = (((90, 40, 300),), ((20, 560, 420),), ((300, 300, 180),))

    def three(self, *styles):
        for pid, way, style, lines in zip(("mon", "tue", "wed"), ("crowd", "cut-open", "joined-up"), styles, self.LAYOUTS):
            self.styled(pid, style, way, lines=lines, ink=(90, 70, 60))
        return self.judge()

    def test_sharing_colours_and_a_look_on_purpose_is_not_a_fault(self):
        self.assertEqual(self.three(PAPER, PAPER.upper(), PAPER)["notes"], [])

    def test_with_no_style_named_the_same_pictures_are_told(self):
        kinds = {f["kind"] for f in self.three("", "", "")["notes"]}
        self.assertEqual(kinds, {"alike", "look-share"})

    def test_one_style_does_not_excuse_one_layout_or_one_idea(self):
        for pid, width in (("mon", 700), ("tue", 640), ("wed", 580)):
            self.styled(pid, PAPER, lines=((90, 300, width), (90, 420, width - 140)))
        found = self.judge()["notes"]
        self.assertEqual({f["kind"] for f in found}, {"alike", "way-share"})
        self.assertIn("share a style on purpose, but they share a layout too", found[0]["text"])

    def test_two_styles_that_came_out_the_same_are_told(self):
        found = self.three(PAPER, NEON, PAPER)["notes"]
        self.assertIn("style-missed", {f["kind"] for f in found})
        self.assertIn(NEON, " ".join(f["text"] for f in found))


class TestAPdfSavedByTheFactory(RefereeCase):
    def test_attaching_it_checks_the_words_on_its_slides_and_never_calls_it_somebody_elses(self):
        path = picture(self.visuals / "doc" / "doc-01-cover.png")
        (path.parent / "doc.pdf").write_bytes(b"%PDF-1.4")
        (path.parent / render.REPORT_NAME).write_text(json.dumps(
            {"brand": self.bakery.id, "files": [path.name], "pdf": "doc.pdf",
             "picture_claims": [{"file": path.name, "slide": "Slide 1", "texts": ["97 percent of loaves"]}]}),
            encoding="utf-8")
        post = mock.Mock(id="p1", proof_ids=[], facts_check={}, sourcing="passed",
                         media_paths=[str((path.parent / "doc.pdf").relative_to(self.bakery.home))])
        with mock.patch("smf.studio.posts.settle_sourcing"):
            said = " ".join(batch_cli._fold_in_picture_claims(self.bakery, post))
        self.assertNotIn("not drawn here", said)
        self.assertIn("Slide 1 shows", said)


class TestWhatAMovingDesignMayHold(RenderCase):
    def said(self, html=GOOD_HTML, css=GOOD_CSS, **slide):
        spec = free_spec(html, css)
        spec["slides"][0].update(slide)
        return " ".join(validate_spec(self.bakery, spec))

    def test_a_film_needs_a_sensible_length_and_something_that_moves(self):
        moves = GOOD_CSS + ".p{animation:in 1s both}@keyframes in{from{opacity:0}}"
        self.assertEqual(self.said(css=moves, seconds=6), "")
        for wrong in (2, 16, "6", True):
            self.assertIn("from 3 to 15", self.said(css=moves, seconds=wrong), wrong)
        self.assertIn("holds no @keyframes", self.said(seconds=6))
        self.assertIn("!important", self.said(css=moves + ".h{animation:in 1s ! important}", seconds=6))
        self.assertIn("swaps one picture file", self.said(
            css=moves + "@keyframes b{from{opacity:1}to{background:url(brand:Brand/brand-kit/photos/a.png)}}", seconds=6))

    def test_texture_and_repeats_are_allowed_and_files_and_code_still_are_not(self):
        svg = ("<svg><defs><filter id='g'><feTurbulence baseFrequency='.4'/><feDisplacementMap in='SourceGraphic' scale='4'/>"
               "</filter><pattern id='p' width='9' height='9'></pattern></defs><circle id='c' r='9' filter='url(#g)'/>%s</svg>")
        self.assertEqual(self.said(GOOD_HTML + svg % "<use href='#c' x='40'/>"), "")
        for bad in ("<use href='other.svg#c'/>", "<use href='https://example.com/a.svg#c'/>", "<use xlink:href='#c'/>",
                    "<a href='#c'>x</a>"):
            self.assertIn("href' loads a file", self.said(GOOD_HTML + svg % bad), bad)
        for bad in ("<feImage href='#c'/>", "<foreignObject></foreignObject>", "<animate/>", "<set/>", "<text>97%</text>",
                    "<script>x()</script>", "<style>a{}</style>"):
            self.assertIn("cannot be used in a free design", self.said(GOOD_HTML + svg % bad), bad)


@needs_pillow
class TestTheFilmChecksThemselves(unittest.TestCase):
    def frames(self, *levels):
        import numpy as np
        return [np.full((20, 20, 3), v, dtype=np.float32) for v in levels]

    def test_fast_flashing_is_found_and_slow_change_is_not(self):
        fast, slow = [0, 0, 0, 255, 255, 255] * 10, [0] * 15 + [255] * 15
        self.assertEqual(motion.flash_share(self.frames(*fast)), 1.0)             # five flashes a second
        self.assertEqual(motion.flash_share(self.frames(*(slow * 3))), 0.0)       # one a second
        self.assertEqual(motion.flash_share(self.frames(*range(0, 180, 3))), 0.0)
        ramps = ([20 * i for i in range(4)] + [60 - 20 * i for i in range(4)]) * 8        # too faint to count
        self.assertEqual(motion.flash_share(self.frames(*ramps)), 0.0)

    def test_red_flashing_counts_even_when_the_brightness_hardly_changes(self):
        import numpy as np
        red, dark = np.zeros((20, 20, 3), np.float32), np.zeros((20, 20, 3), np.float32)
        red[..., 0] = 190
        dark[..., 0] = 90
        dark[..., 1:] = 90
        self.assertEqual(motion.flash_share(([red] * 3 + [dark] * 3) * 10), 1.0)

    def test_movement_is_measured_apart_from_the_words(self):
        frames = self.frames(10, 10)
        frames[1][0:2, 0:5] = 200
        self.assertGreater(motion.moved_share(frames), 0.02)
        self.assertEqual(motion.moved_share(frames, [(0, 0, 110, 40)]), 0.0)
        self.assertEqual(motion.moved_share(self.frames(10, 10)), 0.0)

    def test_more_words_need_a_longer_look(self):
        self.assertEqual(motion.hold_needed(["It is cold."]), motion.HOLD_LEAST)
        self.assertEqual(motion.hold_needed(["one two three four five six", "seven eight nine"]), 3.0)

    def test_words_in_the_apps_own_corner_are_a_note(self):
        info = {"drawing_moves": 0.3, "words_at": [(90, 1700, 600, 1780)]}
        self.assertIn("draw their own buttons", " ".join(motion.notes("The picture", info, (1080, 1920))))
        self.assertEqual(motion.notes("The picture", info, (1080, 1350)), [])
        self.assertIn("hardly anything moves", " ".join(motion.notes("P", dict(info, drawing_moves=0.0), (1080, 1350))))


BOX = "<div class='box'></div>"
MOVING = GOOD_CSS + (".box{position:absolute;left:100px;top:800px;width:300px;height:300px;background:#C4581C;"
                     "animation:go .6s linear .2s both}@keyframes go{from{transform:none}to{transform:translateX(500px)}}")


@needs_browser
@needs_ffmpeg
@needs_pillow
class TestAFilm(RenderCase):
    def film(self, css=MOVING, html=GOOD_HTML + BOX, out=None, **extra):
        spec = free_spec(html, css, plan=PLAN, size="square", **extra)
        spec["slides"][0]["seconds"] = 3
        return render.render_with_report(self.bakery, spec, out or self.out)

    def refused(self, css, html=GOOD_HTML + BOX):
        with self.assertRaises(render.RenderError) as cm:
            self.film(css, html)
        self.assertEqual([p for p in Path(self.out).rglob("*") if p.is_file()], [], "something was saved")
        return str(cm.exception)

    def test_it_is_right_for_phones_repeats_exactly_and_ends_on_the_still(self):
        from PIL import Image, ImageChops
        (still, film), report = self.film()
        self.assertEqual(motion.file_problems(film, (1080, 1080), 90), [])
        self.assertIn("its size is", " ".join(motion.file_problems(film, (1080, 1350), 90)))
        self.assertIn("its number of frames is", " ".join(motion.file_problems(film, (1080, 1080), 91)))
        info = report["films"][0]
        self.assertEqual((info["file"], info["still"], info["seconds"]), (film.name, still.name, 3.0))
        self.assertEqual(info["words_still_for"], 3.0)
        with Image.open(info["strip"]) as strip, Image.open(str(still)) as im:
            wide, tall = render.PHONE_WIDTH, render.PHONE_WIDTH
            last = strip.crop((strip.width - 16 - wide, 16, strip.width - 16, 16 + tall))
            same = im.convert("RGB").resize((wide, tall), Image.LANCZOS)
            self.assertIsNone(ImageChops.difference(last, same).getbbox(), "the still is not the film's last frame")
            first = strip.crop((16, 16, 16 + wide, 16 + tall))
            self.assertIsNotNone(ImageChops.difference(first, same).getbbox())
        (still2, film2), _ = self.film(out=Path(self.tmp.name) / "again")
        self.assertEqual((still.read_bytes(), film.read_bytes()), (still2.read_bytes(), film2.read_bytes()))

    def test_the_words_in_it_are_checked_when_it_is_attached_and_it_is_compared_by_its_still(self):
        out = Path(self.bakery.path("Output", "visuals", "cold"))
        (still, film), _ = self.film(out=out)
        rel = str(film.relative_to(self.bakery.home))
        self.assertIn("Your dough is not late.", batch_cli._picture_report(self.bakery, rel)["texts"])
        post = mock.Mock(id="p1", media_paths=[rel])
        cover = referee._cover(self.bakery, post)
        self.assertEqual((Path(cover["file"]).name, cover["plan"]["way"]), (still.name, PLAN["way"]))

    def test_words_that_come_too_late_vanish_or_are_covered_are_refused(self):
        self.assertIn("hold still for only", self.refused(MOVING + ".p{animation:in .5s linear 1.5s both}@keyframes in{from{opacity:0}}"))
        self.assertIn("gone before the end", self.refused(MOVING + ".p{animation:bye .2s linear 1s both}@keyframes bye{to{opacity:0}}"))
        self.assertIn("covers these words", self.refused(
            MOVING + ".lid{position:absolute;left:0;top:0;width:1080px;height:600px;background:var(--ground);opacity:0;"
            "animation:lid 1s steps(1,end) 1.2s 1}@keyframes lid{0%{opacity:1}99%{opacity:1}to{opacity:0}}",
            GOOD_HTML + BOX + "<div class='lid'></div>"))

    def test_nothing_moving_and_flashing_are_refused(self):
        self.assertIn("almost nothing moves", self.refused(GOOD_CSS + ".box{animation:x 1s both}@keyframes x{to{margin-left:4px}}"))
        self.assertIn("nothing in it moves", self.refused(GOOD_CSS + "@keyframes x{to{opacity:0}}"))
        self.assertIn("flashes more than", self.refused(
            MOVING + ".box{animation:f .2s steps(1,end) infinite}@keyframes f{0%{background:#000}50%{background:#fff}}"))

    def test_without_the_video_tools_it_says_so_before_drawing(self):
        with mock.patch.object(motion, "encoder", side_effect=RuntimeError("The video tools are not installed yet.")):
            self.assertIn("Without 'seconds' the still picture can be drawn now", self.refused(MOVING))


if __name__ == "__main__":
    unittest.main()
