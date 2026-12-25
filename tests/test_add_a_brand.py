"""Add a brand from the brand menu: no setup's answers are ever lost, and none reach another brand.

    python -m unittest tests.test_add_a_brand -v

Every brand and answer here is invented.
"""
from __future__ import annotations

import json
import os
import threading
import unittest
from pathlib import Path
from unittest import mock

from smf import brands
from smf.board_all import door
from smf.onboarding_page import session as S, whats_next
from tests import example_board, test_app_shell as shell
from tests.test_mission import BAKERY, MissionCase
from tests.test_one_door import DoorCase, needs_flask, said
from tests.test_overview import snapshot


def name(value):
    return {"value": value, "status": "confirmed", "source": "typed", "tapped": True}


@needs_flask
class AddCase(DoorCase):
    def setUp(self):
        super().setUp()

        def run_alone(args, _log):                                  # the same command, on a thread of this test
            self.started.append(args)
            kw = {"setup": args[args.index("--setup") + 1]} if "--setup" in args else {}
            runner = threading.Thread(target=self.page.serve, daemon=True, kwargs=dict(layout="steps", open_browser=False, from_app=True, **kw))
            runner.start()
            self.addCleanup(self.end, runner)
            return mock.Mock(**{"poll.side_effect": lambda: None if runner.is_alive() else 0})
        self.started = []
        patch = mock.patch.object(door, "run_alone", run_alone)
        patch.start()
        self.addCleanup(patch.stop)

    def press(self, mark="", status=200):
        got, body, _heads = self.ask("POST", "/api/setup/open", {"setup": mark})
        self.assertEqual(got, status, body)
        return S.load_session()

    def say(self, key, value):
        self.assertEqual(self.ask("POST", self.inside("api/answer"), {"key": key, "answer": value})[0], 200)

    def answers(self, session=None):
        return S.load_intake(session or S.load_session())["answers"]

    def snap(self):
        return json.loads(self.ask("GET", "/api/snapshot")[1])

    def material(self, session, file):
        folder = Path(S.material_dir(None, S.load_intake(session)))
        (folder / file).write_text(file, encoding="utf-8")
        return folder


class TestNoSetupIsLost(AddCase):
    def test_a_new_setup_opens_empty_and_a_second_press_opens_no_other(self):
        before = snapshot(self.bakery.home)
        self.assertEqual(self.snap()["setups"], [])
        first = self.press()
        self.assertEqual((self.answers(), first["brand"]), ({}, None))              # nothing from the open brand
        self.assertEqual(self.ask("GET", "/onboarding")[2]["Location"], self.inside())
        self.assertEqual(self.press()["code"], first["code"])                       # still empty: the same one
        self.assertEqual((len(self.started), self.snap()["setups"]), (1, []))
        self.assertEqual(snapshot(self.bakery.home), before)                        # and an existing brand is not touched

    def test_both_setups_keep_their_answers_and_either_can_be_carried_on_with(self):
        first = self.press()
        self.say("name", name("Kayak Hire"))
        typed = {"inputs": {"f-what_you_do-value": "Half days"}}
        self.assertEqual(self.ask("POST", self.inside("api/typing"), {"field": "what_you_do", "rev": 1, "snap": typed})[0], 200)
        second = self.press()                                                       # the page asked first; this is "Start a new brand"
        self.assertEqual(self.answers(), {})
        self.say("name", name("Tall Pine Pottery"))
        self.assertNotEqual(first["intake"], second["intake"])
        both = {s["name"]: s for s in self.snap()["setups"]}
        self.assertEqual({n: s["state"] for n, s in both.items()}, {"Kayak Hire": "answering", "Tall Pine Pottery": "answering"})
        back = self.press(both["Kayak Hire"]["mark"])
        self.assertEqual((back["intake"], self.answers()["name"]["value"]), (first["intake"], "Kayak Hire"))    # its own file, not a copy
        self.assertEqual(S.load_intake(back)["typing"]["what_you_do"], typed)
        self.assertEqual(self.answers(second)["name"]["value"], "Tall Pine Pottery")
        self.assertEqual(len(self.snap()["setups"]), 2)
        status, page, _heads = self.ask("GET", "/setup/%s/" % second["code"])       # an old tab says where to go, not nothing
        self.assertEqual(status, 404)
        self.assertIn("choose Add a brand", page)

    def test_it_is_still_there_after_the_computer_was_off(self):
        self.press()
        self.say("business_start", {"what": "kayak hire", "where": "Loch Example", "status": "confirmed", "source": "typed", "origin": "person"})
        S.request_stop()
        self.until(lambda: not S.server_answers(S.load_session()), "it never closed")
        [kept] = self.snap()["setups"]
        self.assertEqual((kept["name"], kept["state"]), ("kayak hire, Loch Example", "answering"))
        self.assertIn("choose Add a brand", self.ask("GET", self.inside())[1])
        self.press(kept["mark"])
        self.assertEqual(self.answers()["business_start"]["what"], "kayak hire")

    def test_two_in_one_second_have_a_file_each(self):
        with mock.patch.object(S, "datetime", mock.Mock(wraps=S.datetime, **{"now.return_value": S.datetime(2030, 1, 2, 3, 4, 5)})):
            files = {S.new_session(0, S.blank_intake(), layout="steps")["intake"] for _ in range(3)}
        self.assertEqual({S.setup_mark(f) for f in files}, {"20300102-030405", "20300102-030405-2", "20300102-030405-3"})

    def test_only_a_known_setup_and_only_this_page_can_open_one(self):
        self.press("20200101-000000", 404)
        self.press("../../Client/maple-and-main", 404)
        self.assertEqual(self.ask("POST", "/api/setup/open", {"setup": 1})[0], 400)
        self.assertEqual(self.ask("POST", "/api/setup/open", {"setup": ""}, Origin="http://evil.example")[0], 403)
        self.assertEqual(self.started, [])

    def test_a_brand_being_changed_is_listed_only_once_something_was_changed(self):
        self.onboard(draft=None, brand=BAKERY)
        self.assertEqual((self.snap()["setups"], self.snap()["setup_brand"]), ([], BAKERY))
        self.say("what_you_do", name("Bread, slowly."))
        [kept] = self.snap()["setups"]
        self.assertEqual((kept["brand"], kept["name"]), (BAKERY, self.bakery.name))
        self.press()
        self.assertEqual((self.answers(), self.snap()["setup_brand"]), ({}, None))
        self.assertEqual(self.press(kept["mark"])["brand"], BAKERY)
        self.assertEqual(self.answers()["what_you_do"]["value"], "Bread, slowly.")


