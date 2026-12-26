"""Mission Control's Settings: states and plain words, never a key; who may ask; what a check saves.

    python -m unittest tests.test_settings -v

Every value here is made up, in a temporary folder. Nothing goes online, no editor opens, and this copy's own keys
file is never touched: SettingsCase points every path at the temporary folder before the page is made.
"""
from __future__ import annotations

import contextlib
import http.client
import importlib.util
import io
import json
import logging
import os
import re
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import bootstrap, brands, cli, keys, services, verify_keys       # noqa: E402
from smf.posting.provider import Transport                                # noqa: E402
from tests.test_verify_keys import Services                               # noqa: E402

needs_flask = unittest.skipUnless(importlib.util.find_spec("flask"), "Flask is installed by `python factory.py setup`")
FAKE = {"METRICOOL_USER_TOKEN": "test-key-not-real-111", "METRICOOL_USER_ID": "7700001", "APIFY_API_TOKEN": "test-key-not-real-222",
        "ELEVENLABS_API_KEY": "test-key-not-real-333", "OPENAI_API_KEY": "test-key-not-real-444"}
HERE = "http://127.0.0.1:8630"
WEB = ROOT / "smf" / "board_all" / "web"


class Heard(logging.Handler):
    """Everything any part of the program logs, with the error that came with it."""

    def __init__(self):
        logging.Handler.__init__(self, 0)
        self.said = []

    def emit(self, record):
        self.said.append(self.format(record))


class SettingsCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="settings ' é ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.file = self.home / "keys.env"
        blank = {k: "" for k in list(keys.KNOWN_KEYS) + ["FACTORY_USE_DOPPLER"]}
        # Undone last to first: the made-up keys are let go of while the temporary folder still stands in.
        self.addCleanup(keys.load, True)
        for p in (mock.patch.dict(os.environ, blank), mock.patch.object(bootstrap, "ROOT", tmp.name),
                  mock.patch.object(bootstrap, "STATE_DIR", tmp.name),
                  mock.patch.object(bootstrap, "STATE_FILE", str(self.home / "state.json")),
                  mock.patch.object(keys, "KEYS_FILE", str(self.file)),
                  mock.patch.object(keys, "CHECK_SECRET", str(self.home / "key-check-secret")),
                  mock.patch.object(brands, "CLIENT_DIR", str(self.home / "Client"))):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(keys._put.clear)
        keys.load(force=True)                           # nothing from this computer is remembered either
        self.online = Services()
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(verify_keys, "Transport",
                          lambda **kw: Transport(allow_writes=False, opener=lambda *a, **k: self.online(*a, **k))).start()
        from smf.board_all import server, settings
        self.S = settings
        self.editor = mock.patch.object(settings.subprocess, "Popen").start()
        self.heard = Heard()
        root, was = logging.getLogger(), logging.getLogger().level
        root.addHandler(self.heard)
        root.setLevel(0)
        self.addCleanup(root.setLevel, was)
        self.addCleanup(root.removeHandler, self.heard)
        self.client = server.create_app().test_client()

    def write(self, *names, **values):
        rows = dict({n: FAKE[n] for n in names}, **values)
        self.file.write_text("# mine\n" + "".join("%s=%s\n" % kv for kv in rows.items()), encoding="utf-8")

    def call(self, method, path="", status=200, headers=(), base=HERE, **kw):
        heads = {} if method == "GET" else {"Origin": HERE}
        heads.update(headers)
        if method != "GET" and "data" not in kw:
            kw.setdefault("json", {})
        answer = self.client.open("/api/settings" + path, method=method, base_url=base,
                                  headers={k: v for k, v in heads.items() if v is not None}, **kw)
        self.assertEqual(answer.status_code, status, answer.get_data(as_text=True)[:300])
        self.holds_no_key(str(answer.headers) + answer.get_data(as_text=True))
        return answer.get_json()

    def holds_no_key(self, text):
        for name, value in FAKE.items():
            for piece in (value, value[-4:]):
                self.assertNotIn(piece, text, "a piece of the made-up %s got out" % name)

    def states(self, found=None):
        return {s["id"]: s["state"] for s in (found or self.call("GET"))["services"]}

    def one(self, found, service):
        return next(s for s in found["services"] if s["id"] == service)


