"""Onboarding's ending in plain words (Dec 24, 2026): the summary leaves nothing out and names what is open in the
owner's words, finishing with nothing confirmed says so, a button says it opens a folder, and the town is kept.

    python -m unittest tests.test_onboarding_plain_ending -v
"""
import json
import re
import unittest
from pathlib import Path
from unittest import mock

from smf import brands
from smf.onboarding_page import session as S, summary, to_brand
from tests import test_onboarding_rev13 as rev13
from tests.test_onboarding import FULL, BrandCase, needs_flask
from tests.test_one_door import DoorCase

STATIC = Path(__file__).resolve().parents[1] / "smf" / "onboarding_page" / "static"
YES = {"status": "confirmed", "source": "typed", "origin": "person"}
TOLD = {"what": "Physio for runners", "where": "Larkhollow, Vermont", "status": "unconfirmed", "source": "draft", "origin": "chat"}


def everything():
    a = json.loads(json.dumps(FULL))
    a["business_start"] = dict(YES, what="Physio for runners", where="Larkhollow, Vermont")
    a["audience"]["in_the_way"] = ["They think knees wear out"]
    a["identities"][0]["id"] = "sam"
    a["ladder"] = [dict(YES, rung="main", name="First visit", price="$95", line="An hour, with a plan to take home."),
                   dict(YES, rung="free", name="Warm-up card")]
    a["platforms"] = dict(YES, by_speaker={"sam": ["instagram", "twitter"]}, other="A club newsletter")
    a["goal"] = dict(YES, value="leads")
    a["voice_samples"].append({"text": "Third thing I said.", "source": "spoken", "status": "confirmed"})
    return a


def section(page, title):
    return page.split("<h2>%s</h2>" % title)[1].split("</section>")[0]


class TestTheSummaryLeavesNothingOut(BrandCase):
    def page(self, answers, placeholders=()):
        self.brand, _ = self.build_brand(answers)
        return Path(summary.build(self.brand.id, placeholders=placeholders)).read_text(encoding="utf-8")

    def test_what_they_typed_is_on_it(self):
        page = self.page(everything())
        self.assertIn("Where: Larkhollow, Vermont", section(page, "What you do"))
        self.assertIn("They think knees wear out", section(page, "Who you reach"))
        self.assertIn("<b>First visit</b> · $95<br>An hour, with a plan to take home.", section(page, "What you sell"))
        self.assertIn("<li><b>Warm-up card</b></li>", section(page, "What you sell"))            # no price: none shown
        self.assertIn("<b>Sam Okafor</b>: Instagram, X", section(page, "Where you'll post"))
        self.assertIn("A club newsletter", section(page, "Where you'll post"))
        self.assertIn("More inquiries", section(page, "What a win looks like"))
        self.assertIn("Third thing I said.", section(page, "How you sound"))
        self.assertNotIn("more, saved word for word", page)

    def test_a_long_list_of_samples_says_how_many_more_there_are(self):
        a = everything()
        a["voice_samples"] += [{"text": "Number %s." % n, "source": "typed", "status": "confirmed"} for n in ("four", "five")]
        sound = section(self.page(a), "How you sound")
        self.assertNotIn("Number four.", sound)
        self.assertIn("And 2 more, saved word for word in your brand.", sound)

    def test_nothing_is_made_up_for_what_they_left_out(self):
        page = self.page(FULL, placeholders=["ladder", "goal", "platforms"])
        for title in ("What you sell", "Where you'll post", "What a win looks like"):
            self.assertIn(">Still open</span>", section(page, title))
        self.assertNotIn("Where:", section(page, "What you do"))
        self.assertIn("Nothing added yet.", section(self.none_yet(), "What you sell"))          # "None yet" is an answer

    def none_yet(self):
        a = dict(everything(), ladder=[dict(YES, rung="main", none_yet=True)])
        a["name"] = dict(a["name"], value="Second Stride")
        return self.page(a)

    def test_every_open_answer_is_named_in_the_owners_words(self):
        page = self.page({"name": FULL["name"]}, placeholders=S.CORE_KEYS[1:])
        still = section(page, "Still open")
        self.assertEqual(set(summary.OPEN_NAMES), set(S.CORE_KEYS))
        for key in S.CORE_KEYS[1:]:
            self.assertIn("<li>%s</li>" % summary.html.escape(summary.OPEN_NAMES[key]), still)
        words = re.sub(r"<[^>]+>", " ", page.split("<main>")[1].split("</main>")[0])
        for bare in ("TODO", "still to fill in", "on the page)", "why started", "capacity", "teach ("):
            self.assertNotIn(bare, words)

    def test_an_answer_shown_above_is_never_also_open(self):
        still = section(self.page(everything(), placeholders=S.CORE_KEYS), "Still open")
        for key in ("name", "what_you_do", "audience", "ladder", "goal", "platforms", "make"):
            self.assertNotIn(summary.html.escape(summary.OPEN_NAMES[key]), still)

    def test_platforms_emptied_later_are_open_again(self):
        a = dict(everything(), platforms=dict(YES, by_speaker={"sam": []}))
        page = self.page(a, placeholders=["platforms"])
        self.assertIn("Still open", section(page, "Where you'll post"))
        self.assertIn(summary.html.escape(summary.OPEN_NAMES["platforms"], quote=True), section(page, "Still open"))

    def test_a_placeholder_no_question_covers_is_still_mentioned(self):
        self.page(everything())
        data = self.brand.data
        self.assertEqual(summary._still_open(data, []), ([summary.OPEN_NAMES["voice"]], False))
        data["compliance"]["disclaimer"] = "TODO"
        self.assertTrue(summary._still_open(data, [])[1])
        self.assertIn("Some answers are still to fill in", self.rebuilt(data))

    def test_a_broken_setting_is_never_named_by_its_field(self):
        self.page(everything())
        data = dict(self.brand.data, goal="fame")
        still = section(self.rebuilt(data), "Still open")
        self.assertIn("Something in your brand&#x27;s settings needs fixing.", still)
        self.assertNotIn("must be one of", still)

    def rebuilt(self, data):
        return Path(summary.build(brands.Brand(self.brand.id, self.brand.home, data))).read_text(encoding="utf-8")

    def test_gold_is_gold(self):
        self.assertEqual(summary.colour_name("#B8862B"), "Gold")


