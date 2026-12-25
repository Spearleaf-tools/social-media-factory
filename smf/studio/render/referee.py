"""referee.py - a batch's pictures looked at together, and every line on a picture traced.

Each picture is checked alone when it is drawn: size, fonts, contrast, numbers traced to the
brand's facts. This file looks ACROSS pictures, so a batch does not reach review with pictures a
follower would take for the same post, and it writes down where every line of words came from.

    from smf.studio.render import referee
    found = referee.judge_batch(brand, "week-1", posts)
    found["must_fix"], found["notes"], found["not_compared"]      # each a list of {"kind", "posts": [ids], "text"}

WHAT IS COMPARED
    A feed is one identity on one platform: what a follower sees in a row. Inside a batch, each
    post's FIRST picture is compared with the first picture of every other post in the same
    feed, and with the first pictures of the last RECENT_COVERS posts that feed has in the
    brand's other batches.
    The first picture is the one the feed shows. The pictures attached to ONE post (a carousel's
    slides, a series) share a frame on purpose and are never compared with each other: being on
    the same post is how the referee tells.
    The same picture on two platforms is ordinary cross-posting and is never a finding.

WHAT IT SAYS
    must fix       two first pictures in the same feed and the same batch that are almost the same
                   picture (NEAR_DUPLICATE, measured on fine squares). `posts attach` and
                   `posts add` refuse the picture, and `posts check` counts the batch as needing
                   a fix.
    notes          two with the same layout and colours whatever their words (ALIKE, measured on
                   a few large patches); one fixed format back to back; one fixed format on
                   more than about a third of a feed's posts; free designs whose plans show the
                   idea the same way, or use the same look, on more than about a third of them;
                   a picture almost the same as, or
                   like, one from an earlier batch. These are the rotation rule in
                   playbooks/visual-formats.md, measured. A person may keep a look on purpose, so
                   they are advice and stop nothing.
                   A batch kept in ONE style on purpose (the plans name the same style) is meant to
                   share its colours and its look, so neither is held against it: two of its
                   pictures are alike only when the LAYOUT is the same as well (SAME_LAYOUT), and its
                   ideas are still counted. Two pictures asked for in DIFFERENT styles that come out
                   alike get their own note: one of them did not follow its style.
    not compared   a picture that could not be opened, an earlier batch that could not be read, or
                   a free design with no plan, whose way and look nobody wrote down.
                   Said every time: a comparison that was not made is never reported as fine.

Two pictures of one fixed format are alike by design, so that pair gets no "look alike" note; the
format's name is counted instead. A free design has no format name: it is judged by its pixels, and
by the way and the look its plan names (see THE PLAN in free.py).

THE WORDS SHEET
    `words_sheet` lists every line of words on every picture of a set with the source it was
    given, or "no source given", and under any number or claim what the fact check found. It is
    saved beside the pictures when they are drawn. It reports the check; it does not replace it.

Nothing here uses the internet, and the same pictures always get the same verdict.
"""
from __future__ import annotations

import json
import math
import os

GRID = (128, 160)           # squares across and down, about 8 pixels each on a 1080-wide picture: fine enough that other words in the same frame show
SAME_SQUARE = 12            # of 255: squares closer than this are the same square, so the faint noise of saving a picture again changes nothing
NEAR_DUPLICATE = 0.10       # at most a tenth of what is drawn differs: the same picture bar a comma or a footer. Other words in one frame measured 0.3 and up
LOOK_GRID = (8, 10)         # the whole picture as eighty patches of colour: the words blur away, the layout and the colours stay
ALIKE = 6.0                 # of 255, the average distance between patches: one layout with other words measured under 5, different layouts over 13
SAME_LAYOUT = 0.9           # how closely light and dark must fall in the same places (1 is exactly) for two pictures in one style to be called alike
RECENT_COVERS = 12          # earlier first pictures a feed is compared with: about a month for a brand posting three times a week
BACK_TO_BACK = 2            # the rotation rule: never the same format back to back on one account and platform
ONE_LOOK_SHARE = 1.0 / 3    # the rotation rule: no one format on more than about a third of a feed
PICTURES = (".png", ".jpg", ".jpeg", ".webp")


