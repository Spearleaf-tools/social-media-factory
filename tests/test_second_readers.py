"""The two second readers: what each one is shown, and what the check refuses.

    python -m unittest tests.test_second_readers -v

Every source, name and script here is made up.
"""
from __future__ import annotations

import contextlib
import io
import json
import unittest
from pathlib import Path

from smf import brands
from smf.studio import grounding, journal, posts, proof, readers
from smf.studio.files import StudioError
from smf.studio.library_cli import cli_feedback
from tests.test_brands import BAKERY, BrandCase

SCRIPT = """# Why a loaf comes out dense

- Speaker: person
- Hook question: a note from the writer

## The one idea
Another note from the writer.

## Opening
Promise: a promise only the writer sees
On screen: Dense loaf? Check the proof
Show: Two loaves side by side, one cut and dense.
Say: A dense loaf is never the flour. It is the proof.

## Line 1
Say: Our dough ferments for 24 hours, longer than Pell Mill.
Show: The dough tub with a time on the lid.
Source: fact:ferment-18h

## Call to action
Kind: question
Say: Come to a class. It takes 8 people.
Show: Ava lifts the cloth.
"""
NEVER = "A dense loaf is never the flour."
HOURS = "Our dough ferments for 24 hours, longer than Pell Mill."
CLASS = "It takes 8 people."


class ReaderCase(BrandCase):
    def setUp(self):
        super().setUp()
        self.brand = brands.create("maple-and-main", "Maple & Main Bakery", BAKERY)
        grounding.add_fact(self.brand, "Our sourdough ferments for at least 18 hours", "Our production sheet", fact_id="ferment-18h")
        grounding.add_fact(self.brand, "A class takes 8 people", "Our booking page, https://example.com/classes", fact_id="class-size")
        self.script = Path(self.brand.home) / "Studio" / "dense.md"
        self.script.write_text(SCRIPT, encoding="utf-8")

    def prepare(self, reader=readers.FACTS, **where):
        return readers.prepare(self.brand, reader, **(where or {"script": str(self.script)}))

    def file(self, answer):
        path = Path(self.tmp.name) / "answer.json"
        path.write_text(json.dumps(answer), encoding="utf-8")
        return str(path)

    def check(self, packet, answer, read_by="helper"):
        return readers.check(self.brand, packet["name"], self.file(answer), read_by)

    def facts(self, *changed, **parts):
        """A sound fact check of SCRIPT. `changed` rows replace the row about the same line."""
        rows = {NEVER: {"line": NEVER, "verdict": "cannot check", "why": "Nothing on file speaks about flour."},
                HOURS: {"line": HOURS, "verdict": "not supported", "why": "The sheet says at least 18, and nobody else is on file.",
                        "fix": "Our dough ferments for at least 18 hours."},
                CLASS: {"line": CLASS, "verdict": "supported", "where": "fact:class-size", "words": "A class takes 8 people"}}
        rows.update({r["line"]: r for r in changed})
        return dict({"summary": "One line does not hold up.", "claims": list(rows.values()), "misleading": [],
                     "answers_title": {"question": "Why is a loaf dense?", "answer": "yes", "why": "It names the proof."}}, **parts)

    def cold(self, *rows, **parts):
        return dict({"heard": "Dense bread is about time.", "subject": "a dense loaf", "question": "What is the proof?",
                     "unclear": list(rows), "ending": {"pays_off": "yes", "why": "It comes back to the loaf."}}, **parts)

    def refused(self, packet, answer, words):
        found, text = self.check(packet, answer)
        self.assertEqual(text, "")
        self.assertTrue(any(words in f for f in found), (words, found))


