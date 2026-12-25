"""The brand summary and the "what can I create" page, as the browser gets them: in Mission Control, and from the
onboarding program by itself.

    python -m unittest tests.test_served_summary -v

Every brand, file and word is invented. The "private file" is a temporary text file with made-up words.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

from smf import brands
from smf.onboarding_page import session as S, summary, whats_next
from smf.studio import posts as P
from tests.test_board_all import needs_flask
from tests.test_one_door import DoorCase, said
from tests.test_overview import snapshot

WORDS = "the made-up private words of nobody at all"
FILES = ("brand-summary.html", whats_next.MENU_NAME)
STRAY_LINK = '<a href="https://example.com/">press here</a>'
STRAY_REFRESH = '<meta http-equiv="refresh" content="0;url=https://example.com/">'
STRAY_HIDDEN = 'Say this<span style="display:none"> and this</span>'


class Read(HTMLParser):
    """A page as somebody reads it: its tags with their attributes, its words, and each sentence that can be copied."""
    def __init__(self, page):
        super().__init__()
        self.tags, self.words, self.lines, self.inside = [], "", [], False
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if self.inside:                                     # a tag inside a sentence could hide a part of it
            raise AssertionError("a <%s> inside a sentence to copy" % tag)
        if tag == "p" and dict(attrs).get("class") == "line":
            self.inside = True
            self.lines.append("")

    def handle_endtag(self, tag):
        self.inside = False

    def handle_data(self, data):
        self.words += data
        if self.inside:
            self.lines[-1] += data

    def links(self):
        return {a["href"] for _tag, a in self.tags if "href" in a}


def same_minute(page):
    return re.sub(r"as checked at [^.<]*", "", page)


class SummaryCase(DoorCase):
    def setUp(self):
        DoorCase.setUp(self)
        summary.build(self.bakery, ready={})
        self.outside = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.outside)

    def by_itself(self, page="summary", layout="one-page"):
        """The summary, or the menu beside it, at the onboarding program's own address, for the brand it has just finished."""
        session = S.new_session(0, S.blank_intake(), layout=layout)
        S.write_json(session["intake"], dict(S.load_intake(session), state="complete", kept_as="maple-and-main"))
        S.set_result({"version": 1, "ok": True, "message": "Ready.", "brand": "maple-and-main", "summary": "x"})
        with self.page.create_app(session["code"]).test_client().get("/%s/%s" % (session["code"], page)) as r:
            self.policy = r.headers["Content-Security-Policy"]
            return r.status_code, r.get_data(as_text=True)

    def replies(self):
        """(address, status, page) for every place a summary page is sent from."""
        for name in FILES:
            status, page, _heads = self.ask("GET", "/summary/maple-and-main/" + ("" if name == FILES[0] else name))
            yield name, status, page
        yield ("by itself",) + self.by_itself()

    def link(self, target, at, folder=False):
        try:
            os.symlink(target, at, target_is_directory=folder)
        except (OSError, NotImplementedError):
            self.skipTest("this computer does not allow links")


