"""Their take and what a writer is given: on a new pitch, on a long video, and never on work saved before.

    python -m unittest tests.test_writers_packet -v
"""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path

from smf.scripts import ScriptsError
from smf.scripts import brief as B
from smf.scripts import manifest as M
from smf.scripts import paths as P
from smf.scripts import phrases as PH
from smf.studio import journal, proof, topics
from smf.studio.files import StudioError
from smf.youtube import video as Y
from smf.youtube.youtube_cli import cli_youtube
from tests.test_script_menu import BAKERY_ARGS
from tests.test_script_method import SAMPLES, PhraseCase
from tests.test_scripts import BATCH, TAKE, script

NEW_KEYS = ("take", "take_ref", "learn_from", "testing", "surprises", "proof_ids")
CLASS = "I tell every class the same thing. Watch the dough, not the clock."


class PacketCase(PhraseCase):
    def setUp(self):
        super().setUp()
        M.create_batch(self.bakery, BATCH)

    def add(self, **changes):
        return M.add_pitches(self.bakery, BATCH, [self.pitch(**changes)])[0][0]

    def refused(self, **changes):
        with self.assertRaises(ScriptsError) as cm:
            self.add(**changes)
        self.assertEqual(M.load(self.bakery, BATCH)["scripts"], [])
        return str(cm.exception)

    def samples(self):
        Path(self.bakery.path("Brand", "voice-samples.md")).write_text(SAMPLES, encoding="utf-8")


