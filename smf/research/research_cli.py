"""research_cli.py - `factory.py research <job> --brand <id> ...`

Every job needs --brand: research is saved inside one brand's folder and there is no default.

Anything that costs money shows its estimate FIRST and then stops, unless --confirm is given.
So the way to use a paid job is always two steps: run it once to see the price, tell the person,
and run it again with --confirm only after they say yes. The free jobs take no
--confirm, because they spend nothing: `actors` and `estimate` only look things up, `demand` and
`questions` re-read what is already saved, `video` runs on this computer, `papers` uses free
services, and `watch-add`, `watch-remove` and `watch-list` keep the list that `watch-round` pulls.

What this prints is read by the assistant, who then tells the person in plain words. Results are named
by where they sit inside the brand's folder.
"""
from __future__ import annotations

import argparse

from smf import brands
from smf.research import store
from smf.research.apify import Apify, ApifyError, REGISTRY_NAME
from smf.studio.files import StudioError

PAID = "Costs a little on Apify. Shows the price and stops, unless --confirm is given."
FREE = "Free."


def _parser():
    ap = argparse.ArgumentParser(prog="factory.py research", description="Find out what is working and what "
                                 "people are asking for. Every job needs --brand.")
    sub = ap.add_subparsers(dest="verb", metavar="<job>")

    def add(name, about, paid):
        p = sub.add_parser(name, help=about, description="%s %s" % (about, PAID if paid else FREE))
        p.add_argument("--brand", required=True, help="which brand this research is for (there is no default)")
        if paid:
            p.add_argument("--confirm", action="store_true", help="the person has seen the price and said yes")
            if name != "watch-round":                  # several runs: its limit is --each
                p.add_argument("--limit", type=int, help="the most to collect in this run")
        return p

    add("actors", "Check that every research tool still exists and still costs about what we expect.", False)

    p = add("estimate", "What would a job cost? Spends nothing.", False)
    p.add_argument("--job", required=True, help="a job name from the actor list, for example reddit_search")
    p.add_argument("--n", type=int, required=True, help="how many results, pages or videos")

    p = add("creator", "Study how a short-form creator's videos are built.", True)
    p.add_argument("--platform", choices=["instagram", "tiktok", "youtube"], default="instagram")
    p.add_argument("--handle", action="append", required=True, help="an account name; repeat for more than one")
    p.add_argument("--transcripts", action="store_true", help="a paid extra (Instagram only), priced separately")

    p = add("youtube", "What is working on YouTube now: a keyword's demand, or a channel's outliers.", True)
    p.add_argument("--keyword", action="append", help="check whether a topic is alive; repeat for more")
    p.add_argument("--channel", action="append", help="find a channel's outliers; repeat for more")
    p.add_argument("--within-days", type=int, help="with --keyword: only videos this recent")

    add("watch-list", "The accounts this brand watches, and names in its own file that could join them.", False)

    p = add("watch-add", "Put ONE account on the watch list, after the person said yes to that account.", False)
    p.add_argument("--handle", required=True, help="the account's name, not a link")
    p.add_argument("--platform", required=True, help="instagram, tiktok or youtube")
    p.add_argument("--why", required=True, help="why it is worth watching, in a few words")
    p.add_argument("--same", required=True, choices=["buyer", "style"],
                   help="buyer: the same people would buy from this brand. style: only the way of making videos is close")
    p.add_argument("--videos", choices=["shorts", "long"], help="needed for YouTube, where a channel can have both")
    p.add_argument("--size", help="how many followers, as the person said it, for example 12K")

    p = add("watch-remove", "Take an account off the watch list.", False)
    p.add_argument("--handle", required=True)
    p.add_argument("--platform", help="needed when the same name is on the list twice")
    p.add_argument("--videos", choices=["shorts", "long"], help="the same, for a YouTube channel listed twice")

    p = add("watch-round", "Pull every account on the watch list and rank all their videos in one list.", True)
    p.add_argument("--each", type=int, help="videos per account (default 30; fewer than 8 cannot be scored)")

    p = add("listen", "What an audience says in its own words on Reddit and X.", True)
    p.add_argument("--term", action="append", required=True, help="what to search for; repeat for more")
    p.add_argument("--source", action="append", choices=["reddit", "x"], help="default: both")
    p.add_argument("--community", help="Reddit only: stay inside one community")
    p.add_argument("--since", choices=["day", "week", "month", "year", "all"], help="Reddit only: how far back")

    p = add("demand", "Turn this brand's listening runs into a 'what people are asking for' report.", False)
    p.add_argument("--run", action="append", help="a listening folder inside the brand; default: the newest")
    p.add_argument("--latest", type=int, default=1, help="how many of the newest listening runs to combine")

    p = add("questions", "One ranked list of the questions people ask, from what is already saved.", False)
    p.add_argument("--keywords", action="append", metavar="FILE",
                   help="a keyword export (CSV) with search counts, from any keyword tool; repeat for more")

    p = add("serp", "What Google shows for a list of questions or keywords.", True)
    p.add_argument("--query", action="append", required=True, help="a question or keyword; repeat for more")
    p.add_argument("--pages", type=int, default=1, help="results pages per query (1 is usually enough)")
    p.add_argument("--country", help="two-letter country code, for example us or gb")
    p.add_argument("--language", help="two-letter language code, for example en")

    p = add("comments", "Find TikTok and Instagram videos worth a comment. The person writes and posts every comment.",
            True)
    p.add_argument("--term", action="append", help="a search word from the brand's own file; repeat for more. "
                   "Without it, shows what to pick them from (free)")
    p.add_argument("--platform", action="append", choices=["tiktok", "instagram"], help="default: both")
    p.add_argument("--check", type=int, help="how many videos to read the comments of (default 12)")
    p.add_argument("--angles", action="store_true", help="free: check angles.json and put the angles on the page")
    p.add_argument("--done", action="append", metavar="NUMBER_OR_LINK", help="free: they have commented on it")
    p.add_argument("--skip", action="append", metavar="ACCOUNT", help="free: never suggest this account again")

    p = add("video", "Mine one video (a link, or a file on this computer) for facts, numbers and lessons.", False)
    p.add_argument("--source", required=True, help="a web link, or the path to a video file")
    p.add_argument("--every", type=float, help="seconds between stills (default 2, or 0.5 with --keep-every-change). "
                   "Something on screen for less than this can be missed")
    p.add_argument("--keep-every-change", action="store_true",
                   help="for slide-heavy videos where numbers matter: look twice a second and keep every change, however small")
    p.add_argument("--opening-seconds", type=int, default=0, help="also save one still a second for the opening")
    p.add_argument("--no-transcript", action="store_true")
    p.add_argument("--language", help="the language spoken, for example en; default: detect it")

    p = add("papers", "Find published research on a question.", False)
    p.add_argument("--query", required=True)
    p.add_argument("--limit", type=int, default=15)
    p.add_argument("--since-year", type=int)
    p.add_argument("--contact-email", help="YOUR OWN email, only to widen the search for free copies. Optional.")
    return ap