@needs_flask
class TestTheSameSummaryInsideTheApp(DoorCase):
    def test_the_offer_the_goal_and_the_plain_names_are_there_too(self):
        self.bakery.data.update(goal="authority", offers=[{"id": "class", "name": "Saturday class", "price": "$40"}])
        S.write_json(self.bakery.path(brands.MASTER), self.bakery.data)           # the app reads the brand, not the saved page
        kept = S.brand_answers_path(self.bakery)
        Path(kept).parent.mkdir(parents=True, exist_ok=True)
        S.write_json(kept, S.blank_intake("maple-and-main"))                     # nothing confirmed there
        summary.build(self.bakery, ready={})
        status, page, _heads = self.ask("GET", "/summary/maple-and-main/")
        self.assertEqual(status, 200)
        self.assertIn("<b>Saturday class</b> · $40", section(page, "What you sell"))
        self.assertIn("Being the trusted name", section(page, "What a win looks like"))
        self.assertIn("How much you can keep up each week", section(page, "Still open"))
        self.assertNotIn("capacity", section(page, "Still open"))


def run_page(case, intake, body):
    """The page's own script, run with Node: `body` runs once the questions are loaded and calls done(value).
    `posts` lists what the page sent; no request leaves the script."""
    harness = rev13.ORDER_HARNESS
    for old, new in ((
            "getElementById() { return null; }", "getElementById(id) { return EL[id] || null; }"),
            ("global.location =", """const EL = {}, posts = [], done = (x) => { console.log(JSON.stringify(x)); process.exit(0); };
const el = (id, value) => (EL[id] = { value: value || "", textContent: "", hidden: true, setAttribute() {}, querySelector() { return {}; } });
global.alert = (m) => done("alert: " + m);
global.location ="""),
            ("global.fetch = (url) => {", """global.fetch = (url, o) => {
  if (o && o.method === "POST") {
    if (!url.endsWith("/clock")) { posts.push([url.split("/api/")[1], JSON.parse(o.body)]); }     // sent on opening: test_first_run
    return Promise.resolve({ ok: true, json: () => Promise.resolve(url.endsWith("answer") ? V : {}) });
  }"""),
            ("window.V2.start({ mount() {", "window.V2.start({ finished() {}, mount() {" + body + "\n} });\n({ mount() {")):
        case.assertIn(old, harness)
        harness = harness.replace(old, new)
    with mock.patch.object(rev13, "ORDER_HARNESS", harness):
        return rev13.TestTheOrderRunsForReal.order(case, intake)


