"""The Social Media Factory works with any AI: one rulebook, one pointer per workflow, one keys guard
that answers each tool in its own words.

    python -m unittest tests.test_any_ai -v

The requests and answers below follow each tool's own documentation (read Dec 23, 2026). They prove
what the guard says to a tool, not that the tool obeys: that is checked by hand, tool by tool.
Every key here is made up.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import guide, keys                                     # noqa: E402
from tests import test_foundation                               # noqa: E402

HOOKS = ROOT / ".claude" / "hooks"
FAKE = "apify_api_TESTONLYnotarealkey0123456789AB"


def read(*parts):
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


def workflows():
    return sorted(p.parent.name for p in (ROOT / ".claude" / "skills").glob("*/SKILL.md"))


class TestOneRulebook(unittest.TestCase):
    def test_agents_md_stands_alone_and_fits_every_tool(self):
        text = read("AGENTS.md")
        self.assertLess(len(text.encode("utf-8")), 20000, "Antigravity cuts a rule file at 24,000 bytes")
        self.assertIsNone(re.search(r"^\s*@\S", text, re.M), "Codex and Perplexity do not follow imports")
        self.assertNotIn("CLAUDE.md", text, "the rules must not send anyone to a second file")

    def test_every_numbered_rule_is_there(self):
        rules = read("AGENTS.md").split("## Rules that are never broken")[1].split("\n## ")[0]
        said = " ".join(rules.split())
        self.assertEqual(re.findall(r"^(\d+)\. \*\*", rules, re.M), [str(n) for n in range(1, 9)])
        for words in ("Never read, print, search, copy, summarise, parse, open", "environment-variable values",
                      "never work around it", "There is no default brand", "labelled unverified", "Their words, not yours",
                      "dry run", "explicit yes", "needs approving again", "before they sign up", "brand-master.json",
                      "Never commit, push"):
            self.assertIn(words, said)

    def test_claude_gets_the_same_rules_by_import(self):
        text = read("CLAUDE.md")
        self.assertEqual(text.splitlines()[0], "@AGENTS.md")
        self.assertLess(len(text), 1500, "rules belong in AGENTS.md, where every AI reads them")

    def test_start_checks_the_packages_and_the_renderer_not_only_python(self):
        start = read(".claude", "skills", "start", "SKILL.md")
        for name in ("installed.python", "installed.tiers", "installed.renderer"):
            self.assertIn(name, start)

    def test_key_protection_is_checked_at_the_start_at_setup_and_after_an_update(self):
        heading = "How well keys are protected in your tool"
        self.assertIn("## " + heading, read("AGENTS.md"))
        self.assertIn(heading, " ".join(read(".claude", "skills", "start", "SKILL.md").split()))
        setup = read(".claude", "skills", "setup", "SKILL.md")
        self.assertIn(heading, setup)
        self.assertLess(setup.index("### Keys and your AI tool"), setup.index("**Adding a key:**"),
                        "the warning comes before any key is added")
        self.assertIn("If they updated", setup)


class TestEveryWorkflowHasAPointer(unittest.TestCase):
    def test_each_pointer_is_fresh_and_leads_to_a_real_file(self):
        there = sorted(p.parent.name for p in (ROOT / ".agents" / "skills").glob("*/SKILL.md"))
        self.assertTrue(there)
        self.assertEqual(there, workflows())
        self.assertEqual(sorted(guide.pointers()), sorted(str(ROOT / ".agents" / "skills" / n / "SKILL.md") for n in there))
        for path, want in guide.pointers().items():
            self.assertEqual(Path(path).read_text(encoding="utf-8"), want, "stale: run `python factory.py guide`")
            self.assertFalse(Path(path).is_symlink())
            target = re.search(r"Open `([^`]+)`", want).group(1)
            self.assertTrue((ROOT / target).is_file(), target)
            about = json.loads(re.search(r"^description: (.*)$", want, re.M).group(1))
            self.assertIn("description: " + about, (ROOT / target).read_text(encoding="utf-8"))
            self.assertLessEqual(len(about), 1024, "the longest description the skills standard allows")

    def test_a_stale_missing_or_left_over_pointer_fails_the_check_and_is_put_right(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        pointers = os.path.join(folder, "skills")
        shutil.copytree(ROOT / ".agents" / "skills", pointers)

        def run(*args):
            with redirect_stdout(StringIO()):
                return guide.main(list(args))
        with mock.patch.object(guide, "POINTERS", pointers), \
                mock.patch.object(guide, "GUIDE", os.path.join(folder, "GUIDE.md")), \
                mock.patch.object(guide.services, "MARKDOWN", os.path.join(folder, "SERVICES.md")):
            self.assertEqual(run(), 0)
            self.assertEqual(run("--check"), 0)
            start = Path(pointers, "start", "SKILL.md")
            start.write_text("old words", encoding="utf-8")
            self.assertEqual(run("--check"), 1)
            run()
            start.unlink()
            self.assertEqual(run("--check"), 1)
            run()
            gone = Path(pointers, "a-workflow-that-is-gone", "SKILL.md")
            gone.parent.mkdir()
            gone.write_text(guide.pointers()[str(start)], encoding="utf-8")        # one we made: it says so itself
            self.assertEqual(run("--check"), 1)
            run()
            self.assertFalse(gone.exists())
            self.assertEqual(run("--check"), 0)
            self.assertEqual(start.with_name(guide.KEPT).read_text(encoding="utf-8"), "old words")

    def test_a_workflow_somebody_wrote_themselves_is_kept(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        own = Path(folder, "skills", "customer-review", "SKILL.md")
        own.parent.mkdir(parents=True)
        own.write_text("---\nname: customer-review\n---\nAsk for the review.\n", encoding="utf-8")
        with mock.patch.object(guide, "POINTERS", os.path.join(folder, "skills")), \
                mock.patch.object(guide, "GUIDE", os.path.join(folder, "GUIDE.md")), \
                mock.patch.object(guide.services, "MARKDOWN", os.path.join(folder, "SERVICES.md")), redirect_stdout(StringIO()):
            self.assertEqual(guide.main([]), 0)
            self.assertEqual(guide.main(["--check"]), 0, "theirs does not make ours out of date")
        self.assertIn("Ask for the review.", own.read_text(encoding="utf-8"))


class GuardCase(unittest.TestCase):
    """Starts each tool's real configured command, with that tool's kind of request."""

    def setUp(self):
        self.sh = test_foundation.TestShellCommandsCannotShowAKey.find_sh()
        if not (self.sh and shutil.which("bash", path=self.path())):
            self.skipTest("no sh and bash on this computer (Windows without Git)")
        # A made-up copy of the folder, with an accent and a space, holding only the guards and a fake key.
        self.project = Path(tempfile.mkdtemp(prefix="any é ai "))
        self.addCleanup(shutil.rmtree, str(self.project), ignore_errors=True)
        shutil.copytree(HOOKS, self.project / ".claude" / "hooks")
        shutil.copytree(ROOT / ".agents", self.project / ".agents")
        (self.project / "smf").mkdir()
        (self.project / "keys.env").write_text("APIFY_API_TOKEN=%s\n" % FAKE, encoding="utf-8")

    def path(self):
        return os.path.dirname(self.sh) + os.pathsep + os.environ.get("PATH", "")

    @staticmethod
    def wired(tool, event):
        """The command each tool is really told to run."""
        if tool == "antigravity":
            entries = json.loads(read(".agents", "hooks.json"))["keep-keys-private"][event]
        elif tool == "codex":
            import tomllib
            entries = tomllib.loads(read(".codex", "config.toml"))["hooks"][event]
        else:
            entries = json.loads(read(".claude", "settings.json"))["hooks"][event]
        return entries[0]["hooks"][0]["command"]

    @staticmethod
    def request(tool, event, command=None, path=None, output=None):
        if tool == "antigravity":
            call = {"id": "1", "name": "run_command", "args": {"CommandLine": command, "WaitMsBeforeAsync": 5000}} \
                if command else {"id": "1", "name": "read_file", "args": {"Path": path, "StartLine": 1}}
            # What the person said rides along, and must not set the check off.
            asked = {"toolCall": call, "stepIdx": 3, "hookEventName": event, "cwd": "/x", "workspacePaths": ["/x"],
                     "lastUserInput": "add a key to keys.env for me"}
            if output is not None:
                asked.update(result=output, error="")
            return asked
        given = {"command": command, "description": "x"} if command else {"file_path": path}
        name = "Bash" if command else "Read"
        if tool == "grok":
            asked = {"hookEventName": event, "sessionId": "s", "cwd": "/x", "workspaceRoot": "/x",
                     "toolName": name, "toolInput": given}
            if output is not None:
                asked["toolResult"] = output
            return asked
        asked = {"hook_event_name": event, "session_id": "s", "cwd": "/x", "tool_name": name, "tool_input": given}
        if tool == "copilot":
            asked["timestamp"] = "2026-12-23T15:00:00Z"
            if output is not None:
                asked["tool_result"] = {"result_type": "success", "text_result_for_llm": output}
        elif output is not None:
            asked["tool_response"] = {"stdout": output, "stderr": ""}
        return asked

    def start(self, tool, event, asked, cwd=None, path=None):
        surroundings = {k: v for k, v in os.environ.items()
                        if k not in keys.KNOWN_KEYS and not k.startswith(("CLAUDE", "GROK"))}
        surroundings["PATH"] = self.path() if path is None else path
        command = self.wired(tool, event)
        if tool == "claude":                     # Claude fills this in itself; the others leave it empty
            command = command.replace("${CLAUDE_PROJECT_DIR}", self.project.as_posix())
            surroundings["CLAUDE_PROJECT_DIR"] = str(self.project)
        if tool == "grok":
            surroundings["GROK_HOOK_EVENT"] = event
        # ASCII-only JSON, with & < > as \\u0026 and so on, as some tools write it
        text = json.dumps(asked).replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
        return subprocess.run([self.sh, "-c", command], input=text, env=surroundings, cwd=str(cwd or self.project),
                              capture_output=True, text=True, encoding="utf-8", timeout=60)

    def denied(self, tool, r):
        """True when the answer is one this tool's documentation says stops the command."""
        if tool == "copilot" and r.returncode != 0:
            return True                                            # any failure stops it there
        if tool in ("claude", "grok") and r.returncode != 0:
            return self.on_failure() == "block"                    # both honour onFailure in this file
        if r.returncode != 0 or not r.stdout.strip():
            return False
        answer = json.loads(r.stdout)
        if tool in ("antigravity", "grok"):
            return answer["decision"] == "deny" and bool(answer["reason"])
        return answer["hookSpecificOutput"]["permissionDecision"] == "deny"

    @staticmethod
    def on_failure():
        return json.loads(read(".claude", "settings.json"))["hooks"]["PreToolUse"][0]["hooks"][0].get("onFailure")


