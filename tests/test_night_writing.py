"""What a night of bug hunting found in deciding and writing: private words, whose facts they are, numbers, lists,
the plan the writer is told about, research and scripts, in any alphabet. Every brand here is made up.

    python -m unittest tests.test_night_writing -v
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import threading
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from smf import brands
from smf.research import questions as Q
from smf.research import research_cli, store, video_miner, youtube_now
from smf.research import listen as listening
from smf.research.apify import ApifyError
from smf.scripts import audit
from smf.scripts import manifest as M
from smf.scripts import paths as P
from smf.scripts import teleprompter as T
from smf.scripts import validate as V
from smf.studio import claims_check as CC
from smf.studio import contract, cta, grounding, journal, plan, proof, topics, writing_cli
from smf.studio.files import StudioError
from tests import test_scripts as TS
from tests import test_writing as TW

RU = "Я думаю о том, чтобы продать клинику весной, пока никому не говорите."
JA = "春までに医院を売却することを考えていますがまだ誰にも言わないでください。"


def quiet(call, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = call(list(args))
    return code, out.getvalue()


def at_once(calls):
    """Run every call in its own thread, all let go at the same moment."""
    gate, wrong = threading.Barrier(len(calls)), []

    def go(call):
        gate.wait()
        try:
            call()
        except Exception as e:                          # noqa: BLE001 - a thread's error has to reach the test
            wrong.append(e)
    threads = [threading.Thread(target=go, args=(c,)) for c in calls]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return wrong


class NightCase(TW.WritingCase):
    def check(self, text, topic=None, platform="linkedin", **kw):
        return contract.validate_draft(text, self.brand, "person", platform, topic or self.approved(), **kw)

    def material(self):
        """Something real behind every shape."""
        self.brand.data["audience"]["objections"] = [{"id": "o1", "value": "I have no time.", "reply": "You sleep through most of it."},
                                                     {"id": "o2", "value": "A class is dear."}]
        self.brand.data["person"] = {"stories": [{"id": "s%d" % n, "text": "The day the oven died."} for n in range(5)]}


# =============================================================================== private words stay private
class TestPrivateWords(NightCase):
    def test_a_private_entry_is_protected_in_any_alphabet(self):
        for words in (RU, JA, "Σκέφτομαι να πουλήσω την κλινική πριν από το καλοκαίρι."):
            journal.add(self.brand, words, private=True)
            self.assertTrue(journal.private_overlap(self.brand, "Новости! " + words), words)
        self.assertEqual(journal.private_overlap(self.brand, "Хлеб сегодня готов в восемь утра, приходите."), [])
        self.assertEqual(journal.private_overlap(self.brand, "今日はパンが八時に焼き上がります。"), [])

    def test_part_of_a_private_sentence_without_spaces_is_enough(self):
        journal.add(self.brand, JA, private=True)
        self.assertTrue(journal.private_overlap(self.brand, "お知らせ:医院を売却することを考えています"))

    def test_a_paragraph_marked_private_by_hand_under_a_public_entry_stays_out(self):
        entry = journal.add(self.brand, "Crust matters more than crumb.")
        path = Path(journal.journal_path(self.brand))
        path.write_text(path.read_text(encoding="utf-8") + "PRIVATE: I am talking to a buyer about selling the\n"
                        "bakery in March, and nobody knows.\n\nRye is next week.\n", encoding="utf-8")
        page = topics.planning_brief(self.brand)
        self.assertNotIn("buyer", page)
        self.assertNotIn("nobody knows", page)                       # the second line of the same paragraph
        self.assertIn("Rye is next week.", page)
        self.assertEqual(journal.get(self.brand, entry["id"])["text"].split(), "Crust matters more than crumb. Rye is next week.".split())
        self.assertTrue(journal.private_overlap(self.brand, "I am talking to a buyer about selling the shop"))
        self.assertTrue(journal.private_overlap(self.brand, "about selling the bakery in March"))      # across the line break
        self.assertIn("talking to a buyer", quiet(writing_cli.cli_journal, "list", "--brand", "maple-and-main")[1])

    def test_private_on_a_line_of_its_own_covers_the_rest_of_the_entry(self):
        journal.add(self.brand, "Crust matters.\n\nPRIVATE\n\nWe are behind on rent this month again.\n\nAnd on flour.")
        self.assertNotIn("rent", journal.owner_words(self.brand))
        self.assertNotIn("flour", journal.owner_words(self.brand))

    def test_a_short_private_line_does_not_make_an_ordinary_word_a_secret(self):
        journal.add(self.brand, "Crust matters.\n\nPRIVATE: we may close the second shop in May.\nYes.")
        self.assertEqual(journal.private_overlap(self.brand, "Yes. We open at seven."), [])
        journal.add(self.brand, "Rye next.\n\nPRIVATE: selling up")
        self.assertTrue(journal.private_overlap(self.brand, "We are selling up."))

    def test_an_entry_marked_private_all_through_is_a_private_entry(self):
        entry = journal.add(self.brand, "PRIVATE: we may close the second shop.")
        self.assertTrue(entry["private"])
        self.assertEqual(journal.public_entries(self.brand), [])


class TestPrivateProof(NightCase):
    TEXT = "Here is how we answer complaints.\n\nWe settled 47 complaints last year."

    def setUp(self):
        super().setUp()
        self.add_proof(self.brand, "PRF-0001", "We settled 47 complaints.", may_publish="no")

    def test_an_unrelated_public_number_does_not_clear_a_private_one(self):
        topic = self.approved(proof_ids=["PRF-0001"])
        self.assertEqual(self.check(self.TEXT, topic)["sourcing"], "blocked")
        grounding.add_fact(self.brand, "We bake 47 loaves each morning.", "the production sheet")
        report = self.check(self.TEXT, topic)
        self.assertEqual(report["sourcing"], "blocked")
        self.assertIn("not for publishing", " ".join(report["problems"]))

    def test_the_same_claim_in_a_public_fact_may_be_said(self):
        grounding.add_fact(self.brand, "We settled 47 complaints in 2025.", "the yearly report")
        self.assertNotEqual(self.check(self.TEXT, self.approved(proof_ids=["PRF-0001"]))["sourcing"], "blocked")


class TestAPictureMarkedDoNotPublish(NightCase):
    def test_it_is_refused_wherever_it_lives(self):
        for rel in ("Inputs/Photos/private.png", "Output/visuals/private.png", "Brand/brand-kit/private.png"):
            path = self.brand.path(*rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            Path(path).write_bytes(b"picture")
            self.assertIsNone(proof.media_block_reason(self.brand, rel))
            proof.add(self.brand, "photo", "A customer's face", source="Ava", file_path=path, may_publish="no")
            self.assertIn("do not publish", proof.media_block_reason(self.brand, rel))
            self.assertIn("do not publish", proof.media_block_reason(self.brand, path))

    def test_a_cleared_one_still_goes_and_an_unaccounted_one_in_the_proof_folder_still_does_not(self):
        outside = Path(self.tmp.name, "face.png")
        outside.write_bytes(b"picture")
        proof.add(self.brand, "photo", "The counter", source="Ava", file_path=str(outside), may_publish="yes")
        self.assertIsNone(proof.media_block_reason(self.brand, "Inputs/Proof/face.png"))
        Path(self.brand.path("Inputs", "Proof", "other.png")).write_bytes(b"picture")
        self.assertIn("no proof item", proof.media_block_reason(self.brand, "Inputs/Proof/other.png"))


# =============================================================================== the facts file
class TestTheFactsFile(NightCase):
    def write(self, data):
        Path(grounding.facts_path(self.brand)).write_text(json.dumps(data), encoding="utf-8")

    def test_adding_a_fact_keeps_a_bare_list_of_facts(self):
        self.write([{"id": "old", "claim": "We open at seven.", "source": "the door"}])
        grounding.add_fact(self.brand, "We bake 54 cakes.", "the order book")
        self.assertEqual([f["id"] for f in grounding.load_facts(self.brand)[0]], ["old", "fact-2"])

    def test_a_file_in_an_unknown_shape_is_never_written_over(self):
        self.write({"facts": {"old": "We open at seven."}})
        before = Path(grounding.facts_path(self.brand)).read_text(encoding="utf-8")
        with self.assertRaises(StudioError):
            grounding.add_fact(self.brand, "We bake 54 cakes.", "the order book")
        self.assertEqual(Path(grounding.facts_path(self.brand)).read_text(encoding="utf-8"), before)

    def test_another_brands_facts_back_nothing_and_are_not_relabeled(self):
        self.write({"brand": "stride-physio", "facts": [{"id": "f", "claim": "We treat 487 patients every week.",
                                                         "source": "clinic records"}]})
        facts, notes = grounding.load_facts(self.brand)
        self.assertEqual(facts, [])
        self.assertIn("belongs to stride-physio", notes[0])
        self.assertFalse(grounding.ground_draft("We treat 487 patients every week.", self.brand)["ok"])
        with self.assertRaises(StudioError):
            grounding.add_fact(self.brand, "We bake 54 cakes.", "the order book")
        self.assertIn("stride-physio", Path(grounding.facts_path(self.brand)).read_text(encoding="utf-8"))


class TestNothingSavedAtTheSameMomentIsLost(NightCase):
    def test_topics_facts_and_journal(self):
        eight = range(8)
        calls = [lambda n=n: topics.add_topics(self.brand, "w", [topics.new_topic("Topic %d" % n)]) for n in eight]
        calls += [lambda n=n: grounding.add_fact(self.brand, "We bake %d rolls." % (n + 50), "the sheet") for n in eight]
        calls += [lambda n=n: journal.add(self.brand, "Thought number %d." % n) for n in eight]
        self.assertEqual(at_once(calls), [])
        self.assertEqual(len(topics.load_run(self.brand, "w")), 8)
        self.assertEqual(len(grounding.load_facts(self.brand)[0]), 8)
        self.assertEqual(len(journal.load(self.brand)["entries"]), 8)

    def test_a_topic_that_is_not_there_makes_no_folder(self):
        with self.assertRaises(topics.TopicError):
            topics.set_status(self.brand, "typo", "nothing", "approved")
        self.assertFalse(os.path.exists(self.brand.path("Studio", "runs", "typo")))


# =============================================================================== numbers and lists
class TestNumbers(NightCase):
    def values(self, text):
        return [n["value"] for n in grounding.extract_numbers(text) if not n["structural"]]

    def test_the_word_after_a_number_is_part_of_it(self):
        self.assertEqual(self.values("8 million people, $1.2 billion, 3 hundred thousand and 1.2M"), [8e6, 1.2e9, 3e5, 1.2e6])

    def test_eight_million_is_not_eight(self):
        grounding.add_fact(self.brand, "A class takes 8 people.", "the booking page")
        self.assertTrue(grounding.ground_draft("Our class takes 8 people.", self.brand)["ok"])
        for wrong in ("Our class takes 8 million people.", "Our class has taught 8 thousand people."):
            self.assertFalse(grounding.ground_draft(wrong, self.brand)["ok"], wrong)

    def test_one_amount_written_three_ways_is_one_amount_also_from_an_older_file(self):
        Path(grounding.facts_path(self.brand)).write_text(json.dumps({"brand": "maple-and-main", "facts": [
            {"id": "a", "claim": "Our walkers took 1.2 million steps.", "values": ["1.2"], "source": "the counter"}]}), encoding="utf-8")
        for right in ("Walkers took 1.2 million steps.", "Walkers took 1.2M steps.", "Walkers took 1,200,000 steps."):
            self.assertTrue(grounding.ground_draft(right, self.brand)["ok"], right)
        for wrong in ("Walkers took 1.2 billion steps.", "Walkers took 1.2 steps."):
            self.assertFalse(grounding.ground_draft(wrong, self.brand)["ok"], wrong)
        self.assertEqual(V.digits_view("8 million people"), "8 million people")

    def test_every_ordinary_way_to_number_a_list(self):
        for form in ("%d. ", "%d) ", "%d: ", "%d/ ", "(%d) ", "%d - ", "%d\ufe0f\u20e3 "):
            text = "\n".join(form % n + w for n, w in enumerate(("Weigh the flour", "Add the water", "Rest the dough"), 1))
            self.assertEqual(self.values(text), [], text)
        self.assertEqual(self.values("1\ufe0f\u20e30\ufe0f\u20e3 Bake it"), [])
        self.assertEqual(self.values("\n".join("%d. A tip" % n for n in range(1, 26))), [])

    def test_a_claim_is_not_a_list_marker(self):
        self.assertEqual(self.values("40. That is how many years our family has baked."), [40])
        self.assertEqual(self.values("8: that is how many people we take."), [8])
        self.assertEqual(self.values("Here are 10 years of lessons from our bakery."), [10])
        self.assertEqual(self.values("Here are 5 lessons, and 3 quick habits."), [])

    def test_a_price_in_the_settings_may_be_stated(self):
        self.brand.data["offers"][0]["price"] = "$95"
        self.assertTrue(grounding.ground_draft("Our baking class is $95.", self.brand)["ok"])
        self.assertFalse(grounding.ground_draft("Our baking class is $85.", self.brand)["ok"])
        self.assertFalse(grounding.ground_draft("95% of the class comes back.", self.brand)["ok"])
        page = contract.build_contract(self.brand, "person", "linkedin", self.approved(), "three-tips", "lead_gen").markdown
        self.assertIn("Weekend Baking Class: $95", page)

    def test_a_number_in_the_name_of_an_offer_is_not_its_price(self):
        self.brand.data["offers"][0].update(name="Sourdough 101", price="$95")
        self.assertFalse(grounding.ground_draft("Our sourdough class costs $101.", self.brand)["ok"])
        self.assertEqual(grounding.ground_draft("Our sourdough class costs $95.", self.brand)["unconfirmed"], [])
        brief = contract.build_contract(self.brand, "person", "linkedin", self.approved(), "three-tips", "lead_gen")
        self.assertEqual(brief["facts"]["numbers_you_may_state"], [95.0])

    def test_a_true_fact_in_another_alphabet_is_confirmed_and_a_wrong_one_is_not(self):
        grounding.add_fact(self.brand, "Наш класс принимает 8 человек за один раз.", "страница записи")
        self.assertEqual(grounding.ground_draft("Наш класс принимает 8 человек.", self.brand)["unconfirmed"], [])
        self.assertTrue(grounding.ground_draft("Хлеб остывает около 8 часов на полке.", self.brand)["unconfirmed"])
        grounding.add_fact(self.brand, "私たちのパン教室の定員は 14 人です。", "予約ページ")
        self.assertEqual(grounding.ground_draft("パン教室の定員は 14 人です。", self.brand)["unconfirmed"], [])
        self.assertTrue(grounding.ground_draft("朝の配達は 14 台のトラックです。", self.brand)["unconfirmed"])


# =============================================================================== topics from research
class TestATopicFromResearch(NightCase):
    def run_of(self, job, **files):
        folder = store.new_run_dir(self.brand, job, "people-ask", date(2030, 6, 1))
        ref = store.rel(self.brand, folder)
        for name, data in files.items():
            store.write_json(self.brand, os.path.join(folder, name + ".json"),
                             json.loads(json.dumps(data).replace("REF", ref)))
        store.write_text(self.brand, os.path.join(folder, "summary.md"), "# Questions\n\nTen people asked about crumb.")
        store.write_record(self.brand, folder, job, {}, extra={"returned": 1})
        return ref

    def page(self, ref):
        return contract.build_contract(self.brand, "person", "linkedin", self.approved(source_ref=ref), "three-tips", "reach").markdown

    def test_the_brief_shows_the_question_or_the_theme(self):
        ref = self.run_of("questions", topic_candidates=[{"source_ref": "REF#q01", "question": "Why is my crumb tight?"}],
                          questions={"questions": [{"id": "q41", "question": "Can I freeze dough?"}]})
        self.assertIn("Why is my crumb tight?", self.page(ref + "#q01"))
        self.assertIn("Can I freeze dough?", self.page(ref + "#q41"))         # past the forty that are handed on
        self.assertIn("Ten people asked about crumb.", self.page(ref))
        themes = self.run_of("demand-report", topic_candidates=[{"source_ref": "REF#t01", "theme": "dense crumb", "posts": 4,
                                                                 "also_mentions": ["gummy"], "heard_as": "it is like a brick"}])
        self.assertIn("dense crumb", self.page(themes + "#t01"))

    def test_research_made_for_another_brand_is_never_the_source(self):
        ref = self.run_of("questions", topic_candidates=[{"source_ref": "REF#q01", "question": "Can I change my dental visit?"}])
        record = Path(self.brand.path(*ref.split("/")), "run.json")
        record.write_text(record.read_text(encoding="utf-8").replace("maple-and-main", "stride-physio"), encoding="utf-8")
        for pointer in (ref + "#q01", ref, ref + "/topic_candidates.json"):
            found = topics.resolve_source_ref(self.brand, pointer)
            self.assertFalse(found["ok"], pointer)
            self.assertIn("different brand (stride-physio)", found["detail"])
            self.assertNotIn("dental", self.page(pointer))

    def test_an_entry_that_is_not_there_is_named(self):
        ref = self.run_of("questions", topic_candidates=[{"source_ref": "REF#q01", "question": "Why?"}])
        self.assertFalse(topics.resolve_source_ref(self.brand, ref + "#q99")["ok"])
        self.assertTrue(topics.resolve_source_ref(self.brand, ref + "#q01")["ok"])


# =============================================================================== planning
class TestThePlanningPage(NightCase):
    def test_a_never_is_not_shown_as_a_do(self):
        Path(self.brand.path("Brand", "brand-voice.md")).write_text(
            "# How we sound\n\n## We do\n- Give the number.\n\n## We do not\n- Call anything artisanal.\n", encoding="utf-8")
        page = topics.planning_brief(self.brand)
        self.assertRegex(page, r"We do not:\n- Call anything artisanal\.")
        source = contract.build_contract(self.brand, "person", "linkedin", self.approved(source_ref="Brand/brand-voice.md"),
                                         "three-tips", "reach").data["topic"]["source"]["excerpt"]
        self.assertRegex(source, r"We do not:\n- Call anything artisanal\.")

    def test_it_lists_the_topics_of_earlier_weeks(self):
        topics.save_run(self.brand, "2026-10-week1", [self.approved("Flat loaves"), topics.new_topic("Rye", source_ref="x", status="cut")])
        page = topics.planning_brief(self.brand)
        self.assertIn("do not propose these again", page)
        self.assertIn("[2026-10-week1, approved] Flat loaves", page)
        self.assertIn("[2026-10-week1, cut] Rye", page)

    def test_what_they_teach_reaches_planning_and_the_writer(self):
        self.brand.data.update(steps_to_result=[{"id": "step-1", "value": "Feed the starter the night before."}],
                               mistakes=[{"id": "mistake-1", "value": "Adding flour to a wet dough."}])
        self.material()
        page = topics.planning_brief(self.brand)
        self.assertIn("step:step-1  Feed the starter the night before.", page)
        self.assertIn("mistake:mistake-1  Adding flour to a wet dough.", page)
        self.assertTrue(topics.resolve_source_ref(self.brand, "mistake:mistake-1")["ok"])
        self.assertFalse(topics.resolve_source_ref(self.brand, "mistake:nope")["ok"])
        brief = contract.build_contract(self.brand, "person", "linkedin", self.approved(source_ref="step:step-1"),
                                        "three-tips", "reach").markdown
        for words in ("Feed the starter the night before.", "Adding flour to a wet dough.", "You sleep through most of it."):
            self.assertIn(words, brief)

    def test_what_they_stand_for_reaches_the_writer(self):
        def brief():
            return contract.build_contract(self.brand, "person", "linkedin", self.approved(), "three-tips", "reach").markdown
        self.assertNotIn("stands for", brief())
        self.brand.data["positioning"] = {"core_belief": {"value": "Time is the best ingredient."},
                                          "non_negotiables": [{"id": "n1", "value": "Show the real dough."}]}
        page = brief()
        for words in ("Time is the best ingredient.", "- Show the real dough.", "It shows what"):
            self.assertIn(words, page)

    def test_the_same_title_in_a_later_week_is_its_own_topic(self):
        row = topics.new_topic("Will I be seasick?", source_ref="x")
        self.assertEqual(topics.add_topics(self.brand, "2026-12-week1", [row])[0], ["will-i-be-seasick"])
        self.assertEqual(topics.add_topics(self.brand, "2027-01-week2", [row])[0], ["will-i-be-seasick-2"])

    def test_a_topic_sent_back_is_reworked_in_its_own_place(self):
        here = ("--brand", "maple-and-main", "--run", "w")
        for args in (("add", *here, "--title", "Rye", "--source-ref", "pillar:sourdough-at-home", "--lane", "opinion"),
                     ("revise", *here, "--id", "rye", "--note", "Make it about beginners"),
                     ("add", *here, "--replaces", "rye", "--title", "Rye for beginners")):
            self.assertEqual(quiet(writing_cli.cli_topics, *args)[0], 0)
        rows = topics.load_run(self.brand, "w")
        self.assertEqual([(t["topic_id"], t["title"], t["status"], t["note"], t["lane"], t["source_ref"]) for t in rows],
                         [("rye", "Rye for beginners", "proposed", "", "opinion", "pillar:sourdough-at-home")])
        self.assertEqual(quiet(writing_cli.cli_topics, "add", *here, "--replaces", "nope", "--title", "X")[0], 1)

    def test_the_list_of_topics_shows_the_name_to_approve_them_by(self):
        topics.save_run(self.brand, "w", [topics.new_topic("Rye for beginners", source_ref="x")])
        self.assertIn("rye-for-beginners", quiet(writing_cli.cli_topics, "list", "--brand", "maple-and-main", "--run", "w")[1])

    def test_the_plan_says_when_the_platform_rules_are_old(self):
        self.write_rules("2020-01-01")
        self.assertIn("days old", quiet(writing_cli.cli_plan, "--brand", "maple-and-main", "--identity", "person")[1])


class TestThePlanIsWhatTheWriterIsTold(NightCase):
    WEEKS = ("2026-10-week1", "2026-10-week2", "2026-10-week3", "2026-10-week4")

    def month(self):
        self.brand.data["offers"].append({"id": "bake-day", "name": "Bake day", "call_to_action": "Ask about a bake day."})
        out = []
        for week in self.WEEKS:
            topics.save_run(self.brand, week, [self.approved("%s topic %d" % (week, n)) for n in range(5)])
            out.append(plan.plan_run(self.brand, week, "person"))
        return out

    def test_every_brief_opens_and_ends_the_way_the_table_said(self):
        for week in self.month():
            for slot, topic in zip(week["slots"], week["topics"]):
                for platform in ("linkedin", "instagram"):
                    shape = topic["plans"]["person"]["platform_shapes"][platform]["shape"]
                    brief = contract.build_contract(self.brand, "person", platform, topic, shape, slot["job"])
                    self.assertEqual(brief["cta"]["cta_id"], slot["cta_id"])
                    self.assertEqual(brief["hook_family"]["id"], slot["hook_family"]["id"])

    def test_a_month_turns_through_the_openings_and_the_offers_and_keeps_the_mix(self):
        slots = [s for week in self.month() for s in week["slots"]]
        jobs = [s["job"] for s in slots]
        self.assertEqual({j: jobs.count(j) for j in plan.JOBS}, {"reach": 8, "lead_gen": 6, "trust": 6})
        self.assertEqual({s["cta_id"] for s in slots if s["job"] == "lead_gen"},
                         {"offer-weekend-class", "offer-bread-club", "offer-bake-day"})
        self.assertEqual({s["hook_family"]["id"] for s in slots}, {h["id"] for h in plan.HOOK_FAMILIES})

    def test_planning_a_week_again_gives_the_same_plan(self):
        self.month()
        again = [plan.plan_run(self.brand, "2026-10-week2", "person")["slots"] for _ in range(2)]
        self.assertEqual(again[0], again[1])

    def test_catching_up_never_makes_a_sales_week(self):
        for count in range(1, 31):
            for behind in ({"reach": 20}, {"trust": 30}, {"reach": 9, "trust": 9}):
                jobs = plan.job_sequence(count, already=behind)
                self.assertEqual(len(jobs), count)
                self.assertNotIn(["lead_gen"] * 3, [jobs[i:i + 3] for i in range(count)])

    def test_a_shape_with_nothing_behind_it_is_not_planned(self):
        def shapes():
            return {v["shape"] for job in plan.JOBS for v in
                    plan.plan_topic(self.approved(), self.brand, "person", job)["plans"]["person"]["platform_shapes"].values()}
        empty = {"three-objections", "five-lessons", "before-after-story"}
        self.assertEqual(plan.shapes_without_material(self.brand), empty)
        self.assertFalse(shapes() & empty)
        brief = contract.build_contract(self.brand, "person", "linkedin", self.approved(), "three-objections", "trust")
        self.assertIn("Nothing on file fills the shape", " ".join(brief["warnings"]))
        self.material()
        self.assertEqual(plan.shapes_without_material(self.brand), set())
        self.assertTrue(shapes() & empty)


class TestOffersAfterAFunnel(NightCase):
    def change(self, **kw):
        self.brand.data["offers"][0].update(kw)

    def test_a_saved_library_follows_the_settings(self):
        cta.seed_library(self.brand)
        self.change(call_to_action="Pick your Saturday online.", link="https://example.com/new")
        self.brand.data["offers"].append({"id": "rye-day", "name": "Rye day", "call_to_action": "Order a rye loaf."})
        saved = {c["id"]: c for c in cta.load_library(self.brand)["ctas"]}
        self.assertEqual((saved["offer-weekend-class"]["text"], saved["offer-weekend-class"]["link"]),
                         ("Pick your Saturday online.", "https://example.com/new"))
        self.assertIn("offer-rye-day", saved)

    def older(self):
        """A library as 2.1.0 saved it: nothing beside an entry says what the settings said then."""
        cta.seed_library(self.brand)
        path = Path(cta.library_path(self.brand))
        data = json.loads(path.read_text(encoding="utf-8"))
        for c in data["ctas"]:
            c.pop("seeded", None)
        return path, data

    def test_words_saved_by_an_earlier_version_stay_and_the_difference_is_asked_about(self):
        path, data = self.older()
        data["ctas"][0].update(text="Join the Saturday waiting list.", link="https://example.com/wait")
        path.write_text(json.dumps(data), encoding="utf-8")
        for _again in range(2):
            choice = cta.select_cta(self.brand, "lead_gen", "linkedin", {})
            self.assertEqual((choice["text"], choice["link"]), ("Join the Saturday waiting list.", "https://example.com/wait"))
            self.assertIn("Ask which is right", choice["note"])
            cta.seed_library(self.brand)                       # writing it down keeps the words and the question
        brief = contract.build_contract(self.brand, "person", "linkedin", self.approved(), "three-tips", "lead_gen")
        self.assertIn("Ask which is right", " ".join(brief["warnings"]))
        self.change(call_to_action="Join the Saturday waiting list.", link="https://example.com/wait")
        self.assertEqual(cta.select_cta(self.brand, "lead_gen", "linkedin", {})["note"], "")

    def test_an_entry_nobody_changed_since_then_follows_from_now_on(self):
        path, data = self.older()
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(cta.load_library(self.brand)["unsure"], {})
        cta.seed_library(self.brand)
        self.change(call_to_action="Pick your Saturday online.")
        self.assertEqual(cta.load_library(self.brand)["ctas"][0]["text"], "Pick your Saturday online.")


# =============================================================================== an old verdict
class TestAnOldVerdict(NightCase):
    def test_it_does_not_clear_new_words(self):
        flyer, answer = Path(self.tmp.name, "flyer.md"), Path(self.tmp.name, "answer.json")
        flyer.write_text("Come and see the bakery this Saturday!", encoding="utf-8")
        first = CC.prepare(self.brand, file=str(flyer))
        answer.write_text(json.dumps({"verdicts": [{"claim": c["id"], "verdict": "not a claim", "why": "Just an invitation."}
                                                   for c in first["claims"]]}), encoding="utf-8")
        flyer.write_text("We guarantee a full refund to every customer.", encoding="utf-8")
        second = CC.prepare(self.brand, file=str(flyer))
        problems, results = CC.check(self.brand, second["name"], str(answer))
        self.assertTrue(problems)
        self.assertEqual(results, [])
        self.assertIn(second["claims"][0]["id"], CC.packet_text(second))


# =============================================================================== scripts
class TestScripts(TS.ScriptsCase):
    def report(self, **changes):
        return V.check_script(TS.script(**changes), self.bakery)

    def test_a_claim_in_words_is_flagged_as_it_is_in_a_post(self):
        got = self.report(line2="We were voted best bakery in the state, and half of our customers drive an hour.")
        self.assertTrue(got["ok"])
        self.assertEqual(got["sourcing"], "unverified")
        self.assertEqual(TS.details_of(got, "unverified").count("Nothing in Maple & Main Bakery's own files says"), 2)

    def test_an_opening_may_not_lean_on_one(self):
        got = self.report(say="We were voted best bakery in the state, dense loaf or not. Proof matters.")
        self.assertIn(("ERROR", "hook-unbacked"), TS.rules_of(got))

    def test_a_figure_from_another_fact_is_flagged_and_its_own_fact_settles_it(self):
        grounding.add_fact(self.bakery, "We opened in 2019", "the lease", fact_id="opened")
        grounding.add_fact(self.bakery, "A class takes 8 people", "the booking page", fact_id="class-size")
        flagged = self.report(line1="Bakers tried it, and 2019 of them came back.", line1_source="Source: fact:class-size")
        self.assertEqual(flagged["sourcing"], "unverified")
        fine = self.report(line1="Eighteen hours. Nothing less.", line1_source="Source: fact:ferment-18h")
        self.assertEqual((fine["ok"], fine["sourcing"]), (True, "passed"))

    def test_private_proof_does_not_reach_a_script(self):
        proof.add(self.bakery, "result", "We settled 47 complaints", source="Ava", may_publish="no")
        text = TS.script(line1="We settled 47 complaints last year.", line1_source="Source: proof:PRF-0001")
        got = V.check_script(text.replace("- Pillar:", "- Proof: PRF-0001\n- Pillar:"), self.bakery)
        self.assertIn(("ERROR", "private-proof"), TS.rules_of(got))

    def test_the_teleprompter_keeps_a_number_and_an_account_name(self):
        for said in ("18. That is how many hours our dough sleeps.", "Follow @maple_and_main for fresh bread.",
                     "See https://example.com/our_bread_ now."):
            self.assertEqual(T.strip_markings(said), said)
        self.assertEqual(T.strip_markings("- This is __really__ *the* _point_ of `it`."), "This is really the point of it.")

    def test_two_long_titles_that_start_the_same_are_two_videos(self):
        long = "How to know when your knee is ready to run again after "
        M.create_batch(self.bakery, "knees")
        added, skipped = M.add_pitches(self.bakery, "knees", [self.pitch(long + "winter", ""), self.pitch(long + "surgery", ""),
                                                              self.pitch(long.upper() + "winter!", "")])
        self.assertEqual((len(added), len(skipped)), (2, 1))
        self.assertEqual(len({e["script_file"] for e in added}), 2)

    def test_scripts_in_another_alphabet(self):
        M.create_batch(self.bakery, "ru")
        titles = ("Почему хлеб плотный", "Как кормить закваску", "Когда тесто готово")
        added, skipped = M.add_pitches(self.bakery, "ru", [self.pitch(t, "") for t in titles])
        self.assertEqual((len(added), skipped), (3, []))
        for promise, screen, show, say in (
                ("почему хлеб получается плотным", "Плотный хлеб?", "Два разрезанных хлеба рядом.", "Плотный хлеб редко из-за муки."),
                ("パンが重くなる理由", "重いパン?", "切ったパンが二つ並ぶ。", "重いパンの理由は粉ではありません。")):
            got = self.report(promise=promise, on_screen=screen, show=show, say=say)
            self.assertEqual(got["errors"], [])
        got = self.report(promise="почему хлеб плотный", on_screen="Скидка сегодня", show="Витрина.", say="Приходите к нам.")
        self.assertIn(("WARN", "hook-disagrees"), TS.rules_of(got))

    def test_approving_scripts_one_by_one_turns_through_the_endings(self):
        self.bakery.data["offers"].append({"id": "club", "name": "Bread Club", "call_to_action": "Join the Bread Club"})
        with mock.patch.object(brands, "load", return_value=self.bakery):
            self.batch_with([self.pitch("One loaf", "a", job="leads"), self.pitch("Two loaves", "b", job="leads")], approve=False)
            said = []
            for sid in ("01", "02"):
                self.assertEqual(self.run_cli("approve", "--brand", "maple-and-main", "--batch", TS.BATCH, "--scripts", sid)[0], 0)
                entry = M.find(M.load(self.bakery, TS.BATCH), sid)
                said.append(Path(P.file_in_batch(self.bakery, TS.BATCH, entry["script_file"])).read_text(encoding="utf-8"))
        self.assertIn("Book a Saturday class", said[0])
        self.assertIn("Join the Bread Club", said[1])

    def test_numbers_typed_the_way_apps_show_them(self):
        path = Path(self.tmp.name, "numbers.csv")
        path.write_text('script,views,saves,shares\n01,12.5K,"1,200",about ten\n02,1.2M,"12,5",3\n', encoding="utf-8")
        numbers, notes = audit.read_numbers_file(str(path))
        self.assertEqual(numbers, {"01": {"views": 12500.0, "saves": 1200.0}, "02": {"views": 1200000.0, "sends": 3.0}})
        self.assertIn("shares 'about ten'", notes[0])
        self.assertIn("saves '12,5'", notes[1])


# =============================================================================== research
class TestResearch(NightCase):
    def test_a_file_of_another_brand_is_refused_and_any_other_file_is_fine(self):
        clinic = self.clinic()
        theirs, mine = Path(clinic.path("Inputs", "export.csv")), Path(self.tmp.name, "export.csv")
        for path in (theirs, mine):
            path.write_text("Keyword,Volume\nhow to feed a starter,5291\n", encoding="utf-8")
        with self.assertRaises(store.ResearchError) as cm:
            Q.make(self.brand, [str(theirs)])
        self.assertIn("another brand (stride-physio)", str(cm.exception))
        self.assertEqual(store.list_runs(self.brand, "questions"), [])
        self.assertEqual(store.another_brands(self.brand, self.brand.path("Inputs", "x.csv")), "")
        Q.make(self.brand, [str(mine)])
        film = Path(clinic.path("Inputs", "film.mp4"))
        film.write_bytes(b"film")
        with self.assertRaises(store.ResearchError) as cm:
            video_miner.mine(self.brand, str(film))
        self.assertIn("another brand", str(cm.exception))

    def test_a_link_into_another_brand_is_followed(self):
        clinic, link = self.clinic(), Path(self.tmp.name, "link.csv")
        target = Path(clinic.path("Inputs", "export.csv"))
        target.write_text("x", encoding="utf-8")
        try:
            os.symlink(target, link)
        except OSError:
            self.skipTest("this computer does not allow links")
        self.assertEqual(store.another_brands(self.brand, str(link)), "stride-physio")

    def test_what_one_source_returned_is_kept_when_the_other_fails(self):
        class Service(object):
            fails = ("x_search",)

            def out(self, _line):
                pass

            def plan(self, job, *_a, **_k):
                return {"job": job, "estimate": {"usd": 0.1, "ceiling_usd": 0.2, "text": ""}}

            def run(self, job, *_a, **_k):
                if job in self.fails:
                    raise ApifyError("The tool started but stopped without returning anything.")
                return {"items": [{"id": "1", "url": "https://example.com/1", "title": "Why is my loaf so dense?"}],
                        "warnings": [], "ceiling_usd": 0.2, "partial": False, "actor": job, "their_fields_seen": []}

        got = listening.listen(self.brand, ["loaf"], confirm=True, client=Service())
        self.assertEqual((got["count"], got["partial"]), (1, True))
        self.assertIn("x: nothing came back", got["warnings"][0])
        both = Service()
        both.fails = ("x_search", "reddit_search")
        with self.assertRaises(ApifyError):
            listening.listen(self.brand, ["loaf"], confirm=True, client=both)
        self.assertEqual(len(store.list_runs(self.brand, "listen")), 1)

    def test_channels_without_a_name_are_not_one_channel(self):
        rows = [{"keyword": "sourdough", "title": "T%d" % n, "views": 500, "published_text": "2 days ago", "channel_id": "c%d" % n}
                for n in range(8)]
        self.assertIsNone(youtube_now.analyse_search(rows)["keywords"]["sourdough"]["owner"])
        nobody = [dict(r, channel_id="") for r in rows]
        self.assertIsNone(youtube_now.analyse_search(nobody)["keywords"]["sourdough"]["owner"])
        one = [dict(r, channel_id="c1", channel="Bread TV") for r in rows]
        self.assertEqual(youtube_now.analyse_search(one)["keywords"]["sourdough"]["owner"], "Bread TV")

    def test_questions_in_another_alphabet_are_kept_apart(self):
        self.brand.data["audience"]["questions_they_ask"] = ["Почему хлеб получается плотным?", "Как хранить закваску летом?",
                                                             "パンはどうして重くなるのですか？"]
        kept = Q.make(self.brand)
        self.assertEqual((kept["count"], kept["dropped"]), (3, 0))

    def test_keep_every_change_looks_twice_a_second_and_names_the_page_to_read(self):
        done = {"ran": True, "folder": "f", "count": 1, "read_first": "index.md"}
        with mock.patch.object(video_miner, "mine", return_value=done) as mine:
            _code, said = quiet(research_cli.cli_research, "video", "--brand", "maple-and-main", "--source", "a.mp4",
                                "--keep-every-change")
            self.assertEqual((mine.call_args.kwargs["every"], mine.call_args.kwargs["local_every"]), (0.5, 0.5))
            quiet(research_cli.cli_research, "video", "--brand", "maple-and-main", "--source", "a.mp4")
            self.assertEqual((mine.call_args.kwargs["every"], mine.call_args.kwargs["local_every"]), (2.0, 6.0))
        self.assertIn("Read index.md", said)


class TestSmallerThanIsNotATag(unittest.TestCase):
    def test_the_teleprompter_keeps_every_quantity(self):
        from smf.scripts.teleprompter import strip_markings
        self.assertEqual(strip_markings("Use < 5 g if the flour is > 30% rye."), "Use < 5 g if the flour is > 30% rye.")
        self.assertEqual(strip_markings("Rest <b>the dough</b><br/>"), "Rest the dough")


if __name__ == "__main__":
    unittest.main()