# ----------------------------------------------------------------------------- one picture, boiled down
def fingerprint(path):
    """A picture boiled down two ways: {"fine": GRID squares of colour, "look": LOOK_GRID patches}.
    Raises when the file is not a picture that opens."""
    import numpy as np
    from PIL import Image
    with Image.open(str(path)) as im:
        rgb = im.convert("RGB")
        return {"fine": np.asarray(rgb.resize(GRID, Image.BOX), dtype=np.int16).reshape(-1, 3),
                "look": np.asarray(rgb.resize(LOOK_GRID, Image.BOX), dtype=np.int16)}


def _drawn(mark):
    """The squares where something is drawn: those that differ from the square beside or below
    them. Flat ground, a flat panel and a smooth blend of colours are not drawing."""
    import numpy as np
    grid = mark.reshape(GRID[1], GRID[0], 3)
    across = np.abs(grid[:, 1:] - grid[:, :-1]).max(axis=2) > SAME_SQUARE
    down = np.abs(grid[1:] - grid[:-1]).max(axis=2) > SAME_SQUARE
    drawn = np.zeros(grid.shape[:2], dtype=bool)
    drawn[:, 1:] |= across
    drawn[:, :-1] |= across
    drawn[1:] |= down
    drawn[:-1] |= down
    return drawn.reshape(-1)


def difference(a, b):
    """How different two pictures are, from 0 (the same) to 1: of the squares where either has
    something drawn, the share that differ. Measured on what is drawn and not on the whole
    picture, so two cards with other words are not called the same for sharing an empty ground
    or a plain panel. Takes two fingerprints."""
    a, b = a["fine"], b["fine"]
    differ = abs(a - b).max(axis=1) > SAME_SQUARE
    matter = differ | _drawn(a) | _drawn(b)
    return float(differ.sum()) / float(matter.sum()) if matter.any() else 0.0


def look_distance(a, b):
    """How far apart two pictures are as layouts and colours, whatever their words say: the
    average distance between their patches, 0 to 255. Takes two fingerprints.
    shortcut: colour only, so one layout on another ground colour reads as a different look; add
    a shape map if recoloured repeats start slipping through."""
    return float(abs(a["look"] - b["look"]).mean())


def same_layout(a, b):
    """Whether light and dark fall in the same places, whatever the colours. Takes two fingerprints."""
    import numpy as np
    x, y = (m["look"].mean(axis=2) for m in (a, b))
    x, y = x - x.mean(), y - y.mean()
    spread = float(np.sqrt((x * x).sum() * (y * y).sum()))
    return spread < 1.0 or float((x * y).sum()) / spread >= SAME_LAYOUT


def _style(row):
    """The style a free design was asked for, spelled one way, or ""."""
    return " ".join(str((row.get("plan") or {}).get("style") or "").lower().split())


def _alike(a, b, mark_a, mark_b):
    """How two different pictures are too alike: "look", "layout" (one style on purpose, but one layout
    too), "style" (two styles asked for, one look drawn), or None."""
    if look_distance(mark_a, mark_b) > ALIKE or (a["look"] and a["look"] == b["look"]):
        return None
    if _style(a) and _style(b):
        if _style(a) != _style(b):
            return "style"
        return "layout" if same_layout(mark_a, mark_b) else None
    return "look"


# ----------------------------------------------------------------------------- one feed
def _name(row):
    return '"%s" (post %s)' % (os.path.basename(str(row["file"])), row["post"])


