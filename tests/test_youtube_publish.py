"""From four locked approvals to a published long video.

    python -m unittest tests.test_youtube_publish -v

Every brand, word, account and file in here is invented, and the scheduling service is a stand-in.
"""
from __future__ import annotations

import io
import json
import os
import tracemalloc
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from tests.posting_fakes import CLINIC, SendCase, Service, brand_answers, drop_video, target

from smf import brands
from smf.posting import send as SEND
from smf.posting.provider import ProviderError
from smf.studio import grounding, journal, posts as P
from smf.youtube import YouTubeError
from smf.youtube import approvals as AP
from smf.youtube import describe as D
from smf.youtube import publish as PB
from smf.youtube import script as S
from smf.youtube import thumbnail as TH
from smf.youtube import titles as T
from smf.youtube import video as V
from smf.youtube.youtube_cli import cli_youtube
from tests.test_brands import BAKERY
from tests.test_posting import FakeResponse

WHEN = "2030-01-05 09:00"
PARTS = ["Why a clock cannot tell you", "The poke test, step by step", "When the test misleads you"]
SAY = ("This loaf looked ready. It was not. Our sourdough ferments for at least 18 hours and we still test every batch. "
       "Here are three things that tell you when dough is ready. If you bake at home, this is for you.")
HOOK = {"promise": "how to tell when dough is ready", "say": SAY, "show": "The dense loaf, cut open.",
        "on_screen": "Looked ready. Was not.", "proof": "Our sourdough ferments for at least 18 hours",
        "proof_source": "fact:ferment-18h", "plan": "three things that tell you when dough is ready", "persona": "If you bake at home"}
LINES = " ".join(["Press the dough with a floured finger and watch the dent."] * 6)
CHAPTERS = [(0, "The dough that looked ready"), (60, PARTS[0]), (180, PARTS[1]), (300, PARTS[2])]
CLINIC_DISCLAIMER = "This is general information, not medical advice."


def script_text(say=SAY, parts=PARTS, lines=LINES):
    out = ["# Dough", "", "## The dough that looked ready", "Say: " + say, "Show: The loaf.", "Source: fact:ferment-18h", ""]
    for p in parts:
        out += ["## " + p, "Say: " + lines, "Show: Hands and dough.", ""]
    return "\n".join(out)


class Multipart(Service):
    """The stand-in service, answering the way the real one does for a file sent in several parts."""

    def __init__(self):
        Service.__init__(self)
        self.received, self.during = {}, None

    def __call__(self, req, timeout=None):
        url = req.full_url
        if "upload-transactions" in url and req.get_method() == "PUT":
            asked = json.loads(req.data.decode("utf-8"))["parts"]
            if len(asked) > 1:
                self.uploads.append("many")
                return FakeResponse({"data": {"uploadType": "MULTIPART", "uploadId": "u", "key": "k", "parts": [
                    dict(p, partNumber=i, presignedUrl="https://storage.invalid/part/%d" % i) for i, p in enumerate(asked, 1)]}})
        if "upload-transactions" in url and "multipart" in json.loads(req.data.decode("utf-8")):
            return FakeResponse({"data": {"fileUrl": "https://media.invalid/big"}})
        if "/part/" in url:
            self.received[int(url.rsplit("/", 1)[1])] = bytes(req.data)
            if self.during:
                self.during()
        return Service.__call__(self, req, timeout)


