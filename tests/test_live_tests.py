"""The list of things still to be tested on something real: every command and file it names exists, the order
holds, and results are written down by a person, kept, and never made by code. Nothing here goes online.

    python -m unittest tests.test_live_tests -v
"""
from __future__ import annotations

import contextlib
import io
import re
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import cli, live_tests as L, timers                     # noqa: E402

COMMAND = re.compile(r"factory\.py ([a-z][a-z-]*)([^\n`]*)")
OPTION = re.compile(r"(?<![\w-])(--[a-z][a-z-]*)")
BRAND = "maple-and-main"


def _has_packages():
    try:
        import PIL              # noqa: F401
        return True
    except ImportError:
        return False


def texts(value):
    if isinstance(value, dict):
        value = list(value.values())
    return [t for v in value for t in texts(v)] if isinstance(value, list) else [str(value)]


def run(*args):
    """(exit code, everything printed), the way the person's AI runs it."""
    said = io.StringIO()
    with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
        try:
            code = cli.main(list(args))
        except SystemExit as e:
            code = e.code
    return code, said.getvalue()


class TheList(unittest.TestCase):
    def setUp(self):
        self.data = L.load()
        self.items = self.data["items"]

    def test_every_item_is_complete(self):
        self.assertEqual(len({i["id"] for i in self.items}), len(self.items))
        for i in self.items:
            with self.subTest(i["id"]):
                for part in ("name", "why", "needs", "cost", "changes", "steps", "pass", "undo"):
                    self.assertTrue(i[part])
                self.assertIn(i["scope"], ("brand", "computer"))
                self.assertTrue(i["if_fails"]["say"] and i["if_fails"]["look"])
                self.assertTrue(any("person" in s for s in i["steps"]), "nobody looks at the result")
                for s in i["steps"]:
                    self.assertEqual(("person" in s) + ("ai" in s), 1)

    def test_what_the_public_can_see_comes_first_and_jobs_come_last(self):
        self.assertEqual([g["id"] for g in self.data["groups"]], ["public", "youtube", "tools", "addons", "jobs"])
        order = {g["id"]: n for n, g in enumerate(self.data["groups"])}
        places = [order[i["group"]] for i in self.items]
        self.assertEqual(places, sorted(places))
        self.assertEqual(set(places), set(order.values()))

    def test_every_job_the_factory_offers_has_one_item_that_asks_about_a_second_place(self):
        jobs = [i for i in self.items if i["group"] == "jobs"]
        self.assertEqual(sorted(i["job"] for i in jobs), sorted(timers.JOBS))
        for i in jobs:
            if not timers.JOBS[i["job"]].get("each"):           # one that every computer may hold has no second place
                self.assertIn("Never in two places", i["steps"][0]["person"])
            self.assertIn(" off --confirm", i["undo"])

    def test_every_named_file_exists(self):
        for i in self.items:
            for path in i["if_fails"]["look"]:
                self.assertTrue((ROOT / path).is_file(), "%s names %s" % (i["id"], path))

    def test_a_preview_always_comes_before_the_real_thing(self):
        checked = 0
        for i in self.items:
            if i["id"] == "deleted-in-metricool":
                continue                                # its preview is the step that must be refused, checked below
            before = []
            for s in i["steps"]:
                command = s.get("run", "")
                if "--confirm" in command:
                    checked += 1
                    self.assertIn(command.replace(" --confirm", ""), before, i["id"])
                before.append(command)
        self.assertGreater(checked, 15)

    def test_the_deleted_post_is_asked_about_before_it_is_recorded(self):
        steps = [s.get("run", "") for i in self.items if i["id"] == "deleted-in-metricool" for s in i["steps"]]
        self.assertEqual(steps[2], steps[0] + " --confirm")

    @unittest.skipUnless(_has_packages(), "needs the Social Media Factory's own packages (python factory.py setup)")
    def test_every_command_uses_a_real_verb_and_real_options(self):
        looked_at, wrong, pages = 0, [], {}
        for i in self.items:
            for verb, rest in (m.groups() for t in texts(i) for m in COMMAND.finditer(t)):
                if verb not in cli.VERBS:
                    wrong.append("%s: there is no command %s" % (i["id"], verb))
                    continue
                first = rest.split()[:1]
                action = first if first and re.fullmatch(r"[a-z][a-z-]*", first[0]) else []
                asked = (verb, *action)
                if asked not in pages:
                    pages[asked] = run(*asked, "--help")[1] + (run(verb, "--help")[1] if action else "")
                for word in action + OPTION.findall(rest):
                    looked_at += 1
                    if not re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(word), pages[asked]):
                        wrong.append("%s: %s has no %s" % (i["id"], " ".join(asked), word))
        self.assertGreater(looked_at, 100)
        self.assertEqual(wrong, [])


