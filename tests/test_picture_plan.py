"""Picture plan tests: a free design says what it is meant to show, designs saved before plans
existed still work, and a batch that leans on one way or one look is told so.

    python -m unittest tests.test_picture_plan -v

Only the last test draws a real picture; it is skipped, with the reason, where the page renderer
is not installed.
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf.studio import render, render_cli                            # noqa: E402
from smf.studio.render import free, library                          # noqa: E402
from smf.studio.render.spec import validate_spec                     # noqa: E402
from tests.test_render import GOOD_CSS, GOOD_HTML, RenderCase, free_spec, needs_browser, needs_pillow      # noqa: E402
from tests.test_render_referee import RefereeCase, picture           # noqa: E402

PLAN = {"idea": "Cold dough is slow dough, so a long wait is not a mistake.", "way": "borrowed-scene",
        "look": "scene", "setting": "a bus stop at night in the snow"}


class DrawnRenderer(object):
    """Stands in for the browser on a free page: a small picture and the words it would have read."""

    def __init__(self):
        self.refused = []

    def render(self, page_html, out_path, size=(1080, 1350), label="This picture", locked=None):
        picture(out_path)
        return {"shrunk": [], "fonts": [], "texts": ["It is cold."], "drawing": 0.4,
                "bare": Path(out_path).read_bytes()}


class TestThePlanIsChecked(RenderCase):
    def problems(self, plan):
        return " ".join(validate_spec(self.bakery, free_spec(GOOD_HTML, GOOD_CSS, plan=plan)))

    def test_a_whole_plan_is_accepted_and_so_is_an_older_design_without_one(self):
        self.assertEqual(self.problems(PLAN), "")
        self.assertEqual(self.problems(None), "")
        self.assertEqual(validate_spec(self.bakery, free_spec(GOOD_HTML, GOOD_CSS)), [])

    def test_a_plan_that_is_not_finished_is_refused_with_what_is_missing(self):
        self.assertIn("The plan needs 'idea'", self.problems({}))
        for key in PLAN:
            self.assertIn("The plan needs '%s'" % key, self.problems({k: v for k, v in PLAN.items() if k != key}), key)
            self.assertNotEqual(self.problems(dict(PLAN, **{key: "  "})), "", key)
        self.assertIn("four settings", self.problems("a loaf"))

    def test_a_name_nobody_knows_is_refused_with_the_names_that_exist(self):
        said = self.problems(dict(PLAN, way="metaphor", look="nice"))
        self.assertIn("'way' must be one of: amount-moves", said)
        self.assertIn("'look' must be one of: scene", said)
        self.assertIn("did you mean 'setting'", self.problems(dict(PLAN, settin="a kitchen")))
        self.assertIn("at most 200", self.problems(dict(PLAN, idea="word " * 60)))

    def test_a_fixed_format_takes_no_plan(self):
        said = " ".join(validate_spec(self.bakery, self.carousel_spec(plan=PLAN)))
        self.assertIn("'plan' only applies to a free design", said)

    def test_the_playbook_explains_every_way_and_every_look_and_no_others(self):
        text = (ROOT / "playbooks" / "words-to-pictures.md").read_text(encoding="utf-8")
        self.assertEqual(tuple(re.findall(r"^### `([a-z-]+)`", text, re.M)), free.WAYS)
        looks = text.split("## The looks", 1)[1].split("\n## ", 1)[0]
        self.assertEqual(tuple(re.findall(r"^\| `([a-z-]+)`", looks, re.M)), free.LOOKS)
        for entry in re.split(r"^### ", text.split("## The looks", 1)[0], flags=re.M)[1:]:
            for part in ("**Use it when**", "**Bakery:**", "**When it moves:**"):
                self.assertIn(part, entry, entry[:40])
        for named in re.findall(r"`([a-z]+(?:-[a-z]+)+)`", text):
            self.assertIn(named, free.WAYS + free.LOOKS)


@needs_pillow
class TestThePlanStaysWithThePicture(RenderCase):
    def draw(self, **extra):
        return render.render_with_report(self.bakery, free_spec(GOOD_HTML, GOOD_CSS, **extra), renderer=DrawnRenderer())[1]

    def test_the_report_and_the_saved_design_keep_it_and_the_list_of_designs_shows_it(self):
        report = self.draw(plan=PLAN)
        self.assertEqual(report["plan"], PLAN)
        self.assertEqual([n for n in report["notes"] if "no plan" in n], [])
        self.assertEqual(library.recent_designs(self.bakery)[0]["plan"], PLAN)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(render_cli.cli_visuals(["--brand", self.bakery.id, "--looks"]), 0)
        self.assertIn("shown as: borrowed-scene, look: scene. Cold dough is slow dough", out.getvalue())

    def test_an_older_design_with_no_plan_is_drawn_with_one_note(self):
        report = self.draw()
        self.assertTrue((Path(report["folder"]) / report["files"][0]).is_file())
        self.assertEqual(len([n for n in report["notes"] if "This design has no plan" in n]), 1)

    def test_the_words_hidden_sheet_is_kept_apart_from_the_pictures(self):
        report = self.draw(plan=PLAN)
        sheet = Path(report["words_covered"])
        self.assertTrue(sheet.is_file())
        self.assertEqual(sheet.parent.name, render.OVERVIEW_FOLDER)
        self.assertNotIn(sheet.name, report["files"])


class TestABatchThatLeansOnOneIdeaIsTold(RefereeCase):
    def planned(self, pid, way, look, plan=True):
        n = len(self.posts)
        path = picture(self.visuals / pid / (pid + "-01-picture.png"), ground=(40 * n, 90, 200 - 30 * n),
                       lines=[(60, 80 + 90 * n, 200 + 40 * n)])
        report = {"brand": self.bakery.id, "format": "free", "files": [path.name], "picture_claims": []}
        if plan:
            report["plan"] = dict(PLAN, way=way, look=look)
        (path.parent / render.REPORT_NAME).write_text(json.dumps(report), encoding="utf-8")
        self.post(pid, path)

    def test_one_way_on_most_of_a_feed_is_a_note_that_names_the_pictures(self):
        for pid, way, look in (("mon", "taken-literally", "scene"), ("tue", "taken-literally", "diagram"),
                               ("wed", "taken-literally", "close-up"), ("thu", "cut-open", "photo")):
            self.planned(pid, way, look)
        found = self.judge()
        self.assertEqual((found["must_fix"], found["not_compared"]), ([], []))
        self.assertEqual([(f["kind"], f["posts"]) for f in found["notes"]], [("way-share", ["mon", "tue", "wed"])])
        said = self.said(found, "notes")
        self.assertIn("3 of the 4 posts with pictures for person on instagram show their idea the same way "
                      "(taken-literally)", said)
        self.assertIn("wed-01-picture.png", said)

    def test_one_look_on_most_of_a_feed_is_a_note_too(self):
        for pid, way in (("mon", "crowd"), ("tue", "cut-open"), ("wed", "joined-up")):
            self.planned(pid, way, "diagram")
        self.assertEqual([f["kind"] for f in self.judge()["notes"]], ["look-share"])

    def test_a_mixed_batch_and_a_pair_say_nothing(self):
        for pid, way, look in (("mon", "crowd", "scene"), ("tue", "crowd", "scene")):
            self.planned(pid, way, look)
        self.assertEqual(self.judge()["notes"], [])                     # two pictures are too few to lean on anything
        for pid, way, look in (("wed", "cut-open", "diagram"), ("thu", "joined-up", "photo")):
            self.planned(pid, way, look)
        self.assertEqual(self.judge()["notes"], [])                     # two of four is about a third, rounded up

    def test_a_free_design_with_no_plan_is_said_to_be_uncounted(self):
        for pid, way, look in (("mon", "crowd", "scene"), ("tue", "cut-open", "diagram")):
            self.planned(pid, way, look)
        self.planned("wed", None, None, plan=False)
        found = self.judge()
        self.assertEqual([(f["kind"], f["posts"]) for f in found["not_compared"]], [("no-plan", ["wed"])])
        self.assertIn("was drawn without a plan", self.said(found, "not_compared"))


@needs_browser
@needs_pillow
class TestTheWordsReallyAreHidden(RenderCase):
    def test_the_sheet_shows_the_drawing_and_none_of_the_words(self):
        from PIL import Image
        html = "<div style='position:absolute;left:0;top:900px;width:1080px;height:300px;background:#C4581C'></div>" + GOOD_HTML
        _files, report = render.render_with_report(self.bakery, free_spec(html, GOOD_CSS, plan=PLAN), self.out)

        def colours(sheet, top, bottom):
            with Image.open(report[sheet]) as im:
                return len(im.convert("RGB").crop((20, 16 + top, 370, 16 + bottom)).getcolors(100000))

        self.assertGreater(colours("overview", 20, 200), 1)              # the words
        self.assertEqual(colours("words_covered", 20, 200), 1)           # the same place, words hidden
        self.assertGreater(colours("words_covered", 280, 420), 1)        # the drawing is still there


if __name__ == "__main__":
    unittest.main()