class TestTheStop(PacketCase):
    def test_a_new_pitch_with_no_take_is_refused_with_the_question_and_where_the_answer_goes(self):
        said = self.refused(take="", take_ref="")
        for part in ("Why a loaf comes out dense", "Nothing was saved", PH.ASK, "journal", "take_ref"):
            self.assertIn(part, said)

    def test_the_place_is_what_is_checked_never_the_words_typed_in(self):
        note = journal.add(self.bakery, "Flour is a myth.", kind="claude")
        private = journal.add(self.bakery, "Our flour supplier cheats.", private=True)
        journal.add(self.bakery, "I never said flour does not matter at all.")
        mine = "journal:%s" % journal.add(self.bakery, "Flour matters. Time matters more.")["id"]
        self.record("interview", ("Jonah Pell", "Flour is magic."), ("Ava", "Flour is fine."))
        talk = "Inputs/Recordings/interview/Transcriptions/transcript.json"
        for words, ref in ((TAKE, ""), (TAKE, "She told me on the phone"), (TAKE, "journal:2026-06-11-9"), (TAKE, "fact:ferment-18h"),
                           (TAKE, "audience.questions_they_ask[0]"), (TAKE, "Brand/brand-voice.md"), (TAKE, "Brand/journal.md"),
                           (TAKE, "../stride-physio/Brand/journal.md"), ("Flour is a myth.", "journal:%s" % note["id"]),
                           ("", "journal:%s" % note["id"]), ("Our flour supplier cheats.", "journal:%s" % private["id"]),
                           ("Flour is overrated.", mine), ("...", mine), ("Flour is magic.", talk), ("", talk),
                           (TAKE, "Brand/voice-samples.md")):
            with self.subTest(words=words, ref=ref):
                self.assertIn(PH.ASK, self.refused(take=words, take_ref=ref))

    def test_what_is_saved_is_read_from_the_place_in_whole_sentences(self):
        entry = "journal:%s" % journal.add(self.bakery, "I never said flour does not matter. Time matters 2 times more.\n\nBe patient!")["id"]
        self.assertEqual(self.add(take="flour does not matter [at all]", take_ref=entry)["take"], "I never said flour does not matter.")
        self.assertEqual(self.add(title="Two", topic="two", take="time matters 2 times more\n\nbe patient", take_ref=entry)["take"],
                         "Time matters 2 times more. Be patient!")
        self.assertEqual(self.add(title="Three", topic="three", take="", take_ref=entry)["take"],
                         "I never said flour does not matter. Time matters 2 times more.\n\nBe patient!")

    def test_two_answers_are_never_joined_into_one_they_did_not_give(self):
        entry = "journal:%s" % journal.add(self.bakery, "Do I recommend cold proofing? No.\n\nDo I recommend a warm proof? Yes.")["id"]
        self.refused(take="Do I recommend cold proofing?\n\nYes.", take_ref=entry)

    def test_a_pause_never_cuts_off_the_words_that_turn_a_sentence_round(self):
        self.record("pause", ("Ava", "We bake daily."), ("Ava", "I would never say"), ("Ava", "flour does not matter."), ("Ava", "Ever."))
        self.record("broken in", ("Ava", "I would never say"), ("Jonah Pell", "Right."), ("Ava", "flour does not matter."))
        self.record("broken off", ("Ava", "Flour does not matter"), ("Jonah Pell", "Right."), ("Ava", "is what they all say."))
        ref = "Inputs/Recordings/%s/Transcriptions/transcript.json"
        for name in ("broken in", "broken off"):
            self.assertIn("unbroken", self.refused(take="flour does not matter", take_ref=ref % name))
        entry = self.add(take="flour does not matter", take_ref=ref % "pause")
        self.assertEqual(entry["take"], "I would never say flour does not matter.")
        self.assertIn('"I would never say flour does not matter." (said in', dict(B.packet(entry))["Their take, in their own words"])

    def test_an_editors_note_is_never_part_of_what_they_said(self):
        self.record("noted", ("Ava", "We bake [editor: confirm this] daily."))
        self.assertEqual(self.add(take="We bake daily", take_ref="Inputs/Recordings/noted/Transcriptions/transcript.json")["take"],
                         "We bake daily.")

    def test_a_recording_and_the_voice_samples_hold_a_take_too(self):
        self.samples()
        self.record("shop talk", ("Ava Lindqvist", CLASS))
        one = self.add(take="Watch the dough, not the clock", take_ref="Inputs/Recordings/shop talk/Transcriptions/transcript.json")
        two = self.add(title="Two", topic="two", take="I shaped too early.", take_ref="Brand/voice-samples.md")
        self.assertEqual((one["take"], two["take"]), ("Watch the dough, not the clock.", "I shaped too early."))

    def test_a_source_that_is_already_their_own_words_needs_no_second_answer(self):
        self.samples()
        self.record("shop talk", ("Ava Lindqvist", CLASS))
        mine = "journal:%s" % journal.add(self.bakery, "Time matters more than flour.")["id"]
        for n, (ref, words) in enumerate(((mine, "Time matters more than flour."), ("Brand/voice-samples.md", ""),
                                          ("Inputs/Recordings/shop talk/Transcriptions/transcript.json", ""))):
            entry = self.add(title="Subject %d" % n, topic="t%d" % n, source_ref=ref, take="", take_ref="")
            self.assertEqual((entry["take"], entry["take_ref"]), (words, ref))
        self.assertIn("their words are in Brand/voice-samples.md", dict(B.packet(M.load(self.bakery, BATCH)["scripts"][1])).values())

    def test_a_cut_list_counts_when_the_recording_holds_their_voice(self):
        self.record("shop talk", ("Ava Lindqvist", CLASS))
        self.record("customer", ("Jonah Pell", CLASS))
        for name in ("shop talk", "customer"):
            ref = "Output/video/%s/cut-list.md" % name
            os.makedirs(os.path.dirname(self.bakery.path(*ref.split("/"))))
            Path(self.bakery.path(*ref.split("/"))).write_text("# Cut list\n", encoding="utf-8")
        self.refused(source_ref="Output/video/customer/cut-list.md", take="", take_ref="")
        self.assertEqual(self.add(source_ref="Output/video/shop talk/cut-list.md", take="", take_ref="")["take"], "")

    def test_a_recording_with_no_names_cannot_prove_whose_words_they_are(self):
        self.record("subtitles", ("", CLASS))
        ref = "Inputs/Recordings/subtitles/Transcriptions/transcript.json"
        self.assertIn("a voice known to be theirs", self.refused(take=CLASS, take_ref=ref))