class WritingItDown(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log = Path(folder.name) / "live-tests.jsonl"
        offline = AssertionError("this command must never go online or start a program")
        for patch in (mock.patch.object(L, "LOG", str(self.log)),
                      mock.patch.object(socket.socket, "connect", side_effect=offline),
                      mock.patch.object(subprocess, "Popen", side_effect=offline)):
            patch.start()
            self.addCleanup(patch.stop)

    def live(self, *args, brand=BRAND):
        return run("live-tests", "--brand", brand, *args)

    def standing(self, item_id, brand):
        item = next(i for i in L.load()["items"] if i["id"] == item_id)
        return L.standing(item, brand, L.state.read_lines(str(self.log))[0])

    def test_nothing_is_passed_until_somebody_says_so(self):
        code, said = self.live()
        self.assertEqual(code, 0)
        self.assertIn("%d not tested, 0 passed, 0 failed, 0 skipped" % len(L.load()["items"]), said)
        self.assertIn("Next: Read your real calendar", said)
        for item in L.load()["items"]:
            code, said = self.live(item["id"])
            self.assertEqual(code, 0)
            self.assertIn("Where it stands: not tested", said)
        self.assertFalse(self.log.exists(), "looking at a test wrote a result")

    def test_one_test_in_full_is_for_this_brand_and_marks_the_live_step(self):
        said = self.live("book-one-post")[1]
        self.assertIn("ONLY AFTER THEIR YES TO THIS ONE: factory.py schedule --brand maple-and-main", said)
        self.assertNotIn("<id>", said)
        for words in ("What it costs", "What it changes", "It passed when", "To undo it", "Look first in"):
            self.assertIn(words, said)

    def test_a_pass_after_a_failure_keeps_the_failure(self):
        self.assertEqual(self.live("book-one-post", "--record", "failed", "--note", "the picture was missing")[0], 0)
        first = self.log.read_bytes()
        self.assertIn("[failed] Book one real post", self.live()[1])
        self.assertEqual(self.live("book-one-post", "--record", "passed", "--note", "all there, 09:00")[0], 0)
        self.assertTrue(self.log.read_bytes().startswith(first))
        said = self.live("book-one-post")[1]
        self.assertIn("Where it stands: passed", said)
        self.assertLess(said.index("the picture was missing"), said.index("all there, 09:00"))

    def test_an_unknown_test_or_half_a_result_is_refused(self):
        for args in (("no-such-test",), ("no-such-test", "--record", "passed", "--note", "fine"),
                     ("book-one-post", "--record", "passed"), ("book-one-post", "--record", "great", "--note", "x"),
                     ("--record", "passed", "--note", "all of them"), ("book-one-post", "--note", "looks fine"),
                     ("book-one-post", "read-calendar", "--record", "passed", "--note", "both")):
            code, said = self.live(*args)
            self.assertEqual(code, 2, args)
            self.assertIn("Nothing was written down", said)
        self.assertNotEqual(self.live(brand="no-such-brand")[0], 0)
        self.assertNotEqual(run("live-tests")[0], 0)
        self.assertFalse(self.log.exists())

    def test_a_brand_result_stays_with_the_brand_and_a_computer_result_does_not(self):
        self.live("book-one-post", "--record", "passed", "--note", "there")
        self.live("job-boards", "--record", "passed", "--note", "back after a restart")
        self.assertEqual(self.standing("book-one-post", BRAND), "passed")
        self.assertEqual(self.standing("book-one-post", "another-bakery"), "not tested")
        self.assertEqual(self.standing("job-boards", "another-bakery"), "passed")

    def test_a_damaged_line_is_said_out_loud_and_kept(self):
        self.log.write_text("{half a line\n", encoding="utf-8")
        self.assertIn("1 line(s) in the record of results could not be read", self.live()[1])
        self.live("job-boards", "--record", "skipped", "--note", "not wanted")
        self.assertTrue(self.log.read_text(encoding="utf-8").startswith("{half a line\n"))

    def test_results_are_kept_where_git_never_looks(self):
        self.assertEqual(Path(L.__file__).resolve().parent.parent / ".factory", Path(L.bootstrap.STATE_DIR).resolve())
        self.assertIn(".factory/", (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines())


if __name__ == "__main__":
    unittest.main(verbosity=2)
