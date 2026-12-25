"""past_posts.py - what already went out on this brand's accounts, whoever sent it.

    bring_in_from_service(brand, provider, start, end)   past posts, from the service's calendar and results
    bring_in_from_sheet(brand, path)                     past posts, from a spreadsheet
    outside_bookings(brand, provider, ...)               posts on the calendar the Factory did not book
    Past(brand, ...).check(...)                          the double-post check `schedule` and `shorts` both use
    post_anyway(brand, post_id)                          a person says: this one may go out again

THE RECORD
Client/<brand>/_state/past-posts.jsonl, one line per post, lines only ever added. Every line says
`"imported": true`: these posts were NOT sent by the Factory, and they are never put in the posting
record (ledger), which holds only what the Factory sent. A post is known by the service's own id
(or by its line's contents, for a spreadsheet), so bringing the same period in twice adds nothing.
Only posts that really went out are brought in. A post still to come is read from the calendar
when it matters, because someone may move or delete it.

WHAT COUNTS AS THE SAME POST, always on the same account. That is the account a post really went to, as the
scheduling service numbers it, whichever identity it is linked to now. Only when that is not known for one of the
two (a post put up by hand, a sheet) is it one identity on one platform.
  held        the same words once spaces and capitals are ignored; or the same video file, byte for
              byte; or the same title or video file name, when the record of the older post has one
  looks like  at least LIKELY of the words shared, or one is the start of the other. Only shown: a
              person decides
Posts approved together in one batch are never held against each other: a person saw them side by side.

ONE ACCOUNT PER CLIP, only on the platforms a brand lists in `accounts.one_account_per_clip`
A network can restrict a company whose accounts all carry the same clip. There, a video is also held
when the clip is out or booked on ANOTHER of the brand's accounts on that platform, in the same batch
too: the same words, the same file, or another version of the same clip (`rye-loaf__warm`, `rye-loaf__fast`).

"I COULD NOT LOOK" IS NOT "NEVER POSTED"
A calendar that could not be read, or a line of the record that could not, is always said.
"""
from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from smf.posting import hand_posted as H
from smf.posting import results as R
from smf.posting import send as SEND
from smf.posting import state as S
from smf.posting.ledger import UNSETTLED, WITHDRAWING, Ledger, _text_sha, network_unknown
from smf.posting.provider import ProviderError
from smf.studio import posts as P
from smf.studio.links import untagged
from smf.studio.lint import PLATFORM_CHAR_LIMITS

LOG = "past-posts.jsonl"
ANSWERS = "post-anyway.jsonl"
SHEET = ("Output", "older-posts", "older-posts.csv")
SHEET_COLUMNS = ("platform", "identity", "date", "text", "title", "file", "link")
VIDEO_EXTENSIONS = (".mp4", ".mov", ".m4v")
CALENDAR_BACK_DAYS, CALENDAR_FORWARD_DAYS = 30, 150
LIKELY = 0.8                    # share of the words two posts have in common before one "looks like" the other
LIKELY_MIN_WORDS = 6            # shorter than this, sharing most words means nothing
WHERE = {"factory": "sent through the Factory", "by-hand": "recorded as put up by hand",
         "calendar": "on the scheduling service's calendar", "results": "in the scheduling service's results",
         "unnamed": "on the scheduling service's calendar, which does not say for which network",
         "sheet": "in the spreadsheet of older posts"}


class PastError(R.ResultsError):
    """Worded for the person. Nothing was saved."""


# ----------------------------------------------------------------------------- comparing
def words_key(text):
    return unicodedata.normalize("NFC", " ".join(untagged(text).split()).casefold())


def _title(text):
    """The first line, cut where a YouTube title is cut when the Factory sends one."""
    return (text or "").strip().split("\n", 1)[0][:100]


def _file_key(name):
    """A video file's name without its ending, or "" for any other kind of file."""
    stem, ext = os.path.splitext(os.path.basename(str(name or "").replace("\\", "/")))
    return words_key(stem) if ext.lower() in VIDEO_EXTENSIONS else ""


def _clip_key(path):
    """(the clip's name without its version, its folder or ""), or None when it is not a video."""
    folder, _slash, name = str(path or "").replace("\\", "/").rpartition("/")
    stem = _file_key(name).partition("__")[0]
    return (stem, words_key(folder.rpartition("/")[2])) if stem else None


def _same_clip(a, b):
    """Two recordings can each have a clip called A1, so the folders must agree where both are known."""
    return a[0] == b[0] and (not a[1] or not b[1] or a[1] == b[1])


def one_account_platforms(brand):
    return frozenset((brand.data.get("accounts") or {}).get("one_account_per_clip") or [])


def _bag(words):
    return frozenset(re.findall(r"\w+", words))


