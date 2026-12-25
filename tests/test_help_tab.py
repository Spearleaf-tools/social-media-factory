"""The Help tab: the guides ask for nothing outside this computer, and what it lists is what the Factory's own files hold.

    python -m unittest tests.test_help_tab -v
"""
from __future__ import annotations

import base64
import hashlib
import html
import importlib.util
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
from urllib.parse import urljoin

from smf.board_all import path as PA
from tests import example_board

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "smf" / "board_all" / "web"
SKILLS = ROOT / ".claude" / "skills"
STYLES = json.loads((ROOT / "smf" / "scripts" / "script_types.json").read_text(encoding="utf-8"))
CATALOGUE = json.loads((ROOT / "smf" / "content_catalogue.json").read_text(encoding="utf-8"))

needs_flask = unittest.skipUnless(importlib.util.find_spec("flask"), "Flask is installed by `python factory.py setup`")


class Asks(HTMLParser):
    """Every address a page loads by itself. A link a person has to press is not one of them."""
    def __init__(self, page):
        super().__init__(convert_charrefs=True)
        self.found = re.findall(r"""@import\s+(?:url\()?["']?([^"')\s;]+)|url\(\s*["']?([^"')]+)""", page)
        self.found = [a or b for a, b in self.found]
        self.found += re.findall(r"""(?:fetch|import|sendBeacon|EventSource|WebSocket|Worker)\(\s*["'`]([^"'`]+)""", page)
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if value and (name in ("src", "poster", "background", "data") or (name in ("href", "xlink:href") and tag not in ("a", "area"))):
                self.found.append(value)
            elif value and name in ("srcset", "imagesrcset"):
                self.found += [part.split()[0] for part in value.split(",") if part.strip()]


def outside(page):
    return [a for a in Asks(page).found if re.match(r"\s*(?:[a-z][a-z0-9+.-]*:)?//", a, re.I)]


@needs_flask
class HelpCase(unittest.TestCase):
    def setUp(self):
        from smf.board_all import help_view, mission, server
        tmp = tempfile.TemporaryDirectory()                 # this computer's own settings file never reaches a test
        self.addCleanup(tmp.cleanup)
        look = mock.patch.object(mission, "LOOK", os.path.join(tmp.name, "mission-control.json"))
        look.start()
        self.addCleanup(look.stop)
        self.H = help_view
        self.client = server.create_app().test_client()

    def data(self, stops=None):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "tour_stops.json")
            if stops is not None:
                Path(path).write_text(stops if isinstance(stops, str) else json.dumps(stops), encoding="utf-8")
            with mock.patch.object(self.H, "STOPS", path):
                answer = self.client.get("/api/help")
        self.assertEqual(answer.status_code, 200)
        return answer.get_json()


