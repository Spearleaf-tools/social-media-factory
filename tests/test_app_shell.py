"""Mission Control's shell: the bar, the welcome, the path on Home, the Plan screen and the guided tour.

    python -m unittest tests.test_app_shell -v

Every brand, topic, script and post here is invented.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from smf import brands
from smf.board_all import door
from smf.board_all import path as PA
from smf.board_all import plan_view as PV
from smf.onboarding_page import summary, whats_next
from smf.posting import overview as O
from smf.studio import topics as T
from tests import example_board
from tests.posting_fakes import CLINIC
from tests.test_mission import BAKERY, MissionCase
from tests.test_one_door import DoorCase, needs_flask
from tests.test_overview import snapshot

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "smf" / "board_all" / "web"
NODE = shutil.which("node")


def web(name):
    return (WEB / name).read_text(encoding="utf-8")


def stops():
    return json.loads((ROOT / "smf" / "board_all" / "tour_stops.json").read_text(encoding="utf-8"))


class TestTheBar(unittest.TestCase):
    def test_plan_is_before_pipeline_help_is_last_and_the_gear_is_beside_the_moon(self):
        page = web("index.html")
        nav = re.search(r'<nav aria-label="Main".*?</nav>', page, re.S).group(0)
        self.assertEqual(re.findall(r'href="#(\w+)"', nav),
                         ["home", "make", "pipeline", "shoot", "calendar", "results", "history", "explore", "help"])
        self.assertRegex(page, r'<a class="gear" id="gear" href="#settings"[^\n]*</a>\n\s*<button class="gear" id="themeBtn"')

    def test_help_and_settings_have_a_place_the_refresh_never_touches(self):
        page = web("index.html")
        inside = re.search(r'<main id="main">.*?</main>', page, re.S).group(0)
        for name in ("help", "settings"):
            self.assertEqual(page.count('id="view-%s"' % name), 1)
            self.assertNotIn("view-" + name, inside)
            self.assertIn('<link rel="stylesheet" href="mc/%s.css">' % name, page)
            self.assertLess(page.index("mc/decide.js"), page.index('src="mc/%s.js"' % name))
        self.assertIn('<div id="view-settings" hidden></div>', page)
        self.assertIn("{help: 'help', make: 'help', styles: 'help', skills: 'help', pillars: 'pillars', videos: 'help', settings: 'settings', explore: 'explore', map: 'explore', 'going-out': 'explore'}", web("app.js"))


class TestThePath(unittest.TestCase):
    def test_every_next_step_the_overview_can_give_has_a_place(self):
        source = Path(O.__file__).read_text(encoding="utf-8")
        codes = set(re.findall(r'(?:finish|ask)\("([a-z-]+)"', source))
        self.assertGreater(len(codes), 10)
        self.assertEqual(codes - set(PA.NEXT) - set(O.PROBLEM_CODES), set())

    def test_a_step_is_only_done_when_all_of_it_is(self):
        rows = PA.rows([{"step": "Brand set up", "state": "done", "detail": ""},
                        {"step": "Posts written", "state": "done", "detail": "8 posts"},
                        {"step": "Script words approved", "state": "waiting on you", "detail": "1 script to read"}])
        self.assertEqual(len(rows), 7)
        self.assertEqual([r["says"] for r in rows[:4]], ["Done", "Not yet", "Waiting on you", "Not yet"])
        self.assertEqual(rows[2]["detail"], "1 script to read")
        again = PA.rows([{"step": s, "state": "done", "detail": "2 posts scheduled"} for s in ("Brand set up", "Scheduled, or saved to post by hand", "Results in")])
        self.assertEqual([(r["says"], r["detail"]) for r in (again[0], again[5], again[6])],
                         [("Done", "2 posts scheduled")] + [("", "2 posts scheduled")] * 2)              # work that repeats is never done
        ready = PA.rows([{"step": "Scheduled, or saved to post by hand", "state": "waiting on you", "detail": "3 posts approved"}])
        self.assertEqual(ready[5]["says"], "You say when")                  # Home's count of what waits leaves these out
        self.assertEqual(PA.rows([]), [])                                       # unreadable: no path, not an empty one

    def test_the_ais_offer_is_left_out_of_the_sentence(self):
        self.assertEqual(PA.next_step("write", "2 topics are approved. Shall I write them?", "Rye Room")["sentence"], "2 topics are approved.")
        self.assertNotIn("shall I", PA.next_step("research", "Research comes first: shall I look at what people ask?", "Rye Room")["sentence"])
        self.assertIsNone(PA.next_step("something-new", "Look at this.", "Rye Room")["step"])


@needs_flask
class TestTheWelcome(MissionCase):
    def test_only_when_there_is_no_brand_but_the_example(self):
        self.assertTrue(self.get("/api/snapshot")["own"])
        with mock.patch.object(self.M, "_look", return_value={"hidden": ["stride-physio"]}):
            self.assertTrue(self.get("/api/snapshot")["own"])                    # a hidden brand is still a brand
        shutil.rmtree(self.clinic.home)
        self.assertEqual([c["key"] for c in self.get("/api/snapshot")["clients"]], [BAKERY])
        self.assertFalse(self.get("/api/snapshot")["own"])
        shutil.rmtree(self.bakery.home)
        self.assertFalse(self.get("/api/snapshot")["own"])
        brands.create("corner-oven", "Corner Oven", CLINIC)
        self.assertTrue(self.get("/api/snapshot")["own"])
        self.assertIn("if (noBrandYet()) return welcome();", web("app.js"))

    def test_home_gets_the_seven_steps_and_one_next_step(self):
        out = self.get("/api/snapshot")
        self.assertEqual(len(out["path"]), 7)
        for card in out["clients"]:
            self.assertEqual(len(card["path"]), 7)
            self.assertTrue(card["next"]["sentence"] and card["next"]["say"])

    def test_an_unlinked_account_is_next_only_once_a_post_for_it_has_a_yes(self):
        def card(**how):
            self.batch(self.bakery, [self.post(self.bakery, "x1", platform="twitter", media=[], text="Rye.", **how)], "x.json")
            self.M._KEPT.clear()
            return next(c for c in self.get("/api/snapshot")["clients"] if c["key"] == BAKERY)
        waits = card(approved=False, status="lint_pass")
        self.assertEqual((waits["next"]["sentence"], waits["next"]["step"], waits["next"]["go"]), ("Film 1 approved script.", 3, "shoot"))
        self.assertNotRegex(json.dumps(waits), r"linked yet")
        ready = card()
        self.assertEqual((ready["next"]["step"], ready["next"]["say"]), (5, PA.ask("link_one", self.bakery.name).replace("[network]", "X")))
        self.assertEqual(ready["next"]["sentence"], "Your X account isn't linked yet, so posts can't go there.")

    def test_what_is_not_booked_is_one_line_with_one_sentence(self):
        row = lambda platform, days=0, nxt=None: {"platform": platform, "days": days, "next": nxt, "until": nxt}
        say = lambda *a: [(x["text"], x["say"]) for x in self.M._booked(*a, "Rye Room")]
        self.assertEqual(say([row("instagram"), row("facebook")], True, "Never checked."),
                         [("Nothing is booked for Instagram or Facebook yet.", PA.ask("post", "Rye Room"))])
        self.assertEqual(say([row("twitter", 0, "2027-01-04"), row("youtube", 1, "2026-12-24"), row("tiktok", 9, "2026-12-24")], False, ""),
                         [("Nothing is booked for X until Jan 4. What is booked for YouTube runs out in 1 day.", "")])
        self.assertEqual(say([row("tiktok", 9, "2026-12-24")], True, "Never checked."), [("Never checked.", PA.ask("stuck", "Rye Room"))])
        self.assertEqual(say([row("tiktok", 9, "2026-12-24")], True, ""), [])

    def test_with_no_task_the_next_step_is_the_first_thing_left_on_the_path(self):
        rows = lambda *states: [{"state": s, "says": "", "detail": d} for s, d in states]
        left = PA.first_task([], rows(("done", ""), ("done", ""), ("not yet", ""), ("waiting on you", "3 posts approved")), "Rye Room")
        self.assertEqual((left["step"], left["sentence"]), (3, "3 posts approved."))
        topics = PA.first_task([], rows(("done", ""), ("waiting on you", "3 chosen, 3 to choose in the chat"), ("not yet", "")), "Rye Room")
        self.assertEqual((topics["step"], topics["say"]), (1, PA.ask("choose", "Rye Room")))
        self.assertEqual(PA.first_task([], rows(*[("done", "")] * 7), "Rye Room")["button"], "See the calendar")
        self.assertEqual(PA.first_task([{"verb": "Check", "n": 1, "what": "finished video · Films"}], [], "Rye Room")["sentence"], "Check 1 finished video.")


@needs_flask
class TestThePlan(MissionCase):
    def topics(self, run, *rows):
        T.save_run(self.bakery, run, [T.new_topic(title, "a question customers ask", topic_id=one, status=status)
                                      for one, title, status in rows])

    def plan(self):
        self.M._KEPT.clear()
        return self.get("/api/plan?client=" + BAKERY)["clients"][0]

    def test_weeks_are_read_from_the_name_and_any_other_run_keeps_its_own(self):
        self.topics("2026-10-week2", ("a", "Rye", "approved"))
        self.topics("2026-10-week1", ("b", "Crust", "proposed"))
        self.topics("holiday loaves", ("c", "Stollen", "approved"), ("d", "Fruit cake", "cut"))
        self.topics("2026-13-week1", ("e", "Buns", "approved"))                  # no such month, so it is only a name
        said = self.plan()
        self.assertEqual([(r["run"], r["week"] and r["week"]["title"]) for r in said["runs"]],
                         [("2026-10-week1", "October 2026, week 1"), ("2026-10-week2", "October 2026, week 2"),
                          ("2026-13-week1", None), ("holiday loaves", None)])
        self.assertEqual([t["title"] for t in said["runs"][3]["topics"]], ["Stollen"])
        self.assertEqual(said["turned_down"], ["Fruit cake"])
        self.assertIn("esc(r.week ? r.week.title : r.run)", web("plan.js"))

    def test_a_plan_that_cannot_be_read_is_named(self):
        self.topics("2026-10-week1", ("a", "Rye", "approved"))
        self.write(self.bakery, ("Studio", "runs", "2026-10-week2", "topics.json"), "{ not json")
        said = self.plan()
        self.assertEqual(len(said["runs"]), 1)
        self.assertIn("2026-10-week2", " ".join(said["could_not_read"]))

    def test_what_came_of_a_topic_is_said_only_when_it_is_certain(self):
        self.batch(self.bakery, [self.post(self.bakery, "r1", text="Rye.", approved=False, status="lint_pass", topic_id="rye")], "rye.json")
        self.topics("2026-10-week1", ("rye", "Rye", "approved"), ("bun", "Buns", "approved"))
        stands = lambda: {t["title"]: t["stand"] and t["stand"]["words"] for r in self.plan()["runs"] for t in r["topics"]}
        self.assertEqual(stands(), {"Rye": "1 post to look over", "Buns": "Ready to write"})
        self.write(self.bakery, ("Output", "batches", "broken.json"), "{ not json")
        self.assertIsNone(stands()["Buns"])                                      # it may be in the file nobody could read
        Path(self.bakery.path("Output", "batches", "broken.json")).unlink()
        self.topics("2026-10-week2", ("rye", "Rye again", "approved"))           # one id, two plans: the batch is for one of them, as the next step counts it
        self.assertEqual((stands()["Rye"], stands()["Rye again"]), ("1 post to look over", "Ready to write"))
        self.batch(self.bakery, [self.post(self.bakery, "r2", text="Rye, once more.", approved=False, status="lint_pass", topic_id="rye")], "2026-10-week2.json")
        self.assertEqual((stands()["Rye"], stands()["Rye again"]), (None, None))    # work for both: the page does not say which is which

    def test_which_weeks_are_the_next_30_days(self):
        today = date(2026, 12, 24)
        look = lambda run: (lambda w: (w["over"], w["soon"]))(PV.week_of(run, today))
        self.assertEqual([look(r) for r in ("2026-12-week1", "2026-12-week4", "2027-01-week3", "2027-02-week1")],
                         [(True, False), (False, True), (False, True), (False, False)])
        self.assertIsNone(PV.week_of("0000-01-week1", today))


@needs_flask
class TestTheTour(MissionCase):
    def test_each_stop_points_at_a_part_the_pages_really_have(self):
        found, pages = stops(), "".join(f.read_text(encoding="utf-8") for f in sorted(WEB.glob("*.js"))) + web("index.html")
        self.assertLessEqual(len(found), 8)
        self.assertEqual(len({s["id"] for s in found}), len(found))
        for s in found:
            self.assertEqual(set(s) - {"open_day"}, {"id", "screen", "early", "at", "title", "text", "video"})
            self.assertTrue(s["title"] and s["text"] and s["at"])
            self.assertEqual(s["video"], "")
            for name in re.findall(r"[.#]([\w-]+)", " ".join(s["at"])):
                self.assertRegex(pages, r'(?:class|id)="[^"]*\b%s\b' % name, s["id"])
        self.assertEqual(self.get("/api/tour")["stops"], found)

    def test_before_there_is_a_brand_it_only_goes_where_there_is_something_to_see(self):
        early = {re.search(r'href="#(\w+)"', a).group(1) for a in re.findall(r"<a [^>]*data-early[^>]*>", web("index.html"))}
        first = [s for s in stops() if s["early"]]
        self.assertGreaterEqual(len(first), 3)
        self.assertLessEqual({s["screen"] for s in first}, early)

    def test_the_example_plan_is_nobodys_and_opening_it_writes_nothing(self):
        before = snapshot(self.tmp.name)
        plan = self.get("/api/tour")["plan"]
        self.assertEqual(snapshot(self.tmp.name), before)
        self.assertEqual([c["client"] for c in plan["clients"]], ["tour-example"])
        for real_name in (BAKERY, "stride-physio", "Loaf 1"):
            self.assertNotIn(real_name, json.dumps(plan))

    def test_every_change_the_page_makes_goes_through_the_one_place_the_tour_stops(self):
        for f in sorted(WEB.glob("*.js")):
            if f.name not in ("decide.js", "settings.js"):                       # Settings has its own switch, set below
                self.assertNotRegex(f.read_text(encoding="utf-8"), r"method:|sendBeacon|XMLHttpRequest", f.name)
        self.assertIn("MCSettings.readOnly(true)", web("tour.js"))
        self.assertIn("MCSettings.readOnly(false)", web("tour.js"))


class TestTheSentences(unittest.TestCase):
    def test_every_sentence_names_the_brand_and_the_page_holds_none_of_its_own(self):
        for name, said in PA.ASKS.items():
            if name not in ("setup", "add_brand", "use_skill_here"):
                self.assertIn("[brand]", said, name)
            self.assertGreater(len(said.split()), 10, name)                      # a few words leave the AI guessing
        pages = "".join(f.read_text(encoding="utf-8") for f in sorted(WEB.glob("*.js")))
        self.assertEqual(re.findall(r"""sayBox\(['"`][^)]*\)""", pages), [])
        self.assertLessEqual(set(re.findall(r"(?:SNAP|data)\.asks\.(\w+)", pages)) | set(re.findall(r"\bask\('(\w+)'", pages)), set(PA.ASKS))
        self.assertLessEqual({say for _step, _go, _button, say in PA.NEXT.values()}, set(PA.ASKS))


# A stand-in page: just enough of a browser for the scripts to load. Whatever is asked of an element, another answers.
STAND_IN = """
const vm = require('vm'), fs = require('fs'), asked = [];
const any = () => new Proxy(function () {}, {get: (t, k) => k === Symbol.toPrimitive ? () => '' : k === Symbol.iterator ? undefined : k in t ? t[k] : (t[k] = any()),
  set: (t, k, v) => { t[k] = v; return true; }, apply: () => any()});
const box = {console, setTimeout: () => 0, clearTimeout() {}, setInterval() {}, clearInterval() {}, URLSearchParams, document: any(), window: any(), location: {pathname: '/', hash: '', search: ''},
  history: any(), navigator: any(), localStorage: {getItem: () => null, setItem() {}}, sessionStorage: any(), matchMedia: () => any(), getComputedStyle: () => any(), DOMParser: function () { return any(); },
  MutationObserver: function () { return any(); }, fetch: (url, how) => { asked.push([url, how && how.method || 'GET']); return new Promise(() => {}); }};
box.document.querySelectorAll = () => []; box.addEventListener = () => {};
vm.createContext(box);
const [dir, last] = process.argv.slice(1);
for (const f of ['app', 'decide', 'calendar', 'move', 'review', 'start', 'plan', 'tour']) vm.runInContext(fs.readFileSync(dir + '/' + f + '.js', 'utf8'), box, {filename: f + '.js'});
vm.runInContext('globalThis.DATA = ' + fs.readFileSync(0, 'utf8'), box);
box.asked = asked;
vm.runInContext(last, box).then(out => console.log(JSON.stringify(out)), e => { console.error(e); process.exit(1); });
"""


@needs_flask
@unittest.skipUnless(NODE, "Node is not on this computer")
class TestThePageItself(MissionCase):
    def page(self, what, data):
        got = subprocess.run([NODE, "-e", STAND_IN, str(WEB), "(async () => { %s })()" % what], input=json.dumps(data),
                             capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(got.returncode, 0, got.stderr[-1500:])
        return json.loads(got.stdout)

    def test_no_change_leaves_the_page_during_the_tour(self):
        said = self.page("""
          TOUR = {stops: DATA.stops, n: 0}; asked.length = 0;
          const tries = [];
          for (const [path, body] of [['api/action', {op: 'approve'}], ['api/edit', {text: 'x'}], ['api/undo', {event: '1'}]])
            tries.push(await api(path, body).then(() => 'answered', e => e.message));
          await load(true);
          return {tries, asked};""", example_board.build())
        self.assertEqual(said["tries"], ["nothing is changed during the tour"] * 3)
        self.assertEqual(said["asked"], [])                                     # nor is their work drawn again under it

    def test_the_light_follows_its_part_when_the_page_is_drawn_again_and_goes_up_to_the_bar(self):
        said = self.page("""
          let top = 400, inBar = false, drawn; const went = [], el = document.body, spot = {style: {}};
          const bar = {contains: () => inBar, offsetHeight: 60}, part = {getBoundingClientRect: () => ({top, height: 40}), scrollIntoView() {}};
          document.querySelector = s => s === '.appbar' ? bar : s === '#tourSpot' ? spot : el; document.querySelectorAll = () => [part];
          MutationObserver = function (f) { drawn = f; return {observe() {}, disconnect() { went.push('off'); }}; };
          window.scrollTo = (x, y) => went.push(y); globalThis.scrollY = 0; globalThis.innerHeight = 900; document.activeElement = {}; render = () => {};
          SNAP = DATA.example.snapshot; fetch = () => Promise.resolve({ok: true, json: () => Promise.resolve({stops: DATA.stops.slice(0, 1)})});
          await startTour(); went.push(spot.style.top); top = 777; drawn(); went.push(spot.style.top); inBar = true; drawn(); endTour();
          return went;""", example_board.build())
        self.assertEqual(said, [300, "394px", 677, "771px", 0, "off", 0])

    def test_the_bubble_and_its_buttons_stay_on_a_narrow_screen(self):
        for width in (390, 820, 1440):
            said = self.page("""
              const pop = {style: {}, offsetWidth: 330, offsetHeight: 200}, spot = {style: {}}, tip = {style: {}}; let went = null;
              const part = {getBoundingClientRect: () => ({left: 1100, right: 1300, top: 200, bottom: 400, height: 200}), scrollIntoView: how => { went = how; }};
              document.documentElement = {clientWidth: %d}; globalThis.innerHeight = 844; globalThis.scrollY = 0;
              document.querySelector = s => ({'#tourPop': pop, '#tourSpot': spot, '#tourTip': tip, '.appbar': {contains: () => false, offsetHeight: 60}})[s]; document.querySelectorAll = () => [part];
              TOUR = {stops: DATA.stops, n: 0}; showPart(part); return [parseFloat(pop.style.left), went.inline];""" % width, example_board.build())
            self.assertGreaterEqual(said[0], 12, width)
            self.assertLessEqual(said[0] + 330, width - 12, width)
            self.assertEqual(said[1], "end")

    def test_it_never_starts_by_itself_and_no_thanks_is_remembered(self):
        said = self.page("""
          SNAP = DATA.example.snapshot; scope = SNAP.clients[0].key; let began = 0; startTour = () => began++;
          const kept = {}; localStorage.getItem = k => kept[k] || null; localStorage.setItem = (k, v) => { kept[k] = v; };
          fetch = () => Promise.resolve({json: () => Promise.resolve(SNAP)}); await load();
          const first = home(); tourDone();
          return {began, first, after: home()};""", example_board.build())
        self.assertEqual(said["began"], 0)
        self.assertIn("data-tour-no", said["first"])
        self.assertNotIn("data-tour-no", said["after"])
        for page in (said["first"], said["after"]):
            self.assertEqual(len(re.findall(r"data-tour(?!-)", page)), 1)

    def test_a_sentence_is_for_the_brand_that_is_open(self):
        said = self.page("""
          SNAP = {...DATA.example.snapshot}; const [one] = SNAP.clients; one.plain = 'Rye & Co'; one.name = 'Rye & Co (example)';
          SNAP.clients = [one, {...one, key: 'other', name: 'Salt', plain: 'Salt'}]; const out = [];
          for (const k of [one.key, 'other', 'all']) { scope = k; out.push(ask('post')); }
          scope = one.key; SNAP.own = false; out.push(ask('post')); return out;""", example_board.build())
        self.assertEqual([s.split(",")[0] for s in said], ["For Rye & Co", "For Salt", "For one of my brands (ask me which)", "For my brand"])

    def test_every_screen_draws_and_the_welcome_without_a_brand(self):
        said = self.page("""
          SNAP = DATA.example.snapshot; scope = SNAP.clients[0].key; const x = DATA.example;
          api = async path => path.startsWith('api/item') ? x.items[new URLSearchParams(path.split('?')[1]).get('id')] : x[/api.(\\w+)/.exec(path)[1]];
          const out = {}, draw = s => s === 'home' ? home() : s === 'pipeline' ? pipeline() : s === 'results' ? results() : SCREENS[s]();
          location.hash = '#plan';
          for (const screen of ['home', 'plan', 'pipeline', 'scripts', 'shoot', 'calendar', 'results', 'history']) {
            draw(screen); for (let i = 0; i < 9; i++) await null;                // it asks for its work, then draws again
            out[screen] = draw(screen);
          }
          SNAP = {...SNAP, own: false, setup_open: false, clients: []}; scope = 'all';
          out.welcome = home(); planData = {clients: []}; planScope = 'all'; out.empty = SCREENS.plan();
          return out;""", example_board.build())
        for screen, html in said.items():
            for wrong in ("undefined", "[object", "NaN", "Loading"):
                self.assertNotIn(wrong, html, screen)
        self.assertIn('id="path"', said["home"])
        self.assertEqual(said["home"].count("You are here"), 1)
        self.assertIn("Why your loaf goes flat overnight", said["scripts"])
        self.assertIn('data-say="For my brand, plan my next 30 days of content', said["empty"])

    def test_a_long_sentence_shows_its_opening_and_copy_gives_all_of_it(self):
        opening = "For Dr. Lee Dental, plan my next 30 days of content, one week at a time."      # the full stop in the name ends nothing
        long = opening + " Then ask me what is coming up & show me a table." * 6
        said = self.page("SNAP = DATA.example.snapshot; scope = SNAP.clients[0].key; return {long: sayBox(DATA.long), short: sayBox(DATA.long.slice(0, 200))};",
                         dict(example_board.build(), long=long))
        line = re.search(r'<p class="say-line">(.*?)</p>', said["long"])[1]
        self.assertEqual(line.split("<span")[0], opening)
        self.assertEqual(html.unescape(re.sub(r"<[^>]+>", "", line)), long)                   # every word is on the page, most of it folded away
        self.assertIn('<span class="say-rest" hidden>', line)
        self.assertIn('data-say="%s"' % long.replace("&", "&amp;"), said["long"])
        self.assertIn("data-say-all", said["long"])
        self.assertNotIn("say-rest", said["short"])
        self.assertNotIn("data-say-all", said["short"])

    def test_home_says_what_waits_once_then_what_is_next_then_the_tasks_then_the_path(self):
        said = self.page("""
          SNAP = DATA.example.snapshot; const c = SNAP.clients[0]; scope = c.key;
          c.tasks.alerts = [{text: 'Nothing is booked for Facebook yet.', say: 'Post the approved ones.'}];
          const out = {count: waitingOnYou([c]), tasks: c.tasks.you.reduce((a, t) => a + t.n, 0), home: home(), pipeline: pipeline()};
          c.tasks.alerts.push({text: "Some files could not be read, so this is not the whole picture", say: 'Find out why.', wrong: true}); out.unsure = home();
          c.next = {...c.next, step: 5, go: '', say: 'Post the approved ones.'}; out.later = home();
          c.tasks.you = []; c.batches = []; out.steps = home(); c.path = c.path.map(r => ({...r, says: 'Done'})); out.none = home();
          return out;""", example_board.build())
        self.assertEqual(said["count"], said["tasks"])                                # one number, however it is reached
        hero, rest = said["home"].split('<div class="wrap">')
        self.assertIn("<em>%d</em> waiting on you" % said["count"], hero)
        self.assertEqual(hero.count("%d" % said["count"]), 1)
        for page in (hero, said["pipeline"]):
            self.assertIn('<p class="sub">2 to film · 1 to approve · 3 to look over', page)
        order = [rest.index(x) for x in ("<b>Next:</b>", "Your tasks", "Nothing is booked for Facebook yet.", 'id="path"', "More about this week")]
        self.assertEqual(order, sorted(order))
        self.assertLess(rest.index("Look over 3 posts"), rest.index("Film 2 approved scripts"))      # what is next is also the first task
        for page in ("home", "later", "none"):
            self.assertEqual(len(re.findall(r'class="btn[^"]*\bink\b', said[page])), 1, page)   # the first task's, or the next step's when no task is left
        self.assertNotIn('class="banner"', rest)                                      # the loud block is only for something wrong
        self.assertIn('data-say="Post the approved ones."', rest)
        self.assertIn('data-say="Find out why."', said["unsure"])
        self.assertEqual(rest.count("3 posts are waiting for you to look over."), 1)
        self.assertLess(said["unsure"].index("not the whole picture"), said["unsure"].index("<b>Next:</b>"))
        self.assertIn("Ready when you ask", rest)                                      # nothing there goes out by itself
        self.assertRegex(rest, r"1 approved by you, ready to post")
        self.assertNotRegex(rest + said["pipeline"], r"without you|Schedule \d|AI schedules")
        self.assertRegex(said["steps"], r"<em>\d steps?</em> waiting on you")           # never "nothing" above a step that waits on them
        self.assertIn("<em>Nothing</em> waiting on you", said["none"])
        self.assertNotIn("Your tasks", said["none"])

    def test_home_says_in_one_line_outside_every_fold_when_a_post_did_not_go_out(self):
        said = self.page("""
          SNAP = DATA.example.snapshot; const c = SNAP.clients[0]; scope = c.key; const out = {none: home()};
          const f = (platform, status, day) => ({client: c.key, platform, status, day, title: 'Rye', brand: ''});
          c.failed = [f('instagram', 'ERROR', '2026-12-03'), f('instagram', 'ERROR', '2026-12-04')]; out.two = home();
          c.failed = [f('instagram', 'ERROR', '2026-12-03'), f('facebook', 'WAITING', '2026-12-03'), f('twitter', 'UNSURE', '2026-12-04')]; out.three = home();
          scope = 'all'; c.name = 'Maple <b>'; out.all = home(); scope = c.key;
          calData = {month: '2026-12', waiting: [], ahead: [], start: '2026-12-01', days: 1, today: '2026-12-01', failed: c.failed, could_not_read: [], posts: [], failed_checked: SNAP.generated}; calFor = scope + '|' + SNAP.generated.slice(0, 15);
          out.calendar = SCREENS.calendar(); delete c.failed; out.older = home();             // an app started before this was built
          return out;""", example_board.build())
        line = lambda page: re.findall(r'<p class="lead" id="failed">.*?</p>', page)
        self.assertEqual((line(said["none"]), line(said["older"])), ([], []))
        self.assertEqual(line(said["two"]), ['<p class="lead" id="failed"><span class="chip or">Didn\'t go out · 2 posts</span> '
                                             'Instagram · error · Dec 3 and Dec 4. <a href="#calendar">See the calendar</a></p>'])
        self.assertIn("Instagram · error · Dec 3; Facebook · waiting for confirmation · Dec 3; and 1 more.", line(said["three"])[0])
        for words in ("Didn't go out · 3 posts", "Instagram · error", "Facebook · waiting for confirmation"):    # the Calendar's own words
            self.assertIn(words, said["calendar"])
        self.assertIn("Maple &lt;b&gt; · Instagram · error", line(said["all"])[0])
        before = said["two"][:said["two"].index('id="failed"')]
        self.assertEqual(before.count("<details"), before.count("</details"))
        self.assertLess(len(before), said["two"].index("<b>Next:</b>"))

    def test_pipelines_black_button_is_for_the_work_that_waits(self):
        said = self.page("""
          SNAP = DATA.example.snapshot; const c = SNAP.clients[0], you = c.tasks.you; scope = c.key;
          const top = () => pipeline().split('</section>')[0], out = [top()];
          c.next.step = 3; out.push(top());
          c.tasks.you = you.filter(t => t.verb === 'Film'); out.push(top());
          c.tasks.you = []; c.batches.forEach(b => b.items.forEach(i => { i.stage = 'posted'; i.flags = []; })); c.batches.forEach(b => { b.stages = {posted: b.items.length}; }); out.push(top());
          return out;""", example_board.build())
        buttons = [re.findall(r'<a class="btn sm (ink)?"[^>]*>([^<]*)</a>', top) for top in said]
        self.assertEqual(buttons, [[("ink", "Look over the posts"), ("", "Plan the shoot"), ("", "Review scripts")],
                                   [("ink", "Plan the shoot"), ("", "Review scripts"), ("", "Look over the posts")],
                                   [("ink", "Plan the shoot")], []])

    def test_the_rest_of_home_is_behind_one_fold(self):
        blocks = ("Where everything is", "This week · what moved", "Ready when you ask", "Feed runway", "Winners ·", "Read from")
        said = self.page("""
          SNAP = DATA.example.snapshot; const c = SNAP.clients[0]; scope = c.key; c.sources = [{name: 'Scripts', path: 'x', ok: true}];
          const closed = home(); folds.add('home'); const open = home();
          c.tasks.others = []; c.week = {scheduled: 0}; c.results.winners = []; c.runway.forEach(r => { r.days = 0; });
          const less = home(); c.items_total = 0; c.sources = [];
          const none = home(); c.sources = [{name: 'Could not read', path: '', ok: false, note: 'week-9.json'}];
          return {closed, open, less, none, bad: home()};""", example_board.build())
        self.assertIn("week-9.json", said["bad"].split("More about this week")[0])
        above, inside = said["closed"].split('<details class="box fold" data-fold="home" >')
        for block in blocks:
            self.assertNotIn(block, above)
            self.assertIn(block, inside)
        self.assertIn('data-fold="home" open>', said["open"])                      # it stays open when the page is drawn again
        self.assertEqual([b for b in blocks if b in said["less"]], [blocks[0], blocks[5]])
        self.assertNotIn("More about this week", said["none"])

    def test_an_empty_screen_says_why_and_gives_one_sentence_to_say(self):
        said = self.page("""
          const none = JSON.parse(JSON.stringify(DATA.example.snapshot)), c = none.clients[0];
          c.batches = []; c.tasks = {you: [], others: [], alerts: []}; c.counts = {}; c.results.posted_total = 0; c.items_total = 0; none.helper = 'Your AI';
          SNAP = none; scope = c.key; histData = []; histFor = scope; calFor = scope + '|' + SNAP.generated.slice(0, 15); calData = {...DATA.example.calendar, posts: []};
          planData = {clients: []}; planScope = scope; planFor = scope + '|' + SNAP.generated;
          const out = {home: home(), pipeline: pipeline(), results: results()};
          for (const s of ['plan', 'scripts', 'shoot', 'calendar', 'history']) out[s] = SCREENS[s]();
          return out;""", example_board.build())
        for screen, html in said.items():
            self.assertEqual(html.count("data-say="), 0 if screen == "home" else 1, screen)          # Home's next step here is a button
            self.assertNotRegex(html, r"\w Your AI", screen)
        self.assertNotIn("Plan the shoot</a>", said["pipeline"])
        self.assertNotIn('class="lanes"', said["pipeline"])

    def test_step_five_opens_review_only_when_there_is_a_post(self):
        said = self.page("""
          SNAP = DATA.example.snapshot; const c = SNAP.clients[0]; scope = c.key; c.path[4].state = 'waiting on you';
          const some = stepsHTML(c); c.batches.forEach(b => { b.items = b.items.filter(i => !i.id.startsWith('post:')); });
          return [some, stepsHTML(c), goTo(c, 'review')];""", example_board.build())
        self.assertEqual([html.count('href="%s"' % said[2]) for html in said[:2]], [1, 0])
        self.assertIn("Check and say yes", said[1])                             # it still says what waits

    def test_history_says_which_post_was_decided_on(self):
        one = {"id": "x", "ts": "2030-01-02T09:00:00Z", "client": BAKERY, "client_name": "Maple", "items": ["Rye <b>"], "titles": ["Rye <b>"],
               "note": "", "can_undo": False, "by": {"kind": "person", "name": ""}}
        rows = [dict(one, op="drop", what="Post on X turned down", note="Not us", undone_at="2030-01-02T10:00:00Z"),
                dict(one, op="undo", what="Post on X: decision undone", note="Undid turning down. Post on X: Rye")]
        html = self.page("SNAP = {clients: []}; scope = 'all'; histData = DATA; histFor = scope; return SCREENS.history();", rows)
        self.assertIn("<b>Post on X turned down: Rye &lt;b&gt;</b>", html)
        self.assertIn('class="n">Not us', html)
        self.assertIn("hrow undone", html)
        self.assertIn("<b>Undid turning down. Post on X: Rye</b>", html)

    def test_a_waiting_label_is_dark_on_orange_and_the_first_stop_has_no_back(self):
        self.assertRegex(web("index.html"), r"\.rvs\.wait\{background:var\(--orange\);color:#1B1714")
        self.assertIn("$('#tourBack').hidden = !n;", web("tour.js"))

    def test_a_day_opens_right_under_itself_and_one_piece_shows_every_networks_caption(self):
        said = self.page("""
          SNAP = DATA.example.snapshot; scope = SNAP.clients[0].key; const cal = DATA.example.calendar, day = cal.today;
          const draw = (posts, open) => { calFor = scope + '|' + SNAP.generated.slice(0, 15); calData = {...cal, posts}; calDay = open; return SCREENS.calendar(); };
          const p = (platform, title, caption, piece = 'rye') => ({client: scope, day, time: day + 'T23:59:00', platform, title, caption, piece, brand: '', status: 'scheduled', says: 'Booked'});
          const some = [p('instagram', 'Rye at seven', 'Rye at seven. #rye'), p('facebook', 'Come by early', 'Come by early for rye.'), p('linkedin', 'Buns', 'B'.repeat(400), 'buns')];
          const odd = ['<i>odd</i>', '<i>odd</i>'].map(n => p(n, 'Rye', 'Rye'));
          return [draw([], null), draw(some, null), draw(some, day), draw([], day), draw(odd, day)];""", example_board.build())
        self.assertNotIn("<i>odd", said[4])
        self.assertIn("Nothing is booked yet", said[0])
        for page in said:
            self.assertEqual(page.count('class="cday '), example_board.build()["example"]["calendar"]["days"])
        self.assertNotIn('class="copen"', said[1])
        self.assertIn("2 networks", said[1])                                      # one piece, not two
        self.assertEqual(said[1].count('<span class="cpost "><b>'), 2)
        after = said[2].split('aria-expanded="true"')[1].split("</button>", 1)[1]
        self.assertTrue(after.startswith('<section class="copen"'), after[:80])
        for words in ("Goes to 2 networks. Each one has its own caption", "Rye at seven. #rye", "Come by early for rye.", "Read all of it", "B" * 400):
            self.assertIn(words, said[2])
        self.assertRegex(said[2], r'data-say="For Maple and Main, show me what is booked for \w+day, \w+ \d+ so I can decide')
        self.assertRegex(said[3], r'data-say="For Maple and Main, put one approved post on the calendar for \w+day, \w+ \d+\.')

    def test_made_up_work_says_so_beside_its_name_on_every_screen(self):
        real = self.get("/api/snapshot")
        said = self.page("""
          fetch = () => Promise.resolve({json: () => Promise.resolve(DATA)}); load.done = true; render = paintSwitch = () => {};
          await load(); const one = {}; scope = 'all';
          const c = SNAP.clients.find(c => c.key === 'maple-and-main'); c.tasks.alerts.push({text: `Some of ${c.plain}'s files could not be read`, say: '', wrong: true}); const all = home();
          for (const c of SNAP.clients) { scope = c.key; one[c.key] = [home(), pipeline(), results(), SCREENS.shoot(), scopeName()]; }
          return {all, one};""", real)
        name = next(c["name"] for c in real["clients"] if c["key"] == BAKERY).replace("&", "&amp;")
        self.assertGreater(said["all"].count(name + " (example)"), 5)
        self.assertNotRegex(said["all"], r"%s(?! \(example\))" % re.escape(name))         # never by itself, whatever it labels
        for page in said["one"][BAKERY]:
            self.assertIn("(example)", page)
        self.assertNotIn("(example)", "".join(said["one"]["stride-physio"]))

    def test_the_plan_leads_with_writing_once_topics_are_chosen(self):
        said = self.page("""
          SNAP = DATA.example.snapshot; scope = planScope = SNAP.clients[0].key; planFor = scope + '|' + SNAP.generated;
          const draw = change => { planData = JSON.parse(JSON.stringify(DATA.example.plan)); planData.clients[0].runs.forEach(r => r.topics.forEach(change)); return SCREENS.plan(); };
          return [draw(t => {}), draw(t => { t.status = 'proposed'; t.stand = null; }), draw(t => { t.status = 'approved'; t.stand = {words: '1 post to look over', go: ''}; })];""",
                         example_board.build())
        sentences = [re.findall(r'data-say="([^"]*)"', page) for page in said]
        plan, write, choose = (PA.ask(k, "Maple and Main").replace("'", "&#39;") for k in ("plan", "write", "choose"))
        self.assertEqual(sentences[0], [write, choose, plan])                        # each said once, and the next plan last
        self.assertEqual(sentences[1], [choose, plan])
        self.assertEqual(sentences[2], [plan])                                       # all of it is made: what is next is the next plan
        self.assertEqual(said[0].count('<span class="chip bare">Choose in the chat<'), 3)      # words, not something to press
        for page in said:
            self.assertEqual(len(re.findall(r'class="btn ink"', page)), 1)
        self.assertNotIn("aiting for your yes", "".join(said))

    def test_step_two_and_the_plan_page_give_the_same_numbers(self):
        """One brand with leftovers in every place they can be: an old week, a far week, a plan by its own name, the ideas kept for later."""
        day = date.today()
        week = lambda days: "%d-%02d-week%d" % ((d := day + timedelta(days=days)).year, d.month, (d.day - 1) // 7 + 1)      # noqa: E731
        topics = lambda run, *said: [T.new_topic("%s %d" % (run, n), "a question customers ask", topic_id="%s-%d" % (run, n), status=s)      # noqa: E731
                                     for n, s in enumerate(said)]
        soon = [(week(7), ("approved", "approved", "proposed")), (week(21), ("approved", "revise", "cut"))]
        left = [(week(-60), ("proposed", "approved")), (week(70), ("proposed",)), ("spring open day", ("proposed", "proposed"))]

        def both():
            self.M._KEPT.clear()
            plan = self.page("SNAP = DATA.snapshot; scope = SNAP.clients.find(c => c.key === '%s').key; planData = DATA.plan; planScope = scope;"
                             "planFor = scope + '|' + SNAP.generated; return SCREENS.plan();" % BAKERY,
                             {"snapshot": self.get("/api/snapshot"), "plan": self.get("/api/plan?client=" + BAKERY)})
            step = next(c for c in self.get("/api/snapshot")["clients"] if c["key"] == BAKERY)["path"][1]
            return step["says"], step["detail"], plan
        for run, said in soon + left:
            T.save_run(self.bakery, run, topics(run, *said))
        T.save_bank(self.bakery, topics("later", "proposed", "proposed"))
        says, detail, plan = both()
        self.assertIn("You have chosen 3. 1 more is yours to choose, in the chat.", plan)
        self.assertEqual((says, detail), ("Waiting on you", "3 chosen, 1 to choose in the chat"))
        T.save_run(self.bakery, soon[0][0], topics(soon[0][0], "approved", "approved", "approved"))
        says, detail, plan = both()
        self.assertIn("You have chosen 4.</p>", plan)                               # only leftovers are unchosen now
        self.assertEqual((says, detail), ("Done", "4 topics chosen"))

    def test_the_first_screen_does_one_job(self):
        said = self.page("""
          SNAP = {...DATA.example.snapshot, own: false, setup_open: false, clients: []}; scope = 'all';
          const before = home(); SNAP.setup_open = true;
          return [before, home()];""", example_board.build())
        for page, buttons in zip(said, (3, 2)):                    # the sentence to copy brings its own "Show all of it"
            self.assertEqual(len(re.findall(r'class="btn[^"]*\bink\b', page)), 1)
            self.assertEqual(len(re.findall(r'class="(?:btn|linkbtn|stage|task)', page)), buttons)    # it, and the quiet link to the tour
            self.assertIn("Nothing goes out until you say yes.", page)
            self.assertEqual(page.count('<li class="on">Set up your brand</li>'), 1)
        self.assertEqual(re.findall(r'data-say="([^"]*)"', said[0]), [PA.ASKS["setup"]])
        self.assertIn('class="btn ink" href="onboarding"', said[1])


@needs_flask
class TestTheWayIn(DoorCase):
    def test_step_one_opens_the_onboarding_that_is_open_and_goes_home_when_none_is(self):
        status, _body, heads = self.ask("GET", "/onboarding")
        self.assertEqual((status, heads["Location"]), (302, "/"))
        session, runner, _out = self.onboard()
        status, body, heads = self.ask("GET", "/onboarding")
        self.assertEqual((status, heads["Location"]), (302, "/setup/%s/" % session["code"]))
        status, body, _heads = self.ask("GET", "/api/snapshot")
        self.assertTrue(json.loads(body)["setup_open"])
        self.assertNotIn(session["code"], body)                                 # its private code stays out of the page
        self.end(runner)
        self.assertFalse(json.loads(self.ask("GET", "/api/snapshot")[1])["setup_open"])

    def test_the_summary_and_what_can_i_create_lead_to_review_once_there_are_posts(self):
        summary.build(self.bakery, ready={})
        pages = lambda: [self.ask("GET", "/summary/maple-and-main/" + name)[1] for name in ("", whats_next.MENU_NAME)]
        offers = lambda: [page.count('<a href="/b/maple-and-main/">Review posts</a>') for page in pages()]
        self.assertEqual(offers(), [0, 0])
        self.assertNotIn("/b/maple-and-main/", "".join(pages()))
        path = self.batch(self.bakery, [])
        self.assertEqual(offers(), [0, 0])                                      # a batch with nothing in it is not a post
        Path(path).write_text("{ broken", encoding="utf-8")
        self.assertEqual(offers(), [0, 0])
        self.batch(self.bakery, [self.post(self.bakery, "p1")])
        self.assertEqual(offers(), [1, 1])                                      # approved or not: there is something to read

    def test_review_with_no_posts_is_a_page_of_the_app_in_light_and_dark(self):
        from smf.studio.review import server as review
        brands.create("corner-oven", "Corner <b>Oven</b>", CLINIC)              # a brand just set up
        self.batch(brands.load("stride-physio"), [])                             # and one whose only batch is empty
        for brand, whole in ((BAKERY, "Maple &amp; Main Bakery"), ("corner-oven", "Corner &lt;b&gt;Oven&lt;/b&gt;"),
                             ("stride-physio", brands.load("stride-physio").name)):
            status, page, heads = self.ask("GET", "/b/%s/" % brand)
            self.assertEqual((status, heads["X-Content-Type-Options"]), (200, "nosniff"), brand)
            self.assertIn("Nothing to review <em>yet</em>", page)
            self.assertIn("<p>" + whole, page)
            self.assertIn(whats_next._copy(whats_next.FIRST_REQUEST.format(brand=html.unescape(whole))), page)   # the summary's own sentence and button
            self.assertIn('<div class="ask long"><p class="line">Help me get started with %s by making my first social post. ' % whole, page)
            self.assertIn('<a class="menu" href="/?client=%s#home">Home</a>' % brand, page)
            self.assertIn('href="/#pipeline" aria-current="page"', page)            # the same bar as with posts
            # Light is the shared stylesheet; dark is its other half, switched on before anything is drawn.
            self.assertIn('<link rel="stylesheet" href="/mc/app.css"><script id="theme">%s</script>' % door.THEME, page)
            scripts = re.findall(r"<script\b[^>]*>(.*?)</script>", page, re.S)
            self.assertEqual(scripts, [door.THEME, whats_next.SCRIPT])
            self.assertEqual(heads["Content-Security-Policy"], review.allow(*scripts))
            self.assertFalse(json.loads(self.ask("GET", "/b/%s/api/board" % brand)[1])["review_open"])      # nor does its board offer it
        self.assertEqual(self.ask("GET", "/mc/app.css")[0], 200)

    def test_posts_that_cannot_be_opened_are_never_called_nothing_to_review(self):
        Path(self.batch(self.bakery, [])).write_text("{ broken", encoding="utf-8")
        status, page, _heads = self.ask("GET", "/b/maple-and-main/")
        self.assertEqual(status, 400)
        self.assertIn("is damaged and cannot be read", page)
        self.assertNotIn("Nothing to review", page)
        self.assertNotIn("no posts yet", page)
        self.assertIn('<script id="theme">', page)
        self.assertIn('class="appbar"', page)
        self.batch(self.bakery, [], name="week-2.json")                         # nor when an empty batch lies beside it
        self.assertNotIn("no posts yet", self.ask("GET", "/b/maple-and-main/")[1])

    def test_a_brand_that_is_not_there_is_refused_in_the_apps_look(self):
        status, page, heads = self.ask("GET", "/b/no-such/")
        self.assertEqual(status, 404)
        self.assertIn("not here any more", page)
        self.assertIn('class="appbar"', page)
        self.assertIn('href="/mc/app.css"', page)
        self.assertNotIn("<script", page)
        self.assertIn("script-src 'none'", heads["Content-Security-Policy"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
