"""Links that say which post they were in, and the website visits and leads a person brings back.

    python -m unittest tests.test_lead_links -v
"""
from __future__ import annotations

import contextlib
import io
import os
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from smf import brands
from smf.posting import hand_posted as H
from smf.posting import past_posts as PAST
from smf.posting import posting_cli
from smf.posting import results as R
from smf.posting import shorts as SH
from smf.posting import visits as VI
from smf.studio import batch_cli, dedup, links
from smf.studio import posts as P
from smf.studio.lint import Rules
from smf.youtube import youtube_cli
from tests.posting_fakes import SendCase, approve, brand_answers, drop_video, target
from tests.test_brands import BAKERY

SITE = "https://www.mapleandmain.example/classes"
NOW = datetime(2030, 1, 20, 12, 0, tzinfo=timezone.utc)
ANSWERS = brand_answers(BAKERY, targets=[target("person", p, 101) for p in
                                         ("instagram", "facebook", "linkedin", "youtube", "tiktok")]
                        + [target("person", "twitter", None)], video={"inbox_folder": "Inputs/Edited"})
ANSWERS["business"]["website"] = "mapleandmain.example"


def tag(content, source="linkedin"):
    return "utm_source=%s&utm_medium=social&utm_campaign=social-posts&utm_content=%s" % (source, content)


class LinksCase(SendCase):
    BAKERY_ANSWERS = ANSWERS

    def made(self, text="", platform="linkedin", pid="li-1a2b", **kw):
        post = self.post(self.bakery, pid=pid, text=text, platform=platform, media=[], approved=False, **kw)
        self.notes = links.tag_post(self.bakery, post)
        return post

    def words(self, text, **kw):
        return self.made(text, **kw).text


class TestTagging(LinksCase):
    def test_the_brands_own_link_carries_the_post(self):
        self.assertEqual(self.words("Book: %s." % SITE), "Book: %s?%s." % (SITE, tag("li-1a2b")))
        self.assertIn("which post they came from", self.notes[0])

    def test_what_was_in_the_address_stays(self):
        self.assertEqual(self.words(SITE + "?day=sat#times"), "%s?day=sat&%s#times" % (SITE, tag("li-1a2b")))
        self.assertEqual(self.words("(see %s/)" % SITE), "(see %s/?%s)" % (SITE, tag("li-1a2b")))
        self.assertEqual(self.words(SITE + "/a_(b)"), "%s/a_(b)?%s" % (SITE, tag("li-1a2b")))

    def test_only_the_brands_own_website(self):
        for other in ("https://example.com/a", "https://mapleandmain.example.evil.test/", "https://notmapleandmain.example/",
                      "https://mapleandmain.example@example.org/", "mailto:hi@" + "mapleandmain.example", "tel:+15550100",
                      "mapleandmain.example/classes", "https://[broken", "https://mapleandmain.example/caf\u00e9"):
            self.assertEqual(self.words(other), other)
        self.assertIn("utm_content", self.words("https://shop.mapleandmain.example"))

    def test_a_website_that_is_one_page_of_a_shared_site(self):
        self.bakery.data["business"]["website"] = "https://shops.example/maple"
        self.assertIn("utm_", self.words("https://shops.example/maple/bread"))
        for other in ("https://shops.example/maples", "https://shops.example/", "https://a.shops.example/maple"):
            self.assertEqual(self.words(other), other)

    def test_no_website_no_tags(self):
        for none in ("", "TODO", None):
            self.bakery.data["business"]["website"] = none
            self.assertEqual(self.words(SITE), SITE)

    def test_a_persons_own_tags_are_left_alone(self):
        own = SITE + "?utm_campaign=spring"
        self.assertEqual(self.words(own), own)

    def test_twice_changes_nothing_and_a_reused_post_gets_its_own_tag(self):
        once = self.words(SITE)
        self.assertEqual(self.words(once), once)
        self.assertEqual(self.words(once, pid="li-new"), "%s?%s" % (SITE, tag("li-new")))
        self.assertEqual(links.untagged(once + " " + SITE + "?a=1&" + tag("x")), SITE + " " + SITE + "?a=1")

    def test_every_place_and_only_where_a_link_can_be_tapped(self):
        p = self.made("a " + SITE, platform="twitter", pid="tw-1", thread=["b " + SITE], first_comment=SITE, link=SITE)
        for words in (p.text, p.thread[0], p.first_comment, p.link):
            self.assertIn(tag("tw-1", "x"), words)
        for platform, media_type in (("instagram", ""), ("tiktok", ""), ("youtube", "")):
            p = self.made(SITE, platform=platform, first_comment=SITE, link=SITE, media_type=media_type)
            self.assertEqual((p.text, p.first_comment), (SITE, SITE))
            self.assertIn("utm_content", p.link)
        self.assertIn("utm_content", self.words(SITE, platform="youtube", media_type="video"))

    def test_words_that_would_be_too_long_are_left_and_said(self):
        text = "x" * 440 + " " + SITE
        self.assertEqual(self.words(text, platform="threads"), text)
        self.assertIn("without a tag", self.notes[0])

    def test_a_first_comment_too_long_with_its_tag_goes_without(self):
        said = "x" * 1200 + " " + SITE                              # LinkedIn takes 1,250 there, far less than a caption
        self.assertEqual(self.made("a", platform="linkedin", first_comment=said).first_comment, said)
        self.assertIn("the first comment", self.notes[0])

    def test_switched_off_and_approved_posts_are_untouched(self):
        post = approve(self.post(self.bakery, text=SITE, platform="linkedin", media=[]))
        self.assertEqual(links.tag_post(self.bakery, post), [])
        self.assertEqual((post.text, P.approval_is_current(post)), (SITE, True))
        off = brands.update(self.bakery.id, {"accounts": {"tag_website_links": False}})
        self.bakery = off
        self.assertEqual(self.words(SITE), SITE)


