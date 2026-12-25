"""The answer-video add-on: the words are checked, the voice is paid for once and only after a yes.

    python -m unittest tests.test_addon_answers -v

The voice service is a stand-in throughout: nothing is sent anywhere. One test makes a real video of
a few seconds, and is skipped, with the reason, where the video tools or the page renderer are missing.
"""
from __future__ import annotations

import contextlib
import copy
import datetime
import io
import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from smf import brands
from smf.addons.answer_video import AnswerVideoError, cli, make, script
from smf.studio import grounding
from smf.video import montage, overlays, transcribe
from tests.test_brands import BAKERY, BrandCase
from tests.test_montage import HAS_REQUESTS, HAS_VIDEO, NEEDS_REQUESTS, NEEDS_VIDEO
from tests.test_render import needs_browser, needs_pillow

BATCH, NAME = "january", "freezing"
QUESTION = "Can you freeze sourdough bread?"
CSS = "h1{font-size:96px;line-height:1.1;margin:0}"
GOOD = {
    "question": QUESTION, "chosen_from": "audience.questions_they_ask[0]", "title": QUESTION,
    "description": "How to freeze a loaf so it still tastes fresh.",
    "lines": [
        {"who": "asker", "part": "question", "say": QUESTION, "picture": "ask"},
        {"who": "answerer", "part": "answer", "say": "Yes, it keeps for three months.", "source": "fact:freeze", "picture": "yes"},
        {"who": "answerer", "part": "detail", "say": "Slice the bread first."},
        {"who": "answerer", "part": "next", "say": "Freeze half your next sourdough."}],
    "pictures": {"ask": {"html": "<h1>Freeze it?</h1>", "css": CSS}, "yes": {"html": "<h1>Yes.</h1>", "css": CSS}},
}
KEY = {"ELEVENLABS_API_KEY": "sk_test_value"}


def spoken_back(path, key, *a, **k):
    """The transcription stand-in: it hears words of its own, evenly spaced."""
    return {"words": [{"type": "word", "text": w, "start": 0.1 + 0.2 * i, "end": 0.25 + 0.2 * i}
                      for i, w in enumerate("yes it keeps".split())]}


