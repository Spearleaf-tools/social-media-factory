"""The private library of sources, and feedback on a script that quotes it.

    python -m unittest tests.test_expert_library -v

Every source, name and script here is made up.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import sqlite3
import unittest
from pathlib import Path
from unittest import mock

from smf import brands
from smf.research import video_miner
from smf.studio import craft_library as library
from smf.studio import feedback, grounding, topics
from smf.studio.files import StudioError
from smf.studio.library_cli import cli_feedback, cli_library
from tests.test_brands import BAKERY, CLINIC, BrandCase

SCRIPT = ("Hi, I'm Ava and today I want to talk about bread. A dense loaf is rarely the flour. It is the proof. "
          "Leave it 18 hours.\n")
TALK = ("People decide whether to stay before you have finished saying hello. Put the hook in the first line and let "
        "your name wait until somebody cares who is talking. In my own test 73% of listeners left during a greeting.")


class LibraryCase(BrandCase):
    def setUp(self):
        super().setUp()
        self.brand = brands.create("maple-and-main", "Maple & Main Bakery", BAKERY)
        self.dir = Path(self.tmp.name)
        self.script = Path(self.brand.home) / "dense loaf.md"
        self.script.write_text(SCRIPT, encoding="utf-8")

    def file(self, name, text):
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def outside(self, rows=(("Rowan Pell", "Openings that work\nmore", "https://example.com/1", TALK),
                            ("Rowan Pell", "No words", "https://example.com/2", None))):
        path = self.dir / "old é library.db"
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE videos (id INTEGER PRIMARY KEY, creator TEXT, caption TEXT, url TEXT, transcript TEXT)")
        con.executemany("INSERT INTO videos (creator, caption, url, transcript) VALUES (?,?,?,?)", rows)
        con.commit()
        con.close()
        return path

    def packet(self, *lenses, **more):
        return feedback.prepare(self.brand, str(self.script), lenses or ("hook",), **more)

    def review(self, **changes):
        good = {"verdict": "The point is strong and it arrives late.",
                "keep": [{"line": "A dense loaf is rarely the flour.", "why": "It raises one question.", "quotes": []}],
                "changes": [{"line": "Hi, I'm Ava and today I want to talk about bread.", "why": "A greeting stands in front.",
                             "change": "Start with the loaf.", "quotes": []}],
                "rewrites": ["Dense loaf? Do not blame the flour."], "question": "What do customers ask you first?"}
        return dict(good, **changes)

    def quoting(self, words, passage="P1"):
        row = dict(self.review()["changes"][0], quotes=[{"passage": passage, "words": words}])
        return self.review(changes=[row])

    def check(self, packet, review):
        return feedback.check(self.brand, packet["name"], self.file("review.json", json.dumps(review)))

    def run_cli(self, func, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = func(list(args))
        return code, out.getvalue()


class TestEmptyLibrary(LibraryCase):
    def test_searching_and_listing_say_it_is_empty(self):
        self.assertEqual(library.search("hook"), [])
        self.assertIn("empty", self.run_cli(cli_library, "list")[1])

    def test_feedback_works_and_says_it_rests_on_the_playbooks(self):
        packet = self.packet("hook", "call-to-action")
        self.assertEqual(packet["passages"], [])
        self.assertIn("NOTHING IN THE LIBRARY FITS", feedback.packet_text(packet))
        found, text = self.check(packet, self.review())
        self.assertEqual(found, [])
        self.assertIn(feedback.PLAYBOOKS_ONLY, text)

    def test_every_lens_is_whole_and_names_playbooks_that_exist(self):
        self.assertEqual(len(feedback.lenses()), 11)
        for lens in feedback.lenses():
            self.assertTrue(lens["checks"] and lens["rewrite"] and lens["search"] and lens["playbooks"], lens["name"])
            for book in lens["playbooks"]:
                self.assertTrue((Path(feedback.__file__).parents[2] / book.split(",")[0]).is_file(), book)

    def test_the_skills_and_the_list_of_lenses_name_the_same_ones(self):
        skills = Path(feedback.__file__).parents[2] / ".claude" / "skills"
        text = "".join((skills / name / "SKILL.md").read_text(encoding="utf-8") for name in ("coach", "script-feedback"))
        for lens in feedback.lenses():
            self.assertIn("`%s`" % lens["name"], text, "no skill says when to use this lens")
        for named in set(re.findall(r'--lens "([a-z ]+)"', text)):
            feedback._choose([named])                                              # an unknown lens is refused here

    def test_a_plan_saved_as_text_is_looked_at_like_any_piece_for_a_bakery_and_a_clinic_alike(self):
        clinic = brands.create("stride-physio", "Stride Physio", CLINIC)
        for brand, words in ((self.brand, "1. Why a loaf comes out flat\n2. The same dough, one hour apart\n"),
                             (clinic, "1. Knee pain on stairs\n2. Three ways people take the stairs\n")):
            plan = self.file("plan for %s.txt" % brand.id, words)
            packet = feedback.prepare(brand, plan, ("plan", "results"))
            self.assertEqual([l["name"] for l in packet["lenses"]], ["plan", "results"])
            self.assertIn("playbooks/topics-and-pillars.md, section 8", feedback.packet_text(packet))
            review = {"verdict": "Two real questions.", "keep": [{"line": words.splitlines()[0], "why": "A customer asks it.", "quotes": []}],
                      "changes": [], "rewrites": [], "question": "Which one do customers ask most?"}
            found, text = feedback.check(brand, packet["name"], self.file("review.json", json.dumps(review)))
            self.assertEqual(found, [])
            self.assertIn(feedback.PLAYBOOKS_ONLY, text)                           # no library: it says what it rests on


class TestAddingAndSearching(LibraryCase):
    def test_a_text_file_is_kept_and_found(self):
        library.add_file(self.file("first lines.txt", TALK), by="Rowan Pell")
        hit = library.search("listener greeting")[0]                 # "listeners" in the source
        self.assertEqual((hit["title"], hit["by"]), ("first lines", "Rowan Pell"))
        self.assertIn("73% of listeners", hit["text"])
        self.assertEqual(library.search("greeting", by="rowan"), [hit])
        with self.assertRaises(StudioError):
            library.search("greeting", by="Someone Else")

    def test_punctuation_in_a_search_is_only_punctuation(self):
        library.add_text("Talk", TALK)
        self.assertTrue(library.search('hook" OR (body: *'))
        with self.assertRaises(StudioError):
            library.search("?!")

    def test_the_same_words_twice_an_empty_file_and_a_picture_are_refused(self):
        library.add_text("Talk", TALK)
        for path in (self.file("again.md", TALK + "\n"), self.file("blank.txt", " \n"), self.file("loaf.jpg", "x"),
                     str(self.dir / "missing.txt")):
            with self.assertRaises(StudioError):
                library.add_file(path)
        self.assertEqual(len(library.own_sources()), 1)

    def test_two_sources_with_one_title_are_both_kept(self):
        library.add_text("Talk", TALK)
        library.add_text("Talk", "Something else entirely.")
        self.assertEqual(len(library.own_sources()), 2)

    def test_rolling_captions_become_one_clean_sentence(self):
        vtt = ("WEBVTT\n\n00:00.000 --> 00:02.000\nshow the loaf\n\n00:02.000 --> 00:02.010\nshow the loaf\n\n"
               "00:02.010 --> 00:04.000 align:start\nshow the loaf\nbefore<00:03.000><c> you &amp; I speak</c>\n")
        self.assertEqual(library.add_file(self.file("a.vtt", vtt))["text"], "show the loaf before you & I speak")

    def test_a_long_source_does_not_fill_the_answer(self):
        library.add_text("Long", " ".join("hook number %d" % i for i in range(900)))
        library.add_text("Short", "One hook.")
        self.assertEqual(sorted(h["title"] for h in library.search("hook")), ["Long", "Long", "Short"])

    def test_a_video_link_uses_the_free_transcript_road(self):
        with mock.patch.object(video_miner, "download", return_value=("v.mp4", {"title": "A talk", "channel": "Rowan Pell"})), \
                mock.patch.object(video_miner, "probe", return_value={"has_audio": True}), \
                mock.patch.object(video_miner, "transcribe", return_value={"segments": [{"text": "Show the loaf."}]}):
            kept = library.add_link("https://example.com/v")
        self.assertEqual(kept, {"title": "A talk", "by": "Rowan Pell", "link": "https://example.com/v", "text": "Show the loaf."})
        with mock.patch.object(video_miner, "download", side_effect=video_miner.MinerError("It is private.")):
            with self.assertRaisesRegex(StudioError, "private"):
                library.add_link("https://example.com/p")

    def test_the_library_is_not_a_brand_and_git_never_sees_it(self):
        library.add_text("Talk", TALK)
        self.assertEqual(brands.list_brands(), ["maple-and-main"])
        ignored = (Path(library.__file__).parents[2] / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("Client/*", ignored)
        self.assertFalse([ln for ln in ignored if ln.startswith("!") and library.FOLDER in ln[1:].split("/")])


class TestOutsideLibrary(LibraryCase):
    def test_it_is_searched_where_it_is_and_never_changed(self):
        path = self.outside()
        before, beside = hashlib.sha256(path.read_bytes()).digest(), sorted(os.listdir(self.dir))
        self.assertEqual(library.connect(str(path)), 1)              # the source with no words does not count
        self.assertEqual(library.search("greeting")[0]["title"], "Openings that work")
        con = library._open_outside(str(path))
        with self.assertRaises(sqlite3.OperationalError):
            con.execute("DELETE FROM videos")
        con.close()
        self.assertEqual(hashlib.sha256(path.read_bytes()).digest(), before)
        self.assertEqual(sorted(os.listdir(self.dir)), beside)
        self.assertEqual(os.listdir(library.home()), ["settings.json"])       # no copy, no saved index

    def test_a_library_that_has_gone_missing_stops_the_search_and_is_not_created(self):
        path = self.outside()
        library.add_text("Talk", "A hook of our own.")
        library.connect(str(path))
        path.unlink()
        for ask in (lambda: library.search("hook"), self.packet):
            with self.assertRaisesRegex(StudioError, "not where it was"):
                ask()
        self.assertFalse(path.exists())
        library.disconnect()
        self.assertEqual(len(library.search("hook")), 1)

    def test_a_file_that_is_not_a_library_is_not_connected(self):
        other = self.dir / "other.db"
        con = sqlite3.connect(other)
        con.execute("CREATE TABLE loaves (name TEXT)")
        con.commit()
        con.close()
        for path in (str(other), self.file("notes.db", "just words, not a database"), str(self.dir / "none.db"),
                     str(self.outside(rows=[("a", "b", "c", "")]))):
            with self.assertRaises(StudioError):
                library.connect(path)
        self.assertEqual(library.connected(), "")


class TestTheReviewIsChecked(LibraryCase):
    def setUp(self):
        super().setUp()
        library.add_text("First lines", TALK, by="Rowan Pell")
        self.made = self.packet()

    def refused(self, review, words):
        found, text = self.check(self.made, review)
        self.assertEqual(text, "")
        self.assertTrue([f for f in found if words in f], found)
        self.assertFalse(os.path.exists(library.home("Feedback", self.brand.id, self.made["name"], "review.md")))

    def test_a_real_quote_passes_and_is_credited(self):
        found, text = self.check(self.made, self.quoting("Put the hook in the  FIRST line"))
        self.assertEqual(found, [])
        self.assertIn('"First lines", Rowan Pell', text)
        self.assertNotIn(feedback.PLAYBOOKS_ONLY, text)

    def test_an_invented_quote_is_refused(self):
        self.refused(self.quoting("Always open with a question"), "P1 does not say")
        self.refused(self.quoting("Put the hook ... somebody cares"), "P1 does not say")
        self.refused(self.quoting("Put the hook in the fir"), "P1 does not say")        # half a word
        self.refused(self.quoting("the hook"), "too short")
        self.refused(self.quoting("Put the hook in the first line", "P9"), "no passage P9")

    def test_an_invented_quote_hidden_in_the_prose_is_refused(self):
        self.refused(self.review(verdict="As they say, “a greeting is a closed door” to everyone."), "in quote marks")

    def test_a_sources_wording_is_never_handed_over_as_the_persons_own(self):
        self.refused(self.review(rewrites=["Let your name wait until somebody cares, baker."]), "own wording")

    def test_a_line_the_script_does_not_have_is_refused(self):
        self.refused(self.review(keep=[{"line": "Our bread is famous.", "why": "Bold."}]), "The script does not say")

    def test_a_number_from_the_library_cannot_enter_a_rewrite(self):
        self.refused(self.review(rewrites=["73% of dense loaves are not the flour."]), "73%")
        self.refused(self.review(rewrites=["18% of loaves come out dense."]), "18%")     # the script has 18 hours, not 18%
        self.assertEqual(self.check(self.made, self.review(rewrites=["Dense loaf? Give it 18 hours."]))[0], [])

    def test_a_review_that_looked_at_nothing_or_is_misshapen_is_refused(self):
        self.refused(self.review(keep=[], changes=[]), "has not looked")
        self.refused(self.review(verdict=""), "no verdict")
        self.refused(self.review(rewrites="one"), "rewrites")
        self.refused([], "not laid out")

    def test_the_script_is_untouched_and_a_changed_one_needs_a_new_packet(self):
        self.check(self.made, self.review())
        self.assertEqual(self.script.read_text(encoding="utf-8"), SCRIPT)
        self.script.write_text(SCRIPT + "More.", encoding="utf-8")
        with self.assertRaisesRegex(StudioError, "has changed"):
            self.check(self.made, self.review())

    def test_another_brands_script_an_unknown_lens_and_a_stray_packet_are_refused(self):
        other = brands.create("stride-physio", "Stride Physio", BAKERY)
        for ask in (lambda: feedback.prepare(other, str(self.script), ["hook"]), lambda: self.packet("vibes"),
                    lambda: feedback.check(other, self.made["name"], "x"),
                    lambda: feedback.check(self.brand, "../maple-and-main/" + self.made["name"], "x")):
            with self.assertRaises(StudioError):
                ask()

    def test_the_commands_run_from_end_to_end(self):
        code, out = self.run_cli(cli_feedback, "prepare", "--brand", self.brand.id, "--script", "dense loaf.md", "--lens", "ending")
        self.assertEqual(code, 0, out)
        name = out.split()[1]
        bad = self.file("r.json", json.dumps(self.quoting("Never ever say hello first")))
        self.assertEqual(self.run_cli(cli_feedback, "check", "--brand", self.brand.id, "--packet", name, "--review", bad)[0], 1)
        good = self.file("r.json", json.dumps(self.review()))
        self.assertEqual(self.run_cli(cli_feedback, "check", "--brand", self.brand.id, "--packet", name, "--review", good)[0], 0)
        code, out = self.run_cli(cli_library, "search", "hook")
        self.assertEqual((code, "1 found." in out), (0, True))


class TestTheLibraryIsNeverEvidence(LibraryCase):
    def test_nothing_in_it_backs_a_claim(self):
        library.add_text("First lines", TALK)
        library.connect(str(self.outside()))
        found, _text = self.check(self.packet(), self.quoting("Put the hook in the first line"))
        self.assertEqual(found, [])
        in_brand = [p for p in Path(self.brand.home).rglob("*") if p.is_file() and b"finished saying hello" in p.read_bytes()]
        self.assertEqual(in_brand, [])
        self.assertFalse([e for e in grounding.build_corpus(self.brand).items if e.value == 73])
        report = grounding.ground_draft("73% of listeners left during a greeting.", self.brand)
        self.assertEqual((report["ok"], report["ungrounded"]), (False, ["73"]))
        for ref in ("../_library/Sources/first-lines.txt", library.home("Sources", "first-lines.txt"),
                    "C:\\Kit\\Client\\_library\\Sources\\first-lines.txt"):
            self.assertFalse(topics.resolve_source_ref(self.brand, ref)["ok"], ref)


if __name__ == "__main__":
    unittest.main(verbosity=2)
