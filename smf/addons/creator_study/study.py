"""study.py - pull one creator's recent short videos, rank them, and lay the chosen ones out to be looked at.

The pulling is `research creator` (its price, its --confirm, its hard cap). A pull made in the last
REUSE_DAYS days is used again for nothing. Each video is ranked against the creator's OWN normal, so a big
audience is not mistaken for a good video.

A study's folder:

    Inputs/Research/study/<date>-<platform>-<creator>/
        run.json          the record
        videos.json       every video pulled, best first, called v01, v02 ... (the names never change)
        choices.json      what was set aside and why, and which weak videos were picked to compare with
        list.md           the same as a page to read
        videos/v01/       words.json (words with times), pictures/ (sheets of stills), breakdown.json
        shape.json, formula.md      made by pattern.py

cards.py reads the breakdowns of every study together.
"""
from __future__ import annotations

import os
import re
import shutil
from datetime import date

from smf import checks
from smf.research import creator_study, numbers, store
from smf.research import video_miner as miner

JOB = "study"
REUSE_DAYS = 30
PULL = 60                      # enough for a steady normal and a dozen worth looking at
TOP = 12
PAID_LIKES, PAID_VIEWS = 0.005, 20000     # under half a like per 100 views, on a video with real reach
LONGEST = 600                  # seconds. Longer than this is not a short video
GIVE_UP_AFTER = 3              # refusals in a row: the site does not want this, so stop asking
COLUMNS, ROWS, CELL = 5, 3, (300, 534)    # a sheet an AI (or a person) can still read on
OPENING_SECONDS, OPENING_STEP = 3.0, 0.5
FILL = "TO FILL"
_VIDEO_ID = re.compile(r"^v\d{2,3}$")
_SITES = {"instagram.com": "instagram", "tiktok.com": "tiktok", "youtube.com": "youtube"}


# ----------------------------------------------------------------------------- whose page
def parse_page(page, platform=None):
    """A profile link, or a name with its platform -> (platform, the name the pull expects)."""
    text = str(page or "").strip()
    m = re.match(r"^(?:https?://)?((?:[\w-]+\.)*)(instagram\.com|tiktok\.com|youtube\.com)/([^?#]+)", text, re.I)
    if m:
        found = _SITES[m.group(2).lower()]
        if platform and platform != found:
            raise store.ResearchError("That link is on %s, not %s." % (found, platform))
        parts = [p for p in m.group(3).split("/") if p]
        if m.group(1).lower() in ("vm.", "vt.") or (parts and parts[0].lower() == {"tiktok": "t", "instagram": "share"}.get(found)):
            raise store.ResearchError("That is a short share link, and it does not say whose page it is. Open it, go to the "
                                      "creator's own page, and give the address of that page.")
        if found == "youtube" and parts and parts[0].lower() in ("channel", "c", "user") and len(parts) > 1:
            return found, "https://www.youtube.com/%s/%s" % (parts[0].lower(), parts[1])
        if not parts or parts[0].lower() in ("p", "reel", "reels", "shorts", "watch", "explore", "tv", "stories"):
            raise store.ResearchError("That is a link to one video, not to a creator's page. Give the page itself.")
        if found == "tiktok" and not parts[0].startswith("@"):
            raise store.ResearchError("That is not the address of a creator's page on TikTok. It has their name with an @ "
                                      "in it, for example tiktok.com/@name.")
        return found, parts[0].lstrip("@")
    if "/" in text or not text:
        raise store.ResearchError("A creator study works from a page on Instagram, TikTok or YouTube Shorts.")
    if not platform:
        raise store.ResearchError("Say which platform that name is on: instagram, tiktok or youtube.")
    return platform, text.lstrip("@")


# ----------------------------------------------------------------------------- pull and rank
def likes_note(video):
    """(like rate or None, does it look like paid reach). A hidden like count is not a low one."""
    likes, views = numbers.to_number(video.get("likes")), numbers.to_number(video.get("views"))
    if not views or likes is None or likes <= 0:
        return None, False
    rate = likes / views
    return round(rate, 5), rate < PAID_LIKES and views >= PAID_VIEWS


def rank(videos):
    """Best first, by how far each beat the creator's own normal, each with a short name. A video that could
    not be scored goes last, by views, so nothing pulled is lost."""
    order = sorted(videos, key=lambda v: (v.get("outlier_score") is None, -(v.get("outlier_score") or 0),
                                          -(v.get("views") or 0), str(v.get("url") or "")))
    out = []
    for n, v in enumerate(order, 1):
        rate, paid = likes_note(v)
        out.append(dict(v, video="v%02d" % n, like_rate=rate, likely_paid=paid))
    return out


