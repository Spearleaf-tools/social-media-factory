"""The Social Media Factory works with any AI, so what a person reads says "your AI", not one company's name.

A line may name Claude or Codex only when it is really about that tool, and every such line is listed
here with its reason. Old data keeps its old names: journals and brand files written before still load.

    python -m unittest tests.test_neutral_words -v
"""
from __future__ import annotations

import contextlib
import io
import re
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands, services                                   # noqa: E402
from smf.studio import journal, topics, writing_cli                # noqa: E402

NAMES = re.compile(r"claude|codex", re.I)
TEXT = (".py", ".json", ".html", ".js", ".css", ".md", ".txt", ".svg")

# Names inside stored data, options, paths and addresses. Nobody reads them as a sentence, and changing
# them would break brand files, journals and commands that already exist.
STORED = re.compile(r"claude-from-(website|document|description)|--note-from-claude|[\"(]claude[\")]|"
                    r"\.claude/|claude\.(ai|com)/?\w*|claude:viewport-fit-sides")

# file -> [(words the line contains, why the name stays)]
EXCEPTIONS = {
    "smf/services.json": [
        ('"name": "ChatGPT (Codex)"', "the comparison of AI tools names each one"),
        ("Codex is the part of it that works with folders", "how to open the folder in that tool"),
        ("Every plan includes some Codex use", "that tool's own plan"),
        ("Type /hooks in Codex", "how to approve the checks in that tool"),
        ('"name": "Claude"', "the comparison of AI tools names each one"),
        ("The Claude desktop app", "how to open the folder in that tool"),
        ("A paid plan: Claude Pro", "that tool's own plan"),
        ("Say yes when Claude asks", "how to approve the checks in that tool"),
    ],
    "smf/board_all/map_sort.py": [
        ('NAME = "Claude Code"', "the one program that can sort posts by itself"),
        ('startswith(("CLAUDE", "ANTHROPIC"))', "that program's own settings, kept away from it"),
    ],
    "smf/guide.py": [
        ("Claude and the Grok terminal look in", "where each tool looks for workflows"),
        ("Codex, Antigravity, Perplexity and others", "where each tool looks for workflows"),
        ('".claude", "skills")', "the folder the workflows live in"),
    ],
    "smf/services.py": [
        ("an ordinary chat website (ChatGPT, Claude,", "which chat websites can't run it"),
        ("Claude Cowork can't either", "a Claude product that can't run it"),
    ],
    "smf/studio/journal.py": [
        ('Claude" and "> Claude asked:"', "explains the labels in older journals"),
        ("ASKED_READ =", "the question label in older journals"),
        ("_ENTRY =", "the note label in older journals"),
    ],
    "SERVICES.md": [
        ("| **ChatGPT (Codex)** |", "made from smf/services.json: the comparison of AI tools"),
        ("| **Claude** |", "made from smf/services.json: the comparison of AI tools"),
        ("an ordinary chat website (ChatGPT, Claude,", "which chat websites can't run it"),
        ("Claude Cowork can't either", "a Claude product that can't run it"),
    ],
    "guides/start-here.html": [
        ('<div class="ai"><h3>ChatGPT (Codex)</h3>', "made from smf/services.json: the comparison of AI tools"),
        ('<div class="ai"><h3>Claude</h3>', "made from smf/services.json: the comparison of AI tools"),
        ("What can't run it:", "which chat websites can't run it"),
        ("(in the Claude app, it's in the", "where one tool keeps its Open folder button"),
        ("If you've talked to ChatGPT, Claude or Gemini", "examples of a chat that already knows the business"),
        ("Written by: (ChatGPT, Claude, Gemini...)", "examples of a chat that already knows the business"),
    ],
    "README.md": [
        ("Claude, ChatGPT (Codex), Google Antigravity (Gemini), Grok Build and others.", "which AI tools can run it"),
        ("Claude app, that's in the **Code** tab", "where one tool keeps its Open folder button"),
    ],
    "HELP.md": [
        ("Codex hides that output", "what the keys check does in that tool"),
        ("Claude has already seen it", "what the keys check does in that tool"),
        ("If you use Claude, keep it up to date", "the version that made the keys check stricter"),
        ("a command that is still running (Codex)", "a limit of the keys check in that tool"),
        ("in Codex, or in Claude before 2.1.295", "a limit of the keys check in that tool"),
    ],
}


def person_facing():
    files = [p for folder in ("smf", "guides") for p in sorted((ROOT / folder).rglob("*")) if p.suffix in TEXT]
    files += [ROOT / n for n in ("README.md", "HELP.md", "SERVICES.md")]
    public = [folder / n for folder in (ROOT / "team" / "release" / "public" / ".github", ROOT / ".github")
              for n in ("CONTRIBUTING.md", "SECURITY.md") if (folder / n).is_file()]
    return [p for p in files + public if "__pycache__" not in p.parts]


class TestTheWords(unittest.TestCase):
    def test_a_name_appears_only_where_the_line_is_about_that_tool(self):
        files, found, used = person_facing(), [], set()
        self.assertGreater(len(files), 100, "the scan looked at almost nothing, so it proves nothing")
        for p in files:
            rel = p.relative_to(ROOT).as_posix()
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if not NAMES.search(STORED.sub("", line)):
                    continue
                known = [words for words, _why in EXCEPTIONS.get(rel, []) if words in line]
                used.update((rel, w) for w in known)
                if not known:
                    found.append("%s:%d  %s" % (rel, n, line.strip()[:120]))
        self.assertEqual(found, [], "say \"your AI assistant\" first, then \"your AI\", or \"ask in the chat\"")
        listed = {(rel, words) for rel, rows in EXCEPTIONS.items() for words, _why in rows}
        self.assertEqual(listed - used, set(), "an exception nothing uses any more: take it out")


