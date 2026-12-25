"""The script menu, the mix a batch is started from, and the three newer script checks.

    python -m unittest discover -s tests -t . -v
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands                                        # noqa: E402
from smf.scripts import ScriptsError                          # noqa: E402
from smf.scripts import brief as B                            # noqa: E402
from smf.scripts import manifest as M                         # noqa: E402
from smf.scripts import menu as MENU                          # noqa: E402
from smf.scripts import paths as P                            # noqa: E402
from smf.scripts import validate as V                         # noqa: E402
from tests.test_scripts import BATCH, ScriptsCase, details_of, rules_of, script   # noqa: E402

BAKERY_ARGS = ("--brand", "maple-and-main")
LOOP = "- Open loop: The dense loaf in the opening goes unexplained until line 2 shows the dent.\n"
STATED = ("- Hook subject: a dense loaf\n"
          "- Hook question: If it is not the flour, what is it?\n"
          "- Last line: It names the dough the viewer just watched, and pressing it is the proof check the opening promised.\n")
# 21 words: over the long-line mark of 20, inside the bakery's own cap of 22.
LONG = ("Press a floured finger into the shaped dough about a knuckle deep and then watch how slowly the dent "
        "fills back.")


def stated_script(stated=STATED, **changes):
    """The clean script from the main script tests, with the writer's answers in its header."""
    mark = "- Hook pattern: a belief corrected\n"
    return script(**changes).replace(mark, mark + LOOP + stated)

SEEN = {"opening_picture": "Two cut loaves, one dense, one open", "picture_pattern": "two things side by side",
        "hook_pattern": "the fault on the bench"}


class TestTheMenu(ScriptsCase):
    def test_every_type_has_a_plain_name_what_it_is_for_and_its_shape(self):
        types = MENU.types()
        self.assertGreaterEqual(len(types), 5)
        self.assertEqual(len({t["name"] for t in types}), len(types))
        for t in types:
            for key in ("name", "for", "shape"):
                self.assertTrue(t[key].strip(), "%s has no %s" % (t.get("name"), key))
                self.assertNotIn("\u2014", t[key])
            self.assertEqual(t["name"], t["name"].lower())

    def test_the_menu_shows_every_type_and_says_when_no_usual_mix_is_saved(self):
        code, out = self.run_cli("menu", *BAKERY_ARGS)
        self.assertEqual(code, 0)
        for t in MENU.types():
            self.assertIn(t["name"], out)
            self.assertIn(t["for"], out)
            self.assertIn(t["shape"], out)
        self.assertIn("Maple & Main Bakery has no usual mix saved yet", out)

    def test_the_usual_mix_is_a_brand_setting_and_the_menu_shows_it(self):
        saved = brands.update("maple-and-main", {"scripts": {"usual_mix": "Talking to camera=3, side by side=2"}})
        self.assertEqual(brands.validate(saved.data)[0], [])                      # the brand is still a valid brand
        master = json.loads(Path(saved.home, "brand-master.json").read_text(encoding="utf-8"))
        self.assertEqual(master["scripts"]["usual_mix"], "Talking to camera=3, side by side=2")
        code, out = self.run_cli("menu", *BAKERY_ARGS)
        self.assertEqual(code, 0)
        self.assertIn("usual mix: 3 talking to camera, 2 side by side (5 scripts).", out)
        self.assertIn("no usual mix saved yet", self.run_cli("menu", "--brand", "stride-physio")[1])   # one brand's, not the other's

    def test_the_menu_needs_a_brand_and_an_unknown_brand_is_an_error(self):
        import contextlib
        import io
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.run_cli("menu")
        self.assertEqual(self.run_cli("menu", "--brand", "harbour-bakes")[0], 1)


