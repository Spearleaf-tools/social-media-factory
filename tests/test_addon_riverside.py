"""The Riverside add-on: tracks are paired and copied without touching the originals, the edit plan is proved
before anything is made, and a finished video really shows what its plan says, with sound and picture the same length.

Nothing here contacts Riverside or anybody else. The recording is a few seconds made here: a red "face" with bursts of
sound where the words are, and a blue shared screen. Tests that need the video programs are skipped without them."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

try:
    import numpy as np
except ImportError:
    np = None

from smf import brands, services
from smf.addons.riverside import cli, edit, takes, voices
from smf.video import common, fine_cut, rough_cut, transcribe, validate_cuts, variants
from smf.video.common import VideoError
from tests.test_brands import BrandCase
from tests.test_multicam import HAS_VIDEO, NEEDS_VIDEO

NAME = "2026-09-12 Ava's café loaves"
ID_A, ID_B = "0a1b2c3d-1111-4222-8333", "9f8e7d6c-4444-4555-8666"
FACE_NAME, SCREEN_NAME = "ava-%s-2-CFR.mp4" % ID_A, "screenshare-%s-2-CFR.mp4" % ID_B
SENTENCES = [(0.6, "Most dense loaves are simply underproofed."), (4.2, "I baked nine of them last. No wait, scratch that."),
             (9.0, "Look at the crumb on this picture."), (13.2, "Leave the dough another hour and look again."),
             (18.2, "Watch the dough and not the clock.")]
LENGTH = 23.0


def words():
    out = []
    for start, text in SENTENCES:
        for i, w in enumerate(text.split()):
            t = start + i * 0.35
            out.append({"word": w, "start": round(t, 3), "end": round(t + 0.30, 3), "speaker": "speaker_0"})
    return out


def at_the_middle(_path, _shape, _duration):
    return {"found": True, "x": 0.5, "y": 0.45, "h": 0.4, "note": ""}


def a_track(name, seconds=60.0, role="face", number=None, aligned=True, downloaded=1000.0):
    return {"path": name, "name": name, "role": role, "seconds": seconds, "aligned": aligned, "number": number,
            "downloaded": downloaded, "fingerprint": (name * 7)[:12]}


class TestPairing(unittest.TestCase):
    def test_same_length_and_same_visit_belong_together(self):
        got = takes.pair([a_track("screen", role="screen", downloaded=1060.0), a_track("ava", seconds=60.4)])
        self.assertEqual([[t["name"] for t in k["tracks"]] for k in got], [["ava", "screen"]])
        self.assertEqual(got[0]["unsure"], [])

    def test_different_take_numbers_never_pair_even_at_the_same_length(self):
        got = takes.pair([a_track("ava", number=1), a_track("screen", role="screen", number=2)])
        self.assertEqual(len(got), 2)

    def test_a_shorter_shared_screen_is_a_question_and_only_for_aligned_tracks(self):
        got = takes.pair([a_track("ava"), a_track("screen", 41.0, "screen")])
        self.assertEqual(len(got), 1)
        self.assertIn("shorter", got[0]["unsure"][0])
        self.assertEqual(len(takes.pair([a_track("ava"), a_track("screen", 41.0, "screen", aligned=False)])), 2)

    def test_two_possible_partners_are_said_not_guessed_silently(self):
        got = takes.pair([a_track("one"), a_track("two", 61.8, downloaded=1200.0),
                          a_track("screen", 60.9, "screen", downloaded=1190.0)])
        self.assertEqual([len(k["tracks"]) for k in got], [2, 1])
        self.assertIn("more than one", got[0]["unsure"][0])

    def test_names_seen_in_downloads(self):
        self.assertTrue(takes.LOOKS_LIKE.search(FACE_NAME) and takes.ALIGNED.search(FACE_NAME))
        self.assertEqual(takes.TAKE_NUMBER.search(FACE_NAME).group(1), "2")
        self.assertTrue(takes.SCREEN.search(SCREEN_NAME))
        for other in ("holiday.mp4", "screening the movie.mp4", "scfrm.mp4"):
            self.assertIsNone(takes.LOOKS_LIKE.search(other), other)


class TestLayouts(unittest.TestCase):
    segments = [{"start": 0.0, "end": 4.0, "text": "One two."}, {"start": 5.0, "end": 9.0, "text": "Three four."}]

    def test_a_change_moves_to_the_sentence_and_the_middle_of_one_is_refused(self):
        got, problems = edit.on_sentences([(0, "face"), (5.6, "screen")], self.segments, "x")
        self.assertEqual((got, problems), ([(0.0, "face"), (4.9, "screen")], []))
        self.assertIn("middle of a sentence", edit.on_sentences([(0, "face"), (7.4, "screen")], self.segments, "x")[1][0])

    def test_shots_are_whole_frames_that_add_up(self):
        fps = 30000 / 1001.0
        shots = edit.shots_of([(0.31, 4.44), (4.75, 9.03)], [(0.0, "face"), (4.9, "screen")], fps)
        # The air before the second sentence (4.75 to 4.9) goes with it, not with the layout before.
        self.assertEqual([s["show"] for s in shots], ["face", "screen"])
        self.assertEqual(shots[1]["at"], shots[0]["frames"])
        self.assertEqual(sum(s["frames"] for s in shots), round(4.44 * fps) - round(0.31 * fps)
                         + round(9.03 * fps) - round(4.75 * fps))

    def test_everything_stays_inside_the_picture_on_even_pixels(self):
        for shape, shows in edit.SHOWS.items():
            W, H = edit.SIZE[shape]
            for show in shows:
                for aspect in (16 / 9.0, 1.4, 0.6, 3.0):
                    for x, y, w, h in edit.places(show, shape, aspect).values():
                        self.assertTrue(x >= 0 and y >= 0 and x + w <= W and y + h <= H and w % 2 == h % 2 == 0,
                                        (shape, show, aspect, (x, y, w, h)))

    def test_a_face_outside_its_slice_is_noticed(self):
        shape = {"width": 1920, "height": 1080}
        window = edit.face_window(shape, (0, 0, 1080, 1920), {"x": 0.5, "y": 0.45, "h": 0.4})
        self.assertTrue(edit.face_fits(shape, window, {"x": 0.52, "y": 0.45, "h": 0.4}))
        self.assertFalse(edit.face_fits(shape, window, {"x": 0.75, "y": 0.45, "h": 0.4}))


class TestAWholeThought(unittest.TestCase):
    def setUp(self):
        self.t = common.Transcript({"words": words()})
        self.clip = {"segments": [{"role": "body", "duration": 9}]}

    def test_whole_sentences_pass_and_half_ones_do_not(self):
        self.assertEqual(edit.whole_thought(self.clip, [(8.9, 20.8)], self.t), [])
        wrong = " ".join(edit.whole_thought(self.clip, [(9.35, 20.0)], self.t))
        self.assertIn("begins in the middle", wrong)
        self.assertIn("stops in the middle", wrong)

    def test_a_person_can_agree_to_the_start_but_never_to_the_end(self):
        wrong = " ".join(edit.whole_thought(self.clip, [(9.35, 20.0)], self.t, "Ava: yes, open on that"))
        self.assertNotIn("begins", wrong)
        self.assertIn("stops in the middle", wrong)

    def test_a_lone_line_is_too_short(self):
        self.assertIn("too short", edit.whole_thought(self.clip, [(8.9, 11.6)], self.t)[0])


class TestWhoseMicrophone(unittest.TestCase):
    def test_the_live_microphone_beats_the_label_and_a_close_call_does_not(self):
        said = [{"word": "w%d" % i, "start": float(i), "end": i + 0.5, "speaker": s} for i, s in enumerate("aaaaabbb")]
        ava = [-20, -20, -20, -70, -70, -70, -70, -25]
        jonah = [-70, -70, -70, -20, -20, -20, -20, -22]
        names, moved = voices.settle(said, {"Ava": ava, "Jonah": jonah})
        self.assertEqual(names, ["Ava"] * 3 + ["Jonah"] * 5)        # the last word: too close, so its own voice stands
        self.assertEqual([(m["start"], m["was"], m["now"], m["words"]) for m in moved], [(3.0, "Ava", "Jonah", ["w3", "w4"])])

    def test_a_word_spoken_over_stays_in_the_sentence_it_is_in(self):
        said = [{"word": "w%d" % i, "start": float(i), "end": i + 0.5, "speaker": s} for i, s in enumerate("aabbb")]
        names, _moved = voices.settle(said, {"Ava": [-20, -20, -70, -23, -70], "Jonah": [-70, -70, -20, -22, -20]})
        self.assertEqual(names, ["Ava", "Ava", "Jonah", "Jonah", "Jonah"])
        said[3]["speaker"] = "a"                                             # even under somebody else's voice
        self.assertEqual(voices.settle(said, {"Ava": [-20, -20, -70, -23, -70], "Jonah": [-70, -70, -20, -22, -20]})[0], names)

    def test_silence_everywhere_keeps_the_voice_it_had(self):
        said = [{"word": "a", "start": 0.0, "end": 0.5, "speaker": "x"}, {"word": "b", "start": 1.0, "end": 1.5, "speaker": "x"}]
        self.assertEqual(voices.settle(said, {"Ava": [-20, -90], "Jonah": [-80, -60]})[0], ["Ava", "Ava"])


class TestWhereATakeStands(BrandCase):
    def test_a_transcript_with_sentence_times_only_is_sent_back_before_a_plan_is_written(self):
        brand = brands.create("maple-and-main", "Maple & Main Bakery")
        for faces in (1, 2):
            common.write_json_atomic(os.path.join(common.recording_dir(brand, NAME), takes.RECORD),
                                     {"brand": brand.id, "tracks": [{"role": "face", "file": "Face.mp4"}] * faces})
            transcribe.write_transcript(brand, NAME, segments=[{"start": 0, "end": 4, "text": "Look at the crumb."}])
            state, following = edit.standing(brand, NAME)
            self.assertIn("sentence times only", state)
            self.assertIn("shows the cost first", following)

    def test_the_price_of_a_transcript_comes_from_the_one_list_and_an_old_one_is_not_quoted(self):
        brand = brands.create("maple-and-main", "Maple & Main Bakery")
        common.write_json_atomic(os.path.join(common.recording_dir(brand, NAME), takes.RECORD),
                                 {"brand": brand.id, "tracks": [{"role": "face", "file": "Face.mp4"}]})
        Path(common.recording_dir(brand, NAME), "Face.mp4").write_bytes(b"x")
        listed = dict(services.by_id("elevenlabs"), cost="About 31 cents per hour of audio. More words.")
        for with_sentence_times in (False, True):                   # no transcript at all, then one without word times
            if with_sentence_times:
                transcribe.write_transcript(brand, NAME, segments=[{"start": 0, "end": 4, "text": "Look at the crumb."}])
            for stale in (False, True):
                with mock.patch.object(services, "by_id", return_value=listed), \
                        mock.patch.object(services, "is_stale", return_value=stale):
                    with self.assertRaises(VideoError) as cm:
                        edit.Ready(brand, NAME)
                    said = [str(cm.exception)] + ([edit.standing(brand, NAME)[1]] if with_sentence_times else [])
                for words in said:
                    self.assertEqual("About 31 cents per hour of audio" in words, not stale, words)
                    self.assertEqual(listed["source"] in words, stale, words)
                    self.assertNotIn("22 cents", words)


@unittest.skipUnless(HAS_VIDEO, NEEDS_VIDEO)
class TestWithRealVideo(BrandCase):
    @classmethod
    def setUpClass(cls):
        cls.made = tempfile.TemporaryDirectory(prefix="riverside ' é ")
        cls.ff, _fp = common.programs()
        loud = np.zeros(int(LENGTH * 16000))
        for w in words():
            loud[int(w["start"] * 16000):int(w["end"] * 16000)] = 0.12
        sound = (np.random.default_rng(3).standard_normal(len(loud)) * loud).clip(-1, 1)
        wav = os.path.join(cls.made.name, "talk.wav")
        with wave.open(wav, "wb") as f:
            f.setparams((1, 2, 16000, 0, "NONE", "none"))
            f.writeframes((sound * 32767).astype("<i2").tobytes())
        for name, colour, extra in ((FACE_NAME, "red", ["-i", wav, "-c:a", "aac"]), (SCREEN_NAME, "blue", [])):
            subprocess.run([cls.ff, "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=%s:s=320x180:r=30:d=%s" % (colour, LENGTH)]
                           + extra + ["-pix_fmt", "yuv420p", "-t", str(LENGTH), os.path.join(cls.made.name, name)], check=True)
        os.remove(wav)

    @classmethod
    def tearDownClass(cls):
        cls.made.cleanup()

    def setUp(self):
        super().setUp()
        self.brand = brands.create("maple-and-main", "Maple & Main Bakery")
        self.face, self.screen = (os.path.join(self.made.name, n) for n in (FACE_NAME, SCREEN_NAME))

    def say(self, *args):
        with mock.patch("builtins.print") as said:
            code = cli.cli_riverside(list(args))
        return code, "\n".join(" ".join(str(x) for x in c[0]) for c in said.call_args_list)

    def filed(self):
        takes.file_take(self.brand, NAME, [self.face], self.screen)
        transcribe.write_transcript(self.brand, NAME, words=words(), source={"media": "Face.mp4", "duration": LENGTH})

    def plan(self, **parts):
        common.write_json_atomic(edit.folder(self.brand, NAME, edit.PLAN_FILE),
                                 dict({"brand": self.brand.id, "recording": NAME}, **parts))

    WIDE = {"title": "Dense loaves", "keep": [[0, 4.0], ["00:08.8", 22.0]],
            "layouts": [{"from": 0, "show": "face"}, {"from": 9, "show": "side"}, {"from": 18.2, "show": "corner"}]}

    def test_find_file_and_never_twice(self):
        before = {n: takes.fingerprint(os.path.join(self.made.name, n)) for n in (FACE_NAME, SCREEN_NAME)}
        code, text = self.say("find", "--brand", self.brand.id, "--from", self.made.name)
        self.assertEqual(code, 0, text)
        take = takes.look(self.made.name)["takes"]
        self.assertEqual(len(take), 1)
        self.assertIn("Take " + take[0]["id"], text)
        code, text = self.say("file", "--brand", self.brand.id, "--from", self.made.name, "--take", take[0]["id"], "--name", NAME)
        self.assertEqual(code, 0, text)
        self.assertEqual(sorted(os.listdir(common.recording_dir(self.brand, NAME))), ["Face.mp4", "Screen.mp4", takes.RECORD])
        self.assertEqual(os.listdir(self.brand.path("Inputs", "Recordings")), [NAME])         # no half-made folder left
        self.assertEqual({n: takes.fingerprint(os.path.join(self.made.name, n)) for n in before}, before)
        again = takes.look(self.made.name)
        self.assertEqual((again["takes"], len(again["filed"])), ([], 2))
        # Another brand is told it belongs to the first, and cannot take it.
        other = brands.create("second-shop", "Second Shop")
        with self.assertRaisesRegex(VideoError, "already filed"):
            takes.file_take(other, "Theirs", [self.face], self.screen)
        self.assertEqual(self.say("status", "--brand", self.brand.id)[1].count("not transcribed yet"), 1)

    def test_unfinished_downloads_are_left_alone(self):
        folder = os.path.join(self.tmp.name, "Down")
        os.makedirs(folder)
        data = Path(self.face).read_bytes()
        Path(folder, FACE_NAME).write_bytes(data)
        Path(folder, FACE_NAME + ".part").write_bytes(b"x")
        Path(folder, "Unconfirmed 12.crdownload").write_bytes(b"x")
        Path(folder, SCREEN_NAME).write_bytes(b"")
        Path(folder, "riverside broken.mp4").write_bytes(b"not a video")
        os.utime(os.path.join(folder, "riverside broken.mp4"), (1, 1))
        Path(folder, "holiday.mp4").write_bytes(b"theirs")
        found = takes.look(folder, wait=0)
        self.assertEqual((found["takes"], len(found["waiting"]), found["others"]), ([], 4, 1))
        self.assertEqual([n for n, _why in found["unreadable"]], ["riverside broken.mp4"])
        os.remove(os.path.join(folder, FACE_NAME + ".part"))
        grow = lambda _s: Path(folder, FACE_NAME).write_bytes(data + b"more")                      # noqa: E731
        os.utime(os.path.join(folder, FACE_NAME), (time.time() - 5,) * 2)
        with mock.patch.object(takes.time, "sleep", grow):
            self.assertIn(FACE_NAME, takes.look(folder)["waiting"])
        with self.assertRaisesRegex(VideoError, "nothing was looked at"):
            takes.look(os.path.join(folder, "gone"))

    def test_tracks_not_on_one_timeline_are_refused_until_somebody_measures(self):
        short = os.path.join(self.tmp.name, "screen raw.mp4")
        subprocess.run([self.ff, "-y", "-v", "error", "-i", self.screen, "-t", "10", "-c", "copy", short], check=True)
        with self.assertRaisesRegex(VideoError, "not on one timeline"):
            takes.file_take(self.brand, NAME, [self.face], short)
        self.assertEqual(takes.file_take(self.brand, NAME, [self.face], short, screen_late=9.0)["screen_late"], 9.0)
        transcribe.write_transcript(self.brand, NAME, words=words(), source={"duration": LENGTH})
        self.plan(wide=self.WIDE)
        _r, _p, videos = edit.prepare(self.brand, NAME, finder=at_the_middle)
        self.assertIn("the shared screen only runs from 00:09.0", " ".join(videos[0]["problems"]))

    def test_two_people_are_handed_to_the_two_camera_tools(self):
        second = os.path.join(self.tmp.name, "jonah.mp4")
        subprocess.run([self.ff, "-y", "-v", "error", "-i", self.face, "-t", str(LENGTH - 0.2), "-c", "copy", second], check=True)
        takes.file_take(self.brand, NAME, [self.face, second])
        self.assertTrue({"Camera A.mp4", "Camera B.mp4"} <= set(os.listdir(common.recording_dir(self.brand, NAME))))
        transcribe.write_transcript(self.brand, NAME, words=words(), source={"duration": LENGTH})
        self.plan(wide=self.WIDE)
        with self.assertRaisesRegex(VideoError, "multicam"):
            edit.prepare(self.brand, NAME)

    def test_each_persons_words_come_from_their_own_microphone(self):
        """Two tracks, each silent while the other talks. The transcript gives everything to one voice."""
        paths = []
        for who, on in (("ava", "lt(t,8.8)"), ("jonah", "gte(t,8.8)")):
            paths.append(os.path.join(self.tmp.name, "%s-%s-3-CFR.mp4" % (who, ID_A)))
            subprocess.run([self.ff, "-y", "-v", "error", "-i", self.face, "-c:v", "copy", "-af",
                            "volume='if(%s,1,0)':eval=frame" % on, "-c:a", "aac", paths[-1]], check=True)
        code, text = self.say("file", "--brand", self.brand.id, "--name", NAME, "--face", paths[0], "--face", paths[1])
        self.assertEqual(code, 0, text)
        self.assertIn("transcribe 'Everyone.m4a'", text)
        everyone = os.path.join(common.recording_dir(self.brand, NAME), voices.EVERYONE)
        self.assertEqual(transcribe.plan(self.brand, NAME, voices.EVERYONE)["media"], everyone)       # its name is enough
        loud = voices._levels(everyone, words())
        self.assertGreater(min(loud), -40)                                   # both people are in it
        people = ["--person", "A=Ava Lindqvist", "--person", "Camera B=Jonah Pell"]
        ask = ["voices", "--brand", self.brand.id, "--recording", NAME]
        transcribe.write_transcript(self.brand, NAME, words=words(), source={"media": "Camera A.mp4"})
        self.assertIn("has to come from 'Everyone.m4a'", self.say(*ask, *people)[1])
        transcribe.write_transcript(self.brand, NAME, words=words(), source={"media_name": voices.EVERYONE})
        self.assertIn("Say who is on every camera", self.say(*ask, *people[:2])[1])
        code, text = self.say(*ask, *people)
        self.assertEqual(code, 0, text)
        got = {w["speaker"] for w in common.Transcript.load(self.brand, NAME).words if w["start"] < 8.8}
        self.assertEqual(got, {"Ava Lindqvist"})
        self.assertEqual({w["speaker"] for w in common.Transcript.load(self.brand, NAME).words if w["start"] > 8.8}, {"Jonah Pell"})
        self.assertIn("have been put right", text)
        self.assertTrue(os.path.isfile(os.path.join(common.transcriptions_dir(self.brand, NAME), voices.AS_HEARD)))
        self.assertIn("0 of ", self.say(*ask, *people)[1])                    # settled: a second run moves nothing

    def test_no_word_times_says_what_transcribing_needs_and_never_offers_subtitles(self):
        takes.file_take(self.brand, NAME, [self.face], self.screen)
        with self.assertRaisesRegex(VideoError, "ElevenLabs key.*subtitle file is not enough"):
            edit.Ready(self.brand, NAME)

    def test_the_plan_is_proved_before_anything_is_made(self):
        self.filed()
        self.plan(wide=dict(self.WIDE, keep=[[0, 22.0]]))
        _r, _p, videos = edit.prepare(self.brand, NAME, finder=at_the_middle)
        self.assertEqual(videos[0]["problems"], [])
        self.assertTrue(any("scratch that" in c["words"] for c in videos[0]["still_in"]))      # listed, not cut behind their back
        self.plan(wide=dict(self.WIDE, layouts=[{"from": 0, "show": "face"}, {"from": 9, "show": "side"},
                                                {"from": 11.1, "show": "face"}, {"from": 13.2, "show": "both"}]))
        with self.assertRaisesRegex(VideoError, "not something the wide video can show"):
            edit.load_plan(self.brand, NAME)
        self.plan(wide=dict(self.WIDE, layouts=[{"from": 0, "show": "face"}, {"from": 11.1, "show": "side"}]))
        with self.assertRaises(edit.PlanProblems) as cm:
            edit.render(self.brand, NAME, finder=at_the_middle)
        self.assertIn("middle of a sentence", cm.exception.findings[0])
        self.assertFalse(os.path.isdir(edit.folder(self.brand, NAME, "parts")))
        moved = iter([0.2, 0.8] * 9)
        with mock.patch.object(edit, "faces_in", lambda *_a: [dict(at_the_middle(0, 0, 0), x=next(moved), near=1.0) for _ in "ab"]):
            self.plan(wide=self.WIDE)
            _r, _p, videos = edit.prepare(self.brand, NAME)
        self.assertIn("cut off", " ".join(videos[0]["problems"]))
        self.plan(wide=self.WIDE, layout="typo")
        with self.assertRaisesRegex(VideoError, "something it should not"):
            edit.load_plan(self.brand, NAME)

    def colours(self, video, at, points):
        size = common.probe_shape(video)
        frame = variants.grab_frame(video, at, size)
        name = lambda p: "face" if p[0] > 150 and p[2] < 100 else "screen" if p[2] > 150 and p[0] < 100 else "back"      # noqa: E731
        return [name(frame.getpixel((int(x * size["width"]), int(y * size["height"])))) for x, y in points]

    def test_the_wide_video_shows_what_the_plan_says_and_sound_and_picture_match(self):
        self.filed()
        self.plan(wide=self.WIDE)
        self.assertIn("riverside render", edit.standing(self.brand, NAME)[1])
        _ready, made = edit.render(self.brand, NAME, finder=at_the_middle)
        video, entry = made[0]
        path = self.brand.path(*entry["file"].split("/"))
        frames, picture, sound = edit.measure(path)
        self.assertEqual(frames, video["frames"])
        self.assertLess(abs(picture - sound), 0.05)
        self.assertIn("scratch that", video["cuts"][0]["words"])
        runs = edit.runs_of(video["shots"])
        self.assertEqual([show for show, _at, _frames in runs], ["face", "side", "corner"])
        middles = [(at + n / 2.0) / 30.0 for _show, at, n in runs]
        self.assertEqual(self.colours(path, middles[0], [(0.5, 0.5), (0.05, 0.05)]), ["face", "face"])
        self.assertEqual(self.colours(path, middles[1], [(0.3, 0.5), (0.83, 0.5), (0.01, 0.01)]), ["screen", "face", "back"])
        self.assertEqual(self.colours(path, middles[2], [(0.3, 0.5), (0.88, 0.8)]), ["screen", "face"])
        # The sound is where the words are: loud on the first word after the cut, silent just before it.
        loud = fine_cut.Envelope.measure(path)
        word = next(w for w in common.words_in_clip(video["pieces"], words()) if w["word"] == "Look")
        self.assertAlmostEqual(loud.speech_starts_before(word["start"] + 0.05), word["start"], delta=0.05)
        self.assertTrue(os.path.isfile(self.brand.path(*entry["sheet"].split("/"))))
        self.assertIn("waiting for somebody to watch", edit.standing(self.brand, NAME)[0])
        self.plan(wide=dict(self.WIDE, title="Another"))
        self.assertIn("changed since", edit.standing(self.brand, NAME)[0])

    def test_a_short_goes_through_the_usual_cuts_and_on_to_the_usual_steps(self):
        self.filed()
        common.write_text_atomic(common.output_dir(self.brand, NAME, common.CUT_LIST_FILE), "\n".join([
            "# Cut list", "", "> **Recording:** loaves", "> **Brand:** maple-and-main", "> **Cut from:** Face.mp4",
            "> **Timestamps from:** Transcriptions/transcript.json", "> **Offset:** 0", "", "## Body A: The crumb", "",
            "- **Gate:** SHIP", "- **Body:** [00:09.0 - 00:20.6]", '- **Starts with:** "Look at the crumb on this picture"',
            '- **Ends with:** "Watch the dough and not the clock"', "- **On-screen text:** Watch the dough",
            '- **Hook 1:** [00:09.0 - 00:11.4] "Look at the crumb on this picture"', ""]))
        rough_cut.rough_cut(self.brand, NAME, listen="transcript")
        fine_cut.fine_cut(self.brand, NAME)
        plain, _folder, _kind = variants.load_report(self.brand, NAME)
        self.plan(shorts=[{"clip": "a1", "layouts": [{"from": 9, "show": "both"}, {"from": 13.2, "show": "face"}]}])
        for _twice in range(2):                       # a second render starts from the plain cuts again, not from its own
            edit.render(self.brand, NAME, finder=at_the_middle)
            report, folder, kind = variants.load_report(self.brand, NAME)
            self.assertEqual((kind, report["made_with"], report["shape"]["height"]), ("fine", edit.MADE_WITH, 1920))
            clip = report["clips"][0]
            self.assertEqual(clip["pieces"], plain["clips"][0]["pieces"])
        path = os.path.join(folder, clip["file"])
        self.assertEqual(self.colours(path, 1.0, [(0.5, 0.1), (0.5, 0.8)]), ["screen", "face"])
        self.assertEqual(self.colours(path, clip["actual_duration"] - 1.0, [(0.5, 0.1), (0.5, 0.8)]), ["face", "face"])
        # The step that listens to finished clips reads it like any other.
        said = [(w["start"], w["end"], w["word"]) for w in common.words_in_clip(clip["pieces"], words())]
        self.assertEqual(validate_cuts.validate(self.brand, NAME, hear=lambda _p: said)["failed"], [])
        self.assertIn("waiting", edit.standing(self.brand, NAME)[0])
        # Fine-cutting again puts the plain clips back; the status says so instead of calling it done.
        fine_cut.fine_cut(self.brand, NAME)
        self.assertIn("still to make", edit.standing(self.brand, NAME)[0])

    def test_the_command_answers_in_sentences(self):
        self.filed()
        self.plan(wide=self.WIDE)
        code, text = self.say("render", "--brand", self.brand.id, "--recording", NAME, "--dry-run")
        self.assertEqual(code, 0, text)
        self.assertIn("corner", text)
        self.assertIn("Nothing was made", text)
        self.assertFalse(os.path.isdir(edit.folder(self.brand, NAME, "parts")))
        self.assertEqual(self.say("dance")[0], 1)
        self.assertEqual(self.say("--help")[0], 0)
        self.assertEqual(self.say("file", "--brand", self.brand.id, "--name", "x")[0], 1)
        with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
            cli.cli_riverside(["find"])
        record = Path(common.recording_dir(self.brand, NAME), takes.RECORD)
        record.write_text(json.dumps({"brand": "somebody-else", "tracks": []}), encoding="utf-8")
        code, text = self.say("status", "--brand", self.brand.id)
        self.assertEqual(code, 1)
        self.assertIn("could not be checked", text)


if __name__ == "__main__":
    unittest.main()
