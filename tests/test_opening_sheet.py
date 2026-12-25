"""The sheet of example first lines: a trial that is off by default, never stops a batch and never oversells itself.

    python -m unittest tests.test_opening_sheet -v
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands                                        # noqa: E402
from smf.scripts import manifest as M                         # noqa: E402
from smf.scripts import opening_sheet as OS                   # noqa: E402
from smf.scripts import validate as V                         # noqa: E402
from smf.studio import craft_library                          # noqa: E402
from tests.test_scripts import BATCH, ScriptsCase, script     # noqa: E402

ARGS = ("--brand", "maple-and-main")
SAVED = "A cold oven is rarely the baker's fault."
NEARLY = "A cold oven is rarely the baker's mistake."


class SheetCase(ScriptsCase):
    def turn(self, on):
        self.bakery = brands.update("maple-and-main", {"scripts": {"hook_sheet": on}})

    def save_hook(self, text=SAVED, title="Hook: not what you blame"):
        craft_library.add_text(title, text, by="A baking friend")

    def filmed(self, batch, n, numbers, **pitch):
        """A batch of n written scripts with numbers. numbers(i) and pitch values may depend on i."""
        self.batch_with([self.pitch("%s subject %d" % (batch, i), "%s-%d" % (batch, i),
                                    **{k: v(i) if callable(v) else v for k, v in pitch.items()}) for i in range(n)], batch=batch)
        for i in range(n):
            sid = "%02d" % (i + 1)
            self.write_script(script(batch=batch, sid=sid, say="Loaf %s of %s is flat." % (sid, batch)), batch=batch, sid=sid)
        M.record_numbers(self.bakery, batch, {"%02d" % (i + 1): numbers(i) for i in range(n)})


class TestOff(SheetCase):
    def test_off_is_the_default_and_says_so_without_failing(self):
        for state in (None, False):
            if state is not None:
                self.turn(state)
            with mock.patch.object(OS, "sheet_text", side_effect=AssertionError("looked while off")):
                code, out = self.run_cli("hooks", *ARGS, "--about", "a dense loaf")
            self.assertEqual(code, 0)
            self.assertIn("off for Maple & Main Bakery", out)

    def test_off_changes_nothing_in_a_pitch_a_check_or_an_audit(self):
        self.save_hook()
        with mock.patch.object(craft_library, "hooks", side_effect=AssertionError("looked while off")), \
                mock.patch.object(OS, "posted", side_effect=AssertionError("looked while off")):
            entry = self.batch_with([self.pitch(hook_sheet=True)])[0]
            self.assertNotIn("hook_sheet", entry)
            report = V.check_script(script(say=SAVED), self.bakery)
            self.assertNotIn("borrowed-opening", {f.rule for f in report["findings"]})
            code, out = self.run_cli("audit", *ARGS, "--batch", BATCH)
            self.assertEqual(code, 0)
            self.assertNotIn("sheet", out)

    def test_the_setting_is_true_or_false_and_keeps_the_usual_mix(self):
        brands.update("maple-and-main", {"scripts": {"usual_mix": "talk=2"}})
        self.turn(True)
        self.assertEqual(self.bakery.data["scripts"], {"usual_mix": "talk=2", "hook_sheet": True})
        with self.assertRaises(brands.BrandError):
            self.turn("yes")


class TestTheSheet(SheetCase):
    def setUp(self):
        super().setUp()
        self.turn(True)

    def test_every_spoken_shape_in_the_playbook_is_read(self):
        found = OS.shapes()
        self.assertEqual(len(found), 10)
        self.assertEqual(found[1]["shape"], "The belief corrected")
        self.assertTrue(found[1]["line"].startswith("You do not need a mixer"))
        self.assertTrue(all(s["frame"] and s["line"] for s in found))

    def test_with_nothing_saved_it_is_short_and_not_padded(self):
        found, notes = OS.examples(self.bakery, "a dense loaf")
        self.assertEqual(len(found), OS.EACH)
        self.assertTrue(all("made-up example" in r["source"] for r in found))
        self.assertIn("None of Maple & Main Bakery's own scripts has results", " ".join(notes))

    def test_all_three_places_say_where_and_which_shape_and_no_more_than_six(self):
        self.save_hook("One.\nTwo.")
        self.save_hook("Three.", "hook: the odd one out")
        self.save_hook("A whole talk about endings.", "How to write hooks")           # a guide, not a saved first line
        self.filmed("may", 5, lambda i: {"views": 1000 + i, "held_3s": 60}, hook_pattern=lambda i: "shape %d" % i)
        found, _notes = OS.examples(self.bakery, "a dense loaf")
        self.assertEqual(len(found), 6)
        self.assertEqual(len({r["shape"].lower() for r in found}), 6)
        code, out = self.run_cli("hooks", *ARGS, "--about", "a dense loaf")
        self.assertEqual((code, out), (0, self.run_cli("hooks", *ARGS, "--about", "A dense  loaf")[1].replace("A dense  loaf", "a dense loaf")))
        for words in ("Shape: the odd one out", "saved in the library: A baking friend", "in the batch 'may'",
                      "60 percent still watching at three seconds", "usual is 1002 views", "playbooks/hooks.md"):
            self.assertIn(words, out)
        self.assertNotIn("whole talk", out)

    def test_a_few_results_are_called_too_few(self):
        self.filmed("may", 2, lambda i: {"views": 900}, hook_pattern="a question")
        found, notes = OS.examples(self.bakery, "a dense loaf")
        self.assertIn("Loaf", found[0]["line"])
        self.assertIn("Only 2 of Maple & Main Bakery's own scripts have views saved: too few to mean anything", " ".join(notes))

    def test_damaged_files_are_named_and_never_stop_it(self):
        self.filmed("may", 1, lambda i: {"views": 900}, hook_pattern="a question")
        Path(self.bakery.path("Studio", "scripts", "may", "manifest.json")).write_text("{ nope", encoding="utf-8")
        with mock.patch.object(craft_library, "own_sources", side_effect=OSError("gone")):
            code, out = self.run_cli("hooks", *ARGS, "--about", "a dense loaf")
            report = V.check_script(script(), self.bakery)
        self.assertEqual(code, 0)
        self.assertIn("The batch 'may' was left out", out)
        self.assertIn("The library could not be read", out)
        self.assertIn("playbooks/hooks.md", out)
        self.assertTrue(report["ok"])                                       # said, and never a block
        self.assertIn("was not compared", " ".join(report["warnings"]))

    def test_a_copied_first_line_is_a_warning_and_a_borrowed_shape_is_not(self):
        self.save_hook()
        for say, caught in ((SAVED, True), (NEARLY, True), (NEARLY + " Here is why.", True),
                            ("A dense loaf is rarely the flour. It is the proof.", False)):
            report = V.check_script(script(say=say), self.bakery)
            self.assertEqual("borrowed-opening" in {f.rule for f in report["findings"]}, caught, say)
            self.assertFalse(any("borrowed" in e for e in report["errors"]))


class TestDoesItHelp(SheetCase):
    def setUp(self):
        super().setUp()
        self.turn(True)

    def test_a_few_scripts_are_too_early_to_tell(self):
        self.filmed("may", 6, lambda i: {"views": 9000 if i % 2 else 100}, hook_sheet=lambda i: bool(i % 2))
        code, out = self.run_cli("audit", *ARGS, "--batch", "may")
        self.assertEqual(code, 0)
        self.assertIn("The opening sheet: too early to tell. In batches that hold both kinds, 3 script(s) written with it "
                      "and 3 without", out)

    def test_batches_of_one_kind_never_count(self):
        self.filmed("may", 14, lambda i: {"views": 9000 + i}, hook_sheet=True)
        self.filmed("june", 14, lambda i: {"views": 100 + i})
        self.assertIn("too early to tell. In batches that hold both kinds, 0 script(s)", OS.verdict(self.bakery))

    def test_a_real_gap_is_named_and_a_lucky_one_is_not(self):
        self.filmed("may", 24, lambda i: {"views": 100, "held_3s": (60 if i % 2 else 40) + i % 5}, hook_sheet=lambda i: bool(i % 2))
        said = OS.verdict(self.bakery)
        self.assertIn("scripts written with it did better. By percent still watching at three seconds", said)
        M.record_numbers(self.bakery, "may", {"%02d" % (i + 1): {"held_3s": 40 + (i * 7) % 24} for i in range(24)})
        self.assertIn("no clear difference", OS.verdict(self.bakery))


if __name__ == "__main__":
    unittest.main(verbosity=2)