def _earlier_pull(brand, platform, handle, limit, today):
    """The newest whole pull of this creator that is recent enough and big enough, or None."""
    for folder in store.list_runs(brand, "creator-study"):
        try:
            rec = store.read_run(brand, folder, "creator-study")
            age = (today - date.fromisoformat(str(rec["made_on"]))).days
            asked = rec["asked"]
            fits = ([str(c).lower() for c in asked["creators"]] == [handle.lower()] and asked["platform"] == platform
                    and asked["limit"] >= limit and rec.get("returned") and not rec.get("partial"))
        except (store.ResearchError, KeyError, TypeError, ValueError):
            continue                            # a damaged old pull is only a reason to pull again, at the shown price
        if fits and 0 <= age <= REUSE_DAYS:
            return folder
    return None


def start(brand, page, platform=None, limit=None, confirm=False, again=False, client=None, today=None, now=None):
    """Pull (or reuse) and rank. Without confirm=True a new pull only shows its price."""
    brand = store.as_brand(brand)
    today = today or date.today()
    platform, handle = parse_page(page, platform)
    limit = PULL if limit is None else limit
    pull, reused = None if again else _earlier_pull(brand, platform, handle, limit, today), True
    if pull is None:
        reused = False
        out = creator_study.study(brand, handle, platform, limit, confirm=confirm, client=client, today=today, now=now)
        if not out["ran"]:
            return out
        pull = brand.path(*out["folder"].split("/"))
    videos = rank(store.read_json(brand, pull, "videos.json"))
    if not videos:
        raise store.ResearchError("No videos came back for %s on %s. Check that the page is public and has short "
                                  "videos on it." % (handle, platform))
    record = store.read_run(brand, pull, "creator-study")
    accounts = store.read_json(brand, pull, "study.json").get("accounts") or {}
    folder = store.new_run_dir(brand, JOB, "%s-%s" % (platform, handle.split("/")[-1]), today)
    store.write_json(brand, os.path.join(folder, "videos.json"), videos)
    store.write_json(brand, os.path.join(folder, "choices.json"), {"aside": {}, "weak": []})
    store.write_record(brand, folder, JOB, {"creator": handle, "platform": platform, "limit": limit},
                       extra={"pulled_from": store.rel(brand, pull), "reused": reused, "returned": len(videos),
                              "accounts": accounts, "warnings": list(record.get("warnings") or [])})
    write_list(brand, folder)
    return {"ran": True, "folder": folder, "reused": reused, "count": len(videos),
            "warnings": record.get("warnings") or []}


# ----------------------------------------------------------------------------- opening a study
def open_study(brand, name):
    """(folder, record, videos, choices) for a study named by its folder."""
    brand = store.as_brand(brand)
    name = str(name or "").strip().replace("\\", "/").rstrip("/").split("/")[-1]
    folder = os.path.join(store.research_root(brand, JOB), name)
    if not name or not os.path.isdir(folder):
        have = [os.path.basename(f) for f in store.list_runs(brand, JOB)]
        raise store.ResearchError("%s has no creator study called '%s'. It has: %s."
                                  % (brand.name, name, ", ".join(have) or "none yet"))
    return (folder, store.read_run(brand, folder, JOB), store.read_json(brand, folder, "videos.json"),
            store.read_json(brand, folder, "choices.json"))


def video_dir(folder, video):
    if not _VIDEO_ID.match(str(video)):
        raise store.ResearchError("Videos in a study are called v01, v02 and so on. '%s' is not one." % video)
    return os.path.join(folder, "videos", video)


def studied(folder, videos, choices):
    """The videos in play that have been laid out: words saved, and not set aside."""
    return [v for v in videos if v["video"] not in choices["aside"]
            and os.path.isfile(os.path.join(video_dir(folder, v["video"]), "words.json"))]


def _known(videos, names):
    have = {v["video"]: v for v in videos}
    wrong = [n for n in names if n not in have]
    if wrong:
        raise store.ResearchError("This study has no video called %s. It has v01 to %s."
                                  % (", ".join(wrong), videos[-1]["video"]))
    return [have[n] for n in names]


def aside(brand, name, names, why="", back=False):
    """Set videos aside with a reason, or bring them back. The reason stays on the list and the formula page."""
    folder, _rec, videos, choices = open_study(brand, name)
    _known(videos, names)
    if not back and not why.strip():
        raise store.ResearchError("Say why, in a few words: it stays on the page, so nothing disappears quietly.")
    for n in names:
        if back:
            choices["aside"].pop(n, None)
        else:
            choices["aside"][n] = " ".join(why.split())
    store.write_json(brand, os.path.join(folder, "choices.json"), choices)
    write_list(brand, folder)
    return choices["aside"]


