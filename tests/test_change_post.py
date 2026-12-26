"""Taking a booked post back, and moving one: a delete nobody is sure about never frees a post to be
sent again, only the exact booking on this brand's own account is ever removed, nothing happens
without a yes, and a move can never leave a post booked twice.

    python -m unittest tests.test_change_post -v

Every account, id, post and answer in here is invented. Nothing talks to a real service.
"""
from __future__ import annotations

import io
import json
import os
import sys
import time
import unittest
import urllib.error
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands                                                    # noqa: E402
from smf.posting import accounts as A                                     # noqa: E402
from smf.posting import change as CH                                      # noqa: E402
from smf.posting import hand_posted as H                                  # noqa: E402
from smf.posting import overview as O                                     # noqa: E402
from smf.posting import results as R                                      # noqa: E402
from smf.posting import send as SEND                                      # noqa: E402
from smf.posting import shorts as SH                                      # noqa: E402
from smf.posting import state as S                                        # noqa: E402
from smf.posting.ledger import NOT_FOUND_AFTER_SECONDS, Ledger, standing  # noqa: E402
from smf.studio import export as X                                        # noqa: E402
from smf.studio import posts as P                                         # noqa: E402
from smf.studio.review import store as RS                                 # noqa: E402
from tests import test_promote, test_shorts                               # noqa: E402
from tests.posting_fakes import SendCase, approve_batch, http_error, statuses, target         # noqa: E402
from tests.test_send_safety import MovingClock                            # noqa: E402

TIMED_OUT = urllib.error.URLError("timed out")
NEW = "2030-01-08 09:00"


def later():
    return time.time() + NOT_FOUND_AFTER_SECONDS + 60


class Changes(object):
    """What every case here needs, whichever fixtures it is built on."""

    def fresh(self):
        self.tearDown()
        self.setUp()

    def age(self, seconds=3600):
        """Let time pass in the posting record, so its last change was a while ago."""
        path = Path(Ledger(self.bakery).path)
        data = json.loads(path.read_text(encoding="utf-8"))
        for op in data["operations"].values():
            for k in ("reserved_at_ts", "updated_at_ts"):
                if k in op:
                    op[k] -= seconds
        path.write_text(json.dumps(data), encoding="utf-8")

    def change(self, post_id="p1", confirm=True, day=None, provider=None, **kw):
        picked = CH.booked(self.bakery, day=day) if day else CH._find(self.bakery, post_id)
        rows = CH.change_posts(self.bakery, provider or self.provider(confirm), picked, confirm, **kw)
        return rows if day else rows[0]

    def check_results(self, now=None):
        return R.reconcile(self.bakery, self.provider(False), now=now)


class ChangeCase(Changes, SendCase):
    def book(self, *posts, name="week-1.json"):
        path = self.batch(self.bakery, list(posts) or [self.post(self.bakery)], name)
        self.assertEqual(set(self.schedule(path)), {"sent"})
        self.age()
        return path

    def schedule(self, path):
        return SEND.schedule_batch(self.bakery, path, self.provider(True), confirm=True)["counts"]

    def op(self, post_id="p1"):
        return next(o for o in Ledger(self.bakery).all().values() if o["post_id"] == post_id)

    def entry(self, i=0):
        return self.service.calendar["101"][i]

    def booked_there(self):
        return len(self.service.calendar["101"])

    def files(self):
        return {str(p): p.read_bytes() for p in Path(self.bakery.home).rglob("*") if p.is_file()}

    def log(self):
        return S.read_lines(os.path.join(self.bakery.state_dir, CH.WITHDRAWAL_LOG))[0]

    def assertCannotBeSent(self):
        """Whatever its words and its time are changed to, no version of this post goes out."""
        sent = len(self.service.accepted)
        for text, when in (("Rye is out at seven.", "2030-01-05T15:00:00Z"), ("New words.", "2030-02-01T15:00:00Z")):
            other = self.batch(self.bakery, [self.post(self.bakery, text=text, when=when)], "copy.json")
            self.assertEqual(self.schedule(other), {"refused": 1})
            os.unlink(other)
        self.assertEqual(len(self.service.accepted), sent)


# ============================================================================= previews and refusals
class TestNothingHappensWithoutAYes(ChangeCase):
    def test_every_preview_writes_nothing_anywhere(self):
        self.book()
        day = date(2030, 1, 5)
        for kw in ({}, {"move_to": NEW}, {"day": day}, {"day": day, "move_to": "2030-01-08"}):
            before, writes = self.files(), self.writes()
            rows = self.change(confirm=False, **kw)
            row = rows[0] if isinstance(rows, list) else rows
            self.assertEqual(row["outcome"], "would", row)
            self.assertEqual((self.files(), self.writes()), (before, writes), kw)
        self.service.calendar["101"].clear()
        before = self.files()
        self.assertEqual(self.change(confirm=False, removed=True)["outcome"], "would")
        self.assertEqual((self.files(), self.service.deletes), (before, []))

    def test_a_confirmed_run_that_cannot_write_is_refused_before_any_claim(self):
        self.book()
        row = self.change(provider=self.provider(False))
        self.assertEqual((row["outcome"], self.op()["state"], self.service.deletes), ("refused", "sent", []))
        self.assertNotIn("withdraw_was", self.op())

    def test_the_command_previews_by_default_and_opens_a_connection_that_cannot_write(self):
        self.book()
        opened = []

        def open_provider(_brand, allow_writes=False):
            opened.append(allow_writes)
            return self.provider(allow_writes)

        def run(*args):
            out = io.StringIO()
            with mock.patch.object(A, "open_provider", open_provider), redirect_stdout(out):
                rc = CH.cli_change_post(["--brand", "maple-and-main"] + list(args))
            return rc, out.getvalue()

        rc, said = run("--day", "2030-01-05")
        self.assertEqual((rc, opened), (0, []))                          # listing a day needs no connection
        self.assertIn("[p1]", said)
        self.assertIn("Rye is out at seven.", said)
        self.assertIn("Nothing is booked", run("--day", "2030-01-06")[1])
        rc, said = run("--day", "2030-01-05", "--pull-back")
        self.assertEqual((rc, opened, self.service.deletes), (0, [False], []))
        self.assertIn("PREVIEW. Nothing was changed.", said)
        self.assertEqual(run("--day", "2030-01-05", "--pull-back", "--confirm")[0], 0)
        self.assertEqual((opened, self.service.deletes), ([False, True], [("101", "9000")]))
        self.assertEqual(run("--post", "p1", "--already-removed", "--confirm")[0], 1)    # nothing left to record