@needs_flask
class TestALinkOutOfTheFolder(SummaryCase):
    def test_a_summary_that_is_a_link_is_not_sent(self):
        private = self.outside / "private.txt"
        private.write_text(WORDS, encoding="utf-8")
        for name in FILES:
            os.remove(self.bakery.path(name))
            self.link(private, self.bakery.path(name))
        for address, status, page in self.replies():
            self.assertEqual(status, 404, address)
            self.assertNotIn(WORDS, page, address)

    def test_only_a_file_that_lives_in_the_folder_counts(self):
        home = self.outside / "home"
        (home / "sub").mkdir(parents=True)
        (self.outside / "private.txt").write_text(WORDS, encoding="utf-8")
        (home / "own.txt").write_text("own", encoding="utf-8")
        self.assertEqual(brands.own_file(str(home), "own.txt"), str(home / "own.txt"))
        for name in ("missing.txt", "sub", "", ".", "../private.txt", str(self.outside / "private.txt")):
            self.assertIsNone(brands.own_file(str(home), name), name)
        self.link(self.outside, home / "way-out", folder=True)
        self.assertIsNone(brands.own_file(str(home), os.path.join("way-out", "private.txt")))
        self.link(home / "own.txt", home / "inside-link.txt")
        self.assertIsNone(brands.own_file(str(home), "inside-link.txt"))
        self.link(home, self.outside / "home-by-link", folder=True)                  # a brand folder kept somewhere else still works
        self.assertTrue(brands.own_file(str(self.outside / "home-by-link"), "own.txt"))

    def test_a_posts_file_that_is_a_link_is_not_shown(self):
        """Shaped like this brand's own posts, and with a decision beside it, so nothing but where it lives can refuse it."""
        os.makedirs(self.bakery.path("Output", "batches", P.NEW_VERSIONS), exist_ok=True)
        self.batch(self.bakery, [self.post(self.bakery, "own", text="Rye is out at seven.", approved=False, status="lint_pass")])
        decided = {"at": "2030-01-01T10:00:00Z", "actor": "review-page", "action": "reject", "post_id": "x", "prev": {"text": WORDS}}
        for n, name in enumerate(("away.json", os.path.join(P.NEW_VERSIONS, "away.json"))):
            private = str(self.outside / ("%d.json" % n))
            P.save_batch([self.post(self.bakery, "x%d" % n, text=WORDS, approved=False, status="lint_pass")], private)
            at = self.bakery.path("Output", "batches", name)
            self.link(private, at)
            Path(at[:-5] + ".history.jsonl").write_text(json.dumps(decided) + "\n", encoding="utf-8")
        pages = {}
        for address in ("/api/snapshot", "/api/history?client=maple-and-main", "/b/maple-and-main/api/batch", "/b/maple-and-main/api/board",
                        "/b/maple-and-main/batch/away.json/api/batch"):
            status, pages[address], _heads = self.ask("GET", address)
            self.assertEqual(status, 404 if "away" in address else 200, address)
            self.assertNotIn(WORDS, pages[address], address)
        self.assertIn("Rye is out at seven.", pages["/b/maple-and-main/api/batch"])
        self.assertEqual(whats_next.to_look_over(self.bakery), "Look over your first post")
        with mock.patch.object(self.page.webbrowser, "open"), mock.patch("smf.studio.review.server.serve", return_value=0) as opened:
            code, words = said("review", "--brand", "maple-and-main", "away.json")      # named in the chat, it is refused too
        self.assertEqual((code, opened.called), (1, False), words)
        self.assertIn("is a link to a file kept somewhere else", words)

    def test_a_brand_folder_kept_somewhere_else_still_shows_its_posts(self):
        self.batch(self.bakery, [self.post(self.bakery, "own", text="Rye is out at seven.", approved=False, status="lint_pass")])
        shutil.move(self.bakery.home, str(self.outside / "moved"))
        self.link(self.outside / "moved", self.bakery.home, folder=True)
        for address in ("/api/snapshot", "/b/maple-and-main/api/batch"):
            status, page, _heads = self.ask("GET", address)
            self.assertEqual(status, 200, address)
            self.assertIn("Rye is out at seven.", page, address)

    def test_a_logo_that_is_a_link_is_not_sent(self):
        from smf.board_all import mission                   # here, not at the top: it needs Flask, and so do these tests
        folder = self.outside / ".factory"
        folder.mkdir()
        (self.outside / "private.txt").write_text(WORDS, encoding="utf-8")
        self.link(self.outside / "private.txt", folder / "mark.svg")
        with mock.patch.object(mission.bootstrap, "ROOT", str(self.outside)), \
                mock.patch.object(mission, "_look", lambda: {"logo": "mark.svg"}):
            status, body, _heads = self.ask("GET", "/mc-logo")
        self.assertEqual((status, body), (204, ""))                                  # as on a computer with no logo