def _finish(out):
    """Say what happened, the same way for every job."""
    if not out.get("ran"):
        try:
            Apify()._token()
        except ApifyError as e:
            print("Nothing was run and nothing was spent. %s" % e)     # never "run it again" with no key to run it
            return 0
        print("Nothing was run and nothing was spent. If the person agrees to that cost, run this again with "
              "--confirm.")
        return 0
    print("Saved %d to the brand's folder: %s" % (out.get("count", 0), out["folder"]))
    print("Read %s in that folder first." % out.get("read_first", "summary.md"))
    if out.get("partial"):
        print("NOTE: the run stopped early, so this is only part of what was asked for.")
    for w in out.get("warnings") or []:
        print("NOTE: %s" % w)
    return 0


def _actors(client):
    reports = client.health_all()
    bad = 0
    for r in reports:
        print("%-24s %-16s %s" % (r["job"], r["state"].upper() if r["state"] != "ok" else "ok", r["actor"] or ""))
        if r["state"] != "ok":
            bad += 1
            print("    %s" % r["detail"])
        elif r.get("live_usd_per_unit") is not None:
            print("    live price $%.5f, estimate $%.5f" % (r["live_usd_per_unit"], r["est_usd_per_unit"] or 0))
        else:
            print("    %s" % r["detail"])
    print("%d of %d research tools are fine.%s" % (len(reports) - bad, len(reports),
          "" if not bad else " The rest need attention in %s." % REGISTRY_NAME))
    return 1 if bad else 0


