"""Tests for the claims check: does a draft agree with everything the person is on record saying?

    python -m unittest tests.test_claims -v

What is proved here: only the brand's own people count, never a presenter or a guest; a claim that goes
against the record, drops a condition, brings back a retired statement or offers what they do not offer is
stopped; no quote passes unless it is really there and whole; a person's override is kept as an override and
is never evidence; and for a regulated brand the compliance check, sending and the ready-to-post folder all
hold words the check found a problem in, while a check nobody ran is shown and holds nothing. The bakery, the clinic and every word they say are invented.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import unittest
from datetime import date
from pathlib import Path

from smf import brands, cli
from smf.posting import compliance as C
from smf.posting import send as SEND
from smf.studio import claims, claims_check as CC, claims_record as CR, export, journal
from smf.studio import posts as P
from smf.studio.files import StudioError
from smf.studio.lint import Rules
from smf.studio.review.store import BatchStore
from smf.video import transcribe
from tests import test_variants as TVA
from tests import test_video as TV
from tests.posting_fakes import SendCase

TOMAS, MINA = "Tomas Okafor", "Mina Castellane"
OLD, NEW = "2026-03-02 clinic talk", "2026-08-20 clinic talk"
FIRST_TALK = [
    (MINA, 0.8, "Everybody should run through knee pain, it always heals by itself, does it not?"),
    (TOMAS, 1.0, "You can keep running with a sore knee, but only if the pain stays under three out of ten. "
                 "Icing the knee for ten minutes helps most runners."),
    (MINA, 1.0, "Right, sure."),
    (TOMAS, 1.0, "Strength work twice a week protects the knee."),
]
LATER_TALK = [
    (MINA, 0.8, "Do you still tell people to use ice?"),
    (TOMAS, 1.0, "I stopped recommending ice for the knee. Icing the knee does not help most runners."),
]


class ClaimsCase(SendCase):
    def setUp(self):
        super().setUp()
        for name, talk in ((OLD, FIRST_TALK), (NEW, LATER_TALK)):
            self.talk(self.clinic, name, talk)

    def talk(self, brand, name, talk):
        transcribe.write_transcript(brand, name, words=TV.lay_out(talk), source={"media": "talk.mp4", "made_by": "a test"})

    def cli(self, *args):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            rc = cli.main(["claims"] + list(args))
        self.assertNotIn("\u2014", said.getvalue())
        return rc, said.getvalue()

    def draft(self, text, brand=None, pid="p1", **kw):
        """One post in a batch, with no claims check yet."""
        brand = brand or self.clinic
        self.batch(brand, [self.post(brand, pid=pid, text=text, sourcing="passed", **kw)])
        return CC.prepare(brand, batch="week-1")

    def passage(self, words, brand=None):
        with CR.Record(brand or self.clinic) as record:
            return next(p for p in record.rows if CR.plain(words) in CR.plain(p["text"]) or words in p["also"])

    def quote(self, words, brand=None):
        return {"passage": self.passage(words, brand)["id"], "words": words}

    def check(self, packet, *rows, brand=None):
        brand = brand or self.clinic
        path = os.path.join(self.tmp.name, "verdicts.json")
        named = {c["id"].split("-")[0]: c["id"] for c in packet["claims"]}          # "C1" here is that claim's whole name
        rows = [dict({"claim": "C%d" % n, "why": "It was read in full."}, **r) for n, r in enumerate(rows, 1)]
        rows = [dict(r, claim=named.get(r["claim"], r["claim"])) for r in rows]
        Path(path).write_text(json.dumps({"verdicts": rows}), encoding="utf-8")
        return CC.check(brand, packet["name"], path)

    def result(self, packet, *rows, brand=None):
        problems, results = self.check(packet, *rows, brand=brand)
        self.assertEqual(problems, [])
        return results[0]

    def position(self, kind, says, brand=None, **kw):
        return claims.add_position(brand or self.clinic, kind, says, "a call on 1 June", TOMAS, confirm=True, **kw)


class TestTheRecord(ClaimsCase):
    def test_only_the_brands_own_people_count_and_a_question_is_kept_apart_from_the_answer(self):
        mine, hers = self.passage("Strength work twice a week"), self.passage("it always heals by itself")
        self.assertTrue(mine["ours"])
        self.assertFalse(hers["ours"])
        self.assertIn("run through knee pain", mine["asked"])                    # "Right, sure." did not end the answer
        self.assertIn("three out of ten", mine["text"])
        self.assertEqual((mine["who"], mine["date"], mine["place"][:3]), (TOMAS, "2026-03-02", "at "))

    def test_a_guest_or_a_transcript_with_no_names_backs_nothing_and_says_so(self):
        self.talk(self.clinic, "2026-09-01 guest", [("Priya Vantongeren", 1.0, "Massage guns repair torn tendons overnight."),
                                                    (MINA, 1.0, "Really, overnight?")])
        self.talk(self.clinic, "2026-09-02 no names", [("", 1.0, "Bananas prevent every cramp.")])
        passages, notes = CR.build(self.clinic)
        self.assertFalse([p for p in passages if p["ours"] and ("tendons" in p["text"] or "Bananas" in p["text"])])
        self.assertTrue(any("2026-09-01 guest" in n for n in notes) and any("does not say who is speaking" in n for n in notes))

    def test_private_and_assistant_notes_are_never_in_it_and_a_file_needs_a_yes_to_be_theirs(self):
        journal.add(self.clinic, "Cold weather makes calves tighter.", when=date(2026, 5, 5))
        journal.add(self.clinic, "I nearly closed the clinic.", private=True)
        journal.add(self.clinic, "They seem to like calves.", kind="claude")
        page = Path(self.clinic.path("Inputs", "Material", "about page.txt"))
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text("Every first visit takes an hour.", encoding="utf-8")
        page.with_name("leaflet.pdf").write_bytes(b"%PDF invented")
        passages, notes = CR.build(self.clinic)
        said = " ".join(p["text"] for p in passages)
        self.assertIn("calves tighter", said)
        self.assertNotIn("nearly closed", said)
        self.assertNotIn("seem to like", said)
        self.assertFalse(self.passage("Every first visit")["ours"])
        self.assertTrue(any("leaflet.pdf" in n for n in notes))
        self.position("our-file", "Inputs/Material/about page.txt")
        self.assertTrue(self.passage("Every first visit")["ours"])

    def test_agreement_never_hides_the_one_sentence_that_disagrees(self):
        for n in range(12):
            journal.add(self.clinic, "Icing the knee helps most runners, visit %d." % n, when=date(2026, 4, 1))
        claim = self.draft("Icing the knee helps most runners.")["claims"][0]
        with CR.Record(self.clinic) as record:
            against = [record.passages[i]["text"] for i, _why in claim["against"]]
        self.assertTrue(any("does not help most runners" in t for t in against))

    def test_a_brand_never_sees_another_brands_record(self):
        self.assertFalse([p for p in CR.build(self.bakery)[0] if "knee" in p["text"]])


class TestVerdicts(ClaimsCase):
    def test_what_the_record_supports_passes_and_unchanged_words_are_not_checked_twice(self):
        packet = self.draft("Strength work twice a week protects the knee.")
        r = self.result(packet, {"verdict": "supported", "for": [self.quote("Strength work twice a week protects the knee.")]})
        self.assertEqual((r["state"], r["why"]), (claims.PASSED, []))
        again = CC.prepare(self.clinic, batch="week-1")
        self.assertEqual((again["pieces"], again["already"]), ([], 1))
        self.assertEqual(len(CC.prepare(self.clinic, batch="week-1", again=True)["pieces"]), 1)

    def test_a_contradiction_blocks_and_shows_their_words(self):
        packet = self.draft("Icing the knee helps most runners.")
        r = self.result(packet, {"verdict": "contradicted", "against": [self.quote("Icing the knee does not help most runners.")]})
        self.assertEqual(r["state"], claims.BLOCKED)
        self.assertIn(NEW, r["why"][0])

    def test_a_dropped_condition_blocks_when_it_stands_in_the_same_answer(self):
        packet = self.draft("You can keep running with a sore knee.", self.bakery_like())
        whole = "You can keep running with a sore knee, but only if the pain stays under three out of ten."
        brand = self.bakery
        r = self.result(packet, {"verdict": "condition missing", "for": [self.quote(whole, brand)],
                                 "condition": self.quote("only if the pain stays under three out of ten.", brand)}, brand=brand)
        self.assertEqual(r["state"], claims.BLOCKED)
        self.assertIn("leaves out a condition", r["why"][0])

    def bakery_like(self):
        """The bakery with the same talk: rules that block do so for a brand that is not regulated too."""
        brands.update("maple-and-main", {"identities": [{"id": "person", "kind": "person", "display_name": TOMAS},
                                                        {"id": "company", "kind": "company", "display_name": "Maple & Main"}]})
        self.bakery = brands.load("maple-and-main")
        self.talk(self.bakery, OLD, FIRST_TALK)
        return self.bakery

    def test_a_condition_from_somewhere_else_is_the_persons_call(self):
        brand = self.bakery_like()
        journal.add(brand, "Lift heavy only when a coach is watching you.", when=date(2026, 6, 6))
        packet = self.draft("Strength work twice a week protects the knee.", brand)
        r = self.result(packet, {"verdict": "condition missing",
                                 "for": [self.quote("Strength work twice a week protects the knee.", brand)],
                                 "condition": self.quote("Lift heavy only when a coach is watching you.", brand)}, brand=brand)
        self.assertEqual((r["state"], len(r["left"])), (claims.PASSED, 1))        # shown, not required, for a bakery

    def test_not_on_record_is_shown_and_holds_only_a_regulated_brand_until_they_say_yes(self):
        row = {"verdict": "not on record", "why": "Nothing about socks."}
        self.assertEqual(self.result(self.draft("Tight socks end shin pain.", self.bakery), row, brand=self.bakery)["state"], claims.PASSED)
        r = self.result(self.draft("Tight socks end shin pain."), row)
        self.assertEqual(r["state"], claims.BLOCKED)
        self.assertEqual(claims.decide(self.clinic, r["code"][:12], TOMAS, "I tell every patient this.")["kind"], claims.YES)
        self.assertEqual(claims.standing(self.clinic, "Tight socks end shin pain.")["state"], claims.PASSED)

    def test_a_sentence_that_states_nothing_needs_no_yes_but_the_person_sees_it(self):
        r = self.result(self.draft("See you all on Saturday morning."), {"verdict": "not a claim", "why": "An invitation."})
        self.assertEqual((r["state"], r["no_claim"]), (claims.PASSED, ["See you all on Saturday morning."]))
        self.assertIn("say why", self.check(self.draft("See you on Sunday morning."), {"verdict": "not a claim", "why": ""})[0][0])

    def test_when_the_record_says_both_the_newest_counts_and_on_safety_the_cautious_one(self):
        old, new = self.quote("Icing the knee for ten minutes helps most runners."), self.quote("Icing the knee does not help most runners.")
        both = {"verdict": "supported", "for": [old], "against": [new]}
        text = "Icing the knee for ten minutes helps most runners."
        self.assertIn("safety", self.check(self.draft(text), both)[0][0])          # they have to say which it is
        with CR.Record(self.clinic) as record:
            def side(**kw):
                return CC._settle(record, dict(both, **kw))
            self.assertEqual(side(safety=False), "against")
            self.assertEqual(side(safety=True, cautious="for"), "for")
            self.assertEqual(side(safety=True, cautious="undecided"), "")
            journal.add(self.clinic, "Ice is fine for a knee after a run.")
            self.assertEqual(CC._settle(record, dict(both, safety=False, against=[old])), "")      # same day: nobody can tell

    def test_their_own_recorded_sentence_is_shown_and_never_blocked_outright(self):
        brand = self.bakery_like()
        packet = self.draft("Icing the knee for ten minutes helps most runners.", brand)
        journal.add(brand, "Icing the knee does nothing for most runners.", when=date(2026, 8, 8))
        r = self.result(packet, {"verdict": "contradicted",
                                 "against": [self.quote("Icing the knee does nothing for most runners.", brand)]}, brand=brand)
        self.assertEqual(r["state"], claims.PASSED)
        self.assertIn("Their own recorded words", r["why"][0])


class TestQuotes(ClaimsCase):
    def refused(self, words, passage=None, text="You can keep running with a sore knee."):
        q = {"passage": passage or self.passage("You can keep running")["id"], "words": words}
        problems, _r = self.check(self.draft(text), {"verdict": "supported", "for": [q]})
        self.assertEqual(claims.read_log(self.clinic), [])                         # a refused answer records nothing
        return " ".join(problems)

    def test_a_quote_has_to_be_theirs_real_whole_and_long_enough(self):
        self.assertIn("not in passage", self.refused("You can always keep running with a sore knee"))
        self.assertIn("leaves out part of a sentence", self.refused("You can keep running with a sore knee"))
        self.assertIn("too short", self.refused("sore knee"))
        self.assertIn("not the brand's own words", self.refused("it always heals by itself", self.passage("it always heals by itself")["id"]))
        self.assertIn("no passage called", self.refused("You can keep running", "r0000000"))

    def test_a_no_cut_off_the_front_of_a_quote_is_caught(self):
        self.assertIn("leaves out part of a sentence", self.refused(
            "recommending ice for the knee.", self.passage("I stopped recommending ice")["id"]))

    def test_every_claim_needs_a_verdict_and_what_is_listed_against_it_an_answer(self):
        packet = self.draft("Icing the knee helps most runners. Strength work protects the knee.")
        self.assertRegex(self.check(packet, {"claim": "C2", "verdict": "not on record"})[0][0], r"C1-\w+ was skipped")
        said = self.check(packet, {"verdict": "supported", "why": "", "for": [self.quote("Icing the knee for ten minutes helps most runners.")]},
                          {"verdict": "not on record"})[0]
        self.assertTrue(any("listed against it" in p for p in said), said)

    def test_what_is_left_out_is_listed_and_a_short_no_is_still_a_claim(self):
        packet = self.draft("Never ice it. Are you coming? https://example.com #knees")
        self.assertEqual([c["claim"] for c in packet["claims"]], ["Never ice it."])
        self.assertIn("NOT ASKED ABOUT", CC.packet_text(packet))


class TestPositions(ClaimsCase):
    def test_nothing_is_saved_without_a_yes_a_source_and_a_name(self):
        args = ["positions", "--brand", "stride-physio", "--add", "retired", "--says", "Ice every sore knee.", "--term", "ice every"]
        self.assertEqual(self.cli(*args)[0], 1)                                    # no source, no name
        args += ["--source", "call on 1 June", "--by", TOMAS]
        self.assertIn("NOT saved", self.cli(*args)[1])
        self.assertEqual(claims.load_positions(self.clinic), [])
        self.assertEqual(self.cli(*args + ["--confirm"])[0], 0)
        self.assertEqual(claims.load_positions(self.clinic)[0]["by"], TOMAS)

    def test_a_retired_statement_is_refused_even_after_a_clean_check(self):
        text = "Strength work twice a week protects the knee."
        self.result(self.draft(text), {"verdict": "supported", "for": [self.quote(text)]})
        self.position("retired", "Strength work twice a week is enough.", terms=["strength work twice"], now="Three times a week.")
        s = claims.standing(self.clinic, text)
        self.assertEqual(s["state"], claims.BLOCKED)
        self.assertIn("Now: Three times a week.", s["why"][0])
        self.assertIn("taken back", self.check(CC.prepare(self.clinic, batch="week-1", again=True),
                                               {"verdict": "supported", "for": [self.quote(text)]})[0][0])

    def test_a_service_they_do_not_offer_is_refused_and_saying_no_to_it_is_not(self):
        self.position("not-offered", "Massage guns", terms=["massage gun"])
        rows = claims.load_positions(self.clinic)
        self.assertEqual([r["level"] for r in claims.refusals(self.clinic, "Book a massage gun session.", rows)], [claims.BLOCK])
        self.assertEqual([r["level"] for r in claims.refusals(self.clinic, "We don't sell massage guns.", rows)], [claims.ASK])
        self.assertEqual([r["level"] for r in claims.refusals(self.clinic, "No pain, only a massage gun.", rows)], [claims.BLOCK])

    def test_once_the_services_are_listed_an_unknown_offer_is_asked_about(self):
        self.position("service", "Running assessment", terms=["gait check"])
        rows = claims.load_positions(self.clinic)
        self.assertEqual(claims.refusals(self.clinic, "Book a gait check this week.", rows), [])
        self.assertEqual([r["level"] for r in claims.refusals(self.clinic, "We offer tooth whitening.", rows)], [claims.ASK])

    def test_a_saved_condition_has_to_travel_with_its_claim(self):
        self.position("condition", "Running with pain", terms=["running with pain"], must=["under three", "talk to a physio"])
        rows = claims.load_positions(self.clinic)
        self.assertEqual([r["level"] for r in claims.refusals(self.clinic, "Running with pain is fine.", rows)], [claims.BLOCK])
        self.assertEqual(claims.refusals(self.clinic, "Running with pain is fine under three out of ten.", rows), [])

    def test_a_damaged_file_is_never_read_as_nothing_set(self):
        self.write(claims.POSITIONS, "{ torn")
        with self.assertRaises(StudioError):
            claims.load_positions(self.clinic)
        self.assertTrue(claims.hold(self.clinic, "Rye is out at seven."))

    def write(self, parts, text):
        Path(self.clinic.path(*parts)).write_text(text, encoding="utf-8")


class TestTheLog(ClaimsCase):
    TEXT = "Icing the knee helps most runners."

    def blocked(self):
        return self.result(self.draft(self.TEXT), {"verdict": "contradicted",
                                                   "against": [self.quote("Icing the knee does not help most runners.")]})

    def test_an_override_is_kept_as_one_never_a_pass_and_never_evidence(self):
        r = self.blocked()
        with self.assertRaises(StudioError):
            claims.decide(self.clinic, r["code"][:12], TOMAS, "")
        self.assertEqual(claims.decide(self.clinic, r["code"][:12], TOMAS, "An old post, kept on purpose.")["kind"], claims.OVERRIDE)
        s = claims.standing(self.clinic, self.TEXT)
        self.assertEqual(s["state"], claims.OVERRIDDEN)
        self.assertIn(TOMAS, s["why"][0])
        self.assertEqual(claims.hold(self.clinic, self.TEXT), "")
        self.assertFalse([p for p in CR.build(self.clinic)[0] if p["kind"] == "approved post"])
        self.assertIn("not a pass", self.cli("log", "--brand", "stride-physio")[1])
        with self.assertRaises(StudioError):
            claims.decide(self.clinic, r["code"][:12], TOMAS, "Again.")            # nothing is waiting any more

    def test_a_decision_covers_only_what_was_shown(self):
        r = self.blocked()
        claims.decide(self.clinic, r["code"][:12], TOMAS, "Kept on purpose.")
        self.position("retired", "Icing the knee helps", terms=["icing the knee helps"])
        self.assertEqual(claims.standing(self.clinic, self.TEXT)["state"], claims.BLOCKED)

    def test_an_edit_makes_it_stale_and_spacing_does_not(self):
        self.blocked()
        about = "post:week-1.json:p1"
        self.assertEqual(claims.standing(self.clinic, self.TEXT + " Often.", about)["state"], claims.STALE)
        self.assertEqual(claims.standing(self.clinic, self.TEXT + "\n", about)["state"], claims.BLOCKED)
        self.assertEqual(claims.standing(self.clinic, "Other words.", "post:week-1.json:p9")["state"], claims.NOT_RUN)

    def test_a_damaged_log_is_could_not_check(self):
        self.blocked()
        with open(claims.log_path(self.clinic), "a", encoding="utf-8") as f:
            f.write("{ torn\n")
        self.assertIn("damaged", claims.hold(self.clinic, self.TEXT))
        self.assertEqual([r["outcome"] for r in C.look(self.clinic)["rows"] if r["kind"] == "post"], [C.UNKNOWN])


class TestItReallyHolds(ClaimsCase):
    TEXT = "Strength work twice a week protects the knee."

    def setUp(self):
        super().setUp()
        self.clinic = brands.update("stride-physio", {"compliance": {"disclaimer": "General information.", "sign_off_by": TOMAS,
                                                                     "hold_terms": ["shockwave"], "drop_terms": []}})

    def gates(self, brand, text):
        post = self.post(brand, text=text, sourcing="passed")
        return [g for g, _why in SEND.gate(brand, post, Rules.for_brand(brand), "metricool")[0]]

    def row(self, brand):
        return next(r for r in C.look(brand, batch="week-1")["rows"])

    def test_a_check_nobody_ran_is_shown_and_a_problem_it_found_holds_a_regulated_brand(self):
        packet = self.draft(self.TEXT)
        path = self.clinic.path("Output", "batches", "week-1.json")
        store = BatchStore(self.clinic, [path])
        post = P.load_batch(path, self.clinic.id)[0][0]
        why_not = lambda: export._why_not(store, post, path, P.media_digests(post))            # noqa: E731
        row = self.row(self.clinic)
        self.assertEqual((row["outcome"], row["claims"]), (C.PASSED, claims.NOT_RUN))
        self.assertIn("claims check has not been run", " ".join(row["why"]))
        self.assertNotIn("claims", self.gates(self.clinic, self.TEXT))
        self.assertIsNone(why_not())
        code = self.result(packet, {"verdict": "not on record"})["code"]
        self.assertEqual((self.row(self.clinic)["outcome"], self.row(self.clinic)["claims"]), (C.HELD, claims.BLOCKED))
        self.assertIn("claims", self.gates(self.clinic, self.TEXT))
        self.assertIn("claims check", why_not())
        self.assertNotIn("claims", self.gates(self.clinic, self.TEXT + " Often."))       # edited since: shown, not held
        claims.decide(self.clinic, code[:12], TOMAS, "It is what we teach.")
        self.assertNotIn("claims", self.gates(self.clinic, self.TEXT))
        self.assertIsNone(why_not())

    def test_another_brand_is_shown_it_and_never_held(self):
        self.position("retired", "Rye is out at seven.", self.bakery, terms=["out at seven"])
        self.draft("Rye is out at seven.", self.bakery)
        row = self.row(self.bakery)
        self.assertEqual((row["outcome"], row["claims"]), (C.WAITING, claims.BLOCKED))
        self.assertNotIn("claims", self.gates(self.bakery, "Rye is out at seven."))


class TestClips(TVA.VariantCase):
    def test_the_words_on_a_clip_are_checked_and_its_own_speech_backs_them(self):
        self.plan(self.clinic, n=1)
        packet = CC.prepare(self.clinic, recording=TVA.REC, only=["A1"])
        claim = next(c for c in packet["claims"] if c["claim"] == "Knee pain starts at the hip")
        self.assertEqual(packet["passages"][claim["for"][0]]["kind"], "this clip")
        self.assertFalse(any("8 out of 10" in packet["passages"][i]["text"] for i in claim["for"]))
        spoken = next(p for p in packet["pieces"] if p["own"])
        self.assertNotIn("sore knees actually", spoken["text"])

    def test_what_they_really_said_in_a_clip_is_theirs_to_decide_never_refused_by_code(self):
        self.plan(self.bakery, n=1)
        spoken = next(p for p in CC.clip_pieces(self.bakery, TVA.REC)[("A1", "v1")] if p["own"])
        claims.add_position(self.bakery, "retired", "Dense loaves", "a call", TVA.AVA, terms=["dense loaves"], confirm=True)
        self.assertEqual(claims.standing(self.bakery, spoken["text"])["state"], claims.BLOCKED)
        mine = claims.standing(self.bakery, spoken["text"], own=True)
        self.assertEqual((mine["state"], [r["level"] for r in mine["left"]]), (claims.PASSED, [claims.ASK]))


class TestTheCommand(ClaimsCase):
    def test_the_whole_road_in_plain_words(self):
        b = ("--brand", "stride-physio")
        self.draft("Icing the knee helps most runners.")
        rc, said = self.cli("prepare", *b, "--batch", "week-1", "--again")
        self.assertEqual(rc, 0, said)
        packet = Path(re.search(r"write the verdicts: (.+)", said).group(1)).read_text(encoding="utf-8")
        self.assertIn("NOT OURS", packet)
        claim = re.search(r"C1-\w{4}", packet).group(0)
        verdicts = Path(self.tmp.name, "v.json")
        verdicts.write_text(json.dumps({"verdicts": [{"claim": claim, "verdict": "contradicted", "why": "They stopped saying it.",
                                                      "against": [self.quote("Icing the knee does not help most runners.")]}]}), encoding="utf-8")
        rc, said = self.cli("check", *b, "--packet", "posts-week-1", "--verdicts", str(verdicts))
        self.assertEqual(rc, 1)
        code = re.search(r"\[code (\w+)\]", said).group(1)
        self.assertEqual(self.cli("decide", *b, "--code", code, "--by", TOMAS, "--why", "Kept on purpose.")[0], 0)
        self.assertEqual(self.cli("record", *b)[0], 0)
        self.assertIn("OURS", self.cli("record", *b, "--find", "strength work")[1])
        self.assertEqual(self.cli("prepare", *b, "--batch", "nope")[0], 1)
        self.assertEqual(self.cli("check", *b, "--packet", "../x", "--verdicts", str(verdicts))[0], 1)


if __name__ == "__main__":
    unittest.main()
