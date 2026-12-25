"""One door: onboarding, a named batch, the board and the brand summary all open at Mission Control's one address.

    python -m unittest tests.test_one_door -v

The two programs here are real ones on this computer, on free ports, never on 8630. Every brand, post and answer is
invented; no browser opens and nothing is started in the background.
"""
from __future__ import annotations

import collections
import contextlib
import http.client
import importlib.util
import io
import json
import logging
import os
import re
import signal
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import cli                                                       # noqa: E402
from smf.board_all import door                                            # noqa: E402
from smf.onboarding_page import session as S, summary, voice, whats_next  # noqa: E402
from tests.posting_fakes import SendCase                                  # noqa: E402
from tests.test_onboarding import FAKE_AUDIO, FakeElevenLabs, kept_by              # noqa: E402

needs_flask = unittest.skipUnless(importlib.util.find_spec("flask"), "Flask is installed by `python factory.py setup`")
DRAFT = {"answers": {"name": {"value": "Maple & Main Bakery", "source": "draft"}}}


def said(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(list(args))
    return code, out.getvalue()


class DoorCase(SendCase):
    """A real Mission Control on a free port, and every onboarding program started here stopped at the end."""

    def setUp(self):
        SendCase.setUp(self)
        from smf.board_all import mission, server as boards
        from smf.onboarding_page import server as page
        self.boards, self.page = boards, page
        self.app = boards.create_app()
        self.mission_control = self.run_server(self.app)
        self.port = self.mission_control.server_port
        # One patch for the whole test: onboardings that overlap would put each other's back, and leave one behind.
        self.printed = collections.defaultdict(io.StringIO)     # what each program's thread said
        say = lambda *a, **k: self.printed[threading.current_thread()].write(" ".join(map(str, a)) + "\n")
        for p in (mock.patch.object(S, "ROOT", self.tmp.name), mock.patch.object(door, "PORT", self.port),
                  mock.patch.object(mission, "LOOK", os.path.join(self.tmp.name, "mission-control.json")),      # never this computer's own
                  mock.patch.object(page, "print", say, create=True),
                  mock.patch.object(page.webbrowser, "open")):
            opened = p.start()
            self.addCleanup(p.stop)
        self.browser = opened

    def run_server(self, app, port=0):
        from werkzeug.serving import make_server
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        server = make_server("127.0.0.1", port, app, threaded=True)
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.close, server)
        return server

    def close(self, server):
        server.shutdown()
        server.server_close()

    def onboard(self, draft=DRAFT, layout="steps", **kw):
        """Start onboarding the way the command does, and wait until the person could open it."""
        before = S.load_session()
        runner = threading.Thread(target=self.page.serve, daemon=True,
                                  kwargs=dict(draft=draft, layout=layout, open_browser=False, **kw))
        runner.start()
        self.addCleanup(self.end, runner)
        self.until(lambda: S.load_session() != before and S.server_answers(S.load_session()), "onboarding never opened")
        return S.load_session(), runner, self.printed[runner]

    def end(self, runner):
        if S.load_session():
            S.request_stop()
        runner.join(10)

    def until(self, true, why):
        end = time.monotonic() + 10
        while not true():
            self.assertLess(time.monotonic(), end, why)
            time.sleep(0.02)

    def ask(self, method, path, data=None, port=None, **headers):
        """(status, body, headers) from the address a browser would use, with that browser's own Host and Origin."""
        port = port or self.port
        heads = {"Host": "127.0.0.1:%d" % port}
        if method == "POST":                                    # a browser names the page only when it changes something
            heads["Origin"] = "http://127.0.0.1:%d" % port
        if isinstance(data, dict):
            data, heads["Content-Type"] = json.dumps(data), "application/json"
        heads.update({k.replace("_", "-"): v for k, v in headers.items()})
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            conn.request(method, path, body=data, headers=heads)
            r = conn.getresponse()
            return r.status, r.read().decode("utf-8"), r.headers
        finally:
            conn.close()

    def inside(self, path=""):
        return "/setup/%s/%s" % (S.load_session()["code"], path)

    def finish(self):
        self.assertEqual(self.ask("POST", self.inside("api/finish"), {"via": "page"})[0], 200)


