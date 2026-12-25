"""One first comment per platform: it is checked and saved once, sits on every new post before a person
approves it, never changes a post that exists, and gets onto a booked post only after a person approved
exactly that version, with the old booking standing until then.

    python -m unittest tests.test_first_comment -v

Every account, id, post and comment in here is invented. Nothing talks to a real service.
"""
from __future__ import annotations

import io
import os
import sys
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands                                                    # noqa: E402
from smf.posting import change as CH                                      # noqa: E402
from smf.posting import first_comment as FC                               # noqa: E402
from smf.posting import promote as PR                                     # noqa: E402
from smf.posting import results as R                                      # noqa: E402
from smf.posting import send as SEND                                      # noqa: E402
from smf.posting.ledger import Ledger                                     # noqa: E402
from smf.studio import batch_cli                                          # noqa: E402
from smf.studio import posts as P                                         # noqa: E402
from smf.studio.review.store import BatchStore, Refusal                   # noqa: E402
from smf.youtube import video as V                                        # noqa: E402
from smf.youtube.youtube_cli import cli_youtube                           # noqa: E402
from tests import test_promote, test_shorts                               # noqa: E402
from tests.posting_fakes import SendCase, approve, http_error, statuses                      # noqa: E402
from tests.test_change_post import TIMED_OUT, Changes                     # noqa: E402

WORDS = "Classes are on Saturdays. Ask us for a place."
OTHER = "Tell us which loaf you bake."


class Case(Changes, SendCase):
    def cli(self, *args, brand="maple-and-main"):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(
                FC.A, "open_provider", side_effect=lambda _b, allow_writes=False: self.provider(allow_writes)):
            code = FC.cli_first_comment(["--brand", brand] + list(args))
        self.bakery = brands.load("maple-and-main")
        return code, out.getvalue()

    def keep(self, platform="facebook", words=WORDS):
        FC.save(self.bakery, platform, words)
        self.bakery = brands.load(self.bakery.id)

    def files(self):
        return {str(p): p.read_bytes() for p in Path(self.bakery.home).rglob("*") if p.is_file()}


class TestSaving(Case):
    def test_a_preview_saves_nothing_and_a_yes_saves_exactly_those_words(self):
        before = self.files()
        code, said = self.cli("--platform", "facebook", "--text", WORDS)
        self.assertEqual((code, self.files()), (0, before), said)
        self.assertIn("Nothing was saved", said)
        code, said = self.cli("--platform", "facebook", "--text", WORDS, "--confirm")
        self.assertEqual((code, FC.saved(self.bakery)), (0, {"facebook": WORDS}), said)
        self.assertIn(WORDS, self.cli()[1])
        code, said = self.cli("--platform", "facebook", "--clear")
        self.assertEqual((code, FC.saved(self.bakery)), (0, {"facebook": WORDS}), said)
        self.cli("--platform", "facebook", "--clear", "--confirm")
        self.assertEqual(FC.saved(self.bakery), {})
        self.assertIn("no first comment saved", self.cli()[1])

    def test_words_that_no_post_could_carry_are_refused_with_the_reason(self):
        for platform, words, reason in (
                ("facebook", "We supply Harbour Street Cafe.", "Harbour Street Cafe"),
                ("facebook", "We increased revenue by 987%.", "987"),
                ("facebook", "Ask Stride Physio about it.", "another brand"),
                ("tiktok", "x" * 151, "150"),
                ("twitter", WORDS, "cannot add a first comment on twitter"),
                ("pinterest", WORDS, "cannot add a first comment on pinterest")):
            before = self.files()
            code, said = self.cli("--platform", platform, "--text", words, "--confirm")
            self.assertEqual((code, self.files()), (1, before), said)
            self.assertIn(reason, said)

    def test_a_regulated_claim_without_the_disclaimer_is_refused(self):
        code, said = self.cli("--platform", "instagram", "--text", "Our plan cures knee pain.", "--confirm", brand="stride-physio")
        self.assertEqual((code, FC.saved(brands.load("stride-physio"))), (1, {}), said)

    def test_a_link_is_only_a_warning_where_it_cannot_be_tapped(self):
        link = "Book a class: https://maple.example/classes"
        for platform, warned in (("instagram", True), ("tiktok", True), ("facebook", False), ("youtube", False)):
            code, said = self.cli("--platform", platform, "--text", link, "--confirm")
            self.assertEqual((code, "cannot be tapped" in said), (0, warned), said)

    def test_half_a_command_is_explained(self):
        for args in (("--platform", "facebook"), ("--text", WORDS), ("--clear",), ("--confirm",), ("--limit", "1"),
                     ("--booked", "--limit", "0"), ("--platform", "facebook", "--text", "  "),
                     ("--booked", "--platform", "facebook")):
            before = self.files()
            self.assertEqual((self.cli(*args)[0], self.files()), (1, before), args)


