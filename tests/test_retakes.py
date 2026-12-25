"""Wrong takes: what is found, what is only listed, and that nothing goes without a yes.

    python -m unittest tests.test_retakes -v

The recordings are invented. The last class makes its own short video, with a tone wherever a word is
"said" and real silence between, so where a cut lands can be measured.
"""
from __future__ import annotations

import io
import math
import os
import struct
import subprocess
import sys
import unittest
import wave
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf.video import common, cutlist, fine_cut, retakes, rough_cut, transcribe, validate_cuts, video_cli  # noqa: E402
from smf.video.common import VideoError                                   # noqa: E402
from tests.test_video import AVA, HAS_VIDEO, HOST, NEEDS_VIDEO, RECORDING, VideoCase, lay_out  # noqa: E402


def said(words, item):
    return " ".join(w["word"] for w in words[item["lo"]:item["hi"] + 1])


def find(*lines, **kwargs):
    """[(pause before, text)] in one voice -> (what would be cut, what is only listed), as text."""
    words = lay_out([(AVA, pause, text) for pause, text in lines])
    cuts, looks = retakes.find(words, **kwargs)
    return [said(words, c) for c in cuts], [said(words, c) for c in looks]


class TestCalledOut(unittest.TestCase):
    def test_the_wrong_sentence_goes_with_the_words_that_called_it_out(self):
        self.assertEqual(find((1, "Bread is patient."), (.5, "It needs ten minutes."), (.5, "No, wait, scratch that."),
                              (.5, "Give it an hour.")),
                         (["It needs ten minutes. No, wait, scratch that."], []))

    def test_start_over_goes_back_to_where_the_same_words_were_first_said(self):
        self.assertEqual(find((1, "Welcome."), (.5, "Most dense loaves are cold. They need sugar."),
                              (.5, "Let me start over."), (.5, "Most dense loaves are underproofed.")),
                         (["Most dense loaves are cold. They need sugar. Let me start over."], []))

    def test_a_phrase_with_no_findable_start_is_listed_and_never_cut(self):
        for lines in (
                [(1, "Bread is patient. It needs ten minutes."), (.5, "Start over."), (.5, "Today we make rolls.")],
                [(1, "Scratch that."), (.5, "Today we make rolls.")],
                [(1, "It needs ten minutes, scratch that, twenty minutes in all.")],
                [(1, "The dough rests"), (2, "for ten minutes."), (.5, "Erase that."), (.5, "Today we make rolls.")]):
            cuts, looks = find(*lines)
            self.assertEqual(cuts, [], lines)
            self.assertEqual(len(looks), 1, lines)

    def test_ordinary_speech_is_not_a_phrase_about_the_take(self):
        self.assertEqual(find((1, "Take two eggs. Cut that dough in half. Never start over a hot oven.")), ([], []))

    def test_someone_elses_words_are_never_taken_for_the_mistake(self):
        words = lay_out([(HOST, 1, "It needs ten minutes."), (AVA, .5, "Scratch that."), (AVA, .5, "Give it an hour.")])
        cuts, looks = retakes.find(words)
        self.assertEqual((cuts, len(looks)), ([], 1))
        self.assertEqual(retakes.find(words, may_use=lambda voice: voice == HOST), ([], []))


class TestRestarts(unittest.TestCase):
    def test_a_line_begun_again_keeps_the_later_one(self):
        self.assertEqual(find((1, "Welcome."), (.5, "The dough needs a warm"), (.8, "The dough needs a cold night.")),
                         (["The dough needs a warm"], []))
        self.assertEqual(find((1, "The dough needs."), (.5, "The dough needs a cold night."))[0], ["The dough needs."])

    def test_two_restarts_in_a_row_keep_the_last(self):
        words = lay_out([(AVA, 1, "Welcome."), (AVA, .5, "The dough needs a warm"), (AVA, .6, "The dough needs some"),
                         (AVA, .6, "The dough needs a cold night.")])
        cuts, looks = retakes.find(words)
        gone = {k for c in cuts for k in range(c["lo"], c["hi"] + 1)}
        self.assertEqual((len(cuts), looks), (2, []))
        self.assertEqual(" ".join(w["word"] for k, w in enumerate(words) if k not in gone),
                         "Welcome. The dough needs a cold night.")

    def test_a_restart_before_a_called_out_mistake_goes_too(self):
        cuts, _ = find((1, "The dough needs some"), (.6, "The dough needs ten minutes."), (.4, "Scratch that."),
                       (.5, "The dough needs a cold night."))
        self.assertEqual(sorted(cuts), ["The dough needs some", "The dough needs ten minutes. Scratch that."])

    def test_when_the_last_try_does_not_finish_nothing_is_cut(self):
        cuts, looks = find((1, "The dough needs a warm"), (.6, "The dough needs-"))
        self.assertEqual((cuts, len(looks)), ([], 1))

    def test_repeats_said_on_purpose_are_left_alone(self):
        for text in ("It is very, very, very, very good bread.", "Again and again and again and again it fails.",
                     "We bake the bread. We bake the cakes. We bake the pies.",
                     "It is not the flour, it is not the water, it is the time."):
            self.assertEqual(find((1, text)), ([], []), text)
        cuts, looks = find((1, "Watch the dough, not the clock."), (.8, "Watch the dough, not the clock."))
        self.assertEqual((cuts, len(looks)), ([], 1))

    def test_a_cut_with_no_quiet_to_land_on_is_listed(self):
        cuts, looks = find((1, "Welcome."), (.5, "The dough needs a warm"), (.8, "The dough needs a cold night."),
                           quiet_between=lambda a, b: False)
        self.assertEqual((cuts, looks), ([], ["The dough needs a warm"]))


