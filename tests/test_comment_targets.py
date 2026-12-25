"""Videos worth commenting on. Every video, account and comment here is invented; nothing goes on the network."""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands                                                      # noqa: E402
from smf.research import comment_targets as ct, research_cli, store         # noqa: E402
from smf.research.apify import Apify, ApifyError                            # noqa: E402

TODAY = date(2030, 6, 1)


def tiktok(n, creator="invented.loaf", caption="Why your starter is not rising", comments=40, views=20000):
    return {"url": "https://www.tiktok.com/@%s/video/%d" % (creator, n), "creator": creator, "caption": caption,
            "posted_at": "2030-05-28T10:00:00.000Z", "views": views, "comments": comments}


class Fake(Apify):
    """The real planning and prices, with invented answers instead of runs."""

    def __init__(self, videos=(), reels=(), comments=(), fail=()):
        Apify.__init__(self, out=lambda *_: None)
        self.videos, self.reels, self.said, self.fail, self.ran = list(videos), list(reels), list(comments), fail, []

    def run(self, job, inputs, max_items=None, confirm=False, **_):
        assert confirm is True
        self.ran.append(job)
        if job in self.fail:
            raise ApifyError("invented failure")
        items = {"comment_search_tiktok": self.videos, "comment_search_instagram": self.reels,
                 "comment_read_tiktok": [c for c in self.said if c["url"]], "comment_read_instagram":
                 [c for c in self.said if not c["url"]]}[job]
        return {"items": items, "warnings": [], "partial": False, "actor": job, "their_fields_seen": []}


def said(video, text, by="someone", replies=0):
    return {"url": video["url"] if video else "", "body": text, "by": by, "replies": replies, "score": 1}


