"""Picture referee tests: a batch's pictures are compared with each other, a free design that is
only words is told so, and every line on a picture is listed with the source it was given.

    python -m unittest tests.test_render_referee -v

The comparisons run on small pictures made here with the imaging library, so they need no
browser. Two tests draw real free designs and are skipped, with the reason, where the page
renderer is not installed.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf.studio import batch_cli, grounding, posts as P, render      # noqa: E402
from smf.studio.render import checks, free, referee                  # noqa: E402
from tests.test_render import RenderCase, free_spec, needs_browser, needs_pillow      # noqa: E402

DARK, CREAM, WHITE, RUST = (43, 29, 22), (247, 240, 230), (255, 255, 255), (196, 88, 28)


def picture(path, ground=DARK, ink=WHITE, lines=((90, 300, 700), (90, 420, 560)), extra=()):
    """A stand-in for a drawn card, 540x675: bars where the lines of words would be. `lines` are
    (left, top, width); `extra` are boxes (left, top, right, bottom, colour) drawn after them."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (540, 675), ground)
    d = ImageDraw.Draw(im)
    for left, top, width in lines:
        step = 20 + width % 13                             # broken up like letters, and differently for other words
        for x in range(left, left + width, step):
            d.rectangle([x, top, x + step - 10, top + 60], fill=ink)
    for left, top, right, bottom, colour in extra:
        d.rectangle([left, top, right, bottom], fill=colour)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    im.save(str(path))
    return Path(path)


class FakeRenderer(object):
    """Stands in for the browser: writes a small file per slide."""

    def __init__(self):
        self.refused = []

    def render(self, page_html, out_path, size=(1080, 1350), label="This picture"):
        Path(out_path).write_bytes(b"drawn")
        return {"shrunk": [], "fonts": []}


@needs_pillow
class RefereeCase(RenderCase):
    def setUp(self):
        super().setUp()
        self.visuals = Path(self.bakery.path("Output", "visuals"))
        self.posts = []

    def post(self, pid, *media, platform="instagram", identity="person"):
        post = P.Post(id=pid, brand=self.bakery.id, identity=identity, platform=platform, text="A post.",
                      media_paths=[str(m) for m in media])
        self.posts.append(post)
        return post

    def drawn_as(self, fmt, path, **kw):
        """A picture with the report the Factory leaves beside one it drew in a fixed format."""
        path = picture(path, **kw)
        (path.parent / render.REPORT_NAME).write_text(json.dumps(
            {"brand": self.bakery.id, "format": fmt, "files": [path.name], "picture_claims": []}), encoding="utf-8")
        return path

    def judge(self, batch="week-1"):
        return referee.judge_batch(self.bakery, batch, self.posts)

    def said(self, found, key):
        return " ".join(f["text"] for f in found[key])

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = batch_cli.main(list(args))
        return code, out.getvalue()


