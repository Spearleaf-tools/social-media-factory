"""One job this computer starts by itself: off by default, shown first, held by one computer.

    python -m unittest tests.test_timers -v

Nothing here touches the real LaunchAgents folder or runs launchctl or schtasks: every test hands in
its own folders and a stand-in that only remembers what it was asked to run.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import plistlib
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands, cli, keys, timers as T                            # noqa: E402
from smf.board_all import appicon                                         # noqa: E402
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
        if "/TN" not in command and what == "/Query":
            return 0, "".join('"\\%s","N/A","Ready"\n' % job for job in sorted(self.jobs))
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
        self.assertEqual((self.system.jobs, os.listdir(pc.jobs_dir)), (set(), ["channels-all.off"]))
        T.add("channels", None, None, confirm=True, pc=pc)
        root = ET.fromstring(Path(pc.jobs_dir, "channels-all.xml").read_bytes())
        self.assertIsNotNone(root.find(".//%sLogonTrigger" % NS))
        self.assertIsNotNone(root.find(".//%sRestartOnFailure" % NS))
        self.assertIn("/Run", [c[1] for c in self.system.asked])

    def test_a_computer_is_the_same_computer_in_every_run(self):
        said = (0, '    "IOPlatformUUID" = "AAAA-1111"\n')
        with mock.patch.object(T, "_run", return_value=said) as asked:
            with mock.patch.object(T.uuid, "getnode", side_effect=[0xbb07c053819d, 0xc5eab04bb881]):     # made up, each time anew
                self.assertEqual(T.Computer(system="Darwin").id, T.Computer(system="Darwin").id)
            asked.reset_mock()
            with mock.patch.object(T.uuid, "getnode", return_value=0xa483e7000001):                      # a real one is used as before
                self.assertEqual(T._machine("Darwin"), str(0xa483e7000001))
            self.assertFalse(asked.called)

    def test_every_computer_may_keep_its_own_page_open(self):
        two = self.computer("mac-two", runner=FakeSystem())
        for pc in (self.pc, two):
            T.add("boards", None, None, confirm=True, pc=pc)
            self.assertTrue(T.is_on("boards", pc))
        self.assertIn("on mac-one", T.show("boards", pc=self.pc)[0])
        self.assertIn("on mac-two", T.show("boards", pc=two)[0])
        T.remove("boards", confirm=True, pc=two)
        self.assertEqual((T.is_on("boards", two), T.is_on("boards", self.pc)), (False, True))
        self.assertIn("on mac-one", T.show("boards", pc=self.pc)[0])

    def test_a_note_from_before_each_computer_had_its_own_still_counts_here_and_only_here(self):
        T.add("boards", None, None, confirm=True, pc=self.pc)
        for brand in (self.bakery, self.clinic):
            with T._notes(brand).edit() as data:
                data["jobs"] = {"boards": data["jobs"].popitem()[1]}
        self.assertIn("all the time", T.show("boards", pc=self.pc)[0])
        self.assertTrue(T.show("boards", pc=self.computer("mac-two"))[0].endswith(": off."))
        T.remove("boards", confirm=True, pc=self.pc)
        self.assertEqual(T._notes(self.bakery).read()["jobs"], {})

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


class TestAComputerThatDoesNotAnswer(TimerCase):
    def test_no_answer_is_never_called_off_or_not_running(self):
        for system in ("Windows", "Darwin"):
            pc = self.computer("one-" + system, system)
            T.add("channels", None, "08:30", confirm=True, pc=pc)
            jobs = set(self.system.jobs)
            pc.run = lambda command: (None, "TimeoutExpired")
            with self.assertRaises(T.TimerError) as cm:
                T.remove("channels", None, confirm=True, pc=pc)
            self.assertIn("did not answer", str(cm.exception))
            self.assertIsNotNone(self.note(), "the record of a job that may still be on is kept")
            if system == "Windows":
                self.assertIn("not known whether it runs", "\n".join(T.show("channels", None, pc=pc)))
                with self.assertRaises(T.TimerError):
                    T.add("channels", None, "09:00", confirm=True, pc=pc)
            pc.run = self.system
            self.assertEqual(self.system.jobs, jobs)
            T.remove("channels", None, confirm=True, pc=pc)
            self.assertEqual((self.system.jobs, self.note()), (set(), None))

    def test_a_job_windows_refuses_to_delete_is_still_on_record(self):
        pc = self.computer("pc-one", "Windows")
        T.add("channels", None, "08:30", confirm=True, pc=pc)
        pc.run = lambda command: (1, "ERROR: Access is denied.") if "/Delete" in command else self.system(command)
        with self.assertRaises(T.TimerError):
            T.remove("channels", None, confirm=True, pc=pc)
        self.assertIsNotNone(self.note())

    def test_the_real_runner_tells_no_answer_from_a_no(self):
        with mock.patch.object(T.subprocess, "run", side_effect=T.subprocess.TimeoutExpired("x", 60)):
            self.assertEqual(T._run(["x"])[0], None)


class TestAfterAnUpdate(TimerCase):
    """An update is a new folder with the brands copied into it. The job still starts the old one."""

    def updated(self, system="Darwin", old_note=False):
        """The same computer, asked by a copy of the Factory in a new folder."""
        before = self.computer("one", system)
        old = tempfile.mkdtemp()                                         # plain letters: Windows may misspell an accent
        self.addCleanup(shutil.rmtree, old, ignore_errors=True)
        with mock.patch.object(T.bootstrap, "ROOT", old):
            T.add("channels", None, "08:30", confirm=True, pc=before)
        if old_note:                                                      # a note written before 2.2.0 names no label
            for b in brands.list_brands():
                notes = T._notes(brands.load(b))
                with notes.edit() as data:
                    del data["jobs"]["channels"]["label"]
                theirs = Path(old, "Client", b, "_state", T.NOTE_FILE)
                theirs.parent.mkdir(parents=True, exist_ok=True)
                theirs.write_text(Path(notes.path).read_text(encoding="utf-8"), encoding="utf-8")
        after = self.computer("one", system)
        after.jobs_dir = os.path.join(self.tmp.name, "new", "jobs")
        return after, old

    def test_the_old_job_is_shown_and_turned_off_for_real(self):
        for system in ("Darwin", "Windows"):
            for old_note in (False, True):
                with self.subTest((system, old_note)):
                    pc, old = self.updated(system, old_note)
                    if system == "Windows":
                        ask = self.system
                        pc.run = lambda command: (0, "<WorkingDirectory>%s</WorkingDirectory>" % old) if "/XML" in command \
                            and "/Query" in command else ask(command)
                    said = "\n".join(T.show("channels", None, pc=pc))
                    self.assertIn("runs from the Factory's earlier folder", said)
                    self.assertNotIn("NOT running", said)
                    self.assertIn("Turned off", "\n".join(T.remove("channels", None, confirm=True, pc=pc)))
                    self.assertEqual((self.system.jobs, self.note()), (set(), None))
                    self.assertEqual(self.files(pc), [])

    def test_turning_it_on_in_the_new_folder_leaves_one_job(self):
        pc, _old = self.updated()
        self.assertIn("takes the place", "\n".join(T.add("channels", None, "08:30", pc=pc)))
        T.add("channels", None, "08:30", confirm=True, pc=pc)
        self.assertEqual((len(self.system.jobs), len(self.files(pc))), (1, 1))
        self.assertEqual(plistlib.loads(Path(pc.agents_dir, self.files(pc)[0]).read_bytes())["WorkingDirectory"], T.bootstrap.ROOT)
        self.assertNotIn("But", "\n".join(T.show("channels", None, pc=pc)))

    def test_a_folder_that_is_gone_or_moved_is_said(self):
        pc, old = self.updated()
        os.rmdir(old)
        self.assertIn("no longer there, so it is NOT running", "\n".join(T.show("channels", None, pc=pc)))
        T.remove("channels", None, confirm=True, pc=pc)
        T.add("channels", None, "08:30", confirm=True, pc=pc)
        with mock.patch.object(T.bootstrap, "ROOT", os.path.join(self.tmp.name, "moved")):         # its own job, folder renamed
            with open(T._record_path(pc, "channels-all"), encoding="utf-8") as f:
                record = json.load(f)
            record["command"][1] = os.path.join(self.tmp.name, "gone", "factory.py")
            Path(T._record_path(pc, "channels-all")).write_text(json.dumps(record), encoding="utf-8")
            self.assertIn("no longer there", "\n".join(T.show("channels", None, pc=pc)))
            T.add("channels", None, "08:30", confirm=True, pc=pc)
        self.assertEqual(len(self.system.jobs), 1)

    def test_the_app_icon_of_the_earlier_folder_is_not_called_nothing(self):
        folder, state = os.path.join(self.tmp.name, "Apps"), os.path.join(self.tmp.name, "state")
        app = os.path.join(folder, appicon.NAME + ".app")
        os.makedirs(app)
        self.assertIn("did not make it, so it was left alone", appicon.remove(True, state, "Darwin", folder)[0])
        self.assertTrue(os.path.isdir(app))
        os.rmdir(app)
        self.assertIn("nothing to remove", appicon.remove(True, state, "Darwin", folder)[0])

    def test_the_job_of_a_folder_that_is_not_there_is_never_turned_off_without_naming_it(self):
        # A note from before 2.2.0 has no label, and the folder may only be on a drive that is not plugged in.
        pc, old = self.updated(old_note=True)
        shutil.rmtree(old)
        for confirm in (False, True):
            if confirm:
                self.assertIn(old, "\n".join(T.add("channels", None, "08:30", pc=pc)))
            said = "\n".join(T.remove("channels", None, confirm=confirm, pc=pc))
            self.assertIn("a Factory folder that is not there now: " + old, said)
            self.assertIn("drive that is not plugged in", said)
            self.assertEqual(len(self.system.jobs), 0 if confirm else 1)

    def test_the_job_of_another_copy_with_its_own_brands_is_left_alone(self):
        pc, old = self.updated(old_note=True)
        for b in brands.list_brands():                                    # that folder's note is another one
            theirs = Path(old, "Client", b, "_state", T.NOTE_FILE)
            theirs.write_text(theirs.read_text(encoding="utf-8").replace("added_at\": \"20", "added_at\": \"19"), encoding="utf-8")
        self.assertIn("NOT running", "\n".join(T.show("channels", None, pc=pc)))
        self.assertIn("Another Factory folder on this computer still runs", "\n".join(T.remove("channels", None, confirm=True, pc=pc)))
        self.assertEqual(len(self.system.jobs), 1)


class TestABrandAddedLater(TimerCase):
    def test_the_job_for_every_brand_covers_it_and_no_second_one_is_added(self):
        T.add("channels", None, "08:30", confirm=True, pc=self.pc)
        with T._notes(self.clinic).edit() as data:                        # as a brand made after that day: no note of its own
            del data["jobs"]["channels"]
        said = "\n".join(T.show("channels", self.clinic.id, pc=self.pc))
        self.assertIn("every day at 08:30", said)
        self.assertIn("the job for every brand", said)
        self.assertNotIn("off", said)
        with self.assertRaises(T.TimerError) as cm:
            T.add("channels", self.clinic.id, "09:00", confirm=True, pc=self.pc)
        self.assertIn("already covered", str(cm.exception))
        with self.assertRaises(T.TimerError) as cm:
            T.remove("channels", self.clinic.id, confirm=True, pc=self.pc)
        self.assertIn("part of the automatic job for every brand", str(cm.exception))
        self.assertEqual(len(self.system.jobs), 1)
        T.add("channels", None, "07:15", confirm=True, pc=self.pc)         # the time of the main one can still change
        self.assertEqual((len(self.system.jobs), self.note(self.clinic)["when"]), (1, "07:15"))
        T.remove("channels", None, confirm=True, pc=self.pc)
        self.assertIn("off", "\n".join(T.show("channels", self.clinic.id, pc=self.pc)))


    def test_another_computers_job_says_nothing_about_a_brand_that_is_only_here(self):
        T.add("channels", None, "08:30", confirm=True, pc=self.computer("mac-two", runner=FakeSystem()))
        with T._notes(self.clinic).edit() as data:                        # the bakery is shared with it, the clinic is not
            del data["jobs"]["channels"]
        self.assertEqual(T.show("channels", self.clinic.id, pc=self.pc), ["Stride Physio: off."])
        T.add("channels", self.clinic.id, "09:00", confirm=True, pc=self.pc)
        self.assertEqual((len(self.system.jobs), self.note(self.clinic)["computer"]), (1, "mac-one"))
        T.remove("channels", self.clinic.id, confirm=True, pc=self.pc)
        self.assertEqual((len(self.system.jobs), self.note()["computer"]), (0, "mac-two"))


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
