"""channels.py - is every channel all right? One look at everything on a brand's calendars.

    factory.py channels --brand <id>                       one brand
    factory.py channels --all                              every brand here
    factory.py channels --all --daily 08:30                the same look every day (on by itself from the first connected account)

It looks at EVERY post on each linked account, not only the ones the Factory booked, and only reads:

  refused              the network said no, with its own reason when it gave one
  stalled              its time passed more than an hour ago and it has not moved
  needs-confirmation   someone has to confirm it in the network's own app
  unclear              the service gives it no status, or one the Factory does not know
  empty-tomorrow       a connected channel with nothing booked for tomorrow
and, for each connected channel, how far ahead it is booked.

When it runs by itself (--service), new trouble, or an account it could not look at, is also shown as a
notice on this computer. Trouble that was there last time is not shown again.

A problem that was there last time is still shown and still counted; only the ones that are new are
marked NEW. What was seen, and the last result with its time, are kept in the brand's
_state/channel-check.json, where the board and `factory.py posting` can read them.

"I COULD NOT LOOK" IS NOT "ALL CLEAR"
An account that could not be read is named, nothing is concluded about it, and the exit code is 3.
Exit codes: 0 everything is fine, 1 something needs a look, 3 something could not be looked at.
"""
from __future__ import annotations

import argparse
import time
from collections import Counter, defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo

from smf import brands, notify, timers
from smf.brands import BrandError
from smf.posting import accounts as A
from smf.posting import past_posts as PAST
from smf.posting import results as R
from smf.posting import state as S
from smf.posting.ledger import Ledger, LedgerError
from smf.posting.provider import ProviderError

FILE = "channel-check.json"
BACK_DAYS, AHEAD_DAYS = 45, 120
TRIES, PAUSE_SECONDS = 3, 5             # a daily check may start before the internet is back
FINE, LOOK, COULD_NOT = 0, 1, 3


def state_file(brand):
    return S.StateFile(brand, FILE, "the last channel check", fresh={"seen": [], "last": {}})


def last_result(brand):
    """The last saved check, or {} when there has been none. Reads only this computer."""
    return state_file(brand).read()["last"]


def _read(work, sleep):
    for attempt in range(1, TRIES + 1):
        try:
            return work()
        except ProviderError as e:
            if attempt == TRIES or e.kind not in ("network", "server"):
                raise
            sleep(PAUSE_SECONDS * attempt)


def _problem(entry, when, now):
    """(kind, reason) for one calendar entry, or None when it is fine. An entry on two networks has
    one mixed status, so any trouble in it counts."""
    statuses, said = PAST._statuses(entry), (entry.get("detail") or "").strip()
    if "ERROR" in statuses:
        return "refused", said or R.FALLBACK_REASON["refused"]
    if statuses & R.WAITING_ON_A_PERSON:
        return "needs-confirmation", said or R.FALLBACK_REASON["needs-confirmation"]
    if when > now - R.STALL_GRACE or statuses == R.WENT_OUT:
        return None
    if not statuses:
        return "unclear", R.FALLBACK_REASON["unclear"]
    unknown = statuses - R.WENT_OUT - R.STILL_FINE
    if unknown:
        return "unclear", said or ("The scheduling service marks it '%s', which the Factory does not know. Check it "
                                   "there." % ", ".join(sorted(unknown)))
    return "stalled", said or R.FALLBACK_REASON["stalled"]


