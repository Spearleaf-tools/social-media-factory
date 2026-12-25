"""Setting up a brand: what somebody confirmed is never lost, from the page to the brand's own files.

    python -m unittest tests.test_night_setup -v

The page runs for real, in a hidden browser, inside a Mission Control on a free port. No window opens, nothing on this
computer is opened, and every brand and answer is invented.
"""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from smf import backup, brands
from smf.onboarding_page import secrets_check, session as S, to_brand
from tests.test_one_door import DoorCase, needs_flask, said

try:
    from playwright.sync_api import Error as BrowserError, sync_playwright
except ImportError:                                             # installed by `factory.py setup`
    sync_playwright = None


def yes(**k):
    return dict(k, status="confirmed", source="typed", origin="person")


class Tab:
    """One browser tab on the setup page, past its first screen."""
    def __init__(self, context, url, start="#start"):
        self.page = context.new_page()
        self.page.route("**/api/open-*", lambda r: r.abort())
        self.page.goto(url)
        self.page.locator(start).click()
        self.page.wait_for_selector("#top:not([hidden])")

    def go(self, field):
        self.field = field
        self.page.click("#open-map")
        self.page.locator('#map [data-to="%s"]' % field).first.click()
        self.page.wait_for_selector('[data-field="%s"]' % field)

    def box(self, part):
        return self.page.locator("#f-%s-%s" % (self.field, part))

    def pick(self, group, value):
        self.box(group).locator('[data-val="%s"]' % value).click()

    def press(self, what="confirm"):
        """Press a button and wait until the page has saved and moved on, or has said why not."""
        self.page.click('[data-field="%s"] [data-act=%s]' % (self.field, what))
        self.page.wait_for_function("""f => { const b = document.querySelector('[data-field="' + f + '"]');
            const e = b && b.querySelector('.error:not([hidden])'); return !b || (e && e.textContent); }""", arg=self.field)

    def said(self):
        shown = self.page.locator('[data-field="%s"] .error:not([hidden])' % self.field)
        return shown.inner_text() if shown.count() else ""

    def answer(self, field, press="confirm", **boxes):
        self.go(field)
        for part, words in boxes.items():
            self.box(part).fill(words)
        self.press(press)


@needs_flask
@unittest.skipUnless(sync_playwright, "The hidden browser is installed by `python factory.py setup`")
class PageCase(DoorCase):
    def setUp(self):
        super().setUp()
        self.pw = sync_playwright().start()
        self.addCleanup(self.pw.stop)
        try:
            self.browser_ = self.pw.chromium.launch(headless=True)
        except BrowserError:
            self.skipTest("the hidden browser is not on this computer")
        self.addCleanup(self.browser_.close)

    def open(self, **kw):
        """A setup, open: its address."""
        return self.onboard(**dict({"draft": None}, **kw))[0]["url"]

    def tab(self, url, own=False):
        """A tab. `own`: in another browser, with nothing kept from the first."""
        if own or not hasattr(self, "context"):
            self.context = self.browser_.new_context()
        return Tab(self.context, url)

    def answers(self):
        return S.load_intake(S.load_session())["answers"]


class TestTwoTabs(PageCase):
    def test_an_older_tab_adds_to_the_answers_and_never_wipes_them(self):
        url = self.open()
        first, older = self.tab(url), self.tab(url)
        first.answer("audience_who", value="Busy parents in Leeds who want real bread")
        first.answer("audience_questions", questions="Is it vegan?\nHow long does it keep?")
        first.answer("known_for", value="Bread worth queueing for")
        older.answer("audience_way", in_the_way="No time")
        older.go("home")
        older.pick("medium", "video")
        older.press()
        got = self.answers()
        self.assertEqual((got["audience"]["value"], got["audience"]["questions"], got["audience"]["in_the_way"]),
                         ("Busy parents in Leeds who want real bread", ["Is it vegan?", "How long does it keep?"], ["No time"]))
        self.assertEqual((got["positioning"]["known_for"]["value"], got["positioning"]["home_medium"]["value"]),
                         ("Bread worth queueing for", "video"))
        older.page.click("#open-map")                                               # setting the strategy part aside keeps it too
        older.page.locator('#map [data-to="story"]').first.click()
        first.answer("story", catalyst="Every shop sold the same loaf.")
        older.page.click("#park")
        older.page.wait_for_function("() => window.V2.parked()")
        self.assertEqual(self.answers()["positioning"]["story"]["catalyst"], "Every shop sold the same loaf.")

    def test_the_same_question_answered_in_both_keeps_the_saved_one_and_shows_the_other(self):
        url = self.open()
        first, older = self.tab(url), self.tab(url)
        first.go("voice_samples")
        older.go("voice_samples")
        first.box("s0-text").fill("Rye is out at seven.")
        first.press()
        older.box("s0-text").fill("We bake at four.")
        older.press()
        self.assertEqual([x["text"] for x in self.answers()["voice_samples"]], ["Rye is out at seven."])
        self.assertIn("in another tab", older.said())
        self.assertIn("We bake at four.", older.said())
        self.assertEqual(older.box("s0-text").input_value(), "Rye is out at seven.")
        older.page.locator("[data-field] [data-add]").click()                       # and it can be added to what is there
        older.box("s1-text").fill("We bake at four.")
        older.press()
        self.assertEqual([x["text"] for x in self.answers()["voice_samples"]], ["Rye is out at seven.", "We bake at four."])

    def test_a_save_without_the_mark_still_works_and_a_wrong_one_is_refused(self):
        self.open()
        put = lambda **more: self.ask("POST", self.inside("api/answer"), dict({"key": "goal", "answer": yes(value="leads")}, **more))[0]
        self.assertEqual(put(), 200)                                                # the first page's design sends none
        self.assertEqual(put(seen=""), 409)
        self.assertEqual(put(seen=S.answer_stamp(self.answers()["goal"])), 200)


class TestLists(PageCase):
    def test_one_of_a_full_list_can_be_replaced(self):
        tab = self.tab(self.open())
        tab.go("for_against")
        add = tab.page.locator("#f-for_against-for-items + [data-add]")
        tab.box("for-i0-value").fill("Honest bread")
        add.click()
        tab.box("for-i1-value").fill("Slow mornings")
        self.assertFalse(add.is_visible())
        tab.press()
        tab.go("for_against")
        self.assertFalse(add.is_visible())
        tab.page.locator("#f-for_against-for-items .item").nth(1).locator("[data-remove]").click()
        self.assertTrue(add.is_visible())                                           # at once, not after a save
        tab.press()
        tab.go("for_against")
        add.click()
        tab.page.locator("#f-for_against-for-items .item").nth(1).locator("input").first.fill("Local flour")
        tab.press()
        self.assertEqual([x["value"] for x in self.answers()["positioning"]["for"] if not x.get("remove")], ["Honest bread", "Local flour"])
        self.assertIn("Remove one first", S.validate_answer("positioning", {"for": [yes(id="a%d" % n, value="x") for n in range(3)]})[0])

    def test_for_the_chat_is_told_to_the_chat(self):
        url = self.open()
        tab = self.tab(url)
        tab.go("mistakes")
        tab.box("i0-value").fill("Rushing")
        for field in ("mistakes", "steps"):
            tab.go(field)
            tab.page.click('[data-field="%s"] [data-act=chat]' % field)
            tab.page.wait_for_selector('[data-field="%s"] .note' % field)
        fresh = self.tab(url, own=True)
        fresh.go("mistakes")
        self.assertIn("answer this one in the chat", fresh.page.locator('[data-field="mistakes"] .note').inner_text())
        self.assertEqual(fresh.box("i0-value").input_value(), "Rushing")
        fresh.press()                                                               # answered here after all
        self.assertEqual(S.load_intake(S.load_session())["for_chat"], ["steps"])
        self.finish()
        code, words = said("onboard-page", "--brand-answers", os.path.join(self.tmp.name, "out.json"))
        self.assertEqual(code, 0, words)
        self.assertIn('ask it now: "What are the steps to the result', words)
        self.assertNotIn("mistakes do they make", words)

    def test_an_ordinary_link_is_saved(self):
        tab = self.tab(self.open())
        tab.answer("name", value="Blue Door Bakery")
        tab.answer("handle", handle="linktr.ee/bluedoorbakery2024")
        self.assertEqual(self.answers()["name"]["handle"], "linktr.ee/bluedoorbakery2024")


