"""Mission Control: what it shows, what a press does, and that looking saves nothing.

    python -m unittest tests.test_mission -v

Every brand, script and post here is invented.
"""
from __future__ import annotations

import json
import os
import sys
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands                                                    # noqa: E402
from smf.posting import channels as CH                                    # noqa: E402
from smf.posting.ledger import Ledger                                    # noqa: E402
from smf.studio import earlier as E                                       # noqa: E402
from tests.test_board_all import PageCase, needs_flask                    # noqa: E402
from tests.test_control_room import REL, FinishedCase                     # noqa: E402
from tests.test_overview import snapshot                                  # noqa: E402

BAKERY, CLINIC = "maple-and-main", "stride-physio"


def work(n, stage="draft", **more):
    return dict({"id": "old-%s" % n, "kind": "script", "title": "Loaf %s" % n, "batch": "spring", "stage": stage,
                 "words": "Words for loaf %s." % n, "opening": "A knife", "made": "Filmed by you"}, **more)


def past(n, what, items, **more):
    return dict({"id": "ev%s" % n, "at": "2020-01-0%dT10:00:00Z" % n, "what": what, "items": items, "by": "chat"}, **more)


@needs_flask
class MissionCase(PageCase):
    film = FinishedCase.film

    def setUp(self):
        PageCase.setUp(self)
        from smf.board_all import mission
        self.M = mission
        mission._KEPT.clear()
        rows = [work(1), work(2, "approved"), work(3, "recorded"), work(4, dropped=True), work(5, "idea", kind="topic", words=""),
                work(6, kind="post", made="Posts", updated="2020-01-01T00:00:00Z")]
        history = [past(1, "added", ["old-1", "old-2"]), past(2, "approve", ["old-2"], by="person"),
                   past(3, "approve", ["old-3"]), past(4, "filmed", ["old-3"], by="editor"), past(5, "drop", ["old-4"], note="Twice")]
        self.bring(rows, history)

    def bring(self, rows, history=()):
        for name, lines in (("w", rows), ("h", history)):
            Path(self.tmp.name, name).write_text("".join(json.dumps(r) + "\n" for r in lines), encoding="utf-8")
        E.bring_in(self.bakery, os.path.join(self.tmp.name, "w"), os.path.join(self.tmp.name, "h"), confirm=True)

    def get(self, url, status=200):
        answer = self.client.get(url)
        self.assertEqual(answer.status_code, status, answer.get_data(as_text=True)[:300])
        return answer.get_json()

    def press(self, op, ids, status=200, client=BAKERY, **more):
        answer = self.client.post("/api/action", json=dict({"client": client, "op": op, "ids": ids}, **more))
        self.assertEqual(answer.status_code, status, answer.get_json())
        return answer.get_json()

    def undo(self, event, status=200):
        answer = self.client.post("/api/undo", json={"client": BAKERY, "event": event})
        self.assertEqual(answer.status_code, status, answer.get_json())
        return answer.get_json()

    def items(self):
        return {i["id"]: dict(i, made=b["made"]) for c in self.get("/api/snapshot")["clients"] if c["key"] == BAKERY
                for b in c["batches"] for i in b["items"]}

    def stage(self, item):
        return self.items()[item]["stage"]

    def script(self):
        return "script:week 1|" + self.sid


