"""posts.py - the Post, the batch file, the drip schedule, and the checks before review.

A batch is one reviewable JSON file under the brand's Output/batches/. Nothing here talks to a
network. Writing the copy is a separate creative step; this module validates, schedules and saves.

    draft -> lint_pass -> approved -> scheduled | posted | exported
                       \\-> rejected | regen_queued | blocked

Rules of the state machine:
  * lint() never changes a status. It only fills lint_errors / lint_warnings.
  * check_batch() sets draft (has errors) or lint_pass (clean), and leaves decided posts alone.
  * approval happens in the review page; sending happens in posting/, never here.

THE DRIP (why the schedule looks the way it does)
A topic gets a different post per platform. Those posts must NOT all go out the same day: each
topic occupies ONE platform per day and rotates, so a brand's feeds read as a series rather than
the same thing shouted everywhere at once. `assign_drip_slots` builds that rotation as a Latin
square per identity, and `assert_drip` is the hard guard that refuses a batch that breaks it.
"""
from __future__ import annotations

import dataclasses
import json
import os
import re
import tempfile
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from smf.studio.lint import Finding, Rules, lint_caption, says, straight_quotes
from smf.studio.links import untagged
from smf.brands import replace_patiently

ALLOWED_STATUSES = frozenset({"draft", "lint_pass", "approved", "rejected", "regen_queued", "blocked",
                              "scheduled", "posted", "exported"})
DECIDED = frozenset({"approved", "rejected", "regen_queued", "blocked", "scheduled", "posted", "exported"})
NOT_GOING_OUT = frozenset({"rejected", "regen_queued", "blocked"})      # as it stands, so its day is free for another post
MEDIA_REQUIRED = frozenset({"instagram", "tiktok", "youtube", "pinterest"})
X_MAX_MEDIA = 4
SLOT_STAGGER_MIN = 4
SLOT_MAX_SPAN_MIN = 49
FUTURE_SLOT_BUFFER_MIN = 30


class DripError(Exception):
    """The schedule repeats a subject in a way the brand's audience would notice."""


@dataclass
class Post:
    id: str
    brand: str                  # brand id. Required. A post without a brand cannot exist.
    identity: str               # one of THAT brand's identities
    platform: str
    text: str
    media_paths: list = field(default_factory=list)      # files relative to the brand folder, or absolute
    proof_ids: list = field(default_factory=list)
    pillar: str = ""
    topic_id: str = ""
    source_ref: str = ""        # where in the brand's own material its topic comes from, as the topic says it
    shape: str = ""
    lane: str = "evergreen"     # evergreen (dripped) | news (same or next day) | opinion
    drip_day: int = -1
    scheduled_time_local: str = ""      # "YYYY-MM-DD HH:MM" in the brand's timezone
    scheduled_time_iso: str = ""        # UTC ISO8601
    status: str = "draft"
    lint_errors: list = field(default_factory=list)
    lint_warnings: list = field(default_factory=list)
    sourcing: str = "unverified"        # passed | unverified | blocked  (never "passed" by default)
    feedback: str = ""
    approved_at: str = ""
    approved_text_sha: str = ""         # what exactly was approved; an edit after approval voids it
    approved_for: str = ""              # whose account, which network and format the yes was for (see goes_out_as)
    rev: int = 0
    # per-network extras
    thread: list = field(default_factory=list)   # X: the tweets after `text`
    alt_text: str = ""
    media_type: str = ""        # "reel" | "story" for Instagram/Facebook video
    link: str = ""
    first_comment: str = ""
    # A long YouTube video with its own title: title, tags, category, privacy, made_for_kids. `text` is then the
    # description, and `media_paths` is the video, then its thumbnail. Empty for every other post.
    youtube: dict = field(default_factory=dict)
    # what the fact check found, and what it looked at (see settle_sourcing)
    facts_check: dict = field(default_factory=dict)
    chosen_day: bool = False    # a person gave this one post its day, so planning the batch again leaves it there
    # filled by posting/
    provider_post_id: str = ""

    def lint(self, rules):
        findings = _lint_words(self.text, self.platform, rules)
        if self.thread:
            if self.platform != "twitter":
                findings.append(Finding("ERROR", "thread-platform", "A thread only works on X, not %s." % self.platform,
                                        self.thread[0][:60]))
            for i, seg in enumerate(self.thread, start=2):
                for f in _lint_words(seg, self.platform, rules):
                    findings.append(Finding(f.severity, f.rule, "[tweet %d] %s" % (i, f.detail), f.excerpt))
        # The first comment and the alt text publish with the post, so the brand's rules apply to
        # them too. Their own length limits are set per network and are not the caption's, so the
        # character count is the one check that is not carried across.
        for label, words in (("first comment", self.first_comment), ("alt text", self.alt_text),
                             ("video title", self.youtube.get("title")), ("tags", _tag_words(self))):
            for f in lint_caption(untagged(words), self.platform, rules):
                if f.rule != "char-limit":
                    findings.append(Finding(f.severity, f.rule, "[%s] %s" % (label, f.detail), f.excerpt))
        comment = self.first_comment or ""
        problem = first_comment_problem(self.platform, comment, self.media_type) if comment.strip() else ""
        if problem and self.platform not in FIRST_COMMENT_MAX and rules.by_hand:
            findings.append(Finding("WARN", SERVICE_ONLY, "Nothing adds this first comment for you: put it up yourself, right after "
                                    "the post."))
        elif problem:
            findings.append(Finding("ERROR", "first-comment" if self.platform in FIRST_COMMENT_MAX else SERVICE_ONLY,
                                    "%s. Change the first comment or take it out." % (problem[:1].upper() + problem[1:])))
        findings += claim_findings(self, rules)
        if rules.to_read:
            findings.append(Finding("WARN", "read-yourself", "Not checked: the Factory cannot tell whether a post keeps to %s. Read "
                                    "it with that in mind: %s" % ("this rule" if len(rules.to_read) == 1 else "these rules",
                                                                  " ".join('"%s"' % r for r in rules.to_read))))
        findings += youtube_findings(self)
        self.lint_errors = [str(f) for f in findings if f.severity == "ERROR"]
        self.lint_warnings = [str(f) for f in findings if f.severity == "WARN"]
        return findings