class TestAMix(ScriptsCase):
    def test_a_mix_uses_the_menus_spelling_and_refuses_what_is_not_on_it(self):
        self.assertEqual(MENU.parse_mix("Talking to Camera=3,  side by side=2, talking to camera=1"),
                         {"talking to camera": 4, "side by side": 2})
        for bad, why in (("vlog=2", "not a script type on the menu"), ("talking to camera", "a type and how many"),
                         ("side by side=0", "a type and how many"), ("", "at least one script type")):
            with self.assertRaises(ScriptsError) as cm:
                MENU.parse_mix(bad)
            self.assertIn(why, str(cm.exception))
        with self.assertRaises(ScriptsError) as cm:
            MENU.parse_mix("vlog=2")
        self.assertIn("ranked list", str(cm.exception))                           # it says what IS on the menu

    def test_a_batch_started_from_a_chosen_mix_records_it(self):
        code, out = self.run_cli("new-batch", *BAKERY_ARGS, "--name", BATCH, "--mix", "Talking to camera=1, side by side=1")
        self.assertEqual(code, 0)
        self.assertIn("1 talking to camera, 1 side by side (2 scripts)", out)
        self.assertEqual(M.load(self.bakery, BATCH)["mix"], {"talking to camera": 1, "side by side": 1})
        index = Path(self.bakery.path("Studio", "scripts", BATCH), "INDEX.md").read_text(encoding="utf-8")
        self.assertIn("The mix this batch was started from: 1 talking to camera, 1 side by side (2 scripts).", index)
        code, out = self.run_cli("status", *BAKERY_ARGS, "--batch", BATCH, "--json")
        self.assertEqual(json.loads(out)["mix"], {"talking to camera": 1, "side by side": 1})

    def test_a_batch_started_from_the_usual_takes_the_brands_saved_mix(self):
        brands.update("maple-and-main", {"scripts": {"usual_mix": "hands in frame=2, question and answer=1"}})
        code, out = self.run_cli("new-batch", *BAKERY_ARGS, "--name", BATCH, "--usual")
        self.assertEqual(code, 0)
        self.assertEqual(M.load(self.bakery, BATCH)["mix"], {"hands in frame": 2, "question and answer": 1})

    def test_the_usual_with_none_saved_is_refused_and_nothing_is_started(self):
        code, out = self.run_cli("new-batch", *BAKERY_ARGS, "--name", BATCH, "--usual")
        self.assertEqual(code, 1)
        self.assertIn("no usual mix saved yet", out)
        self.assertFalse(M.exists(self.bakery, BATCH))

    def test_a_mix_that_cannot_be_read_starts_nothing(self):
        for extra in (("--mix", "vlog=3"), ("--mix", "side by side=2", "--usual")):
            code, out = self.run_cli("new-batch", *BAKERY_ARGS, "--name", BATCH, *extra)
            self.assertEqual(code, 1, extra)
            self.assertFalse(os.path.exists(self.bakery.path("Studio", "scripts", BATCH)), extra)

    def test_a_saved_usual_mix_that_names_an_unknown_type_is_an_error_not_an_empty_mix(self):
        brands.update("maple-and-main", {"scripts": {"usual_mix": "vlog=3"}})
        code, out = self.run_cli("new-batch", *BAKERY_ARGS, "--name", BATCH, "--usual")
        self.assertEqual(code, 1)
        self.assertIn("not a script type on the menu", out)
        self.assertEqual(self.run_cli("menu", *BAKERY_ARGS)[0], 1)

    def test_every_pitch_in_a_mix_batch_names_a_type_and_its_whole_opening(self):
        self.run_cli("new-batch", *BAKERY_ARGS, "--name", BATCH, "--mix", "talking to camera=1, side by side=1")
        for pitch, why in ((self.pitch(), "must say which type"), (self.pitch(type="vlog"), "not a script type on the menu")):
            with self.assertRaises(ScriptsError) as cm:
                M.add_pitches(self.bakery, BATCH, [pitch])
            self.assertIn(why, str(cm.exception))
        self.assertEqual(M.load(self.bakery, BATCH)["scripts"], [])                # nothing was saved
        for field, why in (("opening_picture", "what is seen first"), ("picture_pattern", "which kind of picture"),
                           ("hook", "the words on screen"), ("hook_pattern", "which opening pattern")):
            with self.assertRaises(ScriptsError) as cm:
                M.add_pitches(self.bakery, BATCH, [self.pitch(type="side by side", **{**SEEN, field: " "})])
            self.assertIn(why, str(cm.exception))
        self.assertEqual(M.load(self.bakery, BATCH)["scripts"], [])                # nor from an opening not worked out
        added, _ = M.add_pitches(self.bakery, BATCH, [self.pitch(type="Side by Side", **SEEN)])
        self.assertEqual(added[0]["type"], "side by side")
        pitches = Path(self.bakery.path("Studio", "scripts", BATCH), "pitches.md")
        self.run_cli("index", *BAKERY_ARGS, "--batch", BATCH)

        code, out = self.run_cli("approve", *BAKERY_ARGS, "--batch", BATCH, "--all")
        self.assertEqual(code, 0)
        self.assertIn("The mix asks for 1 talking to camera and 0 are approved.", out)   # a note, and the approval stands
        self.assertNotIn("side by side and", out)
        self.assertIn("| side by side |", pitches.read_text(encoding="utf-8"))
        entry = M.load(self.bakery, BATCH)["scripts"][0]
        starter = B.parse(Path(P.file_in_batch(self.bakery, BATCH, entry["script_file"])).read_text(encoding="utf-8"))
        self.assertEqual(starter.header["format"], "side by side")                 # the type is already filled in
        for key in ("hook subject", "hook question", "last line"):
            self.assertIn(key, starter.header)
            self.assertFalse(B.is_filled(starter.header[key]))                      # and the three answers wait to be written

    def test_a_batch_with_no_mix_takes_pitches_as_before(self):
        self.batch_with()
        self.assertNotIn("mix", M.load(self.bakery, BATCH))
        self.assertEqual(M.load(self.bakery, BATCH)["scripts"][0]["type"], "")
        self.assertEqual(MENU.gaps(M.load(self.bakery, BATCH)), [])