class TestOnlyTheExactBookingIsRemoved(ChangeCase):
    def refused(self, words):
        row = self.change()
        self.assertEqual(row["outcome"], "refused", row)
        self.assertIn(words, row["say"])
        self.assertEqual((self.service.deletes, self.op()["state"]), ([], "sent"))

    def test_another_brands_post_is_not_found_and_its_calendar_is_untouched(self):
        path = self.batch(self.clinic, [self.post(self.clinic, "c1")])
        SEND.schedule_batch(self.clinic, path, self.provider(True), confirm=True)
        self.book()
        with self.assertRaises(CH.ChangeError):
            self.change("c1")
        self.assertEqual((self.service.deletes, len(self.service.calendar["555"])), ([], 1))

    def test_a_booking_on_an_account_that_is_not_only_this_brands_is_left_alone(self):
        self.book()
        with mock.patch.object(R, "_accounts", return_value={102: {"facebook": "company"}}):
            self.refused("not linked to this brand")
        with mock.patch.object(SEND, "other_brand_claims", return_value={("instagram", "101"): ["stride-physio"]}):
            self.refused("another brand")

    def test_only_a_post_still_waiting_can_be_taken_back(self):
        self.book()
        for status, words in (("PUBLISHED", "already gone out"), ("PUBLISHING", "right now"),
                              ("AWAITING_CONFIRMATION", "confirm"), ("DRAFT", "draft"), ("BRAND-NEW", "'BRAND-NEW'")):
            self.entry()["providers"][0]["status"] = status
            self.refused(words)

    def test_changed_words_another_network_or_another_number_stop_it(self):
        self.book()
        self.entry()["text"] = "Rye is out at eight."
        self.refused("not the words that were sent")
        self.entry()["text"] = "Rye is out at seven."
        self.entry()["providers"].append({"network": "facebook", "status": "PENDING"})
        self.refused("someone changed it")
        self.entry()["id"] = 7777                                        # the same words are not the same booking
        self.refused("not on the scheduling service's calendar")

    def test_a_batch_file_with_another_name_is_still_brought_in_line(self):
        path = self.book()
        renamed = path.replace("week-1.json", "first-week.json")
        os.rename(path, renamed)
        self.assertEqual(self.change()["outcome"], "taken-back")
        self.assertEqual(statuses(self.bakery, renamed), {"p1": "lint_pass"})
        posts, meta = P.load_batch(renamed, self.bakery.id)                # as an earlier version left it
        posts[0].status = "scheduled"
        P.save_batch(posts, renamed, meta)
        self.check_results()
        self.assertEqual(statuses(self.bakery, renamed), {"p1": "lint_pass"})

    def test_a_booking_from_the_oldest_records_can_be_taken_back(self):
        path = self.book()
        record = Path(Ledger(self.bakery).path)
        data = json.loads(record.read_text(encoding="utf-8"))
        for op in data["operations"].values():
            for k in ("batch", "attempt", "updated_at_ts", "receipt", "destination"):
                op.pop(k, None)
        record.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.change()["outcome"], "taken-back")
        self.assertEqual(statuses(self.bakery, path), {"p1": "lint_pass"})
        self.check_results()                                               # used to stop here, every time

    def test_too_close_by_the_calendars_own_time(self):
        self.book()
        soon = datetime.now(timezone.utc) + timedelta(minutes=10)
        self.entry()["publicationDate"] = {"dateTime": soon.strftime("%Y-%m-%dT%H:%M:%S"), "timezone": "UTC"}
        self.refused("less than 30 minutes away")                        # moved by hand in the service

    def test_too_close_by_the_record(self):
        start = datetime.now(timezone.utc)
        self.book(self.post(self.bakery, when=(start + timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M:%SZ")))
        self.entry()["publicationDate"] = {"dateTime": "2030-01-05T09:00:00", "timezone": "UTC"}
        clock = MovingClock(start + timedelta(minutes=20))
        with clock.patch():
            self.refused("less than 30 minutes away")

    def test_a_booking_without_the_services_number_is_never_guessed_at(self):
        self.book()
        led = Ledger(self.bakery)
        led.mark_sent(next(iter(led.all())), "confirmed-by-hand")
        self.refused("no number")

    def test_a_calendar_that_cannot_be_read_is_not_an_answer(self):
        self.book()
        self.service.calendar_is_down = True
        self.refused("Left as it is")

    def test_the_provider_never_asks_to_delete_without_a_plain_number(self):
        for bad in ("", "confirmed-by-hand", "brand-tags", "1/notes"):
            with self.assertRaises(CH.ProviderError) as cm:
                self.provider(True).withdraw(bad, 101)
            self.assertTrue(cm.exception.definitive)
        self.assertEqual(self.service.deletes, [])

    def test_two_batches_with_the_same_id_need_the_batch_named(self):
        self.book()
        self.book(self.post(self.bakery, text="Another one."), name="week-2.json")
        with self.assertRaises(CH.ChangeError) as cm:
            CH._find(self.bakery, "p1")
        self.assertIn("week-1.json, week-2.json", str(cm.exception))
        self.assertEqual(CH._find(self.bakery, "p1", "week-2.json")[0][1]["text_start"], "Another one.")


# ============================================================================= a clear pull-back
class TestAClearPullBack(ChangeCase):
    def test_it_is_gone_logged_and_needs_approving_again(self):
        path = self.book()
        self.assertEqual(self.change()["outcome"], "taken-back")
        self.assertEqual((self.booked_there(), self.op()["state"]), (0, "withdrawn"))
        self.assertEqual([(r["how"], r["provider_post_id"]) for r in self.log()], [("clear-yes", "9000")])
        post = P.load_batch(path, self.bakery.id)[0][0]
        self.assertEqual((post.status, post.approved_at, post.approved_text_sha, post.provider_post_id),
                         ("lint_pass", "", "", ""))
        self.assertIn("needs approving again", post.feedback)
        self.assertEqual((self.schedule(path), self.booked_there()), ({"blocked": 1}, 0))
        approve_batch(self.bakery, path)
        self.assertEqual((self.schedule(path), self.booked_there()), ({"sent": 1}, 1))
        self.assertEqual((self.schedule(path), self.booked_there()), ({"skipped": 1}, 1))
        self.assertEqual([h["provider_post_id"] for h in self.op()["history"]], ["9000"])      # nothing is forgotten

    def test_a_batch_that_never_heard_it_was_booked_does_not_keep_its_approval(self):
        path = self.book()
        posts, meta = P.load_batch(path, self.bakery.id)
        posts[0].status = "approved"                                     # the run died before it saved the batch
        P.save_batch(posts, path, meta)
        self.change()
        self.assertEqual((self.schedule(path), self.booked_there()), ({"blocked": 1}, 0))

    def test_the_review_page_locks_it_while_it_is_unclear_and_opens_it_after(self):
        path = self.book()
        page = RS.BatchStore(self.bakery, [path])
        self.service.delete_then_fail_with = TIMED_OUT
        self.change()
        post = P.load_batch(path, self.bakery.id)[0][0]
        self.assertIn(post.status, RS.LOCKED)
        post.status = "approved"                                         # and it would be locked by the record too
        self.assertEqual(page.posting_block(post, path)[0], "unsettled")
        self.age()
        self.check_results()
        post = P.load_batch(path, self.bakery.id)[0][0]
        self.assertEqual((post.status, page.posting_block(post, path)), ("lint_pass", (None, None)))

    def test_results_still_link_after_it_was_sent_again_with_the_same_words(self):
        path = self.book()
        self.change()
        approve_batch(self.bakery, path)
        self.schedule(path)
        _by_id, by_words = R._sends_for_linking(self.bakery)
        self.assertEqual([r["provider_post_id"] for r in by_words.values()], [self.op()["provider_post_id"]])

    def test_a_whole_day_is_settled_one_by_one_and_a_failure_hides_nothing(self):
        path = self.book(self.post(self.bakery, "p1", "One."),
                         self.post(self.bakery, "p2", "Two.", "2030-01-05T16:00:00Z"),
                         self.post(self.bakery, "p3", "Three.", "2030-01-05T17:00:00Z"),
                         self.post(self.bakery, "p4", "Four.", "2030-01-05T18:00:00Z"),
                         self.post(self.bakery, "p5", "Another day.", "2030-01-07T15:00:00Z"))
        self.entry()["text"] = "Edited there."
        self.service.refuse_delete_with = http_error(500)
        rows = self.change(day=date(2030, 1, 5))
        self.assertEqual([(r["post_id"], r["outcome"]) for r in rows],
                         [("p1", "refused"), ("p2", "unclear"), ("p3", "taken-back"), ("p4", "taken-back")])
        self.assertEqual(statuses(self.bakery, path), {"p1": "scheduled", "p2": "scheduled", "p3": "lint_pass",
                                                       "p4": "lint_pass", "p5": "scheduled"})


# ============================================================================= nobody knows
class TestAnUnclearPullBackNeverFreesThePost(ChangeCase):
    def test_every_answer_but_a_clear_yes_or_a_refused_key_is_unclear(self):
        self.book()
        for failure in (TIMED_OUT, http_error(500), http_error(404), http_error(400), http_error(409),
                        RuntimeError("odd")):
            self.service.refuse_delete_with = failure
            self.assertEqual(self.change()["outcome"], "unclear", failure)
            self.assertEqual(self.op()["state"], "withdraw-unclear")
            self.assertCannotBeSent()
            self.age()
            self.assertEqual([p for p, _w in self.check_results()["still_booked"]], ["p1"])     # still on the calendar
        self.service.delete_says = False
        self.assertEqual((self.change()["outcome"], self.op()["state"]), ("unclear", "withdraw-unclear"))

    def test_a_refused_key_certainly_did_nothing(self):
        self.book()
        self.service.refuse_delete_with = http_error(401)
        self.assertEqual((self.change()["outcome"], self.op()["state"]), ("refused", "sent"))

    # ---- the settling table, row by row
    def unclear(self, really_deleted):
        path = self.book()
        setattr(self.service, "delete_then_fail_with" if really_deleted else "refuse_delete_with", TIMED_OUT)
        self.assertEqual(self.change()["outcome"], "unclear")
        return path

    def test_a_copy_in_another_batch_is_held_while_unclear_and_goes_out_once_it_is_surely_gone(self):
        self.unclear(True)
        self.service.calendar["101"] = []
        copy = self.batch(self.bakery, [self.post(self.bakery, pid="p2", when="2030-02-01T15:00:00Z")], "copy.json")
        self.assertNotIn("sent", self.schedule(copy))
        self.check_results(later())
        self.assertEqual(self.op("p1")["state"], "withdrawn")
        copy = self.batch(self.bakery, [self.post(self.bakery, pid="p2", when="2030-02-01T15:00:00Z")], "copy.json")
        self.assertEqual(self.schedule(copy), {"sent": 1})

    def test_row_1_still_waiting_and_read_late_enough_it_is_still_booked(self):
        path = self.unclear(False)
        rep = self.check_results(later())
        self.assertEqual((rep["still_booked"][0][0], self.op()["state"]), ("p1", "sent"))
        self.assertEqual((statuses(self.bakery, path), self.schedule(path)), ({"p1": "scheduled"}, {"skipped": 1}))

    def test_row_2_past_waiting_settles_at_once_as_not_taken_back(self):
        for status in ("PUBLISHED", "PUBLISHING", "ERROR", "AWAITING_CONFIRMATION"):
            with self.subTest(status):
                self.fresh()
                self.unclear(False)
                self.entry()["providers"][0]["status"] = status
                self.assertEqual((len(self.check_results()["still_booked"]), self.op()["state"]), (1, "sent"))

    def test_rows_3_and_4_nothing_is_settled_by_a_read_that_came_too_soon(self):
        for really_deleted in (False, True):
            with self.subTest(really_deleted):
                self.fresh()
                self.unclear(really_deleted)
                rep = self.check_results()
                self.assertEqual((rep["too_soon"], self.op()["state"]), (["p1"], "withdraw-unclear"))
                self.assertCannotBeSent()

    def test_row_5_gone_before_its_time_and_read_late_enough_it_is_taken_back(self):
        path = self.unclear(True)
        rep = self.check_results(later())
        self.assertEqual((rep["withdrawn"], self.op()["state"]), (["p1"], "withdrawn"))
        self.assertEqual(statuses(self.bakery, path), {"p1": "lint_pass"})
        self.check_results(later())
        self.assertEqual([r["how"] for r in self.log()], ["calendar"])

    def test_row_6_gone_but_read_after_its_time_is_never_freed_by_the_factory(self):
        path = self.unclear(True)
        rep = self.check_results(datetime(2030, 1, 5, 15, 0, 1, tzinfo=timezone.utc).timestamp())
        self.assertEqual((rep["ask_person"], self.op()["state"]), (["p1"], "withdraw-unclear"))
        self.assertCannotBeSent()
        with self.assertRaises(R.ResultsError):                          # a person can look too soon as well
            R.settle_by_hand(self.bakery, "p1", False)
        self.age()
        R.settle_by_hand(self.bakery, "p1", False)
        self.assertEqual((self.op()["state"], self.log()[0]["how"]), ("withdrawn", "by-hand"))
        self.assertEqual(statuses(self.bakery, path), {"p1": "lint_pass"})

    def test_a_person_who_sees_it_on_the_network_keeps_it_sent(self):
        path = self.unclear(True)
        self.age()
        R.settle_by_hand(self.bakery, "p1", True)
        self.assertEqual((self.op()["state"], self.op()["provider_post_id"]), ("sent", "9000"))
        self.assertEqual(self.schedule(path), {"skipped": 1})

    def test_a_time_brought_forward_in_the_service_counts_as_its_time(self):
        self.book()
        self.entry()["publicationDate"] = {"dateTime": "2029-12-01T09:00:00", "timezone": "UTC"}
        self.service.delete_then_fail_with = TIMED_OUT
        self.change()
        rep = self.check_results(datetime(2029, 12, 2, tzinfo=timezone.utc).timestamp())
        self.assertEqual((rep["withdrawn"], rep["ask_person"]), ([], ["p1"]))

    def test_the_same_words_under_a_new_number_mean_it_may_only_have_been_edited(self):
        self.unclear(False)
        self.entry()["id"] = 7777
        rep = self.check_results(later())
        self.assertEqual((rep["withdrawn"], rep["ask_person"]), ([], ["p1"]))

    def test_moved_by_hand_to_another_month_is_still_found(self):
        self.unclear(False)
        self.service.keeps_to_the_window = True
        self.entry()["publicationDate"]["dateTime"] = "2030-04-20T09:00:00"
        self.assertEqual(self.check_results(later())["still_booked"][0][0], "p1")

    def test_a_calendar_that_cannot_be_read_settles_nothing(self):
        self.unclear(True)
        self.service.calendar_is_down = True
        rep = self.check_results(later())
        self.assertEqual((len(rep["could_not_check"]), self.op()["state"]), (1, "withdraw-unclear"))

    def test_its_entry_is_never_taken_for_the_arrival_of_another_send(self):
        self.unclear(False)
        led = Ledger(self.bakery)
        key, _why = led.reserve(self.post(self.bakery, "p2", when="2030-01-05T16:00:00Z"), "metricool", 101)   # same words
        led.mark_unknown(key, "invented")
        rep = self.check_results(time.time())
        self.assertEqual((rep["found"], self.op("p2")["state"]), ([], "unknown"))

    def test_the_overview_the_summary_and_the_results_command_say_it_is_unclear(self):
        self.unclear(True)
        o = O.overview(self.bakery)
        self.assertEqual(o["next_step"]["code"], "settle-unclear")
        self.assertIn("still booked", o["next_step"]["sentence"])
        self.assertEqual(R.summary(self.bakery)["unclear"], 1)
        self.age()
        from smf.posting import posting_cli
        out = io.StringIO()
        with mock.patch.object(A, "open_provider", lambda _b, allow_writes=False: self.provider(allow_writes)), \
                redirect_stdout(out):
            posting_cli.cli_results(["--brand", "maple-and-main", "--only", "reconcile"])
        self.assertIn("'p1' was taken back", out.getvalue())


# ============================================================================= crashes
class Died(BaseException):
    """The computer lost power: nothing after this point runs, not even the tidying up."""


class TestARunThatDiedHalfWay(ChangeCase):
    def test_before_the_request_the_claim_blocks_the_post_until_it_is_settled(self):
        path = self.book()
        provider = self.provider(True)
        with mock.patch.object(provider, "withdraw", side_effect=Died()), self.assertRaises(Died):
            self.change(provider=provider)
        self.assertEqual(self.op()["state"], "withdrawing")
        post = P.load_batch(path, self.bakery.id)[0][0]
        self.assertEqual(standing(Ledger(self.bakery).all(), post)[0], "sending")
        rep = self.check_results()                                       # fresh: a run may be in the middle of it
        self.assertEqual((self.op()["state"], rep["still_booked"], rep["still_waiting"]), ("withdrawing", [], ["p1"]))
        with self.assertRaises(R.ResultsError):
            R.settle_by_hand(self.bakery, "p1", False)
        self.assertCannotBeSent()
        self.age()
        self.assertEqual(standing(Ledger(self.bakery).all(), post)[0], "unsettled")
        self.assertCannotBeSent()
        self.assertEqual((len(self.check_results()["still_booked"]), self.op()["state"]), (1, "sent"))

    def test_after_the_request_and_before_the_record_the_calendar_decides(self):
        self.book()
        real = Ledger.set_if

        def set_if(led, key, seen, state, **extra):
            if state == "withdrawn":
                raise Died()
            return real(led, key, seen, state, **extra)

        with mock.patch.object(Ledger, "set_if", set_if), self.assertRaises(Died):
            self.change()
        self.assertEqual((self.op()["state"], self.booked_there()), ("withdrawing", 0))
        self.assertCannotBeSent()
        self.age()
        self.assertEqual(self.check_results()["withdrawn"], ["p1"])

    def die_while_tidying_up(self, target, name):
        path = self.book()
        real = CH.finish

        def finish(*args):
            with mock.patch.object(target, name, side_effect=Died()):
                return real(*args)

        with mock.patch.object(CH, "finish", finish), self.assertRaises(Died):
            self.change()
        self.assertEqual(self.op()["state"], "withdrawn")
        return path

    def test_after_the_record_a_results_check_finishes_every_later_step_and_never_twice(self):
        for target, name in ((S, "append_lines"), (SEND, "_save_post_outcome"), (SH, "state_file")):
            with self.subTest(name):
                self.fresh()
                path = self.die_while_tidying_up(target, name)
                self.check_results()
                self.check_results()
                self.assertEqual((statuses(self.bakery, path), len(self.log())), ({"p1": "lint_pass"}, 1))
                self.assertEqual((self.schedule(path), self.booked_there()), ({"blocked": 1}, 0))

    def test_a_late_tidy_up_never_undoes_a_new_approval(self):
        path = self.die_while_tidying_up(SH, "state_file")               # the batch was saved, the rest was not
        approve_batch(self.bakery, path)
        self.check_results()
        self.assertEqual(self.schedule(path), {"sent": 1})

    def test_a_slot_that_comes_too_close_while_it_waits_is_released_with_no_request(self):
        start = datetime.now(timezone.utc)
        self.book(self.post(self.bakery, when=(start + timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M:%SZ")))
        clock, real = MovingClock(start), Ledger.set_if

        def slow(led, key, seen, state, **extra):
            done = real(led, key, seen, state, **extra)
            if state == "withdrawing":
                clock.forward(20)
            return done

        with clock.patch(), mock.patch.object(Ledger, "set_if", slow):
            row = self.change()
        self.assertEqual((row["outcome"], self.op()["state"], self.service.deletes), ("refused", "sent", []))
        self.assertIn("by now", row["say"])

    def test_a_claim_somebody_else_changed_is_never_written_over(self):
        self.book()
        provider = self.provider(True)

        def withdraw(*_a):
            led = Ledger(self.bakery)
            led._set(next(iter(led.all())), "withdraw-unclear")

        with mock.patch.object(provider, "withdraw", withdraw):
            row = self.change(provider=provider)
        self.assertEqual((row["outcome"], self.op()["state"], self.log()), ("unclear", "withdraw-unclear", []))


# ============================================================================= already removed by hand
class TestAlreadyRemovedByHand(ChangeCase):
    def test_gone_before_its_time_is_recorded_and_nothing_is_asked_of_the_service(self):
        path = self.book()
        self.service.calendar["101"].clear()
        row = self.change(removed=True, provider=self.provider(False))
        self.assertEqual((row["outcome"], self.log()[0]["how"], self.service.deletes), ("taken-back", "already-removed", []))
        self.assertEqual(statuses(self.bakery, path), {"p1": "lint_pass"})

    def test_still_there_edited_there_or_only_just_booked_is_refused(self):
        self.book()
        self.assertIn("still shows it", self.change(removed=True)["say"])
        self.entry()["id"] = 7777
        self.assertIn("exactly these words", self.change(removed=True)["say"])
        self.service.calendar["101"].clear()
        self.age(-3600)
        self.assertIn("minutes ago", self.change(removed=True)["say"])
        self.assertEqual(self.op()["state"], "sent")

    def test_a_booking_settled_by_hand_is_looked_up_by_its_exact_words(self):
        self.book()
        led = Ledger(self.bakery)
        led.mark_sent(next(iter(led.all())), "confirmed-by-hand")
        self.age()
        self.assertEqual(self.change(removed=True)["outcome"], "refused")
        self.service.calendar["101"].clear()
        self.assertEqual(self.change(removed=True)["outcome"], "taken-back")

    def test_after_its_time_only_a_person_who_looked_on_the_network_can_say_so(self):
        soon = (datetime.now(timezone.utc) + timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.book(self.post(self.bakery, when=soon))
        self.service.calendar["101"].clear()

        class Later(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.now(tz) + timedelta(hours=1)

        with mock.patch.object(CH, "datetime", Later):
            self.assertIn("--not-on-network", self.change(removed=True)["say"])
            self.assertEqual(self.op()["state"], "sent")
            self.assertEqual(self.change(removed=True, not_on_network=True)["outcome"], "taken-back")
        self.assertEqual(self.log()[0]["how"], "by-hand")


# ============================================================================= saved to put up by hand
class TestAPostSavedToPutUpByHand(ChangeCase):
    """In a ready-to-post folder, with no scheduling service at all: only this computer knows its day."""

    def setUp(self):
        ChangeCase.setUp(self)
        self.bakery = brands.update("maple-and-main", {"accounts": {"provider": "none", "targets": []}})
        self.path = self.batch(self.bakery, [self.post(self.bakery, text="See you Saturday."), self.post(self.bakery, "p2", text="Another.")])
        X.export_posts(self.bakery, [self.path])
        self.folders = self.saved_files()

    def saved_files(self):
        return {str(p): p.read_bytes() for p in Path(self.bakery.path("Output", "ready-to-post")).rglob("*") if p.is_file()}

    def run_cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = CH.cli_change_post(["--brand", "maple-and-main"] + list(args))
        return rc, out.getvalue()

    def the_post(self):
        return P.load_batch(self.path, self.bakery.id)[0][0]

    def test_it_is_listed_and_moved_and_the_yes_is_neither_lost_nor_made_up(self):
        rc, said = self.run_cli("--day", "2030-01-05")
        self.assertEqual((rc, said.count("for you to post by hand")), (0, 2))
        before = self.the_post()
        rc, said = self.run_cli("--post", "p1", "--move-to", NEW)
        self.assertEqual((rc, self.the_post()), (0, before))                # a preview
        self.assertIn("Saturday", said)
        self.assertEqual(self.run_cli("--post", "p1", "--move-to", NEW, "--confirm")[0], 0)
        after = self.the_post()
        self.assertEqual((after.scheduled_time_local, after.status, P.approval_state(after)), (NEW, "exported", "current"))
        self.assertEqual((after.approved_at, after.approved_text_sha), (before.approved_at, before.approved_text_sha))
        self.assertEqual(self.saved_files(), self.folders)
        self.assertIn("[p1]", self.run_cli("--day", "2030-01-08")[1])
        self.assertNotIn("[p1]", self.run_cli("--day", "2030-01-05")[1])

    def test_a_whole_day_moves_and_an_approval_that_stopped_counting_is_not_repaired(self):
        Path(self.bakery.path("Output", "visuals", "card.png")).write_bytes(b"another picture")
        self.assertEqual(self.run_cli("--day", "2030-01-05", "--move-to", "2030-01-09", "--confirm")[0], 0)
        self.assertEqual((self.the_post().scheduled_time_local, P.approval_state(self.the_post())), ("2030-01-09 10:00", "media-changed"))

    def test_it_is_refused_when_it_should_be(self):
        for args, words in ((("--move-to", "2020-01-08 09:00"), "in the past"), (("--pull-back",), "nothing is booked anywhere")):
            rc, said = self.run_cli("--post", "p1", *args, "--confirm")
            self.assertEqual(rc, 1)
            self.assertIn(words, said)
        H.mark_posted(self.bakery, "p1", "https://www.instagram.com/p/x/", "2026-01-05", confirm=True)
        rc, said = self.run_cli("--post", "p1", "--move-to", NEW, "--confirm")      # up already: there is nothing to move
        self.assertEqual((rc, self.the_post().scheduled_time_iso), (1, "2030-01-05T15:00:00Z"))


class TestAnApprovedPostGetsItsOwnDay(ChangeCase):
    """Approved and booked nowhere: a day of its own, on this computer only, that planning the batch again leaves alone."""

    def said(self, tool, args):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = tool(args)
        return rc, out.getvalue()

    def test_it_is_listed_previewed_and_moved_with_its_yes_and_stays_there(self):
        from smf.studio import batch_cli
        posts = [self.post(self.bakery, pid, text="Rye, %s." % pid, topic_id=pid, when="2099-01-0%dT14:00:00Z" % n) for n, pid in ((5, "one"), (6, "two"))]
        path = self.batch(self.bakery, posts, "week.json")
        read = lambda: {p.id: p for p in P.load_batch(path, self.bakery.id)[0]}
        run = lambda *more: self.said(CH.cli_change_post, ["--brand", self.bakery.id] + list(more))
        self.assertIn("approved, not booked yet", run("--day", "2099-01-05")[1])
        rc, said = run("--post", "one", "--move-to", "2099-02-10 11:30")
        self.assertEqual((rc, read()["one"].scheduled_time_iso[:10]), (0, "2099-01-05"), said)
        rc, said = run("--post", "one", "--move-to", "2099-02-10 11:30", "--confirm")
        now = read()["one"]
        self.assertEqual((rc, now.scheduled_time_local, now.status, P.approval_state(now)), (0, "2099-02-10 11:30", "approved", "current"), said)
        self.assertIn("not booked yet", " ".join(said.split()))
        self.assertIn("nothing to take back", run("--post", "one", "--pull-back")[1])
        rc, said = self.said(batch_cli.main, ["schedule", "--brand", self.bakery.id, "--batch", "week", "--start", "2099-03-02"])
        self.assertEqual((rc, read()["one"].scheduled_time_local, read()["two"].scheduled_time_local[:10]), (0, "2099-02-10 11:30", "2099-03-02"), said)
        self.assertIn("Left on the day that was chosen", said)

    def test_a_time_that_is_taken_and_a_post_being_sent_are_refused(self):
        posts = [self.post(self.bakery, "one", text="First.", topic_id="a", when="2099-01-05T14:00:00Z"),
                 self.post(self.bakery, "two", text="Second.", topic_id="b", when="2099-01-06T14:00:00Z")]
        path = self.batch(self.bakery, posts, "week.json")
        twin = self.batch(self.bakery, [self.post(self.bakery, "one", text="Another batch, the same id.", topic_id="c", when="2099-01-08T14:00:00Z")], "other.json")
        for at in ("2099-01-05 09:00", "2099-01-08 09:00"):
            self.assertIn("exactly that time", CH.move_saved(self.bakery, path, posts[1] if at < "2099-01-06" else posts[0], at, confirm=True)["say"], at)
        self.assertTrue(os.path.isfile(twin))
        led, real = Ledger(self.bakery), CH._same_minute

        def claimed_meanwhile(*args):                                       # a run starts to send it after this one looked
            led.reserve(posts[1], "metricool", 101, batch="week.json")
            return real(*args)
        with mock.patch.object(CH, "_same_minute", claimed_meanwhile):
            row = CH.move_saved(self.bakery, path, posts[1], "2099-03-01 09:00", confirm=True)
        self.assertEqual(row["outcome"], "refused", row)
        self.assertEqual(P.load_batch(path, self.bakery.id)[0][1].scheduled_time_iso, "2099-01-06T14:00:00Z")

    def test_only_a_day_finds_a_free_time_and_a_changed_post_is_not_moved(self):
        windows = self.bakery.posting_windows
        posts = [self.post(self.bakery, "there", text="First.", topic_id="a", when="2099-01-05T14:00:00Z"),
                 self.post(self.bakery, "comes", text="Second.", topic_id="b", when="2099-01-06T14:00:00Z"),
                 self.post(self.bakery, "changed", text="Third.", topic_id="c", when="2099-01-07T14:00:00Z")]
        posts[2].text = "Other words."
        path = self.batch(self.bakery, posts, "week.json")
        read = lambda: {p.id: p.scheduled_time_local for p in P.load_batch(path, self.bakery.id)[0]}
        before = read()
        rows = [CH.move_saved(self.bakery, path, p, "2099-01-05", confirm=True) for p in posts[1:]]
        self.assertEqual([r["outcome"] for r in rows], ["moved", "refused"], rows)
        after = read()
        self.assertEqual((after["comes"][:10], after["comes"][11:] in windows, after["changed"]), ("2099-01-05", True, before["changed"]))
        self.assertNotEqual(after["comes"], after["there"])


class TestADayWithBothKinds(ChangeCase):
    def test_an_unclear_cancellation_stops_the_posts_put_up_by_hand_too(self):
        self.book()
        path = self.batch(self.bakery, [self.post(self.bakery, "later", "A different post.", "2030-01-05T17:00:00Z")], "later.json")
        X.export_posts(self.bakery, [path])

        def move():
            out = io.StringIO()
            with mock.patch.object(A, "open_provider", lambda *a, **kw: self.provider(True)), redirect_stdout(out):
                rc = CH.cli_change_post(["--brand", self.bakery.id, "--day", "2030-01-05", "--move-to", "2030-01-08", "--confirm"])
            return rc, out.getvalue(), P.load_batch(path, self.bakery.id)[0][0].scheduled_time_iso

        self.service.refuse_delete_with = TIMED_OUT
        rc, said, when = move()
        self.assertEqual((rc, self.op()["state"], when), (1, "withdraw-unclear", "2030-01-05T17:00:00Z"))
        self.assertIn("Not touched, because the one before it", said)
        self.age()
        self.check_results()                                               # it was still booked: now the whole day can move
        rc, said, when = move()
        self.assertEqual((rc, when), (0, "2030-01-08T17:00:00Z"), said)

    def test_a_move_onto_a_twins_time_is_refused_before_anything_is_removed(self):
        self.book(self.post(self.bakery, "p1"), self.post(self.bakery, "p2", when="2030-01-08T14:00:00Z", first_comment="Order here."))
        row = self.change("p1", move_to=NEW)
        self.assertEqual((row["outcome"], self.service.deletes), ("refused", []))
        self.assertIn("another post (p2)", row["say"])


# ============================================================================= the network refused it
class TestAPostTheNetworkRefused(ChangeCase):
    """Its time has passed, its entry is still on the calendar with ERROR on it, and nothing went out."""

    def refused_post(self):
        path = self.book()
        self.entry()["providers"][0].update(status="ERROR", detailedStatus="login expired")
        return path

    def setUp(self):
        ChangeCase.setUp(self)
        gone_by = mock.patch.object(CH, "_too_late", return_value="its scheduled time is in the past")
        gone_by.start()
        self.addCleanup(gone_by.stop)

    def test_it_can_be_given_a_new_time(self):
        path = self.refused_post()
        preview = self.change(confirm=False, move_to=NEW)
        self.assertEqual(preview["outcome"], "would", preview)
        self.assertIn("The network refused this post (login expired)", preview["warnings"][0])
        self.assertEqual(self.change(move_to=NEW)["outcome"], "moved")
        self.assertEqual([e["publicationDate"]["dateTime"] for e in self.service.calendar["101"]], ["2030-01-08T09:00:00"])
        self.assertEqual(statuses(self.bakery, path), {"p1": "scheduled"})

    def test_it_can_be_taken_back_and_then_needs_a_new_yes(self):
        path = self.refused_post()
        self.assertEqual(self.change()["outcome"], "taken-back")
        self.assertEqual((statuses(self.bakery, path), self.booked_there()), ({"p1": "lint_pass"}, 0))

    def test_the_same_words_elsewhere_are_held_without_saying_they_went_out(self):
        self.refused_post()
        path = self.batch(self.bakery, [self.post(self.bakery, "p9", when="2030-01-09T15:00:00Z")], "week-2.json")
        why = SEND.schedule_batch(self.bakery, path, self.provider(False))["posts"][0]["reasons"][0]
        self.assertIn("the network refused that post. Give that one (p1) a new time", why)
        self.assertNotIn("already went out", why)


# ============================================================================= a move
class TestAMove(ChangeCase):
    def test_it_never_goes_to_another_account(self):
        self.book()
        real = self.bakery
        for targets, words in (
                ([target("company", "instagram", 101), target("person", "instagram", 102)], "not the one it was booked on"),
                ([target("person", "instagram", 101, where="renamed.bakery")], "not the one it was booked on")):
            self.bakery = brands.update("maple-and-main", {"accounts": {"targets": targets}})
            self.service.accounts[0]["instagram"] = "renamed.bakery" if len(targets) == 1 else "invented.bakery"
            row = self.change(move_to=NEW)
            self.assertEqual((row["outcome"], self.service.deletes, len(self.service.accepted)), ("refused", [], 1), row)
            self.assertIn(words, row["say"])
        self.bakery = real

    def test_a_link_changed_after_the_old_booking_went_books_nothing(self):
        path = self.book()
        real = CH.finish

        def linked_again(brand, *a, **kw):
            out = real(brand, *a, **kw)
            self.bakery = brands.update("maple-and-main", {"accounts": {"targets": [target("person", "instagram", 102)]}})
            return out

        with mock.patch.object(CH, "finish", linked_again):
            row = self.change(move_to=NEW)
        self.assertEqual((row["outcome"], len(self.service.accepted)), ("half-done", 1), row)
        self.assertEqual(statuses(self.bakery, path), {"p1": "approved"})

    def local(self, i=0):
        post = P.load_batch(self.bakery.path("Output", "batches", "week-1.json"), self.bakery.id)[0][i]
        return SEND.local_time(post, self.bakery)

    def test_it_sends_only_the_moved_post_and_deletes_before_it_books(self):
        path = self.book()
        posts, meta = P.load_batch(path, self.bakery.id)
        posts += [self.post(self.bakery, "p2", "Approved too."), self.post(self.bakery, "p3", "And this.")]
        P.save_batch(posts, path, meta)
        self.service.order.clear()
        row = self.change(move_to=NEW)
        self.assertEqual(row["outcome"], "moved", row)
        self.assertEqual(self.service.order, ["delete", "upload", "post"])
        self.assertEqual([(e["text"], e["publicationDate"]["dateTime"]) for e in self.service.calendar["101"]],
                         [("Rye is out at seven.", "2030-01-08T09:00:00")])
        self.assertEqual(statuses(self.bakery, path), {"p1": "scheduled", "p2": "approved", "p3": "approved"})
        self.assertEqual(sorted(o["state"] for o in Ledger(self.bakery).all().values()), ["sent", "withdrawn"])

    def test_a_new_booking_that_would_be_stopped_leaves_the_old_one_alone(self):
        self.book()
        for when, words in (("2020-01-08 09:00", "in the past"), (self.local(), "already booked for that time"),
                            ("next Monday", "write the new time like")):
            row = self.change(move_to=when)
            self.assertEqual(row["outcome"], "refused")
            self.assertIn(words, row["say"])
        Path(self.bakery.path("Output", "visuals", "card.png")).write_bytes(b"a different picture")
        self.assertIn("changed after you approved it", self.change(move_to=NEW)["say"])
        self.assertEqual((self.service.deletes, self.op()["state"]), ([], "sent"))

    def test_another_version_that_never_got_an_answer_stops_the_move(self):
        self.book()
        led = Ledger(self.bakery)
        with mock.patch("smf.posting.ledger.standing", return_value=(None, None)):
            key, _why = led.reserve(self.post(self.bakery, text="Other words."), "metricool", 101, "week-1.json")
        led.mark_unknown(key, "invented")
        row = self.change(move_to=NEW)
        self.assertEqual((row["outcome"], self.service.deletes), ("refused", []))
        self.assertIn("another version", row["say"])

    def test_an_unclear_pull_back_never_books_the_new_time(self):
        self.book()
        for failure in ("refuse_delete_with", "delete_then_fail_with"):
            setattr(self.service, failure, TIMED_OUT)
            self.assertEqual(self.change(move_to=NEW)["outcome"], "unclear")
            self.assertEqual(len(self.service.accepted), 1)
            self.age()
            self.check_results()
        self.assertEqual(self.op()["state"], "withdrawn")

    def test_a_new_booking_that_fails_is_said_plainly_and_can_be_scheduled_later(self):
        path = self.book()
        self.service.fail_next_post_with = http_error(400)
        row = self.change(move_to=NEW)
        self.assertEqual(row["outcome"], "half-done")
        self.assertIn("NOT made", row["say"])
        self.assertIn("approved for " + NEW, row["say"])
        self.assertEqual((statuses(self.bakery, path), self.booked_there()), ({"p1": "approved"}, 0))
        self.assertEqual((self.schedule(path), self.booked_there()), ({"sent": 1}, 1))

    def test_an_unclear_new_booking_is_parked_not_sent_again(self):
        path = self.book()
        self.service.accept_then_fail_with = TIMED_OUT
        self.assertEqual(self.change(move_to=NEW)["outcome"], "unclear")
        self.assertEqual((self.schedule(path), self.booked_there()), ({"blocked": 1}, 1))

    def test_a_run_that_died_between_the_two_halves_is_a_pull_back_waiting_for_a_yes(self):
        path = self.book()
        with mock.patch.object(CH, "finish", side_effect=Died()), self.assertRaises(Died):
            self.change(move_to=NEW)
        self.check_results()
        self.assertEqual((statuses(self.bakery, path), self.schedule(path), self.booked_there()),
                         ({"p1": "lint_pass"}, {"blocked": 1}, 0))

    def test_moved_away_and_back_again_keeps_the_history(self):
        self.book()
        original = self.local()
        self.change(move_to=NEW)
        self.age()
        self.assertEqual(self.change(move_to=original)["outcome"], "moved")
        self.assertEqual((self.booked_there(), len(self.log())), (1, 2))
        self.assertEqual([len(o.get("history", [])) for o in Ledger(self.bakery).all().values() if o["state"] == "sent"], [1])

    def test_dated_words_and_a_taken_slot_are_pointed_out(self):
        self.book(self.post(self.bakery, text="See you Friday at the counter."),
                  self.post(self.bakery, "p2", "Plain words.", when="2030-01-09T15:00:00Z"))
        row = self.change(confirm=False, move_to=self.local(1))
        self.assertEqual((row["outcome"], len(row["warnings"])), ("would", 2), row)
        self.assertIn("See you Friday", row["warnings"][0])
        self.assertIn("exactly that time", row["warnings"][1])
        self.assertEqual(self.change("p2", confirm=False, move_to="2030-01-10")["warnings"], [])

    def test_a_clock_change_hour_is_refused(self):
        self.book()
        with mock.patch.dict(self.bakery.data, {"timezone": "America/New_York"}):
            for when in ("2030-03-10 02:30", "2030-11-03 01:30"):        # skipped, and happening twice
                with self.assertRaises(CH.ChangeError) as cm:
                    CH._new_time(self.bakery, when, self.op())
                self.assertIn("clocks change", str(cm.exception))

    def test_a_day_moves_across_batches_keeps_each_time_and_stops_at_the_first_unclear_one(self):
        self.book(self.post(self.bakery, "p1", "One."))
        self.book(self.post(self.bakery, "p2", "Two.", "2030-01-05T16:00:00Z"),
                  self.post(self.bakery, "p3", "Three.", "2030-01-05T17:00:00Z"), name="week-2.json")
        provider = self.provider(True)
        real, calls = provider.withdraw, []

        def withdraw(ppid, pbid):
            calls.append(ppid)
            if len(calls) == 2:
                self.service.refuse_delete_with = TIMED_OUT
            return real(ppid, pbid)

        with mock.patch.object(provider, "withdraw", withdraw):
            rows = self.change(day=date(2030, 1, 5), move_to="2030-01-08", provider=provider)
        self.assertEqual([r["outcome"] for r in rows], ["moved", "unclear", "not-reached"], rows)
        self.assertEqual([o["scheduled_time_iso"] for _k, o in CH.booked(self.bakery, post_id="p1")], ["2030-01-08T15:00:00Z"])
        self.assertEqual(self.op("p3")["state"], "sent")


# ============================================================================= shorts, and the test loop
class TestShorts(Changes, test_shorts.ShortsCase):
    def setUp(self):
        super().setUp()
        self.drop("rye loaf")
        path = self.plan(save=True)["batch"]
        self.first = approve_batch(self.bakery, path)[0]
        SEND.schedule_batch(self.bakery, path, self.provider(True), confirm=True)
        self.age()

    def on(self, day):
        book, _d, _n = SH.existing_bookings(self.bakery, SH.state_file(self.bakery).read())
        return book.count[(self.first.identity, self.first.platform, "short", day)]

    def test_taken_back_frees_the_day_and_the_clip_is_not_planned_again(self):
        day = self.first.scheduled_time_local[:10]
        self.service.refuse_delete_with = TIMED_OUT
        self.change(self.first.id)
        self.assertEqual(self.on(day), 1)                                # not handed out while nobody knows
        self.age()
        self.check_results()
        self.assertEqual(self.change(self.first.id)["outcome"], "taken-back")
        self.assertEqual((self.on(day), self.plan()["posts"]), (0, []))
        coming = O.overview(self.bakery, now=datetime(2030, 1, 1, tzinfo=timezone.utc))["next_7_days"]
        self.assertNotIn(self.first.id, [r["post_id"] for r in coming])

    def test_moved_holds_the_new_day(self):
        day = self.first.scheduled_time_local[:10]
        self.assertEqual(self.change(self.first.id, move_to="2030-02-11")["outcome"], "moved")
        self.assertEqual((self.on(day), self.on("2030-02-11")), (0, 1))
        self.assertEqual(SH.state_file(self.bakery).read()["bookings"][self.first.id]["day"], "2030-02-11")


class TestARunningTest(Changes, test_promote.LoopCase):
    def test_a_version_under_test_cannot_be_pulled_out(self):
        self.drop_clip()
        row = self.change(sorted(self.run_the_test_wave().values())[0])
        self.assertEqual((row["outcome"], self.service.deletes), ("refused", []))
        self.assertIn("test-and-promote", row["say"])


if __name__ == "__main__":
    unittest.main()
