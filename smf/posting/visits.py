"""visits.py - which posts bring people to the brand's website, and which bring leads.

    from_export(brand, path)              read a CSV the person exported from their own analytics
    save_typed(brand, post_id, pairs)     the same for one post, from numbers the person says
    for_summary(brand, rows, joined, since)   what results.summary shows

The Factory never signs in to anybody's analytics: a person brings the numbers. Both savers are a preview
unless `confirm=True`.

MATCHING. A post's links carry its own tag (utm_content, see studio/links.py). A line counts for a post only
when its tag is exactly the one in a post that went out, and in no other. Every other line is listed and
nothing is saved from it.

TWO MEASURES, NEVER MIXED. A visit is somebody arriving. A lead is somebody the business can answer: a form,
a booking, a call. A column is only read as one of them when it is named so, or when the person says which it is.
A number nobody gave is unknown, never zero.

WHERE IT IS KEPT. Client/<brand>/_state/site-visits.jsonl, one line per post per save, lines only ever added.
Apart from the results archive, so the network's numbers and the scores never change. The newest visits and the
newest leads count, each on its own: a file with only leads does not remove the visits saved before it.
"""
from __future__ import annotations

import csv
import io
import os
import re
from collections import Counter, defaultdict

from smf.posting import hand_posted as H
from smf.posting import results as R
from smf.posting import score
from smf.posting import state as S
from smf.studio import posts as P
from smf.studio.links import tags_on, website

LOG = "site-visits.jsonl"
MEASURES = ("visits", "leads")
WENT_OUT = ("scheduled", "posted", "exported")
# Column names that can only mean this. Anything else ("users", "key events", "conversions") is the person's call.
NAMES = {"tag": ("utm content", "session manual ad content", "manual ad content"),
         "visits": ("visits", "sessions"), "leads": ("leads",)}
OPTION = {"tag": "--tag-column", "visits": "--visits-column", "leads": "--leads-column"}
NOTHING_SAVED = "Nothing was saved. Run this again with --confirm to save it."
SHOWN = 20


class VisitsError(H.HandPostedError):
    """Worded for the person. Nothing was saved."""


def _posts_out(brand):
    """[(batch file name, post)] for every post that was scheduled, went out or was saved to post by hand."""
    out = []
    for path in R.batch_files(brand):
        try:
            posts, _meta = P.load_batch(path, brand.id)
        except (ValueError, OSError):
            continue                                    # another brand's file, or not a batch: never ours
        out.extend((os.path.basename(path), p) for p in posts if p.status in WENT_OUT)
    return out


def read(brand):
    """({(batch, post id): the newest of each measure}, lines that could not be read)."""
    rows, bad = S.read_lines(os.path.join(brand.state_dir, LOG))
    out = {}
    for r in rows:
        if r.get("brand") != brand.id:
            continue
        key = (r.get("batch"), r.get("post_id"))
        out[key] = dict(r, metrics=dict((out.get(key) or {}).get("metrics") or {}, **(r.get("metrics") or {})))
    return out, bad


def _row(brand, batch, post, measures, source, now, marks):
    mark = marks.get((batch, post.id)) or {}
    return {"captured_at": H._z(now), "capture_date": H._z(now)[:10], "brand": brand.id, "batch": batch,
            "post_id": post.id, "identity": post.identity, "platform": post.platform, "metrics": measures,
            "source": source, "published_at": mark.get("published_at") or R.as_iso(post.scheduled_time_iso, brand.timezone),
            "text_start": " ".join((post.text or "").split())[:60]}


def _save(brand, rows, confirm, lines):
    """Say what is (or would be) saved for each row, and save it when confirmed."""
    before, _bad = read(brand)
    lines.append("%s for %s:" % ("Saved" if confirm else "This would save",
                                 R._plural(len(rows), "post", "posts")))
    for r in rows:
        old = (before.get((r["batch"], r["post_id"])) or {}).get("metrics") or {}
        lines.append("  %s  %s  \"%s\"  %s" % (r["post_id"], H._network(r["platform"]), r["text_start"],
                                               _said(r["metrics"], "not given")))
        for name, n in r["metrics"].items():
            if n < old.get(name, 0):
                lines.append("    It had %s before, so this is fewer. If this export starts later than the post did, export "
                             "again from the day the post went up." % _count(name, old[name]))
    if confirm:
        S.append_lines(os.path.join(brand.state_dir, LOG), rows, lock_path=os.path.join(brand.state_dir, "site-visits.lock"))
    else:
        lines.append(NOTHING_SAVED)
    return {"rows": rows, "saved": bool(confirm), "lines": lines}