def _lint_words(words, platform, rules):
    """The brand's rules read what the person wrote. Only the length counts the Factory's link tags as well."""
    return [f for f in lint_caption(untagged(words), platform, rules) if f.rule != "char-limit"] \
        + [f for f in lint_caption(words, platform, rules) if f.rule == "char-limit"]


_POST_FIELDS = frozenset(f.name for f in dataclasses.fields(Post))


# ----------------------------------------------------------------------------- a post as it is first made
# Where the scheduling service can add a first comment, and the longest one it takes there (its public help pages, read
# Dec 23, 2026). Never on a story. It has none for the other networks.
FIRST_COMMENT_MAX = {"facebook": 8000, "instagram": 2200, "linkedin": 1250, "tiktok": 150, "youtube": 10000}
# The check's name for a first comment the service cannot add but a person can. Export, for posting by hand, lets it by.
SERVICE_ONLY = "first-comment-service"
# New versions of posts that are already booked wait here for a yes, one file for each batch (posting/first_comment.py).
# A folder of its own, so nothing that reads the brand's batches counts, exports or sends them as posts.
NEW_VERSIONS = "first-comments"


def first_comment_problem(platform, words, media_type=""):
    """Why the scheduling service would not put this first comment on such a post, or ""."""
    if platform not in FIRST_COMMENT_MAX:
        return "the scheduling service cannot add a first comment on %s. It can on: %s" % (
            platform, ", ".join(sorted(FIRST_COMMENT_MAX)))
    if media_type == "story":
        return "a story takes no first comment"
    if len(words) > FIRST_COMMENT_MAX[platform]:
        return "the first comment is %d characters, and %s allows %d" % (len(words), platform, FIRST_COMMENT_MAX[platform])
    return ""


def standing_comment(brand, platform, media_type=""):
    """The first comment this brand puts on every new post there, or "" (none saved, or a format that takes none)."""
    words = (((brand.data.get("accounts") or {}).get("first_comments") or {}).get(platform) or "").strip()
    return "" if first_comment_problem(platform, words, media_type) else words


def new_post(brand, **fields):
    """A post as it is first made, with what the brand adds to every new one. Every tool that makes posts starts here,
    and only here: a post that exists is never filled in later. A field that was given wins, an empty one included."""
    if fields.get("first_comment") is None:
        fields["first_comment"] = standing_comment(brand, fields["platform"], fields.get("media_type") or "")
    return Post(brand=brand.id, **fields)


