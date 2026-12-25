"""The last videos scored against the brand's own usual: what is judged, what counts once, and when
no score may be shown. Every account, link and number here is invented.
"""
from __future__ import annotations

import io
import os
import sys
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands                                                    # noqa: E402
from smf.posting import hand_posted as H                                  # noqa: E402
from smf.posting import posting_cli                                       # noqa: E402
from smf.posting import results as R                                      # noqa: E402
from smf.posting import send as SEND                                      # noqa: E402
from smf.posting import state as S                                        # noqa: E402
from tests.posting_fakes import SendCase                                  # noqa: E402

NOW = datetime(2030, 3, 1, 12, tzinfo=timezone.utc)
LINKS = {"instagram": "https://www.instagram.com/reel/%s/", "tiktok": "https://www.tiktok.com/@invented/video/%s",
         "facebook": "https://www.facebook.com/reel/%s", "youtube": "https://www.youtube.com/watch?v=%s"}


class ScoreCase(SendCase):
    def video(self, name, contents=None):
        path = self.bakery.path("Inputs", "Edited", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        Path(path).write_bytes((contents or "an invented video called " + name).encode("utf-8"))
        return "Inputs/Edited/" + name

    def add(self, pid, views, file=None, platform="instagram", day=1, by_hand=False, media_type="", age=20,
            identity="person", numbers=None):
        """One post the Factory made, up on `day` of January, with numbers taken `age` days later."""
        file = file or pid + ".mp4"
        media = [self.video(file) if file.endswith(".mp4") else self.card(self.bakery, file)]
        up = datetime(2030, 1, day, 15, tzinfo=timezone.utc)
        post = self.post(self.bakery, pid, text="Words for %s." % pid, when=up.strftime("%Y-%m-%dT%H:%M:%SZ"),
                         platform=platform, media=media, media_type=media_type, identity=identity)
        post.status = "exported" if by_hand else "scheduled"
        self.batch(self.bakery, [post], pid + ".json")
        url = LINKS[platform] % pid
        measures = dict({} if views is None else {"views": views}, **(numbers or {}))
        if by_hand:
            H.mark_posted(self.bakery, pid, url, confirm=True, now=NOW)
            H.save_numbers(self.bakery, pid, {k: str(v) for k, v in measures.items()}, confirm=True,
                           now=up + timedelta(days=age))
            return
        S.append_lines(SEND.sent_log_path(self.bakery),
                       [SEND._receipt(self.bakery, pid + ".json", post, "op-" + pid, "metricool", 101, "S-" + pid)])
        self.fetched(pid, measures, platform, up, age, url, identity=identity, provider_post_id="S-" + pid)

    def fetched(self, pid, measures, platform="instagram", up=datetime(2030, 1, 1, tzinfo=timezone.utc), age=20,
                url=None, **more):
        taken = up + timedelta(days=age)
        S.append_lines(os.path.join(R.metrics_dir(self.bakery), "2030-01.jsonl"), [dict({
            "captured_at": taken.strftime("%Y-%m-%dT%H:%M:%SZ"), "capture_date": taken.strftime("%Y-%m-%d"),
            "brand": self.bakery.id, "identity": "person", "platform": platform, "provider_brand_id": 101,
            "post_id": "N-" + pid, "provider_post_id": "", "published_at": up.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "url": url or LINKS[platform] % pid, "text": "Words for %s." % pid, "metrics": measures}, **more)])

    def result(self):
        summary = R.summary(self.bakery, 30, now=NOW)
        return summary["scored"], "\n".join(summary["lines"])


class TestHowManyVideosAreEnough(ScoreCase):
    def test_four_videos_give_no_score_and_say_how_many_there_are(self):
        for n in range(4):
            self.add("v%d" % n, 100, day=n + 1)
        got, text = self.result()
        self.assertEqual((got["videos"], got["standouts"], got["weakest"], got["judged"]), ([], [], None, 0))
        self.assertIn("Not enough yet", text)
        self.assertIn("0 of the 5 videos needed", text)
        self.assertIn("Instagram has no usual yet, so nothing on it is scored: 4 of the 5", text)
        self.assertNotIn("Weakest", text)

    def test_five_posts_on_a_channel_but_only_four_videos_the_factory_knows(self):
        for n in range(4):
            self.add("v%d" % n, 100, day=n + 1)
        self.fetched("outside", {"views": 100})                          # sets the usual, cannot be scored
        got, text = self.result()
        self.assertEqual((got["videos"], got["judged"], got["outside"]), ([], 4, 1))
        self.assertIn("4 of the 5 videos needed", text)
        self.assertIn("1 video post helped set your usual but not scored", text)

    def test_exactly_five_are_scored_newest_first_and_a_runaway_does_not_move_the_usual(self):
        for n, views in enumerate((100, 50, 120, 500, 100)):
            self.add("v%d" % n, views, day=n + 1)
        got, text = self.result()
        self.assertEqual([v["score"] for v in got["videos"]], [1.0, 5.0, 1.2, 0.5, 1.0])     # the middle one is 100
        self.assertEqual([v["text_start"] for v in got["standouts"]], ["Words for v3."])     # exactly 5 times counts
        self.assertEqual(got["weakest"]["text_start"], "Words for v1.")
        self.assertIn('5.0x  2030-01-04  "Words for v3."  (Instagram 500 views, usual 100)', text)

    def test_just_under_five_times_is_no_standout_and_never_reads_as_five(self):
        for n, views in enumerate((1000, 1000, 4999, 1000, 1000)):
            self.add("v%d" % n, views, day=n + 1)
        got, text = self.result()
        self.assertEqual(got["standouts"], [])
        self.assertIn("No standout", text)
        self.assertIn("4.9x", text)

    def test_only_the_last_ten_are_shown(self):
        for n in range(12):
            self.add("v%d" % n, 100 + n, day=n + 1)
        got, text = self.result()
        self.assertEqual((len(got["videos"]), got["judged"]), (10, 12))
        self.assertNotIn("Words for v1.\"  (", text)


class TestOneClipCountsOnce(ScoreCase):
    def test_one_clip_on_three_platforms_is_one_video_with_the_average_of_its_scores(self):
        for n in range(4):
            for platform, usual in (("instagram", 100), ("tiktok", 1000), ("facebook", 10)):
                self.add("%s%d" % (platform, n), usual, file="clip%d.mp4" % n, platform=platform, day=n + 1)
        for platform, views in (("instagram", 200), ("tiktok", 3000), ("facebook", 10)):
            self.add(platform + "9", views, file="clip9.mp4", platform=platform, day=9)
        got, _text = self.result()
        self.assertEqual(got["judged"], 5)                               # fifteen posts, five videos
        self.assertEqual(len(got["videos"][0]["posts"]), 3)
        self.assertEqual(got["videos"][0]["score"], 2.0)                 # (2 + 3 + 1) / 3, each against its own usual

    def test_twelve_posts_of_four_clips_are_not_enough(self):
        for n in range(4):
            for platform in ("instagram", "tiktok", "facebook"):
                self.add("%s%d" % (platform, n), 100, file="clip%d.mp4" % n, platform=platform, day=n + 1)
            self.fetched("more%d" % n, {"views": 100})
        got, text = self.result()
        self.assertEqual((got["judged"], got["videos"]), (4, []))
        self.assertIn("4 of the 5 videos needed", text)

    def test_versions_of_a_clip_are_one_video_but_the_same_name_with_other_contents_is_not(self):
        for n in range(3):
            self.add("v%d" % n, 100, day=n + 1)
        self.add("warm", 100, file="rye__warm.mp4", day=5)
        self.add("fast", 300, file="rye__fast.mp4", day=6)
        self.assertEqual(self.result()[0]["judged"], 4)
        self.video("v0.mp4", "a different film saved under an old name")
        self.add("again", 100, file="again.mp4", day=7)
        self.assertEqual(self.result()[0]["judged"], 5)

    def test_a_plain_file_and_a_named_version_of_it_are_one_video(self):
        for n in range(3):
            self.add("v%d" % n, 100, day=n + 1)
        self.add("plain", 100, file="rye.mp4", day=5)
        self.add("fast", 100, file="rye__fast.mp4", day=6)
        got, _text = self.result()
        self.assertEqual((got["judged"], got["videos"]), (4, []))

    def test_two_posts_on_one_platform_do_not_outweigh_the_other_platform(self):
        for n in range(5):
            self.add("i%d" % n, 100, file="clip%d.mp4" % n, day=n + 1)
            self.add("t%d" % n, 100, file="clip%d.mp4" % n, platform="tiktok", day=n + 1)
        self.add("warm", 700, file="rye__warm.mp4", day=10)
        self.add("fast", 700, file="rye__fast.mp4", day=11)
        self.add("tik", 100, file="rye__warm.mp4", platform="tiktok", day=12)
        got, _text = self.result()
        self.assertEqual((got["videos"][0]["score"], got["standouts"]), (4.0, []))    # (7 + 1) / 2, not 15 / 3

    def test_two_results_claiming_one_send_belong_to_neither(self):
        for n in range(5):
            self.add("v%d" % n, 100, day=n + 1)
        self.fetched("copy", {"views": 900}, provider_post_id="S-v0")
        got, _text = self.result()
        self.assertEqual((got["judged"], got["outside"]), (4, 2))


class TestWhatIsJudged(ScoreCase):
    def test_a_few_views_never_read_as_none(self):
        for n, views in enumerate((100, 100, 100, 100, 1)):
            self.add("v%d" % n, views, day=n + 1)
        self.assertIn('Weakest: "Words for v4." at <0.1x.', self.result()[1])

    def test_a_channel_whose_usual_is_zero_is_never_divided_by(self):
        for n in range(5):
            self.add("v%d" % n, 100, day=n + 1)
            self.add("t%d" % n, 0, file="v%d.mp4" % n, platform="tiktok", day=n + 1)
        got, text = self.result()
        self.assertEqual([len(v["posts"]) for v in got["videos"]], [1] * 5)
        self.assertIn("TikTok has no usual yet, so nothing on it is scored: its middle video post has no views", text)

    def test_all_channels_at_zero_give_no_score_at_all(self):
        for n in range(6):
            self.add("v%d" % n, 0, day=n + 1)
        got, text = self.result()
        self.assertEqual(got["videos"], [])
        self.assertIn("Not enough yet", text)

    def test_zero_views_beside_other_numbers_is_missing_and_a_real_zero_counts(self):
        for n in range(5):
            self.add("v%d" % n, 100, day=n + 1)
        self.add("odd", 0, day=6, numbers={"reach": 40})
        self.add("none", None, day=7, numbers={"likes": 4})
        self.add("real", 0, day=8)
        got, text = self.result()
        self.assertEqual((got["judged"], got["no_views"], got["weakest"]["score"]), (6, 2, 0.0))
        self.assertIn("2 video posts have no view count", text)

    def test_numbers_taken_in_the_first_week_are_not_judged(self):
        for n in range(5):
            self.add("v%d" % n, 100, day=n + 1)
        self.add("early", 1, day=8, age=6)
        self.add("settled", 100, day=9, age=7)
        got, text = self.result()
        self.assertEqual((got["judged"], got["too_new"]), (6, 1))
        self.assertIn("less than 7 days", text)

    def test_pictures_and_stories_never_touch_the_usual_or_the_scores(self):
        for n in range(5):
            self.add("v%d" % n, 100, day=n + 1)
        for n in range(6):
            self.add("card%d" % n, 9000, file="card%d.png" % n, day=n + 10)
        self.add("story", 9000, day=20, media_type="story")
        self.fetched("mystery", {"views": 9000}, url="https://www.instagram.com/p/mystery/")
        got, text = self.result()
        self.assertEqual({v["score"] for v in got["videos"]}, {1.0})
        self.assertEqual((got["judged"], got["unknown"], got["weakest"]), (5, 1, None))   # all alike: no weakest
        self.assertIn("1 post was left out", text)

    def test_long_videos_and_shorts_and_two_identities_are_separate_channels(self):
        for n in range(5):
            self.add("s%d" % n, 100, platform="youtube", day=n + 1)
            self.add("l%d" % n, 5000, platform="youtube", day=n + 11, media_type="video")
        self.assertEqual({v["score"] for v in self.result()[0]["videos"]}, {1.0})
        self.add("other", 77, platform="youtube", day=25, identity="company")
        got, text = self.result()
        self.assertEqual(got["judged"], 10)
        self.assertIn("YouTube as 'company' has no usual yet", text)


class TestTypedAndFetchedNumbers(ScoreCase):
    def test_hand_posted_numbers_alone_are_scored_with_no_scheduling_service(self):
        brands.update("maple-and-main", {"accounts": {"provider": "none"}})
        for n, views in enumerate((100, 100, 100, 100, 700)):
            self.add("h%d" % n, views, day=n + 1, by_hand=True)
        got, text = self.result()
        self.assertEqual([v["score"] for v in got["videos"]], [7.0, 1.0, 1.0, 1.0, 1.0])
        self.assertIn("Instagram 700 views typed in, usual 100", text)
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(posting_cli.cli_results(["--brand", "maple-and-main"]), 0)
        self.assertIn("Standout, at least 5 times your usual", out.getvalue())

    def test_one_clip_sent_to_one_network_and_put_up_by_hand_on_another_is_one_video(self):
        for n in range(5):
            self.add("i%d" % n, 100, file="clip%d.mp4" % n, day=n + 1)
            self.add("t%d" % n, 400, file="clip%d.mp4" % n, platform="tiktok", day=n + 2, by_hand=True)
        got, _text = self.result()
        self.assertEqual(got["judged"], 5)
        self.assertEqual({len(v["posts"]) for v in got["videos"]}, {2})

    def test_fetched_numbers_for_a_post_put_up_by_hand_replace_the_typed_ones_and_keep_its_clip(self):
        for n in range(5):
            self.add("h%d" % n, 100, day=n + 1, by_hand=True)
        self.fetched("h4", {"views": 300}, up=datetime(2030, 1, 5, 15, tzinfo=timezone.utc))
        got, _text = self.result()
        self.assertEqual((got["judged"], got["outside"]), (5, 0))
        self.assertEqual(got["videos"][0]["posts"][0]["views"], 300)
        self.assertFalse(got["videos"][0]["posts"][0]["typed"])

    def test_the_same_words_on_another_account_are_never_joined(self):
        for n in range(5):
            self.add("v%d" % n, 100, day=n + 1)
        self.add("h", 100, day=6, by_hand=True, identity="company")
        self.fetched("other", {"views": 900}, text="Words for h.")       # the person's account, same words
        got, _text = self.result()
        self.assertEqual((got["judged"], got["standouts"], got["outside"]), (5, [], 1))

    def test_a_link_beats_the_same_words_whatever_the_order(self):
        for first, second in (("a", "b"), ("b", "a")):
            with self.subTest(first=first):
                for pid in (first, second):
                    self.add(pid + first, 100, day=2, by_hand=True)
                link, words = "a" + first, "b" + first
                self.fetched("x" + first, {"views": 300}, url=LINKS["instagram"] % link, text="Words for %s." % words)
                notes = H.for_summary(self.bakery, R.load_archive(self.bakery)[0], "")[1]
                self.assertEqual(notes["joined"][("instagram", "N-x" + first)], (link + ".json", link))


class TestABrandWithNoVideos(ScoreCase):
    def test_no_video_posts_means_no_word_about_video_scores(self):
        _got, text = self.result()
        self.assertNotIn("Not enough yet", text)
        self.assertNotIn("usual", text)


if __name__ == "__main__":
    unittest.main()