def judge(feed, recent=(), where="this account", marks=None):
    """One feed's first pictures, judged. `feed` is its posts in the order they go out:
    [{"post": id, "file": the first picture or None, "look": a fixed format's name or None}],
    and for a free design "plan": its plan, or {} when it was drawn without one.
    `recent` is the same for earlier batches, newest first, each with "batch". `marks` keeps
    fingerprints between calls. Returns {"must_fix", "notes", "not_compared", "compared"}; a
    finding's "kind" is repeat, alike, style-missed, earlier, run, share, way-share, look-share, no-plan or
    unreadable."""
    out = {"must_fix": [], "notes": [], "not_compared": [], "compared": 0}
    marks = {} if marks is None else marks

    def mark(row):
        key = str(row["file"])
        if key not in marks:
            try:
                marks[key] = fingerprint(key)
            except Exception:                               # not a picture, damaged, or the imaging library is missing
                marks[key] = None
        return marks[key]

    shown = [row for row in feed if row.get("file")]
    seen = []
    for row in shown:
        if mark(row) is None:
            out["not_compared"].append({"kind": "unreadable", "posts": [row["post"]], "text":
                "%s could not be opened as a picture, so it was not compared with the others. Look at it beside "
                "them yourself." % _name(row)})
        else:
            seen.append(row)
    out["compared"] = len(seen)
    old = [row for row in recent if row.get("file")][:RECENT_COVERS]
    for i, a in enumerate(seen):
        for b in seen[i + 1:]:
            d = difference(mark(a), mark(b))
            both = {"posts": [a["post"], b["post"]]}
            if d <= NEAR_DUPLICATE:
                out["must_fix"].append(dict(both, kind="repeat", text=
                    "%s and %s are almost the same picture (%d%% of what is drawn on them is the same), and both "
                    "are for %s. A follower would take them for one post repeated. Change one of them and draw it "
                    "again." % (_name(a), _name(b), math.floor((1.0 - d) * 100), where)))
                continue
            how = _alike(a, b, mark(a), mark(b))
            if how == "style":
                out["notes"].append(dict(both, kind="style-missed", text=
                    "%s and %s were asked for in two different styles (\"%s\" and \"%s\") and came out looking alike. "
                    "Compare each with the words of its style and draw the one that misses again."
                    % (_name(a), _name(b), a["plan"]["style"], b["plan"]["style"])))
            elif how == "layout":
                out["notes"].append(dict(both, kind="alike", text=
                    "%s and %s share a style on purpose, but they share a layout too, and both are for %s. Keep the "
                    "style and move things: another framing, another place for the words." % (_name(a), _name(b), where)))
            elif how:
                out["notes"].append(dict(both, kind="alike", text=
                    "%s and %s look alike (the same layout and colours with other words), and both are for %s. If "
                    "that is on purpose, say so; otherwise change the layout or the colours of one."
                    % (_name(a), _name(b), where)))
        for b in old:
            if mark(b) is None:
                continue                                    # said once below, not once per picture
            d = difference(mark(a), mark(b))
            if d <= NEAR_DUPLICATE:
                out["notes"].append({"kind": "earlier", "posts": [a["post"]], "text":
                    "%s is almost the same picture as %s in the earlier batch '%s'. If it is the same post going "
                    "out again, fine; otherwise change it." % (_name(a), _name(b), b["batch"])})
            elif _alike(a, b, mark(a), mark(b)):
                out["notes"].append({"kind": "earlier", "posts": [a["post"]], "text":
                    "%s looks like %s in the earlier batch '%s'. The same look every time is how followers stop "
                    "seeing a brand's posts: change it, or say it is on purpose." % (_name(a), _name(b), b["batch"])})
    for b in old:
        if mark(b) is None:
            out["not_compared"].append({"kind": "unreadable", "posts": [], "text":
                "%s in the earlier batch '%s' could not be opened as a picture, so nothing was compared with it."
                % (_name(b), b["batch"])})

    # The rotation rule, on the feed as it goes out. A post with no picture, or a free design, ends a run.
    run = []
    for row in list(feed) + [{"look": None}]:
        if run and row.get("look") and row["look"] == run[0]["look"]:
            run.append(row)
            continue
        if len(run) >= BACK_TO_BACK:
            out["notes"].append({"kind": "run", "posts": [r["post"] for r in run], "text":
                "%d posts in a row for %s use the same fixed format (%s): %s. The same look back to back is how a "
                "feed turns into wallpaper. Give %s another format."
                % (len(run), where, run[0]["look"], ", ".join(_name(r) for r in run),
                   "one of them" if len(run) == 2 else "the ones in the middle")})
        run = [row] if row.get("look") and row.get("file") else []
    total = len(shown)
    for look in sorted({row["look"] for row in shown if row["look"]}):
        same = [row for row in shown if row["look"] == look]
        if total >= 3 and len(same) > math.ceil(total * ONE_LOOK_SHARE):
            out["notes"].append({"kind": "share", "posts": [r["post"] for r in same], "text":
                "%d of the %d posts with pictures for %s use the same fixed format (%s): %s. That is more than "
                "about a third. Give some of them another format."
                % (len(same), total, where, look, ", ".join(_name(r) for r in same))})
    if total < 3:
        return out                                          # too few to lean on anything
    for key, says, instead in (("way", "show their idea the same way", "Show one of the ideas another way"),
                               ("look", "are drawn in the same look", "Draw one of them in another look")):
        for value in sorted({str(row["plan"][key]) for row in shown if (row.get("plan") or {}).get(key)}):
            same = [row for row in shown if (row.get("plan") or {}).get(key) == value]
            one_style = key == "look" and _style(same[0]) and len({_style(row) for row in same}) == 1
            if len(same) > math.ceil(total * ONE_LOOK_SHARE) and not one_style:
                out["notes"].append({"kind": key + "-share", "posts": [r["post"] for r in same], "text":
                    "%d of the %d posts with pictures for %s %s (%s): %s. That is more than about a third, and an idea "
                    "repeated turns into a formula. %s (playbooks/words-to-pictures.md)."
                    % (len(same), total, where, says, value, ", ".join(_name(r) for r in same), instead)})
    unplanned = [row for row in shown if row.get("plan") == {}]
    if unplanned:
        out["not_compared"].append({"kind": "no-plan", "posts": [r["post"] for r in unplanned], "text":
            "%s for %s %s drawn without a plan, so how the idea is shown was not counted. Look at %s beside the others "
            "yourself." % (", ".join(_name(r) for r in unplanned), where, "was" if len(unplanned) == 1 else "were",
                           "it" if len(unplanned) == 1 else "them")})
    return out