@needs_flask
class TestWhatItShows(SettingsCase):
    def test_every_service_is_there_with_its_words_from_the_one_list(self):
        found = self.call("GET")
        self.assertEqual([s["id"] for s in found["services"]], [s["id"] for s in services.load()["services"]])
        for got, s in zip(found["services"], services.load()["services"]):
            self.assertEqual((got["state"], got["get"], got["cost"]), ("missing", s["signup"], services.cost_line(s)))
            self.assertTrue(got["find"], s["id"])
            self.assertEqual([x["name"] for x in got["lines"]], s["keys"])
        say = self.one(found, "elevenlabs")["say"]
        self.assertTrue(say.startswith("Help me set up ElevenLabs. "), say)
        for words in ("what it costs", "Wait for my yes before I sign up or pay", "one step at a time", "never in the chat"):
            self.assertIn(words, say)
        self.assertNotIn("%s", say)

    def test_installing_adds_what_is_missing_says_what_failed_and_needs_a_press_on_this_page(self):
        from smf.board_all import install
        have, did = {"on": False, "icon": True, "dock": False}, []
        with mock.patch.object(install, "state", lambda: dict(have, offered=True, mac=True)), \
                mock.patch.object(install, "_stay_on", side_effect=install.timers.TimerError("The Mac said no.")) as on, \
                mock.patch.object(install.appicon, "add") as icon, mock.patch.object(install.appicon, "there", return_value="/x.app"), \
                mock.patch.object(install.appicon, "in_dock", lambda path: have["dock"]), \
                mock.patch.object(install.appicon, "put_in_dock", side_effect=did.append):
            self.assertTrue(self.call("GET", "/install")["icon"])
            self.call("PUT", "/install", 403, {"Origin": "http://elsewhere.example"})
            self.call("PUT", "/install", 403, {self.S.READ_ONLY: "1"})
            self.assertEqual((on.called, did), (False, []))
            got = self.call("PUT", "/install")
            self.assertEqual((got["ok"], icon.called, did), (False, False, ["/x.app"]))     # one failing holds nothing back
            self.assertIn("The Mac said no.", got["said"])
            have.update(on=True, dock=True)
            on.reset_mock()
            self.assertTrue(self.call("PUT", "/install")["ok"])                             # all there: nothing is done again
            self.assertEqual((on.called, did), (False, ["/x.app"]))

    def test_started_only_counts_what_the_job_wrote_after_it_was_added(self):
        from smf.board_all import install
        log = self.home / "boards.log"
        log.write_text("open at %s\n" % install.door.URL, encoding="utf-8")
        before = log.stat().st_size
        self.assertFalse(install._started(str(log), before, wait=0.01))
        with open(log, "a", encoding="utf-8") as f:
            f.write("already open at %s\n" % install.door.URL)
        self.assertTrue(install._started(str(log), before, wait=1))

    def test_an_old_price_is_not_shown_as_todays(self):
        with mock.patch.object(services, "is_stale", return_value=True):
            got = self.one(self.call("GET"), "elevenlabs")
        self.assertIn("last checked", got["cost"])
        self.assertEqual(got["checked"], "")

    def test_the_four_states_and_a_half_set_up_service(self):
        self.write("APIFY_API_TOKEN", "ELEVENLABS_API_KEY", "METRICOOL_USER_TOKEN", "OPENAI_API_KEY")
        self.assertEqual(self.states(), {"metricool": "missing", "apify": "unverified", "elevenlabs": "unverified",
                                         "openai": "unverified", "instagram-edits": "missing"})
        self.assertIn("Metricool user id", self.one(self.call("GET"), "metricool")["notes"][0])
        self.online = Services(refuse={"api.apify.com"})
        found = self.call("PUT", "/check")
        self.assertEqual(self.states(found), {"metricool": "missing", "apify": "not_working", "elevenlabs": "verified",
                                              "openai": "unverified", "instagram-edits": "missing"})
        self.assertIn("refused the key", self.one(found, "apify")["notes"][0])
        self.assertEqual(found["said"], "Checked just now. Working: ElevenLabs. Not working: Apify.")
        self.assertIn("no free way to check", self.one(found, "openai")["notes"][0])

    def test_your_brand(self):
        self.assertEqual(self.call("GET")["brands"], [])
        for brand_id in ("maple-and-main", "corner-oven", "kept-off"):
            folder = self.home / "Client" / brand_id
            folder.mkdir(parents=True)
            (folder / brands.MASTER).write_text(json.dumps({"name": brand_id.title()}), encoding="utf-8")
        with mock.patch.object(self.S.mission, "_look", return_value={"hidden": ["kept-off"]}):
            self.assertEqual([b["id"] for b in self.call("GET")["brands"]], ["corner-oven"])    # never the example


