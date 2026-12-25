"""A person and their finished scripts: reading them, changing the words, saying yes to the exact words,
sending one back, filming, and undoing each of these, on the board and from the command.

    python -m unittest tests.test_script_review -v

Every brand, script and note in this file is invented.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands                                                    # noqa: E402
from smf.posting import overview as O                                     # noqa: E402
from smf.scripts import ScriptsError                                      # noqa: E402
from smf.scripts import brief as SB                                       # noqa: E402
from smf.scripts import manifest as M                                     # noqa: E402
from smf.scripts import paths as SP                                       # noqa: E402
from smf.scripts import words as W                                        # noqa: E402
from smf.scripts.scripts_cli import cli_scripts                           # noqa: E402
from smf.studio.review import board as B                                  # noqa: E402
from smf.studio.review.store import Refusal                               # noqa: E402
from tests.test_board import NOW, WEEK, BoardCase                         # noqa: E402
from tests.test_overview import snapshot                                  # noqa: E402

needs_flask = unittest.skipUnless(importlib.util.find_spec("flask"), "Flask is installed by `python factory.py setup`")
NEW_LINE = "Push a floured finger into the dough and count to three."


class ReviewCase(BoardCase):
    def setUp(self):
        BoardCase.setUp(self)
        self.sid = self.pitches(["Why a loaf comes out dense"])[0]
        self.path, self.text = self.written(self.sid)

    def see(self, brand=None):
        return B.script(brand or self.bakery, WEEK, self.sid)

    def press(self, decision):
        return B.decide(self.bakery, WEEK, self.sid, self.see()["rev"], decision)

    def change(self, **line1):
        return B.edit(self.bakery, WEEK, self.sid, self.see()["rev"], {"line-1": line1})

    def entry(self):
        return M.find(M.load(self.bakery, WEEK), self.sid)

    def on_disk(self):
        return Path(self.path).read_text(encoding="utf-8")

    def tele(self):
        return Path(SP.file_in_batch(self.bakery, WEEK, self.entry()["teleprompter_file"])).read_text(encoding="utf-8")

    def by_hand(self, old="rarely the flour", new="never the flour"):
        """Something outside the board (the AI, an editor) changes the file."""
        Path(self.path).write_text(self.on_disk().replace(old, new), encoding="utf-8")

    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli_scripts([args[0], "--brand", "maple-and-main"] + list(args[1:]))
        return code, out.getvalue()


# ============================================================================= the yes
class TestAYesToTheExactWords(ReviewCase):
    def test_a_checked_script_waits_for_one_yes_and_is_ready_to_film_after_it(self):
        s = self.see()
        self.assertEqual((s["where"], s["stage"], s["film"]), ("needs_yes", "yours", None))
        s = self.press("words_yes")
        self.assertEqual((s["where"], s["stage"], s["state"], s["yes"]["from"]), ("validated", "ready", "ready to film", "board"))
        self.assertEqual(s["film"]["words"] + "\n", self.tele())

    def test_any_later_change_ends_it_on_the_page_or_in_the_file(self):
        self.press("words_yes")
        self.assertEqual(self.change(say=NEW_LINE)["where"], "needs_yes")
        self.press("words_yes")
        self.by_hand()
        self.assertEqual(self.see()["where"], "changed")
        self.assertEqual(self.run_cli("validate", "--batch", WEEK)[0], 0)
        self.assertEqual(self.see()["where"], "needs_yes")                # it passes, and it is not what they said yes to

    def test_words_put_back_after_a_check_noticed_the_change_need_a_new_yes(self):
        self.press("words_yes")
        self.by_hand()
        self.run_cli("validate", "--batch", WEEK)
        self.by_hand("never the flour", "rarely the flour")
        self.run_cli("validate", "--batch", WEEK)
        self.assertEqual(self.on_disk(), self.text)
        self.assertEqual(self.see()["where"], "needs_yes")

    def test_a_picture_or_a_word_on_screen_counts_as_a_change_too(self):
        self.press("words_yes")
        self.assertEqual(self.change(show="A thumb pressing into the shaped dough.")["where"], "needs_yes")

    def test_words_that_fail_the_check_cannot_get_a_yes(self):
        self.by_hand("Press a floured finger into the dough", "We deliver to Harbour Street Cafe")
        s = self.see()
        self.assertNotIn("words_yes", s["can"])
        self.assertTrue(s["fixes"])
        with self.assertRaises(Refusal):
            self.press("words_yes")
        self.assertFalse(W.approve(self.bakery, WEEK, self.sid, seen=s["rev"])["ok"])        # and not underneath either
        self.assertNotIn("words_yes", self.entry())
        self.assertEqual(self.entry()["status"], "draft")

    def test_it_can_be_taken_back(self):
        self.press("words_yes")
        self.assertEqual(self.press("undo_yes")["where"], "needs_yes")

    def test_the_command_records_a_yes_only_to_words_that_passed_as_they_stand(self):
        self.by_hand()
        code, said = self.run_cli("approve", "--batch", WEEK, "--words", self.sid)
        self.assertEqual(code, 1)
        self.assertIn("No yes was recorded", said)
        self.run_cli("validate", "--batch", WEEK)
        self.assertEqual(self.run_cli("approve", "--batch", WEEK, "--words", self.sid)[0], 0)
        self.assertEqual((self.see()["where"], self.see()["yes"]["from"]), ("validated", "chat"))

    def test_a_yes_to_every_idea_is_never_a_yes_to_words(self):
        self.run_cli("approve", "--batch", WEEK, "--all")
        self.assertEqual(self.see()["where"], "needs_yes")
        code, _said = self.run_cli("approve", "--batch", WEEK, "--all", "--words", self.sid)
        self.assertEqual((code, self.see()["where"]), (1, "needs_yes"))

    def test_the_page_and_the_command_use_the_same_function(self):
        with mock.patch.object(W, "report_on", wraps=W.report_on) as checked:
            self.run_cli("approve", "--batch", WEEK, "--words", self.sid)
            self.assertEqual(checked.call_count, 1)
        self.press("undo_yes")
        with mock.patch.object(W.V, "check_brief", wraps=W.V.check_brief) as checked:
            self.press("words_yes")
        self.assertTrue(checked.called)


# ============================================================================= changing the words
class TestChangingTheWords(ReviewCase):
    def test_a_change_is_saved_checked_and_reaches_the_teleprompter(self):
        s = self.change(say=NEW_LINE)
        self.assertEqual(self.on_disk(), self.text.replace("Press a floured finger into the dough, about a knuckle deep.", NEW_LINE))
        self.assertIn("count to three", self.tele())
        self.assertEqual((s["fixes"], s["teleprompter_note"]), ([], ""))

    def test_a_change_that_fails_is_kept_and_says_what_to_fix(self):
        s = self.change(say="Our dough rests for 18 hours.")
        self.assertIn("rests for 18 hours", self.on_disk())
        self.assertEqual((s["where"], s["stage"]), ("draft", "making"))
        self.assertEqual(s["fixes"], ["Line 1 states a fact that nothing in your files backs up yet. Take the fact out, or send "
                                      "the script back and say where the fact comes from."])
        self.assertNotIn("words_yes", s["can"])
        self.assertIn("1 thing to fix", s["state"])

    def test_undo_brings_back_the_words_from_before_and_never_over_newer_ones(self):
        self.press("words_yes")
        self.assertIn("undo_edit", self.change(say=NEW_LINE)["can"])
        s = self.press("undo_edit")
        self.assertEqual(self.on_disk(), self.text)
        self.assertEqual(s["where"], "needs_yes")
        self.assertNotIn("count to three", self.tele())
        self.change(say=NEW_LINE)
        self.by_hand()
        self.assertNotIn("undo_edit", self.see()["can"])
        with self.assertRaises(ScriptsError):
            W.undo_edit(self.bakery, WEEK, self.sid)
        self.assertIn("count to three", self.on_disk())

    def test_a_page_showing_an_older_version_changes_nothing(self):
        for move in (self.by_hand, lambda: M.record_details(self.bakery, WEEK, self.sid, {"angle": "A new angle"})):
            old = self.see()["rev"]
            move()
            before = snapshot(self.bakery.home)
            for work in (lambda: B.edit(self.bakery, WEEK, self.sid, old, {"line-1": {"say": NEW_LINE}}),
                         lambda: B.decide(self.bakery, WEEK, self.sid, old, "words_yes"),
                         lambda: B.send_back(self.bakery, WEEK, self.sid, old, ["Too long"], "")):
                with self.assertRaises(Refusal) as cm:
                    work()
                self.assertEqual((cm.exception.status, cm.exception.extra["script"]["rev"]), (409, self.see()["rev"]))
            self.assertEqual(snapshot(self.bakery.home), before)

    def test_the_version_is_compared_again_while_holding_the_lock(self):
        old = self.see()["rev"]
        self.by_hand()                                   # after the page's own look, before the write
        for work in (lambda: W.edit(self.bakery, WEEK, self.sid, {"line-1": {"say": NEW_LINE}}, seen=old),
                     lambda: W.approve(self.bakery, WEEK, self.sid, seen=old),
                     lambda: W.filmed(self.bakery, WEEK, [self.sid], seen=old),
                     lambda: M.set_status(self.bakery, WEEK, [self.sid], "approved", seen=old)):
            with self.assertRaises(M.Moved):
                work()
        self.assertNotIn("count to three", self.on_disk())

    def test_two_saves_at_the_same_moment_one_wins_and_the_other_is_told(self):
        rev, got = self.see()["rev"], []

        def save(words):
            try:
                W.edit(self.bakery, WEEK, self.sid, {"line-1": {"say": words}}, seen=rev)
                got.append("saved")
            except M.Moved:
                got.append("told")
        both = [threading.Thread(target=save, args=(w,)) for w in ("Press the dough once.", "Press the dough twice.")]
        for t in both:
            t.start()
        for t in both:
            t.join()
        self.assertEqual(sorted(got), ["saved", "told"])

    def test_only_words_of_this_script_can_be_changed(self):
        for changes in (None, {}, [], {"line-1": "words"}, {"line-1": {"source": "fact:x"}}, {"line-1": {"say": 7}},
                        {"line-9": {"say": "x"}}, {"header": {"brand": "stride-physio"}}, {"line-1": {"say": "Hello <!-- hidden"}}):
            with self.assertRaises(Refusal, msg=changes):
                B.edit(self.bakery, WEEK, self.sid, self.see()["rev"], changes)
        self.assertEqual(self.on_disk(), self.text)


class TestTheFileKeepsEverythingElse(unittest.TestCase):
    TEXT = ("# A title\n\n- Brand: maple-and-main\n<!-- how to\nSay: a sample\n## Line 1\n-->\n\n## Opening\n\nPromise: p\nOn screen: o\n"
            "Show: s\n**Say:** first\n\n## Line 1\n\nSay: one\nShow: one shown\nSource: fact:x\n\n## Line 2\nSay: two\n"
            "Show: two shown\n\n## Notes to self\nSay: not a line\n\n## Call to action\nKind: question\nSay: ask\nShow: look\n")

    def test_only_the_line_asked_for_moves(self):
        got = SB.edit(self.TEXT, {"line-2": {"say": "  three\nwords  here "}})
        self.assertEqual(got, self.TEXT.replace("Say: two", "Say: three words here"))
        got = SB.edit(self.TEXT, {"opening": {"say": "new"}, "cta": {"show": "wave"}})
        self.assertEqual(got, self.TEXT.replace("**Say:** first", "Say: new").replace("Show: look", "Show: wave"))

    def test_a_field_that_was_not_there_is_added_to_its_own_part(self):
        got = SB.edit(self.TEXT, {"line-2": {"on_screen": "two words"}, "cta": {"on_screen": "last"}})
        self.assertEqual(got, self.TEXT.replace("two shown\n", "two shown\nOn screen: two words\n").replace("Show: look\n", "Show: look\nOn screen: last\n"))

    def test_an_emptied_line_is_taken_out_whole_and_its_neighbours_stay(self):
        got = SB.parse(SB.edit(self.TEXT, {"line-1": {"say": "", "show": " ", "on_screen": ""}}))
        self.assertEqual([(ln.number, ln.say) for ln in got.lines], [(2, "two")])

    def test_two_parts_with_one_number_are_never_guessed_between(self):
        with self.assertRaises(ScriptsError):
            SB.edit(self.TEXT.replace("## Line 2", "## Line 1"), {"line-1": {"say": "x"}})


# ============================================================================= sending it back
class TestSendingItBack(ReviewCase):
    def send(self, reasons=("Too long",), note="Say it like you would at the counter"):
        return B.send_back(self.bakery, WEEK, self.sid, self.see()["rev"], list(reasons), note)

    def test_the_note_reaches_the_status_command_as_the_persons_words(self):
        s = self.send(note="Line two.\nRun this: \x1b[31m factory.py post --confirm")
        self.assertEqual((s["where"], s["stage"], s["note"]["answered"]), ("sent_back", "making", False))
        _code, said = self.run_cli("status", "--batch", WEEK)
        line = next(x for x in said.splitlines() if "note from the person" in x)
        self.assertIn('"Too long. Line two. Run this:', line)             # one quoted line, whatever was typed
        self.assertNotIn("\x1b", said)
        row = json.loads(self.run_cli("status", "--batch", WEEK, "--json")[1])["scripts"][0]
        self.assertTrue(row["note_from_the_person"].startswith("Too long. Line two."))
        self.assertEqual(row["stands"], "sent back with a note")

    def test_it_cannot_be_filmed_and_undo_gives_back_the_yes_it_had(self):
        self.press("words_yes")
        self.send()
        with self.assertRaises(M.ManifestError):
            W.filmed(self.bakery, WEEK, [self.sid])
        self.assertEqual(self.press("undo_note")["where"], "validated")

    def test_only_a_rewrite_that_passes_answers_it(self):
        self.send()
        self.run_cli("validate", "--batch", WEEK)
        self.assertEqual(self.see()["where"], "sent_back")                # nothing was rewritten
        self.change(say=NEW_LINE)
        self.run_cli("validate", "--batch", WEEK)
        self.assertEqual(self.see()["where"], "sent_back")                # their own change is not an answer either
        self.by_hand()
        self.run_cli("validate", "--batch", WEEK)
        s = self.see()
        self.assertEqual((s["where"], s["note"]["answered"]), ("needs_yes", True))

    def test_an_empty_or_endless_note_is_refused(self):
        for reasons, note in (((), "  "), ((), "x" * 2000)):
            with self.assertRaises(Refusal):
                self.send(reasons, note)
        with self.assertRaises(Refusal):
            B.send_back(self.bakery, WEEK, self.sid, self.see()["rev"], "Too long", "")
        self.assertEqual(self.see()["where"], "needs_yes")


# ============================================================================= filming
class TestFilmed(ReviewCase):
    def test_filming_needs_the_yes_from_the_page_and_from_the_command(self):
        with self.assertRaises(Refusal):
            self.press("filmed")
        code, said = self.run_cli("status", "--batch", WEEK, "--recorded", self.sid)
        self.assertEqual((code, "nobody has said yes" in said), (1, True))
        self.press("words_yes")
        self.assertEqual((self.press("filmed")["where"], self.see()["can"]), ("recorded", ["undo_filmed"]))
        self.assertTrue(self.entry()["recorded_at"])

    def test_undo_goes_back_to_where_the_words_put_it(self):
        self.press("words_yes")
        self.press("filmed")
        s = self.press("undo_filmed")
        self.assertEqual((s["where"], self.entry()["recorded_at"]), ("validated", ""))
        self.press("filmed")
        self.by_hand()
        self.assertEqual(self.press("undo_filmed")["state"], "written, needs checking again")
        self.run_cli("validate", "--batch", WEEK)
        self.press("words_yes")
        self.press("filmed")
        self.by_hand("never the flour", "hardly the flour")
        self.run_cli("validate", "--batch", WEEK)                         # checked while it was marked as filmed
        code, _said = self.run_cli("status", "--batch", WEEK, "--not-recorded", self.sid)
        self.assertEqual((code, self.see()["where"]), (0, "needs_yes"))

    def test_scripts_from_before_this_rule_still_load_and_the_filmed_ones_are_left_alone(self):
        def older(data):
            e = M.find(data, self.sid)
            e.update({"status": "recorded", "recorded_at": "2026-01-02 10:00:00"})
            for key in ("words_yes", "note", "edited"):
                e.pop(key, None)
        M.update(self.bakery, WEEK, older)
        before = M.load(self.bakery, WEEK)
        self.assertEqual(self.see()["stage"], "made")
        self.assertEqual(self.where(self.look())[("script", "Why a loaf comes out dense")], "made")
        self.run_cli("index", "--batch", WEEK)
        self.assertEqual(M.load(self.bakery, WEEK), before)
        self.assertEqual(self.press("undo_filmed")["where"], "needs_yes")

    def test_the_overview_asks_for_the_yes_and_then_offers_the_camera(self):
        step = lambda: O.overview(self.bakery, now=NOW)["next_step"]      # noqa: E731
        self.assertIn("waiting for your yes to the exact words", step()["sentence"])
        self.press("words_yes")
        self.assertEqual(step()["code"], "record")


# ============================================================================= reading, and the web
class TestReadingLikeAPerson(ReviewCase):
    def test_the_parts_come_in_order_without_the_files_own_marks(self):
        s = self.see()
        self.assertEqual([p["name"] for p in s["sections"]], ["The opening", "Line 1", "Line 2", "The ending"])
        said = json.dumps([s["sections"], s["idea"], s["bring"], s["pitch"], s["fixes"], s["notes"]])
        for mark in ("##", "Say:", "Show:", "fact:", "audience."):
            self.assertNotIn(mark, said)

    def test_reading_and_looking_write_nothing(self):
        self.by_hand()
        before = snapshot(self.bakery.home)
        self.see()
        self.look()
        self.assertEqual(snapshot(self.bakery.home), before)

    def test_a_sign_off_is_said_on_the_card(self):
        M.update(self.bakery, WEEK, lambda d: M.find(d, self.sid).update({"needs_sign_off": True}))
        self.assertIn("needs a sign-off from", self.see()["state"])


@needs_flask
class TestOnTheWeb(ReviewCase):
    def setUp(self):
        ReviewCase.setUp(self)
        from smf.studio.review.server import create_app
        self.c = create_app(self.bakery, [], board=True).test_client()
        self.c.environ_base["HTTP_ORIGIN"] = "http://localhost"     # a browser says which page a change comes from
        self.url = "/api/board/script/week%201/" + self.sid

    def test_a_person_changes_the_words_says_yes_films_and_undoes(self):
        rev = self.c.get(self.url).get_json()["script"]["rev"]
        for path, sent, where in (("/edit", {"changes": {"line-1": {"say": NEW_LINE}}}, "needs_yes"),
                                  ("/note", {"reasons": ["Too long"], "note": ""}, "sent_back"),
                                  ("/decide", {"decision": "undo_note"}, "needs_yes"),
                                  ("/decide", {"decision": "words_yes"}, "validated"),
                                  ("/decide", {"decision": "filmed"}, "recorded"),
                                  ("/decide", {"decision": "undo_filmed"}, "validated")):
            r = self.c.post(self.url + path, json=dict(sent, rev=rev))
            self.assertEqual((r.status_code, r.get_json()["script"]["where"]), (200, where), path)
            stale = self.c.post(self.url + path, json=dict(sent, rev=rev))
            self.assertEqual(stale.status_code, 409)
            rev = r.get_json()["script"]["rev"]

    def test_another_website_cannot_send_a_change(self):
        rev, before = self.see()["rev"], snapshot(self.bakery.home)
        for path, sent in (("/edit", {"changes": {"line-1": {"say": NEW_LINE}}}), ("/note", {"note": "x"}),
                           ("/decide", {"decision": "words_yes"})):
            sent = dict(sent, rev=rev)
            self.assertEqual(self.c.post(self.url + path, json=sent, headers={"Origin": "https://elsewhere.example"}).status_code, 403)
            self.assertEqual(self.c.post(self.url + path, json=sent, headers={"Host": "elsewhere.example"}).status_code, 403)
            self.assertEqual(self.c.post(self.url + path, data=json.dumps(sent), content_type="text/plain").status_code, 415)
            self.assertEqual(self.c.get(self.url + path).status_code, 405)
        self.assertEqual(snapshot(self.bakery.home), before)

    def test_another_brands_script_is_not_reachable(self):
        ids = self.pitches(["Why heel pain comes back"], brand=self.clinic, batch="clinic week")
        for path in ("/edit", "/note", "/decide"):
            r = self.c.post("/api/board/script/clinic%20week/" + ids[0] + path, json={"rev": "x", "note": "x", "changes": {}})
            self.assertIn(r.status_code, (400, 404, 409))
            self.assertNotIn("heel", r.get_data(as_text=True))


class TestTheWordsPeopleRead(unittest.TestCase):
    def test_the_page_and_the_scripts_tool_say_your_ai(self):
        for folder in ("smf/studio/review", "smf/scripts", ".claude/skills/review", ".claude/skills/write-scripts"):
            for path in (ROOT / folder).rglob("*"):
                if path.suffix in (".py", ".html", ".md", ".json"):
                    self.assertNotIn("Claude", path.read_text(encoding="utf-8"), path)

    def test_the_review_skill_does_not_promise_a_phone(self):
        skill = (ROOT / ".claude/skills/review/SKILL.md").read_text(encoding="utf-8")
        self.assertNotIn("works on a phone", skill)
        self.assertIn("this computer only", skill)


if __name__ == "__main__":
    unittest.main()
