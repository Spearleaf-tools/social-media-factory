"""The add-ons stay optional: every one says what it needs, and nothing outside smf/addons leans on them."""
import re
import unittest
from pathlib import Path
from unittest import mock

from smf import checks, guide, status

ROOT = Path(__file__).resolve().parents[1]
IMPORT = re.compile(r"^\s*(?:from\s+smf\s+import\s+.*\baddons\b|(?:from|import)\s+smf\.addons\b)", re.M)


class TestAddOnsStayOptional(unittest.TestCase):
    def test_nothing_outside_the_folder_imports_an_add_on(self):
        for path in (ROOT / "smf").rglob("*.py"):
            if "addons" in path.relative_to(ROOT / "smf").parts:
                continue
            self.assertIsNone(IMPORT.search(path.read_text(encoding="utf-8")), path.name)

    def test_the_search_would_catch_one(self):
        for line in ("from smf.addons import x", "import smf.addons.x", "from smf import keys, addons",
                     "    from smf.addons.x import y"):
            self.assertIsNotNone(IMPORT.search(line), line)

    def test_every_add_on_says_what_it_needs_and_the_guide_prints_it(self):
        rows = [f for f in status.load_features()["features"] if f["section"] == "addons"]
        self.assertTrue(rows)
        for f in rows:
            extras = f.get("needs", {}).get("extras", [])
            self.assertTrue(extras, f["id"])
            for words in extras:
                self.assertIn(words, guide._needs_line(f))

    def test_a_mac_only_add_on_says_so_elsewhere(self):
        with mock.patch.object(checks.sys, "platform", "win32"):
            self.assertEqual(checks.mac(), (False, "this one only works on a Mac"))
        with mock.patch.object(checks.sys, "platform", "darwin"):
            self.assertEqual(checks.mac(), (True, ""))


if __name__ == "__main__":
    unittest.main()