class TestNewPosts(Case):
    def add(self, platform, *extra, text="Rye is out at seven."):
        draft = Path(self.tmp.name, "draft.txt")
        draft.write_text(text, encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            code = batch_cli.main(["add", "--brand", self.bakery.id, "--batch", "new", "--identity",
                                   "company" if platform == "facebook" else "person", "--platform", platform, "--draft", str(draft),
                                   "--allow-problems"] + list(extra))
        self.assertEqual(code, 0, out.getvalue())
        return P.load_batch(self.bakery.path("Output", "batches", "new.json"), self.bakery.id)[0][-1], out.getvalue()

    def test_a_written_post_gets_it_and_what_was_given_always_wins(self):
        self.keep()
        self.keep("instagram", OTHER)
        post, said = self.add("facebook")
        self.assertEqual(post.first_comment, WORDS)
        self.assertIn(WORDS, said)
        self.assertEqual(self.add("facebook", "--first-comment", OTHER, text="Second.")[0].first_comment, OTHER)
        self.assertEqual(self.add("facebook", "--first-comment", "", text="Third.")[0].first_comment, "")
        self.assertEqual(self.add("instagram", "--media-type", "story", text="Fourth.")[0].first_comment, "")
        self.assertEqual(self.add("instagram", text="Fifth.")[0].first_comment, OTHER)

    def test_it_is_checked_again_on_every_post(self):
        self.keep()
        brands.update(self.bakery.id, {"never_mention": ["Saturdays"]})
        post, _said = self.add("facebook")
        self.assertEqual(post.status, "draft")
        self.assertIn("first comment", " ".join(post.lint_errors))

    def test_a_post_that_exists_is_never_filled_in(self):
        path = self.batch(self.bakery, [self.post(self.bakery, platform="facebook", identity="company")])
        before = Path(path).read_bytes()
        self.cli("--platform", "facebook", "--text", WORDS, "--confirm")
        self.assertEqual(Path(path).read_bytes(), before)
        with redirect_stdout(io.StringIO()):
            batch_cli.main(["check", "--brand", self.bakery.id, "--batch", "week-1"])
        post = P.load_batch(path, self.bakery.id)[0][0]
        self.assertEqual((post.first_comment, P.approval_state(post)), ("", "current"))

    def test_a_long_youtube_video_starts_with_it(self):
        self.keep("youtube")
        brief = V.new_video(self.bakery, "How to feed a sourdough starter", identity="person")
        self.assertEqual(V.load(self.bakery, brief["video_id"])["release"]["first_comment"], WORDS)

        def set_(*args):
            with redirect_stdout(io.StringIO()):
                cli_youtube(["set", "--brand", self.bakery.id, "--video", brief["video_id"]] + list(args))
            return V.load(self.bakery, brief["video_id"])["release"]["first_comment"]
        self.assertEqual(set_("--made-for-kids", "no"), WORDS)
        self.assertEqual(set_("--made-for-kids", "yes"), "")
        self.assertEqual(set_("--first-comment", OTHER), OTHER)
        self.assertEqual(set_("--first-comment", ""), "")

    def test_every_tool_that_makes_posts_starts_in_the_one_place(self):
        """A new tool that builds a Post itself would skip the saved comment. The three listed are not new posts: a
        saved batch being read, a draft or a script being checked, and a video whose brief already carries it."""
        found = {str(p.relative_to(ROOT)).replace(os.sep, "/") for p in (ROOT / "smf").rglob("*.py")
                 for line in p.read_text(encoding="utf-8").splitlines()
                 if "Post(" in line.replace("new_post(", "") and not line.lstrip().startswith(("#", "class ", "def "))}
        self.assertEqual(found, {"smf/studio/posts.py", "smf/studio/contract.py", "smf/youtube/approvals.py",
                                 "smf/posting/first_comment.py"})


class TestAShortADay(test_shorts.ShortsCase):
    def test_each_short_gets_the_one_for_its_platform(self):
        for platform in ("youtube", "tiktok"):
            FC.save(self.bakery, platform, WORDS)
        self.bakery = brands.load(self.bakery.id)
        self.drop("rye-loaf")
        posts = self.plan()["posts"]
        self.assertTrue(posts)
        for p in posts:
            self.assertEqual(p.first_comment, WORDS if p.platform in ("youtube", "tiktok") else "", p.platform)


# ============================================================================= posts that are booked
class Booked(Case):
    WHEN = "2030-01-05T15:00:00Z"

    def book(self, *posts, name="week-1.json"):
        posts = list(posts) or [self.fb()]
        path = self.batch(self.bakery, posts, name)
        self.assertEqual(SEND.schedule_batch(self.bakery, path, self.provider(True), confirm=True)["counts"], {"sent": len(posts)})
        self.age()
        self.keep()
        self.service.order.clear()
        return path

    def fb(self, pid="p1", text="Rye is out at seven.", when=WHEN, **kw):
        return self.post(self.bakery, pid, text, when, identity="company", platform="facebook", **kw)

    def run_booked(self, confirm=True, limit=None):
        return FC.run_booked(self.bakery, self.provider(confirm), confirm, limit)

    def outcomes(self, *args, **kw):
        return [r["outcome"] for r in self.run_booked(*args, **kw)["rows"]]

    def store(self, name="week-1.json"):
        return BatchStore(self.bakery, [self.bakery.path("Output", "batches", P.NEW_VERSIONS, name)])

    def say_yes(self, pid="p1", name="week-1.json"):
        store = self.store(name)
        shown = store.one(pid)
        self.assertEqual(shown["approve_block"], "")
        return store.approve(pid, shown["rev"], shown["content_sha"], acknowledged=shown["needs_acknowledgement"])

    def entries(self):
        return self.service.calendar["102"]

    def comments(self):
        return [body.get("firstCommentText", "") for _a, body in self.service.accepted]

    def now(self, path, pid="p1"):
        return next(p for p in P.load_batch(path, self.bakery.id)[0] if p.id == pid)

    def test_a_preview_writes_nothing_and_says_what_would_happen(self):
        self.book()
        before = self.files()
        code, said = self.cli("--booked")
        self.assertEqual((code, self.files(), self.service.order), (0, before, []), said)
        self.assertIn("nobody has approved it yet", said)
        self.assertIn("without it, from this computer's record: 1", self.cli()[1])

    def test_nothing_is_touched_until_a_person_approved_that_very_version(self):
        path = self.book()
        before = Path(path).read_bytes()
        code, said = self.cli("--booked", "--confirm")
        self.assertEqual(code, 0, said)
        self.assertIn("review --brand maple-and-main \"first-comments/week-1.json\"", said)
        self.assertEqual(self.outcomes(), [FC.WAITING])                     # asked again: still waiting, not offered twice
        self.assertEqual((self.service.order, Path(path).read_bytes()), ([], before))
        shown = self.store().one("p1")
        self.assertEqual((shown["first_comment"], shown["approval"], shown["status"]), (WORDS, "none", "lint_pass"))

        self.say_yes()
        self.assertEqual(self.outcomes(confirm=False), ["would"])
        self.assertEqual(self.service.order, [])
        self.assertEqual(self.outcomes(), ["changed"])
        self.assertEqual(self.service.order, ["delete", "upload", "post"])
        self.assertEqual((self.comments(), len(self.entries())), (["", WORDS], 1))
        old, new = [body for _a, body in self.service.accepted]
        for part in ("text", "publicationDate", "providers"):
            self.assertEqual(old[part], new[part])
        post = self.now(path)
        self.assertEqual((post.status, post.first_comment, P.approval_state(post)), ("scheduled", WORDS, "current"))
        self.assertEqual(self.store().one("p1")["status"], "scheduled")     # and it cannot be approved a second time
        self.assertEqual(self.run_booked()["rows"], [])
        self.assertEqual(SEND.schedule_batch(self.bakery, path, self.provider(True), confirm=True)["counts"], {"skipped": 1})
        self.assertEqual(len(self.service.accepted), 2)

    def test_a_link_in_the_comment_says_which_post_it_was_and_is_not_changed_again(self):
        words = "Book here: https://mapleandmain.example/classes"
        self.bakery = brands.update(self.bakery.id, {"business": {"website": "https://mapleandmain.example"}})
        path = self.book()
        text = self.now(path).text
        FC.save(self.bakery, "facebook", words)
        self.bakery = brands.load(self.bakery.id)
        self.assertEqual(self.outcomes(), ["offered"])
        self.say_yes()
        self.assertEqual(self.outcomes(), ["changed"])
        self.assertIn("utm_content=p1", self.comments()[-1])
        self.assertEqual(self.now(path).text, text)                 # only the comment is new
        self.assertEqual(FC.survey(self.bakery)["lacking"], [])
        FC.save(self.bakery, "facebook", words + "/spring")         # ours, tag and all, so new words may replace it
        self.assertEqual(len(FC.survey(brands.load(self.bakery.id))["lacking"]), 1)

    def test_the_new_version_cannot_be_sent_as_a_post_of_its_own(self):
        self.book()
        self.run_booked()
        self.say_yes()
        copy = self.bakery.path("Output", "batches", P.NEW_VERSIONS, "week-1.json")
        self.assertEqual(SEND.schedule_batch(self.bakery, copy, self.provider(True), confirm=True)["counts"], {"already-sent": 1})
        self.assertEqual(len(self.service.accepted), 1)

    def test_a_booked_post_in_its_own_batch_is_still_locked_on_the_review_page(self):
        path = self.book()
        posts, meta = P.load_batch(path, self.bakery.id)
        posts[0].status = "lint_pass"                                        # a batch that lags the record
        P.save_batch(posts, path, meta)
        store = BatchStore(self.bakery, [path])
        shown = store.one("p1")
        with self.assertRaises(Refusal):
            store.approve("p1", shown["rev"], shown["content_sha"], acknowledged=True)

    def test_limit_counts_posts_and_starts_with_the_approved_ones(self):
        path = self.book(self.fb(), self.fb("p2", "Olive bread on Friday.", "2030-01-06T15:00:00Z"),
                         self.fb("p3", "Seeded rolls are back.", "2030-01-07T15:00:00Z"))
        self.assertEqual(self.outcomes(limit=1), ["offered"])
        self.assertEqual(self.outcomes(), [FC.WAITING, "offered", "offered"])
        self.say_yes("p3")
        report = self.run_booked(limit=1)
        self.assertEqual([(r["post_id"], r["outcome"]) for r in report["rows"]], [("p3", "changed")])
        self.assertEqual(report["more"], 2)
        self.assertEqual([self.now(path, p).first_comment for p in ("p1", "p2", "p3")], ["", "", WORDS])

    def test_posts_nobody_should_touch_are_left_alone(self):
        self.book()
        entry = self.entries()[0]
        for change, reason in (({"text": "Edited there."}, "someone changed it"), ({"id": 1}, "not on the scheduling"),
                               ({"firstCommentText": "Theirs."}, "another first comment"),
                               ({"providers": [{"network": "facebook", "status": "PUBLISHED"}]}, "already gone out"),
                               ({"publicationDate": {"dateTime": "2020-01-01T09:00:00", "timezone": "UTC"}}, "too close"),
                               ({"publicationDate": {"dateTime": (datetime.now(timezone.utc) + timedelta(minutes=90))
                                                     .strftime("%Y-%m-%dT%H:%M:%S"), "timezone": "UTC"}}, "too close")):
            with mock.patch.dict(entry, change):
                row = self.run_booked()["rows"][0]
                self.assertEqual((row["outcome"], self.service.order), ("refused", []), row)
                self.assertIn(reason, row["say"])
        self.service.calendar_is_down = True
        self.assertEqual(self.outcomes(), ["refused"])
        self.assertFalse(os.path.exists(self.bakery.path("Output", "batches", P.NEW_VERSIONS)))

    def test_an_edit_in_the_service_after_the_yes_still_stops_it(self):
        self.book()
        self.run_booked()
        self.say_yes()
        for change in ({"text": "Edited there."}, {"firstCommentText": "Theirs."}):
            with mock.patch.dict(self.entries()[0], change):
                self.assertEqual(self.outcomes(), ["refused"])
        self.assertEqual(self.service.order, [])

    def test_an_unclear_or_past_send_and_a_comment_of_its_own_are_left_alone(self):
        self.book(self.fb(first_comment="Ask for Rowan."), self.fb("p2", "Second.", "2030-01-06T15:00:00Z"))
        led = Ledger(self.bakery)
        key = next(k for k, o in led.all().items() if o["post_id"] == "p2")
        led.mark_unknown(key, "invented")
        report = self.run_booked()
        self.assertEqual((report["rows"], len(report["left"])), ([], 1))
        self.assertIn("of its own", report["left"][0][1])

    def test_new_saved_words_replace_the_old_saved_ones_and_ask_again(self):
        path = self.book()
        self.run_booked()
        self.say_yes()
        self.keep(words=OTHER)                                               # saved after that yes: it no longer counts
        self.assertEqual(self.outcomes(), ["offered"])
        self.say_yes()
        self.assertEqual(self.outcomes(), ["changed"])
        self.keep(words=WORDS)
        self.assertEqual(self.outcomes(), ["offered"])                       # it carries saved words, not a person's own
        self.assertEqual(self.now(path).first_comment, OTHER)

    def test_no_means_no_and_other_edits_do_not_ride_along(self):
        self.book(self.fb(), self.fb("p2", "Olive bread on Friday.", "2030-01-06T15:00:00Z"))
        self.run_booked()
        store = self.store()
        store.reject("p1", store.one("p1")["rev"], "not on this one")
        shown = store.edit("p2", store.one("p2")["rev"], text="Other words entirely.")
        self.assertIn("already went out", shown["approve_block"])            # the page itself refuses that yes
        path, posts, meta = FC._versions(self.bakery, {"batch": "week-1.json"})
        approve(next(p for p in posts if p.id == "p2"))                      # so another tool forced it
        P.save_batch(posts, path, meta)
        report = self.run_booked()
        self.assertEqual([r["outcome"] for r in report["rows"]], ["refused"])
        self.assertIn("more than its first comment", report["rows"][0]["say"])
        self.assertIn("turned down", report["left"][0][1])
        self.assertEqual(self.service.order, [])

    def test_a_comment_the_person_reworded_for_one_post_is_the_one_that_goes_out(self):
        self.book()
        self.run_booked()
        store = self.store()
        store.edit("p1", store.one("p1")["rev"], first_comment=OTHER)
        self.say_yes()
        self.assertEqual((self.outcomes(), self.comments()), (["changed"], ["", OTHER]))

    def test_every_check_of_the_new_booking_comes_before_the_old_one_is_touched(self):
        def picture():
            Path(self.bakery.path("Output", "visuals", "card.png")).write_bytes(b"a different picture")

        def account():
            self.service.accounts[1]["facebookPageId"] = "000999"

        def booked_by_someone():
            self.entries().append(dict(self.entries()[0], id=77, publicationDate={"dateTime": "2029-12-28T09:00:00",
                                                                                  "timezone": "UTC"}))

        def too_long():
            path, posts, meta = FC._versions(self.bakery, {"batch": "week-1.json"})
            posts[0].first_comment = "x" * 8001
            posts[0].approved_text_sha = P.approval_sha(posts[0])
            P.save_batch(posts, path, meta)
        with mock.patch.object(SEND, "_today", return_value=date(2030, 1, 1)):
            for spoil in (picture, account, booked_by_someone, too_long):
                with self.subTest(spoil.__name__):
                    self.fresh()
                    self.book()
                    self.run_booked()
                    self.say_yes()
                    spoil()
                    self.assertEqual((self.outcomes(), self.service.order), (["refused"], []))
                    self.assertEqual([o["state"] for o in Ledger(self.bakery).all().values()], ["sent"])

    def test_a_crash_between_the_pull_back_and_the_new_booking_loses_nothing(self):
        for where in ("finish", "_book_again"):
            with self.subTest(where):
                self.fresh()
                path = self.book()
                self.run_booked()
                self.say_yes()
                with mock.patch.object(CH, where, side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                    self.run_booked()
                self.assertEqual((self.service.order, self.entries()), (["delete"], []))
                self.assertIn("NOT booked again yet", self.cli()[1])
                before = self.files()
                self.assertEqual(self.outcomes(confirm=False), ["would"])
                self.assertEqual(self.files(), before)
                self.assertEqual(self.outcomes(), ["changed"])
                self.assertEqual((self.comments(), len(self.entries())), (["", WORDS], 1))
                self.assertEqual((self.now(path).status, P.approval_state(self.now(path))), ("scheduled", "current"))

    def test_an_unclear_pull_back_books_nothing_until_the_calendar_settles_it(self):
        path = self.book(self.fb(), self.fb("p2", "Second.", "2030-01-06T15:00:00Z"))
        self.run_booked()
        self.say_yes()
        self.say_yes("p2")
        self.service.delete_then_fail_with = TIMED_OUT
        report = self.run_booked()
        self.assertEqual(([r["outcome"] for r in report["rows"]], report["more"]), (["unclear"], 1))
        self.assertEqual(self.service.order, ["delete"])
        self.age()
        self.assertEqual(self.check_results()["book_again"], ["p1"])
        self.assertEqual((self.now(path).status, self.now(path).first_comment), ("approved", WORDS))
        self.assertEqual(self.outcomes(), ["changed", "changed"])
        self.assertEqual(self.comments(), ["", "", WORDS, WORDS])

    def test_a_new_booking_that_is_refused_stops_the_run_and_the_next_one_picks_it_up(self):
        path = self.book(self.fb(), self.fb("p2", "Second.", "2030-01-06T15:00:00Z"))
        self.run_booked()
        self.say_yes()
        self.say_yes("p2")
        self.service.fail_next_post_with = http_error(400)
        report = self.run_booked()
        self.assertEqual(([r["outcome"] for r in report["rows"]], len(self.entries())), (["half-done"], 1))
        self.assertIn("NOT made", report["rows"][0]["say"])
        self.assertEqual(self.outcomes(), ["changed", "changed"])
        self.assertEqual((statuses(self.bakery, path), len(self.entries())), ({"p1": "scheduled", "p2": "scheduled"}, 2))

    def test_a_calendar_that_still_shows_the_old_booking_does_not_stand_in_for_the_new_one(self):
        path = self.book()
        self.run_booked()
        self.say_yes()
        old = dict(self.entries()[0])
        self.service.fail_next_post_with = TIMED_OUT                         # the new booking never arrived
        self.assertEqual(self.outcomes(), ["unclear"])
        self.entries().append(old)                                           # and the old one lingers there
        self.age()
        self.assertEqual(self.check_results()["not_found"], ["p1"])
        self.assertEqual(self.now(path).status, "approved")
        self.assertEqual((self.outcomes(), self.comments()), (["changed"], ["", WORDS]))

    def test_a_later_pull_back_does_not_bring_the_old_yes_back(self):
        path = self.book()
        self.run_booked()
        self.say_yes()
        self.assertEqual(self.outcomes(), ["changed"])
        self.age()
        self.assertEqual(self.change()["outcome"], "taken-back")
        self.assertEqual((self.now(path).status, self.now(path).approved_at), ("lint_pass", ""))
        self.assertEqual(self.run_booked()["rows"], [])

    def test_two_batches_that_share_an_id_are_kept_apart(self):
        one = self.book()
        two = self.book(self.fb(text="Second.", when="2030-01-06T15:00:00Z"), name="week-2.json")
        self.run_booked()
        self.say_yes(name="week-2.json")
        self.assertEqual(self.outcomes(), ["changed", FC.WAITING])
        self.assertEqual((self.now(one).first_comment, self.now(two).first_comment), ("", WORDS))


class TestTheTestLoop(test_promote.LoopCase):
    def test_its_posts_start_with_the_saved_comment_too(self):
        for platform in ("tiktok", "youtube"):
            FC.save(self.bakery, platform, WORDS)
        self.bakery = brands.load(self.bakery.id)
        test_promote.TestPromotingTheWinner.decided(self)
        for posts in (P.load_batch(p, self.bakery.id)[0] for p in R.batch_files(self.bakery)):
            self.assertEqual({p.first_comment for p in posts}, {WORDS})
        promoted = PR.plan_promotion(self.bakery, today=test_promote.TODAY)["posts"]
        self.assertTrue(promoted)
        for p in promoted:
            self.assertEqual(p.first_comment, WORDS if p.platform == "youtube" else "", p.platform)


if __name__ == "__main__":
    unittest.main()
