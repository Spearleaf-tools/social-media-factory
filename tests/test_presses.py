"""The buttons, pressed on the page as it is drawn: what each one sends, and what it says.

    python -m unittest tests.test_presses -v

Node draws the real page (tests/mini_page.js) from the server's own answers, a press goes through the page's own code, and
what the page would have sent is sent on to the real server. Every brand, script and film here is invented.
"""
from __future__ import annotations

import json
import os
import shutil
import unittest
from pathlib import Path

from smf.studio import earlier as E
from tests.test_control_room import REL
from tests.test_guidance import Drawn
from tests.test_mission import BAKERY, MissionCase, needs_flask, work

NODE = shutil.which("node")
# What every press here can use. `press` is a click as the page hears it; `sent` is every change the page asked for.
HANDS = """
  const wait = (ms = 0) => new Promise(go => setTimeout(go, ms)), sent = [], items = %s, answer = %s;
  const asked = fetch; let news = null, get = null;                           // changes what the next answers say; answers an address by itself
  fetch = async (url, how) => {
    if (how && how.method) { sent.push([url, JSON.parse(how.body)]); await wait(answer.slow || 0);
      const said = answer[url] || {id: 'ev' + sent.length, client: scope, digest: 'after' + sent.length};
      return {ok: !said.error, status: said.error ? 409 : 200, json: async () => said}; }
    const own = get && await get(url); if (own) return {ok: !own.error, status: own.error ? 409 : 200, json: async () => own};
    const id = url.startsWith('api/item') && new URLSearchParams(url.split('?')[1]).get('id');
    return id ? {ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(items[id]))}
      : asked(url.replace(/\\?refresh=.*$/, '')).then(r => ({...r, json: async () => { const j = JSON.parse(JSON.stringify(await r.json())); if (news) news(j, url); return j; }})); };
  const press = async (el, more) => { if (!el) throw new Error('that button is not on the page');
    let on = true; for (const f of document.heard.click) if (on) f({target: el, detail: 1, preventDefault() {}, stopImmediatePropagation() { on = false; }, ...more});
    await wait(); await wait(); await wait(); };
  const key = (k, more) => { let on = true; for (const f of document.heard[(more || {}).kind || 'keydown']) if (on)
    f({key: k, target: document.body, repeat: false, preventDefault() {}, stopImmediatePropagation() { on = false; }, ...more}); };
  const open = async (hash, brand) => { scope = brand || scope; location.hash = hash; render(); await wait(); await wait(); };
  const said = () => $('#toast').hidden ? '' : $('#toast').textContent;
  // mini_page.js knows no innerText: here a paragraph ends its line, as in a browser.
  Object.defineProperty(Object.getPrototypeOf(document.body), 'innerText', {get() { return this.kids.map(k => typeof k === 'string' ? k : k.innerText + (k.tag === 'p' ? '\\n' : '')).join(''); }});
  const type = (doc, words) => { const el = $(`[data-doc="${doc}"]`), vis = $(`[data-doc="${doc}vis"]`); if (vis) vis.innerHTML = esc(vis.textContent);
    el.innerHTML = words.split('\\n\\n').map(p => `<p>${esc(p)}</p>`).join(''); document.heard.input.forEach(f => f({target: el})); };
  history.replaceState = (_state, _title, to) => { location.hash = to.slice(to.indexOf('#')); };
  const bar = () => $('#leavebar') && !$('#leavebar').hidden ? $('#leavebar').textContent : '';
"""


@needs_flask
@unittest.skipUnless(NODE, "Node draws the pages")
class PressCase(Drawn, MissionCase):
    def page(self, run, answers=None):
        """What `run` gives back after pressing things on Mission Control drawn from this brand as it stands."""
        snap = self.get("/api/snapshot?refresh=1")
        ids = [(c["key"], i["id"]) for c in snap["clients"] for b in c.get("batches", []) for i in b["items"]]
        items = {i: self.client.get("/api/item", query_string={"client": c, "id": i}).get_json() for c, i in ids}
        run = "(async () => { %s %s })()" % (HANDS % (json.dumps(items), json.dumps(answers or {})), run)
        return self.draw({"api/snapshot": snap}, run)

    def send(self, asked, status=200):
        """What the page asked for, sent to the real server."""
        for url, body in asked:
            answer = self.client.post("/" + url, json=body)
            self.assertEqual(answer.status_code, status, answer.get_json())


