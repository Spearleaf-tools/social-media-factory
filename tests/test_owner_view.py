"""What customers wrongly think, and the owner's own view beside it: the view is kept on the belief and is never a myth.

    python -m unittest tests.test_owner_view -v
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import brands                                                      # noqa: E402
from smf.onboarding_page import session as S, to_brand                      # noqa: E402
from smf.studio import claims_record, contract, platforms, readers, topics  # noqa: E402
from tests.test_brands import BAKERY, CLINIC                                # noqa: E402
from tests.test_onboarding import BrandCase                                 # noqa: E402

BRANDS = (("bakery", BAKERY, "My oven is too weak for good bread.", "The dough was rushed.\nGive it a night in the fridge."),
          ("clinic", CLINIC, "Running wore my knee out.", "The leg lost strength while they rested it."))


def yes(**fields):
    return dict(fields, status="confirmed", source="typed", origin="person")


class TestTheOwnersView(BrandCase):
    def make(self, name, answers, myths):
        return brands.create(name, name.title(), dict(json.loads(json.dumps(answers)), myths=myths))

    def test_the_page_asks_one_question_with_one_optional_second_box(self):
        q = next(f for f in S.fields()["core"] if f["id"] == "myths")
        self.assertEqual([p["name"] for p in q["item_parts"]], ["value", "owner_view"])
        self.assertIn("(optional)", q["item_parts"][1]["label"])

    def test_myths_saved_before_this_load_and_save_unchanged(self):
        for name, answers, belief, _view in BRANDS:
            with self.subTest(name):
                old = [{"id": "myth-1", "value": belief, "source": "typed"}, {"id": "myth-2", "value": "It is too late to start."}]
                b = self.make(name, answers, old)
                rows = S.answers_from_brand(b)["teach"]["myths"]
                self.assertTrue(all("owner_view" not in r for r in rows))
                _n, ans, _notes, _v = to_brand.build(self.intake({"teach": {"myths": [dict(r, status="confirmed") for r in rows]}}),
                                                     current=b.data)
                brands.update(b.id, ans)
                kept = brands.load(b.id).data["myths"]
                self.assertEqual([(m["id"], m["value"]) for m in kept], [(m["id"], m["value"]) for m in old])
                self.assertTrue(all("owner_view" not in m for m in kept))
                self.assertTrue(all("owner_view" not in i for g in topics.teaching(b) for i in g["items"]))

    def test_a_view_is_kept_on_its_belief_and_comes_back_to_the_page(self):
        for name, answers, belief, view in BRANDS:
            with self.subTest(name):
                b = self.make(name, answers, [])
                intake = self.intake({"teach": {"myths": [yes(id="myth-1", value=belief, owner_view=view), yes(id="myth-2", value="Other")]}})
                self.assertEqual(S.validate_intake(intake), [])
                _n, ans, _notes, _v = to_brand.build(intake, current=b.data)
                brands.update(b.id, ans)
                b = brands.load(b.id)
                self.assertEqual(brands.validate(b.data)[0], [])
                brands.sync(b)
                self.assertEqual([m["value"] for m in b.data["myths"]], [belief, "Other"])      # never a myth of its own
                self.assertEqual(b.data["myths"][0]["owner_view"], view)
                self.assertNotIn("owner_view", b.data["myths"][1])
                self.assertEqual(S.answers_from_brand(b)["teach"]["myths"][0]["owner_view"], view)
                # Emptied on the page: gone from the brand's view, the belief stays.
                _n, ans, _notes, _v = to_brand.build(self.intake({"teach": {"myths": [yes(id="myth-1", value=belief, owner_view="")]}}),
                                                     current=b.data)
                brands.update(b.id, ans)
                b = brands.load(b.id)
                self.assertEqual(b.data["myths"][0]["value"], belief)
                self.assertNotIn("owner_view", topics.teaching(b)[-1]["items"][0])

    def test_planning_and_the_writer_get_it_labelled_as_their_own_view(self):
        for name, answers, belief, view in BRANDS:
            with self.subTest(name):
                b = self.make(name, answers, [{"id": "myth-1", "value": belief, "owner_view": view, "source": "typed"}])
                said = topics.OWNER_VIEW % " / ".join(view.splitlines())
                group = topics.teaching(b)[-1]
                self.assertEqual([i["text"] for i in group["items"]], [belief])
                self.assertIn("own view", said)
                self.assertIn("not a myth, not a checked fact", said)
                topic = topics.new_topic("What people get wrong", source_ref="myth:myth-1", status="approved")
                with mock.patch.object(platforms, "playbook_file", lambda: str(ROOT / "playbooks" / "profiles.json")):
                    page = contract.build_contract(b, "person", "instagram", topic, "myth-vs-reality", "trust").markdown
                self.assertIn("- %s\n  %s" % (belief, said), page)
                self.assertIn("- myth:myth-1  %s\n  %s" % (belief, said), topics.planning_brief(b))

    def test_a_check_never_reads_it_as_a_wrong_idea_or_as_a_fact(self):
        for name, answers, belief, view in BRANDS:
            with self.subTest(name):
                b = self.make(name, answers, [{"id": "myth-1", "value": belief, "owner_view": view, "source": "typed"}])
                first = view.splitlines()[0]
                self.assertTrue(any(belief in r["text"] and r["against"] for r in claims_record._settings(b)))
                self.assertFalse(any(first in r["text"] for r in claims_record._settings(b)))
                self.assertFalse(any(first in p["text"] for p in readers.places(b)[0]))


if __name__ == "__main__":
    unittest.main()
