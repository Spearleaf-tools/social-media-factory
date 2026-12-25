"""Delivering to a shared folder: only approved work of the right brand, copies only, nothing replaced, and a folder
that stops answering is given up on. The "shared folder" is a temporary folder; nothing here touches a real one."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from smf import brands
from smf.addons import deliver as DV
from smf.addons import shared_folder as SF
from smf.posting import hand_posted as H
from smf.scripts import paths as SP
from smf.video import common, montage
from smf.video import deliver as VD
from smf.video import describe as D
from smf.video import variants as V
from tests import test_board, test_export, test_variants

REC = test_variants.REC
FIRST = "A1-why-loaves-come-out-dense__v1.mp4"


class Shared(object):
    """A pretend shared folder, in a place outside the brands, for whichever test case it is mixed into."""

    def setUp(self):
        super().setUp()
        self.shared = os.path.realpath(tempfile.mkdtemp(prefix="GoogleDrive-maple ' é ", dir=self.tmp.name))
        self.box = os.path.join(self.shared, "Maple deliveries")
        os.mkdir(self.box)
        for name, value in (("_app_running", None), ("_likely_places", [])):
            p = mock.patch.object(DV, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def use(self, brand, folder=None):
        saved, lines = DV.choose_folder(brand, folder or self.box, confirm=True)
        self.assertTrue(saved, lines)

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = DV.cli_deliver(list(args))
        return code, out.getvalue()

    def there(self, folder=None):
        folder = folder or self.box
        return sorted(os.path.relpath(os.path.join(r, n), folder).replace(os.sep, "/")
                      for r, _d, names in os.walk(folder) for n in names)

    def receipts(self, brand):
        return DV._receipts(brand)


class ClipCase(Shared, test_variants.VariantCase):
    pretend_made = test_variants.TestDelivery.pretend_made

    def setUp(self):
        super().setUp()
        self.manifest = self.plan(n=2)
        self.pretend_made(self.bakery, self.manifest)
        D.save_store(self.bakery, REC, [
            {"clip": "A1", "version": "v1", "platform": "tiktok", "text": "Most dense loaves are simply underproofed."},
            {"clip": "A1", "version": "v2", "platform": "", "text": "73% of loaves come out dense."}])
        self.use(self.bakery)

    def send(self, *more):
        return self.cli("send", "--brand", "maple-and-main", "--clips", REC, "--confirm", *more)


class TestTheFolder(ClipCase):
    def test_it_is_saved_for_this_computer_only_and_the_test_file_is_gone(self):
        self.assertEqual(DV.saved_folder(self.bakery), self.box)
        self.assertEqual(self.there(), [])
        with mock.patch.object(DV, "_computer", return_value="another computer"):
            self.assertIsNone(DV.saved_folder(self.bakery))
            code, out = self.send()
        self.assertEqual(code, 1)
        self.assertIn("No shared folder has been chosen", out)

    def test_nothing_is_saved_without_confirm(self):
        code, out = self.cli("setup", "--brand", "stride-physio", "--folder", self.shared)
        self.assertEqual(code, 0)
        self.assertIn("Nothing was saved", out)
        self.assertIsNone(DV.saved_folder(self.clinic))

    def test_with_no_shared_folder_it_says_what_is_needed_and_claims_no_price(self):
        with mock.patch.object(DV, "find_folders", return_value=([], [])):
            code, out = self.cli("setup", "--brand", "stride-physio")
        self.assertEqual(code, 0)
        self.assertIn("installed and signed in", out)
        self.assertIn("own pricing page", out)
        self.assertNotRegex(out, r"\bfree\b|costs extra")

    def test_another_brands_folder_is_warned_about_and_needs_a_second_yes(self):
        inside = os.path.join(self.box, "clinic")
        os.mkdir(inside)
        for folder, word in ((self.box, "the same as"), (inside, "inside"), (self.shared, "is inside that folder")):
            saved, lines = DV.choose_folder(self.clinic, folder, confirm=True)
            self.assertFalse(saved)
            self.assertIn(word, "\n".join(lines))
        self.assertIsNone(DV.saved_folder(self.clinic))
        self.assertTrue(DV.choose_folder(self.clinic, inside, even_so=True, confirm=True)[0])

    def test_the_top_of_a_drive_is_known_on_a_mac_and_on_windows(self):
        cloud = "/Users/ava/Library/CloudStorage/"
        for top in ("/", "/Volumes/Disk", cloud + "Dropbox", cloud + "GoogleDrive-ava@example.com",
                    cloud + "GoogleDrive-ava@example.com/Mein Laufwerk", cloud + "GoogleDrive-ava@example.com/Shared drives/Team",
                    "G:\\", "G:\\My Drive", "G:\\Shared drives\\Team", "C:\\Users\\ava\\OneDrive - Bakery"):
            self.assertTrue(DV._is_top(top), top)
        for fine in (cloud + "GoogleDrive-ava@example.com/My Drive/Maple", cloud + "Dropbox/Maple",
                     "G:\\My Drive\\Maple", "G:\\Shared drives\\Team\\Maple"):
            self.assertFalse(DV._is_top(fine), fine)

    def test_the_factorys_own_folder_and_a_missing_one_are_refused(self):
        for folder in (self.bakery.path("Output"), os.path.join(self.shared, "not there")):
            with self.assertRaises(DV.DeliverError):
                DV.choose_folder(self.bakery, folder, even_so=True, confirm=True)
        self.assertEqual(DV.saved_folder(self.bakery), self.box)


class TestFindingFolders(unittest.TestCase):
    def test_the_macs_own_volumes_are_never_offered(self):
        seen = {"folders": ["/Volumes/Recovery", "/Volumes/com.apple.TimeMachine.localsnapshots", "/Volumes/Team disk"]}
        with mock.patch.object(DV, "_likely_places", return_value=[(os.path.sep, False)]), \
                mock.patch.object(DV.SF, "ask", return_value=seen):
            self.assertEqual(DV.find_folders()[0], ["/Volumes/Team disk"])


class TestClips(ClipCase):
    def test_a_version_nobody_put_in_the_inbox_is_not_approved(self):
        code, out = self.send()
        self.assertEqual(code, 1)
        self.assertIn("video inbox yet", out)
        self.assertEqual(self.there(), [])

    def test_preview_writes_nothing_then_a_send_copies_once_and_check_agrees(self):
        VD.deliver(self.bakery, REC, clip_ids=["A1"])
        for args in (("preview",), ("send",)):                      # send without --confirm is the preview
            code, out = self.cli(*args, "--brand", "maple-and-main", "--clips", REC)
            self.assertEqual(code, 0, out)
            self.assertIn("Nothing was copied", out)
        self.assertEqual(self.there(), [])
        self.assertEqual(self.receipts(self.bakery), [])

        code, out = self.send()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.there(), [REC + "/2 Short videos/" + n for n in (
            FIRST, FIRST[:-4] + ".tiktok.txt", FIRST.replace("v1", "v2"))] + [REC + "/What is in this folder.txt"])
        self.assertIn("Google Drive uploads it in its own time", out)
        for word in ("delivered online", "is online", "was sent"):
            self.assertNotIn(word, out)
        self.assertIn("these words have not passed their check", out)
        record = self.receipts(self.bakery)[0]
        self.assertEqual((record["state"], {i["outcome"] for i in record["items"]}), ("done", {"copied"}))
        self.assertEqual(record["items"][0]["sha256"], V.sha256_of(os.path.join(self.box, REC, "2 Short videos", FIRST)))

        before = {n: os.stat(os.path.join(self.box, n)).st_mtime_ns for n in self.there()}
        code, out = self.send()
        self.assertEqual(code, 0, out)
        self.assertIn("0 files copied, 3 already there", out)
        self.assertEqual({n: os.stat(os.path.join(self.box, n)).st_mtime_ns for n in self.there()}, before)

        self.assertEqual(self.cli("check", "--brand", "maple-and-main")[0], 0)

    def test_check_tells_missing_changed_and_extra_apart(self):
        VD.deliver(self.bakery, REC)
        self.send()
        folder = Path(self.box, REC, "2 Short videos")
        (folder / FIRST).unlink()
        (folder / FIRST.replace("v1", "v2")).write_bytes(b"re-exported by somebody")
        (folder / "notes from the editor.txt").write_text("nice", encoding="utf-8")
        (folder / ".DS_Store").write_bytes(b"x")
        out = DV.check(self.bakery, self.box)
        self.assertEqual([[n.rsplit("/", 1)[-1] for n in out[k]] for k in ("missing", "changed", "extra", "unread")],
                         [[FIRST], [FIRST.replace("v1", "v2")], ["notes from the editor.txt"], []])
        self.assertEqual(self.cli("check", "--brand", "maple-and-main")[0], 1)

    def test_check_with_nothing_delivered_or_no_folder_is_never_a_pass(self):
        code, out = self.cli("check", "--brand", "maple-and-main")
        self.assertEqual(code, 1)
        self.assertIn("NOTHING WAS CHECKED", out)
        VD.deliver(self.bakery, REC)
        self.send()
        os.rename(self.box, self.box + " gone")
        for args in (("check", "--brand", "maple-and-main"), ("send", "--brand", "maple-and-main", "--clips", REC, "--confirm")):
            code, out = self.cli(*args)
            self.assertEqual(code, 1)
            self.assertIn("not there right now", out)
        self.assertFalse(os.path.exists(self.box))                  # never made again behind their back

    def test_a_different_file_there_is_kept_and_the_new_one_gets_a_version_name(self):
        VD.deliver(self.bakery, REC)
        theirs = Path(self.box, REC, "2 Short videos", FIRST)
        theirs.parent.mkdir(parents=True)
        theirs.write_bytes(b"something a person put here")
        code, out = self.send()
        self.assertEqual(code, 0, out)
        self.assertEqual(theirs.read_bytes(), b"something a person put here")
        newer = FIRST[:-4] + " (version 2).mp4"
        self.assertTrue((theirs.parent / newer).is_file())
        self.assertIn(newer, out)
        listed = Path(self.box, REC, DV.LIST_FILE).read_text(encoding="utf-8")
        self.assertIn(newer, listed)
        self.assertIn("words for " + newer, listed)
        self.send()
        self.assertFalse((theirs.parent / (FIRST[:-4] + " (version 3).mp4")).exists())

    def test_a_list_a_person_wrote_in_is_kept(self):
        VD.deliver(self.bakery, REC, clip_ids=["A1"])
        self.send()
        listed = Path(self.box, REC, DV.LIST_FILE)
        VD.deliver(self.bakery, REC, clip_ids=["B1"])
        self.send()
        self.assertIn("B1-", listed.read_text(encoding="utf-8"))    # its own list, untouched: brought up to date
        listed.write_text("Brand id: maple-and-main\nmy ticks", encoding="utf-8")
        Path(self.box, REC, "2 Short videos", FIRST).unlink()
        self.send()
        self.assertIn("my ticks", listed.read_text(encoding="utf-8"))
        self.assertTrue(listed.with_name("What is in this folder (version 2).txt").is_file())

    def test_a_stopped_delivery_carries_on(self):
        VD.deliver(self.bakery, REC)
        real, seen = SF.run, []

        def dies(jobs, **kw):
            for job, said in real(jobs, **kw):
                yield job, said
                if not job.get("dry", True):
                    seen.append(job)
                    raise SF.Stalled("It gave no answer for 1 seconds.")
        with mock.patch.object(SF, "run", dies):
            code, out = self.send()
        self.assertEqual((code, len(seen)), (1, 1))
        self.assertIn("stopped answering", out)
        self.assertEqual(self.receipts(self.bakery)[0]["state"], "stopped")
        self.assertTrue(any("did not finish" in n for n in DV.check(self.bakery, self.box)["notes"]))
        leftover = Path(self.box, REC, "2 Short videos", ".arriving-0123.part")
        leftover.write_bytes(b"half a file")
        code, out = self.send()
        self.assertEqual(code, 0, out)
        self.assertIn("already there  ", out)
        found = DV.check(self.bakery, self.box)
        self.assertEqual((found["missing"], found["changed"], found["extra"], found["notes"]), ([], [], [], []))

    def test_too_little_room_stops_before_the_first_copy(self):
        VD.deliver(self.bakery, REC)
        real = SF.ask
        with mock.patch.object(SF, "ask", lambda job: {"free": 5} if job["do"] == "free" else real(job)):
            code, out = self.send()
        self.assertEqual(code, 1)
        self.assertIn("not enough room", out)
        self.assertEqual(self.there(), [])

    def test_a_clip_that_lost_its_approval_stays_home(self):
        self.pretend_made(self.clinic, self.plan(self.clinic, n=1))
        self.sign_off(self.clinic)
        VD.deliver(self.clinic, REC)
        self.assertEqual(len(DV.make_plan(self.clinic, clips=REC).items), 2)
        self.write_report(self.clinic, self.clinic_clips)                          # the sign-off is gone again
        plan = DV.make_plan(self.clinic, clips=REC)
        self.assertEqual([i["names"][0][:2] for i in plan.items], ["A1"])
        self.assertIn("has not signed it off", plan.left_out[0]["why"])

    def test_for_review_takes_only_what_is_not_approved_into_a_folder_that_says_so(self):
        VD.deliver(self.bakery, REC, clip_ids=["A1"])
        code, out = self.send("--for-review")
        self.assertEqual(code, 0, out)
        videos = [n for n in self.there() if n.endswith(".mp4")]
        self.assertEqual(len(videos), 2)
        self.assertTrue(all(n.startswith("%s/%s/2 Short videos/B1-" % (REC, DV.REVIEW)) for n in videos))

    def test_two_brands_never_mix_in_one_folder(self):
        VD.deliver(self.bakery, REC)
        self.send()
        self.pretend_made(self.clinic, self.plan(self.clinic, n=1))
        VD.deliver(self.clinic, REC, clip_ids=["A1"])
        DV.choose_folder(self.clinic, self.box, even_so=True, confirm=True)
        before = self.there()
        code, out = self.cli("send", "--brand", "stride-physio", "--clips", REC, "--confirm")
        self.assertEqual(code, 1)
        self.assertIn("holds maple-and-main's work", out)
        self.assertEqual(self.there(), before)

    def test_a_file_outside_the_brand_is_refused(self):
        plan = DV.Plan(self.bakery)
        theirs = self.clinic.path("Brand", "secret.txt")
        Path(theirs).write_text("x", encoding="utf-8")
        plan.file("1 Scripts", ["a.txt"], theirs, "")
        self.assertEqual(plan.items, [])
        self.assertIn("another brand's", plan.left_out[0]["why"])

    def test_a_damaged_receipt_stops_the_work(self):
        VD.deliver(self.bakery, REC)
        self.send()
        folder = self.bakery.path("_state", DV.RECEIPTS)
        Path(folder, sorted(os.listdir(folder))[0]).write_text("{", encoding="utf-8")
        for action in (("check",), ("send", "--clips", REC, "--confirm")):
            code, out = self.cli(action[0], "--brand", "maple-and-main", *action[1:])
            self.assertEqual(code, 1)
            self.assertIn("damaged", out)


class TestFindingFolders(unittest.TestCase):
    @unittest.skipIf(sys.platform == "win32", "this is where a Mac keeps them")
    def test_the_usual_places_are_listed_and_one_that_hangs_hides_only_itself(self):
        with tempfile.TemporaryDirectory() as home:
            cloud = os.path.join(home, "Library", "CloudStorage")
            for parts in (("GoogleDrive-ava@example.com", "Shared drives", "Team"), ("GoogleDrive-ava@example.com", "My Drive"),
                          ("Dropbox", "Maple")):
                os.makedirs(os.path.join(cloud, *parts))
            with mock.patch.dict(os.environ, {"HOME": home}):
                found, notes = DV.find_folders()
                mine = {os.path.relpath(f, cloud) for f in found if f.startswith(cloud)}
                real = SF.ask

                def hangs(job):
                    if job["path"].endswith("Dropbox"):
                        raise SF.Stalled("no answer")
                    return real(job)
                with mock.patch.object(SF, "ask", hangs):
                    found, notes = DV.find_folders()
        self.assertEqual(mine, {"GoogleDrive-ava@example.com/My Drive", "GoogleDrive-ava@example.com/Shared drives",
                                "GoogleDrive-ava@example.com/Shared drives/Team", "Dropbox/Maple"})
        self.assertIn("did not answer", notes[0])
        self.assertTrue(any(f.endswith("Team") for f in found))


class TestAFolderThatHangs(unittest.TestCase):
    def test_it_is_given_up_on(self):
        with mock.patch.object(SF, "HELPER", [sys.executable, "-c", "import time; time.sleep(60)"]):
            with self.assertRaises(SF.Stalled):
                list(SF.run([{"do": "look", "path": "x"}], patience=0.5))

    def test_a_helper_that_dies_is_not_an_answer(self):
        with mock.patch.object(SF, "HELPER", [sys.executable, "-c", "pass"]):
            with self.assertRaises(SF.Stalled):
                SF.ask({"do": "look", "path": "x"})

    def test_a_file_stored_online_only_is_never_called_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a.txt")
            Path(path).write_bytes(b"abc")
            with mock.patch.object(SF, "_online_only", return_value=True), mock.patch.object(SF, "_busy"):
                self.assertEqual(SF._state_of(path, 3, "not its fingerprint"), "same-size")
                job = {"root": d, "rel": "a.txt", "size": 3, "sha256": "x", "dry": True}
                self.assertEqual(SF.place(dict(job, known=["a.txt"]))["outcome"], "already")
                self.assertEqual(SF.place(job)["outcome"], "version")

    def test_an_original_that_changes_while_it_is_copied_leaves_nothing_behind(self):
        with tempfile.TemporaryDirectory() as d:
            source = os.path.join(d, "source")
            Path(source).write_bytes(b"abc")
            to = os.path.join(d, "to")
            os.mkdir(to)
            with mock.patch.object(SF, "_busy"):
                said = SF.place({"root": to, "rel": "s/a.txt", "size": 3, "sha256": "0" * 64, "source": source})
            self.assertIn("changed while it was being copied", said["error"])
            self.assertEqual(os.listdir(os.path.join(to, "s")), [])


def link(place, to):
    try:
        os.symlink(to, place, target_is_directory=True)
    except (OSError, NotImplementedError):
        raise unittest.SkipTest("this computer does not let a test make a link")


class TestALinkInTheSharedFolder(ClipCase):
    """A folder inside the chosen one that is really a link to somewhere else, such as another client's folder."""

    def setUp(self):
        super().setUp()
        VD.deliver(self.bakery, REC, clip_ids=["A1"])
        self.theirs = os.path.join(self.shared, "Another client")
        os.mkdir(self.theirs)

    def test_nothing_is_copied_through_it(self):
        link(os.path.join(self.box, REC), self.theirs)
        code, out = self.send()
        self.assertEqual(code, 1)
        self.assertIn("leads outside the chosen shared folder", out)
        self.assertEqual(self.there(self.theirs), [])

    def test_nor_through_one_further_down_and_check_never_reads_there(self):
        os.mkdir(os.path.join(self.box, REC))
        inner = os.path.join(self.box, REC, "2 Short videos")
        link(inner, self.theirs)
        code, out = self.send()
        self.assertEqual(code, 1)
        self.assertIn("NOT COPIED", out)
        self.assertEqual(self.there(self.theirs), [])
        os.remove(inner) if os.path.islink(inner) else os.rmdir(inner)
        self.assertEqual(self.send()[0], 0)
        os.rename(inner, os.path.join(self.theirs, "moved"))
        link(inner, os.path.join(self.theirs, "moved"))
        found = DV.check(self.bakery, self.box)
        self.assertEqual((found["same"], len(found["unread"])), ([REC + "/What is in this folder.txt"], len(found["unread"])))
        self.assertGreater(len(found["unread"]), 0)


