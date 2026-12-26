"""Where am I, and what is the one next step: the overview reads, never writes, never guesses.

    python -m unittest tests.test_overview -v

Every brand, post, send and result in this file is invented.
"""
from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import shutil
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands, cli                                               # noqa: E402
from smf.board_all import path as PA                                     # noqa: E402
from smf.posting import channels as CH                                    # noqa: E402
from smf.posting import finished as FIN                                   # noqa: E402
from smf.posting import overview as O                                     # noqa: E402
from smf.posting.ledger import Ledger                                     # noqa: E402
from smf.posting.send import UNCLEAR_NOTE                                 # noqa: E402
from tests.posting_fakes import SendCase, brand_answers, target           # noqa: E402

NOW = datetime(2030, 1, 1, 12, 0, tzinfo=timezone.utc)                    # a Tuesday
TOMORROW, IN_3_DAYS, LAST_WEEK = "2030-01-02T15:00:00Z", "2030-01-04T15:00:00Z", "2029-12-27T15:00:00Z"
WEEK = "week-1.json"


def snapshot(folder):
    seen = {}
    for base, dirs, files in os.walk(folder):
        for name in dirs:
            seen[os.path.relpath(os.path.join(base, name), folder)] = None
        for name in files:
            with open(os.path.join(base, name), "rb") as f:
                seen[os.path.relpath(os.path.join(base, name), folder)] = f.read()
    return seen


class OverviewCase(SendCase):
    def setUp(self):
        SendCase.setUp(self)
        by_hand = copy.deepcopy(self.BAKERY_ANSWERS)
        by_hand["accounts"] = {"provider": "none", "targets": []}
        self.cafe = brands.create("corner-cafe", "Corner Cafe", by_hand)   # posts by hand, nothing linked

    def look(self, brand=None):
        return O.overview(brand or self.bakery, now=NOW)

    def code(self, brand=None):
        return self.look(brand)["next_step"]["code"]

    def step(self, o, name):
        return {s["step"]: s["state"] for s in o["steps"]}[name]

    def write(self, brand, parts, data):
        path = brand.path(*parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))

    def send(self, post, state="sent", why="", batch=WEEK, brand=None):
        """Put one send in the posting record, the way a real run leaves it."""
        led = Ledger(brand or self.bakery)
        key, refused = led.reserve(post, "metricool", 101, batch=batch)
        self.assertIsNone(refused)
        if state == "sent":
            led.mark_sent(key, "id-" + post.id)
        elif state == "failed":
            led.mark_failed(key, why)
        elif state == "unknown":
            led.mark_unknown(key, why)
        return key

    def run_cli(self, *args):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            rc = cli.main(["posting"] + list(args))
        return rc, said.getvalue()


class TestAnEmptyBrand(OverviewCase):
    def test_a_brand_nobody_has_filled_in_gets_onboarding_as_its_next_step(self):
        new = brands.create("new-shop", "New Shop")
        o = self.look(new)
        self.assertEqual(self.step(o, "Brand set up"), O.NOT_YET)
        self.assertEqual({s["state"] for s in o["steps"]}, {O.NOT_YET})
        self.assertEqual([s["step"] for s in o["steps"]][-1], "Results in")      # no scripts or clips rows: it has none
        self.assertEqual(o["next_step"]["code"], "onboard")
        self.assertIn("None written yet.", "\n".join(o["lines"]))
        self.assertTrue(o["lines"][-1].startswith("Next step: "))

    def test_it_writes_nothing_and_creates_nothing_even_with_no_state_folder(self):
        for brand in (brands.create("new-shop", "New Shop"), self.cafe, self.bakery):
            shutil.rmtree(brand.state_dir)
            before = snapshot(brand.home)
            self.look(brand)
            self.assertEqual(snapshot(brand.home), before)
            self.assertFalse(os.path.exists(brand.state_dir))

    def test_the_command_prints_plain_words_or_data_and_exits_0_when_routine(self):
        rc, said = self.run_cli("--brand", "corner-cafe")
        self.assertEqual(rc, 0)
        self.assertIn("Corner Cafe: where things stand", said)
        self.assertNotIn("\u2014", said)
        rc, said = self.run_cli("--brand", "corner-cafe", "--json")
        data = json.loads(said)
        self.assertEqual((rc, data["next_step"]["code"]), (0, "research"))     # research is the first step now
        for key in ("flow", "steps", "counts", "next_7_days", "tomorrow", "problems", "warnings", "next_step"):
            self.assertIn(key, data)