class TestChecksDoNotTrip(LinksCase):
    def test_the_rules_and_the_facts_read_the_words_without_tags(self):
        self.bakery.data["style"]["banned_words"] = ["social"]
        self.bakery.data.setdefault("compliance", {})["drop_terms"] = ["1a2b"]
        rules = Rules.for_brand(self.bakery)
        before = self.post(self.bakery, pid="li-1a2b", text="Come to class. " + SITE, platform="linkedin", media=[],
                           approved=False, link=SITE, first_comment=SITE)
        seen = (P.publishable_text(before), P.publishable_sha(before), P.link_words(before), [str(f) for f in before.lint(rules)])
        links.tag_post(self.bakery, before)
        self.assertIn("utm_content", before.text)
        self.assertEqual(seen, (P.publishable_text(before), P.publishable_sha(before), P.link_words(before),
                                [str(f) for f in before.lint(rules)]))

    def test_a_banned_word_in_the_persons_own_link_is_still_found(self):
        post = self.made(SITE + "?utm_content=cures-everything")
        self.assertIn("cures-everything", P.publishable_text(post))

    def test_length_counts_the_tags(self):
        post = self.made("Hi " + SITE, platform="threads")
        post.text = "x" * (501 - len(post.text)) + post.text
        self.assertTrue(any(f.rule == "char-limit" for f in post.lint(Rules.for_brand(self.bakery))))

    def test_approval_covers_the_tag(self):
        post = approve(self.made(SITE))
        post.text = links.untagged(post.text)
        self.assertEqual(P.approval_state(post), "changed")

    def test_a_repeat_is_still_a_repeat(self):
        text = "Two seats left this Saturday " + SITE
        self.assertEqual(PAST.words_key(self.words(text)), PAST.words_key(text))
        self.assertEqual(dedup.similarity(self.words(text), text), 1.0)