class TestThePageItself(PageCase):
    def test_typing_that_looks_like_a_tag_is_kept_as_words(self):
        url = self.open()
        tab = self.tab(url)
        words = "Hi <first name>, <img src=x onerror=\"window.ran = 1\">"
        tab.go("why_started")
        tab.box("value").fill(words)
        tab.go("voice_samples")
        tab.box("s0-text").fill(words)
        tab.go("name")
        tab.page.wait_for_function("() => fetch(location.pathname + 'api/session').then(r => r.json()).then(s => Object.keys(s.typing).length === 2)")
        again = self.tab(url, own=True)
        for field, box in (("why_started", "value"), ("voice_samples", "s0-text")):
            again.go(field)
            self.assertEqual(again.box(box).input_value(), words)
        self.assertIsNone(again.page.evaluate("() => window.ran || null"))

    def test_an_offer_can_say_where_and_what_next(self):
        tab = self.tab(self.open())
        tab.answer("rung_main", name="Saturday class", link="maple.example/classes", cta="Book a spot on our website")
        [offer] = self.answers()["ladder"]
        self.assertEqual((offer["link"], offer["call_to_action"]), ("maple.example/classes", "Book a spot on our website"))
        built = to_brand.build(dict(S.load_intake(S.load_session()), state="complete"))[1]["offers"][0]
        self.assertEqual((built["link"], built["call_to_action"]), ("maple.example/classes", "Book a spot on our website"))

    def test_the_rules_question_asks_for_the_claim_itself(self):
        tab = self.tab(self.open())
        tab.go("rules")
        self.assertIn("Type the claim itself", tab.page.locator('[data-field="rules"]').inner_text())
        for pack in S.starter_packs()["packs"]:
            for claim in pack["suggestions"]["rules"]:
                self.assertNotRegex(claim, r"(?i)^(never|don.t|do not|no |only|keep|follow|describe)", pack["id"])

    def test_the_ending_shows_the_sample_picture_and_says_what_it_is(self):
        brand = brands.load(brands.list_brands()[0])
        url = self.open(brand=brand.id)
        self.finish()
        picture = Path(brand.path("Output", "visuals", "demo", "1.png"))
        picture.parent.mkdir(parents=True, exist_ok=True)
        page = self.browser_.new_page()
        page.set_viewport_size({"width": 40, "height": 40})
        picture.write_bytes(page.screenshot())
        S.set_result({"version": 1, "ok": True, "message": "Ready.", "brand": brand.id, "demo_image": os.path.relpath(picture, brands.ROOT)})
        page.goto(url)
        page.wait_for_function("() => { const i = document.querySelector('.sampled img'); return i && i.complete && i.naturalWidth === 40; }")
        self.assertIn("Its words are only there to fill it", page.locator(".sampled").inner_text())


class TestTodoAndQuotes(unittest.TestCase):
    def test_todo_in_a_sentence_is_a_word(self):
        for text in ("Enviamos TODO tipo de paquetes", "Lo horneamos TODO en casa.", "Hacemos TODO"):
            self.assertTrue(brands.answered(text), text)
            self.assertEqual(brands._markers_in(text), [])
        blank = brands.blank_master("x-y", "XY")
        for text in ("TODO", " TODO ", "TODO: who you reach", "- TODO", "Price: TODO", "(TODO)", "| TODO | x |", S.WITHDRAWN_TODO,
                     blank["business"]["what_we_do"], blank["business"]["industry"], blank["audience"]["who"], blank["voice"]["register"]):
            self.assertFalse(brands.answered(text), text)

    def quote(self, value, excerpt, **more):
        return dict({"quoted": True, "origin": "document", "generator": "claude-from-document", "refs": ["src-1 p.1"], "said_by": "owner",
                     "excerpt": excerpt, "value": value, "source": "draft", "status": "unconfirmed"}, **more)

    def test_a_quote_is_compared_in_any_alphabet(self):
        ru, ja, cafe = "\u041c\u044b \u043f\u0435\u0447\u0451\u043c \u043a\u0430\u0436\u0434\u043e\u0435 \u0443\u0442\u0440\u043e", "\u6bce\u671d\u30d1\u30f3\u3092\u713c\u304d\u307e\u3059\u3002", "Notre caf\u00e9 est ouvert"
        for good, passage in ((ru[3:], ru), ("\u30d1\u30f3\u3092\u713c\u304d\u307e\u3059", ja), ("cafe\u0301 est ouvert", cafe)):
            self.assertEqual(S.quote_problems(self.quote(good, passage)), [], good)
        for invented, passage in (("\u041c\u044b \u043d\u0438\u043a\u043e\u0433\u0434\u0430", ru), ("\u5316\u5b66\u8abf\u5473\u6599\u306f\u60aa", ja), ("\u2026", ja)):
            self.assertTrue(S.quote_problems(self.quote(invented, passage)), invented)
            with self.assertRaises(S.SessionError):
                S.intake_from_draft({"answers": {"positioning": {"core_belief": self.quote(invented, passage)}}})
            old = {"core_belief": self.quote(invented, passage, status="confirmed", accepted=True)}
            self.assertEqual(S.validate_answer("positioning", old), [])             # on file since an earlier version: still opens


@needs_flask
class TestPlainSentences(DoorCase):
    def test_no_command_shows_a_trace(self):
        path = os.path.join(self.tmp.name, "answers.json")
        bakery = brands.list_brands()[0]
        for words in (["--brand", "nope"], ["--keep-answers", "nope"], ["--material", "nope"], ["--dont-use", "src-1", "--brand", "nope"],
                      ["--proof-added", "a", "b", "--brand", "nope"]):
            code, out = said("onboard-page", *words)
            self.assertEqual((code, "no brand called 'nope'" in out), (1, True), out)
        for text in (None, "", "{", "[1]", "7"):
            if text is not None:
                Path(path).write_text(text, encoding="utf-8")
            for command in (["new-brand", "--name", "Kayak Hire"], ["update-brand", "--brand", bakery]):
                code, out = said(*command, "--answers", path)
                self.assertEqual((code, out.startswith("The answers file")), (1, True), out)
        self.assertNotIn("kayak-hire", brands.list_brands())
        settings = brands.load(bakery).path(brands.MASTER)
        Path(settings).write_text(Path(settings).read_text(encoding="utf-8").replace('"name"', '"nam"', 1), encoding="utf-8")
        code, out = said("onboard-page", "--brand", bakery, "--no-browser")
        self.assertEqual((code, "not ready to use yet" in out), (1, True), out)