class TestPicturesThatAreTheSameMustBeFixed(RefereeCase):
    def test_two_near_identical_first_pictures_in_one_feed_must_be_fixed(self):
        a = picture(self.visuals / "a" / "monday-01-card.png")
        b = picture(self.visuals / "b" / "thursday-01-card.png", extra=[(90, 600, 110, 612, RUST)])     # a dot in the footer
        self.post("p1", a)
        self.post("p2", b)
        found = self.judge()
        self.assertEqual([f["posts"] for f in found["must_fix"]], [["p1", "p2"]])
        said = self.said(found, "must_fix")
        for needle in ("monday-01-card.png", "thursday-01-card.png", "post p1", "post p2", "almost the same picture",
                       "person on instagram"):
            self.assertIn(needle, said)
        self.assertNotIn("\u2014", said)
        self.assertEqual(found["compared"], 2)

    def test_two_clearly_different_pictures_pass_and_the_verdict_never_changes(self):
        self.post("p1", picture(self.visuals / "a" / "words-01-card.png"))
        self.post("p2", picture(self.visuals / "b" / "loaf-01-card.png", ground=CREAM, ink=DARK,
                                lines=[(60, 520, 300)], extra=[(60, 60, 480, 440, RUST), (120, 120, 420, 380, DARK)]))
        found = self.judge()
        self.assertEqual((found["must_fix"], found["notes"], found["not_compared"]), ([], [], []))
        self.assertEqual(found["compared"], 2)
        self.assertEqual(self.judge(), found)                           # the same pictures, the same verdict

    def test_the_same_picture_on_two_platforms_is_cross_posting_not_a_repeat(self):
        a = picture(self.visuals / "a" / "monday-01-card.png")
        self.post("p1", a, platform="instagram")
        self.post("p2", a, platform="linkedin")
        self.post("p3", a, identity="company")
        found = self.judge()
        self.assertEqual((found["must_fix"], found["notes"]), ([], []))

    def test_a_carousels_own_slides_are_never_compared_with_each_other(self):
        # Four slides in one frame, two of them identical: one post, so one piece of work.
        slides = [picture(self.visuals / "a" / ("bake-0%d-slide.png" % n), lines=[(90, 300, 300 + 20 * (n % 2))])
                  for n in (1, 2, 3, 4)]
        self.post("p1", *slides)
        # Another post in the same feed ends on that very closing slide. Only first pictures are compared.
        cover = picture(self.visuals / "b" / "class-01-cover.png", ground=CREAM, ink=DARK,
                        extra=[(60, 60, 480, 250, RUST)])
        self.post("p2", cover, slides[3])
        found = self.judge()
        self.assertEqual((found["must_fix"], found["notes"], found["not_compared"]), ([], [], []))
        self.assertEqual(found["compared"], 2)

    def test_attach_refuses_the_repeat_and_saves_nothing(self):
        a = picture(self.visuals / "a" / "monday-01-card.png")
        b = picture(self.visuals / "b" / "thursday-01-card.png")
        self.post("p1", a)
        self.post("p2")
        path = self.bakery.path("Output", "batches", "week-1.json")
        P.save_batch(self.posts, path)
        code, said = self.cli("attach", "--brand", self.bakery.id, "--batch", "week-1", "--id", "p2", "--media", str(b))
        self.assertEqual(code, 1)
        self.assertIn("Not saved.", said)
        self.assertIn("almost the same picture", said)
        self.assertEqual(P.load_batch(path, self.bakery.id)[0][1].media_paths, [])
        # A different picture goes on, and `posts check` then has nothing to fix.
        c = picture(self.visuals / "c" / "loaf-01-card.png", ground=CREAM, ink=DARK, extra=[(60, 60, 480, 440, RUST)])
        code, said = self.cli("attach", "--brand", self.bakery.id, "--batch", "week-1", "--id", "p2", "--media", str(c))
        self.assertEqual(code, 0, said)
        code, said = self.cli("check", "--brand", self.bakery.id, "--batch", "week-1")
        self.assertEqual(code, 0, said)
        self.assertIn("first picture of 2 post(s) was compared", said)
        self.assertNotIn("Fix before review", said)

    def test_check_fails_a_batch_whose_pictures_became_the_same_after_they_were_attached(self):
        a = picture(self.visuals / "a" / "monday-01-card.png")
        b = picture(self.visuals / "b" / "thursday-01-card.png")           # drawn again in place, now a copy of the first
        self.post("p1", a)
        self.post("p2", b)
        P.save_batch(self.posts, self.bakery.path("Output", "batches", "week-1.json"))
        code, said = self.cli("check", "--brand", self.bakery.id, "--batch", "week-1")
        self.assertEqual(code, 1)
        self.assertIn("Fix before review:", said)
        self.assertIn("thursday-01-card.png", said)


