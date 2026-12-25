"""What waits on the person is one number: on Home, in the path, and on Board details.

    python -m unittest tests.test_one_count -v

Every brand, script, post and video here is invented.
"""
from __future__ import annotations

import copy
import os
import re
import shutil
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from smf import brands
from smf.board_all import path as PA
from smf.studio import posts as P
from smf.video import deliver as VD
from smf.video import variants as VV
from tests.test_guidance import Drawn
from tests.test_mission import BAKERY, MissionCase, needs_flask

NODE = shutil.which("node")
UMBRELLAS = "wicklow-umbrellas"
COUNTED = ("Write", "Film, or make pictures", "Check and say yes")          # the steps of the path that Home has tasks for


@needs_flask
class CountCase(MissionCase):
    def umbrellas(self):
        """A brand with nothing left to look over but this: one script to film and three delivered clips nobody has checked."""
        b = brands.create(UMBRELLAS, "Wicklow Umbrellas", copy.deepcopy(self.BAKERY_ANSWERS))
        soon = (datetime.now(timezone.utc) + timedelta(days=4)).strftime("%Y-%m-%dT%H:%M:%SZ")
        done = [self.post(b, "out-%d" % n, text="A dry day, number %d." % n, status="posted", approved=False) for n in range(3)]
        self.batch(b, done + [self.post(b, "by-hand", text="Turning inside out?", when=soon, status="exported", approved=False)], "week-4.json")
        sid = self.pitches(["The umbrella past saving"], brand=b, batch="late")[0]
        self.written(sid, brand=b, batch="late")
        self.said_yes(sid, brand=b, batch="late")
        os.makedirs(b.path("Inputs", "Recordings", "workshop talk"))
        clips = []
        for version in "abc":
            path = VV.variants_dir(b, "workshop talk", "rib__%s.mp4" % version)
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text("an invented clip, " + version, encoding="utf-8")
            clips.append({"from": os.path.relpath(path, b.home).replace(os.sep, "/"), "outcome": "delivered", "clip": "rib", "version": version,
                          "file": os.path.basename(path), "sha256": P.file_sha256(path)})
        self.write(b, ("Output", "video", "workshop talk", "variants", "deliveries.json"), {"deliveries": [{"videos": clips}]})
        inbox = Path(VD.inbox_for(b, "workshop talk"))
        inbox.mkdir(parents=True, exist_ok=True)
        (inbox / VD.MANIFEST_FILE).write_text("{}", encoding="utf-8")
        return b

    def home(self, brand):                                      # one brand's card on Home
        return next(c for c in self.get("/api/snapshot?refresh=1")["clients"] if c["key"] == brand)

    def board(self, brand):
        return self.get("/b/%s/api/board" % brand)

    def column(self, board, key="yours"):
        return next(s["items"] for s in board["stages"] if s["key"] == key)

    def one_number(self, brand):
        """The number on Home, after seeing that it is the same everywhere it is said."""
        card, board = self.home(brand), self.board(brand)
        home = sum(t["n"] for t in card["tasks"]["you"])
        steps = dict(zip([name for name, _what, _steps in PA.STEPS], card["path"]))
        path = sum(int(n) for name in COUNTED if steps[name]["state"] == "waiting on you"
                   for n in re.findall(r"(?:^|; )(\d+) (?:script|post|finished)", steps[name]["detail"]))
        marked = [i["title"] for b in card["batches"] for i in b["items"] if i.get("waits")]
        self.assertEqual({"path": path, "column": len(self.column(board)), "headline": board["top"].get("waiting"), "boxes": len(marked)},
                         dict.fromkeys(("path", "column", "headline", "boxes"), home))
        self.assertEqual(sorted(i["title"] for i in self.column(board)), sorted(marked))
        shown = [i["kind"] for s in board["stages"] for i in s["items"]]
        self.assertEqual({k["kind"]: k["count"] for k in board["kinds"]}, {k["kind"]: shown.count(k["kind"]) for k in board["kinds"]})
        for t in card["tasks"]["you"]:
            self.assertEqual(card["path"][t["step"]]["says"], "Waiting on you", t)
        return home


