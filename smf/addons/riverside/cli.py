"""cli.py - the `riverside` verb. Every action needs --brand.

    find         look in the Downloads folder (or --from another) for new tracks, and propose which belong together
    file         copy one take into the brand's recordings under a clean name (the originals stay where they are)
    voices       several people: say who was on which camera, and every word gets the name of whose microphone it is on
    plan-check   prove the edit plan, and list what would be cut; makes nothing
    render       make the videos in the plan (--dry-run prints the list of shots and makes nothing)
    status       where every Riverside recording of this brand stands, and the next step

It never contacts Riverside and never sends anything. Transcribing is the usual `transcribe`, which shows its cost.
"""
from __future__ import annotations

import argparse
import os

from smf import brands
from smf.video.common import VideoError, fmt_ts, list_recordings, minutes_words
from smf.video.video_cli import _guard

ACTIONS = ("find", "file", "voices", "plan-check", "render", "status")


def _parser(action, about, recording=False):
    ap = argparse.ArgumentParser(prog="factory.py riverside %s" % action, description=about)
    ap.add_argument("--brand", required=True, help="which brand this is for (there is no default)")
    if recording:
        ap.add_argument("--recording", required=True, help="the recording's folder name inside Inputs/Recordings")
    return ap


def _show_found(found):
    for take in found["takes"]:
        print("Take %s" % take["id"])
        for t in take["tracks"]:
            print("  %s: '%s' (%s%s)" % ("the shared screen" if t["role"] == "screen" else "a person", t["name"],
                                         fmt_ts(t["seconds"], 0), "" if t["aligned"] else ", not named as an Aligned download"))
        if len(take["tracks"]) == 1:
            print("  Nothing else there belongs with it.")
        for note in take["unsure"]:
            print("  Please check: " + note)
    if not found["takes"]:
        print("No new Riverside recording in '%s'." % found["folder"])
    if found["waiting"]:
        print("Still downloading, so left alone: %s." % ", ".join(found["waiting"]))
    for name, why in found["unreadable"]:
        print("Not checked: '%s' (%s)" % (name, why))
    for name, brand, recording in found["filed"]:
        print("Already filed: '%s' is '%s' in %s." % (name, recording, brand))
    if found["others"]:
        print("%d other video(s) there do not carry a Riverside name. If one of them is the recording, file it by its "
              "location with --face and --screen." % found["others"])


def _find(args):
    from smf.addons.riverside import takes
    ap = _parser("find", "Look for new Riverside downloads. Reads only.")
    ap.add_argument("--from", dest="folder", help="the folder to look in (your Downloads folder unless you say)")
    a = ap.parse_args(args)
    brands.load(a.brand)
    found = takes.look(a.folder)
    _show_found(found)
    return 1 if found["unreadable"] and not found["takes"] else 0


def _file(args):
    from smf.addons.riverside import takes
    ap = _parser("file", "Copy one take into the brand's recordings.")
    ap.add_argument("--name", required=True, help='the recording\'s name, for example "2026-09-12 Dense loaves"')
    ap.add_argument("--take", help="the take, as `find` names it")
    ap.add_argument("--from", dest="folder", help="the folder `find` looked in, if it was not Downloads")
    ap.add_argument("--face", action="append", default=[], help="instead of --take: a person's video; repeat for each person")
    ap.add_argument("--screen", help="with --face: the shared screen's video")
    ap.add_argument("--screen-late", type=float, help="seconds the screen's file started after the face's, for tracks "
                                                      "that are not Aligned downloads")
    a = ap.parse_args(args)
    brand = brands.load(a.brand)
    if bool(a.take) == bool(a.face) or (a.screen and not a.face):
        raise VideoError("Say which take with --take, or name the files yourself with --face and --screen. Not both.")
    faces, screen = a.face, a.screen
    if a.take:
        take = next((t for t in takes.look(a.folder)["takes"] if t["id"] == a.take), None)
        if not take:
            raise VideoError("There is no new take called '%s' there. Look again with `riverside find`." % a.take)
        faces = [t["path"] for t in take["tracks"] if t["role"] == "face"]
        screen = next((t["path"] for t in take["tracks"] if t["role"] == "screen"), None)
    record = takes.file_take(brand, a.name, faces, screen, a.screen_late, say=print)
    for note in record["notes"]:
        print("Note: " + note)
    people = [t for t in record["tracks"] if t["role"] == "face"]
    print("Filed as '%s' (%s). The downloads are untouched." % (a.name, minutes_words(people[0]["seconds"])))
    if len(people) > 1:
        print("There are %d people, each on their own camera. After the transcript, use riverside voices, then sync and "
              "multicam: they show whoever is talking%s."
              % (len(people), ", for two cameras at a time" if len(people) > 2 else ""))
    if len(people) == 1 or record["sound"]:
        print("Next: transcribe '%s' (the cost is shown first)." % (record["sound"] or people[0]["file"]))
    return 0