class TestLooking(MissionCase):
    def test_every_brand_is_there_with_its_own_work_and_no_one_elses(self):
        out = self.get("/api/snapshot")
        cards = {c["key"]: c for c in out["clients"]}
        self.assertEqual(set(cards), {BAKERY, CLINIC})
        self.assertNotIn("Loaf", json.dumps(cards[CLINIC]))
        self.assertEqual(cards[CLINIC]["tasks"]["alerts"], [])             # no work yet is not a feed that ran dry
        found = self.items()
        self.assertEqual({i: found[i]["stage"] for i in found if i.startswith("earlier:")},
                         {"earlier:old-1": "draft", "earlier:old-2": "approved", "earlier:old-3": "recorded",
                          "earlier:old-5": "idea", "earlier:old-6": "draft"})
        self.assertEqual((found[self.script()]["stage"], found[self.script()]["flags"]), ("idea", ["your yes"]))
        self.assertIn("stale", found["earlier:old-6"]["flags"])
        verbs = {t["verb"] for t in cards[BAKERY]["tasks"]["you"]}
        self.assertEqual(verbs, {"Film", "Approve", "Look over"})
        self.assertEqual(list(out["made"]), list(self.M.MADE))              # the rows stay in this order on the page

    def test_looking_writes_nothing(self):
        self.film()
        before = snapshot(self.tmp.name)
        for url in ("/", "/api/snapshot?refresh=1", "/api/version", "/api/history", "/api/calendar", "/mc/app.js", "/mc-logo",
                    "/api/item?client=%s&id=earlier:old-1" % BAKERY, "/video/%s?file=%s" % (BAKERY, REL)):
            with self.client.get(url) as answer:
                self.assertLess(answer.status_code, 300, url)
        self.assertEqual(snapshot(self.tmp.name), before)

    def test_a_damaged_brand_says_so_and_hides_no_other(self):
        Path(self.clinic.path(brands.MASTER)).write_text("{ not json", encoding="utf-8")
        cards = {c["key"]: c for c in self.get("/api/snapshot")["clients"]}
        self.assertIn("damaged", cards[CLINIC]["error"])
        self.assertTrue(cards[BAKERY]["connected"])
        self.assertTrue(self.get("/api/history"))
        self.assertEqual(self.get("/api/calendar")["could_not_read"], [CLINIC])

    def test_a_damaged_file_is_never_called_nothing(self):
        self.write(self.bakery, ("Output", "batches", "week-9.json"), "{ not json")
        card = next(c for c in self.get("/api/snapshot")["clients"] if c["key"] == BAKERY)
        self.assertIn("not the whole picture", card["tasks"]["alerts"][0]["text"])
        self.assertIn("week-9.json", " ".join(s["note"] for s in card["sources"] if not s["ok"]))

    def test_scripts_saved_where_no_batch_is_are_named(self):
        self.write(self.bakery, ("Studio", "scripts", "loose", "rye.md"), "Hello")
        self.write(self.bakery, ("Studio", "scripts", "loose", "README.md"), "x")
        found = self.get("/api/snapshot")["unread"]
        self.assertEqual([(u["client"], u["files"], u["example"]) for u in found], [(BAKERY, 1, "rye.md")])

    def test_the_calendar_says_why_a_post_did_not_go_out(self):
        now = datetime(2030, 1, 10, 15, tzinfo=timezone.utc)
        on = [{"platform": "instagram", "identity": "person"}]
        entry = lambda i, day, kind="": {"id": i, "when": "2030-01-%s 09:00" % day, "text_start": "Rye again", "title": "Rye",
                                         "on": on, "kind": kind, "problem": kind and "why", "published": not kind}
        with CH.state_file(self.bakery).edit() as data:
            data["last"] = {"checked_at": "2030-01-10T12:00:00Z", "checked_local": "2030-01-10 07:00", "could_not_read": [],
                            "problems": [], "calendar": [entry("1", "08"), entry("2", "09", "refused"),
                                                         entry("3", "09", "needs-confirmation")]}
        rows = [{"captured_at": "2030-01-09T00:00:00Z", "capture_date": "2030-01-09", "brand": BAKERY, "identity": "person",
                 "platform": p, "post_id": p, "published_at": "2030-01-08T14:05:00Z", "text": t, "url": "", "metrics": {"views": 5}}
                for p, t in (("instagram", "Rye"), ("linkedin", "Only the network knows"))]
        self.write(self.bakery, ("_state", "metrics", "2030-01.jsonl"), "".join(json.dumps(r) + "\n" for r in rows))
        out = self.M.calendar([BAKERY], now=now)
        self.assertEqual(sorted(f["status"] for f in out["failed"]), ["ERROR", "WAITING"])
        went = [(p["platform"], p["title"]) for p in out["posts"] if p["status"] == "posted"]
        self.assertEqual(went, [("instagram", "Rye"), ("linkedin", "Only the network knows")])      # each post once
        got = self.M._build(BAKERY, now)["results"]
        self.assertEqual((got["posted_total"], got["median_views"]), (2, 5))
        home = self.M._build(BAKERY, now)["failed"]                         # Home gets the same two, without opening the Calendar
        self.assertEqual(sorted((f["status"], f["platform"], f["day"]) for f in home),
                         [("ERROR", "instagram", "2030-01-09"), ("WAITING", "instagram", "2030-01-09")])
        self.assertEqual(self.M._build(BAKERY, now + timedelta(days=61))["failed"], [])

    def test_home_leaves_out_a_refusal_that_was_put_right_and_keeps_every_other(self):
        now = datetime(2030, 1, 10, 15, tzinfo=timezone.utc)
        led = Ledger(self.bakery)

        def send(pid, refused, day="09"):
            post = self.post(self.bakery, pid, text="Rye %s." % pid, when="2030-01-%sT14:00:00Z" % day)
            key, why = led.reserve(post, "metricool", 101, batch="w.json")
            self.assertIsNone(why)
            led.mark_failed(key, "the login expired") if refused else led.mark_sent(key, "id-" + pid)
            return post
        posts = [send(pid, True) for pid in ("again", "no", "waits", "held")]
        send("again", False, "11")                                          # went out with a new time
        send("waits", True, "12")                                           # tried twice, refused twice: one post
        send("in-no-batch", True)                                           # a short, or a batch file that is gone
        posts[1].status, posts[3].status = "rejected", "blocked"
        self.batch(self.bakery, posts, "w.json")
        titles = lambda rows: sorted(f["title"] for f in rows)
        self.assertEqual(titles(self.M._build(BAKERY, now)["failed"]), ["Rye held.", "Rye in-no-batch.", "Rye waits."])
        self.assertEqual(len(self.M.calendar([BAKERY], now=now)["failed"]), 6)              # the Calendar keeps the whole record