def _looks_like(words, bag, row):
    """Two different texts, already through words_key: would a reader call them the same post?"""
    short, long_ = sorted((words, row["words"]), key=len)
    if len(short.split()) < LIKELY_MIN_WORDS:
        return False
    if long_.startswith(short):                         # results may carry only the start of a post
        return True
    return len(bag & row["bag"]) >= LIKELY * len(bag | row["bag"])


def _log(brand, name):
    return os.path.join(brand.state_dir, name)


def _local(iso, tz):
    try:
        when = datetime.fromisoformat((iso or "").replace("Z", "+00:00"))
    except ValueError:
        return ""
    return (when.astimezone(ZoneInfo(tz)) if when.tzinfo else when).strftime("%Y-%m-%d %H:%M")


def _add(brand, name, rows):
    S.append_lines(_log(brand, name), rows, lock_path=os.path.join(brand.state_dir, "past-posts.lock"))


def read(brand):
    """([the posts brought in, each once], lines that could not be read)."""
    rows, bad = S.read_lines(_log(brand, LOG))
    out, first = [], {}
    for r in {r["id"]: r for r in rows if r.get("brand") == brand.id and r.get("id")}.values():
        same = (r.get("platform"), r.get("identity"), str(r.get("when"))[:10], words_key(r.get("text") or r.get("title")))
        known = first.setdefault(same, r)
        if known is not r and r.get("source") == "sheet" and r.get("file") and not known.get("file"):
            known.update(file=r["file"], file_sha256=r.get("file_sha256") or "")    # a sheet that says which video it was
        else:
            out.append(r)
    return out, bad


# ----------------------------------------------------------------------------- the calendar, live
def outside_bookings(brand, provider, operations, today, only=None):
    """(posts, problems). Every post on this brand's calendars that the Factory did not book, from
    CALENDAR_BACK_DAYS ago to CALENDAR_FORWARD_DAYS ahead: {id, identity, platform, day, when, text}.
    Drafts and refused posts are left out: neither is going anywhere. One the Factory booked and the network
    refused is in the list with "refused", so nobody is told that it went out. `problems` has one sentence
    per account that could not be read; those accounts are UNKNOWN, not empty. `only` limits the
    look to these (identity, platform) accounts."""
    ours = {str(past["provider_post_id"]) for op in operations.values() for past in [op] + op.get("history", [])
            if past.get("provider_post_id")}
    midnight = datetime.combine(today, datetime.min.time())
    posts, problems = [], []
    for pbid, platforms in sorted(R._accounts(brand).items()):
        if only is not None and not any((i, p) in only for p, i in platforms.items()):
            continue
        try:
            entries = R._calendar(provider, pbid, midnight - timedelta(days=CALENDAR_BACK_DAYS),
                                  midnight + timedelta(days=CALENDAR_FORWARD_DAYS), brand.timezone)
        except ProviderError as e:
            problems.append(str(e))
            continue
        for e in entries:
            statuses = _statuses(e)
            if statuses == {"ERROR"} and str(e.get("id")) in ours:
                posts.append({"refused": str(e.get("id"))})
            if e.get("draft") or str(e.get("id")) in ours or statuses == {"ERROR"}:
                continue
            for platform in platforms if network_unknown(e) else _networks(e):   # not said: it may be any of them
                if platform in platforms:
                    when = (e.get("when") or "")[:16].replace("T", " ")
                    posts.append({"id": "calendar:%s:%s" % (pbid, e.get("id")), "identity": platforms[platform],
                                  "platform": platform, "day": when[:10], "when": when, "text": e.get("text") or "",
                                  "published": statuses == R.WENT_OUT, "unnamed": network_unknown(e),
                                  "provider_brand_id": pbid})
    return posts, problems


def _statuses(entry):
    return {s.strip().upper() for s in (entry.get("status") or "").split(",") if s.strip()}


def _networks(entry):
    return [n.strip() for n in (entry.get("network") or "").split(",") if n.strip()]


