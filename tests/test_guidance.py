"""What no choice about guidance can take off a page: every block the never-broken rule protects, drawn under every choice.

    python -m unittest tests.test_guidance -v

Each page is drawn from what the server really sends, by the page's own script on the stand-in browser in mini_page.js, once
for each of the 64 choices (known on or off, any of the four names closed, all tabs on or off). A page the choice does not
change is drawn once. Every brand, post and script here is invented, and the choice is in a temporary file.
"""
from __future__ import annotations

import functools
import importlib.util
import itertools
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from smf import brands
from smf.board_all import guidance as G
from smf.onboarding_page import session as S
from smf.onboarding_page import summary, whats_next
from smf.posting.ledger import Ledger
from smf.studio import topics as T
from tests import example_board
from tests.test_mission import BAKERY, CLINIC, MissionCase, needs_flask, work
from tests.test_settings import HERE, SettingsCase

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "smf" / "board_all" / "web"
NODE, START = shutil.which("node"), subprocess.Popen             # SettingsCase puts a stand-in for the text editor over the real one
if importlib.util.find_spec("flask"):
    from smf.onboarding_page import server as setup
EVERY = [{"known": known, "closed": [n for n, on in zip(G.CLOSABLE, some) if on], "all_tabs": tabs}
         for known in (False, True) for some in itertools.product((False, True), repeat=4) for tabs in (False, True)]