@needs_flask
class TestNoKeyGetsOut(SettingsCase):
    def test_no_key_in_any_answer_or_any_log_even_when_a_service_repeats_it(self):
        self.write(*FAKE)
        every = " ".join(FAKE.values())

        class Echo(Services):
            def __call__(self, req, timeout=None):
                raise urllib.error.HTTPError(req.full_url, 422, every, {}, io.BytesIO(every.encode()))
        for online in (Services(), Echo(), Services(refuse={"api.apify.com", "api.elevenlabs.io", "app.metricool.com"})):
            self.online = online
            self.call("GET")
            self.call("PUT", "/check")                      # `call` looks through every answer and its headers
            self.call("PUT", "/open-file")
        self.holds_no_key((self.home / "state.json").read_text(encoding="utf-8"))
        self.holds_no_key("\n".join(self.heard.said))

    def test_what_was_sent_is_never_repeated(self):
        """Nothing here takes a key, but someone may still send one."""
        key = FAKE["APIFY_API_TOKEN"]
        for kw in ({"data": key, "content_type": "application/json"}, {"data": key, "content_type": "text/plain"},
                   {"json": key}, {"json": [key]}, {"json": {"value": key * 400}}, {"json": {"path": key}}):
            for path in ("/check", "/open-file"):
                answer = self.client.put("/api/settings" + path, base_url=HERE, headers={"Origin": HERE}, **kw)
                self.holds_no_key(str(answer.headers) + answer.get_data(as_text=True))
        with mock.patch.object(self.S, "view", side_effect=RuntimeError(key)):      # a surprise is not quoted either
            self.call("GET", status=500)
        self.holds_no_key("\n".join(self.heard.said))

    def test_no_address_takes_a_key(self):
        from smf.board_all import server
        rules = {(r.rule, m) for r in server.create_app().url_map.iter_rules() for m in r.methods - {"HEAD", "OPTIONS"}
                 if r.rule.startswith("/api/settings")}
        self.assertEqual(rules, {("/api/settings", "GET"), ("/api/settings/check", "PUT"), ("/api/settings/open-file", "PUT"),
                                 ("/api/settings/install", "GET"), ("/api/settings/install", "PUT")})

    def test_the_page_keeps_nothing_in_the_browser(self):
        text = (WEB / "settings.js").read_text(encoding="utf-8")
        self.assertNotRegex(text, r"localStorage|sessionStorage|document\.cookie|indexedDB|console\.|<input|\son\w+=\"")