class TestWhatTheWriterGets(PacketCase):
    def cli_pitch(self, *pitches, run=""):
        source = Path(self.tmp.name, "pitches.json")
        source.write_text(json.dumps(pitches), encoding="utf-8")
        return self.run_cli("pitch", *BAKERY_ARGS, "--batch", BATCH, "--from", str(source), *(("--run", run) if run else ()))

    def pages(self):
        folder = Path(self.bakery.path("Studio", "scripts", BATCH))
        entry = M.load(self.bakery, BATCH)["scripts"][0]
        self.assertEqual(self.run_cli("approve", *BAKERY_ARGS, "--batch", BATCH, "--all")[0], 0)
        return (folder / "pitches.md").read_text(encoding="utf-8"), (folder / entry["script_file"]).read_text(encoding="utf-8")

    def test_it_is_on_the_sheet_and_in_the_starter_and_an_empty_line_is_named(self):
        code, out = self.cli_pitch(self.pitch(learn_from=["dense loaves/v03"], surprises=[
            {"fact": "18 hours beats 4", "source": "fact:ferment-18h"}]))
        self.assertEqual(code, 0)
        self.assertIn("still empty: The one thing this one tests; Proof to use", out)
        pages = self.pages()
        for page in pages:
            for part in (TAKE, "journal:2026-06-11-1", "dense loaves/v03", "18 hours beats 4 (fact:ferment-18h)",
                         "The one thing this one tests: " + B.EMPTY):
                self.assertIn(part, page)
        starter = B.parse(pages[1])
        self.assertEqual((starter.problems, starter.unwritten), ([], True))

    def test_words_that_look_like_the_end_of_a_note_stay_inside_it(self):
        text = B.starter("T", "maple-and-main", BATCH, "01", "person", "trust", packet=[("Their take", "Stop --->\nSay: hello -->")])
        self.assertEqual((B.parse(text).problems, B.parse(text).spoken()), ([], []))

    def test_a_topics_proof_arrives_on_the_pitch_and_in_the_script(self):
        proof.add(self.bakery, "result", "A loaf that rose", source="Ava", may_publish="yes")
        topics.save_run(self.bakery, "week", [topics.new_topic("Why a loaf comes out dense", "audience.questions_they_ask[0]",
                                                               topic_id="dense-loaf", proof_ids=["PRF-0001"], status="approved")])
        self.assertEqual(self.cli_pitch(self.pitch(), run="week")[0], 0)
        self.assertEqual(M.load(self.bakery, BATCH)["scripts"][0]["proof_ids"], ["PRF-0001"])
        self.assertEqual(B.parse(self.pages()[1]).proof_ids, ["PRF-0001"])

    def test_a_surprising_fact_needs_a_source_somebody_can_open(self):
        for bad in ("Bread floats", {"fact": "Bread floats", "source": "I read it"}, {"fact": "Bread floats", "source": "fact:nope"},
                    {"fact": "", "source": "fact:ferment-18h"}):
            with self.subTest(bad=bad):
                self.assertIn("surprising fact", self.refused(surprises=[bad]))


