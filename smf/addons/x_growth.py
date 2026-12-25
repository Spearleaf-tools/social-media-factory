"""x_growth.py - the daily routine for growing one X account. Optional add-on.

    python factory.py x save     --brand B --text "what happened" [--proof PRF-0001]
    python factory.py x today    --brand B                     the rhythm and the ideas not used yet
    python factory.py x set      --brand B [--posts 2] [--video 1]
    python factory.py x accounts --brand B [--add @name --why "..."] [--drop @name]
    python factory.py x check    --brand B --batch NAME        X's own format traps (or --file reply.txt)
    python factory.py x review   --brand B [--days 7]          posts compared at the same age

Posts are written, checked, approved and posted the ordinary way. Nothing here sends anything,
and nothing here opens X. An idea is a journal entry (so a topic can point at it); this file only
keeps the list of which entries are X ideas.
"""
from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from datetime import datetime, timedelta
from statistics import median
from zoneinfo import ZoneInfo

from smf import bootstrap, brands
from smf.posting import hand_posted as H
from smf.posting import results as R
from smf.posting import score
from smf.posting import state as S
from smf.posting.shorts import VIDEO_EXTENSIONS, _is_inside
from smf.studio import grounding, journal
from smf.studio import posts as P
from smf.studio import topics
from smf.studio.files import StudioError
from smf.studio.lint import x_length, x_links

USAGE = """
python factory.py x save     --brand <id> --text "<their words>" [--proof <proof id>]   (--file <path> for long text)
python factory.py x today    --brand <id>
python factory.py x set      --brand <id> [--posts <a day>] [--video <of those, with video>]
python factory.py x accounts --brand <id> [--add <@name> --why "<why them>"] [--drop <@name>]
python factory.py x check    --brand <id> --batch <batch>   (or --file <text file>)  [--allow-link]
python factory.py x review   --brand <id> [--days <age of the post when compared, default 7>]
"""
LIMIT = 280
GLUED = re.compile(r"[a-z0-9][.!?][A-Z][a-z]*")
DEGREE = re.compile(r"\bPh\.D\b")
DEFAULTS = {"posts": 2, "video": 0, "accounts": []}


class XError(StudioError):
    """Worded for the person. Nothing was saved."""


def _file(brand, name):
    return brand.path("Studio", "x", name)


def settings(brand):
    try:
        with open(_file(brand, "settings.json"), "r", encoding="utf-8-sig") as f:
            saved = json.load(f)
    except FileNotFoundError:
        return dict(DEFAULTS, accounts=[])
    except (OSError, ValueError):
        raise XError("The X settings file could not be read, so nothing was changed: Studio/x/settings.json")
    return dict(DEFAULTS, **saved)


