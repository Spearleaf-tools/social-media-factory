"""Older posts, and never posting the same thing twice, whoever sent it first.

    python -m unittest tests.test_past_posts -v

Every brand, post, id and result in this file is invented.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands, cli                                               # noqa: E402
from smf.posting import hand_posted as H                                  # noqa: E402
from smf.posting import past_posts as PAST                                # noqa: E402
from smf.posting import results as R                                      # noqa: E402
from smf.posting import send as SEND                                      # noqa: E402
from smf.posting import shorts as SH                                      # noqa: E402
from smf.posting.ledger import Ledger                                     # noqa: E402
from tests.posting_fakes import SendCase, brand_answers, drop_video, target   # noqa: E402
from tests.test_brands import BAKERY                                      # noqa: E402

NOW = datetime(2030, 1, 1, 12, 0, tzinfo=timezone.utc)
RYE = "Rye is out at seven."


def entry(pid, text, when, network="instagram", status="PUBLISHED", draft=False):
    return {"id": pid, "text": text, "publicationDate": {"dateTime": when}, "draft": draft,
            "providers": [{"network": n, "status": status} for n in network.split(",")]}


def insta(pid, text, created):
    return {"postId": pid, "created": created, "url": "https://www.instagram.com/p/%s/" % pid, "content": text, "views": 9}


class PastCase(SendCase):
    BAKERY_ANSWERS = brand_answers(BAKERY, targets=[
        target("person", "instagram", 101), target("person", "youtube", 101), target("company", "facebook", 102)])

    def bring(self, start="2029-11-01", end="2029-12-31", **kw):
        return PAST.bring_in_from_service(self.bakery, self.provider(False), start, end, now=NOW, **kw)

    def sheet(self, text, name="old.csv"):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        return path

    def record(self):
        return Path(self.bakery.state_dir, PAST.LOG)

    def send(self, *posts, name="week-1.json", confirm=False):
        path = self.batch(self.bakery, list(posts), name)
        return SEND.schedule_batch(self.bakery, path, self.provider(confirm), confirm=confirm, now=NOW)

    def rows(self, report):
        return {r["id"]: r for r in report["posts"]}


class TestBringingThemInFromTheService(PastCase):
    def setUp(self):
        PastCase.setUp(self)
        self.service.calendar["101"] = [
            entry(1, RYE, "2029-11-05T09:00:00"),
            entry(2, "Refused loaf.", "2029-11-06T09:00:00", status="ERROR"),
            entry(3, "A half-finished idea.", "2029-11-07T09:00:00", draft=True),
            entry(4, "Still to come.", "2030-01-09T09:00:00", status="PENDING"),
            entry(5, "On a network nobody linked.", "2029-11-08T09:00:00", network="pinterest"),
            entry(6, "", "2029-11-09T09:00:00")]
        self.service.results[("101", "instagram")] = [
            insta("IG-1", RYE, "2029-11-05T14:00:10Z"),                   # the same post as calendar entry 1
            insta("IG-2", "Put up from a phone.", "2029-11-20T14:00:00Z")]

    def test_a_preview_saves_nothing_and_says_what_was_left_out_and_why(self):
        out = self.bring()
        self.assertFalse(self.record().exists())
        self.assertEqual({r["text"] for r in out["new"]}, {RYE, "Put up from a phone."})
        said = "\n".join(out["lines"])
        for words in ("could be brought in, from 2029-11-05 to 2029-11-20", "pinterest", "not marked there as published",
                      "no words", "--confirm"):
            self.assertIn(words, said)
        self.assertEqual(self.writes(), [])

    def test_bringing_the_same_period_in_twice_changes_nothing(self):
        self.assertTrue(self.bring(confirm=True)["saved"])
        before = self.record().read_bytes()
        again = self.bring(confirm=True)
        self.assertEqual((again["new"], again["saved"]), ([], False))
        self.assertEqual(self.record().read_bytes(), before)
        wider = self.bring(start="2029-01-01", confirm=True)
        self.assertEqual(wider["new"], [])
        self.assertEqual(self.record().read_bytes(), before)

    def test_they_are_marked_as_brought_in_and_never_put_in_the_posting_record(self):
        self.bring(confirm=True)
        rows, _bad = PAST.read(self.bakery)
        self.assertTrue(all(r["imported"] is True for r in rows))
        self.assertEqual(Ledger(self.bakery).all(), {})
        rye = next(r for r in rows if r.get("text") == RYE)
        self.assertEqual((rye["source"], rye["url"]), ("calendar", "https://www.instagram.com/p/IG-1/"))

    def test_what_the_factory_sent_itself_is_not_brought_in_again(self):
        self.service.calendar["101"], self.service.results[("101", "instagram")] = [], []
        report = self.send(self.post(self.bakery, text="Sent by the Factory."), confirm=True)
        self.assertEqual(report["counts"], {"sent": 1})
        self.service.calendar["101"][0]["providers"][0]["status"] = "PUBLISHED"
        later = datetime(2030, 2, 1, tzinfo=timezone.utc)
        out = PAST.bring_in_from_service(self.bakery, self.provider(False), "2030-01-01", now=later)
        self.assertEqual((out["new"], out["factory"]), ([], 1))

    def test_a_long_period_is_read_in_pieces_of_at_most_sixty_days(self):
        asked = []
        provider = self.provider(False)
        real = provider.calendar
        provider.calendar = lambda pbid, a, b, tz: asked.append((a[:10], b[:10])) or real(pbid, a, b, tz)
        PAST.bring_in_from_service(self.bakery, provider, "2029-01-01", "2029-12-31", now=NOW)
        spans = [(date.fromisoformat(b) - date.fromisoformat(a)).days + 1 for a, b in asked]
        self.assertLessEqual(max(spans), 60)
        self.assertEqual(sum(spans), 2 * 365)                             # two accounts, no day skipped or read twice

    def test_an_account_that_could_not_be_read_is_named_never_passed_over(self):
        self.service.calendar_is_down = True
        out = self.bring(confirm=True)
        self.assertEqual(len(out["could_not_read"]), 2)
        self.assertIn("COULD NOT BE READ", "\n".join(out["lines"]))
        self.assertIn("instagram as 'person'", out["could_not_read"][0])
        self.assertEqual(len(out["new"]), 2)                              # the results were readable, and are kept

    def test_a_period_that_makes_no_sense_is_refused(self):
        for start, end in (("last year", None), ("2029-12-31", "2029-01-01"), ("2031-01-01", None)):
            with self.assertRaises(PAST.PastError):
                self.bring(start, end)


class TestBringingThemInFromASheet(PastCase):
    def test_good_lines_come_in_and_the_others_are_named_by_line(self):
        path = self.sheet("Platform,Identity,Date,Text,Title,File,Link\n"
                          "Instagram,,2029-05-01,%s,,,https://www.instagram.com/p/abc/\n"
                          "YouTube,person,2029-05-02 09:30,,Why rye takes three days,,\n"
                          "Myspace,,2029-05-03,Hello,,,\n"
                          "Instagram,,03/04/2029,Hello,,,\n"
                          "Instagram,,2031-05-03,Hello,,,\n"
                          "Instagram,,2029-05-03,,,,\n"
                          "Instagram,,2029-05-03,Hello,,,https://example.com/p/1\n"
                          "Instagram,nobody,2029-05-03,Hello,,,\n"
                          ",,,,,,\n" % RYE)
        out = PAST.bring_in_from_sheet(self.bakery, path, now=NOW)
        self.assertEqual(len(out["new"]), 2)
        self.assertFalse(self.record().exists())
        said = "\n".join(out["left"])
        self.assertEqual([n for n in range(2, 12) if "line %d:" % n in said], [4, 5, 6, 7, 8, 9])
        PAST.bring_in_from_sheet(self.bakery, path, confirm=True, now=NOW)
        again = PAST.bring_in_from_sheet(self.bakery, path, confirm=True, now=NOW)
        self.assertEqual((again["new"], again["already"]), ([], 2))

    def test_a_sheet_with_semicolons_works_and_one_with_other_headings_is_refused(self):
        out = PAST.bring_in_from_sheet(
            self.bakery, self.sheet("platform;date;text\r\nfacebook;2029-05-01;Buns, warm\r\n"), now=NOW)
        self.assertEqual([(r["platform"], r["identity"], r["text"]) for r in out["new"]], [("facebook", "company", "Buns, warm")])
        with self.assertRaises(PAST.PastError):
            PAST.bring_in_from_sheet(self.bakery, self.sheet("network,when,caption\nfacebook,2029-05-01,Buns\n"), now=NOW)

    def test_the_template_is_never_written_over(self):
        path = PAST.write_template(self.bakery)["path"]
        self.assertEqual(Path(path).read_text(encoding="utf-8-sig").strip(), ",".join(PAST.SHEET_COLUMNS))
        Path(path).write_text("filled in", encoding="utf-8")
        PAST.write_template(self.bakery)
        self.assertEqual(Path(path).read_text(encoding="utf-8"), "filled in")


class TestNothingGoesOutTwice(PastCase):
    def old(self, text, platform="instagram"):
        PAST.bring_in_from_sheet(self.bakery, self.sheet('platform,date,text\n%s,2029-05-01,"%s"\n' % (platform, text)),
                                 confirm=True, now=NOW)

    def test_the_same_words_are_held_with_the_day_and_place_in_a_preview_and_a_real_send(self):
        self.old("RYE  is out\nat seven.")
        for confirm in (False, True):
            row = self.rows(self.send(self.post(self.bakery, text=RYE), confirm=confirm))["p1"]
            self.assertEqual((row["outcome"], row["gates"]), ("blocked", ["repeat"]))
            self.assertIn("already went out on instagram as 'person', 2029-05-01", row["reasons"][0])
        self.assertEqual(self.writes(), [])

    def test_a_ready_to_post_folder_holds_a_repeat_until_told_to_post_it_anyway(self):
        from smf.studio import export as X
        self.old(RYE)
        path = self.batch(self.bakery, [self.post(self.bakery, text=RYE)])
        with self.assertRaises(X.ExportError) as cm:
            X.export_posts(self.bakery, [path])
        self.assertIn("the same words are already", str(cm.exception))
        PAST.post_anyway(self.bakery, "p1", confirm=True, now=NOW)
        self.assertEqual([e["post_id"] for e in X.export_posts(self.bakery, [path]).exported], ["p1"])

    def test_post_anyway_on_a_post_that_repeats_nothing_does_not_claim_it_does(self):
        self.batch(self.bakery, [self.post(self.bakery, text=RYE)])
        said = "\n".join(PAST.post_anyway(self.bakery, "p1")["lines"])
        self.assertNotIn("even though it repeats", said)
        self.assertIn("show no repeat", said)

    def test_post_anyway_on_a_post_in_a_ready_to_post_folder_saves_nothing_and_says_why(self):
        from smf.studio import export as X
        path = self.batch(self.bakery, [self.post(self.bakery, text=RYE)])
        X.export_posts(self.bakery, [path])
        for confirm in (False, True):
            with self.assertRaises(PAST.PastError) as cm:
                PAST.post_anyway(self.bakery, "p1", confirm=confirm, now=NOW)
            self.assertIn("in a ready-to-post folder, for you to post by hand", str(cm.exception))
            self.assertIn("Nothing was saved", str(cm.exception))
        self.assertFalse(Path(self.bakery.state_dir, PAST.ANSWERS).exists())
        report = SEND.schedule_batch(self.bakery, path, self.provider(False), now=NOW)
        self.assertEqual(report["counts"], {"by-hand": 1})                # the hold itself is untouched

    def test_the_same_words_on_another_account_are_fine(self):
        self.old(RYE, platform="facebook")
        self.assertEqual(self.send(self.post(self.bakery, text=RYE))["counts"], {"would-send": 1})

    def test_similar_words_are_shown_and_not_held(self):
        self.old("Our rye bread is out of the oven at seven every single morning")
        report = self.send(self.post(self.bakery, text="Our rye bread is out of the oven at seven every single day"))
        self.assertEqual(report["counts"], {"would-send": 1})
        self.assertIn("very similar words", report["posts"][0]["looks_like"])
        self.assertIn("LOOKS LIKE", SEND.describe(report))
        plain = self.send(self.post(self.bakery, text="Saturday class: flour everywhere, and room for two more people"))
        self.assertEqual(plain["posts"][0]["looks_like"], "")

    def test_a_post_booked_on_the_calendar_by_someone_else_holds_it(self):
        self.service.calendar["101"] = [entry(7, RYE, "2030-01-20T09:00:00", status="PENDING")]
        row = self.rows(self.send(self.post(self.bakery, text=RYE), confirm=True))["p1"]
        self.assertIn("already booked on instagram as 'person', 2030-01-20 09:00", row["reasons"][0])
        for harmless in (dict(status="ERROR"), dict(draft=True), dict(network="pinterest")):
            self.service.calendar["101"] = [entry(7, RYE, "2030-01-20T09:00:00", **dict({"status": "PENDING"}, **harmless))]
            self.assertEqual(self.send(self.post(self.bakery, text=RYE))["counts"], {"would-send": 1}, harmless)

    def test_a_calendar_that_cannot_be_read_stops_a_real_send_and_is_said_in_a_preview(self):
        self.service.calendar_is_down = True
        preview = self.send(self.post(self.bakery, text=RYE))
        self.assertIn("calendar could not be read", " ".join(preview["notes"]))
        with self.assertRaises(SEND.SendError):
            self.send(self.post(self.bakery, text=RYE), confirm=True)
        self.assertEqual(self.writes(), [])

    def test_the_factorys_own_send_from_an_earlier_batch_counts_until_it_is_taken_back(self):
        self.send(self.post(self.bakery, "p1", text=RYE), confirm=True)
        again = self.post(self.bakery, "p2", text=RYE, when="2030-02-05T15:00:00Z")
        self.assertIn("sent through the Factory", self.rows(self.send(again, name="week-2.json"))["p2"]["reasons"][0])
        led = Ledger(self.bakery)
        led.mark_failed(next(iter(led.all())), "taken back")
        self.service.calendar["101"] = []
        self.assertEqual(self.send(again, name="week-2.json")["counts"], {"would-send": 1})

    def test_two_posts_approved_together_are_not_held_against_each_other(self):
        posts = [self.post(self.bakery, "p1", text=RYE), self.post(self.bakery, "p2", text=RYE, when="2030-02-05T15:00:00Z")]
        path = self.batch(self.bakery, posts)
        for _run in range(2):
            SEND.schedule_batch(self.bakery, path, self.provider(True), confirm=True, limit=1, now=NOW)
        self.assertEqual(len(self.service.accepted), 2)

    def test_posts_put_up_by_hand_and_fetched_results_count_too(self):
        by_hand = {"action": "posted", "brand": self.bakery.id, "batch": "x.json", "post_id": "h1", "identity": "person",
                   "platform": "instagram", "url": "https://www.instagram.com/p/h/", "when_local": "2029-12-01", "text": RYE}
        H.S.append_lines(H.log_path(self.bakery), [by_hand])
        self.assertIn("put up by hand", self.rows(self.send(self.post(self.bakery, text=RYE)))["p1"]["reasons"][0])
        self.service.results[("101", "youtube")] = [{"videoId": "yt1", "publishedAt": "2029-12-02T09:00:00Z",
                                                     "watchUrl": "https://youtu.be/yt1", "title": "Three days of rye"}]
        R.harvest_metrics(self.bakery, self.provider(False), 60, now=NOW)
        video = drop_video(self.bakery.path("Inputs", "Edited"), "rye.mp4")
        post = self.post(self.bakery, "y1", platform="youtube", text="Three days of rye\nAnd a long description.",
                         media=[os.path.relpath(video, self.bakery.home).replace(os.sep, "/")])
        self.assertIn("the same title", self.rows(self.send(post))["y1"]["reasons"][0])
        found = PAST.Past(self.bakery, now=NOW).check("y2", "person", "youtube", "Another description.", title="Three days of rye")
        self.assertIn("the same title", found["held"])                    # a long video is known by its own title

    def test_post_anyway_frees_one_named_post_with_exactly_those_words(self):
        self.old(RYE)
        self.send(self.post(self.bakery, "p1", text=RYE), self.post(self.bakery, "p2", text=RYE, when="2030-02-05T15:00:00Z"))
        path = self.bakery.path("Output", "batches", "week-1.json")

        def look():
            report = SEND.schedule_batch(self.bakery, path, self.provider(False), now=NOW)
            return {k: r["outcome"] for k, r in self.rows(report).items()}

        self.assertFalse(PAST.post_anyway(self.bakery, "p1")["saved"])
        self.assertEqual(look(), {"p1": "blocked", "p2": "blocked"})      # a preview frees nothing
        out = PAST.post_anyway(self.bakery, "p1", confirm=True, now=NOW)
        self.assertIn("already went out", "\n".join(out["lines"]))
        self.assertEqual(look(), {"p1": "would-send", "p2": "blocked"})
        self.old("Rye is out at eight.")
        self.assertEqual(self.send(self.post(self.bakery, "p1", text="Rye is out at eight."))["counts"], {"blocked": 1})
        with self.assertRaises(H.HandPostedError):
            PAST.post_anyway(self.bakery, "no-such-post", confirm=True)

    def test_post_anyway_counts_for_its_own_batch_only(self):
        self.old(RYE)
        first = self.batch(self.bakery, [self.post(self.bakery, "in-1", text=RYE)], "a.json")
        PAST.post_anyway(self.bakery, "in-1", confirm=True, now=NOW)
        later = self.batch(self.bakery, [self.post(self.bakery, "in-1", text=RYE, when="2030-02-05T15:00:00Z")], "b.json")

        def look(path):
            return SEND.schedule_batch(self.bakery, path, self.provider(False), now=NOW)["counts"]

        self.assertEqual((look(first), look(later)), ({"would-send": 1}, {"blocked": 1}))
        answers = Path(self.bakery.state_dir, PAST.ANSWERS)                 # as an earlier version saved it: no batch in it
        line = json.loads(answers.read_text(encoding="utf-8"))
        del line["batch"], line["videos_sha256"]
        answers.write_text(json.dumps(line) + "\n", encoding="utf-8")
        self.assertEqual((look(first), look(later)), ({"blocked": 1}, {"blocked": 1}))      # which one was meant? ask again
        os.unlink(later)
        self.assertEqual(look(first), {"would-send": 1})                    # only one has it, so that yes still counts

    def test_an_entry_with_no_network_on_the_calendar_holds_the_same_words(self):
        self.service.calendar["101"] = [dict(entry(7, RYE, "2030-01-20T09:00:00"), providers=None)]
        row = self.rows(self.send(self.post(self.bakery, text=RYE), confirm=True))["p1"]
        self.assertEqual(row["outcome"], "blocked")
        self.assertIn("does not say for which network", row["reasons"][0])

    def test_a_line_that_cannot_be_read_is_said(self):
        self.old(RYE)
        with open(self.record(), "a", encoding="utf-8") as f:
            f.write("{ torn\n")
        self.assertIn("could not be read", " ".join(self.send(self.post(self.bakery, text="New."))["notes"]))

    def test_another_brands_older_posts_never_count_here(self):
        line = {"id": "sheet:x", "source": "sheet", "brand": "stride-physio", "identity": "person", "platform": "instagram",
                "when": "2029-05-01", "text": RYE}
        os.makedirs(self.bakery.state_dir, exist_ok=True)
        self.record().write_text(json.dumps(line) + "\n", encoding="utf-8")
        self.assertEqual(self.send(self.post(self.bakery, text=RYE))["counts"], {"would-send": 1})


class TestOneAccountPerClip(PastCase):
    """A brand with two accounts on one network may ask that a clip goes to one of them only."""
    BAKERY_ANSWERS = brand_answers(BAKERY, targets=[
        target("person", "instagram", 101), target("company", "instagram", 102), target("company", "facebook", 102)])

    def rule(self, on=True):
        self.bakery = brands.update(self.bakery.id, {"accounts": {"one_account_per_clip": ["instagram"] if on else []}})

    def clip(self, pid, name, identity, text, **kw):
        path = drop_video(self.bakery.path("Inputs", "Edited"), name + ".mp4")
        return self.post(self.bakery, pid=pid, identity=identity, text=text, media_type="reel" if "platform" not in kw else "",
                         media=[os.path.relpath(path, self.bakery.home).replace(os.sep, "/")], **kw)

    def test_another_version_of_the_clip_is_held_on_the_second_account_in_one_batch_and_later(self):
        first = self.clip("a", "rye__warm", "person", "Warm words.")
        second = self.clip("b", "rye__fast", "company", "Quite other words.")
        elsewhere = self.clip("c", "rye__plain", "company", "Words for the page.", platform="facebook")
        self.assertEqual(self.send(first, second, elsewhere)["counts"], {"would-send": 3})        # no rule, no change
        self.rule()
        for confirm in (False, True):
            rows = self.rows(self.send(first, second, elsewhere, confirm=confirm))
            self.assertEqual((rows["b"]["outcome"], rows["b"]["gates"]), ("blocked", ["repeat"]))
            self.assertIn("one instagram account only", rows["b"]["reasons"][0])
            self.assertIn(rows["c"]["outcome"], ("would-send", "sent"))
        again = self.clip("d", "rye__slow", "company", "Third words.")
        self.assertEqual(self.rows(self.send(again, name="week-2.json"))["d"]["gates"], ["repeat"])
        fresh = self.clip("e", "oat__slow", "company", "Oats.")
        self.assertEqual(self.send(fresh, name="week-3.json")["counts"], {"would-send": 1})

    def test_an_older_post_counts_by_its_words_or_its_file_name_even_when_the_post_was_known_without_one(self):
        self.rule()
        for line in ("instagram,person,2029-05-01,Old words.,", "instagram,person,2029-05-01,Old words.,rye__v1.mp4"):
            row = PAST._sheet_row(self.bakery, dict(zip(("platform", "identity", "date", "text", "file"), line.split(","))),
                                  timezone.utc, NOW)
            got = PAST._Import(self.bakery)
            got.offer(dict(row, source="calendar", id="calendar:1") if not row.get("file") else row)
            got.finish("x", True)
        self.assertEqual([r["file"] for r in PAST.read(self.bakery)[0]], ["rye__v1.mp4"])          # one post, now with its video
        same_words = self.clip("a", "new name", "company", "old  WORDS.")
        same_clip = self.clip("b", "rye__v2", "company", "New words.")
        self.assertEqual(self.send(same_words, same_clip)["counts"], {"blocked": 2})

    def test_the_planner_gives_each_clip_to_one_account_and_shares_them_out(self):
        self.rule()
        for n in range(6):
            drop_video(self.bakery.path("Inputs", "Edited"), "clip %d.mp4" % n, "Words number %d." % n)
        posts = [p for p in SH.plan_shorts(self.bakery, today=date(2030, 1, 1), days=30)["posts"] if p.platform == "instagram"]
        self.assertEqual(sorted(p.topic_id for p in posts), ["clip %d" % n for n in range(6)])
        self.assertEqual({p.identity for p in posts}, {"person", "company"})


class TestOneAccountPerClipAfterRelinking(PastCase):
    def test_an_account_that_is_no_longer_linked_still_carries_the_clip(self):
        brand = brands.update(self.bakery.id, {"accounts": {"one_account_per_clip": ["instagram"]}})
        drop_video(brand.path("Inputs", "Edited"), "rye.mp4", "Three days.")

        def send(b, pid, day, text):
            post = self.post(b, pid, text=text, when="2030-01-%sT15:00:00Z" % day, media_type="reel", media=["Inputs/Edited/rye.mp4"])
            return SEND.schedule_batch(b, self.batch(b, [post], pid + ".json"), self.provider(True), confirm=True, now=NOW)["posts"][0]

        self.assertEqual(send(brand, "first", "05", RYE)["outcome"], "sent")
        moved = brands.update(brand.id, {"accounts": {"targets": [target("person", "instagram", 102)]}})
        for n, text in enumerate((RYE, "Entirely new words for it.")):
            row = send(moved, "again%d" % n, "06", text)
            self.assertEqual((row["outcome"], self.service.accounts_posted_to()), ("blocked", ["101"]))
            self.assertIn("one instagram account only", row["reasons"][0])
        free = brands.update(brand.id, {"accounts": {"one_account_per_clip": []}})      # without the setting: a new account, a first post
        self.assertEqual(send(free, "allowed", "07", RYE)["outcome"], "sent")


class TestShortsUseTheSameCheck(PastCase):
    def drop(self, name, words):
        return drop_video(self.bakery.path("Inputs", "Edited"), name + ".mp4", words)

    def plan(self, **kw):
        return SH.plan_shorts(kw.pop("brand", self.bakery), today=date(2030, 1, 1), **kw)

    def old(self, line):
        PAST.bring_in_from_sheet(self.bakery, self.sheet("platform,date,text,title,file\n%s\n" % line), confirm=True, now=NOW)

    def test_same_words_same_name_and_the_same_file_under_another_name_are_held_and_shown(self):
        self.drop("rye loaf", "Why our rye takes three days.")
        self.drop("oven tour", "New words for an old video.")
        moved = self.drop("scoring", "Four cuts.")
        copy = os.path.join(self.tmp.name, "posted in may.mp4")
        Path(copy).write_bytes(Path(moved).read_bytes())
        self.old("instagram,2029-05-01,why our rye takes THREE days.,,\n"
                 "instagram,2029-05-02,,,Oven Tour.mp4\n"
                 "instagram,2029-05-03,,,%s" % copy)
        plan = self.plan()
        held = {(r["clip"], r["platform"]): r["why"] for r in plan["already_out"]}
        self.assertEqual(set(held), {("rye loaf", "instagram"), ("oven tour", "instagram"), ("scoring", "instagram")})
        self.assertIn("2029-05-01", held[("rye loaf", "instagram")])
        self.assertIn("same title or video name", held[("oven tour", "instagram")])
        self.assertIn("same video file", held[("scoring", "instagram")])
        self.assertNotIn("instagram", {p.platform for p in plan["posts"]})
        self.assertIn("facebook", {p.platform for p in plan["posts"]})    # the other accounts still get them
        self.assertIn("HELD", SH.describe(plan))
        held_id = next(r["id"] for r in plan["already_out"] if r["clip"] == "rye loaf")
        PAST.post_anyway(self.bakery, held_id, confirm=True)
        self.assertIn(held_id, {p.id for p in self.plan()["posts"]})

    def test_a_short_found_on_the_calendar_is_shown_not_dropped_in_silence(self):
        self.drop("rye loaf", RYE)
        self.service.calendar["101"] = [entry(1, RYE, "2030-01-04T09:00:00", status="PENDING")]
        plan = self.plan(provider=self.provider(False))
        self.assertEqual([(r["clip"], r["platform"]) for r in plan["already_out"]], [("rye loaf", "instagram")])
        self.assertIn("already booked", plan["already_out"][0]["why"])

    def test_a_post_booked_outside_the_factory_takes_that_days_place(self):
        self.drop("rye loaf", RYE)
        self.service.calendar["101"] = [entry(1, "Something else.", "2030-01-02T09:00:00", status="PENDING")]
        days = {p.platform: p.scheduled_time_local[:10] for p in self.plan(provider=self.provider(False))["posts"]}
        self.assertNotEqual(days["instagram"], "2030-01-02")

    def test_what_was_planned_or_sent_before_stays_quiet(self):
        self.drop("rye loaf", RYE)
        self.plan(save=True)
        again = self.plan()
        self.assertEqual((again["posts"], again["already_out"], again["looks_like"]), ([], [], []))

    def test_a_weekly_limit_holds_for_its_platform_only(self):
        for n in range(6):
            self.drop("clip %d" % n, "Words number %d." % n)
        brands.update(self.bakery.id, {"video": {"shorts_per_week": {"facebook": 2}}})
        plan = self.plan(brand=brands.load(self.bakery.id), days=30)
        weeks = {}
        for p in plan["posts"]:
            week = date.fromisoformat(p.scheduled_time_local[:10]).isocalendar()[:2]
            weeks[(p.platform, week)] = weeks.get((p.platform, week), 0) + 1
        self.assertEqual(max(n for (platform, _w), n in weeks.items() if platform == "facebook"), 2)
        self.assertGreater(max(n for (platform, _w), n in weeks.items() if platform == "instagram"), 2)

    def test_a_weekly_limit_of_none_keeps_shorts_off_that_network_without_asking_for_its_words(self):
        self.drop("rye loaf", "Why our rye takes three days.")
        brands.update(self.bakery.id, {"video": {"shorts_per_week": {"facebook": 0}}})
        plan = self.plan(brand=brands.load(self.bakery.id))
        self.assertNotIn("facebook", {p.platform for p in plan["posts"]})
        self.assertIn("instagram", {p.platform for p in plan["posts"]})
        self.assertEqual((plan["held_for_later"], plan["needs_description"]), (0, []))


class TestTheCommand(PastCase):
    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["history", "--brand", "maple-and-main"] + list(args))
        return code, out.getvalue()

    def test_a_sheet_previews_then_saves_then_shows(self):
        path = self.sheet("platform,date,text\ninstagram,2024-05-01,%s\n" % RYE)
        self.assertIn("No older posts", self.run_cli()[1])
        self.assertIn("Nothing was saved", self.run_cli("--from-sheet", path)[1])
        self.assertIn("No older posts", self.run_cli()[1])
        self.assertEqual(self.run_cli("--from-sheet", path, "--confirm")[0], 0)
        self.assertIn(RYE, self.run_cli()[1])

    def test_a_missing_sheet_is_a_plain_sentence(self):
        code, said = self.run_cli("--from-sheet", os.path.join(self.tmp.name, "nowhere.csv"))
        self.assertEqual(code, 1)
        self.assertIn("could not be read", said)

    def test_bringing_in_with_no_scheduling_service_points_to_the_spreadsheet(self):
        brands.update("maple-and-main", {"accounts": {"provider": "none"}})
        code, said = self.run_cli("--bring-in", "2029-01-01")
        self.assertEqual(code, 1)
        self.assertIn("has not chosen a scheduling service yet.\nOlder posts can also come in from a spreadsheet, with no "
                      "account: factory.py history --brand maple-and-main --template", said)
        self.assertNotIn("ready-to-post folder", said)                # that advice is about sending
        self.assertFalse(self.record().exists())
        self.assertEqual(self.run_cli("--template")[0], 0)            # the road it points to works with no account


if __name__ == "__main__":
    unittest.main()