class TestABatchOnTheBoard(PressCase):
    def on_card(self, act, then=""):
        return self.page("""
          await open('#pipeline', '%s'); for (const x of cardsFor(inScope())) openCards.add(x.key); render();
          const button = () => $('[data-card-act="%s"]'); await press(button()); const list = $('#approvebar') ? $('#approvebar').textContent : '', words = button().textContent;
          %s return {list, words, sent, said: said()};""" % (BAKERY, act, then))

    def test_approve_all_lists_every_title_and_then_approves_them(self):
        self.bring([work(7), work(8, title="Loaf 8, again")])
        got = self.on_card("approve", "await press($('#approveYes'));")
        for title in ("Loaf 1", "Loaf 7", "Loaf 8, again"):
            self.assertIn(title, got["list"])
        self.assertEqual([(url, b["op"], sorted(b["ids"])) for url, b in got["sent"]],
                         [("api/action", "approve", ["earlier:old-1", "earlier:old-7", "earlier:old-8"])])
        self.assertEqual(sorted(got["sent"][0][1]["listed"]), sorted(got["sent"][0][1]["ids"]))     # so one that changes meanwhile is refused
        self.send(got["sent"])
        self.assertEqual({self.stage("earlier:old-%d" % n) for n in (1, 7, 8)}, {"approved"})

    def test_mark_filmed_and_ok_ask_once_more_and_then_do_it(self):
        self.film()
        for act, item, after in (("recorded", "earlier:old-2", "recorded"), ("ok", "video:" + REL, "finished")):
            got = self.on_card(act, "if (sent.length) throw new Error('sent before the second press'); await press(button());")
            self.assertTrue(got["words"].startswith("Yes, "), got["words"])
            self.assertEqual([(b["op"], b["ids"]) for _url, b in got["sent"]], [(act, [item])])
            self.send(got["sent"])
            self.assertEqual(self.stage(item), after)
        self.assertEqual(self.items()["video:" + REL]["flags"], ["ok to post"])


