"""review_cli.py - the two verbs a person uses after the posts are written.

    python factory.py review --brand maple-and-main                 open every batch with a post waiting for a yes
    python factory.py review --brand maple-and-main "week 1.json"   open a named batch (or several)
    python factory.py board --brand maple-and-main                  open the board: everything the brand is making

Both open inside Mission Control (smf/board_all), at its one address, and start it if it is not open.

    python factory.py export --brand maple-and-main                 write approved posts to a ready-to-post folder
    python factory.py export --brand maple-and-main --check         say what would be written, write nothing

The brand is always named. There is no default brand: leave it out and the answer is a list of
the brands that exist. None of these verbs sends anything anywhere.
"""
from __future__ import annotations

import argparse
import glob
import os
from urllib.parse import quote

from smf import brands
from smf.brands import BrandError
from smf.studio.files import StudioError, relative


class _Parser(argparse.ArgumentParser):
    def error(self, message):                             # a sentence, not a usage dump
        raise StudioError("That command was not understood (%s). Ask your AI assistant, or try: python factory.py %s --help"
                          % (message, self.prog.split()[-1]))


def _batches_folder(brand):
    return brand.path("Output", "batches")


def all_batches(brand):
    """Every batch file in the brand's Output/batches/, oldest first. Side files are not batches, and nor is
    a link out of the brand's folder: the review page shows what these hold."""
    folder = _batches_folder(brand)
    if not os.path.isdir(folder):
        return []
    found = [os.path.join(folder, n) for n in os.listdir(folder)
             if n.lower().endswith(".json") and not n.startswith(".")]
    return sorted((p for p in found if brands.own_file(brand.home, p)), key=lambda p: (os.path.getmtime(p), p))


def newest_batch(brand):
    found = all_batches(brand)
    if not found:
        raise StudioError("%s has no batches yet. Write some posts first, then open the review page."
                          % brand.name)
    return found[-1]


def waiting_batches(brand):
    """(the batches to open when none is named, [(name, why)] of those left out): every batch with a post that still needs
    the person, or the newest one when nothing does."""
    from smf.studio import posts as P
    from smf.studio.review.store import BatchStore
    found, bad = [], []
    for path in all_batches(brand):
        try:
            posts = P.load_batch(path, brand.id)[0]
        except (OSError, ValueError, TypeError, AttributeError):
            bad.append((os.path.basename(path), "it could not be read"))
            continue
        if any(p.status in ("draft", "lint_pass", "blocked") or (p.status == "approved" and not P.approval_is_current(p)) for p in posts):
            found.append(path)
    if not found:
        return [newest_batch(brand)], bad
    left = []
    found = BatchStore(brand, found, left).files
    return found, bad + [(os.path.basename(path), e.message) for path, e in left]


def resolve_batches(brand, given):
    """Turn what the person typed into real batch files. A bare file name is looked for in the
    brand's own Output/batches/ folder, and a * pattern works even where the shell does not expand it."""
    out = []
    for raw in given:
        tries = [raw, os.path.join(_batches_folder(brand), raw), os.path.join(_batches_folder(brand), raw + ".json")]
        hits = []
        for t in tries:
            if os.path.isfile(t):
                hits = [t]
                break
            if any(ch in t for ch in "*?["):
                hits = sorted(p for p in glob.glob(t) if os.path.isfile(p))
                if hits:
                    break
        if not hits:
            raise StudioError("No batch called '%s' was found. Batches for %s live in %s."
                              % (raw, brand.name, relative(brand, _batches_folder(brand))))
        for h in hits:
            full = os.path.abspath(h)
            if full.startswith(os.path.abspath(brand.home) + os.sep) and not brands.own_file(brand.home, full):
                raise StudioError("'%s' is a link to a file kept somewhere else, so it was not opened. Put the file itself in "
                                  "%s's folder." % (os.path.basename(h), brand.name))
            if full not in out:
                out.append(full)
    return out


def _say_where(brand, path):
    """A folder the way the person would find it: from the Factory's own folder when it is inside."""
    try:
        rel = os.path.relpath(path, brands.ROOT)
    except ValueError:                                    # another drive, on Windows
        return path
    return path if rel.startswith("..") else rel


# ----------------------------------------------------------------------------- review
def _open_inside(brand, at, what, a):
    from smf.board_all import server
    return server.serve(open_browser=not a.no_browser, at="b/%s/%s" % (quote(brand.id), at), what=what)