# ----------------------------------------------------------------------------- batch files
def save_batch(posts, path, meta=None):
    """Atomic write. Every post must belong to the same brand as the batch."""
    brands_in = {p.brand for p in posts}
    if len(brands_in) > 1:
        raise ValueError("a batch holds one brand's posts; this one mixes: %s" % ", ".join(sorted(brands_in)))
    for p in posts:
        if p.status not in ALLOWED_STATUSES:
            raise ValueError("post %s has an unknown status '%s'" % (p.id, p.status))
    payload = {"meta": dict(meta or {}), "posts": [asdict(p) for p in posts]}
    if brands_in:
        payload["meta"]["brand"] = next(iter(brands_in))
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=folder)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
        f.write("\n")
    replace_patiently(tmp, path)
    return path


def load_batch(path, brand_id):
    """Load a batch for ONE named brand. A batch that belongs to another brand is refused."""
    with open(path, "r", encoding="utf-8-sig") as f:
        data = json.load(f)
    meta = data.get("meta", {})
    posts = []
    for raw in data.get("posts", []):
        known = {k: v for k, v in raw.items() if k in _POST_FIELDS}     # tolerate older/newer files
        posts.append(Post(**known))
    owners = {p.brand for p in posts} | ({meta["brand"]} if meta.get("brand") else set())
    if owners - {brand_id}:
        raise ValueError("this batch belongs to %s, not to %s. Nothing was loaded."
                         % (", ".join(sorted(owners - {brand_id})), brand_id))
    return posts, meta


# ----------------------------------------------------------------------------- checks before review
def media_findings(post):
    if post.media_paths:
        from smf.studio.review.store import MEDIA_KINDS     # late: the store builds on this module
        kinds = [MEDIA_KINDS.get(os.path.splitext(str(m))[1].lower()) for m in post.media_paths]
        if post.platform == "youtube" and "video" not in kinds:
            return ["[ERROR] media-kind: YouTube takes a video, and this post has none."]
        if post.platform == "twitter" and len(kinds) > X_MAX_MEDIA:
            return ["[ERROR] media-count: X takes at most %d pictures or videos on one post, and this one has %d."
                    % (X_MAX_MEDIA, len(kinds))]
        return []
    if post.platform in MEDIA_REQUIRED:
        return ["[ERROR] media-required: %s needs an image or a video; text alone is not a valid post there."
                % post.platform]
    if post.platform == "twitter":
        return [] if post.thread else ["[WARN] media-recommended: a single post on X does better with a visual. "
                                       "Only a thread should be text alone."]
    return ["[WARN] media-recommended: no image or video attached. A carousel usually beats a single image."]


def outside_findings(brand, post):
    """The files on a post that are not the brand's own to use, as the review page says it."""
    from smf.studio.review.store import media_problem, resolve_media        # late: the store builds on this module
    return [media_problem(brand, raw, "outside") for raw in post.media_paths if resolve_media(brand, raw)[1] == "outside"]


# ----------------------------------------------------------------------------- what was checked
SOURCING_RANK = {"passed": 0, "unverified": 1, "blocked": 2}
WORDS_CHANGED_NOTE = ("[WARN] facts-stale: the words changed after the facts were checked, so this post is "
                      "unverified again. Check the new words before it goes out.")
PICTURES_CHANGED_NOTE = ("[WARN] facts-stale: the pictures changed after the words on them were checked, so this "
                         "post is unverified again. Attach them again to check them.")


def _tag_words(post):
    return ", ".join(str(t) for t in post.youtube.get("tags") or [])


YOUTUBE_TITLE_MAX = 100
YOUTUBE_PRIVACY = ("private", "unlisted", "public")


