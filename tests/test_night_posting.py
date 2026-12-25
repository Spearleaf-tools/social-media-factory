"""The check before anything goes out, on clips a person watched and delivered themselves.

    python -m unittest tests.test_night_posting -v
"""
from __future__ import annotations

import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands                                                    # noqa: E402
from smf.posting import compliance as C                                   # noqa: E402
from smf.posting import hand_posted as H                                  # noqa: E402
from smf.posting import results as R                                      # noqa: E402
from smf.studio.review import board as BOARD                              # noqa: E402
from smf.video import deliver as DL                                       # noqa: E402
from smf.video import describe as D                                       # noqa: E402
from smf.video import variants as V                                       # noqa: E402
from tests import test_variants as TVA                                    # noqa: E402
from tests.posting_fakes import SendCase                                  # noqa: E402


def lose_the_words(brand):
    """A delivery's record as versions before 2.2.0 wrote it: without which words were let through."""
    path = V.variants_dir(brand, TVA.REC, "deliveries.json")
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for w in data["deliveries"][-1]["words"]:
        w.pop("text_sha256", None)
    Path(path).write_text(json.dumps(data), encoding="utf-8")


def keep_the_words(brand):
    """What a delivery's record holds once it keeps which words it wrote (`text_sha256` on each line of words)."""
    verdicts = {k: v["text"] for k, v in D.verdicts(brand, TVA.REC).items()}
    path = V.variants_dir(brand, TVA.REC, "deliveries.json")
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for w in data["deliveries"][-1]["words"]:
        w["text_sha256"] = C.words_sha(verdicts[(w["clip"], w["version"], w["platform"])])
    Path(path).write_text(json.dumps(data), encoding="utf-8")