@needs_flask
class TestOnboardingInsideMissionControl(DoorCase):
    def test_the_whole_hand_off_at_the_one_address(self):
        session, runner, out = self.onboard()
        here = "http://127.0.0.1:%d/setup/%s/" % (self.port, session["code"])
        self.assertEqual(session["url"], here)
        self.assertIn("The onboarding page is open at " + here, out.getvalue())
        self.assertNotIn(str(session["port"]), out.getvalue())                 # never the inner address
        self.browser.assert_not_called()
        status, page, heads = self.ask("GET", self.inside())
        self.assertEqual((status, heads["Content-Type"]), (200, "text/html; charset=utf-8"))
        self.assertIn("window.V2", page)
        self.assertIn("default-src 'none'", heads["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", heads["Content-Security-Policy"])
        code, words = said("onboard-page", "--status")
        self.assertIn("Page: " + here, words)
        self.assertNotIn(":%d/" % session["port"], words)

        self.assertEqual(self.ask("POST", self.inside("api/answer"), {"key": "name", "answer": {
            "value": "Maple & Main Bakery", "status": "confirmed", "source": "typed", "tapped": True}},
            Origin="http://127.0.0.1:%d" % self.port)[0], 200)
        self.assertEqual(S.load_intake(session)["answers"]["name"]["status"], "confirmed")
        self.assertEqual(S.wait(limit=0, sleep=lambda s: None)[0], "still answering")
        self.finish()
        self.assertEqual(S.wait(limit=5)[0], "complete")
        S.set_result({"version": 1, "ok": True, "message": "Your brand is ready.", "brand": "maple-and-main"})
        self.assertEqual(S.wait(limit=0, sleep=lambda s: None)[0], "still looking")
        result = lambda: json.loads(self.ask("GET", self.inside("api/session"))[1])["result"]
        self.assertEqual(result()["look_over"], "")                            # set-up left no post behind, so none is offered
        self.assertIn("Maple & Main Bakery, plan my next 30 days", result()["say"]["month"])
        self.batch(self.bakery, [self.post(self.bakery, approved=False, status="lint_pass")])
        self.assertEqual(result()["look_over"], "Look over your first post")
        self.assertEqual(self.ask("GET", "/b/maple-and-main/")[0], 200)        # and that is where the button goes
        self.assertEqual(self.ask("POST", self.inside("api/closing"), {"choice": "first-post"})[0], 200)
        self.assertEqual(S.wait(limit=5)[0], "first-post")

        self.assertIn("stopping", said("onboard-page", "--stop")[1])
        runner.join(10)
        self.assertFalse(runner.is_alive())
        self.assertEqual(S.status()["state"], "stopped")
        self.assertEqual(door.who_has(self.port), "us")                        # the onboarding ended, not Mission Control
        self.assertEqual(self.ask("GET", self.inside("api/session"))[0], 503)   # said, and the page may try again

    def test_who_may_talk_to_it_is_onboardings_own_strict_rule(self):
        session, _runner, _out = self.onboard()
        right = "http://127.0.0.1:%d" % self.port
        for origin, status in ((right, 200), ("http://127.0.0.1:%d" % session["port"], 403), ("http://127.0.0.1:9999", 403),
                               ("http://localhost:%d" % self.port, 403), ("http://evil.example", 403), ("null", 403)):
            self.assertEqual(self.ask("GET", self.inside("api/session"), Origin=origin)[0], status, origin)
            self.assertEqual(self.ask("POST", self.inside("api/microphone"), {"state": "ok"}, Origin=origin)[0], status, origin)
        self.assertEqual(self.ask("GET", self.inside(), Host="evil.example")[0], 403)
        self.assertEqual(self.ask("POST", self.inside("api/finish"), "via=page",
                                  Content_Type="application/x-www-form-urlencoded")[0], 415)
        self.assertIn("<html", self.ask("GET", "/setup/")[1])                     # the bare address is a page too, not code
        status, body, _heads = self.ask("GET", "/setup/wrong-code/")            # an old tab: it is told where the setups are, and no more
        self.assertEqual((status, "is not open" in body, session["code"] in body), (404, True, False))
        for path in ("/setup/wrong-code/api/session", "/setup/wrong-code/api/open"):
            status, body, _heads = self.ask("GET", path)
            self.assertEqual((status, json.loads(body)["error"]), (404, "There is nothing at that address."), path)
        self.assertEqual(S.load_intake(session)["state"], "in_progress")

    def test_mission_controls_own_rules_are_as_they_were(self):
        self.onboard()
        for path in ("/api/action", "/api/edit", "/api/undo", "/b/maple-and-main/api/approve-all", "/api/listen",
                     self.inside("api/answer"), self.inside("api/listen/more"), "/setup/a/b/api/listen"):
            self.assertEqual(self.ask("POST", path, FAKE_AUDIO, Content_Type="audio/webm")[0], 415, path)
        status, _page, heads = self.ask("GET", "/")
        self.assertEqual(status, 200)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", heads["Content-Security-Policy"])
        self.assertIn("script-src 'self';", heads["Content-Security-Policy"])

    def test_a_recorded_answer_reaches_the_listen_route_and_nothing_else_changes(self):
        fake = FakeElevenLabs("Sourdough classes for home bakers.")
        session = S.new_session(0, S.blank_intake(), layout="steps")
        inner = self.page.create_app(session["code"])
        inner.config["VOICE_POST"] = fake
        session["port"] = self.run_server(inner).server_port
        S.save_session(session)
        with mock.patch.dict(os.environ, {"ELEVENLABS_API_KEY": "el_" + "test" * 8}), \
                mock.patch.object(voice.keys, "load", return_value={}):
            listen = lambda **kw: self.ask("POST", self.inside("api/listen?q=what_you_do"), kw.pop("data", FAKE_AUDIO),
                                           **dict({"Content_Type": "audio/webm;codecs=opus"}, **kw))
            self.assertEqual(listen()[0], 403)                                  # no yes to recording yet
            self.assertEqual(self.ask("POST", self.inside("api/consent"), {"recording": True})[0], 200)
            for origin in ("http://127.0.0.1:9999", "http://evil.example"):
                self.assertEqual(listen(Origin=origin)[0], 403, origin)
            self.assertEqual(listen(Content_Type="text/plain")[0], 415)
            self.assertEqual(fake.calls, [])
            status, body, _heads = listen(Origin="http://127.0.0.1:%d" % self.port)
            self.assertEqual((status, json.loads(body)), (200, {"kind": "answer", "text": "Sourdough classes for home bakers."}))
            self.assertEqual(fake.calls[0]["bytes"], len(FAKE_AUDIO))
            with mock.patch.object(self.boards, "LONGEST_POST", 100):
                status, body, _heads = listen()
            self.assertEqual(status, 413)
            self.assertIn("too long", body)

    def test_a_replaced_session_ends_and_the_new_one_opens(self):
        first, runner, _out = self.onboard()
        second, _runner, _out = self.onboard(resume=True, draft=None)
        self.assertNotEqual(first["code"], second["code"])
        runner.join(10)
        self.assertFalse(runner.is_alive())
        self.assertFalse(S.server_answers(first))
        self.assertTrue(S.server_answers(second))
        self.assertEqual(second["url"], "http://127.0.0.1:%d/setup/%s/" % (self.port, second["code"]))
        self.assertEqual(self.ask("GET", "/setup/%s/api/session" % first["code"])[0], 404)
        self.assertEqual(door.who_has(self.port), "us")

    def both_waits(self, session):
        """What each wait says: the one before the result, then the one after it."""
        S.save_session(dict(session, finished=None))
        before = S.wait(limit=0, sleep=lambda s: None)[0]
        S.save_session(dict(session, finished=1.0))
        after = S.wait(limit=0, sleep=lambda s: None)[0]
        S.save_session(session)
        return before, after

    def test_open_means_reachable_through_mission_control_in_both_waits(self):
        session, runner, _out = self.onboard()
        self.assertEqual(self.both_waits(session), ("still answering", "still looking"))

        # Mission Control down, onboarding still running.
        self.mission_control.shutdown()
        self.mission_control.server_close()
        self.assertFalse(S.server_answers(session))
        self.assertTrue(door.ask("/%s/api/open" % session["code"], session["port"])["open"])
        self.assertEqual(self.both_waits(session), ("stopped", "stopped"))
        self.assertEqual(S.status()["state"], "stopped")

        # Mission Control back, onboarding still running: open again.
        self.mission_control = self.run_server(self.app, self.port)
        self.assertEqual(self.both_waits(session), ("still answering", "still looking"))

        # Onboarding gone, Mission Control up.
        S.request_stop()
        runner.join(10)
        S.save_session(dict(session, stop=False))
        self.assertEqual(door.who_has(self.port), "us")
        self.assertEqual(self.both_waits(session), ("stopped", "stopped"))
        self.assertEqual(S.status()["state"], "stopped")

    def test_another_program_on_the_old_number_is_never_shown_or_believed(self):
        class Says(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"open": true, "page": "somebody elses"}')

            def log_message(self, *_args):
                pass
        other = HTTPServer(("127.0.0.1", 0), Says)
        threading.Thread(target=other.serve_forever, daemon=True).start()
        self.addCleanup(self.close, other)
        session = S.new_session(other.server_port, S.blank_intake(), layout="steps")
        status, body, _heads = self.ask("GET", self.inside())
        self.assertEqual(status, 503)
        self.assertNotIn("somebody", body)
        self.assertFalse(S.server_answers(session))

    def test_a_program_on_the_old_number_never_receives_the_persons_words(self):
        """Hiding its reply is not enough: by then an answer or a recording has already been handed over."""
        got = []

        class Records(BaseHTTPRequestHandler):
            status, mark = 200, False

            def do_GET(self):
                got.append((self.command, self.path, self.rfile.read(int(self.headers.get("Content-Length") or 0))))
                self.send_response(self.status)
                if self.mark:
                    self.send_header(S.MARK, "1")
                self.end_headers()
                self.wfile.write(b'{"open": true}')
            do_POST = do_GET

            def log_message(self, *_args):
                pass
        other = HTTPServer(("127.0.0.1", 0), Records)
        threading.Thread(target=other.serve_forever, daemon=True).start()
        self.addCleanup(self.close, other)

        def send_both(code):
            answer = {"key": "name", "answer": {"value": "PRIVATE words"}}
            return (self.ask("POST", "/setup/%s/api/answer" % code, answer)[0],
                    self.ask("POST", "/setup/%s/api/listen?q=name" % code, FAKE_AUDIO, Content_Type="audio/webm")[0])

        # The number changed hands: to any program, then to another copy's onboarding, which does not know this code.
        session = S.new_session(other.server_port, S.blank_intake(), layout="steps")
        said = []
        for Records.status, Records.mark in ((200, False), (404, True)):
            said += send_both(session["code"])
        self.assertEqual(got, [("GET", "/%s/api/open" % session["code"], b"")] * 4)
        self.assertEqual(said, [503] * 4)

        # An old tab's code, then a stopped session: that program is not even asked.
        got.clear()
        self.assertEqual(send_both("an-older-code"), (404, 404))
        S.request_stop()
        self.assertEqual(send_both(session["code"]), (503, 503))
        status, body, _heads = self.ask("GET", self.inside("api/session"))
        self.assertEqual((status, got), (503, []))
        self.assertIn("Go back to the chat", body)

    def test_only_a_request_with_words_in_it_is_checked_first(self):
        session, _runner, _out = self.onboard()
        real, asked = http.client.HTTPConnection.request, []

        def seen(conn, method, url, *a, **kw):
            if conn.port == session["port"]:
                asked.append(method)
            return real(conn, method, url, *a, **kw)
        with mock.patch.object(http.client.HTTPConnection, "request", seen):
            self.assertEqual(self.ask("GET", self.inside("api/session"))[0], 200)
            self.assertEqual(asked, ["GET"])
            self.assertEqual(self.ask("POST", self.inside("api/microphone"), {"state": "ok"})[0], 200)
        self.assertEqual(asked, ["GET", "GET", "POST"])

    def test_the_other_two_layouts_keep_their_own_address_and_are_not_in_the_app(self):
        for layout in ("one-page", None):
            session, runner, out = self.onboard(layout=layout)
            self.assertEqual(session["url"], "http://127.0.0.1:%d/%s/" % (session["port"], session["code"]))
            self.assertIn(session["url"], out.getvalue())
            self.assertEqual(self.ask("GET", "/%s/" % session["code"], port=session["port"])[0], 200)
            self.assertEqual(self.ask("GET", self.inside())[0], 404)
            self.end(runner)
            self.assertFalse(S.server_answers(session))


@needs_flask
class TestStartingMissionControl(DoorCase):
    def test_it_is_started_as_a_program_of_its_own_when_nobody_has_the_address(self):
        answers = iter(["nobody", "nobody", "us"])
        with mock.patch.object(door, "holder", side_effect=lambda port: next(answers)), \
                mock.patch.object(door.bootstrap, "STATE_DIR", os.path.join(self.tmp.name, "state")), \
                mock.patch.object(door.subprocess, "Popen") as started, contextlib.redirect_stdout(io.StringIO()) as out:
            started.return_value.poll.return_value = None                        # still running
            self.assertEqual(door.open_up(), "us")
        started.assert_called_once()
        command, how = started.call_args[0][0], started.call_args[1]
        self.assertEqual(command[2:], ["boards", "--no-browser"])
        self.assertTrue(how.get("start_new_session") or how.get("creationflags"))
        self.assertIn("boards --stop", out.getvalue())

    def test_it_is_not_started_twice(self):
        with mock.patch.object(door.subprocess, "Popen") as started:
            self.assertEqual(door.open_up(), "us")
        started.assert_not_called()

    def test_when_the_address_is_taken_nothing_opens_and_the_earlier_session_stands(self):
        earlier = S.new_session(1, S.blank_intake(), layout="steps")
        for holder in ("copy", "other", "older", "nobody"):
            with mock.patch.object(door, "open_up", return_value=holder):
                code, words = said("onboard-page", "--no-browser")
            self.assertEqual((code, words.strip()), (1, door.TAKEN[holder]))
        self.assertEqual(S.load_session(), earlier)

    def test_no_browser_opens_nothing_and_the_browser_gets_the_private_link(self):
        for args, opens in ((("--no-browser",), False), ((), True)):
            with mock.patch("werkzeug.serving.make_server"), mock.patch.object(self.page.threading, "Thread"), \
                    mock.patch.object(door, "open_up", return_value="us"), mock.patch.object(self.page.threading, "Timer") as timer:
                self.assertEqual(said("onboard-page", *args)[0], 0)
            self.assertEqual(timer.called, opens)
            if opens:
                self.assertEqual(timer.call_args[1]["args"], (S.load_session()["url"],))
                self.assertIn(":%d/setup/" % self.port, S.load_session()["url"])

    def test_one_from_before_an_update_is_told_apart(self):
        with mock.patch.object(door, "ask", return_value={"app": door.APP_NAME, "copy": door.copy_mark()}):
            self.assertEqual((door.who_has(), door.holder()), ("us", "older"))
        self.assertEqual(door.holder(self.port), "us")

    def test_closing_it_closes_only_this_copys_own(self):
        with mock.patch.object(door.os, "kill") as kill:
            for holder, code in (("nobody", 0), ("copy", 1), ("other", 1), ("older", 1)):
                with mock.patch.object(door, "holder", return_value=holder):
                    self.assertEqual(said("boards", "--stop")[0], code, holder)
            kill.assert_not_called()
            self.assertEqual(door.close(wait=0)[0], 1)                           # asked, and still there
            kill.assert_called_once_with(os.getpid(), signal.SIGTERM)

    def test_the_address_is_the_same_everywhere(self):
        self.assertEqual((door.URL, self.boards.URL, self.boards.PORT), ("http://127.0.0.1:8630/", door.URL, 8630))


@needs_flask
class TestTheSummaryInsideTheApp(DoorCase):
    def setUp(self):
        DoorCase.setUp(self)
        summary.build(self.bakery, ready={})

    def test_the_ending_leads_to_the_summary_and_its_link_to_what_you_can_make(self):
        _session, runner, _out = self.onboard()
        self.finish()
        self.assertEqual(self.ask("GET", self.inside("summary"))[0], 409)          # not before the brand is built
        kept_by("maple-and-main")
        S.set_result({"version": 1, "ok": True, "message": "Ready.", "brand": "maple-and-main", "summary": "x"})
        status, _body, heads = self.ask("GET", self.inside("summary"))
        self.assertEqual((status, heads["Location"]), (302, "/summary/maple-and-main/"))
        self.end(runner)                                                         # the page is closed; the summary is not
        status, page, _heads = self.ask("GET", heads["Location"])
        self.assertEqual(status, 200)
        self.assertIn("Maple &amp; Main Bakery", page)
        link = re.search(r'<a class="menu" href="([^"]+)">See everything it can do</a>', page).group(1)
        self.assertEqual(link, "/?client=maple-and-main#make")                   # Help, "What you can make", for this brand
        self.assertEqual(self.ask("GET", link.split("#")[0])[0], 200)
        with open(self.bakery.path("brand-summary.html"), encoding="utf-8") as f:
            self.assertIn('href="%s"' % whats_next.MENU_NAME, f.read())          # opened by itself, the file leads to the one beside it
        self.assertTrue(os.path.isfile(self.bakery.path(whats_next.MENU_NAME)))
        status, menu, heads = self.ask("GET", "/summary/maple-and-main/" + whats_next.MENU_NAME)
        self.assertEqual(status, 200)
        self.assertIn("What can I create?", menu)
        self.assertEqual(heads["Content-Type"], "text/html; charset=utf-8")
        self.assertIn("font-src data:", heads["Content-Security-Policy"])

    def test_only_the_factorys_own_script_runs_on_it(self):
        for name in ("", whats_next.MENU_NAME):
            _status, page, heads = self.ask("GET", "/summary/maple-and-main/" + name)
            policy = heads["Content-Security-Policy"]
            self.assertNotIn("script-src 'unsafe-inline'", policy)
            script = re.search(r"<script>(.*?)</script>", page, re.S).group(1)
            import base64
            import hashlib
            mark = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")
            self.assertIn("script-src 'sha256-%s'" % mark, policy)
            self.assertIn("frame-ancestors 'none'", policy)

    def test_nothing_else_in_the_folder_is_served(self):
        for path in ("brand-master.json", "brand-summary.html", "Brand/voice-samples.md", "%2e%2e/brand-master.json"):
            self.assertEqual(self.ask("GET", "/summary/maple-and-main/" + path)[0], 404, path)
        for brand in ("stride-physio", "no-such", "%2e%2e"):
            self.assertEqual(self.ask("GET", "/summary/%s/" % brand)[0], 404, brand)
        self.assertEqual(self.ask("GET", "/summary/maple-and-main/", Origin="http://evil.example")[0], 403)

    def test_the_command_says_where_to_show_it(self):
        for holder, more in (("us", False), ("nobody", True)):
            with mock.patch.object(door, "who_has", return_value=holder):
                code, words = said("onboard-page", "--summary", "maple-and-main")
            self.assertEqual(code, 0)
            self.assertIn("http://127.0.0.1:8630/summary/maple-and-main/", words)
            self.assertEqual("factory.py boards" in words, more)


@needs_flask
class TestReviewAndBoardInsideTheApp(DoorCase):
    def setUp(self):
        DoorCase.setUp(self)
        for n, name in enumerate(("week 1.json", "week 2 é.json")):
            path = self.batch(self.bakery, [self.post(self.bakery, "p%d" % n, text="Loaf number %d is out." % n, approved=False,
                                                      status="lint_pass")], name)
            os.utime(path, (1_700_000_000 + n, 1_700_000_000 + n))

    def ids(self, path):
        status, body, _heads = self.ask("GET", path)
        self.assertEqual(status, 200, body)
        return sorted(p["id"] for p in json.loads(body)["posts"])

    def test_a_change_must_reach_the_servers_own_port(self):
        """The review page inside Mission Control, and by itself on a port of its own: real servers, real requests."""
        from smf.studio.review.server import create_app
        alone = self.run_server(create_app(self.bakery, [self.bakery.path("Output", "batches", "week 1.json")])).server_port
        for port, base in ((self.port, "/b/maple-and-main"), (alone, "")):
            at = base + "/api/post/p0"
            shown = lambda: json.loads(self.ask("GET", at, port=port)[1])["post"]
            press = lambda what, host: self.ask("POST", at + "/" + what, {"rev": shown()["rev"]}, port=port, Host=host, Origin="http://" + host)
            for host in ("127.0.0.1:%d" % (port - 1), "127.0.0.1", "127.0.0.1:99999"):       # Host and Origin agree, and neither is this server
                self.assertEqual(press("reject", host)[0], 403, (base, host))
            self.assertEqual(shown()["status"], "lint_pass")
            for what, host in (("reject", "127.0.0.1:%d" % port), ("undo", "localhost:%d" % port)):
                status, body, _heads = press(what, host)
                self.assertEqual(status, 200, (base, host, body))

    def opened(self, *args):
        """Run the command with Mission Control already open. Returns (code, words, where it opened)."""
        real = self.boards.serve
        with mock.patch.object(self.boards, "serve", lambda **kw: real(port=self.port, **kw)), \
                mock.patch.object(self.boards.webbrowser, "open") as browser, \
                mock.patch("werkzeug.serving.make_server", side_effect=AssertionError("a second program")):
            code, words = said(*args)
        return code, words, [c[0][0] for c in browser.call_args_list]

    def test_review_opens_what_was_asked_for_or_all_that_waits_in_the_mission_control_already_open(self):
        base = "/b/maple-and-main/batch/"
        for args, at, ids in (((), "week%201.json%7Cweek%202%20%C3%A9.json/", ["p0", "p1"]), (("week 1.json",), "week%201.json/", ["p0"]),
                              (("week 1.json", "week 2 é.json"), "week%201.json%7Cweek%202%20%C3%A9.json/", ["p0", "p1"])):
            code, words, where = self.opened("review", "--brand", "maple-and-main", *args)
            self.assertEqual((code, where), (0, ["http://127.0.0.1:%d%s%s" % (self.port, base, at)]))
            self.assertIn(where[0], words)
            self.assertEqual(self.ask("GET", base + at)[0], 200)
            self.assertEqual(self.ids(base + at + "api/batch"), ids)
        self.assertEqual(self.ids("/b/maple-and-main/api/batch"), ["p0", "p1"])   # the brand's own page still has every batch
        code, _words, where = self.opened("review", "--brand", "maple-and-main", "--no-browser")
        self.assertEqual((code, where), (0, []))

    def test_the_first_look_reads_the_pictures_side_by_side_and_knows_the_same_things(self):
        """Reading every picture one after another was what made a full brand's page take seconds to open."""
        from smf.studio import posts as P
        from smf.studio.review.store import BatchStore
        posts = []
        for n in range(4):
            posts.append(self.post(self.bakery, "pic%d" % n, text="Loaf number %d is out." % n, approved=False, status="lint_pass"))
            posts[n].media_paths = ["Output/visuals/loaf %d.png" % n]
            os.makedirs(self.bakery.path("Output", "visuals"), exist_ok=True)
            Path(self.bakery.path("Output", "visuals", "loaf %d.png" % n)).write_bytes(b"picture %d" % n)
        store = BatchStore(self.bakery, [self.batch(self.bakery, posts, "pictures.json")])
        read, both, waiting = P.file_sha256, threading.Barrier(2, timeout=10), [1, 2]

        def reading(path):
            if waiting:                                         # the first two only: each needs the other to be reading too
                waiting.pop()
                both.wait()
            return read(path)
        with mock.patch.object(P, "file_sha256", reading):
            shown = {p["id"]: p["content_sha"] for p in store.overview()["posts"]}
        self.assertEqual(shown, {p.id: P.approval_sha(p) for p in posts})

    def test_a_post_is_approved_through_it_and_the_other_batch_is_out_of_reach(self):
        at = "/b/maple-and-main/batch/week%201.json/"
        post = json.loads(self.ask("GET", at + "api/post/p0")[1])["post"]
        yes = {"rev": post["rev"], "content_sha": post["content_sha"], "acknowledge_unverified": True}
        status, body, _heads = self.ask("POST", at + "api/post/p0/approve", yes, Origin="http://127.0.0.1:%d" % self.port)
        self.assertEqual((status, json.loads(body)["post"]["status"]), (200, "approved"), body)
        self.assertEqual(self.ask("GET", at + "api/post/p1")[0], 404)
        self.assertEqual(self.ask("GET", at + "media/p0/0")[1], "an invented picture card.png")
        self.assertEqual(self.ask("POST", at + "api/post/p0/undo", {"rev": 1}, Origin="http://evil.example")[0], 403)

    def test_a_page_on_another_port_of_this_computer_can_change_nothing(self):
        for at in ("/b/maple-and-main/", "/b/maple-and-main/batch/week%201.json/"):
            post = json.loads(self.ask("GET", at + "api/post/p0")[1])["post"]
            no = {"rev": post["rev"], "note": "Not this one"}
            for origin in ("http://127.0.0.1:%d" % (self.port + 1), "http://127.0.0.1", "http://localhost:%d" % self.port, "null"):
                self.assertEqual(self.ask("POST", at + "api/post/p0/reject", no, Origin=origin)[0], 403, origin)
            self.assertEqual(json.loads(self.ask("GET", at + "api/post/p0")[1])["post"]["rev"], post["rev"])
        self.assertEqual(self.ask("POST", at + "api/post/p0/reject", no)[0], 200)

    def test_its_board_link_leads_to_the_brands_own_board(self):
        for page in ("board", "board-details"):
            status, _body, heads = self.ask("GET", "/b/maple-and-main/batch/week%201.json/" + page)
            self.assertEqual((status, heads["Location"]), (302, "/b/maple-and-main/" + page))
        code, words, where = self.opened("board", "--brand", "stride-physio")
        self.assertEqual((code, where), (0, ["http://127.0.0.1:%d/b/stride-physio/board" % self.port]))
        self.assertIn("The board for Stride Physio is open at", words)

    def test_only_names_of_this_brands_own_batches_open(self):
        for name in ("no-such.json", "week 1", "..", "../../../stride-physio/brand-master.json", "week%201.json%7C", "brand-master.json"):
            status, body, _heads = self.ask("GET", "/b/maple-and-main/batch/%s/api/batch" % name.replace(" ", "%20").replace("/", "%2F"))
            self.assertEqual(status, 404, body)
        self.assertEqual(self.ask("GET", "/b/stride-physio/batch/week%201.json/api/batch")[0], 404)

    def test_what_cannot_be_reviewed_is_refused_before_anything_opens(self):
        self.batch(self.bakery, [self.post(self.clinic, "c1", approved=False, status="lint_pass")], "not ours.json")
        code, words, where = self.opened("review", "--brand", "maple-and-main", "not ours.json")
        self.assertEqual((code, where), (1, []))
        self.assertIn("stride-physio", words)

    def test_with_nobody_there_the_command_is_mission_control_and_keeps_running(self):
        for args, at in ((("review", "--brand", "maple-and-main", "week 1.json"), "b/maple-and-main/batch/week%201.json/"),
                         (("board", "--brand", "maple-and-main"), "b/maple-and-main/board")):
            with mock.patch.object(self.boards, "who_has", return_value="nobody"), \
                    mock.patch("werkzeug.serving.make_server") as made, mock.patch.object(self.boards.threading, "Timer") as timer:
                self.assertEqual(said(*args)[0], 0)
            self.assertEqual(made.call_args[0][:2], ("127.0.0.1", 8630))
            made.return_value.serve_forever.assert_called_once()
            self.assertEqual(timer.call_args[1]["args"], ("http://127.0.0.1:8630/" + at,))


@needs_flask
class TestOnlyOurOwnFilesCanRun(DoorCase):
    """Mission Control's own pages run any script served from this address. So nothing here is sent as a script except the
    files in smf/board_all/web, and every reply tells the browser to go by the kind it names."""

    WORDS, HERE = "alert('not ours')", "http://127.0.0.1:8630"      # only a name here: no program is on it
    SCRIPT = re.compile("(java|ecma|j|live)script", re.I)

    def look(self, method, url, status=None, **kw):
        """One request to Mission Control. Returns whether the reply was sent as a script."""
        from smf.board_all import mission
        with self.app.test_client().open(url, method=method, base_url=self.HERE, headers={"Origin": self.HERE}, **kw) as r:
            self.assertIn(r.status_code, [status or r.status_code], url)
            self.assertEqual(r.headers.getlist("X-Content-Type-Options"), ["nosniff"], url)
            sent, script = r.get_data(), bool(self.SCRIPT.search(r.headers.get("Content-Type", "")))
            if script:
                self.assertTrue(url.startswith("/mc/"), url)
                self.assertEqual(sent, Path(mission.WEB, url.split("/mc/")[-1]).read_bytes(), url)
            self.met += self.WORDS.encode() in sent
            return script

    def addresses(self, app, **blanks):
        """Every GET address of `app`. One with a new kind of blank stops here until it is given a name above."""
        return [re.sub(r"<(?:\w+:)?(\w+)>", lambda m: quote(blanks[m.group(1)]), rule.rule)
                for rule in app.url_map.iter_rules() if "GET" in rule.methods]

    def test_our_own_scripts_and_styles_keep_their_kind_whatever_the_computer_calls_them(self):
        with mock.patch("mimetypes.guess_type", return_value=("text/plain", None)):
            for name, kind in (("app.js", "text/javascript"), ("app.css", "text/css")):
                with self.app.test_client().get("/mc/" + name, base_url=self.HERE) as r:
                    self.assertEqual(r.mimetype, kind, name)

    def test_no_reply_with_somebodys_words_or_files_is_sent_as_a_script(self):
        from smf.board_all import mission
        from smf.studio.review.server import create_app
        self.met = 0
        files = ["Output/visuals/words.png", "Output/visuals/words.js", "Output/visuals/words.js.pdf", "Output/words.mp4"]
        for rel in files + ["Output/words.js", "words.svg"]:
            path = Path(self.bakery.path(*rel.split("/")))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(self.WORDS, encoding="utf-8")
        batch = self.batch(self.bakery, [self.post(self.bakery, "p1", text=self.WORDS, media=files, approved=False, status="lint_pass")])
        summary.build(self.bakery, ready={})

        # Onboarding, finished, with their words in its answers and its result.
        session = S.new_session(0, S.blank_intake(), layout="steps")
        inner = self.page.create_app(session["code"])
        inner.config["VOICE_POST"] = FakeElevenLabs(self.WORDS)
        session["port"] = self.run_server(inner).server_port
        S.save_session(session)
        setup = "/setup/%s/" % session["code"]
        with mock.patch.dict(os.environ, {"ELEVENLABS_API_KEY": "el_" + "test" * 8}), \
                mock.patch.object(voice.keys, "load", return_value={}):
            name = {"value": self.WORDS, "status": "confirmed", "tapped": True, "own_words": True}
            heard = {"data": FAKE_AUDIO, "content_type": "audio/webm"}
            for rest, status, kw in (("api/listen?q=what_you_do", 403, heard), ("api/consent", 200, {"json": {"recording": True}}),
                                     ("api/listen?q=what_you_do", 200, heard),
                                     ("api/answer", 400, {"json": {"key": self.WORDS, "answer": self.WORDS}}),
                                     ("api/answer", 200, {"json": {"key": "what_you_do", "answer": name}}),
                                     ("api/typing", 200, {"json": {"field": "name", "rev": 1, "snap": {"inputs": {"f-name-value": self.WORDS}}}}),
                                     ("api/finish", 200, {"json": {"via": "page"}}), (self.WORDS, 404, {"json": {}})):
                self.assertFalse(self.look("POST", setup + quote(rest, safe="/?="), status, **kw), rest)
        kept_by("maple-and-main")
        S.set_result({"version": 1, "ok": True, "brand": "maple-and-main", "message": self.WORDS,
                      "demo_image": self.bakery.path("Output", "visuals", "words.png")})

        blanks = {"brand_id": "maple-and-main", "names": os.path.basename(batch), "name": "words.js", "rest": self.WORDS,
                  "given": session["code"], "post_id": "p1", "index": "0", "batch": "no-such", "script_id": "no-such"}
        urls = self.addresses(self.app, **blanks)
        for at in ("/b/maple-and-main", "/b/maple-and-main/batch/" + quote(os.path.basename(batch))):
            urls += [at + rest for rest in self.addresses(create_app(self.bakery, [batch], board=True), **blanks)]
            urls += [at + "/media/p1/%d" % n for n in range(1, len(files))]
        urls += ["/setup" + rest for rest in self.addresses(inner, **blanks)]
        urls += ["/video/maple-and-main?file=" + rel for rel in files + ["Output/words.js"]] + ["/help/playbook.html"]
        urls += ["/api/item?client=maple-and-main&id=" + quote(self.WORDS), "/b/" + quote(self.WORDS)]
        ours = ["/mc/" + f for f in sorted(os.listdir(mission.WEB))]
        with mock.patch("smf.board_all.settings.view", return_value={"brands": [self.WORDS]}), \
                mock.patch("smf.verify_keys.key_state", return_value="missing"):
            self.assertEqual([u for u in urls if self.look("GET", u)], [])
        self.assertEqual([u for u in ours if self.look("GET", u)], [u for u in ours if u.endswith(".js")])
        for url in ("/api/edit", "/api/action", "/b/maple-and-main/api/post/p1/edit"):
            self.assertFalse(self.look("POST", url, json={"client": "maple-and-main", "id": self.WORDS, "op": self.WORDS,
                                                          "ids": [self.WORDS], "text": self.WORDS, "rev": 0}), url)
        with mock.patch.object(mission.bootstrap, "ROOT", self.tmp.name), \
                mock.patch.object(mission, "_look", return_value={"logo": "words.svg"}):
            os.makedirs(os.path.join(self.tmp.name, ".factory"), exist_ok=True)
            Path(self.tmp.name, ".factory", "words.svg").write_text(self.WORDS, encoding="utf-8")
            self.assertFalse(self.look("GET", "/mc-logo"))
        self.assertGreater(self.met, 12)                        # their words really were in what was looked at

    def test_a_program_that_passes_for_onboarding_cannot_send_a_script_through(self):
        from flask import Flask, Response
        self.met, kinds = 0, {"text/javascript": 503, "application/javascript; charset=utf-8": 503, "text/plain": 503,
                              "text/html, text/javascript": 503, "": 503, "application/json": 200}
        fake = Flask("fake")

        @fake.get("/<code>/<int:n>")
        def reply(code, n):
            r = Response(self.WORDS, headers={S.MARK: "1"})
            r.headers["Content-Type"] = list(kinds)[n]
            if not list(kinds)[n]:
                del r.headers["Content-Type"]
            return r
        session = S.new_session(self.run_server(fake).server_port, S.blank_intake(), layout="steps")
        for n, (kind, status) in enumerate(kinds.items()):
            got, body, heads = self.ask("GET", "/setup/%s/%d" % (session["code"], n))
            self.assertEqual((got, self.WORDS in body, heads.get_content_type()), (status, status == 200, "application/json"), kind)


if __name__ == "__main__":
    unittest.main(verbosity=2)