class TestNothingTypedIsLost(PressCase):
    # The ways out of a script in Script review, and where each one goes.
    WAYS = {"another script": "await press(document.querySelectorAll('.rvrow').find(r => !r.classList.contains('sel')));",
            "Next": "await press($('#rvNext'));", "a filter": "await press($('[data-rvfilter=\"all\"]'));",
            "another tab": "await go('#home');", "another brand": "setScope('stride-physio');"}
    START = """await open('#scripts', '%s'); rvSel = '%s|earlier:old-1'; render(); await wait(); await wait();
      type('review', 'My own words.'); """ % (BAKERY, BAKERY)

    def test_every_way_out_of_an_edited_script_asks_first(self):
        self.bring([work(7)])
        for name, way in self.WAYS.items():
            for answer in ("leaveSave", "leaveDrop", "leaveStay"):
                got = self.page(self.START + way + """
                  const asks = bar(), then = {hash: location.hash, sel: rvSel, scope, words: $('[data-doc="review"]').textContent, sent: sent.length};
                  await press($('#%s')); await wait(5); await wait(5);
                  return {asks, then, sent, hash: location.hash, sel: rvSel, scope, filter: rvFilter, edited: srEdited, asked: bar(), words: ($('[data-doc="review"]') || {}).textContent};""" % answer)
                with self.subTest(way=name, answer=answer):
                    self.assertIn('You changed "Loaf 1" and have not saved it.', got["asks"])
                    self.assertEqual(got["then"], {"hash": "#scripts", "sel": BAKERY + "|earlier:old-1", "scope": BAKERY, "words": "My own words.", "sent": 0})
                    self.assertEqual(got["asked"], "")
                    left = got["hash"] != "#scripts" or got["scope"] != BAKERY or got["sel"] != BAKERY + "|earlier:old-1" or got["filter"] == "all"
                    self.assertEqual((left, got["edited"]), (answer != "leaveStay", answer == "leaveStay"))
                    self.assertEqual([(url, b["id"], b["text"]) for url, b in got["sent"]],
                                     [("api/edit", "earlier:old-1", "My own words.")] if answer == "leaveSave" else [])
                    if answer == "leaveStay":
                        self.assertEqual(got["words"], "My own words.")
        self.send(self.page(self.START + self.WAYS["Next"] + "await press($('#leaveSave')); return sent;"))
        self.assertEqual(self.look("earlier:old-1")["script"], {"text": "My own words.", "visual": "A knife"})

    def test_after_dont_save_the_saved_words_are_on_the_screen_whatever_comes_next(self):
        """Every place that asks: the question answered "Don't save", and then what it led to is cancelled or refused."""
        look = "const now = () => [$('[data-doc=\"review\"]').textContent, $('#rvApprove').textContent, srEdited];"
        for way, then in (("await press($('#rvAll'));", "await press($('#approveNo'));"), ("await press($('[data-rvreason]'));", "")):
            for first, second in (("leaveDrop", None), ("leaveStay", "leaveDrop")):
                got = self.page(look + self.START + way + "await press($('#%s'));" % first + ("const typed = now(); %s await press($('#%s'));" % (way, second) if second else "const typed = null;")
                                + "await wait(5);" + then + "await wait(5); return {typed, now: now(), sent};", {"api/action": {"error": "No."}})
                self.assertEqual(got["now"], ["Words for loaf 1.", "Approve", False], way)
                self.assertEqual(got["typed"], ["My own words.", "Approve with my edits", True] if second else None)
                self.assertNotIn("api/edit", [url for url, _b in got["sent"]])
        got = self.page(look + self.START + "await press($('#rvAll')); await press($('#leaveDrop')); await press($('#approveNo')); const shown = now()[0]; await press($('#rvApprove')); return {shown, sent};")
        self.send(got["sent"])
        self.assertEqual((got["shown"], self.look("earlier:old-1")["script"]["text"], self.stage("earlier:old-1")), ("Words for loaf 1.", "Words for loaf 1.", "approved"))

    def test_words_typed_while_the_rest_is_saving_are_not_wiped_or_approved_without_them(self):
        got = self.page(self.START + "const p = press($('#rvApprove')); await wait(2); type('review', 'My own words, and more.'); await p; await wait(30);"
                        "const first = sent.map(x => x[0]), words = $('[data-doc=\"review\"]').textContent; await press($('#rvApprove')); await wait(30); return {first, words, seen: sent[1][1].seen, text: sent[1][1].text};",
                        {"slow": 10})
        self.assertEqual(got, {"first": ["api/edit"], "words": "My own words, and more.", "seen": "after1", "text": "My own words, and more."})

    def test_typing_the_same_words_again_asks_nothing(self):
        got = self.page(self.START.replace("My own words.", "Words for loaf 1.") + self.WAYS["another tab"] + "return [location.hash, bar(), sent];")
        self.assertEqual(got, ["#home", "", []])

    def test_a_press_that_draws_the_page_again_leaves_the_typing_where_it_is(self):
        got = self.page(self.START + "await load(true); await wait(); return [$('[data-doc=\"review\"]').textContent, srEdited, $('[data-rvfor]').dataset.rvdigest];")
        self.assertEqual(got, ["My own words.", True, self.look("earlier:old-1")["digest"]])

    def test_over_a_newer_version_nothing_is_saved_and_both_are_on_the_screen(self):
        old = self.look("earlier:old-1")["digest"]
        got = self.page(self.START + """
          items['earlier:old-1'].script.text = 'The newer words.'; items['earlier:old-1'].digest = 'newer';
          await press($('#rvApprove')); await wait(5); const words = $('[data-doc="review"]').textContent, kept = $('.keptbox').textContent;
          await press($('[data-kept-done]')); return {sent, words, kept, said: said(), after: !!$('.keptbox')};""",
                        {"api/edit": {"error": "This script was changed."}})
        self.assertEqual([(url, b["seen"]) for url, b in got["sent"]], [("api/edit", old)])            # and no yes was sent
        self.assertEqual((got["words"], got["after"]), ("The newer words.", False))
        self.assertIn("My own words.", got["kept"])
        self.assertIn("This script was changed.", got["said"])

    ON_SET = """localStorage.getItem = k => k === 'mc-shoot-%s' ? '["earlier:old-2","earlier:old-7"]' : null;
      shootMode = 'set'; await open('#shoot', '%s'); """ % (BAKERY, BAKERY)

    def test_on_set_the_words_are_saved_for_the_script_they_were_typed_on(self):
        self.bring([work(7, "approved")])
        for then in ("await press($('[data-pick=\"1\"]'));", "await press($('[data-take-again]'));", "await press($('[data-smode=\"plan\"]'));",
                     "await go('#home');", "setScope('stride-physio');", "await press($('[data-sview=\"line\"]'));", "await press($('[data-copy-one]'));"):
            got = self.page(self.ON_SET + "type('shoot', 'Said on set.');" + then + "await wait(5); return {sent, copied: said()};")
            edits = [b for url, b in got["sent"] if url == "api/edit"]
            self.assertEqual([(b["client"], b["id"], b["text"], b["seen"]) for b in edits],
                             [(BAKERY, "earlier:old-2", "Said on set.", self.look("earlier:old-2")["digest"])], then)
        self.send([("api/edit", edits[0])])
        self.assertEqual((self.look("earlier:old-2")["script"]["text"], self.stage("earlier:old-2")), ("Said on set.", "approved"))

    def test_the_next_change_on_set_is_typed_over_the_one_just_saved(self):
        got = self.page(self.ON_SET + "type('shoot', 'One.'); const first = flushShoot(); type('shoot', 'One two.'); await first; await flushShoot(); return sent;")
        self.assertEqual([(b["text"], b["seen"]) for _url, b in got], [("One.", self.look("earlier:old-2")["digest"]), ("One two.", "after1")])

    def test_a_change_undone_in_another_tab_does_not_refuse_the_next_one(self):
        old = self.look("earlier:old-2")["digest"]
        got = self.page(self.ON_SET + """type('shoot', 'First change.'); await flushShoot(); await load(true); await wait();
          const shown = $('[data-doc="shoot"]').textContent; type('shoot', 'Second change.'); await flushShoot(); return {shown, sent};""")      # the answers are still the script as it was, as after that undo
        self.assertEqual((got["shown"], [b["seen"] for _u, b in got["sent"]]), ("Words for loaf 2.", [old, old]))
        self.send(got["sent"][-1:])
        self.assertEqual(self.look("earlier:old-2")["script"]["text"], "Second change.")

    def test_a_page_drawn_again_while_words_are_saving_carries_on_from_them(self):
        got = self.page(self.ON_SET + """type('shoot', 'One.'); const first = flushShoot(); await wait(1); render(); await freshen(); render(); const shown = $('[data-doc="shoot"]').textContent;
          type('shoot', 'One two.'); await first; await flushShoot(); return {shown, sent};""", {"slow": 15})
        self.assertEqual((got["shown"], [b["seen"] for _u, b in got["sent"]]), ("One.", [self.look("earlier:old-2")["digest"], "after1"]))

    def test_a_good_take_waits_for_the_words_and_is_not_marked_without_them(self):
        good = "type('shoot', 'Said on set.'); await press($('[data-take-good]')); await wait(5); return {sent, said: said(), words: $('[data-doc=\"shoot\"]').textContent};"
        self.assertEqual([url for url, _b in self.page(self.ON_SET + good)["sent"]], ["api/edit", "api/action"])
        got = self.page(self.ON_SET + good, {"api/edit": {"error": "No answer."}})
        self.assertEqual({url for url, _b in got["sent"]}, {"api/edit"})
        self.assertIn("No answer.", got["said"])
        self.assertEqual(got["words"], "Said on set.")

    def test_missed_lines_and_takes_stay_with_their_brand_and_script(self):
        for one in (self.bakery, self.clinic):                          # one id in two brands
            Path(self.tmp.name, "same").write_text(json.dumps(work(20, "approved", words="A line of %s." % one.id)) + "\n", encoding="utf-8")
            E.bring_in(one, os.path.join(self.tmp.name, "same"), confirm=True)
        got = self.page("""localStorage.getItem = k => k.startsWith('mc-shoot-') ? '["earlier:old-20"]' : null; sup = true; shootMode = 'set';
          await open('#shoot', '%s'); await press($('.pane.sup .pl[data-k="0"]')); await press($('[data-take-again]')); await press($('.pane.sup .pl[data-k="0"]'));
          render(); const here = [$('#takeinfo').textContent, !!$('.pl.missed')];
          setScope('stride-physio'); await wait(); await wait(); const there = [$('#takeinfo').textContent, !!$('.takenotes'), !!$('.pl.missed')];
          await press($('[data-take-good]')); return {here, there, note: sent[sent.length - 1][1].note};""" % BAKERY)
        self.assertEqual(got["here"], ["Take 2 · 1 flagged", True])     # and a page drawn again keeps the mark
        self.assertEqual((got["there"], got["note"]), (["Take 1", False, False], "Good take on take 1"))