def _save_settings(brand, data):
    os.makedirs(_file(brand, ""), exist_ok=True)
    brands.write_text_atomic(_file(brand, "settings.json"), json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def _read(brand, path):
    """A text file they named. Another brand's words are never read into this one's."""
    others = [os.path.join(brands.CLIENT_DIR, b) for b in brands.list_brands() if b != brand.id]
    if any(_is_inside(path, home) for home in others) and not _is_inside(path, brand.home):
        raise XError("That file belongs to another brand, not to %s. Nothing was read from it." % brand.name)
    with open(path, "r", encoding="utf-8-sig") as f:
        return f.read()


# ----------------------------------------------------------------------------- ideas
def save_idea(brand, text, proof=""):
    if proof:
        found, _missing = grounding.load_proof(brand, [proof])
        if not found:
            raise XError("The proof library has no item '%s'. Nothing was saved. Add the proof first." % proof)
    entry = journal.add(brand, text)
    os.makedirs(_file(brand, ""), exist_ok=True)
    S.append_lines(_file(brand, "ideas.jsonl"), [{"date": entry["date"], "entry": entry["id"], "proof": proof}],
                   lock_path=_file(brand, "ideas.lock"))
    return entry


def _x_posts(brand):
    """(batch posts for X that were not turned down, unreadable batch files)."""
    out, bad = [], 0
    for path in R.batch_files(brand):
        try:
            found, _meta = P.load_batch(path, brand.id)
        except (ValueError, OSError):
            bad += 1
            continue
        out.extend(p for p in found if p.platform == "twitter" and p.status != "rejected")
    return out, bad


def _written_from(brand):
    """The sources X posts were written from. A topic's id is its title, so two runs can each have a topic with the
    same id. A post that kept its source says which one it was. For the others the topics are taken in the order
    of their runs, X's own first: one post, the first of them; two posts, the first two."""
    sources, written, out = defaultdict(list), defaultdict(int), set()
    for run in sorted(topics.list_runs(brand), key=lambda r: not r.startswith("x-")):
        for t in topics.load_run(brand, run):
            if t.get("source_ref") not in sources[t.get("topic_id")]:
                sources[t.get("topic_id")].append(t.get("source_ref"))
    for p in _x_posts(brand)[0]:
        if getattr(p, "source_ref", ""):
            out.add(p.source_ref)
        else:
            written[(p.topic_id, p.identity)] += 1          # one topic can be a post for each of the brand's voices
    for (topic_id, _identity), n in written.items():
        out.update(sources[topic_id][:n])
    return out


def ideas(brand):
    """(unused, how many are used, unreadable lines). Used means an X post was written from it."""
    rows, bad = S.read_lines(_file(brand, "ideas.jsonl"))
    posted_from = _written_from(brand)
    unused, used = [], 0
    for row in rows:
        entry = journal.get(brand, row["entry"])
        if entry is None or entry["private"]:
            continue
        if "journal:" + row["entry"] in posted_from:
            used += 1
        else:
            unused.append(dict(row, text=entry["text"]))
    return unused, used, bad


def today(brand, now=None):
    want = settings(brand)
    day = (now or datetime.now(ZoneInfo(brand.timezone))).strftime("%Y-%m-%d")
    posts, bad_batches = _x_posts(brand)
    # a post written in today's run has no time until it is scheduled, and still counts
    written = {t.get("topic_id") for t in topics.load_run(brand, "x-" + day)}
    planned = [p for p in posts if p.scheduled_time_local.startswith(day)
               or (not p.scheduled_time_local and p.topic_id in written)]
    with_video = sum(1 for p in planned if _media_kind(p) == "video")
    unused, used, bad_lines = ideas(brand)
    lines = ["%s on X, %s: %d post(s) a day, %d of them with video." % (brand.name, day, want["posts"], want["video"]),
             "Already in a batch for today: %d (%d with video). Still to write: at most %d."
             % (len(planned), with_video, max(0, want["posts"] - len(planned))),
             "Ideas not used yet: %d (%d already used)." % (len(unused), used)]
    for i in unused:
        lines.append("  journal:%s%s  %s" % (i["entry"], "  proof " + i["proof"] if i["proof"] else "",
                                             " ".join(i["text"].split())))
    if len(unused) < want["posts"] - len(planned):
        lines.append("There is not enough saved for a full day. Write fewer, or ask what happened lately. No filler.")
    if bad_batches or bad_lines:
        lines.append("Could not read %d batch file(s) and %d idea line(s), so this may be incomplete."
                     % (bad_batches, bad_lines))
    return lines


# ----------------------------------------------------------------------------- format
def check_text(text, allow_link=False):
    """[(is it a problem, words)] for one post, reply or thread part."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    out = []
    if x_length(text) > LIMIT:
        out.append((True, "%d characters as X counts them; the limit here is %d." % (x_length(text), LIMIT)))
    glued = GLUED.findall(DEGREE.sub("PhD", text))
    for bit in glued:
        out.append((True, "'%s' has no space after the punctuation. X can turn that into a link." % bit))
    if not allow_link:
        for link in x_links(text):
            if not any(g in link for g in glued):
                out.append((True, "'%s' will be a link. Put links in the first reply, or run with --allow-link if "
                                  "they want it in the post." % link))
    if re.search(r"\n[ \t]*\n[ \t]*\n", text):
        out.append((False, "More than one blank line in a row. Use exactly one between paragraphs."))
    if re.search(r"[^\n]\n(?![ \t]*(?:\n|[-*•]|\d+[.)]))", text):
        out.append((False, "A single line break inside a paragraph. Use one blank line, or check it after pasting."))
    return out


def check(brand, batch="", file="", allow_link=False):
    """(lines, exit code)."""
    if bool(batch) == bool(file):
        raise XError("Name one thing to check: --batch <batch> or --file <text file>.")
    if file:
        parts = [("the text", _read(brand, file))]
    else:
        path = brand.path("Output", "batches", batch if batch.endswith(".json") else batch + ".json")
        if not os.path.isfile(path):
            raise XError("There is no batch called '%s'." % batch)
        found, _meta = P.load_batch(path, brand.id)
        parts = [(p.id + (" part %d" % n if p.thread else ""), words)
                 for p in found if p.platform == "twitter" and p.status not in ("rejected", "posted", "scheduled")
                 for n, words in enumerate([p.text] + p.thread, start=1)]
    if not parts:
        return ["No X posts in that batch are waiting, so nothing was checked."], 1
    lines, problems = [], 0
    for name, words in parts:
        for is_problem, said in check_text(words, allow_link):
            problems += is_problem
            lines.append("  %s %s: %s" % ("FIX " if is_problem else "note", name, said))
    lines.insert(0, "Checked %d piece(s) for X: %s." % (len(parts), "%d to fix" % problems if problems else "no problems"))
    return lines, 1 if problems else 0


# ----------------------------------------------------------------------------- review
def _media_kind(post):
    if not post.media_paths:
        return "words only"
    video = any(os.path.splitext(str(m))[1].lower() in VIDEO_EXTENSIONS for m in post.media_paths)
    return "video" if video else "picture"


def review(brand, days=7, now=None):
    """Lines comparing X posts at the same age (from `days` to twice that) with the middle one of
    the same account and kind."""
    now = R._utc_now(now)
    archive, unreadable = R.load_archive(brand)
    counted, _notes = H.for_summary(brand, archive, "")
    recent = (now - timedelta(days=90)).strftime("%Y-%m-%dT%H:%M:%SZ")
    seen, at_age = set(), {}
    for r in sorted(counted, key=lambda r: r.get("captured_at") or ""):
        if r.get("platform") != "twitter" or (r.get("published_at") or "") < recent:
            continue
        seen.add(str(r.get("post_id")))
        age = R._age_when_measured(r)
        if age is not None and timedelta(days=days) <= age < timedelta(days=2 * days):
            at_age[str(r.get("post_id"))] = r                       # the newest reading inside the window
    groups, no_views = defaultdict(list), 0
    for row, post in score._origins(brand, list(at_age.values()), _notes["joined"]):
        views = score._views(row)
        if views is None:
            views = (row.get("metrics") or {}).get("impressions")
        if views is None:
            no_views += 1
            continue
        kind = "not made here" if post is None else "thread" if post.thread else _media_kind(post)
        groups[(row.get("identity"), kind)].append((row, views))

    lines = ["X posts of %s, each read %d to %d days after going up (last 90 days)." % (brand.name, days, 2 * days)]
    compared = 0
    for (identity, kind), posts in sorted(groups.items(), key=lambda kv: str(kv[0])):
        usual = median(v for _r, v in posts)
        if len(posts) < score.MIN_POSTS or usual <= 0:
            lines.append("%s, %s: too few posts to say (%d of the %d needed, with views)."
                         % (identity, kind, len(posts), score.MIN_POSTS))
            continue
        compared += 1
        lines.append("%s, %s: usual is %s views, from %d posts." % (identity, kind, score._count(usual), len(posts)))
        for r, v in sorted(posts, key=lambda rv: -rv[1]):
            m = r.get("metrics") or {}
            extra = ", ".join("%s %s" % (m[k], w) for k, w in (("likes", "likes"), ("comments", "replies"),
                                                              ("shares", "reposts")) if k in m)
            lines.append("  %s  %s  %s views%s  \"%s\"" % (score._x(v / usual), (r.get("published_at") or "")[:10],
                         score._count(v), ", " + extra if extra else "",
                         ((r.get("text") or "").strip().splitlines() or [""])[0][:70]))
    if not compared:
        lines.append("Too few posts to say anything yet. Do not name a winner or a loser.")
    left = len(seen) - len(at_age)
    if left:
        lines.append("Left out: %d post(s) with no numbers read at that age." % left)
    if no_views:
        lines.append("Left out: %d post(s) with no view count." % no_views)
    if unreadable:
        lines.append("%d saved line(s) could not be read, so this may be incomplete." % unreadable)
    return lines


# ----------------------------------------------------------------------------- the command
def _count(opts, name, fallback):
    if name not in opts:
        return fallback
    if not opts[name].isdigit() or int(opts[name]) > 20:
        raise XError("%s takes a whole number from 0 to 20." % name)
    return int(opts[name])


def main(args):
    opts, words, code = bootstrap.read_options(
        args, "x", USAGE, flags=("--allow-link",), words=True,
        values=("--brand", "--text", "--file", "--proof", "--posts", "--video", "--add", "--why", "--drop",
                "--batch", "--days"))
    if code is not None:
        return code
    action = words[0] if len(words) == 1 else ""
    if action not in ("save", "today", "set", "accounts", "check", "review") or "--brand" not in opts:
        print(USAGE.strip())
        return 2
    try:
        brand = brands.load(opts["--brand"])
        if action == "save":
            text = opts.get("--text", "")
            if "--file" in opts:
                text = _read(brand, opts["--file"])
            entry = save_idea(brand, text, opts.get("--proof", ""))
            lines, code = ["Saved for X as journal:%s." % entry["id"]], 0
        elif action == "today":
            lines, code = today(brand), 0
        elif action == "set":
            data = settings(brand)
            data["posts"] = _count(opts, "--posts", data["posts"])
            data["video"] = _count(opts, "--video", data["video"])
            if data["video"] > data["posts"]:
                raise XError("There cannot be more posts with video than posts. Nothing was saved.")
            _save_settings(brand, data)
            lines, code = ["%d post(s) a day, %d with video." % (data["posts"], data["video"])], 0
        elif action == "accounts":
            data = settings(brand)
            for option in ("--add", "--drop"):
                if option not in opts:
                    continue
                handle = "@" + opts[option].lstrip("@")
                if not re.match(r"^@\w{1,15}$", handle):
                    raise XError("'%s' is not an X account name. Nothing was saved." % opts[option])
                data["accounts"] = [a for a in data["accounts"] if a["handle"].lower() != handle.lower()]
                if option == "--add":
                    data["accounts"].append({"handle": handle, "why": opts.get("--why", "")})
                _save_settings(brand, data)
            lines = ["%s  %s" % (a["handle"], a["why"]) for a in data["accounts"]] or ["No accounts chosen yet."]
            code = 0
        elif action == "check":
            lines, code = check(brand, opts.get("--batch", ""), opts.get("--file", ""), "--allow-link" in opts)
        else:
            days = _count(opts, "--days", 7)
            if not days:
                raise XError("--days takes a number of days, 1 or more.")
            lines, code = review(brand, days), 0
    except (brands.BrandError, StudioError, OSError, ValueError) as e:
        print(str(e))
        return 1
    print("\n".join(lines))
    return code