class TestThisComputer(ClipCase):
    def test_another_network_name_is_still_this_computer(self):
        VD.deliver(self.bakery, REC, clip_ids=["A1"])
        self.send()
        with mock.patch.object(DV.platform, "node", return_value="Mac.lan"):
            self.assertEqual(DV.saved_folder(self.bakery), self.box)
            self.assertEqual(self.cli("check", "--brand", "maple-and-main")[0], 0)

    def test_what_an_earlier_version_saved_under_the_name_still_counts_and_goes_on_counting(self):
        VD.deliver(self.bakery, REC, clip_ids=["A1"])
        with mock.patch.object(DV, "_computer", return_value="Ava's Mac"), \
                mock.patch.object(DV.platform, "node", return_value="Ava's Mac"):
            self.use(self.bakery)
            self.send()
        note = Path(self.bakery.path("_state", DV.STATE_FILE))
        data = json.loads(note.read_text(encoding="utf-8"))
        data["computers"] = {"Ava's Mac": data["computers"]["Ava's Mac"]}
        note.write_text(json.dumps(data), encoding="utf-8")
        with mock.patch.object(DV.platform, "node", return_value="Ava's Mac"):
            self.assertEqual(DV.saved_folder(self.bakery), self.box)
            self.assertIn("already there", self.send()[1])
        with mock.patch.object(DV.platform, "node", return_value="Mac.lan"):
            code, out = self.cli("check", "--brand", "maple-and-main")
            self.assertEqual((code, "another computer" in out), (0, False), out)


