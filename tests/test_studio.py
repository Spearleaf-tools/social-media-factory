"""Writing-engine tests: the copy checker, batches, and the drip schedule.

    python -m unittest discover -s tests -t . -v
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands                                        # noqa: E402
from smf.studio import batch_cli, contract, posts as P        # noqa: E402
from smf.studio.lint import Rules, claim_words, is_clean, lint_caption, rules_to_read, x_length, x_links      # noqa: E402
from smf.studio.review import store as S                      # noqa: E402
from smf.youtube.questions import triage                                    # noqa: E402
from tests.test_brands import BAKERY, CLINIC                  # noqa: E402

FOUR = {"accounts": {"provider": "metricool", "targets": [
    {"identity": "person", "platform": pf, "provider_brand_id": 101, "connected": True}
    for pf in ("linkedin", "instagram", "facebook", "twitter")] + [
    {"identity": "company", "platform": pf, "provider_brand_id": 102, "connected": True}
    for pf in ("linkedin", "instagram", "facebook")]}}


class StudioCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="studio ' é ")
        self.patches = [mock.patch.object(brands, "CLIENT_DIR", os.path.join(self.tmp.name, "Client")),
                        mock.patch.object(brands, "ROOT", self.tmp.name)]
        for p in self.patches:
            p.start()
        answers = json.loads(json.dumps(BAKERY))
        answers.update(json.loads(json.dumps(FOUR)))
        self.brand = brands.create("maple-and-main", "Maple & Main Bakery", answers)
        self.rules = Rules.for_brand(self.brand)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def post(self, pid, platform="linkedin", identity="person", topic="t1", text="Bake day is Saturday.", **kw):
        return P.Post(id=pid, brand=self.brand.id, identity=identity, platform=platform, text=text,
                      topic_id=topic, **kw)


def rules_of(findings):
    return {(f.severity, f.rule) for f in findings}


class TestLintNeedsABrand(StudioCase):
    def test_there_is_no_default_brand(self):
        with self.assertRaises(TypeError):
            lint_caption("hello", "linkedin", None)

    def test_clean_copy_is_clean(self):
        text = "We proof the dough for eighteen hours.\n\nThat is why the crust cracks when you press it."
        self.assertEqual(lint_caption(text, "linkedin", self.rules), [])


class TestUniversalRules(StudioCase):
    def test_platform_character_limits(self):
        self.assertIn(("ERROR", "char-limit"), rules_of(lint_caption("x" * 281, "twitter", self.rules)))
        self.assertNotIn(("ERROR", "char-limit"), rules_of(lint_caption("x" * 281, "linkedin", self.rules)))

    def test_thread_only_on_x_and_every_tweet_is_checked(self):
        p = self.post("a", platform="linkedin", thread=["second"])
        self.assertIn(("ERROR", "thread-platform"), rules_of(p.lint(self.rules)))
        q = self.post("b", platform="twitter", thread=["fine", "y" * 300])
        errs = q.lint(self.rules)
        self.assertTrue(any(f.rule == "char-limit" and "[tweet 3]" in f.detail for f in errs))


class TestBrandRules(StudioCase):
    def test_never_mention_full_name_and_distinctive_first_word(self):
        self.assertIn(("ERROR", "never-mention"), rules_of(lint_caption("We supply Harbour Street Cafe.", "instagram", self.rules)))
        self.assertIn(("ERROR", "never-mention"), rules_of(lint_caption("Ask the team at Harbour.", "instagram", self.rules)))
        self.assertTrue(is_clean("A street cafe near the harbourside.", "instagram", self.rules))

    def test_own_brand_is_never_flagged_even_if_listed_by_mistake(self):
        r = Rules(never_mention=["Maple & Main"], own_brands=["Maple & Main"]).compile()
        self.assertTrue(is_clean("Maple & Main opens at seven.", "instagram", r))

    def test_generic_first_words_do_not_become_bans(self):
        r = Rules(never_mention=["First Dental Group"]).compile()
        self.assertTrue(is_clean("The first loaf sold out.", "instagram", r))

    def test_tags_are_a_brand_choice_per_platform(self):
        self.assertIn(("ERROR", "no-tags"), rules_of(lint_caption("New loaf #sourdough", "linkedin", self.rules)))
        self.assertTrue(is_clean("New loaf #sourdough", "instagram", self.rules))
        self.assertTrue(is_clean("We are #1 for rye.", "linkedin", self.rules))          # "#1" is not a hashtag
        relaxed = Rules(no_tags_on=()).compile()
        self.assertTrue(is_clean("New loaf #sourdough", "linkedin", relaxed))

    def test_long_dashes_are_a_brand_choice(self):
        self.assertIn(("ERROR", "em-dash"), rules_of(lint_caption("Bread — slowly.", "instagram", self.rules)))
        self.assertTrue(is_clean("Bread — slowly.", "instagram", Rules(no_em_dashes=False).compile()))

    def test_plain_language_pack_can_be_switched_off_and_extended(self):
        self.assertIn(("ERROR", "banned-word"), rules_of(lint_caption("An innovative loaf.", "instagram", self.rules)))
        self.assertIn(("ERROR", "banned-phrase"), rules_of(lint_caption("Let's dive in to rye.", "instagram", self.rules)))
        off = Rules(plain_language_pack=False, banned_words=["artisanal"]).compile()
        self.assertTrue(is_clean("An innovative loaf.", "instagram", off))
        self.assertIn(("ERROR", "banned-word"), rules_of(lint_caption("An artisanal loaf.", "instagram", off)))

    def test_length_rules_warn_and_lists_are_exempt_from_paragraph_caps(self):
        long_sentence = " ".join(["word"] * 30) + "."
        self.assertIn(("WARN", "sentence-words"), rules_of(lint_caption(long_sentence, "linkedin", self.rules)))
        steps = "My first checks:\n1. Flour weight.\n2. Water temperature.\n3. Starter age.\n4. Room temperature.\n5. Time."
        self.assertEqual(lint_caption(steps, "linkedin", self.rules), [])

    def test_overpromises_warn(self):
        self.assertIn(("WARN", "overpromise"), rules_of(lint_caption("This will fix your starter.", "instagram", self.rules)))

    def test_regulated_terms_come_from_the_brand(self):
        with mock.patch.object(brands, "CLIENT_DIR", brands.CLIENT_DIR):
            answers = json.loads(json.dumps(CLINIC))
            answers["compliance"] = {"pack": "health", "drop_terms": ["cures plantar fasciitis"],
                                     "hold_terms": ["shockwave therapy"]}
            clinic = brands.create("stride-physio", "Stride Physio", answers)
        r = Rules.for_brand(clinic)
        got = rules_of(lint_caption("Our plan cures plantar fasciitis. We also offer shockwave therapy.", "instagram", r))
        self.assertIn(("ERROR", "never-publish"), got)
        self.assertIn(("WARN", "needs-sign-off"), got)
        self.assertTrue(is_clean("Our plan cures plantar fasciitis.", "instagram", self.rules))   # the bakery has no such rule


    def test_a_never_claim_line_works_however_the_owner_began_it(self):
        saved = {"drop_terms": ["That every piano can be saved", "We guarantee"], "hold_terms": ["That we treat arthritis"]}
        shop = brands.create("piano-shop", "Piano Shop", dict(json.loads(json.dumps(CLINIC)), compliance=saved))
        r = Rules.for_brand(shop)
        for text in ("Every piano can be saved", "every piano can be saved, we promise", "That every piano can be saved."):
            self.assertIn(("ERROR", "never-publish"), rules_of(lint_caption(text, "facebook", r)), text)
        self.assertIn(("WARN", "needs-sign-off"), rules_of(lint_caption("Our tuners treat arthritis.", "facebook", r)))
        for text in ("Some pianos can be tuned.", "There is no guarantee."):         # one bare word is never made the rule
            self.assertNotIn(("ERROR", "never-publish"), rules_of(lint_caption(text, "facebook", r)), text)
        self.assertEqual({k: shop.data["compliance"][k] for k in saved}, saved)
        self.assertIn("never_publish", triage("every piano can be saved", shop)[0])

    def test_a_full_stop_or_a_curly_quote_in_a_listed_line_hides_no_claim(self):
        saved = {"drop_terms": ["Every piano can be saved.", "We\u2019re the best in town", "\u201cNever needs tuning!\u201d", "Dr."],
                 "hold_terms": ["We treat arthritis."]}
        shop = brands.create("piano-shop", "Piano Shop", dict(json.loads(json.dumps(CLINIC)), compliance=saved))
        r = Rules.for_brand(shop)
        for text in ("Every piano can be saved, we promise", "We're the best in town", "We\u2019re the best in town, ask anyone.",
                     "It never needs tuning again.", "Ask Dr. Reyes."):
            self.assertIn(("ERROR", "never-publish"), rules_of(lint_caption(text, "facebook", r)), text)
        self.assertIn(("WARN", "needs-sign-off"), rules_of(lint_caption("We treat arthritis gently.", "facebook", r)))
        for text in ("Every piano can be tuned.", "Were the best in town there?", "A hundred children came."):    # "Dr." keeps its stop
            self.assertNotIn(("ERROR", "never-publish"), rules_of(lint_caption(text, "facebook", r)), text)
        self.assertEqual({k: shop.data["compliance"][k] for k in saved}, saved)

    def test_a_curly_or_a_straight_quote_never_hides_a_line_that_needs_the_disclaimer(self):
        curly, straight = "Our \u201cmiracle\u201d loaf, it\u2019s back", "Our \"miracle\" loaf, it's back"
        for saved in (curly, straight):
            compliance = {"hold_terms": [saved], "disclaimer": "We bake with nuts."}
            shop = brands.update(self.brand.id, {"compliance": compliance})
            for typed in (curly, straight):
                found = rules_of(self.post("a", text=typed + " today.").lint(Rules.for_brand(shop)))
                self.assertIn(("ERROR", "disclaimer-missing"), found, (saved, typed))
                carried = self.post("b", text=typed + " today.\n\nWe bake with nuts.").lint(Rules.for_brand(shop))
                self.assertNotIn(("ERROR", "disclaimer-missing"), rules_of(carried), (saved, typed))
            self.assertEqual(shop.data["compliance"]["hold_terms"], [saved])

    def test_a_curly_or_a_straight_quote_never_hides_a_name_on_the_never_mention_list(self):
        curly, straight = "Rosa\u2019s Knives", "Rosa's Knives"
        for saved in (curly, straight):
            shop = brands.update(self.brand.id, {"never_mention": [saved]})
            for typed in (curly, straight, "Rosa\u2019s", "Rosa's"):
                found = [f for f in lint_caption("Better than %s." % typed, "facebook", Rules.for_brand(shop)) if f.rule == "never-mention"]
                self.assertEqual([(f.severity, f.excerpt) for f in found][:1], [("ERROR", typed)], (saved, typed))
                self.assertIn(saved, found[0].detail)                    # shown as they typed it in the settings
            self.assertEqual(shop.data["never_mention"], [saved])

    def test_a_curly_or_a_straight_apostrophe_never_hides_a_banned_word_or_phrase(self):
        r = Rules.for_brand(self.brand)
        for saved_phrase, saved_word in (("that\u2019s a wrap", "y\u2019all"), ("that's a wrap", "y'all")):
            r.banned_phrases, r.banned_words = [saved_phrase], [saved_word]
            for typed in ("That\u2019s a wrap, y\u2019all.", "That's a wrap, y'all."):
                found = rules_of(lint_caption(typed, "facebook", r))
                self.assertIn(("ERROR", "banned-phrase"), found, (saved_phrase, typed))
                self.assertIn(("ERROR", "banned-word"), found, (saved_word, typed))
        self.assertNotIn(("ERROR", "banned-phrase"), rules_of(lint_caption("Thats a wrap.", "facebook", r)))

    def test_a_line_break_never_hides_a_line_that_needs_the_disclaimer(self):
        shop = brands.update(self.brand.id, {"compliance": {"hold_terms": ["treats sore joints"], "disclaimer": "We bake with nuts."}})
        for typed in ("Our loaf treats\nsore joints.", "Our loaf treats  sore\n\njoints."):
            found = rules_of(self.post("a", text=typed).lint(Rules.for_brand(shop)))
            self.assertIn(("ERROR", "disclaimer-missing"), found, typed)
            carried = self.post("b", text=typed + "\n\nWe bake with nuts.").lint(Rules.for_brand(shop))
            self.assertNotIn(("ERROR", "disclaimer-missing"), rules_of(carried), typed)


class TestBatches(StudioCase):
    def test_round_trip_and_atomic_write(self):
        path = self.brand.path("Output", "batches", "week 1's batch.json")
        P.save_batch([self.post("a"), self.post("b", platform="instagram", media_paths=["x.png"])], path, {"note": "w1"})
        loaded, meta = P.load_batch(path, self.brand.id)
        self.assertEqual([p.id for p in loaded], ["a", "b"])
        self.assertEqual(meta["brand"], "maple-and-main")
        self.assertEqual([f for f in os.listdir(os.path.dirname(path)) if f.startswith(".tmp-")], [])

    def test_a_batch_cannot_mix_brands_or_be_opened_as_another_brand(self):
        other = P.Post(id="z", brand="stride-physio", identity="person", platform="instagram", text="x")
        with self.assertRaises(ValueError):
            P.save_batch([self.post("a"), other], self.brand.path("Output", "batches", "mixed.json"))
        path = self.brand.path("Output", "batches", "b.json")
        P.save_batch([self.post("a")], path)
        with self.assertRaises(ValueError) as cm:
            P.load_batch(path, "stride-physio")
        self.assertIn("belongs to maple-and-main", str(cm.exception))

    def test_unknown_keys_from_a_newer_file_are_ignored(self):
        path = self.brand.path("Output", "batches", "b.json")
        P.save_batch([self.post("a")], path)
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        data["posts"][0]["field_from_the_future"] = 1
        Path(path).write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(P.load_batch(path, self.brand.id)[0][0].id, "a")

    def test_check_batch_sets_status_and_leaves_decided_posts_alone(self):
        good = self.post("good")
        bad = self.post("bad", text="An innovative loaf.")
        insta = self.post("ig", platform="instagram")
        decided = self.post("done", text="An innovative loaf.", status="approved")
        rep = P.check_batch([good, bad, insta, decided], self.brand)
        self.assertEqual((good.status, bad.status, insta.status, decided.status),
                         ("lint_pass", "draft", "draft", "approved"))
        self.assertTrue(any("media-required" in e for e in insta.lint_errors))
        self.assertEqual(rep, {"total": 4, "clean": 1, "blocked": 2})

    def test_a_post_for_an_identity_the_brand_lacks_is_an_error(self):
        with self.assertRaises(brands.BrandError):
            P.check_batch([self.post("a", identity="doctor")], self.brand)

    def test_sourcing_is_never_passed_by_default(self):
        self.assertEqual(self.post("a").sourcing, "unverified")

    def test_future_time(self):
        now = datetime(2026, 9, 1, 12, 0, tzinfo=timezone.utc)
        p = self.post("a")
        self.assertIn("no scheduled time", P.future_time_problem(p, now=now))
        p.scheduled_time_iso = "2026-09-01T11:00:00Z"
        self.assertIn("past", P.future_time_problem(p, now=now))
        p.scheduled_time_iso = "2026-09-01T12:10:00Z"
        self.assertIn("less than 30", P.future_time_problem(p, now=now))
        p.scheduled_time_iso = "2026-09-02T12:10:00Z"
        self.assertIsNone(P.future_time_problem(p, now=now))


class TestDrip(StudioCase):
    def week(self, topics=("t1", "t2", "t3"), identities=("person",)):
        out = []
        for ident in identities:
            for t in topics:
                for pf in self.brand.platforms_for(ident):
                    out.append(self.post("%s-%s-%s" % (ident, t, pf), platform=pf, identity=ident, topic=t))
        return out

    def days(self, posts):
        return {(p.identity, p.platform, p.topic_id): p.scheduled_time_local[:10] for p in posts}

    def test_each_topic_is_on_one_account_per_day_and_rotates(self):
        posts = self.week()
        cal = P.assign_drip_slots(posts, self.brand, start_date="2026-10-05")
        self.assertEqual(cal["span_days"], 4)
        self.assertTrue(P.assert_drip(posts))
        per_day = {}
        for p in posts:
            per_day.setdefault((p.scheduled_time_local[:10], p.topic_id), []).append(p.platform)
        self.assertTrue(all(len(v) == 1 for v in per_day.values()))
        # and no account gets two evergreen posts on one day
        per_account_day = {}
        for p in posts:
            per_account_day.setdefault((p.platform, p.scheduled_time_local[:10]), []).append(p.id)
        self.assertTrue(all(len(v) == 1 for v in per_account_day.values()))

    def test_two_identities_never_run_the_same_topic_the_same_day(self):
        posts = self.week(topics=("t1", "t2"), identities=("person", "company"))
        P.assign_drip_slots(posts, self.brand, start_date="2026-10-05")
        self.assertTrue(P.assert_drip(posts))

    def test_more_topics_than_platforms_spills_to_later_days_without_collisions(self):
        posts = self.week(topics=tuple("t%d" % i for i in range(1, 8)))
        cal = P.assign_drip_slots(posts, self.brand, start_date="2026-10-05", days=7)
        self.assertTrue(P.assert_drip(posts))
        self.assertGreater(cal["span_days"], 4)

    def test_news_goes_out_on_day_zero_and_is_exempt_from_the_guard(self):
        posts = [self.post("n-%s" % pf, platform=pf, topic="breaking", lane="news")
                 for pf in ("linkedin", "instagram", "facebook")]
        P.assign_drip_slots(posts, self.brand, start_date="2026-10-05")
        self.assertEqual({p.scheduled_time_local[:10] for p in posts}, {"2026-10-05"})
        self.assertTrue(P.assert_drip(posts))

    def test_the_guard_refuses_a_hand_made_broadcast(self):
        posts = [self.post("x-%s" % pf, platform=pf, topic="t1", scheduled_time_local="2026-10-05 10:00")
                 for pf in ("linkedin", "instagram")]
        with self.assertRaises(P.DripError) as cm:
            P.assert_drip(posts)
        self.assertIn("all on 2026-10-05", str(cm.exception))

    def test_a_platform_the_identity_does_not_have_is_an_error_not_day_zero(self):
        with self.assertRaises(ValueError) as cm:
            P.assign_drip_slots([self.post("a", platform="twitter", identity="company")], self.brand)
        self.assertIn("does not post on twitter", str(cm.exception))

    def test_start_defaults_to_tomorrow_and_times_use_the_brands_windows_and_timezone(self):
        posts = self.week(topics=("t1",))
        P.assign_drip_slots(posts, self.brand)
        tomorrow = (datetime.now(ZoneInfo(self.brand.timezone)) + timedelta(days=1)).strftime("%Y-%m-%d")
        self.assertEqual(min(p.scheduled_time_local[:10] for p in posts), tomorrow)
        self.assertTrue(all(p.scheduled_time_local[-5:] in self.brand.posting_windows for p in posts))
        p = posts[0]
        local = datetime.strptime(p.scheduled_time_local, "%Y-%m-%d %H:%M")
        utc = datetime.strptime(p.scheduled_time_iso, "%Y-%m-%dT%H:%M:%SZ")
        self.assertIn((utc - local).total_seconds() / 3600, (4.0, 5.0))        # New York, summer or winter

    def test_same_input_same_schedule(self):
        a, b = self.week(), self.week()
        P.assign_drip_slots(a, self.brand, start_date="2026-10-05")
        P.assign_drip_slots(b, self.brand, start_date="2026-10-05")
        self.assertEqual(self.days(a), self.days(b))

    def test_topic_order_is_the_callers_priority_and_makes_input_order_irrelevant(self):
        """Without topic_order, the first topic seen gets the first slot (the planner's order is
        the priority). With it, shuffled input gives the same calendar."""
        a, b = self.week(), self.week()
        order = ["t1", "t2", "t3"]
        P.assign_drip_slots(a, self.brand, start_date="2026-10-05", topic_order=order)
        P.assign_drip_slots(list(reversed(b)), self.brand, start_date="2026-10-05", topic_order=order)
        self.assertEqual(self.days(a), self.days(b))

    def test_posts_in_one_window_are_staggered(self):
        posts = [self.post("p%d" % i, platform="facebook", topic="n%d" % i, lane="news") for i in range(8)]
        P.assign_drip_slots(posts, self.brand, start_date="2026-10-05")
        times = [p.scheduled_time_local for p in posts]
        self.assertEqual(len(times), len(set(times)))


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestDripStartsOnTheStartDate(StudioCase):
    def test_the_first_post_goes_out_on_the_start_date_not_after_an_empty_day(self):
        posts = [self.post("a", platform="twitter", topic="t1"), self.post("b", platform="facebook", topic="t2")]
        P.assign_drip_slots(posts, self.brand, start_date="2026-10-05")
        self.assertEqual(min(p.scheduled_time_local[:10] for p in posts), "2026-10-05")
        self.assertTrue(P.assert_drip(posts))


class TestPlannerOnlyPlansWhatCanBeDrawn(StudioCase):
    def test_a_brand_with_no_photos_is_never_given_a_photo_or_screenshot_slot(self):
        from smf.studio import plan
        for job in ("reach", "trust", "lead_gen"):
            ids = {f["id"] for f in plan.formats_for(self.brand, job)}
            self.assertTrue(ids <= set(plan.DRAWS_AS), (job, ids))

    def test_once_the_brand_has_its_own_photos_those_kinds_are_offered(self):
        from smf.studio import plan
        Path(self.brand.path("Brand", "brand-kit", "photos", "bench.jpg")).write_bytes(b"x")
        ids = {f["id"] for f in plan.formats_for(self.brand, "trust")}
        self.assertIn("real-photo-or-video", ids)

    def test_the_planners_table_matches_the_renderers(self):
        from smf.studio import plan
        try:
            from smf.studio.render.spec import FORMATS_FOR_PLANNED_VISUAL, NO_KEY_FORMATS
        except ImportError:
            self.skipTest("the renderer package is not importable here")
        self.assertEqual(plan.DRAWS_AS, FORMATS_FOR_PLANNED_VISUAL)
        for formats in plan.DRAWS_AS.values():
            self.assertTrue(set(formats) <= set(NO_KEY_FORMATS))


class TestLengthOnX(StudioCase):
    def over(self, text, platform="twitter"):
        return ("ERROR", "char-limit") in rules_of(lint_caption(text, platform, self.rules))

    def test_x_counts_emoji_and_asian_letters_twice_and_a_link_as_23(self):
        self.assertTrue(self.over("\u3042" * 141))
        self.assertFalse(self.over("\u3042" * 140))
        self.assertTrue(self.over("a" * 270 + "\U0001F35E" * 6))
        self.assertFalse(self.over("Our menu: https://www.mapleandmain.example/" + "menu/" * 60))
        self.assertTrue(self.over("https://www.mapleandmain.example/" + "menu/" * 120, "threads"))      # only X shortens links

    def test_a_file_name_is_words_and_not_a_link(self):
        self.assertEqual(x_length("bread.pdf"), 9)
        self.assertEqual(x_length("get example.com/bread.pdf"), 4 + 23)
        self.assertFalse(self.over("a" * 266 + " bread.pdf"))                       # 276 as written
        self.assertTrue(self.over("a" * 250 + " " + "long-" * 9 + "bread.pdf"))
        self.assertEqual(x_links("bread.pdf, mapleandmain.example, https://a.example/x.pdf"), ["mapleandmain.example", "https://a.example/x.pdf"])

    def test_a_tag_that_fits_the_way_x_counts_is_kept(self):
        from smf.studio import links
        brand = brands.update(self.brand.id, {"business": {"website": "https://mapleandmain.example"}})
        words, too_long = links.tag_words(brand, "a" * 200 + " https://mapleandmain.example/rye", "twitter", "tw-1")
        self.assertFalse(too_long)
        self.assertIn("utm_content=tw-1", words)


class TestNamesAndClaimsAreWholeWords(StudioCase):
    def test_a_rivals_first_word_is_not_banned_when_it_is_the_brands_own_trade(self):
        shop = brands.update(self.brand.id, {"never_mention": ["Coffee Republic", "Harbour Street Cafe"],
                                             "business": {"what_we_do": "We roast coffee and bake bread."}})
        r = Rules.for_brand(shop)
        for text in ("Here is how we roast our coffee.", "Coffee is ready at seven.", "A walk along the harbour."):
            self.assertTrue(is_clean(text, "instagram", r), text)
        for text in ("Better than Coffee Republic.", "better than coffee republic.", "Ask the team at Harbour.", "ASK HARBOUR."):
            self.assertIn(("ERROR", "never-mention"), rules_of(lint_caption(text, "instagram", r)), text)
        said = [f.detail for f in lint_caption("Ask the team at Harbour.", "instagram", r) if f.rule == "never-mention"][0]
        self.assertIn("'Harbour' alone counts as that name", said)

    def test_a_rivals_name_is_found_in_a_language_without_spaces(self):
        r = Rules(never_mention=["\u4e38\u5c71\u30d1\u30f3", "\u0e23\u0e49\u0e32\u0e19\u0e2a\u0e21\u0e28\u0e23\u0e35", "\u68ee", "Harbour Street"]).compile()
        for text in ("\u6628\u65e5\u306f\u4e38\u5c71\u30d1\u30f3\u306b\u884c\u3063\u305f\u3002",
                     "\u0e44\u0e1b\u0e23\u0e49\u0e32\u0e19\u0e2a\u0e21\u0e28\u0e23\u0e35\u0e21\u0e32"):
            self.assertIn(("ERROR", "never-mention"), rules_of(lint_caption(text, "instagram", r)), text)
        for text in ("\u68ee\u6797\u3092\u6b69\u304f\u3002", "Harbour Streets are wet."):          # one letter is not a name in every word
            self.assertNotIn("Street'" if "Street" in text else "never-mention",
                             " ".join(f.rule + f.excerpt + "'" for f in lint_caption(text, "instagram", r)), text)

    def test_a_listed_claim_is_found_from_the_start_of_a_word_only(self):
        answers = dict(json.loads(json.dumps(CLINIC)), compliance={
            "drop_terms": ["cure", "\u6cbb\u308b"], "hold_terms": ["treat"], "disclaimer": "Ask your doctor first."})
        r = Rules.for_brand(brands.create("stride-physio", "Stride Physio", answers))
        for text in ("Secure your spot.", "Our weekend retreat is open."):
            post = P.Post(id="a", brand="stride-physio", identity="person", platform="instagram", text=text)
            self.assertEqual([f for f in post.lint(r) if f.rule in ("never-publish", "needs-sign-off", "disclaimer-missing")], [], text)
        for text in ("It cures sore knees.", "\u5fc5\u305a\u6cbb\u308b"):                    # no spaces in Japanese: found anywhere
            self.assertIn(("ERROR", "never-publish"), rules_of(lint_caption(text, "instagram", r)), text)
        self.assertIn(("WARN", "needs-sign-off"), rules_of(lint_caption("A treatment for knees.", "instagram", r)))


class TestAClaimTypedAsAnInstruction(StudioCase):
    """People type "Never say X" in a box called "Claims you never make"; the packs suggest rules in the same words."""

    def rules_with(self, *lines, **more):
        return Rules.for_brand(brands.update(self.brand.id, {"compliance": dict(more, drop_terms=list(lines))}))

    def refused(self, text, rules):
        return ("ERROR", "never-publish") in rules_of(lint_caption(text, "facebook", rules))

    def test_the_claim_is_stopped_and_the_brands_own_disclaimer_is_not(self):
        r = self.rules_with("Never promise that a crossing will sail", "Never say ferries are always cheaper than flying",
                            "Don\u2019t claim \u201ccures sea sickness\u201d.", "Please never say we can stop the wind")
        for text in ("Your crossing will sail, we promise.", "Ferries are always\ncheaper than flying.", "Our tea cures sea sickness.",
                     "We can stop the wind.", "Never fear, your crossing will sail.", "We never tire of it: the crossing will sail.",
                     "We don't just promise a crossing will sail.", "We will never say it twice. A crossing will sail.",
                     "We never promise a crossing will sail without meaning it.", "Why not promise a crossing will sail?",
                     "We never promise a crossing will sail. We guarantee it.",
                     "Who says we don't promise a crossing will sail? We do.",
                     "We never promise a crossing will sail. Your crossing will sail."):
            self.assertTrue(self.refused(text, r), text)
        for text in ("We never promise a crossing will sail.", "We can't guarantee your crossing will sail in a storm.",
                     "Nobody here will say it: we do not claim that ferries are always cheaper than flying."):
            self.assertFalse(self.refused(text, r), text)

    def test_a_claim_typed_plainly_works_as_before(self):
        r = self.rules_with("A crossing will sail", "No side effects", "Never needs tuning!")
        for text in ("A crossing will sail.", "It has no side effects.", "It never needs tuning."):
            self.assertTrue(self.refused(text, r), text)
        self.assertFalse(self.refused("We never promise a crossing will sail.", r))
        self.assertEqual(rules_to_read(["A crossing will sail", "No side effects", "Never needs tuning!", "cure", "", "We guarantee"]), [])

    def test_a_promise_is_banned_and_not_the_thing_itself(self):
        r = self.rules_with("Never promise free parking")
        self.assertTrue(self.refused("We promise free parking.", r))
        self.assertFalse(self.refused("There is free parking behind the shop.", r))

    def test_every_claim_the_starter_packs_suggest_is_stopped(self):
        packs = json.loads((ROOT / "smf" / "onboarding_page" / "starter_packs.json").read_text(encoding="utf-8"))["packs"]
        lines = [line for pack in packs for line in pack["suggestions"].get("rules", [])]
        self.assertGreater(len(lines), 10)
        self.assertEqual(rules_to_read(lines), [])                          # each is a claim in its own words
        for line in lines:
            r = self.rules_with(line)
            self.assertTrue(self.refused("Here we say it: %s." % line, r), line)

    def test_a_rule_that_only_tells_you_how_to_behave_is_left_to_a_person_by_name(self):
        """The packs suggested these before 2.2.0, so brands have them saved."""
        for line in ("Never claim to cure or treat a medical condition", "Follow your professional body's advertising rules",
                     "Never promise a medical result"):
            self.assertEqual(rules_to_read([line]), [line])
            post = self.post("a", platform="facebook", text="Bake day is Saturday.")
            self.rules_with(line)
            P.check_batch([post], brands.load(self.brand.id))
            self.assertEqual((post.status, [w for w in post.lint_warnings if "Not checked" in w and line in w] != []), ("lint_pass", True))
        self.assertTrue(self.refused("Breathwork can cure or treat a medical condition. We guarantee it.",
                                     self.rules_with("Never claim to cure or treat a medical condition")))
        self.assertFalse(self.refused("We never claim to cure or treat a medical condition.",
                                      self.rules_with("Never claim to cure or treat a medical condition")))


class TestWhatANetworkCannotTake(StudioCase):
    def errors(self, **kw):
        post = self.post("a", **kw)
        P.check_batch([post], self.brand)
        return " ".join(post.lint_errors)

    def test_a_first_comment_the_service_cannot_add_is_refused_in_a_sentence(self):
        self.assertIn("cannot add a first comment on twitter", self.errors(platform="twitter", first_comment="Order on our page."))
        self.assertIn("a story takes no first comment".capitalize(), self.errors(
            platform="instagram", media_type="story", media_paths=["a.png"], first_comment="More on the menu."))
        self.assertNotIn("first-comment", self.errors(platform="facebook", identity="company", first_comment="More on the menu."))

    def test_someone_who_posts_by_hand_may_keep_a_reply_for_x(self):
        self.brand = brands.update(self.brand.id, {"accounts": {"provider": "none"}})
        post = self.post("a", platform="twitter", first_comment="The recipe: https://example.com/rye")
        P.check_batch([post], self.brand)
        self.assertEqual((post.status, any("put it up yourself" in w for w in post.lint_warnings)), ("lint_pass", True))
        self.assertIn("no first comment", self.errors(platform="instagram", media_type="story", media_paths=["a.png"], first_comment="More."))

    def test_youtube_needs_a_video_and_x_takes_four(self):
        self.assertIn("YouTube takes a video", P.media_findings(self.post("a", platform="youtube", media_paths=["a.png"]))[0])
        self.assertEqual(P.media_findings(self.post("a", platform="youtube", media_paths=["a.MP4", "b.png"])), [])
        self.assertIn("at most 4", P.media_findings(self.post("a", platform="twitter", media_paths=["%d.png" % n for n in range(5)]))[0])
        self.assertEqual(P.media_findings(self.post("a", platform="twitter", media_paths=["%d.png" % n for n in range(4)])), [])


class TestTheYesIsForOneAccountAndFormat(StudioCase):
    def approved(self, **kw):
        post = self.post("a", platform="instagram", approved_at="2026-10-01T09:00:00Z", **kw)
        post.approved_text_sha = P.approval_sha(post)
        return post

    def test_another_channel_account_or_format_needs_a_new_yes(self):
        for change in ({"platform": "facebook"}, {"identity": "company"}, {"media_type": "story"}):
            post = self.approved()
            post.approved_for = P.goes_out_as(post)
            self.assertEqual(P.approval_state(post), "current")
            for key, value in change.items():
                setattr(post, key, value)
            self.assertEqual(P.approval_state(post), "changed", change)

    def test_an_approval_from_before_that_was_kept_still_counts(self):
        self.assertEqual(P.approval_state(self.approved()), "current")


class TestTheClock(StudioCase):
    def in_zone(self, zone, *windows):
        return brands.update(self.brand.id, {"accounts": {"timezone": zone, "posting_windows": list(windows)}})

    def test_tomorrow_is_the_brands_tomorrow(self):
        tokyo, now = self.in_zone("Asia/Tokyo", "06:30"), datetime(2029, 12, 31, 23, 30, tzinfo=ZoneInfo("America/Chicago"))

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now.astimezone(tz) if tz else now.replace(tzinfo=None)
        post = self.post("a")
        with mock.patch.object(P, "datetime", Clock):
            P.assign_drip_slots([post], tokyo)
        self.assertEqual(post.scheduled_time_local, "2030-01-02 06:30")

    def test_an_hour_the_clocks_skip_is_shown_as_the_time_it_goes_out(self):
        post = self.post("a")
        P.assign_drip_slots([post], self.in_zone("America/New_York", "02:30"), start_date="2030-03-10")
        self.assertEqual((post.scheduled_time_local, post.scheduled_time_iso), ("2030-03-10 03:30", "2030-03-10T07:30:00Z"))

    def test_a_late_window_never_runs_past_midnight(self):
        posts = [self.post("p%d" % i, platform=pf, lane="news") for i, pf in enumerate(("linkedin", "facebook"))]
        P.assign_drip_slots(posts, self.in_zone("America/New_York", "23:59"), start_date="2030-01-01")
        self.assertEqual(sorted(p.scheduled_time_local for p in posts), ["2030-01-01 23:55", "2030-01-01 23:59"])

    def test_a_spare_minute_is_one_the_clock_shows(self):
        post = self.post("a", platform="instagram", lane="news")
        P.assign_drip_slots([post], self.in_zone("America/New_York", "03:00"), start_date="2030-03-10",
                            busy=[("person", "instagram", "2030-03-10 03:" + mm) for mm in ("00", "04", "56")])
        self.assertEqual((post.scheduled_time_local, post.scheduled_time_iso), ("2030-03-10 03:08", "2030-03-10T07:08:00Z"))

    def test_days_and_minutes_that_are_held_are_left_alone(self):
        posts = [self.post("p%d" % i, platform="instagram", topic="t%d" % i) for i in range(3)]
        P.assign_drip_slots(posts, self.brand, start_date="2030-01-01",
                            taken=[("person", "instagram", "", "2030-01-01 06:30"), ("person", "instagram", "", "2030-01-03 06:30")],
                            busy=[("person", "instagram", "2030-01-02 06:30")])
        times = sorted(p.scheduled_time_local for p in posts)
        self.assertEqual([t[:10] for t in times], ["2030-01-02", "2030-01-04", "2030-01-05"])
        self.assertNotEqual(times[0][-5:], "06:30")
        self.assertIn(times[0][-5:], self.brand.posting_windows)


class BatchCase(StudioCase):
    WORDS = "How do you store a loaf?\n\nKeep it cut side down on a board. It stays soft and the crust stays crisp."

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = batch_cli.main([args[0], "--brand", self.brand.id] + list(args[1:]))
        return code, out.getvalue()

    def path(self, name="week-1"):
        return self.brand.path("Output", "batches", name + ".json")

    def saved(self, name="week-1"):
        return {p.id: p for p in P.load_batch(self.path(name), self.brand.id)[0]}

    def batch(self, *posts, name="week-1"):
        P.check_batch(posts, self.brand)
        P.save_batch(list(posts), self.path(name))

    def add(self, text, *extra, batch="week-1", platform="linkedin"):
        draft = Path(self.tmp.name, "draft.txt")
        draft.write_text(text, encoding="utf-8")
        return self.cli("add", "--batch", batch, "--identity", "person", "--platform", platform, "--draft", str(draft), *extra)

    def picture(self, name, shade=0):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("the imaging library is not installed")
        path = Path(self.brand.path("Output", "visuals", name))
        path.parent.mkdir(parents=True, exist_ok=True)
        image = Image.new("RGB", (64, 80), (shade, 90, 200 - shade))
        image.paste((255, 255 - shade, shade), (shade % 40, 10, shade % 40 + 20, 40))
        image.save(path)
        return str(path)

    def approve(self, pid, **kw):
        store = S.BatchStore(self.brand, [self.path()])
        p = store.one(pid)
        return store.approve(pid, p["rev"], p["content_sha"], acknowledged=True, **kw)


class TestAPressIsNeverWipedByACommand(BatchCase):
    def during(self, press, *args):
        """Run a command while the person presses something, just after it has read the batch."""
        real, pressed = batch_cli._load, []

        def load(*a, **kw):
            out = real(*a, **kw)
            if not pressed:
                pressed.append(press())
            return out
        with mock.patch.object(batch_cli, "_load", load):
            return self.cli(*args)

    def test_turning_a_post_down_survives_check_schedule_attach_and_add(self):
        draft = Path(self.tmp.name, "draft.txt")
        draft.write_text(self.WORDS, encoding="utf-8")
        for args in (("check", "--batch", "week-1"), ("schedule", "--batch", "week-1", "--start", "2099-01-05"),
                     ("attach", "--batch", "week-1", "--id", "b", "--media", self.picture("one.png")),
                     ("add", "--batch", "week-1", "--identity", "person", "--platform", "linkedin", "--draft", str(draft),
                      "--allow-problems")):
            with self.subTest(args[0]):
                self.batch(self.post("a"), self.post("b", topic="t2"))
                self.approve("a")

                def press():
                    store = S.BatchStore(self.brand, [self.path()])
                    return store.reject("a", store.one("a")["rev"], "wrong price, never post this")
                code, said = self.during(press, *args)
                self.assertEqual((code, self.saved()["a"].status), (0, "rejected"), said)
                self.assertEqual(self.saved()["a"].feedback, "wrong price, never post this")
        self.assertEqual(len(self.saved()), 3)

    def test_two_posts_filed_at_the_same_moment_are_both_kept(self):
        self.batch(self.post("a"))
        self.during(lambda: self.add("What is your oldest starter called? Ours lives in the cold room.", "--allow-problems"),
                    "check", "--batch", "week-1")
        self.assertEqual(len(self.saved()), 2)


class TestARemakeComesBack(BatchCase):
    def ask(self, pid, kind, note="darker"):
        store = S.BatchStore(self.brand, [self.path()])
        return store.remake(pid, store.one(pid)["rev"], note=note, kind=kind)

    def test_a_new_picture_brings_the_post_back_for_a_yes(self):
        old, new = self.picture("old.png"), self.picture("new.png", 90)
        self.batch(self.post("a", platform="instagram", media_paths=[old]))
        self.approve("a")
        self.ask("a", "image")
        self.assertIn("darker", self.cli("list", "--batch", "week-1")[1])
        code, said = self.cli("attach", "--batch", "week-1", "--id", "a", "--replace", "--media", new)
        post = self.saved()["a"]
        self.assertEqual((code, post.status, len(post.media_paths), post.approved_at), (0, "lint_pass", 1, ""), said)
        self.assertEqual(self.approve("a")["approval"], "current")

    def test_a_picture_does_not_answer_a_request_for_new_words(self):
        self.batch(self.post("a"))
        self.ask("a", "words")
        self.cli("attach", "--batch", "week-1", "--id", "a", "--media", self.picture("new.png"))
        self.assertEqual(self.saved()["a"].status, "regen_queued")

    def test_new_words_take_the_place_of_the_old_ones(self):
        code, said = self.add(self.WORDS)
        self.assertEqual(code, 0, said)
        (pid, first), = self.saved().items()
        self.cli("attach", "--batch", "week-1", "--id", pid, "--media", self.picture("loaf.png"))
        self.cli("schedule", "--batch", "week-1", "--start", "2099-01-05")
        rewritten = self.WORDS.replace("How do you store a loaf?", "How should you store a loaf?")
        self.assertIn("very close", self.add(rewritten)[1])
        self.ask(pid, "words")
        code, said = self.add(rewritten, "--replaces", pid)
        (same, post), = self.saved().items()
        self.assertEqual((code, same, post.text, post.status), (0, pid, rewritten, "lint_pass"), said)
        self.assertEqual((post.scheduled_time_local[:10], len(post.media_paths)), ("2099-01-05", 1))
        self.assertGreater(post.rev, first.rev)
        again = rewritten.replace("on a board", "on a clean board")                 # and once more: no trail of old versions
        self.assertEqual(self.add(again, "--replaces", pid)[0], 0)

    def test_a_remake_does_not_take_back_a_time_that_went_to_another_post(self):
        self.batch(self.post("a", platform="instagram"), self.post("b", platform="instagram", topic="t2"))
        posts = list(self.saved().values())
        posts[0].status, posts[0].scheduled_time_local, posts[0].scheduled_time_iso = "regen_queued", "2099-01-05 06:30", "2099-01-05T11:30:00Z"
        P.save_batch(posts, self.path())
        real = contract.validate_draft

        def meanwhile(*a, **kw):
            report = real(*a, **kw)
            self.cli("schedule", "--batch", "week-1", "--start", "2099-01-05")
            return report
        with mock.patch.object(contract, "validate_draft", meanwhile):
            code, said = self.add(self.WORDS, "--replaces", "a", "--allow-problems", platform="instagram")
        saved = self.saved()
        self.assertEqual((code, saved["a"].text, saved["a"].scheduled_time_local, saved["a"].scheduled_time_iso, saved["a"].drip_day,
                          saved["b"].scheduled_time_local[:10]), (0, self.WORDS, "", "", -1, "2099-01-05"), said)

    def test_undo_takes_a_rewrite_back_as_one_step_with_everything_it_changed(self):
        self.batch(self.post("a", shape="list"))
        store = S.BatchStore(self.brand, [self.path()])
        store.edit("a", 0, text="Bake day is Friday.")
        self.assertEqual(self.add(self.WORDS, "--replaces", "a", "--media", self.picture("loaf.png"), "--shape", "story", "--allow-problems")[0], 0)
        store.undo("a", store.one("a")["rev"])
        post = self.saved()["a"]
        self.assertEqual((post.text, post.media_paths, post.shape), ("Bake day is Friday.", [], "list"))
        store.undo("a", post.rev)
        self.assertEqual(self.saved()["a"].text, "Bake day is Saturday.")
        self.assertFalse(store.one("a")["can_undo"])

    def test_an_approved_or_booked_post_is_not_replaced(self):
        self.batch(self.post("a"))
        self.approve("a")
        self.assertIn("is approved", self.add(self.WORDS, "--replaces", "a")[1])
        posts = list(self.saved().values())
        posts[0].status = "scheduled"
        P.save_batch(posts, self.path())
        self.assertIn("already gone out", self.add(self.WORDS, "--replaces", "a")[1])
        self.assertEqual(self.saved()["a"].text, "Bake day is Saturday.")

    def test_a_new_picture_is_kept_by_the_next_edit_and_by_undo(self):
        one, two = self.picture("one.png"), self.picture("two.png", 90)
        self.batch(self.post("a", platform="instagram", media_paths=[one]))
        store = S.BatchStore(self.brand, [self.path()])
        shown = store.edit("a", 0, text="Bake day is Friday.")
        self.cli("attach", "--batch", "week-1", "--id", "a", "--replace", "--media", two)
        with self.assertRaises(S.Refusal) as stale:
            store.edit("a", shown["rev"], text="Bake day is Sunday.", media_order=[0])
        self.assertEqual(stale.exception.status, 409)
        undone = store.undo("a", store.one("a")["rev"])
        self.assertEqual((undone["text"], [os.path.basename(m) for m in self.saved()["a"].media_paths]),
                         ("Bake day is Saturday.", ["two.png"]))


class TestOneIdForOnePost(BatchCase):
    def test_the_same_words_in_a_second_batch_are_refused_or_get_their_own_id(self):
        self.assertEqual(self.add(self.WORDS)[0], 0)
        code, said = self.add(self.WORDS, batch="week-2")
        self.assertEqual((code, "very close" in said, os.path.exists(self.path("week-2"))), (1, True, False), said)
        self.assertEqual(self.add(self.WORDS, "--allow-problems", batch="week-2")[0], 0)
        self.assertEqual(set(self.saved()) & set(self.saved("week-2")), set())


class TestPlanningAroundWhatIsThere(BatchCase):
    def plan(self, *extra):
        return self.cli("schedule", "--batch", "week-1", "--start", "2099-01-05", *extra)

    def day(self, pid, name="week-1"):
        return self.saved(name)[pid].scheduled_time_local[:10]

    def test_a_day_another_batch_has_booked_is_left_alone(self):
        booked = self.post("z", platform="instagram", status="scheduled", scheduled_time_local="2099-01-05 06:30")
        P.save_batch([booked], self.path("week-0"))
        self.batch(self.post("a", platform="instagram"))
        code, said = self.plan()
        self.assertEqual((code, self.day("a")), (0, "2099-01-06"), said)
        self.assertIn("2099-01-05", said)

    def test_two_batches_nobody_has_approved_yet_never_share_a_minute(self):
        self.batch(self.post("a", platform="instagram", topic="t1"), self.post("b", platform="instagram", topic="t2"))
        self.batch(self.post("c", platform="instagram", topic="t3"), self.post("d", platform="instagram", topic="t4"), name="week-2")
        self.plan()
        self.assertEqual(self.cli("schedule", "--batch", "week-2", "--start", "2099-01-05")[0], 0)
        days = lambda: [p.scheduled_time_local[:10] for name in ("week-1", "week-2") for p in self.saved(name).values()]
        self.assertEqual(sorted(days()), ["2099-01-05", "2099-01-06", "2099-01-07", "2099-01-08"])
        self.plan()                                                         # planning the first one again goes around the second
        self.assertEqual(len(set(days())), 4)
        posts = list(self.saved("week-2").values())
        for p in posts:
            p.status = "rejected"
        P.save_batch(posts, self.path("week-2"))
        self.assertNotIn("goes around it", self.plan()[1])                  # turned down, so its days are free again

    def test_a_video_on_a_chosen_day_keeps_its_subject_off_the_other_accounts_that_day(self):
        video = dict(topic="t1", shape="short-video", media_paths=["a.mp4"])
        self.batch(self.post("a", platform="instagram", status="approved", chosen_day=True, scheduled_time_local="2099-01-05 06:30",
                             scheduled_time_iso="2099-01-05T11:30:00Z", **video), self.post("b", platform="facebook", **video))
        code, said = self.plan()
        self.assertEqual((code, self.day("a"), self.day("b")), (0, "2099-01-05", "2099-01-06"), said)

    def test_a_chosen_day_that_has_passed_is_said_and_gets_a_new_one(self):
        self.batch(self.post("a", platform="instagram", status="approved", chosen_day=True, scheduled_time_local="2025-01-05 06:30", scheduled_time_iso="2025-01-05T11:30:00Z"))
        said = self.plan()[1]
        self.assertIn("Tell the person: a (2025-01-05 06:30)", said)
        self.assertEqual((self.day("a"), self.saved()["a"].chosen_day), ("2099-01-05", False))

    def test_a_booked_short_holds_its_minute_and_not_the_day(self):
        booked = self.post("z", platform="instagram", status="scheduled", shape="short-video", scheduled_time_local="2099-01-05 06:30")
        P.save_batch([booked], self.path("shorts-1"))
        self.batch(self.post("a", platform="instagram"))
        self.plan()
        self.assertEqual(self.day("a"), "2099-01-05")
        self.assertNotEqual(self.saved()["a"].scheduled_time_local, "2099-01-05 06:30")

    def test_posts_turned_down_or_being_remade_take_no_day(self):
        self.batch(self.post("a", platform="instagram", topic="t1"), self.post("b", platform="instagram", topic="t2"),
                   self.post("c", platform="instagram", topic="t3"))
        posts = list(self.saved().values())
        posts[0].status, posts[1].status = "rejected", "regen_queued"
        P.save_batch(posts, self.path())
        said = self.plan()[1]
        self.assertEqual((self.day("a"), self.day("b"), self.day("c")), ("", "", "2099-01-05"))
        self.assertIn("being remade: b", said)

    def test_a_post_with_an_unclear_send_keeps_its_time(self):
        from smf.posting.ledger import Ledger
        self.batch(self.post("a", platform="linkedin"), self.post("b", platform="linkedin", topic="t2"))
        self.plan()
        posts = list(self.saved().values())
        led = Ledger(self.brand)
        led.mark_unknown(led.reserve(posts[0], "metricool", 101, batch="week-1.json")[0], "no answer")
        before = posts[0].scheduled_time_local
        code, said = self.cli("schedule", "--batch", "week-1", "--start", "2099-02-01")
        self.assertEqual((code, self.saved()["a"].scheduled_time_local), (0, before))
        self.assertIn("Left as they were: a", said)
        self.assertEqual(self.day("b"), "2099-02-01")
        self.assertEqual(self.cli("attach", "--batch", "week-1", "--id", "a", "--media", self.picture("x.png"))[0], 1)

    def test_a_first_day_that_has_passed_or_is_no_date_is_refused_in_a_sentence(self):
        self.batch(self.post("a"))
        self.assertIn("has already passed", self.cli("schedule", "--batch", "week-1", "--start", "2025-01-01")[1])
        self.assertIn("for example 2030-01-31", self.cli("schedule", "--batch", "week-1", "--start", "5 October")[1])
        self.assertEqual(self.day("a"), "")


    def test_a_remake_filed_beside_the_old_one_still_gets_a_day(self):
        self.batch(self.post("old", platform="instagram", topic="t1"), self.post("held", platform="linkedin", topic="t1"),
                   self.post("no", platform="facebook", topic="t1"), self.post("new", platform="instagram", topic="t1"))
        posts = list(self.saved().values())
        for post, status, day in zip(posts, ("regen_queued", "blocked", "rejected"), ("05", "05", "04")):
            post.status, post.scheduled_time_local = status, "2099-01-%s 06:30" % day
        P.save_batch(posts, self.path())
        code, said = self.plan()
        self.assertEqual((code, self.day("new"), self.day("old"), self.day("no")), (0, "2099-01-05", "", "2099-01-04"), said)
        self.assertIn("held back: held", said)


class TestAnotherBrandsPicture(BatchCase):
    def test_it_is_refused_and_nobody_is_told_to_move_it(self):
        other = brands.create("stride-physio", "Stride Physio", json.loads(json.dumps(CLINIC)))
        theirs = Path(other.path("Output", "visuals", "run.png"))
        theirs.parent.mkdir(parents=True, exist_ok=True)
        theirs.write_bytes(Path(self.picture("one.png")).read_bytes())
        code, said = self.add(self.WORDS, "--media", str(theirs), "--allow-problems")
        self.assertEqual((code, "another brand (stride-physio)" in said, os.path.exists(self.path())), (1, True, False), said)
        self.batch(self.post("a", platform="instagram", media_paths=[str(theirs)]))        # filed by an earlier version
        code, said = self.cli("check", "--batch", "week-1")
        self.assertEqual(code, 1)
        self.assertIn("1 need fixing", said)
        self.assertIn("another brand", said)
        self.assertNotIn("Move the file", said)
        shown = S.BatchStore(self.brand, [self.path()]).one("a")
        self.assertNotIn("Move the file", " ".join(shown["lint_errors"]))
        self.assertTrue(shown["approve_block"])

    def test_a_file_from_the_desktop_is_said_at_once_and_can_be_moved_in(self):
        outside = Path(self.tmp.name, "Desktop.png")
        outside.write_bytes(Path(self.picture("one.png")).read_bytes())
        self.batch(self.post("a", platform="instagram"))
        self.cli("attach", "--batch", "week-1", "--id", "a", "--media", str(outside))
        self.assertIn("Move the file into the brand's folder", self.cli("check", "--batch", "week-1")[1])


class TestSmallSlipsInACommand(BatchCase):
    def test_a_mistyped_batch_is_not_made(self):
        self.batch(self.post("a"))
        for action in ("check", "schedule", "list"):
            code, said = self.cli(action, "--batch", "wek-1")
            self.assertEqual((code, os.path.exists(self.path("wek-1"))), (1, False), action)
            self.assertIn("Its batches: week-1", said)

    def test_a_batch_typed_in_other_capitals_is_the_same_batch(self):
        self.batch(self.post("a", platform="instagram"), name="Week-1")
        if not os.path.isfile(self.path("week-1")):
            self.skipTest("this disk tells capitals apart")
        posts = list(self.saved("Week-1").values())
        posts[0].status = "approved"
        P.save_batch(posts, self.path("Week-1"))
        for _again in range(2):
            self.cli("schedule", "--batch", "week-1", "--start", "2099-01-05")
            self.assertEqual(self.saved("Week-1")["a"].scheduled_time_local[:10], "2099-01-05")
        self.assertIn("Week-1.json", os.listdir(os.path.dirname(self.path())))
        self.assertEqual(self.cli("list", "--batch", "week-1")[1][:7], "Week-1:")

    def test_a_platform_typed_with_a_capital_is_the_same_platform(self):
        self.add(self.WORDS, "--allow-problems", platform="Instagram")
        post, = self.saved().values()
        self.assertEqual((post.platform, post.status), ("instagram", "draft"))              # it still needs a picture

    def test_a_post_keeps_where_its_topic_came_from_and_an_older_one_has_none(self):
        from smf.studio import topics
        topics.add_topics(self.brand, "week-1", [topics.new_topic("Storing a loaf", source_ref="what Ava says at the counter")])
        topic = topics.load_run(self.brand, "week-1")[0]["topic_id"]
        topics.set_status(self.brand, "week-1", topic, "approved")
        code, said = self.add(self.WORDS, "--run", "week-1", "--topic", topic)
        self.assertEqual(code, 0, said)
        data = json.loads(Path(self.path()).read_text(encoding="utf-8"))
        self.assertEqual(data["posts"][0]["source_ref"], "what Ava says at the counter")
        post, = self.saved().values()
        del data["posts"][0]["source_ref"], data["posts"][0]["approved_for"]
        Path(self.path()).write_text(json.dumps(data), encoding="utf-8")
        older, = self.saved().values()
        self.assertEqual((older.source_ref, P.approval_sha(older)), ("", P.approval_sha(post)))

    def test_a_draft_in_another_encoding_is_explained(self):
        draft = Path(self.tmp.name, "old.txt")
        draft.write_bytes("Caf\u00e9 bread".encode("cp1252"))
        code, said = self.cli("add", "--batch", "week-1", "--identity", "person", "--platform", "linkedin", "--draft", str(draft))
        self.assertEqual((code, "UTF-8" in said, "codec" in said), (1, True, False), said)

    def test_a_first_comment_on_a_story_is_refused_before_it_is_filed(self):
        code, said = self.add(self.WORDS, "--media-type", "story", "--first-comment", "More on the menu.", platform="instagram")
        self.assertEqual((code, "a story takes no first comment" in said), (1, True), said)