# ----------------------------------------------------------------------------- one batch
def _cover(brand, post):
    """A post's first picture and its look: {"post", "file", "look", "plan"}. `file` is None when
    the post has no media or leads with a video that was not made here; a film made here is judged by
    its still. `look` is the fixed format the Factory drew it
    in, read from the report beside it; None for a free design and for a picture that was not
    drawn here. `plan` is a free design's plan ({} when it has none); None for anything else."""
    from smf.studio.render import REPORT_NAME
    row = {"post": post.id, "file": None, "look": None, "plan": None}
    first = str((post.media_paths or [""])[0])
    film = first.lower().endswith(".mp4")
    if not (film or first.lower().endswith(PICTURES)):
        return row
    full = first if os.path.isabs(first) else brand.path(*first.replace("\\", "/").split("/"))
    row["file"] = None if film else full
    try:
        with open(os.path.join(os.path.dirname(full), REPORT_NAME), "r", encoding="utf-8-sig") as f:
            report = json.load(f)
        if film and report.get("brand") == brand.id:
            row["file"] = next((os.path.join(os.path.dirname(full), f["still"]) for f in report.get("films") or []
                                if f.get("file") == os.path.basename(full)), None)
        if row["file"] and report.get("brand") == brand.id and os.path.basename(row["file"]) in report.get("files", []):
            if report.get("format") == "free":
                row["plan"] = report["plan"] if isinstance(report.get("plan"), dict) else {}
            else:
                row["look"] = str(report.get("format") or "") or None
    except (OSError, ValueError, AttributeError):
        pass
    return row


