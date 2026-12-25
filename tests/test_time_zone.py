"""The clock a brand's post times are on: a new brand gets this computer's own, says so, and an existing one is left alone.

    python -m unittest tests.test_time_zone -v

No test here depends on the clock of the computer it runs on: the reader is faked, or reads a made-up folder.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from smf import brands
from smf.onboarding_page import summary
from smf.posting import overview as O, send as SEND
from smf.studio import export as X
from smf.studio.review import store as RS
from smf.onboarding_page import session as S
from tests import read_this_computers_timezone
from tests.posting_fakes import SendCase
from tests.test_one_door import DRAFT, DoorCase, needs_flask, said
from tests.test_overview import NOW, TOMORROW
from tests.test_review import PAGE, ROOT, ReviewCase
from tests.test_review_words import NODE

FROM_HERE = "Times are in Mountain Time, from this computer. To change it, say \u201cMy time zone is \u2026\u201d in the chat."
NOT_SAID = ("This computer did not say which time zone it is in, so times are in Eastern Time for now. "
            "Say \u201cMy time zone is \u2026\u201d in the chat to put that right.")


def computer_says(zone):
    return mock.patch.object(brands, "computers_timezone", lambda: zone)


class TestReadingTheComputersOwn(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.link, self.file = Path(folder.name, "localtime"), Path(folder.name, "timezone")

    def read(self):
        return read_this_computers_timezone(str(self.link), str(self.file))

    def points_to(self, zone):
        try:
            os.symlink(self.link.parent / "zoneinfo" / zone, self.link)
        except (OSError, NotImplementedError):
            self.skipTest("this computer does not allow links")

    def test_a_mac_or_linux_computer_says_it_in_a_link(self):
        self.points_to("America/Argentina/Buenos_Aires")
        self.assertEqual(self.read(), "America/Argentina/Buenos_Aires")

    def test_a_linux_computer_with_a_copy_says_it_in_a_file(self):
        self.link.write_bytes(b"TZif2")
        self.file.write_text("Europe/Paris\n", encoding="utf-8")
        self.assertEqual(self.read(), "Europe/Paris")

    def test_windows_has_neither_so_nothing_is_said(self):
        self.assertEqual(self.read(), "")

    def test_a_name_no_clock_knows_is_not_taken(self):
        self.points_to("Central Standard Time")                  # as Windows writes it
        self.file.write_bytes(b"\xff\xfe nonsense")
        self.assertEqual(self.read(), "")

    def test_a_zone_in_plain_words(self):
        for zone, words in (("America/Chicago", "Central Time"), ("Europe/Paris", "Paris time"),
                            ("America/Argentina/Buenos_Aires", "Buenos Aires time"), ("Etc/UTC", "UTC")):
            self.assertEqual(brands.zone_words(zone), words)


class TestANewBrand(SendCase):
    def shown(self, brand):
        """Everywhere a person, or their AI, is shown post times for this brand."""
        batch = self.batch(brand, [self.post(brand, "p1", when=TOMORROW)])
        sent = SEND.schedule_batch(brand, batch, self.provider(), confirm=False, now=NOW)
        return {"the summary": summary.html.unescape(summary.page(brand, ready={})), "the preview": SEND.describe(sent),
                "the review page": RS.BatchStore(brand, [batch]).overview()["brand"]["times"], "the overview": O.overview(brand, now=NOW)["times"]}

    def made(self, zone, **answers):
        with computer_says(zone):
            return brands.create("corner-oven", "Corner Oven", dict(json.loads(json.dumps(self.BAKERY_ANSWERS)), **answers))

    def test_it_is_on_this_computers_clock_and_says_so(self):
        b = self.made("America/Denver")
        self.assertEqual((b.timezone, b.data["accounts"]["timezone_from"]), ("America/Denver", "computer"))
        self.assertEqual(brands.validate(b.data)[0], [])
        for place, words in self.shown(brands.load(b.id)).items():
            self.assertIn(FROM_HERE, words, place)

    def test_when_the_computer_does_not_say_every_place_says_that_and_what_to_do(self):
        b = self.made("")
        self.assertEqual(b.data["accounts"]["timezone_from"], "unknown")
        self.assertEqual(brands.validate(b.data)[0], [])
        for place, words in self.shown(brands.load(b.id)).items():
            self.assertIn(NOT_SAID, words, place)

    def test_the_folder_to_post_by_hand_says_it_too(self):
        for brand, zone in ((self.bakery, ""), (self.clinic, "America/Denver")):
            brand.data["accounts"].update({"timezone_from": "computer" if zone else "unknown", "timezone": zone or brands.FALLBACK_ZONE})
            path = self.batch(brand, [self.post(brand, "p1", when=TOMORROW)])
            readme = Path(X.export_ready_folder(brand, [path]), "README.txt").read_text(encoding="utf-8")
            self.assertEqual(NOT_SAID in readme, not zone)
            self.assertIn("The times are in %s time" % brand.timezone, readme)

    def test_their_own_answer_replaces_it_and_is_never_called_the_computers(self):
        b = self.made("")
        with computer_says("America/Denver"):
            b = brands.update(b.id, {"accounts": {"timezone": "Europe/London"}})
            self.assertEqual((b.timezone, b.times_note), ("Europe/London", "Times are shown in Europe/London time."))
            path = Path(b.home, brands.MASTER)
            before = path.read_bytes()
            for wrong in ("Central Time", "America", "../x", 5):
                with self.assertRaisesRegex(brands.BrandError, "not a time zone's proper name"):
                    brands.update(b.id, {"accounts": {"timezone": wrong}})
            self.assertEqual(path.read_bytes(), before)
        given = self.made_with_a_zone()
        self.assertEqual((given.timezone, "timezone_from" in given.data["accounts"]), ("Asia/Tokyo", False))

    def made_with_a_zone(self):
        with computer_says("America/Denver"):
            return brands.create("tokyo-oven", "Tokyo Oven", {"accounts": {"timezone": "Asia/Tokyo"}})


class TestABrandThatWasAlreadyHere(SendCase):
    def test_nothing_ever_changes_its_zone(self):
        master = Path(self.bakery.home, brands.MASTER)
        data = json.loads(master.read_text(encoding="utf-8"))
        for zone in ("Europe/Madrid", None):                     # None: one so old that it never said
            data["accounts"].pop("timezone_from", None)
            data["accounts"].pop("timezone", None)
            if zone:
                data["accounts"]["timezone"] = zone
            master.write_text(json.dumps(data), encoding="utf-8")
            with computer_says("America/Denver"):
                b = brands.load(self.bakery.id)
                summary.build(b, ready={})
                brands.sync(b)
                b = brands.update(b.id, {"wants": ["posts"], "accounts": {"first_comments": {"facebook": "Hello."}}})
            kept = json.loads(master.read_text(encoding="utf-8"))["accounts"]
            self.assertEqual((kept.get("timezone"), "timezone_from" in kept), (zone, False))
            self.assertEqual(b.times_note, "Times are shown in %s time." % (zone or "America/New_York"))      # the zone it has, as before


@needs_flask
class TestTheBrowserSaysIt(DoorCase):
    """A Windows computer does not tell a program its zone's proper name; the browser that opened onboarding does."""

    def says(self, zone, port=None):
        """What the page sends when it opens: through Mission Control, or to onboarding's own address."""
        path = self.inside("api/clock") if port is None else "/%s/api/clock" % S.load_session()["code"]
        status, body, _ = self.ask("POST", path, {"timezone": zone}, port=port)
        self.assertEqual((status, json.loads(body)), (200, {"ok": True}))         # never a word about it, never the name back

    def kept(self):
        return S.load_intake(S.load_session()).get("browser_timezone")

    def built(self, zone_here=""):
        """The new brand, made from the page's answers by the two commands the AI runs."""
        self.finish()
        out = str(Path(self.tmp.name, "answers.json"))
        with computer_says(zone_here):
            self.assertEqual(said("onboard-page", "--brand-answers", out)[0], 0)
            code, words = said("new-brand", "--name", "Corner Oven", "--answers", out)
        self.assertEqual(code, 0, words)
        b = brands.load("corner-oven")
        self.assertNotIn("browser_timezone", b.data)
        return b

    def test_a_new_brand_gets_it_through_mission_control(self):
        self.onboard()
        self.says("America/Denver")
        b = self.built()
        self.assertEqual((b.timezone, b.data["accounts"]["timezone_from"], b.times_note), ("America/Denver", "computer", FROM_HERE))

    def test_and_at_onboardings_own_address(self):
        session, _, _ = self.onboard()
        self.says("America/Denver", port=session["port"])
        self.assertEqual(self.built().times_note, FROM_HERE)

    def test_the_computers_own_word_comes_first(self):
        self.onboard()
        self.says("America/Denver")
        self.assertEqual(self.built("Europe/Madrid").timezone, "Europe/Madrid")

    def test_a_name_no_clock_knows_is_left_out(self):
        self.onboard()
        for wrong in ("Central Standard Time", "Mars/Olympus", "../../etc/passwd", "<b>x</b>", "x" * 100000, "", None, 5,
                      ["America/Denver"], {"a": "America/Denver"}, True):
            self.says(wrong)
            self.assertIsNone(self.kept())
        self.assertEqual(self.built().times_note, NOT_SAID)

    def test_a_name_put_in_the_answers_by_hand_is_checked_again(self):
        for n, wrong in enumerate(("Central Standard Time", 5, ["America/Denver"])):
            with computer_says(""):
                b = brands.create("oven-%d" % n, "Oven", {"browser_timezone": wrong})
            self.assertEqual((b.times_note, "browser_timezone" in b.data), (NOT_SAID, False))

    def test_their_own_answer_comes_before_it(self):
        with computer_says(""):
            b = brands.create("tokyo-oven", "Oven", {"browser_timezone": "America/Denver", "accounts": {"timezone": "Asia/Tokyo"}})
        self.assertEqual(b.times_note, "Times are shown in Asia/Tokyo time.")

    def test_nothing_is_kept_once_they_have_finished(self):
        self.onboard()
        self.finish()
        self.says("America/Denver")
        self.assertIsNone(self.kept())

    def test_an_existing_brand_never_takes_it(self):
        master = Path(self.bakery.home, brands.MASTER)
        before, zone = master.read_bytes(), self.bakery.timezone
        self.assertNotEqual(zone, "America/Denver")
        self.onboard(draft=None, brand=self.bakery.id)
        self.says("America/Denver")
        self.assertIsNone(self.kept())
        # Even one already in the session, or in the file the AI hands to the command that changes a brand.
        session = S.load_session()
        S.write_json(session["intake"], dict(S.load_intake(session), browser_timezone="America/Denver"))
        self.finish()
        out = Path(self.tmp.name, "answers.json")
        with computer_says(""):
            self.assertEqual(said("onboard-page", "--brand-answers", str(out))[0], 0)
            self.assertNotIn("browser_timezone", json.loads(out.read_text(encoding="utf-8")))
            self.assertEqual(master.read_bytes(), before)
            for accounts in ({"timezone": zone}, {"timezone": brands.FALLBACK_ZONE, "timezone_from": "unknown"}):
                data = json.loads(before)
                data["accounts"].update(accounts)
                master.write_text(json.dumps(data), encoding="utf-8")
                out.write_text(json.dumps({"browser_timezone": "America/Denver", "wants": ["posts"]}), encoding="utf-8")
                code, words = said("update-brand", "--brand", self.bakery.id, "--answers", str(out))
                self.assertEqual(code, 0, words)
                after = brands.load(self.bakery.id).data
                self.assertEqual((after["wants"], after["accounts"], "browser_timezone" in after), (["posts"], data["accounts"], False))
            self.assertNotEqual(said("new-brand", "--name", "x", "--id", self.bakery.id, "--answers", str(out))[0], 0)
            self.assertEqual(brands.load(self.bakery.id).data["accounts"], data["accounts"])