class TestTheGuides(HelpCase):
    def test_a_guide_asks_for_nothing_outside_this_computer(self):
        for name in self.H.GUIDES:
            page = self.client.get("/help/" + name).get_data(as_text=True)
            self.assertEqual(outside(page), [], name)
            asked = Asks(page).found
            self.assertIn("../mc/instrument-sans.woff2", asked, name)
            for address in asked:                           # and what it does ask for is really here
                with self.client.get(urljoin("/help/" + name, address)) as got:
                    self.assertEqual(got.status_code, 200, address)

    def test_the_check_above_does_see_an_outside_address(self):
        raw = (ROOT / "guides" / "start-here.html").read_text(encoding="utf-8")
        self.assertIn("fonts.googleapis.com", " ".join(outside(raw)))
        for bad in ('<img src="//x.example/a.png">', '<img srcset="a.png 1x, https://x.example/b.png 2x">',
                    "<style>@import 'https://x.example/a.css';</style>", '<script src="https://x.example/a.js"></script>',
                    "<style>a{background:url( 'https://x.example/a.png')}</style>", "<script>fetch('https://x.example/')</script>"):
            self.assertEqual(len(outside(bad)), 1, bad)
        self.assertEqual(outside('<a href="https://x.example/">a link to press</a>'), [])

    def test_a_guide_runs_only_its_own_scripts_and_reaches_nothing(self):
        for name in self.H.GUIDES:
            answer = self.client.get("/help/" + name)
            page, policy = answer.get_data(as_text=True), answer.headers["Content-Security-Policy"]
            rules = dict(r.strip().split(" ", 1) for r in policy.split(";"))
            self.assertEqual(rules.pop("script-src").split(),
                             ["'sha256-%s'" % base64.b64encode(hashlib.sha256(s.encode("utf-8")).digest()).decode("ascii")
                              for s in re.findall(r"<script[^>]*>(.*?)</script>", page, re.S)])
            self.assertEqual(rules, {"default-src": "'none'", "style-src": "'unsafe-inline'", "font-src": "'self'",
                                     "base-uri": "'none'", "form-action": "'none'", "frame-ancestors": "'none'"})
            self.assertNotRegex(page, r"<[^>]+\son[a-z]+=")                     # a button wired this way would be dead here

    def test_each_guide_starts_with_a_way_back(self):
        for name in self.H.GUIDES:
            page = self.client.get("/help/" + name).get_data(as_text=True)
            link = '<a href="../#help">Back to Mission Control</a>'
            self.assertEqual(page.count(link), 1, name)
            self.assertLess(page.index(link), page.index('<header class="bar">'), name)
        self.assertEqual(urljoin("/help/playbook.html", "../#help"), "/#help")

    def test_mission_controls_own_page_is_as_strict_as_before(self):
        with self.client.get("/") as answer:
            self.assertIn("script-src 'self';", answer.headers["Content-Security-Policy"])

    def test_the_address_reads_no_other_file(self):
        for name in ("THIRD-PARTY-NOTICES.md", "../AGENTS.md", "..%2fAGENTS.md", "%2e%2e/AGENTS.md", "..%5cAGENTS.md",
                     "/etc/hosts", "%2fetc%2fhosts", "start-here.html/../../AGENTS.md", "START-HERE.html", "playbook", ""):
            answer = self.client.get("/help/" + name)
            self.assertEqual(answer.status_code, 404, name)
            self.assertNotIn("Social Media Factory", answer.get_data(as_text=True), name)

    def test_strangers_are_turned_away_here_too(self):
        for path in ("/api/help", "/help/playbook.html"):
            self.assertEqual(self.client.get(path, base_url="http://evil.example/").status_code, 403)