class AnswerCase(BrandCase):
    def setUp(self):
        super().setUp()
        brands.create("maple-and-main", "Maple & Main Bakery")
        self.brand = brands.update("maple-and-main", dict(BAKERY, audience=dict(BAKERY["audience"], questions_they_ask=[QUESTION])))
        grounding.add_fact(self.brand, "Sourdough bread keeps for three months in a freezer.", "Ava's own freezer notes",
                           values=[{"value": 3, "unit": "months"}], fact_id="freeze")
        script.mark_checked(self.brand, "freeze")

    def write(self, data=None, name=NAME):
        path = Path(script.path_of(self.brand, BATCH, name))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data or GOOD), encoding="utf-8")

    def check(self, line=None, today=None, **changes):
        data = copy.deepcopy(dict(GOOD, **changes))
        for number, change in (line or {}).items():
            data["lines"][number - 1].update(change)
        return script.check(self.brand, data, today)

    def voices(self):
        for role in ("asker", "answerer"):
            self.brand = make.save_voice(self.brand, role, "voice-" + role, "eleven_v4", "library")

    def run_verb(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.cli_answer_video(list(args) + ["--brand", self.brand.id])
        return code, out.getvalue()


class TestTheWords(AnswerCase):
    def test_a_good_script_passes(self):
        self.assertEqual(self.check(), ([], []))

    def test_each_thing_that_stops_a_script(self):
        for want, line, changes in (
                ("chosen question was", {}, {"question": "Can you freeze cake?"}),
                ("ask the question itself", {1: {"say": "Bread is great."}}, {}),
                ("no fact or proof it names says that", {2: {"say": "Yes, it keeps for nine months."}}, {}),
                ("not a recorded fact", {2: {"source": "fact:nothing"}}, {}),
                ("names no source", {2: {"source": "", "say": "Yes, it keeps well."}}, {}),
                ("story about a customer", {3: {"say": "One customer told us it saved the week."}}, {}),
                ("complete after about", {2: {"say": "Yes. " + "It keeps well in there. It stays good. " * 7}}, {}),
                ("brackets", {3: {"say": "[laughs] Slice the bread first."}}, {}),
                ("say the same thing", {3: {"say": "Slice the bread before you freeze it. Slice the bread before you freeze it."}}, {})):
            errors, _warnings = self.check(line, **changes)
            self.assertTrue(any(want in e for e in errors), (want, errors))

    def test_an_old_fact_and_a_next_step_about_something_else_are_pointed_out(self):
        later = datetime.date.today() + datetime.timedelta(days=script.RECHECK_DAYS + 1)
        self.assertTrue(any("last checked on" in w for w in self.check(today=later)[1]))
        self.assertTrue(any("shares no word" in w for w in self.check({4: {"say": "Book our Saturday class."}})[1]))

    def test_a_fact_recorded_today_is_not_called_unchecked(self):
        grounding.add_fact(self.brand, "Sourdough bread keeps for three months in a freezer.", "the freezer label",
                           values=[{"value": 3, "unit": "months"}], fact_id="label")
        self.assertEqual(self.check({2: {"source": "fact:label"}}), ([], []))

    def test_a_batch_that_repeats_itself_is_pointed_out(self):
        other = copy.deepcopy(GOOD)
        other["lines"][3]["say"] = "Try it tonight."
        found = script.check_batch({"one": GOOD, "two": other})
        self.assertTrue(any("open their answers the same way" in w for w in found))

    def test_a_new_script_takes_the_question_as_it_was_chosen_and_never_overwrites(self):
        args = ("new", "--batch", BATCH, "--name", "fresh", "--from", "audience.questions_they_ask[0]")
        self.assertEqual(self.run_verb(*args)[0], 0)
        made = json.loads(Path(script.path_of(self.brand, BATCH, "fresh")).read_text(encoding="utf-8"))
        self.assertEqual((made["question"], made["lines"][0]["say"]), (QUESTION, QUESTION))
        self.assertEqual(self.run_verb(*args)[0], 1)

    def test_a_batch_with_a_script_it_cannot_read_is_never_all_clear(self):
        self.write()
        self.write({"question": QUESTION}, "broken")
        code, said = self.run_verb("check", "--batch", BATCH)
        self.assertEqual(code, 1)
        self.assertNotIn("Nothing in the words stops", said)


class TestTheVoices(AnswerCase):
    def test_a_copied_voice_needs_real_permission_and_is_never_a_public_figure(self):
        good = {"person": "Ava Lindqvist", "permission": "Yes, use my voice for our videos.", "date": "2026-12-01", "public_figure": "no"}
        for change in ({"person": ""}, {"permission": ""}, {"date": ""}, {"date": "2999-01-01"}, {"public_figure": "yes"},
                       {"public_figure": None}):
            with self.assertRaises(AnswerVideoError):
                make.save_voice(self.brand, "narrator", "v1", "eleven_v4", "copy", **dict(good, **change))
        saved = make.save_voice(self.brand, "narrator", "v1", "eleven_v4", "copy", **good)
        self.assertEqual(saved.data["video"]["answer_voices"]["narrator"]["permission"]["words"], good["permission"])

    def test_no_saved_voice_says_what_it_needs_and_quotes_no_price_nobody_checked(self):
        with self.assertRaises(AnswerVideoError) as e:
            make.voices_for(self.brand, GOOD)
        self.assertIn("ElevenLabs account", str(e.exception))
        self.assertIn("the cost is shown before anything is made", str(e.exception))
        self.assertNotRegex(str(e.exception), r"\d+ cents|\$\d")      # smf/services.json has no price for a whole video

    def test_a_voice_nobody_described_or_priced_is_refused(self):
        for model, kind in (("eleven_v4", None), ("some_new_model", "library")):
            with self.assertRaises(AnswerVideoError):
                make.save_voice(self.brand, "narrator", "v1", model, kind)

    def test_every_voice_model_montage_knows_has_a_price(self):
        self.assertEqual(set(make._speech()["models"]), set(montage.MODELS))


@needs_pillow
@unittest.skipUnless(HAS_REQUESTS, NEEDS_REQUESTS)
class TestPayingForTheVoice(AnswerCase):
    def setUp(self):
        super().setUp()
        self.voices()
        self.write()
        for p in (mock.patch.object(make.pictures, "render_with_report", self.draw), mock.patch.dict(os.environ, KEY),
                  mock.patch.object(make.keys, "load"), mock.patch.object(montage, "probe_duration", return_value=1.0),
                  mock.patch.object(transcribe, "send_to_elevenlabs", side_effect=spoken_back)):
            p.start()
            self.addCleanup(p.stop)
        self.post = mock.patch("requests.post", return_value=mock.Mock(status_code=200, content=b"ID3")).start()
        self.addCleanup(mock.patch.stopall)

    def draw(self, brand, spec, folder):
        os.makedirs(folder, exist_ok=True)
        files = ["%s.png" % s["name"] for s in spec["slides"]]
        for file, slide in zip(files, spec["slides"]):
            Path(folder, file).write_bytes(slide["html"].encode("utf-8"))
        return files, {"files": files, "films": [], "images": [], "overview": "all.png", "warnings": [], "notes": [],
                       "picture_claims": [{"file": f, "checked": []} for f in files]}

    def yes(self):
        make.preview(self.brand, BATCH, NAME)
        make.approve(self.brand, BATCH, NAME, "Ava")

    def test_nothing_is_sent_without_a_yes_and_a_confirm(self):
        with self.assertRaises(AnswerVideoError):
            make.speak(self.brand, BATCH, NAME, confirm=True)
        self.yes()
        bill = make.speak(self.brand, BATCH, NAME)
        self.assertEqual(bill["characters"], sum(len(line["say"]) for line in GOOD["lines"]))
        self.assertGreater(bill["usd"], 0)
        self.post.assert_not_called()

    def test_a_missing_key_is_said_before_anyone_agrees_to_pay(self):
        self.yes()
        with mock.patch.object(make.keys, "has", return_value=False):
            code, said = self.run_verb("speak", "--batch", BATCH, "--name", NAME)
        self.assertEqual(code, 0)
        self.assertIn("No ElevenLabs key is set up yet", said)
        self.post.assert_not_called()

    def test_each_person_has_their_own_voice_and_only_a_changed_line_is_paid_for_again(self):
        self.yes()
        seen = []
        self.post.side_effect = lambda url, **k: seen.append(make.spent(make.state(self.brand, BATCH))) or self.post.return_value
        make.speak(self.brand, BATCH, NAME, confirm=True)
        self.assertEqual(sorted(c[0][0].rsplit("/", 1)[1].split("?")[0] for c in self.post.call_args_list),
                         ["voice-answerer"] * 3 + ["voice-asker"])
        self.assertTrue(all(s > 0 for s in seen), "the spend is written down before anything is sent")
        self.assertFalse(os.path.exists(os.path.join(montage.film_dir(self.brand, make.film_of(BATCH, NAME)), montage.PLAN_FILE)))
        self.post.reset_mock()
        make.speak(self.brand, BATCH, NAME, confirm=True)
        self.post.assert_not_called()

        changed = copy.deepcopy(GOOD)
        changed["lines"][2]["say"] = "Slice your bread first."
        self.write(changed)
        with self.assertRaises(AnswerVideoError) as e:
            make.speak(self.brand, BATCH, NAME, confirm=True)
        self.assertIn("changed after Ava said yes", str(e.exception))
        self.yes()
        make.speak(self.brand, BATCH, NAME, confirm=True)
        self.assertEqual([c[1]["json"]["text"] for c in self.post.call_args_list], ["Slice your bread first."])

    def test_a_batch_never_goes_past_its_cap(self):
        self.yes()
        make.change(self.brand, BATCH, lambda d: d.update(cap_usd=0.001))
        with self.assertRaises(AnswerVideoError) as e:
            make.speak(self.brand, BATCH, NAME, confirm=True)
        self.assertIn("cap", str(e.exception))
        self.post.assert_not_called()

    def test_a_failure_halfway_keeps_the_whole_amount_counted(self):
        self.yes()
        self.post.return_value = mock.Mock(status_code=500, text="busy")
        with self.assertRaises(AnswerVideoError):
            make.speak(self.brand, BATCH, NAME, confirm=True)
        self.assertGreater(make.spent(make.state(self.brand, BATCH)), 0)

    def test_a_changed_picture_or_voice_needs_a_new_yes(self):
        self.yes()
        folder = Path(montage.film_dir(self.brand, make.film_of(BATCH, NAME)), "pictures")
        (folder / "yes.png").write_bytes(b"another picture")
        with self.assertRaises(AnswerVideoError):
            make.speak(self.brand, BATCH, NAME)
        self.yes()
        self.brand = make.save_voice(self.brand, "asker", "another-voice", "eleven_v4", "library")
        with self.assertRaises(AnswerVideoError):
            make.speak(self.brand, BATCH, NAME)

    def test_the_words_under_the_video_always_say_it_is_ai(self):
        code, said = self.run_verb("preview", "--batch", BATCH, "--name", NAME)
        self.assertEqual(code, 0, said)
        self.assertIn(make.AI_LINE_PAIR, said)
        self.assertIn("Ava's own freezer notes", said)
        self.assertIn("Nothing was sent", said)


class TestTimes(unittest.TestCase):
    def test_captions_show_the_scripts_own_words_at_the_times_they_were_heard(self):
        heard = [{"word": "Yes", "start": 0.1, "end": 0.3}, {"word": "free's", "start": 0.4, "end": 0.6}, {"word": "it", "start": 0.7, "end": 0.8}]
        words, matched = make.line_words("Yes, freeze it.", heard, 1.0)
        self.assertEqual([w["word"] for w in words], ["Yes,", "freeze", "it."])
        self.assertEqual((words[1]["start"], words[1]["end"]), (0.3, 0.7))
        self.assertAlmostEqual(matched, 2 / 3.0)
        self.assertEqual(make.line_words("Yes.", [], 1.0)[1], 0.0)
        cut_short = make.line_words("Yes, freeze it.", heard[:1], 1.0)[0]
        self.assertTrue(all(w["end"] > w["start"] for w in cut_short), "every word is on screen for a while")

    def test_a_movement_plays_once_and_then_holds(self):
        told = {"lines": [{"picture": "a"}, {}, {"picture": "b"}]}
        shown = {"a": {"seconds": 3.0, "film": "a.mp4"}, "b": {"seconds": None, "film": None}}
        shots = make.shots_for(told, [2.0, 3.0, 1.0], shown)
        self.assertEqual([s["source"] for line in shots for s in line], ["a moving", "a moving", "a", "b"])
        self.assertEqual(shots[1][0]["at"], 2.0)
        tail = make.shots_for(told, [2.7, 1.0, 1.0], shown)                # what is left is too short to be a shot
        self.assertEqual([s["source"] for s in tail[1]], ["a"])
        faster = make.shots_for(told, [1.0, 1.0, 1.0], shown)
        self.assertGreater(faster[0][0]["speed"], 1.4)


@unittest.skipUnless(HAS_VIDEO, NEEDS_VIDEO)
@unittest.skipUnless(HAS_REQUESTS, NEEDS_REQUESTS)
@needs_pillow
@needs_browser
class TestOneRealVideo(AnswerCase):
    """A few seconds, with tones standing in for the two voices."""

    def tone(self, url, **_k):
        ff, _fp = make.programs()
        pitch, volume = (300, 0.05) if "asker" in url else (200, 0.4)
        out = os.path.join(self.tmp.name, "tone.mp3")
        subprocess.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=%d:duration=1.1" % pitch,
                        "-af", "volume=%s" % volume, out], check=True)
        return mock.Mock(status_code=200, content=Path(out).read_bytes())

    def test_from_the_words_to_the_posting_folder(self):
        self.voices()
        moving = copy.deepcopy(GOOD)
        moving["pictures"]["yes"] = {"seconds": 3, "html": "<h1 class='up'>Yes.</h1>", "backdrop": "<div class='low'></div>",
                                     "css": CSS + ".up{animation:up .5s ease-out both}@keyframes up{from{transform:translateY(200px)}"
                                            "to{transform:none}}.low{position:absolute;inset:900px 0 0;background:#E8B090}"}
        self.write(moving)
        inbox = Path(self.brand.path("Inputs", "finished videos"))
        inbox.mkdir(parents=True)
        self.brand = brands.update(self.brand.id, {"video": {"inbox_folder": "Inputs/finished videos"}})
        video = ["--batch", BATCH, "--name", NAME]
        with mock.patch.dict(os.environ, KEY), mock.patch.object(make.keys, "load"), \
                mock.patch("requests.post", side_effect=self.tone), \
                mock.patch.object(transcribe, "send_to_elevenlabs", side_effect=spoken_back):
            for step in (["preview"], ["approve", "--by", "Ava"], ["speak", "--confirm"], ["render"]):
                code, said = self.run_verb(step[0], *video, *step[1:])
                self.assertEqual(code, 0, said)
        home = Path(montage.film_dir(self.brand, make.film_of(BATCH, NAME)))
        film = home / montage.FILM_FILE
        self.assertEqual(make.probe_shape(str(film))["height"], overlays.CANVAS_H)
        self.assertTrue((home / montage.SHEET_FILE).is_file())
        # Once in every line, after a still has become a movement and a movement a still: the captions
        # are there, and the picture's colour is the one that was drawn.
        timeline = json.loads((home / "report.json").read_text(encoding="utf-8"))["timeline"]["lines"]
        for line in timeline:
            frame = make.grab_frame(str(film), line["start"] + 0.4)
            self.assertGreater(len(frame.crop((140, 1200, 940, 1420)).getcolors(200000)), 500, "no caption on line %d" % line["number"])
            if line["number"] > 1:
                for got, drawn in zip(frame.getpixel((40, 1800)), (0xE8, 0xB0, 0x90)):
                    self.assertAlmostEqual(got, drawn, delta=5, msg="line %d" % line["number"])

        self.assertEqual(self.run_verb("deliver", *video)[0], 0)
        self.assertEqual(list(inbox.iterdir()), [])
        self.assertEqual(self.run_verb("deliver", *video, "--confirm")[0], 0)
        self.assertEqual((inbox / "january-freezing.mp4").read_bytes(), film.read_bytes())
        words = (inbox / "january-freezing.txt").read_text(encoding="utf-8")
        self.assertTrue(words.startswith(QUESTION))
        self.assertIn("made with AI", words)


if __name__ == "__main__":
    unittest.main()
