"""What Mission Control reads: the calendar, the finished videos, the history, and the double-click app
(the page and its buttons are in test_mission.py). Every brand and post here is invented. Times come from the fixed NOW, never this
computer's date.

    python -m unittest tests.test_control_room -v
"""
from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands                                                    # noqa: E402
from smf.board_all import appicon, calendar_view, history, videos  # noqa: E402
from smf.posting import channels as CH                                    # noqa: E402
from smf.posting import finished as FIN                                   # noqa: E402
from smf.posting import send as SEND                                      # noqa: E402
from smf.studio.lint import Rules                                         # noqa: E402
from smf.video import montage as MO                                       # noqa: E402
from tests.test_board import BoardCase                                    # noqa: E402
from tests.test_board_all import PageCase, needs_flask                    # noqa: E402

# 23:30 on 9 January in New York, already the 10th in UTC.
LATE = datetime(2030, 1, 10, 4, 30, tzinfo=timezone.utc)
FILM = ("Output", "video", "films", "ovens", MO.FILM_FILE)
REL = "/".join(FILM)


class FinishedCase(BoardCase):
    def film(self, data=b"0123456789" * 100):
        path = self.bakery.path(*FILM)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def seen(self):
        return videos.build(self.bakery, LATE)["videos"][0]


class TestDays(BoardCase):
    def test_a_day_is_the_brands_own_day(self):
        self.assertEqual(self.bakery.timezone, "America/New_York")
        # 02:00 UTC on the 10th is still the evening of the 9th there.
        self.batch(self.bakery, [self.post(self.bakery, "a", when="2030-01-10T02:00:00Z", approved=False, status="exported"),
                                 self.post(self.bakery, "b", text="Two", when="2030-01-10T15:00:00Z", approved=False,
                                           status="exported")])
        rows, bad, _said = calendar_view.entries(self.bakery, LATE)
        self.assertEqual(([(r["day"], r["when"]) for r in rows], bad), ([("2030-01-09", "21:00"), ("2030-01-10", "10:00")], []))
        self.assertEqual(rows[0]["page"], next(i["display_name"] for i in self.bakery.data["identities"] if i["id"] == "person"))

    @needs_flask
    def test_the_days_left_start_today_and_stop_at_the_first_empty_one(self):
        from smf.board_all import mission
        rows = [{"platform": "instagram", "state": "booked", "day": "2030-01-%s" % d} for d in ("09", "10", "12")]
        out = {r["platform"]: r for r in mission._runway(self.bakery, rows, LATE.date().replace(day=9))}
        self.assertEqual((out["instagram"]["days"], out["instagram"]["until"]), (2, "2030-01-12"))

    def test_the_saved_calendar_is_shown_and_a_refused_post_is_failed(self):
        with CH.state_file(self.bakery).edit() as data:
            data["last"] = {"checked_local": "2030-01-09 08:00", "could_not_read": [], "calendar": [
                {"id": "77", "provider_brand_id": 1, "when": "2030-01-08 09:00", "text_start": "Refused one",
                 "on": [{"platform": "instagram", "identity": "person"}], "problem": "no", "published": False}]}
        rows, _bad, saved = calendar_view.entries(self.bakery, LATE)
        self.assertEqual([(r["state"], r["text"]) for r in rows], [("failed", "Refused one")])
        self.assertIn("2030-01-09 08:00", saved)

    def test_a_damaged_record_says_it_could_not_be_read(self):
        self.write(self.bakery, ("_state", "channel-check.json"), "{ not json")
        self.assertIn("could not be read", " ".join(calendar_view.entries(self.bakery, LATE)[1]))


