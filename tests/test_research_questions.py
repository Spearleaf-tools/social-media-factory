"""The ranked list of questions people ask: free, from what is saved, and honest about counts.

    python -m unittest tests.test_research_questions -v

Every question, post and search count in this file is invented.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands, cli                                               # noqa: E402
from smf.research import questions as Q                                   # noqa: E402
from smf.research import store                                            # noqa: E402
from smf.studio import topics as T                                        # noqa: E402
from tests.test_brands import BAKERY, CLINIC, BrandCase                   # noqa: E402

DAY = date(2030, 6, 1)


class QuestionCase(BrandCase):
    def setUp(self):
        super().setUp()
        audience = dict(BAKERY["audience"], questions_they_ask=["Why is my loaf so dense?"])
        self.bakery = brands.create("maple-and-main", "Maple & Main Bakery", dict(BAKERY, audience=audience))
        self.clinic = brands.create("stride-physio", "Stride Physio", CLINIC)

    def run_of(self, job, name, asked, brand=None):
        brand = brand or self.bakery
        folder = store.new_run_dir(brand, job, job, DAY)
        store.write_json(brand, os.path.join(folder, name[0]), name[1])
        store.write_record(brand, folder, job, asked, extra={"returned": 1})
        return folder

    def google(self, asked, also=(), query="sourdough starter"):
        return self.run_of("serp", ("pages.json", {"queries": [{"query": query, "people_also_ask": list(asked),
                                                                "related": list(also)}]}), {"queries": [query]})

    def heard(self, *posts):
        return self.run_of("listen", ("posts.json", [{"id": "p%d" % i, "url": u, "text": t} for i, (u, t) in enumerate(posts)]),
                           {"terms": ["sourdough"]})

    def export(self, text, name="export.csv"):
        path = os.path.join(self.tmp.name, name)
        Path(path).write_text(text, encoding="utf-8")
        return path

    def make(self, *files, **kw):
        out = Q.make(self.bakery, files, today=DAY)
        folder = self.bakery.path(*out["folder"].split("/"))
        return out, json.loads(Path(folder, "questions.json").read_text(encoding="utf-8")), folder

    def listed(self, saved):
        return [q["question"] for q in saved["questions"]]


class TestTheRanking(QuestionCase):
    def test_without_counts_it_ranks_by_places_and_says_so_loudly(self):
        self.google(["How do I feed a sourdough starter?", "How long does sourdough last?"])
        self.heard(("https://example.com/1", "New here. How do I feed a sourdough starter? Thanks."),
                   ("https://example.com/2", "how do i feed my sourdough starter?"))
        out, saved, folder = self.make()
        self.assertEqual(self.listed(saved)[0], "How do I feed a sourdough starter?")
        self.assertEqual(saved["questions"][0]["places"], 3)
        self.assertEqual({q["searches_a_month"] for q in saved["questions"]}, {None})
        summary = Path(folder, "summary.md").read_text(encoding="utf-8")
        self.assertIn(Q.NO_COUNTS, summary)
        self.assertIn(Q.NO_COUNTS, out["warnings"][0])
        self.assertIn("How it is ranked", summary)
        self.assertNotIn("\u2014", summary)

    def test_a_keyword_file_adds_counts_and_puts_the_counted_ones_first(self):
        self.google(["How do I feed a sourdough starter?"])
        out, saved, _f = self.make(self.export("Keyword,Volume\nhow long does sourdough last,900\n"
                                               "how do i feed sourdough starter,100-1000\n"))
        self.assertEqual([(q["question"], q["searches_a_month"]) for q in saved["questions"]], [
            ("how long does sourdough last", 900), ("how do i feed sourdough starter", 100), ("Why is my loaf so dense?", None)])
        self.assertTrue(saved["questions"][1]["count_is_a_range"])
        self.assertIn("2 of 3", saved["counts"])

    def test_a_file_with_no_count_column_never_becomes_a_count_of_zero(self):
        out, saved, _f = self.make(self.export("Keyword\nhow long does sourdough last\n"))
        self.assertEqual({q["searches_a_month"] for q in saved["questions"]}, {None})
        self.assertTrue(any("has no search counts" in w for w in out["warnings"]))

    def test_the_same_post_in_a_listening_run_and_its_demand_report_counts_once(self):
        self.heard(("https://example.com/1", "How long does sourdough last?"))
        self.run_of("demand-report", ("report.json", {"questions": [{"text": "How long does sourdough last?", "url": "https://example.com/1"}]}),
                    {"terms": ["sourdough"]})
        _out, saved, _f = self.make()
        self.assertEqual({q["question"]: q["places"] for q in saved["questions"]}["How long does sourdough last?"], 1)


class TestWhatIsDropped(QuestionCase):
    def test_everything_dropped_keeps_its_reason(self):
        self.google(["How do I get a mortgage?", "Is Harbour Street Cafe sourdough good?", "How do I store sourdough?",
                     "Best way to keep sourdough?"], also=["sourdough recipe"])
        _out, saved, _f = self.make()
        why = {d["question"]: d["why"] for d in saved["dropped"]}
        self.assertIn("off topic", why["How do I get a mortgage?"])
        self.assertIn("another business", why["Is Harbour Street Cafe sourdough good?"])
        self.assertEqual(why["sourdough recipe"], "not a question")
        self.assertNotIn("How do I get a mortgage?", self.listed(saved))

    def test_the_same_question_in_other_words_is_one_line_with_the_largest_count(self):
        kept, dropped = Q.build(self.bakery, [Q._row("how to store sourdough", Q.KEYWORDS, "a", 300),
                                              Q._row("how to keep sourdough", Q.KEYWORDS, "b", 200)], set())
        self.assertEqual([(q["question"], q["searches_a_month"]) for q in kept], [("how to store sourdough", 300)])  # not 500
        self.assertIn("the same question as", dropped[0]["why"])

    def test_the_brands_own_questions_are_never_off_topic(self):
        kept, _d = Q.build(self.bakery, [Q._row("Do you validate parking?", Q.OWN, "x")], {"sourdough"})
        self.assertEqual(len(kept), 1)

    def test_nothing_usable_saves_nothing_and_a_damaged_run_is_named(self):
        with self.assertRaises(store.ResearchError):
            Q.make(self.clinic, today=DAY)
        self.assertFalse(os.path.isdir(self.clinic.path("Inputs", "Research", Q.JOB)))
        folder = self.google(["How long does sourdough last?"])
        Path(folder, "pages.json").write_text("{ torn", encoding="utf-8")
        out, _saved, _f = self.make()
        self.assertTrue(any("left out" in w for w in out["warnings"]))


class TestHandingThemOn(QuestionCase):
    def test_a_chosen_question_becomes_an_approved_topic_whose_source_resolves(self):
        _out, _saved, folder = self.make()
        first = json.loads(Path(folder, "topic_candidates.json").read_text(encoding="utf-8"))[0]
        self.assertTrue(first["source_ref"].endswith("#q01"))
        self.assertTrue(T.resolve_source_ref(self.bakery, first["source_ref"])["ok"])
        self.assertFalse(T.resolve_source_ref(self.bakery, "Inputs/Research#q01")["ok"])     # a folder is not a run
        ids, warnings = T.add_topics(self.bakery, "week 1", [T.new_topic(first["question"], source_ref=first["source_ref"])])
        _topic, more = T.set_status(self.bakery, "week 1", ids[0], "approved")
        self.assertEqual((warnings, more), ([], []))

    def test_the_command_is_free_and_never_touches_the_network(self):
        said = io.StringIO()
        with mock.patch("socket.socket", side_effect=AssertionError("no network")), contextlib.redirect_stdout(said):
            rc = cli.main(["research", "questions", "--brand", "maple-and-main"])
        self.assertEqual(rc, 0, said.getvalue())
        self.assertIn(Q.NO_COUNTS, said.getvalue())

    def test_a_regulated_brand_is_told_a_question_is_not_evidence(self):
        os.makedirs(self.clinic.path("Inputs", "Questions"), exist_ok=True)
        Path(self.clinic.path("Inputs", "Questions", "front desk.md")).write_text("- Does rest fix a sore knee?\n", encoding="utf-8")
        out = Q.make(self.clinic, today=DAY)
        summary = Path(self.clinic.path(*out["folder"].split("/")), "summary.md").read_text(encoding="utf-8")
        self.assertIn("not evidence for any answer", summary)


if __name__ == "__main__":
    unittest.main()
