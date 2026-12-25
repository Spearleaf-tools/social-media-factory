"""One job this computer starts by itself: off by default, shown first, held by one computer.

    python -m unittest tests.test_timers -v

Nothing here touches the real LaunchAgents folder or runs launchctl or schtasks: every test hands in
its own folders and a stand-in that only remembers what it was asked to run.
"""
from __future__ import annotations

import contextlib
import io
import os
import plistlib
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands, cli, keys, timers as T                            # noqa: E402
from tests.posting_fakes import SendCase                                  # noqa: E402

NS = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"


class FakeSystem(object):
    """Remembers the jobs it was given, the way the real programs do."""

    def __init__(self):
        self.asked, self.jobs, self.refuse = [], set(), False

    def __call__(self, command):
        self.asked.append(command)
        what = command[1]
        name = command[command.index("/TN") + 1] if "/TN" in command else os.path.basename(command[-1]).replace(".plist", "")
        if what in ("bootstrap", "/Create"):
            if self.refuse:
                return 5, "Input/output error"
            self.jobs.add(name)
            return 0, ""
        if what in ("bootout", "/Delete"):
            self.jobs.discard(name)
            return 0, ""
        return (0 if name in self.jobs else 1), ""


class TimerCase(SendCase):
    def setUp(self):
        SendCase.setUp(self)
        for p in (mock.patch.object(keys, "KEYS_FILE", os.path.join(self.tmp.name, "keys.env")),
                  mock.patch.object(T.subprocess, "run", side_effect=AssertionError("a test tried to run a real program")),
                  mock.patch.object(T.time, "sleep")):
            p.start()
            self.addCleanup(p.stop)
        self.system = FakeSystem()
        self.pc = self.computer("mac-one")

    def computer(self, name, system="Darwin", runner=None):
        home = os.path.join(self.tmp.name, name)
        return T.Computer(system=system, runner=runner or self.system, agents_dir=os.path.join(home, "agents"),
                          jobs_dir=os.path.join(home, "jobs"), name=name, user="501", python="/invented/python", computer_id=name)

    def files(self, pc=None):
        pc = pc or self.pc
        return sorted(os.listdir(pc.agents_dir)) if os.path.isdir(pc.agents_dir) else []

    def note(self, brand=None):
        return T._notes(brand or self.bakery).read()["jobs"].get("channels")