class PublishCase(SendCase):
    BAKERY_ANSWERS = brand_answers(BAKERY, targets=[target("person", "youtube", 101)],
                                   offers=[{"id": "class", "name": "Saturday class", "what": "A hands-on class.",
                                            "call_to_action": "Book a Saturday class", "link": "https://example.com/classes"}])
    BAKERY_ANSWERS["audience"]["questions_they_ask"] = ["How do I know when the dough has proofed enough?"]
    CLINIC_ANSWERS = brand_answers(CLINIC, compliance={"pack": "health", "hold_terms": ["shockwave therapy"],
                                                      "disclaimer": CLINIC_DISCLAIMER, "sign_off_by": "Tomas Okafor"})

    def setUp(self):
        SendCase.setUp(self)
        grounding.add_fact(self.bakery, "Our sourdough ferments for at least 18 hours", "Our own production sheet",
                           fact_id="ferment-18h")
        opened = mock.patch("smf.posting.accounts.open_provider",
                            lambda brand, allow_writes=False, opener=None: self.provider(allow_writes))
        opened.start()
        self.addCleanup(opened.stop)

    # ------------------------------------------------------------------ an honest, finished video
    def video(self):
        b = V.new_video(self.bakery, topic="Knowing when dough has proofed", identity="person", today="2029-12-01",
                        keyword="how do i know when dough has proofed enough", source_ref="audience.questions_they_ask[0]")
        for tail in ("the poke test, filmed", "for home bakers", None):
            V.add_title(self.bakery, b, T.with_keyword(b["keyword"], tail), "question-as-typed")
        V.choose_title(b, 3)
        b["thumbnails"] = [{"name": "a", "layout": "words", "text": "Looked ready.\nWas not.", "accent": "not"}]
        b["chosen_thumbnail"] = "a"
        b["hook"] = dict(HOOK)
        V.set_structure(b, "straight-answer", 7, PARTS)
        V.set_call_to_action(self.bakery, b, "comparing", "class")
        b["description"]["answer"] = ("Dough is ready when a floured finger leaves a dent that fills back slowly. Our "
                                      "sourdough ferments for at least 18 hours, and we still test every batch.")
        b["tags"] = ["sourdough", "proofing dough"]
        b["chapters"] = [{"at": at, "title": title} for at, title in CHAPTERS]
        folder = Path(V.save(self.bakery, b))
        Path(S.path_for(folder)).write_text(script_text(), encoding="utf-8")
        drop_video(self.bakery.path("Output", "edits"), "final.mp4", width=1920, height=1080, seconds=400)
        (folder / "thumbnails").mkdir()
        (folder / "thumbnails" / "thumb-a.png").write_bytes(b"an invented thumbnail")
        b["release"].update(video="Output/edits/final.mp4", made_for_kids=False)
        V.save(self.bakery, b)
        return b

    def approve_all(self, b, upto="final"):
        for step in AP.STEPS[:AP.STEPS.index(upto) + 1]:
            AP.approve(self.bakery, b, step, "yes, %s is good" % step, facts_checked=True)
        V.save(self.bakery, b)
        return b

    def ready(self):
        return self.approve_all(self.video())

    def cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = cli_youtube(list(args))
        return rc, out.getvalue()

    def publish(self, b, *more):
        return self.cli("publish", "--brand", "maple-and-main", "--video", b["video_id"], *more)

    def states(self, b):
        return [r["state"] for r in AP.states(self.bakery, b)]

    def refused(self, words, work, *args, **kw):
        with self.assertRaises(YouTubeError) as e:
            work(*args, **kw)
        self.assertIn(words, str(e.exception))


# ============================================================================ approvals
class TestApprovals(PublishCase):
    def test_a_yes_needs_the_persons_words_and_its_turn(self):
        b = self.video()
        for empty in ("", "   ", "...", "<their words>"):
            self.refused("own words", AP.approve, self.bakery, b, "title", empty)
        self.refused("comes first", AP.approve, self.bakery, b, "opening", "yes")
        self.assertEqual(b["approvals"], {})
        AP.approve(self.bakery, b, "title", "  love it,\n go ")
        self.assertEqual(b["approvals"]["title"]["quote"], "love it, go")

    def test_looking_without_a_quote_changes_nothing(self):
        b = self.video()
        before = Path(V.video_dir(self.bakery, b["video_id"]), V.BRIEF_JSON).read_bytes()
        rc, out = self.cli("approve", "--brand", "maple-and-main", "--video", b["video_id"], "--step", "title")
        self.assertEqual(rc, 0, out)
        self.assertIn(b["chosen_title"], out)
        self.assertIn("Nothing was approved", out)
        self.assertEqual(Path(V.video_dir(self.bakery, b["video_id"]), V.BRIEF_JSON).read_bytes(), before)

    def test_all_four_lock_and_survive_a_reload(self):
        b = self.ready()
        self.assertEqual(self.states(V.load(self.bakery, b["video_id"])), [AP.APPROVED] * 4)

    def test_a_changed_title_unlocks_everything_after_it_and_says_so(self):
        b = self.ready()
        old = b["chosen_title"]
        V.choose_title(b, 1)
        self.assertEqual(self.states(b), [AP.CHANGED] * 4)
        self.assertTrue(all(r["changed"] == ["the title"] for r in AP.states(self.bakery, b)))
        b["chosen_title"] = old
        self.assertEqual(self.states(b), [AP.APPROVED] * 4, "the same words are still the ones they said yes to")

    def test_a_changed_script_leaves_the_earlier_steps_locked(self):
        b = self.ready()
        path = Path(S.path_for(V.video_dir(self.bakery, b["video_id"])))
        path.write_text(script_text(lines=LINES + " Then wait."), encoding="utf-8")
        self.assertEqual(self.states(b), [AP.APPROVED, AP.APPROVED, AP.CHANGED, AP.CHANGED])

    def test_changes_to_each_part_of_the_final_video_are_named(self):
        b = self.ready()
        b["tags"] = ["bread"]
        b["release"]["first_comment"] = "What do you bake?"
        self.assertEqual(AP.states(self.bakery, b)[3]["changed"], ["the tags", "the first comment"])
        os.remove(self.bakery.path("Output", "edits", "final.mp4"))
        self.assertIn("the video file", AP.states(self.bakery, b)[3]["changed"])

    def test_status_shows_every_step_and_one_next_step(self):
        b = self.approve_all(self.video(), "opening")
        rc, out = self.cli("status", "--brand", "maple-and-main", "--video", b["video_id"])
        self.assertEqual(rc, 0)
        self.assertIn("The opening: approved", out)
        self.assertIn("The full script: waiting", out)
        self.assertEqual(out.count("Next:"), 1)
        self.assertIn("--step script", out)