class TestEachToolIsAnsweredInItsOwnWords(GuardCase):
    TOOLS = ("claude", "codex", "antigravity", "grok", "copilot")

    def test_commands_that_would_show_a_key_are_stopped(self):
        for tool in self.TOOLS:
            for command in ("cat keys.env", "ls keys.env", "cat keys.e*", "true && cat .env",
                            "open -t keys.env && cat keys.env", "echo $OPENAI_API_KEY"):
                r = self.start(tool, "PreToolUse", self.request(tool, "PreToolUse", command))
                self.assertTrue(self.denied(tool, r), "%s let through: %s %r" % (tool, command, r.stdout + r.stderr))
                self.assertIn("factory.py status", r.stdout, tool)

    def test_everyday_commands_get_no_answer(self):
        for tool in self.TOOLS:
            for command in (".venv/bin/python factory.py status", "git status", "rg hook smf tests", "open -t keys.env",
                            "ls smf && git status"):
                r = self.start(tool, "PreToolUse", self.request(tool, "PreToolUse", command))
                self.assertEqual((r.returncode, r.stdout.strip()), (0, ""), "%s: %s %s" % (tool, command, r.stderr))

    def test_opening_a_keys_file_with_the_reading_tool_is_stopped_and_other_files_are_not(self):
        for tool in ("claude", "antigravity", "grok", "copilot"):              # Codex reads files with commands
            for path in ("keys.env", "/Users/ava/my factory/keys.env", "C:\\Users\\Ava\\factory\\KEYS.ENV", "./.env.local"):
                r = self.start(tool, "PreToolUse", self.request(tool, "PreToolUse", path=path))
                self.assertTrue(self.denied(tool, r), "%s let through: %s" % (tool, path))
            for path in ("AGENTS.md", "keys.env.example", "/Users/ava/my factory/smf/environment.py", "a/[id]/set"):
                r = self.start(tool, "PreToolUse", self.request(tool, "PreToolUse", path=path))
                self.assertEqual((r.returncode, r.stdout.strip()), (0, ""), "%s: %s %s" % (tool, path, r.stderr))

    def test_a_search_pattern_that_picks_a_keys_file_is_stopped(self):
        for pattern, stopped in (("*.env", True), ("**/*.{txt,env}", True), ("*", True), ("*.py", False),
                                 ("**/*.{ts,js}", False)):
            asked = self.request("claude", "PreToolUse", path=".")
            asked.update(tool_name="Grep", tool_input={"pattern": "keys.env", "path": ".", "glob": pattern})
            r = self.start("claude", "PreToolUse", asked)
            self.assertEqual(bool(r.stdout.strip()), stopped, pattern)

    def test_the_wiring_covers_commands_and_file_reads(self):
        shared = json.loads(read(".claude", "settings.json"))["hooks"]["PreToolUse"][0]["matcher"]
        self.assertTrue({"Bash", "PowerShell", "Read", "Grep"} <= set(shared.split("|")))
        hooks = json.loads(read(".agents", "hooks.json"))["keep-keys-private"]
        self.assertTrue({"run_command", "read_file"} <= set(hooks["PreToolUse"][0]["matcher"].split("|")))
        self.assertTrue({"run_command", "read_file"} <= set(hooks["PostToolUse"][0]["matcher"].split("|")))

    def test_a_key_in_the_output_is_caught_and_never_repeated(self):
        for tool in self.TOOLS:
            r = self.start(tool, "PostToolUse", self.request(tool, "PostToolUse", "ls", output="token " + FAKE),
                           cwd=self.project / "smf" if tool in ("grok", "copilot") else None)
            self.assertEqual(r.returncode, 0, "%s %s" % (tool, r.stderr))
            answer = json.loads(r.stdout)
            said = {"antigravity": lambda: answer["overwriteResult"],
                    "copilot": lambda: answer["modifiedResult"]["textResultForLlm"]}.get(tool, lambda: answer["reason"])()
            self.assertIn("Apify", said, tool)
            self.assertNotIn(FAKE, r.stdout + r.stderr, tool)
            r = self.start(tool, "PostToolUse", self.request(tool, "PostToolUse", "ls", output="3 files"))
            self.assertEqual((r.returncode, r.stdout.strip()), (0, ""), tool)

    def test_a_tool_that_does_not_name_the_folder_still_finds_the_guard_from_inside_it(self):
        for tool in ("grok", "copilot"):
            for command, stopped in (("cat keys.env", True), ("git status", False)):
                r = self.start(tool, "PreToolUse", self.request(tool, "PreToolUse", command), cwd=self.project / "smf")
                self.assertEqual("factory.py status" in r.stdout, stopped, "%s: %r" % (tool, r.stdout + r.stderr))
                self.assertEqual(self.denied(tool, r), stopped, tool)


