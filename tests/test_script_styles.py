"""How a script is filmed, how it is laid out and what it is for: three choices, tags, strip and columns.

    python -m unittest tests.test_script_styles -v

Every brand and script in this file is invented.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands                                                    # noqa: E402
from smf.scripts import ScriptsError                                      # noqa: E402
from smf.scripts import brief as B                                        # noqa: E402
from smf.scripts import manifest as M                                     # noqa: E402
from smf.scripts import menu as MENU                                      # noqa: E402
from smf.scripts import paths as P                                        # noqa: E402
from smf.scripts import teleprompter as T                                 # noqa: E402
from smf.scripts import validate as V                                     # noqa: E402
from smf.scripts import words as W                                        # noqa: E402
from smf.studio.review import board as BOARD                              # noqa: E402
from tests.test_script_menu import BAKERY_ARGS, SEEN, stated_script       # noqa: E402
from tests.test_scripts import BATCH, ScriptsCase, details_of, rules_of, script   # noqa: E402

STRIP = "talk, then prop or place at line 1, then talk at line 2"
EDITOR = "An arrow drawn from the finger to the dent."


def styled(text=None, strip=STRIP, line1="prop or place", rest="talk", editor=EDITOR):
    """A clean script with a style on every part, the strip that names each switch, and one editor's note."""
    text = (text or stated_script()).replace("- Format: hands in frame\n", "- Format: talk + one point\n- Styles: %s\n" % strip)
    text = text.replace("Promise: ", "Style: %s\nPromise: " % rest)
    text = text.replace("## Line 1\n\n", "## Line 1\n\nStyle: %s\nEditor: %s\n" % (line1, editor))
    text = text.replace("## Line 2\n\n", "## Line 2\n\nStyle: %s\n" % rest)
    return text.replace("Kind: ", "Style: %s\nKind: " % rest)


class TestThreeChoices(ScriptsCase):
    def test_a_mix_can_name_any_choice_or_several_joined(self):
        self.assertEqual(MENU.parse_mix("Talk + Ranking=2, ranking+talk=1, trust=1, tier list=1"),
                         {"talk + ranking": 3, "trust": 1, "tier list": 1})
        for bad in ("talk + point=1", "talk + =1", "talk + vlog=1"):
            with self.assertRaises(ScriptsError) as cm:
                MENU.parse_mix(bad)
            self.assertIn("not a script type on the menu", str(cm.exception))

    def test_todays_eight_names_are_kept_word_for_word(self):
        old = ["talking to camera", "hands in frame", "side by side", "question and answer", "ranked list",
               "screen recording", "voice over footage", "walk-through"]
        self.assertEqual(MENU.names(), old)
        self.assertEqual(MENU.parse_mix(", ".join("%s=1" % n for n in old)), dict.fromkeys(old, 1))
        for name in old:
            self.assertTrue(MENU.parts(name), name)

    def test_every_choice_has_one_name_and_one_meaning(self):
        menu = json.loads(Path(MENU.TYPES_FILE).read_text(encoding="utf-8"))
        chosen = [r["name"] for kind in ("styles", "shapes", "jobs") for r in menu[kind]]
        self.assertEqual(len(chosen), len(set(chosen)))
        for name in chosen:
            self.assertEqual(len(MENU.parts(name)), 1, name)

    def test_a_pitch_gives_a_style_and_a_shape_and_a_ready_made_type_is_stored_as_before(self):
        M.create_batch(self.bakery, BATCH, mix={"talk": 1, "hands in frame": 1})
        added, _ = M.add_pitches(self.bakery, BATCH, [
            self.pitch(style="Talk", shape="ranking", **SEEN),
            self.pitch("Why a crust goes soft", "soft-crust", type="hands in frame", **SEEN)])
        self.assertEqual((added[0]["type"], added[0]["style"], added[0]["shape"]), ("talk + ranking", "talk", "ranking"))
        self.assertEqual(added[1]["type"], "hands in frame")
        self.assertNotIn("style", added[1])
        for extra, why in (({"style": "talk"}, "how it is laid out"), ({"shape": "ranking"}, "how it is filmed"),
                           ({"style": "ranking", "shape": "ranking"}, "it is not one"),
                           ({"type": "talk + reach", "shape": "ranking"}, "two different choices for its job"),
                           ({"type": "talk + ranking", "style": "react"}, "two different choices for its style")):
            with self.assertRaises(ScriptsError) as cm:
                M.add_pitches(self.bakery, BATCH, [self.pitch("Why a dough tears", "torn-dough", **SEEN, **extra)])
            self.assertIn(why, str(cm.exception))
        self.assertEqual(len(M.load(self.bakery, BATCH)["scripts"]), 2)

    def test_what_is_missing_from_a_mix_counts_each_script_once_and_as_well_as_it_can(self):
        def told(mix, *scripts):
            return MENU.gaps({"mix": mix, "scripts": [{"type": t, "job": j, "status": "approved"} for t, j in scripts]})
        both = (("talk + ranking", "trust"), ("talk + ranking", "reach"))
        self.assertEqual(told({"talk": 1, "trust": 1}, *both), [])
        self.assertEqual(told({"trust": 1, "talk": 1}, *reversed(both)), [])
        self.assertEqual(told({"talk + ranking": 1}, *both), ["The mix asks for 1 talk + ranking and 2 are approved."])
        # two ready-made types are compared by name only, as they always were
        self.assertEqual(told({"voice over footage": 1}, ("hands in frame", "trust")),
                         ["The mix asks for 1 voice over footage and 0 are approved.",
                          "The mix asks for 0 hands in frame and 1 is approved."])