@unittest.skipUnless(os.path.isfile(ROOT / "Client" / "maple-and-main" / "brand-master.json"), "the example bakery was deleted")
class TestTheShippedBakery(unittest.TestCase):
    def test_it_runs_on_the_example_bakery_and_ends_with_one_next_step(self):
        o = O.overview(brands.load("maple-and-main"))
        self.assertEqual(o["steps"][0]["step"], "Brand set up")
        self.assertTrue(o["next_step"]["sentence"])
        self.assertEqual(o["lines"][-1], "Next step: " + o["next_step"]["sentence"])


class TestABrandMidWay(OverviewCase):
    def every_status(self, brand):
        made = {s: self.post(brand, pid=s, when=IN_3_DAYS, approved=False, status=s)
                for s in ("draft", "lint_pass", "regen_queued", "rejected", "scheduled", "exported", "posted")}
        made["approved"] = self.post(brand, pid="approved", when=IN_3_DAYS)
        made["held"] = self.post(brand, pid="held", approved=False, status="blocked", feedback="The owner wants to wait.")
        made["parked"] = self.post(brand, pid="parked", approved=False, status="blocked", feedback=UNCLEAR_NOTE)
        self.batch(brand, list(made.values()))
        return made

    def test_each_of_the_nine_statuses_lands_in_the_right_count(self):
        self.every_status(self.cafe)
        c = self.look(self.cafe)["counts"]
        self.assertEqual(c, {"waiting_review": 2, "drafts_to_fix": 1, "remake": 1, "approved_ready": 1,
                             "approved_time_passed": 0, "unclear": 1, "held_back": 1, "scheduled": 1, "exported": 1,
                             "posted": 1, "turned_down": 1})

    def test_a_post_that_only_lacks_its_picture_is_not_called_a_copy_problem(self):
        no_picture = "[ERROR] media-required: instagram needs an image or a video."
        self.batch(self.cafe, [self.post(self.cafe, pid="a", approved=False, status="draft", media=[],
                                         lint_errors=[no_picture])])
        o = self.look(self.cafe)
        self.assertEqual(o["counts"]["drafts_to_fix"], 0)
        self.assertNotIn("copy problems", "\n".join(o["lines"]))

    def test_the_whole_loop_says_what_is_done_what_is_not_and_what_waits_on_the_owner(self):
        self.write(self.cafe, ("Studio", "topic-bank.json"), {"brand": "corner-cafe", "topics": [
            {"topic_id": "flat-loaf", "title": "Why a loaf comes out flat", "status": "approved"},
            {"topic_id": "rye", "title": "Rye", "status": "proposed"}]})
        self.batch(self.cafe, [self.post(self.cafe, pid="a", approved=False, status="lint_pass"),
                               self.post(self.cafe, pid="b", approved=False, status="lint_pass", media=[])])
        o = self.look(self.cafe)
        self.assertEqual([(s["step"], s["state"]) for s in o["steps"]], [
            ("Brand set up", O.DONE), ("Research on file", O.NOT_YET), ("Topics approved", O.DONE),
            ("Posts written", O.DONE), ("Posts checked", O.DONE), ("Pictures attached", O.NOT_YET),
            ("Pictures finished", O.NOT_YET), ("Compliance checked", O.NOT_YET), ("Reviewed and approved", O.YOURS),
            ("Scheduled, or saved to post by hand", O.NOT_YET), ("Results in", O.NOT_YET)])
        self.assertEqual(o["next_step"]["code"], "review")
        self.assertIn("waiting on you", "\n".join(o["lines"]))

    def test_a_saved_question_list_is_not_called_nothing_saved(self):
        why = lambda: next(s["detail"] for s in self.look(self.cafe)["steps"] if s["step"] == "Research on file")      # noqa: E731
        self.assertIn("none saved yet", why())
        self.write(self.cafe, ("Inputs", "Research", "questions", "2029-12-30-asked", "run.json"),
                   {"brand": "corner-cafe", "job": "questions", "made_on": "2029-12-30", "returned": 3, "asked": {}})
        self.assertIn("question list is saved", why())
        self.assertNotIn("none saved", why())

    def test_approving_topics_and_sending_are_the_owners_and_the_first_gap_is_the_next_step(self):
        topic = {"topic_id": "rye", "title": "Rye", "status": "proposed"}
        this_week = ("Studio", "runs", "2030-01-week1", "topics.json")
        self.write(self.cafe, this_week, {"brand": "corner-cafe", "run": "2030-01-week1", "topics": [topic]})
        o = self.look(self.cafe)
        self.assertEqual((self.step(o, "Topics approved"), o["next_step"]["code"]), (O.YOURS, "approve-topics"))
        self.write(self.cafe, this_week, {"brand": "corner-cafe", "run": "2030-01-week1", "topics": [dict(topic, status="approved")]})
        self.assertEqual(self.code(self.cafe), "write")
        self.batch(self.cafe, [self.post(self.cafe, when=IN_3_DAYS)])
        o = self.look(self.cafe)
        self.assertEqual(self.step(o, "Scheduled, or saved to post by hand"), O.YOURS)

    def test_choosing_topics_is_done_only_when_none_is_left_to_choose(self):
        topic = {"topic_id": "rye", "title": "Rye", "status": "approved"}

        def home(*more):
            self.write(self.cafe, ("Studio", "runs", "2030-01-week1", "topics.json"),
                       {"brand": "corner-cafe", "run": "2030-01-week1", "topics": [topic, *more]})
            o = self.look(self.cafe)
            return PA.rows(o["steps"])[1], o["next_step"]["code"]

        row, code = home({"topic_id": "flat", "title": "Flat", "status": "proposed"}, {"topic_id": "bun", "title": "Bun", "status": "proposed"})
        self.assertEqual((row["says"], row["detail"]), ("Waiting on you", "1 chosen, 2 to choose in the chat"))
        self.assertEqual(code, "write")                                          # what was chosen can be written meanwhile
        row, _code = home({"topic_id": "flat", "title": "Flat", "status": "rejected"})
        self.assertEqual((row["says"], row["detail"]), ("Done", "1 topic chosen"))

    def test_the_next_unwritten_week_is_offered_after_the_first_is_written_in_order(self):
        def week(run, *ids):
            self.write(self.cafe, ("Studio", "runs", run, "topics.json"), {"brand": "corner-cafe", "run": run, "topics": [
                {"topic_id": i, "title": i, "status": "approved"} for i in ids]})

        def written(*ids, status="exported", when=IN_3_DAYS):
            posts = [self.post(self.cafe, pid="p-" + i, when=when, approved=False, status=status) for i in ids]
            for p, i in zip(posts, ids):
                p.topic_id = i
            self.batch(self.cafe, posts)
            return self.look(self.cafe)["next_step"]

        week("2030-01-week2", "steam")
        week("2030-01-week1", "rye", "flat")
        week("2029-12-week5", "cold")
        step = written("cold")                                                   # booked this week: all set, and more to write
        self.assertEqual(step["code"], "all-set")
        self.assertIn("2 approved topics in '2030-01-week1' are not written yet", step["sentence"])
        step = written("cold", "rye", when=LAST_WEEK)                            # nothing coming up: the write step itself
        self.assertEqual(step["code"], "write")
        self.assertIn("1 approved topic in '2030-01-week1' is not written yet", step["sentence"])
        self.assertEqual(written("cold", status="lint_pass")["code"], "review")  # work in hand still comes first
        os.makedirs(self.cafe.path("Inputs", "Recordings", "shop talk"))
        self.assertEqual(written("cold", when=LAST_WEEK)["code"], "make-clips")  # and so does a recording
        self.assertNotIn("not written", written("cold", "rye", "flat", "steam")["sentence"])

    def plan_week(self, run, *ids):
        self.write(self.cafe, ("Studio", "runs", run, "topics.json"), {"brand": "corner-cafe", "run": run, "topics": [
            {"topic_id": i, "title": i, "status": "approved"} for i in ids]})

    def test_a_topic_that_comes_back_is_offered_again_after_the_first_was_written(self):
        def step(name, when):
            os.makedirs(self.cafe.path("Output", "batches"), exist_ok=True)
            for old in os.listdir(self.cafe.path("Output", "batches")):
                os.unlink(self.cafe.path("Output", "batches", old))
            self.batch(self.cafe, [self.post(self.cafe, pid="p-%d" % n, when=when, approved=False, status="exported", topic_id="seasick",
                                             scheduled_time_local=when[:10] + " 10:00") for n in range(2)], name)
            return self.look(self.cafe)["next_step"]["sentence"]

        self.plan_week("2029-12-week4", "seasick")
        self.assertNotIn("not written", step("december.json", LAST_WEEK))        # one run, one batch: done, as before
        self.plan_week("2030-01-week2", "seasick", "tides")
        self.assertIn("2 approved topics in '2030-01-week2' are not written yet", step("december.json", LAST_WEEK))
        self.assertIn("1 approved topic in '2029-12-week4' is not written yet", step("spare.json", "2030-01-09T15:00:00Z"))
        self.assertIn("1 approved topic in '2029-12-week4' is not written yet", step("2030-01-week2.json", LAST_WEEK))
        self.batch(self.cafe, [self.post(self.cafe, pid="t", approved=False, status="exported", topic_id="tides")], "tides.json")
        self.batch(self.cafe, [self.post(self.cafe, pid="s", approved=False, status="exported", topic_id="seasick")], "2029-12-week4.json")
        self.assertNotIn("not written", self.look(self.cafe)["next_step"]["sentence"])

    def test_a_booked_week_never_hides_what_waits_on_the_person(self):
        self.batch(self.cafe, [self.post(self.cafe, when=IN_3_DAYS, approved=False, status="exported")])
        self.assertEqual(self.code(self.cafe), "all-set")

        def scripts(status):
            self.write(self.cafe, ("Studio", "scripts", "october", "manifest.json"), {
                "brand": "corner-cafe", "batch": "october", "scripts": [{"id": "S1", "status": status}]})
            return self.look(self.cafe)["next_step"]

        step = scripts("pitched")
        self.assertEqual(step["code"], "approve-scripts")
        self.assertIn("due Friday 4 Jan", step["sentence"])                       # what is booked is still said
        self.assertNotIn("All set", step["sentence"])
        step = scripts("approved")                                                # the Factory's own work, so nothing waits on them
        self.assertEqual(step["code"], "all-set")
        self.assertIn("approved and not written yet", step["sentence"])

    def test_topics_still_to_choose_and_finished_videos_are_said_too(self):
        self.batch(self.cafe, [self.post(self.cafe, when=IN_3_DAYS, approved=False, status="exported", topic_id="rye")])
        self.write(self.cafe, ("Studio", "runs", "2030-01-week1", "topics.json"), {"brand": "corner-cafe", "run": "2030-01-week1", "topics": [
            {"topic_id": "rye", "title": "Rye", "status": "approved"}, {"topic_id": "flat", "title": "Flat", "status": "proposed"}]})
        self.assertEqual(self.code(self.cafe), "approve-topics")
        os.unlink(self.cafe.path("Studio", "runs", "2030-01-week1", "topics.json"))
        os.makedirs(self.cafe.path("Inputs", "Recordings", "shop talk"))
        rel = "Output/clips/shop talk/variants/A1-rye__v1.mp4"
        self.write(self.cafe, tuple(rel.split("/")), "a video")
        clip = {"clip": "A1", "version": "v1", "file": "A1-rye__v1.mp4", "from": rel, "sha256": "abc", "outcome": "delivered"}
        with mock.patch.object(O.VD, "_earlier", return_value=[{"videos": [clip]}]):
            self.assertEqual(self.code(self.cafe), "check-videos")
            FIN.add(self.cafe, rel, "abc", FIN.OK)
            self.assertNotEqual(self.code(self.cafe), "check-videos")

    def test_a_step_that_cannot_be_read_is_could_not_check_never_done(self):
        self.write(self.cafe, ("Studio", "topic-bank.json"), "{ not a topic list")
        self.batch(self.cafe, [self.post(self.cafe, pid="s", approved=False, status="scheduled")])
        self.write(self.cafe, ("Output", "batches", "torn.json"), "{ half a file")
        o = self.look(self.cafe)
        self.assertEqual(self.step(o, "Topics approved"), O.UNKNOWN)
        self.assertEqual(self.step(o, "Posts written"), O.DONE)                 # one batch was read, so this is true
        self.assertEqual(self.step(o, "Reviewed and approved"), O.UNKNOWN)      # the torn one may hold drafts
        self.assertEqual(self.step(o, "Scheduled, or saved to post by hand"), O.UNKNOWN)

    def test_scripts_and_clips_are_listed_only_when_the_brand_has_them(self):
        self.assertNotIn("Scripts written", [s["step"] for s in self.look(self.cafe)["steps"]])
        self.write(self.cafe, ("Studio", "scripts", "october", "manifest.json"), {
            "brand": "corner-cafe", "batch": "october", "scripts": [{"id": "S1", "status": "pitched"}]})
        os.makedirs(self.cafe.path("Inputs", "Recordings", "shop talk"))
        o = self.look(self.cafe)
        self.assertEqual(self.step(o, "Scripts written"), O.YOURS)
        self.assertEqual(self.step(o, "Clips from recordings"), O.NOT_YET)