def cli_review(args):
    ap = _Parser(prog="factory.py review", description="Open the review page for one brand's posts.")
    ap.add_argument("--brand", help="the brand's id (required; there is no default brand)")
    ap.add_argument("batches", nargs="*", help="batch files to review together; none = every batch with something waiting")
    ap.add_argument("--port", type=int, default=None, help="open it outside Mission Control, on this port or the next free one")
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser")
    try:
        a = ap.parse_args(args)
        brand = brands.load(a.brand)                      # no brand named, or an unknown one: a plain BrandError
        paths, left_out = (resolve_batches(brand, a.batches), []) if a.batches else waiting_batches(brand)
        try:
            from smf.studio.review import server
        except ImportError:
            print("The review page needs the Factory's packages, which are not installed yet.\n"
                  "Next step: python factory.py setup")
            return 3
        for name, why in left_out:
            print("Not opened with the others: %s. %s" % (name, why[:1].upper() + why[1:]))
        names = [os.path.basename(p) for p in paths]
        inside = {os.path.abspath(p) for p in all_batches(brand)}
        if a.port or not {os.path.abspath(p) for p in paths} <= inside or "|" in "".join(names):
            return server.serve(brand, paths, port=a.port, open_browser=not a.no_browser)    # Mission Control only opens the brand's own batches
        server.create_app(brand, paths)                   # what cannot be reviewed is refused here, before anything opens
        return _open_inside(brand, "batch/%s/" % quote("|".join(names)), "The review page for %s (%s)" % (
            brand.name, ", ".join(names)), a)
    except (BrandError, StudioError) as e:
        print(str(e))
        return 1
    except OSError:
        print("The review page could not start on this computer. Close any other copy of it and try again.")
        return 1


def cli_board(args):
    ap = _Parser(prog="factory.py board", description="Open the board: everything one brand is making, on one page.")
    ap.add_argument("--brand", help="the brand's id (required; there is no default brand)")
    ap.add_argument("--port", type=int, default=None, help="open it outside Mission Control, on this port or the next free one")
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser")
    try:
        a = ap.parse_args(args)
        brand = brands.load(a.brand)
        try:
            from smf.studio.review import server
        except ImportError:
            print("The board needs the Factory's packages, which are not installed yet.\n"
                  "Next step: python factory.py setup")
            return 3
        if a.port:
            return server.serve(brand, all_batches(brand), port=a.port, open_browser=not a.no_browser, board=True)
        return _open_inside(brand, "board", "The board for %s" % brand.name, a)
    except (BrandError, StudioError) as e:
        print(str(e))
        return 1
    except OSError:
        print("The board could not start on this computer. Close any other copy of it and try again.")
        return 1


# ----------------------------------------------------------------------------- export
def cli_export(args):
    from smf.studio.export import export_posts

    ap = _Parser(prog="factory.py export", description="Write approved posts to a ready-to-post folder.")
    ap.add_argument("--brand", help="the brand's id (required; there is no default brand)")
    ap.add_argument("batches", nargs="*", help="batch files to export from; none = every batch of this brand")
    ap.add_argument("--check", action="store_true", help="say what would be written, and write nothing")
    try:
        a = ap.parse_args(args)
        brand = brands.load(a.brand)
        paths = resolve_batches(brand, a.batches) if a.batches else all_batches(brand)
        if not paths:
            raise StudioError("%s has no batches yet. Write and approve some posts first." % brand.name)
        report = export_posts(brand, paths, check_only=a.check)
    except (BrandError, StudioError) as e:
        print(str(e))
        return 1

    would = "would be " if a.check else ""
    if report.exported:
        print("%d post%s %swritten to the ready-to-post folder:" % (len(report.exported),
              "" if len(report.exported) == 1 else "s", would))
        print("  %s" % _say_where(brand, report.folder))
    else:
        print("No new posts %s." % ("would be written" if a.check else "were written"))
    if report.already:
        print("%d already exported earlier, left as they are:" % len(report.already))
        for item in report.already:
            print("  - %s%s" % (item["post_id"], ("  (%s)" % os.path.basename(item["folder"])) if item["folder"] else ""))
    if report.refused:
        print("%d approved post%s left out:" % (len(report.refused), "" if len(report.refused) == 1 else "s"))
        for item in report.refused:
            print("  - %s: %s." % (item["post_id"], item["reason"]))
    down, out = report.waiting.pop("rejected", 0), sum(report.waiting.pop(s, 0) for s in ("scheduled", "posted"))
    waiting = sum(report.waiting.values())                # what is left is what the review page can still say yes to
    for n, what in ((down, "turned down"), (out, "already scheduled or posted")):
        if n:
            print("%d post%s %s, so not included." % (n, "" if n == 1 else "s", what))
    if waiting:
        print("%d post%s not approved yet, so %s not included." % (waiting, "" if waiting == 1 else "s",
              "it is" if waiting == 1 else "they are"))
    if report.exported and not a.check:
        print("Next step: open README.txt in that folder. It lists the order to post in. Nothing was posted for you.")
    elif report.refused or waiting:
        print("Next step: python factory.py review --brand %s" % brand.id)
    return 0
