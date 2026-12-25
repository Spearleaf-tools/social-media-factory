"""Sound effects on the cues of designed graphics.

    python -m unittest tests.test_motion_sound -v

Invented bakery recording only. The last class mixes a real effect over a tone and is skipped, with the
reason, without the video tools.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from smf.video import common, sounds                                      # noqa: E402
from smf.video import motion_clip as MC                                   # noqa: E402
from smf.video import variants as V                                       # noqa: E402
from smf.video import verify as VF                                        # noqa: E402
from tests import test_motion_render as TM                                # noqa: E402
from tests import test_variants as VT                                     # noqa: E402

TV, REC, COLD = VT.TV, VT.REC, TM.COLD
PLAIN = {"pitch": 1.0, "speed": 1.0, "eq": "none", "music": 0.12}
GRAPHIC = {"start": 4.0, "cues": {"cold": 1.0},
           "sounds": [{"cue": "cold", "name": "x", "file": "x.wav", "seconds": 0.7, "ends": False}]}


class TestAskingForASound(TM.ClipCase):
    def test_by_kind_or_name_never_music_and_only_on_a_cue(self):
        self.assertTrue(self.one(dict(COLD, sound={"cold": "paper"}))["ok"])
        self.assertTrue(self.one(dict(COLD, sound={"cold": "pop-soft-02"}))["ok"])
        self.refused(dict(COLD, sound={"cold": "calm"}), "no effect called")
        self.refused(dict(COLD, sound={"cold": "music"}), "no effect called")
        self.refused(dict(COLD, sound={"clock": "paper"}), "no cue of that name")
        self.refused(dict(COLD, sound="paper"), "\"sound\" has to be")

    def test_the_brands_own_effect_comes_first(self):
        path = self.bakery.path("Brand", "sounds", "effects", "crackle.wav")
        os.makedirs(os.path.dirname(path))
        Path(path).write_bytes(b"crust")
        common.write_json_atomic(self.bakery.path("Brand", "sounds", "sounds.json"), {"sounds": [
            {"name": "crackle", "file": common.locate(self.bakery, path), "kind": "paper", "mood": [], "seconds": 0.4,
             "source": "recorded in the shop", "licence": "ours"}]})
        self.assertEqual(os.path.normpath(sounds.effect(self.bakery, "paper")["path"]), os.path.normpath(path))
        self.assertEqual(sounds.effect(self.bakery, "paper-page-01")["name"], "paper-page-01")

    def test_the_plan_holds_it_and_a_changed_sound_ends_the_approval(self):
        clip = self.planned(dict(COLD, sound={"cold": "paper"}))
        self.assertEqual([e["cue"] for e in clip["motion"]["beats"][0]["sounds"]], ["cold"])
        self.assertIn("has the sound", " ".join(clip["motion"]["notes"]))
        self.approved(clip)
        self.assertEqual(self.standing(clip), "")
        self.design(dict(COLD, sound={"cold": "pop"}))
        self.assertIn("have changed", self.standing(clip))

    def test_two_close_together_are_refused(self):
        self.left_out("seconds after the one before it",
                      dict(COLD, cues={"cold": "kitchen", "late": "cold"}, sound={"cold": "paper", "late": "pop"}))


class TestTheMix(unittest.TestCase):
    def test_a_clip_without_effects_is_mixed_exactly_as_before(self):
        self.assertEqual(V.sound_graph(PLAIN, None), (["[0:a]aresample=48000[voice]"], "[voice]"))
        self.assertEqual(V.sound_graph(PLAIN, 1)[0][-1],
                         "[voice][bed]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[mix]")

    def test_effects_follow_the_versions_clock_and_a_riser_ends_on_its_cue(self):
        self.assertEqual(V.effects_of([GRAPHIC])[0]["at"], 5.0)
        riser = dict(GRAPHIC, sounds=[dict(GRAPHIC["sounds"][0], ends=True)])
        self.assertEqual(V.effects_of([riser])[0]["at"], 4.3)
        lines, _out = V.sound_graph(PLAIN, 3, V.effects_of([GRAPHIC]), 4)
        self.assertIn("[4:a]aresample=48000,adelay=5000:all=1,volume=0.080[e0]", lines)
        self.assertIn("[voice][bed][e0]amix=inputs=3", lines[-1])

    def test_a_file_made_without_its_sounds_fails_the_check(self):
        clip = {"motion": {"seal": "s", "beats": [{"n": 1, "sounds": [{"name": "x"}]}]}}
        problems, looked = VF.judge_graphics(None, "", clip, {"design": "s", "graphics": [{"n": 1}]}, None)
        self.assertEqual(looked, 0)
        self.assertIn("sounds", problems[0])


@unittest.skipUnless(TV.HAS_VIDEO, TV.NEEDS_VIDEO)
class TestHeard(VT.RealClipsCase):
    def loud_at(self, path, at):
        """Mean level in dB of a third of a second, above the tone the test clip is made of."""
        done = common.run([self.ff, "-hide_banner", "-nostats", "-ss", "%.2f" % at, "-t", "0.3", "-i", path, "-af",
                           "highpass=f=1500,highpass=f=1500,volumedetect", "-f", "null", "-"], "listen")
        return float(done.stderr.split("mean_volume:")[1].split("dB")[0])

    def test_the_effect_is_at_its_cue_and_the_loudness_is_on_target(self):
        clip = self.bakery_clips[1]
        source = os.path.join(common.output_dir(self.bakery, REC, "fine"), clip["file"])
        effect = sounds.effect(self.bakery, "pop")
        job = {"recipe": dict(PLAIN, music=0.0), "head": 0.0, "tail": 0.0, "kept": 6.0, "length_out": 6.0, "bed": "",
               "effects": [{"name": effect["name"], "file": effect["path"], "at": 3.0}]}
        gain, ceiling = V.level_sound(self.ff, source, job, self.tmp.name)
        out = os.path.join(self.tmp.name, "mixed.wav")
        V._loudness_of(self.ff, source, job, V._levelled(gain, ceiling), [out])
        self.assertGreater(self.loud_at(out, 3.0), self.loud_at(out, 2.0) + 6)
        self.assertGreater(self.loud_at(out, 3.0), self.loud_at(out, 4.5) + 6)
        self.assertAlmostEqual(sounds.loudness(out)[0], V.LOUDNESS["lufs"], delta=1.0)


if __name__ == "__main__":
    unittest.main()
