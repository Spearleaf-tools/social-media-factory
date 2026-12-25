"""Onboarding, a stranger's first hour (Dec 24, 2026): what two testers hit between "set this up" and the first post.

    python -m unittest tests.test_onboarding_first_hour -v
"""
import contextlib
import io
import json
import os
import re
import unittest
from pathlib import Path
from unittest import mock

from smf import brands
from smf.onboarding_page import cli, session as S, summary, to_brand, whats_next
from tests import test_onboarding_rev13 as rev13
from tests.test_onboarding import FULL, BrandCase, PageCase, needs_flask

STATIC = Path(__file__).resolve().parents[1] / "smf" / "onboarding_page" / "static"


def full(**changes):
    return dict(json.loads(json.dumps(FULL)), **changes)


class TestASmallRulesChange(BrandCase):
    RULES = {"never_claim": ["cures arthritis", "pain gone in a week"], "status": "confirmed", "tapped": True}

    def test_an_update_without_an_industry_keeps_the_brands_own(self):
        b, _ = self.build_brand()
        ans = to_brand.build(self.intake({"rules": self.RULES}), current=b.data)[1]
        brands.update(b.id, ans)
        d = brands.load(b.id).data
        self.assertEqual((d["business"]["regulated"], d["compliance"]["pack"]), ("health", "health"))
        self.assertEqual(d["compliance"]["drop_terms"], self.RULES["never_claim"])      # the change itself arrives

    def test_an_update_that_names_the_industry_still_changes_it(self):
        b, _ = self.build_brand()
        ans = to_brand.build(self.intake({"rules": dict(self.RULES, industry="none")}), current=b.data)[1]
        self.assertEqual((ans["business"]["regulated"], ans["compliance"]["pack"]), ("none", "generic"))

    def test_a_new_brand_still_gets_the_plain_defaults(self):
        ans = to_brand.build(self.intake({"rules": self.RULES}))[1]
        d = brands.create("plain-one", "Plain One", ans).data
        self.assertEqual((d["business"]["regulated"], d["compliance"]["pack"]), ("none", "generic"))
        self.assertNotIn("business", ans)                       # not said, so an existing brand's own is never reset by it


class TestTheSummaryIsHonest(BrandCase):
    STARTER = "These are the starter colours until you pick yours."

    def page(self, answers):
        b, _ = self.build_brand(answers)
        return Path(summary.build(b.id)).read_text(encoding="utf-8")

    def test_starter_colours_are_never_shown_as_the_owners(self):
        text = self.page(full(colours={"status": "skipped"}))
        self.assertIn(self.STARTER, text)
        self.assertIn(">Accent<", text)
        self.assertNotIn("The colour people remember", text)

    def test_chosen_colours_are_shown_as_before(self):
        text = self.page(full())
        self.assertNotIn(self.STARTER, text)
        self.assertIn("The colour people remember", text)

    def sound(self, text):
        return text.split("<h2>How you sound</h2>")[1].split("</section>")[0]

    def test_how_you_sound_is_open_only_without_their_words(self):
        with_words = self.sound(self.page(full()))
        self.assertIn("rest is training too. honestly.", with_words)
        self.assertNotIn("Still open", with_words)

    def test_how_you_sound_with_nothing_given_is_still_open(self):
        self.assertIn("Still open", self.sound(self.page(full(voice_samples=[]))))


class TestTheSummaryIsThisBrandsOwn(BrandCase):
    def test_still_open_never_comes_from_another_brands_page(self):
        b, _ = self.build_brand()
        S.keep_answers(b, self.intake())                 # this brand's own answers: its name is confirmed
        S.new_session(8652, S.blank_intake())            # then a page for somebody else, nothing answered yet
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.cli_onboard_page(["--summary", b.id]), 0)
        text = Path(b.path("brand-summary.html")).read_text(encoding="utf-8")
        self.assertNotIn(summary.OPEN_NAMES["rules"], text)


class TestWhereASampleCameFrom(BrandCase):
    def test_the_label_is_true_on_either_route(self):
        rows = [{"text": "Said %s." % s, "source": s, "status": "confirmed"} for s in ("pasted", "typed", "spoken")]
        md = to_brand.voice_markdown(self.intake({"voice_samples": rows}))
        for s in ("pasted", "typed", "spoken"):
            self.assertIn("(%s during onboarding)" % s, md)
        self.assertNotIn("page", md)

    def test_an_older_brands_labels_are_still_read(self):
        b, _ = self.build_brand()
        Path(b.path("Brand", "voice-samples.md")).write_text(
            "# Voice samples\n\n## Sample 1 (pasted on the onboarding page)\n\nOld words.\n\n"
            "## Sample 2 (typed during onboarding)\n\nNew words.\n", encoding="utf-8")
        self.assertEqual([x["text"] for x in S.brand_samples(b)], ["Old words.", "New words."])
        self.assertEqual([t for t, _src in summary._samples(b)], ["Old words.", "New words."])