class TestWhatIsAKey(unittest.TestCase):
    def test_links_handles_and_opening_hours_are_not(self):
        for text in ("linktr.ee/bluedoorbakery2024", "@the.blue.door.bakery.2024", "blumen-mueller24.de/termin-buchen",
                     "Open Mon-Fri/7am-3pm/Sat-8am-1pm since 2011", "the-blue-door-bakery-of-leeds-2024", "kaffeehaus-am-markt24.at/reservierung"):
            self.assertFalse(secrets_check.looks_secret(text), text)

    def test_keys_still_are(self):
        for text in ("7f3c9a1e-4b2d-48f6-9e05-c1d8b73a26f4", "a1b2-c3d4-e5f6-a7b8-c9d0-1234", "abcd1234-efgh5678-ijkl9012",  # gitleaks:allow (made up)
                     "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV", "wJalrXUtnFEMI/K7MDENG/bPxRfiCY9EXAMPLEKEY",  # gitleaks:allow (made up)
                     "XKCD-9ABC-EFGH-1234-5678-JKLM", "zq8lp2vr7tn4kw9ms1hd6fb3.x9k2m4n7", "xkcdbdfg-qwrtplkj-zxcvbnmm-2024"):  # gitleaks:allow (made up)
            self.assertTrue(secrets_check.looks_secret(text), text)


class TestShortAnswersAndOtherAlphabets(unittest.TestCase):
    def built(self, **answers):
        return to_brand.build(dict(S.blank_intake(), state="complete", answers=answers))

    def test_what_they_said_about_customers_counts_when_the_first_line_is_short(self):
        objection = yes(id="obj-1", value="Too dear", reply="Two days of work")
        _n, got, notes, _v = self.built(audience=yes(value="Dog lover", questions=["Is it safe?"], in_the_way=["Time"], objections=[objection]))
        self.assertEqual((got["audience"]["questions_they_ask"], got["audience"]["problems"], got["audience"]["objections"][0]["value"]),
                         (["Is it safe?"], ["Time"], "Too dear"))
        self.assertNotIn("who", got["audience"])
        self.assertIn("Dog lover", " ".join(notes))
        waiting = dict(value="Dog owners nearby", status="unconfirmed", source="draft", origin="chat", objections=[objection])
        self.assertEqual(list(self.built(audience=waiting)[1]["audience"]), ["objections"])

    def test_a_whole_phrase_in_japanese_is_enough(self):
        got = self.built(what_you_do=yes(value="\u624b\u4f5c\u308a\u30d1\u30f3\u306e\u5e97\u3067\u3059"), audience=yes(value="\u8fd1\u6240\u306e\u5bb6\u65cf\u9023\u308c"))[1]
        self.assertEqual((got["business"]["what_we_do"], got["audience"]["who"]), ("\u624b\u4f5c\u308a\u30d1\u30f3\u306e\u5e97\u3067\u3059", "\u8fd1\u6240\u306e\u5bb6\u65cf\u9023\u308c"))
        self.assertEqual([p for p in brands.validate(dict(brands.blank_master("x-y", "XY"), **{"audience": dict(got["audience"], problems=[])}))[0]], [])


@needs_flask
class TestBrandIds(DoorCase):
    def new(self, name, *more):
        code, words = said("new-brand", "--name", name, *more)
        return words.split("(id: ")[1].split(")")[0] if code == 0 else words

    def test_any_name_gets_an_id_that_works_everywhere(self):
        long = "Fleur-de-lys-long-company-brand-for-all-birds"
        for name, wanted in (("\u041a\u0430\u0444\u0435 \u041b\u0443\u043d\u0430", "brand"), ("\u5bff\u53f8\u592a\u90ce", "brand-2"), ("Caf\u00e9 M\u00fcller", "cafe-muller"),
                             ("\u00c9t\u00e9", "ete"), ("X", "brand-x"), ("Sm\u00f8rrebr\u00f8d & Co", "smorrebrod-co"), (long, "fleur-de-lys-long-company-brand-for-all"),
                             (long + " two", "fleur-de-lys-long-company-brand-for-a-2"), ("Cafe Muller", "cafe-muller-2")):
            self.assertEqual(self.new(name), wanted, name)
            self.assertTrue(brands.BRAND_ID.match(wanted))
            code, words = said("backup", "--brand", wanted)
            self.assertIn("no private home yet", words)
        self.assertIn("--id", self.new("caf\u00e9  m\u00fcller"))                         # the very same name: never a second one by accident
        self.assertEqual(self.new("Caf\u00e9 M\u00fcller", "--id", "muller-west"), "muller-west")

    def test_the_same_name_is_never_a_second_brand_whatever_its_id(self):
        brands.create("caf-m-ller", "Caf\u00e9 M\u00fcller")                           # as an earlier version spelled it
        for name in ("Caf\u00e9 M\u00fcller", "cafe\u0301  mu\u0308ller"):
            self.assertIn("'caf-m-ller' already exists", self.new(name))
        self.assertNotIn("cafe-muller", brands.list_brands())

    def test_a_folder_somebody_left_is_never_a_new_brands(self):
        for left in ("brand", "brand-2"):
            path = Path(brands.CLIENT_DIR, left, "Brand", "voice-samples.md")
            path.parent.mkdir(parents=True)
            path.write_text("Writing from the previous owner.", encoding="utf-8")
        self.assertEqual(self.new("\u6d77\u9bae\u98df\u5802"), "brand-3")
        self.assertEqual(S.brand_samples(brands.load("brand-3")), [])
        Path(brands.CLIENT_DIR, "tide", "Studio").mkdir(parents=True)               # empty folders of a try that failed are nobody's
        self.assertEqual(self.new("Tide"), "tide")

    def test_an_older_id_still_works(self):
        for old in ("caf-m-ller", "fleur-de-lys-long-company-brand-for-all-", "a" * 41):
            brands.create(old, "Older " + old[:5])
            self.assertIn("no private home yet", said("backup", "--brand", old)[1])
        self.assertEqual(backup.main(["--brand", "../other"]), 1)


