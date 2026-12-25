"""motion_cli.py - the verbs for graphics over talking clips.

    motion plan        before filming: a script's pictures, and what to film for them (motion_script.py)
    motion contract    the page your AI writes one clip's graphics from
    motion check       every word, number and quoted phrase in the graphics, against the clip
    motion preview     after variants plan: a stamped video, a sheet of pictures and every word, to look at
    motion approve     record the yes of the person who looked at it. Versions are made only after that

plan needs --brand, --batch and --script. The others need --brand and --recording.
Each returns 0 when it did its job and 1 when it could not, with a plain sentence saying why.
"""
from __future__ import annotations

from smf import brands
from smf.video.common import locate
from smf.video.variants_cli import _action, _guard, _parser

ACTIONS = ("plan", "contract", "check", "preview", "approve")


def cli_motion(args):
    action = _action("motion", ACTIONS, args)
    if action is None:
        return 1
    return _guard({"plan": _plan, "contract": _contract, "check": _check, "preview": _preview, "approve": _approve}[action],
                  args[1:])


def _plan(args):
    from smf.video import motion_script
    return motion_script.cli(args)


def _contract(args):
    from smf.video import motion_plan as M
    ap = _parser("motion", "contract", "The page your AI writes one clip's graphics from.")
    ap.add_argument("--clip", action="append", help="just this clip; by default a page is written for every clip")
    a = ap.parse_args(args)
    data = M._Recording(brands.load(a.brand), a.recording)
    made = 0
    for clip_id in a.clip or [str(c.get("id")) for c in data.report.get("clips", [])]:
        try:
            path = M.write_contract(data.brand, a.recording, clip_id, data)
        except M.VideoError as e:
            print("%s: %s" % (clip_id, e))
            continue
        made += 1
        print("%s: the page to write from is %s" % (clip_id, locate(data.brand, path)))
    return 0 if made else 1


def _check(args):
    from smf.video import motion_plan as M
    ap = _parser("motion", "check", "Check every clip's graphics against what is said.")
    ap.add_argument("--clip", action="append")
    a = ap.parse_args(args)
    results = M.check(brands.load(a.brand), a.recording, a.clip)
    for r in results:
        print("%s: %s" % (r["clip"], "%d beat(s) in place." % len(r["beats"]) if r["ok"] else "not ready."))
        for b in r["beats"]:
            print("  beat %d, %s, from %.1f to %.1f seconds" % (b["n"], b["layout"], b["start"], b["end"]))
        for p in r["problems"]:
            print("  to fix: " + p)
        for d in r["dropped"]:
            print("  " + d)
        for where in r["placements"]:
            print("  For the person to agree to: " + where)
        if r["not_said"]:
            print("  On screen but not said in the clip, for you to look at: %s" % ", ".join(r["not_said"]))
        if r["gate"] == "HOLD":
            print("  On HOLD: %s has to sign this off." % (r["sign_off_by"] or "a named person"))
    return 0 if all(r["ok"] for r in results) else 1


def _preview(args):
    from smf.video import motion_clip as MC
    ap = _parser("motion", "preview", "Make what a person looks at before the graphics are used.")
    ap.add_argument("--clip", action="append", help="just this clip; by default every planned clip that has graphics")
    a = ap.parse_args(args)
    r = MC.preview(brands.load(a.brand), a.recording, a.clip, say=print)
    for row in r["ready"]:
        print("\n%s: watch %s\n  All its graphics on one sheet: %s" % (row["clip"], row["video"], row["sheet"]))
        for mark in ("said", "from your facts", "new"):
            words = ["%s (%d)" % (word, n) for n, word, how in row["words"] if how == mark]
            if words:
                print("  Words on screen, %s: %s" % (mark, ", ".join(words)))
        for where in row["placements"]:
            print("  Is this right? " + where)
        for note in row["notes"]:
            print("  Note: " + note)
        if row["sign_off_by"]:
            print("  On HOLD: only %s can approve these graphics." % row["sign_off_by"])
    for row in r["refused"]:
        print("\n%s: no preview. %s" % (row["clip"], row["why"]))
    if r["ready"]:
        print("\nThe number after a word is the graphic it is on. Every version of a clip carries these same graphics.\n"
              "Ask the person: does each picture show the idea? Is every amount that is drawn true (twelve loaves on a "
              "shelf says twelve)?\nOnly after they say yes: motion approve --clip <id> --by \"Their Name\".")
    return 1 if r["refused"] else 0


def _approve(args):
    from smf.video import motion_clip as MC
    ap = _parser("motion", "approve", "Record a person's yes to the graphics they looked at.")
    ap.add_argument("--clip", action="append", required=True, help="the clip they approved; repeat for more")
    ap.add_argument("--by", required=True, metavar="NAME", help="the person who looked at the preview and said yes")
    a = ap.parse_args(args)
    r = MC.approve(brands.load(a.brand), a.recording, a.clip, a.by)
    for cid in r["approved"]:
        print("%s: approved by %s. Any change to its graphics or words ends that approval." % (cid, a.by))
    for row in r["refused"]:
        print("%s: not approved. %s" % (row["clip"], row["why"]))
    if r["approved"]:
        print("Next: variants render.")
    return 1 if r["refused"] else 0