@needs_flask
class TestTheFirstPagesFold(unittest.TestCase):
    def test_it_is_called_what_it_holds_and_the_sheet_takes_its_heading_off(self):
        first = run_page(self, S.blank_intake(), "done(window.V2.firstScreenHTML());")
        self.assertIn("<summary>Reading aloud</summary>", first)
        self.assertNotIn("Settings", first)                     # that is the gear in the bar above
        steps = (Path(S.__file__).parent / "static" / "steps.html").read_text(encoding="utf-8")
        self.assertIn('.replace("<summary>Reading aloud</summary>", "")', steps)


@needs_flask
class TestFinishingWithNothingConfirmed(unittest.TestCase):
    ENDING = "done([window.V2.doneTitle(), window.V2.handoffText()]);"
    NONE = "You haven\u2019t confirmed any answers yet"

    def ending(self, answers, **session):
        intake = dict(S.blank_intake(), answers=answers)
        intake["finished_via"] = "chat"
        body = "Object.assign(window.V2.session(), %s); " % json.dumps(session) + self.ENDING
        return run_page(self, intake, body)

    def test_it_says_so_and_what_to_do(self):
        a = {"business_start": dict(YES, what="Physio"), "what_you_do": {"value": "Physio.", "status": "unconfirmed", "source": "draft"}}
        for handoff in ("waiting", "building", "trouble", "backstop"):
            title, words = self.ending(a, handoff=handoff)
            self.assertEqual(title, self.NONE, handoff)
            self.assertIn("Nothing from this page has been added to your brand. Go back to the chat", words)
            self.assertNotIn("building your brand from your answers", words)
        self.assertIn("say \u201cI\u2019m done with the page\u201d", words)

    def test_one_confirmed_answer_ends_as_before(self):
        title, words = self.ending({"name": FULL["name"]}, handoff="waiting")
        self.assertEqual(title, "Your answers are with your AI assistant")
        self.assertIn("picks your answers up from here", words)

    def test_a_brand_built_in_the_chat_afterwards_shows_its_result(self):
        title, words = self.ending({}, handoff="finished", result={"ok": True, "message": "Your brand is ready."})
        self.assertEqual((title, words), ("Your brand is set up", "Your brand is ready."))

    def test_a_setup_they_come_back_to_does_not_start_from_scratch(self):
        for start, reopened, heading in (({}, False, "Let's set up your brand"), (dict(YES, what="Physio"), False, "Carry on with your brand"),
                                         (dict(YES, what="Physio"), True, "Let's set up your brand")):
            page = run_page(self, dict(S.blank_intake(), answers={"business_start": start} if start else {}),
                            "window.V2.session().reopened = %s; done(window.V2.firstScreenHTML());" % json.dumps(reopened))
            self.assertIn("<h1>%s</h1>" % heading, page)
            self.assertEqual("starting from scratch" in page, heading.startswith("Let"))

    def still_with_the_assistant(self, handoff, says):
        title, words = self.ending({"name": FULL["name"]}, handoff=handoff)
        self.assertEqual(title, "Your answers are with your AI assistant")
        self.assertIn(says, words)

    def test_while_it_is_being_built_the_answers_are_with_the_assistant(self):
        self.still_with_the_assistant("building", "is building your brand from your answers")

    def test_when_it_takes_too_long_the_answers_are_still_with_the_assistant(self):
        self.still_with_the_assistant("trouble", "This is taking longer than it should.")

    def test_when_nobody_picked_them_up_the_answers_are_still_with_the_assistant(self):
        title, words = self.ending({"name": FULL["name"]}, handoff="backstop")
        self.assertEqual(title, "One step left: your AI builds your brand")
        self.assertIn("nothing is built until you do this: paste this sentence into the chat", words)

    def test_a_built_brand_is_headed_set_up(self):
        for message, says in (("Your brand is ready.", "Your brand is ready."), ("", "Your brand is built. Go back to the chat to see it.")):
            title, words = self.ending({"name": FULL["name"]}, handoff="finished", result={"ok": True, "message": message})
            self.assertEqual((title, words), ("Your brand is set up", says))

    def test_a_brand_that_could_not_be_built_is_headed_not_ready(self):
        for message in ("One answer needs another look.", ""):                  # with no message, never "Your brand is built"
            title, words = self.ending({"name": FULL["name"]}, handoff="finished", result={"ok": False, "message": message})
            self.assertEqual((title, words), ("Your brand isn\u2019t ready yet", message))

    def closing(self, press="", **result):
        """The buttons on a built brand's ending, or what is there after `press`."""
        intake = dict(S.blank_intake(), answers={"name": FULL["name"]})
        built = dict({"ok": True, "message": "Your brand is ready.", "brand": "stride", "say": {"first": "FIRST", "month": "MONTH"}}, **result)
        body = "Object.assign(window.V2.session(), %s); " % json.dumps({"handoff": "finished", "result": built})
        if press:
            body += """["close-first", "close-plan", "close-done", "close-error"].forEach((id) => { el(id).classList = { add() {}, remove() {} }; });
              const was = window.V2.session(), send = global.fetch;             // the page's server answers with the choice in it
              global.fetch = (u, o) => send(u, o).then(() => ({ ok: true, json: () => Promise.resolve(
                Object.assign({}, was, { closing: JSON.parse(o.body).choice })) }));
              window.V2.wireClosing(() => done([posts, window.V2.closingHTML()])); EL["%s"].onclick();""" % press
        else:
            body += "done(window.V2.closingHTML());"
        return run_page(self, intake, body)

    def test_writing_the_first_post_leads_and_planning_is_second(self):
        page = self.closing()
        self.assertEqual(re.findall(r'id="(close-(?:look|first|plan|done))"', page), ["close-first", "close-plan", "close-done"])
        self.assertEqual(re.findall(r'class="main"[^>]*>([^<]+)', page), ["Write my first post"])

    def test_a_post_that_waits_leads_to_its_review_page(self):
        page = self.closing(look_over="Look over your first post")
        self.assertEqual(re.findall(r'id="(close-(?:look|first|plan|done))"', page), ["close-look", "close-plan", "close-done"])
        self.assertEqual(re.findall(r'class="main"[^>]*href="([^"]+)"[^>]*>([^<]+)', page), [("/b/stride/", "Look over your first post")])
        self.assertEqual(page.count('class="main"'), 1)

    def test_each_choice_gives_its_sentence_and_lets_the_assistant_go_on(self):
        for press, choice, words in (("close-first", "first-post", "FIRST"), ("close-plan", "plan", "MONTH")):
            after = self.after(press, choice)
            self.assertIn('id="close-ask">%s</p>' % words, after)
            self.assertIn('id="close-copy">Copy</button>', after)
        self.assertNotIn("close-ask", self.after("close-done", "done"))

    def after(self, press, choice):
        posts, page = self.closing(press)
        self.assertEqual(posts, [["closing", {"choice": choice}]])
        return page

    def test_what_counts_as_confirmed(self):
        def none(**answers):
            return S.nothing_confirmed({"answers": answers})
        self.assertTrue(none())
        self.assertTrue(none(name={"status": "skipped"}, positioning={"parked": True}, starter_pack=dict(YES, id="fitness")))
        self.assertFalse(none(teach={"myths": [dict(YES, id="m", value="x")]}))
        self.assertFalse(none(influences={"status": "unconfirmed", "items": [dict(YES, id="i", name="Ada")]}))

    def test_every_layout_uses_it(self):
        for name in ("steps.html", "one-page.html"):
            text = (STATIC / name).read_text(encoding="utf-8")
            self.assertIn("esc(V.doneTitle())", text, name)
            self.assertIn('$("done-title").textContent = V.doneTitle();', text, name)
        self.assertIn('if (s.nothing_confirmed) { title = "You haven’t confirmed any answers yet"',
                      (STATIC / "index.html").read_text(encoding="utf-8"))


