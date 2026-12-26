"""The watch list: one yes per account, the whole price before anything is pulled, runs that fit their tool's limit, and a
round that keeps what was paid for. No network: the service, the accounts and the videos are invented."""
from __future__ import annotations

import io
import json
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from smf.research import apify, numbers, research_cli, store, watch_list, youtube_now
from smf.research.apify import ApifyError
from smf.studio.files import StudioError
from tests.test_research import NOW, TODAY, FakeApify, FakeResponse, ResearchCase, http_error, reel


class PerAccount(FakeApify):
    """Answers each run with the videos of the accounts that run asked for. `failing` maps a run number to an error."""

    def __init__(self, log, videos):
        FakeApify.__init__(self, log)
        self.videos, self.failing = videos, {}

    def __call__(self, req, timeout=None):
        if req.get_method() == "POST" and req.full_url.split("?")[0].endswith("/runs"):
            n = len(self.starts) + 1
            self.fail_start_with = self.failing.get(n)
            body = json.loads(req.data.decode("utf-8"))
            names = body.get("username") or body.get("profiles") or body.get("channels")
            self.items = [v for name in names for v in self.videos.get(name, [])]
        return FakeApify.__call__(self, req, timeout)


def reels(owner, views, start=0, days_ago=30):
    return [dict(reel(start + i, v, days_ago=days_ago, owner=owner), url="https://example.com/%s/%d" % (owner, start + i))
            for i, v in enumerate(views)]


def long_videos(handle, views, days_ago):
    when = [reel(0, 1, days_ago=d)["timestamp"] for d in days_ago]
    return [{"videoId": "%s%d" % (handle, i), "videoUrl": "https://example.com/%s/%d" % (handle, i), "title": "Invented %d" % i,
             "channelHandle": handle, "viewCount": v, "publishedDate": when[i]} for i, v in enumerate(views)]


class WatchCase(ResearchCase):
    def setUp(self):
        ResearchCase.setUp(self)
        self.videos = {}
        self.service = PerAccount(self.log, self.videos)
        self.file = Path(self.bakery.path("Studio", "watch-list.json"))

    def add(self, *names, platform="instagram", **kw):
        for name in names:
            watch_list.add(self.bakery, name, platform, "shows the whole bake", kw.pop("same", "buyer"), today=TODAY, **kw)

    def pull(self, **kw):
        return watch_list.pull(self.bakery, client=self.client(), today=TODAY, now=NOW, **kw)

    def cli(self, *args):
        out = io.StringIO()
        with mock.patch("sys.stdout", out), mock.patch("sys.stderr", io.StringIO()):
            try:
                code = research_cli.cli_research(list(args))
            except SystemExit as e:
                code = e.code
        return code, out.getvalue()