class TestAdding(TimerCase):
    def test_a_preview_shows_everything_and_changes_nothing(self):
        said = "\n".join(T.add("channels", None, "08:30", pc=self.pc))
        for words in ("every day at 08:30", "channels --all", "Maple & Main", "Stride Physio", self.pc.agents_dir, "--confirm"):
            self.assertIn(words, said)
        self.assertEqual((self.files(), os.path.exists(self.pc.jobs_dir), self.note(), self.system.jobs), ([], False, None, set()))

    def test_a_daily_job_on_a_mac(self):
        T.add("channels", None, "08:30", confirm=True, pc=self.pc)
        job = plistlib.loads(Path(self.pc.agents_dir, self.files()[0]).read_bytes())
        self.assertEqual(job["StartCalendarInterval"], {"Hour": 8, "Minute": 30})
        self.assertEqual(job["ProgramArguments"][0], "/invented/python")
        self.assertEqual(job["ProgramArguments"][-2:], ["--all", "--service"])
        self.assertNotIn("KeepAlive", job)
        self.assertNotIn("EnvironmentVariables", job)                     # nowhere for a key to be
        self.assertEqual((self.note()["computer"], self.note(self.clinic)["when"]), ("mac-one", "08:30"))
        self.assertIn(["launchctl", "bootstrap", "gui/501", os.path.join(self.pc.agents_dir, self.files()[0])], self.system.asked)

    def test_a_job_that_keeps_running_on_a_mac(self):
        T.add("channels", self.bakery.id, None, confirm=True, pc=self.pc)
        job = plistlib.loads(Path(self.pc.agents_dir, self.files()[0]).read_bytes())
        self.assertEqual((job["KeepAlive"], job["RunAtLoad"], "StartCalendarInterval" in job), (True, True, False))
        self.assertEqual(job["ProgramArguments"][-2:], [self.bakery.id, "--service"])
        self.assertIsNone(self.note(self.clinic))

    def test_both_kinds_on_windows(self):
        pc = self.computer("pc-one", "Windows")
        T.add("channels", None, "08:30", confirm=True, pc=pc)
        root = ET.fromstring(Path(pc.jobs_dir, "channels-all.xml").read_bytes())
        self.assertTrue(root.find(".//%sStartBoundary" % NS).text.endswith("T08:30:00"))
        self.assertIn("channels --all", root.find(".//%sArguments" % NS).text)
        self.assertEqual(root.find(".//%sRunLevel" % NS).text, "LeastPrivilege")
        T.remove("channels", None, confirm=True, pc=pc)
        self.assertEqual((self.system.jobs, os.listdir(pc.jobs_dir)), (set(), []))
        T.add("channels", None, None, confirm=True, pc=pc)
        root = ET.fromstring(Path(pc.jobs_dir, "channels-all.xml").read_bytes())
        self.assertIsNotNone(root.find(".//%sLogonTrigger" % NS))
        self.assertIsNotNone(root.find(".//%sRestartOnFailure" % NS))
        self.assertIn("/Run", [c[1] for c in self.system.asked])

    def test_only_what_is_on_the_list_may_run(self):
        for verb in ("schedule", "shorts", "promote", "nonsense"):
            with self.assertRaises(T.TimerError):
                T.add(verb, None, "08:30", confirm=True, pc=self.pc)
        for at in ("8:30", "24:00", "08:30; echo", ""):
            with self.assertRaises(T.TimerError):
                T.add("channels", None, at, confirm=True, pc=self.pc)
        with self.assertRaises(brands.BrandError):
            T.add("channels", "no-such-brand", "08:30", confirm=True, pc=self.pc)
        with self.assertRaises(T.TimerError):
            T.add("channels", None, "08:30", confirm=True, pc=self.computer("other", "Linux"))
        self.assertEqual(self.system.jobs, set())

    def test_a_refusal_by_the_computer_leaves_nothing_behind(self):
        self.system.refuse = True
        with self.assertRaises(T.TimerError) as cm:
            T.add("channels", None, "08:30", confirm=True, pc=self.pc)
        self.assertIn("nothing will run by itself", str(cm.exception))
        self.assertEqual((self.files(), self.note()), ([], None))

    def test_changing_the_time_leaves_one_job(self):
        T.add("channels", None, "08:30", confirm=True, pc=self.pc)
        T.add("channels", None, "07:15", confirm=True, pc=self.pc)
        self.assertEqual((len(self.files()), len(self.system.jobs), self.note()["when"]), (1, 1, "07:15"))

    def test_it_says_when_the_key_is_somewhere_a_job_cannot_see(self):
        self.assertIn("NOT work yet", "\n".join(T.add("channels", None, "08:30", pc=self.pc)))
        Path(keys.KEYS_FILE).write_text("METRICOOL_USER_TOKEN=invented-value\nMETRICOOL_USER_ID=42\n", encoding="utf-8")
        said = "\n".join(T.add("channels", None, "08:30", pc=self.pc))
        self.assertNotIn("NOT work yet", said)
        self.assertNotIn("invented-value", said)


