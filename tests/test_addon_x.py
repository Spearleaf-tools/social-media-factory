"""The X add-on: the idea log, the rhythm, X's format traps and the weekly comparison. All invented."""
from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from smf.addons import x_growth as X
from smf.studio import topics
from tests.test_results_score import LINKS, NOW, ScoreCase

X_LINK = {"twitter": "https://x.com/invented/status/%s"}


class TestFormat(unittest.TestCase):
    def said(self, text, **more):
        return " | ".join(words for _problem, words in X.check_text(text, **more))

    def test_length_is_counted_as_x_counts_it(self):
        self.assertEqual(X.x_length("rye " * 3), 12)
        self.assertEqual(X.x_length("\U0001F35E"), 2)
        self.assertEqual(X.x_length("\U0001F469\u200d\U0001F373\U0001F1EB\U0001F1F7"), 4)    # one person, one flag
        self.assertEqual(X.x_length("see https://example.com/a/very/long/address/indeed"), 4 + 23)
        self.assertIn("limit", self.said("\U0001F35E" * 141))
        self.assertEqual(self.said("a" * 280), "")

    def test_accidental_and_chosen_links(self):
        self.assertIn("no space", self.said("We changed one command.It worked."))
        self.assertIn("no space", self.said("We changed one command.It worked.", allow_link=True))
        self.assertIn("will be a link", self.said("Order at maple-example.com today"))
        self.assertEqual(self.said("Order at maple-example.com today", allow_link=True), "")
        self.assertEqual(self.said("We proof for 18.5 hours, e.g. overnight. A U.S. recipe."), "")

    def test_a_degree_and_a_tools_name_are_words_and_not_links(self):
        self.assertEqual(self.said("Dr. Lindqvist has a Ph.D. in cereal science."), "")
        self.assertEqual(self.said("We rebuilt the site in Node.js last week."), "")
        self.assertIn("will be a link", self.said("See https://example.com/menu.pdf today"))
        self.assertIn("no space", self.said("She has a Ph.D. in bread.It shows."))

    def test_line_breaks(self):
        self.assertEqual(self.said("One.\n\nTwo.\r\n\r\nThree."), "")
        self.assertEqual(self.said("What changed:\n- flour\n- water"), "")
        self.assertIn("single line break", self.said("One.\nTwo."))
        self.assertIn("blank line", self.said("One.\n\n\nTwo."))