def _voices(args):
    from smf.addons.riverside import voices
    ap = _parser("voices", "Name every voice by whose microphone it is on. Costs nothing.", recording=True)
    ap.add_argument("--person", action="append", default=[], metavar='"A=Their Name"', required=True,
                    help="who is on which camera; repeat for each camera")
    a = ap.parse_args(args)
    if any("=" not in p for p in a.person):
        raise VideoError('Say it like this: --person "A=Ava Lindqvist" --person "B=Jonah Pell".')
    got = voices.name(brands.load(a.brand), a.recording, dict(p.split("=", 1) for p in a.person), say=print)
    print("Named: %s." % ", ".join("%s (%d words)" % (p, got["said"][p]) for p in got["people"]))
    for p in got["people"]:
        if not got["said"][p]:
            print("Nobody was heard on %s's microphone. Is that the right camera?" % p)
    moved = sum(len(m["words"]) for m in got["moved"])
    print("%d of %d words were under the wrong voice and have been put right." % (moved, got["words"]))
    for m in sorted(got["moved"], key=lambda m: -len(m["words"]))[:5]:
        if len(m["words"]) >= 5:
            print("  %s  %d words, %s and not %s: \"%s\"" % (fmt_ts(m["start"], 0), len(m["words"]), m["now"], m["was"],
                                                          " ".join(m["words"][:12])))
    print("Next: sync, then multicam. The tracks already start together, so: --a-offset 0 --b-offset 0 --sound '%s'."
          % voices.EVERYONE)
    return 0


def _show_plan(ready, videos, shots=False):
    for v in videos:
        print("%s: %s, %s, %d shot(s)" % (v["name"], v["title"] or "no title", fmt_ts(v["seconds"], 0), len(v["shots"])))
        for c in v.get("cuts", []):
            print("  cut  %s - %s  \"%s\"" % (fmt_ts(c["from"]), fmt_ts(c["to"]), c["words"]))
        if v.get("tightened"):
            print("  %d long pause(s) or filler(s) taken out as well" % v["tightened"])
        for c in v.get("still_in", []):
            print("  STILL IN, listen to it: %s \"%s\" (%s)" % (fmt_ts(c["from"]), c["words"], c["why"]))
        if shots:
            for s in v["shots"]:
                print("  %8s  %-6s  %5.1fs  from %s in the recording"
                      % (fmt_ts(s["at"] / ready.fps), s["show"], s["frames"] / ready.fps, fmt_ts(s["first"] / ready.fps)))
        for note in v["notes"]:
            print("  Note: " + note)


def _check(args, action, shots, a=None):
    from smf.addons.riverside import edit
    if a is None:
        ap = _parser(action, "Prove the edit plan against the transcript and the videos. Makes nothing.", recording=True)
        ap.add_argument("--only", action="append", help="just this one: wide, or a clip such as A1; repeat for more")
        a = ap.parse_args(args)
    ready, _plan, videos = edit.prepare(brands.load(a.brand), a.recording, a.only)
    _show_plan(ready, videos, shots)
    problems = [p for v in videos for p in v["problems"]]
    if problems:
        raise edit.PlanProblems(problems)
    print("\nThe plan holds. Nothing was made.")
    return 0


def _render(args):
    from smf.addons.riverside import edit
    ap = _parser("render", "Make the videos in the edit plan.", recording=True)
    ap.add_argument("--only", action="append", help="just this one: wide, or a clip such as A1; repeat for more")
    ap.add_argument("--dry-run", action="store_true", help="print the list of shots; make nothing")
    a = ap.parse_args(args)
    if a.dry_run:
        return _check(args, "render", True, a)
    ready, made = edit.render(brands.load(a.brand), a.recording, a.only, say=print)
    print("")
    _show_plan(ready, [v for v, _e in made])
    for v, entry in made:
        print("Made %s: %s   (a page of stills to look at first: %s)" % (v["name"].lower(), entry["file"], entry["sheet"]))
    print("\nStop here. Nothing has captions yet and nothing goes out. The person watches these and says yes, or what to "
          "change.")
    return 0


def _status(args):
    from smf.addons.riverside import edit, takes
    ap = _parser("status", "Where this brand's Riverside recordings stand.")
    ap.add_argument("--recording", help="just this one")
    a = ap.parse_args(args)
    brand = brands.load(a.brand)
    if a.recording:
        names = [a.recording]
    else:
        names = [n for n in list_recordings(brand) if os.path.isfile(os.path.join(takes.recording_dir(brand, n), takes.RECORD))]
    if not names:
        print("No Riverside recording has been filed for %s yet." % brand.name)
        return 0
    failed = 0
    for name in names:
        try:
            state, after = edit.standing(brand, name)
            print("%s: %s. Next: %s." % (name, state.rstrip("."), after))
        except VideoError as e:                      # one damaged recording must not hide the others, or pass for fine
            failed += 1
            print("%s: could not be checked. %s" % (name, e))
    return 1 if failed else 0


@_guard
def cli_riverside(args):
    if args and args[0] in ("-h", "--help"):
        print(__doc__.split("\n\n", 1)[1].strip("\n"))
        return 0
    if not args or args[0] not in ACTIONS:
        print("Say what to do: riverside %s. For example: riverside find --brand ..." % " | ".join(ACTIONS))
        return 1
    action, rest = args[0], args[1:]
    if action == "plan-check":
        return _check(rest, action, False)
    return {"find": _find, "file": _file, "voices": _voices, "render": _render, "status": _status}[action](rest)
