"""What holds for every test: Mission Control's settings file on this computer belongs to the person, and no test may
reach it. A test that needs one points `mission.LOOK` at its own temporary folder (PageCase, DoorCase and HelpCase do).
And a brand made in a test is in New York unless the test says otherwise, whatever clock the computer running it is on."""
import hashlib
import os
import sys
import unittest

from smf import brands

read_this_computers_timezone = brands.computers_timezone        # the real one, for the tests of it
brands.computers_timezone = lambda: "America/New_York"

THEIRS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".factory", "mission-control.json")
REACHED = []                                            # which tests tried, never what is in the file


def as_it_is():
    """The file's fingerprint and the time it was last changed; None when there is no file."""
    try:
        with open(THEIRS, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest(), os.stat(THEIRS).st_mtime_ns
    except FileNotFoundError:
        return None


BEFORE = as_it_is()


def _keep_out(event, args):
    if event in ("open", "os.rename", "os.remove"):
        for path in args[:2]:
            if isinstance(path, (str, os.PathLike)) and os.fspath(path).endswith("mission-control.json") \
                    and os.path.abspath(path) == THEIRS and not _keep_out.off:
                REACHED.append(event)
                raise RuntimeError("A test reached for this computer's own Mission Control settings. Point mission.LOOK "
                                   "at a temporary file.")


_keep_out.off = False
sys.addaudithook(_keep_out)                             # Python's own notice of every file opened, renamed or removed


class TheirSettingsAreUntouched(unittest.TestCase):
    """Last of a full run (python -m unittest discover -s tests -t .)."""

    def test_no_test_reached_this_computers_own_settings_file(self):
        _keep_out.off = True
        try:
            now = as_it_is()
        finally:
            _keep_out.off = False
        self.assertEqual(REACHED, [])
        self.assertTrue(now == BEFORE, "Mission Control's own settings file changed during the tests.")


def load_tests(loader, tests, pattern):
    here = os.path.dirname(os.path.abspath(__file__))
    tests.addTests(loader.discover(here, pattern or "test*.py", os.path.dirname(here)))
    tests.addTests(loader.loadTestsFromTestCase(TheirSettingsAreUntouched))
    return tests
