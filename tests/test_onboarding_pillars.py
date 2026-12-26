"""Step 6 of the setup page: their pillars, worked out by the assistant and saved by the person.

    python -m unittest tests.test_onboarding_pillars -v

Every brand here is invented; no browser opens and nothing is sent.
"""
from __future__ import annotations

import json
import re
import unittest

from smf.board_all import pillars as PI
from smf.onboarding_page import session as S
from tests import test_first_run as first_run
from tests.test_onboarding import FULL, BrandCase, needs_flask

SUGGESTED = {"saved": True, "checked": True, "sample": True, "pillars": True}


@needs_flask
class StepSix(first_run.PageCase):
    reopened, SAY = first_run.TestTheEndingFollows.reopened, first_run.TestTheEndingFollows.SAY

    def open(self, press, **more):
        return self.reopened("steps", [dict({"state": "in_progress", "reopened": True}, **more)], press=press)["seen"][-1]["words"]

    def ending(self, ok=True, saved=False, **result):
        built = dict({"ok": ok, "message": "Your brand is ready.", "brand": "stride-physio", "open": "Stride Physio", "say": self.SAY, "steps": SUGGESTED}, **result)
        return dict({"handoff": "finished", "result": built, "pillars_saved": saved})


class TestOnThePage(StepSix):
    def test_it_is_a_step_everywhere_the_page_counts_them(self):
        start = self.reopened("steps", [{"state": "in_progress", "reopened": True}], press="start")["seen"]
        self.assertIn("Six short steps. Five answers get you started", start[0]["words"])
        self.assertRegex(start[1]["words"], r"(?s)0 of 6 steps done.*5\. How you sound6\. Your pillarsMake it better.*Step 1 of 6 · Your business")
        self.assertRegex(self.open(["start", "open-map"]), r"Step 6: Your pillarsThe subjects you want to be known forAfter you finishOne more thing")
        self.assertIn("Step 6: Your pillars", self.open(["start", "open-menu"]))

    def test_the_card_asks_for_nothing_and_leads_to_finish(self):
        for way in (["[data-pillars]"], ["open-map", "#map [data-pillars]"], ["open-menu", "#sheet [data-pillars]"]):
            page = self.open(["start"] + way)
            self.assertIn("Step 6 of 6 · Your pillarsYour pillarsThe subjects you want to be known for. Your AI works them out from your answers and "
                          "gives you one table to correct. This comes right after you finish.Go to Finish", page, way)
            self.assertNotIn("Confirm", page.split("Step 6 of 6")[1])
        done = self.open(["start", "[data-pillars]", "pillars-finish"])
        self.assertIn("0 of 6 steps done. You can finish now", done)
        self.assertRegex(done, r"Step 5: How you soundNot done yetStep 6: Your pillarsAfter you finishOne more thing")

    def test_it_is_done_only_when_they_are_saved(self):
        page = self.open(["start", "[data-pillars]", "pillars-finish"], pillars_saved=True)
        self.assertIn("1 of 6 steps done. You can finish now", page)
        self.assertIn("Step 6: Your pillars\u2713 Done", page)
        self.assertIn("Yours are saved.", self.open(["start", "[data-pillars]"], pillars_saved=True))

    def test_while_it_is_built_it_says_so(self):
        words = lambda layout, **more: self.reopened(layout, [dict({"handoff": "building"}, **more)])["seen"][0]["words"]
        self.assertIn("Your AI assistant is building your brand from your answers and working out your pillars. This takes a few minutes.", words("steps"))
        self.assertNotIn("working out your pillars", words("steps", pillars_saved=True))                # nothing left to work out
        self.assertNotIn("working out your pillars", words("one-page"))


class TestTheLastScreen(StepSix):
    def closing(self, layout="steps", **how):
        """What the last screen offers for one result."""
        from tests.test_onboarding_plain_ending import run_page
        intake = dict(S.blank_intake(), answers={"name": FULL["name"]})
        return run_page(self, intake, """window.V2.start({ pillars: %s, finished() {}, mount() {
          Object.assign(window.V2.session(), %s); done(window.V2.closingHTML()); } });""" % (json.dumps(layout == "steps"), json.dumps(self.ending(**how))))

    def mains(self, page):
        return re.findall(r'class="main"[^>]*>([^<]+)', page)

    def test_a_suggested_table_leads_to_step_six(self):
        page = self.closing()
        self.assertTrue(page.startswith("<h2>Step 6: your pillars</h2>"), page[:80])
        self.assertIn("Your AI worked these out from your answers. Change anything, then press Save.", page)
        self.assertEqual(self.mains(page), ["Check your pillars"])
        self.assertIn('href="/?client=stride-physio#pillars" target="_blank" rel="noopener">Check your pillars</a>', page)     # its own tab: this screen stays
        self.assertEqual(re.findall(r'id="(close-(?:look|first|plan|done))"', page), ["close-first", "close-plan", "close-done"])
        self.assertEqual(self.mains(self.closing(look_over="Look over your first post")), ["Check your pillars"])

    def test_once_saved_it_is_the_screen_it_always_was(self):
        page = self.closing(saved=True)
        self.assertEqual(self.mains(page), ["Write my first post"])
        self.assertNotIn("pillars", page)

    def test_an_older_result_says_they_are_next_and_changes_nothing_else(self):
        for steps in ({"saved": True, "checked": True, "sample": True}, None):
            page = self.closing(steps=steps)
            self.assertEqual(self.mains(page), ["Write my first post"])
            line = "<p>Step 6, your pillars, is next: your AI works them out with you in the chat.</p>"
            self.assertIn(line, page)
            self.assertEqual(page.replace(line, ""), self.closing(steps=steps, saved=True))

    def test_a_failed_build_and_the_other_layout_show_what_they_did(self):
        self.assertEqual(self.closing(ok=False), '<p class="small">Go back to the chat to sort it out. Your answers are safe.</p>')
        page = self.closing(layout="one-page")
        self.assertNotIn("pillars", page)
        self.assertEqual(self.mains(page), ["Write my first post"])

    def test_the_page_notices_when_they_are_saved(self):
        seen = self.reopened("steps", [self.ending(), self.ending(saved=True)])["seen"]
        self.assertEqual([("Check your pillars" in s["words"], s["asking"]) for s in seen], [(True, True), (False, False)])


@needs_flask
class TestWhatThePageIsTold(BrandCase):
    def test_saved_means_the_brand_has_them_and_a_suggestion_is_not_that(self):
        from smf.onboarding_page import server
        brand, _ = self.build_brand(FULL)
        told = lambda **intake: server.view({"layout": "steps"}, dict(S.blank_intake(), **intake))["pillars_saved"]
        PI.suggest(brand, [{"name": "Knee pain", "topics": ["Stairs"]}])
        self.assertEqual([told(), told(brand=brand.id), told(kept_as=brand.id), told(brand="gone")], [False] * 4)
        PI.save(brand, [{"name": "Knee pain", "topics": ["Stairs"]}])
        self.assertEqual([told(), told(brand=brand.id), told(kept_as=brand.id)], [False, True, True])
        session = {"layout": "steps", "result": {"ok": True, "message": "", "brand": brand.id}}
        self.assertTrue(server.view(session, dict(S.blank_intake(), state="complete"))["pillars_saved"])


if __name__ == "__main__":
    unittest.main()