class TestFinished(FinishedCase):
    def test_sent_back_holds_the_send_check_and_a_remade_video_needs_a_new_look(self):
        self.film()
        v = self.seen()
        self.assertEqual((v["state"], v["playable"]), ("", True))
        self.assertIn("few words", videos.decide(self.bakery, REL, v["sha256"], FIN.BACK, " "))
        self.assertEqual(videos.decide(self.bakery, REL, v["sha256"], FIN.BACK, "Sound drops", LATE), "")
        self.assertEqual(self.seen()["state"], FIN.BACK)
        post = self.post(self.bakery, "f", media=[REL])

        def gates():
            return [g for g, _why in SEND.gate(self.bakery, post, Rules.for_brand(self.bakery), "metricool", now=LATE)[0]]

        self.assertIn("sent-back", gates())
        self.assertEqual(videos.decide(self.bakery, REL, v["sha256"], FIN.UNDO, ""), "")
        self.assertNotIn("sent-back", gates())
        self.assertEqual(videos.decide(self.bakery, REL, v["sha256"], FIN.OK, ""), "")
        self.film(b"made again" * 90)
        again = self.seen()
        self.assertEqual((again["state"], again["changed"]), ("", True))
        self.assertIn("changed after", videos.decide(self.bakery, REL, v["sha256"], FIN.OK, ""))

    def test_a_damaged_record_is_said_and_holds_videos_but_not_pictures(self):
        self.film()
        self.write(self.bakery, ("_state", FIN.LOG), "{ not json\n")
        out = videos.build(self.bakery, LATE)
        self.assertFalse(out["can_decide"])
        self.assertIn("could not be read", out["could_not_read"][0])
        self.assertEqual(FIN.hold(self.bakery, ["a.mp4"], ["x"]), FIN.CANNOT)
        self.assertEqual(FIN.hold(self.bakery, ["a.png"], ["x"]), "")

    def test_only_files_inside_output_are_played_and_links_out_are_refused(self):
        self.film()
        outside = os.path.join(self.tmp.name, "other.mp4")
        inbox = self.write(self.bakery, ("Inputs", "a.mp4"), "x")
        with open(outside, "w") as f:
            f.write("x")
        self.assertTrue(videos.playable(self.bakery, REL))
        for bad in ("../../x.mp4", "Output/../Inputs/a.mp4", "Inputs/a.mp4", outside, inbox, "Output/nothing.mp4", None):
            self.assertIsNone(videos.playable(self.bakery, bad), bad)
        link = self.bakery.path("Output", "link.mp4")
        try:
            os.symlink(outside, link)
        except (OSError, NotImplementedError):
            self.skipTest("this computer does not allow links")
        self.assertIsNone(videos.playable(self.bakery, "Output/link.mp4"))


@needs_flask
class TestThePage(PageCase):
    film = FinishedCase.film

    def test_a_video_answers_a_range_and_only_from_output(self):
        self.film()
        part = self.client.get("/video/maple-and-main?file=" + REL, headers={"Range": "bytes=10-19"})
        self.assertEqual((part.status_code, part.data), (206, b"0123456789"))
        part.close()
        self.assertEqual(self.client.get("/video/maple-and-main?file=../../secret.mp4").status_code, 404)
        self.assertEqual(self.client.get("/video/nobody?file=" + REL).status_code, 404)


class TestTheApp(BoardCase):
    def test_preview_adds_nothing_and_off_removes_only_what_it_made(self):
        folder, state = os.path.join(self.tmp.name, "Apps"), os.path.join(self.tmp.name, "state")
        app = os.path.join(folder, appicon.NAME + ".app")
        info, extra = os.path.join(app, "Contents", "Info.plist"), os.path.join(app, "Contents", "mine.txt")
        ran = []

        def runner(command):
            ran.append(command)
            os.makedirs(os.path.dirname(info))
            with open(info, "wb") as f:
                f.write(b"info")
            return 0
        said = appicon.add(False, "Darwin", folder, "/py thon", runner, state)
        self.assertEqual((os.path.exists(folder), ran), (False, []))
        self.assertIn("--confirm", said[-1])
        appicon.add(True, "Darwin", folder, "/py thon", runner, state)
        self.assertEqual((ran[0][0], ran[0][3]), ("osacompile", app))
        self.assertIn("'/py thon' factory.py boards --no-browser", ran[0][-1])
        open(extra, "w").close()
        appicon.remove(False, state_dir=state)
        self.assertTrue(os.path.isfile(info))
        appicon.remove(True, state_dir=state)
        self.assertEqual((os.path.isfile(extra), os.path.isfile(info)), (True, False))

    def test_someone_elses_app_of_that_name_is_left_alone(self):
        folder = os.path.join(self.tmp.name, "Apps")
        os.makedirs(os.path.join(folder, appicon.NAME + ".app"))
        with self.assertRaises(appicon.AppError):
            appicon.add(True, "Darwin", folder, "/python", state_dir=os.path.join(self.tmp.name, "state"))

    def test_windows_makes_one_shortcut_through_a_stand_in(self):
        folder, state, ran = os.path.join(self.tmp.name, "Menu"), os.path.join(self.tmp.name, "state"), []

        def runner(command):
            ran.append(command)
            with open(os.path.join(folder, appicon.NAME + ".lnk"), "wb") as f:
                f.write(b"lnk")
            return 0

        appicon.add(True, "Windows", folder, "C:\\py\\python.exe", runner, state)
        self.assertEqual(ran[0][0], "powershell")
        appicon.remove(True, state_dir=state)
        self.assertEqual(os.listdir(folder), [])


if __name__ == "__main__":
    unittest.main()