@needs_flask
class TestWhoMayAsk(SettingsCase):
    CHANGES = ("/check", "/open-file")

    def setUp(self):
        SettingsCase.setUp(self)
        self.write("APIFY_API_TOKEN")

    def nothing_happened(self):
        self.assertEqual(self.online.seen, [])
        self.editor.assert_not_called()
        self.assertFalse((self.home / "state.json").exists())

    def test_only_this_mission_control_by_address_and_port(self):
        for origin in ("http://evil.example", "http://127.0.0.1:9999", "http://localhost:8630", "https://127.0.0.1:8630",
                       "http://127.0.0.1", "http://127.0.0.1:8630.evil.example", "null", ""):
            self.call("GET", status=403, headers={"Origin": origin})
            for path in self.CHANGES:
                self.call("PUT", path, 403, headers={"Origin": origin})
        for path in self.CHANGES:                           # a browser always says where a change comes from
            self.call("PUT", path, 403, headers={"Origin": None})
        self.nothing_happened()

    def test_a_name_that_only_leads_here_is_turned_away(self):
        for host in ("evil.example", "evil.example:8630", "localhost:8630", "127.0.0.1:9999", "127.0.0.1"):
            heads = {"Host": host, "Origin": "http://" + host}
            self.call("GET", status=403, headers=heads)
            self.call("GET", status=403, headers={"Host": host})        # a page reading its own address names no Origin
            for path in self.CHANGES:
                self.call("PUT", path, 403, headers=heads)
                self.call("PUT", path, 403, headers={"Host": host})
        self.nothing_happened()

    def test_only_json_only_small_and_never_a_plain_post(self):
        for path in self.CHANGES:
            for kind in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data", ""):
                self.call("PUT", path, 415, data="{}", content_type=kind)
            self.call("PUT", path, 413, json={"x": "y" * 5000})
            for shape in ("[]", "1", "", "{", '"x"'):
                self.call("PUT", path, 400, data=shape, content_type="application/json")
            self.call("POST", path, 405)
            self.call("GET", path, 405)
        self.nothing_happened()

    def test_nobody_else_is_ever_told_yes(self):
        """The browser asks first before a PUT from elsewhere. No answer here may say it can go ahead."""
        for path in ("",) + self.CHANGES:
            answer = self.client.options("/api/settings" + path, base_url=HERE, headers={
                "Origin": "http://evil.example", "Access-Control-Request-Method": "PUT"})
            self.assertEqual(answer.status_code, 403)
            self.assertNotIn("Access-Control", str(answer.headers))

    def test_read_only_does_nothing(self):
        for path in self.CHANGES:
            self.call("PUT", path, 403, headers={"X-Factory-Read-Only": "1"})
        self.nothing_happened()
        self.assertEqual(self.states(self.call("GET", headers={"X-Factory-Read-Only": "1"}))["apify"], "unverified")
        self.assertIn("if (looking) headers['%s'] = '1'" % self.S.READ_ONLY, (WEB / "settings.js").read_text(encoding="utf-8"))