class TestSkip(PageCase):
    def test_skip_moves_past_a_confirmed_answer_and_never_takes_it_away(self):
        tab = self.tab(self.open())
        tab.answer("what_you_do", value="Sourdough, and weekend classes for home bakers.")
        tab.answer("voice_samples", **{"s0-text": "Rye is out at seven."})
        tab.answer("beliefs", core="Bread takes two days.")
        tab.answer("rung_main", name="Saturday class")
        tab.answer("rules", hated_words="artisanal")
        tab.go("identities")
        tab.pick("kinds", "person")
        tab.box("person-name").fill("Ada Finch")
        tab.press()
        tab.go("colours")
        tab.press()
        before = self.answers()
        for field in ("what_you_do", "voice_samples", "beliefs", "rung_main", "rules", "identities", "colours"):
            tab.go(field)
            tab.press("skip")
            self.assertEqual(self.answers(), before, field)
        tab.answer("why_started", "skip")                                           # a question with no answer is still skipped
        self.assertEqual(self.answers()["why_started"]["status"], "skipped")

    def test_two_people_are_two_people(self):
        self.two = brands.update(self.brand_id(), {"identities": [
            {"id": "ada", "kind": "person", "display_name": "Ada Finch"}, {"id": "sam", "kind": "person", "display_name": "Sam Rook", "role": "Baker"}]})
        people = [i["id"] for i in self.two.data["identities"]]
        tab = self.tab(self.open(brand=self.two.id))
        tab.go("identities")
        tab.box("sam-name").fill("Samantha Rook")
        tab.box("sam-role").fill("")
        self.assertIn("S-A-M-A-N-T-H-A", tab.box("sam-spelled").inner_text())
        tab.press()
        got = {x["id"]: x for x in self.answers()["identities"]}
        self.assertEqual((sorted(got), got["ada"]["name"], got["sam"]["name"], got["sam"]["role"]), (sorted(people), "Ada Finch", "Samantha Rook", ""))
        tab.go("goal_platforms")
        self.assertEqual(tab.page.locator("#f-goal_platforms-plat-ada").count(), 1)
        self.assertEqual(tab.page.locator("#f-goal_platforms-plat-sam").count(), 1)

    def test_what_the_page_never_showed_is_never_emptied(self):
        brand = brands.update(self.brand_id(), {"identities": [{"id": "company", "kind": "company", "display_name": "Maple", "role": "Head office",
                                                                "credential_line": "Family owned", "handle": "@maple"}]})
        tab = self.tab(self.open(brand=brand.id))
        tab.go("identities")
        self.assertEqual(tab.box("company-role").count(), 0)
        tab.box("company-handle").fill("")                                          # this one is on the page
        tab.press()
        company = next(x for x in self.answers()["identities"] if x["id"] == "company")
        self.assertEqual((company["role"], company["video_line"], company["handle"]), ("Head office", "Family owned", ""))
        got = to_brand.build(dict(S.load_intake(S.load_session()), state="complete"), current=brand.data)[1]
        after = next(i for i in brands.update(brand.id, got).data["identities"] if i["id"] == "company")
        self.assertEqual((after["role"], after["credential_line"], after["handle"]), ("Head office", "Family owned", ""))

    def test_a_speaker_tapped_and_not_named_is_said(self):
        tab = self.tab(self.open())
        tab.go("identities")
        tab.pick("kinds", "person")
        tab.box("person-name").fill("Ada Finch")
        tab.pick("kinds", "company")
        tab.press()
        self.assertIn("Type a name for \u201cThe company\u201d", tab.said())
        self.assertNotIn("identities", self.answers())
        tab.pick("kinds", "company")
        tab.press()
        self.assertEqual([x["name"] for x in self.answers()["identities"]], ["Ada Finch"])

    def test_skip_keeps_what_the_brand_already_has(self):
        brand = brands.load(self.brand_id())
        tab = self.tab(self.open(brand=brand.id))
        for field in ("what_you_do", "identities"):
            tab.go(field)
            tab.press("skip")
        self.assertEqual(self.answers()["what_you_do"]["value"], brand.data["business"]["what_we_do"])
        self.assertTrue(self.answers()["identities"])

    def brand_id(self):
        return brands.list_brands()[0]


@needs_flask
class BrandPage(DoorCase):
    """An existing brand's page, answered through its own address, with the chat's commands beside it."""
    def setUp(self):
        super().setUp()
        self.id = brands.list_brands()[0]
        self.out = os.path.join(self.tmp.name, "brand-answers.json")

    def brand(self):
        return brands.load(self.id)

    def say(self, key, value, status=200):
        got = self.ask("POST", self.inside("api/answer"), {"key": key, "answer": value})
        self.assertEqual(got[0], status, got[1])

    def view(self):
        return json.loads(self.ask("GET", self.inside("api/session"))[1])

    def built(self):
        """Finish, and what --brand-answers makes of it."""
        self.finish()
        code, words = said("onboard-page", "--brand-answers", self.out)
        self.assertEqual(code, 0, words)
        return S.read_json(self.out)

    def update(self):
        """What the chat does next: the brand's settings, its voice samples file, and the kept answers."""
        self.built()
        code, words = said("update-brand", "--brand", self.id, "--answers", self.out)
        self.assertEqual(code, 0, words)
        samples = Path(self.out[:-5] + "-voice-samples.md")
        if samples.exists():
            Path(self.brand().path("Brand", "voice-samples.md")).write_bytes(samples.read_bytes())
        self.assertEqual(said("onboard-page", "--keep-answers", self.id)[0], 0)

    def samples(self, text=None):
        path = Path(self.brand().path("Brand", "voice-samples.md"))
        if text is not None:
            path.write_text(text, encoding="utf-8")
        return path.read_text(encoding="utf-8")


class TestAnswersThatNeverReachedTheBrand(BrandPage):
    def test_a_change_in_the_chat_keeps_what_was_confirmed_on_the_page(self):
        self.onboard(draft=None, brand=self.id)
        self.say("why_started", yes(value="Named in honor of my old shop"))
        self.say("what_you_do", yes(value="Bread that takes two days, and classes."))
        self.say("goal", yes(value="leads"))
        mark = S.setup_mark(S.load_session()["intake"])
        self.finish()
        brands.update(self.id, {"business": {"what_we_do": "Bread, cakes and classes for home bakers."}, "goal": "reach",
                                "style": {"banned_words": ["delve"]}})
        code, words = said("onboard-page", "--brand-answers", self.out)
        self.assertEqual((code, "keeps the person's answers" in words), (1, True), words)
        self.onboard(draft=None, brand=self.id)                                     # exactly what that sentence says to do
        got = self.view()
        self.assertEqual((got["answers"]["why_started"]["value"], got["answers"]["why_started"]["status"]), ("Named in honor of my old shop", "confirmed"))
        self.assertEqual(got["answers"]["what_you_do"]["value"], "Bread, cakes and classes for home bakers.")
        self.assertIn("Bread that takes two days, and classes.", json.dumps(got["candidates"]["what_you_do"]))
        self.assertEqual((got["answers"]["goal"]["value"], got["answers"]["goal"]["status"]), ("leads", "unconfirmed"))
        self.assertEqual(got["answers"]["rules"]["hated_words"], ["delve"])
        self.assertEqual(S.setup_mark(S.load_session()["intake"]), mark)            # the same setup, not one more of it
        self.assertEqual(self.built()["person"]["why_started"], "Named in honor of my old shop")

    def test_reopening_by_its_mark_after_a_change_in_the_chat_can_be_confirmed_again(self):
        first, _runner, _out = self.onboard(draft=None, brand=self.id)
        self.say("why_started", yes(value="Named in honor of my old shop"))
        brands.update(self.id, {"style": {"banned_words": ["delve"]}})
        self.say("capacity", yes(hours_per_week=3), 409)
        self.onboard(draft=None, setup=S.setup_mark(first["intake"]))
        self.assertEqual(self.view()["answers"]["why_started"]["value"], "Named in honor of my old shop")
        self.say("capacity", yes(hours_per_week=3))

    def test_a_setup_an_earlier_version_left_behind_is_carried_on_with(self):
        self.onboard(draft=None, brand=self.id)
        self.say("why_started", yes(value="Named in honor of my old shop"))
        self.say("what_you_do", yes(value="Bread that takes two days, and classes."))
        at = S.load_session()["intake"]
        old = S.read_json(at)
        for k in ("touched", "opened_baseline"):
            old.pop(k, None)
        S.write_json(at, old)
        brands.update(self.id, {"business": {"what_we_do": "Bread, cakes and classes for home bakers."}})
        again = S.reopen_intake(self.brand(), pending=S.pending_setup(self.brand())[1])
        self.assertEqual(again["answers"]["why_started"]["value"], "Named in honor of my old shop")
        self.assertIn("Bread that takes two days, and classes.", json.dumps(again["candidates"]))
        self.assertEqual(again["answers"]["name"]["value"], self.brand().name)

    def test_once_built_the_kept_answers_are_the_ones(self):
        self.onboard(draft=None, brand=self.id)
        self.say("why_started", yes(value="Named in honor of my old shop"))
        self.update()
        self.assertIsNone(S.pending_setup(self.brand()))
        self.onboard(draft=None, brand=self.id)                                     # looked at, and nothing changed
        self.assertIsNone(S.pending_setup(self.brand()))
        self.assertEqual(self.view()["answers"]["why_started"]["value"], "Named in honor of my old shop")


