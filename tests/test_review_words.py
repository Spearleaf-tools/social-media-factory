"""What the review page says, from the page's own script run on made-up posts.

    python -m unittest tests.test_review_words -v
"""
import json
import shutil
import subprocess
import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from smf.onboarding_page import whats_next
from smf.studio.review import store as S
from tests.test_review import PAGE, ROOT, ReviewCase

NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Node runs the page's script")
class PageCase(ReviewCase):
    def page(self, posts, approve=(), steps=(), hash="", unseen=(), **changes):
        """The page for these posts, after a yes to `approve`. `changes` alters a post as the page receives it. What is on
        the page at the end, with every look on the way in `looks`."""
        store = S.BatchStore(self.brand, [self.batch(posts)])
        for pid in approve:
            p = store.one(pid)
            store.approve(pid, p["rev"], p["content_sha"], acknowledged=True)
        info = store.overview()
        for p in info["posts"]:
            p.update(changes.get(p["id"], {}))
        ran = subprocess.run([NODE, str(ROOT / "tests" / "review_page.js")], input=json.dumps(
                                 {"page": str(PAGE), "info": info, "steps": list(steps), "hash": hash,
                                  "unseen": list(unseen)}),
                             capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        out = json.loads(ran.stdout)
        return dict(out["looks"][-1], **out)


class TestWhenNothingIsWaiting(PageCase):
    def test_it_says_so_with_helps_own_two_sentences_to_copy(self):
        page = self.page([self.post("a"), self.post("b")], approve=("a", "b"))
        self.assertIn("All looked over", page["done"])
        self.assertIn("All looked over", page["counts"])
        self.assertIn("Nothing on this page posts anything", page["done"])
        self.assertIn("Free, and needs no account", page["done"])
        prompts = {i["id"]: i["prompt"].replace("[brand]", self.brand.name) for i in whats_next.catalogue()["items"]}
        self.assertEqual(page["copied"], [prompts["O03"], prompts["O02"]])          # book them, save them
        for words in page["copied"]:                                # a long one shows its opening, and all of it is copied
            self.assertIn(words[:words.index(". ", 60) + 1] + " …", page["done"])         # its first sentence
            self.assertNotIn(words, page["done"])

    def test_it_is_not_there_while_a_post_still_waits(self):
        for name, change in (("not read yet", {}), ("a problem to fix", {"lint_errors": ["[ERROR] x: y"]}),
                             ("an approval that stopped counting", {"status": "approved", "approval": "voided"}),
                             ("stopped by a check", {"status": "blocked"})):
            with self.subTest(name):
                page = self.page([self.post("a"), self.post("b")], approve=("a",), b=change)
                self.assertIsNone(page["done"])
                self.assertNotIn("All looked over", page["counts"])
        self.assertIsNone(self.page([])["done"])

    def test_a_post_being_remade_is_named_and_nothing_is_offered_without_an_approved_post(self):
        page = self.page([self.post("a"), self.post("b")], approve=("a",), b={"status": "regen_queued"})
        self.assertIn("1 post is being remade, and will come back here for your yes.", page["done"])
        self.assertEqual(len(page["copied"]), 2)
        page = self.page([self.post("a")], a={"status": "rejected"})
        self.assertIn("All looked over", page["done"])
        self.assertEqual(page["copied"], [])


class TestItSaysXAndPart(PageCase):
    def test_a_part_that_is_too_long_says_what_to_cut(self):
        feed = self.page([self.post("x", platform="twitter", thread=["y" * 424, "Third."])])["feed"]
        self.assertIn("Part 2 is too long for X: cut about 144 characters.", feed)
        self.assertIn("Part 2 of 3", feed)
        for shop_talk in ("twitter", "weet", "allows 280"):
            self.assertNotIn(shop_talk, feed)

    def test_the_first_part_a_whole_post_and_one_character(self):
        self.assertIn("Part 1 is too long for X: cut about 1 character.",
                      self.page([self.post("x", platform="twitter", text="y" * 281, thread=["Second."])])["feed"])
        self.assertIn("This post is too long for X: cut about 20 characters.",
                      self.page([self.post("x", platform="twitter", text="y" * 300)])["feed"])

    def test_the_other_checks_say_x_too_and_the_posts_own_words_stay(self):
        said = '[ERROR] no-tags: [tweet 2] This brand does not use mentions on twitter. - "@me on twitter"'
        feed = self.page([self.post("x", platform="twitter", thread=["Second."])], x={"lint_errors": [said]})["feed"]
        self.assertIn('Part 2: This brand does not use mentions on X. - "@me on twitter"', feed)

    def test_the_approval_notes_time_is_on_the_brands_clock_and_readable(self):
        note = S.ACKNOWLEDGED_NOTE + " (2026-12-24T23:05:09Z)."
        feed = self.page([self.post("a", sourcing="unverified")], approve=("a",), steps=["rest"], a={"feedback": note})["feed"]
        self.assertNotIn("2026-12-24T", feed)
        local = datetime(2026, 12, 24, 23, 5, tzinfo=timezone.utc).astimezone(ZoneInfo(self.brand.timezone))
        self.assertRegex(feed, r"themselves \([^)]*\b%d\b[^)]* · (?:%d|%02d):05" % (local.day, local.hour % 12 or 12, local.hour))


class TestWhatNeedsAYesComesFirst(PageCase):
    """Six posts, one in each place a post can be. Made so that by date alone the finished ones would come first."""
    ORDER = ("out", "yes", "no", "again", "read", "broken")
    CHANGES = {"out": {"status": "posted", "locked": True, "approve_block": "This post has already been posted, so it cannot be changed here."},
               "no": {"status": "rejected", "approve_block": "This post was turned down."},
               "again": {"status": "regen_queued", "approve_block": "A remake has been asked for."},
               "broken": {"lint_errors": ["[ERROR] x: y"], "approve_block": "This post has 1 problem that must be fixed."}}

    def six(self, **kw):
        posts = [self.post(pid, scheduled_time_iso="2030-01-%02dT15:00:00Z" % n) for n, pid in enumerate(self.ORDER, start=1)]
        return self.page(posts, approve=("yes",), **dict(self.CHANGES, **kw))

    def test_it_opens_on_what_needs_a_yes_the_broken_one_first_and_the_rest_behind_one_button(self):
        page = self.six(steps=["rest", "rest"])
        shut, opened, again = page["looks"]
        self.assertEqual(shut["cards"], ["broken", "read"])
        self.assertEqual(shut["rest"], "Show the 1 already approved, 1 being remade, 1 posted, 1 turned down")
        self.assertEqual(opened["cards"], ["broken", "read", "out", "yes", "no", "again"])
        self.assertEqual(opened["rest"], shut["rest"].replace("Show", "Hide"))
        self.assertEqual((again["cards"], again["rest"]), (shut["cards"], shut["rest"]))

    def test_a_post_behind_the_button_is_never_marked_as_looked_at(self):
        shut, opened = self.six(steps=["rest"], yes={"seen": False})["looks"]
        self.assertEqual(sorted(shut["seen"]), ["broken", "read"])
        self.assertEqual(sorted(set(opened["seen"])), sorted(self.ORDER))        # shown now, so looked at now
        self.assertEqual(self.page([self.post("a")], approve=("a",), a={"seen": False})["seen"], [])

    def test_every_change_still_says_which_version_it_is_about(self):
        page = self.six()
        self.assertTrue(page["sent"])
        for _pid, what, body in page["sent"]:
            self.assertIn({"seen": "content_sha"}.get(what, "rev"), body)

    def test_a_button_that_cannot_be_used_is_not_there(self):
        buttons = self.six(steps=["rest"])["buttons"]
        self.assertEqual(buttons["out"], ["Copy the words"])
        self.assertEqual(buttons["read"], ["Approve", "Edit", "Ask for a remake", "Turn down", "Copy the words"])
        self.assertEqual(buttons["broken"], buttons["read"][1:])
        self.assertEqual(buttons["yes"], ["Edit", "Ask for a remake", "Turn down", "Undo", "Copy the words"])     # it has a yes to take back
        self.assertEqual(buttons["no"], ["Edit", "Ask for a remake", "Copy the words"])

    def test_approve_waits_for_the_tick_on_unchecked_facts_as_before(self):
        grey, ticked = self.page([self.post("a", sourcing="unverified")], steps=["tick"])["looks"]
        self.assertEqual(grey["buttons"]["a"][:2], ["Approve (greyed)", "Tick the box above first"])         # and why, beside it
        self.assertEqual(ticked["buttons"]["a"][:2], ["Approve", "Edit"])
        self.assertNotIn("Tick the box", self.page([self.post("a")])["feed"])

    def test_approve_all_is_there_only_for_posts_that_were_shown(self):
        posts = [self.post("a"), self.post("b")]
        self.assertEqual(self.page(posts, approve=("b",))["all_open"], "Approve all I have seen (1)")
        self.assertIsNone(self.page(posts, approve=("a", "b"))["all_open"])

    def test_all_looked_over_stands_above_the_button(self):
        page = self.page([self.post("a"), self.post("b")], approve=("a", "b"))
        self.assertIn("All looked over", page["done"])
        self.assertEqual((page["cards"], page["rest"], page["feed"]), ([], "Show the 2 already approved", "Show the 2 already approved"))

    def test_a_link_to_one_post_opens_it_wherever_it_is(self):
        self.assertIn("yes", self.six(hash="#yes")["cards"])
        self.assertNotIn("yes", self.six(hash="#read")["cards"])


class TestWhatPassedIsNamed(PageCase):
    def test_unchecked_facts_never_sit_beside_passed_every_check(self):
        feed = self.page([self.post("a", sourcing="unverified")], a={"lint_warnings": []})["feed"]
        self.assertIn("have not been checked against your own material", feed)
        self.assertIn("Passed the wording and length checks", feed)
        self.assertNotIn("Passed every check", feed)
        self.assertIn("Passed every check", self.page([self.post("a")], a={"lint_warnings": []})["feed"])


TYPED = "MY LONG NEW VERSION"
FIRST = "Save or cancel what you are writing first."


class TestOnePressOneThing(PageCase):
    def many(self, steps, **kw):
        return self.page([self.post(p) for p in "abcd"], steps=[{"on": "a"}] + steps, **kw)

    def test_a_held_key_approves_one_post_and_a_second_press_the_next(self):
        for sly in (False, True):                            # some keyboards send a held key as new presses
            with self.subTest(sly=sly):
                page = self.many([{"key": "a", "times": 9, "sly": sly}, {"key": "a"}])
                self.assertEqual([look["status"]["a"] + look["status"]["b"] + look["status"]["c"] for look in page["looks"][2:]],
                                 ["approvedlint_passlint_pass", "approvedapprovedlint_pass"])

    def test_no_other_held_key_does_it_twice(self):
        for key in "uexrf ":
            with self.subTest(key):
                once, held = (self.many([{"key": "a"}, {"on": "a"}, {"key": key, "times": n}]) for n in (1, 7))
                self.assertEqual((held["sent"], held["boxes"], held["cards"]), (once["sent"], once["boxes"], once["cards"]))

    def test_a_double_click_approves_once_and_says_so(self):
        for detail in (0, 1):                                # 1: two quick clicks that did not count as a double click
            with self.subTest(detail=detail):
                page = self.many([{"press": ["b", "approve"], "times": 2, "detail": detail}])
                self.assertEqual([what for _id, what, _body in page["sent"] if what != "seen"], ["approve"])
                self.assertNotIn("Nothing you did was saved", page["feed"])
                self.assertEqual(page["said"], ["Approved. Press U to undo."])

    def test_the_second_click_of_a_double_click_presses_nothing_that_moved_under_it(self):
        page = self.many([{"press": ["b", "approve"]}, {"press": ["b", "edit"], "detail": 2}])
        self.assertEqual((page["status"]["b"], page["boxes"]["b"]), ("approved", {}))


class TestTypingIsNeverThrownAway(PageCase):
    def typing(self, *steps, posts=None, **kw):
        """The page after one post is being changed and `steps` were done."""
        open_ = [{"press": ["a", "edit"]}, {"type": ["a", "text", TYPED]}]
        return self.page(posts or [self.post("a"), self.post("b")], steps=open_ + list(steps), **kw)

    def test_nothing_that_draws_the_posts_again_loses_it(self):
        for step in ({"press": ["b", "edit"]}, {"press": ["b", "remake"]}, {"press": ["b", "refuse"]}, {"press": ["all-open"]},
                     {"filter": ["platform", "linkedin"]}, {"filter": ["state", "approved"]}):
            with self.subTest(step):
                page = self.typing(step)
                self.assertEqual((page["boxes"]["a"].get("text"), page["said"]), (TYPED, [FIRST]))
        page = self.typing({"on": "a"}, {"key": "e"})        # E on the post that is already open
        self.assertEqual(page["boxes"]["a"]["text"], TYPED)
        page = self.typing({"on": "a"}, {"key": "a"})        # and A does not approve the words it is about to replace
        self.assertEqual((page["boxes"]["a"]["text"], page["status"]["a"]), (TYPED, "lint_pass"))

    def test_an_editor_nobody_typed_in_stands_in_nobodys_way(self):
        page = self.page([self.post("a"), self.post("b")], steps=[{"press": ["a", "edit"]}, {"press": ["b", "edit"]}])
        self.assertEqual((page["boxes"]["a"], page["boxes"]["b"]["text"], page["said"]), ({}, self.post("b").text, []))
        page = self.page([self.post("a"), self.post("b")], steps=[{"press": ["a", "edit"]}, {"filter": ["state", "approved"]}])
        self.assertEqual(page["cards"], [])

    def test_a_save_after_the_post_moved_on_keeps_the_typing_and_the_next_save_takes_it(self):
        new = {"text": "New words.\r\nTwo lines.", "first_comment": "A newer comment."}
        page = self.typing({"disk": {"a": new}}, {"press": ["a", "save"]}, {"press": ["a", "save"]})
        refused, saved = page["looks"][-2:]
        self.assertEqual(refused["boxes"]["a"], {"text": TYPED, "first_comment": "A newer comment."})
        self.assertIn("Not saved yet", refused["feed"])
        self.assertIn("It now says: New words.", refused["feed"])
        self.assertNotIn("Nothing you did was saved", refused["feed"])
        self.assertEqual(saved["boxes"]["a"], {})
        last = [body for _id, what, body in page["sent"] if what == "edit"]
        self.assertEqual([(b["text"], b["rev"]) for b in last], [(TYPED, 0), (TYPED, 1)])
        self.assertEqual(last[1]["first_comment"], "A newer comment.")

    def test_a_thread_that_grew_meanwhile_loses_no_part(self):
        page = self.typing({"disk": {"a": {"thread": ["Two.", "Three."]}}}, {"press": ["a", "save"]}, {"press": ["a", "save"]},
                           posts=[self.post("a", platform="twitter", thread=["Two."])])
        self.assertEqual(page["sent"][-1][2]["thread"], ["Two.", "Three."])

    def test_a_note_stays_until_it_is_saved(self):
        write = [{"press": ["a", "remake"]}, {"type": ["a", "remake-note", "shorter please"]}]
        page = self.page([self.post("a"), self.post("b")], steps=write + [{"press": ["b", "edit"]}])
        self.assertEqual((page["boxes"]["a"], page["said"]), ({"remake-note": "shorter please"}, [FIRST]))
        page = self.page([self.post("a")], steps=write + [{"disk": {"a": {"text": "New."}}}, {"press": ["a", "remake-go"]},
                                                          {"press": ["a", "latest"]}])
        self.assertEqual(page["boxes"]["a"], {"remake-note": "shorter please"})
        page = self.page([self.post("a")], steps=write + [{"press": ["a", "remake-go"]}])
        self.assertEqual((page["boxes"]["a"], page["status"]["a"]), ({}, "regen_queued"))


class TestAYesIsForWhatWasShown(PageCase):
    def test_the_tick_goes_when_the_words_change(self):
        page = self.page([self.post("a", sourcing="unverified")],
                         steps=["tick", {"disk": {"a": {"text": "Other words."}}}, {"press": ["a", "approve"]}, {"on": "a"}, {"key": "a"},
                                {"press": ["a", "latest"]}])
        self.assertEqual([look["ticked"] for look in page["looks"]], [[], ["a"], ["a"], [], [], [], []])
        self.assertIn("Other words.", page["feed"])
        self.assertEqual((page["buttons"]["a"][0], page["status"]["a"]), ("Approve (greyed)", "lint_pass"))

    def test_words_under_the_changed_notice_cannot_be_approved_unread(self):
        page = self.page([self.post("a")], steps=[{"on": "a"}, {"disk": {"a": {"text": "Other words."}}}, {"key": "a"}, {"on": "a"},
                                                  {"key": "a"}, {"press": ["a", "latest"]}, {"on": "a"}, {"key": "a"}])
        self.assertEqual([look["status"]["a"] for look in page["looks"][-4:]], ["lint_pass"] * 3 + ["approved"])

    def test_after_a_lost_connection_approve_is_for_the_words_on_the_page(self):
        for name, box, words in (("remake", "remake-note", "shorter please"), ("edit", "text", TYPED)):
            with self.subTest(name):
                page = self.page([self.post("a"), self.post("b")],
                                 steps=[{"press": ["a", name]}, {"type": ["a", box, words]}, {"down": True},
                                        {"press": ["a", {"edit": "save"}.get(name, "remake-go")]},
                                        {"disk": {"b": {"text": "We close Sunday."}, "a": {"status": "approved", "approval": "current"}}},
                                        {"down": False}, {"press": ["b", "approve"]}])
                back = page["looks"][-2]
                self.assertIn("We close Sunday.", back["feed"])                 # shown before it can be approved
                self.assertEqual(back["boxes"]["a"][box], words)                # and the typing is still there, though a moved on
                self.assertEqual(page["status"]["b"], "approved")

    def test_approve_all_never_takes_other_words_than_an_open_box_shows(self):
        """While the question is open, another window puts post a back. Its editor or note was open and not typed in."""
        back = {"text": "We are closed on Fridays.", "needs_acknowledgement": False, "seen": True}
        for row in ("edit", "remake", "refuse"):
            with self.subTest(row):
                page = self.page([self.post("a", text="We are open on Fridays."), self.post("b")], a={"needs_acknowledgement": True},
                                 steps=[{"press": ["a", row]}, {"press": ["all-open"]}, {"disk": {"a": back}}, {"press": ["all-go"]},
                                        {"press": ["all-open"]}, {"press": ["all-go"]}])
                self.assertNotIn("open on Fridays", page["feed"] + str(page["boxes"]))       # nowhere, once the posts were read again
                self.assertIn("closed on Fridays", page["boxes"]["a"].get("text", page["feed"]))
                first, second = [body["posts"] for _id, what, body in page["sent"] if what == "approve-all"]
                self.assertEqual([i["id"] for i in first], ["b"])
                self.assertIn(("a", 1), [(i["id"], i["rev"]) for i in second])               # the version on the page, and only that

    def test_a_note_typed_before_the_posts_were_read_again_is_kept_under_the_new_words(self):
        for row, box in (("remake", "remake-note"), ("refuse", "refuse-note")):
            with self.subTest(row):
                page = self.page([self.post("a", text="We are open on Fridays.")],
                                 steps=[{"press": ["a", row]}, {"type": ["a", box, "wrong day"]}, {"down": True}, {"press": ["a", row + "-go"]},
                                        {"disk": {"a": {"text": "We are closed on Fridays."}}}, {"down": False}])
                self.assertEqual(page["boxes"]["a"], {box: "wrong day"})
                self.assertIn("closed on Fridays", page["feed"])
                self.assertNotIn("open on Fridays", page["feed"])

    def test_approve_all_takes_exactly_the_posts_it_counted(self):
        page = self.page([self.post("a"), self.post("b")], unseen=["b"],
                         steps=[{"press": ["all-open"]}, {"look": "b"}, {"press": ["all-go"]}])
        self.assertEqual(page["looks"][1]["go"], "Approve 1")
        self.assertIn("b", page["seen"])                     # looked at while the question was open
        body = next(body for _id, what, body in page["sent"] if what == "approve-all")
        self.assertEqual([(i["id"], i["rev"], bool(i["content_sha"])) for i in body["posts"]], [("a", 0, True)])


class TestTheCountsAgree(PageCase):
    def test_the_line_and_the_box_say_the_same_when_nothing_needs_a_yes(self):
        done = {"locked": True, "seen": False}
        page = self.page([self.post(p) for p in "abcde"], approve=tuple("abcde"), a={"seen": False},
                         d=dict(done, status="scheduled"), e=dict(done, status="posted"))
        self.assertEqual(page["counts"], "All looked over · 3 approved, waiting to go out · 1 scheduled · 1 posted")
        self.assertIn("3 posts are approved and waiting to go out.", page["done"])

    def test_while_something_waits_it_says_how_far_they_are(self):
        page = self.page([self.post(p) for p in "abc"], approve=("a",), b={"lint_errors": ["[ERROR] x: y"]})
        self.assertRegex(page["counts"], r"^\d of 3 looked at · 1 to fix · 1 approved, waiting to go out$")


if __name__ == "__main__":
    unittest.main()