class TestAGuardThatCannotRunStopsTheCommand(GuardCase):
    """An everyday command, with the keys check broken in each of three ways. Codex lets a command run
    when its check cannot start, so there a missing Bash or adapter means no protection; the rules and
    the setup workflow say so instead of promising it."""

    def ask(self, tool, **how):
        return self.start(tool, "PreToolUse", self.request(tool, "PreToolUse", "git status"), **how)

    def test_the_inner_guard_is_broken_or_missing(self):
        guard = self.project / ".claude" / "hooks" / "guard-keys.sh"
        for broken in ("if then (\n", "exit 7\n", None):
            guard.unlink() if broken is None else guard.write_text(broken, encoding="utf-8")
            for tool in TestEachToolIsAnsweredInItsOwnWords.TOOLS:
                r = self.ask(tool)
                self.assertTrue(self.denied(tool, r), "%s: %r" % (tool, r.stdout + r.stderr))
                self.assertIn("could not run", r.stdout, tool)

    def test_the_adapter_is_missing(self):
        (self.project / ".claude" / "hooks" / "run-guard.sh").unlink()
        self.no_adapter_or_bash({})

    @unittest.skipIf(os.name == "nt", "an empty PATH does not hide Bash from the Windows shell")
    def test_there_is_no_bash(self):
        # A PATH with the ordinary tools a shell has, and no bash: what a computer without it looks like.
        tools = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(tools), ignore_errors=True)
        os.symlink(shutil.which("cat"), tools / "cat")
        self.no_adapter_or_bash({"path": str(tools)})

    def no_adapter_or_bash(self, how):
        for tool in ("claude", "grok", "copilot", "antigravity"):
            r = self.ask(tool, **how)
            self.assertTrue(self.denied(tool, r), "%s: %r" % (tool, r.stdout + r.stderr))
        r = self.ask("codex", **how)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(self.denied("codex", r), "Codex now stops here: say so in AGENTS.md, and update this test")
        self.assertRegex(read("AGENTS.md"), r"Codex\s+may run them unchecked")

    @unittest.skipUnless(os.name == "nt", "Antigravity starts its checks through cmd.exe on Windows only")
    def test_antigravity_on_windows_answers_without_bash_or_cat(self):
        cmd = os.path.join(os.environ["SystemRoot"], "System32", "cmd.exe")
        empty = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, empty, ignore_errors=True)
        r = subprocess.run('"%s" /d /s /c "%s"' % (cmd, self.wired("antigravity", "PreToolUse")), input="{}",
                           env={"PATH": empty, "SystemRoot": os.environ["SystemRoot"]}, cwd=str(self.project),
                           capture_output=True, text=True, timeout=60)
        self.assertTrue(self.denied("antigravity", r), r.stdout + r.stderr)