class TestAWatchedClip(TVA.VariantCase):
    def rows(self, brand=None):
        return {r["id"]: r for r in C.check_clips(brand or self.bakery, TVA.REC)[0]}

    def test_a_clip_a_person_watched_and_delivered_is_not_held_until_it_is_made_again(self):
        plan = self.plan(n=2)
        TVA.TestDelivery.pretend_made(self, self.bakery, plan, checked=False)
        D.save_store(self.bakery, TVA.REC, [{"clip": "A1", "version": "v1", "platform": "tiktok",
                                             "text": "Sourdough was invented in ancient Egypt by accident."}])
        self.assertEqual({r["outcome"] for r in self.rows().values()}, {C.HELD})
        DL.deliver(self.bakery, TVA.REC, clip_ids=["A1"], versions=["v1"], watched_by="Ava Lindqvist", allow_unverified_words=True)
        lose_the_words(self.bakery)
        rows = self.rows()                                                 # which words they let through was not kept: ask once more
        self.assertEqual((rows["A1 v1"]["outcome"], rows["A1 v2"]["outcome"]), (C.WAITING, C.HELD))
        self.assertIn("Read them once more", rows["A1 v1"]["why"][0])
        keep_the_words(self.bakery)
        rows = self.rows()
        self.assertEqual((rows["A1 v1"]["outcome"], rows["A1 v2"]["outcome"]), (C.PASSED, C.HELD))
        self.assertIn("Ava Lindqvist said they watched it", " ".join(rows["A1 v1"]["why"]))
        D.save_store(self.bakery, TVA.REC, [{"clip": "A1", "version": "v1", "platform": "tiktok",
                                             "text": "Sourdough was invented in ancient Rome by accident."}])
        self.assertEqual(self.rows()["A1 v1"]["outcome"], C.HELD)          # nobody let these words through
        beside = next(Path(DL.inbox_for(self.bakery, TVA.REC)).glob("*.tiktok.txt"))
        beside.write_text("Sourdough was invented in ancient Rome by accident.", encoding="utf-8")
        self.assertEqual(self.rows()["A1 v1"]["outcome"], C.HELD)          # not even when both copies say the same
        video = Path(self.bakery.path(*plan["clips"][0]["versions"][0]["output"].split("/")))
        video.write_bytes(b"made again")
        self.assertIn("changed since it was made", self.rows()["A1 v1"]["why"][0])

    def test_words_that_carry_the_disclaimer_and_were_let_through_do_not_hold_the_clip(self):
        self.clinic = brands.update("stride-physio", {"compliance": {"disclaimer_on_screen": False}})
        plan = self.plan(self.clinic, n=1)
        self.sign_off(self.clinic)
        TVA.TestDelivery.pretend_made(self, self.clinic, plan, checked=False,
                                      band={"required": True, "present": False, "text": TVA.DISCLAIMER, "where": "words"})

        def write(words):
            D.save_store(self.clinic, TVA.REC, [{"clip": "B1", "version": "v1", "platform": "tiktok", "text": words}])

        write(TVA.DISCLAIMER + "\n\nRunning was invented in ancient Egypt by accident.")
        self.assertEqual(self.rows(self.clinic)["B1 v1"]["outcome"], C.HELD)
        DL.deliver(self.clinic, TVA.REC, clip_ids=["B1"], versions=["v1"], watched_by=TVA.TOMAS, allow_unverified_words=True)
        keep_the_words(self.clinic)
        self.assertEqual(self.rows(self.clinic)["B1 v1"]["outcome"], C.PASSED)
        write("Running was invented in ancient Egypt by accident.")        # without its disclaimer nothing lets it through
        self.assertEqual(self.rows(self.clinic)["B1 v1"]["outcome"], C.HELD)

    def test_a_rule_words_alone_cannot_check_is_listed_as_not_checked(self):
        from tests.posting_fakes import P
        self.bakery = brands.update("maple-and-main", {"compliance": {"drop_terms": ["Never promise a medical result"]}})
        P.save_batch([P.Post(id="p1", brand=self.bakery.id, identity="person", platform="linkedin", text="Rye is out at seven.")],
                     self.bakery.path("Output", "batches", "week-1.json"))
        self.assertIn('Whether anything breaks this rule: "Never promise a medical result"', C.look(self.bakery)["not_checked"])

    def test_an_older_video_in_the_inbox_holds_the_clip_that_would_not_be_posted(self):
        plan = self.plan(n=1)
        TVA.TestDelivery.pretend_made(self, self.bakery, plan)
        self.assertEqual(self.rows()["A1 v1"]["outcome"], C.PASSED)
        inbox = Path(DL.inbox_for(self.bakery, TVA.REC))
        DL.deliver(self.bakery, TVA.REC, clip_ids=["A1"], versions=["v1"])
        next(inbox.glob("A1*.mp4")).write_bytes(b"an older video")
        row = self.rows()["A1 v1"]
        self.assertEqual((row["outcome"], "An older video with this name" in row["why"][0]), (C.HELD, True))


class TestTheDayItWentUp(SendCase):
    def test_a_late_post_put_up_by_hand_is_on_the_brands_own_day_everywhere(self):
        brand = brands.update(self.bakery.id, {"accounts": {"timezone": "America/Chicago"}})
        post = self.post(brand, when="2026-01-09T15:00:00Z")          # planned for the 9th, put up late on the 5th
        post.status = "exported"
        self.batch(brand, [post])
        now = datetime(2026, 1, 10, tzinfo=timezone.utc)
        H.mark_posted(brand, post.id, "https://www.instagram.com/p/abc123/", when="2026-01-05 21:30", confirm=True, now=now)
        shown = json.dumps(BOARD.board(brand, now=now))
        self.assertIn("Monday 5 Jan at 21:30", shown)
        self.assertNotIn("Friday 9 Jan", shown)
        self.assertEqual(R._day_there("2026-01-06T03:30:00Z", brand.timezone), "2026-01-05")
        self.assertEqual(R._day_there("", brand.timezone), "")


if __name__ == "__main__":
    unittest.main()
