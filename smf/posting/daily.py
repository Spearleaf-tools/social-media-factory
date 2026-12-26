"""daily.py - save the numbers of one brand or every brand, now or once a day by itself. It only reads.

    factory.py results --all                           save today's numbers for every brand
    factory.py results --all --daily 07:30             the same every day, at another time
    factory.py results --all --daily auto              turn_on(), as setup runs it

The daily save and the daily channel check come on by themselves with the first connected account (turn_on), because
a service keeps numbers for a while only and Mission Control shows what was last fetched. A person can turn them off.

One day's numbers are saved once, however often this runs (results.harvest_metrics). It never settles a
send, changes a batch or posts. When it runs by itself (--service) and an account gives nothing, it says so
on the screen: a gap in the numbers cannot be filled in later.
Exit codes: 0 everything was saved, 3 something could not be fetched.
"""
from __future__ import annotations

import argparse
import time

from smf import brands, notify, timers
from smf.posting import accounts as A
from smf.posting import results as R
from smf.posting.ledger import LedgerError
from smf.posting.provider import ProviderError
from smf.posting.state import StateError

OPTIONS = ("--all", "--daily", "--service")
PULLS = (("results", "07:45"), ("channels", "08:00"))       # what a brand with a connected account gets by itself
DAYS_BACK = 120                 # posts older than results.FRESH_DAYS are saved at most once a week
TRIES, PAUSE_SECONDS = 3, 60    # a computer that just woke up may not have its internet back yet


def wanted(args):
    return any(a.split("=")[0] in OPTIONS for a in args)


def _connected(brand_id):
    try:
        brand = brands.load(brand_id)
        return A.provider_name(brand) != "none" and bool(brand.targets(connected_only=True))
    except brands.BrandError:
        return False


def turn_on(pc=None):
    """The morning pull for every brand, without being asked. Says what it did, and nothing when there is nothing to do.
    Whatever goes wrong here, the step that called it has already worked."""
    if not any(_connected(b) for b in brands.list_brands()):
        return
    try:
        if any([timers.add_unasked(verb, at, pc) for verb, at in PULLS]):
            print("From now on this computer fetches your numbers (%s) and what is booked (%s) every morning, for every brand, "
                  "while you are logged in. It only reads: it never posts or changes anything. To stop it, say \"turn the "
                  "morning pull off\"." % (PULLS[0][1], PULLS[1][1]))
            from smf.board_all import map_sort
            if map_sort.is_on() and map_sort.program():
                print("After that, %s reads the new posts and files each one by what it is about, for the Topics map. That uses a little of "
                      "the plan you are signed in to it with. To stop only this, say \"stop sorting my posts by itself\"." % map_sort.NAME)
            elif map_sort.program() and not map_sort.answered():
                print("%s can also read the new posts every morning and file each one by what it is about, for the Topics map. That would "
                      "use a little of the plan you are signed in to it with, so it is off until you say yes." % map_sort.NAME)
    except (timers.TimerError, brands.BrandError, LedgerError, StateError, OSError) as e:
        print("The morning pull is not on yet: %s" % (e if not isinstance(e, OSError) else type(e).__name__))


def first_pull(brand_id):
    """Right after an account is connected: fetch once now, so nothing starts out empty, and every morning from here on."""
    from smf.posting import channels
    if not _connected(brand_id):
        return
    print("Fetching what is there already...")
    _save(brand_id, False, tries=1)
    channels._one(brand_id, [])
    turn_on()
    _say_what_to_sort(brand_id)


def _say_what_to_sort(brand_id):
    """The same next step for every brand, said to the AI that just connected it."""
    from smf.board_all import map_view
    from smf.studio.files import StudioError
    try:
        brand = brands.load(brand_id)
        left = map_view.build(brand)["unsorted"]
    except (brands.BrandError, StudioError, OSError):
        return
    if left:
        print("%d posts are there already and not sorted for the Topics map. %s" % (left, "Sort them now: factory.py map --brand %s --to-sort (content-map.md in the "
              "review skill)." % brand_id if brand.data.get("pillars") else "Set up this brand's three to five subjects first, then sort them (content-map.md in the review skill)."))


def _save(brand_id, everyone, tries=TRIES):
    """Save one brand's numbers. Returns why something is missing, "" when nothing is, or None when the brand has no
    scheduling service."""
    try:
        brand = brands.load(brand_id)
        if everyone and A.provider_name(brand) == "none":
            print("%s posts by hand, with no scheduling service, so there is nothing to fetch." % brand.name)
            return None
        if everyone and not brand.targets(connected_only=True):
            print("%s has no account connected yet, so there is nothing to fetch." % brand.name)
            return None
        provider = A.open_provider(brand, allow_writes=False)
        connected = tuple("%s as '%s':" % (t["platform"], t["identity"]) for t in brand.targets(connected_only=True))
        rows = 0
        for attempt in range(tries):
            if attempt:
                time.sleep(PAUSE_SECONDS)
            try:
                got = R.harvest_metrics(brand, provider, DAYS_BACK)
                rows, errors = rows + got["new_rows"], got["errors"]
                missing = [e for e in errors if e.startswith(connected)]
            except R.ResultsError as e:
                errors = missing = [str(e)]
            if not missing:
                break
        print("%s: saved %d new result row(s)." % (brand.name, rows))
        for e in errors:
            print("  Could not fetch: %s" % e)
        return "; ".join(missing)
    except (brands.BrandError, A.AccountsError, ProviderError, LedgerError, StateError) as e:
        why = str(e)
    except Exception as e:                                  # never its text: it can quote a key
        why = "a problem the Factory did not expect (%s)" % type(e).__name__
    print("%s: the numbers could NOT be saved: %s" % (brand_id, why))
    return why


def cli(args):
    ap = argparse.ArgumentParser(prog="factory.py results", description="Save the numbers of one brand or every brand. "
                                 "Only ever reads from the scheduling service.")
    who = ap.add_mutually_exclusive_group(required=True)
    who.add_argument("--brand", help="one brand")
    who.add_argument("--all", action="store_true", help="every brand on this computer")
    ap.add_argument("--daily", metavar="HH:MM", help="do this every day at this time on this computer; also 'off' to "
                                                     "stop it, 'show' to see it, and 'auto' for the usual morning pull")
    ap.add_argument("--only", choices=("harvest",), help="the only part these options run")
    ap.add_argument("--other-computer-is-gone", action="store_true", help="with --daily off: forget a job held by a "
                                                                          "computer nobody uses any more")
    ap.add_argument("--confirm", action="store_true", help="with --daily: really add it or take it away")
    ap.add_argument("--service", action="store_true", help="how the automatic job runs it")
    a = ap.parse_args(args)
    if a.daily == "auto":
        turn_on()
        return 0
    if a.daily is not None:
        return timers.cli("results", a.brand, a.daily, a.confirm, a.other_computer_is_gone)
    print(time.strftime("%Y-%m-%d %H:%M"))
    said = {b: _save(b, a.all) for b in ([a.brand] if a.brand else brands.list_brands())}
    missing = [b for b, why in said.items() if why]
    if all(why is None for why in said.values()):
        print("No brand here has a connected account, so nothing was fetched.")
        missing = ["any brand, because none has a connected account"]
    if missing and a.service:
        notify.show("Numbers not saved", "Today's numbers could not all be fetched for %s. Ask your AI assistant to check "
                    "the results." % ", ".join(missing))
    return 3 if missing else 0