def youtube_findings(post):
    """What YouTube itself would refuse, or quietly change, on a post that carries its own title. Checked with
    the words, so every road to a send meets it. Nothing for any other post."""
    if not post.youtube:
        return []
    from smf.youtube.describe import CATEGORIES, tag_problems     # late: describe builds on the checks in this package
    y, wrong = post.youtube, []
    title = str(y.get("title") or "").strip()
    if post.platform != "youtube":
        wrong.append("Only a YouTube post can carry a video title, not one for %s." % post.platform)
    if not title:
        wrong.append("The video has no title.")
    if len(title) > YOUTUBE_TITLE_MAX:
        wrong.append("The title is %d characters. YouTube allows %d." % (len(title), YOUTUBE_TITLE_MAX))
    if re.search(r"[<>]", title + (post.text or "")):
        wrong.append("YouTube does not accept < or > in a title or a description.")
    if y.get("privacy") not in YOUTUBE_PRIVACY:
        wrong.append("Who can see the video has to be one of: %s." % ", ".join(YOUTUBE_PRIVACY))
    if not isinstance(y.get("made_for_kids"), bool):
        wrong.append("Nobody has answered whether the video is made for kids. YouTube requires an answer.")
    if y.get("category") and y["category"] not in CATEGORIES:
        wrong.append("'%s' is not one of YouTube's categories." % y["category"])
    if len(post.media_paths) not in (1, 2):
        wrong.append("A video goes out as the video file and, at most, one thumbnail.")
    return [Finding("ERROR", "youtube", w, "") for w in wrong + tag_problems(y.get("tags"))]


def publishable_parts(post):
    """(what it is, the words) for every part of a post that publishes, in posting order. The
    labels are what a person calls these things, so a check can say where it found something.
    The Factory's own link tags are left out: a post id in an address is not a claim or a figure."""
    parts = [("the caption", post.text or "")]
    parts += [("tweet %d" % i, seg) for i, seg in enumerate(post.thread or [], start=2)]
    parts += [("the first comment", post.first_comment or ""), ("the alt text", post.alt_text or "")]
    parts += [("the video title", post.youtube.get("title") or ""), ("the tags", _tag_words(post))]
    return [(label, untagged(str(text))) for label, text in parts if str(text).strip()]


def publishable_text(post):
    """Every word this post would publish, in posting order: the caption, each tweet of a thread,
    the first comment and the alt text. One check reads them together, so a claim cannot hide in
    a field nobody thought to check."""
    return "\n\n".join(text for _label, text in publishable_parts(post))


def publishable_sha(post):
    """A fingerprint of exactly the words a fact check would read, so a later edit is noticed."""
    import hashlib
    return hashlib.sha256(publishable_text(post).encode("utf-8")).hexdigest()


def link_words(post):
    """The readable words in a post's link. A link here has no separate label: what a reader sees
    is the address, so its words are read for claims written in words ("/best-bakery-in-town").
    Its digits are left alone, because a date or an id in an address is not a claim."""
    return re.sub(r"[^A-Za-z]+", " ", re.sub(r"^[A-Za-z]+://", "", untagged(post.link))).strip()


def claim_findings(post, rules):
    """The brand's claim rules for a post, the same ones a clip goes through: a claim its field may
    never publish stops it, and words that need the disclaimer stop it until the post carries it.
    The disclaimer counts in the caption, the thread or the first comment, not in the alt text."""
    from smf.video import gate                      # late: gate builds on lint
    text = straight_quotes(publishable_text(post))
    low = " ".join(text.lower().split())             # a line break hides no line that needs the disclaimer
    out, needs = [], [t for t in rules.hold_terms if t and says(t, low)]
    for status, why, pattern in gate.pack_patterns(rules.claim_pack, rules.doses_with_disclaimer):
        m = re.search(pattern, text, re.IGNORECASE)
        if m and status == gate.DROP:
            out.append(Finding("ERROR", "never-publish", "This reads as %s, which a brand in this field never publishes."
                               % why, m.group(0).strip()))
        elif m:
            needs.append(m.group(0).strip())
            out.append(Finding("WARN", "needs-sign-off", "This reads as %s. It needs the brand's disclaimer and a named "
                               "sign-off before it ships." % why, m.group(0).strip()))

    def flat(words):
        return " ".join(re.findall(r"\w+", words.lower()))

    seen = flat(" ".join([post.text or "", *(post.thread or []), post.first_comment or ""]))
    if needs and not (rules.disclaimer and flat(rules.disclaimer) in seen):
        out.append(Finding("ERROR", "disclaimer-missing",
                           "These words need the brand's disclaimer in the post, word for word: \"%s\"" % rules.disclaimer
                           if rules.disclaimer else "These words need a disclaimer, and this brand has not set one yet. Add it "
                           "to the brand's settings, or take the words out.", needs[0]))
    return out


