"""The page renderer's browser is fetched again when the renderer package changes.

An update can bring a newer renderer package, and each one draws with its own browser build. Setup
used to believe its old note and say "already here", which left the Factory unable to draw."""
import unittest
from unittest import mock

from smf import bootstrap


class TestTheRendererNote(unittest.TestCase):
    def setUp(self):
        self.state, self.ran = {}, []
        for name, fake in (("load_state", lambda: dict(self.state)), ("save_state", self.state.update),
                           ("run", lambda cmd, **_kw: self.ran.append(list(cmd)))):
            patch = mock.patch.object(bootstrap, name, fake)
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_locked_renderer_version_is_found(self):
        self.assertRegex(bootstrap._renderer_pin(), r"^playwright==\d")

    def test_a_first_install_fetches_the_browser_and_notes_which_package_it_was_for(self):
        self.assertTrue(bootstrap.ensure_renderer("py"))
        self.assertEqual(len(self.ran), 1)
        self.assertEqual(self.state["renderer_for"], bootstrap._renderer_pin())

    def test_the_same_package_is_left_alone(self):
        bootstrap.ensure_renderer("py")
        self.assertFalse(bootstrap.ensure_renderer("py"))
        self.assertEqual(len(self.ran), 1)

    def test_a_note_from_before_the_package_changed_is_not_believed(self):
        self.state.update({"renderer": "2026-01-01 09:00:00", "renderer_for": "playwright==0.0.1"})
        self.assertTrue(bootstrap.ensure_renderer("py"))
        self.assertEqual(len(self.ran), 1)

    def test_an_old_note_that_names_no_package_is_not_believed(self):
        self.state.update({"renderer": "2026-01-01 09:00:00"})
        self.assertTrue(bootstrap.ensure_renderer("py"))


if __name__ == "__main__":
    unittest.main()