@needs_flask
class TestReloadingAfterFinish(unittest.TestCase):
    def test_a_finished_session_opens_on_the_ending_and_keeps_asking(self):
        # The page's own start, run with Node: the ending shows, the questions don't, and the polling carries on.
        harness = rev13.ORDER_HARNESS.replace("window.V2.start({ mount() {", """const seen = [];
window.V2.start({ finished() { seen.push("finished"); },
  handoff() { seen.push("asked again"); console.log(JSON.stringify(seen)); process.exit(0); },
  mount() { seen.push("mounted");""")
        with mock.patch.object(rev13, "ORDER_HARNESS", harness):
            seen = rev13.TestTheOrderRunsForReal.order(self, dict(S.blank_intake(), state="complete"))
        self.assertEqual(seen, ["finished", "asked again"])


class TestQuestionsAreNamedByTheirWords(unittest.TestCase):
    def test_no_message_names_a_question_by_a_number_the_page_never_shows(self):
        engine = (STATIC / "v2-common.js").read_text(encoding="utf-8")
        self.assertNotIn('"question " + f.n', engine)
        self.assertEqual(re.findall(r"\(question \d+\)", engine), [])
        self.assertIn("sib.map(askOf)", engine)
        self.assertIn('function askOf(f) { return "\\u201c" + f.ask + "\\u201d"; }', engine)


class TestTheMenuOnAPhone(unittest.TestCase):
    def test_the_filter_bar_is_not_pinned_on_a_phone(self):
        pinned = whats_next.STYLE.index(".tools{position:sticky")
        self.assertGreater(whats_next.STYLE.index("@media (max-width:599px){.tools{position:static}}"), pinned)


@needs_flask
class TestResume(PageCase):
    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.cli_onboard_page(list(args))
        return code, out.getvalue()

    def half_done(self, **session):
        intake = S.blank_intake()
        intake["answers"] = {"name": {"value": "Stride Physio", "status": "confirmed", "tapped": True, "source": "typed"},
                             "what_you_do": {"value": "Physiotherapy.", "status": "unconfirmed", "source": "draft"}}
        intake["typing"] = {"what_you_do": {"inputs": {"what_you_do-value": "Physio for runners"}, "dirty": True}}
        return S.new_session(8652, intake, **session), intake

    @needs_flask
    def test_it_opens_the_same_answers_in_the_same_layout(self):
        from smf.onboarding_page import server
        old, intake = self.half_done(layout="one-page")
        S.request_stop()
        with mock.patch("werkzeug.serving.make_server") as made, mock.patch.object(server.threading, "Thread"), \
                mock.patch.object(server.webbrowser, "open") as browser:
            code, out = self.run_cli("--resume", "--no-browser", "--port", "8699")
        self.assertEqual(code, 0, out)
        made.return_value.serve_forever.assert_called_once()
        browser.assert_not_called()
        now = S.load_session()
        self.assertNotEqual(now["code"], old["code"])
        self.assertEqual((now["layout"], now["stop"]), ("one-page", False))
        self.assertGreaterEqual(now["port"], 8699)
        self.assertEqual(S.load_intake(now), intake)               # confirmed stay confirmed, typed text kept

    def refused(self, words):
        code, out = self.run_cli("--resume", "--no-browser")
        self.assertEqual(code, 1)
        self.assertIn(words, out)
        self.assertEqual(len(out.strip().splitlines()), 1, out)

    def test_it_refuses_when_there_is_nothing_to_resume(self):
        self.refused("no earlier onboarding page")

    def test_it_refuses_when_the_answers_are_already_complete(self):
        session, _ = self.half_done()
        self.finish(session)
        self.refused("already complete")

    def test_an_existing_brands_page_is_reopened_by_its_name_instead(self):
        self.half_done(brand="maple-and-main")
        self.refused("onboard-page --brand maple-and-main")

    def test_it_never_mixes_with_a_new_draft_or_a_brand(self):
        self.half_done()
        for extra in (("--draft", "x.json"), ("--demo",), ("--brand", "maple-and-main")):
            code, out = self.run_cli("--resume", *extra)
            self.assertEqual(code, 1, extra)
            self.assertIn("on its own", out)


if __name__ == "__main__":
    unittest.main()
