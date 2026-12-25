"""The channel check: every post on every linked account, and never "all clear" without having looked.

    python -m unittest tests.test_channels -v

Every brand, post and account in this file is invented.
"""
from __future__ import annotations

import contextlib
import io
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands, cli                                               # noqa: E402
from smf.posting import accounts as A                                     # noqa: E402
from smf.posting import channels as CH                                    # noqa: E402
from smf.posting import overview as O                                     # noqa: E402
from smf.posting.provider import ProviderError                            # noqa: E402
from tests.posting_fakes import SendCase, brand_answers, target           # noqa: E402
from tests.test_brands import BAKERY, CLINIC                              # noqa: E402

NOW = datetime(2030, 1, 10, 17, 0, tzinfo=timezone.utc)                   # noon at the bakery


def entry(pid, when, status="PUBLISHED", network="instagram", detail="", draft=False, text="Invented words."):
    return {"id": pid, "text": text, "publicationDate": {"dateTime": when}, "draft": draft,
            "providers": [{"network": n, "status": status, "detailedStatus": detail} for n in network.split(",")]}


class ChannelCase(SendCase):
    BAKERY_ANSWERS = brand_answers(BAKERY, targets=[target("person", "instagram", 101), target("company", "facebook", 102)])
    CLINIC_ANSWERS = brand_answers(CLINIC, targets=[target("person", "instagram", 555)])

    def setUp(self):
        SendCase.setUp(self)
        waits = mock.patch.object(CH, "PAUSE_SECONDS", 0)
        waits.start()
        self.addCleanup(waits.stop)
        for account, network in (("101", "instagram"), ("102", "facebook")):
            self.service.calendar[account] = [entry("%s-ok-%d" % (account, n), "2030-01-%02dT09:00:00" % (11 + n), "PENDING", network)
                                              for n in range(3)]

    def look(self, now=NOW):
        return CH.check(self.bakery, self.provider(False), now=now, sleep=lambda s: None)

    def kinds(self, result):
        return sorted((p["kind"], p["channel"]) for p in result["problems"])


class TestTheCheck(ChannelCase):
    def test_all_clear_needs_every_account_read_and_nothing_wrong(self):
        result = self.look()
        self.assertEqual((CH.code(result), result["problems"], result["could_not_read"]), (0, [], []))
        self.assertIn("all clear", CH.describe(result))
        self.assertEqual({(c["platform"], c["days_in_a_row"], c["last"]) for c in result["channels"]},
                         {("instagram", 3, "2030-01-13"), ("facebook", 3, "2030-01-13")})
        self.assertEqual(self.writes(), [])

    def test_each_kind_of_trouble_is_found_whoever_booked_the_post(self):
        self.service.calendar["101"] += [
            entry(1, "2030-01-05T09:00:00", "ERROR", detail="Login expired."),
            entry(2, "2030-01-06T09:00:00", "PENDING"),
            entry(3, "2030-01-07T09:00:00", "AWAITING_CONFIRMATION"),
            entry(4, "2030-01-08T09:00:00", "SOMETHING_NEW"),
            entry(5, "2030-01-09T09:00:00", "ERROR", network="pinterest"),
            entry(6, "2030-01-10T11:45:00", "PENDING"),                   # fifteen minutes late is not stuck
            entry(7, "2030-01-04T09:00:00", "PENDING", draft=True),
            entry(8, "2030-01-03T09:00:00", "PUBLISHED")]
        result = self.look()
        me = "instagram as 'person'"
        self.assertEqual(self.kinds(result), [("needs-confirmation", me), ("refused", me), ("refused", "pinterest (not linked here)"),
                                              ("stalled", me), ("unclear", me)])
        said = CH.describe(result)
        for words in ("Login expired.", "SOMETHING_NEW", "not booked by the Factory", "NEW"):
            self.assertIn(words, said)
        self.assertEqual(CH.code(result), 1)

    def test_nothing_tomorrow_is_said_for_each_connected_channel(self):
        self.service.calendar["101"] = [entry(1, "2030-01-14T09:00:00", "PENDING")]
        self.service.calendar["102"] = [entry(2, "2030-01-11T09:00:00", "ERROR", network="facebook")]   # refused is not booked
        result = self.look()
        empty = {p["channel"]: p["reason"] for p in result["problems"] if p["kind"] == "empty-tomorrow"}
        self.assertEqual(set(empty), {"instagram as 'person'", "facebook as 'company'"})
        self.assertIn("The next post is on 2030-01-14", empty["instagram as 'person'"])
        self.assertIn("Nothing is booked after that either", empty["facebook as 'company'"])

    def test_the_calendar_is_read_in_pieces_of_at_most_sixty_days(self):
        provider, asked = self.provider(False), []
        real = provider.calendar
        provider.calendar = lambda pbid, a, b, tz: asked.append((a, b)) or real(pbid, a, b, tz)
        CH.check(self.bakery, provider, now=NOW)
        self.assertGreater(len(asked), 2)
        self.assertLessEqual(max(datetime.fromisoformat(b) - datetime.fromisoformat(a) for a, b in asked), timedelta(days=60))


