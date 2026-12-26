"""The creator study add-on: the price comes first, ranking is against the creator's own normal, the notes are
checked, what repeats is counted, and nothing of the creator's gets into the brand's scripts.

    python -m unittest tests.test_addon_creators -v

No network and no real video. Every creator, video and word in this file is invented.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import checks                                                              # noqa: E402
from smf.addons.creator_study import cards, handover, pattern, study                # noqa: E402
from smf.addons.creator_study.cli import cli_study                                  # noqa: E402
from smf.research import store, video_miner                                         # noqa: E402
from smf.research.apify import Apify, Transport                                     # noqa: E402
from smf.scripts import manifest as M                                               # noqa: E402
from smf.scripts import paths as P                                                  # noqa: E402
from smf.studio import grounding                                                    # noqa: E402
from smf.studio.files import StudioError                                            # noqa: E402
from tests.test_research import NOW, TODAY, TOKEN, FakeApify, reel                  # noqa: E402
from tests.test_scripts import ScriptsCase, script                                  # noqa: E402

PAGE = "https://www.instagram.com/invented.baker/reels/"
WORDS = ("Nobody tells you a cold kitchen ruins the second rise. I sold 340 trays from a horsebox in Tenby. "
         "Put the bowl beside the kettle and wait. Follow for more.")
CARD = {"topic": "why sourdough comes out flat", "angle": "Blames the room, not the recipe",
        "sound": "A voice all the way through. Music was not heard", "missed": "How cold is too cold"}
try:
    import PIL                                                                      # noqa: F401
    IMAGING = True
except ImportError:
    IMAGING = False


class StudyCase(ScriptsCase):
    def setUp(self):
        ScriptsCase.setUp(self)
        self.service = FakeApify()
        self.service.items = [reel(n, 1000 * n) for n in range(1, 13)]
        self.said = []

    def client(self, allow=True):
        c = Apify(transport=Transport(allow_runs=allow, opener=self.service), token=TOKEN, out=self.said.append)
        c._sleep = lambda s: None
        return c

    def start(self, page=PAGE, confirm=True, **kw):
        kw.setdefault("today", TODAY)
        return study.start(self.bakery, page, confirm=confirm, client=self.client(confirm), now=NOW, **kw)

    def begun(self):
        return os.path.basename(self.start()["folder"])

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli_study(list(args))
        return code, out.getvalue()

    def lay_out(self, name, videos, words=WORDS, seconds=20.0, **note):
        """What `look` leaves behind, and then what the assistant fills in."""
        folder = os.path.join(store.research_root(self.bakery, study.JOB), name)
        rows = {v["video"]: v for v in store.read_json(self.bakery, folder, "videos.json")}
        for n in videos:
            spoken = {"video": n, "seconds": seconds, "has_sound": True, "made_with": "a stand-in",
                      "pictures": ["opening.jpg", "sheet-1.jpg"],
                      "segments": [{"start": 0.0, "end": 9.0, "text": words}] if words else []}
            filled = dict(pattern.blank(rows[n], spoken), looked_at=["opening.jpg", "sheet-1.jpg"],
                          opening={"seen": "A bowl held up", "written": "Your kitchen is too cold", "said": "A claim"},
                          beats=[{"from": 0, "to": 3, "what": "The claim", "does": "Holds a bowl to the lens",
                                  "camera": "Close on the bowl", "on_screen": "nothing"},
                                 {"from": 3, "to": 20, "what": "The fix", "does": "Puts the bowl by a kettle",
                                  "camera": "Follows the hands", "on_screen": "nothing"}],
                          cuts_seen=2, ending="Asks for a follow", opens_on="a claim", made_as="hands in frame",
                          camera="held in the hand", keeps_watching="steps to follow", ends_on="asks for a follow",
                          one_person_can_film_it=True, needs="A kitchen", theirs=["Sold trays from a horsebox in Tenby"],
                          why_it_probably_worked="The fix is one move anybody can copy.")
            filled.update(note)
            home = os.path.join(folder, "videos", n)
            store.write_json(self.bakery, os.path.join(home, "words.json"), spoken)
            store.write_json(self.bakery, os.path.join(home, "breakdown.json"), filled)
        return folder

    def shape(self, folder, **changes):
        step = {"when": "The first 3 seconds", "say": "One claim about the thing in hand", "do": "Holds it to the lens",
                "camera": "Close, then pulls back", "seen_in": ["v01", "v02"]}
        shape = {"in_one_line": "A claim over an object, then one move that fixes it", "steps": [step, dict(step, when="After")],
                 "leave_behind": "Their market stall story"}
        shape.update(changes)
        store.write_json(self.bakery, os.path.join(folder, "shape.json"), shape)


class TestPullingAndRanking(StudyCase):
    def test_the_price_comes_first_and_without_a_yes_nothing_is_asked_or_saved(self):
        out = self.start(confirm=False)
        self.assertFalse(out["ran"])
        self.assertTrue(self.said[0].startswith("Estimated cost:"))
        self.assertEqual(self.service.requests, [])
        self.assertFalse(os.path.exists(store.research_root(self.bakery, study.JOB)))

    def test_a_missing_key_is_said_with_the_price(self):
        from smf.addons.creator_study import cli
        with mock.patch.object(cli.keys, "has", return_value=False), \
                mock.patch.object(cli.study, "start", return_value={"ran": False}):
            code, said = self.cli("start", "--brand", self.bakery.id, "--page", PAGE)
        self.assertEqual(code, 0)
        self.assertIn("No Apify key is set up yet", said)

    def test_the_run_carries_a_spending_limit(self):
        self.start()
        begin = self.service.starts[0]
        self.assertEqual(begin["body"]["resultsLimit"], study.PULL)
        self.assertLess(float(begin["query"]["maxTotalChargeUsd"]), 1)

    def test_ranked_against_their_own_normal_with_short_names_that_last(self):
        folder = self.start()["folder"]
        rows = store.read_json(self.bakery, folder, "videos.json")
        self.assertEqual((rows[0]["video"], rows[0]["views"], rows[0]["outlier_score"]), ("v01", 12000, 1.85))
        self.assertIn("6,500 views", Path(folder, "list.md").read_text(encoding="utf-8"))

    def test_too_few_videos_for_a_normal_says_it_is_only_listed_by_views(self):
        self.service.items = self.service.items[:3]
        text = Path(self.start()["folder"], "list.md").read_text(encoding="utf-8")
        self.assertIn("NOT RANKED AGAINST THEIR NORMAL", text)

    def test_a_recent_pull_is_used_again_for_nothing_and_an_old_or_small_one_is_not(self):
        today = date.today()                                    # a run's record is dated by the computer's clock
        self.start(today=today)
        paid = len(self.service.starts)
        self.assertTrue(self.start(confirm=False, today=today)["reused"])
        self.assertEqual(len(self.service.starts), paid)
        for changed in ({"again": True}, {"limit": study.PULL + 1}, {"page": "@somebody.else", "platform": "instagram"},
                        {"today": today + timedelta(days=study.REUSE_DAYS + 2)}):
            self.assertFalse(self.start(confirm=False, **dict({"today": today}, **changed))["ran"], changed)

    def test_no_videos_is_an_error_not_an_empty_study(self):
        self.service.items = []
        with self.assertRaises(store.ResearchError):
            self.start()
        self.assertEqual(store.list_runs(self.bakery, study.JOB), [])

    def test_low_likes_on_a_big_video_are_marked_and_hidden_likes_are_not(self):
        self.assertEqual(study.likes_note({"views": 50000, "likes": 100}), (0.002, True))
        self.assertEqual(study.likes_note({"views": 50000, "likes": 2500}), (0.05, False))
        self.assertFalse(study.likes_note({"views": 900, "likes": 1})[1])
        for hidden in (None, 0, -1):
            self.assertEqual(study.likes_note({"views": 50000, "likes": hidden}), (None, False))

    def test_which_page(self):
        self.assertEqual(study.parse_page(PAGE), ("instagram", "invented.baker"))
        self.assertEqual(study.parse_page("tiktok.com/@some.one?lang=en"), ("tiktok", "some.one"))
        self.assertEqual(study.parse_page("https://youtube.com/@loaf/shorts"), ("youtube", "loaf"))
        self.assertEqual(study.parse_page("@loaf", "tiktok"), ("tiktok", "loaf"))
        for wrong in (("https://www.instagram.com/reel/abc/", None), ("https://example.com/loaf", None), ("loaf", None),
                      (PAGE, "tiktok"), ("", "tiktok"), ("https://vm.tiktok.com/ZMabc123/", None),
                      ("https://www.tiktok.com/t/ZTabc123/", None), ("https://www.instagram.com/share/BAabc/", None),
                      ("https://www.tiktok.com/ZMabc123", None)):
            with self.assertRaises(store.ResearchError, msg=wrong):
                study.parse_page(*wrong)

    def test_set_aside_needs_a_reason_and_the_reason_stays_visible(self):
        name = self.begun()
        with self.assertRaises(store.ResearchError):
            study.aside(self.bakery, name, ["v02"])
        with self.assertRaises(store.ResearchError):
            study.aside(self.bakery, name, ["v99"], "no such video")
        study.aside(self.bakery, name, ["v02"], "needs three actors")
        self.assertIn("SET ASIDE: needs three actors", self.cli("list", "--brand", "maple-and-main", "--study", name)[1])
        self.assertEqual(study.aside(self.bakery, name, ["v02"], back=True), {})

    def test_another_brand_cannot_open_it_and_a_path_cannot_climb_out(self):
        name = self.begun()
        for brand, asked in ((self.clinic, name), (self.bakery, "../creator-study"), (self.bakery, "..")):
            with self.assertRaises(store.ResearchError):
                study.open_study(brand, asked)


class TestLookingAtThem(StudyCase):
    def setUp(self):
        StudyCase.setUp(self)
        self.name = self.begun()
        for p in (mock.patch.object(checks, "ffmpeg", return_value=(True, "")),):
            p.start()
            self.addCleanup(p.stop)

    def test_one_failure_is_named_the_rest_go_on_and_a_refusing_site_is_left_alone(self):
        with mock.patch.object(study, "lay_out", side_effect=[None, video_miner.MinerError("Gone."), None]):
            out = study.look(self.bakery, self.name, top=3)
        self.assertEqual((out["done"], out["failed"]), (["v01", "v03"], [("v02", "Gone.")]))
        with mock.patch.object(study, "lay_out", side_effect=video_miner.MinerError("Refused.")) as tried:
            out = study.look(self.bakery, self.name, top=6)
        self.assertEqual((tried.call_count, out["not_tried"]), (study.GIVE_UP_AFTER, ["v04", "v05", "v06"]))

    def test_the_next_best_takes_the_place_of_one_set_aside_and_weak_ones_are_marked(self):
        study.aside(self.bakery, self.name, ["v01"], "an advert")
        with mock.patch.object(study, "lay_out") as tried:
            study.look(self.bakery, self.name, top=2, weak=1)
        self.assertEqual([c.args[2]["video"] for c in tried.call_args_list], ["v02", "v03", "v12"])
        self.assertEqual(study.open_study(self.bakery, self.name)[3]["weak"], ["v12"])

    def test_the_direct_link_is_tried_first_and_the_page_when_it_has_expired(self):
        video = {"video_file": "https://example.com/a.mp4", "url": "https://example.com/reel/1"}
        with mock.patch.object(video_miner, "download", side_effect=[video_miner.MinerError("Expired."), ("x.mp4", {})]) as got:
            self.assertEqual(study._fetch(video, os.path.join(self.tmp.name, "v")), "x.mp4")
        self.assertEqual([c.args[0] for c in got.call_args_list], [video["video_file"], video["url"]])

    @unittest.skipUnless(IMAGING, "needs the imaging library (python factory.py setup)")
    def test_a_given_file_is_laid_out_and_clear_never_touches_it(self):
        from PIL import Image
        theirs = Path(self.tmp.name, "saved by hand.mp4")
        theirs.write_bytes(b"not really a video")

        def stills(_video, folder, every, first_seconds=None, prefix="f"):
            os.makedirs(folder, exist_ok=True)
            out = []
            for i in range(int((first_seconds or 20) / every)):
                path = os.path.join(folder, "%s%05d.jpg" % (prefix, i))
                Image.new("RGB", (90, 160), (i * 9 % 255, 80, 80)).save(path)
                out.append((i * float(every), path))
            return out

        with mock.patch.multiple(video_miner, extract_stills=stills,
                                 probe=lambda p: {"seconds": 20.0, "has_video": True, "has_audio": True},
                                 transcribe=lambda p: {"made_with": "a stand-in", "segments": [
                                     {"start": 0.0, "end": 2.0, "text": "Invented words."}]}):
            out = study.look(self.bakery, self.name, video="v02", file=str(theirs))
        self.assertEqual(out["done"], ["v02"], out)
        folder = study.open_study(self.bakery, self.name)[0]
        words = store.read_json(self.bakery, folder, "videos/v02/words.json")
        self.assertEqual(words["pictures"], ["opening.jpg", "sheet-1.jpg", "sheet-2.jpg"])
        for p in words["pictures"]:
            with Image.open(os.path.join(folder, "videos", "v02", "pictures", p)) as img:
                self.assertGreater(img.width, 800)
        note = store.read_json(self.bakery, folder, "videos/v02/breakdown.json")
        self.assertEqual(note["opening"]["said"], "Invented words.")
        self.assertFalse(pattern.check(self.bakery, self.name)["ok"])                  # an unfilled note never passes
        files, _size = study.clear(self.bakery, self.name)
        self.assertEqual(files, 3)
        self.assertTrue(theirs.is_file())
        self.assertFalse(os.path.exists(os.path.join(folder, "videos", "v02", "pictures")))
        self.assertTrue(os.path.isfile(os.path.join(folder, "videos", "v02", "words.json")))

    def test_too_long_is_not_a_short_video(self):
        with mock.patch.multiple(video_miner, download=lambda u, f: ("x.mp4", {}),
                                 probe=lambda p: {"seconds": 900.0, "has_video": True, "has_audio": True}):
            out = study.look(self.bakery, self.name, video="v01")
        self.assertIn("not a short video", out["failed"][0][1])


class TestTheNotesAreChecked(StudyCase):
    def problems(self, **note):
        name = self.begun()
        self.lay_out(name, ["v01"], **note)
        return " ".join(pattern.check(self.bakery, name)["problems"])

    def test_finished_notes_pass(self):
        self.assertEqual(self.problems(), "")

    def test_what_is_refused(self):
        beat = {"from": 0, "to": 3, "what": "x", "does": "x", "camera": "x", "on_screen": "x"}
        for note, says in (({"looked_at": ["opening.jpg"]}, "have not been opened: sheet-1.jpg"),
                           ({"beats": [dict(beat, to=31)]}, "not inside a video"),
                           ({"beats": [dict(beat, **{"from": 5})]}, "not inside a video"),
                           ({"beats": [beat, dict(beat, **{"from": 1})]}, "before the one above it ends"),
                           ({"beats": [dict(beat, does=" ")]}, "what the person does, is empty"),
                           ({"beats": []}, "no beats"),
                           ({"opens_on": "something nice"}, "one of the choices"),
                           ({"theirs": [study.FILL]}, "belongs to the creator"),
                           ({"why_it_probably_worked": study.FILL}, "why it probably worked is empty"),
                           ({"one_person_can_film_it": study.FILL}, "true or false")):
            self.assertIn(says, self.problems(**note), note)

    def test_words_only_is_said_and_claims_nothing_about_the_picture(self):
        blind = {"words_only": True, "looked_at": [], "cuts_seen": "not seen", "camera": "not seen", "made_as": "not seen",
                 "opening": {"seen": "not seen", "written": "not seen", "said": "A claim"},
                 "beats": [{"from": 0, "to": 9, "what": "Talks", "does": "not seen", "camera": "not seen", "on_screen": "not seen"}]}
        name = self.begun()
        folder = self.lay_out(name, ["v01"], **blind)
        self.assertTrue(pattern.check(self.bakery, name)["ok"])
        pattern.formula(self.bakery, name)
        self.assertIn("WORDS ONLY for v01", Path(folder, "formula.md").read_text(encoding="utf-8"))
        self.assertIn("studied from words only", self.problems(**dict(blind, camera="held in the hand")))
        self.assertIn("nobody looked", self.problems(**dict(blind, keeps_watching=pattern.CHANGING_PICTURE)))
        self.assertIn("cannot be studied from words alone", self.problems(**dict(blind, words="")))

    def test_nothing_laid_out_is_not_a_pass(self):
        self.assertFalse(pattern.check(self.bakery, self.begun())["ok"])


    def test_notes_from_before_the_four_new_parts_pass_as_they_did(self):
        name = self.begun()
        folder = self.lay_out(name, ["v01"])
        note = store.read_json(self.bakery, folder, "videos/v01/breakdown.json")
        for key in list(pattern.EXTRAS) + ["_extras"]:
            del note[key]
        store.write_json(self.bakery, os.path.join(folder, "videos", "v01", "breakdown.json"), note)
        self.assertEqual(pattern.check(self.bakery, name), {"ok": True, "checked": ["v01"], "problems": [], "hints": []})

    def test_the_four_new_parts_are_kept_when_real_and_named_when_not_written(self):
        name = self.begun()
        self.lay_out(name, ["v01"], **CARD)
        self.assertEqual(pattern.check(self.bakery, name), {"ok": True, "checked": ["v01"], "problems": [], "hints": []})
        self.lay_out(name, ["v01"], **dict(CARD, missed=study.FILL))
        self.assertEqual(pattern.check(self.bakery, name)["hints"], ["v01 does not say what it missed yet."])
        for note, says in (({"topic": "bread"}, "is a category"), ({"topic": "why the second rise of bread fails"}, "three to five"),
                           ({"sound": " "}, "what the sound does is empty"), ({"missed": 4}, "what it missed is empty")):
            self.lay_out(name, ["v01"], **dict(CARD, **note))
            self.assertIn(says, " ".join(pattern.check(self.bakery, name)["problems"]), note)


class TestCardsAcrossStudies(StudyCase):
    def two_studies(self):
        """The baker: scores 4.62 (v01), 1.69 (v02) and 0.15 (v12). The miller: 4.62 (v01) and 1.69 (v02)."""
        self.service.items = [reel(n, 1000 * n) for n in range(1, 12)] + [reel(12, 30000)]
        self.first = self.begun()
        self.lay_out(self.first, ["v01"], **CARD)
        self.lay_out(self.first, ["v02"], opens_on="the result", **dict(CARD, topic="cold kitchens and rising"))
        self.lay_out(self.first, ["v12"], camera="stays still", opens_on="the result")            # no topic: an older note
        self.service.items = [dict(reel(n, 1000 * n, owner="invented.miller"), url="https://example.com/mill/%d" % n)
                              for n in range(1, 12)]
        self.service.items.append(dict(reel(12, 30000, owner="invented.miller"), url="https://example.com/mill/12"))
        self.second = os.path.basename(self.start("https://www.instagram.com/invented.miller/")["folder"])
        self.lay_out(self.second, ["v01"], made_as="side by side", **dict(CARD, missed="Which flour to buy first"))
        self.lay_out(self.second, ["v02"], **CARD)

    def cards(self, *more):
        code, out = self.cli("cards", "--brand", "maple-and-main", *more)
        self.assertEqual(code, 0)
        return out

    def test_the_counts_are_right_and_say_what_was_looked_at(self):
        self.two_studies()
        out = self.cards()
        for words in ("Looked at 5 video(s) from 2 account(s). 2 of them were winners (2 times", "TOO FEW TO SEE A PATTERN: 5",
                      "| How it opens: a claim | 2 of 2 | 1 of 3 |", "| How it opens: the result | 0 of 2 | 2 of 3 |",
                      "| What kind of video it is: side by side | 1 of 2 | 0 of 3 |",
                      "| What the camera does: held in the hand | 2 of 2 | 2 of 3 |", "counts, not rates",
                      "- %s/v01: 4.62x WINNER, invented.miller, https://example.com/mill/12" % self.second,
                      "missed: Which flour to buy first", "missed: not written"):
            self.assertIn(words, out)
        with mock.patch.object(cards, "ENOUGH", 5):
            self.assertNotIn("TOO FEW", self.cards())

    def test_kept_to_a_topic_or_a_layout(self):
        self.two_studies()
        out = self.cards("--topic", "Kitchen cold")
        self.assertIn("Looked at 1 video(s) from 1 account(s). 0 of them were winners", out)
        self.assertIn("out of 5 studied in all", out)
        self.assertIn("1 have no topic written", out)
        self.assertIn("%s/v02" % self.first, out)
        self.assertIn("Looked at 1 video(s)", self.cards("--layout", "side by side"))
        self.assertIn("Looked at 1 video(s)", self.cards("--layout", "stays still"))
        self.assertIn("Looked at 0 video(s)", self.cards("--topic", "pastry"))
        said = io.StringIO()
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(said):
            self.cards("--layout", "something nice")
        self.assertIn("side by side", said.getvalue())

    def test_what_is_left_out_is_said(self):
        self.two_studies()
        study.aside(self.bakery, self.first, ["v02"], "needs three actors")
        self.lay_out(self.first, ["v12"], needs="")
        again = os.path.basename(self.start("https://www.instagram.com/invented.miller/")["folder"])
        self.lay_out(again, ["v01"], **CARD)
        out = self.cards()
        for words in ("Looked at 3 video(s) from 2 account(s). 2 of them", "1 left out: their notes are not finished",
                      "1 left out: set aside", "1 left out: the same video"):
            self.assertIn(words, out)
        Path(store.research_root(self.bakery, study.JOB), self.first, "choices.json").write_text("[]", encoding="utf-8")
        self.assertIn("could not be read, so nothing in them is counted: %s" % self.first, self.cards())

    def test_a_video_that_could_not_be_scored_is_in_neither_column(self):
        self.service.items = self.service.items[:3]
        self.lay_out(self.begun(), ["v01"])
        out = self.cards()
        self.assertIn("1 could not be scored", out)
        self.assertIn("v01: no score, invented.baker", out)
        self.assertIn("Looked at 0 video(s)", self.cli("cards", "--brand", self.clinic.id)[1])        # never another brand's


class TestTheFormulaPage(StudyCase):
    def test_counts_not_always(self):
        name = self.begun()
        self.lay_out(name, ["v01", "v02"])
        folder = self.lay_out(name, ["v03"], opens_on="the result")
        study.aside(self.bakery, name, ["v04"], "festival footage")
        self.assertEqual(pattern.formula(self.bakery, name)["shape"], "missing")
        self.shape(folder)
        self.assertEqual(pattern.formula(self.bakery, name)["shape"], "in the page")
        text = Path(folder, "formula.md").read_text(encoding="utf-8")
        for words in ("| How it opens: a claim | 2 of 3 |", "| How it opens: the result | 1 of 3 |", "in 2 of 3 videos: v01, v02",
                      "festival footage", "an opinion, not a finding"):
            self.assertIn(words, text)

    def test_a_shape_that_overclaims_or_copies_is_refused(self):
        name = self.begun()
        folder = self.lay_out(name, ["v01", "v02"])
        for changes, says in (({"in_one_line": "They always open on a claim"}, "gives the count instead"),
                              ({"leave_behind": "Put the bowl beside the kettle and wait"}, "own words"),
                              ({"steps": []}, "two steps"), ({"in_one_line": study.FILL}, "is empty")):
            self.shape(folder, **changes)
            self.assertIn(says, " ".join(pattern.formula(self.bakery, name)["problems"]), changes)
        for seen, says in ((["v01"], "fewer than two"), (["v01", "v01"], "fewer than two"), (["v01", "v09"], "not among")):
            step = {"when": "a", "say": "b", "do": "c", "camera": "d", "seen_in": seen}
            self.shape(folder, steps=[step, step])
            self.assertIn(says, " ".join(pattern.formula(self.bakery, name)["problems"]), seen)

    def test_unfinished_notes_stop_the_page(self):
        name = self.begun()
        folder = self.lay_out(name, ["v01"], needs="")
        self.assertTrue(pattern.formula(self.bakery, name)["problems"])
        self.assertFalse(os.path.exists(os.path.join(folder, "formula.md")))


class TestNothingOfTheirsGetsIn(StudyCase):
    def setUp(self):
        StudyCase.setUp(self)
        self.name = self.begun()
        self.folder = self.lay_out(self.name, ["v01", "v02"])
        self.shape(self.folder)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(handover.hand_over(self.bakery, self.name, "borrowed shape", mix="hands in frame=1"), 0)
        M.add_pitches(self.bakery, "borrowed shape", [self.pitch(type="hands in frame", opening_picture="Two cut loaves",
                                                                 picture_pattern="side by side", hook_pattern="the fault")])
        M.set_status(self.bakery, "borrowed shape", ["01"], "approved")

    def found(self, **changes):
        self.write_script(script(batch="borrowed shape", **changes), batch="borrowed shape")
        return " ".join(handover.compare(self.bakery, "borrowed shape")[0]["problems"])

    def test_the_batch_is_an_ordinary_one_with_the_shape_attached(self):
        data = M.load(self.bakery, "borrowed shape")
        self.assertEqual(data["source"], store.rel(self.bakery, os.path.join(self.folder, "formula.md")))
        self.assertEqual(data["mix"], {"hands in frame": 1})
        self.assertTrue(os.path.isfile(P.manifest_path(self.bakery, "borrowed shape")))

    def test_the_brands_own_script_passes(self):
        self.assertEqual(self.found(), "")

    def test_a_run_of_their_words_is_refused_and_everyday_words_are_not(self):
        self.assertIn("copies", self.found(line1="So put the bowl beside the kettle and go."))
        self.assertIn("copies", self.found(say="Your kitchen is too cold. Dense loaf."))             # their words on screen, short
        theirs = [{"where": "v01", "text": "If you want to do this and you have not done it"}]
        self.assertEqual(handover.copied_runs("If you want to do this, call us.", theirs), [])

    def test_words_the_brands_own_person_said_are_theirs_to_use(self):
        Path(self.bakery.path("Brand", "voice-samples.md")).write_text(
            "# How we talk\n\nJust put the bowl beside the kettle.\n", encoding="utf-8")
        self.assertEqual(self.found(line1="Put the bowl beside the kettle."), "")

    def test_a_light_rewrite_is_refused(self):
        self.assertIn("light rewrite", self.found(
            say="Nobody tells you a chilly kitchen ruins the first rise.", line1="Set the bowl beside the stove and wait.",
            line2="Follow for more.", cta_say="I sold many trays."))

    def test_their_number_and_their_story_are_refused(self):
        self.assertIn("the creator's number", self.found(line1="We have sold 340 trays since spring."))
        self.assertIn("belongs to the creator", self.found(line1="We sold bread trays from a horsebox near Tenby."))

    def test_a_number_the_brand_can_back_is_the_brands(self):
        grounding.add_fact(self.bakery, "We have sold 340 trays since spring", "Our till", fact_id="trays")
        self.assertEqual(self.found(line1="We have sold 340 trays since spring.", line1_source="Source: fact:trays"), "")

    def test_the_study_is_never_a_source(self):
        ref = store.rel(self.bakery, os.path.join(self.folder, "formula.md"))
        self.assertIn("as its source", self.found(line1_source="Source: %s" % ref))

    def test_an_unwritten_script_and_a_damaged_record_are_never_a_pass(self):
        self.assertIn("not been written", handover.compare(self.bakery, "borrowed shape")[0]["problems"][0])
        self.found()
        Path(self.folder, "videos", "v02", "breakdown.json").write_text("[]", encoding="utf-8")
        with self.assertRaises(store.ResearchError):
            handover.compare(self.bakery, "borrowed shape")

    def test_a_video_set_aside_later_is_still_compared_and_so_is_a_cleared_study(self):
        study.aside(self.bakery, self.name, ["v01", "v02"], "changed our mind")
        study.clear(self.bakery, self.name)
        self.assertIn("copies", self.found(line1="So put the bowl beside the kettle and go."))

    def test_an_ordinary_batch_has_nothing_to_compare_with(self):
        M.create_batch(self.bakery, "ordinary")
        with self.assertRaises(StudioError):
            M.load(self.bakery, "no such batch")
        with self.assertRaises(store.ResearchError):
            handover.compare(self.bakery, "ordinary")

    def test_no_shape_no_batch(self):
        os.unlink(os.path.join(self.folder, "shape.json"))
        with self.assertRaises(store.ResearchError):
            handover.hand_over(self.bakery, self.name, "too soon", mix="hands in frame=1")


class TestTheCommand(StudyCase):
    def test_a_problem_is_one_plain_sentence_and_a_failure(self):
        code, out = self.cli("check", "--brand", "maple-and-main", "--study", "nothing-here")
        self.assertEqual(code, 1)
        self.assertIn("has no creator study called", out)
        self.assertEqual(self.cli("list", "--brand", "maple-and-main"), (0, "Maple & Main Bakery has no creator studies yet.\n"))

    @unittest.skipUnless((ROOT / ".git").exists(), "not a git checkout")
    def test_git_ignores_everything_collected(self):
        path = "Client/maple-and-main/Inputs/Research/study/a-study/videos/v01/words.json"
        self.assertEqual(subprocess.run(["git", "check-ignore", "-q", path], cwd=str(ROOT)).returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
