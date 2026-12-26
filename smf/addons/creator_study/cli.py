"""cli.py - `factory.py study <step> --brand <id> ...`

    start     pull a creator's recent short videos and rank them (shows the price first)
    list      the studies this brand has, or one study's ranked videos
    aside     set videos aside with a reason, or bring them back
    look      words with times and sheets of stills for the best ones (free, on this computer)
    check     are the notes on every video finished, and are their times real
    formula   what repeats, counted, and the shape to borrow
    cards     every video studied for this brand, in every study: what keeps winning, counted
    batch     start a normal script batch with that shape attached
    compare   check each new script against everything of the creator's
    clear     delete the downloaded videos and stills

What this prints is read by the assistant, who tells the person in plain words.
"""
from __future__ import annotations

import argparse
import os

from smf import brands, keys
from smf.addons.creator_study import cards, handover, pattern, study
from smf.research import store
from smf.research.apify import ApifyError
from smf.research.creator_study import JOBS
from smf.studio.files import StudioError


def do_start(brand, a):
    out = study.start(brand, a.page, a.platform, a.limit, a.confirm, a.again)
    if not out["ran"]:
        print("This is for the %s page called \"%s\". Say that name with the price, so they can tell if it is the wrong one."
              % study.parse_page(a.page, a.platform))
        print("Nothing was run and nothing was spent. If the person agrees to that cost, run this again with --confirm.")
        if not keys.has("APIFY_API_TOKEN"):
            print("No Apify key is set up yet, so nothing can be pulled until one is added (set up Apify; the free plan "
                  "is enough to start).")
        return 0
    if out["reused"]:
        print("This creator was pulled less than %d days ago, so that pull was used again. Nothing was spent."
              % study.REUSE_DAYS)
    print("Ranked %d videos. The study is called: %s" % (out["count"], os.path.basename(out["folder"])))
    print("Read list.md in %s first." % store.rel(brand, out["folder"]))
    for w in out["warnings"]:
        print("NOTE: %s" % w)
    return 0


def do_list(brand, a):
    if a.study:
        folder = study.open_study(brand, a.study)[0]
        with open(study.write_list(brand, folder), "r", encoding="utf-8") as f:
            print(f.read())
        return 0
    have = store.list_runs(brand, study.JOB)
    print("\n".join(os.path.basename(f) for f in have) or "%s has no creator studies yet." % brand.name)
    return 0


def do_aside(brand, a):
    now = study.aside(brand, a.study, a.video, a.why, a.back)
    print("Set aside in this study: %s" % ("; ".join("%s (%s)" % kv for kv in sorted(now.items())) or "none"))
    return 0


def do_look(brand, a):
    out = study.look(brand, a.study, a.top, a.weak, a.video, a.file)
    print("Laid out now: %s. Already there: %s." % (", ".join(out["done"]) or "none", ", ".join(out["already"]) or "none"))
    for n, why in out["failed"]:
        print("NOT studied: %s. %s" % (n, why))
    if out["not_tried"]:
        print("Stopped after %d refusals in a row, so these were not tried: %s." % (study.GIVE_UP_AFTER, ", ".join(out["not_tried"])))
    if out["failed"]:
        print("For any of these the person can save the video themselves: run look again with --video and --file.")
    print("Next: open every picture in each video's pictures folder, read words.json, and fill in breakdown.json.")
    return 1 if out["failed"] else 0


def do_check(brand, a):
    out = pattern.check(brand, a.study)
    for line in out["problems"]:
        print("  fix:  %s" % line)
    for line in out["hints"]:
        print("  note: %s" % line)
    print("%d finished, %d thing(s) to fix." % (len(out["checked"]), len(out["problems"])))
    return 0 if out["ok"] else 1


def do_formula(brand, a):
    out = pattern.formula(brand, a.study)
    if out["problems"]:
        print("The page was not made. Fix these first:")
        for line in out["problems"]:
            print("  fix:  %s" % line)
        return 1
    print("Made: %s" % store.rel(brand, out["path"]))
    if out["shape"] == "missing":
        print("The counts are in. The shape is not: fill in shape.json beside it from those counts and the notes, then "
              "run this again.")
    return 0


def do_cards(brand, a):
    print(cards.page(brand, a.topic, a.layout))
    return 0


def do_batch(brand, a):
    return handover.hand_over(brand, a.study, a.name, a.mix, a.usual)