class TestVarietyAcrossABatchIsReportedInPlainWords(RefereeCase):
    def test_a_streak_of_one_fixed_format_is_a_note_that_names_the_pictures(self):
        widths = {"mon": 700, "tue": 420, "wed": 560}
        for day, width in widths.items():
            self.post(day, self.drawn_as("stat", self.visuals / day / ("%s-01-stat.png" % day),
                                         lines=[(90, 300, width), (90, 420, 900 - width)]))
        self.post("thu", self.drawn_as("notes", self.visuals / "thu" / "thu-01-notes.png", ground=CREAM, ink=DARK,
                                       lines=[(60, 80, 200), (60, 200, 420), (60, 300, 380)]))
        found = self.judge()
        self.assertEqual(found["must_fix"], [])                         # other words in the same frame are not a repeat
        said = self.said(found, "notes")
        self.assertIn("3 posts in a row for person on instagram use the same fixed format (stat)", said)
        self.assertIn("3 of the 4 posts with pictures", said)
        self.assertIn("more than about a third", said)
        for day in widths:
            self.assertIn("%s-01-stat.png" % day, said)
        self.assertNotIn("look alike", said)                            # one format is alike by design: said once, by name
        self.assertEqual(len(found["notes"]), 2)

    def test_a_post_between_them_ends_the_run_and_two_of_six_is_not_too_many(self):
        for n, fmt in enumerate(["stat", "notes", "stat", "split", "carousel", "headline"]):
            self.post("p%d" % n, self.drawn_as(fmt, self.visuals / str(n) / ("p%d-01-card.png" % n),
                                               ground=(40 * n, 90, 200 - 30 * n), lines=[(60, 80 + 90 * n, 200 + 40 * n)]))
        found = self.judge()
        self.assertEqual((found["must_fix"], found["notes"]), ([], []))

    def test_two_free_designs_in_one_layout_get_a_note_and_stop_nothing(self):
        # Free designs carry no format name, so the pictures themselves are what is compared.
        self.post("p1", picture(self.visuals / "a" / "late-01-picture.png", lines=[(90, 300, 380), (90, 420, 300)]))
        self.post("p2", picture(self.visuals / "b" / "salt-01-picture.png", lines=[(90, 300, 330), (90, 420, 380)]))
        found = self.judge()
        self.assertEqual(found["must_fix"], [])
        self.assertEqual([f["posts"] for f in found["notes"]], [["p1", "p2"]])
        self.assertIn("look alike (the same layout and colours with other words)", self.said(found, "notes"))


class TestEarlierWorkAndWhatCouldNotBeCompared(RefereeCase):
    def test_a_repeat_of_an_earlier_batch_is_a_note_because_it_may_be_on_purpose(self):
        old = picture(self.visuals / "old" / "autumn-01-card.png")
        earlier = [P.Post(id="o1", brand=self.bakery.id, identity="person", platform="instagram", text="Earlier.",
                          media_paths=[str(old)])]
        P.save_batch(earlier, self.bakery.path("Output", "batches", "week-0.json"))
        self.post("p1", picture(self.visuals / "a" / "monday-01-card.png"))
        found = self.judge()
        self.assertEqual(found["must_fix"], [])
        self.assertIn("almost the same picture as \"autumn-01-card.png\" (post o1) in the earlier batch 'week-0'",
                      self.said(found, "notes"))

    def test_a_comparison_that_could_not_be_made_says_so(self):
        broken = self.visuals / "a" / "monday-01-card.png"
        broken.parent.mkdir(parents=True)
        broken.write_bytes(b"not a picture")
        self.post("p1", broken)
        self.post("p2", picture(self.visuals / "b" / "thursday-01-card.png"))
        batches = Path(self.bakery.path("Output", "batches"))
        batches.mkdir(parents=True, exist_ok=True)
        (batches / "week-0.json").write_text("{ damaged", encoding="utf-8")
        found = self.judge()
        said = self.said(found, "not_compared")
        self.assertIn("\"monday-01-card.png\" (post p1) could not be opened as a picture", said)
        self.assertIn("The earlier batch 'week-0' could not be read", said)
        self.assertEqual(found["compared"], 1)
        P.save_batch(self.posts, str(batches / "week-1.json"))
        code, out = self.cli("check", "--brand", self.bakery.id, "--batch", "week-1")
        self.assertIn("Not compared:", out)
        self.assertIn("monday-01-card.png", out)

    def test_a_video_or_a_post_with_no_picture_is_left_alone(self):
        clip = self.visuals / "a" / "clip.mp4"
        clip.parent.mkdir(parents=True)
        clip.write_bytes(b"video")
        self.post("p1", clip)
        self.post("p2")
        found = self.judge()
        self.assertEqual(found, {"must_fix": [], "notes": [], "not_compared": [], "compared": 0})


