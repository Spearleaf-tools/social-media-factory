"""After onboarding (spec rev 12 N7, rev 13 M7): "What's next" on the brand summary, and the menu of everything
the Social Media Factory can make, from the Full Content Reference."""
import html
import json
import os
import re
import tempfile
import unittest
from unittest import mock

from smf import brands, status
from smf.onboarding_page import summary, whats_next
from tests.test_brands import BAKERY

READY = {f["id"]: ("ready", "") for f in status.load_features()["features"]}


class TestTheCatalogue(unittest.TestCase):
    def setUp(self):
        self.cat = whats_next.catalogue()
        self.features = {f["id"] for f in status.load_features()["features"]}

    def test_all_54_options_in_their_stages(self):
        self.assertEqual(len(self.cat["items"]), 54)
        ids = [i["id"] for i in self.cat["items"]]
        staged = [i for s in self.cat["stages"] for i in s[1]]
        self.assertEqual(sorted(ids), sorted(staged))

    def test_every_option_is_in_exactly_one_kind(self):
        kinds = [i for k in self.cat["kinds"] for i in k[1]]
        self.assertEqual(sorted(kinds), sorted(i["id"] for i in self.cat["items"]))
        self.assertEqual(len(kinds), len(set(kinds)))
        self.assertEqual([k[0] for k in self.cat["kinds"]][:6], ["Just words", "A post with an image", "A carousel",
                                                                "A short video", "A long video", "A film or ad"])

    def test_platform_tags_are_known_and_cover_the_brand_choices(self):
        known = {p for p, _ in self.cat["platforms"]}
        for it in self.cat["items"]:
            self.assertLessEqual(set(it["platforms"]), known, it["id"])
        self.assertLessEqual({whats_next.BRAND_PLATFORM.get(p, p) for p in brands.PLATFORMS}, known)

    def test_every_option_is_backed_or_says_its_limit(self):
        for it in self.cat["items"]:
            for f in it["implements"] + it.get("also", []) + it.get("or", []):
                self.assertIn(f, self.features, it["id"])
            if not it["implements"]:
                self.assertTrue(it.get("limit"), it["id"])

    def test_every_user_facing_feature_is_covered_or_internal(self):
        used = {f for it in self.cat["items"] for f in it["implements"] + it.get("also", []) + it.get("or", [])} | set(self.cat["internal"])
        self.assertEqual(self.features - used, set())

    def test_it_says_social_media_factory_never_bare_factory(self):
        text = json.dumps(self.cat, ensure_ascii=False)
        self.assertEqual(re.findall(r"(?<!Media )\bFactory\b", text), [])

    def test_the_guide_keys_are_kept(self):
        for it in self.cat["items"]:
            for k in ("id", "group", "name", "when", "needs", "gives", "kind", "route", "note", "prompt", "label",
                      "input", "work", "format", "output", "implements"):
                self.assertIn(k, it, it["id"])