class TestWherePostsAreMade(LinksCase):
    def test_posts_add(self):
        draft = Path(self.tmp.name) / "draft.txt"
        draft.write_text("What do you bake on a slow Sunday?\n\n" + SITE, encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            batch_cli.main(["add", "--brand", self.bakery.id, "--batch", "week-1", "--identity", "person", "--platform",
                            "linkedin", "--draft", str(draft), "--first-comment", SITE, "--allow-problems"])
        post = P.load_batch(self.bakery.path("Output", "batches", "week-1.json"), self.bakery.id)[0][0]
        self.assertEqual(links.tags_on(post), {post.id})
        self.assertIn(tag(post.id), post.first_comment)
        self.assertEqual(post.facts_check["words_sha"], P.publishable_sha(post))
        self.assertIn("which post they came from", out.getvalue())

    def test_the_shorts_planner(self):
        drop_video(self.bakery.path("Inputs", "Edited"), "rye.mp4", "Rye at seven. " + SITE)
        plan = SH.plan_shorts(self.bakery, days=30, save=True)
        by = {p.platform: p for p in P.load_batch(plan["batch"], self.bakery.id)[0]}
        self.assertEqual(links.tags_on(by["linkedin"]), {by["linkedin"].id})
        self.assertEqual(links.tags_on(by["instagram"]), set())

    def test_a_long_video_only_where_words_were_just_given(self):
        brief = {"video_id": "flat-loaf", "call_to_action": {"link": SITE}, "release": {"first_comment": SITE},
                 "description": {"opening": "", "answer": "", "text": "Classes: " + SITE}}
        youtube_cli._tag_links(self.bakery, brief, SimpleNamespace(stage="", offer=None, description="d.json", first_comment=None))
        self.assertEqual(brief["description"]["text"], "Classes: %s?%s" % (SITE, tag("youtube-flat-loaf", "youtube")))
        self.assertEqual((brief["call_to_action"]["link"], brief["release"]["first_comment"]), (SITE, SITE))


class VisitsCase(LinksCase):
    def setUp(self):
        super().setUp()
        self.one, self.two = self.made("Rye. " + SITE, pid="li-1"), self.made("Oats. " + SITE, pid="li-2")
        self.waiting = self.made("Later. " + SITE, pid="li-3")
        for p in (self.one, self.two):
            p.status = "scheduled"
        self.batch(self.bakery, [self.one, self.two, self.waiting])

    def file(self, text, name="export.csv", encoding="utf-8"):
        path = os.path.join(self.tmp.name, name)
        Path(path).write_bytes(text.encode(encoding))
        return path

    def bring(self, text, columns=None, confirm=True):
        return VI.from_export(self.bakery, self.file(text), columns, confirm=confirm, now=NOW)

    def summary(self, days=30):
        return R.summary(self.bakery, days, now=NOW)


class TestBringingNumbersIn(VisitsCase):
    def test_preview_saves_nothing_then_confirm_saves(self):
        text = "utm_content,Sessions\nli-1,\"1,040\"\nspring,7\nli-3,2\n(not set),300\n"
        out = self.bring(text, confirm=False)
        self.assertEqual((out["saved"], VI.read(self.bakery)[0]), (False, {}))
        said = "\n".join(out["lines"])
        for words in ("1,040 visits", "leads not given", "'spring'  7 visits", "'li-3'", "1 line has no tag", "--confirm"):
            self.assertIn(words, said)
        self.bring(text)
        self.assertEqual({k: r["metrics"] for k, r in VI.read(self.bakery)[0].items()}, {("week-1.json", "li-1"): {"visits": 1040}})

    def test_with_no_website_saved_it_says_why_nothing_is_tagged(self):
        text = "utm_content,visits,leads\nother,40,1\n"
        said = "\n".join(self.bring(text)["lines"])
        self.assertIn("40 visits, 1 lead:", said)
        self.assertNotIn("no website is saved", said)                  # this brand has one, and tagged posts
        self.bakery = brands.update(self.bakery.id, {"business": {"website": ""}})
        self.batch(self.bakery, [self.post(self.bakery, "plain", text="Rye at seven.")])
        self.assertIn("no website is saved", "\n".join(self.bring(text)["lines"]))

    def test_an_analytics_export_with_notes_above_it(self):
        text = "\ufeff# ----\n# Free form, by tag\n# ----\n\nSession manual ad content,Sessions,Key events\n,350,9\nli-1,40,3\n"
        self.assertEqual(self.bring(text)["rows"][0]["metrics"], {"visits": 40})        # a key event is not a lead by itself
        self.assertEqual(self.bring(text, {"leads": "Key events"})["rows"][0]["metrics"], {"visits": 40, "leads": 3})

    def test_semicolons_and_empty_boxes(self):
        rows = self.bring("utm_content;visits;leads\nli-1;;2\nli-2;0;\n")["rows"]
        self.assertEqual([r["metrics"] for r in rows], [{"leads": 2}, {"visits": 0}])

    def test_matching_is_exact(self):
        out = self.bring("utm_content,visits\nLI-1,5\nli-1-x,5\nli-,5\n")
        self.assertEqual((out["rows"], len(out["unmatched"]), out["saved"]), ([], 3, False))

    def test_a_tag_two_posts_carry_belongs_to_neither(self):
        self.batch(self.bakery, [self.one], name="week-2.json")
        out = self.bring("utm_content,visits\nli-1,5\n")
        self.assertIn("more than one post", out["unmatched"][0])

    def test_one_problem_and_nothing_is_saved(self):
        for text in ("utm_content,visits\nli-1,1.2K\nli-2,4\n", "utm_content,page,visits\nli-1,/a,3\nli-1,/b,4\nli-2,1\n",
                     "tag,visits\nli-1,4\n", "utm_content,users\nli-1,4\n", "utm_content,visits\n", "",
                     "utm_content,visits,sessions\nli-1,4,5\n"):
            with self.assertRaises(VI.VisitsError, msg=text):
                self.bring(text)
        with self.assertRaises(VI.VisitsError):
            self.bring("utm_content,visits\nli-1,4\n", {"leads": "visits"})
        with self.assertRaises(VI.VisitsError):
            VI.from_export(self.bakery, self.file("utm_content,visits\nli-1,4\n", encoding="utf-16"))
        self.assertEqual(VI.read(self.bakery)[0], {})

    def test_newest_counts_each_measure_on_its_own_and_fewer_is_said(self):
        self.bring("utm_content,visits\nli-1,40\n")
        VI.save_typed(self.bakery, "li-1", ["leads=2"], confirm=True, now=NOW)
        out = self.bring("utm_content,visits\nli-1,12\n")
        self.assertIn("40 visits before", "\n".join(out["lines"]))
        self.assertEqual(VI.read(self.bakery)[0][("week-1.json", "li-1")]["metrics"], {"visits": 12, "leads": 2})
        log = Path(self.bakery.state_dir, VI.LOG).read_text(encoding="utf-8")
        self.assertEqual(len(log.splitlines()), 3)                                    # nothing earlier was rewritten

    def test_typed_numbers(self):
        for wrong in (["views=3"], ["visits=lots"], []):
            with self.assertRaises(H.HandPostedError):
                VI.save_typed(self.bakery, "li-1", wrong, confirm=True)
        with self.assertRaises(VI.VisitsError):
            VI.save_typed(self.bakery, "li-3", ["visits=1"], confirm=True)

    def test_from_the_command(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = posting_cli.cli_results(["--brand", self.bakery.id, "--visits", "li-1", "visits=4", "leads=1", "--confirm"])
            code += posting_cli.cli_results(["--brand", self.bakery.id, "--visits-file",
                                             self.file("What,How many\nli-2,9\n"), "--tag-column", "What",
                                             "--visits-column", "How many", "--confirm"])
        self.assertEqual(code, 0, out.getvalue())
        self.assertEqual(len(VI.read(self.bakery)[0]), 2)
        self.assertEqual(self.service.requests, [])


class TestSummary(VisitsCase):
    def test_one_line_when_there_are_none_and_none_without_tagged_posts(self):
        self.assertEqual(sum("No website visits or leads" in line for line in self.summary()["lines"]), 1)
        self.one.text = self.two.text = "No link."
        self.batch(self.bakery, [self.one, self.two])
        self.assertFalse(any("website" in line.lower() for line in self.summary()["lines"]))

    def test_visits_and_leads_beside_views_and_unknown_is_not_zero(self):
        self.two.status = "exported"
        self.batch(self.bakery, [self.one, self.two])
        H.mark_posted(self.bakery, "li-2", "https://www.linkedin.com/posts/oats-1", "2030-01-06 09:00", confirm=True, now=NOW)
        H.save_numbers(self.bakery, "li-2", ["views=1200"], confirm=True, now=NOW)
        before = self.summary()
        self.bring("utm_content,visits,leads\nli-1,40,\nli-2,12,3\n")
        after = self.summary()
        shown = [line for line in after["lines"] if "visits" in line and "(as of" in line]
        self.assertIn("3 leads, 12 visits, 1,200 views", shown[0])
        self.assertIn("leads not known, 40 visits, views not known", shown[1])
        for same in ("totals", "scored", "posts_with_results", "top"):
            self.assertEqual(before[same], after[same])
        self.assertIn("2 older posts have", "\n".join(self.summary(days=1)["lines"]))

    def test_another_brands_numbers_are_never_read(self):
        self.bring("utm_content,visits\nli-1,40\n")
        log = Path(self.clinic.state_dir, VI.LOG)
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_bytes(Path(self.bakery.state_dir, VI.LOG).read_bytes() + b"broken\n")
        self.assertEqual(VI.read(self.clinic), ({}, 1))


if __name__ == "__main__":
    unittest.main()