class TestChoosingAnAI(unittest.TestCase):
    def setUp(self):
        self.all = services.load()["assistants"]

    def test_every_ai_says_everything_an_owner_needs_to_choose(self):
        self.assertEqual([a["id"] for a in self.all],
                         ["chatgpt", "claude", "copilot", "antigravity", "grok", "perplexity"])
        self.assertEqual([a["name"] for a in self.all], sorted(a["name"] for a in self.all), "A to Z, never a ranking")
        for a in self.all:
            for field in ("install", "cost", "first", "protection_how", "tried"):
                self.assertTrue(a[field], "%s lacks %s" % (a["id"], field))
            date.fromisoformat(a["checked"])
            self.assertTrue(a["source"].startswith("https://"), a["id"])
            self.assertIn(a["protection"], services.PROTECTION, a["id"])
            self.assertNotIn("coming soon", " ".join(str(v) for v in a.values()).lower())

    def test_protection_nobody_has_watched_work_is_never_called_simply_on(self):
        for a in self.all:
            said = services.protection_words(a)
            self.assertEqual("not confirmed" in said, a["protection"] != "none" and not a["protection_seen"], a["id"])
        self.assertTrue(services.protection_words(self.all[-1]).startswith("None."), "Perplexity has no such check")

    def test_both_pages_are_made_from_the_one_list(self):
        page = (ROOT / "guides" / "start-here.html").read_text(encoding="utf-8")
        self.assertEqual(page, services.start_here(page), "out of date. Run: python factory.py guide")
        guide = (ROOT / "SERVICES.md").read_text(encoding="utf-8")
        for a in self.all:
            self.assertIn("| **%s** | %s |" % (a["name"], a["install"]), guide)

    def test_a_link_to_a_heading_finds_it(self):
        def anchor(heading):
            return re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")
        names = ("README.md", "HELP.md", "SERVICES.md")
        pages = {n: (ROOT / n).read_text(encoding="utf-8") for n in names}
        anchors = {n: {anchor(h) for h in re.findall(r"^#+ (.+)$", t, re.M)} for n, t in pages.items()}
        links = [(n, to, a) for n, t in pages.items() for to, a in re.findall(r"\]\((\w+\.md)#([\w-]+)\)", t) if to in names]
        self.assertGreater(len(links), 5)
        for n, to, a in links:
            self.assertIn(a, anchors[to], "%s links to %s#%s" % (n, to, a))


OLD_AND_NEW = """# Thinking journal

## 2026-10-23

### entry 2026-10-23-1 · owner's words
> Claude asked: What do new bakers get wrong first?
They feed the starter like a recipe.

### entry 2026-10-23-2 · note from Claude
An old suggestion about rye.

### entry 2026-10-23-3 · owner's words · PRIVATE
> Claude asked: How is the landlord?
The landlord is selling in spring.

## 2026-12-24

### entry 2026-12-24-1 · owner's words

> Your AI asked: What makes a good crust?
Steam, and patience.
> Your AI asked: And a bad one?
A cold oven.

### entry 2026-12-24-2 · note from your AI
A new suggestion about spelt.

### entry 2026-12-24-3 · note from your AI · PRIVATE
A private suggestion about money.
"""


class TestJournalsOldAndNew(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="neutral words é ")
        self.addCleanup(tmp.cleanup)
        shutil.copytree(ROOT / "Client" / "maple-and-main", Path(tmp.name) / "maple-and-main")
        before = brands.CLIENT_DIR
        self.addCleanup(setattr, brands, "CLIENT_DIR", before)
        brands.CLIENT_DIR = tmp.name
        self.brand = brands.load("maple-and-main")
        self.path = Path(journal.journal_path(self.brand))
        self.path.write_text(OLD_AND_NEW, encoding="utf-8")

    def verb(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = writing_cli.cli_journal([args[0], "--brand", "maple-and-main", *args[1:]])
        self.assertEqual(code, 0, out.getvalue())
        return out.getvalue()

    def test_only_the_owners_public_answers_are_their_words(self):
        self.assertEqual(journal.owner_words(self.brand),
                         "They feed the starter like a recipe.\n\nSteam, and patience.\nA cold oven.")

    def test_both_labels_and_both_question_lines_are_read(self):
        entries = journal.load(self.brand)["entries"]
        self.assertEqual([e["kind"] for e in entries], ["owner", "claude", "owner", "owner", "claude", "claude"])
        self.assertEqual([e["private"] for e in entries], [False, False, True, False, False, True])
        self.assertEqual(entries[0]["asked"], "What do new bakers get wrong first?")
        self.assertEqual(entries[3]["asked"], "What makes a good crust? And a bad one?")
        page = topics.planning_brief(self.brand)
        self.assertIn("note from your AI, not their words", page)
        self.assertNotIn("landlord", page)
        self.assertNotIn("money", page)

    def test_the_old_option_and_the_new_one_do_the_same(self):
        for option in ("--note-from-claude", "--note-from-ai"):
            self.verb("add", option, "--text", "An idea via %s" % option.strip("-"))
        added = journal.load(self.brand)["entries"][-2:]
        self.assertEqual([e["kind"] for e in added], ["claude", "claude"])
        self.assertEqual(self.path.read_text(encoding="utf-8").count("note from Claude"), 1, "new notes use the new label")
        self.assertNotIn("An idea", journal.owner_words(self.brand))

    def test_marking_an_old_note_private_keeps_it_a_note(self):
        self.verb("private", "--id", "2026-10-23-2")
        entry = journal.get(self.brand, "2026-10-23-2")
        self.assertEqual((entry["kind"], entry["private"], entry["text"]), ("claude", True, "An old suggestion about rye."))


if __name__ == "__main__":
    unittest.main(verbosity=2)
