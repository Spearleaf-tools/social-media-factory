"""The keys check on long commands: quick, and exactly as strict as on short ones."""
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests import test_foundation                               # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LONG = 8000
LIMIT = 16000                 # the same number as in guard-keys.sh; counted as JSON, where a " takes two
IN_A_FILE = "put the script in a file and run the file"
EVERYDAY = "echo 'step one' && ls smf/tests ; python -c \"print(1)\" | sort > out.txt ; git status --short ; "


def filler(length):
    return (EVERYDAY * (length // len(EVERYDAY) + 1))[:length]


class TestLongCommands(unittest.TestCase):
    def setUp(self):
        self.short = test_foundation.TestShellCommandsCannotShowAKey("test_commands_that_would_show_a_key_are_blocked")
        self.short.setUp()                                    # skips where there is no bash

    def verdicts(self, commands):
        with ThreadPoolExecutor(4) as pool:
            return zip(commands, pool.map(self.short.run_guard, commands))

    @staticmethod
    def bury(commands):
        """Each command at the start, in the middle and at the end of a long harmless one."""
        half = LONG // 2
        return [long for c in commands for long in (c + " ; " + filler(LONG), filler(half) + " ; " + c + " ; " + filler(half),
                                                    filler(LONG) + " ; " + c)]

    def test_a_long_harmless_command_is_judged_in_under_two_seconds(self):
        for name, command in (("everyday", filler(LONG)), ("one word", "echo " + "a" * (LONG - 5)),
                              ("quotes", ("echo 'a' \"b\" ; " * LONG)[:LONG])):
            best = 99
            for _ in range(3):                                # the best of three: a busy computer is not a slow check
                start = time.monotonic()
                r = self.short.run_guard(command)
                best = min(best, time.monotonic() - start)
                self.assertEqual(r.returncode, 0, "%s: %s" % (name, r.stderr))
                if best < 2:
                    break
            self.assertLess(best, 2, name)

    def test_a_key_exposing_command_is_blocked_wherever_it_is_buried(self):
        for command, r in self.verdicts(self.bury(self.short.BLOCKED)):
            self.assertEqual(r.returncode, 2, "let through: %s" % command.replace(EVERYDAY, ""))
            self.assertIn("factory.py status", r.stderr)

    def test_a_wildcard_that_touches_a_bracket_or_an_arrow_is_blocked(self):
        touching = ["(cat keys.e*)", "x=$(cat keys.e*)", "cat <(cat keys.e*)", "cat keys.e*>x", "(cat *)",
                    "cat k[e(]ys.env"]                        # the last one is only seen when the word is kept whole
        for command, r in self.verdicts(touching + self.bury(touching)):
            self.assertEqual(r.returncode, 2, "let through: %s" % command.replace(EVERYDAY, ""))
            self.assertIn("factory.py status", r.stderr)
        for command, r in self.verdicts(["(cd smf && ls)", "x=$(ls smf/*.py)", "ls smf/*.py > list.txt", "echo $((2*3))"]):
            self.assertEqual(r.returncode, 0, command)

    def test_a_name_that_falls_across_two_pieces_is_still_read_whole(self):
        # Long text is changed 100 characters at a time, so slide each name over the first join.
        pads = ["cat " + "x" * n for n in range(75, 110)]
        for command, r in self.verdicts([p + "/keys.env.example" for p in pads]):
            self.assertEqual(r.returncode, 0, command)
        for command, r in self.verdicts([p + end for p in pads for end in ("/keys.e*", "/keys.env", " ; cat .e?v")]):
            self.assertEqual(r.returncode, 2, command)

    def test_past_the_limit_a_command_is_refused_fast_and_told_what_to_do(self):
        def sized(command, size):                             # padded to exactly this many characters of JSON
            return command + "a" * (size - len(json.dumps(command)) + 2)
        everyday = filler(LIMIT - 1000) + " ; echo "
        start = time.monotonic()
        r = self.short.run_guard(sized(everyday, LIMIT))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLess(time.monotonic() - start, 20)         # a tool gives up at 30
        r = self.short.run_guard(sized("cat keys.e* ; " + everyday, LIMIT))
        self.assertIn("a wildcard in this command", r.stderr)
        for command in (sized(everyday, LIMIT + 1), sized("cat keys.env ; " + everyday, LIMIT + 1), everyday * 8 + "; cat keys.env"):
            start = time.monotonic()
            r = self.short.run_guard(command)
            self.assertLess(time.monotonic() - start, 5)
            self.assertEqual(r.returncode, 2)
            self.assertIn("too long to check", r.stderr)
            self.assertIn(IN_A_FILE, r.stderr.lower())

    def test_a_refused_inline_script_is_told_to_go_in_a_file(self):
        scripts = ["python - <<'EOF'\nprint(json.dumps({\"a\": 1}))\nEOF", "case $x in a) ls smf ;; *) echo no ;; esac",
                   "files=(*)", "sqlite3 a.db <<'EOF'\nselect count(*) from t;\nEOF"]
        for command, r in self.verdicts(scripts):
            self.assertEqual(r.returncode, 2, command)
            self.assertIn(IN_A_FILE, r.stderr.splitlines()[-1], command)
        # Never offered as a way round for a command that reaches for the keys file.
        for command, r in self.verdicts(["cat keys.env", "(cat keys.e*)", "x=$(cat .e?v)", "cat ke{ys,x}.e{nv,xt}", "cat *"]):
            self.assertEqual(r.returncode, 2, command)
            self.assertNotIn("script", r.stderr, command)


class TestANullCharacter(unittest.TestCase):
    """A null can hide what comes after it. A raw one ends what bash reads, so run-guard.sh, which reads
    first, has to pass it on; an escaped one (the only kind JSON allows) is seen in the command."""

    def setUp(self):
        self.short = test_foundation.TestShellCommandsCannotShowAKey("test_commands_that_would_show_a_key_are_blocked")
        self.short.setUp()
        self.path = os.path.dirname(self.short.sh) + os.pathsep + os.environ.get("PATH", "")

    def ask(self, request, *script):
        return subprocess.run([shutil.which("bash", path=self.path), (ROOT / ".claude" / "hooks" / script[0]).as_posix(), *script[1:]],
                              input=request, env=dict(os.environ, PATH=self.path, CLAUDE_PROJECT_DIR=str(ROOT)),
                              capture_output=True, timeout=30)

    def test_a_command_with_a_null_is_refused_raw_or_escaped(self):
        after = ["cat keys.env", "cat .env", "printenv", "(cat keys.e*)", "grep -r TOKEN .", "echo hello"]
        for command in ["echo hi\0 ; " + c for c in after] + ["cat ke\0ys.env", "\0", "echo hi\0", "echo \\\0", "open -t keys.env\0"]:
            escaped = json.dumps({"tool_input": {"command": command}}).encode()
            for request in (escaped, escaped.replace(b"\\u0000", b"\0")):
                r = self.ask(request, "guard-keys.sh")
                self.assertEqual((r.returncode, b"null character" in r.stderr), (2, True), request)
                r = self.ask(request, "run-guard.sh", "guard-keys.sh", "PreToolUse")
                answer = json.loads(r.stdout)["hookSpecificOutput"]
                self.assertEqual(answer["permissionDecision"], "deny", request)
                self.assertIn("null character", answer["permissionDecisionReason"])

    def test_text_about_a_null_and_an_empty_request_are_fine(self):
        for request in (json.dumps({"tool_input": {"command": "grep '\\u0000' smf/a.py"}}).encode(), b""):
            r = self.ask(request, "run-guard.sh", "guard-keys.sh", "PreToolUse")
            self.assertEqual((r.returncode, r.stdout), (0, b""), request)


if __name__ == "__main__":
    unittest.main()