@unittest.skipUnless(NODE, "Node runs the page's script")
class TestTheReviewPagesFoot(ReviewCase):
    def foot(self):
        runs = (ROOT / "tests" / "review_page.js").read_text(encoding="utf-8")
        self.assertIn("counts: all.counts.textContent", runs)
        runs = runs.replace("counts: all.counts.textContent", "foot: byId('foot').textContent, counts: all.counts.textContent")
        info = RS.BatchStore(brands.load(self.brand.id), [self.batch([self.post("a")])]).overview()
        ran = subprocess.run([NODE, "-e", runs], input=json.dumps({"page": str(PAGE), "info": info, "steps": [], "hash": ""}),
                             capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        return json.loads(ran.stdout)["looks"][-1]["foot"]

    def test_it_says_which_clock(self):
        master = Path(self.brand.home, brands.MASTER)
        for accounts, words in (({"timezone": "America/Denver", "timezone_from": "computer"}, FROM_HERE),
                                ({"timezone": brands.FALLBACK_ZONE, "timezone_from": "unknown"}, NOT_SAID),
                                ({"timezone": "Europe/Madrid"}, "Times are shown in Europe/Madrid time.")):
            data = json.loads(master.read_text(encoding="utf-8"))
            for k in ("timezone", "timezone_from"):
                data["accounts"].pop(k, None)
            data["accounts"].update(accounts)
            master.write_text(json.dumps(data), encoding="utf-8")
            self.assertTrue(self.foot().endswith("ready-to-post folder. " + words), self.foot())


if __name__ == "__main__":
    unittest.main()