OWN_FILE = """# Maple & Main: how we talk

---

**A note for the class**

Your dough is not late.
It is cold.

---

Rye is out at seven.
"""


class TestClearing(PageCase, BrandPage):
    """Emptied on the page, confirmed and built: gone from the brand."""
    def test_what_is_emptied_leaves_the_brand(self):
        brands.update(self.id, {
            "offers": [{"id": "class", "rung": "main", "name": "Saturday class", "what": "Bake two loaves", "price": "$180"}],
            "never_mention": ["Old Mill"], "style": {"banned_words": ["delve"]}, "compliance": {"drop_terms": ["cures"]},
            "audience": {"problems": ["No time"], "questions_they_ask": ["Is it vegan?"], "objections": [{"id": "obj-1", "value": "Too dear", "reply": "Two days of work"}]},
            "voice": {"do": ["Give the number"]}, "person": {"why_started": "My gran."}, "capacity": {"hours_per_week": 3, "helpers": "Sam"},
            "positioning": {"core_belief": {"id": "core-belief", "value": "Time is an ingredient", "experience": "My first loaf"}},
            "visual": {"font_preference": {"heading": "Georgia"}, "handle": "@maple"}, "business": {"location": "Leeds"}})
        tab = Tab(self.browser_.new_context(), self.open(brand=self.id))
        for field, boxes in (("rung_main", {"price": "", "line": ""}), ("rules", {"never_name": "", "hated_words": "", "never_claim": ""}),
                             ("audience_way", {"in_the_way": ""}), ("audience_questions", {"questions": ""}), ("objections", {"i0-reply": ""}),
                             ("voice", {"do": ""}), ("why_started", {"value": ""}), ("capacity", {"hours_per_week": "", "helpers": ""}),
                             ("beliefs", {"core-exp": ""}), ("name", {}), ("handle", {"handle": ""})):
            tab.answer(field, **boxes)
            if tab.said():                                                          # "this also confirms ...": a second press says yes
                tab.press()
        tab.go("colours")
        tab.page.locator("details.more > summary").click()
        tab.box("font-heading").select_option("")
        tab.press()
        self.update()
        d = self.brand().data
        offer = next(o for o in d["offers"] if o["id"] == "class")
        self.assertEqual((offer["name"], offer["price"], offer["what"]), ("Saturday class", "", ""))
        self.assertEqual((d["never_mention"], d["style"]["banned_words"], d["compliance"]["drop_terms"]), ([], [], []))
        self.assertEqual((d["audience"]["problems"], d["audience"]["questions_they_ask"], d["audience"]["objections"][0]["reply"]), ([], [], ""))
        self.assertEqual((d["voice"]["do"], d["person"]["why_started"], d["capacity"]), ([], "", {"hours_per_week": None, "helpers": ""}))
        self.assertEqual((d["positioning"]["core_belief"]["value"], d["positioning"]["core_belief"]["experience"]), ("Time is an ingredient", ""))
        self.assertEqual((d["visual"]["font_preference"]["heading"], d["visual"]["handle"], d["business"]["location"]), ("", "", "Leeds"))
        self.assertEqual(brands.validate(d)[0], [])

    def test_the_first_screen_can_be_emptied_and_a_place_to_post_untapped(self):
        who = self.brand().data["identities"][0]["id"]
        brands.update(self.id, {"business": {"industry": "bakery", "location": "Leeds", "website": "maple.example"},
                                "intended_platforms": {"by_speaker": {who: ["instagram"]}, "other": "Pinterest"}})
        page = self.browser_.new_context().new_page()
        page.goto(self.open(brand=self.id))
        page.fill("#start-where", "")
        page.click("#start")
        page.wait_for_selector("#top:not([hidden])")
        tab = Tab.__new__(Tab)
        tab.page = page
        tab.answer("identities")
        tab.go("goal_platforms")
        tab.pick("plat-" + who, "instagram")
        tab.pick("make", "posts")
        tab.box("plat-other").fill("")
        tab.press()
        self.update()
        d = self.brand().data
        self.assertEqual((d["business"]["location"], d["business"]["website"]), ("", "maple.example"))
        self.assertEqual((d["intended_platforms"]["by_speaker"][who], d["intended_platforms"]["other"]), ([], ""))