# ----------------------------------------------------------------------------- the double-post check
class Past(object):
    """Everything this computer knows went out or is booked on one brand's accounts. `outside` is
    what `outside_bookings` found on the live calendar, when somebody looked."""

    def __init__(self, brand, operations=None, outside=(), now=None):
        operations = Ledger(brand).all() if operations is None else operations
        self.rows, self.notes, tz = [], [], brand.timezone
        self.accounts = {(t["identity"], t["platform"]): (str(t.get("provider_brand_id") or ""), str(t.get("destination") or ""))
                         for t in brand.targets()}
        now = R._utc_now(now).astimezone(ZoneInfo(tz)).strftime("%Y-%m-%d %H:%M")
        self.tz, self.one_account = tz, one_account_platforms(brand)
        self.brand, self.posts, self.known, self.refused = brand, [], set(), {r["refused"] for r in outside if r.get("refused")}

        def add(source, r, when, text="", title="", url="", file="", digests=(), published=True, videos=(), unsettled=False):
            words = words_key(text)
            self.rows.append(
                {"identity": r.get("identity"), "platform": r.get("platform"), "account": str(r.get("provider_brand_id") or ""),
                 "page": str(r.get("destination") or ""),
                 "source": source, "post_id": r.get("post_id") or "", "batch": r.get("batch") or "", "when": when,
                 "booked": when > now or not published, "url": url, "words": words, "bag": _bag(words),
                 "digests": set(digests), "titles": {words_key(title), _file_key(file)} - {""},
                 "clips": {_clip_key(v) for v in videos or [file]} - {None}, "unsettled": unsettled,
                 "sha": r.get("words_sha") or "", "booking": str(r.get("provider_post_id") or "") if source == "factory" else ""})

        def add_sent(r, unsettled=False):
            videos = [d for name, d in zip(r.get("media") or [], r.get("media_sha256") or []) if _file_key(name)]
            add("factory", r, _local(r.get("scheduled_time_iso"), tz), r.get("text"), digests=videos,
                videos=r.get("media_paths") or r.get("media") or [], unsettled=unsettled)
            self.known.add(r.get("operation"))

        self._add_sent = add_sent
        sent, bad = SEND.receipts(brand, operations)
        for r in sent:
            op = operations.get(r.get("operation"))
            if r.get("brand") != brand.id or (op and op.get("state") not in ("sent", "confirmed") + tuple(WITHDRAWING)):
                continue                                    # taken back for certain, or never arrived
            add_sent(r)
        self.learn(operations)
        marks, more = H.read_marks(brand)
        bad += more
        for m in marks.values():
            add("by-hand", m, m.get("when_local") or "", m.get("text"), url=m.get("url") or "")
        brought_in, more = read(brand)
        bad += more
        for r in brought_in:
            add(r.get("source"), r, r.get("when") or "", r.get("text"), r.get("title"), r.get("url") or "",
                r.get("file"), [r["file_sha256"]] if r.get("file_sha256") else ())
        fetched, more = R.load_archive(brand)
        bad += more
        for r in R.latest_by_post(fetched):
            if r.get("source") == "typed" or r.get("provider_post_id"):
                continue                                    # known already, as by-hand or as the Factory's own
            youtube = r.get("platform") == "youtube"        # its results carry the title, not the description
            add("results", {k: r.get(k) for k in ("identity", "platform", "provider_brand_id")},
                _local(r.get("published_at"), tz), "" if youtube else r.get("text"),
                r.get("text") if youtube else "", r.get("url") or "")
        for r in outside:
            if not r.get("refused"):
                add("unnamed" if r.get("unnamed") else "calendar", r, r["when"], r["text"], published=r["published"])
        answers, more = S.read_lines(_log(brand, ANSWERS))
        bad += more
        self.answers = [a for a in answers if a.get("brand") == brand.id]
        if bad:
            self.notes.append("%d line(s) of this brand's records of earlier posts could not be read, so a repeat of "
                              "one of those posts would not be noticed." % bad)

    def learn(self, operations):
        """Take in what the posting record says NOW about sends nobody has a clear answer for, and about any that
        went out since. Another run may be booking the same post from another batch at this moment."""
        self.rows[:] = [r for r in self.rows if not r["unsettled"]]
        for key, op in sorted(operations.items()):
            unsettled = op.get("state") in UNSETTLED - WITHDRAWING
            if unsettled or (op.get("state") in ("sent", "confirmed") and key not in self.known):
                self._add_sent(SEND.as_sent(self.brand, key, op, self.posts), unsettled)
                if unsettled:
                    self.known.discard(key)

    def _same_account(self, r, identity, platform):
        """Did (or will) this older post go to the account this identity posts to now?"""
        if r["platform"] != platform:
            return False
        account, page = self.accounts.get((identity, platform), ("", ""))
        if r["account"] and account:
            if r["account"] == account:
                return True
            if r["page"] and page:                          # another profile there can still be the same page
                return r["page"] == page
        return r["identity"] == identity

    def at_that_minute(self, post, batch):
        """What else is booked on this post's account at its very minute, or "". Said, never held."""
        when = _local(post.scheduled_time_iso, self.tz)
        r = next((r for r in self.rows if when and r["booked"] and r["when"] == when and r["booking"] not in self.refused
                  and self._same_account(r, post.identity, post.platform)
                  and not (r["post_id"] == post.id and r["batch"] == batch)), None)
        return r and "another post is already %s on this account at exactly this time (%s)" % (
            "being sent" if r["unsettled"] else "booked", WHERE.get(r["source"], "on record")) or ""

    def _allowed(self, post_id, identity, platform, words, batch, digests):
        """Did a person say "post it anyway" for this post, in this batch, with this video? An answer that names no
        batch (a short that was not in one yet, or an answer saved before December 2026) counts for the only
        batch that has the post, and for none when there are two."""
        for a in self.answers:
            if (a.get("post_id"), a.get("identity"), a.get("platform"), a.get("words_sha256")) != (
                    post_id, identity, platform, _sha(words)):
                continue
            home = a.get("batch")
            if not home:
                if not self.posts:
                    self.posts.append(SEND.all_posts(self.brand))
                homes = {os.path.basename(path) for path, p in self.posts[0] if p.id == post_id}
                home = "" if not homes else homes.pop() if len(homes) == 1 else None
            if home == batch and (a.get("videos_sha256") is None
                                  or sorted(a["videos_sha256"]) == sorted(digests() if digests else [])):
                return True
        return False

    def check(self, post_id, identity, platform, text, videos=(), digests=None, batch="", title=""):
        """{"held": why, "looks_like": why}, each "" when it does not apply. `videos` are the names of
        the post's video files, `digests` a function giving their fingerprints: it is only called when
        an older post has one to compare with, because reading a whole video can be slow."""
        nothing = {"held": "", "looks_like": ""}
        words = words_key(text)
        if self._allowed(post_id, identity, platform, words, batch, digests):
            return nothing
        if videos and platform in self.one_account:
            why = self._on_another_account(identity, platform, words, videos, digests, title)
            if why:
                return dict(nothing, held=why)
        rows = [r for r in self.rows if self._same_account(r, identity, platform)
                and not (r["source"] == "factory" and (r["batch"] == batch if batch else r["post_id"] == post_id))]
        rows.sort(key=lambda r: r["when"], reverse=True)    # the newest is the one worth naming
        titles = ({words_key(title or _title(text))} | {_file_key(v) for v in videos}) - {""}
        sha = _text_sha(text)
        for what, same in (("the same words", lambda r: words and (r["sha"] == sha if r["sha"] else r["words"] == words)),
                           ("the same title or video name", lambda r: r["titles"] & titles)):
            found = next((r for r in rows if same(r)), None)
            if found:
                return dict(nothing, held=self._say(what, found))
        if digests and any(r["digests"] for r in rows):
            mine = set(digests())
            found = next((r for r in rows if r["digests"] & mine), None)
            if found:
                return dict(nothing, held=self._say("the same video file", found))
        bag = _bag(words)
        found = next((r for r in rows if words and r["words"] and _looks_like(words, bag, r)), None)
        return dict(nothing, looks_like=self._say("very similar words", found)) if found else nothing

    def _on_another_account(self, identity, platform, words, videos, digests, title):
        clips = [] if title else [_clip_key(v) for v in videos if _clip_key(v)]     # a long video's file is often just "final"
        mine = None
        for r in self.rows:                                 # an account that is not linked any more still carries the clip
            if r["platform"] != platform or self._same_account(r, identity, platform):
                continue
            if mine is None and digests and r["digests"]:
                mine = set(digests())
            if (words and r["words"] == words) or any(_same_clip(a, b) for a in clips for b in r["clips"]) \
                    or (mine and r["digests"] & mine):
                return self._say("this clip", r) + ", and this brand puts a clip on one %s account only" % platform
        return ""

    def going(self, post, digests, batch):
        """This post passed and is on its way, so the next one in the same run is compared with it too."""
        videos = [(m, d) for m, d in zip(post.media_paths, digests) if _file_key(m)]
        words = words_key(post.text)
        account, page = self.accounts.get((post.identity, post.platform), ("", ""))
        self.rows.append(
            {"identity": post.identity, "platform": post.platform, "account": account, "page": page, "source": "factory", "post_id": post.id, "batch": batch, "when": _local(post.scheduled_time_iso, self.tz),
             "booked": True, "url": "", "words": words, "bag": _bag(words), "digests": {d for _m, d in videos},
             "titles": set(), "clips": {_clip_key(m) for m, _d in videos}, "unsettled": False, "sha": "", "booking": ""})

    def check_post(self, post, digests, batch=""):
        """`check` for a post in a batch. `digests` are its files' fingerprints, one per file, in order."""
        videos = [(m, d) for m, d in zip(post.media_paths, digests) if _file_key(m)]
        return self.check(post.id, post.identity, post.platform, post.text, videos=[m for m, _d in videos],
                          digests=lambda: [d for _m, d in videos], batch=batch,
                          title=(post.youtube or {}).get("title") or "")          # a long video has its own title

    def _say(self, what, r):
        plural, identity, platform = what.endswith("words"), r["identity"], r["platform"]
        if r["unsettled"]:
            return ("%s %s in another send on %s as '%s', %s, and nobody knows yet whether that one goes out. Run a results "
                    "check first" % (what, "are" if plural else "is", platform, identity, r["when"]))
        if r["booking"] and r["booking"] in self.refused:
            return ("%s %s booked on %s as '%s', %s, and the network refused that post. Give that one (%s) a new time instead of "
                    "sending a second one" % (what, "were" if plural else "was", platform, identity, r["when"], r["post_id"]))
        verb = ("are" if plural else "is") + " already booked" if r["booked"] else "already went out"
        return "%s %s on %s as '%s', %s (%s%s)" % (what, verb, platform, identity, r["when"] or "on a day not recorded",
                                                  WHERE.get(r["source"], "on record"), ", " + r["url"] if r["url"] else "")