class MixBatch(ScriptsCase):
    """One approved script in a batch started from the menu, which is what turns the stated checks on."""

    def setUp(self):
        super().setUp()
        self.run_cli("new-batch", *BAKERY_ARGS, "--name", BATCH, "--mix", "hands in frame=1")
        added, _ = M.add_pitches(self.bakery, BATCH, [self.pitch(type="hands in frame", **SEEN)])
        M.set_status(self.bakery, BATCH, [added[0]["id"]], "approved")

    def validate(self, text):
        self.write_script(text)
        return self.run_cli("validate", *BAKERY_ARGS, "--batch", BATCH)


class TestTheHookTest(MixBatch):
    def test_one_subject_and_one_question_stated_passes(self):
        self.assertEqual(V.check_script(stated_script(), self.bakery, batch=BATCH, script_id="01", stated=True)["findings"], [])
        code, out = self.validate(stated_script())
        self.assertEqual(code, 0)
        self.assertEqual(M.find(M.load(self.bakery, BATCH), "01")["status"], "validated")

    def test_an_opening_with_no_stated_subject_or_question_is_refused_and_the_message_says_where(self):
        code, out = self.validate(stated_script(stated=STATED.split("\n")[2] + "\n"))
        self.assertEqual(code, 1)
        self.assertIn("'01 Why a loaf comes out dense' is not ready: 2 thing(s) to fix.", out)    # the script
        self.assertIn("fix:  The opening: the header does not say what the opening's one subject is", out)   # the line
        self.assertIn("fix:  The opening: the header does not say which one question the opening raises", out)
        self.assertIn("A dense loaf is rarely the flour", out)                                    # and its words
        self.assertEqual(M.find(M.load(self.bakery, BATCH), "01")["status"], "draft")

    def test_a_placeholder_is_not_an_answer(self):
        todo = STATED.replace("a dense loaf", "TODO (the one thing the opening is about)")
        report = V.check_script(stated_script(stated=todo), self.bakery, stated=True)
        self.assertIn(("ERROR", "hook-test"), rules_of(report))
        self.assertIn("Hook subject", details_of(report, "hook-test"))

    def test_what_the_answer_says_is_a_note_for_a_person_never_a_refusal(self):
        elsewhere = V.check_script(stated_script(stated=STATED.replace("a dense loaf", "our Saturday class")),
                                   self.bakery, stated=True)
        self.assertEqual(rules_of(elsewhere), {("WARN", "hook-test")})
        self.assertIn("our Saturday class", details_of(elsewhere, "hook-test"))
        two = V.check_script(stated_script(stated=STATED.replace("what is it?", "what is it? And can I fix it?")),
                             self.bakery, stated=True)
        self.assertEqual(rules_of(two), {("WARN", "hook-test")})
        self.assertIn("holds 2 questions", details_of(two, "hook-test"))
        self.assertTrue(elsewhere["ok"] and two["ok"])

    def test_a_batch_from_before_the_menu_is_left_as_it_was(self):
        self.assertEqual(V.check_script(script(), self.bakery, batch=BATCH, script_id="01")["findings"], [])
        self.batch_with([self.pitch("Why a crust goes soft", "soft-crust")], batch="older batch")
        self.write_script(script(batch="older batch"), batch="older batch")
        self.assertEqual(self.run_cli("validate", *BAKERY_ARGS, "--batch", "older batch")[0], 0)


