"""Only the Factory's own scripts run on the review page, the board and onboarding.

    python -m unittest tests.test_script_policy -v

Each reply names its page's scripts by fingerprint. The scripts here are pulled out of the reply itself, the way a
browser reads it, and compared with the policy on that same reply. Every brand, post and answer is invented.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from smf.board_all import door
from smf.onboarding_page import session as S, summary, whats_next
from tests import example_board
from tests.test_board_all import PageCase, needs_flask
from tests.test_one_door import DoorCase

STRAY = "<script>alert(1)</script>"


class Scripts(HTMLParser):
    """The inline scripts of a page, read without the Factory's own way of finding them."""
    def __init__(self, page):
        super().__init__()
        self.found, self.other, self.inside = [], [], False
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.inside = True
            self.found.append("")
            self.other += [value for name, value in attrs if name == "src"]
        self.other += [name for name, value in attrs if name.startswith("on") or str(value).lower().startswith("javascript:")]

    def handle_endtag(self, tag):
        self.inside = self.inside and tag != "script"

    def handle_data(self, data):
        if self.inside:
            self.found[-1] += data


class Page(HTMLParser):
    """The links, words, tags and attribute names of a piece of a page."""
    def __init__(self, page):
        super().__init__()
        self.links, self.words, self.tags, self.names = [], [], set(), []
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        self.names += [name for name, _value in attrs]
        self.links += [value for name, value in attrs if name == "href"]

    def handle_data(self, data):
        self.words.append(data)


def mark(script):
    return "'sha256-%s'" % base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")


def allowed(policy):
    """What `script-src` lets run, as a list. A policy that does not say is a failure, not a default."""
    return next(rule for rule in policy.split("; ") if rule.startswith("script-src ")).split()[1:]


class Checks(object):
    def runs_exactly_its_own(self, page, policy, scripts):
        """`page` holds `scripts` inline scripts, and its policy allows those and nothing else."""
        read = Scripts(page)
        self.assertEqual(len(read.found), scripts)
        self.assertEqual(allowed(policy), [mark(s) for s in read.found])
        self.assertEqual(read.other, [])                    # no script by address, no onclick=, no javascript: link
        self.assertNotIn("\r", page)                        # a browser turns these into \n before it takes a fingerprint
        self.assertNotIn(mark("alert(1)"), policy)
        self.assertIn("default-src 'none'", policy)
        self.assertIn("frame-ancestors 'none'", policy)

    def reply(self, client, path, status=200):
        with client.get(path) as r:
            self.assertEqual(r.status_code, status, path)
            return r.get_data().decode("utf-8"), r.headers["Content-Security-Policy"]


def windows_copy(case, folder):
    """`folder` as a Windows checkout has it: every line of its pages and scripts ends in \\r\\n."""
    to = os.path.join(tempfile.mkdtemp(), "copy")
    case.addCleanup(shutil.rmtree, os.path.dirname(to))
    shutil.copytree(folder, to)
    for path in Path(to).iterdir():
        if path.suffix in (".html", ".js", ".css"):
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    return to