# ----------------------------------------------------------------------------- the list
def write_list(brand, folder):
    brand = store.as_brand(brand)
    folder, rec, videos, choices = open_study(brand, os.path.basename(folder))
    asked = rec["asked"]
    lines = ["# Creator study: %s on %s" % (asked["creator"], asked["platform"]), "", "For **%s**. %d videos pulled."
             % (brand.name, len(videos)), "", store.RULES_OF_USE, ""]
    for who, g in sorted((rec.get("accounts") or {}).items()):
        lines.append("- %s: %s" % (who, "a normal video gets %s views. Each score is a video's views divided by that."
                                   % store.fmt_int(g["baseline_median"]) if g.get("scored") else
                                   "NOT RANKED AGAINST THEIR NORMAL, because %s. Listed by views instead, which mostly "
                                   "shows audience size." % g.get("why_not")))
    rows = []
    for v in videos:
        n = v["video"]
        marks = []
        if n in choices["aside"]:
            marks.append("SET ASIDE: %s" % choices["aside"][n])
        elif n in choices["weak"]:
            marks.append("a weak one, to compare with")
        if v["likely_paid"]:
            marks.append("LIKELY PAID REACH")
        if v.get("provisional"):
            marks.append("new, still collecting views")
        if v.get("pinned"):
            marks.append("pinned")
        if os.path.isfile(os.path.join(video_dir(folder, n), "words.json")):
            marks.append("laid out")
        rows.append([n, "%sx" % v["outlier_score"] if v.get("outlier_score") is not None else "-",
                     store.fmt_int(v.get("views")), "%.1f%%" % (100 * v["like_rate"]) if v["like_rate"] else "not shown",
                     "%ds" % v["duration_sec"] if v.get("duration_sec") else "-", v.get("opening_line") or "(no caption)",
                     "; ".join(marks), v.get("url") or "-"])
    lines += ["", store.md_table(["Video", "Against their normal", "Views", "Likes per view", "Length", "Caption opens",
                                  "Notes", "Link"], rows), "",
              "**Likely paid reach** means under half a like for every 100 views on a video with %s views or more. "
              "That usually means an advert, so it says little about the video. It is a guess from two numbers."
              % store.fmt_int(PAID_VIEWS), ""]
    store.write_text(brand, os.path.join(folder, "list.md"), "\n".join(lines))
    return os.path.join(folder, "list.md")