class TestTheSavedList(WatchCase):
    def test_add_list_and_remove(self):
        code, said = self.cli("watch-add", "--brand", "maple-and-main", "--handle", "@Invented.Baker", "--platform",
                              "instagram", "--same", "buyer", "--why", "shows the whole bake", "--size", "12K")
        self.assertEqual(code, 0, said)
        saved = json.loads(self.file.read_text(encoding="utf-8"))["accounts"]
        self.assertEqual([(a["handle"], a["platform"], a["same"], a["size"], a["last_checked"]) for a in saved],
                         [("Invented.Baker", "instagram", "buyer", "12K", "")])
        self.assertTrue(saved[0]["added"])
        self.assertIn("same buyer. shows the whole bake. Size: 12K.", said)
        self.assertIn("last checked never", said)
        with self.assertRaises(store.ResearchError):
            self.add("invented.baker")                                  # the same account twice
        self.assertEqual(self.cli("watch-remove", "--brand", "maple-and-main", "--handle", "invented.baker")[0], 0)
        self.assertEqual(watch_list.load(self.bakery), [])
        with self.assertRaises(store.ResearchError):
            watch_list.remove(self.bakery, "invented.baker")
        self.assertEqual(self.service.requests, [])

    def test_linkedin_and_x_are_refused_with_the_reason(self):
        for platform, words in (("linkedin", "no tool that collects"), ("x", "only search for words"),
                                ("Twitter", "only search for words"), ("pinterest", "Instagram, TikTok and YouTube")):
            code, said = self.cli("watch-add", "--brand", "maple-and-main", "--handle", "someone", "--platform", platform,
                                  "--same", "buyer", "--why", "x")
            self.assertEqual(code, 1)
            self.assertIn(words, said)
        self.assertFalse(self.file.exists())

    def test_what_cannot_be_pulled_is_not_saved(self):
        for args in (("https://example.com/a", "instagram", "why", "buyer"), ("two names", "tiktok", "why", "buyer"),
                     ("baker", "instagram", " ", "buyer"), ("baker", "youtube", "why", "buyer"),
                     ("baker", "tiktok", "why", "buyer", "long")):
            with self.assertRaises(store.ResearchError):
                watch_list.add(self.bakery, *args)
        self.assertFalse(self.file.exists())

    def test_a_youtube_channel_can_be_listed_for_both_and_removing_asks_which(self):
        self.add("baker", platform="youtube", videos="shorts")
        self.add("baker", platform="youtube", videos="long")
        with self.assertRaises(store.ResearchError) as cm:
            watch_list.remove(self.bakery, "baker")
        self.assertIn("more than once", str(cm.exception))
        watch_list.remove(self.bakery, "baker", videos="long")
        self.assertEqual([a["videos"] for a in watch_list.load(self.bakery)], ["shorts"])

    def test_a_damaged_list_is_reported_and_left_exactly_as_it_is(self):
        for bad in ("{oops", "[]", '{"accounts": "none"}', '{"accounts": [{"handle": "a", "platform": "linkedin"}]}'):
            self.file.parent.mkdir(exist_ok=True)
            self.file.write_text(bad, encoding="utf-8")
            for act in (lambda: self.add("baker"), lambda: watch_list.remove(self.bakery, "a"),
                        lambda: watch_list.show(self.bakery), lambda: self.pull(confirm=True)):
                with self.assertRaises((StudioError, store.ResearchError)) as cm:
                    act()
                self.assertIn("damaged", str(cm.exception))
            self.assertEqual(self.file.read_text(encoding="utf-8"), bad)
        code, said = self.cli("watch-list", "--brand", "maple-and-main")
        self.assertEqual(code, 1)
        self.assertIn("damaged", said)
        self.assertEqual(self.service.requests, [])

    def test_names_in_the_brands_file_are_suggested_and_never_added(self):
        self.assertEqual(watch_list.suggestions(self.clinic), [])       # a brand saved before these questions existed
        self.bakery.data.setdefault("audience", {})["watches"] = ["An invented bread channel"]
        self.bakery.data["influences"] = [{"name": "An invented baker", "why": "pace"}]
        said = watch_list.show(self.bakery)
        self.assertIn("An invented bread channel (their buyer watches)", said)
        self.assertIn("An invented baker: pace (inspires them)", said)
        self.assertEqual(watch_list.load(self.bakery), [])
        self.assertFalse(self.file.exists())


