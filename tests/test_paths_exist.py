"""Every file or folder a guide or a skill names is really there.

    python -m unittest tests.test_paths_exist -v

The person's AI opens what the instructions name. When a file moves, a pointer to its old place strands
them, so this checks each link, and each path written between backticks, in every guide and skill.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent

# The team's own pages. The public copy has none, and may not even name them.
TEAM_PAGES = sorted((ROOT / "team").glob("*.md"))
FOLDERS = (".agents", ".claude", ".codex", ".githooks", ".github", "Client", "guides", "playbooks", "smf", "team", "tests",
           "install", "release", "requirements", "v2-" + "build")                  # the last four: old places
TOP_FILES = ("AGENTS.md", "CLAUDE.md", "GUIDE.md", "HELP.md", "LICENSE", "README.md", "SERVICES.md", "factory.py",
             "BINARIES.lock", "THIRD-PARTY-NOTICES.md", *(p.name for p in TEAM_PAGES))     # this line: old places

# Text for the public copy only, hidden in this one. The public copy has it as ordinary text and checks it there.
MARKER = "<!-- release:" + "public"           # in two parts, or the builder takes it for a marker left behind
PUBLIC_ONLY = re.compile(MARKER + r"[ \t]*\n.*?-->", re.S)
LINK = re.compile(r"\]\(([^)\s]+)\)")
SPAN = re.compile(r"`([^`\n]+)`")
PLACEHOLDER = re.compile(r"[<>*{]|\.\.\.|…")


def pages():
    found = [ROOT / n for n in ("AGENTS.md", "CLAUDE.md", "README.md", "HELP.md", "GUIDE.md", "SERVICES.md")]
    for folder in ("skills", "agents"):
        found += sorted((ROOT / ".claude" / folder).rglob("*.md"))
    return found + TEAM_PAGES + sorted((ROOT / "team" / "release").glob("*.md"))


def made_later(path):
    """A brand's own folder, and what the tools write into the example's, are only on the person's computer."""
    return path.startswith("Client/") and path != "Client/README.md" \
        and not re.match(r"Client/maple-and-main/($|README\.md|brand-master\.json|Brand/[^/]+\.md|Studio/facts\.json)", path)


def dead_pointers(text, folder):
    text = PUBLIC_ONLY.sub("", text)
    dead = []
    for target in LINK.findall(text):
        path = unquote(target.split("#")[0])
        if path and not re.match(r"[a-z]+:", path) and not PLACEHOLDER.search(path) and not (folder / path).exists():
            dead.append(target)
    for word in (w for span in SPAN.findall(text) for w in span.split()):
        path = word.strip("\"'(),;:").replace("\\", "/")
        ours = path in TOP_FILES or path.split("/")[0] in FOLDERS and "/" in path
        if ours and not PLACEHOLDER.search(path) and not made_later(path) and not (ROOT / path).exists():
            dead.append(word)
    return dead


class TestEveryPathInTheGuidesExists(unittest.TestCase):
    def test_no_guide_or_skill_names_something_that_is_not_there(self):
        dead = ["%s names %s" % (p.relative_to(ROOT).as_posix(), d)
                for p in pages() for d in dead_pointers(p.read_text(encoding="utf-8"), p.parent)]
        self.assertEqual(dead, [], "a file moved or was never there: name the place it is in now")

    def test_it_catches_a_dead_pointer_and_leaves_the_rest_alone(self):
        for text in ("[x](nowhere.md)", "[x](smf/nowhere.md#part)", "`smf/nowhere.py`", "`sh install/gone.sh`",
                     r"`-File install\gone.ps1`", "`requirements/core.txt`", "`release/README.md`", "`BINARIES.lock`",
                     *("`%s`" % p.name for p in TEAM_PAGES)):
            self.assertEqual(len(dead_pointers(text, ROOT)), 1, text)
        for text in ("[x](https://example.com/a.md)", "[x](#part)", "[x](README.md#part)", "`keys.env`", "`.factory/setup.log`",
                     "`smf/<name>.py`", "`playbooks/*.md`", "`Client/my-brand/Output/`", "`factory.py status`",
                     MARKER + "\n[x](nowhere.md)\n-->"):
            self.assertEqual(dead_pointers(text, ROOT), [], text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
