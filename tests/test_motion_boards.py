"""Ranking and tier boards: rows that arrive on their words, on an invented bakery recording.

    python -m unittest tests.test_motion_boards -v

The filming tests need the page renderer and ffmpeg, and are skipped, with the reason, without them.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from smf.brands import contrast                                           # noqa: E402
from smf.studio.render import boards, free, motion                       # noqa: E402
from smf.studio.render.engine import RenderError, Renderer                # noqa: E402
from smf.studio.render.kit import resolve                                 # noqa: E402
from smf.studio.render.spec import validate_spec                          # noqa: E402
from smf.video import motion_plan as M                                    # noqa: E402
from tests.test_animated_styles import needs_ffmpeg                       # noqa: E402
from tests.test_motion_plan import CLOCK, REC, MotionCase                 # noqa: E402
from tests.test_render import RenderCase, needs_browser, needs_pillow     # noqa: E402

TIER = {"from": "Most dense loaves", "to": "never gets there", "layout": "screen", "board": "tier",
        "rows": [{"item": "Dense loaves", "tier": "C", "cue": "loaves"},
                 {"item": "recipe time", "tier": "A", "cue": "recipe"},
                 {"item": "the kitchen", "tier": "A", "cue": "kitchen"}]}
RANK = dict(TIER, board="rank", rows=[{"item": r["item"], "cue": r["cue"]} for r in TIER["rows"]])


def changed(beat, n, **row):
    return dict(beat, rows=[dict(r, **row) if i == n else r for i, r in enumerate(beat["rows"])])


class TestTheBoardInTheBeatFile(MotionCase):
    def test_rows_land_on_their_words_and_every_placement_is_listed(self):
        r = self.one(TIER, CLOCK)
        self.assertTrue(r["ok"], r["problems"])
        board = r["beats"][0]
        self.assertEqual(board["board"], "tier")
        self.assertAlmostEqual(board["cues"]["row-1"], 2 * 0.38, delta=0.02)       # "loaves" is the third word
        self.assertAlmostEqual(board["cues"]["row-2"], 9 * 0.38, delta=0.02)       # "recipe" is the tenth
        self.assertEqual(r["placements"][:2], ['Beat 1: "Dense loaves" is in tier C', 'Beat 1: "recipe time" is in tier A'])
        self.assertIn('"the kitchen" is number 3', self.one(RANK)["placements"][2])

    def test_a_board_may_run_past_eight_seconds_and_its_rows_move_with_a_version(self):
        r = self.one(dict(TIER, to="not the clock"))
        self.assertTrue(r["ok"], r["problems"])
        self.assertGreater(r["beats"][0]["end"], M.LONGEST)
        moved = M.on_version(r["beats"], {"trim": "none", "trim_seconds": 0, "speed": 1.05}, 20.0)[0]
        self.assertEqual(moved["board"], "tier")
        self.assertAlmostEqual(moved["cues"]["row-3"], r["beats"][0]["cues"]["row-3"] / 1.05, delta=0.005)

    def test_an_item_that_is_not_said_is_refused(self):
        self.refused(changed(TIER, 1, item="rye bread"), "rye bread", "not said")
        self.refused(changed(TIER, 1, item="time recipe"), "not said")
        self.refused(changed(TIER, 1, cue="banana"), "banana")

    def test_a_row_too_late_to_read_is_refused(self):
        self.refused(dict(TIER, to="the kitchen"), "gone before its rows can be read")

    def test_shape_and_typos_are_refused(self):
        self.refused(dict(TIER, board="chart"), "rank, tier")
        self.refused(dict(TIER, layout="over"), "screen, split")
        self.refused(dict(TIER, layout=["screen"]), "screen, split")
        self.refused(dict(TIER, html="<p>x</p>"), "leave out")
        self.refused(dict(TIER, rows="loaves"), "needs \"rows\"")
        self.refused(dict(TIER, rows=TIER["rows"][:1]), "1 rows")
        self.refused(dict(TIER, layout="split", rows=TIER["rows"] * 3), "9 rows", "twice")
        self.refused(changed(TIER, 0, tier="Z"), "needs a \"tier\"")
        self.refused(changed(RANK, 0, tier="A"), "\"tier\"")
        self.refused(changed(TIER, 0, item="loaves " * 9), "too long for a board")
        self.refused(changed(TIER, 0, item="?"), "no \"item\"")
        self.refused(changed(TIER, 0, cue=""), "no \"cue\"")
        self.refused(dict(CLOCK, rows=TIER["rows"]), "belong to a \"board\"")
        self.refused(dict(TIER, screen_words="40 loaves"), "number 40")

    def test_a_board_a_recut_took_apart_is_reported_and_left_out(self):
        self.assertTrue(self.one(TIER, CLOCK)["ok"])
        self.recut(self.bakery_clips[0]["pieces"][1:])
        r = self.one()
        self.assertTrue(r["ok"], r["problems"])
        self.assertEqual(([b["n"] for b in r["beats"]], r["placements"]), ([2], []))
        self.assertIn("Beat 1", r["dropped"][0])

    def test_the_contract_says_how_to_ask_for_one(self):
        page = Path(M.write_contract(self.bakery, REC, "A1")).read_text("utf-8")
        self.assertIn("\"board\": \"tier\"", page)
        self.assertIn("up to 60 seconds", page)


class TestTheHeading(unittest.TestCase):
    def test_a_number_as_the_heading_is_refused(self):
        self.assertIn("heading", " ".join(boards.problems(dict(RANK, screen_words=999))))
        self.assertEqual(boards.problems(dict(RANK, screen_words="Bread tools")), [])


class TestReadingABoard(unittest.TestCase):
    def test_rows_are_read_as_they_come_and_one_at_a_time(self):
        self.assertEqual(motion.read_by([(0.0, 9)]), motion.hold_needed(["one two three"] * 3, motion.BEAT_HOLD_LEAST))
        spread = [(3.0 * n, 3) for n in range(10)]
        self.assertEqual(motion.read_by(spread), 28.0)               # the last row's own second, not ten seconds more
        self.assertEqual(motion.read_by([(5.0, 3)] * 10), 15.0)      # all at once: every word still has to be read
        self.assertAlmostEqual(motion.read_by([(0.0, 30), (1.0, 3)]), 11.0)     # a queue is waited for


class TestThePage(RenderCase):
    def test_it_is_a_page_any_free_design_could_be_and_names_are_only_text(self):
        for beat in (TIER, RANK, changed(TIER, 0, item="Rye & <b>oat</b>")):
            html, css = M.page_parts(resolve(self.bakery), beat)
            spec = {"format": "free", "identity": "person", "slides": [{"html": html, "css": css}]}
            self.assertEqual(validate_spec(self.bakery, spec), [])
            self.assertNotIn("<b>", html)
        self.assertEqual(M.page_parts(None, {"html": "<p>x</p>"}), ("<p>x</p>", ""))

    def test_letters_stay_readable_in_any_brands_colours(self):
        for ground, ink, accent in (("#ffffff", "#111111", "#ffe600"), ("#0b1533", "#f5e6c0", "#c9a227"),
                                    ("#f7f0e4", "#3a2a1c", "#888888")):
            kit = resolve(self.bakery)
            kit.colours.update(ground=ground, ink=ink, accent=accent)
            css = boards.build(kit, TIER)[1]
            for back, front in re.findall(r"\{background:(#\w+);color:(#\w+)\}", css):
                self.assertGreaterEqual(contrast(back, front), 4.5)


@needs_browser
@needs_pillow
@needs_ffmpeg
class TestFilmingABoard(RenderCase):
    def film(self, beat, cues, seconds, stage=(100, 250, 980, 1200)):
        kit = resolve(self.bakery)
        self.path = Path(self.tmp.name) / "caf\u00e9 boards" / "board.mov"
        html, css = M.page_parts(kit, beat)
        with Renderer() as r:
            return r.beat(free.page(kit, motion.BEAT_SIZE, html, css), self.path, beat["layout"], stage, cues, seconds,
                          allow=free.lock_for(kit, motion.BEAT_SIZE)["allow"], board=True)

    def many(self, count, item):
        rows = [{"item": (item + " %d" % n)[-boards.ITEM_LENGTH:], "cue": "x"} for n in range(count)]
        beat = dict(RANK, rows=rows, layout="split", screen_words="Which bread tools earn a place on the shelf")
        self.assertEqual(boards.problems(beat), [])
        return beat, {"row-%d" % n: 3.0 * n for n in range(1, count + 1)}

    def test_both_kinds_are_filmed_with_rows_spread_over_time(self):
        cues = {"row-1": 0.8, "row-2": 2.0, "row-3": 3.2}
        for beat in (dict(TIER, screen_words="Dense loaves"), RANK):
            info = self.film(beat, cues, 4.6)
            self.assertIn("recipe time", info["texts"])
            self.assertEqual(motion.file_problems(self.path, motion.BEAT_SIZE, 138, alpha=True), [])

    def test_a_full_board_of_long_names_fits_the_upper_part(self):
        beat, cues = self.many(boards.MOST_ROWS["split"], "slow cold proofed seeded country loaves")
        info = self.film(beat, cues, 28, stage=(100, 250, 980, 760))
        self.assertTrue(info["shrunk"])
        self.assertTrue(all(248.5 <= top and bottom <= 761.5 for _l, top, _r, bottom in info["words_at"]), info["words_at"])

    def test_a_name_that_cannot_fit_is_refused_in_plain_words(self):
        beat = changed(RANK, 1, item="W" * boards.ITEM_LENGTH)
        with self.assertRaises(RenderError) as why:
            self.film(beat, {"row-1": 1, "row-2": 2, "row-3": 3}, 5)
        self.assertIn("row 2: this line is too long to fit", str(why.exception))
        self.assertFalse(self.path.exists())

    def test_the_last_row_needs_its_second(self):
        with self.assertRaises(RenderError) as why:
            self.film(RANK, {"row-1": 0.8, "row-2": 2.0, "row-3": 4.2}, 4.6)
        self.assertIn("before its rows can be read", str(why.exception))


if __name__ == "__main__":
    unittest.main()
