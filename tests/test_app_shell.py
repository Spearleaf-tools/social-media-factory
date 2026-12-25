"""Mission Control's shell: the bar, the welcome, the path on Home, the Plan screen and the guided tour.

    python -m unittest tests.test_app_shell -v

Every brand, topic, script and post here is invented.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from smf import brands
from smf.board_all import path as PA
from smf.board_all import plan_view as PV
from smf.onboarding_page import summary, whats_next
from smf.posting import overview as O
from smf.studio import topics as T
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
                         ["home", "plan", "pipeline", "shoot", "calendar", "results", "history", "help"])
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
        self.assertIn("{help: 'help', make: 'help', styles: 'help', videos: 'help', settings: 'settings'}", web("app.js"))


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
        self.assertEqual(PA.next_step("write", "2 topics are approved. Shall I write them?")["sentence"], "2 topics are approved.")
        self.assertNotIn("shall I", PA.next_step("research", "Research comes first: shall I look at what people ask?")["sentence"])
        self.assertIsNone(PA.next_step("something-new", "Look at this.")["step"])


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
        self.assertEqual((ready["next"]["step"], ready["next"]["say"]), (5, "Help me link my X account."))
        self.assertEqual(ready["next"]["sentence"], "Your X account isn't linked yet, so posts can't go there.")

    def test_what_is_not_booked_is_one_line_with_one_sentence(self):
        row = lambda platform, days=0, nxt=None: {"platform": platform, "days": days, "next": nxt, "until": nxt}
        say = lambda *a: [(x["text"], x["say"]) for x in self.M._booked(*a)]
        self.assertEqual(say([row("instagram"), row("facebook")], True, "Never checked."),
                         [("Nothing is booked for Instagram or Facebook yet.", "Post the approved ones.")])
        self.assertEqual(say([row("twitter", 0, "2027-01-04"), row("youtube", 1, "2026-12-24"), row("tiktok", 9, "2026-12-24")], False, ""),
                         [("Nothing is booked for X until Jan 4. What is booked for YouTube runs out in 1 day.", "")])
        self.assertEqual(say([row("tiktok", 9, "2026-12-24")], True, "Never checked."), [("Never checked.", "Is anything stuck?")])
        self.assertEqual(say([row("tiktok", 9, "2026-12-24")], True, ""), [])

    def test_with_no_task_the_next_step_is_the_first_thing_left_on_the_path(self):
        rows = lambda *states: [{"state": s, "says": "", "detail": d} for s, d in states]
        left = PA.first_task([], rows(("done", ""), ("done", ""), ("not yet", ""), ("waiting on you", "3 posts approved")))
        self.assertEqual((left["step"], left["sentence"]), (3, "3 posts approved."))
        topics = PA.first_task([], rows(("done", ""), ("waiting on you", "3 chosen, 3 to choose in the chat"), ("not yet", "")))
        self.assertEqual((topics["step"], topics["say"]), (1, "Show me the topics that need my yes."))
        self.assertEqual(PA.first_task([], rows(*[("done", "")] * 7))["button"], "See the calendar")
        self.assertEqual(PA.first_task([{"verb": "Check", "n": 1, "what": "finished video · Films"}], [])["sentence"], "Check 1 finished video.")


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
        self.topics("2026-10-week2", ("rye", "Rye again", "approved"))           # one id, two plans: nobody can say which
        self.assertIsNone(stands()["Rye"])

    def test_which_weeks_are_the_next_30_days(self):
        today = date(2026, 12, 24)
        look = lambda run: (lambda w: (w["over"], w["soon"]))(PV.week_of(run, today))
        self.assertEqual([look(r) for r in ("2026-12-week1", "2026-12-week4", "2027-01-week3", "2027-02-week1")],
                         [(True, False), (False, True), (False, True), (False, False)])
        self.assertIsNone(PV.week_of("0000-01-week1", today))


@needs_flask
class TestTheTour(MissionCase):
    def test_the_stops_file_has_the_agreed_shape_and_the_page_knows_every_screen(self):
        found, script = stops(), web("tour.js")
        self.assertLessEqual(len(found), 10)
        self.assertIn("plan", [s["screen"] for s in found])
        self.assertEqual(len({s["id"] for s in found}), len(found))
        places = re.search(r"const TOUR_AT = \{(.*?)\};", script, re.S).group(1)
        for s in found:
            self.assertEqual(set(s), {"id", "screen", "title", "text", "say", "video"})
            self.assertTrue(s["title"] and s["text"])
            self.assertEqual(s["video"], "")
            self.assertRegex(places, r"\b%s: '" % s["screen"])
        self.assertEqual(self.get("/api/tour")["stops"], found)
        with mock.patch("smf.board_all.tour.stops", return_value=found[:2]):
            self.assertEqual(len(self.get("/api/tour")["stops"]), 2)             # the file decides, not the page

    def test_opening_it_writes_nothing_and_real_counts_do_not_change(self):
        before, real = snapshot(self.tmp.name), self.get("/api/snapshot?refresh=1")
        example = self.get("/api/tour")["example"]
        self.assertEqual(snapshot(self.tmp.name), before)
        after = self.get("/api/snapshot?refresh=1")
        for out in (real, after):
            out.pop("generated")
        self.assertEqual([(c["key"], c["counts"]) for c in after["clients"]], [(c["key"], c["counts"]) for c in real["clients"]])
        self.assertNotIn("tour-example", json.dumps(after))
        self.assertEqual([c["key"] for c in example["snapshot"]["clients"]], ["tour-example"])
        self.assertEqual(example["snapshot"]["unread"], [])
        for real_name in (BAKERY, "stride-physio", "Loaf 1"):
            self.assertNotIn(real_name, json.dumps(example))

    def test_the_server_refuses_a_change_to_the_example_as_well(self):
        before = snapshot(self.tmp.name)
        one = next(iter(self.get("/api/tour")["example"]["items"]))
        self.press("approve", [one], status=404, client="tour-example")
        for url, body in (("/api/edit", {"client": "tour-example", "id": one, "text": "x"}),
                          ("/api/undo", {"client": "tour-example", "event": "example-0"})):
            self.assertEqual(self.client.post(url, json=body).status_code, 404, url)
        self.assertEqual(snapshot(self.tmp.name), before)

    def test_every_change_the_page_makes_goes_through_the_one_place_the_tour_stops(self):
        for f in sorted(WEB.glob("*.js")):
            if f.name not in ("decide.js", "settings.js"):                       # Settings has its own switch, set below
                self.assertNotRegex(f.read_text(encoding="utf-8"), r"method:|sendBeacon|XMLHttpRequest", f.name)
        self.assertIn("MCSettings.readOnly(true)", web("tour.js"))
        self.assertIn("MCSettings.readOnly(false)", web("tour.js"))


# A stand-in page: just enough of a browser for the scripts to load. Whatever is asked of an element, another answers.
STAND_IN = """
const vm = require('vm'), fs = require('fs'), asked = [];
const any = () => new Proxy(function () {}, {get: (t, k) => k === Symbol.toPrimitive ? () => '' : k === Symbol.iterator ? undefined : k in t ? t[k] : (t[k] = any()),
  set: (t, k, v) => { t[k] = v; return true; }, apply: () => any()});
