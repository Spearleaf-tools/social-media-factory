"""score.py - how did the last videos do against this brand's OWN normal. Works offline.

    scored(brand, rows, joined)     called by results.summary with the rows it counts; saves nothing

THE RULES, in the order they are applied
  * A VIDEO is a post whose one attached file is a video, in the Factory's own batch. Photos,
    carousels, words-only posts and stories are never scored.
  * SETTLED: the post had been up at least SETTLED_AFTER when its numbers were taken, and it has a
    view count. Zero views next to any other number above zero is a network that did not report
    views, so it counts as missing, never as zero.
  * A CHANNEL is one identity on one platform. YouTube Shorts and long videos are two channels.
  * THE USUAL for a channel is the MIDDLE view count (the median) of all its settled video posts, so
    one runaway post does not make every other one look bad. It needs MIN_POSTS posts. With fewer,
    or when the middle one has zero views, the channel has no usual and nothing on it is scored.
  * A post's score is its views divided by its channel's usual. A video's score is the plain average
    of its platforms' scores; two posts on one platform are averaged first, so neither counts double.
  * ONE CLIP COUNTS ONCE, on however many platforms. Two posts are the same clip when their files
    were approved with the same contents, or are versions of one clip by name (rye.mp4,
    rye__warm.mp4 and rye__fast.mp4, as the shorts planner reads them). Nothing is matched on similar words.
  * A video post with no batch post behind it (put up outside the Factory) helps set the usual, but
    is never scored: nobody can tell from here whether two of those are the same clip.
  * Fewer than MIN_VIDEOS judged videos and no score is shown at all, only the count.
"""
from __future__ import annotations

import math
import os
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import timedelta
from statistics import mean, median

from smf.posting import hand_posted as H
from smf.posting import results as R
from smf.posting.shorts import VERSION_MARK, VIDEO_EXTENSIONS
from smf.studio import posts as P

LAST_VIDEOS = 10
MIN_VIDEOS = 5
MIN_POSTS = 5
STANDOUT = 5.0
SETTLED_AFTER = timedelta(days=7)
# Links that can only be a video, for posts the Factory has no file for.
VIDEO_LINK = {"instagram": r"instagram\.com/(?:[^/]+/)?reels?/",
              "facebook": r"facebook\.com/(?:reel/|watch|.+/videos/)|fb\.watch/",
              "youtube": r"youtube\.com/shorts/", "tiktok": r"tiktok\.com/.+/video/"}


def _views(row):
    """The view count, or None when nobody gave a real one."""
    if not R._has_views(row):
        return None
    v = R._number(row, "views")
    return None if v == 0 and any(R._number(row, n) > 0 for n in R.NUMBERS) else v


def _settled(row):
    age = R._age_when_measured(row)
    return age is not None and age >= SETTLED_AFTER


def _batch_posts(brand):
    out = {}
    for path in R.batch_files(brand):
        try:
            posts, _meta = P.load_batch(path, brand.id)
        except (ValueError, OSError):
            continue                                    # another brand's file, or not a batch: never ours
        out.update({(os.path.basename(path), p.id): p for p in posts})
    return out


def refs(brand, rows, joined):
    """For each row, the (batch, post id) it came from, or None. A post claimed by two rows belongs to neither."""
    by_id, _by_words = R._sends_for_linking(brand)
    found = []
    for r in rows:
        if r.get("source") == "typed":
            ref = (r.get("batch"), r.get("factory_post_id"))
        elif r.get("provider_post_id"):
            sent = by_id.get((str(r.get("provider_brand_id")), r.get("platform"), str(r["provider_post_id"]))) or {}
            ref = (sent.get("batch"), sent.get("post_id"))
        else:
            ref = joined.get((r.get("platform"), str(r.get("post_id"))))
        found.append(ref)
    claims = Counter(found)
    return [ref if claims[ref] == 1 else None for ref in found]


def _origins(brand, rows, joined):
    """[(row, the batch post it came from, or None)]."""
    posts = _batch_posts(brand)
    return [(r, posts.get(ref)) for r, ref in zip(rows, refs(brand, rows, joined))]


def _marks(post):
    """(what is in the file, (folder, clip name), is it a named version), or None when the post is not
    a single video."""
    if len(post.media_paths) != 1 or post.media_type == "story":
        return None
    stem, ext = os.path.splitext(str(post.media_paths[0]).replace("\\", "/"))
    contents = (post.approved_text_sha or "").partition(".")[2]      # what is IN the file, from the approval
    if ext.lower() not in VIDEO_EXTENSIONS or not contents:
        return None
    folder, _slash, name = unicodedata.normalize("NFC", stem).rpartition("/")
    clip, mark, _version = name.partition(VERSION_MARK)
    return contents, (folder, clip or name), bool(mark and clip)


def _clips(posts):
    """[[row, ...]]: one list per clip, from [(row, marks)]. Posts sharing any mark are one clip.
    A name counts only when some file is a named version of it: two files that merely share a name
    (final.mp4, saved over next week) are two clips."""
    versioned = {name for _row, (_contents, name, version) in posts if version}
    groups = []
    for row, (contents, clip_name, _version) in posts:
        marks = {contents} | ({clip_name} & versioned)
        same = [g for g in groups if g[1] & marks]
        groups = [g for g in groups if not g[1] & marks]
        groups.append(([r for g in same for r in g[0]] + [row], marks.union(*(g[1] for g in same))))
    return [g[0] for g in groups]


def _x(score):
    """Cut, never rounded up: 4.96 must not read as the 5.0 that would make it a standout,
    and a few views must not read as none."""
    if 0 < score < 0.1:
        return "<0.1x"
    return "%.1fx" % (math.floor(score * 10) / 10)