class TestTheLastLineRule(MixBatch):
    def test_a_last_line_with_no_stated_loop_is_refused_and_the_message_names_the_line(self):
        code, out = self.validate(stated_script(stated="\n".join(STATED.split("\n")[:2]) + "\n"))
        self.assertEqual(code, 1)
        self.assertIn("'01 Why a loaf comes out dense' is not ready: 1 thing(s) to fix.", out)
        self.assertIn("fix:  The last spoken line (the call to action): the header does not say how it loops back", out)
        self.assertIn("What does your dough do when you press it?", out)

    def test_the_last_spoken_line_is_whichever_line_is_really_said_last(self):
        no_ask = stated_script(stated="\n".join(STATED.split("\n")[:2]) + "\n", cta_kind="none", cta_say="")
        report = V.check_script(no_ask, self.bakery, stated=True)
        self.assertEqual(rules_of(report), {("ERROR", "last-line")})
        self.assertIn("The last spoken line (line 2)", details_of(report, "last-line"))

    def test_a_stated_loop_passes(self):
        self.assertNotIn(("ERROR", "last-line"), rules_of(V.check_script(stated_script(), self.bakery, stated=True)))
        self.assertEqual(self.validate(stated_script())[0], 0)


class TestTheLongLineFlag(MixBatch):
    def test_a_long_spoken_line_is_flagged_by_name_and_never_refused(self):
        self.assertEqual(len(LONG.split()), 21)
        code, out = self.validate(stated_script(line1=LONG))
        self.assertEqual(code, 0)                                                   # a flag, not a refusal
        self.assertIn("'01 Why a loaf comes out dense' passes every check", out)
        self.assertIn("note: Line 1: one sentence is 21 words. Over about 20 is hard to say in one breath.", out)
        self.assertEqual(M.find(M.load(self.bakery, BATCH), "01")["status"], "validated")

    def test_it_is_flagged_in_every_batch_with_or_without_a_mix(self):
        report = V.check_script(script(line1=LONG), self.bakery)
        self.assertEqual(rules_of(report), {("WARN", "long-line")})
        self.assertTrue(report["ok"])

    def test_a_line_of_twenty_words_or_fewer_is_not_flagged(self):
        twenty = " ".join(LONG.split()[:19]) + " back."
        self.assertEqual(len(twenty.split()), 20)
        self.assertEqual(V.check_script(script(line1=twenty), self.bakery)["findings"], [])

    def test_a_line_over_the_brands_own_cap_is_refused_once_not_flagged_as_well(self):
        over = LONG.replace("fills back.", "fills back in again.")
        self.assertEqual(len(over.split()), 23)
        report = V.check_script(script(line1=over), self.bakery)
        self.assertIn(("ERROR", "sentence-words"), rules_of(report))
        self.assertNotIn(("WARN", "long-line"), rules_of(report))


if __name__ == "__main__":
    import unittest
    unittest.main(verbosity=2)