# ----------------------------------------------------------------------------- laying one video out
def _sheet(stills, path):
    """Stills in reading order, each with its time underneath, as one picture."""
    from PIL import Image, ImageDraw, ImageFont
    with Image.open(stills[0][1]) as first:
        shrink = min(CELL[0] / float(first.width), CELL[1] / float(first.height))
        w, h = max(1, int(first.width * shrink)), max(1, int(first.height * shrink))
    cols, bar = min(COLUMNS, len(stills)), 26
    rows = -(-len(stills) // cols)
    page = Image.new("RGB", (cols * (w + 6), rows * (h + bar)), "white")
    draw, font = ImageDraw.Draw(page), ImageFont.load_default(18)
    for i, (at, still) in enumerate(stills):
        x, y = (i % cols) * (w + 6), (i // cols) * (h + bar)
        with Image.open(still) as img:
            page.paste(img.convert("RGB").resize((w, h)), (x, y))
        draw.text((x + 4, y + h + 2), "%s s" % ("%.1f" % at if at % 1 else "%d" % at), fill="black", font=font)
    page.save(path, quality=85)


def _pictures(video, folder, seconds):
    """The first seconds close together, then the whole video at one still a second (wider apart when it is
    over a minute). Returns the picture names. Each still is right to within half its gap."""
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    raw = os.path.join(folder, "_raw")
    names = ["opening.jpg"]
    _sheet(miner.extract_stills(video, raw, OPENING_STEP, first_seconds=min(OPENING_SECONDS, seconds), prefix="o"),
           os.path.join(folder, names[0]))
    stills = miner.extract_stills(video, raw, max(1, -(-int(seconds) // 60)), prefix="f")
    per = COLUMNS * ROWS
    for i in range(0, len(stills), per):
        names.append("sheet-%d.jpg" % (i // per + 1))
        _sheet(stills[i:i + per], os.path.join(folder, names[-1]))
    shutil.rmtree(raw, ignore_errors=True)
    return names


def _fetch(video, folder):
    """The pull's direct link first (it needs no sign-in, but it expires), then the video's own page."""
    links = [u for u in (video.get("video_file"), video.get("url")) if str(u or "").lower().startswith("https://")]
    problem = miner.MinerError("The pull gave no link for this video.")
    for link in links:
        shutil.rmtree(folder, ignore_errors=True)
        try:
            return miner.download(link, folder)[0]
        except miner.MinerError as e:
            problem = e
    raise problem


def lay_out(brand, folder, video, file=None):
    """Words with times, sheets of stills, and an empty breakdown to fill, for one video."""
    from smf.addons.creator_study import pattern
    home = video_dir(folder, video["video"])
    if file:
        if not os.path.isfile(file) or not file.lower().endswith(miner.VIDEO_TYPES):
            raise store.ResearchError("That is not a video file this can read (%s)." % ", ".join(miner.VIDEO_TYPES))
        path = file                             # used where it is: never copied, never deleted
    else:
        path = _fetch(video, os.path.join(home, "_video"))
    facts = miner.probe(path)
    if not facts["has_video"]:
        raise store.ResearchError("That file has sound but no picture.")
    if facts["seconds"] > LONGEST:
        raise store.ResearchError("It runs %s, so it is not a short video." % miner.clock(facts["seconds"]))
    pictures = _pictures(path, os.path.join(home, "pictures"), facts["seconds"])
    spoken = miner.transcribe(path) if facts["has_audio"] else {"segments": [], "made_with": "none: the video has no sound"}
    words = {"video": video["video"], "seconds": round(facts["seconds"], 2), "has_sound": facts["has_audio"],
             "made_with": spoken["made_with"], "pictures": pictures, "segments": spoken["segments"]}
    if not os.path.isfile(os.path.join(home, "breakdown.json")):
        store.write_json(brand, os.path.join(home, "breakdown.json"), pattern.blank(video, words))
    store.write_json(brand, os.path.join(home, "words.json"), words)         # last: this file means "laid out"


def look(brand, name, top=TOP, weak=0, video=None, file=None):
    """Lay out the best `top` videos still in play, plus the `weak` lowest to compare with; or one named video.
    What is already laid out is skipped. Returns {"done", "already", "failed": [(video, why)], "not_tried"}."""
    brand = store.as_brand(brand)
    folder, _rec, videos, choices = open_study(brand, name)
    ok, why = checks.ffmpeg()
    if not ok:
        raise store.ResearchError("Looking at videos needs the video tools: %s." % why)
    if file and not video:
        raise store.ResearchError("Say which video that file is (--video v03).")
    in_play = [v for v in videos if v["video"] not in choices["aside"]]
    if video:
        chosen = _known(videos, [video])
        if video in choices["aside"]:
            raise store.ResearchError("%s was set aside (%s). Bring it back first." % (video, choices["aside"][video]))
    else:
        if top < 1 or weak < 0:
            raise store.ResearchError("Look at one video or more.")
        best = [v for v in in_play if v["video"] not in choices["weak"]][:top]
        low = [v for v in in_play if v.get("standing") == "under" and not v.get("provisional") and v not in best]
        chosen = best + (low[-weak:] if weak else [])
        choices["weak"] = sorted(set(choices["weak"]) | {v["video"] for v in chosen[len(best):]})
        store.write_json(brand, os.path.join(folder, "choices.json"), choices)
    out, misses = {"done": [], "already": [], "failed": [], "not_tried": []}, 0
    for v in chosen:
        n = v["video"]
        if not video and os.path.isfile(os.path.join(video_dir(folder, n), "words.json")):
            out["already"].append(n)
        elif misses >= GIVE_UP_AFTER:
            out["not_tried"].append(n)
        else:
            try:
                lay_out(brand, folder, v, file)
                out["done"].append(n)
                misses = 0
            except store.ResearchError as e:    # one bad video must not stop the rest
                out["failed"].append((n, str(e)))
                misses += 1
    write_list(brand, folder)
    return out


def clear(brand, name):
    """Delete every downloaded video and still of a study. The words and the notes stay, because the check that
    nothing was copied reads them. A file the person gave with --file is theirs and is not touched."""
    folder, _rec, videos, _choices = open_study(brand, name)
    files = size = 0
    for v in videos:
        for part in ("_video", "pictures"):
            target = os.path.join(video_dir(folder, v["video"]), part)
            for root, _dirs, names in os.walk(target):
                files += len(names)
                size += sum(os.path.getsize(os.path.join(root, n)) for n in names)
            if os.path.isdir(target):
                shutil.rmtree(target)
    return files, size