class TestOnlyWhenAsked(ScriptsCase):
    def test_they_are_never_in_a_usual_mix(self):
        for name in ("point", "characters + ranking"):
            brands.update("maple-and-main", {"scripts": {"usual_mix": "talk=2, %s=1" % name}})
            code, out = self.run_cli("new-batch", *BAKERY_ARGS, "--name", BATCH, "--usual")
            self.assertEqual(code, 1)
            self.assertIn("only when the person asks for it", out)
            self.assertFalse(M.exists(self.bakery, BATCH))

    def test_a_pitch_uses_one_only_when_the_batchs_mix_names_it(self):
        pitch = self.pitch(style="point", shape="steps", **SEEN)
        for batch, mix in ((BATCH, {"talk": 1}), ("no mix", None)):
            M.create_batch(self.bakery, batch, mix=mix)
            with self.assertRaises(ScriptsError):
                M.add_pitches(self.bakery, batch, [pitch])
        M.create_batch(self.bakery, "asked", mix=MENU.parse_mix("point=1"))
        self.assertEqual(M.add_pitches(self.bakery, "asked", [pitch])[0][0]["style"], "point")

    def test_a_line_cannot_slip_one_in(self):
        text = styled(line1="characters", strip="talk, then characters at line 1, then talk at line 2")
        self.assertIn(("ERROR", "style"), rules_of(V.check_script(text, self.bakery)))
        self.assertEqual(V.check_script(text, self.bakery, asked={"characters"})["findings"], [])

    def test_the_menu_sets_them_apart(self):
        out = self.run_cli("menu", *BAKERY_ARGS)[1]
        first, _, later = out.partition("Never suggest them")
        for name in MENU.only_when_asked():
            self.assertNotIn("  %s:" % name, first)
            self.assertIn("  %s:" % name, later)


class TestTheScriptItself(ScriptsCase):
    def test_a_styled_script_passes_and_only_the_spoken_words_are_spoken(self):
        self.assertEqual(V.check_script(styled(), self.bakery, stated=True, styled=True)["findings"], [])
        plain, tagged = B.parse(stated_script()), B.parse(styled())
        self.assertEqual(tagged.problems, [])
        self.assertEqual(B.spoken_sha(tagged), B.spoken_sha(plain))
        self.assertEqual(T.render(tagged), T.render(plain))
        for hidden in ("prop or place", "arrow", "Style", "Editor"):
            self.assertNotIn(hidden, T.render(tagged))

    def test_a_script_from_before_the_styles_is_left_alone(self):
        self.assertEqual(V.check_script(script(), self.bakery)["findings"], [])
        self.assertFalse(B.is_styled(B.parse(script())))
        self.assertEqual([s for s, _p in B.setups(B.parse(script()))], ["voice and cutaways"])   # read from its old type

    def test_every_part_needs_a_style_that_is_on_the_menu(self):
        missing = V.check_script(styled().replace("## Line 2\n\nStyle: talk\n", "## Line 2\n\n"), self.bakery)
        self.assertIn("Line 2 does not say how it is filmed", details_of(missing, "style"))
        self.assertIn("not on the menu ('drone')", details_of(V.check_script(styled(line1="drone"), self.bakery), "style"))
        # tags taken out altogether do not get past it when a style was chosen
        self.assertIn(("ERROR", "style"), rules_of(V.check_script(stated_script(), self.bakery, styled=True)))

    def test_the_strip_must_name_every_switch_and_the_message_gives_the_line(self):
        report = V.check_script(styled(strip="talk"), self.bakery)
        self.assertIn("Styles: " + STRIP, details_of(report, "style"))

    def test_what_the_editor_adds_is_held_to_the_brands_rules_and_sources(self):
        self.assertIn(("ERROR", "no-source"), rules_of(V.check_script(styled(editor="A clock counting to 18 hours."), self.bakery)))
        self.assertIn("ERROR", {s for s, _r in rules_of(V.check_script(styled(editor="The word artisanal in gold."), self.bakery))})

    def test_writing_it_out_and_reading_it_back_gives_the_same_script(self):
        self.assertEqual(B.parse(B.render(B.parse(styled()))), B.parse(styled()))

    def test_an_edit_keeps_the_tags_and_a_line_taken_out_moves_the_strip(self):
        after = B.parse(B.edit(styled(), {"line-1": {"say": "Press a floured finger in.", "editor": ""}}))
        self.assertEqual((after.lines[0].style, after.lines[0].editor, after.header["styles"]), ("prop or place", "", STRIP))
        gone = B.edit(styled(), {"line-1": dict.fromkeys(("say", "show", "editor", "on_screen"), "")})
        self.assertEqual(B.parse(gone).header["styles"], "talk")
        with self.assertRaises(ScriptsError):
            B.edit(styled(), {"line-1": {"style": "talk"}})                # a tag is not something the page types over