class TestOneAnswerChangesOneThing(BrandPage):
    def test_settings_changed_in_the_chat_survive_every_later_update(self):
        self.onboard(draft=None, brand=self.id)
        name = self.brand().name
        self.say("name", dict(yes(value=name), tapped=True))
        self.say("colours", yes(background="#FFFFFF", text="#111111", accent="#C2410C"))
        self.say("rules", dict(yes(industry="health", hated_words=["delve"]), tapped=True))
        self.say("deep", {"person": yes(values=["Honesty"])})
        self.update()
        mine = {"visual": {"wordmark": "MAPLE", "colors": {"surface": "#EEEEEE"}}, "own_brands": [name, "The Bread School"],
                "compliance": {"hold_terms": ["organic"], "pack": "generic"}, "person": {"values": ["Honesty", "Patience"]}}
        brands.update(self.id, mine)
        for turn in range(2):                                                       # and the next time too
            self.onboard(draft=None, brand=self.id)
            self.say("why_started", yes(value="Reason %d" % turn))
            self.update()
            d = self.brand().data
            self.assertEqual(d["person"], {"why_started": "Reason %d" % turn, "values": ["Honesty", "Patience"]})
            self.assertEqual((d["visual"]["wordmark"], d["visual"]["colors"]["surface"], d["own_brands"][-1]), ("MAPLE", "#EEEEEE", "The Bread School"))
            self.assertEqual((d["business"]["regulated"], d["compliance"]["pack"]), ("health", "generic"))

    def test_a_new_name_is_the_brands_name(self):
        was = self.brand()
        self.onboard(draft=None, brand=self.id)
        self.say("name", dict(yes(value="Tern & Tide"), tapped=True))
        self.update()
        now = self.brand()
        self.assertEqual((now.id, now.name, now.data["visual"]["wordmark"]), (was.id, "Tern & Tide", "Tern & Tide"))
        self.assertEqual(now.data["own_brands"], was.data["own_brands"] + ["Tern & Tide"])

    def test_choosing_an_older_value_again_after_the_chat_changed_it_is_kept(self):
        self.onboard(draft=None, brand=self.id)
        self.say("why_started", yes(value="The first reason"))
        self.update()
        brands.update(self.id, {"person": {"why_started": "The chat's reason"}})
        self.onboard(draft=None, brand=self.id)
        self.say("why_started", yes(value="The first reason"))
        self.update()
        self.assertEqual(self.brand().data["person"]["why_started"], "The first reason")


class TestDontUseReachesEverySetup(BrandPage):
    """A file marked "don't use" while another setup of the brand waits: its words never come back through that one."""
    WORDS = "We make pearl necklaces by hand."

    def setUp(self):
        super().setUp()
        draft = {"answers": {"why_started": {"value": self.WORDS, "source": "draft", "status": "unconfirmed", "origin": "document", "refs": ["src-1 p.3"]},
                             "inventory": {"sources": [{"id": "src-1", "name": "Old.pdf", "kind": "pdf", "status": "read"}]}}}
        self.onboard(draft=draft, brand=self.id)
        self.update()
        first, _runner, _out = self.onboard(draft=None, brand=self.id)
        self.at = first["intake"]
        self.say("why_started", dict(self.view()["answers"]["why_started"], status="confirmed"))
        self.say("capacity", yes(hours_per_week=3))
        self.before = S.read_json(self.at)
        self.onboard(draft=None)                                                    # another setup is on the page now
        self.assertEqual(said("onboard-page", "--dont-use", "src-1", "--brand", self.id)[0], 0)

    def clean(self, answers):
        self.assertNotIn(self.WORDS, json.dumps(answers))
        self.assertTrue(answers["inventory"]["sources"][0]["dont_use"])
        self.assertEqual(answers["capacity"]["hours_per_week"], 3)                  # what came from them stays

    def test_the_waiting_setup_is_cleaned_at_once(self):
        self.clean(S.read_json(self.at)["answers"])

    def test_one_an_earlier_version_left_uncleaned_is_cleaned_when_it_is_opened_built_or_kept(self):
        for how in ("brand", "setup"):
            S.write_json(self.at, self.before)
            self.onboard(draft=None, **{how: self.id if how == "brand" else S.setup_mark(self.at)})
            self.clean(self.view()["answers"])
            self.assertNotIn(self.WORDS, json.dumps(self.view()))
        S.write_json(self.at, dict(self.before, state="complete"))
        code, words = said("onboard-page", "--brand-answers", self.out, "--setup", S.setup_mark(self.at))
        self.assertEqual((code, self.WORDS in Path(self.out).read_text(encoding="utf-8")), (0, False), words)
        S.keep_answers(self.brand(), dict(self.before, state="complete"))
        kept = S.read_json(S.brand_answers_path(self.brand()))
        self.clean(kept["answers"])
        self.assertEqual(kept["withdrawals"]["src-1"]["status"], "done")


class TestTypingFromAWithdrawnFile(PageCase, BrandPage):
    """What was typed over a file's words goes with the file. What somebody typed themselves, or from another file, stays."""
    def doc(self, src, **k):
        return dict(k, source="draft", status="unconfirmed", origin="document", refs=["%s p.3" % src])

    def drafted(self, answers):
        """The brand with these drafts kept and waiting, and its page open again on them."""
        self.onboard(brand=self.id, draft={"answers": answers})
        self.update()
        return self.onboard(draft=None, brand=self.id)[0]

    def withdraw(self):
        self.onboard(draft=None)                                                    # another setup is on the page now
        code, words = said("onboard-page", "--dont-use", "src-1", "--brand", self.id)
        self.assertEqual(code, 0, words)

    def typed_on_the_page(self, tab, n):
        tab.page.wait_for_function("n => fetch(location.pathname + 'api/session').then(r => r.json()).then(s => Object.keys(s.typing).length === n)", arg=n)

    def test_only_what_came_from_it_goes_and_it_cannot_be_confirmed_as_their_own(self):
        brands.update(self.id, {"person": {"why_started": ""}})
        first = self.drafted({
            "capacity": self.doc("src-1", helpers="Two pearl stringers"),
            "voice": self.doc("src-1", register="We speak softly of pearls."),
            "teach": {"mistakes": [self.doc("src-1", id="m-1", value="Storing pearls in plastic"), self.doc("src-10", id="m-2", value="Washing them hot")]},
            "deep": {"alternatives": self.doc("src-10", value=["Plastic beads"])},
            "inventory": {"sources": [{"id": s, "name": s + ".pdf", "kind": "pdf", "status": "read"} for s in ("src-1", "src-10")]}})
        # The voice was read back from the brand, so the file's words wait beside it: they are used, then changed.
        tab = Tab(self.browser_.new_context(), first["url"], "#found-start")
        tab.go("capacity")
        self.assertEqual(tab.box("helpers").input_value(), "Two pearl stringers")
        tab.box("helpers").fill("Two pearl stringers!")
        tab.box("hours_per_week").fill("4")
        tab.go("voice")
        tab.page.locator("[data-cand-use]").first.click()
        tab.box("register").fill("We speak softly of pearls!")
        tab.go("mistakes")
        rows = tab.page.locator("#f-mistakes-items .item")
        rows.nth(0).locator("input").fill("Storing pearls in plastic bags")
        rows.nth(1).locator("input").fill("Washing them hot, every day")
        tab.page.locator("#f-mistakes-items + [data-add]").click()
        rows.nth(2).locator("input").fill("My own one")
        tab.go("d_alternatives")
        tab.box("value").fill("Plastic beads\nMy sister's shop")
        tab.go("why_started")
        tab.box("value").fill("src-1 is what my sister called the store.")          # the id in somebody's own words is only words
        tab.go("name")
        self.typed_on_the_page(tab, 5)
        self.withdraw()
        waiting = S.read_json(first["intake"])
        self.assertNotRegex(json.dumps([waiting["typing"], waiting["answers"], waiting["candidates"]]), "(?i)pearl stringers|softly of pearls|Storing pearls")
        self.assertIn("Two pearl stringers!", json.dumps(waiting["restricted"]["src-1"]))    # kept aside, never shown
        again = Tab(self.browser_.new_context(), self.onboard(draft=None, brand=self.id)[0]["url"], "#found-start")
        self.assertNotIn("pearl stringers", json.dumps(self.view()))
        again.go("capacity")
        self.assertEqual((again.box("helpers").input_value(), again.box("hours_per_week").input_value()), ("", "4"))
        again.go("voice")
        self.assertNotIn("pearls", again.box("register").input_value())
        again.go("mistakes")
        self.assertEqual(again.page.locator("#f-mistakes-items .item input").evaluate_all("all => all.map(x => x.value)"), ["Washing them hot, every day", "My own one"])
        again.go("d_alternatives")
        self.assertIn("My sister's shop", again.box("value").input_value())
        again.go("why_started")
        self.assertEqual(again.box("value").input_value(), "src-1 is what my sister called the store.")

    def test_a_tab_open_since_before_cannot_put_the_words_back(self):
        first = self.drafted({
            "capacity": self.doc("src-1", helpers="Two pearl stringers"),
            "inventory": {"sources": [{"id": "src-1", "name": "Old.pdf", "kind": "pdf", "status": "read"}]}})
        tab = Tab(self.browser_.new_context(), first["url"], "#found-start")
        tab.go("capacity")
        self.assertEqual(said("onboard-page", "--dont-use", "src-1", "--brand", self.id)[0], 0)
        tab.box("helpers").fill("Two pearl stringers!")
        tab.page.wait_for_selector('[data-field="capacity"] .error:not([hidden])')
        self.assertIn("marked \"don't use\"", tab.said())
        self.assertNotIn("capacity", self.view()["typing"])


