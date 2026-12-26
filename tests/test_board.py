"""The board: everything one brand is making on one page, read from its files, never guessed.

    python -m unittest tests.test_board -v

The web tests use Flask's test client and are skipped where Flask is not installed. Every brand,
post, script, video and film in this file is invented.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands, cli                                               # noqa: E402
from smf.posting import overview as O                                     # noqa: E402
from smf.scripts import brief as SB                                       # noqa: E402
from smf.scripts import manifest as M                                     # noqa: E402
from smf.scripts import paths as SP                                       # noqa: E402
from smf.scripts import scripts_cli                                       # noqa: E402
from smf.scripts import teleprompter as TP                                # noqa: E402
from smf.scripts import words as W                                        # noqa: E402
from smf.studio.review import board as B                                  # noqa: E402
from smf.studio.review.store import Refusal                               # noqa: E402
from smf.youtube import video as Y                                        # noqa: E402
from tests.posting_fakes import SendCase                                  # noqa: E402
from tests.test_overview import snapshot                                  # noqa: E402
from tests.test_scripts import script as script_text, their_take          # noqa: E402

HAVE_FLASK = importlib.util.find_spec("flask") is not None
needs_flask = unittest.skipUnless(HAVE_FLASK, "Flask is installed by `python factory.py setup`")
PAGE = ROOT / "smf" / "studio" / "review" / "static" / "board.html"
SVG_NAMESPACE = "http://www.w3.org/2000/svg"
NOW = datetime(2030, 1, 1, 12, 0, tzinfo=timezone.utc)                    # a Tuesday
TOMORROW, IN_3_DAYS = "2030-01-02T15:00:00Z", "2030-01-04T15:00:00Z"
WEEK = "week 1"


class BoardCase(SendCase):
    """Two invented brands in a folder with a space, an apostrophe and an accent in its name."""

    def look(self, brand=None, **kw):
        return B.board(brand or self.bakery, now=NOW, **kw)

    def kind(self, board, key):
        return {k["kind"]: k for k in board["kinds"]}[key]

    def where(self, board):
        """{(kind, title): stage} for everything on the board, turned-down work included."""
        found = {(i["kind"], i["title"]): s["key"] for s in board["stages"] for i in s["items"]}
        found.update({(i["kind"], i["title"]): "down" for i in board["turned_down"]})
        return found

    def write(self, brand, parts, data):
        path = brand.path(*parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))
        return path

    def pitches(self, titles, brand=None, batch=WEEK):
        brand = brand or self.bakery
        M.create_batch(brand, batch)
        take = their_take(brand)
        added, _skipped = M.add_pitches(brand, batch, [
            {"title": t, "job": "trust", "speaker": "person", "topic_id": "topic-%d" % n,
             "source_ref": "What people ask us at the counter", "hook": "Dense loaf? Check the proof",
             "opening_picture": "Two cut loaves, one dense, one open", **take}
            for n, t in enumerate(titles)])
        return [e["id"] for e in added]

    def written(self, sid, brand=None, batch=WEEK, passed=True):
        """Approve a pitch, write its script, and record a clean check with its teleprompter,
        the way `scripts validate` leaves a script that passes."""
        brand = brand or self.bakery
        M.set_status(brand, batch, [sid], "approved")
        entry = M.find(M.load(brand, batch), sid)
        text = script_text(brand=brand.id, sid=sid, batch=batch, title=entry["title"])
        path = SP.file_in_batch(brand, batch, entry["script_file"])
        Path(path).write_text(text, encoding="utf-8")
        M.record_check(brand, batch, sid, {"ok": passed, "sourcing": "passed", "errors": [] if passed else ["one"],
                                           "needs_sign_off": False, "spoken_words": 40}, SB.text_sha(text))
        M.record_teleprompter(brand, batch, sid, TP.write_for(brand, batch, entry, SB.parse(text)))
        return path, text

    def said_yes(self, sid, brand=None, batch=WEEK):
        """The person's yes to the exact words, which is what makes a checked script ready to film."""
        report = W.approve(brand or self.bakery, batch, sid)
        self.assertTrue(report["ok"], report["errors"])

    def one_of_each(self):
        """A brand with every kind of work, spread across the stages."""
        b = self.bakery
        self.batch(b, [self.post(b, "look", text="Rye is out at seven.", approved=False, status="lint_pass", topic_id="rye"),
                       self.post(b, "go", text="The oven is on at four.", when=IN_3_DAYS),
                       self.post(b, "booked", text="Saturday class has two places.", when=TOMORROW, approved=False, status="scheduled"),
                       self.post(b, "gone", text="We sold out by nine.", approved=False, status="posted"),
                       self.post(b, "no", text="A post nobody wanted.", approved=False, status="rejected")],
                   name="week-1.json")
        ids = self.pitches(["A pitch to decide", "Said yes, not written", "Ready for the camera", "Already filmed",
                            "An idea turned down"])
        M.set_status(b, WEEK, [ids[1]], "approved")
        self.written(ids[2])
        self.written(ids[3])
        self.said_yes(ids[2])
        self.said_yes(ids[3])
        M.set_status(b, WEEK, [ids[3]], "recorded")
        M.set_status(b, WEEK, [ids[4]], "cut")
        Y.new_video(b, topic="Knowing when dough has proofed", identity="person", today="2026-06-11")
        filmed = Y.new_video(b, topic="A tour of the ovens", identity="person", today="2026-06-12")
        filmed["status"] = "filmed"
        Y.save(b, filmed)
        os.makedirs(b.path("Inputs", "Recordings", "shop interview"))
        os.makedirs(b.path("Inputs", "Recordings", "market day"))
        self.write(b, ("Output", "video", "market day", "rough", "rye-loaf.mp4"), "an invented clip")
        plan = {"title": "Open day", "lines": [{"say": "We open at seven.", "shots": []}]}
        self.write(b, ("Output", "video", "films", "open day", "plan.json"), plan)
        self.write(b, ("Output", "video", "films", "the long bake", "plan.json"), dict(plan, title="The long bake"))
        self.write(b, ("Output", "video", "films", "the long bake", "film.mp4"), "an invented film")
        self.write(b, ("Studio", "topic-bank.json"), {"brand": b.id, "topics": [
            {"topic_id": "flat-loaf", "title": "Why a loaf comes out flat", "status": "proposed"},
            {"topic_id": "rye", "title": "Rye, already a post", "status": "approved"},
            {"topic_id": "crust", "title": "What makes a crust crack", "status": "approved"},
            {"topic_id": "old", "title": "An idea we dropped", "status": "cut"}]})
        return ids


