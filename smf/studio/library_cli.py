"""library_cli.py - `factory.py library <job>` and `factory.py feedback <job> --brand <id>`.

`library` takes no --brand: the shelf belongs to the person and may serve several brands. It never
holds a brand's facts. `feedback` is always about one brand's script, so it always takes --brand.
Nothing here costs money or needs a key. Only `library add --link` uses the internet.
"""
from __future__ import annotations

import argparse
from collections import Counter

from smf import brands
from smf.studio import craft_library as library
from smf.studio import feedback, readers
from smf.studio.files import StudioError


def _some(text):
    n = int(text)
    if not 1 <= n <= 50:
        raise argparse.ArgumentTypeError("choose between 1 and 50")
    return n


def _library_parser():
    ap = argparse.ArgumentParser(prog="factory.py library", description="Your private shelf of sources to learn from. "
                                 "It stays on this computer, and gives craft, never facts.")
    sub = ap.add_subparsers(dest="job", required=True, metavar="<job>")
    p = sub.add_parser("add", help="add a source from text or subtitle files, or a video link (free)")
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--file", nargs="+", help="one or more .txt, .md, .srt or .vtt files")
    what.add_argument("--link", help="a video link: its words are written down on this computer")
    p.add_argument("--title", help="what to call it (default: the file's or the video's name)")
    p.add_argument("--by", default="", help="who it is from")
    sub.add_parser("list", help="what is on the shelf")
    p = sub.add_parser("search", help="find passages by their words")
    p.add_argument("words")
    p.add_argument("--by", default="", help="only sources from this person")
    p.add_argument("--limit", type=_some, default=6)
    p = sub.add_parser("connect", help="use a library you already have, read-only and where it is")
    p.add_argument("path")
    sub.add_parser("disconnect", help="stop using it (the library itself is not touched)")
    return ap


def _add(a):
    if a.link:
        print("Free: this runs on your computer. A long video takes a few minutes.", flush=True)
        print("Added \"%s\"." % library.add_link(a.link, a.title or "", a.by)["title"])
        return 0
    if a.title and len(a.file) > 1:
        raise StudioError("A title fits one source. Add these without it, or one at a time.")
    failed = 0
    for path in a.file:
        try:
            print("Added \"%s\"." % library.add_file(path, a.title or "", a.by)["title"])
        except StudioError as e:
            failed += 1
            print(str(e))
    return 1 if failed else 0


def _list():
    own, path = library.own_sources(), library.connected()
    print("On your shelf: %d." % len(own))
    for s in own:
        print("  %s" % library.credit(s))
    if path:
        outside = Counter(s["by"] or "no name" for s in library.outside_sources(path))
        print("In the library you connected: %d." % sum(outside.values()))
        for by, n in sorted(outside.items()):
            print("  %s: %d" % (by, n))
    if not own and not path:
        print("The library is empty. Feedback still works, from the Social Media Factory's own playbooks.")
    return 0


def _search(a):
    hits = library.search(a.words, a.limit, a.by)
    for h in hits:
        print("%s\n%s\n" % (library.credit(h), h["text"]))
    print("%d found." % len(hits) if hits else "Nothing in the library matches those words.")
    return 0


def cli_library(args):
    a = _library_parser().parse_args(args)
    try:
        if a.job == "add":
            return _add(a)
        if a.job == "list":
            return _list()
        if a.job == "search":
            return _search(a)
        if a.job == "connect":
            print("Connected: %d sources with words. It is only ever read, never changed or copied."
                  % library.connect(a.path))
        else:
            library.disconnect()
            print("Disconnected. That library was not touched.")
        return 0
    except StudioError as e:
        print(str(e))
        return 1


def _piece_options(p):
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--script", help="a text file: a path inside the brand's folder, or a full path")
    what.add_argument("--batch", help="a batch of posts, with --id")
    p.add_argument("--id", default="", help="one post in that batch")


def _prepare(brand, a):
    if a.lens:
        if not a.script:
            raise StudioError("Craft feedback reads a text file. Save the post's words as text and name it with --script.")
        print(feedback.packet_text(feedback.prepare(brand, a.script, a.lens, a.by)))
        return 0
    if a.by:
        raise StudioError("--by chooses a library source, and a second reader is never shown the library.")
    packet, path = readers.prepare(brand, a.reader, a.script, a.batch, a.id)
    print("PACKET %s\nGive the reader this one file and nothing else: %s" % (packet["name"], path))
    if a.reader == readers.FACTS:
        print("Lines that must get a verdict: %d." % len(packet["claims"]) if packet["claims"] else
              "None stood out by a number, a name or a strong word. The reader still looks for lines that claim something, "
              "such as a story about a customer.")
    for line in packet["piece"]["unread"] + packet.get("not_shown", []):
        print("Not in the packet: %s." % line)
    return 0


def _check(brand, a):
    if readers.is_packet(brand, a.packet):
        if not a.read_by:
            raise StudioError("Say who did the reading, with --read-by: %s." % ", ".join(readers.READ_BY))
        found, text = readers.check(brand, a.packet, a.review, a.read_by)
    elif a.read_by:
        raise StudioError("There is no second reader's packet called that for %s." % brand.name)
    else:
        found, text = feedback.check(brand, a.packet, a.review)
    if found:
        print("Not ready to show. Fix these and check again:")
        for f in found:
            print("- %s" % f)
        return 1
    print(text)
    return 0


def _readings(brand, a):
    rows = readers.readings(brand, a.script, a.batch, a.id)
    if not rows:
        print("No second reader has read this yet.")
    for r in rows:
        print(readers.reading_text(r["reading"]))
        if r["current"]:
            print("The words are the same as when it was read.\n")
        else:
            print("OUT OF DATE: the words have changed since. Nothing new has been read.")
            print("Flagged lines still in it: %s\n" % ("; ".join("\"%s\"" % x for x in r["still_there"] if x) or "none"))
    return 0


def cli_feedback(args):
    ap = argparse.ArgumentParser(prog="factory.py feedback", description="Craft feedback on one script or post, with "
                                 "every library quote checked, or a second reader: a fact checker or a first-time reader. "
                                 "The piece itself is never changed.")
    sub = ap.add_subparsers(dest="job", required=True, metavar="<job>")
    p = sub.add_parser("prepare", help="the packet a review or a second reader works from")
    p.add_argument("--brand", required=True)
    _piece_options(p)
    how = p.add_mutually_exclusive_group(required=True)
    how.add_argument("--lens", action="append",
                     help="craft feedback: %s; repeat for more than one" % ", ".join(l["name"] for l in feedback.lenses()))
    how.add_argument("--reader", choices=readers.READERS, help="a second reader, who sees only the packet")
    p.add_argument("--by", default="", help="with --lens: use only library sources from this person")
    p = sub.add_parser("check", help="refuse invented quotes, sources and verdicts, then save what passed")
    p.add_argument("--brand", required=True)
    p.add_argument("--packet", required=True, help="the packet's name, as prepare printed it")
    p.add_argument("--review", required=True, help="the review or the reader's answer (a JSON file)")
    p.add_argument("--read-by", choices=list(readers.READ_BY), help="who did a second reading. Say it honestly: it is printed on it")
    p = sub.add_parser("readings", help="what the second readers found in a piece, and whether its words have changed since")
    p.add_argument("--brand", required=True)
    _piece_options(p)
    a = ap.parse_args(args)
    try:
        return {"prepare": _prepare, "check": _check, "readings": _readings}[a.job](brands.load(a.brand), a)
    except (StudioError, brands.BrandError) as e:
        print(str(e))
        return 1