class TestTheWholeWay(ScriptsCase):
    def setUp(self):
        super().setUp()
        self.run_cli("new-batch", *BAKERY_ARGS, "--name", BATCH, "--mix", "talk=1")
        M.add_pitches(self.bakery, BATCH, [self.pitch(style="talk", shape="one point", **SEEN)])
        self.assertEqual(self.run_cli("approve", *BAKERY_ARGS, "--batch", BATCH, "--all")[0], 0)

    def file(self, name):
        return Path(P.file_in_batch(self.bakery, BATCH, name)).read_text(encoding="utf-8")

    def test_the_starter_has_a_tag_on_every_part_and_the_strip(self):
        starter = B.parse(self.file(M.load(self.bakery, BATCH)["scripts"][0]["script_file"]))
        self.assertEqual((starter.header["format"], starter.header["styles"], starter.problems), ("talk + one point", "talk", []))
        self.assertEqual({part.style for part in [starter.opening] + starter.lines}, {"talk"})
        self.assertTrue(starter.unwritten)

    def test_check_read_edit_yes_and_film(self):
        self.write_script(styled())
        self.assertEqual(self.run_cli("validate", *BAKERY_ARGS, "--batch", BATCH)[0], 0)
        s = BOARD.script(self.bakery, BATCH, "01")
        self.assertEqual((s["styles"], s["sections"][1]["style"], s["fixes"]), (STRIP, "prop or place", []))
        self.assertEqual(next(f["value"] for f in s["sections"][1]["fields"] if f["name"] == "editor"), EDITOR)
        self.assertNotIn("arrow", s["teleprompter"])

        s = BOARD.edit(self.bakery, BATCH, "01", s["rev"], {"line-1": {"editor": "A ring drawn round the dent."}})
        self.assertEqual((s["fixes"], s["where"]), ([], "needs_yes"))
        s = BOARD.decide(self.bakery, BATCH, "01", s["rev"], "words_yes")
        self.assertEqual(s["where"], "validated")
        self.assertNotIn("ring", s["film"]["words"])
        page = self.file("INDEX.md")
        self.assertLess(page.index("### Talk"), page.index("### Prop or place"))
        self.assertEqual(page.count("### Talk"), 1)                       # one setup, though the script comes back to it
        self.assertIn("A ring drawn round the dent", page)

        s = BOARD.edit(self.bakery, BATCH, "01", s["rev"], {"line-1": {"editor": ""}})
        self.assertEqual(s["where"], "needs_yes")                          # the editor's column is part of the yes
        W.approve(self.bakery, BATCH, "01")

    def test_the_filming_page_of_an_older_batch_has_no_new_heading(self):
        self.batch_with([self.pitch("Why a crust goes soft", "soft-crust")], batch="older batch")
        self.assertNotIn("one setup at a time", self.run_cli("index", *BAKERY_ARGS, "--batch", "older batch")[1]
                         + Path(self.bakery.path("Studio", "scripts", "older batch"), "INDEX.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