# ============================================================================= reading the board
class TestAnEmptyBrand(BoardCase):
    def test_every_stage_is_there_and_empty_and_nothing_is_called_unreadable(self):
        new = brands.create("new-shop", "New Shop")
        board = self.look(new)
        self.assertEqual([s["title"] for s in board["stages"]],
                         ["Ideas and topics", "Being written or made", "Waiting on you", "Ready to make or send",
                          "Filmed or made", "Scheduled, or saved to post by hand", "Out"])
        self.assertEqual([s["items"] for s in board["stages"]], [[]] * 7)
        self.assertEqual([(k["count"], k["could_not_read"]) for k in board["kinds"]], [(0, [])] * 6)
        self.assertEqual(board["turned_down"], [])
        self.assertEqual(board["top"]["attention"], [])
        self.assertTrue(board["top"]["tomorrow"].startswith("Nothing is scheduled for tomorrow (Wednesday 2 Jan)"))

    def test_looking_writes_nothing_and_creates_nothing(self):
        self.one_of_each()
        for brand in (brands.create("new-shop", "New Shop"), self.bakery):
            shutil.rmtree(brand.state_dir, ignore_errors=True)
            before = snapshot(brand.home)
            self.look(brand)
            self.assertEqual(snapshot(brand.home), before)