@needs_flask
class TestChecking(SettingsCase):
    def test_nothing_goes_online_until_it_is_pressed(self):
        self.write(*FAKE)
        self.call("GET")
        self.assertEqual(self.online.seen, [])
        self.call("PUT", "/check")
        self.assertEqual(sorted({u.split("/")[2] for _m, u in self.online.seen}),
                         ["api.apify.com", "api.elevenlabs.io", "app.metricool.com"])
        self.assertEqual({m for m, _u in self.online.seen}, {"GET"})

    def test_a_dropped_connection_is_said_and_never_saved_as_a_bad_key(self):
        self.write("APIFY_API_TOKEN", "ELEVENLABS_API_KEY")
        for trouble in (urllib.error.URLError("down"), TimeoutError(), ConnectionResetError(), http.client.IncompleteRead(b""),
                        urllib.error.HTTPError("http://x", 503, "busy", {}, io.BytesIO(b""))):
            self.online = mock.Mock(side_effect=trouble)
            found = self.call("PUT", "/check")
            self.assertEqual(self.states(found)["apify"], "unverified", trouble)
            self.assertIn("Could not reach Apify", self.one(found, "apify")["notes"][0])
            self.assertIn("Could not be reached: ElevenLabs, Apify.", found["said"].replace("Apify, ElevenLabs", "ElevenLabs, Apify"))
        self.assertEqual(self.states()["apify"], "unverified")
        self.online = Services()
        self.assertEqual(self.states(self.call("PUT", "/check"))["apify"], "verified")
        self.online = mock.Mock(side_effect=TimeoutError())
        self.assertEqual(self.states(self.call("PUT", "/check"))["apify"], "verified")       # what was known still stands

    def test_an_edited_file_is_seen_at_once(self):
        self.write("APIFY_API_TOKEN")
        self.assertEqual(self.states(self.call("PUT", "/check"))["apify"], "verified")
        self.write(APIFY_API_TOKEN="test-key-not-real-555")
        self.assertEqual(self.states()["apify"], "unverified")          # another key: the old result is not its result
        self.assertEqual(os.environ["APIFY_API_TOKEN"], "test-key-not-real-555")
        self.assertEqual(keys.source("APIFY_API_TOKEN"), "keys.env")
        self.write()
        self.assertEqual(self.states()["apify"], "missing")
        self.assertFalse(os.environ.get("APIFY_API_TOKEN"))

    def test_a_key_in_use_never_goes_missing_while_the_file_is_read_again(self):
        """A post may be going out from another part of Mission Control while Settings reads the keys again."""
        self.write("APIFY_API_TOKEN", FACTORY_USE_DOPPLER="1")
        os.environ.pop("FACTORY_USE_DOPPLER")
        seen = []

        def slow():
            seen.append(os.environ.get("APIFY_API_TOKEN") == FAKE["APIFY_API_TOKEN"])
            return {}
        with mock.patch.object(keys, "_from_doppler", side_effect=slow):
            self.call("GET")
            self.call("GET")
        self.assertEqual(seen, [False, True])                           # the first reading had nothing to keep yet

    def test_the_second_half_of_metricool_starts_unchecked(self):
        self.write("METRICOOL_USER_TOKEN")
        self.call("PUT", "/check")
        self.write("METRICOOL_USER_TOKEN", "METRICOOL_USER_ID")
        self.assertEqual(self.states()["metricool"], "unverified")
        self.online = Services(refuse={"app.metricool.com"})
        self.assertEqual(self.states(self.call("PUT", "/check"))["metricool"], "not_working")
        self.write("METRICOOL_USER_TOKEN", METRICOOL_USER_ID="7700002")
        self.assertEqual(self.states()["metricool"], "unverified")

    def test_no_keys_is_said(self):
        self.assertIn("no key here to check", self.call("PUT", "/check")["said"])

    def test_the_command_says_the_same(self):
        self.write("APIFY_API_TOKEN")
        keys.load(force=True)                           # a command starts afresh
        self.online, out = mock.Mock(side_effect=TimeoutError()), io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["status", "--verify"])
        self.assertIn("Apify: not checked. The service could not be reached.", out.getvalue())
        self.assertNotIn("NOT working", out.getvalue())


@needs_flask
class TestWhereAKeyComesFrom(SettingsCase):
    def test_a_key_set_on_the_computer_beats_the_file_and_the_row_says_so(self):
        self.write("APIFY_API_TOKEN")
        self.call("PUT", "/check")
        os.environ["APIFY_API_TOKEN"] = "test-key-not-real-666"         # setUp's patch puts this back
        got = self.one(self.call("GET"), "apify")
        self.assertEqual(got["state"], "unverified")                    # "Working" belonged to the one in the file
        self.assertIn("Apify key: set on this computer itself", " ".join(got["notes"]))
        self.assertIn("is not used", " ".join(got["notes"]))
        os.environ["APIFY_API_TOKEN"] = ""
        got = self.one(self.call("GET"), "apify")
        self.assertEqual((got["state"], got["notes"]), ("verified", []))

    def test_doppler_is_named_and_the_file_comes_before_it(self):
        self.write(FACTORY_USE_DOPPLER="1")
        os.environ.pop("FACTORY_USE_DOPPLER")
        with mock.patch.object(keys, "_from_doppler", return_value={"APIFY_API_TOKEN": FAKE["APIFY_API_TOKEN"]}):
            self.assertIn("comes from Doppler", " ".join(self.one(self.call("GET"), "apify")["notes"]))
            self.write("APIFY_API_TOKEN", FACTORY_USE_DOPPLER="1")
            self.assertEqual(self.one(self.call("GET"), "apify")["notes"], [])
        os.environ["FACTORY_USE_DOPPLER"] = ""