# Where each protected block is on the drawn pages: {name: [(page, what it looks like)]}. Everything a pattern finds must be the
# same under every choice, and as many fold-outs deep.
NOT_WHOLE = r'<div class="box"[^>]*><b>Not the whole picture\.</b>.*?</div>'
BLOCKS = {
    "bar-count": [("home", r'<span class="count" id="pipeCount">\d+</span>')],
    "plan-example": [("example plan", r'<p class="note-box2" id="examplePlan">.*?</p>')],
    "bar-undo": [("pressed", r'<div class="toast" id="toast".*?id="tUndo".*?</div>')],
    "bar-are-you-sure": [("pressed", r'<div id="approvebar".*?id="approveYes".*?id="approveNo".*?</div>')],
    "welcome-yes": [("welcome", r"Nothing goes out until you say yes\.")],
    "home-count": [("home", r"<h1>[^\n]*?<em>\d+</em> waiting on you</h1>"), ("home", r'<p class="sub">.*?</p>')],
    "home-unreadable": [("home", r'<div class="banner">.*?</button></div>'), ("everyone", r'<div class="banner">.*?</button></div>')],
    "home-refused": [("home", r'<p class="lead" id="failed">.*?</p>'), ("everyone", r'<p class="lead" id="failed">.*?</p>')],
    "home-tasks": [("home", r'<div class="tasks">.*?</section>'), ("everyone", r'<div class="tasks">.*?</section>')],
    "home-step-waiting": [("other", r'<a class="stage(?:(?!</a>).)*<span class="chip or">Waiting on you</span></a>')],
    "home-step-unchecked": [("home", r'<a class="stage(?:(?!</a>).)*<span class="chip or">Could not check</span></a>')],
    "home-which-files": [("home", r"Could not be read</span><div class=\"src\">.*?</div>"), ("everyone", r"Could not be read</span><div class=\"src\">.*?</div>")],
    "home-brands-read": [("everyone", r"2 of 3 clients connected so far")],
    "home-brand-unreadable": [("everyone", r'<div class="tile dim".*?Could not be read.*?</p></div>')],
    "plan-unreadable": [("plan", NOT_WHOLE)],
    "plan-choose": [("plan", r'<div class="topic">.*?Choose in the chat</span></div></div>'), ("plan", r"1 more is yours to choose, in the chat\."),
                    ("plan", r'<p class="say-line">[^<]*show me the topics that need my yes.*?</p>')],        # a long one folds its rest into a span
    "pipeline-waits": [("pipeline", r"<h1><em>\d+</em> waiting on you in the pipeline</h1>"), ("pipeline", r'<p class="sub">.*?</p></div><div class="hero-side">.*?</div>')],
    "pipeline-unreadable": [(page, NOT_WHOLE) for page in ("pipeline", "scripts", "final", "shoot", "results")],
    "pipeline-cards": [("pipeline", r'<div class="card2 need.*?</div>'), ("pipeline", r"<button[^>]*data-card-act=.*?</button>"),
                       ("pipeline", r"<button[^>]*data-item-act=.*?</button>")],
    "scripts-list": [("scripts", r'<div class="rvrows">.*?</div>'), ("scripts", r'<div class="docbody.*?</div>')],
    "scripts-yes": [("scripts", r'<button[^>]*id="rvApprove".*?</button>'), ("scripts", r"<button[^>]*data-rvreason=.*?</button>")],
    "scripts-rest": [("scripts", r'<button[^>]*id="rvAll".*?</button>')],
    "scripts-checker": [("scripts", r"<dt>Checker</dt><dd>[^<]+</dd>")],
    "final-yes": [("final", r"<video .*?</video>"), ("final", r'<button[^>]*id="fc(?:Ok|All)".*?</button>'), ("final", r"<button[^>]*data-fcreason=.*?</button>")],
    "calendar-unreadable": [("calendar", NOT_WHOLE)],
    "calendar-refused": [("calendar", r"Didn't go out · \d+ post.*?</section>")],
    "history-undo": [("history", r"<button[^>]*data-hundo=.*?</button>")],
    "help-costs": [("make", r"<dt>It needs</dt><dd>.*?</dd>"), ("make", r"<dt>Good to know</dt><dd>.*?</dd>"), ("make", r'<span class="chip line">.*?</span>')],
    "help-made-up": [("styles", r"It is an example for [^<]*a made-up bakery"), ("styles", r"<summary>Read the example script, for a made-up bakery</summary>")],

    "board-waiting": [("board", r"<h1>Waiting <em>on you</em></h1>\s*<p id=\"waiting\">[^<]+</p>"), ("board", r'<h2 class="label" id="next-title">.*?</h2>\s*<p id="next">.*?</p>'),
                      ("board", r'<div class="links">.*?</div>')],
    "board-attention": [("board", r'<div id="attention-box">.*?</div>')],
    "board-unreadable": [("board", r'<section id="unread">.*?</section>')],
    "board-work": [("board", r'<section class="stage you".*?</section>')],
    "board-sends-nothing": [("board", r"This page reads the files on this computer and sends nothing anywhere\.")],
    "review-lost-touch": [("review", r'<div id="down" role="alert">.*?</div>')],
    "review-all-seen": [("review", r'<button[^>]*id="all-open".*?</button>')],
    "review-posts": [("review", r'<article class="card.*?</article>')],
    "review-fix": [("review", r'<article class="card is-fix.*?</article>')],
    "review-unverified": [("review", r'<p class="note unverified">.*?</p>'), ("review", r'<div class="ack">.*?</div>')],
    "review-approval-gone": [("review", r'<span class="chip">Approval no longer valid</span>')],
    "review-costs": [("looked over", r'<section id="done".*?Metricool.*?</section>')],
    "review-posts-nothing": [("review", r"Nothing on this page posts anything\."), ("looked over", r"Nothing on this page posts anything")],
    "onboarding-unread": [("found", r"<li><b>Old menu\.pdf</b>.*?Couldn't read.*?</li>")],
    "onboarding-website": [("first", r"Without the chat you'll get suggestions.*?</p>")],
    "onboarding-check": [("question", r"(?<=>)[^<>]*[Pp]lease check[^<>]*")],
    "onboarding-needed": [("finish", r'<p class="needed-left">.*?</p>')],
    "onboarding-ending": [("not ready", r'<h1 id="done-title">Your brand isn.t ready yet</h1>.*?</p>'), ("not ready", r"Go back to the chat to sort it out\."),
                          ("long", r"This is taking longer than it should\."), ("nothing", r"You haven.t confirmed any answers yet</h1>.*?</p>")],
    "onboarding-no-password": [(page, r"I'll never ask you to type or say a password or an account key\.") for page in ("first", "found", "question", "finish", "long")],
    "summary-private": [("summary", r"Private: don't share this page")],
    "summary-open": [("summary", r"<section><h2>Still open</h2>.*?</section>"), ("new summary", r"<p class='small'>Worth a look</p><ul>.*?</ul>")],
    "summary-costs": [("summary", r"(?<=>)[^<>]*\$\d+[^<>]*")],
    "menu-costs": [("menu", r"(?<=>)[^<>]*(?:[Cc]osts?|\$\d)[^<>]*"), ("menu", r"(?<=>)[^<>]*Not available yet[^<>]*")],
    "guide-costs": [("guide", r'<div class="costs">.*?</div>'), ("playbook", r"(?<=\")[^<>\"]*you say yes before each one[^<>\"]*")],
    "guide-keys": [("guide", r"<li><b>Key protection</b>.*?</ul>")],
    "guide-always": [("guide", r'<h2 id="promises">What it always does</h2>.*?</ul>')],

    "settings-what-a-key-is": [("settings", r'<p class="lead">A key \(some sites say API key, or token\).*?</p>')],
    "settings-file": [("settings", r'<p class="why stop">Your keys file needs a look:.*?</p>')],
    "settings-costs": [("settings", r"<b>What it costs:</b>.*?</p>")],
    "settings-bad-key": [("settings", r'<span class="chip or">Not working</span></h3>.*?<p class="why stop">.*?</p>')],
}

