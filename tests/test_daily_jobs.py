"""The daily save of post numbers, and the notice a job shows on the screen. Every brand, account and number is
invented; no notice is really shown and no job is really added.

    python -m unittest tests.test_daily_jobs -v
"""
from __future__ import annotations

import base64
import contextlib
import io
import subprocess
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

from smf import cli, notify, timers as T
from smf.posting import accounts as A
from smf.posting import daily as D
from smf.posting import results as R
from smf.posting.provider import ProviderError
from tests.posting_fakes import brand_answers, target
from tests.test_brands import BAKERY, CLINIC
from tests.test_timers import TimerCase

TURN_ON = D.turn_on                                  # the real one; the shared test base puts a stand-in in its place


class NumbersCase(TimerCase):
    BAKERY_ANSWERS = brand_answers(BAKERY, targets=[target("person", "tiktok", 101), target("company", "tiktok", 102)])
    CLINIC_ANSWERS = brand_answers(CLINIC, targets=[target("person", "tiktok", 555)])

    def setUp(self):
        TimerCase.setUp(self)
        up = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%dT09:00:00")
        for account in ("101", "102", "555"):
            self.service.results[(account, "tiktok")] = [{"videoId": "v" + account, "createTime": up, "viewCount": 10}]
        self.shown, self.down = [], set()

    def open(self, brand, **asked):
        self.assertEqual(asked, {"allow_writes": False})
        provider = self.provider(False)
        real = provider.metrics

        def metrics(account, *more):
            if account in self.down:
                raise ProviderError("The service had a problem.", "server")
            return real(account, *more)
        provider.metrics = metrics
        return provider

    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(A, "open_provider", self.open), \
                mock.patch.object(D.time, "sleep"), \
                mock.patch.object(D.notify, "show", lambda title, text: self.shown.append(text)), \
                mock.patch.object(T, "Computer", lambda: self.pc):
            code = cli.main(["results"] + list(args))
        return code, out.getvalue()

    def rows(self, brand):
        return len(R.load_archive(brand)[0])


class TestDailyNumbers(NumbersCase):
    def test_every_brand_is_saved_once_a_day_and_nothing_is_written_to_the_service(self):
        for _twice in range(2):
            code, said = self.run_cli("--all", "--service")
            self.assertEqual((code, self.rows(self.bakery), self.rows(self.clinic)), (0, 2, 1), said)
        self.assertEqual((self.shown, self.writes()), ([], []))

    def test_an_account_that_gives_nothing_is_said_and_the_rest_is_still_saved(self):
        self.down = {102}
        code, said = self.run_cli("--all", "--service")
        self.assertEqual((code, self.rows(self.bakery), self.rows(self.clinic)), (3, 1, 1))
        self.assertIn("Could not fetch: tiktok as 'company'", said)
        self.assertEqual(len(self.shown), 1)
        self.assertIn(self.bakery.id, self.shown[0])
        self.assertNotIn(self.clinic.id, self.shown[0])
        self.assertEqual(self.run_cli("--all")[0], 3)                     # a person asked: they read it, no notice
        self.assertEqual(len(self.shown), 1)

    def test_no_key_and_no_service_are_never_called_fine(self):
        self.open = mock.Mock(side_effect=ProviderError("Posting is not set up yet.", "not-configured"))
        code, said = self.run_cli("--brand", self.bakery.id, "--service")
        self.assertEqual((code, len(self.shown)), (3, 1))
        self.assertIn("could NOT be saved", said)
        with mock.patch.object(A, "provider_name", lambda brand: "none"):
            self.assertEqual(self.run_cli("--all", "--service")[0], 3)
        self.assertEqual(len(self.shown), 2)

    def test_the_daily_option_adds_a_job_only_after_confirm(self):
        code, said = self.run_cli("--all", "--daily", "07:30")
        self.assertEqual((code, self.system.jobs), (0, set()))
        self.assertIn("results --all --service", said)
        self.assertEqual(self.run_cli("--all", "--daily", "07:30", "--confirm")[0], 0)
        self.assertEqual(len(self.system.jobs), 1)
        self.assertEqual(self.run_cli("--all", "--daily", "off", "--confirm")[0], 0)
        self.assertEqual((self.system.jobs, self.rows(self.bakery)), (set(), 0))


