"""cli.py - the `reels` command. Everything that needs the app says plainly when it is not there."""
from __future__ import annotations

from smf import bootstrap, brands, keys
from smf.addons.reels import app as A
from smf.addons.reels import flow as F
from smf.posting.provider import ProviderError
from smf.studio.files import StudioError
from smf.video.common import VideoError, fmt_ts

USAGE = """
python factory.py reels check                                      is Instagram's Edits app here, answering, and the one this knows
python factory.py reels new --brand <id> --video <file>            copy a filmed take and put it in a new project (--name for a short name)
python factory.py reels takes --brand <id>                         the words as numbered lines, and which takes look repeated (--language, default en)
python factory.py reels cut --brand <id> --keep "14-124,141-270"   keep these words, drop the rest, print the text that is left
python factory.py reels finish --brand <id> --title "<8 words>"    sound, captions, title, export, level, a picture of frames
                                                                   (--fix "heard=right, heard=right" corrects misheard names)
python factory.py reels drop --brand <id> --words "317-320"        a note such as "cut that bit"; then finish again
python factory.py reels status --brand <id>                        every Reel in progress and its next step
python factory.py reels looks                                      the names of the app's caption and title styles
python factory.py reels remove --brand <id> --name <name>          delete this add-on's own project for one Reel (needs --confirm)

With several Reels in progress, add --name <name>. Needs a Mac with Instagram's Edits app. The original recording is never changed.
"""
VALUES = {"check": (), "looks": (), "status": ("--brand",), "new": ("--brand", "--video", "--name"),
          "takes": ("--brand", "--name", "--language"), "cut": ("--brand", "--name", "--keep"),
          "drop": ("--brand", "--name", "--words"), "finish": ("--brand", "--name", "--title", "--fix"),
          "remove": ("--brand", "--name")}
MUST = {"new": "--video", "cut": "--keep", "drop": "--words", "finish": "--title", "remove": "--name"}


def cli_reels(args):
    action = args[0] if args else ""
    if action in ("--help", "-h"):
        print(USAGE.strip())
        return 0
    if action not in VALUES:
        print("Say what to do: %s.\nFor help: python factory.py reels --help" % ", ".join(VALUES))
        return 2
    opts, _words, rc = bootstrap.read_options(args[1:], "reels", USAGE, flags=("--confirm",) if action == "remove" else (),
                                              values=VALUES[action])
    if rc is not None:
        return rc
    for need in ("--brand" if "--brand" in VALUES[action] else None, MUST.get(action)):
        if need and need not in opts:
            print("reels %s needs %s.\nFor help: python factory.py reels --help" % (action, need))
            return 2
    try:
        if action != "status" and not A.on_a_mac():
            raise A.ReelsError("Instagram's Edits app only runs on a Mac, so this add-on cannot work here. " + A.OTHER_WAY)
        if "--brand" in opts:
            brand = brands.load(opts["--brand"])
            return ACTIONS[action](brand, opts)
        return ACTIONS[action](opts)
    except (brands.BrandError, VideoError, StudioError, ProviderError) as e:
        print(keys.redact(str(e)))
    except OSError as e:
        print("A file could not be read or written (%s). Check that the disk has room and that the file is not open in "
              "another program." % (e.strerror or "unknown reason"))
    return 1


# ----------------------------------------------------------------------------- the app
def _check(_opts):
    place = A.installed()
    if not place:
        raise A.ReelsError("Instagram's Edits app is not on this Mac (looked in Applications). It is free: "
                           "https://edits.instagram.com/desktop/. " + A.OTHER_WAY)
    print("The Edits app is on this Mac.")
    app = A.App()
    with F.one_at_a_time():
        app.connect(print)
        editing = app.ask("appState", "screen") == "editor"
        app.require(A.EDITOR_TOOLS if editing else A.HOME_TOOLS)
    print("It is answering, and it accepts your key.")
    if app.version != A.TRIED_WITH:
        print("It says it is version %s. This add-on was worked out on %s, so look at the first Reel closely."
              % (app.version or "(not said)", A.TRIED_WITH))
    print("Every control this needs is there. Ready." if editing else
          "The controls for starting are there. The editing ones are checked when a project opens. Ready.")
    return 0


def _looks(_opts):
    app = A.App()
    with F.one_at_a_time():
        app.connect(print)
        for tool, what in (("listCaptionStyles", "Caption styles"), ("listTextPresets", "Title styles")):
            app.require({tool})
            print("%s:\n%s" % (what, keys.redact(_names_in(app.call(tool)))))
    print("Save the ones they choose in the brand's settings: video, reels, caption_style and title_style.")
    return 0


def _names_in(got):
    rows = next((v for v in got.values() if isinstance(v, list)), []) if isinstance(got, dict) else got
    if not isinstance(rows, list):
        return "  " + str(rows)[:4000]
    names = [str(r.get("name") or r.get("id") or "") if isinstance(r, dict) else str(r) for r in rows]
    if not any(names):
        raise A.ReelsError("The app listed its styles in a shape this does not know. Look at them in the app instead.")
    return "\n".join("  " + n for n in names if n)


