"""Starting from the person's own words: the phrase finder, the open loop and the private journal in scripts.

    python -m unittest discover -s tests -t . -v
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf.scripts import ScriptsError                          # noqa: E402
from smf.scripts import audit as A                            # noqa: E402
from smf.scripts import brief as B                            # noqa: E402
from smf.scripts import manifest as M                         # noqa: E402
from smf.scripts import phrases as PH                         # noqa: E402
from smf.scripts import validate as V                         # noqa: E402
from smf.studio import journal, topics                        # noqa: E402
from smf.video import transcribe                              # noqa: E402
from tests.test_script_menu import BAKERY_ARGS, LOOP, stated_script      # noqa: E402
from tests.test_scripts import BATCH, ScriptsCase, details_of, rules_of, script   # noqa: E402

SAMPLES = """# Maple & Main: how we talk

**A note about bricks**

Every one came out the same.
I shaped too early.

## Sample 2 (pasted on the onboarding page)

The crust sings when it cools.
"""


def said(*lines):
    """[(voice, "words said")] as timed words, two seconds between lines so each is its own turn."""
    words, t = [], 0.0
    for voice, text in lines:
        for w in text.split():
            words.append({"word": w, "start": t, "end": t + 0.3, "speaker": voice})
            t += 0.35
        t += 2
    return words


class PhraseCase(ScriptsCase):
    def record(self, name, *lines, brand=None):
        transcribe.write_transcript(brand or self.bakery, name, words=said(*lines))

    def texts(self, **kw):
        return [p["text"] for p in PH.find(self.bakery, **kw)["passages"]]


class TestTheirOwnPhrases(PhraseCase):
    def test_a_recording_gives_their_words_exactly_with_where_and_when(self):
        self.record("shop talk é", ("Ava Lindqvist", "We had a slow week."), ("Ava Lindqvist", "Then the dough went cold."),
                    ("Ava Lindqvist", "It was a doorstop, honestly!"))
        code, out = self.run_cli("phrases", *BAKERY_ARGS, "--about", "cold dough")
        self.assertEqual(code, 0)
        self.assertIn('"We had a slow week. Then the dough went cold. It was a doorstop, honestly!"', out)   # the vivid line is beside it
        self.assertIn("the recording 'shop talk é' at 00:00", out)
        hit = PH.find(self.bakery, exact="It was a DOORSTOP honestly")["passages"][0]
        self.assertTrue(topics.resolve_source_ref(self.bakery, hit["source"])["ok"])       # usable as a Source line

    def test_another_voice_is_never_given_as_theirs_and_is_named(self):
        self.record("interview", ("Jonah Pell", "So dough is basically magic glue."), ("Ava", "Dough is a sleepy teenager."),
                    ("speaker_2", "My dough exploded."))
        result = PH.find(self.bakery, about="dough")
        self.assertEqual([p["text"] for p in result["passages"]], ["Dough is a sleepy teenager."])
        self.assertIn("Jonah Pell, speaker_2", " ".join(result["notes"]))
        self.assertEqual(self.texts(exact="magic glue"), [])

    def test_one_unnamed_voice_counts_and_two_unnamed_voices_do_not(self):
        self.record("alone", ("speaker_0", "Dough wobbles when it is ready."))
        self.record("pair", ("speaker_0", "Dough is sticky."), ("speaker_1", "Dough is wet."))
        self.assertEqual(self.texts(about="dough"), ["Dough wobbles when it is ready."])

    def test_a_recording_that_cannot_be_read_is_named_never_passed_over(self):
        os.makedirs(self.bakery.path("Inputs", "Recordings", "no transcript"))
        self.record("damaged", ("Ava", "Dough."))
        Path(self.bakery.path("Inputs", "Recordings", "damaged", "Transcriptions", "transcript.json")).write_text("{", encoding="utf-8")
        code, out = self.run_cli("phrases", *BAKERY_ARGS, "--about", "dough")
        self.assertEqual(code, 1)
        self.assertIn("'no transcript' was not searched", out)
        self.assertIn("'damaged' was not searched", out)

    def test_voice_samples_carry_their_heading_and_the_heading_counts_as_the_subject(self):
        Path(self.bakery.path("Brand", "voice-samples.md")).write_text(SAMPLES, encoding="utf-8")
        hit = PH.find(self.bakery, about="brick")["passages"]
        self.assertEqual([(p["text"], p["where"], p["source"]) for p in hit],
                         [("Every one came out the same. I shaped too early.", "the voice samples, under 'A note about bricks'",
                           "Brand/voice-samples.md")])
        self.assertEqual(self.texts(about="crusts"), ["The crust sings when it cools."])

    def test_the_journal_gives_the_owners_public_words_only(self):
        public = journal.add(self.bakery, "Dough sulks when it is cold.")
        journal.add(self.bakery, "The dough supplier is cheating us.", private=True)
        journal.add(self.bakery, "Maybe a video on dough moods?", kind="claude")
        code, out = self.run_cli("phrases", *BAKERY_ARGS, "--about", "dough", "--json")
        result = json.loads(out)
        self.assertEqual([(p["text"], p["source"]) for p in result["passages"]],
                         [("Dough sulks when it is cold.", "journal:%s" % public["id"])])
        self.assertNotIn("supplier", out)
        self.assertNotIn("moods", out)
        self.assertIn("Private journal entries were left out.", result["notes"])
        self.assertEqual(self.texts(exact="the dough supplier is cheating"), [])

    def test_nothing_found_says_so_asks_them_to_talk_and_fails(self):
        for how in (("--about", "wedding cake"), ("--exact", "a phrase nobody said")):
            code, out = self.run_cli("phrases", *BAKERY_ARGS, *how)
            self.assertEqual(code, 1, how)
        self.assertIn("Do not use it", out)
        self.assertIn("talk about it for a minute", self.run_cli("phrases", *BAKERY_ARGS, "--about", "wedding cake")[1])
        with self.assertRaises(ScriptsError):
            PH.find(self.bakery, about="it is the")                                  # no subject named: not a clean "nothing found"

    def test_only_the_named_brand_is_read_and_nothing_is_written(self):
        self.record("clinic talk", ("Tomas Okafor", "Dough is not my subject."), brand=self.clinic)
        before = sorted(str(p) for p in Path(self.tmp.name).rglob("*"))
        self.assertEqual(self.texts(about="dough subject"), [])
        self.assertEqual(sorted(str(p) for p in Path(self.tmp.name).rglob("*")), before)


class TestTheOpenLoop(ScriptsCase):
    def check(self, loop):
        return V.check_script(stated_script().replace(LOOP, loop), self.bakery, stated=True)

    def test_a_stated_loop_and_its_line_passes(self):
        self.assertEqual(self.check(LOOP)["findings"], [])
        self.assertEqual(self.check("- Open loop: a covered tin, lifted in the call to action\n")["findings"], [])

    def test_two_loops_in_the_one_header_line_pass_and_each_named_line_must_exist(self):
        two = "- Open loop: a covered tin, lifted in line 2; small: \"not the clock\", answered in line %d\n"
        self.assertEqual(self.check(two % 1)["findings"], [])
        self.assertIn("names line 7", details_of(self.check(two % 7), "open-loop"))

    def test_a_missing_or_placeholder_loop_is_refused(self):
        for loop in ("", "- Open loop: TODO (what is left open)\n"):
            report = self.check(loop)
            self.assertEqual(rules_of(report), {("ERROR", "open-loop")})
            self.assertFalse(report["ok"])

    def test_a_loop_that_names_no_line_or_a_line_that_is_not_there_is_a_note(self):
        for loop, why in (("- Open loop: a covered tin\n", "does not say which line"),
                          ("- Open loop: a covered tin, lifted in line 7\n", "names line 7")):
            report = self.check(loop)
            self.assertTrue(report["ok"])
            self.assertEqual(rules_of(report), {("WARN", "open-loop")})
            self.assertIn(why, details_of(report, "open-loop"))

    def test_a_batch_from_before_the_menu_is_not_asked_and_a_starter_waits_for_it(self):
        self.assertEqual(V.check_script(script(), self.bakery, batch=BATCH, script_id="01")["findings"], [])
        starter = B.parse(B.starter("T", "maple-and-main", BATCH, "01", "person", "trust"))
        self.assertIn("open loop", starter.header)
        self.assertFalse(B.is_filled(starter.header["open loop"]))
        self.assertIn("- Open loop: ", B.render(B.parse(stated_script())))


class TestTheOpeningPicture(ScriptsCase):
    PICTURE = "Two cut loaves, one dense, one open"
    SEEN = {"opening_picture": "Two cut loaves,\n one dense, one open", "picture_pattern": "two things side by side",
            "hook_pattern": "the fault on the bench"}

    def approved(self, *pitches, mix=True):
        """The pitches through the real steps, as a person's yes leaves them. Returns the batch folder."""
        source = Path(self.tmp.name, "pitches.json")
        source.write_text(json.dumps(pitches), encoding="utf-8")
        for step in (("new-batch", "--name", BATCH, *(("--mix", "talking to camera=%d" % len(pitches)) if mix else ())),
                     ("pitch", "--batch", BATCH, "--from", str(source)), ("approve", "--batch", BATCH, "--all")):
            self.assertEqual(self.run_cli(step[0], *BAKERY_ARGS, *step[1:])[0], 0, step)
        return Path(self.bakery.path("Studio", "scripts", BATCH))

    def test_the_picture_is_on_both_pages_and_opens_the_starter_script(self):
        folder = self.approved(self.pitch(type="talking to camera", **self.SEEN))
        entry = M.find(M.load(self.bakery, BATCH), "01")
        self.assertEqual((entry["opening_picture"], entry["picture_pattern"]), (self.PICTURE, "two things side by side"))
        for page in ("pitches.md", "INDEX.md"):
            self.assertIn("| %s | Dense loaf? Check the proof |" % self.PICTURE, (folder / page).read_text(encoding="utf-8"))
        starter = B.parse((folder / entry["script_file"]).read_text(encoding="utf-8"))
        self.assertEqual((starter.opening.show, starter.problems), (self.PICTURE, []))
        self.assertFalse(B.is_filled(starter.header["picture pattern"]))

    def test_a_batch_without_a_mix_still_takes_a_pitch_without_a_picture_and_the_starter_asks_for_one(self):
        folder = self.approved(self.pitch(), mix=False)
        entry = M.find(M.load(self.bakery, BATCH), "01")
        self.assertEqual((entry["opening_picture"], entry["picture_pattern"]), ("", ""))
        self.assertFalse(B.is_filled(B.parse((folder / entry["script_file"]).read_text(encoding="utf-8")).opening.show))

    def test_a_batch_and_a_script_from_before_the_picture_still_load_and_pass(self):
        self.batch_with()

        def as_it_was(data):
            for key in ("opening_picture", "picture_pattern"):
                del data["scripts"][0][key]
        M.update(self.bakery, BATCH, as_it_was)
        self.write_script(script())
        code, out = self.run_cli("validate", *BAKERY_ARGS, "--batch", BATCH)
        self.assertEqual(code, 0, out)
        self.assertNotIn("picture_pattern", M.find(M.load(self.bakery, BATCH), "01"))
        self.assertEqual(self.run_cli("audit", *BAKERY_ARGS, "--batch", BATCH)[0], 0)

    def test_the_finished_script_says_the_pattern_and_an_unfilled_one_keeps_the_pitchs(self):
        self.batch_with([self.pitch(**self.SEEN)])
        mark = "- Hook pattern: a belief corrected\n"
        for header, kept in ((mark + "- Picture pattern: The object up front\n", ("a belief corrected", "The object up front")),
                             ("- Hook pattern: TODO (a few words)\n- Picture pattern: TODO (its name)\n",
                              ("a belief corrected", "The object up front"))):
            self.write_script(script().replace(mark, header))
            self.assertEqual(self.run_cli("validate", *BAKERY_ARGS, "--batch", BATCH)[0], 0)
            entry = M.find(M.load(self.bakery, BATCH), "01")
            self.assertEqual((entry["hook_pattern"], entry["picture_pattern"]), kept)
        self.assertIn("- Picture pattern: The object up front", B.render(B.parse(script().replace(mark, mark + "- Picture pattern: The object up front\n"))))

    def audit(self, *kinds):
        self.batch_with([self.pitch("Subject %d" % n, "t%d" % n, job="reach", picture_pattern=kind)
                         for n, kind in enumerate(kinds, start=1)])
        views = (3000, 2900, 1000, 950)
        return A.run(self.bakery, BATCH, supplied={"%02d" % n: {"views": v} for n, v in enumerate(views, start=1)})

    def test_the_audit_compares_pictures(self):
        test = self.audit("Two things side by side", "two things side by side", "the object up front", "the object up front")["test"]
        self.assertEqual(test["variable"], "picture_pattern")
        self.assertIn("'two things side by side' for the kind of first picture", test["change"])

    def test_one_script_with_a_picture_is_not_a_group(self):
        self.assertIsNone(self.audit("two things side by side", "", "the object up front", "the object up front")["test"])


class TestPrivateWordsStayOut(ScriptsCase):
    def test_a_script_that_repeats_a_private_entry_is_refused_without_repeating_it(self):
        entry = journal.add(self.bakery, "We nearly closed the shop last winter over the oven loan.", private=True)
        report = V.check_script(script(line1="We nearly closed the shop last winter, and dough got us through."), self.bakery)
        self.assertEqual(rules_of(report), {("ERROR", "private-journal")})
        self.assertIn(entry["id"], details_of(report, "private-journal"))
        self.assertNotIn("closed", details_of(report, "private-journal"))


if __name__ == "__main__":
    import unittest
    unittest.main(verbosity=2)