@needs_flask
class TestTheReviewPages(PageCase, Checks):
    def alone(self):
        from smf.studio.review.server import create_app
        from smf.studio.review_cli import all_batches
        return create_app(self.bakery, all_batches(self.bakery), board=True).test_client()

    def every_page(self):
        for path in ("/", "/board-details"):
            self.runs_exactly_its_own(*self.reply(self.alone(), path), scripts=2)
            self.runs_exactly_its_own(*self.reply(self.client, "/b/maple-and-main" + path), scripts=2)
        names = "|".join(sorted(os.path.basename(p) for p in self.batches()))
        self.runs_exactly_its_own(*self.reply(self.client, "/b/maple-and-main/batch/%s/" % quote(names)), scripts=2)

    def batches(self):
        from smf.studio.review_cli import all_batches
        return all_batches(self.bakery)

    def test_each_page_runs_its_own_scripts_alone_and_inside_mission_control(self):
        self.every_page()

    def test_a_windows_copy_of_the_files_runs_them_too(self):
        from smf.studio.review import server
        web = windows_copy(self, os.path.join(os.path.dirname(door.__file__), "web"))
        with mock.patch.object(server, "STATIC_DIR", windows_copy(self, server.STATIC_DIR)), \
                mock.patch.object(door, "__file__", os.path.join(os.path.dirname(web), "door.py")):
            os.rename(web, os.path.join(os.path.dirname(web), "web"))
            self.assertIn(b"\r\n", Path(server.STATIC_DIR, "index.html").read_bytes())
            self.every_page()

    def test_a_script_in_a_posts_words_is_not_allowed(self):
        self.batch(self.bakery, [self.post(self.bakery, "p9", text=STRAY, approved=False, status="lint_pass")], name="stray.json")
        words, policy = self.reply(self.client, "/b/maple-and-main/api/batch")
        self.assertIn("alert(1)", words)                                    # it is there, as data
        self.assertEqual(allowed(policy), ["'none'"])
        page, policy = self.reply(self.client, "/b/maple-and-main/")
        self.runs_exactly_its_own(page, policy, scripts=2)
        # Had it been written into the page on its way out, the policy still would not let it run.
        for script in Scripts(page.replace("</body>", STRAY + "</body>")).found[2:]:
            self.assertNotIn(mark(script), allowed(policy))

    def test_a_script_put_into_a_saved_summary_is_not_sent_and_would_not_be_allowed(self):
        path = Path(summary.build(self.bakery, ready={}))
        path.write_text(path.read_text(encoding="utf-8").replace("</main>", STRAY + "</main>"), encoding="utf-8")
        page, policy = self.reply(self.client, "/summary/maple-and-main/")
        self.assertNotIn("alert(1)", page)
        self.assertEqual(sorted(allowed(policy)), sorted(mark(s) for s in Scripts(page).found))
        self.assertNotIn(mark("alert(1)"), policy)

    def test_no_reply_on_any_address_allows_a_script_it_does_not_name(self):
        """Every GET address both servers have, with a real, a wrong and a hostile name in each blank."""
        summary.build(self.bakery, ready={})
        names = ("maple-and-main", "no-such", "start-here.html", "playbook.html", "index.html", "app.js", "week 1", STRAY)
        rests = ("", "board", "board-details", "api/batch", "api/board", "media/p1/0", "nothing/here", STRAY)
        seen = set()
        for client, app in ((self.client, self.client.application), (self.alone(), self.alone().application)):
            for rule in app.url_map.iter_rules():
                if "GET" not in rule.methods:
                    continue
                for name in names:
                    for rest in (rests if "<path:" in rule.rule else ("",)):
                        url = re.sub(r"<path:\w+>", lambda m: quote(rest), rule.rule)
                        url = re.sub(r"<int:\w+>", "0", url)
                        url = re.sub(r"<\w+>", lambda m: quote(name), url)
                        if url in seen:
                            continue
                        seen.add(url)
                        with client.get(url) as r:
                            policy = r.headers.get("Content-Security-Policy")
                            if r.mimetype in ("text/html", "application/json", "image/svg+xml"):
                                self.assertTrue(policy, url)
                            if policy and "script-src" in policy:
                                self.assertNotIn("'unsafe-inline'", allowed(policy), url)
                                self.assertNotIn(mark("alert(1)"), policy, url)
                    if "<" not in rule.rule:
                        break
        self.assertGreater(len(seen), 60)
        for client, path in ((self.client, "/nothing"), (self.client, "/b/no-such/"), (self.alone(), "/nothing")):
            self.assertEqual(allowed(self.reply(client, path, 404)[1]), ["'none'"], path)
        with self.client.post("/api/action", data="x", content_type="text/plain") as r:
            self.assertEqual((r.status_code, allowed(r.headers["Content-Security-Policy"])), (415, ["'none'"]))