class TestOneOfEachKind(BoardCase):
    maxDiff = None

    def test_every_kind_of_work_lands_in_its_stage_with_a_plain_label(self):
        self.one_of_each()
        board = self.look()
        self.assertEqual(self.where(board), {
            ("post", "Rye is out at seven."): "yours",
            ("post", "The oven is on at four."): "ready",
            ("post", "Saturday class has two places."): "scheduled",
            ("post", "We sold out by nine."): "out",
            ("post", "A post nobody wanted."): "down",
            ("script", "A pitch to decide"): "yours",
            ("script", "Said yes, not written"): "making",
            ("script", "Ready for the camera"): "ready",
            ("script", "Already filmed"): "made",
            ("script", "An idea turned down"): "down",
            ("youtube", "Knowing when dough has proofed"): "ideas",
            ("youtube", "A tour of the ovens"): "made",
            ("clips", "shop interview"): "ideas",
            ("clips", "market day"): "making",
            ("film", "Open day"): "making",
            ("film", "The long bake"): "made",
            ("topic", "Why a loaf comes out flat"): "ideas",
            ("topic", "What makes a crust crack"): "ideas",
            ("topic", "An idea we dropped"): "down",
        })                                              # the approved topic "rye" is a post now, so it is not listed twice
        items = [i for s in board["stages"] for i in s["items"]] + board["turned_down"]
        self.assertEqual({i["label"] for i in items}, {"post", "script", "clips", "YouTube video", "film", "topic idea"})
        self.assertTrue(all(i["state"] for i in items))                   # every card says where it stands, in words
        self.assertEqual({k["kind"]: k["count"] for k in board["kinds"]},
                         {"post": 4, "script": 4, "clips": 2, "youtube": 2, "film": 2, "topic": 2})
        said = json.dumps(board)
        self.assertNotIn("\u2014", said)
        self.assertNotIn(self.tmp.name, said)                             # no folder path reaches the page

    def test_a_script_changed_after_its_check_is_not_shown_as_ready_to_film(self):
        ids = self.pitches(["Ready for the camera"])
        path, text = self.written(ids[0])
        self.said_yes(ids[0])
        self.assertEqual(self.where(self.look())[("script", "Ready for the camera")], "ready")
        Path(path).write_text(text.replace("rarely the flour", "never the flour"), encoding="utf-8")
        board = self.look()
        self.assertEqual(self.where(board)[("script", "Ready for the camera")], "making")
        self.assertIn("needs checking again", board["stages"][1]["items"][0]["state"])
        self.assertEqual(M.find(M.load(self.bakery, WEEK), ids[0])["status"], "validated")    # looking moved nothing

    def test_a_posts_card_names_its_network_as_people_do(self):
        self.batch(self.bakery, [self.post(self.bakery, p, platform=p, approved=False, status="lint_pass") for p in ("twitter", "facebook")],
                   name="week-1.json")
        said = {i["ref"].split("|")[1]: i["detail"].split(", ")[0] for s in self.look()["stages"] for i in s["items"]}
        self.assertEqual(said, {"twitter": "X", "facebook": "Facebook"})

    def test_a_post_links_to_the_review_page_only_when_its_batch_is_open_there(self):
        self.batch(self.bakery, [self.post(self.bakery, "p 1", approved=False, status="lint_pass")], name="week-1.json")
        card = self.look(in_review={"week-1.json"})["stages"][2]["items"][0]
        self.assertEqual(card["link"], "/#p%201")
        self.assertEqual(self.look()["stages"][2]["items"][0]["link"], "")


class TestWorkThatCannotBeRead(BoardCase):
    def test_a_damaged_record_says_could_not_read_and_the_rest_of_the_board_still_shows(self):
        b = self.bakery
        self.one_of_each()
        self.write(b, ("Studio", "scripts", WEEK, "manifest.json"), "{ this is not a record")
        self.write(b, ("Output", "video", "films", "open day", "plan.json"), "[]")
        self.write(b, ("Output", "youtube", "2026-06-11-knowing-when-dough-has-proofed", "brief.json"), "nonsense")
        self.write(b, ("Studio", "topic-bank.json"), "nonsense")
        board = self.look()
        scripts = self.kind(board, "script")
        self.assertEqual(scripts["count"], 0)
        self.assertEqual(len(scripts["could_not_read"]), 1)               # unreadable, and said so: never just "none"
        self.assertIn(WEEK, scripts["could_not_read"][0])
        self.assertEqual((self.kind(board, "film")["count"], len(self.kind(board, "film")["could_not_read"])), (1, 1))
        self.assertEqual((self.kind(board, "youtube")["count"], len(self.kind(board, "youtube")["could_not_read"])), (1, 1))
        self.assertEqual((self.kind(board, "topic")["count"], len(self.kind(board, "topic")["could_not_read"])), (0, 1))
        self.assertEqual((self.kind(board, "post")["count"], self.kind(board, "post")["could_not_read"]), (4, []))
        for k in board["kinds"]:
            for why in k["could_not_read"]:
                self.assertNotIn("Traceback", why)
                self.assertNotIn(self.tmp.name, why)

    def test_a_batch_of_posts_that_cannot_be_read_is_named_and_the_others_still_show(self):
        b = self.bakery
        self.batch(b, [self.post(b, "ok", approved=False, status="lint_pass")], name="week-1.json")
        self.write(b, ("Output", "batches", "week-2.json"), "{ broken")
        posts = self.kind(self.look(), "post")
        self.assertEqual(posts["count"], 1)
        self.assertIn("week-2.json", posts["could_not_read"][0])

    def test_a_damaged_posting_record_makes_every_post_unreadable_not_absent(self):
        b = self.bakery
        self.batch(b, [self.post(b, "ok")], name="week-1.json")
        self.write(b, ("_state", "posting-ledger.json"), "{ broken")
        self.assertEqual(os.path.dirname(b.path("_state", "x")), b.state_dir)
        board = self.look()
        self.assertEqual(O.overview(b, now=NOW)["next_step"]["code"], "record-damaged")
        posts = self.kind(board, "post")
        self.assertEqual((posts["count"], len(posts["could_not_read"])), (0, 1))
        self.assertTrue(board["top"]["problem"])
        self.assertEqual(board["top"]["tomorrow"], "Could not check what is scheduled for tomorrow.")


