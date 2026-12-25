"""The message funnel add-on: what it refuses, that a yes belongs to exact words, and that nothing is live by itself.

    python -m unittest tests.test_addon_funnel -v
"""
from __future__ import annotations

import csv
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from smf import brands
from smf.addons import dm_funnel as F
from smf.addons import dm_funnel_sheets as sheets
from smf.studio import cta
from smf.studio.files import StudioError

ROOT = Path(__file__).resolve().parents[1]
CLINIC = {
    "business": {"what_we_do": "A physiotherapy clinic that treats running injuries for amateur athletes.", "industry": "health",
                 "regulated": "health"},
    "audience": {"who": "Runners over thirty who keep getting the same injury and want to understand why."},
    "identities": [{"id": "company", "kind": "company", "display_name": "Stride Physio", "handle": "@stride.example"}],
    "voice": {"register": "Calm, exact and encouraging. Explains the why before the what."},
    "visual": {"colors": {"ground": "#FFFFFF", "ink": "#10222E", "accent": "#0E7C86"}, "wordmark": "Stride Physio"},
    "offers": [{"id": "warm-up-sheet", "name": "Warm-up sheet", "what": "A one-page warm-up.", "rung": "free",
                "link": "https://stride.example.org/warm-up", "keyword": "WARMUP"},
               {"id": "first-visit", "name": "First visit", "what": "A first visit at the clinic.", "rung": "main",
                "link": "https://stride.example.org/visit"}],
    "compliance": {"pack": "health", "drop_terms": [], "hold_terms": [], "disclaimer": "General education.", "sign_off_by": "Tomas Okafor"},
    "accounts": {"provider": "none", "targets": [{"identity": "company", "platform": "instagram", "connected": False}]},
}


class FunnelCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="funnel ' é ")
        self.addCleanup(self.tmp.cleanup)
        for name, value in (("CLIENT_DIR", os.path.join(self.tmp.name, "Client")), ("ROOT", self.tmp.name)):
            patch = mock.patch.object(brands, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        master = json.loads((ROOT / "Client" / "maple-and-main" / "brand-master.json").read_text(encoding="utf-8"))
        self.bakery = brands.create("maple-and-main", master["name"], {k: v for k, v in master.items() if k not in ("id", "name", "schema_version")})

    def filled(self, brand=None, tool="gohighlevel"):
        """A plan with every blank answered, the way a person would."""
        brand = brand or self.bakery
        plan = F.new(brand, tool)
        plan["account"] = "@mapleandmain.example" if brand is self.bakery else "@stride.example"
        plan["replies"] = {"person": "Ava", "backup": "", "within": "within one working day"}
        plan["messages"]["email_ask"]["reason"] = "We'll email you a copy, so you can find it again."
        plan["messages"]["email_ask"]["consent"] = "%s will also email you news now and then. Unsubscribe any time." % brand.name
        for c in plan["choices"]:
            c["label"] = c["label"] or c["offer"].replace("-", " ").capitalize()[:20]
        F._save(brand, plan)
        return F.load(brand)

    def clinic(self):
        return brands.create("stride-physio", "Stride Physio", json.loads(json.dumps(CLINIC)))

    def approved(self, brand=None, by="Ava Lindqvist", **kw):
        brand = brand or self.bakery
        plan = self.filled(brand, **kw)
        F.approve(brand, plan, F.page_code(brand, plan), by)
        return plan

    def passed_tests(self, plan=None):
        plan = plan or self.approved()
        F.build(self.bakery, plan)
        self.mark(plan, "pass")
        return plan

    def mark(self, plan, result, only=None):
        p = F.results_path(self.bakery, plan)
        with open(p, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        for r in rows[1:]:
            if only is None or r[0] == only:
                r[5] = result
        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows(rows)

    def problems(self, plan, brand=None):
        return "\n".join(F.check(brand or self.bakery, plan)["problems"])

    def run_cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = F.cli_funnel(list(args))
        return code, out.getvalue()


class TestAFirstPlan(FunnelCase):
    def test_it_comes_from_the_brands_own_offers_and_leaves_the_rest_blank(self):
        plan = F.new(self.bakery)
        self.assertEqual([(g["name"], g["link"]) for g in plan["giveaways"]], [("Starter feeding card", "https://example.com/feeding-card")])
        self.assertEqual([c["offer"] for c in plan["choices"]], ["bread-subscription", "weekend-class", "private-bake-day"])
        self.assertEqual([(k["word"], k["state"]) for k in plan["keywords"]], [("STARTER", "planned")])
        self.assertEqual(plan["choices"][1]["label"], "", "'Book a Saturday class' is too long, and is never cut short")
        said = self.problems(plan)
        for missing in ("Nobody is named", "why you ask", "no consent line", "which Instagram account"):
            self.assertIn(missing, said)

    def test_a_refused_build_never_says_it_wrote_anything(self):
        F.new(self.bakery)
        code, said = self.run_cli("build", "--brand", self.bakery.id)
        self.assertEqual(code, 1)
        self.assertNotIn("Written", said)

    def test_starting_a_plan_says_it_will_cost_and_quotes_no_price_nobody_checked(self):
        code, said = self.run_cli("new", "--brand", self.bakery.id)
        self.assertEqual(code, 0)
        for words in ("Planning costs nothing", "ManyChat or GoHighLevel", "both paid", "professional Instagram account",
                      "second account to test from", "own pricing page"):
            self.assertIn(words, said)
        self.assertNotRegex(said, r"\$\d|free plan")
        self.assertIn("No tool is chosen yet", said)

    def test_a_filled_plan_passes_for_both_brands_and_both_tools(self):
        self.assertEqual(self.problems(self.filled()), "")
        clinic = self.clinic()
        self.assertEqual(self.problems(self.filled(clinic, tool="manychat"), clinic), "")

    def test_a_brand_with_no_offers_gets_a_plan_that_says_what_is_missing(self):
        bare = brands.create("bare-brand", "Bare Brand", {k: v for k, v in CLINIC.items() if k not in ("offers", "compliance")}
                             | {"business": dict(CLINIC["business"], regulated="none")})
        self.assertIn("There is no giveaway yet", self.problems(F.new(bare), bare))

    def test_a_second_new_changes_nothing_and_another_brands_plan_is_refused(self):
        self.filled()
        with self.assertRaisesRegex(StudioError, "already has"):
            F.new(self.bakery)
        clinic = self.clinic()
        os.makedirs(F.path(clinic))
        Path(F.path(clinic, "plan.json")).write_bytes(Path(F.path(self.bakery, "plan.json")).read_bytes())
        with self.assertRaisesRegex(StudioError, "belongs to 'maple-and-main'"):
            F.load(clinic)


class TestWhatItRefuses(FunnelCase):
    def refuse(self, change, words, brand=None):
        brand = brand or self.bakery
        plan = F.load(brand) if os.path.exists(F.path(brand, "plan.json")) else self.filled(brand)
        change(plan)
        self.assertRegex(self.problems(plan, brand), words)

    def test_lengths_and_buttons(self):
        self.refuse(lambda p: p["messages"]["opener"].update(buttons=["Send me the feeding card"]), "24 characters; the most is 20")
        self.refuse(lambda p: p["messages"]["opener"].update(buttons=["Send it 📩", "No thanks"]), "exactly one button")
        self.refuse(lambda p: p["choices"][0].update(label="Reserve a weekly loaf now"), "25 characters")
        self.refuse(lambda p: p["choices"][0].update(label="abcdefghijklmnopqrs🍞"), "21 characters")       # an emoji is two
        self.refuse(lambda p: p["choices"].append(dict(p["choices"][0])), "the most is 3")
        self.refuse(lambda p: p["messages"]["next_step"].update(text="word " * 200), "too long")

    def test_no_link_in_the_first_message_or_in_public(self):
        for text in ("Here: https://example.com/card", "Go to mapleandmain.com", "www.maple"):
            self.refuse(lambda p, t=text: p["messages"]["opener"].update(text=t), "First message has a link")
        self.refuse(lambda p: p["public_replies"].append("See example.com/card"), "version 4 has a link")

    def test_no_message_without_a_tap(self):
        plan = self.filled()
        for change, words in ((lambda p: p["messages"].update(reminder={"text": "Still want it?"}), "no such step"),
                              (lambda p: p["messages"]["email_ask"].update(send_after="1 hour"), "no place for"),
                              (lambda p: p["messages"]["opener"].update(text=5), "wrong kind")):
            broken = json.loads(json.dumps(plan))
            change(broken)
            F._save(self.bakery, broken)
            with self.assertRaisesRegex(StudioError, words):
                F.load(self.bakery)

    def test_claims_and_promises(self):
        for text, words in (("This cures a bad back.", "cure claim"), ("Make $5,000 a month from home.", "promises money"),
                            ("Double your sales with this.", "promises money"), ("It is guaranteed to work.", "guarantee"),
                            ("Loved by 4,812 bakers.", "nowhere in the brand's own files"), ("It is gluten-free.", "gluten-free"),
                            ("Hi [first name]!", "blank to fill in")):
            self.refuse(lambda p, t=text: p["giveaways"][0].update(text=t), words)
        self.assertEqual(self.problems(self.with_text("Our loaf is $9 a week, and it helps fix a dense crumb.")), "")

    def test_a_listed_line_with_a_lead_in_stops_the_claim_in_a_message(self):
        self.bakery = brands.update(self.bakery.id, {"compliance": {"drop_terms": ["That every loaf can be saved."]}})
        self.refuse(lambda p: p["giveaways"][0].update(text="Every loaf can be saved, and here is how."), "never-publish list")
        self.refuse(lambda p: p["giveaways"][0].update(text="Here is your card."), "^$")

    def with_text(self, text):
        plan = F.load(self.bakery)
        plan["choices"][0]["text"] = text
        return plan

    def test_a_follow_is_never_the_price(self):
        for text in ("This is only for my followers.", "Follow us to get the card.", "You need to follow us first.", "Once you follow, tap below."):
            self.refuse(lambda p, t=text: p["messages"]["opener"].update(text=t), "makes following a condition")

    def test_a_regulated_brand_has_more_to_keep_to(self):
        clinic = self.clinic()
        self.refuse(lambda p: p["messages"]["opener"].update(automated=""), "does not say it is automatic", clinic)
        self.refuse(lambda p: p["messages"]["next_step"].update(text="Do you have knee pain?"), "something private", clinic)
        self.refuse(lambda p: p["messages"]["person"].update(text="Hi, I'm Dr Okafor."), "licensed professional", clinic)
        self.refuse(lambda p: p["giveaways"][0].update(text="It heals sore knees."), "makes a claim", clinic)
        plan = self.filled()                                     # the bakery is told, not stopped
        plan["messages"]["opener"]["automated"] = ""
        found = F.check(self.bakery, plan)
        self.assertEqual(found["problems"], [])
        self.assertIn("does not say it is automatic", "\n".join(found["notes"]))

    def test_a_regulated_brand_with_no_rules_cannot_be_called_checked(self):
        money = brands.create("ledger-lane", "Ledger Lane", dict(json.loads(json.dumps(CLINIC)), compliance={"sign_off_by": "Mo Reyes"},
                              business=dict(CLINIC["business"], regulated="finance")))
        with self.assertRaisesRegex(StudioError, "could not be checked"):
            F.check(money, F.new(money))

    def test_a_person_a_tag_and_a_stop(self):
        self.refuse(lambda p: p["replies"].update(person=""), "Nobody is named")
        for tag in ("diabetes-lead", "kw-cancer", "knee pain", "gw01-injured"):
            self.refuse(lambda p, t=tag: p["tags"].append(t), "could say something about a person")
        self.refuse(lambda p: p["words"].update(stop=["HALT"]), "STOP must always")
        self.refuse(lambda p: p["messages"]["email_ask"].update(skip="It is required."), "without an email")
        self.refuse(lambda p: p["messages"]["email_ask"].update(consent="We will email you."), "does not name the brand(.|\n)*unsubscribe")

    def test_words_and_giveaways(self):
        row = {"word": "STARTER", "giveaway": "gw01", "state": "planned", "retired_on": "", "posts": []}
        self.refuse(lambda p: p["keywords"].append(dict(row)), "in use twice")
        self.refuse(lambda p: p["keywords"].append(dict(row, word="YES")), "people type anyway")
        self.refuse(lambda p: p["keywords"].append(dict(row, word="STOP")), "people type anyway")
        self.refuse(lambda p: p["keywords"].append(dict(row, word="two words")), "will not work")
        self.refuse(lambda p: p["keywords"].append(dict(row, word="CRUST", giveaway="gw09")), "not on the shelf")
        self.refuse(lambda p: p["keywords"][0].update(state="live"), "no post is recorded")
        plan = F.load(self.bakery)
        plan["keywords"].append(dict(row, state="retired"))
        self.assertEqual(self.problems(plan), "", "a retired row may hold a word that is in use again")
        plan["keywords"].append(dict(row, word="ADVENT", giveaway="gw07", state="retired"))
        self.assertEqual(self.problems(plan), "", "and its giveaway may be gone from the shelf")
        self.refuse(lambda p: p["giveaways"][0].update(link=""), "nothing to send")
        self.refuse(lambda p: p["giveaways"][0].update(link="http://example.com/x"), "https://")
        self.refuse(lambda p: p["giveaways"][0].update(link="", file="Inputs/card.pdf"), "not there, or is empty")
        self.refuse(lambda p: p["giveaways"][0].update(link="", file="../../secret.pdf"), "not there, or is empty")
        self.refuse(lambda p: p["choices"][0].update(offer="made-up"), "not in the brand's settings")


class TestTheYes(FunnelCase):
    def test_a_yes_is_for_those_words_only(self):
        plan = self.approved()
        self.assertEqual(F.waiting(self.bakery, plan), [])
        plan["messages"]["stop"]["text"] = "All done. Nothing more from us."
        self.assertEqual([(p["key"], why) for p, why in F.waiting(self.bakery, plan)], [("stop", "changed")])
        with self.assertRaisesRegex(StudioError, "Stop \\(changed\\)"):
            F.build(self.bakery, plan)

    def test_a_changed_link_or_file_needs_a_new_yes(self):
        plan = self.filled()
        card = Path(self.bakery.path("Inputs", "card.pdf"))
        card.write_bytes(b"version one")
        plan["giveaways"][0].update(link="", file="Inputs/card.pdf")
        F.approve(self.bakery, plan, F.page_code(self.bakery, plan), "Ava Lindqvist")
        card.write_bytes(b"version two, longer")
        self.assertEqual([p["key"] for p, _ in F.waiting(self.bakery, plan)], ["giveaway-gw01"])
        self.bakery.data["offers"][1]["link"] = "https://example.com/elsewhere"
        self.assertIn("choice-bread-subscription", [p["key"] for p, _ in F.waiting(self.bakery, plan)])

    def test_the_consent_words_someone_saw_can_still_be_found_after_an_edit(self):
        plan = self.approved()
        code, seen = F.consent_code(self.bakery, plan), F.approvals(self.bakery)["email-ask"]["words"]
        self.assertIn(code, Path(F.build(self.bakery, plan)[0]).read_text(encoding="utf-8"))
        plan["messages"]["email_ask"]["consent"] = "Maple & Main will email you once a month. Unsubscribe any time."
        F.approve(self.bakery, plan, F.page_code(self.bakery, plan), "Ava")
        kept = F.approvals(self.bakery)["email-ask"]
        self.assertNotEqual(kept["words"], seen)
        self.assertEqual([(e["sha"][:8], e["words"]) for e in kept["earlier"]], [(code, seen)])

    def test_an_old_page_code_a_broken_plan_and_no_name_approve_nothing(self):
        plan = self.filled()
        code = F.page_code(self.bakery, plan)
        plan["messages"]["stop"]["text"] = "Done, nothing more."
        with self.assertRaisesRegex(StudioError, "changed after that page"):
            F.approve(self.bakery, plan, code, "Ava")
        with self.assertRaisesRegex(StudioError, "who approved"):
            F.approve(self.bakery, plan, F.page_code(self.bakery, plan), "  ")
        plan["replies"]["person"] = ""
        with self.assertRaisesRegex(StudioError, "First fix"):
            F.approve(self.bakery, plan, F.page_code(self.bakery, plan), "Ava")
        self.assertEqual(F.approvals(self.bakery), {})

    def test_only_the_named_person_approves_for_a_regulated_brand(self):
        clinic = self.clinic()
        plan = self.filled(clinic)
        with self.assertRaisesRegex(StudioError, "only Tomas Okafor"):
            F.approve(clinic, plan, F.page_code(clinic, plan), "Ava")
        F.approve(clinic, plan, F.page_code(clinic, plan), "tomas okafor")
        self.assertEqual(F.waiting(clinic, plan), [])

    def test_the_page_shows_every_word_and_the_silent_branches(self):
        plan = self.filled()
        page = F.review(self.bakery, plan)
        for p in F.pieces(self.bakery, plan):
            self.assertIn(p["text"], page)
        for title, _why in F.SILENT_RULES:
            self.assertIn(title, page)
        self.assertIn(F.page_code(self.bakery, plan), page)

    def test_the_answer_time_reads_well_however_it_was_typed(self):
        filled = self.filled()
        for within in ("one working day", "within one working day"):
            plan = dict(filled, replies={"person": "Ava", "backup": "", "within": within})
            self.assertIn("Replies are read by Ava. Time to answer: %s." % within, F.review(self.bakery, plan))


class TestTheSheets(FunnelCase):
    def test_every_approved_word_is_in_the_build_sheet_and_every_live_change_asks(self):
        for tool in F.TOOLS:
            with self.subTest(tool):
                if os.path.exists(F.path(self.bakery, "plan.json")):
                    os.remove(F.path(self.bakery, "plan.json"))
                plan = self.approved(tool=tool)
                sheet = Path(F.build(self.bakery, plan)[0]).read_text(encoding="utf-8")
                for p in F.pieces(self.bakery, plan):
                    self.assertIn(p["text"], sheet, p["key"])
                    for label in p["buttons"] + p["quick"]:
                        self.assertIn(label, sheet)
                self.assertGreaterEqual(sheet.count("Stop and ask first"), 4)
                self.assertEqual(sheet.count("Stop and ask first"), sheet.count("Yes given by"))
                self.assertLess(sheet.index("Stop and ask first"), sheet.lower().index("run the test script"))
                self.assertIn("Never ask for a password", sheet)
                self.assertNotIn("None", sheet)

    def test_nothing_is_built_before_the_yes_or_the_choice_of_tool(self):
        with self.assertRaisesRegex(StudioError, "still need a yes"):
            F.build(self.bakery, self.filled())
        plan = self.approved_without_tool()
        with self.assertRaisesRegex(StudioError, "Choose the tool"):
            F.build(self.bakery, plan)

    def approved_without_tool(self):
        plan = F.load(self.bakery)
        plan["tool"] = ""
        F.approve(self.bakery, plan, F.page_code(self.bakery, plan), "Ava")
        return plan

    def test_the_test_script_covers_every_branch(self):
        plan = self.approved()
        script = sheets.test_script(self.bakery, plan, "x")
        for branch in ("no-tap", "tap", "good-email", "wrong-email", "skip", "already-subscriber", "open-gw01", "choice-weekend-class",
                       "person", "question", "stop-early", "stop-late", "after-24-hours", "gate-yes"):
            self.assertIn(branch, script)

    def test_building_again_keeps_the_results(self):
        plan = self.passed_tests()
        F.build(self.bakery, plan)
        self.assertEqual(F.ready(self.bakery, plan), [])


class TestGoingLive(FunnelCase):
    URL = "https://www.instagram.com/reel/ABC123/?igsh=xyz"

    def at(self, hours):
        return (F._now(self.bakery) - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M")

    def test_an_empty_or_failed_test_is_not_a_pass(self):
        plan = self.approved()
        self.assertIn("no test results", F.ready(self.bakery, plan)[0])
        F.build(self.bakery, plan)
        self.assertGreater(len(F.ready(self.bakery, plan)), 10)
        self.mark(plan, "pass")
        self.assertEqual(F.ready(self.bakery, plan), [])
        self.mark(plan, "fail", only="stop-early")
        self.assertRegex(F.ready(self.bakery, plan)[0], "^stop-early failed")
        with self.assertRaisesRegex(StudioError, "Nobody should be told to comment"):
            F.add_post(self.bakery, plan, "STARTER", self.URL, self.at(1), confirm=True)

    def test_a_change_after_the_tests_means_testing_again(self):
        plan = self.passed_tests()
        plan["messages"]["stop"]["text"] = "Done. Nothing more from us."
        F.approve(self.bakery, plan, F.page_code(self.bakery, plan), "Ava")
        self.assertIn("no test results for the flow as it is now", F.ready(self.bakery, plan)[0])

    def test_a_post_goes_live_only_once_it_is_watched_and_the_gap_is_named(self):
        self.passed_tests()
        base = ("post", "--brand", "maple-and-main", "--word", "starter", "--post", self.URL, "--published", self.at(3))
        code, said = self.run_cli(*base)
        self.assertEqual((code, "Nothing was saved" in said), (0, True))
        self.assertEqual(F.load(self.bakery)["keywords"][0]["posts"], [])
        self.run_cli(*base, "--confirm")
        self.assertEqual(F.load(self.bakery)["keywords"][0]["state"], "planned")
        _code, said = self.run_cli(*base, "--watching-from", self.at(2), "--confirm")
        self.assertIn("got nothing", said)
        row = F.load(self.bakery)["keywords"][0]
        self.assertEqual((row["state"], len(row["posts"]), row["posts"][0]["url"]), ("live", 1, "https://www.instagram.com/reel/ABC123"))
        self.assertIn("have not been answered by hand", "\n".join(F.check(self.bakery, F.load(self.bakery))["notes"]))
        self.run_cli(*base, "--caught-up", "--confirm")
        self.assertTrue(F.load(self.bakery)["keywords"][0]["posts"][0]["caught_up"])
        self.assertEqual(F.ready(self.bakery, F.load(self.bakery)), [], "a new post changes no message, so the tests still count")
        self.run_cli("retire", "--brand", "maple-and-main", "--word", "STARTER", "--confirm")
        self.assertEqual(F.load(self.bakery)["keywords"][0]["state"], "retired")

    def test_posts_may_ask_for_the_word_only_after_the_gates_and_never_after_it_is_retired(self):
        def usable():
            library = cta.load_library(brands.load("maple-and-main"))
            return [c["keyword"] for c in cta.eligible_for_lead_gen(library, "instagram") if c["kind"] == "keyword"]

        ask = ("ready", "--brand", "maple-and-main", "--word", "STARTER")
        plan = self.approved()
        self.assertEqual(self.run_cli(*ask, "--confirm")[0], 1)
        self.assertEqual(usable(), [])
        F.build(self.bakery, plan)
        self.mark(plan, "pass")
        self.assertIn("Nothing was saved", self.run_cli(*ask)[1])
        self.assertEqual(usable(), [])
        self.assertEqual(self.run_cli(*ask, "--confirm")[0], 0)
        self.assertEqual(usable(), ["STARTER"])
        self.assertGreater(len(cta.load_library(self.bakery)["ctas"]), 1, "the offers are still in the library")
        self.assertIs(brands.load("maple-and-main").data["offers"][0]["keyword_ready"], True)
        self.run_cli("retire", "--brand", "maple-and-main", "--word", "STARTER", "--confirm")
        self.assertEqual(usable(), [])
        self.assertIs(brands.load("maple-and-main").data["offers"][0]["keyword_ready"], False)

    def words(self):
        """{word: (what the library says it delivers, the sentence)} for each word posts may ask for now."""
        library = cta.load_library(brands.load("maple-and-main"))
        return {c["keyword"]: (c["delivers"], c["text"]) for c in cta.eligible_for_lead_gen(library, "instagram")
                if c["kind"] == "keyword"}

    def in_the_library(self, edit):
        place = Path(cta.library_path(self.bakery))
        library = json.loads(place.read_text(encoding="utf-8"))
        edit(library["ctas"])
        place.write_text(json.dumps(library), encoding="utf-8")

    def switched_on(self):
        plan = self.passed_tests()
        self.assertEqual(self.run_cli("ready", "--brand", "maple-and-main", "--word", "STARTER", "--confirm")[0], 0)
        return plan

    def test_a_word_used_again_promises_the_new_giveaway(self):
        self.switched_on()
        self.assertIn("Starter feeding card", self.words()["STARTER"][1])
        self.run_cli("retire", "--brand", "maple-and-main", "--word", "STARTER", "--confirm")
        plan = F.load(self.bakery)
        plan["giveaways"].append(dict(plan["giveaways"][0], code="gw02", name="Weekend baking checklist", offer=""))
        plan["keywords"].append({"word": "STARTER", "giveaway": "gw02", "state": "planned", "retired_on": "", "posts": []})
        F._save(self.bakery, plan)
        F.approve(self.bakery, plan, F.page_code(self.bakery, plan), "Ava")
        self.passed_tests(plan)
        self.assertEqual(self.run_cli("ready", "--brand", "maple-and-main", "--word", "STARTER", "--confirm")[0], 0)
        self.assertEqual(self.words(), {"STARTER": ("Weekend baking checklist",
                                                    "Comment STARTER and we'll send you this: Weekend baking checklist.")})

    def test_a_sentence_written_by_hand_is_kept_or_asked_about_and_never_replaced(self):
        plan = self.switched_on()

        def write(**changes):
            self.in_the_library(lambda rows: next(c for c in rows if c["id"] == "kw-starter").update(changes))
        mine = "Type STARTER and the feeding card is yours."
        write(text=mine)
        F.let_posts_ask(self.bakery, plan, "STARTER", True)
        self.assertEqual(self.words()["STARTER"][1], mine)
        plan["giveaways"][0]["name"] = "Weekend baking checklist"
        with self.assertRaisesRegex(StudioError, "written by hand"):
            F.let_posts_ask(self.bakery, plan, "STARTER", True)
        write(delivers="Weekend baking checklist", text="Type STARTER for the checklist.")
        F.let_posts_ask(self.bakery, plan, "STARTER", True)
        self.assertEqual(self.words()["STARTER"], ("Weekend baking checklist", "Type STARTER for the checklist."))

    def test_a_word_is_taken_back_from_posts_once_its_messages_or_its_gift_change(self):
        for change in (lambda p: p["messages"]["stop"].update(text="Done. Nothing more from us."),
                       lambda p: p["giveaways"][0].update(name="Weekend baking checklist"),
                       lambda p: p["messages"]["opener"].update(buttons=[]),              # half way through an edit
                       lambda p: p["giveaways"].append(dict(p["giveaways"][0], code="gw02", name="Second card")),
                       lambda p: p["keywords"].clear()):
            for earlier_version in (False, True):
                with self.subTest(earlier_version=earlier_version):
                    for name in os.listdir(F.path(self.bakery)) if os.path.isdir(F.path(self.bakery)) else ():
                        os.remove(F.path(self.bakery, name))
                    if os.path.exists(cta.library_path(self.bakery)):
                        os.remove(cta.library_path(self.bakery))
                    plan = self.switched_on()
                    if earlier_version:
                        self.in_the_library(lambda rows: [c.pop("tested_as", None) for c in rows])
                    self.run_cli("check", "--brand", "maple-and-main")
                    self.assertEqual(list(self.words()), ["STARTER"], "nothing changed, so nothing is taken back")
                    change(plan)
                    F._save(self.bakery, plan)
                    if earlier_version and not plan["keywords"]:
                        continue                                # an earlier version left nothing to know that word by
                    said = json.loads(self.run_cli("check", "--brand", "maple-and-main", "--json")[1])
                    self.assertIn("may no longer say \"comment STARTER\"", said["notes"][0])
                    self.assertEqual(self.words(), {})
                    self.assertIs(brands.load("maple-and-main").data["offers"][0]["keyword_ready"], False)

    def test_an_earlier_versions_word_goes_off_unless_it_can_be_shown_to_match(self):
        def add_row(row):
            with open(F.results_path(self.bakery, F.load(self.bakery)), "a", encoding="utf-8", newline="") as f:
                csv.writer(f).writerow(row)
        rename = lambda p: p["giveaways"][0].update(name="Weekend baking checklist")
        reword = lambda p: p["messages"]["stop"].update(text="Done. Nothing more from us.")
        blank, note = [""] * 7, ["my-own-note", "", "", "", "", "looked nice", ""]
        for row, sentence, change in ((blank, "", rename), (note, "", rename), (blank, "", reword),
                                      (blank, "Type STARTER and the starter feeding card is yours.", rename),
                                      (note, "Type STARTER and the starter feeding card is yours.", reword)):
            with self.subTest(row=row, sentence=sentence):
                for place in [F.path(self.bakery, n) for n in os.listdir(F.path(self.bakery))] \
                        if os.path.isdir(F.path(self.bakery)) else []:
                    os.remove(place)
                if os.path.exists(cta.library_path(self.bakery)):
                    os.remove(cta.library_path(self.bakery))
                plan = self.switched_on()
                add_row(row)
                self.in_the_library(lambda rows: [(c.pop("tested_as", None), c.update(text=sentence or c["text"]))
                                                  for c in rows if c["id"] == "kw-starter"])
                self.run_cli("check", "--brand", "maple-and-main")
                self.assertEqual(list(self.words()), ["STARTER"], "it still matches, so it stays")
                change(plan)
                F._save(self.bakery, plan)
                said = self.run_cli("check", "--brand", "maple-and-main")[1]
                self.assertIn("switched on by an earlier version, and nothing shows", said)
                self.assertEqual(self.words(), {})

    def test_a_word_the_brand_set_up_by_itself_is_left_alone(self):
        self.filled()
        cta.seed_library(self.bakery)
        self.in_the_library(lambda rows: rows.append(
            {"id": "kw-starter", "kind": "keyword", "keyword": "STARTER", "delivers": "our card", "ready": True, "active": True,
             "text": "Comment STARTER for our card.", "platforms": ["instagram"]}))
        self.run_cli("check", "--brand", "maple-and-main")
        self.assertEqual(list(self.words()), ["STARTER"])

    def test_a_wrong_link_or_time_is_refused(self):
        plan = self.passed_tests()
        for url in ("https://example.com/p/1", "https://instagram.com.evil.example/p/1", "http://instagram.com/p/1", "https://instagram.com/"):
            with self.assertRaisesRegex(StudioError, "not a link to an Instagram post"):
                F.add_post(self.bakery, plan, "STARTER", url, self.at(1))
        with self.assertRaisesRegex(StudioError, "has not come yet"):
            F.add_post(self.bakery, plan, "STARTER", self.URL, self.at(-5))
        with self.assertRaisesRegex(StudioError, "before the post was published"):
            F.add_post(self.bakery, plan, "STARTER", self.URL, self.at(1), watching=self.at(2))
        with self.assertRaisesRegex(StudioError, "not in the plan"):
            F.add_post(self.bakery, plan, "CRUST", self.URL, self.at(1))


class TestTheWeeklyNumbers(FunnelCase):
    def setUp(self):
        super().setUp()
        self.plan = self.filled()
        for w in ("CRUST", "CRUMB"):
            self.plan["keywords"].append({"word": w, "giveaway": "gw01", "state": "planned", "retired_on": "", "posts": []})

    def put(self, word, weeks_ago, **given):
        week = (datetime.now() - timedelta(weeks=weeks_ago, days=1)).date().isoformat()
        F.type_in(self.bakery, self.plan, word, week, given, confirm=True)

    def line(self, word):
        return next(x for x in F.report(self.bakery, self.plan) if x.startswith(word))

    def test_too_few_to_say_and_which_to_retire(self):
        self.assertEqual(F.report(self.bakery, self.plan), ["No numbers have been typed in yet."])
        self.put("STARTER", 1, comments=60, taps=40, emails=30)
        self.put("CRUST", 1, comments=40, taps=10, emails=4)
        self.put("CRUMB", 1, comments=6, taps=1, emails=0)
        self.assertIn("Keep it", self.line("STARTER"))
        self.assertIn("Consider retiring it, or a different giveaway", self.line("CRUST"))
        self.assertIn("too few to say", self.line("CRUMB"))

    def test_unknown_is_not_zero_and_a_correction_wins(self):
        self.put("STARTER", 1, comments=50)
        self.assertIn("unknown taps, unknown emails", self.line("STARTER"))
        self.assertIn("too few to say", self.line("STARTER"))
        self.put("STARTER", 1, comments=25, taps=20, emails=10)
        self.assertIn("25 comments, 20 taps, 10 emails, over 1 week", self.line("STARTER"))

    def test_a_number_typed_in_later_leaves_the_others_as_they_were(self):
        self.put("STARTER", 1, comments=40, taps=22)
        self.put("STARTER", 1, emails=15)
        self.assertIn("40 comments, 22 taps, 15 emails, over 1 week", self.line("STARTER"))

    def test_four_quiet_weeks_and_not_three_and_a_blank(self):
        for ago in (1, 2, 3):
            self.put("CRUST", ago, comments=0)
        self.put("CRUST", 4, taps=0)
        self.assertNotIn("Consider", self.line("CRUST"))
        self.put("CRUST", 4, comments=0)
        self.assertIn("no comments in its last 4", self.line("CRUST"))

    def test_what_is_refused_and_a_damaged_file(self):
        for args, words in ((("STARTER", "2026-01-05", {"comments": -1}), "less than zero"), (("STARTER", "2026-01-05", {}), "at least one"),
                            (("STARTER", "last week", {"comments": 1}), "as a date"), (("NOPE", "2026-01-05", {"comments": 1}), "not in the plan"),
                            (("STARTER", "2999-01-05", {"comments": 1}), "not started")):
            with self.assertRaisesRegex(StudioError, words):
                F.type_in(self.bakery, self.plan, *args, confirm=True)
        Path(F.path(self.bakery, "weekly-numbers.jsonl")).write_text("{oops", encoding="utf-8")
        with self.assertRaisesRegex(StudioError, "could not be read"):
            F.report(self.bakery, self.plan)


class TestTheCommand(FunnelCase):
    def test_the_whole_way_from_new_to_the_sheets(self):
        code, said = self.run_cli("new", "--brand", "maple-and-main", "--tool", "manychat")
        self.assertEqual(code, 0)
        self.assertIn("Nobody is named", said)
        self.assertEqual(self.run_cli("check", "--brand", "maple-and-main")[0], 1)
        os.remove(F.path(self.bakery, "plan.json"))
        plan = self.filled(tool="manychat")
        self.assertEqual(self.run_cli("review", "--brand", "maple-and-main")[0], 0)
        page_code = F.page_code(self.bakery, plan)
        code, said = self.run_cli("approve", "--brand", "maple-and-main", "--code", page_code, "--by", "Ava", "--only", "stop,opener")
        self.assertRegex(said, "^2 approved by Ava")
        self.assertEqual(self.run_cli("build", "--brand", "maple-and-main")[0], 1)
        self.run_cli("approve", "--brand", "maple-and-main", "--code", page_code, "--by", "Ava")
        code, said = self.run_cli("build", "--brand", "maple-and-main")
        self.assertEqual((code, "Studio/dm-funnel/build-manychat.md" in said, "Nothing is live" in said), (0, True, True))
        self.assertEqual(self.run_cli("ready", "--brand", "maple-and-main")[0], 1)

    def test_it_never_reaches_for_the_network(self):
        for name in ("dm_funnel.py", "dm_funnel_sheets.py"):
            text = (ROOT / "smf" / "addons" / name).read_text(encoding="utf-8")
            self.assertNotRegex(text, r"(?m)^\s*(?:import|from) (?:requests|urllib\.request|http|socket|webbrowser|subprocess|playwright)\b")


if __name__ == "__main__":
    unittest.main(verbosity=2)