def _count(name, n):
    return "%s %s" % (format(n, ","), name[:-1] if n == 1 else name)


def _said(metrics, missing="not known"):
    return ", ".join(_count(m, metrics[m]) if m in metrics else "%s %s" % (m, missing) for m in reversed(MEASURES))


def save_typed(brand, post_id, pairs, batch=None, confirm=False, now=None):
    batch_name, post = H._find_post(brand, post_id, batch)
    if post.status not in WENT_OUT:
        raise VisitsError("'%s' has not gone out yet, so it cannot have brought anybody. Nothing was saved." % post_id)
    row = _row(brand, batch_name, post, H.parse_measures(pairs, MEASURES), "typed", H._utc_now(now), H.read_marks(brand)[0])
    return _save(brand, [row], confirm, [])


# ----------------------------------------------------------------------------- the export
def _plain(name):
    return " ".join(re.findall(r"\w+", (name or "").lower().replace("_", " ")))


def _table(path):
    """(headings, [(line in the file, cells)]). Notes above the headings (lines starting with #) are skipped."""
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            text = f.read()
        kept = [n for n in text.splitlines() if n.strip() and not n.startswith("#")]
        between = max(",;\t", key=kept[0].count) if kept else ","
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=between)
        rows = [(reader.line_num, [c.strip() for c in cells]) for cells in reader if any(c.strip() for c in cells)]
    except (OSError, csv.Error, UnicodeDecodeError) as e:
        raise VisitsError("That file could not be read (%s). Export it as CSV and try again. Nothing was saved."
                          % type(e).__name__)
    while rows and rows[0][1][0].startswith("#"):
        rows.pop(0)
    if len(rows) < 2:
        raise VisitsError("That file has no lines under its headings. Nothing was saved.")
    return rows[0][1], rows[1:]


def _column(headings, what, asked):
    """The position of one column, or None. A named column that is not there, or two that fit, is a question."""
    wanted = (_plain(asked),) if asked else NAMES[what]
    found = [i for i, h in enumerate(headings) if _plain(h) in wanted]
    if len(found) == 1:
        return found[0]
    if found or asked or what == "tag":
        raise VisitsError("%s Its columns are: %s. Name the right one with %s. Nothing was saved."
                          % ("More than one column could be the %s." % what if found else
                             "The file has no column called '%s'." % asked if asked else
                             "The Factory cannot tell which column holds the post's tag (utm_content).",
                             ", ".join("'%s'" % h for h in headings if h), OPTION[what]))
    return None


