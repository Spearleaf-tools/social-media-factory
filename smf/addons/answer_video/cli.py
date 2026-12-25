"""cli.py - the answer-video verb. Every action needs --brand.

  new      start a script from a question people really ask
  voices   list the saved voices, or save one for a role
  check    everything that can be known from the words. Free
  recheck  mark a recorded fact as looked at today
  preview  draw the pictures and lay out the words, the cost and the text under the video. Free
  approve  record a person's yes to that preview
  speak    make the voice: says the cost, and sends only with --confirm
  render   the finished video, its contact sheet and the words that go under it
  deliver  copy the finished video to where the posting tools look. Posts nothing

Each returns 0 when it did its job and 1 when it could not, with a plain sentence saying why.
"""
from __future__ import annotations

import argparse
import math

from smf import brands
from smf.addons.answer_video import AnswerVideoError
from smf.brands import BrandError
from smf.posting.ledger import LedgerError
from smf.posting.shorts import ShortsError
from smf.research.store import ResearchError
from smf.studio.files import StudioError
from smf.studio.render import RenderError, SpecError
from smf.video.common import VideoError

ACTIONS = ("new", "voices", "check", "recheck", "preview", "approve", "speak", "render", "deliver")
_OURS = (AnswerVideoError, BrandError, LedgerError, ShortsError, ResearchError, StudioError, RenderError, SpecError,
         VideoError)


def _show(title, items):
    if items:
        print(title)
        for item in items:
            print("  - %s" % item)


def _bill(cost):
    return ("%d line%s to voice, %d characters (%d credits on ElevenLabs), about $%.2f with finding the word times"
            % (cost["lines"], "" if cost["lines"] == 1 else "s", cost["characters"], cost["credits"], cost["usd"]))


def cli_answer_video(args):
    action = args[0] if args else None
    if action in ("-h", "--help"):
        print("factory.py answer-video <what to do> --brand <id>\n\nWhat to do: %s.\nAdd --help after any of them."
              % ", ".join(ACTIONS))
        return 0
    if action not in ACTIONS:
        print("Say what to do with the answer video: %s." % ", ".join(ACTIONS))
        return 1
    ap = argparse.ArgumentParser(prog="factory.py answer-video %s" % action, allow_abbrev=False,
                                 description="A short video that answers one question, in a voice made with AI.")
    ap.add_argument("--brand", required=True, help="which brand this is for (there is no default)")
    if action not in ("voices", "recheck"):
        ap.add_argument("--batch", required=True, help="the batch's name, like \"january\"")
        ap.add_argument("--name", required=(action != "check"), help="the video's name"
                        + (" (leave out to check the whole batch)" if action == "check" else ""))
    if action == "new":
        ap.add_argument("--from", dest="chosen_from", required=True,
                        help="where the question was chosen: \"<question list's folder>#q03\", "
                             "\"audience.questions_they_ask[0]\", or \"person\"")
        ap.add_argument("--question", help="with --from person: the question in their words")
        ap.add_argument("--two-people", action="store_true", help="one voice asks and another answers")
    elif action == "voices":
        ap.add_argument("--role", choices=("narrator", "asker", "answerer"), help="save a voice for this role")
        ap.add_argument("--voice-id", help="the voice's id in their ElevenLabs account")
        ap.add_argument("--model", default="eleven_v4", help="the voice model (eleven_v4 unless you say otherwise)")
        ap.add_argument("--kind", choices=("library", "copy"),
                        help="library: one of ElevenLabs' own voices. copy: a copy of a real person's voice")
        ap.add_argument("--person", default="", help="copy: whose voice it is")
        ap.add_argument("--permission", default="", help="copy: the words they gave permission in")
        ap.add_argument("--date", default="", help="copy: the day they gave it, like 2026-12-01")
        ap.add_argument("--public-figure", choices=("yes", "no"), help="copy: is this person a public figure?")
    elif action == "recheck":
        ap.add_argument("--fact", required=True, help="the fact's id, after opening its source and seeing it still says so")
    elif action == "approve":
        ap.add_argument("--by", required=True, help="who said yes")
    elif action in ("speak", "deliver"):
        ap.add_argument("--confirm", action="store_true",
                        help="really send the words (it costs money)" if action == "speak" else "really copy the files")
        if action == "speak":
            ap.add_argument("--cap", type=float, metavar="DOLLARS",
                            help="change the most this whole batch may spend, when the person says so")
    a = ap.parse_args(args[1:])
    try:
        return globals()["_" + action](brands.load(a.brand), a)
    except _OURS as e:
        print(str(e))
        _show("What to fix:", getattr(e, "findings", None))
        return 1
    except OSError as e:
        print("A file could not be read or written (%s). Check that the disk has room and that the brand's folder is "
              "not open in another program." % (e.strerror or "unknown reason"))
        return 1


def _new(brand, a):
    from smf.addons.answer_video import make, script
    path = script.start(brand, a.batch, a.name, a.chosen_from, a.question, a.two_people)
    print("Started '%s' with the question exactly as it was chosen. Fill in %s, then run the check."
          % (a.name, make.where(brand, path)))
    return 0


