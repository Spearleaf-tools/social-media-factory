"""A brand's private home: what is saved, what stays behind, and what is refused. No network: the "home" is a
bare repo in a temporary folder, and the address check is told whether strangers can read it."""
import contextlib
import io
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from unittest import mock

from smf import backup as BK
from smf import brands, keys

PRIVATE, PUBLIC = (lambda _a: False), (lambda _a: True)


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class Home(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.tmp, onerror=self._unlock))
        self.client = os.path.join(self.tmp, "Client")
        self.folder = os.path.join(self.client, "corner-bakery")
        shutil.copytree(os.path.join(keys.ROOT, "Client", "maple-and-main"), self.folder)
        settings = os.path.join(self.folder, "brand-master.json")
        with open(settings, encoding="utf-8") as f:
            text = f.read().replace('"id": "maple-and-main"', '"id": "corner-bakery"')
        with open(settings, "w", encoding="utf-8") as f:
            f.write(text)
        self.home = os.path.join(self.tmp, "home.git")
        subprocess.run(["git", "init", "-q", "--bare", self.home], check=True)
        for what in (mock.patch.object(brands, "CLIENT_DIR", self.client), mock.patch.object(BK, "check_address")):
            what.start()
            self.addCleanup(what.stop)

    @staticmethod
    def _unlock(func, path, _why):
        os.chmod(path, 0o700)
        func(path)

    def write(self, name, text="x"):
        path = os.path.join(self.folder, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(text.encode("utf-8"))

    def run_quiet(self, work, *args, **more):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            work(*args, **more)
        return out.getvalue()

    def held(self):
        said = subprocess.run(["git", "-c", "core.quotepath=false", "--git-dir", self.home, "ls-tree", "-r", "--name-only", "main"],
                              capture_output=True, encoding="utf-8")
        return said.stdout.splitlines()

    def test_a_home_holds_the_work_and_not_the_video_keys_or_journal(self):
        self.write("Studio/scripts/café one.md", "line\r\nline\n")
        for name in ("Output/a.mp4", "Output/b.MOV", "keys.env", "Brand/journal.md"):
            self.write(name)
        with mock.patch.object(BK, "BIG", 200000):
            self.write("Output/huge.png", "x" * 200001)
            out = self.run_quiet(BK.give_home, "corner-bakery", self.home, True, PRIVATE)
        self.assertIn("huge.png", out)
        held = self.held()
        self.assertIn("Studio/scripts/café one.md", held)
        self.assertIn("brand-master.json", held)
        for name in ("Output/a.mp4", "Output/b.MOV", "keys.env", "Brand/journal.md", "Output/huge.png"):
            self.assertNotIn(name, held)

    def test_a_preview_changes_nothing(self):
        self.run_quiet(BK.give_home, "corner-bakery", self.home, False, PRIVATE)
        self.assertFalse(BK.has_home(self.folder))
        self.assertEqual([], self.held())

    def test_an_address_anybody_can_read_is_refused_every_time(self):
        with self.assertRaisesRegex(BK.BackupError, "Anybody can read"):
            BK.give_home("corner-bakery", self.home, True, PUBLIC)
        self.assertFalse(BK.has_home(self.folder))
        self.run_quiet(BK.give_home, "corner-bakery", self.home, True, PRIVATE)
        self.write("Brand/new.md")
        with self.assertRaisesRegex(BK.BackupError, "Anybody can read"), contextlib.redirect_stdout(io.StringIO()):
            BK.save("corner-bakery", True, PUBLIC)
        self.assertNotIn("Brand/new.md", self.held())

    def test_a_file_with_a_key_in_it_stops_the_save_and_the_key_is_never_said(self):
        self.write("Brand/notes.md", "my key is made-up-key-1234567890")
        with mock.patch.dict(os.environ, {"APIFY_API_TOKEN": "made-up-key-1234567890"}):
            with self.assertRaises(BK.BackupError) as e:
                self.run_quiet(BK.give_home, "corner-bakery", self.home, True, PRIVATE)
        self.assertIn("Brand/notes.md", str(e.exception))
        self.assertNotIn("1234567890", str(e.exception))
        self.assertEqual([], self.held())
        self.assertFalse(BK.has_home(self.folder), "no half-made home is left behind")

    def test_two_computers(self):
        self.write("Brand/notes.md", "one\n")
        self.run_quiet(BK.give_home, "corner-bakery", self.home, True, PRIVATE)
        other = os.path.join(self.tmp, "Other")
        os.makedirs(other)
        with mock.patch.object(brands, "CLIENT_DIR", other):
            self.run_quiet(BK.bring, "corner-bakery", self.home, True, PRIVATE)
            with open(os.path.join(other, "corner-bakery", "Brand", "notes.md"), "w", encoding="utf-8") as f:
                f.write("theirs\n")
            self.run_quiet(BK.save, "corner-bakery", True, PRIVATE)
        self.write("Brand/other.md", "mine too\n")
        self.run_quiet(BK.save, "corner-bakery", True, PRIVATE)              # different files join by themselves
        with open(os.path.join(self.folder, "Brand", "notes.md"), encoding="utf-8") as f:
            self.assertEqual("theirs\n", f.read())
        with mock.patch.object(brands, "CLIENT_DIR", other):
            with open(os.path.join(other, "corner-bakery", "Brand", "notes.md"), "w", encoding="utf-8") as f:
                f.write("theirs again\n")
            self.run_quiet(BK.save, "corner-bakery", True, PRIVATE)
        self.write("Brand/notes.md", "mine\n")
        with self.assertRaisesRegex(BK.BackupError, "same lines"), contextlib.redirect_stdout(io.StringIO()):
            BK.save("corner-bakery", True, PRIVATE)
        with open(os.path.join(self.folder, "Brand", "notes.md"), encoding="utf-8") as f:
            self.assertEqual("mine\n", f.read(), "this computer's words are still here")

    def test_every_kind_of_video_the_factory_takes_stays_behind(self):
        from smf.video import montage
        kinds = [e[1:] for e in montage.VIDEO_EXT] + ["Mts", "WMV", "Ogg"]
        for ext in kinds:
            self.write("Inputs/Footage/clip." + ext)
        self.run_quiet(BK.give_home, "corner-bakery", self.home, True, PRIVATE)
        self.assertEqual([p for p in self.held() if "/clip." in p], [])
        self.write(".gitignore", "# Made by the Social Media Factory. This is one brand's private home.\n*.mp4\n")    # an older list
        self.write("Inputs/Footage/more.m2ts")
        self.run_quiet(BK.save, "corner-bakery", True, PRIVATE)
        self.assertEqual([p for p in self.held() if "Footage" in p and not p.endswith((".md", ".json"))], [])

    def test_keynote_goes_and_a_file_of_keys_does_not(self):
        old = BK.IGNORE.replace("*.pem\n", "*.pem\n*.key\n") + "my-own-line\n"
        self.write(".gitignore", old)
        self.write("Inputs/Material/My workshop.key", "PK\x03\x04 slides")
        self.write("Inputs/Material/Folder.key/Index.zip", "slides")
        self.write("Inputs/server.key", "-----BEGIN something")
        out = self.run_quiet(BK.give_home, "corner-bakery", self.home, True, PRIVATE)
        held = self.held()
        for name in ("Inputs/Material/My workshop.key", "Inputs/Material/Folder.key/Index.zip"):
            self.assertIn(name, held)
        self.assertNotIn("Inputs/server.key", held)
        self.assertIn("Inputs/server.key", out)
        with open(os.path.join(self.folder, ".gitignore"), encoding="utf-8") as f:
            now = f.read()
        self.assertIn("my-own-line", now)
        self.assertNotIn("*.key", now)
        self.assertIn("nothing waiting", self.run_quiet(BK.show))
        self.write("Inputs/Material/Second.key", "PK made-up-key-1234567890")             # a known key inside is still refused
        with mock.patch.dict(os.environ, {"APIFY_API_TOKEN": "made-up-key-1234567890"}), self.assertRaisesRegex(BK.BackupError, "Second.key"):
            self.run_quiet(BK.save, "corner-bakery", True, PRIVATE)

    def test_looking_changes_nothing_and_a_locked_list_stops_only_the_save(self):
        self.run_quiet(BK.give_home, "corner-bakery", self.home, True, PRIVATE)
        old = BK.IGNORE.replace("*.pem\n", "*.pem\n*.key\n")
        self.write(".gitignore", old)
        self.write("Inputs/Material/My workshop.key", "PK slides")
        read = lambda: open(os.path.join(self.folder, ".gitignore"), encoding="utf-8").read()
        with mock.patch.object(brands, "write_text_atomic", side_effect=PermissionError(13, "file locked")):
            self.assertIn("2 change(s) not saved yet", self.run_quiet(BK.show))     # the list itself, and the Keynote file it hides
            self.assertIn("Nothing was sent", self.run_quiet(BK.save, "corner-bakery", False, PRIVATE))
            with self.assertRaisesRegex(BK.BackupError, "nothing was sent. file locked"):
                self.run_quiet(BK.save, "corner-bakery", True, PRIVATE)
        self.assertEqual(read(), old)
        self.run_quiet(BK.save, "corner-bakery", True, PRIVATE)
        self.assertIn("Inputs/Material/My workshop.key", self.held())
        self.assertIn("nothing waiting", self.run_quiet(BK.show))

    def test_two_computers_that_both_added_proof_are_told_what_to_do_and_lose_nothing(self):
        from smf.studio import proof
        titles = lambda: [r["title"] for r in proof.items(brands.load("corner-bakery"))]
        proof.add(brands.load("corner-bakery"), "fact", "Shared", source="till")
        self.run_quiet(BK.give_home, "corner-bakery", self.home, True, PRIVATE)
        other = os.path.join(self.tmp, "Other")
        os.makedirs(other)
        with mock.patch.object(brands, "CLIENT_DIR", other):
            self.run_quiet(BK.bring, "corner-bakery", self.home, True, PRIVATE)
            proof.add(brands.load("corner-bakery"), "fact", "Theirs", source="till")
            self.run_quiet(BK.save, "corner-bakery", True, PRIVATE)
        proof.add(brands.load("corner-bakery"), "fact", "Mine", source="till")
        with self.assertRaisesRegex(BK.BackupError, "Two computers, one list"):
            self.run_quiet(BK.save, "corner-bakery", True, PRIVATE)
        self.assertEqual(titles(), ["Shared", "Mine"])
        with open(os.path.join(keys.ROOT, ".claude", "skills", "save-brand", "SKILL.md"), encoding="utf-8") as f:
            self.assertIn("## Two computers, one list", f.read())
        here = lambda *a: subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@localhost"] + list(a), cwd=self.folder, capture_output=True)
        shutil.copyfile(os.path.join(self.folder, "Studio", "registry.db"), os.path.join(self.folder, "Studio", "registry-this-computer.db"))
        for step in (["merge", "origin/main"], ["checkout", "--theirs", "Studio/registry.db"], ["add", "Studio"], ["commit", "--no-edit"]):
            here(*step)
        self.assertEqual(titles(), ["Shared", "Theirs"])
        proof.add(brands.load("corner-bakery"), "fact", "Mine", source="till")
        self.run_quiet(BK.save, "corner-bakery", True, PRIVATE)
        self.assertIn("Studio/registry-this-computer.db", self.held())
        self.assertEqual(titles(), ["Shared", "Theirs", "Mine"])

    def test_a_brand_the_factory_repo_keeps_is_refused(self):
        with mock.patch.object(BK, "_kept_by_the_factory", return_value=True):
            with self.assertRaisesRegex(BK.BackupError, "shared with everybody"):
                BK.give_home("corner-bakery", self.home, True, PRIVATE)

    def test_the_library_has_a_home_like_a_brand(self):
        from smf.studio import craft_library as L
        shelf = L.home("shelf.db")
        os.makedirs(L.home("Sources"))
        with contextlib.closing(sqlite3.connect(shelf)) as con, con:
            con.execute("CREATE TABLE videos (creator, caption, url, transcript)")
            con.execute("INSERT INTO videos VALUES ('Ada Vale', 'Hooks', '', 'open on the loaf')")
        L.connect(shelf)
        self.assertIn("_library: NO HOME YET", self.run_quiet(BK.show))
        self.assertIn("Nothing was sent", self.run_quiet(BK.give_home, "_library", self.home, False, PRIVATE))
        self.assertIn("no private home yet", self.run_quiet(BK.main, ["--brand", "_library"]))
        self.run_quiet(BK.give_home, "_library", self.home, True, PRIVATE)
        self.assertIn("shelf.db", self.held())
        other = os.path.join(self.tmp, "Other")
        with mock.patch.object(brands, "CLIENT_DIR", other):
            os.makedirs(other)
            self.run_quiet(BK.bring, "_library", self.home, True, PRIVATE)
            self.assertEqual(os.path.join(L.home(), "shelf.db"), L.connected())
            self.assertEqual(1, len(list(L.outside_sources(L.connected()))))

    def test_the_list_says_who_has_no_home(self):
        self.assertIn("NO HOME YET", self.run_quiet(BK.show))
        self.run_quiet(BK.give_home, "corner-bakery", self.home, True, PRIVATE)
        self.assertIn("nothing waiting", self.run_quiet(BK.show))
        self.write("Brand/new.md")
        self.assertIn("1 change(s) not saved yet", self.run_quiet(BK.show))


GIT = "git" + "@github.com:a/b.git"                             # in two parts, so no check takes it for an email address


class Address(unittest.TestCase):
    def test_what_an_address_may_look_like(self):
        for good in ("https://github.com/a/b", GIT):
            BK.check_address(good)
        for bad in ("", "/some/folder", "http://github.com/a/b", "https://name:pass" + "@github.com/a/b", "--upload-pack=x"):
            with self.assertRaises(BK.BackupError):
                BK.check_address(bad)

    def test_a_stranger_tries_the_web_address(self):
        self.assertEqual("https://github.com/a/b.git", BK._open_address(GIT))
        self.assertEqual("https://github.com/a/b.git", BK._open_address("ssh://%s/a/b.git" % GIT.split(":")[0]))
        self.assertEqual("https://github.com/a/b", BK._open_address("https://github.com/a/b"))


if __name__ == "__main__":
    unittest.main()