class TestThePriceOfARound(WatchCase):
    def test_ten_and_twenty_accounts_are_split_under_the_cap_and_priced_before_anything_is_pulled(self):
        # (accounts, accounts in each run, estimate, the most it can be charged)
        for n, split, usd, ceiling, said in ((10, [6, 4], 0.782, 1.28, "about 79 cents"),
                                             (20, [6, 6, 6, 2], 1.564, 2.57, "about $1.56")):
            self.add(*["baker%d" % i for i in range(len(watch_list.load(self.bakery)), n)])
            del self.log[:]
            out = self.pull()
            text = "\n".join(self.log)
            self.assertIs(out["ran"], False)
            self.assertAlmostEqual(out["estimate"]["usd"], usd)
            self.assertAlmostEqual(out["estimate"]["ceiling_usd"], ceiling)
            self.assertIn("%d accounts, up to 30 videos each, in %d runs" % (n, len(split)), text)
            self.assertIn("Estimated cost in total: %s" % said, text)
            self.assertIn("The most it can be charged is $%.2f" % ceiling, text)
            plans = watch_list._plans(self.client(), watch_list.load(self.bakery), 30, NOW)
            self.assertEqual([len(part) for part, _p, _e in plans], split)
            self.assertTrue(all(p["max_items"] <= 200 and p["actor_input"]["resultsLimit"] == 30 for _a, p, _e in plans))
        self.assertEqual(self.service.requests, [])
        self.assertEqual(self.files_under(self.bakery), [])
        self.assertTrue(all(a["last_checked"] == "" for a in watch_list.load(self.bakery)))

    def test_the_command_stops_at_the_price_and_only_true_is_a_yes(self):
        self.add("baker")
        with mock.patch.object(apify.urllib.request, "urlopen", side_effect=AssertionError("the network was touched")):
            code, said = self.cli("watch-round", "--brand", "maple-and-main")
        self.assertEqual(code, 0)
        self.assertIn("Estimated cost in total", said)
        self.assertIn("Nothing was run and nothing was spent", said)
        for almost in ("yes", 1, None):
            self.assertIs(self.pull(confirm=almost)["ran"], False)
        self.assertEqual(self.service.requests, [])

    def test_an_empty_list_and_a_silly_limit_cost_nothing(self):
        with self.assertRaises(store.ResearchError) as cm:
            self.pull(confirm=True)
        self.assertIn("no accounts on its watch list", str(cm.exception))
        self.add("baker")
        for each in (0, -1):
            with self.assertRaises(store.ResearchError):
                self.pull(each=each, confirm=True)
        with self.assertRaises(ApifyError):
            self.pull(each=5000, confirm=True)
        self.assertEqual(self.service.requests, [])
        self.pull(each=5)
        self.assertTrue(any("no account can be scored" in line for line in self.log))

    def test_the_look_back_is_sent_only_where_the_tool_takes_one(self):
        self.add("a")
        self.add("b", platform="tiktok")
        self.add("c", platform="youtube", videos="shorts")
        self.add("d", platform="youtube", videos="long")
        self.pull(confirm=True)
        bodies = [r["body"] for r in self.service.starts]
        self.assertEqual([(b.get("onlyPostsNewerThan"), b.get("publishedAfter")) for b in bodies],
                         [("2029-11-30", None), (None, None), (None, "2029-11-30"), (None, "2029-06-01")])
        self.assertEqual([b.get("channels") for b in bodies[2:]], [["@c"], ["@d"]])