class TestNewAndKnown(ChannelCase):
    def test_only_new_trouble_is_marked_new_and_the_total_is_always_shown(self):
        self.service.calendar["101"].append(entry(1, "2030-01-05T09:00:00", "ERROR", detail="Login expired."))
        self.assertIn("1 thing(s) need a look, 1 of them new", CH.describe(self.look()))
        self.service.calendar["101"].append(entry(2, "2030-01-06T09:00:00", "ERROR", detail="Login expired."))
        second = self.look()
        self.assertIn("2 thing(s) need a look, 1 of them new", CH.describe(second))
        self.assertIn("1 NEW", CH.describe(second))
        self.assertIn("0 of them new", CH.describe(self.look()))
        self.assertEqual(CH.code(second), 1)

    def test_trouble_on_an_account_that_was_unreadable_for_a_day_is_not_new_again(self):
        self.service.calendar["101"].append(entry(1, "2030-01-05T09:00:00", "ERROR"))
        self.look()
        self.service.calendar_is_down = True
        self.look()
        self.service.calendar_is_down = False
        self.assertEqual([p["new"] for p in self.look()["problems"]], [False])

    def test_the_last_result_is_saved_with_its_time_and_shown_by_where_am_i(self):
        self.service.calendar["101"].append(entry(1, "2030-01-05T09:00:00", "ERROR"))
        self.look()
        saved = CH.last_result(self.bakery)
        self.assertEqual((saved["checked_local"], len(saved["problems"])), ("2030-01-10 12:00", 1))
        self.assertIn("2030-01-10 12:00", " ".join(O.overview(self.bakery, now=NOW)["warnings"]))

    def test_a_damaged_memory_never_hides_the_result(self):
        self.service.calendar["101"].append(entry(1, "2030-01-05T09:00:00", "ERROR"))
        self.look()
        path = Path(CH.state_file(self.bakery).path)
        path.write_text("{ torn", encoding="utf-8")
        result = self.look()
        self.assertEqual([p["new"] for p in result["problems"]], [True])
        self.assertIn("could not be saved", CH.describe(result))
        self.assertEqual(path.read_text(encoding="utf-8"), "{ torn")