class TestTomorrowAndTheNextSevenDays(OverviewCase):
    def test_nothing_scheduled_tomorrow_is_said_in_plain_words(self):
        later = self.post(self.bakery, pid="later", when=IN_3_DAYS, approved=False, status="scheduled")
        self.batch(self.bakery, [later])
        self.send(later)
        o = self.look()
        self.assertEqual(o["tomorrow"], {"day": "2030-01-02", "count": 0})
        self.assertIn("  Nothing is scheduled for tomorrow (Wednesday 2 Jan).", o["lines"])
        self.assertEqual([(r["kind"], r["post_id"], r["local"]) for r in o["next_7_days"]],
                         [("factory", "later", "Friday 4 Jan at 10:00")])
        self.assertEqual(o["next_step"]["code"], "all-set")
        self.assertIn("Friday 4 Jan at 10:00", o["next_step"]["sentence"])

    def test_a_send_tomorrow_means_no_such_line(self):
        soon = self.post(self.bakery, pid="soon", when=TOMORROW, approved=False, status="scheduled")
        self.batch(self.bakery, [soon])
        self.send(soon)
        o = self.look()
        self.assertEqual(o["tomorrow"]["count"], 1)
        self.assertNotIn("Nothing is scheduled", "\n".join(o["lines"]))

    def test_a_post_booked_outside_the_factory_counts_once_a_channel_check_has_read_it(self):
        entry = {"provider_brand_id": 101, "on": [{"platform": "instagram", "identity": "person"}], "text_start": "Rye",
                 "problem": "", "published": False}
        with CH.state_file(self.bakery).edit() as data:
            data["last"] = {"checked_local": "2030-01-01 06:00", "could_not_read": [], "problems": [], "channels": [],
                            "calendar": [dict(entry, id="1", when="2030-01-02 09:00"),
                                         dict(entry, id="2", when="2030-01-02 09:00", published=True),
                                         dict(entry, id="3", when="2030-01-02 09:00", problem="refused")]}
        o = self.look()
        self.assertEqual((o["tomorrow"]["count"], [r["kind"] for r in o["next_7_days"]]), (1, ["calendar"]))
        self.assertIn("as read 2030-01-01 06:00", "\n".join(o["lines"]))

    def test_posts_to_put_up_by_hand_are_listed_until_they_are_recorded_as_posted(self):
        self.batch(self.cafe, [self.post(self.cafe, pid="e1", when=TOMORROW, approved=False, status="exported"),
                               self.post(self.cafe, pid="e2", when=IN_3_DAYS, approved=False, status="exported")])
        self.write(self.cafe, ("_state", "hand-posted.jsonl"), json.dumps(
            {"brand": "corner-cafe", "action": "posted", "batch": WEEK, "post_id": "e1"}) + "\n")
        o = self.look(self.cafe)
        self.assertEqual([(r["kind"], r["post_id"]) for r in o["next_7_days"]], [("by-hand", "e2")])
        self.assertEqual((o["counts"]["exported"], o["counts"]["posted"]), (1, 1))

    def test_a_shorts_plan_that_runs_out_this_week_asks_for_more_shorts(self):
        short = self.post(self.bakery, pid="short-abc-person-instagram", when=IN_3_DAYS, approved=False, status="scheduled")
        self.batch(self.bakery, [short], name="shorts.json")
        self.send(short, batch="shorts.json")
        self.write(self.bakery, ("_state", "shorts.json"), {"brand": "maple-and-main", "bookings": {short.id: {
            "clip": "abc", "identity": "person", "platform": "instagram", "lane": "short", "day": "2030-01-04",
            "batch": "shorts.json"}}})
        o = self.look()
        self.assertEqual(len(o["next_7_days"]), 1)                              # the send and its booking are one row
        self.assertEqual(o["next_step"]["code"], "more-shorts")
        self.assertIn("The daily shorts plan is booked up to Friday 4 Jan.", o["notes"])


