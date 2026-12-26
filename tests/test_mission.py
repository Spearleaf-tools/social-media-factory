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
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands                                                    # noqa: E402
from smf.posting import channels as CH                                    # noqa: E402
from smf.posting.ledger import Ledger                                    # noqa: E402
from smf.studio import earlier as E                                       # noqa: E402
from smf.studio import posts as P                                         # noqa: E402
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

    def look(self, item, client=BAKERY):
        answer = self.client.get("/api/item", query_string={"client": client, "id": item})
        self.assertEqual(answer.status_code, 200, answer.get_json())
        return answer.get_json()

    def edit(self, item, text, status=200, seen=None, client=BAKERY, **more):
        """Words typed over the version the page shows now, or over the one whose fingerprint is `seen`."""
        answer = self.client.post("/api/edit", json=dict({"client": client, "id": item, "text": text, "visual": "",
                                                          "seen": seen or self.look(item, client)["digest"]}, **more))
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

    def marked(self, pid, when=None, at="2030-01-08T15:00:00Z", now=datetime(2030, 1, 9, 12, tzinfo=timezone.utc)):
        """A post recorded as put up by hand."""
        from smf.posting import hand_posted as H
        self.batch(self.bakery, [self.post(self.bakery, pid, text="By hand, %s." % pid, status="exported", approved=False, when=at)], pid + ".json")
        H.mark_posted(self.bakery, pid, "https://www.instagram.com/p/%s/" % pid, when, confirm=True, now=now)

    def test_typing_in_results_never_takes_away_what_went_out(self):
        from smf.posting import hand_posted as H
        now = datetime(2030, 1, 10, 15, tzinfo=timezone.utc)
        for pid in ("one", "two", "three", "four"):
            self.marked(pid)
        counts = lambda: [self.M._build(BAKERY, now)["results"][k] for k in ("posted_this_month", "posted_30d", "posted_total")]
        self.assertEqual(counts(), [4, 4, 4])
        for pid in ("one", "two"):
            H.save_numbers(self.bakery, pid, ["views=120"], confirm=True, now=now)
        self.assertEqual(counts(), [4, 4, 4])
        self.assertEqual(self.M._build(BAKERY, now)["results"]["window_posts"], 2)
        H.withdraw(self.bakery, "one", confirm=True, now=now)                # its numbers stop counting with it
        self.assertEqual(counts(), [3, 3, 3])

    def test_a_booked_post_that_has_results_went_out(self):
        now = datetime(2030, 1, 10, 15, tzinfo=timezone.utc)
        led, post = Ledger(self.bakery), self.post(self.bakery, "sent", text="Rye on Tuesday.", when="2030-01-08T14:00:00Z")
        key, why = led.reserve(post, "metricool", 101, batch="w.json")
        self.assertIsNone(why)
        led.mark_sent(key, "id-1")
        says = lambda: [(p["status"], p["says"]) for p in self.M.calendar([BAKERY], now=now)["posts"]]
        self.assertEqual(says(), [("scheduled", "Booked, its time has passed")])
        row = {"captured_at": "2030-01-09T00:00:00Z", "capture_date": "2030-01-09", "brand": BAKERY, "identity": "person", "platform": "instagram",
               "post_id": "p", "published_at": "2030-01-08T14:05:00Z", "text": "Rye on Tuesday.", "url": "", "metrics": {"views": 5}}
        self.write(self.bakery, ("_state", "metrics", "2030-01.jsonl"), json.dumps(row) + "\n")
        self.assertEqual(says(), [("posted", "Went out")])
        self.assertEqual(self.M._build(BAKERY, now)["results"]["posted_total"], 1)

    def test_a_result_makes_only_its_own_booking_a_post_that_went_out(self):
        now = datetime(2030, 1, 10, 15, tzinfo=timezone.utc)
        rye, rolls = ("Every morning at seven our bakery puts out " + x for x in ("rye.", "rolls."))
        entry = lambda i, day, text: {"id": i, "when": "2030-01-%s 09:00" % day, "text_start": text[:80], "title": "", "problem": "", "published": False,
                                      "on": [{"platform": "instagram", "identity": "person"}]}
        result = lambda n, day, text, pid="", who="person", how="id", at="14:05": {"captured_at": "2030-01-10T12:00:00Z", "capture_date": "2030-01-10", "brand": BAKERY, "identity": who,
                                                             "platform": "instagram", "post_id": "n%d" % n, "provider_post_id": pid, "linked_by": how if pid else "",
                                                             "published_at": "2030-01-%sT%s:00Z" % (day, at),
                                                             "text": text, "url": "", "metrics": {"views": 5}}

        def look(entries, *results):
            with CH.state_file(self.bakery).edit() as data:
                data["last"] = {"checked_at": "2030-01-10T12:00:00Z", "checked_local": "2030-01-10 07:00", "could_not_read": [], "problems": [], "calendar": entries}
            self.write(self.bakery, ("_state", "metrics", "2030-01.jsonl"), "".join(json.dumps(r) + "\n" for r in results))
            said = {(p["day"][-2:], p["caption"][-6:]): p["says"] for p in self.M.calendar([BAKERY], now=now)["posts"]}
            return said, self.M._build(BAKERY, now)["results"]["posted_total"]
        both, out, due = [entry("8", "08", rye), entry("9", "09", rolls)], "Went out", "Booked, its time has passed"
        half = {("08", "t rye."): out, ("09", "rolls."): due}
        self.assertEqual(look(both, result(1, "08", rye)), (half, 1))                         # by its words
        self.assertEqual(look(both, result(1, "08", "The network changed it.", "8")), (half, 1))          # by its id
        self.assertEqual(look(both, result(1, "08", rye), result(2, "09", rolls)), (dict.fromkeys(half, out), 2))
        self.assertEqual(look([both[1]], result(1, "08", rye)), (half, 1))                     # out before that booking's time, so another post: on its own day
        self.assertEqual(look([both[1]], result(1, "09", rye)), ({("09", "rolls."): due}, 1))  # nobody can say it is that booking, and still one that went out
        self.assertEqual(look([both[1]], result(1, "09", rolls, who="company"))[0], {("09", "rolls."): due})        # another account's
        self.assertEqual(look(both, result(1, "08", "Other words.", "8", "company"))[0][("08", "t rye.")], due)     # an id on another account
        one = [entry("9", "09", rye)]                                                          # booked for 09:00 on the 9th; the same words went out before it
        for day, at in (("05", "14:05"), ("08", "14:05"), ("08", "23:00")):
            for guess in ("", "9"):                                                            # with or without an id guessed from the words
                old, new = result(1, day, rye, guess, how="words", at=at), result(2, "09", rye, guess, how="words")
                self.assertEqual(look(one, old), ({(day, "t rye."): out, ("09", "t rye."): due}, 1), (day, at, guess))
                self.assertEqual(look(one, old, new), ({(day, "t rye."): out, ("09", "t rye."): out}, 2), (day, at, guess))
                self.assertEqual(look(one, new), ({("09", "t rye."): out}, 1))
        self.assertEqual(look([dict(one[0], published=True)], old, new), ({(day, "t rye."): out, ("09", "t rye."): out}, 2))
        twice = [entry("7", "07", rye), entry("8", "08", rye)]                                 # the same words on two days: the one of its day
        self.assertEqual(look(twice, result(1, "08", rye)), ({("07", "t rye."): due, ("08", "t rye."): out}, 1))
        long = "A caption that goes on. " * 6                                                  # only its first 80 characters are on record
        self.assertEqual(look([entry("8", "08", long)], result(1, "08", long)), ({("08", list(look([entry("8", "08", long)])[0])[0][1]): due}, 1))

    def test_a_post_put_up_by_hand_is_not_called_booked_and_a_day_without_a_time_gets_none(self):
        now = datetime(2030, 1, 10, 15, tzinfo=timezone.utc)
        self.marked("done", "2030-01-07")
        self.batch(self.bakery, [self.post(self.bakery, "waits", text="Put me up.", status="exported", approved=False, when="2030-01-12T15:00:00Z", topic_id="rye")], "h.json")
        got = {p["title"]: p for p in self.M.calendar([BAKERY], now=now)["posts"]}
        self.assertEqual((got["Put me up."]["status"], got["Put me up."]["at"]), ("by-hand", "10:00"))
        self.assertEqual((got["By hand, done."]["day"], got["By hand, done."]["at"]), ("2030-01-07", ""))
        flags = {i["title"]: i["flags"] for i in self.items().values()}
        self.assertEqual((flags["Put me up."], flags["By hand, done."]), (["by hand"], []))
        from smf.board_all import plan_view as PV
        self.assertEqual(PV._stands(PV.made_from(self.M.B.board(self.bakery, now=now))["rye"])["words"], "1 post for you to put up by hand")

    def test_the_filming_sheet_for_the_next_day_is_there_and_an_old_one_is_not(self):
        sheet = lambda day, *ids: self.write(self.bakery, ("Studio", "shoots", day, "shoot.json"),
                                             {"schema": 1, "brand": BAKERY, "name": day, "date": day, "scripts": [{"batch": "week 1", "id": i, "sha": "x"} for i in ids]})
        now = datetime(2030, 1, 10, 15, tzinfo=timezone.utc)
        self.assertIsNone(self.M._build(BAKERY, now)["sheet"])
        sheet("2030-01-09", "07"), sheet("2030-01-12", "09"), sheet("2030-01-10", "02", "01")
        self.assertEqual(self.M._build(BAKERY, now)["sheet"], {"day": "2030-01-10", "ids": ["script:week 1|02", "script:week 1|01"]})
        self.write(self.bakery, ("Studio", "shoots", "2030-01-11", "shoot.json"), "{ half")
        card = self.M._build(BAKERY, now)
        self.assertIn("2030-01-11", " ".join(s["note"] for s in card["sources"] if not s["ok"]))
        self.assertEqual(card["sheet"]["day"], "2030-01-10")

    def test_a_topic_planned_as_a_post_is_not_counted_among_the_shorts(self):
        from smf.studio import topics as T
        plan = lambda *on: {"plans": {"person": {"job": "trust", "platform_shapes": {p: {"shape": "x"} for p in on}}}}
        T.save_run(self.bakery, "2030-01-week1", [dict(T.new_topic(title, "a question customers ask", topic_id=title, status="approved"), **more) for title, more in
                                                  (("Read me", plan("linkedin", "tiktok")), ("Watch me", plan("tiktok")), ("Not planned", {}))])
        made = {i["title"]: i["made"] for i in self.items().values() if i["id"].startswith("topic:")}
        self.assertEqual(made, {"Read me": "post", "Watch me": "filmed", "Not planned": "filmed"})

    def test_every_brand_gets_the_same_days_when_one_is_already_in_tomorrow(self):
        answers = json.loads(json.dumps(self.BAKERY_ANSWERS))
        answers["accounts"]["timezone"] = "Pacific/Auckland"
        far = brands.create("tide-clocks", "Tide Clocks", answers)
        self.assertEqual((self.bakery.timezone, far.timezone), ("America/New_York", "Pacific/Auckland"))
        now = datetime(2027, 3, 6, 22, tzinfo=timezone.utc)                 # Saturday in New York, Sunday in Auckland
        self.batch(self.bakery, [self.post(self.bakery, "late", text="Booked late", when="2027-03-20T15:00:00Z", status="exported", approved=False)], "late.json")
        alone = self.M.calendar([BAKERY], now=now)
        both = self.M.calendar([BAKERY, "tide-clocks"], now=now)
        self.assertEqual((both["today"], both["start"]), (alone["today"], alone["start"]))
        self.assertEqual(both["today"], "2027-03-06")                       # a post still to go out today is not shown as past
        self.assertEqual([p["title"] for p in both["posts"] if p["client"] == BAKERY], [p["title"] for p in alone["posts"]])
        self.assertIn("Booked late", [p["title"] for p in both["posts"]])

    def test_the_calendar_has_whole_weeks_and_each_networks_whole_caption(self):
        now = datetime(2030, 1, 10, 15, tzinfo=timezone.utc)                # a Thursday
        led = Ledger(self.bakery)
        words = {"instagram": "Rye again on Saturday. " * 9 + "Come early.", "facebook": "The longer story of our rye. " * 8 + "Doors at seven."}
        posts = [self.post(self.bakery, p, text=t, platform=p, topic_id="rye", when="2030-01-12T15:00:00Z") for p, t in words.items()]
        changed = self.post(self.bakery, "later", text="Buns are back. " * 9, topic_id="buns", when="2030-01-13T15:00:00Z")
        late = self.post(self.bakery, "late", text="Rolls are back at the counter. " * 5, topic_id="rolls", when="2030-01-14T15:00:00Z")
        paragraphs = "Rye is out at seven.\n\nCome early, it goes fast.  Ask for the dark one if you like a sour loaf.\n\n#rye"
        whole, second = (self.post(self.bakery, pid, text=paragraphs, topic_id=pid, when="2030-01-%sT15:00:00Z" % day) for pid, day in (("whole", "16"), ("second", "17")))
        for post in posts + [changed, late, whole, second]:
            key, why = led.reserve(post, "metricool", 101, batch="w.json")
            self.assertIsNone(why)
            led.mark_sent(key, "id-" + post.id)
        changed.text = "Other words entirely, written after it was sent."
        late.text = late.text.strip() + " Not on Monday."                   # the same first 80 characters
        second.text = paragraphs.replace("#rye", "Closed on Monday.")
        waits = self.post(self.bakery, "waits", text="Post me by hand. " * 9, status="exported", approved=False, when="2030-01-15T15:00:00Z")
        self.batch(self.bakery, posts + [changed, late, whole, second, waits], "w.json")
        out = self.M.calendar([BAKERY], now=now)
        self.assertEqual((out["start"], out["days"], datetime.fromisoformat(out["start"]).strftime("%A")), ("2029-12-30", 35, "Sunday"))
        on = lambda day: {p["platform"]: p for p in out["posts"] if p["day"] == day}
        both = on("2030-01-12")
        self.assertEqual({k: p["caption"] for k, p in both.items()}, words)
        self.assertEqual({p["piece"] for p in both.values()}, {"rye"})
        cut = on("2030-01-13")["instagram"]["caption"]                      # what was sent, never the words written since
        self.assertTrue(cut.startswith("Buns are back.") and cut.endswith("\u2026"), cut)
        self.assertEqual(on("2030-01-14")["instagram"]["caption"], ("Rolls are back at the counter. " * 5)[:80] + "\u2026")
        self.assertEqual(on("2030-01-16")["instagram"]["caption"], paragraphs)            # line breaks and all
        self.assertEqual(on("2030-01-17")["instagram"]["caption"], paragraphs[:80] + "\u2026")
        self.assertEqual(on("2030-01-15")["instagram"]["caption"], waits.text)          # nothing was sent: it is the batch's own words

    def test_a_press_reads_again_only_the_brand_it_was_for(self):
        self.get("/api/snapshot")
        with unittest.mock.patch.object(self.M, "_card", side_effect=self.M._card) as read:
            self.get("/api/snapshot?refresh=" + BAKERY)
            self.assertEqual([c.args[0] for c in read.call_args_list], [BAKERY])
            read.reset_mock()
            self.write(self.clinic, ("_state", "note.txt"), "Something was saved for the other one.")
            self.get("/api/snapshot?refresh=" + BAKERY)
            self.assertEqual({c.args[0] for c in read.call_args_list}, {BAKERY, CLINIC})
            read.reset_mock()
            self.get("/api/snapshot?refresh=1")
            self.assertGreaterEqual({c.args[0] for c in read.call_args_list}, {BAKERY, CLINIC})

    def test_the_kept_results_are_the_archive_as_it_stands(self):
        from smf.posting import results as R
        row = lambda pid, at, views, **kw: dict({"brand": BAKERY, "platform": "instagram", "post_id": pid, "captured_at": at, "metrics": {"views": views}}, **kw)
        self.write(self.bakery, ("_state", "metrics", "2030-01.jsonl"), "".join(json.dumps(r) + "\n" for r in (
            row("a", "2030-01-02", 1, provider_post_id="77"), row("b", "2030-01-02", 5), row("a", "2030-01-09", 9), dict(row("x", "2030-01-02", 1), brand="another"))) + "torn\n")
        self.write(self.bakery, ("_state", "metrics", "2030-02.jsonl"), json.dumps(row("b", "2030-02-01", 50)) + "\n")

        def same():
            rows, bad = R.load_archive(self.bakery)
            got, got_bad, ids = R.latest_saved(self.bakery)
            self.assertEqual((got, got_bad, ids), (R.latest_by_post(rows), bad, {str(r["provider_post_id"]) for r in rows if r.get("provider_post_id")}))
            return got
        first = same()
        self.assertEqual({r["post_id"]: r["metrics"]["views"] for r in first}, {"a": 9, "b": 50})
        first[0]["platform"] = "changed by whoever asked"                    # what is kept is not theirs to change
        same()
        from smf.posting import state
        state.append_lines(os.path.join(R.metrics_dir(self.bakery), "2030-02.jsonl"), [row("c", "2030-02-02", 3, provider_post_id="78")])
        self.assertEqual(len(same()), 3)
        os.remove(os.path.join(R.metrics_dir(self.bakery), "2030-01.jsonl"))
        self.assertEqual(len(same()), 2)

    def test_any_month_opens_and_says_what_is_still_to_come_in_the_others(self):
        now = datetime(2030, 1, 10, 15, tzinfo=timezone.utc)
        by_hand = [self.post(self.bakery, "h%s" % n, text="By hand %s." % n, status="exported", approved=False, when=when)
                   for n, when in enumerate(("2030-01-20T15:00:00Z", "2030-03-02T15:00:00Z", "2030-03-31T15:00:00Z", "2030-01-02T15:00:00Z"))]
        self.batch(self.bakery, by_hand, "h.json")
        march = self.M.calendar([BAKERY], "2030-03", now=now)
        self.assertEqual((march["month"], march["start"], march["days"]), ("2030-03", "2030-02-24", 42))       # it needs six weeks
        self.assertEqual([p["day"] for p in march["posts"]], ["2030-03-02", "2030-03-31"])
        self.assertEqual(march["ahead"], [{"month": "2030-01", "posts": 1}, {"month": "2030-03", "posts": 2}])     # one that has passed is not to come
        self.assertEqual(self.M.month_days("2026-02"), (date(2026, 2, 1), 28))
        for wrong in ("2030-13", "soon", "0001-01", "9999-12"):
            self.assertEqual(self.client.get("/api/calendar?month=" + wrong).status_code, 400, wrong)

    def test_an_approved_post_can_be_given_a_day_from_the_calendar(self):
        posts = [self.post(self.bakery, "rye", text="Rye on a day I choose.", when="2030-01-05T14:00:00Z"),
                 self.post(self.bakery, "buns", text="Buns too.", when="2099-02-03T14:00:00Z"),
                 self.post(self.bakery, "unread", text="Nobody said yes to this.", when="2099-02-04T14:00:00Z", approved=False)]
        path = self.batch(self.bakery, posts, "week.json")
        got = self.M.calendar([BAKERY], "2099-02", now=datetime(2030, 2, 1, 15, tzinfo=timezone.utc))      # after rye's time, before buns'
        self.assertEqual({p["id"]: p["day"] for p in got["waiting"]}, {"rye": "", "buns": "2099-02-03"})
        self.assertEqual([(p["id"], p["status"], p["says"]) for p in got["posts"]], [("buns", "planned", "Approved, not booked yet")])
        rev = lambda: P.load_batch(path, BAKERY)[0][0].rev
        ask = lambda **kw: self.client.post("/api/day", json=dict({"client": BAKERY, "batch": "week.json", "id": "rye", "day": "2099-02-10", "rev": rev()}, **kw))
        self.assertEqual(ask(rev=rev() - 1).status_code, 409)                               # a tab that was left open
        said = ask()
        self.assertEqual((said.status_code, said.json["when"]), (200, "2099-02-10 09:00"))
        after = {p.id: p for p in P.load_batch(path, BAKERY)[0]}
        self.assertEqual((after["rye"].scheduled_time_local, after["rye"].status, P.approval_state(after["rye"]), after["rye"].chosen_day),
                         ("2099-02-10 09:00", "approved", "current", True))
        self.assertEqual(ask(day="2099-02-03", at="09:00").status_code, 409)                # buns is there at that minute
        self.assertEqual(ask(day="2099-02-03").json["when"][:10], "2099-02-03")             # so the Factory picks another
        self.assertNotEqual(P.load_batch(path, BAKERY)[0][0].scheduled_time_local, "2099-02-03 09:00")
        for wrong, status in (({"id": "unread"}, 409), ({"id": "gone"}, 409), ({"day": "2020-01-01"}, 409), ({"day": "soon"}, 400), ({"at": "25:99"}, 409), ({"client": CLINIC}, 409)):
            self.assertEqual(ask(**wrong).status_code, status, wrong)
        changed = P.load_batch(path, BAKERY)
        changed[0][0].text = "Other words since the yes."
        P.save_batch(changed[0], path, changed[1])
        self.assertNotIn("rye", [p["id"] for p in self.M.calendar([BAKERY])["waiting"]])     # it waits for a yes, not for a day
        with unittest.mock.patch.object(self.M.CHANGE, "unbooked", side_effect=ValueError("damaged")):
            damaged = self.M.calendar([BAKERY])
        self.assertIn("approved posts that are not booked yet could not be read", " ".join(damaged["could_not_read"]))
        first = self.get("/api/history?client=" + BAKERY)[0]
        self.assertEqual((first["op"], first["titles"], first["can_undo"]), ("day", ["Rye on a day I choose."], False))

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
        self.assertEqual([e["op"] for e in top], ["undo", "approve"])       # newest on top, also within one second
        self.assertTrue(next(e for e in top if e["op"] == "approve")["undone_at"])
        ops = [e["op"] for e in self.get("/api/history?client=" + BAKERY) if e["ts"] > "2021"]
        self.assertEqual(len(ops), 2)                                      # one press is one line, not two

    def test_words_that_changed_since_they_were_shown_are_not_approved(self):
        one = self.get("/api/item?client=%s&id=earlier:old-1" % BAKERY)
        edit = self.edit("earlier:old-1", "New words.", visual="A spoon")
        now = self.get("/api/item?client=%s&id=earlier:old-1" % BAKERY)
        self.assertEqual(now["script"], {"text": "New words.", "visual": "A spoon"})
        self.press("approve", ["earlier:old-1"], 409, seen={"earlier:old-1": one["digest"]})
        self.assertEqual(self.stage("earlier:old-1"), "draft")
        self.assertTrue(self.press("approve", ["earlier:old-1"], seen={"earlier:old-1": now["digest"]})["reviewed"])
        self.undo(edit["id"], 409)                                        # the newer press comes first

    def test_a_person_changing_words_on_set_can_still_film_them(self):
        say = lambda text: self.edit("earlier:old-2", text)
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


