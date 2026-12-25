"""The Reels add-on, against a pretend Edits app on this computer. The real app is never contacted.

    python -m unittest tests.test_addon_reels -v

The pretend app keeps a real little timeline: a split makes two pieces, a delete closes the gap, and captions
stay behind when it does, so a test that passes has really cut the right seconds.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from smf import bootstrap, brands, cli, keys, status, verify_keys
from smf.addons.reels import app as A
from smf.addons.reels import cli as C
from smf.addons.reels import flow as F
from smf.studio import grounding as G
from smf.video import common
from tests import test_video as TV

ROOT = Path(__file__).resolve().parents[1]
SECRET = "pretend-token-0123456789"
# One take: the first line is dropped and begun again, then two calls to action.
SAID = [("We bake rye bread", 0.5), ("We bake rye bread every single morning.", 3.0), ("It takes 48 hours.", 7.0),
        ("Book a class.", 10.0), ("So come and book a Saturday class.", 12.0)]


def spoken(said=SAID):
    """Words a third of a second long, 0.05 apart."""
    out = []
    for line, at in said:
        for i, word in enumerate(line.split()):
            out.append({"text": word, "start": round(at + i * 0.35, 3), "end": round(at + i * 0.35 + 0.3, 3)})
    return out


class PretendEdits(object):
    def __init__(self, words=None, length=16.0):
        self.words, self.length = words or spoken(), length
        self.version, self.missing, self.odd, self.status = A.TRIED_WITH, set(), {}, None
        self.projects, self.open, self.calls, self.selected, self.next = {}, None, [], [], 0
        self.captions, self.texts, self.exporter = [], {}, lambda path: Path(path).write_bytes(b"export")
        self.before_call = lambda tool: None
        pretend = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if pretend.status or self.headers.get("Authorization") != "Bearer " + SECRET:
                    code = pretend.status or 401
                    self.send_response(code)
                    if code == 302:
                        self.send_header("Location", "http://127.0.0.1:9/elsewhere")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                answer = pretend.answer(body)
                raw = b"" if answer is None else ("event: message\ndata: %s\n\n" % json.dumps(answer)).encode("utf-8")
                self.send_response(200)
                self.send_header("Mcp-Session-Id", "one")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *_args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = "http://127.0.0.1:%d/mcp" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    # ---------------------------------------------------------------- the wire
    def answer(self, body):
        method = body["method"]
        if "id" not in body:
            return None
        if method == "initialize":
            result = {"protocolVersion": A.PROTOCOL, "serverInfo": {"name": "edits", "version": self.version}}
        elif method == "tools/list":
            result = {"tools": [{"name": n} for n in sorted(A.EDITOR_TOOLS - self.missing)]}
        else:
            tool, args = body["params"]["name"], body["params"]["arguments"]
            self.calls.append((tool, args))
            self.before_call(tool)
            try:
                out = self.odd[tool] if tool in self.odd else getattr(self, "do_" + tool)(**args)
            except Refused as e:
                out = {"ok": False, "error": str(e)}
            result = {"content": [{"type": "text", "text": json.dumps(out)}]}
        return {"jsonrpc": "2.0", "id": body["id"], "result": result}

    def new_id(self, kind):
        self.next += 1
        return "%s-%d" % (kind, self.next)

    @property
    def clips(self):
        return self.projects[self.open]["clips"]

    def layout(self):
        at, out = 0.0, []
        for c in self.clips:
            out.append({"id": c["id"], "startTime": at, "endTime": at + c["b"] - c["a"], "sourceInPoint": c["a"],
                        "sourceOutPoint": c["b"]})
            at = out[-1]["endTime"]
        return out

    # ---------------------------------------------------------------- the controls
    def do_appState(self):
        return {"screen": "editor" if self.open else "home"}

    def do_title(self):
        return {"title": self.projects[self.open]["title"]}

    def do_newProject(self):
        self.open = self.new_id("project")
        self.projects[self.open] = {"title": "Untitled", "clips": []}
        return {"id": self.open}

    def do_openProject(self, id):
        if id not in self.projects:
            raise Refused("no such project")
        self.open = id
        return {"ok": True}

    def do_closeProject(self):
        self.open = None
        return {"ok": True}

    def do_deleteProject(self, id):
        del self.projects[id]
        return {"ok": True}

    def do_projects(self):
        return {"projects": [{"id": k, "name": v["title"]} for k, v in self.projects.items()]}

    def do_setTitle(self, name):
        self.projects[self.open]["title"] = name
        return {"ok": True}

    def do_saveProject(self):
        return {"ok": True}

    def do_addMedia(self, path):
        self.clips.append({"id": self.new_id("clip"), "a": 0.0, "b": self.length})
        return {"id": self.clips[-1]["id"]}

    def do_clips(self, fields):
        return {"clips": self.layout()}

    def do_transcribeClip(self, id, language, mergeSplitWords):
        return {"status": "running", "jobId": "job-1"}

    def do_jobStatus(self, id):
        return {"status": "done", "words": self.words}

    def do_quietPoint(self, id, seconds, window):
        return {"seconds": seconds}

    def do_splitAt(self, id, times):
        row = next(c for c in self.layout() if c["id"] == id)
        i = next(i for i, c in enumerate(self.clips) if c["id"] == id)
        edges = [row["sourceInPoint"]] + [row["sourceInPoint"] + t - row["startTime"] for t in times] + [row["sourceOutPoint"]]
        # Every piece gets a new number: the add-on may not assume that the first keeps the old one.
        self.clips[i:i + 1] = [{"id": self.new_id("clip"), "a": a, "b": b} for a, b in zip(edges, edges[1:])]
        return {"ok": True}

    def do_selectById(self, id, addToSelection):
        self.selected = (self.selected if addToSelection else []) + [id]
        return {"ok": True}

    def do_delete(self):
        self.projects[self.open]["clips"] = [c for c in self.clips if c["id"] not in self.selected]
        for i in self.selected:
            self.texts.pop(i, None)
        return {"ok": True}

    def do_setSound(self, id, volumeDb, reduceNoise, enhanceVoice):
        return {"ok": True}

    def do_generateCaptions(self, source, language, curseWords):
        left = [w["text"] for c in self.clips for w in self.words if c["a"] <= (w["start"] + w["end"]) / 2 <= c["b"]]
        self.captions = [{"id": "cap-%d" % i, "tokens": [{"text": t.replace("Saturday", "Satterday")} for t in left[i:i + 4]]}
                         for i in range(0, len(left), 4)]
        return {"ok": True}

    def do_captions(self):
        return {"captions": self.captions}

    def do_deleteCaptions(self):
        if not self.captions:
            raise Refused("there are no captions")
        self.captions = []
        return {"ok": True}

    def do_editCaption(self, id, text):
        next(c for c in self.captions if c["id"] == id)["tokens"] = [{"text": t} for t in text.split()]
        return {"ok": True}

    def do_setCaptionStyle(self, style):
        return {"ok": True}

    def do_addText(self, text, duration, atSeconds):
        made = self.new_id("text")
        self.texts[made] = {"text": text}
        return {"id": made}

    def do_applyTextPreset(self, name, ids):
        self.texts[ids]["preset"] = name

    def do_setTextStyle(self, id, color):
        self.texts[id]["color"] = color

    def do_setTextPosition(self, id, x, y):
        self.texts[id]["y"] = y

    def do_setEmphasis(self, id, style):
        self.texts[id]["box"] = style

    def do_export(self, path):
        self.exporter(path)
        return {"ok": True}

    def do_exportStatus(self):
        return {"state": "complete"}

    def names_called(self):
        return [t for t, _a in self.calls]


class Refused(Exception):
    pass


class ReelsCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="reels é ")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        shutil.copytree(ROOT / "Client" / "maple-and-main", self.tmp / "Client" / "maple-and-main")
        self.edits = PretendEdits()
        self.addCleanup(self.edits.close)
        state = self.tmp / "state"
        for what in (mock.patch.object(brands, "CLIENT_DIR", str(self.tmp / "Client")),
                     mock.patch.object(bootstrap, "STATE_DIR", str(state)),
                     mock.patch.object(bootstrap, "STATE_FILE", str(state / "state.json")),
                     mock.patch.object(bootstrap, "LOG_FILE", str(state / "setup.log")),
                     mock.patch.object(keys, "CHECK_SECRET", str(state / "secret")),
                     mock.patch.object(keys, "KEYS_FILE", str(self.tmp / "no-keys-here")),
                     mock.patch.object(keys, "_loaded", True),
                     mock.patch.object(A, "movies", lambda: self.tmp / "Movies" / "Social Media Factory"),
                     mock.patch.object(A, "on_a_mac", lambda: True),
                     mock.patch.object(A, "installed", lambda: "/Applications/Edits.app"),
                     mock.patch.object(A.subprocess, "run", side_effect=self.app_opened),
                     mock.patch.object(A.time, "sleep", lambda _s: None),
                     mock.patch.object(F, "probe_shape", lambda _p: {"orientation": "vertical", "width": 1080, "height": 1920}),
                     mock.patch.dict(os.environ, {A.ADDRESS: self.edits.address, A.KEY: SECRET,
                                                  "http_proxy": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9"})):
            what.start()
            self.addCleanup(what.stop)
        self.opened = 0
        self.brand = brands.load("maple-and-main")
        self.video = self.tmp / "IMG 0042.MOV"
        self.video.write_bytes(b"the only copy of a good take")

    def app_opened(self, cmd, **_kwargs):
        self.assertEqual(cmd[:3], ["open", "-g", "-a"])
        self.opened += 1

    def run_verb(self, *args, brand=True):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = C.cli_reels([args[0]] + (["--brand", "maple-and-main"] if brand else []) + list(args[1:]))
        self.assertNotIn(SECRET, out.getvalue())
        self.assertNotIn(self.edits.address, out.getvalue())
        self.assertNotIn("Traceback", out.getvalue())
        return code, out.getvalue()

    def ok(self, *args, **kwargs):
        code, text = self.run_verb(*args, **kwargs)
        self.assertEqual(code, 0, text)
        return text

    def stopped(self, words, *args, **kwargs):
        code, text = self.run_verb(*args, **kwargs)
        self.assertEqual(code, 1, text)
        self.assertIn(words, text)
        return text

    def started(self):
        self.ok("new", "--video", str(self.video), "--name", "rye")
        return self.ok("takes")

    def finished_without_video_tools(self):
        def level(_raw, out, _length):
            os.makedirs(os.path.dirname(out), exist_ok=True)
            Path(out).write_bytes(b"finished")
            return -14.0, -1.6
        for what in (mock.patch.object(F, "level", level), mock.patch.object(F, "frame_sheet", lambda *_a: None),
                     mock.patch.object(F, "probe_duration", lambda _p: F._length(self.edits.layout()))):
            what.start()
            self.addCleanup(what.stop)

    def heard(self):
        """The words really left on the pretend timeline, with the ones cut in half marked."""
        out = []
        for c in self.edits.clips:
            for w in self.edits.words:
                if w["start"] >= c["a"] - 0.001 and w["end"] <= c["b"] + 0.001:
                    out.append(w["text"])
                elif w["end"] > c["a"] + 0.001 and w["start"] < c["b"] - 0.001:
                    out.append("HALF:" + w["text"])
        return " ".join(out)


# --------------------------------------------------------------------------------- where the key may go
class TestThisComputerOnly(ReelsCase):
    def test_any_other_address_is_refused_and_nothing_is_sent(self):
        for bad in ("http://192.168.1.20:19501/mcp", "http://example.com:80/mcp", "https://127.0.0.1:19501/mcp",
                    "http://127.0.0.1.example.com:80/mcp", "http://127.0.0.1@example.com:80/mcp", "http://localhost/mcp",
                    "http://me:pw@127.0.0.1:80/mcp", "http://127.0.0.1:80\\@example.com/", "file:///etc/hosts", "localhost:80",
                    "http://0.0.0.0:80/", "http://127.0.0.1:99999/", "http://[::1/", ""):
            with self.assertRaises(A.ReelsError, msg=bad) as stop:
                A.local_address(bad)
            if bad:
                self.assertNotIn(bad, str(stop.exception))
        for good in (self.edits.address, "http://localhost:19501/mcp", " http://LOCALHOST:1/ "):
            self.assertEqual(A.local_address(good), good.strip())
        with mock.patch.dict(os.environ, {A.ADDRESS: "http://192.168.1.20:19501/mcp"}), \
                mock.patch.object(A.Transport, "request", side_effect=AssertionError("something was sent")):
            self.stopped("not an address on this computer", "check", brand=False)

    def test_a_proxy_on_this_computer_is_not_used_and_a_redirect_is_not_followed(self):
        self.assertIn("Ready", self.ok("check", brand=False))         # the proxy set in setUp answers nothing
        self.edits.status = 302
        self.stopped("answered differently", "check", brand=False)

    def test_the_key_is_accepted_with_or_without_the_word_in_front(self):
        with mock.patch.dict(os.environ, {A.KEY: "Bearer " + SECRET}):
            self.assertIn("accepts your key", self.ok("check", brand=False))
            self.edits.odd["appState"] = {"ok": False, "error": "bad token %s" % SECRET}
            self.stopped("[key hidden]", "check", brand=False)

    def test_a_key_with_a_line_break_is_named_and_not_shown(self):
        with mock.patch.dict(os.environ, {A.KEY: SECRET + "\nX: y"}):
            self.stopped("line break", "check", brand=False)


class TestEveryState(ReelsCase):
    def test_not_a_mac(self):
        with mock.patch.object(A, "on_a_mac", lambda: False):
            text = self.stopped("only runs on a Mac", "check", brand=False)
            self.assertIn("make-clips", text)
            self.assertIn("No Reels in progress", self.ok("status"))
        self.assertEqual(self.edits.calls, [])

    def test_no_app(self):
        with mock.patch.object(A, "installed", lambda: None):
            self.assertIn("make-clips", self.stopped("not on this Mac", "check", brand=False))

    def test_not_connected_says_where_the_two_values_are(self):
        with mock.patch.dict(os.environ, {A.ADDRESS: "", A.KEY: ""}):
            text = self.stopped("nothing after %s and %s" % (A.ADDRESS, A.KEY), "check", brand=False)
            self.assertIn("Settings, then Automation", text)
            row = next(f for f in status.load_features()["features"] if f["id"] == "edit-reel")
            with mock.patch.dict(status.CHECKS, {"mac": lambda: (True, ""), "ffmpeg": lambda: (True, "")}):
                self.assertEqual(status.evaluate(row, {"tiers": {"core": {}}}, True)[0], "needs input")

    def test_a_closed_app_is_opened_and_tried_once_more(self):
        real, tries = A.App._hello, []

        def hello(app):
            tries.append(1)
            if len(tries) == 1:
                raise A.ProviderError("refused", "network")
            return real(app)
        with mock.patch.object(A.App, "_hello", hello):
            self.assertIn("Opening it", self.ok("check", brand=False))
        self.assertEqual((self.opened, len(tries)), (1, 2))

    def test_open_but_switched_off(self):
        self.edits.close()
        with mock.patch.object(A, "OPEN_WAIT", 0):
            text = self.stopped("not answering", "check", brand=False)
        self.assertIn("the switch is off", text)
        self.assertEqual(self.opened, 1)
        self.assertEqual(verify_keys.key_state(A.KEY), "unverified", "a closed app says nothing about the key")

    def test_wrong_key(self):
        self.ok("check", brand=False)
        self.assertEqual(verify_keys.key_state(A.KEY), "verified")
        with mock.patch.dict(os.environ, {A.KEY: "another-token-entirely"}):
            code, text = self.run_verb("check", brand=False)
            self.assertEqual(code, 1)
            self.assertIn("refused the key", text)
            self.assertNotIn("another-token-entirely", text)
            self.assertEqual(verify_keys.key_state(A.KEY), "not_working")

    def test_another_version_is_said_and_a_missing_control_stops_before_anything_is_made(self):
        self.edits.version = "2027.1"
        self.assertIn("worked out on " + A.TRIED_WITH, self.ok("check", brand=False))
        self.edits.missing = {"splitAt"}
        self.stopped("no longer offers: splitAt", "new", "--video", str(self.video))
        self.assertNotIn("addMedia", self.edits.names_called())
        self.edits.missing = {"newProject"}
        self.stopped("no longer offers: newProject", "new", "--video", str(self.video), "--name", "two")

    def test_something_else_answering_there(self):
        with mock.patch.object(self.edits, "answer", lambda body: {"hello": "there"}):
            self.stopped("answered differently", "check", brand=False)

    def test_words_in_another_shape_stop(self):
        self.ok("new", "--video", str(self.video), "--name", "rye")
        for odd in ({"status": "done", "words": [{"w": "We"}]}, {"status": "done", "words": list(reversed(spoken()))}):
            self.edits.odd["jobStatus"] = odd
            self.stopped("answered differently", "takes")
        self.edits.odd["jobStatus"] = {"status": "done", "words": []}
        self.stopped("No words were heard", "takes")


# --------------------------------------------------------------------------------- the arithmetic
class TestTheCuttingMaths(unittest.TestCase):
    WORDS = F.read_words({"words": spoken()})

    def test_ranges(self):
        self.assertEqual(F.parse_ranges("4-6, 1,2 ,7", 10), [(1, 2), (4, 7)])
        for bad in ("", "a-b", "5-3", "8-10", "-3", "1-2-3"):
            with self.assertRaises(A.ReelsError, msg=bad):
                F.parse_ranges(bad, 10)

    def test_a_cut_never_reaches_into_the_word_beside_it(self):
        # Word 5 starts 0.05 after word 4 ends, so the room asked for (0.10) would hold a scrap of it.
        for wander in (-5.0, -0.2, 0.0, 0.2, 5.0):
            (a, b), = F.spans_for(self.WORDS, [(5, 8)], 16.0, lambda t: t + wander)
            self.assertGreaterEqual(a, self.WORDS[4]["end"])
            self.assertLessEqual(a, self.WORDS[5]["start"])
            self.assertGreaterEqual(b, self.WORDS[8]["end"])
            self.assertLessEqual(b, self.WORDS[9]["start"])

    def test_the_first_and_last_words_stay_inside_the_recording(self):
        last = len(self.WORDS) - 1
        spans = F.spans_for(self.WORDS, [(0, last)], self.WORDS[-1]["end"] + 0.05)
        self.assertEqual(spans, [(0.4, self.WORDS[-1]["end"] + 0.05)])

    def test_words_whose_times_overlap_do_not_break_it(self):
        words = [{"word": "a", "start": 0.0, "end": 1.2}, {"word": "b", "start": 1.0, "end": 2.0}]
        (a, b), = F.spans_for(words, [(1, 1)], 2.0)
        self.assertEqual((a, b), (1.0, 2.0))

    def test_taking_words_out_of_the_kept_ones(self):
        self.assertEqual(F.without([(0, 9), (12, 14)], [(3, 4), (9, 12)]), [(0, 2), (5, 8), (13, 14)])


class TestTheTitleAndTheNames(ReelsCase):
    SAID = "We bake rye bread every single morning. It takes 48 hours. Three mistakes ruin it."

    def test_a_number_has_to_be_said_and_be_a_fact(self):
        facts = {c.value for c in G.build_corpus(self.brand).items}
        self.assertNotIn(48.0, facts, "the example brand now has this fact: use another number here")
        self.assertIn("not recorded as one of the brand's facts", F.title_problems("Rye bread in 48 hours", self.SAID, self.brand)[0])
        self.assertIn("not said in the video", F.title_problems("Rye bread in seven days", self.SAID, self.brand)[0])
        G.add_fact(self.brand, "Our rye bread takes 48 hours.", "the owner")
        self.assertEqual(F.title_problems("Rye bread in 48 hours", self.SAID, self.brand), [])
        self.assertTrue(F.title_problems("Rye bread in 48 days", self.SAID, self.brand), "the same figure, another unit")

    def test_length_and_plain_words(self):
        self.assertEqual(F.title_problems("The one thing that ruins rye bread", self.SAID, self.brand), [])
        self.assertEqual(F.title_problems("3 mistakes that ruin rye bread", self.SAID, self.brand), [], "a count of its own parts")
        self.assertIn("9 words", F.title_problems("one two and more words than anybody can read", self.SAID, self.brand)[0])
        self.assertEqual(F.title_problems("  ", self.SAID, self.brand), ["there is no title"])

    def test_near_misses_of_the_brands_own_names_are_offered(self):
        wanted = F.own_names(self.brand)
        found = F.misheard("Hello, I'm Eva Lindquist from Mapel and Main, come and see us", wanted)
        self.assertEqual(dict(found), {"Eva Lindquist": "Ava Lindqvist", "Mapel and Main": "Maple & Main"})
        self.assertEqual(F.misheard("Ava Lindqvist from Maple and Main and Maple & Main Bakery bakes bread", wanted), [])

    def test_a_correction_can_be_applied_twice(self):
        fixes = F.parse_fixes("Main=Main Street, eva=Ava")
        once = F.apply_fixes("On main with Eva, not Evan", fixes)
        self.assertEqual(once, "On Main Street with Ava, not Evan")
        self.assertEqual(F.apply_fixes(once, fixes), once)
        self.assertEqual(F.parse_fixes("a=Lund, Pell and Co, b=c"), {"a": "Lund, Pell and Co", "b": "c"})
        with self.assertRaises(A.ReelsError):
            F.parse_fixes("Eva")


# --------------------------------------------------------------------------------- the whole job
class TestTheJob(ReelsCase):
    def test_new_works_on_a_copy_and_the_original_is_untouched(self):
        before = (hashlib.sha256(self.video.read_bytes()).hexdigest(), self.video.stat().st_mtime_ns)
        self.finished_without_video_tools()
        self.started()
        self.ok("cut", "--keep", "4-14,18-24")
        self.ok("finish", "--title", "Why our rye takes so long")
        self.ok("remove", "--name", "rye", "--confirm")
        self.assertEqual((hashlib.sha256(self.video.read_bytes()).hexdigest(), self.video.stat().st_mtime_ns), before)
        given = next(a["path"] for t, a in self.edits.calls if t == "addMedia")
        self.assertIn("Movies", given)
        self.assertNotEqual(given, str(self.video))

    def test_a_video_in_the_working_folder_is_refused(self):
        inside = A.movies() / "maple-and-main" / "rye"
        inside.mkdir(parents=True)
        (inside / "recording.mov").write_bytes(b"mine")
        self.stopped("working folder", "new", "--video", str(inside / "recording.mov"), "--name", "rye")
        self.assertEqual((inside / "recording.mov").read_bytes(), b"mine")

    def test_a_sideways_video_is_sent_the_other_way(self):
        with mock.patch.object(F, "probe_shape", lambda _p: {"orientation": "horizontal", "width": 1920, "height": 1080}):
            self.assertIn("make-clips", self.stopped("not upright", "new", "--video", str(self.video)))

    def test_takes_are_numbered_and_the_wrong_one_is_pointed_out(self):
        text = self.started()
        self.assertIn("[0-3] We bake rye bread", text)
        self.assertIn("[4-10] (+1.1s) We bake rye bread every single morning.", text)
        self.assertIn('--keep "4-', text)
        self.assertLess(len(text), 1500)

    def test_a_cut_keeps_whole_words_and_flags_the_joins(self):
        self.started()
        text = self.ok("cut", "--keep", "4-14,18-24")
        self.assertEqual(self.heard(), "We bake rye bread every single morning. It takes 48 hours. So come and book a Saturday class.")
        self.assertIn("FINAL TEXT", text)
        self.assertIn("lead-in", text)
        self.stopped("already been cut", "cut", "--keep", "4-14")

    def test_a_repeat_left_in_is_pointed_out(self):
        self.started()
        self.assertIn("still there", self.ok("cut", "--keep", "0-14"))

    def test_dropping_words_inside_across_and_at_the_edge_of_a_piece(self):
        for which, left in (("9", "We bake rye bread every morning. It takes 48 hours. So come and book a Saturday class."),
                            ("4-5", "rye bread every single morning. It takes 48 hours. So come and book a Saturday class."),
                            ("6,8-9", "We bake bread morning. It takes 48 hours. So come and book a Saturday class."),
                            ("11-18", "We bake rye bread every single morning. come and book a Saturday class.")):
            with self.subTest(which):
                self.started()
                self.ok("cut", "--keep", "4-14,18-24")
                self.edits.captions = [{"id": "old", "tokens": [{"text": "old"}]}]
                self.ok("drop", "--words", which)
                self.assertEqual(self.heard(), left)
                self.assertEqual(self.edits.captions, [], "old captions no longer line up")
                self.ok("remove", "--name", "rye", "--confirm")
        self.started()
        self.ok("cut", "--keep", "4-14")
        self.stopped("already out", "drop", "--words", "0-3")
        self.stopped("take everything out", "drop", "--words", "4-14")

    def test_a_cut_that_did_not_come_out_as_planned_stops(self):
        self.started()
        self.edits.odd["delete"] = {"ok": True}                      # says yes, does nothing
        self.stopped("did not come out the length", "cut", "--keep", "4-10")

    def test_finish_with_the_brands_look_then_a_note_then_finish_again(self):
        self.finished_without_video_tools()
        brands.update("maple-and-main", {"video": {"reels": {"caption_style": "Plain", "title_style": "Bold", "title_colour": "#C2571A",
                                                             "title_height": 30}}})
        self.started()
        self.ok("cut", "--keep", "4-14,18-24")
        text = self.ok("finish", "--title", "Why our rye takes so long", "--fix", "Satterday=Saturday")
        self.assertIn(("setCaptionStyle", {"style": "Plain"}), self.edits.calls)
        (title,), = [list(self.edits.texts.values())]
        self.assertEqual(title, {"text": "Why our rye takes so long", "preset": "Bold", "color": "#C2571A", "y": 0.3,
                                 "box": "backgroundPill"})
        self.assertIn("Saturday", text)
        self.assertNotIn("Satterday", text)
        self.assertTrue((Path(self.brand.home) / "Output" / "reels" / "rye.mp4").is_file())
        self.assertIn("finished", self.ok("status"))
        self.ok("drop", "--words", "9")
        self.assertIn("Next: reels finish", self.ok("status"))
        text = self.ok("finish", "--title", "Rye bread takes time")
        self.assertNotIn("Satterday", text, "an earlier correction is kept")
        self.assertNotIn("single", text)
        self.assertEqual([t["text"] for t in self.edits.texts.values()], ["Rye bread takes time"], "one title, the new one")

    def test_a_brand_with_no_look_keeps_the_apps_own(self):
        self.finished_without_video_tools()
        self.started()
        self.ok("cut", "--keep", "4-10")
        self.assertIn("has not chosen", self.ok("finish", "--title", "Rye bread every morning"))
        self.assertFalse({"setCaptionStyle", "applyTextPreset", "setTextStyle"} & set(self.edits.names_called()))

    def test_words_the_brand_may_not_publish_stop_before_the_app(self):
        self.started()
        self.ok("cut", "--keep", "4-10")
        before = len(self.edits.calls)
        self.stopped("may not be published", "finish", "--title", "Gluten-free rye bread")
        self.assertIn("make-clips", self.stopped("disclaimer or a sign-off", "finish", "--title", "Allergen free rye bread"))
        self.assertEqual(len(self.edits.calls), before)

    def test_steps_out_of_order_and_several_videos(self):
        self.stopped("no Reels started", "takes")
        self.ok("new", "--video", str(self.video), "--name", "rye")
        self.stopped("Run reels takes first", "cut", "--keep", "1-2")
        self.ok("takes")
        self.stopped("Run reels cut first", "finish", "--title", "Rye")
        self.stopped("already a Reel called", "new", "--video", str(self.video), "--name", "rye")
        self.ok("new", "--video", str(self.video), "--name", "oat")
        self.stopped("say which with --name: oat, rye", "takes")
        self.stopped("no Reel called", "takes", "--name", "../../x")


class TestOneAtATimeAndOnlyOurOwn(ReelsCase):
    def test_two_edits_never_run_at_once(self):
        with F.one_at_a_time():
            self.stopped("Another Reel is being worked on", "new", "--video", str(self.video))
        self.assertEqual(self.edits.calls, [])
        self.ok("new", "--video", str(self.video), "--name", "rye")

    def test_the_lock_is_held_during_work_and_let_go_after_a_failure(self):
        lock, seen = self.tmp / "state" / "edits-app.lock", []
        self.edits.before_call = lambda _tool: seen.append(lock.is_file())
        self.edits.odd["addMedia"] = {"ok": False, "error": "no"}
        self.stopped("could not do 'addMedia'", "new", "--video", str(self.video), "--name", "rye")
        self.assertTrue(seen and all(seen))
        self.assertFalse(lock.exists())
        self.assertIn("did not start properly", self.ok("status"))
        self.edits.odd.clear()
        self.ok("remove", "--name", "rye", "--confirm")
        self.assertEqual(self.edits.projects, {}, "the half-made project is not left behind")

    def test_a_project_of_theirs_is_never_touched(self):
        self.edits.projects["theirs"] = {"title": "Holiday", "clips": [{"id": "c", "a": 0.0, "b": 9.0}]}
        self.edits.open = "theirs"
        self.stopped("another project open", "new", "--video", str(self.video), "--name", "rye")
        self.assertEqual(set(self.edits.names_called()), {"appState", "title"})
        self.edits.open = None
        self.ok("new", "--video", str(self.video), "--name", "rye")
        self.edits.open = "theirs"
        self.stopped("another project open", "takes")
        self.stopped("another project open", "remove", "--name", "rye", "--confirm")
        self.assertEqual(self.edits.projects["theirs"]["clips"], [{"id": "c", "a": 0.0, "b": 9.0}])

    def test_a_name_used_again_never_replaces_the_finished_video_of_the_earlier_one(self):
        self.finished_without_video_tools()
        self.started()
        self.ok("cut", "--keep", "4-14")
        self.ok("finish", "--title", "Why our rye takes so long")
        first = self.tmp / "Client" / "maple-and-main" / "Output" / "reels" / "rye.mp4"
        self.ok("finish", "--title", "Why our rye takes so long")
        self.assertEqual([p.name for p in first.parent.glob("*.mp4")], ["rye.mp4"], "finished again, it is still one file")
        # a record from an earlier version has no note of its file
        rec = json.loads(Path(F.record_path(self.brand, "rye")).read_text(encoding="utf-8"))
        del rec["file"]
        Path(F.record_path(self.brand, "rye")).write_text(json.dumps(dict(rec, started="2026-01-01 08:00:00")), encoding="utf-8")
        self.ok("finish", "--title", "Why our rye takes so long")
        self.assertEqual([p.name for p in first.parent.glob("*.mp4")], ["rye.mp4"])

        first.write_bytes(b"Monday's finished Reel")
        os.utime(first, (1, 1))
        self.ok("remove", "--name", "rye", "--confirm")
        self.started()
        self.ok("cut", "--keep", "4-10")
        self.assertIn("rye-2.mp4", self.ok("finish", "--title", "Why our rye takes so long"))
        self.assertEqual(first.read_bytes(), b"Monday's finished Reel")

    def test_two_reels_in_progress_never_get_one_file(self):
        folder = self.tmp / "Client" / "maple-and-main" / "Output" / "reels"
        for noted in (True, False):                             # as this version starts them, and an earlier one
            with self.subTest(noted=noted):
                shutil.rmtree(folder, ignore_errors=True)
                folder.mkdir(parents=True)
                (folder / "rye.mp4").write_bytes(b"an earlier Reel")
                os.utime(folder / "rye.mp4", (1, 1))
                reels = [dict({"brand": self.brand.id, "name": n, "started": "2020-01-01 00:00:00", "finished": False},
                              **({"file": ""} if noted else {})) for n in ("rye", "rye-2")]
                for rec in reels:
                    F.save(self.brand, rec)
                for rec in reels:
                    out = Path(F._own_file(self.brand, rec))
                    self.assertFalse(out.exists())
                    out.write_bytes(rec["name"].encode())
                    rec["file"] = out.name
                    F.save(self.brand, rec)
                self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()},
                                 {"rye.mp4": b"an earlier Reel", "rye-3.mp4": b"rye", "rye-2.mp4": b"rye-2"})

    def test_a_file_of_a_reel_that_was_taken_away_is_not_taken_for_ones_own(self):
        self.finished_without_video_tools()
        self.started()
        rec = F.load(self.brand, "rye")
        out = Path(F._own_file(self.brand, rec))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"made by another Reel since this one began")
        os.utime(out, (4e9, 4e9))
        self.assertEqual(Path(F._own_file(self.brand, rec)).name, "rye-2.mp4")

    def test_remove_asks_first_and_leaves_a_renamed_project(self):
        self.ok("new", "--video", str(self.video), "--name", "rye")
        self.assertIn("Nothing has been deleted", self.ok("remove", "--name", "rye"))
        self.assertEqual(len(self.edits.projects), 1)
        mine = next(iter(self.edits.projects))
        self.edits.projects[mine]["title"] = "Now it is mine"
        self.stopped("left alone", "remove", "--name", "rye", "--confirm")
        self.assertIn(mine, self.edits.projects)


class TestTheCommand(ReelsCase):
    def test_help_and_mistakes_never_reach_the_app(self):
        self.assertEqual(cli.VERBS["reels"][0], "smf.addons.reels.cli")
        for args in (["--help"], ["finish", "--help"]):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(C.cli_reels(args), 0)
            self.assertIn("--fix", out.getvalue())
        for args in ([], ["fly"], ["new"], ["new", "--brand", "maple-and-main"], ["finish", "--brand", "maple-and-main"],
                     ["cut", "--brand", "maple-and-main", "--kep", "1"], ["status", "--confirm"]):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(C.cli_reels(args), 2, args)
        self.assertEqual(self.edits.calls, [])


@unittest.skipUnless(TV.HAS_VIDEO, TV.NEEDS_VIDEO)
class TestTheFinishedFile(ReelsCase):
    """The last step through the real video program, on three seconds of made-up picture and sound."""

    def make(self, path, size="540x960"):
        ff, _fp = common.programs()
        done = REAL_RUN([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=%s:rate=30" % size, "-f", "lavfi", "-i",
                         "sine=frequency=220:sample_rate=44100,volume=-12dB", "-t", "%.3f" % F._length(self.edits.layout()),
                         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", path],
                        capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def setUp(self):
        super().setUp()
        for what in (mock.patch.object(A.subprocess, "run", REAL_RUN), mock.patch.object(F, "probe_shape", common.probe_shape)):
            what.start()
            self.addCleanup(what.stop)
        self.edits.do_newProject()
        self.edits.clips.append({"id": "c", "a": 0.0, "b": 1.0})
        self.make(str(self.video.with_suffix(".mp4")))
        self.edits.projects, self.edits.open = {}, None
        self.ok("new", "--video", str(self.video.with_suffix(".mp4")), "--name", "rye")
        self.ok("takes")
        self.ok("cut", "--keep", "4-10")

    def test_it_is_upright_level_and_the_right_length(self):
        self.edits.exporter = self.make
        text = self.ok("finish", "--title", "Rye bread every morning")
        out = Path(self.brand.home) / "Output" / "reels" / "rye.mp4"
        self.assertEqual(common.probe_shape(str(out)), {"orientation": "vertical", "width": 1080, "height": 1920})
        self.assertAlmostEqual(common.probe_duration(str(out)), F._length(self.edits.layout()), delta=0.15)
        loud, peak = F.sounds.loudness(str(out))
        self.assertAlmostEqual(loud, -14.0, delta=1.0)
        self.assertLessEqual(peak, -1.0)
        self.assertNotIn("CHECK: the loudness", text)
        from PIL import Image
        with Image.open(str(out)[:-4] + "-frames.jpg") as sheet:
            self.assertEqual(sheet.size, (1620, 480))
        self.assertEqual([p.name for p in (A.movies() / "maple-and-main" / "rye").iterdir()], ["recording.mp4"])

    def test_a_square_export_is_not_stretched_into_shape(self):
        self.edits.exporter = lambda path: self.make(path, "600x600")
        self.stopped("not an upright 9 by 16", "finish", "--title", "Rye bread every morning")
        self.assertFalse((Path(self.brand.home) / "Output" / "reels" / "rye.mp4").exists())


REAL_RUN = subprocess.run

if __name__ == "__main__":
    unittest.main(verbosity=2)