class TestWhoseItIsAndWhetherItWorked(PressCase):
    DAYS = """const days = (words, client) => ({start: '2029-12-30', days: 35, today: '2030-01-10', failed: [], failed_checked: null, could_not_read: [],
        posts: words ? [{client, day: '2030-01-12', time: '2030-01-12T10:00:00-05:00', platform: 'instagram', title: words, status: 'scheduled', says: 'Booked', caption: words, piece: 'x', brand: ''}] : []});
      const shown = () => $('#main').textContent; """

    def test_a_post_booked_while_the_calendar_is_open_shows_at_the_next_look(self):
        got = self.page(self.DAYS + """let booked = ''; get = url => url.startsWith('api/calendar') && days(booked, '%s');
          await open('#calendar', '%s'); const before = shown().includes('Rye tomorrow'); booked = 'Rye tomorrow';
          news = j => { j.generated = j.generated.slice(0, 17) + '59+00:00'; }; await load(); await wait(5); return [before, shown().includes('Rye tomorrow')];""" % (BAKERY, BAKERY))
        self.assertEqual(got, [False, True])

    def test_a_slow_answer_is_never_drawn_under_another_brands_name(self):
        for screen, late, mine in (("calendar", "days('Harbor only', '%s')" % BAKERY, "days('', 'stride-physio')"),
                                   ("history", "[{id: 'e1', ts: '2030-01-01T10:00:00Z', op: 'approve', client: '%s', items: ['x'], titles: ['Harbor only'], note: '', by: {kind: 'person', name: ''}}]" % BAKERY, "[]")):
            got = self.page(self.DAYS + """get = async url => { if (!url.startsWith('api/%s')) return null; if (url.includes('%s')) { await wait(25); return %s; } return %s; };
              await open('#%s', '%s'); setScope('stride-physio'); await wait(50); const after = shown(); setScope('%s'); await wait(60); return [after, shown()];"""
                            % (screen, BAKERY, late, mine, screen, BAKERY, BAKERY))
            self.assertNotIn("Harbor only", got[0], screen)
            self.assertNotIn("Loading", got[0], screen)
            self.assertIn("Harbor only", got[1], screen)

    def test_replies_in_any_order_only_ever_fill_their_own_brand(self):
        """Two brands asked for in turn, one looked at from Home in between, and the replies let go in every order."""
        for screen, answer in (("calendar", "days(who + ' only', who)"),
                               ("history", "[{id: 'e', ts: '2030-01-01T10:00:00Z', op: 'approve', client: who, items: ['x'], titles: [who + ' only'], note: '', by: {kind: 'person', name: ''}, can_undo: true}]"),
                               ("plan", "{clients: [{client: who, name: who, later: [], turned_down: [], could_not_read: [who + ' only'], runs: []}]}")):
            for order in ("[a, b]", "[b, a]"):
                got = self.page(self.DAYS + """const a = '%s', b = 'stride-physio', waiting = {}, reply = who => (%s);
                  get = url => url.startsWith('api/%s') ? new Promise(go => { const who = url.includes(a) ? a : b; (waiting[who] = waiting[who] || []).push(() => go(reply(who))); }) : null;
                  const let_go = async who => { (waiting[who] || []).splice(0).forEach(f => f()); await wait(3); };
                  await open('#%s', a); setScope(b); await wait(); await go('#home'); setScope(a); await wait();
                  for (const who of %s) await let_go(who);
                  const seen = []; for (const who of [b, a, b]) { await go('#home'); setScope(who); await go('#%s'); await let_go(a); await let_go(b);
                    seen.push([who, shown().includes(a + ' only'), shown().includes(b + ' only'), shown().includes('Loading')]); }
                  return seen;""" % (BAKERY, answer, screen, screen, order, screen))
                self.assertEqual(got, [["stride-physio", False, True, False], [BAKERY, True, False, False], ["stride-physio", False, True, False]], (screen, order))

    def test_history_left_before_its_answer_is_there_on_coming_back(self):
        got = self.page(self.DAYS + """let later; get = url => url.startsWith('api/history') && new Promise(go => { later = () => go([]); });
          await open('#history', '%s'); await go('#home'); setScope('stride-physio'); later(); await wait(3); setScope('%s'); await go('#history'); return shown().includes('Loading');""" % (BAKERY, BAKERY))
        self.assertFalse(got)

    def test_a_screen_whose_answer_failed_is_asked_for_again(self):
        for screen, answer in (("calendar", "days('', '')"), ("history", "[]")):
            got = self.page(self.DAYS + """let up = false; get = url => url.startsWith('api/%s') && (up ? %s : {error: 'No answer.'});
              await load(true); await open('#%s', '%s'); await wait(5); const first = shown(); up = true; await load(); await wait(5); return [first, shown(), said()];""" % (screen, answer, screen, BAKERY))
            self.assertIn("Loading", got[0], screen)
            self.assertNotIn("Loading", got[1], screen)

    def test_history_never_calls_a_damaged_record_nothing(self):
        self.write(self.bakery, ("_state", self.M.LOG), "{ half a line")
        run = "get = url => url.startsWith('api/history') && []; await open('#history', '%s'); return $('#main').textContent;"
        one, every = self.page(run % BAKERY), self.page(run % "all")
        self.assertIn("could not be read", one)
        self.assertNotIn("Nothing has changed yet", one)
        self.assertIn("Not the whole picture. Some files of maple-and-main (example) could not be read.", every)

    def test_an_undo_that_is_refused_says_why(self):
        got = self.page("""await open('#scripts', '%s'); await act('%s', 'approve', ['earlier:old-1']); await press($('#tUndo')); await $('#tUndo').onclick(); return said();"""
                        % (BAKERY, BAKERY), {"api/undo": {"error": "Something newer was decided on this one."}})
        self.assertEqual(got, "That was not undone: Something newer was decided on this one.")

    def test_a_take_note_that_did_not_save_is_not_called_saved(self):
        run = TestNothingTypedIsLost.ON_SET + "await press($('[data-take-again]')); await wait(5); return [said(), $('.takenotes').textContent];"
        self.assertEqual(self.page(run)[0], "Take 2. Notes from the last take are saved.")
        said, there = self.page(run, {"api/action": {"error": "The disk is full."}})
        self.assertIn("are not saved: The disk is full.", said)
        self.assertIn("Take 1: no notes", there)

    def test_one_yes_for_several_brands_is_counted_and_undone_as_one(self):
        self.film()
        for name in ("one", "two"):
            path = Path(self.clinic.path("Output", "video", "films", name, "film.mp4"))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode() * 90)
        undo = "const words = said(), before = sent.length; await $('#tUndo').onclick(); return {words, undone: sent.slice(before).map(([url, b]) => [url, b.client, b.event])};"
        got = self.page("await open('#final', 'all'); await press($('#fcAll')); await press($('#fcAll')); await wait(9);" + undo)
        self.assertTrue(got["words"].startswith("OK to post: 3 videos."), got["words"])
        self.assertEqual(sorted(got["undone"]), sorted([["api/undo", BAKERY, "ev1"], ["api/undo", "stride-physio", "ev2"]]))
        self.assertEqual(got["undone"][0][2], "ev2")                    # the newest first
        got = self.page("await open('#scripts', 'all'); await sendApproval([{client: '%s', id: 'earlier:old-1', digest: 'a'}, {client: 'stride-physio', id: 'x', digest: 'b'}], '');" % BAKERY + undo)
        self.assertTrue(got["words"].startswith("Approved 2 items."), got["words"])
        self.assertEqual(len(got["undone"]), 2)

    def test_the_two_empty_screens_name_the_brand(self):
        for screen in ("shoot", "scripts"):
            says = self.page("await open('#%s', 'stride-physio'); return $('#main [data-say]').dataset.say;" % screen)
            self.assertTrue(says.startswith("For %s, " % self.clinic.name), says)

    def test_the_calendar_and_the_board_say_which_posts_the_person_puts_up(self):
        self.batch(self.bakery, [self.post(self.bakery, "h", text="Put me up.", status="exported", approved=False, when="2099-01-12T15:00:00Z")], "h.json")
        got = self.page(self.DAYS + """const one = (status, at, title) => ({...days(title, '%s').posts[0], status, at, time: '2099-01-12T10:00:00-05:00', day: '2099-01-12', says: status, piece: title});
          let posts = [one('by-hand', '10:00', 'Put me up'), one('posted', '', 'Went up')];
          get = url => url.startsWith('api/calendar') && {...days('', ''), start: '2098-12-28', month: '2099-01', today: '2099-01-12', posts};
          await open('#calendar', '%s'); const alone = $('#main .sub').textContent, what = $('.ckey').textContent, cell = $('.cday.has').textContent;
          posts = [...posts, one('scheduled', '09:00', 'Booked')]; calFor = null; render(); await wait(5); const both = $('#main .sub').textContent;
          await open('#pipeline', '%s'); return {alone, key: what, cell, both, card: document.querySelectorAll('.card2').map(c => c.textContent).filter(t => t.includes('by hand')).length};"""
                        % (BAKERY, BAKERY, BAKERY))
        self.assertEqual(got["alone"], "1 to post by hand · 1 went out")
        self.assertEqual(got["both"], "1 booked · 1 to post by hand · 1 went out")
        self.assertIn("For you to post by hand", got["key"])
        self.assertIn("Went upInstagram", got["cell"].replace(" ", "").replace("Wentup", "Went up"))          # no "12:00 AM"
        self.assertNotIn("12:00 AM", got["cell"])
        self.assertEqual(got["card"], 1)

    def test_a_day_saved_for_one_brand_never_draws_its_posts_under_another(self):
        got = self.page(self.DAYS + """const own = who => ({...days(who + ' only', who), month: '2030-01', waiting: [{...days(who + ' only', who).posts[0], id: 'x', rev: 0, batch: 'w.json', day: ''}]});
          let slow = false; get = async url => { if (!url.startsWith('api/calendar')) return null; if (slow) await wait(40); return own(url.includes('%s') ? '%s' : 'stride-physio'); };
          await open('#calendar', '%s'); await press($('.cday[data-day="2030-01-15"]')); const click = press($('.copen [data-give]'));
          slow = true; await go('#home'); setScope('stride-physio'); await click; await wait(9); await go('#calendar'); await wait(3); const early = shown(); await wait(60); return [early, shown()];"""
                        % (BAKERY, BAKERY, BAKERY), {"api/day": {"id": "ev9", "when": "2030-01-15 09:00", "check": []}})
        self.assertNotIn(BAKERY + " only", got[0])
        self.assertIn("stride-physio only", got[1])

    def test_a_page_newer_than_the_running_app_says_to_open_it_again(self):
        got = self.page(self.DAYS + """get = url => url.startsWith('api/calendar') && days('Rye', '%s'); await open('#calendar', '%s'); return [shown(), !!$('[data-month]')];""" % (BAKERY, BAKERY))
        self.assertIn("open it again to see the other months", got[0])
        self.assertFalse(got[1])

    def test_a_month_is_opened_and_an_approved_post_is_given_a_day(self):
        got = self.page(self.DAYS + """const months = [], one = id => ({...days(id, '%s').posts[0], id, rev: 3, batch: 'w.json', status: 'planned', says: 'Approved, not booked yet'});
          get = url => { if (!url.startsWith('api/calendar')) return null; months.push(new URLSearchParams(url.split('?')[1]).get('month'));
            return {...days('', ''), start: '2098-12-28', month: '2099-01', today: '2099-01-12', ahead: [{month: '2099-03', posts: 4}],
              posts: [{...one('Buns'), day: '2099-01-20', time: '2099-01-20T10:00:00-05:00', at: '10:00'}], waiting: [{...one('Rye'), day: ''}, {...one('Buns'), day: '2099-01-20'}]}; };
          await open('#calendar', '%s'); const sub = $('#main .sub').textContent, ahead = $('#ahead').textContent;
          await press($('.cday[data-day="2099-01-20"]')); const there = $('.copen').textContent, say = $('.copen [data-say]').dataset.say;
          await press(document.querySelectorAll('.copen [data-give]').find(b => !('timed' in b.dataset))); await wait(9);
          await press($('#ahead [data-month="2099-03"]')); const coming = $('#main h1').textContent + ' ' + $('#main .sub').textContent; await wait(5);
          return {coming, sub, ahead, there, say, asked: months, sent: sent.filter(([url]) => url === 'api/day').map(([, b]) => b), said: said()};""" % (BAKERY, BAKERY), {"api/day": {"id": "ev9", "when": "2099-01-20 09:00", "check": []}})
        self.assertEqual(got["coming"], "March 2099 Loading…")                  # a press is answered at once
        self.assertEqual(got["sub"], "1 approved, not booked yet")
        self.assertIn("March 4", got["ahead"].replace("\u00a0", " "))
        for words in ("Rye", "Put it on this day", "Change the time", "nothing goes out until"):
            self.assertIn(words, got["there"])
        self.assertIn("book the approved posts planned for Tuesday, January 20", got["say"])
        self.assertEqual(got["sent"], [{"client": BAKERY, "batch": "w.json", "id": "Rye", "rev": 3, "day": "2099-01-20", "at": ""}])
        self.assertEqual((got["asked"][0], got["asked"][-1]), ("", "2099-03"))

    SHEET = """const kept = {}; localStorage.getItem = k => k in kept ? kept[k] : null; localStorage.setItem = (k, v) => { kept[k] = v; };
      clientOf('%s').sheet = {day: '2099-01-12', ids: ['earlier:old-7', 'earlier:old-2']}; shootMode = 'plan'; const plan = () => planIds().join(' '); """ % BAKERY

    def test_the_filming_sheet_is_the_shoot_until_the_person_makes_their_own(self):
        self.bring([work(7, "approved"), work(8, "approved")])
        got = self.page(self.SHEET + """await open('#shoot', '%s'); const out = [plan(), $('#main').textContent.includes('scripts on your filming sheet for Monday, January 12')];
          await press($('[data-plan-rm="earlier:old-7"]')); out.push(plan()); await press($('[data-plan-rm="earlier:old-2"]')); out.push(plan());
          await press($('[data-plan-add="earlier:old-8"]')); out.push(plan()); await press($('[data-use-sheet]')); out.push(plan()); return out;""" % BAKERY)
        both = "earlier:old-7 earlier:old-2"
        self.assertEqual(got, [both, True, "earlier:old-2", "", "earlier:old-8", both])
        old = self.page(self.SHEET + """kept['mc-shoot-%s'] = '["earlier:old-3"]'; await open('#shoot', '%s'); const was = plan();
          kept['mc-shoot-%s'] = '["earlier:old-8"]'; return [was, plan()];""" % (BAKERY, BAKERY, BAKERY))
        self.assertEqual(old, [both, "earlier:old-8"])                  # a shoot filmed long ago gives way; one they made stays

    def test_the_brand_in_the_address_is_read_once(self):
        got = self.page("""const went = []; history.replaceState = (_s, _t, to) => went.push(to); const kept = {}; localStorage.setItem = (k, v) => { kept[k] = v; };
          location.search = '?client=stride-physio&plan=a,b&mode=set'; location.hash = '#shoot'; await load(true); return {went, kept: kept['mc-scope'], scope};""")
        self.assertEqual(got, {"went": ["/?mode=set#shoot"], "kept": "stride-physio", "scope": "stride-physio"})