class TestTheTopOfTheBoardIsTheOverview(BoardCase):
    def test_the_next_step_and_what_needs_attention_are_shown_as_the_overview_gives_them(self):
        b = self.bakery
        self.batch(b, [self.post(b, "look", approved=False, status="lint_pass")], name="week-1.json")
        self.write(b, ("Output", "batches", "week-2.json"), "{ broken")
        o = O.overview(b, now=NOW)
        top = self.look()["top"]
        self.assertEqual(top["next_step"], o["next_step"]["sentence"])
        self.assertEqual(top["attention"], [p["what"] for p in o["problems"]] + o["warnings"])
        self.assertTrue(top["attention"])
        self.assertTrue(top["problem"])

    def test_it_asks_the_overview_once_and_works_nothing_out_again(self):
        given = O.overview(self.bakery, now=NOW)
        given["next_step"] = {"code": "plan", "sentence": "A sentence only the overview could have written."}
        given["problems"] = [{"code": "x", "what": "Something the overview noticed."}]
        given["tomorrow"] = {"day": "2030-01-02", "count": 2}
        with mock.patch.object(O, "overview", return_value=given) as asked:
            top = self.look()["top"]
        asked.assert_called_once()
        self.assertEqual(top["next_step"], "A sentence only the overview could have written.")
        self.assertEqual(top["attention"], ["Something the overview noticed."])
        self.assertEqual(top["tomorrow"], "2 posts go out tomorrow (Wednesday 2 Jan).")
        self.assertFalse(top["problem"])


# ============================================================================= one script, and deciding
class TestReadingAScript(BoardCase):
    def test_a_written_script_shows_its_exact_words_and_its_teleprompter_text(self):
        ids = self.pitches(["Ready for the camera"])
        path, text = self.written(ids[0])
        self.said_yes(ids[0])
        s = B.script(self.bakery, WEEK, ids[0])
        self.assertEqual(s["text"], text)                                 # word for word, nothing tidied
        entry = M.find(M.load(self.bakery, WEEK), ids[0])
        tele = Path(SP.file_in_batch(self.bakery, WEEK, entry["teleprompter_file"])).read_text(encoding="utf-8")
        self.assertEqual(s["teleprompter"], tele)
        self.assertIn("A dense loaf is rarely the flour.", s["teleprompter"])
        self.assertEqual((s["teleprompter_note"], s["can"], s["state"]), ("", ["filmed", "edit", "send_back", "undo_yes"], "ready to film"))

    def test_an_out_of_date_teleprompter_is_shown_with_a_warning(self):
        ids = self.pitches(["Ready for the camera"])
        path, text = self.written(ids[0])
        Path(path).write_text(text.replace("rarely the flour", "never the flour"), encoding="utf-8")
        s = B.script(self.bakery, WEEK, ids[0])
        self.assertIn("out of date", s["teleprompter_note"])
        self.assertIn("rarely the flour", s["teleprompter"])

    def test_a_pitch_shows_the_idea_and_says_nothing_is_written_yet(self):
        ids = self.pitches(["A pitch to decide"])
        s = B.script(self.bakery, WEEK, ids[0])
        self.assertIsNone(s["text"])
        self.assertIsNone(s["teleprompter"])
        self.assertEqual(s["can"], ["approve", "cut"])
        self.assertIn({"name": "What is seen first", "value": "Two cut loaves, one dense, one open"}, s["pitch"])
        self.assertIn({"name": "Words on screen at the start", "value": "Dense loaf? Check the proof"}, s["pitch"])


