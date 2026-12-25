"""One content flow, from research to results: the overview and the board tell the same story, a
brand is only asked for what applies to it, and the compliance check never calls silence a pass.

    python -m unittest tests.test_flow -v

Every brand, post, script and clip in this file is invented.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands, cli                                               # noqa: E402
from smf.posting import compliance as C                                   # noqa: E402
from smf.posting import flow as F                                         # noqa: E402
from smf.posting import overview as O                                     # noqa: E402
from smf.research import store                                            # noqa: E402
from smf.scripts import manifest as M                                     # noqa: E402
from tests.test_board import NOW, WEEK, BoardCase                         # noqa: E402
from tests.test_overview import IN_3_DAYS, snapshot                       # noqa: E402
from tests import test_variants as TVA                                    # noqa: E402
from smf.video import variants as V                                       # noqa: E402

DISCLAIMER = "This is general information, not medical advice."


class FlowCase(BoardCase):
    def see(self, brand=None):
        return O.overview(brand or self.bakery, now=NOW)

    def stages(self, o):
        return {s["stage"]: s["state"] for s in o["flow"]}

    def names(self, o):
        return {s["stage"]: s["name"] for s in o["flow"]}

    def ran(self, brand, day, job="listen", returned=9, **extra):
        self.write(brand, ("Inputs", "Research", job, "%s-rye" % day, "run.json"),
                   dict({"brand": brand.id, "job": job, "made_on": day, "returned": returned}, **extra))

    def cli(self, *args):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            rc = cli.main(list(args))
        return rc, said.getvalue()


class TestOneFlow(FlowCase):
    def test_the_order_is_the_owners_order_and_the_board_shows_the_overviews_own_rows(self):
        self.assertEqual(F.ORDER, ("setup", "research", "writing", "words", "make", "edit", "compliance", "publish", "results"))
        self.one_of_each()
        o = self.see()
        self.assertEqual(tuple(s["stage"] for s in o["flow"]), F.ORDER)
        self.assertEqual(self.look()["top"]["flow"], o["flow"])
        said = "\n".join(o["lines"])
        at = [said.index(s["name"]) for s in o["flow"]]
        self.assertEqual(at, sorted(at))
        self.assertNotIn("\u2014", said)

    def test_the_words_people_read_describe_the_same_order(self):
        def order(text, words):
            text, at = " ".join(text.lower().split()), -1
            for w in words:
                at = text.find(w, at + 1)
                self.assertGreaterEqual(at, 0, w)
        words = ("research", "writing", "editing the words", "record", "editing the video", "compliance check", "publishing", "results")
        order((ROOT / "AGENTS.md").read_text(encoding="utf-8").split("order content is made in")[1], words)
        order((ROOT / ".claude" / "skills" / "start" / "SKILL.md").read_text(encoding="utf-8").split("order everything is made in")[1], words)
        order(" ".join(json.loads((ROOT / "smf" / "content_catalogue.json").read_text(encoding="utf-8"))["flow"]), words)
        order((ROOT / "GUIDE.md").read_text(encoding="utf-8").split("The order most people work in")[1],
              ("research", "write", "edit the words", "record", "edit the video", "allowed to go out", "publish", "results"))

    def test_a_brand_that_only_posts_is_never_told_about_a_recording(self):
        self.batch(self.bakery, [self.post(self.bakery, when=IN_3_DAYS)])
        o = self.see()
        self.assertEqual((self.names(o)["make"], self.names(o)["edit"]), ("Making the pictures", "Finishing the pictures"))
        self.assertEqual((self.stages(o)["make"], self.stages(o)["compliance"]), (O.DONE, O.DONE))
        self.assertNotRegex("\n".join(o["lines"]).lower(), r"record(?!s)|film|script|clip")

    def test_a_brand_that_only_films_is_not_told_its_pictures_are_missing(self):
        sid = self.pitches(["Ready for the camera"])[0]
        self.written(sid)
        self.said_yes(sid)
        o = self.see()
        self.assertEqual((self.names(o)["make"], self.stages(o)["writing"], self.stages(o)["words"], self.stages(o)["make"]),
                         ("Recording", O.DONE, O.DONE, O.YOURS))
        self.assertNotIn("picture", "\n".join(o["lines"]).lower())

    def test_what_cannot_be_read_is_could_not_check_never_done_and_never_none(self):
        self.write(self.bakery, ("Studio", "scripts", WEEK, "manifest.json"), "{ torn")
        self.write(self.bakery, ("Inputs", "Research", "listen", "2029-12-30-rye", "run.json"), "{ torn")
        got = self.stages(self.see())
        self.assertEqual([got[s] for s in ("research", "writing", "words", "make")], [O.UNKNOWN] * 4)
        self.assertNotIn(O.DONE, [got[s] for s in ("edit", "compliance", "publish")])

    def test_looking_writes_nothing(self):
        self.one_of_each()
        self.ran(self.bakery, "2029-12-20")
        shutil.rmtree(self.bakery.state_dir, ignore_errors=True)
        before = snapshot(self.bakery.home)
        self.see()
        C.look(self.bakery)
        self.assertEqual(snapshot(self.bakery.home), before)


class TestTheNextStepFollowsTheFlow(FlowCase):
    def test_a_script_goes_from_idea_to_camera_one_step_at_a_time(self):
        code = lambda: self.see()["next_step"]["code"]                    # noqa: E731
        self.assertEqual(code(), "research")
        sid = self.pitches(["Dense loaves"])[0]
        self.assertEqual(code(), "approve-scripts")
        M.set_status(self.bakery, WEEK, [sid], "approved")
        self.assertEqual(code(), "write-scripts")
        M.set_status(self.bakery, WEEK, [sid], "pitched")
        path, text = self.written(sid)
        o = self.see()                                                    # checked, and nobody has read it yet
        self.assertEqual((o["next_step"]["code"], self.stages(o)["words"]), ("approve-scripts", O.YOURS))
        self.assertIn("yes to the exact words", o["next_step"]["sentence"])
        self.said_yes(sid)
        self.assertEqual(code(), "record")
        Path(path).write_text(text.replace("rarely the flour", "never the flour"), encoding="utf-8")
        o = self.see()
        self.assertEqual((o["next_step"]["code"], self.stages(o)["words"]), ("write-scripts", O.NOT_YET))
        Path(path).write_text(text, encoding="utf-8")
        M.set_status(self.bakery, WEEK, [sid], "recorded")
        os.makedirs(self.bakery.path("Inputs", "Recordings", "shop talk"))
        o = self.see()
        self.assertEqual((o["next_step"]["code"], self.stages(o)["make"], self.stages(o)["edit"]),
                         ("make-clips", O.DONE, O.NOT_YET))

    def test_research_is_offered_first_in_one_line_that_can_be_skipped_and_only_when_it_is_old(self):
        sentence = self.see()["next_step"]["sentence"]
        for words in ("Research comes first", "free", "price", "skip it"):
            self.assertIn(words, sentence)
        self.assertNotIn("\n", sentence)
        self.ran(self.bakery, "2029-09-01")
        o = self.see()
        self.assertEqual((o["next_step"]["code"], self.stages(o)["research"]), ("research", O.NOT_YET))
        self.ran(self.bakery, "2029-12-20")
        o = self.see()
        self.assertEqual((o["next_step"]["code"], self.stages(o)["research"]), ("plan", O.DONE))

    def test_an_approved_post_a_check_would_stop_is_said_before_any_preview(self):
        self.batch(self.bakery, [self.post(self.bakery, text="Better than Harbour Street Cafe.", when=IN_3_DAYS)])
        o = self.see()
        self.assertEqual((o["next_step"]["code"], self.stages(o)["compliance"]), ("compliance", O.NOT_YET))
        self.assertIn("never-mention list", o["next_step"]["sentence"])


class TestHowOldResearchIs(FlowCase):
    def test_empty_runs_and_rereads_do_not_make_research_look_new(self):
        day = date(2030, 1, 1)
        self.assertEqual(store.freshness(self.bakery, day), {"days": None, "recent": False, "unreadable": 0})
        self.ran(self.bakery, "2029-12-30", returned=0)
        self.ran(self.bakery, "2029-12-30", job="demand-report")
        self.ran(self.bakery, "2029-12-30", job="questions", asked={"keyword_files": []})
        self.assertIsNone(store.freshness(self.bakery, day)["days"])
        self.ran(self.bakery, "2029-12-29", job="questions", asked={"keyword_files": ["export.csv"]})
        self.assertEqual(store.freshness(self.bakery, day)["days"], 3)

    def test_a_talking_points_sheet_counts_and_another_brands_run_does_not(self):
        day = date(2030, 1, 1)
        self.write(self.bakery, ("Inputs", "Research", "listen", "2029-12-30-x", "run.json"),
                   {"brand": "stride-physio", "job": "listen", "made_on": "2029-12-30", "returned": 4})
        self.assertEqual(store.freshness(self.bakery, day), {"days": None, "recent": False, "unreadable": 1})
        self.write(self.bakery, ("Strategy", "talking-points", "2029-12-22-rye.md"), "# Talking points: rye")
        self.assertEqual(store.freshness(self.bakery, day)["days"], 10)


class TestComplianceOnPosts(FlowCase):
    def rules(self, **comp):
        return brands.update("stride-physio", {"compliance": dict({"disclaimer": DISCLAIMER, "sign_off_by": "Tomas Okafor",
                                                                   "hold_terms": ["shockwave"], "drop_terms": []}, **comp)})

    def one(self, brand, text, **kw):
        self.batch(brand, [self.post(brand, text=text, when=IN_3_DAYS, **kw)])
        return C.look(brand)["rows"][0]

    def test_words_that_need_the_disclaimer_are_held_until_the_post_carries_it(self):
        clinic = self.rules()
        row = self.one(clinic, "Ask us about shockwave.", approved=False, status="lint_pass", sourcing="passed")
        self.assertEqual((row["outcome"], row["sign_off_by"]), (C.HELD, "Tomas Okafor"))
        self.assertIn(DISCLAIMER, " ".join(row["why"]))
        row = self.one(clinic, "Ask us about shockwave.\n\n" + DISCLAIMER, approved=False, status="lint_pass", sourcing="passed")
        self.assertEqual((row["outcome"], row["sign_off_by"]), (C.WAITING, "Tomas Okafor"))

    def test_a_health_brands_post_meets_the_same_claim_rules_as_its_clips(self):
        self.assertEqual(self.one(self.rules(), "This stretch cures runner's knee.")["outcome"], C.HELD)
        self.assertEqual(self.one(self.bakery, "Salt cures the ham in our rye toastie.")["outcome"], C.PASSED)   # not a health brand

    def test_an_approval_does_not_pretend_to_know_who_signed(self):
        row = self.one(self.rules(), "Ask us about shockwave.\n\n" + DISCLAIMER)
        self.assertEqual(row["outcome"], C.PASSED)
        self.assertIn("does not record who approved it", row["why"][0])

    def test_a_regulated_brand_with_no_claim_rules_is_could_not_check_never_passed(self):
        lender = brands.create("invented-lender", "Invented Lender", dict(
            self.BAKERY_ANSWERS, business={"what_we_do": "Small loans.", "industry": "finance", "regulated": "finance"}))
        row = self.one(lender, "We open at nine.")
        self.assertEqual(row["outcome"], C.UNKNOWN)
        self.assertEqual(self.stages(self.see(lender))["compliance"], O.UNKNOWN)


class TestComplianceAnswer(FlowCase):
    def test_nothing_to_look_at_is_not_a_pass(self):
        rc, said = self.cli("compliance", "--brand", "maple-and-main")
        self.assertEqual(rc, 1)
        self.assertIn("NOTHING WAS CHECKED", said)

    def test_it_says_what_passed_what_was_not_checked_and_that_it_is_not_legal_advice(self):
        self.batch(self.bakery, [self.post(self.bakery, when=IN_3_DAYS)])
        self.written(self.pitches(["Ready for the camera"])[0])
        rc, said = self.cli("compliance", "--brand", "maple-and-main")
        self.assertEqual(rc, 0, said)
        for words in ("2 checked: 2 passed", "NOT checked:", "said in a video", "not legal advice"):
            self.assertIn(words, said)
        self.assertNotIn("\u2014", said)
        self.assertNotIn(self.tmp.name, said)

    def test_a_script_is_checked_as_it_is_now_not_as_it_was_recorded(self):
        path, text = self.written(self.pitches(["Ready for the camera"])[0])
        Path(path).write_text(text.replace("rarely the flour", "never Harbour Street Cafe"), encoding="utf-8")
        o = C.look(self.bakery, scripts=WEEK)
        self.assertEqual([r["outcome"] for r in o["rows"]], [C.HELD])
        self.assertFalse(o["ok"])

    def test_a_damaged_batch_is_could_not_check_and_a_wrong_name_is_a_sentence(self):
        self.write(self.bakery, ("Output", "batches", "week-2.json"), "{ torn")
        o = C.look(self.bakery)
        self.assertEqual(([r["outcome"] for r in o["rows"]], o["ok"]), ([C.UNKNOWN], False))
        rc, said = self.cli("compliance", "--brand", "maple-and-main", "--batch", "nope")
        self.assertEqual((rc, "no batch of posts called 'nope'" in said), (1, True))


class TestComplianceOnClips(TVA.VariantCase):
    def test_a_clip_on_hold_waits_for_the_named_person_and_the_others_say_why_they_are_held(self):
        self.assertEqual(C.on_hold(self.clinic, TVA.REC), [("B1", TVA.TOMAS)])
        self.plan(self.clinic, n=1)
        rows = {r["id"].split()[0]: r for r in C.look(self.clinic, recording=TVA.REC)["rows"]}
        self.assertEqual((rows["B1"]["outcome"], rows["B1"]["sign_off_by"]), (C.WAITING, TVA.TOMAS))
        self.assertEqual(rows["A1"]["outcome"], C.HELD)
        self.assertIn("not been made yet", rows["A1"]["why"][0])
        o = O.overview(self.clinic, now=NOW)
        self.assertEqual({s["stage"]: s["state"] for s in o["flow"]}["compliance"], O.YOURS)

    def test_once_signed_it_no_longer_waits_and_asking_delivers_nothing(self):
        self.sign_off(self.clinic)
        V.plan_variants(self.clinic, TVA.REC, n=1, face_finder=False)
        before = self.everything_under(self.clinic.home)
        rows, _left = C.check_clips(self.clinic, TVA.REC)
        self.assertNotIn(C.WAITING, [r["outcome"] for r in rows])
        self.assertEqual(self.everything_under(self.clinic.home), before)


if __name__ == "__main__":
    unittest.main()