class TestTheGuardsKnowEveryKey(GuardCase):
    """keys.py is the one list of key names. A name added there and forgotten in a guard fails here."""

    def guard(self, name, asked, **surroundings):
        clean = {k: v for k, v in os.environ.items() if k not in keys.KNOWN_KEYS}
        clean.update(surroundings, CLAUDE_PROJECT_DIR=str(self.project), PATH=self.path())
        return subprocess.run([shutil.which("bash", path=self.path()), str(HOOKS / name)], input=json.dumps(asked),
                              env=clean, capture_output=True, text=True, encoding="utf-8", timeout=30)

    def test_every_name_in_keys_py_is_guarded_three_ways(self):
        self.assertGreaterEqual(len(keys.KNOWN_KEYS), 5)
        value = "TESTONLY-made-up-value-123"
        for name in keys.KNOWN_KEYS:
            for command in ("echo $%s" % name, "echo ${%s}" % name, "$env:%s" % name, "echo %%%s%%" % name):
                r = self.guard("guard-keys.sh", {"tool_input": {"command": command}})
                self.assertEqual(r.returncode, 2, "guard-keys.sh lets through: " + command)
            r = self.guard("guard-output.sh", {"tool_response": "it is %s." % value}, **{name: value})
            self.assertEqual(r.returncode, 2, "guard-output.sh does not know " + name)
            self.assertNotIn("the %s line" % name, r.stderr, "guard-output.sh has no plain words for " + name)
            self.assertNotIn(value, r.stderr)
            r = self.guard("guard-prompt.sh", {"prompt": "%s=%s" % (name, value)})
            self.assertEqual(r.returncode, 2, "guard-prompt.sh would send " + name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