def check(brand, provider, now=None, sleep=time.sleep):
    """Look at every account once. Returns the result that is also saved; see the module notes."""
    R._require_provider_matches(brand, provider)
    if not R._accounts(brand):
        raise R.ResultsError("%s has no accounts linked yet, so there is nothing to check." % brand.name)
    accounts, left = _read(lambda: R.readable_accounts(brand, provider), sleep)
    utc = R._utc_now(now)
    local = utc.astimezone(ZoneInfo(brand.timezone)).replace(tzinfo=None)
    tomorrow = local.date() + timedelta(days=1)
    ours = {str(op.get("provider_post_id")) for op in Ledger(brand).all().values() if op.get("provider_post_id")}
    connected = {(t["identity"], t["platform"]) for t in brand.targets(connected_only=True)}
    out = {"brand": brand.id, "name": brand.name, "checked_at": utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "checked_local": local.strftime("%Y-%m-%d %H:%M"), "posts": 0, "problems": [], "channels": [],
           "could_not_read": [{"provider_brand_id": pbid, "channels": "%s as '%s'" % (platform, identity), "why": why}
                              for pbid, platform, identity, why in left],
           "calendar": []}                                # what the page of all brands shows
    for pbid, platforms in sorted(accounts.items()):
        names = {p: "%s as '%s'" % (p, i) for p, i in platforms.items()}
        everything = " and ".join(names[p] for p in sorted(names))
        try:
            entries = _read(lambda pbid=pbid: R._calendar(provider, pbid, local - timedelta(days=BACK_DAYS), local + timedelta(
                days=AHEAD_DAYS), brand.timezone), sleep)
        except ProviderError as e:
            out["could_not_read"].append({"provider_brand_id": pbid, "channels": everything, "why": str(e)})
            continue
        booked, undated = defaultdict(set), 0
        for e in entries:
            if e.get("draft"):
                continue
            when = R._local_naive(e.get("when"))
            if when is None:
                undated += 1
                continue
            out["posts"] += 1
            on, found = PAST._networks(e), _problem(e, when, local)
            out["calendar"].append({
                "id": str(e.get("id")), "provider_brand_id": pbid, "when": when.strftime("%Y-%m-%d %H:%M"),
                "on": [{"platform": p, "identity": platforms[p]} for p in on if p in platforms],
                "text_start": " ".join((e.get("text") or "").split())[:80], "problem": found[1] if found else "",
                "kind": found[0] if found else "", "title": " ".join((e.get("text") or "").strip().split("\n")[0].split())[:100],
                "published": PAST._statuses(e) == R.WENT_OUT})
            if found:
                out["problems"].append({
                    "key": "%s:%s:%s" % (pbid, e.get("id"), found[0]), "kind": found[0], "reason": found[1],
                    "channel": " or ".join(names.get(p, "%s (not linked here)" % p) for p in on) or everything,
                    "when": when.strftime("%Y-%m-%d %H:%M"), "by_factory": str(e.get("id")) in ours,
                    "text_start": " ".join((e.get("text") or "").split())[:80]})
            elif when > local:
                for p in on:
                    booked[p].add(when.date())
        if undated:
            out["could_not_read"].append({"provider_brand_id": pbid, "channels": everything,
                                          "why": "%d post(s) on its calendar have no readable time." % undated})
        for p, identity in sorted(platforms.items()):
            if (identity, p) not in connected:
                continue
            row = 0
            while tomorrow + timedelta(days=row) in booked[p]:
                row += 1
            later = sorted(d for d in booked[p] if d >= tomorrow)
            out["channels"].append({"platform": p, "identity": identity, "days_in_a_row": row, "days_booked": len(later),
                                    "last": later[-1].isoformat() if later else ""})
            if not row:
                out["problems"].append({
                    "key": "%s:%s:empty-tomorrow" % (pbid, p), "kind": "empty-tomorrow", "channel": names[p],
                    "when": tomorrow.isoformat(), "by_factory": False, "text_start": "",
                    "reason": "Nothing is booked for tomorrow. " + (
                        "The next post is on %s." % later[0] if later else
                        "Nothing is booked after that either, in the next %d days." % AHEAD_DAYS)})
    out["problems"].sort(key=lambda p: (p["kind"], p["channel"], p["when"]))
    _compare_and_save(brand, out)
    return out


def _compare_and_save(brand, out):
    """Mark what is new, and remember. What was seen on an account that could not be read this time
    stays remembered, so it is not called new when the account can be read again."""
    try:
        with state_file(brand).edit() as data:
            seen = set(data["seen"])
            for p in out["problems"]:
                p["new"] = p["key"] not in seen
            unread = tuple("%s:" % c["provider_brand_id"] for c in out["could_not_read"])
            data["seen"] = sorted({p["key"] for p in out["problems"]} | {k for k in seen if k.startswith(unread)})
            data["last"] = out
    except (S.StateError, LedgerError, OSError) as e:
        for p in out["problems"]:
            p["new"] = True
        out["not_saved"] = "This result could not be saved, so everything is shown as new. %s" % e


def code(result):
    return COULD_NOT if result["could_not_read"] else LOOK if result["problems"] else FINE


def headline(result):
    """One sentence for a list of brands, the board or `factory.py posting`."""
    n, fresh = len(result["problems"]), sum(1 for p in result["problems"] if p.get("new"))
    bits = ["%d thing(s) need a look, %d of them new" % (n, fresh)] if n else []
    if result["could_not_read"]:
        bits.append("%s could not be read, so nobody knows how it is doing"
                    % "; ".join(c["channels"] for c in result["could_not_read"]))
    return "; ".join(bits) or "all clear"


