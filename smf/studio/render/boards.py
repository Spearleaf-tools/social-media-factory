"""boards.py - ranking and tier boards that fill in as each item is said. Built by code: nobody designs them.

A board is a beat of a talking clip (smf/video/motion_plan.py) that has rows instead of a page:

    {"from": "...", "to": "...", "layout": "screen", "board": "tier", "screen_words": "Bread tools",
     "rows": [{"item": "bread lame", "tier": "A", "cue": "lame"}, ...]}

"rank" numbers its rows from the top, in the order they are written; the cues decide when each one
appears, so a countdown is simply a board whose last row is said first. "tier" puts each row beside
its letter. "screen_words" is the heading, if there is one. The numbers or letters are there from
the start and each name arrives on its word.

The page is placed by the stage values it is given (--stage-left and so on) and nothing else, so one
board works on the whole frame and in the upper part of it. Long names shrink together until they
fit; one that cannot fit at the smallest readable size is refused by the engine, naming the row.
"""
from __future__ import annotations

from html import escape

from smf.studio.render.kit import best_on

KINDS = ("rank", "tier")
TIERS = ("S", "A", "B", "C", "D", "F")
LEAST_ROWS = 2
MOST_ROWS = {"screen": 10, "split": 8}      # what still fits at SMALLEST in the room each layout has
ITEM_LENGTH = 40                            # characters
SMALLEST = 28                               # pixels
NOT_ON_A_BOARD = ("html", "css", "cues", "way", "look")

CSS = """
.board{position:absolute;left:var(--stage-left);top:var(--stage-top);
  width:calc(var(--stage-right) - var(--stage-left));height:calc(var(--stage-bottom) - var(--stage-top));
  display:flex;flex-direction:column;gap:24px}
.head{flex:none;height:20%;padding:12px 0;display:flex;align-items:center;font:800 72px/1.15 'smf-display'}
.rows{flex:1 1 0;min-height:0;display:grid;align-content:center}
.row{display:flex;align-items:center;gap:24px;min-width:0;min-height:0}
.plate{flex:none;align-self:stretch;width:110px;display:flex;align-items:center;justify-content:center;
  border-radius:12px;font:800 64px/1.2 'smf-display'}
.name{min-width:0;font:700 64px/1.2 'smf-body'}
.chips{flex:1 1 0;min-width:0;display:flex;flex-wrap:wrap;align-content:center;gap:10px 14px}
.chip{max-width:100%;padding:.1em .5em;border-radius:.3em;font:700 52px/1.2 'smf-body'}
.land{animation:land .25s ease-out calc(var(--at) - .25s) both}
@keyframes land{from{opacity:0;transform:scale(.94)}to{opacity:1;transform:none}}
"""


def problems(beat):
    """Why this board cannot be built, as plain sentences. Empty = fine."""
    kind, layout, rows = beat.get("board"), str(beat.get("layout")), beat.get("rows")
    if kind not in KINDS:
        return ["\"board\" has to be one of %s." % ", ".join(KINDS)]
    out = []
    if layout not in MOST_ROWS:
        out.append("a board's \"layout\" is one of %s." % ", ".join(MOST_ROWS))
    if not isinstance(beat.get("screen_words") or "", str):
        out.append("\"screen_words\" has to be words in quotes: it is the board's heading.")
    extra = [k for k in NOT_ON_A_BOARD if beat.get(k)]
    if extra:
        out.append("the Factory draws a board itself, so leave out %s." % ", ".join("\"%s\"" % k for k in extra))
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        return out + ["a board needs \"rows\", like [{\"item\": \"...\", \"cue\": \"...\"}]."]
    most = MOST_ROWS.get(layout, max(MOST_ROWS.values()))
    if not LEAST_ROWS <= len(rows) <= most:
        out.append("it has %d rows. This board holds from %d to %d." % (len(rows), LEAST_ROWS, most))
    allowed, seen = ("item", "cue", "tier") if kind == "tier" else ("item", "cue"), set()
    for n, row in enumerate(rows, start=1):
        unknown = sorted(k for k in row if k not in allowed)
        if unknown:
            out.append("row %d: %s is not something a %s board's row can have."
                       % (n, ", ".join("\"%s\"" % k for k in unknown), kind))
        item = row.get("item")
        if not isinstance(item, str) or not any(c.isalnum() for c in item):
            out.append("row %d has no \"item\": the words to show." % n)
        elif len(item) > ITEM_LENGTH:
            out.append("row %d is too long for a board (%d characters, the most is %d): \"%s\". Use fewer of the words "
                       "that are said." % (n, len(item), ITEM_LENGTH, item))
        else:
            name = " ".join(item.lower().split())
            if name in seen:
                out.append("\"%s\" is on the board twice." % item)
            seen.add(name)
        if not row.get("cue"):
            out.append("row %d has no \"cue\": the word it appears on." % n)
        if kind == "tier" and row.get("tier") not in TIERS:
            out.append("row %d needs a \"tier\": one of %s." % (n, ", ".join(TIERS)))
    return out


