"""One see-through beat of a talking clip, filmed and checked, on an invented bakery moment.

    python -m unittest tests.test_motion_alpha -v

The filming tests need the page renderer and ffmpeg, and are skipped, with the reason, without them.
"""
from __future__ import annotations

import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf.studio.render import free, motion                           # noqa: E402
from smf.studio.render.engine import RenderError, Renderer           # noqa: E402
from smf.studio.render.kit import resolve                            # noqa: E402
from tests.test_animated_styles import needs_ffmpeg                  # noqa: E402
from tests.test_render import RenderCase, needs_browser, needs_pillow      # noqa: E402

STAGE = (100, 250, 980, 1200)
SIZE = motion.BEAT_SIZE
# "Cold dough is slow dough": the plate lands on the cue, a half-clear panel and a dot that keeps moving.
HTML = '<div class="plate">Cold, not late</div><div class="glass"></div><div class="dot"></div>'
CSS = (".plate,.glass,.dot{position:absolute;left:140px}"
       ".plate{top:300px;width:800px;height:220px;background:#10603a;color:#ffffff;"
       "font:800 90px/220px 'smf-display';text-align:center;"
       "animation:in .2s linear calc(var(--clock) - .2s) both}"
       ".glass{top:560px;width:800px;height:100px;background:rgba(0,0,0,.5)}"
       ".dot{top:700px;width:120px;height:120px;border-radius:60px;background:#ffffff;animation:go 2s linear both}"
       "@keyframes in{from{opacity:0}to{opacity:1}}@keyframes go{to{transform:translateX(680px)}}")


class TestABeatIsAskedForProperly(unittest.TestCase):
    def problems(self, page="<body></body>", layout="over", stage=STAGE, cues=None, seconds=2, board=False):
        return " | ".join(motion.beat_problems(page, layout, stage, cues or {}, seconds, board))

    def test_lengths_names_and_places(self):
        self.assertEqual(self.problems(cues={"clock": 1.2}), "")
        self.assertIn("from 1.5 to 8", self.problems(seconds=1))
        self.assertIn("from 1.5 to 8", self.problems(seconds=9))
        self.assertEqual(self.problems(seconds=45, board=True), "")
        self.assertIn("layout", self.problems(layout="corner"))
        self.assertIn("not inside the picture", self.problems(stage=(0, 0, 2000, 100)))
        self.assertIn("name of a cue", self.problems(cues={"stage-top": 1}))
        self.assertIn("outside the beat", self.problems(cues={"clock": 3}))
        self.assertIn("!important", self.problems("<style>a{animation-delay:1s !important}</style>"))
        self.assertEqual(self.problems(motion.beat_page("<body></body>", "over")), "")

    def test_a_video_program_without_see_through_is_said_plainly(self):
        said = subprocess.CompletedProcess([], 0, stdout="Codec 'qtrle' is not recognized", stderr="")
        with mock.patch("smf.media.ensure_ffmpeg", return_value=("ffmpeg", "ffprobe")), \
                mock.patch.object(motion.subprocess, "run", return_value=said):
            with self.assertRaises(RuntimeError) as why:
                motion.encoder(alpha=True)
            with self.assertRaises(RenderError), tempfile.TemporaryDirectory() as tmp:
                Renderer().beat("<body></body>", Path(tmp) / "b.mov", "over", STAGE, {}, 2)
        self.assertIn("cannot save see-through", str(why.exception))