class TestTheMorningPull(NumbersCase):
    """It comes on by itself with the first connected account, and only then."""

    def setUp(self):
        NumbersCase.setUp(self)
        self.write_keys("METRICOOL_USER_TOKEN=invented\nMETRICOOL_USER_ID=1\n")

    def write_keys(self, text):
        with open(T.keys.KEYS_FILE, "w", encoding="utf-8") as f:
            f.write(text)

    def turn_on(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            TURN_ON(self.pc)
        return out.getvalue()

    def test_it_comes_on_once_and_says_so(self):
        self.assertIn("It only reads", self.turn_on())
        self.assertEqual(len(self.system.jobs), 2)
        self.assertEqual((self.turn_on(), len(self.system.jobs)), ("", 2))

    def test_a_person_who_turned_it_off_is_not_overruled(self):
        self.turn_on()
        for verb in ("results", "channels"):
            T.remove(verb, confirm=True, pc=self.pc)
        self.assertEqual((self.turn_on(), self.system.jobs), ("", set()))
        T.add("results", None, "09:00", confirm=True, pc=self.pc)               # their own yes counts again
        self.assertFalse(T.os.path.exists(T._turned_off(self.pc, "results-all")))

    def test_without_a_key_a_job_can_see_nothing_is_added_and_it_says_why(self):
        self.write_keys("")
        self.assertIn("not in the keys file", self.turn_on())
        self.assertEqual(self.system.jobs, set())

    def test_doppler_counts_when_the_keys_file_turns_it_on(self):
        self.write_keys("FACTORY_USE_DOPPLER=1\n")
        both = {"METRICOOL_USER_TOKEN": "invented", "METRICOOL_USER_ID": "1"}
        with mock.patch.object(T.keys, "_from_doppler", lambda: both):
            self.turn_on()
        self.assertEqual(len(self.system.jobs), 2)

    def test_nobody_connected_means_no_job_and_no_daily_alarm(self):
        with mock.patch.object(A, "provider_name", lambda brand: "none"):
            self.assertEqual((self.turn_on(), self.system.jobs), ("", set()))
        with mock.patch.object(type(self.clinic), "targets", lambda brand, connected_only=False: []):
            self.assertEqual(self.turn_on(), "")
            self.assertIsNone(D._save(self.clinic.id, True))

    def test_connecting_an_account_fetches_at_once_and_turns_it_on(self):
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(A, "open_provider", self.open), \
                mock.patch.object(D, "turn_on") as on:
            D.first_pull(self.bakery.id)
        self.assertEqual((self.rows(self.bakery), self.rows(self.clinic), on.call_count, self.writes()), (2, 0, 1, []))


class TestTheNotice(unittest.TestCase):
    def show(self, system, code=0):
        asked = []

        def runner(command, **_how):
            asked.append(command)
            return SimpleNamespace(returncode=code)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ok = notify.show("Check", self.WORDS, system, runner)
        return ok, asked, out.getvalue()

    WORDS = "Mia's \"best\" bakery: $(date) \u2019; 2 post(s) refused"

    def test_the_words_never_become_part_of_the_script(self):
        ok, asked, _said = self.show("Darwin")
        self.assertTrue(ok)
        self.assertEqual(asked[0][-2:], ["Check", self.WORDS])
        ok, asked, _said = self.show("Windows")
        self.assertTrue(ok)
        self.assertNotIn("bakery", asked[0][-1])
        self.assertIn(base64.b64encode(self.WORDS.encode("utf-8")).decode("ascii"), asked[0][-1])

    def test_a_computer_that_cannot_show_it_still_gets_the_words_in_the_log(self):
        for system, code in (("Darwin", 1), ("Linux", 0)):
            ok, _asked, said = self.show(system, code)
            self.assertFalse(ok)
            self.assertIn("2 post(s) refused", said)
            self.assertIn("only written here", said)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(notify.show("Check", "words", "Darwin", mock.Mock(side_effect=subprocess.TimeoutExpired("x", 1))))


if __name__ == "__main__":
    unittest.main()