def with_material(**answers):
    intake = S.blank_intake()
    intake["answers"] = dict(answers, inventory={"made": "2026-12-24T09:00", "fields": {}, "sources": [
        {"id": "src-1", "name": "About.txt", "kind": "text", "status": "read"}]})
    return intake


FOUND = """
  ["found-start", "found-more", "found-more-panel", "found-copy"].forEach((id) => el(id));
  el("start-what", %s); el("start-where", %s); el("start-web", %s);
  window.V2.wireFound(() => done(posts));
"""


def boxes(start, **typed):
    return FOUND % tuple(json.dumps(typed.get(k, start.get(k, ""))) for k in ("what", "where", "website"))


@needs_flask
class TestAddMoreMaterialSaysWhatItDoes(unittest.TestCase):
    LABEL = "Add more material (opens a folder on this computer)"

    def test_the_button_says_it_before_it_is_pressed(self):
        self.assertIn(">%s</button>" % self.LABEL, run_page(self, with_material(), "done(window.V2.foundHTML());"))

    def test_closing_the_panel_opens_nothing(self):
        # The request is answered inside the script: nothing reaches this computer's own folder window.
        seen = run_page(self, with_material(), boxes({}) + """
          const b = EL["found-more"], out = [];
          b.onclick(); out.push(b.textContent, posts.length); b.onclick(); out.push(b.textContent, posts.length);
          done(out.concat(posts[0][0]));""")
        self.assertEqual(seen, ["Close this", 1, self.LABEL, 1, "open-material"])