class TestPressing(MissionCase):
    def test_approve_undo_and_the_history_of_it(self):
        ev = self.press("approve", ["earlier:old-1"])
        self.assertEqual(self.stage("earlier:old-1"), "approved")
        self.undo(ev["id"])
        self.assertEqual(self.stage("earlier:old-1"), "draft")
        self.undo(ev["id"], 409)
        top = self.get("/api/history?client=" + BAKERY)[:2]
        self.assertEqual({e["op"] for e in top}, {"approve", "undo"})
        self.assertTrue(next(e for e in top if e["op"] == "approve")["undone_at"])
        ops = [e["op"] for e in self.get("/api/history?client=" + BAKERY) if e["ts"] > "2021"]
        self.assertEqual(len(ops), 2)                                      # one press is one line, not two

    def test_words_that_changed_since_they_were_shown_are_not_approved(self):
        one = self.get("/api/item?client=%s&id=earlier:old-1" % BAKERY)
        edit = self.client.post("/api/edit", json={"client": BAKERY, "id": "earlier:old-1", "text": "New words.", "visual": "A spoon"})
        self.assertEqual(edit.status_code, 200)
        now = self.get("/api/item?client=%s&id=earlier:old-1" % BAKERY)
        self.assertEqual(now["script"], {"text": "New words.", "visual": "A spoon"})
        self.press("approve", ["earlier:old-1"], 409, seen={"earlier:old-1": one["digest"]})
        self.assertEqual(self.stage("earlier:old-1"), "draft")
        self.assertTrue(self.press("approve", ["earlier:old-1"], seen={"earlier:old-1": now["digest"]})["reviewed"])
        self.undo(edit.get_json()["id"], 409)                             # the newer press comes first

    def test_a_person_changing_words_on_set_can_still_film_them(self):
        say = lambda text: self.client.post("/api/edit", json={"client": BAKERY, "id": "earlier:old-2", "text": text, "visual": ""}).get_json()
        first, second = say("One."), say("Two.")
        self.assertEqual(self.stage("earlier:old-2"), "approved")
        self.undo(second["id"])
        now = self.get("/api/item?client=%s&id=earlier:old-2" % BAKERY)
        self.assertEqual((now["script"]["text"], self.stage("earlier:old-2")), ("One.", "approved"))
        self.press("recorded", ["earlier:old-2"])
        self.undo(first["id"], 409)
        self.assertEqual(self.stage("earlier:old-2"), "recorded")

    def test_send_back_needs_a_reason_and_leaves_the_queue(self):
        self.press("changes", ["earlier:old-1"], 409)
        ev = self.press("changes", ["earlier:old-1"], note="Too long")
        self.assertIn("needs changes", self.items()["earlier:old-1"]["flags"])
        self.undo(ev["id"])
        self.assertNotIn("needs changes", self.items()["earlier:old-1"]["flags"])

    def test_filmed_reopened_dropped_switched_and_noted(self):
        for op, want, more in (("recorded", "recorded", {}), ("reopen", "draft", {})):
            ev = self.press(op, ["earlier:old-2"], **more)
            self.assertEqual(self.stage("earlier:old-2"), want)
            self.undo(ev["id"])
            self.assertEqual(self.stage("earlier:old-2"), "approved")
        ev = self.press("made", ["earlier:old-2"], made="solo")
        self.assertEqual(self.items()["earlier:old-2"]["made"], "solo")
        self.undo(ev["id"])
        self.assertEqual(self.items()["earlier:old-2"]["made"], "filmed")
        self.press("note", ["earlier:old-2"], note="Take 2 was best")
        ev = self.press("drop", ["earlier:old-2"])
        self.assertNotIn("earlier:old-2", self.items())
        self.undo(ev["id"])
        self.assertEqual(self.stage("earlier:old-2"), "approved")

    def test_a_script_made_here_goes_through_its_own_checks(self):
        ev = self.press("approve", [self.script()])
        self.assertEqual(self.items()[self.script()]["flags"], [])
        self.undo(ev["id"])
        self.assertEqual(self.items()[self.script()]["flags"], ["your yes"])
        self.press("recorded", [self.script()], 409)                       # nothing to film yet

    def test_the_final_check(self):
        self.film()
        item = "video:" + REL
        self.assertEqual(self.items()[item]["flags"], ["to check"])
        self.press("changes", [item], 409)
        ev = self.press("ok", [item])
        self.assertEqual(self.items()[item]["flags"], ["ok to post"])
        self.undo(ev["id"])
        self.assertEqual(self.items()[item]["flags"], ["to check"])
        self.press("changes", [item], note="Sound drops")
        self.assertEqual(self.items()[item]["flags"], ["needs changes"])

    def test_what_happened_before_the_move_reads_as_it_did_and_can_be_undone(self):
        old = {e["id"]: e for e in self.get("/api/history?client=" + BAKERY) if e["ts"] < "2021"}
        added = old["before:ev1"]
        self.assertEqual((added["op"], added["titles"], added["by"]["kind"], added["can_undo"]),
                         ("added", ["Loaf 1", "Loaf 2"], "chat", False))
        self.assertEqual([old["before:ev%d" % n]["by"]["kind"] for n in (2, 4)], ["person", "editor"])
        for event, item, want in ((2, 2, "draft"), (4, 3, "approved"), (3, 3, "draft"), (5, 4, "draft")):
            self.undo("before:ev%d" % event)
            self.assertEqual(self.stage("earlier:old-%d" % item), want, event)
        self.undo("before:ev2", 409)
        self.undo("before:nothing", 404)
        self.assertTrue(next(e for e in self.get("/api/history") if e["id"] == "before:ev2")["undone_at"])

    def test_something_newer_is_never_undone_by_an_old_line(self):
        self.press("recorded", ["earlier:old-2"])
        self.undo("before:ev2", 409)
        self.assertEqual(self.stage("earlier:old-2"), "recorded")

    def test_a_half_finished_batch_says_what_was_saved(self):
        said = self.press("approve", ["earlier:old-1", "earlier:old-3"], 409)["error"]
        self.assertIn("1 of 2 were saved", said)
        self.assertNotIn("Nothing was changed", said)
        self.assertEqual(self.stage("earlier:old-1"), "approved")

    def test_a_script_listed_by_title_only_can_be_approved(self):
        self.bring([work(7, words="", opening="")])
        ev = self.press("approve", ["earlier:old-7"])
        self.assertEqual(self.stage("earlier:old-7"), "approved")
        self.undo(ev["id"])
        self.assertEqual(self.stage("earlier:old-7"), "draft")

    def test_what_must_be_checked_is_shown_beside_the_words(self):
        self.bring([work(7, search="soft rolls", searches="90", check="For Ann to confirm:\n- the oven")])
        d = self.get("/api/item?client=%s&id=earlier:old-7" % BAKERY)["detail"]
        self.assertEqual((d["keyword"], d["volume"], d["check_note"]), ("soft rolls", "90", "For Ann to confirm:\n- the oven"))

    def test_nothing_wrong_strange_or_from_outside_gets_through(self):
        before = snapshot(self.tmp.name)
        for op, ids, more, status in (("explode", ["earlier:old-1"], {}, 400), ("approve", [], {}, 400), ("approve", ["gone"], {}, 409),
                                      ("approve", ["earlier:old-1"], {"client": CLINIC}, 409),
                                      ("approve", ["earlier:old-1"], {"client": "../x"}, 404),
                                      ("made", ["earlier:old-1"], {"made": "post"}, 400), ("made", ["earlier:old-6"], {"made": "solo"}, 400)):
            self.press(op, ids, status, **more)
        body = {"client": BAKERY, "op": "approve", "ids": ["earlier:old-1"]}
        self.assertEqual(self.client.post("/api/action", json=body, headers={"Origin": "http://elsewhere.test"}).status_code, 403)
        self.assertEqual(self.client.post("/api/action", data="x", content_type="text/plain").status_code, 415)
        self.assertEqual(snapshot(self.tmp.name), before)

    def test_a_damaged_record_of_presses_stops_the_press_and_is_said(self):
        path = Path(self.bakery.state_dir, self.M.LOG)
        path.write_text("{ broken\n", encoding="utf-8")
        self.press("approve", ["earlier:old-1"], 409)
        card = next(c for c in self.get("/api/snapshot")["clients"] if c["key"] == BAKERY)
        self.assertIn("damaged", card["error"])
        self.assertEqual(path.read_text(encoding="utf-8"), "{ broken\n")