class TestWhatIsStuck(OverviewCase):
    def test_a_finished_test_and_promote_clip_is_mentioned_without_taking_the_next_step(self):
        loop = brands.create("side-street", "Side Street", brand_answers(self.BAKERY_ANSWERS, targets=[
            target("person", "tiktok", 301)], video={"test_and_promote": True}))
        self.assertEqual(self.look(loop)["notes"], [])                          # on, and nothing in the loop yet
        version = self.post(loop, pid="promo-1", platform="tiktok", when=LAST_WEEK, approved=False, status="scheduled")
        self.batch(loop, [version])
        self.send(version, brand=loop)
        self.write(loop, ("_state", "promote.json"), {"brand": loop.id, "clips": {"rye": {"test": {
            "day": "2029-12-27", "posts": {"promo-1": {"version": "warm", "file": "rye__warm.mp4"}}}}}})
        self.write(loop, ("_state", "metrics", "2029-12.jsonl"), json.dumps({
            "brand": loop.id, "platform": "tiktok", "post_id": "id-promo-1", "provider_post_id": "id-promo-1",
            "published_at": LAST_WEEK, "captured_at": "2029-12-29T15:00:00Z", "metrics": {"views": 500}}) + "\n")
        o = self.look(loop)
        self.assertEqual(o["notes"], ["The test of the clip 'rye' has results for every version and is ready for a decision."])
        self.assertEqual(o["next_step"]["code"], "research")
        self.write(loop, ("_state", "promote.json"), "{ torn")
        self.assertIn("test-and-promote", self.look(loop)["warnings"][0])

    def test_a_refused_send_still_waiting_is_named_with_its_reason(self):
        post = self.post(self.bakery, when=IN_3_DAYS)
        self.batch(self.bakery, [post])
        self.send(post, "failed", "the login expired")
        o = self.look()
        self.assertEqual(o["next_step"]["code"], "fix-refused")
        self.assertIn("the login expired. Shall I fix", o["next_step"]["sentence"])
        self.assertIn('  A post for Instagram was refused and is still waiting: "Rye is out at seven.": the login expired.',
                      o["lines"])
        rc, _said = self.run_cli("--brand", "maple-and-main")
        self.assertEqual(rc, 1)

    def test_a_refused_send_that_later_went_out_with_a_new_time_is_history(self):
        post = self.post(self.bakery, when=TOMORROW)
        self.send(post, "failed", "the login expired")
        post.scheduled_time_iso = IN_3_DAYS
        self.send(post)
        post.status = "scheduled"
        self.batch(self.bakery, [post])
        o = self.look()
        self.assertEqual([p for p in o["problems"] if p["code"] == "fix-refused"], [])
        self.assertEqual(o["next_step"]["code"], "all-set")

    def test_a_damaged_posting_record_is_the_whole_answer(self):
        self.batch(self.bakery, [self.post(self.bakery, when=IN_3_DAYS)])
        self.write(self.bakery, ("_state", "posting-ledger.json"), "{ torn")
        o = self.look()
        self.assertEqual(o["next_step"]["code"], "record-damaged")
        self.assertEqual((o["counts"], o["next_7_days"], o["tomorrow"], len(o["lines"])), ({}, [], None, 1))
        self.assertIn("HELP.md", o["lines"][0])
        self.assertNotIn("Nothing is scheduled", o["lines"][0])
        self.assertEqual(self.run_cli("--brand", "maple-and-main")[0], 1)

    def test_a_damaged_shorts_plan_is_the_whole_answer_too(self):
        for torn in ("{ torn", {"brand": "maple-and-main", "bookings": {"short-x": "not a booking"}}):
            self.write(self.bakery, ("_state", "shorts.json"), torn)
            o = self.look()
            self.assertEqual((o["next_step"]["code"], len(o["lines"])), ("record-damaged", 1))
            self.assertIn("shorts", o["lines"][0])

    def test_an_unreadable_batch_is_named_and_another_brands_batch_is_skipped(self):
        self.batch(self.bakery, [self.post(self.bakery, when=IN_3_DAYS)])
        shutil.copy(self.batch(self.clinic, [self.post(self.clinic)], name="theirs.json"),
                    self.bakery.path("Output", "batches", "theirs.json"))
        o = self.look()
        self.assertEqual((o["warnings"], o["next_step"]["code"], o["counts"]["approved_ready"]), ([], "preview", 1))
        self.write(self.bakery, ("Output", "batches", "torn.json"), "{ half a file")
        o = self.look()
        self.assertEqual(o["next_step"]["code"], "batch-unreadable")
        self.assertIn("torn.json", o["next_step"]["sentence"])
        self.assertIn("torn.json", o["warnings"][0])

    def test_an_account_that_is_not_ready_shows_up_before_any_preview(self):
        answers = brand_answers(self.BAKERY_ANSWERS, targets=[target("person", "instagram", 301),
                                                              target("person", "tiktok", None)])
        o = self.look(brands.create("side-street", "Side Street", answers))
        self.assertEqual(o["next_step"]["code"], "link-accounts")
        self.assertEqual(o["next_step"]["sentence"], "Your TikTok account isn't linked yet, so posts can't go there. "
                         "Shall I link the accounts now?")                       # one account, one sentence
        answers["accounts"]["provider"] = "none"
        self.assertEqual(self.code(brands.create("back-lane", "Back Lane", answers)), "research")   # by hand: no alarm


