"""The filming sheet: only approved words go on it, nothing stale or unfinished is printed, and takes are proposals.

    python -m unittest tests.test_shoot -v

The made-up bakery only; no network, no browser, no media.
"""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands                                                    # noqa: E402
from smf.scripts import brief as B                                        # noqa: E402
from smf.scripts import manifest as M                                     # noqa: E402
from smf.scripts import paths as P                                        # noqa: E402
from smf.shoot import cli, sheet, takes                                   # noqa: E402
from smf.video import motion_script as MS                                 # noqa: E402

BATCH = "week 1"
OPENING = """# %(title)s

- Format: %(style)s + one point

## Opening

Promise: why loaves come out dense
On screen: Dense loaf?
Show: Ava holds up a flat loaf.
Say: %(first)s

## Line 1

Style: %(second_style)s
Say: %(second)s
Show: Ava leans on the cold bench.
Editor: The dough waits at a bus stop.

## Call to action

Kind: none

## To shoot this

- %(prop)s
"""
# id: what differs, and how far it got: "yes" approved words, "checked" no yes yet
SCRIPTS = {
    "01": dict(title="Cold bench", style="talk", second_style="talk", prop="One flat loaf",
               first="Most dense loaves are simply underproofed.",
               second="The kitchen is cold and the dough never gets there.", state="yes"),
    "02": dict(title="Lid on the tub", style="prop or place", second_style="prop or place", prop="one flat loaf.",
               first="This is the tub our dough sleeps in overnight.",
               second="Lift the lid and look for bubbles on the side.", state="yes"),
    "03": dict(title="Not approved", style="talk", second_style="talk", prop="A spoon",
               first="Nobody has agreed these words yet.", second="So they stay off the page.", state="checked"),
    "04": dict(title="Has a blank", style="talk", second_style="talk", prop="A scale",
               first="Our bread costs [insert price] a loaf.", second="Come and see us.", state="yes"),
    "05": dict(title="Words changed", style="talk", second_style="talk", prop="A cloth",
               first="These words were agreed once.", second="Then somebody changed them.", state="changed"),
}


class ShootCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="shoot é ")
        self.addCleanup(tmp.cleanup)
        shutil.copytree(ROOT / "Client" / "maple-and-main", Path(tmp.name) / "maple-and-main")
        self.addCleanup(setattr, brands, "CLIENT_DIR", brands.CLIENT_DIR)
        brands.CLIENT_DIR = tmp.name
        self.brand = brands.load("maple-and-main")
        p = mock.patch.object(sheet, "pdf", return_value="not installed")
        p.start()
        self.addCleanup(p.stop)
        M.create_batch(self.brand, BATCH)
        M.add_pitches(self.brand, BATCH, [{"title": s["title"], "job": "trust", "speaker": "person",
                                           "source_ref": "said at the counter",
                                           "take": "Watch the dough, not the clock.", "take_ref": "Brand/voice-samples.md"} for s in SCRIPTS.values()])
        M.set_status(self.brand, BATCH, list(SCRIPTS), "approved")
        for sid, spec in SCRIPTS.items():
            self.write(sid, OPENING % spec)

    def path(self, sid):
        entry = M.find(M.load(self.brand, BATCH), sid)
        return Path(P.file_in_batch(self.brand, BATCH, entry["script_file"]))

    def write(self, sid, text):
        """Put a script where a passing check (and a person's yes) would have left it."""
        self.path(sid).write_text(text, encoding="utf-8")
        state = SCRIPTS[sid]["state"]

        def change(data):
            entry = M.find(data, sid)
            sha = B.text_sha(text)
            entry.update(status="validated", checked_sha=sha)
            if state != "checked":
                entry["words_yes"] = {"sha": sha}
        M.update(self.brand, BATCH, change)
        if state == "changed":
            self.path(sid).write_text(text.replace("once", "twice"), encoding="utf-8")

    def run_cli(self, *args, code=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            got = cli.cli_shoot([args[0], "--brand", "maple-and-main", *args[1:]])
        self.assertEqual(got, code, out.getvalue())
        return out.getvalue()

    def make(self, *more):
        said = self.run_cli("make", "--date", "2026-12-24", *more)
        return said, Path(self.brand.path("Studio", "shoots", "2026-12-24", cli.SHEET)).read_text(encoding="utf-8")


class TestMake(ShootCase):
    def test_only_approved_whole_scripts_are_on_it_and_the_rest_are_named(self):
        said, page = self.make()
        self.assertIn("On the sheet (2)", said)
        for sid, why in (("03", "nobody has said yes"), ("04", "still has a blank"), ("05", "checking again")):
            self.assertRegex(said, "week 1/%s .*%s" % (sid, why))
            self.assertNotIn(SCRIPTS[sid]["title"], page)
        self.assertIn("Thursday 24 December 2026", page)
        self.assertLess(page.index(">FILM<"), page.index(">EDIT<"))
        self.assertLess(page.index(">EDIT<"), page.index(">POST<"))
        self.assertIn("not written yet", page)
        self.assertNotIn("unverified", page)                       # that is said to the builder, not printed

    def test_a_stage_direction_is_not_a_blank(self):
        for blank in ("[insert price]", "[your town]", "[ add your name ]", "TODO", "____", "{price}"):
            self.assertTrue(sheet._BLANK.search(blank), blank)
        for direction in ("[hold up your cup]", "[pause]", "[look at your hands]"):
            self.assertIsNone(sheet._BLANK.search(direction), direction)

    def test_a_direction_only_where_the_person_does_more_than_talk(self):
        _said, page = self.make()
        film = page[:page.index(">EDIT<")]
        self.assertEqual(film.count('<span class="do">Ava leans on the cold bench.'), 1)    # the prop script only
        self.assertEqual(film.count("Ava holds up a flat loaf."), 1)
        self.assertNotIn("bus stop", film)                                                  # the editor's, not theirs
        self.assertEqual(film.count("<li><label>"), 1, "the same prop asked for twice is gathered once")

    def test_a_planned_picture_is_printed_only_while_it_matches_the_words(self):
        MS.start(self.brand, BATCH, "01")
        plan_file = Path(MS.plan_path(self.brand, BATCH, "01"))
        plan = json.loads(plan_file.read_text(encoding="utf-8"))
        for row in plan["pictures"]:
            if row["part"] == "line-1":
                row.update(layout="over", way="crossed-out", look="flat-shapes", film="The cold window, close")
        plan_file.write_text(json.dumps(plan), encoding="utf-8")
        with mock.patch.object(MS, "check", return_value={"problems": [], "notes": []}):
            self.assertIn("The cold window, close", self.make()[1])
            SCRIPTS["01"]["state"] = "yes"
            self.write("01", (OPENING % SCRIPTS["01"]).replace("never gets there", "never rises"))
            said, page = self.make()
        self.assertNotIn("The cold window", page)
        self.assertIn("out of date or unfinished for Line 1", said)

    def test_preview_saves_nothing_and_an_empty_day_makes_no_sheet(self):
        self.run_cli("make", "--date", "2026-12-24", "--preview")
        said = self.run_cli("make", "--date", "2026-12-24", "--scripts", "week 1/03", "week 1/09", code=1)
        self.assertIn("there is no such script", said)
        self.assertFalse(Path(self.brand.path("Studio", "shoots")).exists())
        self.run_cli("make", "--date", "Thursday", code=1)
        self.run_cli("make", "--date", "2026-12-24", "--name", "../x", code=1)


class TestAfterFilming(ShootCase):
    def test_filmed_goes_into_the_same_record_the_scripts_command_reads(self):
        self.make()
        self.run_cli("filmed", "--batch", BATCH, "--scripts", "1")
        self.assertEqual(M.find(M.load(self.brand, BATCH), "01")["status"], "recorded")
        self.assertIn("1 of 2 filmed", self.run_cli("status"))
        self.run_cli("filmed", "--scripts", "week 1/03", code=1)                  # never without a yes to the words
        self.assertEqual(M.find(M.load(self.brand, BATCH), "03")["status"], "validated")

    def test_status_says_when_a_sheet_no_longer_matches(self):
        self.make()
        self.path("02").write_text(OPENING % dict(SCRIPTS["02"], second="New words."), encoding="utf-8")
        self.assertIn("do not film from it: week 1/02", self.run_cli("status"))

    def test_takes_are_proposed_and_nothing_is_marked(self):
        videos, _out, _notes = sheet.gather(self.brand)
        one, two = SCRIPTS["01"], SCRIPTS["02"]
        said = [one["first"], one["second"], "Okay.", one["first"], two["first"],
                "Shall we stop for a coffee and a bun now."]
        found = takes.propose([{"start": i * 10.0, "end": i * 10.0 + 8, "text": t} for i, t in enumerate(said)], videos)
        self.assertEqual([f["video"] and f["video"]["id"] for f in found], ["01", "01", "02", None])
        self.assertEqual((found[0]["start"], found[0]["end"], found[0]["lines"]), (0.0, 18.0, [1, 2]))
        self.assertEqual(M.find(M.load(self.brand, BATCH), "01")["status"], "validated")


if __name__ == "__main__":
    unittest.main(verbosity=2)