def do_compare(brand, a):
    rows = handover.compare(brand, a.batch, a.script)
    for r in rows:
        print("%s  %s: %s" % (r["id"], r["title"], "%d thing(s) to change" % len(r["problems"]) if r["problems"] else
                              "nothing of the creator's was found"))
        for line in r["problems"]:
            print("  fix:  %s" % line)
        for line in r["notes"]:
            print("  note: %s" % line)
    if not rows:
        print("No script in this batch has been approved for writing yet, so nothing was compared.")
        return 1
    print("This finds copied words, numbers and the claims in the notes. It cannot see a story retold in new words: read "
          "each script beside the video's notes yourself.")
    return 1 if any(r["problems"] for r in rows) else 0


def do_clear(brand, a):
    files, size = study.clear(brand, a.study)
    print("Deleted %d downloaded files (%.1f MB). The words and notes stay: the check for copied words needs them."
          % (files, size / 1e6))
    return 0


def cli_study(args):
    ap = argparse.ArgumentParser(prog="factory.py study", allow_abbrev=False, description="Study how one creator's best "
                                 "short videos are built, and use the shape for this brand's own scripts.")
    sub = ap.add_subparsers(dest="step", metavar="<step>")

    def step(name, about, run, needs_study=True):
        p = sub.add_parser(name, help=about, description=about, allow_abbrev=False)
        p.add_argument("--brand", required=True, help="the brand's id. There is no default brand")
        if needs_study:
            p.add_argument("--study", required=True, help="the study's name, as `start` or `list` gave it")
        p.set_defaults(run=run)
        return p

    p = step("start", "pull a creator's recent short videos and rank them. Costs a little on Apify: shows the price and "
             "stops, unless --confirm is given", do_start, needs_study=False)
    p.add_argument("--page", required=True, help="a link to the creator's page, or their name with --platform")
    p.add_argument("--platform", choices=sorted(JOBS))
    p.add_argument("--limit", type=int, help="the most videos to pull (default %d)" % study.PULL)
    p.add_argument("--again", action="store_true", help="pull again even if a recent pull is here")
    p.add_argument("--confirm", action="store_true", help="the person has seen the price and said yes")
    p = step("list", "the studies this brand has, or one study's ranked videos", do_list, needs_study=False)
    p.add_argument("--study", default="")
    p = step("aside", "set videos aside with a reason, or bring them back", do_aside)
    p.add_argument("--video", nargs="+", required=True, help="for example v03 v07")
    p.add_argument("--why", default="")
    p.add_argument("--back", action="store_true", help="bring them back")
    p = step("look", "words with times and sheets of stills for the best videos", do_look)
    p.add_argument("--top", type=int, default=study.TOP, help="how many of the best (default %d)" % study.TOP)
    p.add_argument("--weak", type=int, default=0, help="also this many of the weakest, to compare with")
    p.add_argument("--video", default="", help="only this one, and again if it is there already")
    p.add_argument("--file", default="", help="with --video: a copy of it already on this computer")
    step("check", "are the notes on every video finished and possible", do_check)
    step("formula", "what repeats, counted, and the shape to borrow", do_formula)
    p = step("cards", "every video studied for this brand, in every study: which layouts, story shapes and openings keep "
             "winning, counted", do_cards, needs_study=False)
    p.add_argument("--topic", default="", help="only videos whose topic has these words")
    p.add_argument("--layout", default="", choices=cards.LAYOUTS, metavar="LAYOUT",
                   help="only this layout: %s" % ", ".join(cards.LAYOUTS))
    p = step("batch", "start a normal script batch with the shape attached", do_batch)
    p.add_argument("--name", required=True, help="a name for the batch")
    mix = p.add_mutually_exclusive_group(required=True)
    mix.add_argument("--mix", default="", help="how many of each script type, as `scripts new-batch` takes it")
    mix.add_argument("--usual", action="store_true", help="the brand's saved usual mix")
    p = step("compare", "check each new script against everything of the creator's", do_compare, needs_study=False)
    p.add_argument("--batch", required=True)
    p.add_argument("--script", default="")
    step("clear", "delete the downloaded videos and stills of a study", do_clear)

    a = ap.parse_args(args or ["--help"])
    if not a.step:
        ap.print_help()
        return 2
    try:
        return a.run(brands.load(a.brand), a)
    except (brands.BrandError, store.ResearchError, ApifyError, StudioError) as e:
        print(str(e))
        return 1