class TestItIsSaidInAppWords(OverviewCase):
    """What Home shows is this file's next step and details: a network, a voice and a set of posts by the names a person knows."""

    def test_an_account_nobody_has_linked(self):
        self.batch(self.bakery, [self.post(self.bakery, when=IN_3_DAYS, platform="twitter", media=[])])
        step = self.look()["next_step"]
        home = PA.next_step(**step, brand="Rye Room")
        self.assertEqual((step["code"], home["sentence"], home["say"]), ("link-accounts",
                         "Your X account isn't linked yet, so posts can't go there.",
                         PA.ask("link_one", "Rye Room").replace("[network]", "X")))
        self.assertTrue(home["say"].startswith("For Rye Room, help me link my X account so posts can be scheduled there. "), home["say"])

    def test_two_voices_on_one_network_are_told_apart_and_an_account_that_dropped_out_keeps_its_reason(self):
        person, company = (i["id"] for i in self.BAKERY_ANSWERS["identities"][:2])
        answers = brand_answers(self.BAKERY_ANSWERS, targets=[target(company, "twitter", 301), target(person, "twitter", None)])
        brand = brands.create("side-street", "Side Street", answers)
        who = brand.identity(person)["display_name"]
        home = PA.next_step(**self.look(brand)["next_step"], brand=brand.name)
        self.assertEqual((home["sentence"], home["say"]), ("Your X account for %s isn't linked yet, so posts can't go there." % who,
                                                           PA.ask("link_one", "Side Street").replace("[network]", "X")))
        answers = brand_answers(self.BAKERY_ANSWERS, targets=[dict(target(person, "twitter", 302), connected=False)])
        home = PA.next_step(**self.look(brands.create("back-lane", "Back Lane", answers))["next_step"], brand="Back Lane")
        self.assertTrue(home["sentence"].startswith("The X account for %s is not connected." % who), home["sentence"])
        self.assertEqual(home["say"], PA.ask("link", "Back Lane"))

    def test_a_refused_post_and_the_details_under_each_step(self):
        post = self.post(self.bakery, when=IN_3_DAYS, text="No rye today.")
        self.batch(self.bakery, [post])
        self.send(post, "failed", "the login expired")
        o = self.look()
        self.assertIn('A post for Instagram was refused and is still waiting: "No rye today.": the login expired.', o["next_step"]["sentence"])
        self.write(self.bakery, ("Output", "batches", "torn.json"), "{ half a file")
        o = self.look()
        self.assertIn("A file of posts, torn.json, could not be read", o["next_step"]["sentence"])
        for words in [s["detail"] for s in o["steps"]] + [o["next_step"]["sentence"]]:
            self.assertNotRegex(words, r"\bbatch|\btwitter\b|'person'")