def _count(v):
    return format(v, ",.1f" if v % 1 else ",.0f")


def _video_score(posts, usual):
    by_platform = defaultdict(list)
    for r in posts:
        by_platform[r["platform"]].append(_views(r) / usual[r["channel"]])
    return mean(mean(scores) for scores in by_platform.values())


def scored(brand, rows, joined):
    """{"videos": [newest first], "standout", "weakest", "judged", "lines", ...}. `rows` is one row per
    post; `joined` says which fetched rows are posts recorded as put up by hand."""
    traced, usual_from, outside, unknown, too_new, no_views = [], defaultdict(list), 0, 0, 0, 0
    for row, post in _origins(brand, rows, joined):
        platform = row.get("platform")
        if post is not None and (post.platform, post.identity) == (platform, row.get("identity")):
            marks = _marks(post)
            if marks is None:
                continue
            kind = "long" if platform == "youtube" and post.media_type == "video" else ""
        elif re.search(VIDEO_LINK.get(platform, r"(?!)"), row.get("url") or ""):
            marks, kind = None, ""
        else:
            unknown += 1
            continue
        if _views(row) is None:
            no_views += 1
        elif not _settled(row):
            too_new += 1
        else:
            channel = (platform, row.get("identity"), kind)
            usual_from[channel].append(_views(row))
            if marks:
                traced.append((dict(row, channel=channel), marks))
            else:
                outside += 1
    usual = {c: median(v) for c, v in usual_from.items() if len(v) >= MIN_POSTS and median(v) > 0}

    videos = []
    for clip in _clips(traced):
        posts = sorted((r for r in clip if r["channel"] in usual), key=lambda r: r["published_at"])
        if posts:
            videos.append({"score": _video_score(posts, usual),
                           "published_at": posts[0]["published_at"],
                           "text_start": " ".join((posts[0].get("text") or "").split())[:60],
                           "posts": [{"channel": r["channel"], "views": _views(r), "usual": usual[r["channel"]],
                                      "typed": r.get("source") == "typed"} for r in posts]})
    videos.sort(key=lambda v: v["published_at"], reverse=True)
    judged, videos = len(videos), videos[:LAST_VIDEOS]
    standouts, weakest = [], None

    identities = defaultdict(set)
    for platform, identity, _kind in usual_from:
        identities[platform].add(identity)

    def name(channel):
        platform, identity, kind = channel
        return H._network(platform) + (" long videos" if kind else "") \
            + (" as '%s'" % identity if len(identities[platform]) > 1 else "")

    def shown(v):
        return "%s  %s  \"%s\"  (%s)" % (
            _x(v["score"]), v["published_at"][:10], v["text_start"],
            "; ".join("%s %s views%s, usual %s" % (name(p["channel"]), _count(p["views"]),
                                                   " typed in" if p["typed"] else "", _count(p["usual"]))
                      for p in v["posts"]))

    if judged < MIN_VIDEOS:
        videos = []
        lines = ["  Not enough yet to score your videos against your usual: %d of the %d videos needed can be judged."
                 % (judged, MIN_VIDEOS)]
    else:
        lines = ["  Your last %d videos against your own usual (1.0x is your usual, 2.0x is twice it):" % len(videos)]
        lines.extend("    " + shown(v) for v in videos)
        best, low = max(videos, key=lambda v: v["score"]), min(videos, key=lambda v: v["score"])
        standouts = sorted((v for v in videos if v["score"] >= STANDOUT), key=lambda v: -v["score"])
        for v in standouts:
            lines.append("  Standout, at least %d times your usual: \"%s\" at %s."
                         % (STANDOUT, v["text_start"], _x(v["score"])))
        if not standouts:
            lines.append("  No standout: none reached %d times your usual." % STANDOUT)
        if low["score"] < best["score"]:
            weakest = low
            lines.append("  Weakest: \"%s\" at %s." % (low["text_start"], _x(low["score"])))
        lines.append("  Usual means the middle view count of the videos on that account. A video on several platforms "
                     "counts once, with the average of its platforms' scores.")
    for channel, views in sorted(usual_from.items(), key=lambda kv: name(kv[0])):
        if channel not in usual:
            lines.append("  %s has no usual yet, so nothing on it is scored: %s." % (
                name(channel), "%d of the %d video posts needed" % (len(views), MIN_POSTS) if len(views) < MIN_POSTS
                else "its middle video post has no views"))
    if too_new:
        lines.append("  %s not scored: the numbers were taken less than %d days after going up."
                     % (R._plural(too_new, "video post was", "video posts were"), SETTLED_AFTER.days))
    if no_views:
        lines.append("  %s no view count, so left out of the scores."
                     % R._plural(no_views, "video post has", "video posts have"))
    if outside:
        lines.append("  %s set your usual but not scored: the Factory has no record of the video file, so it cannot "
                     "tell whether two of them are the same video."
                     % R._plural(outside, "video post helped", "video posts helped"))
    if unknown:
        lines.append("  %s left out: nothing saved here says whether %s."
                     % (R._plural(unknown, "post was", "posts were"),
                        "it is a video" if unknown == 1 else "they are videos"))
    if not (usual_from or too_new or no_views):
        lines = []                                      # a brand with no video posts hears nothing about video scores
    return {"videos": videos, "standouts": standouts, "weakest": weakest, "judged": judged, "needed": MIN_VIDEOS,
            "too_new": too_new, "no_views": no_views, "outside": outside, "unknown": unknown,
            "lines": lines}