class TestARound(WatchCase):
    def test_every_account_is_scored_against_itself_and_ranked_in_one_list(self):
        self.add("big", "small", "thin")
        self.add("films", platform="youtube", videos="long", same="style")
        self.videos.update({
            "big": reels("big", [100000] * 9 + [250000]),
            "small": reels("small", [1000] * 9 + [6000]) + reels("small", [3000], start=20, days_ago=2),
            "thin": reels("thin", [1000] * 5),
            "@films": long_videos("@films", [1000] * 9 + [3500, 2400], [60] * 10 + [10])})
        out = self.pull(confirm=True)
        folder = Path(self.bakery.path(*out["folder"].split("/")))
        videos = json.loads((folder / "videos.json").read_text(encoding="utf-8"))
        look = [(v["account"], v["outlier_score"], v["strong"], v["provisional"]) for v in videos if v["standing"] == "outlier"]
        self.assertEqual(look, [("@small (Instagram)", 6.0, True, False),
                                ("@films (YouTube long videos)", 3.5, True, False),          # 3x is strong for a long one
                                ("@small (Instagram)", 3.0, False, True),                    # but not for a short
                                ("@big (Instagram)", 2.5, False, False),
                                ("@films (YouTube long videos)", 2.4, False, True)])         # ten days: too new for a long one
        self.assertEqual(len(videos), 10 + 11 + 5 + 11)
        text = (folder / "summary.md").read_text(encoding="utf-8")
        self.assertIn("worth a look, too new to judge", text)
        self.assertIn("| style |", text)
        self.assertTrue(any("@thin (Instagram) could not be scored: only 5 settled videos" in w for w in out["warnings"]))
        self.assertIs(out["partial"], False)
        self.assertEqual({a["last_checked"] for a in watch_list.load(self.bakery)}, {TODAY.isoformat()})
        self.assertEqual(store.read_run(self.bakery, str(folder), "watch-round")["returned"], 37)
        self.assertEqual(self.files_under(self.clinic), [])

    def test_a_run_that_fails_part_way_keeps_the_rest_and_says_what_is_missing(self):
        names = ["baker%02d" % i for i in range(14)]                    # three runs: 6, 6 and 2
        self.add(*names)
        self.videos.update({n: reels(n, [1000] * 10) for n in names})
        self.service.failing[2] = lambda req: http_error(req, 503, "x", "invented")
        out = self.pull(confirm=True)
        self.assertEqual((out["count"], out["partial"]), (80, True))
        self.assertEqual(out["missing"], ["@%s (Instagram)" % n for n in names[6:12]])
        checked = {a["handle"] for a in watch_list.load(self.bakery) if a["last_checked"]}
        self.assertEqual(checked, set(names[:6] + names[12:]))
        text = Path(self.bakery.path(*out["folder"].split("/")), "summary.md").read_text(encoding="utf-8")
        self.assertIn("Missing from this round: @baker06 (Instagram)", text)

    def test_what_was_paid_for_is_on_disk_before_the_next_run_starts(self):
        names = ["baker%02d" % i for i in range(8)]
        self.add(*names)
        self.videos.update({n: reels(n, [1000] * 10) for n in names})

        def killed(req):
            raise KeyboardInterrupt()
        self.service.failing[2] = killed
        with self.assertRaises(KeyboardInterrupt):
            self.pull(confirm=True)
        rec = store.read_run(self.bakery, store.list_runs(self.bakery, "watch-round")[0])
        self.assertEqual((rec["returned"], rec["partial"], len(rec["missing"])), (60, True, 2))

    def test_out_of_credit_stops_the_round_and_a_round_with_nothing_saves_nothing(self):
        self.add(*["baker%02d" % i for i in range(14)])
        self.service.failing[1] = lambda req: http_error(req, 402, "x", "invented")
        with self.assertRaises(ApifyError) as cm:
            self.pull(confirm=True)
        self.assertEqual(cm.exception.kind, "out-of-credit")
        self.assertEqual(len(self.service.starts), 1)
        self.assertEqual(self.files_under(self.bakery), [])

    def test_silent_accounts_and_shared_posts_are_said_out_loud(self):
        self.add("quiet", "busy")
        self.videos["busy"] = reels("busy", [1000] * 9) + reels("a.friend", [90000])
        warnings = " ".join(self.pull(confirm=True)["warnings"])
        self.assertIn("@quiet (Instagram): nothing came back", warnings)
        self.assertIn("names that are not on the list, often a shared post: @a.friend (Instagram)", warnings)


class TestABrandWithNoListIsUntouched(WatchCase):
    def test_the_older_jobs_send_what_they_always_sent(self):
        self.videos["invented.baker"] = reels("invented.baker", [1000] * 9)
        from smf.research import creator_study
        creator_study.study(self.bakery, ["invented.baker"], "instagram", 10, confirm=True, client=self.client(),
                            today=TODAY, now=NOW)
        youtube_now.channels(self.bakery, ["@films"], 10, confirm=True, client=self.client(), today=TODAY, now=NOW)
        for r in self.service.starts:
            self.assertNotIn("onlyPostsNewerThan", r["body"])
            self.assertNotIn("publishedAfter", r["body"])
        self.assertFalse(self.file.exists())

    def test_long_videos_settle_at_fourteen_days_and_shorts_still_at_seven(self):
        items = [{"url": "u%d" % i, "channel": "c", "creator": "c", "views": 1000, "published_at": "2030-05-01",
                  "posted_at": "2030-05-01"} for i in range(9)]
        new = {"url": "new", "channel": "c", "creator": "c", "views": 4000, "published_at": "2030-05-22", "posted_at": "2030-05-22"}
        long = [v for v in youtube_now.analyse_channels(items + [new], NOW)["videos"] if v["url"] == "new"][0]
        short = [v for v in numbers.score_against_own_normal(items + [new], "creator", NOW)[0] if v["url"] == "new"][0]
        self.assertEqual((long["provisional"], long["strong"], long["standing"]), (True, True, "outlier"))
        self.assertEqual((short["provisional"], short["strong"], short["standing"]), (False, False, "outlier"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