def _comments(brand, a, limit, confirm):
    from smf.research import comment_targets
    if a.done or a.skip:
        comment_targets.mark(brand, a.done or (), a.skip or ())
        print("Noted. It will not be suggested again.")
        return 0
    if a.angles:
        out = comment_targets.add_angles(brand)
        print("%d angle(s) put on the page in the brand's folder: %s" % (len(out["added"]), out["folder"]))
        for n, problems in out["refused"].items():
            print("Video %s, angle refused: %s" % (n, " ".join(problems)))
        return 1 if out["refused"] else 0
    if not a.term:
        print(comment_targets.material(brand))
        return 0
    return _finish(comment_targets.find(brand, a.term, a.platform, limit, a.check, confirm))


def _watch(brand, a, confirm):
    from smf.research import watch_list
    if a.verb == "watch-round":
        return _finish(watch_list.pull(brand, a.each, confirm))
    if a.verb == "watch-add":
        print("Added %s." % watch_list.label(watch_list.add(brand, a.handle, a.platform, a.why, a.same, a.videos,
                                                            a.size)))
    elif a.verb == "watch-remove":
        print("Removed %s." % watch_list.label(watch_list.remove(brand, a.handle, a.platform, a.videos)))
    print(watch_list.show(brand))
    return 0


def cli_research(args):
    ap = _parser()
    if not args or args[0] in ("-h", "--help", "help"):
        ap.print_help()
        return 0
    a = ap.parse_args(args)
    try:
        brand = brands.load(a.brand)
        confirm = bool(getattr(a, "confirm", False))
        limit = getattr(a, "limit", None)

        if a.verb == "actors":
            return _actors(Apify())
        if a.verb == "estimate":
            print(Apify().estimate(a.job, a.n)["text"])
            return 0
        if a.verb == "creator":
            from smf.research import creator_study
            return _finish(creator_study.study(brand, a.handle, a.platform, limit, a.transcripts, confirm))
        if a.verb == "youtube":
            from smf.research import youtube_now
            if bool(a.keyword) == bool(a.channel):
                print("Give either --keyword (is a topic alive?) or --channel (which videos beat their channel?), "
                      "not both and not neither.")
                return 2
            if a.keyword:
                return _finish(youtube_now.search(brand, a.keyword, limit, a.within_days, confirm))
            return _finish(youtube_now.channels(brand, a.channel, limit, confirm))
        if a.verb.startswith("watch-"):
            return _watch(brand, a, confirm)
        if a.verb == "listen":
            from smf.research import listen
            return _finish(listen.listen(brand, a.term, a.source or ("reddit", "x"), limit, a.community, a.since,
                                         confirm))
        if a.verb == "demand":
            from smf.research import demand_report
            return _finish(demand_report.report(brand, a.run, a.latest))
        if a.verb == "questions":
            from smf.research import questions
            return _finish(questions.make(brand, a.keywords))
        if a.verb == "serp":
            from smf.research import serp
            return _finish(serp.search(brand, a.query, a.pages, a.country, a.language, confirm))
        if a.verb == "comments":
            return _comments(brand, a, limit, confirm)
        if a.verb == "video":
            from smf.research import video_miner
            every = a.every or (video_miner.CLOSE_LOOK if a.keep_every_change else video_miner.INTERVAL)
            return _finish(video_miner.mine(brand, a.source, every=every,
                                            local_every=every if a.keep_every_change else video_miner.LOCAL_EVERY,
                                            opening_seconds=a.opening_seconds, language=a.language,
                                            transcript=not a.no_transcript))
        if a.verb == "papers":
            from smf.research import literature
            return _finish(literature.search(brand, a.query, a.limit, a.since_year, a.contact_email))
    except (brands.BrandError, store.ResearchError, StudioError, ApifyError) as e:
        print(str(e))
        return 1
    ap.print_help()
    return 2