@needs_flask
class TestOnboarding(DoorCase, Checks):
    SCRIPTS = {"steps": 3, "one-page": 2, None: 1}

    def inner(self, layout):
        """The onboarding program at its own address."""
        session = S.new_session(0, S.blank_intake(), layout=layout)
        return session, self.page.create_app(session["code"]).test_client()

    def every_layout(self):
        for layout, scripts in self.SCRIPTS.items():
            session, client = self.inner(layout)
            self.runs_exactly_its_own(*self.reply(client, "/%s/" % session["code"]), scripts=scripts)

    def test_each_layout_runs_its_own_scripts_at_its_own_address(self):
        self.every_layout()

    def test_a_windows_copy_of_the_files_runs_them_too(self):
        with mock.patch.object(self.page, "STATIC_DIR", windows_copy(self, self.page.STATIC_DIR)):
            self.assertIn(b"\r\n", Path(self.page.STATIC_DIR, "v2-common.js").read_bytes())
            self.every_layout()

    def test_the_browser_gets_the_strict_policy_through_mission_control(self):
        session, _runner, _out = self.onboard()
        status, page, heads = self.ask("GET", self.inside())
        self.assertEqual(status, 200)
        self.assertEqual(len(heads.get_all("Content-Security-Policy")), 1)
        self.runs_exactly_its_own(page, heads["Content-Security-Policy"], scripts=3)
        alone = self.ask("GET", "/%s/" % session["code"], port=session["port"])
        self.assertEqual((alone[1], alone[2]["Content-Security-Policy"]), (page, heads["Content-Security-Policy"]))
        for path in ("api/session", "api/fields", "sample", "summary", "nothing"):
            self.assertEqual(allowed(self.ask("GET", self.inside(path))[2]["Content-Security-Policy"]), ["'none'"], path)
        self.assertEqual(allowed(self.ask("GET", "/setup/wrong-code/api/session")[2]["Content-Security-Policy"]), ["'none'"])
        for path in ("/setup/", "/setup/wrong-code/"):                          # a page of the app, in the person's light or dark
            _status, page, heads = self.ask("GET", path)
            self.runs_exactly_its_own(page, heads["Content-Security-Policy"], scripts=1)

    def test_no_reply_of_the_onboarding_program_allows_a_script_it_does_not_name(self):
        session, client = self.inner("one-page")
        with mock.patch("smf.verify_keys.key_state", return_value="missing"):
            for rule in client.application.url_map.iter_rules():
                for code in (session["code"], "wrong"):
                    if "GET" in rule.methods:                     # the POSTs that open a folder are never pressed here
                        with client.get(rule.rule.replace("<given>", code)) as r:
                            self.assertNotIn("'unsafe-inline'", allowed(r.headers["Content-Security-Policy"]), rule.rule)
        with client.get("/%s/" % session["code"], headers={"Host": "evil.example"}) as r:
            self.assertEqual((r.status_code, allowed(r.headers["Content-Security-Policy"])), (403, ["'none'"]))

    def test_the_summary_at_its_own_address_has_the_policy_it_has_in_mission_control(self):
        path = Path(summary.build(self.bakery, ready={}))
        path.write_text(path.read_text(encoding="utf-8").replace("</main>", STRAY + "</main>"), encoding="utf-8")
        session, client = self.inner("one-page")
        intake = S.load_intake(session)
        S.write_json(session["intake"], dict(intake, state="complete", kept_as="maple-and-main"))
        S.set_result({"version": 1, "ok": True, "message": "Your brand is ready.", "brand": "maple-and-main"})
        page, policy = self.reply(client, "/%s/summary" % session["code"])
        self.assertNotIn("alert(1)", page)
        self.assertEqual(policy, self.boards.SUMMARY_POLICY)
        self.assertEqual(sorted(allowed(policy)), sorted(mark(s) for s in Scripts(page).found))
        self.assertEqual(sorted(allowed(policy)), sorted([mark(whats_next.SCRIPT), mark(door.THEME)]))

    def test_an_onboarding_page_from_before_the_update_says_so_instead_of_loosening_the_policy(self):
        from flask import Flask, Response, redirect
        old = Flask("old")
        old.add_url_rule("/<code>/", "page", lambda code: Response("<script>old()</script>", mimetype="text/html"))
        old.add_url_rule("/<code>/api/session", "api", lambda code: {"state": "in_progress"})
        old.add_url_rule("/<code>/summary", "summary", lambda code: redirect("/summary/maple-and-main/"))

        @old.after_request
        def as_it_was(r):
            r.headers["Content-Security-Policy"] = "default-src 'none'; script-src 'unsafe-inline'"
            r.headers[S.MARK] = "1"
            return r
        session = S.new_session(0, S.blank_intake(), layout="steps")
        session["port"] = self.run_server(old).server_port
        S.save_session(session)
        status, body, heads = self.ask("GET", self.inside())
        self.assertEqual((status, allowed(heads["Content-Security-Policy"])), (409, ["'none'"]))
        self.assertIn("before the Factory was updated", body)
        for path, code in (("api/session", 200), ("summary", 302)):          # saving and the last link still work
            status, _body, heads = self.ask("GET", self.inside(path))
            self.assertEqual((status, allowed(heads["Content-Security-Policy"])), (code, ["'none'"]), path)