class TestNoTwoBrandsMix(AddCase):
    def finished(self, called):
        self.press()
        self.say("name", name(called))
        self.finish()
        return S.load_session()

    def test_each_new_brand_gets_only_its_own_files_and_answers(self):
        first = self.press()
        self.say("name", name("Kayak Hire"))
        here = self.material(first, "kayaks.txt")
        second = self.finished("Tall Pine Pottery")
        there = self.material(second, "pots.txt")
        self.assertNotEqual(here, there)
        waiting = Path(S.material_dir())                                            # and the chat's next new brand gets another
        self.assertNotIn(waiting, (here, there))
        pottery = brands.create("tall-pine-pottery", "Tall Pine Pottery")
        code, words = said("onboard-page", "--keep-answers", pottery.id)
        self.assertEqual(code, 0, words)
        self.assertEqual(os.listdir(pottery.path("Inputs", "Material")), ["pots.txt"])
        self.assertEqual(S.read_json(S.brand_answers_path(pottery))["answers"]["name"]["value"], "Tall Pine Pottery")
        self.assertEqual([s["name"] for s in self.snap()["setups"]], ["Kayak Hire"])       # built, so no longer unfinished
        self.assertEqual(os.listdir(here), ["kayaks.txt"])
        code, words = said("onboard-page", "--keep-answers", BAKERY, "--answers-file", second["intake"])     # nor a second time, for another
        self.assertEqual((code, "belong to tall-pine-pottery" in words), (1, True), words)
        self.assertFalse(os.path.exists(S.brand_answers_path(self.bakery)))

    def test_files_the_chat_collected_before_its_setup_never_go_to_one_opened_here(self):
        chat = Path(S.material_dir())
        (chat / "theirs.txt").write_text("x", encoding="utf-8")
        mine = S.load_intake(self.press())
        self.assertEqual(os.listdir(S.material_dir(None, mine)), [])
        self.assertEqual(Path(S.material_dir()), chat)
        session, _runner, _out = self.onboard()                                     # then the chat opens its own
        self.assertEqual(Path(S.material_dir(None, S.load_intake(session))), chat)

    def test_a_brand_built_while_another_setup_is_open_never_takes_that_ones_answers(self):
        first = self.finished("Kayak Hire")
        self.assertEqual(S.wait(limit=0)[0], "complete")
        self.press("", 409)                                                         # its AI has just started on it
        with mock.patch.object(S, "BUILD_TIMEOUT", 0):                              # and is slow
            self.press()
        self.say("name", name("Tall Pine Pottery"))
        out = os.path.join(self.tmp.name, "answers.json")
        old_words = Path(self.tmp.name, "answers-voice-samples.md")
        old_words.write_text("another brand's words", encoding="utf-8")
        self.assertEqual(said("onboard-page", "--brand-answers", out)[0], 1)        # the one on the page is not finished
        code, words = said("onboard-page", "--brand-answers", out, "--setup", S.setup_mark(first["intake"]))
        self.assertEqual(code, 0, words)
        self.assertIn("Name: Kayak Hire", words)
        self.assertFalse(old_words.exists())
        kayak = brands.create("kayak-hire", "Kayak Hire")
        self.assertEqual(said("onboard-page", "--keep-answers", kayak.id)[0], 0)
        self.assertEqual(S.read_json(S.brand_answers_path(kayak))["answers"]["name"]["value"], "Kayak Hire")
        self.finish()
        with self.assertRaisesRegex(S.SessionError, "another setup"):
            S.set_result({"version": 1, "ok": True, "message": "Ready.", "brand": kayak.id})
        self.assertEqual([(s["name"], s["state"]) for s in self.snap()["setups"]], [("Tall Pine Pottery", "ready")])
        with self.assertRaisesRegex(S.SessionError, "not Maple & Main Bakery's"):
            S.setup_of(self.bakery)

    def test_the_wait_says_when_they_opened_another(self):
        first = self.press()
        self.say("name", name("Kayak Hire"))
        turns = []

        def later(_seconds):
            turns.append(self.press()["code"] if not turns else "")
        self.assertEqual(S.wait(limit=30, sleep=later)[0], "another setup")
        self.assertNotEqual(S.load_session()["code"], first["code"])