class TestADraftNobodyCouldSee(PageCase):
    def test_what_no_box_shows_is_not_confirmed_with_the_rest(self):
        site = dict(status="unconfirmed", source="draft", origin="website", refs=["website: /about"])
        url = self.open(draft={"answers": {
            "identities": [dict(site, id="company", kind="company", name="Oak Studio", role="Licensed by Oak Council", video_line="Award winner")],
            "ladder": [dict(site, rung="free", name="Care card", price="$5", keyword="OAK", keyword_ready=True)],
            "deep": {"look": dict(site, likes=["Plain"], fonts={"display": "Oak Sans"})}}})
        tab = self.tab(url)
        for field in ("identities", "rung_free", "d_look"):
            tab.answer(field)
        got = self.answers()
        self.assertEqual((got["identities"][0]["status"], got["ladder"][0]["status"], got["deep"]["look"]["likes"]), ("confirmed", "confirmed", ["Plain"]))
        for words in ("Licensed", "Award", "$5", "OAK", "Oak Sans"):
            self.assertNotIn(words, json.dumps(got))


class TestACompanyUnderANewName(BrandPage):
    def test_it_keeps_its_handle_on_the_pictures(self):
        brands.update(self.id, {"identities": [{"id": "company", "kind": "company", "display_name": "Oak Studio", "handle": "@oakstudio", "role": "Main office"}],
                                "visual": {"handle": "oakstudio"}})
        chat = os.path.join(self.tmp.name, "chat.json")

        def renamed(name, **more):
            S.write_json(chat, dict(S.blank_intake(), state="complete", answers={"identities": [dict(yes(id="company", kind="company", name=name), tapped=True, **more)]}))
            self.assertEqual(said("onboard-page", "--brand-answers", self.out, "--answers-file", chat, "--brand", self.id)[0], 0)
            d = brands.update(self.id, S.read_json(self.out)).data
            return next(i for i in d["identities"] if i["id"] == "company"), d["visual"]["handle"]
        company, picture = renamed("Oak Studio West")
        self.assertEqual((company["display_name"], company["handle"], company["role"], picture), ("Oak Studio West", "@oakstudio", "Main office", "oakstudio"))
        self.assertEqual(renamed("Oak Studio West", handle="")[1], "")              # emptied on purpose still clears it
        got = to_brand.build(dict(S.blank_intake(self.id), answers={"identities": [dict(yes(id="company", kind="company", name="Oak"), tapped=True)]}),
                             current=self.brand().data)[1]
        self.assertNotIn("handle", got.get("visual", {}))


class TestAnotherOfferInTheSamePlace(BrandPage):
    def merged(self, old, **new):
        kept = dict(S.blank_intake(self.id), state="complete", answers={"ladder": [old]}, opened_fingerprint="x")
        S.keep_answers(self.brand(), kept)
        got = S.onto_kept(self.brand(), {"answers": {"ladder": [yes(rung="main", **new)]}})
        return next(x for x in got["answers"]["ladder"] if x["rung"] == "main"), got

    def test_a_suggestion_nobody_said_yes_to_is_kept_beside_it(self):
        offer, got = self.merged({"rung": "main", "name": "Weekend class", "price": "$750", "link": "old.example", "status": "unconfirmed",
                                  "source": "draft", "origin": "website"}, name="Evening class")
        self.assertEqual(offer, yes(rung="main", name="Evening class"))
        self.assertIn("$750", json.dumps(got["candidates"]["ladder"]))

    def test_none_yet_gives_way_to_a_named_offer(self):
        offer, got = self.merged(yes(rung="main", none_yet=True), name="Evening class")
        self.assertNotIn("none_yet", offer)
        built = to_brand.build(dict(got, state="complete"), current=self.brand().data)[1]["offers"]
        self.assertIn("Evening class", [o.get("name") for o in built])

    def test_the_same_offer_is_added_to_and_another_one_starts_clean(self):
        old = yes(rung="main", id="class", name="Class", price="$180")
        self.assertEqual(self.merged(old, name="class", line="Bake two loaves")[0]["price"], "$180")
        self.assertEqual(self.merged(old, price="$190")[0]["name"], "Class")
        other = self.merged(old, name="Evening class")[0]
        self.assertEqual((other.get("price"), other.get("id")), (None, None))