def settle_sourcing(post):
    """Set `sourcing` from everything that has been checked, and return the notes worth showing.

    Two things carry claims: the words, and the words drawn inside the pictures. Each is checked
    by the step that produces it and the answer is kept in `facts_check`; this puts them together.
    The strictest answer wins, because a post is only as checked as its least checked part, and a
    change to either since it was checked takes the post back to unverified."""
    check = dict(post.facts_check or {})
    notes = []
    words = check.get("words") or post.sourcing or "unverified"
    if check.get("words_sha") and check["words_sha"] != publishable_sha(post):
        notes.append(WORDS_CHANGED_NOTE)
        words = "blocked" if words == "blocked" else "unverified"
    pictures = check.get("pictures") or "passed"
    if check.get("media") is not None and not set(post.media_paths) <= set(check["media"]):    # order and fewer are fine
        notes.append(PICTURES_CHANGED_NOTE)
        pictures = "unverified"
    notes.extend("[WARN] picture-facts: " + n for n in check.get("picture_notes") or [])
    post.sourcing = max((words, pictures), key=lambda s: SOURCING_RANK.get(s, 1))
    return notes


def check_batch(posts, brand):
    """Lint every undecided post against THIS brand's rules and set draft / lint_pass."""
    rules = Rules.for_brand(brand)
    clean = dirty = 0
    for p in posts:
        if p.brand != brand.id:
            raise ValueError("post %s belongs to %s, not %s" % (p.id, p.brand, brand.id))
        brand.identity(p.identity)                       # unknown identity = error, never a guess
        if p.status in DECIDED:
            continue
        p.lint(rules)
        for finding in list(media_findings(p)) + outside_findings(brand, p) + settle_sourcing(p):
            (p.lint_errors if finding.startswith("[ERROR]") else p.lint_warnings).append(finding)
        p.status = "draft" if p.lint_errors else "lint_pass"
        dirty += 1 if p.lint_errors else 0
        clean += 0 if p.lint_errors else 1
    return {"total": len(posts), "clean": clean, "blocked": dirty}


def future_time_problem(post, buffer_minutes=FUTURE_SLOT_BUFFER_MIN, now=None):
    if not post.scheduled_time_iso:
        return "it has no scheduled time"
    try:
        when = datetime.fromisoformat(post.scheduled_time_iso.replace("Z", "+00:00"))
    except ValueError:
        return "its scheduled time is not a valid date"
    now = now or datetime.now(tz=timezone.utc)
    if when <= now:
        return "its scheduled time is in the past"
    if when <= now + timedelta(minutes=buffer_minutes):
        return "its scheduled time is less than %d minutes away" % buffer_minutes
    return None