@needs_browser
@needs_pillow
@needs_ffmpeg
class TestFilmingABeat(RenderCase):
    def film(self, html=HTML, css=CSS, layout="over", cues=None, seconds=2, stage=STAGE, name="beat.mov"):
        kit = resolve(self.bakery)
        self.path = Path(self.tmp.name) / "100% crème beats" / name
        with Renderer() as r:
            return r.beat(free.page(kit, SIZE, html, css), self.path, layout, stage,
                          {"clock": 0.8} if cues is None else cues, seconds,
                          allow=free.lock_for(kit, SIZE)["allow"])

    def refused(self, words, **kw):
        folder = Path(self.tmp.name) / "100% crème beats"
        before = sorted(folder.glob("*"))
        with self.assertRaises(RenderError) as why:
            self.film(**kw)
        self.assertIn(words, str(why.exception))
        self.assertEqual(sorted(folder.glob("*")), before, "a refused beat leaves no file")

    def pixels(self):
        """Every frame's RGBA at a point on the plate, one in the half-clear panel and one of nothing."""
        ffmpeg = motion.encoder()[0]
        out = []
        for x, y in ((160, 320), (540, 610), (540, 1500)):
            raw = subprocess.run([ffmpeg, "-v", "error", "-i", str(self.path), "-vf", "format=rgba,crop=2:2:%d:%d:exact=1"
                                  % (x, y), "-f", "rawvideo", "-pix_fmt", "rgba", "-"], check=True,
                                 capture_output=True).stdout
            out.append([tuple(raw[n:n + 4]) for n in range(0, len(raw), 16)])
        return out

    def test_the_transparency_survives_and_the_cue_is_on_time(self):
        info = self.film()
        plate, glass, nothing = self.pixels()
        self.assertEqual(len(plate), 60)
        self.assertEqual({p[3] for p in nothing}, {0})
        self.assertTrue(all(126 <= p[3] <= 129 for p in glass), glass[0])
        on = next(n for n, p in enumerate(plate) if p[3] == 255)
        self.assertLessEqual(abs(on - 0.8 * motion.FPS), 1, on)
        self.assertEqual(plate[0][3], 0)
        self.assertEqual(plate[-1], (0x10, 0x60, 0x3a, 255))
        self.assertEqual(info["texts"], ["Cold, not late"])
        self.assertEqual(motion.file_problems(self.path, SIZE, 60, alpha=True), [])
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ["beat.mov"])

    def test_a_word_outside_the_stage_is_refused(self):
        self.refused("leave the room", stage=(100, 600, 980, 1200))

    def test_a_word_that_only_passes_outside_the_stage_is_refused(self):
        self.refused("leave the room", css=CSS.replace("from{opacity:0}", "from{opacity:.5;transform:translateY(-200px)}"))

    def test_words_over_the_footage_need_a_solid_panel(self):
        for background in ("transparent", "rgba(16,96,58,.9)"):
            self.refused("footage", css=CSS.replace("background:#10603a", "background:" + background))

    def test_words_already_resting_need_their_panel_too(self):
        late = '<div class="plate">Cold dough</div><div class="back"></div><p>not late</p>'
        css = (CSS + ".back{position:absolute;left:140px;top:300px;width:800px;height:220px;background:#10603a;z-index:-1;"
               "animation:in .1s linear 1s both}.plate{background:none;animation:none}"
               "p{position:absolute;left:140px;top:900px;width:800px;background:#000000;color:#ffffff;font:60px 'smf-body';"
               "animation:in .2s linear 1.4s both}.canvas{isolation:isolate}")
        self.refused("shows through", html=late, css=css, seconds=3)

    def test_a_full_screen_beat_keeps_the_contrast_check_and_fills_the_frame(self):
        solid = CSS.replace(".glass{", ".glass{display:none;")
        self.film(css=solid, layout="screen")
        self.assertEqual({p[3] for p in self.pixels()[2]}, {255})
        self.refused("hard to read", css=solid.replace("color:#ffffff", "color:#20704a"), layout="split", name="b.mov")

    def test_a_full_screen_beat_with_holes_is_refused(self):
        self.refused("fill the whole frame", css=CSS + "html,body,.canvas{background:transparent}", layout="screen")

    def test_the_old_rules_hold_at_beat_lengths(self):
        self.refused("hold still", css=CSS.replace("calc(var(--clock) - .2s)", "1s"), seconds=1.6)
        self.refused("almost nothing moves", css=CSS.replace("@keyframes in{from{opacity:0}", "@keyframes in{from{opacity:1}")
                     .replace("to{transform:translateX(680px)}", "to{transform:none}"), name="b.mov")
        # black flashing over nothing: only visible against something light
        blink = CSS + (".flash{position:absolute;left:0;top:1300px;width:1080px;height:500px;background:#000000;"
                       "animation:blink .2s steps(1) 10}@keyframes blink{50%{opacity:0}}")
        self.refused("flashes", html=HTML + '<div class="flash"></div>', css=blink, name="c.mov")


if __name__ == "__main__":
    unittest.main()
