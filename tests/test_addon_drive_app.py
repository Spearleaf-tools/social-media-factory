"""Opening the Google Drive app again when it has stopped. The app, the clock and the notices are pretended:
nothing here looks at, opens or quits a real program.

    python -m unittest tests.test_addon_drive_app -v
"""
from __future__ import annotations

import contextlib
import io
import unittest
from unittest import mock

from smf import cli, timers as T
from smf.addons import deliver as DV
from smf.addons import drive_app as DA
from tests.test_timers import TimerCase

FOLDER = "/invented/CloudStorage/GoogleDrive-maple/Shared drives/Clients/Maple"


class DriveCase(TimerCase):
    def setUp(self):
        TimerCase.setUp(self)
        self.folders = {self.bakery.id: FOLDER}
        self.running, self.starts, self.opened, self.shown, self.gone = True, True, 0, [], False
        for where, name, value in (
                (DV, "saved_folder", lambda brand: self.folders.get(brand.id)), (DV, "_app_running", lambda _f: self.running),
                (DA, "_open_app", self.open_it), (DA.time, "sleep", lambda _s: None),
                (DA.SF, "ask", lambda _job: {"ok": not self.gone}),
                (DA.notify, "show", lambda _title, text: self.shown.append(text)), (T, "Computer", lambda: self.pc)):
            p = mock.patch.object(where, name, value)
            p.start()
            self.addCleanup(p.stop)

    def open_it(self):
        self.opened += 1
        self.running = self.starts

    def watch(self, rounds):
        with contextlib.redirect_stdout(io.StringIO()):
            DA.watch(rounds=rounds)

    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["deliver"] + list(args))
        return code, out.getvalue()


class TestWatching(DriveCase):
    def test_a_running_app_is_left_alone(self):
        self.watch(3)
        self.assertEqual((self.opened, self.shown), (0, []))

    def test_a_stopped_app_is_opened_and_said_each_time_it_happens(self):
        for times in (1, 2):
            self.running = False
            self.watch(2)
            self.assertEqual((self.opened, len(self.shown)), (times, times))
        self.assertIn("open again", self.shown[0])

    def test_trouble_it_cannot_fix_is_said_once_and_tried_every_time(self):
        self.running = self.starts = False
        self.watch(3)
        self.assertEqual((self.opened, len(self.shown)), (3, 1))
        self.assertIn("NOT going online", self.shown[0])

    def test_not_seeing_is_not_the_same_as_fine(self):
        self.running = None
        self.watch(1)
        self.assertEqual(self.opened, 0)
        self.assertIn("Could not see", self.shown[0])
        self.running, self.gone = True, True
        self.watch(1)
        self.assertIn("signed out", self.shown[1])

    def test_someone_who_does_not_deliver_through_drive_is_left_alone(self):
        self.running = False
        for folders in ({}, {self.bakery.id: "/invented/Dropbox/Maple"}):
            self.folders = folders
            self.watch(1)
            code, said = self.run_cli("watch", "--all", "--always", "on", "--confirm")
            self.assertEqual((code, self.system.jobs), (1, set()), said)
        self.assertEqual((self.opened, self.shown), (0, []))


class TestTheJob(DriveCase):
    def test_on_shows_first_then_adds_and_off_takes_it_away(self):
        code, said = self.run_cli("watch", "--all", "--always", "on")
        self.assertEqual((code, self.system.jobs), (0, set()))
        self.assertIn("deliver --all --service", said)
        self.assertEqual(self.run_cli("watch", "--all", "--always", "on", "--confirm")[0], 0)
        self.assertEqual(len(self.system.jobs), 1)
        self.assertIn("all the time", self.run_cli("watch", "--all", "--always", "show")[1])
        self.assertEqual(self.run_cli("watch", "--all", "--always", "off", "--confirm")[0], 0)
        self.assertEqual(self.system.jobs, set())

    def test_the_command_the_job_runs_starts_the_watching(self):
        with mock.patch.object(DA, "watch") as watch:
            self.assertEqual(self.run_cli("--brand", self.bakery.id, "--service")[0], 0)
        watch.assert_called_once_with(self.bakery.id)
        self.assertEqual(self.run_cli("watch", "--always", "on")[0], 2)
        self.assertEqual(self.run_cli("watch", "--all")[0], 2)


if __name__ == "__main__":
    unittest.main()