@needs_pillow
class TestAFreeDesignThatIsOnlyWords(RenderCase):
    def test_what_is_left_once_the_words_are_hidden_is_measured(self):
        from PIL import Image, ImageDraw
        flat = Image.new("RGB", (1080, 1350), CREAM)
        blend = Image.linear_gradient("L").resize((1080, 1350)).convert("RGB")
        ruled = flat.copy()
        ImageDraw.Draw(ruled).rectangle([90, 700, 990, 708], fill=RUST)
        loaf = flat.copy()
        d = ImageDraw.Draw(loaf)
        d.ellipse([160, 180, 920, 640], fill=RUST, outline=DARK, width=10)
        for x in range(260, 860, 60):
            d.line([x, 240, x - 30, 580], fill=DARK, width=10)
        d.rectangle([120, 640, 960, 670], fill=DARK)

        def share(im):
            data = io.BytesIO()
            im.save(data, "PNG")
            return checks.drawing_share(data.getvalue())

        self.assertEqual(share(flat), 0.0)
        self.assertEqual(share(blend), 0.0)                            # a smooth blend is still a background
        self.assertLess(share(ruled), free.WORDS_ONLY_BELOW)           # a rule under the words is not a picture
        self.assertGreater(share(loaf), free.WORDS_ONLY_BELOW)

    def test_the_note_is_plain_and_an_unmeasured_picture_is_never_passed_as_fine(self):
        notes = free.drawing_notes(["Picture 1 of 3", "Picture 2 of 3", "Picture 3 of 3"], [0.02, 0.4, None])
        self.assertEqual(len(notes), 2)
        self.assertIn("Picture 1 of 3 is little more than words on a background", notes[0])
        self.assertIn("2% of it has anything drawn", notes[0])
        self.assertIn("A fixed format (headline, bold-text, notes) already does that well", notes[0])
        self.assertIn("carry the idea in the picture", notes[0])
        self.assertIn("Picture 3 of 3: what this picture shows apart from its words could not be measured", notes[1])

    @needs_browser
    def test_a_words_only_free_design_is_drawn_with_the_note(self):
        html = "<div class='h'>Your dough is not late.</div><p class='p'>It is cold.</p>"
        css = (".h{margin:120px 90px 40px;font:800 120px/1 'smf-display';color:var(--ink)}"
               ".p{margin:0 90px;font:500 48px/1.3 'smf-body';color:var(--ink)}")
        files, report = render.render_with_report(self.bakery, free_spec(html, css), self.out / "words")
        self.assertTrue(files[0].is_file())                             # a note, never a refusal
        self.assertEqual(report["drawing"], [0.0])
        self.assertEqual(len([n for n in report["notes"] if "little more than words on a background" in n]), 1)

    @needs_browser
    def test_a_free_design_with_a_real_picture_and_the_fixed_formats_get_no_note(self):
        loaf = ("<svg width='1080' height='700' viewBox='0 0 1080 700'><ellipse cx='540' cy='400' rx='380' ry='220' "
                "fill='#c0703a' stroke='#5a2f12' stroke-width='10'/>"
                + "".join("<path d='M%d 250 q40 150 -20 300' stroke='#5a2f12' stroke-width='10' fill='none'/>" % x
                          for x in range(300, 800, 90))
                + "<rect x='120' y='600' width='840' height='30' fill='#5a2f12'/></svg>"
                  "<div class='h'>Score it deep.</div>")
        css = ".h{margin:20px 90px;font:800 120px/1 'smf-display';color:var(--ink)}"
        _files, report = render.render_with_report(self.bakery, free_spec(loaf, css), self.out / "loaf")
        self.assertGreater(report["drawing"][0], free.WORDS_ONLY_BELOW)
        self.assertEqual([n for n in report["notes"] if "words on a background" in n], [])
        # A fixed format is a word card by design: it is not measured and never gets the note.
        _files, report = render.render_with_report(self.bakery, self.carousel_spec(), self.out / "carousel")
        self.assertEqual(report["drawing"], [])
        self.assertEqual([n for n in report["notes"] if "words on a background" in n], [])