def _sha(words):
    return hashlib.sha256(words.encode("utf-8")).hexdigest()


HELD = "%s. If you want it to go out again, say 'post it anyway' for this one post"


def post_anyway(brand, post_id, batch=None, confirm=False, now=None):
    """The person's yes to repeating ONE named post, as it reads now: change the words and it is held
    again. A preview unless confirm=True. It approves nothing and sends nothing."""
    try:
        batch_name, post = H._find_post(brand, post_id, batch)
        if post.status == "exported":                  # held for where it is, not for repeating: a yes would change nothing
            raise PastError("'%s' is in a ready-to-post folder, for you to post by hand on %s. 'Post it anyway' does not "
                            "send it to the scheduling service, and the scheduling step will keep leaving it alone. "
                            "Nothing was saved." % (post_id, H._network(post.platform)))
        digests = P.media_digests(post)
        found = {"identity": post.identity, "platform": post.platform, "text": post.text, "batch": batch_name,
                 "videos_sha256": [d for m, d in zip(post.media_paths, digests) if _file_key(m)],
                 "why": Past(brand, now=now).check_post(post, digests, batch_name)["held"]}
    except H.HandPostedError:
        from smf.posting import shorts as SH           # it reads this module too, so it is imported when used
        found = None
        if not batch and SH._lane_of(post_id) in ("short", "long"):
            plan = SH.plan_shorts(brand)               # a held short is in no batch yet
            found = next((r for r in plan["already_out"] if r["id"] == post_id), None) or next(
                ({"identity": p.identity, "platform": p.platform, "text": p.text} for p in plan["posts"]
                 if p.id == post_id), None)
        if found is None:
            raise
    line = {"action": "post-anyway", "brand": brand.id, "post_id": post_id, "identity": found["identity"],
            "platform": found["platform"], "words_sha256": _sha(words_key(found["text"])),
            "text_start": " ".join(found["text"].split())[:80], "answered_at": H._z(R._utc_now(now)),
            "batch": found.get("batch") or "", "videos_sha256": found.get("videos_sha256")}
    lines = ["%s that '%s' may go out on %s as '%s' %s:"
             % ("Saved" if confirm else "This would save", post_id, found["platform"], found["identity"],
                "even though it repeats an earlier post" if found.get("why") else
                "(this computer's records show no repeat; only the scheduling service's calendar could hold it)"),
             "  \"%s\"" % line["text_start"]]
    if found.get("why"):
        lines.append("  " + found["why"] + ".")
    if confirm:
        _add(brand, ANSWERS, [line])
        lines.append("It counts for this post only, in its own batch, with exactly these words. Nothing was sent.")
    else:
        lines.append("Nothing was saved. Run this again with --confirm to save it.")
    return {"saved": bool(confirm), "lines": lines}


