"""What a new person is told once set-up has finished: every screen agrees that their brand is set up.

    python -m unittest tests.test_first_run -v

The brand is invented and lives in a temporary folder; no browser opens and nothing is sent.
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from smf.board_all import path as PA
from smf.onboarding_page import session as S, to_brand
from tests.test_onboarding import FULL, BrandCase, PageCase, needs_flask
from tests.test_onboarding_plain_ending import run_page

ROOT = Path(__file__).resolve().parent.parent
YES = {"status": "confirmed", "source": "typed"}
# The five short steps with nothing optional answered: no voice sample, and "What's your business?" left empty.
REQUIRED = {"name": FULL["name"], "what_you_do": FULL["what_you_do"], "audience": dict(YES, value="Club runners with knee pain."),
            "ladder": [dict(YES, rung="main", name="First visit")], "identities": FULL["identities"][1:], "voice_samples": [],
            "goal": dict(YES, value="leads"), "platforms": dict(YES, by_speaker={"company": ["linkedin"]}), "make": FULL["make"]}
OFFER = "you can add any time: say \u201cmake my brand better\u201d"
EMPTY = {"pipeline": "pipeline()", "final": "SCREENS.final()", "results": "results()",
         "history": "histFor = scope; histData = []; SCREENS.history()"}


@needs_flask
class TestABrandThatFinishedSetUp(BrandCase):
    def setUp(self):
        super().setUp()
        from smf.board_all import mission, server
        look = mock.patch.object(mission, "LOOK", os.path.join(self.tmp.name, "mission-control.json"))
        look.start()
        self.addCleanup(look.stop)
        self.mission_control = server.create_app().test_client()

    def snapshot(self):
        return self.mission_control.get("/api/snapshot").get_json()

    def drawn(self, snapshot, run):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node isn't installed here")
        given = {"web": str(ROOT / "smf" / "board_all" / "web"), "hash": "#home", "steps": [], "run": run, "answers": {"api/snapshot": snapshot}}
        out = subprocess.run([node, str(ROOT / "tests" / "mini_page.js")], input=json.dumps(given),
                             capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr[-1500:])
        return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", json.loads(out.stdout)[0])).split())      # a long sentence to say is in two pieces

    def test_only_the_required_answers_is_set_up_everywhere(self):
        self.build_brand(REQUIRED)
        snap = self.snapshot()
        [brand] = snap["clients"]
        self.assertEqual((brand["path"][0]["state"], brand["path"][0]["detail"]), ("done", "2 optional answers " + OFFER))
        self.assertEqual((brand["next"]["step"], brand["next"]["say"]), (1, PA.ask("plan", brand["name"])))
        home = self.drawn(snap, "home()")
        self.assertIn("2 optional answers " + OFFER, home)
        self.assertIn("Your brand is set up. Next, you choose what to talk about.", home)
        for screen, run in dict(EMPTY, home="home()").items():
            words = self.drawn(snap, run)
            self.assertIn(PA.ask("plan", brand["name"]), words, screen)
            self.assertNotIn(PA.ASKS["setup"], words, screen)
            self.assertNotRegex(words, r"still to fill in|not fully set up", screen)

    def test_a_brand_with_a_needed_answer_missing_still_is_not(self):
        for key in ("what_you_do", "audience"):
            b, _ = self.build_brand({k: v for k, v in REQUIRED.items() if k != key})
            [brand] = self.snapshot()["clients"]
            self.assertEqual((brand["path"][0]["state"], brand["path"][0]["detail"]), ("not yet", "1 answer still to fill in"))
            self.assertEqual(brand["next"]["say"], PA.ask("finish_setup", brand["name"]))
            shutil.rmtree(b.home)

    def test_nothing_is_offered_when_every_answer_is_in(self):
        self.build_brand(dict(REQUIRED, business_start=dict(YES, what="Physio for runners"), voice=dict(YES, register="Warm and plain.")))
        self.assertEqual(self.snapshot()["clients"][0]["path"][0]["detail"], "")

    def test_the_industry_is_their_own_answer_and_never_a_guess(self):
        b, _ = self.build_brand(dict(REQUIRED, business_start=dict(YES, what=" Physio for runners ")))
        self.assertEqual(b.data["business"]["industry"], "Physio for runners")
        for start in (dict(YES, where="Duluth"), {"what": "Physio", "status": "unconfirmed", "source": "draft"}):
            self.assertNotIn("industry", to_brand.build(self.intake(dict(REQUIRED, business_start=start)))[1].get("business", {}))


# The page's own code, on the stand-in page of mini_page.js: `draw(field)` puts one question on it, as the page draws it.
DRAW = """
  Object.defineProperty(document.body, "innerHTML", {set(v) { console.error(v); process.exit(1); }});       // "could not load"
  const mini = fs.readFileSync(%s, "utf8");
  const El = eval(mini.slice(mini.indexOf("const VOID"), mini.indexOf("const doc =")) + "; El");
  Object.defineProperty(El.prototype, "type", {get() { return this.at.type || ""; }});
  El.prototype.dispatchEvent = () => {};
  El.prototype.removeAttribute = function (k) { delete this.at[k]; };
  const V2 = window.V2, doc = new El("#document");
  document.querySelector = (s) => doc.querySelector(s);
  document.getElementById = (id) => doc.all().find((e) => e.id === id) || null;
  const draw = (field) => { doc.innerHTML = '<div data-field="' + field.id + '">' + V2.fieldHTML(field) + "</div>"; };
  const boxes = () => doc.querySelectorAll("input[id], textarea[id]");