class TestDecidingOnAPitch(BoardCase):
    def setUp(self):
        BoardCase.setUp(self)
        self.sid = self.pitches(["A pitch to decide"])[0]

    def status(self):
        return M.find(M.load(self.bakery, WEEK), self.sid)["status"]

    def rev(self):
        return B.script(self.bakery, WEEK, self.sid)["rev"]

    def test_a_yes_goes_through_the_function_the_scripts_command_runs(self):
        with mock.patch.object(scripts_cli, "do_approve", wraps=scripts_cli.do_approve) as verb:
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                after = B.decide(self.bakery, WEEK, self.sid, self.rev(), "approve")
        verb.assert_called_once()
        brand, asked = verb.call_args[0]
        self.assertEqual((brand.id, asked.batch, asked.scripts, asked.cut, asked.all), ("maple-and-main", WEEK, [self.sid], None, False))
        self.assertEqual(said.getvalue(), "")                             # the command's own lines stay off the page
        self.assertEqual((self.status(), after["status"], after["can"]), ("approved", "approved", ["undo"]))
        entry = M.find(M.load(self.bakery, WEEK), self.sid)
        self.assertTrue(entry["approved_at"])
        self.assertTrue(os.path.isfile(SP.file_in_batch(self.bakery, WEEK, entry["script_file"])))   # its starter file
        sheet = Path(self.bakery.path("Studio", "scripts", WEEK, "pitches.md")).read_text(encoding="utf-8")
        self.assertIn("| yes |", sheet)

    def test_a_decision_made_on_an_old_view_is_refused_and_nothing_is_written(self):
        old = self.rev()
        M.record_details(self.bakery, WEEK, self.sid, {"angle": "A new angle written after the page was drawn"})
        before = snapshot(self.bakery.home)
        for stale in (old, "", None, 7):
            with self.assertRaises(Refusal) as cm:
                B.decide(self.bakery, WEEK, self.sid, stale, "approve")
            self.assertEqual(cm.exception.status, 409)
            self.assertEqual(cm.exception.extra["script"]["rev"], self.rev())       # the fresh script rides along
        self.assertEqual(snapshot(self.bakery.home), before)
        self.assertEqual(self.status(), "pitched")

    def test_a_no_moves_it_to_turned_down_and_undo_brings_it_back(self):
        B.decide(self.bakery, WEEK, self.sid, self.rev(), "cut")
        self.assertEqual(self.status(), "cut")
        board = self.look()
        self.assertEqual([i["title"] for i in board["turned_down"]], ["A pitch to decide"])
        self.assertEqual(self.kind(board, "script")["count"], 0)
        after = B.decide(self.bakery, WEEK, self.sid, self.rev(), "undo")
        self.assertEqual((self.status(), after["can"]), ("pitched", ["approve", "cut"]))
        B.decide(self.bakery, WEEK, self.sid, self.rev(), "approve")
        B.decide(self.bakery, WEEK, self.sid, self.rev(), "undo")
        self.assertEqual(self.status(), "pitched")
        sheet = Path(self.bakery.path("Studio", "scripts", WEEK, "pitches.md")).read_text(encoding="utf-8")
        self.assertIn("| waiting |", sheet)

    def test_only_what_the_scripts_record_allows_is_offered_or_accepted(self):
        self.written(self.sid)                                            # written and checked: the idea is settled
        self.assertEqual(B.script(self.bakery, WEEK, self.sid)["can"], ["words_yes", "edit", "send_back"])
        for decision in ("approve", "cut", "undo"):
            with self.assertRaises(Refusal) as cm:
                B.decide(self.bakery, WEEK, self.sid, self.rev(), decision)
            self.assertEqual(cm.exception.status, 409)
        with self.assertRaises(Refusal):
            B.decide(self.bakery, WEEK, self.sid, self.rev(), "recorded")
        self.assertEqual(self.status(), "validated")