const box = {console, setTimeout: () => 0, clearTimeout() {}, setInterval() {}, URLSearchParams, document: any(), window: any(), location: {pathname: '/', hash: '', search: ''},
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

    def test_nothing_leaves_the_page_during_the_tour(self):
        said = self.page("""
          TOUR = {...DATA, n: 0}; asked.length = 0;
          const tries = [];
          for (const [path, body] of [['api/action', {op: 'approve'}], ['api/edit', {text: 'x'}], ['api/undo', {event: '1'}], ['api/version']])
            tries.push(await api(path, body).then(() => 'answered', e => e.message));
          await load(true);
          const plan = await api('api/plan?client=tour-example');
          return {tries, asked, plan: plan.clients[0].runs.length};""", self.get("/api/tour"))
        self.assertEqual(said["tries"], ["this is the example, so nothing is changed"] * 3 + ["the example has nothing at that address"])
        self.assertEqual(said["asked"], [])
        self.assertEqual(said["plan"], 4)

    def test_finishing_ends_on_home_and_skipping_goes_back(self):
        said = self.page("""
          const went = []; globalThis.history = {replaceState: (a, b, to) => went.push(to)}; location.reload = () => {};
          for (const [was, finished] of [['#help', true], ['', true], ['#help', false], ['#plan', false], ['', false]]) { TOUR = {was}; endTour(finished); }
          return went;""", {})
        self.assertEqual(said, ["#home", "#home", "#help", "#plan", "#home"])

    def test_a_first_visit_gets_three_stops_and_help_gets_them_all(self):
        said = self.page("""
          paintSwitch = closeSwitch = goStop = () => {}; api = async () => DATA; document.activeElement = null;
          const out = {};
          for (const at of ['short', '', 'plan']) { TOUR = null; SNAP = DATA.example.snapshot; await startTour(at); out[at] = TOUR.stops.map(s => s.id); }
          TOUR = null; let began = null; startTour = at => { began = at; }; afterFirstLoad(); out.first = began;
          return out;""", self.get("/api/tour"))
        self.assertEqual(said["short"], ["path", "scripts", "help"])
        self.assertEqual(said[""], [s["id"] for s in stops()])
        self.assertEqual(said["plan"], said[""])
        self.assertEqual(said["first"], "short")
        self.assertIn('data-tour="short"', web("start.js"))
        self.assertIn("data-tour>Take the full tour<", web("help.js"))

    def test_the_light_on_a_tour_stop_never_cuts_through_a_line(self):
        said = self.page("""
          const card = {top: 100, bottom: 200}, title = {top: 110, bottom: 130}, next = {top: 200, bottom: 300}, inside = {top: 210, bottom: 230};
          return [wholeTo([card, title, next, inside], 250), wholeTo([card, title, next, inside], 400), wholeTo([card, title], 150)];""", {})
        self.assertEqual(said, [200, 300, 150])                                 # one card taller than the room is still lit

    def test_every_stop_draws_with_the_example_and_the_welcome_without_a_brand(self):
        said = self.page("""
          TOUR = {...DATA, n: 0}; SNAP = DATA.example.snapshot; scope = SNAP.clients[0].key;
          const out = {}, draw = s => s === 'home' ? home() : s === 'pipeline' ? pipeline() : s === 'results' ? results() : SCREENS[s]();
          for (const {screen} of DATA.stops) if (screen !== 'help') {
            draw(screen); for (let i = 0; i < 9; i++) await null;                // it asks for its example, then draws again
            out[screen] = draw(screen);
          }
          TOUR = null; SNAP = {...SNAP, own: false, setup_open: false, clients: []}; scope = 'all';
          out.welcome = home(); planData = {clients: []}; planScope = 'all'; out.empty = SCREENS.plan();
          return out;""", self.get("/api/tour"))
        for screen, html in said.items():
            for wrong in ("undefined", "[object", "NaN", "Loading"):
                self.assertNotIn(wrong, html, screen)
        self.assertIn('id="path"', said["home"])
        self.assertEqual(said["home"].count("You are here"), 1)
        self.assertIn("Why your loaf goes flat overnight", said["scripts"])
        self.assertIn('data-say="Plan my next 30 days of content."', said["empty"])

    def test_home_says_what_waits_once_then_what_is_next_then_the_tasks_then_the_path(self):
        said = self.page("""
          SNAP = DATA.example.snapshot; const c = SNAP.clients[0]; scope = c.key;
          c.tasks.alerts = [{text: 'Nothing is booked for Facebook yet.', say: 'Post the approved ones.'}];
          const out = {count: waitingOnYou([c]), tasks: c.tasks.you.reduce((a, t) => a + t.n, 0), home: home(), pipeline: pipeline()};
          c.tasks.alerts.push({text: "Some files could not be read, so this is not the whole picture", say: 'Find out why.', wrong: true}); out.unsure = home();
          c.next = {...c.next, step: 5, go: '', say: 'Post the approved ones.'}; out.later = home();
          c.tasks.you = []; c.batches = []; out.none = home();
          return out;""", self.get("/api/tour"))
        self.assertEqual(said["count"], said["tasks"])                                # one number, however it is reached
        hero, rest = said["home"].split('<div class="wrap">')
        self.assertIn("<em>%d</em> waiting on you" % said["count"], hero)
        self.assertEqual(hero.count("%d" % said["count"]), 1)
        for page in (hero, said["pipeline"]):
            self.assertIn("<b>2 to film · 1 to approve · 3 to look over</b>", page)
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
        self.assertIn("<em>nothing</em> waiting on you", said["none"])
        self.assertNotIn("Your tasks", said["none"])

    def test_home_says_in_one_line_outside_every_fold_when_a_post_did_not_go_out(self):
        said = self.page("""
          SNAP = DATA.example.snapshot; const c = SNAP.clients[0]; scope = c.key; const out = {none: home()};
          const f = (platform, status, day) => ({client: c.key, platform, status, day, title: 'Rye', brand: ''});
          c.failed = [f('instagram', 'ERROR', '2026-12-03'), f('instagram', 'ERROR', '2026-12-04')]; out.two = home();
          c.failed = [f('instagram', 'ERROR', '2026-12-03'), f('facebook', 'WAITING', '2026-12-03'), f('twitter', 'UNSURE', '2026-12-04')]; out.three = home();
          scope = 'all'; c.name = 'Maple <b>'; out.all = home(); scope = c.key;
          calData = {start: '2026-12-01', days: 1, today: '2026-12-01', failed: c.failed, could_not_read: [], posts: [], failed_checked: SNAP.generated}; calFor = scope + '|' + SNAP.generated.slice(0, 15);
          out.calendar = SCREENS.calendar(); delete c.failed; out.older = home();             // an app started before this was built
          return out;""", self.get("/api/tour"))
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
          return out;""", self.get("/api/tour"))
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
          return {closed, open, less, none, bad: home()};""", self.get("/api/tour"))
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
          return out;""", self.get("/api/tour"))
        for screen, html in said.items():
            self.assertEqual(html.count("data-say="), 0 if screen == "home" else 1, screen)          # Home's next step here is a button
            self.assertNotRegex(html, r"\w Your AI", screen)
        self.assertNotIn("Plan the shoot</a>", said["pipeline"])
        self.assertNotIn('class="lanes"', said["pipeline"])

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

    def test_the_calendar_table_waits_for_a_post_and_shows_only_their_networks(self):
        said = self.page("""
          SNAP = DATA.example.snapshot; scope = SNAP.clients[0].key; SNAP.clients[0].runway = [{platform: 'facebook'}];
          const draw = posts => { calFor = scope + '|' + SNAP.generated.slice(0, 15); calData = {...DATA.example.calendar, posts}; return SCREENS.calendar(); };
          const p = {...DATA.example.calendar.posts[0], platform: 'linkedin'};
          return [draw([]), draw([p, {...p, platform: 'threads'}])];""", self.get("/api/tour"))
        self.assertNotIn("<table", said[0])
        self.assertIn("Nothing went out or is booked", said[0])
        self.assertEqual(re.findall(r"<th>([^<]+)</th>", said[1]), ["Day", "LinkedIn", "Facebook", "Threads", "Total"])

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
          TOUR = null; SNAP = DATA.example.snapshot; scope = planScope = SNAP.clients[0].key; planFor = scope + '|' + SNAP.generated;
          const draw = change => { planData = JSON.parse(JSON.stringify(DATA.example.plan)); planData.clients[0].runs.forEach(r => r.topics.forEach(change)); return SCREENS.plan(); };
          return [draw(t => {}), draw(t => { t.status = 'proposed'; t.stand = null; }), draw(t => { t.status = 'approved'; t.stand = {words: '1 post to look over', go: ''}; })];""",
                         self.get("/api/tour"))
        sentences = [re.findall(r'data-say="([^"]*)"', page) for page in said]
        plan, write, choose = "Plan my next 30 days of content.", "Write this week&#39;s content from the plan.", "Show me the topics that need my yes."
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
          return [before, home()];""", self.get("/api/tour"))
        for page in said:
            self.assertEqual(len(re.findall(r'class="btn[^"]*\bink\b', page)), 1)
            self.assertEqual(len(re.findall(r'class="(?:btn|linkbtn|stage|task)', page)), 2)          # it, and the quiet link to the tour
            self.assertIn("Nothing goes out until you say yes.", page)
            self.assertEqual(page.count('<li class="on">Set up your brand</li>'), 1)
        self.assertEqual(re.findall(r'data-say="([^"]*)"', said[0]), ["Set up my brand."])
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

    def test_the_summary_and_what_can_i_create_lead_to_review(self):
        summary.build(self.bakery, ready={})
        for name in ("", whats_next.MENU_NAME):
            page = self.ask("GET", "/summary/maple-and-main/" + name)[1]
            self.assertIn('<a href="/b/maple-and-main/">Review posts</a>', page)


if __name__ == "__main__":
    unittest.main(verbosity=2)