def judge_batch(brand, batch_name, posts):
    """Every feed of one batch, judged against itself and against the brand's earlier batches.
    `posts` is the batch as it stands (or as it would stand). Each finding names its posts.
    shortcut: reads every other batch file on each call; keep an index of first pictures once a
    brand has hundreds of batches."""
    from smf.studio import posts as P
    out = {"must_fix": [], "notes": [], "not_compared": [], "compared": 0}
    batch_name = batch_name[:-5] if batch_name.endswith(".json") else batch_name
    folder = brand.path("Output", "batches")
    earlier = []
    names = [n for n in (os.listdir(folder) if os.path.isdir(folder) else [])
             if n.endswith(".json") and not n.startswith(".") and n[:-5] != batch_name]
    for name in sorted(names, key=lambda n: (-os.path.getmtime(os.path.join(folder, n)), n)):      # newest first
        try:
            earlier.append((name[:-5], P.load_batch(os.path.join(folder, name), brand.id)[0]))
        except Exception:
            out["not_compared"].append({"kind": "unreadable", "posts": [], "text":
                "The earlier batch '%s' could not be read, so its pictures were not compared with these." % name[:-5]})
    feeds, marks = {}, {}
    for post in posts:
        feeds.setdefault((post.identity, post.platform), []).append(post)
    for (identity, platform), members in feeds.items():
        members = sorted(members, key=lambda p: p.scheduled_time_local or "9999")       # unplanned posts keep batch order, last
        recent = [dict(_cover(brand, p), batch=name) for name, old in earlier for p in old
                  if (p.identity, p.platform) == (identity, platform)]
        found = judge([_cover(brand, p) for p in members], recent, "%s on %s" % (identity, platform), marks)
        for key in ("must_fix", "notes", "not_compared"):
            out[key].extend(found[key])
        out["compared"] += found["compared"]
    return out


# ----------------------------------------------------------------------------- the words sheet
def _source_line(brand, source):
    from smf.studio import grounding
    text = str(source or "").strip()
    if not text:
        return "no source given"
    found = grounding.resolve_source_pointer(brand, text)
    if not found["pointer"]:
        return 'source: "%s" (typed on the picture as written; a typed source is not checked and confirms nothing)' % text
    if not found["ok"]:
        return "source: %s, which points to nothing in %s's files" % (text, brand.name)
    return 'source: %s, one of %s\'s own recorded facts, from "%s"' % (text, brand.name, found["shown"])


def words_sheet(brand, name, claims, style=None):
    """The words sheet for one set, as text. `claims` is the render report's `picture_claims`:
    per picture its file, label, the source it was given, the words on it and what the fact check
    found in them. `style` is {"words", "from"}: how the set was asked to look."""
    lines = ["WORDS ON EACH PICTURE: %s" % name, brand.name] + ([_style_line(brand, style)] if style else []) + ["",
             "Every line of words on these pictures, with the source it was given. Where a line holds a number",
             "or a claim, what the check against the brand's own files found is under it. A line marked",
             '"no source given" was checked against nothing: read it and be sure the brand really says it.']
    for entry in claims:
        lines += ["", "%s (%s)" % (entry["file"], entry["slide"])]
        source = _source_line(brand, entry.get("source"))
        texts = [" ".join(str(t).split()) for t in entry.get("texts") or [] if str(t or "").strip()]
        if not texts:
            lines.append("  No words were read from this picture. Words that are part of a photo or a generated image "
                         "cannot be read, so look at it.")
        placed = set()
        for text in texts:
            lines += ['  "%s"' % text, "      " + source]
            for n, claim in enumerate(entry.get("checked") or []):
                if str(claim["phrase"]).lower() in text.lower():
                    placed.add(n)
                    lines.append("      " + _verdict(claim))
        for n, claim in enumerate(entry.get("checked") or []):     # a claim spread over two lines is still listed
            if n not in placed:
                lines.append("  " + _verdict(claim))
    return "\n".join(lines) + "\n"


def _style_line(brand, style):
    return 'Style: "%s" (%s)' % (style["words"], "%s's own style" % brand.name if style["from"] == "brand"
                                 else "asked for on this set only")


def _verdict(claim):
    if claim["confirmed"]:
        return 'checked: "%s" (%s) is confirmed by the brand\'s own files' % (claim["phrase"], claim["what"])
    return 'checked: "%s" (%s) is NOT confirmed: %s' % (claim["phrase"], claim["what"], claim["why"])