class TestWhatEachReaderIsShown(ReaderCase):
    def test_no_line_picked_out_is_not_said_as_nothing_to_check(self):
        self.script.write_text(SCRIPT.replace(HOURS, "A customer brought her loaf back and cried when we fixed it.")
                               .replace(NEVER, "A dense loaf can be saved.").replace(CLASS, "Come and see."), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli_feedback(["prepare", "--brand", self.brand.id, "--script", str(self.script), "--reader", "fact-checker"])
        self.assertIn("None stood out by a number, a name or a strong word", out.getvalue())
        self.assertNotIn("verdict: 0", out.getvalue())

    def test_neither_sees_the_writers_notes_and_only_the_fact_checker_sees_the_brand(self):
        for reader in readers.READERS:
            packet, path = self.prepare(reader)
            page = Path(path).read_text(encoding="utf-8")
            self.assertIn(HOURS, page)
            self.assertIn("## Your answer", page, "the packet carries the reader's instructions")
            self.assertNotIn("name: %s" % reader, page)
            for note in ("note from the writer", "only the writer sees"):
                self.assertNotIn(note, page)
            for theirs in ("at least 18 hours", "fact:ferment-18h", "Maple"):
                (self.assertIn if reader == readers.FACTS else self.assertNotIn)(theirs, page.split("# Your packet")[1])

    def test_numbers_names_and_strong_words_are_listed(self):
        packet, _path = self.prepare()
        self.assertEqual([(c["line"], [m["words"] for m in c["marks"]]) for c in packet["claims"]],
                         [(NEVER, ["never"]), (HOURS, ["24 hours", "Pell Mill"]), (CLASS, ["8"])])

    def test_private_words_uncleared_proof_and_questions_never_reach_a_packet(self):
        journal.add(self.brand, "A dense loaf ended my first partnership.", private=True)
        journal.add(self.brand, "A dense loaf taught me to wait.")
        proof.add(self.brand, sorted(proof.KINDS)[0], "A dense loaf saved", source="a customer", may_publish="no")
        (Path(self.brand.path("Inputs", "Questions")) / "q.md").write_text("Is a dense loaf always old flour?", encoding="utf-8")
        page = Path(self.prepare()[1]).read_text(encoding="utf-8")
        self.assertIn("taught me to wait", page)
        for hidden in ("partnership", "loaf saved", "old flour"):
            self.assertNotIn(hidden, page)

    def test_a_long_file_is_cut_to_what_is_near_and_what_was_left_out_is_named(self):
        long = "\n".join("Notes on the van and the parking, part %d." % n for n in range(400))
        (Path(self.brand.path("Brand")) / "long.md").write_text(long + "\nDough ferments slowly in winter.", encoding="utf-8")
        (Path(self.brand.path("Brand")) / "van.md").write_text(long, encoding="utf-8")
        packet, _path = self.prepare()
        kept = {p["place"]: p["text"] for p in packet["evidence"]}
        self.assertEqual(kept["Brand/long.md"], "Dough ferments slowly in winter.")
        self.assertTrue(any("Brand/van.md" in n for n in packet["not_shown"]))

    def test_a_post_is_read_with_its_first_comment_and_unread_pictures_are_named(self):
        post = posts.Post(id="fa-1", brand=self.brand.id, identity="company", platform="facebook", text="We sell the best rye in town.",
                          first_comment="Ask for Rowan.", media_paths=["Output/visuals/mine.png"])
        posts.save_batch([post], self.brand.path("Output", "batches", "week-1.json"))
        packet, path = self.prepare(readers.COLD, batch="week-1", post_id="fa-1")
        page = Path(path).read_text(encoding="utf-8")
        self.assertIn("THE CAPTION: We sell the best rye in town.", page)
        self.assertIn("THE FIRST COMMENT: Ask for Rowan.", page)
        self.assertIn("not read: picture or video 1", page)
        self.assertEqual(self.check(packet, self.cold())[0], [])
        with self.assertRaises(StudioError):
            self.prepare(batch="week-1", post_id="fa-9")

    def test_the_words_drawn_on_a_carousel_are_read_and_a_new_picture_makes_the_reading_stale(self):
        report = Path(self.brand.path("Output", "visuals", "render-report.json"))
        drawn = lambda *words: report.write_text(json.dumps({"brand": self.brand.id, "picture_claims": [
            {"file": "1.png", "slide": "Card 1", "texts": list(words)}]}), encoding="utf-8")
        drawn("Dense loaf?", "9 in 10 are under-proofed")
        post = posts.Post(id="in-1", brand=self.brand.id, identity="person", platform="instagram", text="Save this.",
                          media_paths=["Output/visuals/1.png"])
        posts.save_batch([post], self.brand.path("Output", "batches", "week-1.json"))
        packet, _path = self.prepare(batch="week-1.json", post_id="in-1")
        self.assertIn("WORDS ON PICTURE 1: 9 in 10 are under-proofed", packet["piece"]["text"])
        self.assertEqual([c["line"] for c in packet["claims"]], ["9 in 10 are under-proofed"])
        self.assertEqual(packet["piece"]["unread"], [])
        drawn("Dense loaf?")
        with self.assertRaisesRegex(StudioError, "have changed"):
            self.check(packet, self.facts())

    def test_a_long_video_and_plain_carousel_words_are_read_whole(self):
        self.script.write_text("# How long should dough rest?\n\n## The test\nSay: Press it.\nSay: Then wait.\nShow: A thumb in dough.\n"
                               "\n## The end\nSay: Now bake.\n", encoding="utf-8")
        self.assertEqual(self.prepare()[0]["piece"]["text"],
                         "TITLE: How long should dough rest?\nSEEN: A thumb in dough.\nSAID: Press it.\nSAID: Then wait.\nSAID: Now bake.")
        self.script.write_text("Card 1\nDense loaf?\n\nCard 2\nWait longer.\n", encoding="utf-8")
        self.assertIn("Card 2\nWait longer.", self.prepare(readers.COLD)[0]["piece"]["text"])


class TestTheFactCheck(ReaderCase):
    def setUp(self):
        super().setUp()
        self.made = self.prepare()[0]

    def test_a_sound_reading_is_saved_and_leads_with_what_is_not_supported(self):
        found, text = self.check(self.made, self.facts())
        self.assertEqual(found, [])
        self.assertLess(text.index("Not supported"), text.index("Supported by the brand's own files"))
        folder = Path(self.brand.path("Studio", "readings", self.made["name"]))
        self.assertEqual((folder / "reading.md").read_text(encoding="utf-8"), text)
        self.assertEqual(self.script.read_text(encoding="utf-8"), SCRIPT)

    def test_words_the_piece_does_not_have_are_refused(self):
        self.refused(self.made, self.facts({"line": "We won a prize.", "verdict": "cannot check", "why": "x"}), "does not say \"We won")
        self.refused(self.made, self.facts(misleading=[{"line": "Invented line", "why": "x", "fix": "y"}]), "does not say \"Invented")
        said = {"line": NEVER, "verdict": "cannot check", "why": 'It also says "the flour is always to blame" there.'}
        self.refused(self.made, self.facts(said), "in neither the piece")

    def test_a_made_up_source_is_refused(self):
        row = {"line": CLASS, "verdict": "supported", "where": "fact:class-size", "words": "A class takes 8 people"}
        for change, words in (({"where": "fact:invented"}, "There is no \"fact:invented\""),
                              ({"where": "Brand/nothing.md"}, "There is no"),
                              ({"where": ""}, "There is no"),
                              ({"words": "Every class takes 8 people"}, "does not say"),
                              ({"words": "A class"}, "at least 4 words"),
                              ({"where": "journal:2026-01-01-1"}, "does not say"),
                              ({"where": "https://example.com/other"}, "not a page"),
                              ({"where": "fact:ferment-18h", "words": "Our sourdough ferments for at least"}, "the words you quoted do not")):
            self.refused(self.made, self.facts(dict(row, **change)), words)

    def test_a_named_page_counts_and_is_marked_as_not_opened_by_the_check(self):
        row = {"line": CLASS, "verdict": "supported", "where": "https://example.com/classes", "words": "Each class takes 8 people"}
        found, text = self.check(self.made, self.facts(row))
        self.assertEqual(found, [])
        self.assertIn("outside page, as the reader reports it", text)

    def test_the_owners_public_journal_backs_a_line_and_a_private_entry_does_not(self):
        said = "We take 8 people so nobody waits for the oven."
        for private in (False, True):
            entry = journal.add(self.brand, said, private=private)
            row = {"line": CLASS, "verdict": "supported", "where": "journal:%s" % entry["id"], "words": "We take 8 people so nobody waits"}
            self.assertEqual(bool(self.check(self.made, self.facts(row))[0]), private)

    def test_research_nobody_stands_behind_supports_nothing(self):
        (Path(self.brand.path("Inputs", "Research")) / "stats.csv").write_text(
            "Finding,Source\nMost classes take 8 people,Baking Survey\nAll classes take 8 people,unknown\n", encoding="utf-8")
        row = {"line": CLASS, "verdict": "supported", "where": "Inputs/Research/stats.csv", "words": "Most classes take 8 people"}
        self.assertEqual(self.check(self.made, self.facts(row))[0], [])
        self.refused(self.made, self.facts(dict(row, words="All classes take 8 people")), "does not say")
        self.refused(self.made, self.facts(dict(row, where="Inputs/Research/stats.csv (not confirmed)",
                                                words="All classes take 8 people")), "supports nothing")

    def test_a_skipped_claim_is_named_and_a_line_may_be_split(self):
        answer = self.facts()
        answer["claims"] = [r for r in answer["claims"] if r["line"] != HOURS]
        self.refused(self.made, answer, "no verdict on \"24 hours\"")
        answer["claims"].append({"line": "Our dough ferments for 24 hours", "verdict": "not supported", "why": "18", "ask": "Which is it?"})
        found, _text = self.check(self.made, answer)
        self.assertEqual(len(found), 1, found)
        self.assertIn("Pell Mill", found[0])

    def test_a_figure_is_always_a_claim_and_every_finding_ends_in_a_fix_or_a_question(self):
        self.refused(self.made, self.facts({"line": CLASS, "verdict": "not a claim", "why": "x"}), "states a figure")
        self.refused(self.made, self.facts({"line": HOURS, "verdict": "not supported", "why": "x"}), "or one question")
        self.refused(self.made, self.facts({"line": HOURS, "verdict": "wrong", "why": "x"}), "not a verdict")
        self.refused(self.made, self.facts({"line": NEVER, "verdict": "cannot check"}), "Say why")

    def test_a_fix_cannot_keep_or_bring_a_figure_nothing_supports(self):
        for hours in ("24", "36"):
            row = {"line": HOURS, "verdict": "not supported", "why": "x", "fix": "Our dough ferments for %s hours." % hours}
            self.refused(self.made, self.facts(row), "A fix states %s hours" % hours)

    def test_words_quoted_against_a_line_are_checked_too(self):
        row = {"line": HOURS, "verdict": "not supported", "why": "x", "fix": "Our dough ferments for 36 hours.",
               "where": "fact:ferment-18h", "words": "Our sourdough ferments for 36 hours"}
        self.refused(self.made, self.facts(row), "does not say")
        self.refused(self.made, self.facts(dict(row, where="")), "There is no")
        good = dict(row, words="Our sourdough ferments for at least 18 hours", fix="Our dough ferments for at least 18 hours.")
        self.assertIn("fact:ferment-18h says:", self.check(self.made, self.facts(good))[1])

    def test_their_own_words_are_held_and_asked_about(self):
        journal.add(self.brand, "I tell everyone. " + NEVER + " They never believe me.")
        row = {"line": NEVER, "verdict": "stronger than the source", "where": "fact:class-size", "words": "A class takes 8 people",
               "why": "It can be the flour.", "fix": "A dense loaf is rarely the flour."}
        found, text = self.check(self.made, self.facts(row))
        self.assertEqual(found, [])
        self.assertEqual(text.count("Do not change them: hold this and ask"), 1)

    def test_a_badly_laid_out_answer_is_refused_not_a_crash(self):
        for bad in ([], {}, {"claims": "all fine"}, self.facts(claims=[{"line": NEVER}]), self.facts(claims=[{"line": 3, "verdict": "supported"}]),
                    self.facts(answers_title={"question": "q", "answer": "maybe", "why": "w"}), self.facts(misleading=None)):
            self.assertTrue(self.check(self.made, bad)[0], bad)


class TestTheColdRead(ReaderCase):
    ROW = {"line": HOURS, "kind": "name", "why": "Who is Pell Mill?", "rewrite": "Our dough ferments for 24 hours, longer than the shop next door."}

    def test_a_sound_reading_passes_and_nothing_unclear_is_an_answer(self):
        made = self.prepare(readers.COLD)[0]
        self.assertIn("Who is Pell Mill?", self.check(made, self.cold(self.ROW))[1])
        self.assertIn("Nothing tripped them", self.check(made, self.cold())[1])

    def test_what_is_refused(self):
        made = self.prepare(readers.COLD)[0]
        for change, words in (({"line": "Not in there at all"}, "does not say"), ({"line": ""}, "does not say"), ({"kind": "boring"}, "not a kind"),
                              ({"rewrite": ""}, "or one question"), ({"rewrite": "It takes 90 hours."}, "states 90 hours")):
            self.refused(made, self.cold(dict(self.ROW, **change)), words)
        self.refused(made, self.cold(ending={"pays_off": "no", "why": "It stops."}), "kind `ending`")
        self.assertEqual(self.check(made, self.cold(dict(self.ROW, line="", kind="stakes", rewrite="Bread you can eat.")))[0], [])


class TestStaleAndHonest(ReaderCase):
    def test_a_changed_piece_makes_the_reading_stale(self):
        made = self.prepare()[0]
        self.script.write_text(SCRIPT.replace("24 hours", "18 hours"), encoding="utf-8")
        with self.assertRaisesRegex(StudioError, "have changed"):
            self.check(made, self.facts())

    def test_a_saved_reading_says_so_when_the_words_change_and_a_writers_note_changes_nothing(self):
        self.check(self.prepare()[0], self.facts())
        self.script.write_text(SCRIPT.replace("Another note", "A different note"), encoding="utf-8")
        self.assertTrue(readers.readings(self.brand, script="Studio/dense.md")[0]["current"])
        self.script.write_text(SCRIPT.replace("24 hours", "18 hours"), encoding="utf-8")
        row = readers.readings(self.brand, script="Studio/dense.md")[0]
        self.assertEqual((row["current"], row["still_there"]), (False, [NEVER]))

    def test_the_same_ai_is_never_called_independent(self):
        made = self.prepare()[0]
        for who, words in readers.READ_BY.items():
            text = self.check(made, self.facts(), who)[1]
            self.assertIn(words, text)
            self.assertEqual("not an independent reading" in text, who == "same-chat")
            self.assertEqual(text.count("independent"), 1 if who == "same-chat" else 0)
        with self.assertRaises(StudioError):
            self.check(made, self.facts(), "somebody")

    def test_a_reading_is_never_evidence_and_another_brand_cannot_use_it(self):
        made = self.prepare()[0]
        self.check(made, self.facts())
        self.assertFalse([p for p in readers.places(self.brand)[0] if "readings" in p["place"]])
        other = brands.create("stride-physio", "Stride Physio", BAKERY)
        for ask in (lambda: readers.prepare(other, readers.FACTS, script=str(self.script)),
                    lambda: readers.check(other, made["name"], "x", "helper"),
                    lambda: readers.check(other, "../maple-and-main", "x", "helper")):
            with self.assertRaises(StudioError):
                ask()

    def test_the_commands_run_from_end_to_end(self):
        def run(*args):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli_feedback([args[0], "--brand", self.brand.id, *args[1:]])
            return code, out.getvalue()
        code, out = run("prepare", "--script", "Studio/dense.md", "--reader", "fact-checker")
        self.assertEqual(code, 0, out)
        name = out.split()[1]
        self.assertIn("No second reader", run("readings", "--script", "Studio/dense.md")[1])
        self.assertIn("--read-by", run("check", "--packet", name, "--review", self.file(self.facts()))[1])
        self.assertEqual(run("check", "--packet", name, "--review", self.file(self.facts(claims=[])), "--read-by", "helper")[0], 1)
        self.assertEqual(run("check", "--packet", name, "--review", self.file(self.facts()), "--read-by", "same-chat")[0], 0)
        self.assertIn("same as when it was read", run("readings", "--script", "Studio/dense.md")[1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