class TestOneComputerHoldsIt(TimerCase):
    def test_a_second_computer_refuses_and_the_first_can_turn_it_off(self):
        T.add("channels", None, "08:30", confirm=True, pc=self.pc)
        second = self.computer("mac-two", runner=FakeSystem())
        for call in (lambda: T.add("channels", None, "09:00", confirm=True, pc=second),
                     lambda: T.remove("channels", None, confirm=True, pc=second)):
            with self.assertRaises(T.TimerError) as cm:
                call()
            self.assertIn("mac-one", str(cm.exception))
        self.assertIn("mac-one", "\n".join(T.show("channels", None, pc=second)))
        T.remove("channels", None, pc=self.pc)                            # a preview
        self.assertEqual((len(self.files()), len(self.system.jobs)), (1, 1))
        T.remove("channels", None, confirm=True, pc=self.pc)
        self.assertEqual((self.files(), self.system.jobs, self.note()), ([], set(), None))
        T.add("channels", None, "09:00", confirm=True, pc=second)
        self.assertEqual(self.note()["computer"], "mac-two")

    def test_a_computer_that_is_gone_can_be_forgotten_on_purpose(self):
        T.add("channels", None, "08:30", confirm=True, pc=self.pc)
        second = self.computer("mac-two", runner=FakeSystem())
        T.remove("channels", None, other_computer_is_gone=True, pc=second)                # a preview
        self.assertEqual(self.note()["computer"], "mac-one")
        T.remove("channels", None, confirm=True, other_computer_is_gone=True, pc=second)
        self.assertIsNone(self.note())

    def test_one_brand_and_every_brand_cannot_both_be_on(self):
        T.add("channels", self.bakery.id, "08:30", confirm=True, pc=self.pc)
        with self.assertRaises(T.TimerError):
            T.add("channels", None, "08:30", confirm=True, pc=self.pc)

    def test_show_says_so_when_the_job_was_taken_away_behind_its_back(self):
        T.add("channels", None, "08:30", confirm=True, pc=self.pc)
        os.unlink(os.path.join(self.pc.agents_dir, self.files()[0]))
        self.assertIn("NOT running", "\n".join(T.show("channels", None, pc=self.pc)))

    def test_a_damaged_brand_never_keeps_a_job_on(self):
        T.add("channels", None, "08:30", confirm=True, pc=self.pc)
        other = next(b for b in brands.list_brands() if b != self.bakery.id)
        master = os.path.join(brands.CLIENT_DIR, other, brands.MASTER)
        with open(master, encoding="utf-8") as f:
            good = f.read()
        with open(master, "w", encoding="utf-8") as f:
            f.write("{ not finished")
        with self.assertRaises(brands.BrandError):                        # not running here: it cannot be sure who has it
            T.remove("channels", None, confirm=True, pc=self.computer("mac-two", runner=FakeSystem()))
        said = "\n".join(T.remove("channels", None, confirm=True, pc=self.pc))
        self.assertIn("Turned off", said)
        self.assertIn(other, said)
        self.assertEqual((self.files(), self.system.jobs, self.note()), ([], set(), None))
        with open(master, "w", encoding="utf-8") as f:
            f.write(good)
        T.remove("channels", None, confirm=True, pc=self.pc)              # once repaired, the leftover note goes too
        self.assertIsNone(self.note(brands.load(other)))

    def test_a_job_that_will_not_stop_is_still_on_record(self):
        T.add("channels", None, "08:30", confirm=True, pc=self.pc)
        self.pc.run = lambda command: (0, "")                             # nothing ever goes away
        with self.assertRaises(T.TimerError):
            T.remove("channels", None, confirm=True, pc=self.pc)
        self.assertEqual((len(self.files()), self.note()["computer"]), (1, "mac-one"))


class TestTheOption(TimerCase):
    def test_the_daily_option_reaches_the_helper_and_previews(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(T, "Computer", lambda: self.pc):
            self.assertEqual(cli.main(["channels", "--all", "--daily", "08:30"]), 0)
            self.assertEqual(cli.main(["channels", "--all", "--daily", "show"]), 0)
            self.assertEqual(cli.main(["channels", "--all", "--daily", "off"]), 0)
            self.assertEqual(cli.main(["channels", "--all", "--daily", "noonish"]), 1)
        self.assertIn("Nothing was added", out.getvalue())
        self.assertEqual(self.system.jobs, set())


if __name__ == "__main__":
    unittest.main()