class TestThePageItself(MissionCase):
    def test_no_words_from_a_file_can_become_page_code(self):
        with self.client.get("/") as page:
            policy, text = page.headers["Content-Security-Policy"], page.get_data(as_text=True)
        self.assertIn("script-src 'self';", policy)
        self.assertNotRegex(text, r"<script(?![^>]*\bsrc=)|\son\w+=")
        self.assertNotIn("http", text.replace("http://www.w3.org", ""))

    def test_one_brands_own_address_shows_that_brand_only(self):
        out = self.get("/b/%s/api/snapshot" % BAKERY)
        self.assertEqual([c["key"] for c in out["clients"]], [BAKERY])
        self.get("/b/%s/api/item?client=%s&id=x" % (BAKERY, CLINIC), 404)
        for page in ("board", "board-details"):
            with self.client.get("/b/%s/%s" % (BAKERY, page)) as answer:
                self.assertEqual(answer.status_code, 200)

    def test_this_computers_own_brand_order_and_lines(self):
        usual = [c["key"] for c in self.get("/api/snapshot")["clients"]]
        last = usual[-1]
        with unittest.mock.patch.object(self.M, "_look", return_value={"brands": {last: "Personal brand", "gone": "x"}}):
            got = self.get("/api/snapshot")["clients"]
        self.assertEqual([c["key"] for c in got], [last] + usual[:-1])
        self.assertEqual([c["kind"] for c in got][:2], ["Personal brand", "Client"])

    def test_a_hidden_brand_leaves_the_all_brands_page_but_still_opens(self):
        with unittest.mock.patch.object(self.M, "_look", return_value={"hidden": [BAKERY]}):
            self.assertNotIn(BAKERY, [c["key"] for c in self.get("/api/snapshot")["clients"]])
            self.assertEqual([c["key"] for c in self.get("/b/%s/api/snapshot" % BAKERY)["clients"]], [BAKERY])

    def test_a_damaged_brands_own_calendar_and_history_do_not_fail(self):
        Path(self.bakery.home, brands.MASTER).write_text("{ broken", encoding="utf-8")
        self.assertEqual(self.get("/api/calendar?client=" + BAKERY)["could_not_read"], [BAKERY])
        self.assertEqual(self.get("/api/history?client=" + BAKERY), [])
        self.get("/api/item?client=%s&id=x" % BAKERY, 409)

    def test_this_computers_own_name_and_logo(self):
        from smf.board_all import appicon
        self.assertEqual((appicon.HOST, appicon.PORT), (self.S.review.HOST, self.S.PORT))         # the app opens this page
        self.assertEqual(self.get("/api/snapshot")["helper"], "Your AI")
        with self.client.get("/mc-logo") as answer:
            self.assertEqual(answer.status_code, 204)

    def test_the_settings_file_is_read_and_a_damaged_one_changes_nothing(self):
        look = Path(self.M.LOOK)
        look.write_text(json.dumps({"helper": "Ada", "logo": "../mark.svg", "hidden": [BAKERY]}), encoding="utf-8")
        Path(self.tmp.name, ".factory").mkdir(exist_ok=True)
        Path(self.tmp.name, ".factory", "mark.svg").write_text("<svg/>", encoding="utf-8")
        with unittest.mock.patch.object(self.M.bootstrap, "ROOT", self.tmp.name):
            out = self.get("/api/snapshot")
            self.assertEqual((out["helper"], [c["key"] for c in out["clients"]]), ("Ada", [CLINIC]))
            with self.client.get("/mc-logo") as answer:
                self.assertEqual((answer.status_code, answer.data), (200, b"<svg/>"))
        look.write_text("{ broken", encoding="utf-8")
        out = self.get("/api/snapshot")
        self.assertEqual((out["helper"], len(out["clients"])), ("Your AI", 2))