class CommentTargets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="comments ' é ")
        client = os.path.join(self.tmp.name, "Client")
        shutil.copytree(ROOT / "Client" / "maple-and-main", os.path.join(client, "maple-and-main"))
        for patch in (mock.patch.object(brands, "CLIENT_DIR", client), mock.patch.object(brands, "ROOT", self.tmp.name)):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.tmp.cleanup)
        self.brand = brands.load("maple-and-main")

    def find(self, client, platforms=("tiktok",), confirm=True):
        return ct.find(self.brand, ["sourdough"], platforms, confirm=confirm, client=client, today=TODAY)

    def videos(self, out):
        with open(self.brand.path(*out["folder"].split("/"), "videos.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_without_a_yes_nothing_runs_and_nothing_is_saved(self):
        fake = Fake([tiktok(1)])
        out = self.find(fake, ("tiktok", "instagram"), confirm=False)
        self.assertEqual((out["ran"], fake.ran), (False, []))
        self.assertLess(out["estimate"]["usd"], 1.5)
        self.assertEqual(store.list_runs(self.brand, ct.JOB), [])

    def test_ranks_explains_and_leaves_out(self):
        good, quiet = tiktok(1), tiktok(2, caption="A loaf", comments=0, views=None)
        fake = Fake([quiet, good,
                     tiktok(3, creator="mapleandmain.example"), tiktok(4, creator="harbourstreetcafe"),
                     tiktok(5, caption="Baking for dad's funeral"), tiktok(6, comments=9000)],
                    comments=[said(good, "Why is mine so dense?", by="private.person")])
        out = self.find(fake)
        listed = self.videos(out)
        self.assertEqual([v["url"] for v in listed], [good["url"], quiet["url"]])
        self.assertIn("1 of the 1 comments read ask something", " ".join(listed[0]["why"]))
        self.assertIn("Views: unknown.", listed[1]["why"])
        self.assertEqual(sum(out["left_out"].values()), 4)
        self.assertNotIn("private", json.dumps(listed))             # commenters' names are not kept
        self.assertEqual(self.videos(self.find(Fake([good, quiet]))), [])          # never suggested twice

    def test_a_never_mention_name_is_left_out_with_either_kind_of_apostrophe(self):
        curly, straight = "Rosa\u2019s Knives", "Rosa's Knives"
        for saved in (curly, straight):
            self.brand.data["never_mention"] = [saved]
            for typed in (curly, straight):
                out = self.find(Fake([tiktok(1, caption="A visit to %s" % typed)]))
                self.assertEqual(self.videos(out), [], (saved, typed))

    def test_outside_text_is_escaped_and_a_bad_link_is_dropped(self):
        video = tiktok(1, caption="<script>alert(1)</script>")
        out = self.find(Fake([video, dict(tiktok(2), url="javascript:alert(1)")]))
        with open(self.brand.path(*out["folder"].split("/"), "comments.html"), encoding="utf-8") as f:
            page = f.read()
        self.assertNotIn("<script>", page)
        self.assertNotIn("javascript:", page)
        self.assertIn("Its comments were not read.", page)          # nothing back is not "no questions"

    def test_instagram_reel_links_and_a_failed_comment_read(self):
        reel = {"code": "AbC_1", "creator": "invented.crumb", "caption": "Open crumb", "comments": 8, "views": 500,
                "posted_at": "2030-05-30T00:00:00+00:00"}
        out = self.find(Fake(reels=[reel], fail=("comment_read_instagram",)), ("instagram",))
        listed = self.videos(out)
        self.assertEqual(listed[0]["url"], "https://www.instagram.com/reel/AbC_1/")
        self.assertIsNone(listed[0]["read"])
        self.assertTrue(out["warnings"])

    def test_a_failed_search_is_not_an_empty_field(self):
        with self.assertRaises(ApifyError):
            self.find(Fake(fail=("comment_search_tiktok",)))

    def test_angles_are_checked(self):
        video = tiktok(1)
        out = self.find(Fake([video], comments=[said(video, "you have to feed it twice every single day")]))
        ok = "A cold kitchen slows a starter down, so watch the dough, not the clock."
        self.assertEqual(ct.angle_problems(self.brand, ok, "tiktok", []), [])
        for bad in ("See example.com for the method.", "Book a Saturday class and we will show you.",
                    "You have to feed it twice every single day.", "Ours is gluten-free.",
                    "Harbour Street Cafe does this badly.", "It rises 73% faster in a warm spot."):
            self.assertTrue(ct.angle_problems(self.brand, bad, "tiktok", ["you have to feed it twice every single day"]),
                            bad)
        with open(self.brand.path(*out["folder"].split("/"), "angles.json"), "w", encoding="utf-8") as f:
            json.dump({"1": ok, "9": ok}, f)
        result = ct.add_angles(self.brand)
        self.assertEqual((result["added"], list(result["refused"])), (["1"], ["9"]))
        self.assertEqual(self.videos(out)[0]["angle"], ok)

    def test_a_brands_own_subject_is_not_somebodys_misfortune(self):
        for text, field, expect in (("Divorce and the family home", "divorce law", False),
                                    ("Divorce and the family home", "sourdough bread", True),
                                    ("Rip the dough, never cut it", "sourdough bread", False)):
            self.assertEqual(ct.misfortune(text, set(ct.listen.tokens(field))), expect, text)

    def test_done_and_skip(self):
        out = self.find(Fake([tiktok(1)]))
        ct.mark(self.brand, done=["1"], skip=["@invented.other"], today=TODAY)
        self.assertEqual(self.videos(out)[0]["done"], "2030-06-01")
        self.assertEqual(self.videos(self.find(Fake([tiktok(2, creator="invented.other")]))), [])
        with self.assertRaises(store.ResearchError):
            ct.mark(self.brand, done=["99"])

    def test_a_damaged_record_stops_before_spending(self):
        self.find(Fake([tiktok(1)]))
        with open(ct._state_path(self.brand), "w", encoding="utf-8") as f:
            f.write("{broken")
        fake = Fake([tiktok(2)])
        with self.assertRaises(store.ResearchError):
            self.find(fake)
        self.assertEqual(fake.ran, [])

    def test_command_without_words_shows_the_brand_file(self):
        heard = io.StringIO()
        with redirect_stdout(heard):
            code = research_cli.cli_research(["comments", "--brand", "maple-and-main"])
        self.assertEqual(code, 0)
        self.assertIn("sourdough bakery", heard.getvalue())


if __name__ == "__main__":
    unittest.main()