@needs_flask
class TestTheTownIsKept(BrandCase):
    def start_questions(self, start, **typed):
        """Press "Review your five steps" on "What we found"; returns what the page sent."""
        return run_page(self, with_material(business_start=start), boxes(start, **typed) + 'EL["found-start"].onclick();')

    def test_what_they_told_the_chat_reaches_the_brand_and_its_summary(self):
        from smf.onboarding_page import server
        sent = self.start_questions(TOLD)
        self.assertEqual([path for path, _ in sent], ["answer"])
        # The page's own request, through the page's own server, into a brand.
        intake = with_material(**json.loads(json.dumps(FULL)))
        intake["answers"]["business_start"] = TOLD
        session = S.new_session(8652, intake)
        self.assertNotIn("location", to_brand.build(intake)[1].get("business", {}))
        r = server.create_app(session["code"]).test_client().post(
            "/%s/api/answer" % session["code"], json=sent[0][1], headers={"Host": "127.0.0.1:8652"})
        self.assertEqual(r.status_code, 200, r.get_json())
        b, _ = self.build_brand(S.load_intake(session)["answers"])
        self.assertEqual(b.data["business"]["location"], "Larkhollow, Vermont")
        self.assertEqual(sent[0][1]["answer"]["source"], "draft")                # unchanged, so not marked as edited
        self.assertIn("Where: Larkhollow, Vermont", Path(summary.build(b.id)).read_text(encoding="utf-8"))

    def test_a_town_typed_over_a_website_guess_is_kept(self):
        guess = dict(TOLD, origin="website")
        sent = self.start_questions(guess, where="Quillport")
        self.assertEqual(sent[0][1]["answer"]["where"], "Quillport")
        self.assertEqual(sent[0][1]["answer"]["status"], "confirmed")

    def test_a_website_guess_nobody_touched_stays_a_guess(self):
        self.assertEqual(self.start_questions(dict(TOLD, origin="website")), [])

    def test_nothing_is_sent_twice_or_when_there_is_nothing(self):
        self.assertEqual(self.start_questions(dict(TOLD, status="confirmed")), [])
        self.assertEqual(self.start_questions({}), [])

    def test_start_still_saves_the_first_screen(self):
        sent = run_page(self, S.blank_intake(), boxes({}, what="Zzz", where="Quillport") + """
          el("start"); window.V2.wireFirstScreen(() => done(posts)); EL.start.onclick();""")
        self.assertEqual(sent, [["answer", {"key": "business_start", "answer": {
            "status": "confirmed", "source": "typed", "origin": "person", "what": "Zzz", "where": "Quillport"}, "seen": ""}]])


if __name__ == "__main__":
    unittest.main()