@needs_flask
class TestTheKeysFile(SettingsCase):
    def test_it_opens_the_one_file_whatever_the_request_says(self):
        self.write("APIFY_API_TOKEN")
        for system, command in (("darwin", ["open", "-t"]), ("win32", ["notepad.exe"])):
            with mock.patch.object(self.S.sys, "platform", system):
                for body in ({}, {"path": "/etc/hosts"}, {"file": "../x"}):
                    said = self.call("PUT", "/open-file?path=/etc/hosts", json=body)["said"]
                    self.assertEqual(self.editor.call_args.args[0], command + [str(self.file)])
        self.assertIn("press Check my keys", said)

    def test_the_page_says_what_the_button_does_before_it_is_pressed(self):
        text = (WEB / "settings.js").read_text(encoding="utf-8")
        self.assertRegex(text, r'data-set-do="open-file" aria-describedby="setOpenIs"')
        self.assertRegex(text, r'id="setOpenIs">Opens the file in your computer')
        self.assertIn("This page never shows them, and your AI is told never to read them.", text)

    def test_an_editor_that_will_not_start_is_said(self):
        self.editor.side_effect = FileNotFoundError("no such program")
        self.assertIn("could not be opened", self.call("PUT", "/open-file", 500)["error"])

    def test_a_missing_file_is_made_from_the_template_first(self):
        (self.home / "smf").mkdir()
        (self.home / "smf" / "keys.env.example").write_text("APIFY_API_TOKEN=\n", encoding="utf-8")
        self.call("GET")
        self.assertFalse(self.file.exists())                            # looking makes nothing
        self.call("PUT", "/open-file")
        self.assertEqual(self.file.read_text(encoding="utf-8"), "APIFY_API_TOKEN=\n")

    def test_a_file_that_is_not_plain_text_or_has_a_stray_line_needs_a_look(self):
        self.file.write_bytes(("APIFY_API_TOKEN=%s\n" % FAKE["APIFY_API_TOKEN"]).encode("utf-16"))
        self.assertIn("not saved as plain text", self.call("GET")["problems"][0])
        self.write("APIFY_API_TOKEN")
        self.file.write_text(self.file.read_text(encoding="utf-8") + FAKE["OPENAI_API_KEY"] + "\n", encoding="utf-8")
        self.assertEqual(self.call("GET")["problems"], ["line 3 of keys.env is not in NAME=value form"])


@needs_flask
class TestTheFilesOfThePage(SettingsCase):
    def test_mission_control_serves_them_and_nothing_loads_from_outside(self):
        for name in ("settings.js", "settings.css"):
            with self.client.get("/mc/" + name, base_url=HERE) as answer:
                self.assertEqual(answer.status_code, 200)
                self.assertNotRegex(answer.get_data(as_text=True), r"https?://")

    def test_copy_uses_the_shells_one_notice(self):
        text = (WEB / "settings.js").read_text(encoding="utf-8")
        self.assertIn('data-say="${esc(words)}"', text)
        for own in ("clipboard", "Copied", "data-set-copy"):
            self.assertNotIn(own, text)
        shell = (WEB / "start.js").read_text(encoding="utf-8")
        self.assertIn("document.addEventListener('click', e => { const t = e.target.closest('[data-say]'); if (t) copySay(t.dataset.say); });", shell)

    def test_every_word_from_the_server_is_escaped(self):
        text = (WEB / "settings.js").read_text(encoding="utf-8")
        safe = re.compile(r"^what$|esc\(|encodeURIComponent\(|words$|look$|off$|top$|cap\(|told(\.\w+)? \?|busy === 'check' \?|s\.checked \?|s\.find \?|s\.state ===|"
                          r"\w+(\.\w+)*\.map\(|sayBox\(|sayWords\(|sayAll\(|brandPart\(|appPart\(")          # sayWords escapes both halves; sayAll is a fixed button
        for part in re.findall(r"\$\{([^{}]*)", text):
            self.assertRegex(part, safe, part)


if __name__ == "__main__":
    unittest.main(verbosity=2)