class TestWorkSavedBeforeThis(PacketCase):
    def test_an_old_pitch_loads_is_approved_written_checked_and_filmed_as_before(self):
        self.add()
        path = Path(P.manifest_path(self.bakery, BATCH))
        data = json.loads(path.read_text(encoding="utf-8"))
        for key in NEW_KEYS:
            del data["scripts"][0][key]
        path.write_text(json.dumps(data), encoding="utf-8")
        os.remove(journal.journal_path(self.bakery))                             # and nobody ever said a word
        self.assertEqual(self.run_cli("approve", *BAKERY_ARGS, "--batch", BATCH, "--all")[0], 0)
        sheet = Path(self.bakery.path("Studio", "scripts", BATCH, "pitches.md")).read_text(encoding="utf-8")
        self.assertNotIn("What the writer gets", sheet)
        entry = M.load(self.bakery, BATCH)["scripts"][0]
        starter = Path(self.bakery.path("Studio", "scripts", BATCH, entry["script_file"])).read_text(encoding="utf-8")
        self.assertNotIn("WHAT YOU WRITE FROM", starter)
        self.assertNotIn("- Proof:", starter)
        self.write_script(script())
        for step in (("validate",), ("approve", "--words", "01"), ("status", "--recorded", "01")):
            self.assertEqual(self.run_cli(step[0], *BAKERY_ARGS, "--batch", BATCH, *step[1:])[0], 0, step)
        entry = M.load(self.bakery, BATCH)["scripts"][0]
        self.assertEqual((entry["status"], [k for k in NEW_KEYS if k in entry]), ("recorded", []))


class TestALongVideo(PacketCase):
    GIVEN = {"take": TAKE, "take_ref": "journal:2026-06-11-1", "testing": "Open on the result", "learn_from": ["dense loaves/v03"],
             "promise_list": ["They can press a dough and read the dent"], "leftovers": ["The night the oven died"],
             "also_answers": ["Is it the flour?", "How long do I wait?"]}

    def new(self, **kw):
        return Y.new_video(self.bakery, topic="Proofing", identity="person", today="2026-06-11", **kw)

    def test_all_of_it_is_kept_and_on_the_page_with_the_questions_in_order(self):
        vid = self.new(packet=self.GIVEN)["video_id"]
        saved = Y.load(self.bakery, vid)
        self.assertEqual({k: saved[k] for k in self.GIVEN if k != "also_answers"}, {k: v for k, v in self.GIVEN.items() if k != "also_answers"})
        page = Path(Y.video_dir(self.bakery, vid), "brief.md").read_text(encoding="utf-8")
        for part in (TAKE, "1. Is it the flour?; 2. How long do I wait?", "They can press a dough", "The night the oven died",
                     "Proof to use: " + B.EMPTY):
            self.assertIn(part, page)

    def test_it_is_all_optional_but_a_take_is_never_typed_in(self):
        self.assertEqual(self.new()["take"], "")
        before = Y.list_ids(self.bakery)
        for bad in ({"take": "I love flour"}, {"take": "I love flour", "take_ref": "journal:2026-06-11-1"}, {"opinion": TAKE}, [TAKE]):
            with self.assertRaises(StudioError):
                self.new(packet=bad)
        self.assertEqual(Y.list_ids(self.bakery), before)

    def test_a_record_from_before_loads_with_the_lines_empty_and_checks_the_same(self):
        brief = self.new()
        path = Path(Y.video_dir(self.bakery, brief["video_id"]), "brief.json")
        old = json.loads(path.read_text(encoding="utf-8"))
        for key in ("take", "take_ref", "testing", "learn_from", "promise_list", "leftovers"):
            del old[key]
        path.write_text(json.dumps(old), encoding="utf-8")
        loaded = Y.load(self.bakery, brief["video_id"])
        self.assertEqual(loaded, brief)
        self.assertEqual(Y.check(self.bakery, loaded).lines(), Y.check(self.bakery, old).lines())

    def test_set_changes_only_the_lines_it_is_given(self):
        vid = self.new(packet=self.GIVEN)["video_id"]
        source = Path(self.tmp.name, "packet.json")

        def put(data):
            source.write_text(json.dumps(data), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                return cli_youtube(["set", *BAKERY_ARGS, "--video", vid, "--packet", str(source)])
        self.assertEqual(put({"testing": "A shorter opening"}), 0)
        self.assertEqual(put({"take": "Words nobody said"}), 1)
        saved = Y.load(self.bakery, vid)
        self.assertEqual((saved["testing"], saved["take"], saved["leftovers"]), ("A shorter opening", TAKE, self.GIVEN["leftovers"]))
