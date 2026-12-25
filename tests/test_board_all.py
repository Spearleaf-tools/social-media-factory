"""The page for every brand on this computer, and the way through it to each brand's own board.

    python -m unittest tests.test_board_all -v

Every brand, post and script here is invented. Nothing installs a job: the timer gets a stand-in computer.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import socket
import sys
import threading
import unittest
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands, cli, timers as T                                  # noqa: E402
from tests.posting_fakes import CLINIC                                    # noqa: E402
from tests.test_board import NOW, WEEK, BoardCase                         # noqa: E402
from tests.test_overview import snapshot                                  # noqa: E402
from tests.test_timers import TimerCase                                   # noqa: E402

needs_flask = unittest.skipUnless(importlib.util.find_spec("flask"), "Flask is installed by `python factory.py setup`")


def said(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(["boards"] + list(args))
    return code, out.getvalue()


@needs_flask
class PageCase(BoardCase):
    def setUp(self):
        BoardCase.setUp(self)
        from smf.board_all import mission, server
        self.S = server
        # This computer's own settings file (a hidden brand, the helper's name) never reaches a test.
        look = mock.patch.object(mission, "LOOK", os.path.join(self.tmp.name, "mission-control.json"))
        look.start()
        self.addCleanup(look.stop)
        self.batch(self.bakery, [self.post(self.bakery, "p1", text="Rye is out at seven.", approved=False, status="lint_pass")])
        self.sid = self.pitches(["Why is my loaf dense?"])[0]
        self.client = server.create_app().test_client()
        self.client.environ_base["HTTP_ORIGIN"] = "http://localhost"     # a browser says which page a change comes from

    def shown(self):
        return [c["key"] for c in self.client.get("/api/snapshot").get_json()["clients"]]


class TestThePage(PageCase):
    def test_brands_come_and_go_while_it_runs(self):
        brands.create("corner-oven", "Corner Oven", CLINIC)
        self.assertIn("corner-oven", self.shown())
        shutil.rmtree(self.clinic.home)
        self.assertNotIn("stride-physio", self.shown())
        self.assertEqual(self.client.get("/api/history?client=stride-physio").status_code, 404)
        self.assertEqual(self.client.get("/b/stride-physio/board").status_code, 404)
        self.assertIn("not here", self.client.get("/b/stride-physio/api/board").get_json()["error"])
        self.assertFalse(os.path.exists(self.clinic.home))                      # looking did not bring it back

    def test_looking_changes_nothing(self):
        before = snapshot(self.tmp.name)
        for url in ("/", "/api/snapshot", "/api/history",
                    "/b/maple-and-main/board", "/b/maple-and-main/api/board", "/b/maple-and-main/api/batch"):
            with self.client.get(url) as answer:
                self.assertEqual(answer.status_code, 200, url)
        self.assertEqual(snapshot(self.tmp.name), before)


class TestThroughToABrandsBoard(PageCase):
    def test_a_persons_click_works_through_the_page_and_stays_with_that_brand(self):
        url = "/b/maple-and-main/api/board/script/week%%201/%s" % self.sid
        script = self.client.get(url).get_json()["script"]
        answer = self.client.post(url + "/decide", json={"rev": script["rev"], "decision": "approve"})
        self.assertEqual((answer.status_code, answer.get_json()["script"]["where"]), (200, "approved"))
        other = self.client.get("/b/stride-physio/api/board").get_json()
        self.assertEqual(other["brand"]["id"], "stride-physio")
        self.assertNotIn("loaf", json.dumps(other))

    def test_a_brands_pictures_load_through_the_page(self):
        with self.client.get("/b/maple-and-main/media/p1/0") as picture:
            self.assertEqual((picture.status_code, picture.data), (200, b"an invented picture card.png"))

    def test_every_address_keeps_the_review_pages_protections(self):
        url = "/b/maple-and-main/api/board/script/week%%201/%s/decide" % self.sid
        for path in ("/", "/api/hello", "/api/snapshot", "/api/history", "/b/maple-and-main/board",
                     "/b/maple-and-main/", "/b/maple-and-main/api/board", "/b/no-such/board", "/nothing"):
            with self.client.get(path) as ok:
                self.assertEqual(ok.headers["Cache-Control"], "no-store", path)
                self.assertEqual(ok.headers["X-Content-Type-Options"], "nosniff", path)
                self.assertIn("default-src 'none'", ok.headers["Content-Security-Policy"], path)
            for kw in ({"base_url": "http://evil.example/"}, {"headers": {"Origin": "http://evil.example"}}):
                turned = self.client.get(path, **kw)
                self.assertEqual(turned.status_code, 403, path)
                self.assertNotIn("maple", turned.get_data(as_text=True))
        for kw in ({"data": "decision=approve", "content_type": "application/x-www-form-urlencoded"},
                   {"json": {}, "headers": {"Origin": "http://evil.example"}}):
            self.assertIn(self.client.post(url, **kw).status_code, (403, 415))
        self.assertEqual(self.client.get("/b/../board").status_code, 404)
        self.assertEqual(self.client.get("/b/%2e%2e/api/board").status_code, 404)

    def test_the_pages_ask_by_relative_address_so_they_work_under_a_brand(self):
        for page in ["studio/review/static/board.html", "studio/review/static/index.html"] + [
                "board_all/web/" + n for n in os.listdir(ROOT / "smf" / "board_all" / "web") if n.endswith((".html", ".js", ".css"))]:
            text = (ROOT / "smf" / page).read_text(encoding="utf-8")
            self.assertEqual(re.findall(r"""["'`]/(?:api|media|mc|video)/|(?:call\(|fetch\(|href=|src=|href: )["'`]/""", text), [], page)


@needs_flask
class TestTheAddress(unittest.TestCase):
    def listening(self, answer):
        class Says(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(answer.encode("utf-8"))

            def log_message(self, *_args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Says)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def test_it_knows_its_own_copy_from_anything_else(self):
        from smf.board_all import server as S
        ours = json.dumps({"app": S.APP_NAME, "copy": S._copy_mark()})
        for answer, holder in ((ours, "us"), (json.dumps({"app": S.APP_NAME, "copy": "x"}), "copy"), ("<p>hello</p>", "other"),
                               ("{}", "other")):
            port = self.listening(answer)
            self.assertEqual(S.who_has(port), holder, answer)
            out = io.StringIO()
            with contextlib.redirect_stdout(out), mock.patch.object(S.webbrowser, "open") as opened:
                code = S.serve(open_browser=False, port=port)
            self.assertEqual(code, 0 if holder == "us" else 1)
            self.assertIn("already open" if holder == "us" else "Another", out.getvalue())
            opened.assert_not_called()
        free = socket.socket()
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
        free.close()
        self.assertEqual(S.who_has(port), "nobody")

    def test_started_by_the_computer_it_waits_for_a_busy_address_and_never_opens_a_browser(self):
        from smf.board_all import server as S

        class Stop(Exception):
            pass
        with mock.patch.object(S, "who_has", return_value="us"), mock.patch.object(S.time, "sleep", side_effect=[None, Stop]), \
                mock.patch.object(S.webbrowser, "open") as opened, contextlib.redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(Stop):
                S.serve(open_browser=True, service=True)
        opened.assert_not_called()
        self.assertEqual(out.getvalue().count("already open"), 1)


@needs_flask                             # on the class: a skip inside setUp would leave the made-up brands in place
class TestTheVerb(TimerCase):
    def setUp(self):
        TimerCase.setUp(self)
        from smf.board_all import server
        for p in (mock.patch.object(T, "Computer", return_value=self.pc),
                  mock.patch.object(server, "who_has", return_value="other"),
                  mock.patch.object(server, "serve", side_effect=AssertionError("it must not start a server"))):
            p.start()
            self.addCleanup(p.stop)

    def test_help_and_mistakes_do_nothing(self):
        for args, code in ((("--help",), 0), (("--alway", "on"), 2), (("--always", "maybe"), 2), (("--confirm",), 2)):
            self.assertEqual(said(*args)[0], code, args)
        self.assertEqual((self.files(), self.system.asked), ([], []))

    def test_keeping_it_on_is_shown_first_and_needs_no_key(self):
        code, words = said("--always", "on")
        self.assertEqual((code, self.files(), self.system.jobs), (0, [], set()))
        for part in ("--confirm", "boards --all --service", "Another program", "http://127.0.0.1:8630/"):
            self.assertIn(part, words)
        self.assertNotIn("keys file", words)
        self.assertEqual(said("--always", "on", "--confirm")[0], 0)
        self.assertEqual(len(self.files()), 1)
        self.assertIn("all the time", said("--always", "show")[1])
        self.assertEqual(said("--always", "off", "--confirm")[0], 0)
        self.assertEqual(self.files(), [])


if __name__ == "__main__":
    unittest.main()