class TestCouldNotLook(ChannelCase):
    def one_account_down(self, kind="rejected"):
        provider = self.provider(False)
        real, self.tries = provider.calendar, 0

        def calendar(pbid, a, b, tz):
            if pbid == 101:
                self.tries += 1
                raise ProviderError("The service had a problem.", kind)
            return real(pbid, a, b, tz)
        provider.calendar = calendar
        return provider

    def test_the_account_is_named_and_the_answer_is_never_all_clear(self):
        result = CH.check(self.bakery, self.one_account_down(), now=NOW, sleep=lambda s: None)
        said = CH.describe(result)
        self.assertEqual(CH.code(result), 3)
        self.assertIn("UNKNOWN  instagram as 'person'", said)
        self.assertNotIn("all clear", said)
        self.assertEqual([c["platform"] for c in result["channels"]], ["facebook"])      # nothing is claimed about the other
        self.assertEqual(self.tries, 1)

    def test_a_connection_that_drops_is_tried_again_before_giving_up(self):
        waits = []
        CH.check(self.bakery, self.one_account_down("network"), now=NOW, sleep=waits.append)
        self.assertEqual((self.tries, len(waits)), (3, 2))

    def test_a_post_with_no_readable_time_is_not_passed_over(self):
        self.service.calendar["101"].append(entry(1, "sometime", "ERROR"))
        self.assertEqual(CH.code(self.look()), 3)


class TestTheCommand(ChannelCase):
    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(A, "open_provider", lambda b, **kw: self.provider(False)), \
                mock.patch.object(CH.time, "sleep"):
            code = cli.main(["channels"] + list(args))
        return code, out.getvalue()

    def test_all_covers_every_brand_and_the_worst_answer_decides(self):
        for account, network, brand in (("101", "instagram", self.bakery), ("102", "facebook", self.bakery),
                                        ("555", "instagram", self.clinic)):
            today = datetime.now(ZoneInfo(brand.timezone)).date()            # the brand's day, not this computer's
            soon = [(today + timedelta(days=n)).isoformat() + "T09:00:00" for n in (1, 2)]
            self.service.calendar[account] = [entry(n, when, "PENDING", network) for n, when in enumerate(soon, 1)]
        code, said = self.run_cli("--all")
        self.assertEqual(code, 0, said)
        self.assertIn("Maple & Main", said)
        self.assertIn("Stride Physio", said)
        self.service.calendar_is_down = True
        code, said = self.run_cli("--all")
        self.assertEqual(code, 3)
        self.assertNotIn("all clear", said)

    def test_a_missing_key_is_could_not_look(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(
                A, "open_provider", side_effect=ProviderError("Posting is not set up yet.", "not-configured")):
            self.assertEqual(cli.main(["channels", "--brand", "maple-and-main"]), 3)
        self.assertIn("could NOT be checked", out.getvalue())

    def test_a_brand_that_posts_by_hand_is_told_there_is_nothing_to_check(self):
        brands.update(self.bakery.id, {"accounts": {"provider": "none"}})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["channels", "--brand", self.bakery.id])
        self.assertEqual(code, 3)                                         # nothing was looked at, so never "fine"
        self.assertIn("posts by hand, with no scheduling service, so there is nothing to check", out.getvalue())
        self.assertNotIn("could NOT", out.getvalue())
        self.assertNotIn("No brand here", out.getvalue())

    def test_by_itself_it_shows_new_trouble_once_and_says_when_it_could_not_look(self):
        shown = []
        with mock.patch.object(CH.notify, "show", lambda title, text: shown.append(text)):
            self.run_cli("--all")                                         # a person asked: no notice
            self.assertEqual(shown, [])
            Path(CH.state_file(self.bakery).path).unlink()
            Path(CH.state_file(self.clinic).path).unlink()
            self.service.calendar["101"].append(entry(1, (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%dT09:00:00"),
                                                      "ERROR"))
            self.run_cli("--all", "--service")
            self.assertEqual(len(shown), 1)
            for words in ("Maple & Main", "1 post(s) refused", "nothing booked tomorrow", "Stride Physio"):
                self.assertIn(words, shown[0])
            self.run_cli("--all", "--service")                            # nothing is new
            self.assertEqual(len(shown), 1)
            self.service.calendar_is_down = True
            self.run_cli("--all", "--service")
            self.assertIn("could not be looked at", shown[1])
        self.assertEqual(self.writes(), [])


if __name__ == "__main__":
    unittest.main()