# ----------------------------------------------------------------------------- time of day
def _local_to_utc_iso(date_str, hhmm, tz):
    dt = datetime.strptime("%s %s" % (date_str, hhmm), "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(tz))
    return dt.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")


def _minute_that_exists(date_str, m, tz):
    """The minute of the day the brand's clock shows then: 02:30 is 03:30 on the night the clocks go forward."""
    iso = _local_to_utc_iso(date_str, "%02d:%02d" % (m // 60, m % 60), tz)
    real = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(ZoneInfo(tz))
    return real.hour * 60 + real.minute


def _assign_one_day(posts, date_str, windows, tz, busy):
    """Spread one day's posts over the brand's posting windows. One account never lands twice in
    the same window while windows are free, each account's first post starts in a different
    window so the whole day is used, and posts sharing a window are staggered by a few minutes.
    `busy` is the (identity, platform, minute of the day) already held that day: a post that would land on one takes
    the nearest free window, or a few minutes later when they are all held."""
    mins = sorted(_minute_that_exists(date_str, int(w[:2]) * 60 + int(w[3:]), tz) for w in windows)
    if not mins or not posts:
        return
    groups = defaultdict(list)
    for p in posts:
        groups[(p.platform, p.identity)].append(p)
    buckets = defaultdict(list)
    for g, key in enumerate(sorted(groups)):
        for i, p in enumerate(groups[key]):
            buckets[(g + i) % len(mins)].append(p)
    for wi, bucket in buckets.items():
        step = SLOT_STAGGER_MIN
        if len(bucket) > 1 and (len(bucket) - 1) * step > SLOT_MAX_SPAN_MIN:
            step = max(1, SLOT_MAX_SPAN_MIN // (len(bucket) - 1))
        first = min(mins[wi], 24 * 60 - 1 - (len(bucket) - 1) * step)       # a late window never runs past midnight
        for j, p in enumerate(bucket):
            m = _minute_that_exists(date_str, first + j * step, tz)
            if (p.identity, p.platform, m) in busy:
                spare = [_minute_that_exists(date_str, t, tz) for t in range(m % SLOT_STAGGER_MIN, 24 * 60, SLOT_STAGGER_MIN)]
                m = min((t for t in mins + spare if (p.identity, p.platform, t) not in busy),
                        key=lambda t: (t not in mins, abs(t - m), -t))
            busy.add((p.identity, p.platform, m))
            hhmm = "%02d:%02d" % (m // 60, m % 60)
            p.scheduled_time_local = "%s %s" % (date_str, hhmm)
            p.scheduled_time_iso = _local_to_utc_iso(date_str, hhmm, tz)


# ----------------------------------------------------------------------------- the drip
def today_for(brand):
    """Today's date where the brand is, which may not be this computer's."""
    return datetime.now(ZoneInfo(brand.timezone)).date()


def assign_drip_slots(posts, brand, start_date=None, days=None, topic_order=None, taken=(), busy=()):
    """Give every post a day and a time. Mutates posts. Deterministic.

    For a topic at offset o (its position among that identity's topics) on platform j of that
    identity's rotation, the ideal day is (j - o) mod n: a Latin square, so two topics never
    share a (platform, day) and a topic never appears on two platforms the same day.
    A collision (more topics than platforms, or a partial platform set) moves to the next free day.
    lane="news" skips the drip and goes out on day 0. start_date defaults to TOMORROW for the brand.
    `taken` is posts that hold their account's whole day, as (identity, platform, topic id or "", "YYYY-MM-DD HH:MM"):
    the drip goes around them. `busy` is times nothing else may land on, as (identity, platform, "YYYY-MM-DD HH:MM").
    """
    if not posts:
        return {"calendar": {}, "span_days": 0, "overflow": []}
    if start_date is None:
        start_date = (today_for(brand) + timedelta(days=1)).strftime("%Y-%m-%d")
    start = datetime.strptime(start_date, "%Y-%m-%d")

    for p in posts:
        if p.brand != brand.id:
            raise ValueError("post %s belongs to %s, not %s" % (p.id, p.brand, brand.id))
        if (p.lane or "evergreen") == "news":
            p.drip_day = 0

    by_identity = defaultdict(list)
    for p in posts:
        if (p.lane or "evergreen") != "news":
            by_identity[p.identity].append(p)

    taken_topic_day = set()              # one topic, one ACCOUNT per day, across all of the brand's identities
    for identity, iposts in sorted(by_identity.items()):
        rotation = brand.platforms_for(identity)
        for p in iposts:
            if p.platform not in rotation:
                raise ValueError("%s does not post on %s as '%s' (it has: %s). Link the account or drop the post."
                                 % (brand.name, p.platform, identity, ", ".join(rotation)))
        n = len(rotation)
        seen = []
        for p in iposts:
            if p.topic_id not in seen:
                seen.append(p.topic_id)
        order = [t for t in (topic_order or seen) if t in seen] + [t for t in seen if t not in (topic_order or seen)]
        taken_platform_day = set()       # one account, one evergreen post per day
        for offset, tid in enumerate(order):
            tposts = sorted((p for p in iposts if p.topic_id == tid), key=lambda p: rotation.index(p.platform))
            for p in tposts:
                day = (rotation.index(p.platform) - offset) % n
                while (p.platform, day) in taken_platform_day or (tid, day) in taken_topic_day:
                    day += 1
                taken_platform_day.add((p.platform, day))
                taken_topic_day.add((tid, day))
                p.drip_day = day

    # The rotation can leave day 0 empty (every topic's first platform may sit later in its
    # identity's rotation). Shifting every dripped post by the same amount keeps every rule and
    # means the first post goes out on the start date, not a day or two after it.
    dripped = [p for p in posts if (p.lane or "evergreen") != "news" and p.drip_day >= 0]
    if dripped:
        shift = min(p.drip_day for p in dripped)
        for p in dripped:
            p.drip_day -= shift

    held_days, held_minutes = set(), defaultdict(set)
    for identity, platform, when in list(busy) + [(i, pf, when) for i, pf, _topic, when in taken]:
        held_minutes[when[:10]].add((identity, platform, int(when[11:13]) * 60 + int(when[14:16])))
    for identity, platform, topic, when in taken:
        day = (datetime.strptime(when[:10], "%Y-%m-%d") - start).days
        held_days.update({("account", identity, platform, day)} | ({("topic", topic, day)} if topic else set()))

    def wants(p):
        return {("account", p.identity, p.platform, p.drip_day), ("topic", p.topic_id, p.drip_day)}

    for p in sorted(dripped, key=lambda p: p.drip_day):
        while wants(p) & held_days:
            p.drip_day += 1
        held_days |= wants(p)

    by_day = defaultdict(list)
    for p in posts:
        by_day[max(0, p.drip_day)].append(p)
    calendar, overflow = {}, []
    for d, dposts in sorted(by_day.items()):
        date_str = (start + timedelta(days=d)).strftime("%Y-%m-%d")
        _assign_one_day(dposts, date_str, brand.posting_windows, brand.timezone, held_minutes[date_str])
        calendar[date_str] = [{"id": p.id, "identity": p.identity, "platform": p.platform,
                               "topic_id": p.topic_id, "lane": p.lane, "time": p.scheduled_time_local[-5:]}
                              for p in sorted(dposts, key=lambda p: p.scheduled_time_local)]
        if days is not None and d >= days:
            overflow.extend(p.id for p in dposts)
    return {"calendar": calendar, "span_days": (max(by_day) + 1) if by_day else 0, "overflow": overflow}


def assert_drip(posts):
    """The hard guard. Raises DripError when, within one brand, the same topic is scheduled on two
    accounts on the same day, or on the same account two days running. News is exempt."""
    by_topic_day = defaultdict(list)
    by_account_topic = defaultdict(list)
    for p in posts:
        if (p.lane or "evergreen") == "news" or not p.topic_id or not p.scheduled_time_local:
            continue
        day = p.scheduled_time_local[:10]
        by_topic_day[(p.brand, p.topic_id, day)].append(p)
        by_account_topic[(p.brand, p.identity, p.platform, p.topic_id)].append(day)
    problems = []
    for (_b, topic, day), group in by_topic_day.items():
        if len(group) > 1:
            where = ", ".join("%s/%s" % (p.identity, p.platform) for p in group)
            problems.append("'%s' is scheduled on %s all on %s" % (topic, where, day))
    for (_b, identity, platform, topic), days_list in by_account_topic.items():
        ds = sorted(datetime.strptime(d, "%Y-%m-%d") for d in set(days_list))
        for a, b in zip(ds, ds[1:]):
            if (b - a).days == 1:
                problems.append("'%s' runs on %s/%s two days in a row (%s, %s)"
                                % (topic, identity, platform, a.strftime("%Y-%m-%d"), b.strftime("%Y-%m-%d")))
    if problems:
        raise DripError("The schedule repeats itself:\n  - " + "\n  - ".join(problems))
    return True


# ----------------------------------------------------------------------------- approval
HASH_CHUNK_BYTES = 1024 * 1024
SETTLED_SECONDS = 3                     # a file changed more recently than this is read again every time
UNREADABLE = "unreadable"               # stands in for a file that is missing, outside the brand, or not media
_DIGESTS = {}                           # (real path, size, time last changed) -> sha256, for files that have settled

# Why an approval stopped counting, as the end of a sentence that starts "This post ..." or "it ...".
APPROVAL_VOID_WORDS = {
    "changed": "was changed after it was approved, so that approval no longer counts. Approve the new version",
    "media-changed": "has a picture or video that changed after you approved it, so that approval no longer "
                     "counts. Look at it on the review page and approve it again",
    "media-unchecked": "was approved before the Factory started checking what is inside a picture or video and "
                       "not just its name. Nothing is wrong with it: look at it on the review page and approve "
                       "it once more",
}


def file_sha256(path):
    """The sha256 of a file's bytes, read a piece at a time so a large video never has to fit in
    memory. A file that has not changed for a few seconds is remembered by its size and the time
    it was last changed, so a page full of videos is not read again for every click. A file that
    only just changed is never remembered: on some disks two saves in the same moment carry the
    same time, and the second one must not be mistaken for the first."""
    import hashlib
    import time
    before = os.stat(path)
    key = (path, before.st_size, before.st_mtime_ns)
    if key in _DIGESTS:
        return _DIGESTS[key]
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for piece in iter(lambda: f.read(HASH_CHUNK_BYTES), b""):
            digest.update(piece)
    after = os.stat(path)
    settled = time.time() - before.st_mtime > SETTLED_SECONDS
    if settled and (after.st_size, after.st_mtime_ns) == key[1:]:
        if len(_DIGESTS) > 4096:
            _DIGESTS.clear()
        _DIGESTS[key] = digest.hexdigest()
    return digest.hexdigest()


def media_digests(post):
    """One fingerprint per attached file, in posting order: the sha256 of the bytes the review
    page shows and a send or an export would use. The file is found the same way they find it
    (`review.store.resolve_media`, inside the post's own brand folder), so they cannot disagree
    about which file is meant. A file that cannot be used gets UNREADABLE, never an error."""
    if not post.media_paths:
        return []
    from smf import brands
    from smf.studio.review.store import resolve_media
    plain_id = isinstance(post.brand, str) and post.brand not in ("", ".", "..") \
        and os.path.basename(post.brand) == post.brand
    owner = brands.Brand(post.brand, os.path.join(brands.CLIENT_DIR, post.brand), {}) if plain_id else None
    out = []
    for raw in post.media_paths:
        real, problem = resolve_media(owner, raw) if owner else (None, "outside")
        try:
            out.append(UNREADABLE if problem else file_sha256(real))
        except OSError:
            out.append(UNREADABLE)
    return out


def _shown_sha(post):
    """The words, and the media by NAME. Until media contents were covered this was the whole
    fingerprint, which is how an approval from before that change is recognised."""
    import hashlib
    shown = {"text": post.text, "thread": list(post.thread), "media": list(post.media_paths),
             "first_comment": post.first_comment, "alt_text": post.alt_text, "link": post.link}
    if post.youtube:                                 # only then, so every earlier approval keeps its fingerprint
        shown["youtube"] = post.youtube
    return hashlib.sha256(json.dumps(shown, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def approval_sha(post, digests=None):
    """A fingerprint of everything a reader would see: the words (every tweet of a thread, the
    first comment, the alt text, the link) and the media, in posting order. The media counts by
    what is IN each file, not by its name: a picture remade under the same name is a different
    picture. Approving stores it in `approved_text_sha`; a different value later means the post
    changed after it was approved.
    This is the ONE definition. Review, export and posting all call it, so they cannot disagree.

    It has two halves joined by a dot: what the post says, then what its files contain. A post
    with no media has only the first half. `digests` is `media_digests(post)` when the caller
    already has it (a send keeps it, to check the very bytes it uploads)."""
    import hashlib
    shown = _shown_sha(post)
    if not post.media_paths:
        return shown
    digests = media_digests(post) if digests is None else list(digests)
    return shown + "." + hashlib.sha256(json.dumps(digests).encode("utf-8")).hexdigest()


def goes_out_as(post):
    """Whose account, which network and which format. Approving stores it in `approved_for`, beside the fingerprint
    and not in it, so an approval from before it was kept still counts."""
    return "|".join((post.identity, post.platform, post.media_type or ""))


def approval_state(post, digests=None):
    """Where a post's approval stands: "current", "none" (never approved), or why it stopped
    counting: "changed" (the words, which files, or where it goes), "media-changed" (what is inside a
    file), or "media-unchecked" (approved before file contents were part of the fingerprint)."""
    stamped = post.approved_text_sha
    if not (post.approved_at and stamped):
        return "none"
    shown, _dot, contents = stamped.partition(".")
    if shown != _shown_sha(post) or (post.approved_for and post.approved_for != goes_out_as(post)):
        return "changed"
    if not post.media_paths:
        return "current" if not contents else "changed"
    if not contents:
        return "media-unchecked"
    return "current" if stamped == approval_sha(post, digests) else "media-changed"


def approval_is_current(post, digests=None):
    """True only when a person approved exactly what the post says and shows now."""
    return approval_state(post, digests) == "current"
