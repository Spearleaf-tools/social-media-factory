"""Only the made-up bakery travels with the Social Media Factory.

    python -m unittest tests.test_only_the_bakery_is_shared -v

A real brand's folder under Client/ must never be committed, in the team's copy or the public one.
"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWED = ("Client/README.md", "Client/maple-and-main/")


class TestOnlyTheBakeryIsShared(unittest.TestCase):
    def test_nothing_else_under_client_is_tracked(self):
        try:
            done = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--", "Client"],
                                  capture_output=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            self.skipTest("git is not available here")
        if done.returncode != 0:
            self.skipTest("this copy is not a git repository")
        tracked = [p for p in done.stdout.decode("utf-8").split("\0") if p]
        extra = [p for p in tracked if not p.startswith(ALLOWED)]
        self.assertEqual(extra, [], "a brand other than the example bakery is committed; "
                                    "take it out with: git rm -r --cached <its folder>")


if __name__ == "__main__":
    unittest.main(verbosity=2)