class TestChecksBeforeAYes(PublishCase):
    def opening(self, **changes):
        b = self.approve_all(self.video(), "title")
        b["hook"].update(changes)
        return b

    def test_the_opening_needs_promise_proof_and_plan_that_are_really_said(self):
        for change, words in (({"promise": ""}, "what it promises"), ({"proof": ""}, "a reason to believe"),
                              ({"plan": ""}, "the plan"), ({"persona": ""}, "who the video is for"), ({"proof": "We won a prize"}, "do not say it"),
                              ({"proof_source": ""}, "where it is recorded"),
                              ({"proof_source": "fact:nope"}, "no such fact"),
                              ({"proof_source": "everyone knows"}, "not somewhere"),
                              ({"plan": "four things that tell you", "say": SAY.replace("three", "four")}, "has 3 counted parts")):
            with self.subTest(change):
                self.refused(words, AP.approve, self.bakery, self.opening(**change), "opening", "yes")

    def test_the_opening_runs_promise_proof_plan_and_who_it_is_for(self):
        moved = "If you bake at home, this is for you. " + SAY.replace(" If you bake at home, this is for you.", "")
        self.refused("out of order", AP.approve, self.bakery, self.opening(say=moved), "opening", "yes")
        late = "This loaf cost me a day. " + SAY.split("It was not. ")[1]
        for say, words in ((late, "comes before the promise"), (SAY + " I have an MBA and a PhD.", "lists degrees")):
            with self.subTest(words):
                rep = AP.approve(self.bakery, self.opening(say=say), "opening", "yes")
                self.assertIn(words, "\n".join(rep.warnings))

    def test_an_opening_approved_before_the_record_said_who_it_is_for_stays_approved(self):
        b = self.approve_all(self.video(), "title")
        del b["hook"]["persona"]
        with mock.patch.object(AP, "check_step", return_value=(V.Report(), True, False)):
            AP.approve(self.bakery, b, "opening", "yes")
        b["hook"]["persona"] = ""
        self.assertEqual(AP.states(self.bakery, b)[1]["state"], AP.APPROVED)
        b["hook"]["persona"] = "If you bake at home"
        self.assertEqual(AP.states(self.bakery, b)[1]["state"], AP.CHANGED)

    def test_a_comment_word_is_refused_and_the_ways_scripts_drift_are_notes(self):
        self.refused("comment word", AP.approve, self.bakery, self.script(script_text(lines=LINES + " Comment LOAF.")),
                     "script", "yes")
        self.assertEqual(AP._drift({}, S.parse("## A\nSay: Comment below and tell me how your loaf went.\n")), ([], []))
        b = self.script(script_text(lines="As I said, " + LINES + " Results vary.").replace(
            "Show: The loaf.", "Say: %s\nShow: The loaf." % " ".join(["We bake bread every day."] * 45), 1))
        said = "\n".join(AP.approve(self.bakery, b, "script", "yes").warnings)
        for words in ("before the first useful part", "points back at the opening", "ends on a caveat",
                      "start with the same words"):
            self.assertIn(words, said)

    def test_a_picture_that_failed_or_is_not_the_checked_one_is_never_approved(self):
        b = self.video()
        folder = Path(V.video_dir(self.bakery, b["video_id"]), "thumbnails")
        spec, sha = b["thumbnails"][0], P.file_sha256(folder / "thumb-a.png")
        good = {"name": "a", "legible": True, "why": "", "word_problems": [], "drawn_from": spec, "sha": sha}

        def drawn(**change):
            (folder / TH.REPORT_NAME).write_text(json.dumps({"thumbnails": [dict(good, **change)]}), encoding="utf-8")

        bad = (({"word_problems": ["the words cover the face"]}, "cover the face"),
               ({"drawn_from": dict(spec, text="Wet is right")}, "not been drawn and checked as it is now"),
               ({"sha": "0" * 64}, "not the one that was drawn"), ({"name": "b"}, "not been drawn"))
        for step in ("title", "final"):
            for change, words in bad:
                with self.subTest(step=step, change=change):
                    drawn(**change)
                    self.refused(words, AP.approve, self.bakery, b, step, "yes", facts_checked=True)
            drawn()
            self.approve_all(b, "script" if step == "title" else "final")
        drawn(word_problems=["the words cover the face"])
        b["release"]["thumbnail"] = "Output/own.png"
        self.assertEqual(AP._picture_problem(self.bakery, b), [], "a picture the person gave is not the drawing")
        b["release"]["thumbnail"] = ""
        (folder / TH.REPORT_NAME).write_text(json.dumps({"thumbnails": [{"name": "a", "legible": True}]}), encoding="utf-8")
        self.assertEqual(self.states(b), [AP.APPROVED] * 4)
        AP.approve(self.bakery, b, "final", "yes", facts_checked=True)      # a report from an earlier version still counts

    def script(self, text):
        b = self.approve_all(self.video(), "opening")
        Path(S.path_for(V.video_dir(self.bakery, b["video_id"]))).write_text(text, encoding="utf-8")
        return b

    def test_the_script_keeps_the_approved_opening_and_every_promised_part(self):
        for text, words in ((script_text(say="Hello there. " + SAY), "does not begin with the opening"),
                            (script_text(parts=PARTS[:2]), "not paid off"),
                            (script_text().replace("fact:ferment-18h", "fact:nope"), "cannot be used"),
                            (script_text(lines=LINES + " It works for 95 percent of people."), "95")):
            with self.subTest(words):
                self.refused(words, AP.approve, self.bakery, self.script(text), "script", "yes")

    def test_long_sentences_and_thin_parts_are_flagged_not_refused(self):
        b = self.script(script_text(lines="Press it " + "and then again " * 12 + "until it stops."))
        rep = AP.approve(self.bakery, b, "script", "yes")
        self.assertIn("a lot for one breath", "\n".join(rep.warnings))
        b = self.script(script_text(lines="Press it."))
        self.assertIn("really paid off", "\n".join(AP.approve(self.bakery, b, "script", "yes").warnings))

    def test_private_journal_words_never_reach_a_script(self):
        entry = "I nearly closed the whole shop that winter because the oven debt was crushing us"
        with mock.patch.object(journal, "load", return_value={
                "entries": [{"id": "j1", "text": entry, "private": True}], "private_older": []}):
            b = self.script(script_text(lines=LINES + " " + entry + "."))
            self.refused("private journal", AP.approve, self.bakery, b, "script", "yes")

    def final(self, **release):
        b = self.approve_all(self.video(), "script")
        b["release"].update(release)
        return b

    def test_the_final_video_needs_its_answers_and_files(self):
        for change, words in (({"video": ""}, "no finished video"), ({"video": "Output/edits/gone.mp4"}, "not a video file"),
                              ({"thumbnail": "Output/gone.png"}, "no finished picture"),
                              ({"made_for_kids": None}, "made for kids"),
                              ({"made_for_kids": True, "first_comment": "Hi"}, "comments off")):
            with self.subTest(change):
                self.refused(words, AP.approve, self.bakery, self.final(**change), "final", "yes", facts_checked=True)

    def test_a_title_nobody_chose_does_not_hold_the_final_video(self):
        b = self.final()
        b["titles"][0]["text"] = "How do I know when dough has proofed enough? The 5 signs"
        self.assertTrue(any("Title 1: The title promises 5" in p for p in V.check(self.bakery, b, final=True).problems))
        AP.approve(self.bakery, b, "final", "yes", facts_checked=True)

    def test_chapters_must_be_real_and_fit_the_real_length(self):
        b = self.final()
        b["chapters"] = []
        self.refused("still the planned ones", AP.approve, self.bakery, b, "final", "yes", facts_checked=True)
        b["chapters"] = [{"at": at, "title": t} for at, t in CHAPTERS[:3]] + [{"at": 401, "title": "Too late"}]
        self.refused("after the video ends", AP.approve, self.bakery, b, "final", "yes", facts_checked=True)

    def test_a_length_that_cannot_be_read_is_said_out_loud(self):
        with mock.patch("smf.posting.shorts.probe_video", return_value=None):
            rep = AP.approve(self.bakery, self.final(), "final", "yes", facts_checked=True)
        self.assertIn("NOT checked", "\n".join(rep.warnings))

    def test_a_regulated_brand_needs_its_named_sign_off(self):
        brand = self.clinic
        b = V.new_video(brand, topic="Shin pain", identity="person", today="2029-12-01")
        rep = V.Report()
        folder = V.video_dir(brand, b["video_id"])
        Path(S.path_for(folder)).write_text("# X\n\n## One\nSay: We may suggest shockwave therapy.\nShow: A leg.\n",
                                            encoding="utf-8")
        self.assertTrue(AP._script_sign_off(brand, b, rep))
        with mock.patch.object(AP, "check_step", return_value=(rep, True, True)), \
                mock.patch.object(AP, "ready_problem", return_value=""):
            self.refused("Tomas Okafor", AP.approve, brand, b, "script", "yes")
            self.refused("Tomas Okafor", AP.approve, brand, b, "script", "yes", signed_by="Somebody Else")
            AP.approve(brand, b, "script", "yes", signed_by="tomas okafor")
        self.assertEqual(b["approvals"]["script"]["signed_by"], "tomas okafor")

    def test_a_curly_or_a_straight_quote_on_screen_never_hides_the_sign_off(self):
        curly, straight = "The runner\u2019s \u201creset\u201d", "The runner's \"reset\""
        b = V.new_video(self.clinic, topic="Shin pain", identity="person", today="2029-12-01")
        path = Path(S.path_for(V.video_dir(self.clinic, b["video_id"])))
        for saved in (curly, straight):
            clinic = brands.update(self.clinic.id, {"compliance": {"hold_terms": [saved]}})
            for typed in (curly, straight):
                path.write_text("# X\n\n## One\nSay: Try this at home.\nShow: A leg.\nOn screen: %s\n" % typed, encoding="utf-8")
                self.assertTrue(AP._script_sign_off(clinic, b, V.Report()), (saved, typed))
            self.assertEqual(clinic.data["compliance"]["hold_terms"], [saved])