# ============================================================================= the page and its server
@needs_flask
class TestTheBoardOnTheWeb(BoardCase):
    def client(self, brand=None, paths=None, board=True):
        from smf.studio.review.server import create_app
        from smf.studio.review_cli import all_batches
        brand = brand or self.bakery
        client = create_app(brand, all_batches(brand) if paths is None else paths, board=board).test_client()
        client.environ_base["HTTP_ORIGIN"] = "http://localhost"          # a browser says which page a change comes from
        return client

    def test_the_page_is_served_locked_down_like_the_review_page(self):
        r = self.client().get("/board")
        self.assertEqual(r.status_code, 200)
        self.assertIn("<title>Social Media Factory</title>", r.get_data(as_text=True))
        with self.client().get("/board-details") as old:
            self.assertIn("Social Media Factory board", old.get_data(as_text=True))
        policy = r.headers["Content-Security-Policy"]
        self.assertIn("default-src 'none'", policy)
        self.assertNotIn("http", policy)
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        r.close()

    def test_a_brand_with_no_posts_still_gets_its_board_and_the_review_page_says_why_it_is_shut(self):
        c = self.client()
        board = c.get("/api/board").get_json()
        self.assertEqual(board["brand"]["id"], "maple-and-main")
        self.assertFalse(board["review_open"])
        r = c.get("/api/batch")
        self.assertEqual(r.status_code, 404)
        self.assertIn("no batch to review yet", r.get_json()["error"])
        from smf.studio.review.server import create_app
        page = c.get("/")                                                  # opened by itself: no Home to go to, and no bar
        self.assertEqual(page.status_code, 200)
        self.assertIn("has no posts yet", page.get_data(as_text=True))
        self.assertNotIn('href="/', page.get_data(as_text=True).replace('href="/mc/app.css"', ""))
        with self.assertRaises(Refusal):                                  # the review command itself is unchanged
            create_app(self.bakery, [])

    def test_posts_link_through_and_the_review_page_beside_the_board_works(self):
        self.one_of_each()
        self.write(self.bakery, ("Output", "batches", "week-2.json"), "{ broken")
        c = self.client()                                # the damaged batch stops them opening together,
        board = c.get("/api/board").get_json()           # so the review page opens the newest one that does open
        self.assertIn("week-2.json", self.kind(board, "post")["could_not_read"][0])
        self.assertTrue(board["review_open"])
        links = {i["title"]: i["link"] for s in board["stages"] for i in s["items"] if i["kind"] == "post"}
        self.assertEqual(links["Rye is out at seven."], "/#look")
        self.assertEqual(c.get("/api/post/look").get_json()["post"]["id"], "look")

    def test_it_opens_only_its_own_brand(self):
        clinic_ids = self.pitches(["Why heel pain comes back"], brand=self.clinic, batch="clinic week")
        self.pitches(["A pitch to decide"])
        c = self.client()
        r = c.get("/api/board/script/clinic%20week/" + clinic_ids[0])          # the other brand's batch is not here
        self.assertEqual(r.status_code, 404)
        self.assertNotIn("heel", r.get_data(as_text=True))
        # the other brand's batch, copied into this brand's folder, is refused at the door
        shutil.copytree(self.clinic.path("Studio", "scripts", "clinic week"),
                        self.bakery.path("Studio", "scripts", "clinic week"))
        r = c.get("/api/board/script/clinic%20week/" + clinic_ids[0])
        self.assertEqual(r.status_code, 404)
        self.assertIn("belongs to", r.get_json()["error"])
        self.assertNotIn("heel", r.get_data(as_text=True))
        rev = B.script(self.clinic, "clinic week", clinic_ids[0])["rev"]
        r = c.post("/api/board/script/clinic%%20week/%s/decide" % clinic_ids[0], json={"rev": rev, "decision": "approve"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(M.find(M.load(self.clinic, "clinic week"), clinic_ids[0])["status"], "pitched")
        board = c.get("/api/board").get_json()
        self.assertNotIn("heel", json.dumps(board))
        self.assertIn("clinic week", self.kind(board, "script")["could_not_read"][0])
        self.assertEqual(self.kind(board, "script")["count"], 1)
        for sneaky in ("..%2F..%2Fstride-physio%2FStudio%2Fscripts%2Fclinic%20week", "..", "%2Fetc"):
            r = c.get("/api/board/script/%s/01" % sneaky)
            self.assertNotEqual(r.status_code, 200)
            self.assertNotIn("heel", r.get_data(as_text=True))

    def test_a_person_reads_then_decides_and_a_stale_page_is_refused(self):
        sid = self.pitches(["A pitch to decide"])[0]
        c = self.client()
        url = "/api/board/script/week%%201/%s" % sid
        shown = c.get(url).get_json()["script"]
        self.assertEqual((shown["title"], shown["can"]), ("A pitch to decide", ["approve", "cut"]))
        M.record_details(self.bakery, WEEK, sid, {"angle": "Changed behind the page's back"})
        r = c.post(url + "/decide", json={"rev": shown["rev"], "decision": "approve"})
        self.assertEqual(r.status_code, 409)
        self.assertIn("changed after the page showed it", r.get_json()["error"])
        fresh = r.get_json()["script"]
        self.assertEqual(M.find(M.load(self.bakery, WEEK), sid)["status"], "pitched")
        r = c.post(url + "/decide", json={"decision": "approve"})              # no rev at all
        self.assertEqual(r.status_code, 409)
        r = c.post(url + "/decide", json={"rev": fresh["rev"], "decision": "approve"})
        self.assertEqual((r.status_code, r.get_json()["script"]["status"]), (200, "approved"))
        r = c.post(url + "/decide", json={"rev": r.get_json()["script"]["rev"], "decision": "undo"})
        self.assertEqual((r.status_code, r.get_json()["script"]["status"]), (200, "pitched"))

    def test_a_decision_from_another_site_or_in_another_shape_is_turned_away(self):
        sid = self.pitches(["A pitch to decide"])[0]
        c = self.client()
        url = "/api/board/script/week%%201/%s/decide" % sid
        rev = B.script(self.bakery, WEEK, sid)["rev"]
        r = c.post(url, json={"rev": rev, "decision": "approve"}, headers={"Origin": "https://elsewhere.example"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(c.post(url, data="decision=approve", content_type="text/plain").status_code, 415)
        self.assertEqual(c.post(url, json={"rev": rev, "decision": "publish"}).status_code, 400)
        self.assertEqual(c.get(url).status_code, 405)                     # looking at an address decides nothing
        self.assertEqual(M.find(M.load(self.bakery, WEEK), sid)["status"], "pitched")


class TestTheBoardPageFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = PAGE.read_text(encoding="utf-8")

    def test_it_asks_the_internet_for_nothing_and_loads_only_mission_controls_stylesheet(self):
        rest = self.html.replace(SVG_NAMESPACE, "")
        self.assertEqual(re.findall(r"https?://\S*", rest, flags=re.I), [])
        self.assertEqual(re.findall(r"""(?:src|href)\s*=\s*["']?//""", rest), [])
        self.assertEqual(re.findall(r"<script[^>]*\bsrc\b|@import|@font-face|url\(", self.html), [])
        self.assertNotIn("prefers-color-scheme", self.html)
        self.assertEqual(re.findall(r'rel="stylesheet" href="([^"]*)"', self.html), ["mc/app.css"])
        self.assertIn('<meta name="viewport" content="width=device-width, initial-scale=1">', self.html)

    def test_words_from_files_are_never_turned_into_page_code_and_no_pop_up_is_used(self):
        self.assertEqual(re.findall(r"innerHTML|insertAdjacentHTML|document\.write|\beval\(|alert\(|confirm\(", self.html), [])
        self.assertNotIn("\u2014", self.html)

    def test_the_only_changes_it_can_send_are_a_decision_new_words_or_a_note_on_a_script_or_brought_in_item(self):
        self.assertEqual(self.html.count('method: "POST"'), 1)             # inside the one helper every call uses
        self.assertEqual(re.findall(r"call\(([^()]+(?:\([^()]*\))?[^()]*?), payload\)", self.html),
                         ["path", 's.earlier ? "api/board/earlier" : scriptPath(s) + "/" + what'])   # the helper itself, and the one place that sends
        self.assertIn("payload.rev = s.rev;", self.html)
        self.assertEqual(sorted(set(re.findall(r'change\(\w+, "(\w+)"', self.html))), ["decide", "edit", "note"])
        self.assertEqual(re.findall(r'change\(s, "", (\w+)\)', self.html), ["extra"])   # brought-in work, from a button


class TestTheVerb(BoardCase):
    def test_board_is_a_command_and_it_needs_a_brand(self):
        self.assertIn("board", cli.VERBS)
        for args in (["board"], ["board", "--brand", "no-such-brand"]):
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                self.assertEqual(cli.main(args), 1)
            self.assertNotIn("Traceback", said.getvalue())
            self.assertTrue(said.getvalue().strip())


if __name__ == "__main__":
    unittest.main()