""" % json.dumps(str(ROOT / "tests" / "mini_page.js"))


@needs_flask
class TestWhatIsTypedIsKept(PageCase):
    def test_a_writing_sample_is_kept_before_confirm_and_after(self):
        from smf.onboarding_page import server
        session = S.new_session(8652, S.blank_intake(), layout="steps")
        client = server.create_app(session["code"]).test_client()
        post = lambda path, sent: client.post("/%s/api/%s" % (session["code"], path), json=sent)       # noqa: E731
        words = "Rest is training too. Honestly, take the day."
        sent = run_page(self, S.load_intake(session), DRAW + """
          const f = V2.fieldById("voice_samples"); draw(f);
          boxes()[0].value = %s; f._dirty = true; V2.keep(f);
          setTimeout(() => done(posts), 50);""" % json.dumps(words))
        self.assertEqual([path for path, _ in sent], ["typing"])
        self.assertEqual(post("typing", sent[0][1]).status_code, 200)
        self.assertNotIn("voice_samples", S.load_intake(session)["answers"])             # kept, and not yet an answer
        again = run_page(self, S.load_intake(session), DRAW + """
          const f = V2.fieldById("voice_samples"); draw(f); V2.bringBack(f); done(boxes()[0].value);""")
        self.assertEqual(again, words)
        self.assertEqual(post("answer", {"key": "voice_samples", "answer": [
            dict(YES, text=words, verbatim=True, origin="person")]}).status_code, 200)
        self.assertEqual(post("typing", {"field": "voice_samples", "snap": None, "rev": 2}).status_code, 200)
        self.assertEqual(S.load_intake(session)["answers"]["voice_samples"][0]["text"], words)

    def test_who_speaks_comes_back_with_each_name_in_its_box(self):
        from smf.onboarding_page import server
        session = S.new_session(8652, S.blank_intake(), layout="steps")
        client = server.create_app(session["code"]).test_client()
        post = lambda path, sent: self.assertEqual(client.post("/%s/api/%s" % (session["code"], path), json=sent).status_code, 200)     # noqa: E731
        # `come` is what both layouts do on showing a question; `left` is what the person sees there.
        page = lambda body: run_page(self, S.load_intake(session), DRAW + """
          document.querySelectorAll = (s) => doc.querySelectorAll(s);
          El.prototype.dispatchEvent = function (e) { if (e.type === "input" && this.oninput) { this.oninput(); } };
          const f = V2.fieldById("identities"), come = () => { draw(f); V2.wire(f); V2.bringBack(f); };
          const tap = (k) => doc.querySelector('[data-val="' + k + '"]').onclick();
          const type = (k, v) => { document.getElementById("f-identities-" + k).value = v; f._dirty = true; };
          const left = () => ({chosen: doc.querySelectorAll("[aria-pressed=true]").map((b) => b.getAttribute("data-val")),
            typed: Object.fromEntries(boxes().filter((b) => b.value).map((b) => [b.id.slice(13), b.value])),
            spelled: doc.querySelectorAll(".spelled").map((p) => p.textContent)});
          come();""" + body)                                                                    # noqa: E731
        both = {"chosen": ["person", "company"], "typed": {"person-name": "Mara Voss", "person-role": "Head physio", "company-name": "Stride"},
                "spelled": ["Spelled: M-A-R-A  V-O-S-S", "Spelled: S-T-R-I-D-E"]}
        back, sent = page("""
          tap("person"); tap("company"); type("person-name", "Mara Voss"); type("person-role", "Head physio"); type("company-name", "Stride");
          V2.keep(f); come(); const back = left();                                              // another step, and back
          V2.save(f, "confirmed").then(() => done([back, posts]));""")
        self.assertEqual(back, both)
        self.assertEqual([path for path, _ in sent[:2]], ["typing", "answer"])                  # and Confirm takes the names
        self.assertEqual([p["name"] for p in sent[1][1]["answer"]], ["Mara Voss", "Stride"])
        post("typing", sent[0][1])
        self.assertEqual(page("done(left());"), both)                                           # the page reloaded, not confirmed yet
        post("answer", sent[1][1])
        post("typing", {"field": "identities", "snap": None, "rev": 2})
        self.assertEqual(page("done(left());"), both)                                           # and once it was saved
        self.assertEqual(page("""tap("company"); f._dirty = true; V2.keep(f); come(); done(left());"""),        # one taken off again
                         {"chosen": ["person"], "typed": {"person-name": "Mara Voss", "person-role": "Head physio"}, "spelled": both["spelled"][:1]})

    def test_typing_on_any_question_fits_the_check(self):
        sent = run_page(self, S.blank_intake(), DRAW + """
          const all = [...V2.fields().core, ...V2.fields().deep, ...V2.fields().extra];
          all.forEach((f) => { draw(f); boxes().forEach((b) => { if (b.type !== "checkbox") { b.value = "Plain words"; } }); f._dirty = true; V2.keep(f); });
          setTimeout(() => done(posts.map((p) => p[1])), 200);""")
        self.assertGreater(len(sent), 30)
        self.assertEqual({s["field"]: S.typing_problems(s["field"], s["snap"]) for s in sent}, {s["field"]: "" for s in sent})

    def test_a_box_the_page_never_makes_is_still_refused(self):
        row = {"id": "", "hidden": False, "inputs": {"text": "Rest."}, "pressed": {}, "marks": {"source": "typed"}}
        snap = lambda r: {"inputs": {}, "pressed": {}, "lists": {"f-voice_samples-items": {"rows": [r], "removed": ""}}}      # noqa: E731
        self.assertEqual(S.typing_problems("voice_samples", snap(row)), "")
        for name in ("f-voice_samples-s0", "s0", "text ", "Text", "a b", "<b>", ""):
            self.assertIn("shape", S.typing_problems("voice_samples", snap(dict(row, inputs={name: "Rest."}))), name)


# One whole page as a browser would run it, reopened after Finish. `sessions` is what the server says, one after the other; the
# page asks again only when its own timer does. Back come its words each time, whether it is still asking, and what it posted.
REOPEN = """
const fs = require("fs"), vm = require("vm"), given = JSON.parse(fs.readFileSync(0, "utf8"));
const mini = fs.readFileSync(given.mini, "utf8");
const {El, parse} = vm.runInThisContext("(() => {" + mini.slice(mini.indexOf("const VOID"), mini.indexOf("const doc =")) + "; return {El, parse}; })()");
const set = (name, how) => Object.defineProperty(El.prototype, name, how);
set("type", {get() { return this.at.type || ""; }});
set("onclick", {get() { return this.press; }, set(f) { this.press = f; }});
Object.assign(El.prototype, {removeAttribute(k) { delete this.at[k]; }, dispatchEvent() {}, appendChild(e) { this.append(e); }, scrollIntoView() {}});
set("style", {get() { return {setProperty() {}, removeProperty() {}}; }, set() {}});
const doc = new El("#document"), ticks = [], posts = [];
parse(given.html, doc);
doc.documentElement = doc.querySelector("html"); doc.body = doc.querySelector("body");
doc.getElementById = (id) => doc.all().find((e) => e.id === id) || null;
doc.createElement = (tag) => new El(tag);
let now = given.sessions.shift();
const answers = {session: () => now, fields: () => given.fields, questions: () => given.questions, packs: () => ({packs: []}), voice: () => ({})};
const page = {console, document: doc, setTimeout, clearTimeout, setInterval: (f) => ticks.push(f), clearInterval: (n) => { ticks[n - 1] = null; },
  Event, location: {pathname: "/code/", hash: "", search: ""}, navigator: {}, addEventListener() {}, scrollTo() {}, matchMedia: () => ({matches: false, addEventListener() {}}),
  localStorage: {getItem: () => null, setItem() {}, removeItem() {}}, history: {replaceState() {}},
  fetch: async (url, o) => { const p = url.split("/api/")[1];
    if (o && o.method === "POST") { posts.push([p, JSON.parse(o.body)]); now = Object.assign({}, now, given.after || {}); }
    const body = (answers[p] || answers.session)(); return {ok: true, status: 200, json: async () => body}; }};