@needs_flask
class TestWhatARecordCanPutOnMissionControl(PageCase):
    WEB_LINKS = ["https://example.com/p/1", "HTTP://example.com/p?a=1&b=2", 'https://example.com/"onclick="alert(1)']
    NOT_LINKS = ["javascript:alert(1)", " javascript:alert(1)", "JavaScript:alert(1)", "java\nscript:alert(1)", "\x01javascript:alert(1)",
                 "data:text/html," + STRAY, "vbscript:x", "file:///x", "//example.com/p", "example.com/https://", "x\nhttps://example.com"]

    def drawn(self, run):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node isn't installed here")
        given = {"web": os.path.join(os.path.dirname(door.__file__), "web"), "hash": "#help", "steps": [], "run": run,
                 "answers": {"api/snapshot": example_board.build()["example"]["snapshot"]}}
        out = subprocess.run([node, os.path.join(os.path.dirname(__file__), "mini_page.js")], input=json.dumps(given),
                             capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr[-1500:])
        return json.loads(out.stdout)[0]

    def test_only_a_web_address_becomes_a_link(self):
        """The two places that draw a post's own address: a winner, and a day opened in the calendar."""
        winner = """winnersHTML({results: {window_posts: 9, median_views: 1, window_days: 60, winners: [
            {title: 't', network: 'x', views: 9, multiple: 9, published_at: '2026-12-01T10:00:00Z', url: %s}]}})"""
        day = """calDay = '2026-12-01'; calFor = scope + '|' + SNAP.generated.slice(0, 15);
            calData = {month: '2026-12', waiting: [], ahead: [], start: '2026-12-01', days: 1, today: '2026-12-01', failed: [], could_not_read: [], posts: [{day: calDay,
              time: '2026-12-01T10:00:00Z', platform: 'x', status: 'posted', title: 't', client: SNAP.clients[0].key, url: %s}]};
            SCREENS.calendar()"""
        for place in (winner, day):
            for url in self.WEB_LINKS + self.NOT_LINKS:
                page = Page(self.drawn(place % json.dumps(url)))
                self.assertEqual([a for a in page.links if a not in ("#home", "#pipeline")], [url] if url in self.WEB_LINKS else [], url)
                self.assertEqual("".join(page.words).count(url), 0 if url in self.WEB_LINKS else 1, url)
                self.assertNotIn("script", page.tags)
                self.assertFalse([n for n in page.names if n.startswith("on")], url)

    def test_the_logo_opened_by_itself_runs_nothing(self):
        from smf.board_all import mission
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        (folder / ".factory").mkdir()
        logo = '<svg xmlns="http://www.w3.org/2000/svg">%s</svg>' % STRAY
        (folder / ".factory" / "mark.svg").write_text(logo, encoding="utf-8")
        with mock.patch.object(mission.bootstrap, "ROOT", str(folder)), mock.patch.object(mission, "_look", lambda: {"logo": "mark.svg"}):
            with self.client.get("/mc-logo") as r:
                self.assertEqual((r.status_code, r.mimetype, r.get_data(as_text=True)), (200, "image/svg+xml", logo))
                self.assertEqual(r.headers["Content-Security-Policy"], "default-src 'none'; style-src 'unsafe-inline'")
                self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")


if __name__ == "__main__":
    unittest.main()