MISSION_CONTROL = """(async () => {
  const out = {}, it = {client: '%(brand)s', id: 'earlier:old-1'};
  const see = async (name, hash, who) => { scope = who; await go(hash); out[name] = showing(document.body); };
  for (const [name, hash] of [['home', '#home'], ['plan', '#plan'], ['scripts', '#scripts'], ['final', '#final'], ['calendar', '#calendar'],
    ['history', '#history'], ['shoot', '#shoot'], ['results', '#results'], ['make', '#make'], ['styles', '#styles'], ['skills', '#skills']]) await see(name, hash, '%(brand)s');
  rvSel = '%(brand)s|script:week 2|01'; await see('scripts', '#scripts', '%(brand)s');          // the one the checker has read
  await see('everyone', '#home', 'all'); await see('other', '#home', '%(own)s');
  cardsFor([clientOf('%(brand)s')]).forEach(x => openCards.add(x.key)); await see('pipeline', '#pipeline', '%(brand)s');
  await confirmApprove([it], '', null); undoToast('Approved 1 item.', it.client, {id: 'x'}); out.pressed = showing(document.body);
  $('#approvebar').hidden = $('#toast').hidden = true;
  const real = SNAP; SNAP = {...SNAP, own: false, clients: []}; await see('welcome', '#home', 'all');
  examplePlan = (await api('api/tour')).plan; planData = {clients: []}; planScope = scope; planFor = scope + '|' + SNAP.generated; await see('example plan', '#plan', 'all'); SNAP = real;
  return out;
})()"""


class Drawn:
    """Draws a page for a choice, and compares its protected blocks with those of the choice before."""

    def setUp(self):
        super().setUp()
        self._drawn = {}

    def draw(self, answers, run, page=None):
        """What `run` gives back on Mission Control's own page, or on `page`. The same page is never drawn twice."""
        given = {"web": str(WEB), "hash": "", "steps": [], "answers": answers, "run": run}
        key = json.dumps([given, page], sort_keys=True)
        if key not in self._drawn:
            with tempfile.TemporaryDirectory() as folder:
                if page is not None:
                    given["page"] = os.path.join(folder, "page.html")
                    Path(given["page"]).write_text(page, encoding="utf-8")
                with mock.patch.object(subprocess, "Popen", START):
                    got = subprocess.run([NODE, str(ROOT / "tests" / "mini_page.js")], input=json.dumps(given), capture_output=True,
                                         text=True, encoding="utf-8", timeout=60)
            self.assertEqual(got.returncode, 0, got.stderr[-1500:])
            self._drawn[key] = json.loads(got.stdout)[0]
        return self._drawn[key]

    def choose(self, choice):
        path = Path(self.M.bootstrap.ROOT, self.M.LOOK)
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"guidance": choice}), encoding="utf-8")
        self.M._KEPT.clear()                                    # nothing kept from the choice before

    def same_under_every_choice(self, pages):
        """`pages()` gives {page: its html}. Returns the names that were looked for."""
        first, wanted = None, {}
        for choice in EVERY:
            self.choose(choice)
            shown = pages()
            wanted = wanted or {name: rows for name, rows in ((n, [r for r in rows if r[0] in shown]) for n, rows in BLOCKS.items()) if rows}
            found = {name: [blocks(shown[page], what) for page, what in rows] for name, rows in wanted.items()}
            if first is None:
                first = found
                self.assertEqual([(name, row) for name, rows in wanted.items() for row, there in zip(rows, found[name]) if not there], [],
                                 "not on the page, so this proves nothing")
            for name in found:
                self.assertEqual(found[name], first[name], (name, choice))
        return set(wanted)