class TestTheWordsSheet(RenderCase):
    def draw(self, spec, folder):
        files, report = render.render_with_report(self.bakery, spec, self.out / folder, renderer=FakeRenderer())
        return (self.out / folder / report["words_sheet"]).read_text(encoding="utf-8"), report

    def test_every_line_on_every_picture_is_listed_with_the_source_it_was_given(self):
        sheet, report = self.draw(self.carousel_spec(), "carousel")
        self.assertEqual(report["words_sheet"], "bake-day-words.txt")
        self.assertIn("WORDS ON EACH PICTURE: bake-day", sheet)
        self.assertIn(self.bakery.name, sheet)
        for entry in report["picture_claims"]:
            self.assertIn(entry["file"], sheet)
            for line in entry["texts"]:
                self.assertIn('"%s"' % line, sheet)
        self.assertEqual(sheet.count("no source given"), 1 + sum(len(e["texts"]) for e in report["picture_claims"]))
        self.assertNotIn("\u2014", sheet)
        self.assertNotIn(str(self.out), sheet)                          # a sheet for a person: no file paths

    def test_a_number_shows_what_the_fact_check_found_and_the_sheet_never_softens_it(self):
        card = {"format": "stat", "identity": "person", "name": "sell out",
                "slides": [{"stat": "97%", "headline": "of our class places sell out in a day."}]}
        sheet, report = self.draw(card, "none")
        self.assertIn("no source given", sheet)
        self.assertIn('checked: "97%" (a figure) is NOT confirmed', sheet)
        self.assertTrue(report["warnings"])                             # the tracing rule itself is untouched

        card["slides"][0]["source"] = "a survey we read somewhere"
        sheet, report = self.draw(card, "typed")
        self.assertIn('source: "a survey we read somewhere" (typed on the picture as written', sheet)
        self.assertIn("is NOT confirmed", sheet)
        self.assertTrue(report["warnings"])

        card["slides"][0]["source"] = "fact:no-such-fact"
        sheet, _report = self.draw(card, "nowhere")
        self.assertIn("source: fact:no-such-fact, which points to nothing in", sheet)
        self.assertIn("is NOT confirmed", sheet)

        fact = grounding.add_fact(self.bakery, "97% of our class places sell out within a day.", "class sign-up sheets")
        card["slides"][0]["source"] = "fact:" + fact["id"]
        sheet, report = self.draw(card, "pointer")
        self.assertIn('source: fact:%s, one of %s\'s own recorded facts, from "class sign-up sheets"'
                      % (fact["id"], self.bakery.name), sheet)
        self.assertIn('checked: "97%" (a figure) is confirmed by the brand\'s own files', sheet)
        self.assertEqual(report["warnings"], [])

    def test_a_picture_with_no_readable_words_says_so(self):
        sheet = referee.words_sheet(self.bakery, "loaf", [{"file": "loaf-01-picture.png", "slide": "The picture",
                                                           "source": "", "texts": [], "checked": []}])
        self.assertIn("No words were read from this picture", sheet)

    def test_the_sheet_is_replaced_with_the_pictures_and_only_when_they_all_pass(self):
        self.draw(self.carousel_spec(), "set")
        before = (self.out / "set" / "bake-day-words.txt").read_bytes()
        spec = self.carousel_spec()
        spec["slides"][0]["headline"] = "Why our crust sings when you press it"

        class Refusing(FakeRenderer):
            def render(self, page_html, out_path, size=(1080, 1350), label="This picture"):
                raise render.RenderError("%s, headline: this line is too long to fit." % label)

        with self.assertRaises(render.RenderError):
            render.render_with_report(self.bakery, spec, self.out / "set", renderer=Refusing())
        self.assertEqual((self.out / "set" / "bake-day-words.txt").read_bytes(), before)
        sheet, _report = self.draw(spec, "set")
        self.assertIn("sings", sheet)


if __name__ == "__main__":
    unittest.main()
