"""Every finished version of a clip comes out equally loud.

    python -m unittest tests.test_clip_loudness -v

Made through the real render, then measured with the video program: a quiet tone and a loud one
both land on the target with their peaks held, the sample rate and channel count stay as they were,
silence is not turned up, and a clip with no sound is reported plainly. The sounds are generated
here; no recording is used or kept.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import unittest
from unittest import mock

from smf import brands
from smf.video import common
from smf.video import variants as V
from tests import test_video as TV
from tests import test_variants as TVV

QUIET = "sine=frequency=220:sample_rate=44100,volume=-22dB"                 # about -43 LUFS
LOUD = "sine=frequency=220:sample_rate=44100,volume=16dB"                   # about -5 LUFS
# A voice is mostly quiet with short sharp peaks, which is what a limiter has to deal with.
PEAKY = "aevalsrc='(0.1+0.4*lt(mod(t,0.5),0.01))*sin(2*PI*220*t)':sample_rate=48000"
HISS = "anoisesrc=amplitude=0.001:sample_rate=48000"                        # about -65 LUFS
SILENCE = "anullsrc=sample_rate=48000:channel_layout=mono"
REC = TVV.REC


@unittest.skipUnless(TV.HAS_VIDEO, TV.NEEDS_VIDEO)
class TestEveryVersionIsLevelled(TVV.RealClipsCase):
    def source(self, sound, channels=1):
        """Put a clip with this sound where the fine cut of B1 is."""
        clip = self.bakery_clips[1]
        length = "%.3f" % sum(b - a for a, b in clip["pieces"])
        args = ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25"]
        args += ["-f", "lavfi", "-i", sound] if sound else []
        args += ["-t", length, "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
        args += ["-c:a", "aac", "-ac", str(channels)] if sound else []
        self.ffmpeg(*args, os.path.join(common.output_dir(self.bakery, REC, "fine"), clip["file"]))

    def render(self, n=1):
        self.plan(clip_ids=["B1"], n=n)
        return V.render_variants(self.bakery, REC, again=True)

    def measure(self, path):
        done = subprocess.run([self.ff, "-hide_banner", "-nostats", "-i", path, "-vn", "-af",
                               "loudnorm=print_format=json", "-f", "null", "-"], capture_output=True, text=True)
        found = json.loads(re.search(r"\{[^{}]*\}", done.stderr).group(0))
        return float(found["input_i"]), float(found["input_tp"])

    def sound_of(self, path):
        done = subprocess.run([self.fp, "-v", "error", "-select_streams", "a", "-show_entries",
                               "stream=sample_rate,channels", "-of", "csv=p=0", path], capture_output=True, text=True)
        return done.stdout.strip()

    def made(self, result):
        self.assertEqual(result["failed"], [])
        self.assertTrue(result["made"])
        return [self.bakery.path(*name.split("/")) for name in result["made"]]

    def assert_on_target(self, path):
        loud, peak = self.measure(path)
        self.assertAlmostEqual(loud, V.LOUDNESS["lufs"], delta=1.5)
        self.assertLessEqual(peak, V.LOUDNESS["true_peak"] + 0.2)

    def test_a_quiet_clip_and_a_loud_one_come_out_the_same_and_keep_their_rate_and_channels(self):
        for sound, channels in ((QUIET, 1), (LOUD, 2), (PEAKY, 1)):
            with self.subTest(sound=sound):
                self.source(sound, channels)
                for path in self.made(self.render(n=3)):
                    self.assert_on_target(path)
                    self.assertEqual(self.sound_of(path), "%d,%d" % (V.AUDIO_RATE, channels))
                    self.assertAlmostEqual(common.probe_duration(path), V.load_log(self.bakery, REC)[0]["duration"], delta=0.5)

    def test_the_voice_and_the_music_bed_are_levelled_together(self):
        bed = self.bakery.path("Brand", "music")
        os.makedirs(bed)
        self.ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=2", os.path.join(bed, "Ava's loop.wav"))
        self.bakery = brands.update("maple-and-main", {"video": {"music_folder": "Brand/music"}})
        self.source(QUIET)
        paths = self.made(self.render(n=V.MAX_VERSIONS))
        self.assertTrue(any(e["applied"]["music"] for e in V.load_log(self.bakery, REC)))
        for path in paths:
            self.assert_on_target(path)

    def test_the_limiter_is_set_lower_until_the_packed_peaks_hold(self):
        job = {"recipe": V.effective(V.RECIPES[0]), "head": 0, "tail": 0, "kept": 1, "length_out": 1}
        readings = {"input_i": [-20.0], "input_tp": [0.5, -1.8]}
        with mock.patch.object(V, "run"), mock.patch.object(V, "_report", lambda done, name: readings[name].pop(0)):
            gain, ceiling = V.level_sound("ffmpeg", "in.mp4", job, self.tmp.name)
        first = V.LOUDNESS["true_peak"] - V.PEAK_ROOM
        self.assertEqual((gain, ceiling), (6.0, first - 2.0 - V.PEAK_ROOM))       # 0.5 is 2 dB over
        readings = {"input_i": [-20.0], "input_tp": [0.5] * V.PEAK_TRIES}
        with mock.patch.object(V, "run"), mock.patch.object(V, "_report", lambda done, name: readings[name].pop(0)):
            with self.assertRaises(common.VideoError):
                V.level_sound("ffmpeg", "in.mp4", job, self.tmp.name)

    def test_the_limiter_does_not_move_the_sound_or_lose_its_end(self):
        track = os.path.join(self.tmp.name, "clicks.wav")
        self.ffmpeg("-f", "lavfi", "-i", "aevalsrc='0.5*between(n,4800,4810)+0.5*between(n,47900,47910)'"
                    ":sample_rate=48000:duration=1", track)
        done = subprocess.run([self.ff, "-v", "error", "-i", track, "-af", V._levelled(0.0, -2.0), "-f", "s16le",
                               "-"], capture_output=True)
        samples = memoryview(done.stdout).cast("h")
        loud = [i for i, v in enumerate(samples) if abs(v) > 8000]
        self.assertEqual(len(samples), 48000)
        self.assertAlmostEqual(loud[0], 4800, delta=48)
        self.assertAlmostEqual(loud[-1], 47910, delta=48)

    def test_a_comment_in_the_file_cannot_pose_as_the_measurement(self):
        self.source(QUIET)
        clip = os.path.join(common.output_dir(self.bakery, REC, "fine"), self.bakery_clips[1]["file"])
        tagged = os.path.join(self.tmp.name, "tagged.mp4")
        self.ffmpeg("-i", clip, "-c", "copy", "-metadata", 'comment={"input_i" : "0.00"}', tagged)
        os.replace(tagged, clip)
        self.assert_on_target(self.made(self.render())[0])

    def test_silence_and_faint_hiss_are_left_as_they_are(self):
        for sound in (SILENCE, HISS):
            with self.subTest(sound=sound):
                self.source(sound)
                path = self.made(self.render())[0]
                self.assertLess(self.measure(path)[0], V.SILENT_BELOW)
                self.assertIsNone(V.load_log(self.bakery, REC)[0]["applied"]["loudness_gain_db"])

    def test_a_clip_with_no_sound_is_reported_in_plain_words_and_nothing_is_made(self):
        self.source("")
        result = self.render()
        self.assertEqual((result["made"], [f["why"] for f in result["failed"]]), ([], ["the clip has no sound"]))


if __name__ == "__main__":
    unittest.main()