class TestTheReviewPagesDecisions(MissionCase):
    """What was decided on the review page is in History: which decision, on which post, and when."""

    def decide(self):
        from smf.studio import posts as P
        from smf.studio.review import store
        posts = [self.post(self.bakery, pid, text=text, approved=False, status="lint_pass", platform=on, sourcing="passed")
                 for pid, on, text in (("a", "linkedin", "Rye rests overnight."), ("b", "facebook", "Two kinds of flour."),
                                       ("c", "twitter", "The oven is on at four."), ("d", "facebook", "Ask us about spelt."))]
        path = self.batch(self.bakery, posts, name="week-7.json")
        book = store.BatchStore(self.bakery, [path])
        clock = iter("2030-01-02T09:%02d:00Z" % n for n in range(60))
        with unittest.mock.patch.object(store, "now_iso", side_effect=lambda: next(clock)):
            rev = lambda pid: book.one(pid)["rev"]
            book.mark_seen("d", book.one("d")["content_sha"])
            book.edit("a", rev("a"), text="Rye rests for a day.")
            one = book.one("a")
            book.approve("a", one["rev"], one["content_sha"], acknowledged=True)
            book.reject("b", rev("b"), "Not us")
            book.undo("b", rev("b"))
            book.remake("c", rev("c"), "Shorter, please", kind="words")
            book.remake("d", rev("d"), "", kind="image")
        return P, path

    def rows(self, url="/api/history?client=" + BAKERY):
        return [e for e in self.get(url) if e["what"].startswith("Post")]

    def test_every_kind_is_listed_newest_first_with_its_post_and_its_time(self):
        self.decide()
        rows = self.rows()
        self.assertEqual([(e["what"], e["titles"][0], e["note"]) for e in rows], [
            ("Post on Facebook sent back for a new picture", "Ask us about spelt.", ""),
            ("Post on X sent back for new words", "The oven is on at four.", "Shorter, please"),
            ("Post on Facebook: decision undone", "Two kinds of flour.", "Undid turning down. Post on Facebook: Two kinds of flour."),
            ("Post on Facebook turned down", "Two kinds of flour.", "Not us"),
            ("Post on LinkedIn approved", "Rye rests for a day.", ""),
            ("Post on LinkedIn edited", "Rye rests overnight.", "")])                 # the words as they stood when it was decided
        self.assertEqual([e["op"] for e in rows], ["changes", "changes", "undo", "drop", "approve", "edit"])
        self.assertEqual({e["by"]["kind"] for e in rows}, {"person"})
        self.assertFalse(any(e["can_undo"] for e in rows))                              # that is done on the review page
        self.assertEqual([bool(e.get("undone_at")) for e in rows], [False, False, False, True, False, False])
        times = [e["ts"] for e in rows]
        self.assertEqual(times, sorted(times, reverse=True))
        self.assertTrue(all(t.startswith("2030-01-02T09:") for t in times))

    def test_all_brands_lists_them_too_and_another_brand_never_does(self):
        self.decide()
        self.assertEqual(self.rows("/api/history"), self.rows())
        self.assertEqual(self.rows("/api/history?client=" + CLINIC), [])

    def test_reading_them_marks_nothing_as_seen(self):
        self.decide()
        before = snapshot(self.tmp.name)
        self.assertEqual(len(self.rows()), 6)
        self.get("/api/snapshot?refresh=1")
        self.assertEqual(snapshot(self.tmp.name), before)

    def test_a_post_that_left_its_batch_keeps_its_line_and_another_brands_batch_shows_none(self):
        P, path = self.decide()
        posts, meta = P.load_batch(path, BAKERY)
        P.save_batch([p for p in posts if p.id != "c"], path, meta)
        self.assertIn(("Post sent back for new words", ["The oven is on at four."]), [(e["what"], e["titles"]) for e in self.rows()])
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        data["meta"]["brand"] = CLINIC
        Path(path).write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.rows(), [])