class TestAQuestionOrTwoInTheChat(BrandPage):
    def setUp(self):
        super().setUp()
        self.onboard(draft=None, brand=self.id)
        self.say("rules", dict(yes(industry="health", hated_words=["delve"], never_name=["Old Mill"]), tapped=True))
        self.say("teach", {"myths": [dict(yes(value="Sourdough is sour"), id="myth-1")]})
        self.say("why_started", yes(value="My gran."))
        self.update()
        self.chat = os.path.join(self.tmp.name, "chat-answers.json")
        self.answer = {"rules": dict(yes(hated_words=["delve", "artisanal"]), tapped=True),
                       "teach": {"myths": [dict(yes(value="Bread is fattening"), id="myth-1")]}}
        self.file()

    def file(self, **more):
        S.write_json(self.chat, dict(S.blank_intake(), state="complete", answers=self.answer, **more))

    def after(self):
        d = self.brand().data
        self.assertEqual((d["business"]["regulated"], d["compliance"]["pack"], d["never_mention"]), ("health", "health", ["Old Mill"]))
        self.assertEqual(d["style"]["banned_words"], ["delve", "artisanal"])
        return d

    def test_they_go_on_top_of_what_the_brand_has(self):
        for args, given in ((["--brand", self.id], {}), ([], {"brand": self.id})):
            self.file(**given)
            code, words = said("onboard-page", "--brand-answers", self.out, "--answers-file", self.chat, *args)
            self.assertEqual(code, 0, words)
            self.assertEqual(said("update-brand", "--brand", self.id, "--answers", self.out)[0], 0)
            self.assertEqual([m["value"] for m in self.after()["myths"]][-2:], ["Sourdough is sour", "Bread is fattening"])
            self.assertEqual(said("onboard-page", "--keep-answers", self.id, "--answers-file", self.chat)[0], 0)
            kept = S.read_json(S.brand_answers_path(self.brand()))["answers"]
            self.assertEqual((kept["why_started"]["value"], kept["rules"]["industry"]), ("My gran.", "health"))

    def test_without_the_brand_nothing_is_reset_and_nothing_kept_is_replaced(self):
        before = Path(S.brand_answers_path(self.brand())).read_bytes()
        said("onboard-page", "--brand-answers", self.out, "--answers-file", self.chat)
        said("update-brand", "--brand", self.id, "--answers", self.out)
        self.after()
        for given in ({}, {"brand": self.id}):
            self.file(**given)
            code, words = said("onboard-page", "--keep-answers", self.id, "--answers-file", self.chat)
            self.assertEqual((code, "nothing was replaced" in words), (1, True), words)
        self.assertEqual(Path(S.brand_answers_path(self.brand())).read_bytes(), before)
        self.assertEqual(said("onboard-page", "--brand-answers", self.out, "--answers-file", self.chat, "--brand", "someone-else")[0], 1)

    def test_a_draft_nobody_said_yes_to_is_not_confirmed_with_it(self):
        brand = self.brand()
        kept = S.read_json(S.brand_answers_path(brand))
        kept["answers"]["voice"] = {"register": "Warm and plain, always.", "status": "unconfirmed", "source": "draft", "origin": "website"}
        S.write_json(S.brand_answers_path(brand), kept)
        got = S.onto_kept(brand, {"answers": {"voice": yes(do=["Give the number"])}})
        self.assertNotIn("register", got["answers"]["voice"])
        self.assertIn("Warm and plain, always.", json.dumps(got["candidates"]["voice"]))


class TestTheResultIsThisSetups(BrandPage):
    def hand_over(self, brand, ok=True):
        S.set_result({"version": 1, "ok": ok, "message": "Ready." if ok else "One thing is missing.", "brand": brand})

    def test_a_setup_with_no_name_shows_only_the_brand_that_kept_it(self):
        self.onboard(draft=None)
        self.say("what_you_do", yes(value="Half day kayak hire on the loch."))
        self.finish()
        for ok in (True, False):
            with self.assertRaisesRegex(S.SessionError, "no confirmed name"):
                self.hand_over(self.id, ok)
        self.assertIsNone(self.view()["result"])
        kayak = brands.create("kayak-hire", "Kayak Hire")
        self.assertEqual(said("onboard-page", "--keep-answers", kayak.id)[0], 0)
        with self.assertRaisesRegex(S.SessionError, "another setup"):
            self.hand_over(self.id)
        self.hand_over(kayak.id)
        self.assertEqual(self.view()["result"]["brand"], kayak.id)

    def test_a_result_that_is_not_ok_is_checked_too(self):
        brands.create("kayak-hire", "Kayak Hire")
        self.onboard(draft=None, brand=self.id)
        self.finish()
        for other in ("kayak-hire", "not-there"):
            with self.assertRaisesRegex(S.SessionError, "another setup"):
                self.hand_over(other, ok=False)
        self.assertIsNone(self.view()["result"])
        self.hand_over(self.id, ok=False)
        self.assertFalse(S.load_intake(S.load_session()).get("built"))


class TestVoiceSamples(BrandPage):
    def add(self, *texts):
        now = self.view()["answers"].get("voice_samples") or []
        self.say("voice_samples", now + [dict(yes(text=t), verbatim=True) for t in texts])

    def texts(self):
        return [x["text"] for x in self.view()["answers"]["voice_samples"]]

    def test_a_new_sample_is_added_to_a_file_somebody_wrote_by_hand(self):
        self.samples(OWN_FILE)
        self.onboard(draft=None, brand=self.id)
        self.assertEqual(self.texts(), ["**A note for the class**\n\nYour dough is not late.\nIt is cold.", "Rye is out at seven."])
        self.add("Ask for the cherry bake.")
        self.update()
        self.assertTrue(self.samples().startswith(OWN_FILE))
        self.assertIn("## Sample 1 (typed during onboarding)\n\nAsk for the cherry bake.", self.samples())
        self.onboard(draft=None, brand=self.id)
        self.assertEqual(len(self.texts()), 3)

    def test_the_template_is_not_a_sample(self):
        self.assertEqual(S.brand_samples(brands.create("corner-shop", "Corner Shop")), [])
        self.assertEqual([w for _s, _e, w in S.sample_parts("# Voice samples\n\nWord for word.\n\n## Sample 1 (typed)\n\nHi.\n")], ["Hi."])

    def test_a_sample_taken_out_or_corrected_on_the_page_leaves_the_brand(self):
        self.samples("# Voice samples\n\nMy own note.\n\n## Sample 1 (typed)\n\nFirst one.\n\n## Sample 2 (pasted)\n\nWe recieve it.\n\n"
                     "## Sample 3 (typed)\n\nThird one.\n")
        self.onboard(draft=None, brand=self.id)
        _first, _typo, third = self.view()["answers"]["voice_samples"]
        self.say("voice_samples", [third, dict(yes(text="We receive it."), verbatim=True)])
        self.update()
        self.assertEqual(self.samples(), "# Voice samples\n\nMy own note.\n\n## Sample 3 (typed)\n\nThird one.\n"
                         "\n## Sample 4 (typed during onboarding)\n\nWe receive it.\n")
        self.onboard(draft=None, brand=self.id)
        self.assertEqual(self.texts(), ["Third one.", "We receive it."])
        self.say("voice_samples", [third])                                          # only taken out: the file is still made again
        self.update()
        self.assertNotIn("We receive it.", self.samples())

    def test_a_sample_put_back_stays_and_one_the_chat_added_meanwhile_is_kept(self):
        self.samples("# Voice samples\n\n## Sample 1 (typed)\n\nFirst one.\n\n## Sample 2 (typed)\n\nSecond one.\n")
        self.onboard(draft=None, brand=self.id)
        first, second = self.view()["answers"]["voice_samples"]
        self.say("voice_samples", [first])
        self.say("voice_samples", [first, second])
        self.assertEqual(S.load_intake(S.load_session())["samples_removed"], [])
        self.say("voice_samples", [first, dict(yes(text="Mine, new."), verbatim=True)])
        self.samples(self.samples() + "\n## Sample 3 (typed)\n\nFrom the chat.\n")
        brands.update(self.id, {"style": {"banned_words": ["delve"]}})
        self.onboard(draft=None, brand=self.id)
        self.assertEqual(self.texts(), ["First one.", "Mine, new.", "From the chat."])
        self.update()
        self.assertEqual([w for _s, _e, w in S.sample_parts(self.samples())], ["First one.", "From the chat.", "Mine, new."])


if __name__ == "__main__":
    unittest.main()
