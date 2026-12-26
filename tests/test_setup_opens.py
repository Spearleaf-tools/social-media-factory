"""The first setup that finishes opens Mission Control, once, and never at the cost of setup itself.

    python -m unittest tests.test_setup_opens -v

Setup's downloads are stand-ins, and so are the browser and the program it would start. The address is a free one on
this computer, never 8630.
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import bootstrap                                                  # noqa: E402
from smf.board_all import door                                             # noqa: E402

LAST = 'Setup finished. To begin, say "start" to your AI.'


class SetupCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="setup ' é ")
        self.addCleanup(tmp.cleanup)
        self.venv = os.path.join(tmp.name, "env")
        self.py = bootstrap._python_in(self.venv)
        self.broken = ""                                                   # a word in the step that fails
        self.hello = {"app": door.APP_NAME, "copy": door.copy_mark(), "pid": os.getpid()}
        with HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as free:
            self.port = free.server_port                                   # closed again: nobody has it
        self.browser = mock.Mock(return_value=True)
        self.start = mock.Mock(side_effect=lambda *a, **k: self.answer(self.hello) or mock.Mock(**{"poll.return_value": None}))
        for p in (mock.patch.object(bootstrap, "STATE_DIR", tmp.name),
                  mock.patch.object(bootstrap, "STATE_FILE", os.path.join(tmp.name, "state.json")),
                  mock.patch.object(bootstrap, "LOG_FILE", os.path.join(tmp.name, "setup.log")),
                  mock.patch.object(bootstrap, "venv_dir", lambda: self.venv),
                  mock.patch.object(bootstrap, "find_uv", return_value="uv"),
                  mock.patch.object(bootstrap, "run", self.step),
                  mock.patch.object(bootstrap, "_really_installed", return_value=True),
                  mock.patch.object(bootstrap.subprocess, "check_output", return_value=b"3.12\n"),
                  mock.patch.object(bootstrap, "ensure_keys_file", return_value=False),
                  mock.patch.object(bootstrap, "ensure_node", return_value=False),
                  mock.patch.object(bootstrap, "ensure_hyperframes", return_value=False),
                  mock.patch.object(bootstrap, "ensure_title_browser", return_value=False),
                  mock.patch.object(door, "PORT", self.port),
                  mock.patch.object(door.subprocess, "Popen", self.start),
                  mock.patch.object(bootstrap.sys, "platform", "darwin" if sys.platform.startswith("linux") else sys.platform),
                  mock.patch("webbrowser.open", self.browser)):
            p.start()
            self.addCleanup(p.stop)

    def step(self, cmd, env_extra=None, what=""):
        if self.broken and self.broken in " ".join(cmd):
            raise bootstrap.StepFailed("the download stopped.")
        if "venv" in cmd:
            os.makedirs(os.path.dirname(self.py))
            Path(self.py).write_text("#!/bin/sh\n", encoding="utf-8")
        return ""

    def answer(self, hello):
        """Somebody has the address now, and says this when asked who it is."""
        class Says(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(hello).encode("utf-8"))

            def log_message(self, *_args):
                pass
        server = HTTPServer(("127.0.0.1", self.port), Says)
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def setup_says(self, *args, code=0):
        with mock.patch("sys.stdout", io.StringIO()) as out:
            self.assertEqual(bootstrap.setup(list(args)), code, out.getvalue())
        return out.getvalue()

    def opened(self):
        return self.start.call_count, self.browser.call_count

    def before_the_marker(self):
        """A copy whose core setup finished with a version that wrote no marker."""
        self.setup_says("--no-open")
        state = bootstrap.load_state()
        del state["welcome"]
        bootstrap.save_state(state)


class TestTheFirstSetupOpensMissionControl(SetupCase):
    def test_a_first_install_opens_it_with_the_factorys_own_python(self):
        words = self.setup_says()
        self.assertEqual(self.opened(), (1, 1))
        self.browser.assert_called_once_with(door.URL)
        command, how = self.start.call_args[0][0], self.start.call_args[1]
        self.assertEqual((command[0], command[2:]), (self.py, ["boards", "--no-browser"]))
        self.assertTrue(how.get("start_new_session") or how.get("creationflags"))
        self.assertIn("The Social Media Factory is open in the browser: " + door.URL, words)
        self.assertEqual(words.strip().splitlines()[-1], LAST)

    def test_a_second_run_opens_nothing(self):
        self.setup_says()
        for args in ((), ("--force",)):
            self.assertEqual(self.setup_says(*args).strip().splitlines()[-1], LAST)
        self.assertEqual(self.opened(), (1, 1))

    def test_a_copy_set_up_before_the_marker_existed_is_not_new(self):
        self.before_the_marker()
        self.setup_says()
        self.assertEqual(self.opened(), (0, 0))
        self.assertEqual(bootstrap.load_state()["welcome"], "not needed")

    def test_nor_is_it_when_its_update_rebuilds_everything_and_fails_the_first_time(self):
        self.before_the_marker()
        os.remove(self.py)
        os.rmdir(os.path.dirname(self.py))
        self.broken = "pip install"
        self.setup_says(code=1)
        self.assertNotIn("tiers", bootstrap.load_state())                   # nothing left to tell it by but the marker
        self.broken = ""
        self.setup_says()
        self.assertEqual(self.opened(), (0, 0))

    def test_a_failed_setup_does_not_use_it_up_wherever_it_stopped(self):
        for step in ("venv", "pip install", "playwright install"):
            self.broken = step
            self.assertNotIn("Setup finished", self.setup_says(code=1))
        with mock.patch.object(bootstrap, "ensure_keys_file", side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):                       # the last step, stopped by hand
            self.broken = ""
            self.setup_says()
        self.assertEqual(self.opened(), (0, 0))
        self.setup_says()
        self.assertEqual(self.opened(), (1, 1))

    def test_video_only_never_opens_it_and_does_not_use_it_up(self):
        self.assertEqual(self.setup_says("--tier", "video").strip().splitlines()[-1], LAST)
        self.setup_says("--tier", "video")
        self.assertEqual(self.opened(), (0, 0))
        self.setup_says()
        self.assertEqual(self.opened(), (1, 1))
        self.setup_says("--tier", "video")
        self.assertEqual(self.opened(), (1, 1))


class TestSetupFinishesWhateverHappensToThePage(SetupCase):
    def test_the_address_held_by_somebody_else_is_said_and_never_given(self):
        for hello, who in (({"app": door.APP_NAME, "copy": "another1", "pid": 5}, "another copy of the Social Media Factory"),
                           ({"hello": "world"}, "another program")):
            with self.subTest(who), mock.patch.object(door, "ask", return_value=hello):
                bootstrap.save_state({})
                words = self.setup_says()
                self.assertIn("because %s on this computer is using its page" % who, words)
                self.assertNotIn("127.0.0.1", words)
                self.assertEqual(words.strip().splitlines()[-1], LAST)
        self.assertEqual(self.opened(), (0, 0))

    def test_a_real_page_of_another_copy_is_recognised(self):
        self.answer(dict(self.hello, copy="another1"))
        self.assertIn("another copy of the Social Media Factory", self.setup_says())
        self.assertEqual(self.opened(), (0, 0))

    def test_when_it_cannot_open_the_address_and_what_to_say_are_printed(self):
        def nobody():
            return mock.patch.object(door, "open_up", return_value="nobody")
        for name, cannot in (("it never answers", nobody()),
                             ("the program may not start", mock.patch.object(self.start, "side_effect", PermissionError("sandbox"))),
                             ("no browser", mock.patch.object(self.browser, "return_value", False)),
                             ("the browser fails", mock.patch.object(self.browser, "side_effect", RuntimeError("no screen")))):
            with self.subTest(name), cannot:
                bootstrap.save_state({})
                words = self.setup_says()
                self.assertIn("could not be opened in a browser from here. Its address is " + door.URL, words)
                self.assertNotIn("Traceback", words)
                self.assertEqual(words.strip().splitlines()[-1], LAST)

    def test_a_program_that_gives_up_is_not_waited_for(self):
        self.start.side_effect = lambda *a, **k: mock.Mock(**{"poll.return_value": 1})
        with mock.patch.object(door.time, "sleep") as waited:
            self.assertIn("Its address is " + door.URL, self.setup_says())
        self.assertEqual((waited.call_count, self.opened()), (1, (1, 0)))

    def test_a_linux_computer_without_a_screen_is_not_given_a_text_browser(self):
        self.answer(self.hello)
        with mock.patch.object(bootstrap.sys, "platform", "linux"), \
                mock.patch.dict(os.environ, {"DISPLAY": "", "WAYLAND_DISPLAY": ""}):
            self.assertIn("Its address is " + door.URL, self.setup_says())
        self.browser.assert_not_called()


class TestAnAutomatedSetupOpensNothing(SetupCase):
    def test_told_not_to_it_starts_and_opens_nothing_then_or_later(self):
        with mock.patch.object(bootstrap, "open_welcome", side_effect=AssertionError("it tried to open")):
            words = self.setup_says("--no-open")
            self.setup_says()                                              # the first finished setup is over
        self.assertEqual(self.opened(), (0, 0))
        self.assertNotIn("open in the browser", words)
        self.assertEqual(words.strip().splitlines()[-1], LAST)

    def test_every_setup_in_the_blank_computer_tests_says_so(self):
        for name, runs in (("mac_blank_computer.sh", 3), ("windows_blank_computer.ps1", 4)):
            lines = [line for line in (ROOT / "tests" / "ci" / name).read_text(encoding="utf-8").splitlines()
                     if re.search(r'factory\.py" setup|\$Factory setup|first-run\.(sh|ps1)"', line)]
            self.assertEqual(len(lines), runs, name)
            for line in lines:
                self.assertIn("--no-open", line)

    def test_the_first_run_scripts_pass_it_on(self):
        for name, passed in (("first-run.sh", 'factory.py setup "$@"'), ("first-run.ps1", "factory.py setup @args")):
            self.assertIn(passed, (ROOT / "smf" / "install" / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