class TestOnlyWhatWasSeen(MissionCase):
    """A yes, an edit and an undo touch the version that was on the page, and never a newer one."""

    NEW = "Push a floured finger into the dough and count to three."

    def setUp(self):
        MissionCase.setUp(self)
        self.path, _text = self.written(self.sid)

    def rewrite(self, old="rarely the flour", new="never the flour"):
        """The AI changes a line in the file and checks it."""
        from smf.scripts import words
        path = Path(self.path)
        said = path.read_text(encoding="utf-8")
        self.assertIn(old, said)
        path.write_text(said.replace(old, new), encoding="utf-8")
        words.check(self.bakery, "week 1", self.sid)

    def typed(self, item):
        return self.look(item)["script"]["text"].replace("Press a floured finger into the dough, about a knuckle deep.", self.NEW)

    def test_an_edit_over_an_older_version_is_refused_and_the_newer_words_stay(self):
        shown = self.look("earlier:old-2")
        self.edit("earlier:old-2", "New price for loaf 2.")
        said = self.edit("earlier:old-2", "Notes for loaf 2.", 409, seen=shown["digest"])["error"]
        self.assertIn("nothing was saved over it", said)
        self.assertEqual(self.look("earlier:old-2")["script"]["text"], "New price for loaf 2.")
        shown, mine = self.look(self.script()), self.typed(self.script())
        self.rewrite()
        self.edit(self.script(), mine, 409, seen=shown["digest"])
        self.assertIn("never the flour", self.look(self.script())["script"]["text"])
        self.assertEqual([e["op"] for e in self.M.events(self.bakery)], ["edit"])

    def test_an_edit_says_what_the_next_one_is_typed_over(self):
        for item, one, two in (("earlier:old-1", "One.", "Two."), (self.script(), self.typed(self.script()), None)):
            ev = self.edit(item, one, visual=self.look(item)["script"]["visual"])
            self.assertEqual(ev["digest"], self.look(item)["digest"])
            self.edit(item, two or one.replace("three", "four"), seen=ev["digest"], visual=self.look(item)["script"]["visual"])

    def test_an_edit_from_a_page_that_does_not_say_what_it_showed_is_refused(self):
        answer = self.client.post("/api/edit", json={"client": BAKERY, "id": "earlier:old-1", "text": "x"})
        self.assertEqual(answer.status_code, 409)
        self.assertIn("reload the page", answer.get_json()["error"])
        self.assertEqual(self.look("earlier:old-1")["script"]["text"], "Words for loaf 1.")

    def test_a_script_changed_while_it_is_being_approved_gets_no_yes(self):
        real, mine = self.M._press, self.typed(self.script())
        for item, meanwhile in (("earlier:old-1", lambda: E.decide(self.bakery, "old-1", E.item(self.bakery, "old-1")["rev"], "edit", words="Do not approve me.")),
                                (self.script(), self.rewrite)):
            before = len(self.M.events(self.bakery))

            def press(*args, **more):
                meanwhile()
                return real(*args, **more)
            with unittest.mock.patch.object(self.M, "_press", side_effect=press):
                self.press("approve", [item], 409, seen={item: self.look(item)["digest"]})
            self.assertEqual((self.stage(item), len(self.M.events(self.bakery))), ("draft", before))
        real_edit = self.M.B.edit                                       # and an approved one keeps its yes only for the words just typed

        def edit(*args):
            after = real_edit(*args)
            self.rewrite("never the flour", "hardly the flour")
            return after
        self.press("approve", [self.script()])
        with unittest.mock.patch.object(self.M.B, "edit", side_effect=edit):
            self.assertFalse(self.edit(self.script(), self.typed(self.script()), visual=self.look(self.script())["script"]["visual"])["kept"])
        self.assertEqual(self.stage(self.script()), "draft")
        self.assertNotEqual(mine, self.look(self.script())["script"]["text"])

    def test_a_list_of_titles_refuses_a_script_that_changed_since_it_was_opened(self):
        ids = ["earlier:old-1", self.script()]
        listed = {i: self.look(i)["digest"] for i in ids}
        self.rewrite()
        said = self.press("approve", ids, 409, listed=listed)["error"]
        self.assertIn("Why is my loaf dense?", said)
        self.assertEqual({self.stage(i) for i in ids}, {"draft"})
        ev = self.press("approve", ids, listed={i: self.look(i)["digest"] for i in ids})
        self.assertNotIn("reviewed", ev)                                # a title was on screen, the words were not
        self.assertEqual({self.stage(i) for i in ids}, {"approved"})

    def test_a_video_made_again_gets_no_ok_and_undo_takes_back_the_one_that_was_watched(self):
        from smf.posting import finished as FIN
        item = "video:" + REL
        self.film()
        a = self.items()[item]["sha256"]
        self.film(b"made again" * 90)
        for op, more in (("ok", {}), ("changes", {"note": "Sound drops"})):
            self.assertIn("Watch it again", self.press(op, [item], 409, seen={item: a}, **more)["error"])
        self.assertEqual(self.items()[item]["flags"], ["to check"])
        self.film()
        ev = self.press("ok", [item], seen={item: a})
        self.film(b"made again" * 90)
        self.undo(ev["id"])
        self.assertEqual(FIN.latest(FIN.read(self.bakery)[0]), {})      # the yes was A's, and it is A's that is gone

    def test_undoing_a_taken_back_yes_gives_it_only_to_the_same_words(self):
        self.press("approve", [self.script()])
        self.undo(self.press("reopen", [self.script()])["id"])
        self.assertEqual(self.stage(self.script()), "approved")
        ev = self.press("reopen", [self.script()])
        self.rewrite()
        self.assertIn("approve it in Script review", self.undo(ev["id"], 409)["error"])
        self.assertEqual(self.stage(self.script()), "draft")

    def test_undo_never_takes_back_a_newer_edit_made_on_the_brands_own_board(self):
        from smf.studio.review import board as B
        mine = self.edit("earlier:old-1", "Mission edit.")
        E.decide(self.bakery, "old-1", E.item(self.bakery, "old-1")["rev"], "edit", words="New Board edit.")
        self.undo(mine["id"], 409)
        self.assertEqual(self.look("earlier:old-1")["script"]["text"], "New Board edit.")
        shot = self.look(self.script())["script"]["visual"]
        mine = self.edit(self.script(), self.typed(self.script()), visual=shot)
        B.edit(self.bakery, "week 1", self.sid, B.script(self.bakery, "week 1", self.sid)["rev"], {"line-1": {"say": "Press it once."}})
        self.undo(mine["id"], 409)
        self.assertIn("Press it once.", self.look(self.script())["script"]["text"])

    def test_lines_kept_before_this_still_undo_what_they_did(self):
        def older(ev):                                                  # as version 2.1.0 wrote it
            path = Path(self.bakery.state_dir, self.M.LOG)
            rows = [{k: v for k, v in json.loads(x).items() if k != "stands"} for x in path.read_text(encoding="utf-8").splitlines()]
            path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            return ev["id"]
        self.undo(older(self.edit("earlier:old-2", "Typed.")))
        self.assertEqual((self.look("earlier:old-2")["script"]["text"], self.stage("earlier:old-2")), ("Words for loaf 2.", "approved"))
        for op, item in (("approve", "earlier:old-1"), ("reopen", "earlier:old-2"), ("approve", self.script())):
            was = self.stage(item)
            self.undo(older(self.press(op, [item])))
            self.assertEqual(self.stage(item), was)
        self.press("approve", [self.script()])
        said = self.undo(older(self.press("reopen", [self.script()])), 409)["error"]      # nothing says which words had the yes
        self.assertIn("approve it in Script review", said)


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
            self.assertEqual((answer.status_code, answer.mimetype), (200, "text/html"), text)      # the brand is there: only its posts are not
        self.assertIn("has no posts yet", text)
        self.assertIn('href="board"', text)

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
        self.assertIn("p.status === s && new Date(p.time) > Date.now()", cal)   # booked means still to come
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