@needs_flask
class TestThePageIsMadeFromTheBrand(SummaryCase):
    PUT_IN = ('<p class="line">Copy me<span style="display:none"> and also this</span></p><base href="https://example.com/">'
              '<meta http-equiv="refresh" content="0;url=https://example.com/"><a href="https://example.com/">out</a>'
              '<form action="https://example.com/"><button>go</button></form>')

    def settings(self, **more):
        data = brands.load("maple-and-main").data
        data.update(more)
        S.write_json(self.bakery.path(brands.MASTER), data)

    def test_nothing_put_into_a_saved_page_is_sent(self):
        before = {address: same_minute(page) for address, _status, page in self.replies()}
        for name in FILES:
            path = Path(self.bakery.path(name))
            path.write_text(path.read_text(encoding="utf-8").replace("<main>", "<main>" + self.PUT_IN), encoding="utf-8")
        for address, status, page in self.replies():
            self.assertEqual((status, same_minute(page)), (200, before[address]), address)
        for name in FILES:
            Path(self.bakery.path(name)).write_text("not a page at all", encoding="utf-8")      # or an old or broken one
        for address, status, page in self.replies():
            self.assertEqual((status, same_minute(page)), (200, before[address]), address)

    def test_a_page_leads_nowhere_else_and_carries_what_it_did(self):
        for address, _status, page in self.replies():
            read = Read(page)
            self.assertEqual({a.get("http-equiv") for tag, a in read.tags if tag == "meta"} - {None}, {"Content-Security-Policy"}, address)
            self.assertFalse({"base", "form", "iframe", "object", "embed", "link"} & {tag for tag, _a in read.tags}, address)
            for link in read.links():
                self.assertRegex(link, r"^(/(?!/)|what-can-i-create\.html$)", address)
            if address != "by itself":
                self.assertNotIn("Review posts", page)                       # it has none yet
                self.assertIn('href="/#home" aria-current="page"', page)
        page = self.ask("GET", "/summary/maple-and-main/")[1]
        self.assertIn('href="/?client=maple-and-main#make"', page)
        self.assertIn("<h3>Look over your first post</h3>" if whats_next.to_look_over(self.bakery) == "Look over your first post"
                      else "<h3>Write my first post</h3>", page)

    def test_markup_in_a_brands_own_words_is_shown_as_words(self):
        said = [STRAY_LINK, STRAY_REFRESH, STRAY_HIDDEN, "</p></main><!--MISSION_CONTROL_BAR--></nav>"]
        plain = {address: Read(page) for address, _status, page in self.replies()}
        data = brands.load("maple-and-main").data
        self.settings(name="Maple " + STRAY_LINK, business=dict(data["business"], what_we_do=said[0], location=said[1], starter_pack=None),
                      audience=dict(data["audience"], who=said[2], problems=said, questions_they_ask=said),
                      offers=[{"id": "x", "name": said[0], "price": said[1], "what": said[3]}], never_mention=said,
                      influences=[{"name": said[0], "why": said[1]}], topic_ideas=[{"text": s} for s in said])
        voice = Path(self.bakery.path("Brand", "voice-samples.md"))
        voice.write_text("# Voice samples\n\n## Sample 1 (%s)\n\n%s\n" % (said[0].replace("(", ""), said[1]), encoding="utf-8")
        for address, status, page in self.replies():
            read = Read(page)
            self.assertEqual(status, 200, address)
            self.assertEqual(read.links(), plain[address].links(), address)
            self.assertEqual([a for tag, a in read.tags if tag == "meta"], [a for tag, a in plain[address].tags if tag == "meta"], address)
            self.assertFalse({"span"} & {tag for tag, a in read.tags if "display:none" in (a.get("style") or "")}, address)
            if address != whats_next.MENU_NAME:                     # the menu holds none of the brand's own sentences
                for words in said:
                    self.assertIn(words, read.words, address)

    def test_what_is_copied_is_what_is_shown(self):
        """The button copies the whole text of its `.line`: so a line holds words only, all of them ones a browser draws."""
        self.assertIn("b.parentNode.querySelector('.line').textContent", whats_next.SCRIPT)
        unseen = "".join(chr(0xE0000 + ord(c)) for c in "and this") + "\u200b\u202e\u2060\ufe01\x07"
        data = brands.load("maple-and-main").data
        self.settings(business=dict(data["business"], starter_pack=None), topic_ideas=[{"text": "Why rye\n takes" + unseen + " two days"},
                                                                                       {"text": STRAY_HIDDEN}])
        for address, _status, page in self.replies():
            read = Read(page)                                                        # it stops at a tag inside a sentence
            self.assertGreater(len(read.lines), 5, address)
            for line in read.lines:
                self.assertEqual(line, whats_next.UNSEEN.sub("", " ".join(line.split())), address)
            if address != whats_next.MENU_NAME:
                self.assertIn(whats_next.IDEA_REQUEST.format(brand="Maple & Main Bakery", idea="Why rye takes two days"), read.lines)
                self.assertIn(whats_next.IDEA_REQUEST.format(brand="Maple & Main Bakery", idea=STRAY_HIDDEN), read.lines)

    def test_see_everything_it_can_do_opens_from_the_summary_by_itself_too(self):
        for layout in ("one-page", None):                                            # None is the first page made, "classic"
            for name in FILES:
                Path(self.bakery.path(name)).write_text(self.PUT_IN, encoding="utf-8")
            page = self.by_itself(layout=layout)[1]
            self.assertIn('<a class="menu" href="what-can-i-create.html">See everything it can do</a>', page)
            policy = self.policy
            status, menu = self.by_itself(whats_next.MENU_NAME, layout)               # where that link leads, beside "summary"
            self.assertEqual((status, self.policy), (200, policy), layout)
            self.assertEqual(policy, self.boards.SUMMARY_POLICY)
            self.assertGreater(len(Read(menu).lines), 5)
            self.assertNotIn("example.com", menu)                                    # made now, not the file that was changed
            os.remove(self.bakery.path(whats_next.MENU_NAME))
            self.link(self.bakery.path(FILES[0]), self.bakery.path(whats_next.MENU_NAME))
            self.assertEqual(self.by_itself(whats_next.MENU_NAME, layout)[0], 404)
            os.remove(self.bakery.path(whats_next.MENU_NAME))

    def test_it_says_when_it_was_set_up_and_what_is_still_open_from_the_kept_answers(self):
        os.utime(self.bakery.path(FILES[0]), (1764590400, 1764590400))               # 1 December 2025, midday
        self.assertIn("Set up 1 December 2025", self.ask("GET", "/summary/maple-and-main/")[1])
        kept = S.brand_answers_path(self.bakery)
        os.makedirs(os.path.dirname(kept), exist_ok=True)
        S.write_json(kept, dict(S.blank_intake("maple-and-main"), kept_at="2026-10-07T09:00:00"))
        for address, _status, page in self.replies():
            if address != whats_next.MENU_NAME:
                self.assertIn("Set up 7 October 2026", page, address)
                self.assertIn(summary.html.escape(summary.OPEN_NAMES["capacity"]), page, address)
        Path(kept).write_text("[1", encoding="utf-8")                                # a damaged one is no reason to show nothing
        self.assertIn("Set up 1 December 2025", self.ask("GET", "/summary/maple-and-main/")[1])

    def test_looking_writes_nothing_and_a_damaged_brand_says_so(self):
        before = snapshot(self.tmp.name)
        for name in ("", FILES[1]):
            self.assertEqual(self.ask("GET", "/summary/maple-and-main/" + name)[0], 200)
        self.assertEqual(snapshot(self.tmp.name), before)
        self.settings(voice="not a list of settings")
        status, page, _heads = self.ask("GET", "/summary/maple-and-main/")
        self.assertEqual(status, 404)
        self.assertIn("check my brand", page)

    def test_words_reached_through_a_link_are_not_on_the_page(self):
        (self.outside / "private.md").write_text("## Sample 1 (typed)\n\n%s\n" % WORDS, encoding="utf-8")
        voice = self.bakery.path("Brand", "voice-samples.md")
        if os.path.exists(voice):
            os.remove(voice)
        self.link(self.outside / "private.md", voice)
        self.assertNotIn(WORDS, self.ask("GET", "/summary/maple-and-main/")[1])


if __name__ == "__main__":
    unittest.main()