class TestOneCount(CountCase):
    def test_a_script_to_film_and_clips_to_check_are_four_everywhere(self):
        self.umbrellas()
        card, board = self.home(UMBRELLAS), self.board(UMBRELLAS)
        self.assertEqual([(t["verb"], t["n"]) for t in card["tasks"]["you"]], [("Film", 1), ("Check", 3)])
        self.assertEqual((card["path"][4]["says"], card["path"][4]["detail"]), ("Waiting on you", "3 finished videos to check"))
        self.assertEqual((card["path"][3]["says"], card["path"][3]["detail"]), ("Waiting on you", "1 script ready to film"))
        self.assertEqual(sorted(i["label"] for i in self.column(board)), ["finished video"] * 3 + ["script"])
        self.assertEqual({i["link"] for i in self.column(board) if i["label"] == "finished video"}, {"/board#final"})
        flow = {s["stage"]: (s["state"], s["detail"]) for s in board["top"]["flow"]}
        self.assertEqual(flow["compliance"], ("waiting on you", "3 finished videos to check"))
        self.assertEqual(self.one_number(UMBRELLAS), 4)

    def test_the_next_step_has_the_same_number_of_videos_and_says_it_once(self):
        b = self.umbrellas()
        film = Path(b.path("Output", "video", "films", "rain", "film.mp4"))
        film.parent.mkdir(parents=True)
        film.write_bytes(b"an invented film")                   # the overview counts the three clips; Home has the film too
        self.press("recorded", ["script:late|01"], client=UMBRELLAS)
        said = "4 finished videos are waiting for you to watch."
        real = self.M.B.board

        def board_says(*args):                                  # nothing else comes first, such as an account to link
            data = real(*args)
            data["top"].update(code="check-videos", next_step="3 finished videos are waiting for you to watch. Shall I open the page where you say yes or send them back?")
            return data
        with mock.patch.object(self.M.B, "board", side_effect=board_says):
            card, board = self.home(UMBRELLAS), self.board(UMBRELLAS)
        self.assertEqual((card["next"]["sentence"], card["next"]["go"]), (said, "final"))
        self.assertTrue(board["top"]["next_step"].startswith(said), board["top"]["next_step"])
        self.assertEqual(sorted(t["n"] for t in card["tasks"]["you"] if t["verb"] == "Check"), [1, 3])
        self.assertEqual(sum("finished video" in r["detail"] for r in card["path"]), 1)
        self.assertEqual(self.one_number(UMBRELLAS), 4)

    def test_a_press_moves_every_number(self):
        self.umbrellas()
        clips = [i["id"] for b in self.home(UMBRELLAS)["batches"] for i in b["items"] if i["id"].startswith("video:")]
        self.press("ok", clips[:1], client=UMBRELLAS)
        self.assertEqual(self.one_number(UMBRELLAS), 3)
        self.press("ok", clips[1:], client=UMBRELLAS)
        self.assertEqual(self.one_number(UMBRELLAS), 1)
        self.assertEqual(self.home(UMBRELLAS)["path"][4]["says"], "Done")
        self.press("made", ["script:late|01"], client=UMBRELLAS, made="solo")          # no longer theirs to film
        self.assertEqual(self.one_number(UMBRELLAS), 0)
        self.assertNotEqual(self.home(UMBRELLAS)["path"][3]["says"], "Waiting on you")

    def test_work_from_before_ideas_and_posts_are_counted_the_same_way(self):
        self.film()
        self.written(self.pitches(["-", "Why does rye sour?"], batch="week 2")[-1], batch="week 2")
        self.assertGreater(self.one_number(BAKERY), 5)
        parked = next(i for i in self.column(self.board(BAKERY), "making") if i["title"] == "Loaf 6")
        self.assertIn("parked", parked["state"])                # Home does not count a post nobody touched for so long
        kept = [i["title"] for s in self.board(BAKERY)["stages"] for i in s["items"]]
        for title in ("Loaf 1", "Loaf 2", "Loaf 3", "Loaf 5", "Loaf 6", "Rye is out at seven.", "Why is my loaf dense?"):
            self.assertEqual(kept.count(title), 1, title)       # moved to another column, never lost or listed twice

    def test_a_brand_with_nothing_has_nothing_waiting(self):
        brands.create("corner-oven", "Corner Oven")
        self.assertEqual(self.one_number("corner-oven"), 0)

    def test_when_it_cannot_be_counted_the_board_says_so_and_still_shows(self):
        self.write(self.bakery, ("_state", self.M.LOG), "{ not json\n")
        board = self.board(BAKERY)
        self.assertIsNone(board["top"]["waiting"])
        self.assertIn("damaged", " ".join(board["top"]["attention"]))
        self.assertTrue(self.column(board))


class TestTheSteps(unittest.TestCase):
    def test_a_step_nobody_could_read_stays_so_and_what_is_left_is_still_said(self):
        steps = [{"step": "Reviewed and approved", "stage": "compliance", "state": state, "detail": detail}
                 for state, detail in (("could not check", "a file could not be read"),)]
        tasks = [{"verb": "Check", "n": 1, "what": "finished video · Films"}]
        said = PA.rows(PA.with_tasks(steps, tasks))[4]
        self.assertEqual((said["state"], said["detail"]), ("could not check", "a file could not be read; 1 finished video to check"))
        steps[0].update(state="not yet", detail="1 post being remade")
        said = PA.rows(PA.with_tasks(steps, tasks))[4]
        self.assertEqual((said["state"], said["detail"]), ("waiting on you", "1 post being remade; 1 finished video to check"))
        self.assertEqual(PA.with_tasks([], tasks), [])          # the overview could not read the brand: no path, not a made-up one


@unittest.skipUnless(NODE, "Node draws the pages")
class TestThePagesSayIt(Drawn, CountCase):
    def test_home_and_board_details_say_four(self):
        self.umbrellas()
        with self.client.get("/b/%s/board-details" % UMBRELLAS) as answer:
            page = answer.get_data(as_text=True)
        board = self.draw({"api/board": self.board(UMBRELLAS)}, "showing(document.body)", page)
        self.assertIn("4 in all: 1 script to film, 3 finished videos to check.", board)
        self.assertRegex(board, r"Waiting on you\s*(?:<[^>]*>)*\(4\)")
        self.assertEqual(board.count("Watch it and decide"), 3)
        self.assertNotIn("Nothing right now", board)
        snap = self.get("/api/snapshot")
        snap["clients"] = [c for c in snap["clients"] if c["key"] == UMBRELLAS]
        home = self.draw({"api/snapshot": snap}, "[waitingOnYou(SNAP.clients), cardsFor(SNAP.clients).reduce((a, x) => a + x.n - x.away, 0)]")
        self.assertEqual(home, [4, 4])


if __name__ == "__main__":
    unittest.main()