def from_export(brand, path, columns=None, confirm=False, now=None):
    """Read an export with one line per tag. `columns` is {"tag" | "visits" | "leads": heading} for headings the
    Factory cannot know. One problem in a line that belongs to a post, and nothing at all is saved."""
    now, columns = H._utc_now(now), columns or {}
    headings, table = _table(path)
    at = {what: _column(headings, what, columns.get(what)) for what in NAMES}
    if at["visits"] is None and at["leads"] is None:
        raise VisitsError("The Factory cannot tell which column holds the visits or the leads. The columns are: %s. Name "
                          "them with --visits-column and --leads-column. Nothing was saved."
                          % ", ".join("'%s'" % h for h in headings if h))
    used = [i for i in at.values() if i is not None]
    if len(set(used)) < len(used):
        raise VisitsError("One column cannot be two things: a visit is not a lead. Nothing was saved.")
    by_tag = defaultdict(list)
    for batch, post in _posts_out(brand):
        for tag in tags_on(post):
            by_tag[tag].append((batch, post))
    lines_with = Counter(cells[at["tag"]] for _n, cells in table if at["tag"] < len(cells))
    marks, _bad = H.read_marks(brand)
    rows, unmatched, problems, blank = [], [], [], 0
    for n, cells in table:
        cells = cells + [""] * (len(headings) - len(cells))
        tag, given = cells[at["tag"]], {m: cells[at[m]] for m in MEASURES if at[m] is not None and cells[at[m]]}
        if tag.lower() in ("", "(not set)"):
            blank += 1
            continue
        found = by_tag.get(tag, [])
        if len(found) != 1:
            unmatched.append("  '%s'  %s: %s" % (" ".join(tag.split())[:60],
                                                 ", ".join("%s %s" % (v[:20], m[:-1] if v == "1" else m)
                                                           for m, v in given.items()) or "no numbers",
                                                 "more than one post carries it" if found else "no post that went out carries it"))
        elif lines_with[tag] > 1:
            problems.append("The tag '%s' is on %d lines, and adding them up could count people twice. Export one line "
                            "per tag, with no second breakdown." % (tag, lines_with[tag]))
        elif given:
            try:
                rows.append(_row(brand, found[0][0], found[0][1], H.parse_measures(given, MEASURES), "file", now, marks))
            except H.HandPostedError as e:
                problems.append("Line %d (%s): %s" % (n, tag, str(e).replace(" Nothing was saved.", "")))
    if problems:
        raise VisitsError("The file has problems, so nothing was saved:\n  " + "\n  ".join(dict.fromkeys(problems)))
    lines = ["Read as: %s." % ", ".join("%s from the column '%s'" % (what, headings[i]) for what, i in at.items()
                                        if i is not None)]
    if unmatched:
        lines.append("%s no post, so nothing is saved from %s:" % (
            R._plural(len(unmatched), "line matches", "lines match"), "it" if len(unmatched) == 1 else "them"))
        lines.extend(unmatched[:SHOWN])
        if len(unmatched) > SHOWN:
            lines.append("  and %d more." % (len(unmatched) - SHOWN))
        if not by_tag and not any(website(brand)):
            lines.append("No post carries a tag, because no website is saved in this brand's settings. Save it there, and "
                         "links to it in new posts carry a tag from then on.")
    if blank:
        lines.append("%s no tag, so left out." % R._plural(blank, "line has", "lines have"))
    if not rows:
        return {"rows": [], "saved": False, "unmatched": unmatched,
                "lines": lines + ["No line has numbers for a post, so there is nothing to save."]}
    return dict(_save(brand, rows, confirm, lines), unmatched=unmatched)


# ----------------------------------------------------------------------------- the summary
def for_summary(brand, rows, joined, since):
    """{"posts": [...], "lines": [...]}. `rows` is one results row per post, for the views beside each. A post
    whose day is not known is always shown."""
    saved, bad = read(brand)
    lines, posts = [], []
    views = {ref: score._views(r) for ref, r in zip(score.refs(brand, rows, joined), rows) if ref} if saved else {}
    for key, r in saved.items():
        if not r.get("published_at") or r["published_at"] >= since:
            posts.append({"post_id": r["post_id"], "batch": r["batch"], "platform": r["platform"],
                          "published_at": r.get("published_at") or "", "text_start": r.get("text_start") or "",
                          "visits": r["metrics"].get("visits"), "leads": r["metrics"].get("leads"),
                          "views": views.get(key), "as_of": r["capture_date"]})
    posts.sort(key=lambda p: (-(p["leads"] or 0), -(p["visits"] or 0), p["post_id"]))
    if posts:
        lines.append("  Website visits and leads, from the numbers you brought in:")
        for p in posts:
            metrics = {k: p[k] for k in MEASURES + ("views",) if p[k] is not None}
            lines.append("    %s, %s  %s  %s  \"%s\"  (as of %s)" % (
                _said(metrics), _count("views", p["views"]) if p["views"] is not None else "views not known",
                p["platform"], p["published_at"][:10] or "day not known", p["text_start"], p["as_of"]))
    if len(posts) < len(saved):
        lines.append("  %s website numbers too; look further back to see %s." % (
            R._plural(len(saved) - len(posts), "older post has", "older posts have"),
            "it" if len(saved) - len(posts) == 1 else "them"))
    if not saved and any(tags_on(p) for _batch, p in _posts_out(brand)):
        lines.append("  No website visits or leads are saved yet. To see which posts bring business, export your website's "
                     "visits by tag (utm_content) as a CSV file and give it to your AI, or just say the numbers.")
    if bad:
        lines.append("  %d line(s) of the saved website numbers could not be read and were left out." % bad)
    return {"posts": posts, "lines": lines}