class TestRoutine(ScoreCase):
    def run_x(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = X.main(list(args) + ["--brand", self.bakery.id])
        return code, out.getvalue()

    def test_ideas_are_saved_word_for_word_and_used_once_posted(self):
        self.assertEqual(self.run_x("save", "--text", "The rye sold out by nine.")[0], 0)
        self.assertEqual(self.run_x("save", "--text", "x", "--proof", "PRF-9999")[0], 1)
        unused, used, _bad = X.ideas(self.bakery)
        self.assertEqual(([i["text"] for i in unused], used), (["The rye sold out by nine."], 0))
        topic = topics.new_topic("Rye", source_ref="journal:" + unused[0]["entry"])
        added, _warnings = topics.add_topics(self.bakery, "x-day", [topic])
        post = self.post(self.bakery, "a", platform="twitter")
        post.topic_id = added[0]
        self.batch(self.bakery, [post], "day.json")
        self.assertEqual(X.ideas(self.bakery)[:2], ([], 1))

    def test_two_topics_with_one_title_never_swap_their_ideas(self):
        def idea(text, day):
            self.run_x("save", "--text", text)
            entry = X.ideas(self.bakery)[0][-1]["entry"]
            row = topics.new_topic("What happened at the market", source_ref="journal:" + entry)
            topics.save_run(self.bakery, "x-2026-12-" + day, [row])      # as saved before ids were unique across runs
            return row["topic_id"]
        post = self.post(self.bakery, "a", platform="twitter")
        post.topic_id = idea("We sold out by nine.", "19")
        self.batch(self.bakery, [post], "first.json")
        self.assertEqual(idea("A chef asked for forty rolls.", "26"), post.topic_id)
        unused, used, _bad = X.ideas(self.bakery)
        self.assertEqual(([i["text"] for i in unused], used), (["A chef asked for forty rolls."], 1))
        second = self.post(self.bakery, "b", platform="twitter")
        second.topic_id = post.topic_id
        self.batch(self.bakery, [second], "second.json")
        self.assertEqual(X.ideas(self.bakery)[:2], ([], 2))

    def test_another_brands_file_is_never_read_in(self):
        theirs = Path(self.clinic.path("Brand", "note.txt"))
        theirs.parent.mkdir(parents=True, exist_ok=True)
        theirs.write_text("This document is only for the clinic.", encoding="utf-8")
        mine = Path(self.bakery.path("Brand", "note.txt"))
        mine.write_text("The rye sold out.", encoding="utf-8")
        for action in ("save", "check"):
            code, said = self.run_x(action, "--file", str(theirs))
            self.assertEqual((code, "belongs to another brand" in said), (1, True), said)
        self.assertEqual(X.ideas(self.bakery)[0], [])
        self.assertEqual(self.run_x("save", "--file", str(mine))[0], 0)

    def test_the_rhythm_has_a_default_and_can_be_changed(self):
        code, said = self.run_x("today")
        self.assertIn("2 post(s) a day, 0 of them with video", said)
        self.assertIn("Write fewer", said)
        self.assertEqual(self.run_x("set", "--posts", "1", "--video", "2")[0], 1)
        self.assertEqual(self.run_x("set", "--posts", "3", "--video", "1")[0], 0)
        self.assertIn("3 post(s) a day, 1 of them with video", self.run_x("today")[1])

    def test_posts_written_today_count_before_they_have_a_time(self):
        day = datetime(2030, 2, 1, 12, tzinfo=timezone.utc)
        added, _warnings = topics.add_topics(self.bakery, "x-2030-02-01", [topics.new_topic("Rye", source_ref="person")])
        post = self.post(self.bakery, "a", platform="twitter")
        post.topic_id = added[0]
        self.batch(self.bakery, [post], "day.json")
        self.assertIn("Already in a batch for today: 1", "\n".join(X.today(self.bakery, now=day)))

    def test_reply_accounts(self):
        self.run_x("accounts", "--add", "rye_fan", "--why", "bakes")
        self.assertIn("@rye_fan  bakes", self.run_x("accounts")[1])
        self.assertEqual(self.run_x("accounts", "--add", "not a name")[0], 1)
        self.assertIn("No accounts", self.run_x("accounts", "--drop", "@RYE_FAN")[1])

    def test_check_reads_a_batch_and_its_thread(self):
        post = self.post(self.bakery, "a", platform="twitter", text="Fine.")
        post.thread = ["Glued.Words here"]
        self.batch(self.bakery, [post], "day.json")
        code, said = self.run_x("check", "--batch", "day")
        self.assertEqual(code, 1)
        self.assertIn("a part 2", said)
        self.assertEqual(self.run_x("check", "--batch", "nothing")[0], 1)

    def test_help_and_unknown_options_do_nothing(self):
        self.assertEqual(self.run_x("save", "--help")[0], 0)
        self.assertEqual(self.run_x("save", "--txt", "x")[0], 2)
        self.assertEqual(X.ideas(self.bakery)[0], [])

    def test_review_needs_enough_posts_read_at_the_same_age(self):
        up = datetime(2030, 2, 1, tzinfo=timezone.utc)
        for n, views in enumerate((100, 200, 300, 400)):
            self.fetched("t%d" % n, {"views": views}, "twitter", up, 8, X_LINK["twitter"] % n)
        self.fetched("late", {"views": 9}, "twitter", up, 20, X_LINK["twitter"] % "late")
        said = "\n".join(X.review(self.bakery, now=NOW))
        self.assertIn("too few posts to say (4 of the 5", said)
        self.assertIn("1 post(s) with no numbers read at that age", said)
        self.fetched("t4", {"views": 600}, "twitter", up, 8, X_LINK["twitter"] % 4)
        said = "\n".join(X.review(self.bakery, now=NOW))
        self.assertIn("usual is 300 views, from 5 posts", said)
        self.assertIn("2.0x", said)
        self.assertNotIn("Too few", said)

    def test_review_compares_only_the_same_kind(self):
        with mock.patch.dict(LINKS, X_LINK):
            for n in range(5):
                self.add("v%d" % n, 100, platform="twitter", day=n + 1, age=8)
            self.add("pic", 900, file="pic.png", platform="twitter", day=9, age=8)
        said = "\n".join(X.review(self.bakery, now=NOW))
        self.assertIn("video: usual is 100 views, from 5 posts", said)
        self.assertIn("picture: too few posts to say", said)


if __name__ == "__main__":
    unittest.main()