class TestThePlan(unittest.TestCase):
    def test_a_short_word_after_a_cut_does_not_bring_the_wrong_take_back(self):
        words = lay_out([(AVA, 1, "Bread is patient."), (AVA, .3, "It needs sugar. Scratch that."), (AVA, .3, "No."),
                         (AVA, 3, "Give it time.")])
        cut = retakes.find(words)[0][0]
        taken = [{"n": 1, "from": words[cut["lo"]]["start"], "to": words[cut["hi"]]["end"]}]
        keeps, removals = fine_cut.plan_segment(0.8, words[-1]["end"] + .2, words, retakes=taken)
        kept = [w["word"] for w in common.words_in_clip(keeps, words)]
        self.assertEqual(" ".join(kept), "Bread is patient. No. Give it time.")
        self.assertEqual(removals[0][2], "retake 1")


class TestStillHeard(unittest.TestCase):
    def test_words_of_a_cut_take_are_noticed_even_when_the_kept_take_shares_them(self):
        kept = "The dough needs a cold night.".split()
        self.assertEqual(validate_cuts.still_heard("The dough needs a", kept, kept), [])
        self.assertEqual(validate_cuts.still_heard("The dough needs a", kept, "The dough needs a".split() + kept),
                         ["a", "dough", "needs", "the"])
        self.assertEqual(validate_cuts.still_heard("It needs sugar. Scratch that.", kept, kept + ["scratch"]), ["scratch"])
        self.assertIsNone(validate_cuts.still_heard("3", kept, kept))


LINES = [(AVA, 1.0, "Bread is patient and so are bakers."),
         (AVA, 0.8, "It needs only sugar."), (AVA, 0.6, "Scratch that."),
         (AVA, 0.8, "It needs a long rest."),
         (AVA, 0.8, "The oven must be"), (AVA, 0.8, "The oven must be very hot today.")]
RATE = 16000