class TestWhatItLists(HelpCase):
    def test_every_kind_of_content_is_there_with_its_four_answers(self):
        items = [i for k in self.data()["kinds"] for i in k["items"]]
        self.assertEqual(sorted(i["id"] for i in items), sorted(i["id"] for i in CATALOGUE["items"]))
        for i in items:
            self.assertTrue(i["when"] and i["needs"] and i["gives"] and i["prompt"], i["id"])

    def test_every_skill_and_feature_is_there_and_each_skill_has_its_step(self):
        table = json.loads((ROOT / "smf" / "features.json").read_text(encoding="utf-8"))
        groups = self.data()["skills"]
        cards = [s for g in groups for s in g["skills"]]
        self.assertEqual(sorted(s["id"] for s in cards), sorted(p.parent.name for p in SKILLS.glob("*/SKILL.md")))
        self.assertEqual(sorted(i["name"] for s in cards for i in s["gives"]), sorted(f["name"] for f in table["features"] if f.get("built")))
        self.assertEqual([g["id"] for g in groups], [s["id"] for s in table["sections"] if s["id"] != "addons"],
                         "a skill has no step: give it a row in smf/features.json, and an add-on's row a \"step\"")
        for s in cards:
            self.assertTrue(s["what"] and s["phrases"], s["id"])
            self.assertIn("the %s skill" % s["id"], s["say"])

    def test_a_skill_added_a_minute_ago_has_its_card(self):
        heads = {"loaf-photos": "description: >\n  Take a photo of each loaf. Use when the person says\n  \"photograph the rye\" or \"loaf photos\".",
                 "rye-notes": 'description: "Write about rye: slowly. Use it when they say \\"rye notes\\"."\nmetadata:\n  step: write', "empty": "", "odd": "metadata:\n  step: nowhere"}
        with tempfile.TemporaryDirectory() as d:
            for name, head in heads.items():
                (Path(d) / name).mkdir()
                (Path(d) / name / "SKILL.md").write_text("---\nname: %s\n%s\n---\n\nstep: post\n" % (name, head), encoding="utf-8")
            (Path(d) / "notes.txt").write_text("not a skill", encoding="utf-8")
            with mock.patch.object(self.H.G, "SKILLS", d):
                got = {g["id"]: {s["id"]: s for s in g["skills"]} for g in self.data()["skills"]}
        self.assertEqual({k: sorted(v) for k, v in got.items()}, {"new": ["empty", "loaf-photos", "odd"], "write": ["rye-notes"]})
        loaf, rye = got["new"]["loaf-photos"], got["write"]["rye-notes"]
        self.assertEqual((loaf["name"], loaf["what"], loaf["phrases"]), ("Loaf photos", "Take a photo of each loaf.", ["photograph the rye", "loaf photos"]))
        self.assertEqual((rye["what"], rye["phrases"]), ("Write about rye: slowly.", ["rye notes"]))

    def test_the_big_asks_are_sentences_their_skills_answer_and_the_30_days_lead(self):
        starters = self.data()["starters"]
        self.assertIn("plan my next 30 days of content", starters[0]["say"])
        for s in starters + [x for x in self.data()["looks"] if x["group"] == "none" and not x.get("later")] + [{"skill": "start", "say": PA.ASKS["can"]}, {"skill": "write-scripts", "say": PA.ASKS["kinds"]}]:
            self.assertIn("[brand]", s["say"])
            head = (SKILLS / s["skill"] / "SKILL.md").read_text(encoding="utf-8").split("---", 2)[1].lower()
            known = [q.strip("?. ") for q in re.findall(r'"([^"]+)"', head)]
            self.assertTrue([q for q in known if len(q) > 8 and q in s["say"].lower()], s["say"])

    def test_every_content_style_is_there_with_a_full_sample_and_a_sentence_of_its_own(self):
        d = self.data()
        looks = {g: [x for x in d["looks"] if x["group"] == g] for g in ("film", "none", "shape")}
        self.assertEqual(sorted(x["id"] for x in looks["film"]), sorted(s["name"] for s in STYLES["styles"]))       # a style added there needs its sample here
        self.assertEqual([x["name"] for x in looks["none"]], ["AI two-person answer", "AI narrator over pictures", "Kinetic text"])
        self.assertLessEqual({x["id"] for x in looks["shape"]}, {s["name"] for s in STYLES["shapes"]})
        self.assertEqual(sum(map(len, looks.values())), len(d["looks"]))
        self.assertEqual([d[k] for k in ("styles", "shapes", "jobs")], [STYLES[k] for k in ("styles", "shapes", "jobs")])
        asks = [x.get("say") or x.get("as") for x in d["looks"] if not x.get("later")]
        self.assertTrue(all(asks))
        self.assertEqual(len(set(asks)), len(asks))
        for x in d["looks"]:
            self.assertTrue(x["editor"] and x["film"] and x["edit"] and (x["group"] == "film" or (x["name"] and x["for"] and x["you"])), x["id"])
        for x in d["looks"] + [dict(d["blend"], id="blend")]:
            for line in x["lines"]:
                self.assertTrue(all(line[k] for k in ("tag", "role", "says", "does", "screen")), x["id"])

    def test_a_reaction_video_is_called_that_and_goes_original_then_verdict(self):
        [react] = [s for s in STYLES["styles"] if s["name"] == "react"]               # saved batches hold the short name
        self.assertEqual(react["label"], "reaction videos")
        [look] = [x for x in self.data()["looks"] if x["id"] == "react"]
        self.assertEqual([line["role"] for line in look["lines"]][:2], ["the original", "verdict"])

    def test_every_mix_adds_up_to_what_its_sentence_asks_for(self):
        number = {1: "one", 2: "two", 3: "three", 5: "five", 6: "six"}
        for m in self.data()["mixes"]:
            for _name, n in m["parts"]:
                self.assertIn(number[n], m["say"].lower(), m["name"])

    def test_a_video_shows_only_when_the_tours_file_has_a_real_link(self):
        stop = {"id": "a", "screen": "home", "title": "Home", "text": "", "say": "", "video": ""}
        self.assertEqual(self.data()["videos"], [])                             # no file at all
        self.assertEqual(self.data([stop])["videos"], [])
        got = self.data([stop, dict(stop, title="Plan", video="https://video.example/1"),
                         dict(stop, video="javascript:alert(1)"), dict(stop, video="http://video.example/2"), dict(stop, video=None)])
        self.assertEqual(got["videos"], [{"title": "Plan", "url": "https://video.example/1"}])
        self.assertEqual(got["stops"], 5)
        for broken in ("{", "{}", "[1, null]"):
            self.assertEqual(self.data(broken)["videos"], [], broken)

    def test_the_tours_own_file_gives_help_its_stops_and_ships_with_no_videos(self):
        d = self.client.get("/api/help").get_json()
        self.assertEqual((d["stops"], d["videos"]), (len(json.loads(Path(self.H.STOPS).read_text(encoding="utf-8"))), []))

    def test_it_all_works_with_no_internet_connection(self):
        with mock.patch("socket.socket", side_effect=OSError("no connection")), \
                mock.patch("socket.create_connection", side_effect=OSError("no connection")):
            self.data()
            for name in self.H.GUIDES:
                self.assertEqual(self.client.get("/help/" + name).status_code, 200)
        for name in ("help.js", "help.css"):
            self.assertNotRegex((WEB / name).read_text(encoding="utf-8"), r"https?://|@import|url\(")