# ----------------------------------------------------------------------------- the steps
def _print_text(rec):
    ranges = [tuple(r) for r in rec["kept"]]
    print("\nFINAL TEXT (read it once, as a viewer would):\n%s" % F.text_of(rec["words"], ranges))
    joined = F.joins(rec["words"], ranges)
    if joined:
        print("\nJOINS (does each one still make sense?):")
        for before, after, why in joined:
            print("  ... %s | %s ...%s" % (before, after, "   CHECK: " + why if why else ""))
    for words, why in F.still_repeated(rec["words"], ranges):
        print("  CHECK, still there: \"%s\" (%s)" % (words, why))


def _new(brand, opts):
    rec = F.new(brand, opts["--video"], opts.get("--name"))
    print("'%s' is in Edits, working on a copy. The original was not touched.\nNext: reels takes." % rec["name"])
    return 0


def _takes(brand, opts):
    rec = F.load(brand, opts.get("--name"))
    got = F.takes(brand, rec, opts.get("--language", "en"))
    for first, last, pause, text in got["lines"]:
        print("[%d-%d]%s %s" % (first, last, " (+%.1fs)" % pause if pause >= F.PAUSE else "", text))
    words = rec["words"]
    if got["cuts"] or got["looks"]:
        print("\nLOOKS LIKE A WRONG TAKE:")
        for c in got["cuts"]:
            print("  %d-%d: %s" % (c["lo"], c["hi"], c["why"]))
        for c in got["looks"]:
            print("  %d-%d, not certain, decide yourself: %s" % (c["lo"], c["hi"], c["why"]))
    print("\nA starting point, to check against the lines above: --keep \"%s\"" % F.written(got["suggested"]))
    print("(%d words. Repeats that open with different words are not found, so read the lines.)" % len(words))
    return 0


def _cut(brand, opts):
    rec = F.cut(brand, F.load(brand, opts.get("--name")), opts["--keep"])
    print("Kept %d piece(s): %s, from %s." % (len(rec["kept"]), fmt_ts(rec["seconds"], 0), fmt_ts(rec["was"], 0)))
    _print_text(rec)
    print("\nNext: reels finish, with a title. To take more out: reels drop.")
    return 0


def _drop(brand, opts):
    rec = F.drop(brand, F.load(brand, opts.get("--name")), opts["--words"])
    print("Taken out. It is now %s long." % fmt_ts(rec["seconds"], 0))
    _print_text(rec)
    print("\nNext: reels finish again. The captions are made afresh, and earlier corrections are kept.")
    return 0


def _finish(brand, opts):
    got = F.finish(brand, F.load(brand, opts.get("--name")), opts["--title"], opts.get("--fix", ""))
    print("Finished: %s\nLength %s, loudness %.1f LUFS, highest peak %.1f dB, 1080x1920."
          % (got["file"], fmt_ts(got["seconds"], 0), got["lufs"], got["peak"]))
    if abs(got["lufs"] - F.V.LOUDNESS["lufs"]) > 1.0 or got["peak"] > -1.0:
        print("CHECK: the loudness is off the usual %.0f LUFS. Listen before using it." % F.V.LOUDNESS["lufs"])
    print("Look at this picture of six frames: %s" % got["picture"])
    print("\nCAPTIONS:")
    for text in got["captions"]:
        print("  " + text)
    for seen, name in got["names"]:
        print("CHECK a name: \"%s\" may be \"%s\". If so: reels finish again with --fix \"%s=%s\"." % (seen, name, seen, name))
    for wrong in got["missed"]:
        print("CHECK: \"%s\" is split over two captions, so it was not corrected. Change it in the app." % wrong)
    if not got["look"]:
        print("\nThis brand has not chosen a caption or title style, so the app's standard one was used. See: reels looks.")
    return 0


def _status(brand, _opts):
    there = F.names(brand)
    if not there:
        print("No Reels in progress for %s." % brand.name)
    for name in there:
        rec = F.load(brand, name)
        done = rec.get("finished")
        print("%s: %s" % (name, "finished %s, %s long. In the brand's Output folder, under reels" % (done["at"], fmt_ts(done["seconds"], 0))
                          if done else "cut to %s. Next: reels finish" % fmt_ts(rec["seconds"], 0) if rec.get("kept")
                          else "words read. Next: reels cut" if rec.get("words")
                          else "in Edits. Next: reels takes" if rec.get("ready")
                          else "did not start properly. Next: reels remove, then reels new"))
    return 0


def _remove(brand, opts):
    rec = F.load(brand, opts["--name"])
    if F.remove(brand, rec, confirm=bool(opts.get("--confirm"))):
        print("Removed the project and the working copy of '%s'. The original recording and any finished video are still there."
              % rec["name"])
        return 0
    print("This would delete the Edits project and the working copy this add-on made for '%s'. The original recording and any "
          "finished video stay. Nothing has been deleted: add --confirm to do it." % rec["name"])
    return 0


ACTIONS = {"check": _check, "looks": _looks, "new": _new, "takes": _takes, "cut": _cut, "drop": _drop, "finish": _finish,
           "status": _status, "remove": _remove}
