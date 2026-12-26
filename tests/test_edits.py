"""Learning from edits: a person's own change is kept as before and after, and the next writer reads it as it is.

    python -m unittest tests.test_edits -v

Every brand, script and post here is invented.
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest import mock

from smf import brands
from smf.studio import contract, edits, journal, topics
from smf.studio import earlier as E
from smf.studio.review import store as S
from tests.test_script_review import NEW_LINE, ROOT, ReviewCase

OLD_LINE = "Press a floured finger into the dough"


class EditsCase(ReviewCase):
    """The bakery and a made-up clinic, each with their own work."""

    def path_of(self, brand):
        return Path(brand.state_dir, edits.FILE)

    def pairs(self, brand=None):
        return [(c["kind"], c["before"], c["after"]) for c in edits.latest(brand or self.bakery)]

    def review(self, brand, *texts):
        path = self.batch(brand, [self.post(brand, "p%d" % n, text=t, approved=False, status="lint_pass") for n, t in enumerate(texts)])
        return S.BatchStore(brand, [path])

    def type_over(self, store, text, pid="p0"):
        return store.edit(pid, store.one(pid)["rev"], text=text)


class TestAScript(EditsCase):
    def test_a_changed_line_makes_one_pair_with_only_that_line(self):
        self.change(say=NEW_LINE)
        (kind, before, after), = self.pairs()
        self.assertEqual((kind, after), ("script", NEW_LINE))
        self.assertIn(OLD_LINE, before)
        self.assertNotIn("\n", before)
        self.assertIn("script %s" % self.sid, edits.latest(self.bakery)[0]["piece"])

    def test_the_same_words_a_direction_or_a_change_outside_the_pages_makes_none(self):
        same = next(s for s in self.see()["sections"] if s["key"] == "line-1")["fields"][0]["value"]
        self.change(say=same)
        self.change(show="A thumb pressing into the shaped dough.")
        self.by_hand()                                                    # the AI or an editor: nobody can tell who
        self.run_cli("validate", "--batch", "week 1")
        self.assertFalse(self.path_of(self.bakery).exists())

    def test_saves_while_typing_are_one_change_and_an_undone_change_is_none(self):
        self.change(say="Push a flou")
        self.change(say=NEW_LINE)
        (_kind, before, after), = self.pairs()
        self.assertIn(OLD_LINE, before)
        self.assertEqual(after, NEW_LINE)
        self.press("undo_edit")
        self.assertEqual(self.pairs()[0][2], "Push a flou")               # undo goes one step back, and so does this
        self.change(on_screen="Press. Count to three.")
        self.press("undo_edit")
        self.assertEqual(len(self.pairs()), 1)

    def test_a_record_that_cannot_be_written_never_stops_the_save(self):
        self.path_of(self.bakery).mkdir(parents=True)                     # a folder where the file should be
        self.change(say=NEW_LINE)
        self.assertIn(NEW_LINE, self.on_disk())
        self.assertEqual(self.pairs(), [])
        with mock.patch.object(edits.json, "dumps", side_effect=RuntimeError):
            edits.record(self.bakery, "script", "x", "a", "b")

    def test_a_yes_still_ends_with_an_edit(self):
        self.press("words_yes")
        self.assertEqual(self.change(say=NEW_LINE)["where"], "needs_yes")


class TestAPost(EditsCase):
    def test_an_edit_makes_a_pair_and_everything_else_makes_none(self):
        store = self.review(self.bakery, "We bake daily.\n\nRye is out at seven.")
        self.type_over(store, "We bake daily.\n\nRye is out at seven.")
        store.reject("p0", store.one("p0")["rev"], note="no")
        store.undo("p0", store.one("p0")["rev"])
        store.remake("p0", store.one("p0")["rev"], note="shorter")
        store.undo("p0", store.one("p0")["rev"])
        self.assertFalse(self.path_of(self.bakery).exists())
        self.type_over(store, "We bake daily.\n\nCome at seven. The rye won't wait.")
        self.assertEqual(self.pairs(), [("post", "Rye is out at seven.", "Come at seven. The rye won't wait.")])
        store.undo("p0", store.one("p0")["rev"])
        self.assertEqual(self.pairs(), [])

    def test_a_line_added_or_taken_out_is_said_plainly(self):
        store = self.review(self.bakery, "We bake daily.\nBuy now!", "The oven is on.")
        self.type_over(store, "We bake daily.")
        self.type_over(store, "The oven is on.\nCome in and get warm.", "p1")
        page = "\n".join(edits.lines(edits.latest(self.bakery)))
        self.assertIn("Before:\nBuy now!\nAfter:\n(they took it out)", page)
        self.assertIn("Before:\n(nothing: they added this)\nAfter:\nCome in and get warm.", page)

    def test_one_brands_changes_never_reach_another(self):
        self.type_over(self.review(self.bakery, "Rye is out at seven."), "Come at seven for rye.")
        self.type_over(self.review(self.clinic, "Rest is part of training."), "Rest days count.")
        self.assertEqual(self.pairs(self.bakery), [("post", "Rye is out at seven.", "Come at seven for rye.")])
        self.assertEqual(self.pairs(self.clinic), [("post", "Rest is part of training.", "Rest days count.")])
        for brand, others in ((self.bakery, "Rest days"), (self.clinic, "rye")):
            self.assertNotIn(others, self.path_of(brand).read_text(encoding="utf-8"))


class TestWorkFromBefore(EditsCase):
    def test_an_edited_script_or_post_makes_a_pair_and_undo_takes_it_away(self):
        work = Path(self.tmp.name, "work.jsonl")
        work.write_text("".join(json.dumps({"id": k, "kind": k, "title": k, "batch": "", "stage": "draft", "words": "Old words."}) + "\n"
                                for k in ("script", "post", "topic")), encoding="utf-8")
        E.bring_in(self.bakery, str(work), confirm=True)
        press = lambda i, action, **kw: E.decide(self.bakery, i, E.item(self.bakery, i)["rev"], action, **kw)      # noqa: E731
        for i in ("script", "post", "topic"):
            press(i, "edit", words="My words.")
        self.assertEqual(self.pairs(), [("post", "Old words.", "My words."), ("script", "Old words.", "My words.")])
        press("post", "undo")
        self.assertEqual(self.pairs(), [("script", "Old words.", "My words.")])


class TestWhatTheWriterReads(EditsCase):
    def contract(self, brand):
        topic = topics.new_topic("Why a loaf comes out dense", "What people ask us at the counter", topic_id="t", status="approved")
        who = brand.identities[0]
        with mock.patch.object(brands, "ROOT", str(ROOT)):               # the playbooks are the real ones
            return contract.build_contract(brand, who, brand.platforms_for(who)[0], topic, "three-tips", "reach")

    def phrases(self, *how):
        return self.run_cli("phrases", *(how or ("--about", "dough")))[1]

    def fill(self, brand, n):
        for i in range(n):
            edits.record(brand, "post", "post %d" % i, "Draft %d." % i, "Theirs %d." % i)

    def test_the_newest_are_shown_raw_newest_first_and_capped(self):
        self.fill(self.bakery, edits.MOST + 3)
        built = self.contract(self.bakery)
        self.assertEqual([c["after"] for c in built["speaker"]["their_changes"]],
                         ["Theirs %d." % i for i in range(edits.MOST + 2, 2, -1)])
        for page in (built.markdown, self.phrases()):
            self.assertIn(edits.TITLE, page)
            self.assertIn(edits.RULE, page)
            self.assertIn("Before:\nDraft 14.\nAfter:\nTheirs 14.", page)
            self.assertLess(page.index("Theirs 14."), page.index("Theirs 3."))
            self.assertNotIn("Theirs 2.", page)
        self.assertEqual(len(json.loads(self.phrases("--about", "dough", "--json"))["their_changes"]), edits.MOST)
        self.assertNotIn(edits.TITLE, self.phrases("--exact", "watch the dough"))

    def test_a_brand_with_none_reads_as_it_did(self):
        self.fill(self.bakery, 1)
        self.assertEqual(edits.lines(edits.latest(self.clinic)), [])
        self.assertNotIn(edits.TITLE, self.contract(self.clinic).markdown)
        self.assertFalse(self.path_of(self.clinic).exists())

    def test_a_damaged_file_never_stops_the_writing_or_the_next_save(self):
        self.fill(self.bakery, 1)
        with open(self.path_of(self.bakery), "ab") as f:
            f.write(b'{"at": \n[]\n{"kind": 3}\n\xff\xfe\n')
        self.fill(self.bakery, 1)
        self.change(say=NEW_LINE)
        self.assertEqual(self.pairs()[0][2], NEW_LINE)
        self.assertIn("Theirs 0.", self.contract(self.bakery).markdown)

    def test_words_from_a_private_journal_entry_are_left_out(self):
        journal.add(self.bakery, "The flour supplier is cheating us on every order.", private=True)
        edits.record(self.bakery, "post", "p", "The flour supplier is cheating us on every order.", "We changed supplier.")
        self.fill(self.bakery, 1)
        self.assertEqual(self.pairs(), [("post", "Draft 0.", "Theirs 0.")])

    def test_the_writers_are_told_to_read_them(self):
        for path in (".claude/skills/write-posts/SKILL.md", ".claude/skills/write-scripts/SKILL.md", ".claude/agents/script-writer.md"):
            self.assertIn("changed in earlier drafts", (ROOT / path).read_text(encoding="utf-8"), path)