class TestThePageDrawsIt(HelpCase):
    """The real index.html and every script it loads, in the order it loads them, on the stand-in page in mini_page.js."""
    def run_page(self, steps, tab="help", stops=None, snapshot=None):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node isn't installed here")
        if snapshot is None:                                # the tour's example: made up, and the same on every computer
            snapshot = example_board.build()["example"]["snapshot"]
        given = {"web": str(WEB), "hash": "#" + tab, "steps": steps,
                 "answers": {"api/snapshot": snapshot, "api/help": self.data(stops)}}
        out = subprocess.run([node, str(ROOT / "tests" / "mini_page.js")], input=json.dumps(given),
                             capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr[-1500:])
        return json.loads(out.stdout)

    def draw(self, tab="help", stops=None):
        return self.run_page([], tab, stops)[0]

    def test_plan_has_what_you_can_make_and_the_styles_and_help_has_the_answers(self):
        make, styles, skills, stuck = (self.draw(tab)["html"] for tab in ("make", "styles", "skills", "help"))
        view = lambda page, k: page.split('data-help-view="%s"' % k)[1].split("data-help-view=")[0]
        for page, k in ((make, "make"), (styles, "styles"), (skills, "skills")):
            self.assertEqual(re.findall(r'<a href="#(\w+)" data-help-tab', view(page, k)), ["make", "styles", "skills"])
            self.assertIn('<div class="eyebrow">Plan</div>', view(page, k))
        self.assertEqual(sorted(re.findall(r'data-skill="([\w-]+)"', view(skills, "skills"))), sorted(p.parent.name for p in SKILLS.glob("*/SKILL.md")))
        answers = self.data()["answers"]
        for a in answers:
            self.assertIn(html.escape(a["q"]).replace("&#x27;", "&#39;"), view(stuck, "help"))
            self.assertTrue(a["say"], a["q"])
        self.assertNotIn("Start with these", view(stuck, "help"))

    def test_it_fills_the_shells_box_and_the_inner_tabs_follow_the_address(self):
        seen = self.run_page(["#make", "refresh", "#styles", "#skills", "#videos", "#pipeline", "#help"])
        self.assertEqual([s["open"] for s in seen], [["help"], ["make"], ["make"], ["styles"], ["skills"], ["help"], None, ["help"]])
        self.assertEqual([s.get("current") for s in seen], [None, "#make", "#make", "#styles", "#skills", None, None, None])
        self.assertEqual([s["bar"] for s in seen], ["#help", "#make", "#make", "#make", "#make", "#help", "#pipeline", "#help"])
        self.assertEqual(self.run_page(["#plan"], "make")[1]["bar"], "#make")            # the saved topics have no tab, and are still under Plan
        self.assertEqual([s["help_hidden"] for s in seen], [False] * 6 + [True, False])
        self.assertEqual([s["main_hidden"] for s in seen], [True] * 6 + [False, True])
        for s in seen:
            self.assertNotIn("coming here", s["html"])
            self.assertNotIn("Loading", s["html"])
        self.assertEqual([seen[2]["asked"].count(a) for a in ("api/snapshot", "api/help")], [2, 1])       # the 20-second refresh leaves Help alone
        self.assertTrue(seen[2]["same_box"])

    def test_copy_uses_the_one_notice(self):
        seen = self.run_page(["copy"], "make")[1]
        self.assertEqual(seen["copied"], [PA.ask("plan", example_board.NAME)])
        self.assertIn("Copied. Paste it into your AI's chat. Nothing starts until you do.", seen["toast"])

    def test_every_kind_of_content_is_drawn_with_its_sentence_and_a_copy_button(self):
        name = example_board.build()["example"]["snapshot"]["clients"][0]["name"]
        page = self.draw("make")
        self.assertIn("Each week is planned on its own, so the four weeks can open in a similar way.", page["html"])
        self.assertEqual(page["open"], ["make"])
        self.assertEqual(sorted(re.findall(r'data-kind-id="(\w+)"', page["html"])), sorted(i["id"] for i in CATALOGUE["items"]))
        said = [html.unescape(re.sub(r"<[^>]+>", "", s)) for s in re.findall(r'<p class="say-line">(.*?)</p>', page["html"])]
        for i in CATALOGUE["items"]:
            self.assertIn(i["prompt"].replace("[brand]", name), said, i["id"])
        d = self.data()                                     # each layout and each other kind of video has a small one, with no box
        self.assertEqual(len(said) + len(d["ideas"]) + len(STYLES["shapes"]) - sum(x["group"] == "shape" for x in d["looks"]), page["html"].count("data-say="))
        self.assertIn('<a href="#plan">See your plan', page["html"])

    def test_with_no_brand_of_their_own_a_sentence_names_no_brand(self):
        snapshot = dict(example_board.build()["example"]["snapshot"], own=False)
        page = self.run_page([], "make", snapshot=snapshot)[0]["html"]
        self.assertIn("For my brand, write a LinkedIn post", page)
        self.assertNotIn(snapshot["clients"][0]["name"], page)

    def test_the_styles_are_drawn_and_every_sample_says_it_is_an_example(self):
        page = self.draw("styles")["html"]
        looks = self.data()["looks"]
        self.assertEqual(page.count('<svg class="shot"'), 2 * len(looks))                # a drawing for each, small at the top and large beside its words
        self.assertEqual(len(re.findall("(?:Read the example script|See the example questions), for a made-up bakery", page)), len(looks) + 1)      # and the blend
        self.assertIn("<h3>Reaction videos</h3>", page)
        for x in STYLES["styles"] + [x for x in looks if x["group"] != "film"] + STYLES["jobs"]:
            self.assertIn(html.escape(x["for"]).replace("&#x27;", "&#39;"), page, x["name"])

    def test_the_videos_tab_is_there_only_when_there_is_a_video(self):
        stop = {"id": "a", "screen": "home", "title": "Home", "text": "", "say": "", "video": ""}
        none = self.draw("videos", [stop])
        self.assertNotIn("#videos", none["html"])
        self.assertEqual(none["open"], ["help"])
        one = self.draw("videos", [dict(stop, video="https://video.example/1")])
        self.assertIn('href="https://video.example/1" target="_blank" rel="noopener noreferrer"', one["html"])
        self.assertEqual(one["open"], ["videos"])

    def test_nothing_on_screen_names_a_file_a_command_or_an_inline_script(self):
        page = self.draw("help", [{"id": "a"}])["html"]
        words = re.sub(r"<[^>]+>", " ", page)
        self.assertNotRegex(words, r"factory\.py|\w+\.(?:json|py|html|md)\b|undefined|\[object")
        self.assertNotRegex(page, r"\son[a-z]+=|<script|\sstyle=")
        self.assertIn("data-tour", page)


if __name__ == "__main__":
    unittest.main(verbosity=2)