# ----------------------------------------------------------------------------- bringing posts in
def _day_of(text, what):
    try:
        return datetime.strptime((text or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        raise PastError("The %s day should look like 2029-01-31. Nothing was read." % what)


def _chunks(start, end):
    while start <= end:
        last = min(start + timedelta(days=R.CALENDAR_CHUNK_DAYS - 1), end)
        yield start, last
        start = last + timedelta(days=1)


def _row(brand, source, row_id, identity, platform, when, now, **more):
    row = {"id": row_id, "source": source, "imported": True, "brand": brand.id, "identity": identity,
           "platform": platform, "when": when, "imported_at": H._z(now)}
    row.update({k: v for k, v in more.items() if v not in (None, "")})
    return row


def _same_post_keys(row):
    """What a post brought in from one place is recognised by when another place has it as well: the
    account and the words (on YouTube also the title), on that day or the day either side."""
    texts = {words_key(row.get("text")), words_key(row.get("title"))}
    if row["platform"] == "youtube":
        texts.add(words_key(_title(row.get("text"))))
    day = datetime.strptime(row["when"][:10], "%Y-%m-%d")
    return {(row["identity"], row["platform"], t, (day + timedelta(days=d)).strftime("%Y-%m-%d"))
            for t in texts - {""} for d in (-1, 0, 1)}


class _Import(object):
    """Collects what one run found: new posts, and why everything else was left out."""

    def __init__(self, brand):
        self.brand, self.new, self.left, self.unread = brand, [], Counter(), []
        self.already = self.factory = 0
        rows, self.bad = read(brand)
        self.ids, self.new_ids = {r["id"] for r in rows}, set()
        self.seen = defaultdict(list)                       # same-post key -> [(source, row)]
        for r in rows:
            self._remember(r)

    def _remember(self, row):
        self.ids.add(row["id"])
        for k in _same_post_keys(row):
            self.seen[k].append(row)

    def offer(self, row):
        if row["id"] in self.ids:
            self.already += 1
            return
        twin = next((r for k in sorted(_same_post_keys(row)) for r in self.seen.get(k, ())
                     if r["source"] != row["source"]), None)
        if twin and row.get("file") and not twin.get("file") and twin["id"] not in self.new_ids:
            twin = None                                     # known, but not which video it was: that is worth keeping
        if twin:                                            # the same post, seen from a second place
            self.ids.add(row["id"])
            if twin["id"] in self.new_ids:
                if row.get("url"):
                    twin.setdefault("url", row["url"])
            else:
                self.already += 1
            return
        self.new.append(row)
        self.new_ids.add(row["id"])
        self._remember(row)

    def finish(self, what, confirm):
        if confirm and self.new:
            _add(self.brand, LOG, self.new)
        days = sorted(r["when"][:10] for r in self.new)
        lines = ["%s: %d older post(s) %s%s." % (what, len(self.new), "brought in" if confirm else "could be brought in",
                                                  ", from %s to %s" % (days[0], days[-1]) if days else "")]
        for (platform, identity), n in sorted(Counter((r["platform"], r["identity"]) for r in self.new).items()):
            lines.append("  %d on %s as '%s'" % (n, platform, identity))
        if self.already:
            lines.append("  %d were already on record, so they were not added again." % self.already)
        if self.factory:
            lines.append("  %d were sent or recorded through the Factory, which knows them already." % self.factory)
        if self.left:
            lines.append("Left out:")
            lines.extend("  %d: %s" % (n, why) for why, n in sorted(self.left.items()))
        if self.unread:
            lines.append("COULD NOT BE READ, so posts from there are missing and could still be repeated:")
            lines.extend("  " + u for u in self.unread)
        if self.bad:
            lines.append("  %d line(s) already on record could not be read." % self.bad)
        if self.new:
            lines.append("They are marked as brought in, not as sent by the Factory." if confirm else
                         "Nothing was saved. Run this again with --confirm to save them.")
        return {"new": self.new, "already": self.already, "factory": self.factory, "left": dict(self.left),
                "could_not_read": self.unread, "saved": bool(confirm and self.new), "lines": lines}


def bring_in_from_service(brand, provider, start, end=None, confirm=False, now=None):
    """Past posts from the service's calendar and its results between two days (YYYY-MM-DD, both
    included). Reads only, in pieces. A preview unless confirm=True. Only posts the service says
    were published are taken; everything left out is counted with its reason."""
    R._require_provider_matches(brand, provider)
    if not R._accounts(brand):
        raise PastError("%s has no accounts linked yet, so there is nowhere to look." % brand.name)
    accounts, left = R._readable_or_stop(brand, provider, "Nothing was read.")
    now = R._utc_now(now)
    tz = brand.timezone
    now_local = now.astimezone(ZoneInfo(tz)).strftime("%Y-%m-%d %H:%M")
    first = _day_of(start, "first")
    last = min(_day_of(end, "last") if end else now.astimezone(ZoneInfo(tz)).date(), now.astimezone(ZoneInfo(tz)).date())
    if first > last:
        raise PastError("The first day has to come before the last day, and before today. Nothing was read.")
    got = _Import(brand)
    got.unread.extend("%s as '%s': %s" % (platform, identity, why) for _pbid, platform, identity, why in left)
    ours = {str(op.get("provider_post_id")) for op in Ledger(brand).all().values() if op.get("provider_post_id")}
    by_id, by_words = R._sends_for_linking(brand)
    by_hand = {H.same_link(m["url"]) for m in H.read_marks(brand)[0].values()}

    def in_period(when):
        return first.isoformat() <= when[:10] <= last.isoformat()

    def read_in_pieces(label, fetch):
        """Every row once. Stops at the first piece that fails and says from which day nothing was read."""
        for a, b in _chunks(first, last):
            try:
                yield from fetch(a, b) or []
            except ProviderError as e:
                got.unread.append("%s, from %s: %s" % (label, a.isoformat(), e))
                return

    for pbid, platforms in sorted(accounts.items()):
        names = " and ".join("%s as '%s'" % (p, i) for p, i in sorted(platforms.items()))
        seen = set()
        for e in read_in_pieces("The calendar of %s" % names, lambda a, b: provider.calendar(
                pbid, a.isoformat() + "T00:00:00", b.isoformat() + "T23:59:59", tz)):
            if e.get("id") in seen or e.get("draft"):
                continue
            seen.add(e.get("id"))
            stamp = R._local_naive(e.get("when"))
            when = stamp.strftime("%Y-%m-%d %H:%M") if stamp else ""
            if when and (when > now_local or not in_period(when)):
                continue
            statuses = _statuses(e)
            if str(e.get("id")) in ours:
                got.factory += 1
            elif not when:
                got.left["on the calendar with no date"] += 1
            elif statuses - R.WENT_OUT or not statuses:
                got.left["on the calendar, but not marked there as published"] += 1
            elif not (e.get("text") or "").strip():
                got.left["on the calendar with no words, so there is nothing to compare"] += 1
            else:
                for platform in _networks(e):
                    if platform not in platforms:
                        got.left["on %s, which is not linked to this brand here" % platform] += 1
                        continue
                    got.offer(_row(brand, "calendar", "calendar:%s:%s:%s" % (pbid, e.get("id"), platform),
                                   platforms[platform], platform, when, now, provider_brand_id=pbid, text=e["text"]))
        for platform, identity in sorted(platforms.items()):
            seen = set()
            for rec in read_in_pieces("The results of %s as '%s'" % (platform, identity), lambda a, b: provider.metrics(
                    pbid, platform, a.isoformat(), b.isoformat(), tz)):
                network_id = str(rec.get("post_id") or "")
                if network_id and network_id in seen:
                    continue
                seen.add(network_id)
                when = _local(R.as_iso(rec.get("published_at"), tz), tz)
                words = (rec.get("text") or "").strip()
                account = (str(pbid), platform)
                if when and not in_period(when):
                    continue
                if account + (network_id,) in by_id or account + (SEND.text_sha(words),) in by_words \
                        or (rec.get("url") and H.same_link(rec["url"]) in by_hand):
                    got.factory += 1
                elif not network_id or not when:
                    got.left["in the results with no id or no date"] += 1
                elif not words:
                    got.left["in the results with no words, so there is nothing to compare"] += 1
                else:
                    got.offer(_row(brand, "results", "results:%s:%s" % (platform, network_id), identity, platform, when,
                                   now, provider_brand_id=pbid, url=rec.get("url"),
                                   **{"title" if platform == "youtube" else "text": words}))
    return got.finish("%s, %s to %s" % (brand.name, first.isoformat(), last.isoformat()), confirm)


def write_template(brand):
    """An empty spreadsheet with the right headings. One that is there already is left alone."""
    path = brand.path(*SHEET)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, "x", encoding="utf-8-sig", newline="") as f:      # the mark lets Excel read accents
            csv.writer(f).writerow(SHEET_COLUMNS)
        said = "An empty sheet is"
    except FileExistsError:
        said = "The sheet was made earlier, so it was left as it is. It is"
    return {"path": path, "lines": ["%s in the brand's Output folder, under older-posts, named %s." % (said, SHEET[-1])]}


def _platform_of(name):
    name = name.strip().lower()
    known = {n.lower(): p for p, n in H.NETWORK_NAMES.items()}
    return known.get(name, name)


def bring_in_from_sheet(brand, path, confirm=False, now=None):
    """Past posts from a spreadsheet saved as CSV, with the headings in SHEET_COLUMNS. A preview
    unless confirm=True. A line that cannot be used is left out and named by its number."""
    now = R._utc_now(now)
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            text = f.read()
        head = text.split("\n", 1)[0]
        table = list(csv.DictReader(io.StringIO(text, newline=""), delimiter=";" if head.count(";") > head.count(",") else ","))
    except (OSError, csv.Error, UnicodeDecodeError) as e:
        raise PastError("That sheet could not be read (%s). Save it as CSV UTF-8 and try again. Nothing was saved."
                        % type(e).__name__)
    table = [{(k or "").strip().lower(): (v or "").strip() for k, v in line.items() if isinstance(v, str) or v is None}
             for line in table]
    if table and not ({"platform", "date"} <= set(table[0]) and {"text", "title", "file"} & set(table[0])):
        raise PastError("That sheet's first line should hold these headings: %s. Platform, date, and at least one of "
                        "text, title or file are needed. Nothing was saved." % ", ".join(SHEET_COLUMNS))
    tz, got = ZoneInfo(brand.timezone), _Import(brand)
    for n, line in enumerate(table, start=2):               # line 1 is the headings
        if not any(line.values()):
            continue
        try:
            row = _sheet_row(brand, line, tz, now)
        except (PastError, H.HandPostedError) as e:
            got.left["line %d: %s" % (n, str(e).replace(" Nothing was saved.", "").rstrip("."))] += 1
            continue
        got.offer(row)
    return got.finish("%s, from the sheet" % brand.name, confirm)


def _sheet_row(brand, line, tz, now):
    platform = _platform_of(line.get("platform", ""))
    if platform not in PLATFORM_CHAR_LIMITS:
        raise PastError("'%s' is not a platform the Factory knows" % line.get("platform", ""))
    identity = line.get("identity", "")
    if not identity:
        able = [t["identity"] for t in brand.targets() if t["platform"] == platform] or brand.identities
        if len(set(able)) != 1:
            raise PastError("say which identity posted it: %s" % ", ".join(sorted(set(able))))
        identity = able[0]
    elif identity not in brand.identities:
        raise PastError("'%s' is not one of this brand's identities (%s)" % (identity, ", ".join(brand.identities)))
    given = line.get("date", "")
    for shape in ("%Y-%m-%d", "%Y-%m-%d %H:%M"):
        try:
            when = datetime.strptime(given, shape).replace(tzinfo=tz)
            break
        except ValueError:
            continue
    else:
        raise PastError("'%s' is not a date the Factory can read for certain. Write it like 2029-01-31" % given)
    if when > now:
        raise PastError("%s is still to come" % given)
    text, title, file = line.get("text", ""), line.get("title", ""), line.get("file", "")
    if not (text or title or _file_key(file)):
        raise PastError("it has no words, no title and no video file name, so there is nothing to compare")
    url = H.check_link(platform, line["link"]) if line.get("link") else ""
    digest = ""
    if _file_key(file):
        here = os.path.join(brand.home, os.path.expanduser(file))       # a full path stays what it is
        if os.path.isfile(here):
            digest = P.file_sha256(here)
    basis = "\n".join((brand.id, identity, platform, given, words_key(text), words_key(title), _file_key(file)))
    return _row(brand, "sheet", "sheet:" + _sha(basis)[:24], identity, platform, given, now, text=text, title=title,
                file=os.path.basename(file.replace("\\", "/")), file_sha256=digest, url=url)


# ----------------------------------------------------------------------------- showing it
def show(brand, newest=10):
    rows, bad = read(brand)
    if not rows:
        lines = ["No older posts of %s have been brought in yet." % brand.name]
    else:
        rows.sort(key=lambda r: r["when"], reverse=True)
        lines = ["%d older post(s) of %s are on record, from %s to %s. The Factory did not send these."
                 % (len(rows), brand.name, rows[-1]["when"][:10], rows[0]["when"][:10])]
        for (platform, identity), n in sorted(Counter((r["platform"], r["identity"]) for r in rows).items()):
            lines.append("  %d on %s as '%s'" % (n, platform, identity))
        lines.append("The newest:")
        for r in rows[:newest]:
            lines.append("  %s  %s  \"%s\"" % (r["when"], r["platform"], " ".join(
                (r.get("text") or r.get("title") or r.get("file") or "").split())[:60]))
    allowed = [a for a in S.read_lines(_log(brand, ANSWERS))[0] if a.get("brand") == brand.id]
    if allowed:
        lines.append("Allowed to go out again: %s." % ", ".join(sorted({a["post_id"] for a in allowed})))
    if bad:
        lines.append("%d line(s) of this record could not be read, so those posts could still be repeated." % bad)
    return lines


def cli_history(args):
    from smf import brands
    from smf.posting import accounts as A
    from smf.posting.posting_cli import _parser, _run
    ap = _parser("history", "Posts that went out before or outside the Factory, so nothing is posted twice. Only ever "
                            "reads from the scheduling service.")
    what = ap.add_mutually_exclusive_group()
    what.add_argument("--bring-in", nargs="+", metavar="DAY", help="bring in what the scheduling service has from this "
                      "day (YYYY-MM-DD) to a second day (default: today)")
    what.add_argument("--from-sheet", metavar="FILE", help="bring in older posts from a spreadsheet saved as CSV")
    what.add_argument("--template", action="store_true", help="write an empty sheet with the right headings")
    what.add_argument("--post-anyway", metavar="POST_ID", help="this one post may go out even though it repeats another")
    ap.add_argument("--batch", help="with --post-anyway: the batch file, when two batches share a post id")
    ap.add_argument("--newest", type=int, default=10, metavar="N", help="with no other option: how many posts to show")
    ap.add_argument("--confirm", action="store_true", help="save it; without this, everything is a preview")
    a = ap.parse_args(args)
    if a.bring_in and len(a.bring_in) > 2:
        ap.error("--bring-in takes a first day and, if you want, a last day")

    def work():
        brand = brands.load(a.brand)
        if a.bring_in:
            try:
                provider = A.open_provider(brand, allow_writes=False)
            except A.AccountsError as e:          # its advice is about sending; here the other road is a spreadsheet
                raise PastError("%s\nOlder posts can also come in from a spreadsheet, with no account: "
                                "factory.py history --brand %s --template" % (str(e).split(" To schedule through")[0], brand.id))
            out = bring_in_from_service(brand, provider, *a.bring_in, confirm=a.confirm)
        elif a.from_sheet:
            out = bring_in_from_sheet(brand, a.from_sheet, confirm=a.confirm)
        elif a.template:
            out = write_template(brand)
        elif a.post_anyway:
            out = post_anyway(brand, a.post_anyway, batch=a.batch, confirm=a.confirm)
        else:
            out = {"lines": show(brand, max(0, a.newest))}
        print("\n".join(out["lines"]))
        return 3 if out.get("could_not_read") else 0        # 3: something could not be looked at
    return _run(work)