def cues(beat):
    """{the name the page knows it by: the words each row appears on}."""
    return {"row-%d" % n: row["cue"] for n, row in enumerate(beat["rows"], start=1)}


def texts(beat):
    """The words on the board that make a claim: its heading and its items."""
    rows = beat.get("rows") if isinstance(beat.get("rows"), list) else []
    return [t for t in [beat.get("screen_words")] + [r.get("item") for r in rows if isinstance(r, dict)]
            if isinstance(t, str) and t.strip()]


def placements(beat):
    """Where every item was put, for a person to agree to: no code can hear whether it is right."""
    if beat["board"] == "rank":
        return ["\"%s\" is number %d" % (row["item"], n) for n, row in enumerate(beat["rows"], start=1)]
    return ["\"%s\" is in tier %s" % (row["item"], row["tier"]) for row in beat["rows"]]


def _tiers(beat):
    return [t for t in TIERS if any(row["tier"] == t for row in beat["rows"])]


def arrivals(beat, at):
    """[(seconds, words that arrive then)], for motion.read_by. `at` is {cue name: seconds}."""
    labels = len(beat["rows"]) if beat["board"] == "rank" else len(_tiers(beat))
    return [(0.0, len(str(beat.get("screen_words") or "").split()) + labels)] + [
        (at["row-%d" % n], len(row["item"].split())) for n, row in enumerate(beat["rows"], start=1)]


def _text(tag, field, group, words, style=""):
    return '<div class="%s" data-fit="%s" data-fitgroup="%s" data-min="%d"%s>%s</div>' % (
        tag, field, group, SMALLEST, style and ' style="%s"' % style, escape(" ".join(words.split())))


def build(kit, beat):
    """(html, css) for a board that has passed `problems`, in this brand's fonts and colours."""
    look = kit.palette("main")
    ink = best_on(look["bg"], [look["head"]])
    css = CSS + ".board{color:%s}.plate{background:%s;color:%s}.chip{background:%s;color:%s}" % (
        ink, look["pill_bg"], best_on(look["pill_bg"], [kit.colours["ink"], kit.colours["ground"]]),
        ink, best_on(ink, [look["bg"]]))
    rows = [(n, row) for n, row in enumerate(beat["rows"], start=1)]

    def arriving(tag, n, row):
        return _text(tag + " land", "row %d" % n, "items", row["item"], "--at:var(--row-%d)" % n)

    def line(label, inside):
        return ('<div class="row" data-fitbox="%s"><div class="plate">%s</div>%s</div>'
                % (label, _text("label", label, "labels", label), inside))

    if beat["board"] == "rank":
        lines = [(1, line(str(n), arriving("name", n, row))) for n, row in rows]
    else:
        lines = []
        for tier in _tiers(beat):
            chips = [arriving("chip", n, row) for n, row in rows if row["tier"] == tier]
            lines.append(((len(chips) + 1) // 2, line(tier, '<div class="chips">%s</div>' % "".join(chips))))
    css += ".rows{gap:%dpx;grid-template-rows:%s}" % (
        20 if len(lines) <= 6 else 8, " ".join("minmax(0,%dpx)" % (150 * tall) for tall, _html in lines))
    heading = str(beat.get("screen_words") or "").strip()
    head = '<div class="head" data-fitbox="heading">%s</div>' % _text("title", "heading", "heading", heading) if heading else ""
    return '<div class="board">%s<div class="rows">%s</div></div>' % (head, "".join(h for _t, h in lines)), css