# ============================================================================ publishing
class TestPublish(PublishCase):
    def test_a_face_that_may_no_longer_be_used_stops_an_approved_video(self):
        b = self.ready()
        with mock.patch("smf.youtube.thumbnail.validate_spec", lambda *_a, **_k: ["The presenter has not agreed to that photo."]):
            rc, said = self.publish(b, "--when", WHEN, "--privacy", "private", "--confirm")
        self.assertNotEqual(rc, 0)
        self.assertIn("has not agreed", said)
        self.assertEqual(self.service.accepted, [])

    def test_the_preview_shows_everything_and_leaves_nothing_behind(self):
        b = self.ready()
        before = sorted(str(p) for p in Path(self.bakery.home).rglob("*"))
        rc, out = self.publish(b, "--when", WHEN, "--privacy", "private")
        self.assertEqual(rc, 0, out)
        for words in (b["chosen_title"], "00:00 The dough that looked ready", "proofing dough", "thumb-a.png",
                      "Made for kids: no", "Who can see it: private", WHEN, "Nothing was sent", "YouTube Studio"):
            self.assertIn(words, out)
        self.assertEqual(sorted(str(p) for p in Path(self.bakery.home).rglob("*")), before)
        self.assertEqual(self.service.accepted, [])
        self.assertEqual(self.service.uploads, [])

    def test_confirm_sends_exactly_what_was_approved_once(self):
        b = self.video()
        b["release"].update(category="HOWTO_STYLE", first_comment="What do you bake?")
        self.approve_all(b)
        rc, out = self.publish(b, "--when", WHEN, "--privacy", "unlisted", "--confirm")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.service.accounts_posted_to(), ["101"])
        (_account, body), = self.service.accepted
        self.assertEqual(body["youtubeData"], {"title": b["chosen_title"], "privacy": "unlisted", "madeForKids": False,
                                               "type": "video", "tags": ["sourdough", "proofing dough"],
                                               "category": "HOWTO_STYLE"})
        self.assertEqual(body["media"], ["https://media.invalid/101/1"])
        self.assertEqual(body["videoThumbnailUrl"], "https://media.invalid/101/2")
        self.assertEqual(body["firstCommentText"], "What do you bake?")
        self.assertEqual(body["text"], V.description(self.bakery, b))
        receipt = json.loads(Path(SEND.sent_log_path(self.bakery)).read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(receipt["title_sha256"], SEND.text_sha(b["chosen_title"]), "results find a video by its title")

        rc, out = self.publish(b, "--when", "2030-02-01 09:00", "--privacy", "public", "--confirm")
        self.assertEqual(rc, 1)
        self.assertIn("already scheduled", out)
        os.remove(PB.batch_path(self.bakery, b))                # even with its batch file gone, the record remembers
        rc, out = self.publish(b, "--when", "2030-02-01 09:00", "--privacy", "public", "--confirm")
        self.assertEqual(rc, 1, out)
        self.assertEqual(len(self.service.accepted), 1)

    def test_a_batch_of_other_posts_under_the_same_name_is_left_alone(self):
        b = self.ready()
        path = PB.batch_path(self.bakery, b)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        P.save_batch([self.post(self.bakery, "li-1", approved=False), self.post(self.bakery, "li-2", approved=False)], path)
        before = Path(path).read_bytes()
        for more in (("--by-hand",), ("--when", WHEN, "--privacy", "private", "--confirm")):
            rc, out = self.publish(b, *more)
            self.assertEqual(rc, 1, out)
            self.assertIn("Other posts are saved", out)
        self.assertEqual(Path(path).read_bytes(), before)
        self.assertEqual(self.service.accepted, [])

    def test_a_sign_off_the_brand_asks_for_later_is_needed_before_it_goes_out(self):
        b = self.ready()
        self.bakery = brands.update(self.bakery.id, {"compliance": {
            "hold_terms": ["press the dough"], "disclaimer": "Ovens differ.", "sign_off_by": "Ava Lee"}})
        ways = (("--by-hand",), ("--when", WHEN, "--privacy", "private"))
        for more in ways:
            rc, out = self.publish(b, *more)
            self.assertEqual(rc, 1, out)
            self.assertIn("sign-off from Ava Lee", out)
        self.assertFalse(Path(V.video_dir(self.bakery, b["video_id"]), PB.READY).exists())
        AP.approve(self.bakery, b, "script", "yes", signed_by="Ava Lee")
        V.save(self.bakery, b)
        rc, out = self.publish(b, *ways[1])
        self.assertEqual(rc, 0, out)

    def test_privacy_and_time_are_never_assumed(self):
        b = self.ready()
        rc, out = self.publish(b, "--when", WHEN)
        self.assertEqual(rc, 1)
        self.assertIn("never assumes", out)
        rc, out = self.publish(b, "--privacy", "private")
        self.assertIn("Say when", out)
        rc, out = self.publish(b, "--when", "2020-01-05 09:00", "--privacy", "private")
        self.assertEqual(rc, 1)
        self.assertIn("would NOT be sent", out)

    def test_it_refuses_without_every_approval(self):
        b = self.approve_all(self.video(), "script")
        rc, out = self.publish(b, "--when", WHEN, "--privacy", "private", "--confirm")
        self.assertEqual(rc, 1)
        self.assertIn("The final video and its description: waiting", out)
        self.assertEqual(self.service.requests, [])

    def test_a_file_swapped_after_the_yes_is_refused(self):
        b = self.ready()
        with open(self.bakery.path("Output", "edits", "final.mp4"), "ab") as f:
            f.write(b"one more frame")
        rc, out = self.publish(b, "--when", WHEN, "--privacy", "private", "--confirm")
        self.assertEqual(rc, 1)
        self.assertIn("the video file", out)
        self.assertEqual(self.service.accepted, [])

    def test_it_refuses_an_account_that_is_not_linked_and_offers_the_other_way(self):
        b = self.ready()
        self.bakery.data["accounts"]["targets"] = []
        rc, lines = PB.schedule(self.bakery, b, WHEN, "private", provider=self.provider())
        self.assertEqual(rc, 1)
        self.assertIn("--by-hand", "\n".join(lines))

    def test_an_unclear_send_is_not_sent_again(self):
        b = self.ready()
        self.service.accept_then_fail_with = OSError("the line dropped")
        rc, out = self.publish(b, "--when", WHEN, "--privacy", "private", "--confirm")
        self.assertEqual(rc, 1, out)
        for more in (("--when", WHEN, "--privacy", "private", "--confirm"), ("--by-hand",)):
            rc, out = self.publish(b, *more)
            self.assertEqual(rc, 1)
            self.assertIn("never got a clear answer", out)
        self.assertEqual(len(self.service.accepted), 1)

    def test_what_youtube_would_refuse_never_reaches_a_send(self):
        good = {"title": "Dough", "tags": [], "privacy": "private", "made_for_kids": False}
        for change, words in (({"title": "x" * 101}, "101 characters"), ({"title": "a < b"}, "< or >"), ({"title": ""}, "no title"),
                              ({"privacy": "secret"}, "Who can see"), ({"made_for_kids": None}, "made for kids"),
                              ({"category": "BREAD"}, "categories"), ({"tags": ["y" * 60] * 9}, "over 500")):
            with self.subTest(change):
                post = self.post(self.bakery, platform="youtube", text="Words.", media=["a.mp4"], approved=False,
                                 youtube=dict(good, **change))
                self.assertIn(words, " ".join(f.detail for f in P.youtube_findings(post)))
        self.assertEqual(D.tag_problems(["a b"] * 83 + ["cc"]), [], "83 tags of 3+2, and one of 2, with 83 commas: 500")
        self.assertEqual(len(D.tag_problems(["a b"] * 83 + ["ccc"])), 1)


class TestOtherPostsAreUntouched(PublishCase):
    def test_a_short_still_gets_its_first_line_as_title_and_the_same_fingerprint(self):
        post = self.post(self.bakery, platform="youtube", text="Rye at seven.\nMore below.", media=["a.mp4"], approved=False)
        body = self.provider().build_body(post, ["https://media.invalid/1"], "UTC")
        self.assertEqual(body["youtubeData"], {"title": "Rye at seven.", "privacy": "public", "madeForKids": False, "type": "short"})
        self.assertNotIn("videoThumbnailUrl", body)
        import hashlib
        shown = {"text": post.text, "thread": [], "media": ["a.mp4"], "first_comment": "", "alt_text": "", "link": ""}
        self.assertEqual(P._shown_sha(post), hashlib.sha256(json.dumps(shown, sort_keys=True).encode("utf-8")).hexdigest())

    def test_only_a_long_video_may_be_larger_than_the_old_limit(self):
        drop_video(self.bakery.path("Output", "edits"), "big.mp4")
        with mock.patch.object(SEND, "MAX_UPLOAD_BYTES", 10):
            short = self.post(self.bakery, platform="youtube", media=["Output/edits/big.mp4"], approved=False)
            self.assertIn("too large", " ".join(SEND.media_checks(self.bakery, short)[1]))
            short.youtube = {"title": "Long"}
            self.assertEqual(SEND.media_checks(self.bakery, short)[1], [])


# ============================================================================ by hand
class TestByHand(PublishCase):
    def folder(self, b, name=PB.READY):
        return Path(V.video_dir(self.bakery, b["video_id"]), name)

    def test_the_folder_holds_everything_and_the_link_can_be_recorded(self):
        b = self.video()
        b["release"]["first_comment"] = "What do you bake?"
        self.approve_all(b)
        rc, out = self.publish(b, "--by-hand")
        self.assertEqual(rc, 0, out)
        folder = self.folder(b)
        self.assertEqual(sorted(p.name for p in folder.iterdir()),
                         [b["video_id"] + ".mp4", "READ ME.txt", "description.txt", "first-comment.txt", "tags.txt",
                          "thumbnail.png", "title.txt"])
        self.assertEqual((folder / "title.txt").read_text(encoding="utf-8").strip(), b["chosen_title"])
        self.assertEqual((folder / (b["video_id"] + ".mp4")).read_bytes(),
                         Path(self.bakery.path("Output", "edits", "final.mp4")).read_bytes())
        self.assertEqual(self.service.requests, [])

        from smf.posting.posting_cli import cli_results
        with redirect_stdout(io.StringIO()) as said:
            rc = cli_results(["--brand", "maple-and-main", "--by-hand", "youtube-" + b["video_id"], "--url",
                              "https://www.youtube.com/watch?v=abcdefghijk", "--when", "2025-01-05 09:00", "--confirm"])
        self.assertEqual(rc, 0, said.getvalue())
        self.assertEqual(PB.already_out(self.bakery, b)[0], "uploaded")
        for more in (("--by-hand",), ("--when", WHEN, "--privacy", "private", "--not-uploaded", "--confirm")):
            rc, out = self.publish(b, *more)
            self.assertEqual(rc, 1)
            self.assertIn("already on YouTube", out)

    def test_scheduling_after_a_folder_needs_the_person_to_say_it_was_never_used(self):
        b = self.ready()
        self.publish(b, "--by-hand")
        rc, out = self.publish(b, "--when", WHEN, "--privacy", "private", "--confirm")
        self.assertEqual(rc, 1)
        self.assertIn("--not-uploaded", out)
        rc, out = self.publish(b, "--when", WHEN, "--privacy", "private", "--not-uploaded", "--confirm")
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.service.accepted), 1)

    def test_an_earlier_folder_is_left_alone(self):
        b = self.ready()
        self.publish(b, "--by-hand")
        (self.folder(b) / "title.txt").write_text("their own note", encoding="utf-8")
        self.publish(b, "--by-hand")
        self.assertEqual((self.folder(b) / "title.txt").read_text(encoding="utf-8"), "their own note")
        self.assertTrue((self.folder(b, PB.READY + "-2") / "title.txt").is_file())

    def test_no_approval_no_folder(self):
        b = self.approve_all(self.video(), "script")
        rc, _out = self.publish(b, "--by-hand")
        self.assertEqual(rc, 1)
        self.assertFalse(self.folder(b).exists())