class TestWhatAPersonReads(MissionCase):
    """Things found by pressing every control: words and looks that misled."""

    def served(self, name):
        with self.client.get(name) as answer:
            return answer.get_data(as_text=True)

    def test_one_of_something_is_not_called_scripts(self):
        card = next(c for c in self.get("/api/snapshot")["clients"] if c["key"] == BAKERY)
        said = [t["what"] for t in card["tasks"]["you"] if t["n"] == 1]
        self.assertIn("approved script · spring", said)
        self.assertNotRegex(" ".join(said), r"\b(scripts|posts|videos|ideas) ·")

    def test_history_says_what_an_undo_took_back(self):
        note = self.undo(self.press("approve", ["earlier:old-1"])["id"])["note"]
        self.assertEqual(note, "Undid the approval: Loaf 1")

    def test_an_idea_is_not_said_to_have_failed_a_check_it_has_no_words_for(self):
        with unittest.mock.patch.object(self.M, "_checker", return_value="could not be read"):
            detail = self.get("/api/item?client=%s&id=%s" % (BAKERY, self.script().replace(" ", "%20").replace("|", "%7C")))["detail"]
        self.assertEqual((detail["pitch"], detail["checker"]), (True, ""))

    def test_a_brand_with_no_posts_answers_its_own_address_in_words(self):
        with self.client.get("/b/%s/" % CLINIC) as answer:
            text = answer.get_data(as_text=True)
            self.assertEqual((answer.status_code, answer.mimetype), (404, "text/html"), text)
        self.assertIn('href="/b/%s/board"' % CLINIC, text)

    def test_a_day_still_to_come_is_not_when_something_changed(self):
        self.bring([work(7, updated="2099-01-19T09:00:00Z"),
                    work(8, "approved", updated="2099-01-19T09:00:00Z", approved_at="2020-02-02T09:00:00Z")])
        found = self.items()
        self.assertEqual([found["earlier:old-%d" % n]["updated"] for n in (7, 8)], [None, "2020-02-02T09:00:00Z"])

    def test_undo_is_only_offered_where_it_puts_something_back(self):
        whats = [w for w in E.WHATS if w != "undo"]
        self.bring([work(7)], [dict(past(1, w, ["old-7"]), id="x-" + w) for w in whats])
        offered = {e["id"][len("before:x-"):] for e in self.get("/api/history?client=" + BAKERY)
                   if e["id"].startswith("before:x-") and e["can_undo"]}
        self.assertEqual(offered, {"approve", "send_back", "filmed", "reopen", "drop", "note"})

    def test_everything_that_waits_has_someone_it_waits_on(self):
        self.film()
        self.press("changes", ["video:" + REL], note="Sound drops")                      # a finished video, sent back
        self.press("approve", [self.script()])                                           # an idea with a yes, not written yet
        post = lambda n, stage, **more: work(n, stage, **dict({"kind": "post", "made": "Posts", "batch": "words"}, **more))
        self.bring([post(10, "draft"), post(11, "approved"), post(12, "recorded"), post(13, "finished"),
                    post(14, "draft", sent_back="Too long"), work(15, "idea", batch="words", sent_back="Not us"),
                    work(16, "approved", made="AI solo", batch="words"), post(17, "scheduled"), post(18, "posted")])
        tasks = next(c for c in self.get("/api/snapshot")["clients"] if c["key"] == BAKERY)["tasks"]
        said = {(t["verb"], t["what"]) for t in tasks["you"] + tasks["others"] if t["what"].endswith("· words")}
        self.assertEqual(said, {("Look over", "post · words"), ("", "approved by you, ready to post · words"), ("Finish", "post · words"),
                                ("Fix", "post sent back · words"), ("Fix", "idea sent back · words"),
                                ("Render", "approved AI video · words")})
        self.assertEqual([t["n"] for t in tasks["others"] if t["what"].startswith("approved by you, ready to post · words")], [2])
        waiting = [i for i in self.items().values() if i["stage"] not in ("scheduled", "posted")
                   and (i["flags"] or i["stage"] != "idea" or i["id"].startswith("script:"))]          # a bare idea waits on nobody
        self.assertEqual(sum(t["n"] for t in tasks["you"] + tasks["others"]), len(waiting))
        look = {t["batch"]: t["review"] for t in tasks["you"] if t["verb"] == "Look over"}
        self.assertEqual(look.pop("words"), "board-details")                 # the review page does not hold brought-in posts
        self.assertEqual(set(look.values()), {True})

    def test_the_screens_name_the_brand_the_day_and_who_it_waits_on(self):
        app, decide, cal = (self.served("/mc/%s.js" % n) for n in ("app", "decide", "calendar"))
        self.assertNotIn(".name.split(' ')[0]", app + decide + cal)          # "The Tin Whistle Shop" is not "The"
        self.assertIn("wait[x.stage] = (wait[x.stage] || 0) + x.n - x.away", app)        # the mark follows what waits on them
        self.assertIn("r.window_posts && !r.median_views", app)              # no views saved is not "nothing beat the median"
        self.assertIn(".prow.named .who,.card2 .fmt{overflow-wrap:anywhere}", self.served("/mc/app.css"))       # a long one-word name stays in its column
        self.assertIn("One brand at a time. This is ", decide)
        self.assertIn("${[failedDays(fs), ", cal)
        self.assertIn("ps.every(p => p.status === 'posted'", cal)            # bold only when it went out
        self.assertIn("p.status === 'scheduled' && new Date(p.time) > Date.now()", cal)   # queued means still to come
        self.assertIn("160px repeat(7,minmax(160px,1fr))", self.served("/mc/app.css"))   # every stage fits a 1440 screen

    def test_the_page_stays_readable(self):
        css, app = self.served("/mc/app.css"), self.served("/mc/app.js")
        self.assertIn("align-self:flex-start;max-width:100%}", self.served("/"))    # the move menu stays in its card
        self.assertIn(".toast .btn{background:transparent", css)             # not white words on a white button
        self.assertIn(".appbar nav{order:3;flex-basis:100%;flex-wrap:wrap}", css)          # a phone keeps the menu
        self.assertIn(".split,.split.even,.rv{grid-template-columns:1fr}", css)
        self.assertIn("Not the whole picture.", app)                        # not on Home and Calendar only
        self.assertIn("Nothing in the pipeline yet.", app)
        self.assertIn("!/^(video|film):/.test(i.id)", self.served("/mc/review.js"))     # a finished video is no script
        self.assertIn("(fcIdx + 1) % fcQueue().length", self.served("/mc/calendar.js"))  # Skip on the last one moves


if __name__ == "__main__":
    unittest.main()