@functools.lru_cache(None)
def blocks(page, what):
    """[(the block, how many closed or open fold-outs it is inside)]"""
    return [(m.group(0), page.count("<details", 0, m.start()) - page.count("</details", 0, m.start())) for m in re.finditer(what, page, re.S)]


@needs_flask
@unittest.skipUnless(NODE, "Node draws the pages")
class TestMissionControl(Drawn, MissionCase):
    """One brand mid-week, with something of every kind that needs a person, and one brand that cannot be read."""

    def setUp(self):
        super().setUp()
        self.film()
        self.written(self.pitches(["-", "Why does rye sour?"], batch="week 2")[-1], batch="week 2")       # the first is taken
        now = datetime.now(timezone.utc).replace(microsecond=0)
        clock = mock.patch.object(self.M, "_now", return_value=now)             # one moment for the whole test
        clock.start()
        self.addCleanup(clock.stop)
        led, late = Ledger(self.bakery), self.post(self.bakery, "late", text="Late rye.", when=(now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        led.mark_failed(led.reserve(late, "metricool", 101, batch="late.json")[0], "the login expired")
        self.batch(self.bakery, [late], "late.json")
        week = "%s-week%d" % (now.strftime("%Y-%m"), min(4, (now.day - 1) // 7 + 1))
        T.save_run(self.bakery, week, [T.new_topic("Crust", "a question customers ask", topic_id="crust", status="proposed")])
        self.write(self.bakery, ("Studio", "runs", "holiday loaves", "topics.json"), "{ not json")
        self.write(self.bakery, ("Output", "batches", "torn.json"), "{ not json")
        brands.create("corner-oven", "Corner Oven")
        Path(brands.CLIENT_DIR, "corner-oven", brands.MASTER).write_text("{ not json", encoding="utf-8")
        T.save_run(self.clinic, week, [T.new_topic("Knees", "a question customers ask", topic_id="knees", status="proposed")])
        checked = mock.patch.object(self.M, "_checker", return_value="The fact checker flagged 1 line")
        checked.start()
        self.addCleanup(checked.stop)

    def answers(self):
        urls = ["api/snapshot", "api/tour", "api/help"]
        urls += ["api/%s?client=%s%s" % (what, who, more) for who in (BAKERY, "all")
                 for what, more in (("calendar", "&month="), ("plan", ""), ("history", "&limit=400"))]
        snap = self.get("/api/snapshot")
        urls += ["api/item?client=%s&id=%s" % (BAKERY, quote(i["id"], safe="!*'()~")) for c in snap["clients"] if c["key"] == BAKERY
                 for b in c["batches"] for i in b["items"]]
        return dict({u: self.get("/" + u) for u in urls[1:]}, **{urls[0]: snap})

    def pages(self):
        return self.draw(self.answers(), MISSION_CONTROL % {"own": CLINIC, "brand": BAKERY})

    def test_every_protected_block_inside_it_is_the_same(self):
        self.same_under_every_choice(self.pages)


@needs_flask
@unittest.skipUnless(NODE, "Node draws the pages")
class TestTheOtherPages(Drawn, MissionCase):
    """The review page, the whole-brand board, setting up a brand, the summary and its menu, and the two guides."""

    def setUp(self):
        super().setUp()
        clinic = [self.post(self.clinic, pid, text="Knees, %s." % pid, approved=pid == "gone", **({"media": []} if pid == "fix" else {})) for pid in ("read", "fix", "gone")]
        clinic[2].text += " Changed since."
        clinic.append(self.post(self.clinic, "checked", text="Knees, checked.", approved=False, sourcing="passed"))
        self.batch(self.clinic, clinic, "knees.json")
        self.other = brands.create("rye-room", "Rye Room")
        new = brands.create("corner-oven", "Corner Oven")
        Path(new.path(brands.MASTER)).write_text(json.dumps(dict(new.data, offers=[{"id": "club", "name": "Loaf club"}])), encoding="utf-8")     # no link yet
        self.batch(self.other, [self.post(self.other, "yes", text="Yes.", identity="company")], "yes.json")
        for post in self.get("/b/%s/api/batch" % CLINIC)["posts"]:
            self.client.post("/b/%s/api/post/%s/seen" % (CLINIC, post["id"]), json={"content_sha": post["content_sha"]})
        self.write(self.bakery, ("Output", "batches", "torn.json"), "{ not json")
        led, late = Ledger(self.bakery), self.post(self.bakery, "late", text="Late rye.", when="2020-01-05T15:00:00Z")
        led.mark_failed(led.reserve(late, "metricool", 101, batch="late.json")[0], "the login expired")
        self.batch(self.bakery, [late], "late.json")
        for name in ("corner-oven", "stride-physio"):
            summary.build(name, ready={})
        ready = mock.patch.object(whats_next, "readiness", return_value={})         # nothing here is ready, whatever this computer has
        ready.start()
        self.addCleanup(ready.stop)

    def html(self, url):
        with self.client.get(url) as answer:
            self.assertEqual(answer.status_code, 200, url)
            return answer.get_data(as_text=True)

    def setup_page(self, run="showing(document.body)", answers=None, complete=False, **session):
        intake = S.blank_intake()
        intake["answers"].update(answers or {})
        if complete:
            intake.update(state="complete", completed=1)
        said = setup.view(dict({"layout": "steps"}, **session), intake)
        return self.draw({"/api/fields": S.fields(), "/api/session": said, "/api/packs": {"packs": []}}, run, setup.page_html("steps"))

    def pages(self):
        body = "showing(document.body)"
        read = {"inventory": {"made": "2026-10-21T08:00", "sources": [
                    {"id": "src-1", "name": "Site", "kind": "website", "status": "read"}, {"id": "src-2", "name": "Old menu.pdf", "kind": "pdf", "status": "couldn't read"}],
                    "fields": {f["id"]: {"coverage": "found"} for f in S.fields()["core"]}},
                "name": {"value": "Corner Oven", "source": "draft", "origin": "website", "status": "unconfirmed"}}
        batch = lambda brand: dict(self.get("/b/%s/api/batch" % brand), now="2026-12-24T09:00:00")       # one moment, so it is drawn once
        go = "(async () => { document.getElementById('%s').onclick(); await go(''); %s return showing(document.body); })()"
        return {
            "review": self.draw({"api/batch": batch(CLINIC)}, AGAIN, self.html("/b/%s/" % CLINIC)),
            "looked over": self.draw({"api/batch": batch("rye-room")}, body, self.html("/b/rye-room/")),
            "board": self.draw({"api/board": self.get("/b/%s/api/board" % BAKERY)}, body, self.html("/b/%s/board-details" % BAKERY)),
            "first": self.setup_page(), "found": self.setup_page(answers=read), "question": self.setup_page(go % ("found-start", ""), read),
            "finish": self.setup_page(go % ("start", "document.getElementById('open-map').onclick(); document.getElementById('map-finish').onclick(); await go('');")),
            "nothing": self.setup_page(complete=True), "long": self.setup_page(answers=SAID, complete=True, picked_up=1),
            "not ready": self.setup_page(answers=SAID, complete=True, result={"ok": False, "message": "One answer is missing."}),
            "new summary": self.html("/summary/corner-oven/"), "summary": self.html("/summary/%s/" % CLINIC), "menu": self.html("/summary/%s/%s" % (CLINIC, whats_next.MENU_NAME)),
            "guide": self.html("/help/start-here.html"), "playbook": self.html("/help/playbook.html")}

    def test_every_protected_block_on_them_is_the_same(self):
        self.same_under_every_choice(self.pages)


# "Approve all I have seen" is counted when the review page draws itself a second time
AGAIN = """(async () => { document.heard.click.forEach(f => f({target: document.getElementById('retry'), preventDefault() {}}));
  await new Promise(go => setTimeout(go, 20)); return showing(document.body); })()"""
SAID = {"name": {"value": "Corner Oven", "status": "confirmed", "source": "typed"}}


@needs_flask
@unittest.skipUnless(NODE, "Node draws the pages")
class TestSettings(Drawn, SettingsCase):
    def setUp(self):
        super().setUp()
        self.M = self.S.mission
        self.write("APIFY_API_TOKEN", "ELEVENLABS_API_KEY")
        self.online.refuse = {"api.apify.com"}
        self.call("PUT", "/check")
        self.file.write_text(self.file.read_text(encoding="utf-8") + "a stray line\n", encoding="utf-8")

    def pages(self):
        example = example_board.build()["example"]["snapshot"]
        return {"settings": self.draw({"api/snapshot": example, "api/settings": self.call("GET")},
                                      "(async () => { await go('#settings'); return showing(document.body); })()")}

    def test_every_protected_block_on_it_is_the_same(self):
        self.same_under_every_choice(self.pages)


class TestTheOnePlaceThatDecides(unittest.TestCase):
    STATES = ("", "done", "empty", "nonsense") + G.ALWAYS

    def test_every_protected_block_is_looked_for_on_a_page(self):
        self.assertEqual(set(BLOCKS), set(G.NEVER))
        self.assertEqual(len(EVERY), 64)

    def test_it_never_takes_away_a_protected_block_whatever_it_is_given(self):
        odd = [None, "", [], {"closed": list(G.NEVER)}, {"known": True, "closed": list(G.NEVER) + list(G.CLOSABLE)}, {"closed": "home-refused", "known": "yes"}]
        for choice in EVERY + odd:
            for name in G.NEVER:
                for state in self.STATES:
                    self.assertEqual(G.decide(choice, name, state), G.SHOW, (choice, name, state))
            for name in G.KNOWN + G.TABS + ("path-step", "nobody-listed-this"):
                for state in G.ALWAYS:
                    self.assertEqual(G.decide(choice, name, state), G.SHOW, (choice, name, state))
        self.assertFalse(set(G.NEVER) & set(G.KNOWN + G.CLOSABLE + G.TABS + G.SHRINKS))
        for listed in ("KNOWN", "TABS"):                                        # not even when a later list names one by mistake
            with mock.patch.object(G, listed, getattr(G, listed) + tuple(G.NEVER)):
                self.assertEqual({G.decide({"known": True}, name, "empty") for name in G.NEVER}, {G.SHOW}, listed)

    def test_what_each_choice_does(self):
        gone = lambda choice, names=G.KNOWN: {n: G.decide(choice, n) for n in names if G.decide(choice, n) != G.SHOW}
        self.assertEqual(gone({}), {})
        for name in G.CLOSABLE:                                                  # each × closes its own block and no other
            self.assertEqual(gone({"closed": [name]}), {name: G.SHRINK if name == "path" else G.HIDE})
        self.assertEqual(gone({"known": True}), {n: G.SHRINK if n in ("path", "summary-starters") else G.HIDE for n in G.KNOWN})
        self.assertEqual(gone({"closed": ["plan-note", 7, None, "nonsense"], "known": 1}), {})       # only the four names, and only a real yes
        for tab in G.TABS:
            self.assertEqual([G.decide(c, tab, "empty") for c in ({}, {"known": True}, {"all_tabs": True})], [G.HIDE, G.HIDE, G.SHOW])
            self.assertEqual(G.decide({}, tab), G.SHOW)
        self.assertEqual([G.decide({}, "path-step", s) for s in ("done", "", "waiting")], [G.SHRINK, G.SHOW, G.SHOW])
        self.assertEqual(G.decide({"known": True, "closed": list(G.CLOSABLE)}, "nobody-listed-this"), G.SHOW)

    def test_no_page_reads_the_choice_itself(self):
        """Settings shows the choice and saves it. Everything else asks `decide`."""
        found = [str(f.relative_to(ROOT)) for f in sorted((ROOT / "smf").rglob("*")) if f.suffix in (".py", ".js", ".html")
                 and re.search(r"all_tabs|[\"']guidance[\"']|\.guidance\b", f.read_text(encoding="utf-8"))]
        self.assertEqual(set(found) - {os.path.join("smf", "board_all", *p) for p in (("guidance.py",), ("settings.py",), ("web", "settings.js"))}, set())


if __name__ == "__main__":
    unittest.main(verbosity=2)