class TestPosts(Shared, test_export.ExportCase):
    def test_a_post_whose_folder_holds_other_words_goes_whole_into_a_new_one_and_the_guide_says_which(self):
        path = self.save([self.approved("li-1", scheduled_time_local="2026-10-05 12:00")])
        self.run_export([path])
        name = "2026-10-05 1200 linkedin person li-1"
        step = Path(self.box, "Posts %s" % test_export.RUN, "4 Ready to post")
        (step / name).mkdir(parents=True)
        (step / name / "post.txt").write_text("OLD UNAPPROVED WORDS", encoding="utf-8")
        (step / "README.txt").write_text("an old guide", encoding="utf-8")
        self.use(self.brand)
        ask = ("--brand", self.brand.id, "--posts", test_export.RUN)
        self.assertIn(name + " (version 2)", self.cli("preview", *ask)[1])
        code, out = self.cli("send", *ask, "--confirm")
        self.assertEqual(code, 0, out)
        self.assertIn("2 saved as a new version", out)
        self.assertEqual((step / name / "post.txt").read_text(encoding="utf-8"), "OLD UNAPPROVED WORDS")
        self.assertEqual(os.listdir(step / name), ["post.txt"])
        self.assertTrue((step / (name + " (version 2)") / "post.txt").is_file())
        self.assertIn("folder: %s (version 2)" % name, (step / "README (version 2).txt").read_text(encoding="utf-8"))
        self.assertIn(name + " (version 2)", (step / "schedule.csv").read_text(encoding="utf-8-sig"))
        listed = (step.parent / DV.LIST_FILE).read_text(encoding="utf-8")
        self.assertIn("Read README (version 2).txt first", listed)
        before = self.there()
        self.assertIn("0 saved as a new version", self.cli("send", *ask, "--confirm")[1])
        self.assertEqual(self.there(), before)

    def test_a_picture_left_from_another_version_is_never_mixed_with_the_approved_post(self):
        path = self.save([self.approved("li-1", scheduled_time_local="2026-10-05 12:00")])
        self.run_export([path])
        name = "2026-10-05 1200 linkedin person li-1"
        folder = Path(self.box, "Posts %s" % test_export.RUN, "4 Ready to post", name)
        folder.mkdir(parents=True)
        (folder / "note from Ava.txt").write_text("nice", encoding="utf-8")
        self.use(self.brand)
        ask = ("--brand", self.brand.id, "--posts", test_export.RUN)
        self.assertNotIn("(version 2)", self.cli("preview", *ask)[1])
        (folder / "2.png").write_bytes(b"an old picture")
        self.assertIn(name + " (version 2)", self.cli("preview", *ask)[1])

    def test_only_posts_that_are_still_what_was_approved_go(self):
        ok = self.approved("ig-1", platform="instagram", media_paths=[self.image()], scheduled_time_local="2026-10-05 06:30")
        hand, edited, gone = (self.approved("li-%d" % n, scheduled_time_local="2026-10-0%d 12:00" % n) for n in (6, 7, 8))
        path = self.save([ok, hand, edited, gone])
        self.run_export([path])
        run = Path(self.brand.path("Output", "ready-to-post", test_export.RUN))
        (run / "2026-10-07 1200 linkedin person li-7" / "post.txt").write_text("changed by hand", encoding="utf-8")
        H.mark_posted(self.brand, "li-6", "https://www.linkedin.com/posts/x-1", "2026-10-06 12:00", confirm=True,
                      now=test_board.NOW.replace(year=2027))
        posts, meta = test_export.P.load_batch(path, self.brand.id)
        posts[3].status = "scheduled"
        test_export.P.save_batch(posts, path, meta)

        self.use(self.brand)
        code, out = self.cli("send", "--brand", self.brand.id, "--posts", test_export.RUN, "--confirm")
        self.assertEqual(code, 0, out)
        home = "Posts %s/4 Ready to post/" % test_export.RUN
        self.assertEqual(self.there(), [home + n for n in (
            "2026-10-05 0630 instagram person ig-1/1.png", "2026-10-05 0630 instagram person ig-1/post.txt", "README.txt",
            "schedule.csv")] + ["Posts %s/What is in this folder.txt" % test_export.RUN])
        for why in ("put up by hand", "not what was approved", "marked 'scheduled'"):
            self.assertIn(why, out)
        self.assertNotIn("li-7", Path(self.box, home, "README.txt").read_text(encoding="utf-8"))

    def test_a_post_moved_since_its_folder_was_saved_is_listed_at_its_new_time(self):
        path = self.save([self.approved("li-1", scheduled_time_local="2026-10-05 12:00")])
        self.run_export([path])
        posts, meta = test_export.P.load_batch(path, self.brand.id)
        posts[0].scheduled_time_local = "2026-10-08 10:30"
        test_export.P.save_batch(posts, path, meta)
        guides = {i["names"][0]: i["data"].decode("utf-8-sig") for i in DV.make_plan(self.brand, posts=test_export.RUN).items
                  if len(i["names"]) == 1}
        self.assertIn("1,2026-10-08,10:30,", guides["schedule.csv"])
        self.assertIn("1. 2026-10-08 10:30", guides["README.txt"])

    def test_posts_are_not_sent_for_review_and_a_strangers_list_is_refused(self):
        self.use(self.brand)
        code, out = self.cli("preview", "--brand", self.brand.id, "--posts", "x", "--for-review")
        self.assertEqual(code, 1)
        self.assertIn("review page", out)
        folder = self.brand.path("Output", "ready-to-post", "x")
        os.makedirs(folder)
        Path(folder, "manifest.json").write_text(json.dumps({"brand": "stride-physio", "posts": []}), encoding="utf-8")
        code, out = self.cli("preview", "--brand", self.brand.id, "--posts", "x")
        self.assertEqual(code, 1)
        self.assertIn("does not belong to", out)