# ============================================================================ large files
class TestLargeUploads(PublishCase):
    def big(self, megabytes):
        path = self.bakery.path("Output", "big.mp4")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            for i in range(megabytes):
                f.write(bytes([i % 251]) * 1048576)
            f.write(b"the end")
        return path

    def setUp(self):
        PublishCase.setUp(self)
        self.service = Multipart()

    def test_every_byte_arrives_in_order_and_the_file_is_never_held_whole(self):
        path = self.big(60)
        sha = P.file_sha256(path)
        tracemalloc.start()
        with mock.patch.object(self.service, "received", _Hashes()) as got:
            url = self.provider(True).upload(path, 101, expect_sha256=sha)
            peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        self.assertEqual(url, "https://media.invalid/big")
        self.assertEqual(got.whole.hexdigest(), sha)
        self.assertLess(peak, 40 * 1048576, "only a few parts at a time, never the whole file")

    def test_a_file_changed_before_or_during_the_upload_is_caught(self):
        path = self.big(20)
        with self.assertRaises(ProviderError) as e:
            self.provider(True).upload(path, 101, expect_sha256="0" * 64)
        self.assertEqual(e.exception.kind, "media-changed")
        self.assertEqual(self.service.requests, [], "nothing was even asked for")

        def swap():
            self.service.during = None
            with open(path, "r+b") as f:
                f.seek(15 * 1048576)
                f.write(b"different")
        self.service.during = swap
        with self.assertRaises(ProviderError) as e:
            self.provider(True).upload(path, 101, expect_sha256=P.file_sha256(path))
        self.assertEqual(e.exception.kind, "media-changed")
        self.assertEqual(sorted(self.service.received), [1], "the changed part never left")


class _Hashes(dict):
    """Keeps a running fingerprint of what arrived instead of the bytes themselves."""

    def __init__(self):
        import hashlib
        dict.__init__(self)
        self.whole = hashlib.sha256()

    def __setitem__(self, key, value):
        self.whole.update(value)


if __name__ == "__main__":
    unittest.main()