class TestTheOneNextStep(OverviewCase):
    def test_the_first_rule_that_applies_wins_in_order(self):
        """Start with every problem at once, then clear them one by one, top rule first."""
        b = self.bakery
        parked = self.post(b, pid="parked", when=IN_3_DAYS)
        refused = self.post(b, pid="refused", when=IN_3_DAYS, text="No rye today.")
        late = self.post(b, pid="late", when=LAST_WEEK, text="Late.")
        went = self.post(b, pid="went", when=LAST_WEEK, text="It went.", approved=False, status="scheduled")
        ready = self.post(b, pid="ready", when=IN_3_DAYS, text="Ready.")
        remake = self.post(b, pid="remake", approved=False, status="regen_queued", text="Again.")
        draft = self.post(b, pid="draft", approved=False, status="lint_pass", text="Draft.")
        everything = [parked, refused, late, went, ready, remake, draft]

        def save(*gone):
            self.batch(b, [p for p in everything if p not in gone])

        save()
        unclear = self.send(parked, "unknown", "the connection dropped")
        self.send(refused, "failed", "the login expired")
        self.send(went)
        self.assertEqual(self.code(), "settle-unclear")                         # 2 beats 3
        Ledger(b).mark_failed(unclear, "it never arrived")                      # settled, and gone from the batch
        save(parked)
        self.assertEqual(self.code(), "fix-refused")                            # 3 beats 5
        save(parked, refused)
        self.assertEqual(self.code(), "retime-approved")                        # 5 beats 6 and 7
        save(parked, refused, late)
        self.assertEqual(self.code(), "check-results")                          # 6 beats 7
        self.write(b, ("_state", "metrics", "2030-01.jsonl"), json.dumps(
            {"brand": b.id, "platform": "instagram", "post_id": "id-went", "provider_post_id": "id-went"}) + "\n")
        o = self.look()
        self.assertEqual((o["next_step"]["code"], self.step(o, "Results in")), ("preview", O.DONE))     # 7 beats 8
        save(parked, refused, late, ready)
        self.assertEqual(self.code(), "remake")                                 # 8 beats 9
        save(parked, refused, late, ready, remake)
        self.assertEqual(self.code(), "review")                                 # 9 beats 10
        save(parked, refused, late, ready, remake, draft)
        self.assertEqual(self.code(), "research")                               # 10: nothing in hand, so research first
        self.write(b, ("Inputs", "Research", "listen", "2029-12-20-rye", "run.json"),
                   {"brand": b.id, "job": "listen", "made_on": "2029-12-20", "returned": 12})
        self.assertEqual(self.code(), "plan")                                   # 11: it is on file, so plan

    def test_posting_by_hand_is_offered_a_folder_never_a_preview(self):
        self.batch(self.cafe, [self.post(self.cafe, when=LAST_WEEK)])            # a folder needs no time ahead
        o = self.look(self.cafe)
        self.assertEqual(o["next_step"]["code"], "export")
        self.assertIn("ready-to-post folder", o["next_step"]["sentence"])
        self.assertNotIn("preview", "\n".join(o["lines"]))

    def test_every_next_step_is_one_sentence_with_a_fixed_code(self):
        self.batch(self.bakery, [self.post(self.bakery, when=IN_3_DAYS)])
        step = self.look()["next_step"]
        self.assertEqual(sorted(step), ["code", "sentence"])
        self.assertEqual(step["code"], "preview")


class TestTheSkillsPointAtIt(unittest.TestCase):
    def test_the_start_skill_runs_it_when_someone_comes_back_or_asks_where_they_are(self):
        start = (ROOT / ".claude" / "skills" / "start" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("factory.py posting --brand <id> --json", start)
        self.assertIn("where am I", start.split("---")[1])                      # the description routes the question
        guidance = (ROOT / ".claude" / "skills" / "post" / "where-am-i.md").read_text(encoding="utf-8")
        for code in ("record-damaged", "batch-unreadable", "settle-unclear", "fix-refused", "link-accounts",
                     "retime-approved", "check-results", "preview", "export", "remake", "review", "more-shorts",
                     "all-set", "onboard", "approve-topics", "write", "plan", "compliance", "approve-scripts",
                     "write-scripts", "record", "make-clips", "sign-off", "research"):
            self.assertIn("`%s`" % code, guidance)


if __name__ == "__main__":
    unittest.main()