class TestScriptsAndLongVideos(Shared, test_board.BoardCase):
    def test_a_script_goes_only_with_a_yes_to_its_exact_words(self):
        yes, no, _pitch = self.pitches(['Why: "dense" loaves? <part 1>', "Second", "Third"])
        path, text = self.written(yes)
        self.written(no)
        self.said_yes(yes)
        plan = DV.make_plan(self.bakery, scripts=test_board.WEEK)
        names = [i["rel"].rsplit("/", 1)[-1] for i in plan.items]
        self.assertEqual(len(names), 2)
        self.assertTrue(names[1].endswith("teleprompter.txt"))
        for i in plan.items:
            self.assertTrue(all(test_export.windows_safe(part) for part in i["rel"].split("/")), i["rel"])
        self.assertEqual([i["rel"].split("/")[1] for i in DV.make_plan(self.bakery, scripts=test_board.WEEK, review=True).items],
                         [DV.REVIEW] * 2)
        SP.write_text(path, text + "\none more line")
        self.assertEqual(DV.make_plan(self.bakery, scripts=test_board.WEEK).items, [])

    def film(self, brand):
        home = montage.film_dir(brand, "Opening day")
        os.makedirs(home)
        Path(home, montage.FILM_FILE).write_bytes(b"a film")
        common.write_json_atomic(os.path.join(home, montage.REPORT_FILE), {"dry_run": False})
        return home

    def test_a_long_video_needs_a_check_and_a_persons_name(self):
        home = self.film(self.bakery)
        self.assertIn("--approved-by", DV.make_plan(self.bakery, long_video="Opening day").left_out[0]["why"])
        plan = DV.make_plan(self.bakery, long_video="Opening day", approved_by="Ava Lindqvist")
        self.assertEqual([(i["rel"], i["about"]) for i in plan.items],
                         [("Opening day/3 Long videos/Opening day.mp4", "Ava Lindqvist said it is ready")])
        os.utime(os.path.join(home, montage.REPORT_FILE), (1, 1))                  # made again after its check
        self.assertEqual(DV.make_plan(self.bakery, long_video="Opening day", approved_by="Ava Lindqvist").items, [])

    def deliver_film(self, content=None, **more):
        home = Path(montage.film_dir(self.bakery, "Opening day"))
        if content:
            (home / montage.FILM_FILE).write_bytes(content)
            os.utime(home / montage.REPORT_FILE)
        plan = DV.make_plan(self.bakery, long_video="Opening day", approved_by="Ava Lindqvist", **more)
        return DV.send(self.bakery, plan, self.box)

    def test_going_back_to_an_earlier_cut_makes_that_one_the_newest(self):
        self.film(self.bakery)
        self.use(self.bakery)
        for content in (b"first cut", b"second cut", b"first cut"):
            self.deliver_film(content)
        listed = Path(self.box, "Opening day", DV.LIST_FILE).read_text(encoding="utf-8")
        self.assertIn("OLDER. Use Opening day.mp4 instead.", listed)
        self.assertNotIn("Use Opening day (version 2).mp4", listed)

    def test_check_lets_go_of_trouble_that_is_over(self):
        self.film(self.bakery)
        self.use(self.bakery)
        real = SF.run

        def dies(jobs, **kw):
            for job, said in real(jobs, **kw):
                if not job.get("dry", True):
                    raise SF.Stalled("no answer")
                yield job, said
        with mock.patch.object(SF, "run", dies), self.assertRaises(SF.Stalled):
            self.deliver_film()
        self.assertIn("did not finish", " ".join(DV.check(self.bakery, self.box)["notes"]))
        self.deliver_film(b"made again")
        self.assertEqual(self.cli("check", "--brand", "maple-and-main")[0], 0)

    def test_review_copies_somebody_took_away_are_no_failure(self):
        self.film(self.bakery)
        self.use(self.bakery)
        DV.send(self.bakery, DV.make_plan(self.bakery, long_video="Opening day", review=True), self.box)
        self.deliver_film()
        shutil.rmtree(Path(self.box, "Opening day", DV.REVIEW))
        code, out = self.cli("check", "--brand", "maple-and-main")
        self.assertEqual((code, "MISSING" in out), (0, False), out)
        self.assertIn("took them away", out)

    def test_a_long_title_keeps_the_word_teleprompter(self):
        for title in ("Short", "Why your sourdough comes out dense even when you follow the recipe exactly as it was written"):
            names = [DV._safe_file(n) for n in (title + ".txt", DV._named(title, " - teleprompter.txt"))]
            self.assertTrue(names[1].endswith(" - teleprompter.txt"), names)
            self.assertLessEqual(len(names[1]), DV.NAME_MAX + 4)
        self.assertEqual(DV._named("Short", " - teleprompter.txt"), "Short - teleprompter.txt")

    def test_a_regulated_brands_long_video_needs_the_named_person(self):
        self.film(self.clinic)
        self.assertEqual(DV.make_plan(self.clinic, long_video="Opening day", approved_by="Anybody").items, [])
        who = "Tomas Okafor"
        self.clinic = brands.update("stride-physio", {"compliance": {"sign_off_by": who}})
        self.assertNotEqual(self.clinic.data["business"].get("regulated", "none"), "none")
        self.assertEqual(DV.make_plan(self.clinic, long_video="Opening day", approved_by="Somebody Else").items, [])
        self.assertEqual(len(DV.make_plan(self.clinic, long_video="Opening day", approved_by=who).items), 1)

    def test_clashing_and_overlong_names(self):
        def two(plan, *_a):
            for n, name in enumerate(("CON.txt", "con.TXT", "x" * 300 + ".txt")):
                plan.words("1 Scripts", ["a" * 150, name], "words %d" % n, "", "source %d" % n)
        with mock.patch.object(DV, "_plan_scripts", two):
            plan = DV.make_plan(self.bakery, scripts="w", into="AUX. ")
        self.assertEqual(len({i["rel"].casefold() for i in plan.items}), 2)
        self.assertTrue(all(test_export.windows_safe(p) for i in plan.items for p in i["rel"].split("/")))
        self.assertIn("too long", plan.left_out[0]["why"])


class TestTheCommand(unittest.TestCase):
    def test_help_and_mistakes_do_nothing(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(DV.cli_deliver(["--help"]), 0)
            self.assertEqual(DV.cli_deliver(["send", "--help"]), 0)
            self.assertEqual(DV.cli_deliver([]), 2)
            self.assertEqual(DV.cli_deliver(["check", "--confirm"]), 2)
            self.assertEqual(DV.cli_deliver(["preview", "--brand", "no-such-brand", "--clips", "x"]), 1)
        self.assertIn("deliver check", out.getvalue())


if __name__ == "__main__":
    unittest.main()