class TestThePages(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="next ' é ")
        self.patches = [mock.patch.object(brands, "CLIENT_DIR", os.path.join(self.tmp.name, "Client")),
                        mock.patch.object(brands, "ROOT", self.tmp.name)]
        for p in self.patches:
            p.start()
        self.brand = brands.create("maple-and-main", "Maple & Main Bakery", json.loads(json.dumps(BAKERY)))

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_the_summary_has_whats_next_and_add_more(self):
        page = open(summary.build(self.brand, ready=READY), encoding="utf-8").read()
        self.assertIn("What's next", page)
        self.assertIn("<h3>Write my first post</h3>", page)
        for title, _, _ in whats_next.STARTS:
            self.assertIn(title, page)
        self.assertIn("Help me get started with Maple &amp; Main Bakery by making my first social post.", page)
        self.assertIn("Start with whatever you have, and add more whenever you like", page)
        self.assertIn('href="what-can-i-create.html"', page)
        self.assertIn("as checked at", page)
        self.assertNotIn("http", re.sub(r'content="[^"]*"', "", page.split("<main>")[1]))   # loads nothing

    def save_posts(self, *statuses):
        from smf.studio import posts as P
        P.save_batch([P.Post(id="p%d" % n, brand=self.brand.id, identity="person", platform="instagram", text="Rye at seven.",
                             status=s) for n, s in enumerate(statuses)], self.brand.path("Output", "batches", "week-1.json"))

    def test_a_long_request_shows_its_opening_and_keeps_every_word_to_copy(self):
        opening = "For Dr. Lee Dental, plan my next 30 days of content, one week at a time."      # the full stop in the name ends nothing
        long = opening + " Then ask me what is coming up & show me a table." * 6
        box = whats_next._copy(long)
        self.assertTrue(box.startswith('<div class="ask long"><p class="line">' + opening), box[:120])
        self.assertEqual(html.unescape(re.search(r'<p class="line">([^<]*)</p>', box)[1]), long)   # one plain piece of text: the button copies all of it
        self.assertIn('<button type="button" class="all" aria-expanded="false">Show all of it</button>', box)
        self.assertIn(".ask.long:not(.open) .line{", whats_next.CARD_STYLE)                # drawn two lines high until it is opened
        self.assertIn(".ask.long .line{display:block!important}", whats_next.CARD_STYLE)     # and printed in full
        short = whats_next._copy(long[:whats_next.LONG])
        self.assertTrue(short.startswith('<div class="ask"><p class="line">'), short[:60])
        self.assertNotIn('class="all"', short)

    def test_one_finished_thing_comes_first_and_planning_second(self):
        def tops():
            return [(k, h, html.unescape(line)) for k, h, line in
                    re.findall(r'<div class="card (first|second)"><h3>([^<]+)</h3><div class="ask[^"]*"><p class="line">([^<]+)</p>',
                               whats_next.cards_html(self.brand, READY))]
        month = ("second", "Plan my next 30 days", whats_next.MONTH_REQUEST.format(brand="Maple & Main Bakery"))
        self.assertEqual(tops(), [("first", "Write my first post", whats_next.FIRST_REQUEST.format(brand="Maple & Main Bakery")), month])
        self.save_posts("lint_pass")
        review = whats_next.REVIEW_REQUEST.format(brand="Maple & Main Bakery")
        self.assertTrue(review.startswith("For Maple & Main Bakery, let me review my posts. "))
        self.assertEqual(tops(), [("first", "Look over your first post", review), month])

    def test_the_next_steps_box_says_the_same_as_the_card(self):
        def box():
            return re.search(r"<h2>Next steps</h2><ul><li>Say in the chat: <b>\u201c([^\u201d]+)", summary.page(self.brand, ready=READY))[1]
        self.assertEqual(box(), "Write my first post.")
        self.save_posts("lint_pass", "lint_pass")
        self.assertEqual(box(), "Let me review my posts.")

    def test_only_a_post_that_really_waits_is_offered(self):
        demo = self.brand.path("Output", "visuals", "demo", "card.png")         # what set-up's own demo leaves behind
        os.makedirs(os.path.dirname(demo))
        open(demo, "wb").close()
        self.assertEqual(whats_next.to_look_over(self.brand), "")
        for statuses, words in ((["approved", "posted"], ""), (["draft"], "Look over your first post"),
                                (["posted", "lint_pass"], "Look over your posts")):
            self.save_posts(*statuses)
            self.assertEqual(whats_next.to_look_over(self.brand), words, statuses)
        with open(self.brand.path("Output", "batches", "week-1.json"), "w", encoding="utf-8") as f:
            f.write("not a batch")
        self.assertEqual(whats_next.to_look_over(self.brand), "")

    def test_the_menu_is_written_beside_it_with_the_brand_filled_in(self):
        summary.build(self.brand, ready=READY)
        menu = open(self.brand.path(whats_next.MENU_NAME), encoding="utf-8").read()
        self.assertEqual(menu.count('<article class="card"'), 54)
        self.assertIn("For Maple &amp; Main Bakery,", menu)
        self.assertNotIn("[brand]", menu)
        self.assertIn("How it works", menu)
        self.assertIn("It needs an outside paid tool, GoHighLevel or ManyChat: you build and switch on", menu)   # the DM flow says its limit
        self.assertIn('font-family:"Instrument Sans";src:url(data:font/woff2;base64,', menu)   # Mission Control's font, embedded
        self.assertNotIn("url(instrument", menu)
        self.assertIn("font-src data:", menu)
        self.assertIn("Pick a platform, or pick a kind of post.", menu)
        self.assertIn("For Maple &amp; Main Bakery, plan my next 30 days of content across my platforms.", menu)

    def test_the_brands_own_platforms_come_first(self):
        self.brand.data["intended_platforms"] = {"by_speaker": {"owner": ["tiktok", "linkedin"]}}
        menu = whats_next.menu_html(self.brand, READY)
        chips = re.findall(r'data-plat="([^"]+)"[^>]*>([^<]+)<', menu)
        self.assertEqual([p for p, _ in chips][:2], ["shorts", "linkedin"])
        self.assertEqual(chips[0][1], "TikTok and YouTube Shorts · yours")
        self.assertNotIn("yours", chips[2][1])
        self.assertEqual(len(chips), 6)

    def test_readiness_names_the_least_ready_feature(self):
        ready = dict(READY, **{"make-clips": ("needs setup", "")})
        self.assertEqual(whats_next.worst(["make-clips", "write-posts"], ready), "needs setup")
        self.assertEqual(whats_next.worst([], ready), "not built yet")

    def test_results_by_hand_make_check_results_ready_without_a_scheduling_service(self):
        # No Metricool key: posts put up by hand still make "Check results & improve" usable, and free.
        items = {i["id"]: i for i in whats_next.catalogue()["items"]}
        no_key = dict(READY, **{"check-results": ("needs input", "")})
        self.assertEqual(whats_next.option_state(items["O06"], no_key), "ready")
        costs = whats_next._costs(items["O06"]["implements"], items["O06"].get("or"))
        self.assertIn("Uses Metricool:", costs)
        self.assertIn("Or, with no paid service:</b> results for posts you put up by hand.", costs)
        self.assertIn("put up by hand", items["O06"]["input"])
        both_missing = dict(no_key, **{"results-by-hand": ("needs setup", "")})
        self.assertEqual(whats_next.option_state(items["O06"], both_missing), "needs input")

    def test_optional_extras_never_change_readiness(self):
        items = {i["id"]: i for i in whats_next.catalogue()["items"]}
        film_not_set_up = dict(READY, **{"narrated-film": ("needs setup", "")})
        self.assertEqual(whats_next.option_state(items["V06"], film_not_set_up), "needs setup")
        no_titles = dict(READY, **{"motion-titles": ("needs setup", "")})
        self.assertEqual(whats_next.option_state(items["V06"], no_titles), "ready")

    def test_pack_ideas_are_possible_topics(self):
        self.brand.data.setdefault("business", {})["starter_pack"] = {"id": "auto-repair", "version": 1}
        html = whats_next.cards_html(self.brand, READY)
        self.assertIn("help me turn a possible topic into a short video:", html)
        self.assertIn("It is an idea, not a fact.", html)
        self.assertIn("Add more to my brand Maple &amp; Main Bakery:", html)
        for page in (html, whats_next.menu_html(self.brand, READY)):            # every sentence, not only the first
            self.assertNotRegex(page, r"(For|with|brand) maple-and-main")
        self.assertIn("Possible topics, not facts", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