def describe(result):
    lines = ["%s, checked %s: %s." % (result["name"], result["checked_local"], headline(result))]
    grouped = defaultdict(list)
    for p in result["problems"]:
        grouped[(p["kind"], p["channel"], p["reason"])].append(p)
    for (kind, channel, reason), items in sorted(grouped.items()):
        days = sorted(i["when"][:10] for i in items)
        fresh = sum(1 for i in items if i.get("new"))
        span = "" if kind == "empty-tomorrow" else ", %d post(s), %s" % (
            len(items), days[0] if days[0] == days[-1] else "%s to %s" % (days[0], days[-1]))
        lines.append("  %s%s%s: %s" % ("NEW  " if fresh == len(items) else "%d NEW  " % fresh if fresh else "",
                                       channel, span, reason))
        if kind != "empty-tomorrow":
            lines.extend("      %s  \"%s\"%s" % (i["when"], i["text_start"][:60],
                                                 "" if i["by_factory"] else "  (not booked by the Factory)")
                         for i in items[:3])
            if len(items) > 3:
                lines.append("      and %d more" % (len(items) - 3))
    for c in result["could_not_read"]:
        lines.append("  UNKNOWN  %s: %s" % (c["channels"], c["why"]))
    if result["channels"]:
        lines.append("  Booked ahead:")
    for c in result["channels"]:
        lines.append("    %s as '%s': %s" % (c["platform"], c["identity"], "nothing" if not c["days_booked"] else
                     "%d day(s) in a row from tomorrow, %d day(s) in all, the last on %s"
                     % (c["days_in_a_row"], c["days_booked"], c["last"])))
    lines.append("  %d post(s) looked at, from %d days back to %d days ahead." % (result["posts"], BACK_DAYS, AHEAD_DAYS))
    if result.get("not_saved"):
        lines.append("  " + result["not_saved"])
    return "\n".join(lines)


IN_SHORT = {"refused": "%d post(s) refused", "stalled": "%d post(s) stuck", "unclear": "%d post(s) with no clear status",
            "needs-confirmation": "%d post(s) waiting for a confirmation",
            "empty-tomorrow": "%d channel(s) with nothing booked tomorrow"}


def in_short(result):
    """What is new, or could not be looked at, in one line for a notice. "" when there is nothing to say."""
    fresh = Counter(p["kind"] for p in result["problems"] if p.get("new"))
    bits = [words % fresh[kind] for kind, words in IN_SHORT.items() if fresh[kind]]
    if result["could_not_read"]:
        bits.append("%d account(s) could not be looked at" % len(result["could_not_read"]))
    return "%s: %s" % (result["name"], ", ".join(bits)) if bits else ""


def _one(brand_id, notices, patience=1):
    """Check one brand and print it. Returns an exit code, or None when it has nothing to look at. What a notice
    should say is added to `notices`. `patience` makes the waits between tries longer."""
    try:
        brand = brands.load(brand_id)
        if A.provider_name(brand) == "none":
            print("%s posts by hand, with no scheduling service, so there is nothing to check." % brand.name)
            return None
        if patience > 1 and not brand.targets(connected_only=True):     # by itself: not a daily alarm about nothing
            print("%s has no account connected yet, so there is nothing to check." % brand.name)
            return None
        result = check(brand, A.open_provider(brand, allow_writes=False), sleep=lambda s: time.sleep(s * patience))
        print(describe(result))
        notices.extend(filter(None, [in_short(result)]))
        return code(result)
    except (BrandError, R.ResultsError, A.AccountsError, ProviderError, LedgerError, S.StateError) as e:
        print("%s could NOT be checked: %s" % (brand_id, e))
    except Exception as e:                                  # never a traceback, and never its text: it can quote a key
        print("%s could NOT be checked, because of a problem the Factory did not expect (%s)."
              % (brand_id, type(e).__name__))
    notices.append("%s could not be checked" % brand_id)
    return COULD_NOT


def cli_channels(args):
    ap = argparse.ArgumentParser(prog="factory.py channels", description="Is every channel all right? Looks at every "
                                 "post on each linked account's calendar. Only ever reads.")
    who = ap.add_mutually_exclusive_group(required=True)
    who.add_argument("--brand", help="one brand")
    who.add_argument("--all", action="store_true", help="every brand on this computer")
    ap.add_argument("--daily", metavar="HH:MM", help="run this check every day at this time on this computer; also "
                                                     "'off' to stop it and 'show' to see it")
    ap.add_argument("--other-computer-is-gone", action="store_true", help="with --daily off: forget a daily check held "
                                                                          "by a computer nobody uses any more")
    ap.add_argument("--confirm", action="store_true", help="with --daily: really add it or take it away")
    ap.add_argument("--service", action="store_true", help="how the automatic job runs it")
    a = ap.parse_args(args)
    if a.daily is not None:
        return timers.cli("channels", a.brand, a.daily, a.confirm, a.other_computer_is_gone)
    notices, ids = [], [a.brand] if a.brand else brands.list_brands()
    # By itself it waits minutes, not seconds: a computer that just woke up may not have its internet back yet.
    codes = [c for c in [_one(b, notices, 12 if a.service else 1) for b in ids] if c is not None]
    if not codes:
        nothing = "%s a scheduling service, so nothing was checked" % ("No brand here has" if a.all else "This brand does not use")
        if a.all:
            print(nothing + ".")
        notices, codes = [nothing], [COULD_NOT]
    if a.service:                                           # what is new was just fetched: file it for the Map
        from smf.board_all import map_sort
        map_sort.morning(ids)
    if a.service and notices:
        notify.show("Channel check", "%s. Ask your AI assistant to check the channels." % ". ".join(notices))
    return max(codes)                                       # could not look, then needs a look, then fine