page.window = page;
vm.createContext(page);
const settle = () => new Promise((go) => setTimeout(go, 20));
const words = () => doc.querySelector("body").kids.filter((k) => k.tag !== "script").map((k) => k.textContent || "").join(" ");
(async () => {
  given.scripts.forEach((s) => vm.runInContext(s, page));
  await settle();
  const look = () => ({words: words(), asking: ticks.some(Boolean), ids: doc.all().map((e) => e.id).filter(Boolean),
    values: Object.fromEntries(doc.all().filter((e) => e.id && e.tag === "input").map((e) => [e.id, e.value]))}), seen = [look()];
  while (given.sessions.length) { now = given.sessions.shift(); ticks.filter(Boolean).forEach((f) => f()); await settle(); seen.push(look()); }
  for (const p of [].concat(given.press || [])) { (doc.getElementById(p) || doc.querySelector(p)).onclick(); await settle(); seen.push(look()); }
  process.stdout.write(JSON.stringify({seen, posts}), () => process.exit(0));
})().catch((e) => { console.error(e); process.exit(1); });
"""


LAYOUTS = ("steps", "one-page", None)                                # None is the first page made, "classic"


@needs_flask
class TestTheEndingFollows(PageCase):
    SAY = {"first": "Write the first post for stride-physio.", "month": "Plan the next 30 days for stride-physio."}

    def reopened(self, layout, sessions, **given):
        from smf.onboarding_page import server
        node = shutil.which("node")
        if not node:
            self.skipTest("Node isn't installed here")
        served = server.page_html(layout)                                # the page as it is served
        intake = dict(S.blank_intake(), answers={"name": FULL["name"]}, state="complete")
        base = server.view({"layout": layout}, intake)
        given = dict({"html": served, "scripts": re.findall(r"<script[^>]*>(.*?)</script>", served, re.S),
                      "mini": str(ROOT / "tests" / "mini_page.js"), "fields": S.fields(), "questions": {"questions": S.questions()},
                      "sessions": [dict(base, **s) for s in sessions]}, **given)
        out = subprocess.run([node, "-e", REOPEN], input=json.dumps(given), capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr[-1500:])
        return json.loads(out.stdout)

    def test_opening_a_new_brands_page_says_the_browsers_time_zone_once(self):
        for layout in LAYOUTS:
            for session, posts in (({"state": "in_progress"}, [["clock", {"timezone": "America/Denver"}]]),
                                   ({"state": "in_progress", "reopened": True}, []), ({"handoff": "building"}, [])):
                with self.subTest((layout, session)), mock.patch.dict(os.environ, {"TZ": "America/Denver"}):
                    self.assertEqual(self.reopened(layout, [session])["posts"], posts)

    def test_a_reload_puts_the_speakers_name_back_in_its_box_in_both_layouts(self):
        who = {"inputs": {"f-identities-company-name": "Stride", "f-identities-company-handle": ""},
               "pressed": {"f-identities-kinds": ["company"]}, "lists": {}, "dirty": True}
        self.assertEqual(S.typing_problems("identities", who), "")
        before = dict({k: v for k, v in FULL.items() if k != "identities"}, ladder=[{"rung": "main", "status": "skipped"}])
        for layout in ("steps", "one-page"):
            with self.subTest(layout):
                page = self.reopened(layout, [{"state": "in_progress", "reopened": True, "answers": before,
                                               "typing": {"identities": who}}], press="start")["seen"][-1]
                self.assertEqual(page["values"].get("f-identities-company-name"), "Stride")

    def result(self, ok, message, **more):
        return dict({"handoff": "finished", "result": {"ok": ok, "message": message, "brand": "stride-physio", "say": self.SAY}}, **more)

    def test_not_ready_becomes_ready_without_a_reload(self):
        for layout in LAYOUTS:
            with self.subTest(layout):
                seen = self.reopened(layout, [{"handoff": "building"}, self.result(False, "One answer needs another look."),
                                              self.result(True, "Your brand is ready.")])["seen"]
                self.assertIn("One answer needs another look.", seen[1]["words"])
                self.assertNotIn("Your brand is ready.", seen[1]["words"])
                self.assertIn("Your brand is ready.", seen[2]["words"])
                self.assertNotIn("isn\u2019t ready yet", seen[2]["words"])
                self.assertNotIn("One answer needs another look.", seen[2]["words"])
                self.assertEqual([s["asking"] for s in seen], [True, True, False])

    def test_the_chosen_sentence_and_its_copy_are_there_on_reopening(self):
        for layout in ("steps", "one-page"):
            for button, choice, sentence in (("close-plan", "plan", self.SAY["month"]), ("close-first", "first-post", self.SAY["first"])):
                with self.subTest((layout, choice)):
                    pressed = self.reopened(layout, [self.result(True, "Your brand is ready.")], press=button, after={"closing": choice})
                    self.assertEqual(pressed["posts"], [["closing", {"choice": choice}]])
                    again = self.reopened(layout, [self.result(True, "Your brand is ready.", closing=choice)])
                    for page in (pressed["seen"][-1], again["seen"][-1]):
                        self.assertIn(sentence, page["words"])
                        self.assertIn("close-copy", page["ids"])
                        self.assertNotIn("All done", page["words"])
            done = self.reopened(layout, [self.result(True, "Your brand is ready.", closing="done")])["seen"][-1]
            self.assertIn("All done. You can close this page.", done["words"])
            self.assertNotIn("close-copy", done["ids"])


if __name__ == "__main__":
    unittest.main()