def _voices(brand, a):
    from smf.addons.answer_video import make
    if a.role:
        make.save_voice(brand, a.role, a.voice_id, a.model, a.kind, a.person, a.permission, a.date, a.public_figure)
        print("Saved the %s's voice for %s." % (a.role, brand.name))
        return 0
    saved = (brand.data.get("video") or {}).get("answer_voices") or {}
    if not saved:
        print("%s has no voices saved for answer videos yet." % brand.name)
        return 0
    for role in make.ROLES:
        if role in saved:
            entry, wrong = saved[role], make.voice_problem(saved[role])
            whose = ("a copy of %s's voice, with their permission from %s" % (entry["permission"]["person"],
                     entry["permission"]["date"]) if not wrong and entry["kind"] == "copy" else "from ElevenLabs' own library")
            print("%s: %s" % (role.capitalize(), "can't be used. " + wrong if wrong else whose + "."))
    return 0


def _check(brand, a):
    from smf.addons.answer_video import AnswerVideoError as Wrong, script
    found, stopped = {}, False
    for name in [a.name] if a.name else script.names(brand, a.batch):
        try:
            found[name] = script.load(brand, a.batch, name)
        except Wrong as e:
            stopped = True
            _show("%s: %s" % (name, e), e.findings)
            continue
        errors, warnings = script.check(brand, found[name])
        stopped = stopped or bool(errors)
        _show("%s, fix these first:" % name, errors)
        _show("%s, look at these (you decide):" % name, warnings)
        seconds = script.estimated_seconds(found[name])
        print("%s: the answer is out after about %d seconds, and it runs about %d seconds in all."
              % (name, round(script.answer_ends(found[name], seconds)), round(sum(seconds) + script.GAP * len(seconds))))
    if not a.name:
        if not found and not stopped:
            print("There are no scripts in that batch yet, so nothing was checked.")
            return 1
        _show("Across the batch, look at these (you decide):", script.check_batch(found))
    if stopped:
        return 1
    print("Nothing in the words stops a preview.")
    return 0


def _recheck(brand, a):
    from smf.addons.answer_video import script
    row = script.mark_checked(brand, a.fact)
    print("Marked as checked today: %s" % row.get("claim"))
    return 0


def _preview(brand, a):
    from smf.addons.answer_video import make
    out = make.preview(brand, a.batch, a.name)
    print("%s\n" % out["script"]["title"])
    for line in out["script"]["lines"]:
        print("%s: %s" % (line["who"].capitalize(), line["say"].strip()))
    print("\nUnder the video:\n%s" % out["under"])
    _show("Look at these (you decide):", out["warnings"])
    print("Pictures: %s (all of them on one page: %s)" % (make.where(brand, out["folder"]), make.where(brand, out["overview"])))
    print("The voice: %s. %s" % (_bill(out["cost"]), make.price_words()))
    print("Nothing was sent. Show the person the words and the pictures, and record their yes with approve.")
    return 0


def _approve(brand, a):
    from smf.addons.answer_video import make
    make.approve(brand, a.batch, a.name, a.by)
    print("Recorded %s's yes to these exact words, pictures and voices. Any change needs a new one." % a.by.strip())
    return 0


def _speak(brand, a):
    from smf.addons.answer_video import make
    if a.cap is not None:
        if not (math.isfinite(a.cap) and a.cap > 0):
            raise AnswerVideoError("The cap is an amount in dollars, like 5.")
        make.change(brand, a.batch, lambda d: d.update(cap_usd=a.cap))
    out = make.speak(brand, a.batch, a.name, confirm=a.confirm)
    if not out["lines"] and not out["to_hear"]:
        print("Every line already has its voice. Nothing was sent.")
    elif out["sent"]:
        print("Made the voice: %s. The batch has used about $%.2f of its $%.2f cap. Listen to it before going on."
              % (_bill(out), out["spent"] + out["usd"], out["cap"]))
    else:
        print("This would send %s. %s The batch has used about $%.2f of its $%.2f cap. Nothing was sent. Run the same "
              "command with --confirm to make it." % (_bill(out), make.price_words(), out["spent"], out["cap"]))
        if out.get("no_key"):
            print("No ElevenLabs key is set up yet, so it cannot be made until one is added (set up ElevenLabs).")
    return 0


def _render(brand, a):
    from smf.addons.answer_video import make
    out = make.render(brand, a.batch, a.name, say=print)
    _show("Look at these (you decide):", out["notes"])
    print("Made the video: %.1f seconds, with the full answer out by %.1f. Its picture and sound match (%.2f and %.2f "
          "seconds), and its sound is at %.1f LUFS." % (out["seconds"], out["answer_by"], out["seconds"], out["sound"], out["lufs"]))
    print("Video: %s\nContact sheet: %s" % (make.where(brand, out["film"]), make.where(brand, out["sheet"])))
    print("Look at the contact sheet, then have the person watch it all with the sound on.")
    return 0


def _deliver(brand, a):
    from smf.addons.answer_video import make
    out = make.hand_over(brand, a.batch, a.name, confirm=a.confirm)
    place = "%s in %s" % (out["file"], make.where(brand, out["folder"]))
    if out["already"]:
        print("It is already there: %s. Nothing was changed." % place)
    elif out["copied"]:
        print("Copied, with its words: %s. Nothing is posted. Schedule it with shorts, and turn on each platform's "
              "AI label when it goes up." % place)
    else:
        print("This would copy the video and its words to %s. Nothing was copied. Once the person has watched it, run "
              "the same command with --confirm." % place)
    return 0