@unittest.skipUnless(HAS_VIDEO, NEEDS_VIDEO)
class TestWithRealVideo(VideoCase):
    def setUp(self):
        super().setUp()
        self.words = lay_out(LINES, gap=0.12)
        self.length = round(self.words[-1]["end"] + 1.0, 1)
        folder = common.recording_dir(self.bakery, RECORDING)
        os.makedirs(folder)
        sound, video = os.path.join(folder, "tone.wav"), os.path.join(folder, "Ava's caf\u00e9 take.mp4")
        with wave.open(sound, "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(RATE)
            loud = [any(w["start"] <= i / 100 < w["end"] for w in self.words) for i in range(int(self.length * 100))]
            f.writeframes(b"".join(struct.pack("<h", int(12000 * math.sin(i * 0.13)) if loud[i * 100 // RATE] else 0)
                                   for i in range(int(self.length * 100) * RATE // 100)))
        ff, _fp = common.programs()
        subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        "smptebars=size=320x180:rate=25:duration=%s" % self.length, "-i", sound, "-c:v", "libx264",
                        "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", video], check=True)
        transcribe.write_transcript(self.bakery, RECORDING, words=self.words,
                                    source={"media": common.locate(self.bakery, video), "duration": self.length})
        cl = cutlist.CutList(title=RECORDING)
        cl.reference = {"recording": "A test tone", "brand": "maple-and-main", "cut_from": "Ava's caf\u00e9 take.mp4",
                        "timestamps_from": "Transcriptions/transcript.json", "offset": "0"}
        first = self.words[6]
        cl.bodies = [cutlist.Body(key="A", title="Patient bread", start=self.words[0]["start"], end=self.words[-1]["end"],
                                  starts_with="Bread is patient and so", ends_with="must be very hot today",
                                  on_screen_text="Bread needs your patience", lower_third="Ava Lindqvist, Head Baker",
                                  gate="SHIP", hooks=[cutlist.Hook(1, self.words[0]["start"], first["end"],
                                                                   "Bread is patient and so are bakers")])]
        common.write_text_atomic(common.output_dir(self.bakery, RECORDING, common.CUT_LIST_FILE), cutlist.write(cl))
        rough_cut.rough_cut(self.bakery, RECORDING, listen="transcript")

    def run_verb(self, *extra):
        out = io.StringIO()
        with redirect_stdout(out):
            code = video_cli.cli_fine_cut(["--brand", "maple-and-main", "--recording", RECORDING] + list(extra))
        return code, out.getvalue()

    def test_the_list_comes_first_and_only_a_yes_to_it_cuts(self):
        code, out = self.run_verb("--retakes", "--confirm")
        self.assertEqual(code, 1, out)                                    # never shown, so there is nothing to agree to
        code, out = self.run_verb("--retakes")
        self.assertEqual(code, 0, out)
        for text in ('1. A1 at 00:05', 'goes:         "It needs only sugar. Scratch that."',
                     'stays before: "is patient and so are bakers."', 'stays after:  "It needs a long rest. The"',
                     '2. A1', 'goes:         "The oven must be"', "Nothing was cut."):
            self.assertIn(text, out)
        self.assertFalse(os.path.exists(common.output_dir(self.bakery, RECORDING, "fine")))
        path = common.output_dir(self.bakery, RECORDING, fine_cut.RETAKES_SHOWN)
        text = Path(path).read_text(encoding="utf-8")
        Path(path).write_text(text.replace("only sugar", "less sugar"), encoding="utf-8")
        code, out = self.run_verb("--retakes", "--confirm")
        self.assertEqual(code, 1)
        self.assertIn("not the one that was last shown", out)
        self.assertEqual(self.run_verb("--confirm")[0], 1)

    def test_the_cut_is_the_right_length_misses_every_word_and_is_listened_to(self):
        plain = fine_cut.fine_cut(self.bakery, RECORDING)["clips"][0]
        shown = fine_cut.fine_cut(self.bakery, RECORDING, retakes=True)
        made = fine_cut.fine_cut(self.bakery, RECORDING, retakes=True, confirm=True)["clips"][0]
        saved = sum(c["saves"] for c in shown["retakes"]["cuts"])
        self.assertGreater(saved, 4.0)
        self.assertAlmostEqual(plain["actual_duration"] - made["actual_duration"], saved, delta=0.25)
        for edge in [t for piece in made["pieces"] for t in piece]:
            self.assertFalse([w for w in self.words if w["start"] + 0.001 < edge < w["end"] - 0.001], edge)
        kept = common.words_in_clip(made["pieces"], self.words)
        self.assertEqual(" ".join(w["word"] for w in kept),
                         "Bread is patient and so are bakers. It needs a long rest. The oven must be very hot today.")
        right = [(w["start"], w["end"], w["word"]) for w in kept]
        self.assertEqual(validate_cuts.validate(self.bakery, RECORDING, hear=lambda p: right)["failed"], [])
        wrong = validate_cuts.validate(self.bakery, RECORDING, hear=lambda p: right + [(5.0, 5.3, "Scratch")])
        self.assertIn("wrong take", wrong["clips"][0]["problems"][0])
        heard = []
        fine_cut.fine_cut(self.bakery, RECORDING, say=heard.append)       # an ordinary run says what it undoes
        self.assertTrue(any("puts them back" in line for line in heard))

    def test_one_cut_can_be_left_in(self):
        self.run_verb("--retakes")
        self.assertIn("no number 9", self.run_verb("--retakes", "--confirm", "--leave-in", "9")[1])
        code, out = self.run_verb("--retakes", "--confirm", "--leave-in", "1")
        self.assertEqual(code, 0, out)
        report = common.read_json(common.output_dir(self.bakery, RECORDING, "fine", "fine-cut-report.json"), "it")
        kept = " ".join(w["word"] for w in common.words_in_clip(report["clips"][0]["pieces"], self.words))
        self.assertIn("Scratch that.", kept)
        self.assertEqual(kept.count("The oven must be"), 1)
        self.assertEqual([r["n"] for r in report["clips"][0]["retakes"]], [2])


if __name__ == "__main__":
    unittest.main(verbosity=2)