class TestTheEnding(AddCase):
    def test_it_says_at_once_what_is_left_and_opens_the_brand_only_when_it_is_there(self):
        self.press()
        self.say("name", name("Kayak Hire"))
        self.finish()
        see = lambda: json.loads(self.ask("GET", self.inside("api/session"))[1])
        self.assertEqual((see()["handoff"], see()["build"]), ("backstop", whats_next.BUILD_REQUEST.format(brand="Kayak Hire")))
        self.assertNotIn("kayak-hire", [c["key"] for c in self.snap()["clients"]])
        S.set_result({"version": 1, "ok": True, "message": "Ready.", "brand": "kayak-hire"})
        self.assertEqual(see()["result"]["open"], "")                               # said, but not there
        brands.create("kayak-hire", "Kayak Hire")
        self.assertEqual(see()["result"]["open"], "Kayak Hire")
        self.assertIn("kayak-hire", [c["key"] for c in self.snap()["clients"]])
        self.assertEqual(self.snap()["setups"], [])


@needs_flask
@unittest.skipUnless(shell.NODE, "Node is not on this computer")
class TestTheMenu(MissionCase):
    page = shell.TestThePageItself.page
    MENU = """SNAP = {...DATA.example.snapshot, setups: %s}; let html = ''; const q = document.querySelector; %s
      document.querySelector = s => s === '#swMenu' ? {set innerHTML(v) { html = v; }} : q(s); paintSwitch(); return html;"""

    def test_it_is_always_last_and_says_what_is_unfinished(self):
        one = {"mark": "20300102-030405", "name": "<i>Kayak</i>", "brand": None, "state": "answering", "saved": "2030-01-02T03:04:05+00:00"}
        for clients in ("", "SNAP.clients = [...SNAP.clients, {...SNAP.clients[0], key: 'x', name: 'X'}];"):
            for setups, words in (([], "Five short steps"), ([one], "One setup is not finished yet"), ([one, one], "2 setups are not finished yet")):
                html = self.page(self.MENU % (json.dumps(setups), clients), example_board.build())
                self.assertIn("Add a brand", html.split('class="swopt"')[-1])
                self.assertIn(words, html)

    def test_it_asks_before_it_starts_and_shows_names_as_words(self):
        said_ = self.page("""
          const boxes = []; SNAP = {...DATA.example.snapshot, setups: []};
          document.createElement = () => { const b = {setAttribute() {}, addEventListener() {}, showModal() {}}; boxes.push(b); return b; };
          const s = (name, state, brand = null) => ({mark: '20300102-030405', name, state, brand, saved: SNAP.generated});
          document.querySelector = () => null; toast = () => {};
          asked.length = 0; addBrand(); const posts = [...asked];
          for (const all of [[s('<i>Kayak</i>', 'answering')], [s('Kayak', 'building')], [s('Kayak', 'ready'), s('Maple', 'answering', 'maple')]]) { SNAP.setups = all; addBrand(); }
          return {posts, boxes: boxes.map(b => b.innerHTML)};""", example_board.build())
        self.assertEqual(said_["posts"], [["api/setup/open", "POST"]])               # nothing unfinished: straight in
        asked, building, two = said_["boxes"]
        self.assertIn("&lt;i&gt;Kayak&lt;/i&gt;", asked)
        self.assertNotIn("<i>", asked)
        for words in ("Carry on with it", "Start a new brand", "Not now", "this one is kept"):
            self.assertIn(words, asked)
        self.assertNotIn("Start a new brand", building)
        self.assertIn("changes to Maple", two)
        self.assertEqual(two.count('data-setup="2030'), 2)

    def test_the_first_step_of_a_brand_never_opens_another_brands_setup(self):
        links = self.page("""
          SNAP = {...DATA.example.snapshot, setups: [], setup_open: true}; const c = SNAP.clients[0];
          return [null, 'somebody-else', c.key].map(k => { SNAP.setup_brand = k; return goTo(c, 'setup'); });""", example_board.build())
        self.assertEqual(links, ["#settings", "#settings", "onboarding"])


if __name__ == "__main__":
    unittest.main()