class TestTheFinalCheck(PressCase):
    def films(self):
        """Two finished films waiting."""
        self.film()
        path = Path(self.bakery.path("Output", "video", "films", "rolls", "film.mp4"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"another film" * 90)

    def test_one_press_is_one_yes_for_the_video_that_was_on_screen(self):
        self.films()
        for hands in ("for (let i = 0; i < 9; i++) { key('a', {repeat: i > 0}); await wait(3); }",
                      "key('a'); key('a'); await wait(30); key('a');",             # it never came up
                      "press($('#fcOk')); await press($('#fcOk'), {detail: 2});",
                      "await press($('#fcOk')); await press($('#fcOk'), {detail: 2});",
                      "press($('#fcOk')); press($('#fcOk')); press($('[data-fcreason]'));"):
            got = self.page("await open('#final', '%s'); const was = $('[data-fcfor]').dataset.fcfor; %s await wait(40); return {was, sent};" % (BAKERY, hands), {"slow": 5})
            self.assertEqual(len(got["sent"]), 1, hands)
            body, item = got["sent"][0][1], got["was"].split("|", 1)[1]
            self.assertEqual((body["op"], body["seen"]), ("ok", {item: self.items()[item]["sha256"]}))
        got = self.page("await open('#final', '%s'); key('a'); await wait(5); key('a', {kind: 'keyup'}); key('a'); await wait(5); return sent.length;" % BAKERY)
        self.assertEqual(got, 2)

    def test_the_page_is_not_drawn_again_under_a_video_or_when_there_is_no_news(self):
        self.films()
        got = self.page("""await load(true); await open('#final', '%s'); const v = $('#main video'), out = {}, still = () => $('#main video') === v;
          await load(); out.no_news = still();
          v.paused = false; v.currentTime = 12; news = j => { j.clients[0].items_total = 99; };
          await load(); out.playing = still(); v.paused = true; await load(); out.halfway = still();
          v.ended = true; await load(); out.over = still(); return out;""" % BAKERY)
        self.assertEqual(got, {"no_news": True, "playing": True, "halfway": True, "over": False})

    def test_a_wide_video_gets_a_wide_frame_and_is_shown_whole(self):
        self.films()
        got = self.page("""await open('#final', '%s'); const v = $('#main video'), out = {fit: v.at.style, was: $('[data-fcfor]').className};
          Object.assign(v, {videoWidth: 1280, videoHeight: 720}); document.heard.loadedmetadata.forEach(f => f({target: v}));
          return {...out, now: $('[data-fcfor]').className, ratio: v.closest('.screen').style.aspectRatio, tag: $('.shape').textContent};""" % BAKERY)
        self.assertIn("object-fit:contain", got.pop("fit"))
        self.assertEqual(got, {"was": "rv", "now": "rv wide", "ratio": "1280 / 720", "tag": "16:9"})

    def test_a_video_that_is_not_on_screen_yet_gets_no_yes(self):
        self.films()
        got = self.page("scope = '%s'; location.hash = '#final'; render(); key('a'); await wait(5); return [sent.length, said()];" % BAKERY)
        self.assertEqual((got[0], "still loading" in got[1]), (0, True))

    def test_every_button_for_a_video_says_which_one_it_saw(self):
        self.films()
        seen = {i: x["sha256"] for i, x in self.items().items() if i.startswith("video:")}
        for hands in ("await open('#final', '%s'); await press($('#fcAll')); await press($('#fcAll'));",
                      "await open('#pipeline', '%s'); for (const x of cardsFor(inScope())) openCards.add(x.key); render(); const b = () => $('[data-card-act=\"ok\"]'); await press(b()); await press(b());"):
            self.assertEqual([b["seen"] for _url, b in self.page(hands % BAKERY + "return sent;")], [seen])
        for hands, op in (("await open('#final', '%s'); await press($('[data-fcreason]'));", "changes"),
                          ("await open('#pipeline', '%s'); for (const x of cardsFor(inScope())) openCards.add(x.key); render(); await press($('[data-item-act=\"ok\"]'));", "ok")):
            [[_url, body]] = self.page(hands % BAKERY + "return sent;")
            self.assertEqual((body["op"], body["seen"]), (op, {body["ids"][0]: seen[body["ids"][0]]}))


if __name__ == "__main__":
    unittest.main()
