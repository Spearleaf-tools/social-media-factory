"""sheet.py - gather what goes on a filming sheet and lay it out. Nothing here changes a script.

Only the person's own material reaches the page: the script's words, its "To shoot this" list and the
planned pictures that still match those words. What is wrong or unfinished is returned to the caller,
to be said in the chat, and never printed on the sheet.
"""
from __future__ import annotations

import html
import os
import re

from smf.scripts import brief as B
from smf.scripts import index as I
from smf.scripts import manifest as M
from smf.scripts import menu
from smf.scripts import paths as P
from smf.scripts import teleprompter as T
from smf.video import motion_script as MS

# Filmed by talking: what the person does needs no direction under each line. Every other style does.
JUST_TALKING = ("", "talk", "asked", "podcast")
_BLANK = re.compile(r"\bTODO\b|\bTBD\b|_{3,}|\{[^}]*\}|\[\s*(?:insert|fill in|add your|your)\b[^\]]*\]", re.I)

NOT_READY = {
    "pitched": "it is still an idea waiting for a yes", "approved": "it has not been written yet",
    "draft": "it needs fixes or checking again", "changed": "its words changed after the last check",
    "needs_yes": "nobody has said yes to its exact words yet", "sent_back": "it was sent back with a note",
    "recorded": "it is already marked as filmed",
}


def ref(batch, script_id):
    return "%s/%s" % (batch, script_id)


def _blank_in(brief):
    """Where a script still has a blank, or None."""
    for key, part in B.sections(brief):
        said = key != "cta" or brief.cta.kind != "none"
        if said and not T.strip_markings(part.say):
            return B.place(key)
        if _BLANK.search(" ".join((part.say, part.show, part.editor, part.on_screen))):
            return B.place(key)
    return None


def _pictures(brand, batch, sid, notes):
    """{part: planned row} for the rows that still match the words, or {}."""
    plan = MS.load(brand, batch, sid)
    if plan is None:
        return {}
    problems = MS.check(brand, batch, sid)["problems"]
    stale = [r["name"] for s in plan["setups"] for r in s["rows"] if not r["current"]]
    if stale:
        notes.append("%s: the picture plan is out of date or unfinished for %s, so no planned picture is printed there."
                     % (ref(batch, sid), ", ".join(stale)))
    if any("private journal" in p for p in problems) or (problems and not stale):
        # A plan that fails its check can hold words that must not leave this computer, so none of it is printed.
        notes.append("%s: the picture plan does not pass its check, so none of it is printed. Run motion plan."
                     % ref(batch, sid))
        return {}
    return {r["part"]: r for s in plan["setups"] for r in s["rows"] if r["current"]}


def gather(brand, batches=None, wanted=None):
    """(videos on the sheet, [(ref, title, why it is left out)], notes for whoever is building it).
    `batches` limits where to look; `wanted` is a list of refs, or None for everything ready."""
    videos, out, notes, seen = [], [], [], set()
    for batch in batches or P.list_batches(brand):
        _data, rows = I.survey(brand, batch)
        for row in rows:
            e, brief = row["entry"], row["brief"]
            r = ref(batch, e["id"])
            if wanted is not None and r not in wanted:
                continue
            seen.add(r)
            if e["status"] == "cut":
                if wanted is not None:
                    out.append((r, e.get("title", ""), "it was dropped from the batch"))
                continue
            if row["where"] != "validated":
                out.append((r, e.get("title", ""), NOT_READY[row["where"]]))
                continue
            blank = _blank_in(brief)
            if blank:
                out.append((r, e.get("title", ""), "%s still has a blank" % blank))
                continue
            videos.append(video(brand, batch, e, brief, notes))
    missing = [r for r in wanted or [] if r not in seen]
    out += [(r, "", "there is no such script") for r in missing]
    return _in_filming_order(videos), out, notes


def video(brand, batch, entry, brief, notes):
    sid = entry["id"]
    pictures = _pictures(brand, batch, sid, notes)
    lines = []
    for key, part in B.sections(brief):
        if not T.strip_markings(part.say):
            continue
        style, row = B.style_of(brief, part), pictures.get(key, {})
        planned = row.get("layout") not in (None, "", MS.FACE)
        lines.append({"n": len(lines) + 1, "say": T.strip_markings(part.say), "style": style,
                      "do": "" if style in JUST_TALKING else part.show, "show": part.show, "editor": part.editor,
                      "on_screen": part.on_screen, "seen": row.get("seen", "") if planned else "",
                      "words": row.get("screen_words", "") if planned else "", "film": row.get("film", "")})
    if entry.get("needs_sign_off"):
        notes.append("%s needs the brand's disclaimer and a named person's sign-off before it is published." % ref(batch, sid))
    if entry.get("sourcing") == "unverified":
        notes.append("%s states something that cannot be traced to the brand's files (unverified)." % ref(batch, sid))
    return {"batch": batch, "id": sid, "title": brief.title or entry.get("title", ""), "lines": lines,
            "have": [n for n in brief.shoot_notes if not _BLANK.search(n)],
            "sha": M.file_sha(M.script_text(brand, batch, entry))}


def _styles(videos):
    """Every way of filming on the day, in the order it is set up."""
    out = []
    for v in videos:
        out += [s for s in dict.fromkeys(line["style"] for line in v["lines"]) if s not in out]
    return out


def _in_filming_order(videos):
    """Videos that share the first setup sit together, so the pages follow the day."""
    order = _styles(videos)
    return sorted(videos, key=lambda v: order.index(v["lines"][0]["style"]))


# ----------------------------------------------------------------------------- the page
CSS = """
:root{color-scheme:light}
*{box-sizing:border-box}
body{margin:0;background:#fff;color:#111;font:17px/1.45 system-ui,-apple-system,"Segoe UI",Helvetica,Arial,sans-serif}
main{max-width:44rem;margin:0 auto;padding:1.25rem}
h1{font-size:1.9rem;line-height:1.15;margin:.2rem 0 1rem}
h2{font-size:1.35rem;line-height:1.25;margin:0 0 .8rem}
h3{font-size:1rem;margin:1.2rem 0 .4rem}
ul{padding-left:1.2rem;margin:.3rem 0}
.part{font-size:.85rem;font-weight:700;letter-spacing:.12em;border-bottom:3px solid #111;padding-bottom:.3rem;margin:0 0 1rem}
.page{margin-top:3rem}
.box{border:1px solid #999;border-radius:6px;padding:.6rem .8rem;margin:0 0 1.2rem;font-size:.95rem}
.box h3{margin:0 0 .2rem}
.box h3~h3{margin-top:.7rem}
.ticks{list-style:none;padding:0}
.ticks label{display:flex;gap:.6rem;padding:.25rem 0}
.ticks input{width:1.15rem;height:1.15rem;flex:none;margin:.15rem 0 0}
ol.say{padding-left:2.2rem;margin:0}
ol.say li{font-size:1.5rem;line-height:1.4;margin:0 0 1rem;break-inside:avoid}
ol.say li::marker{font-size:1rem;color:#666}
.do{display:block;font-size:.95rem;color:#555;font-style:italic}
dl{margin:0}
.row{display:grid;grid-template-columns:2rem 1fr;border-top:1px solid #ccc;padding:.5rem 0;break-inside:avoid}
dt{font-weight:700}
dd{margin:0}
@media print{
 @page{margin:14mm}
 body{font-size:11.5pt}
 main{max-width:none;padding:0}
 .page{break-before:page;margin:0}
 h2,h3{break-after:avoid}
}
"""


def _e(text):
    return html.escape(text or "", quote=True)


def _list(items, ticks=False):
    if ticks:
        return '<ul class="ticks">%s</ul>' % "".join('<li><label><input type="checkbox"><span>%s</span></label></li>' % _e(i)
                                                    for i in items)
    return "<ul>%s</ul>" % "".join("<li>%s</li>" % _e(i) for i in items)


def _once(items):
    """The same thing asked for by two scripts is gathered once."""
    out = {}
    for item in items:
        out.setdefault(" ".join(item.lower().split()).rstrip("."), item)
    return list(out.values())


def _numbers(ns):
    return ("line " if len(ns) == 1 else "lines ") + ", ".join(str(n) for n in ns)


def _style_title(style):
    return style[:1].upper() + style[1:] or "The way you usually film"


def _extras(video):
    return _once([line["film"] for line in video["lines"] if line["film"]])


def _cover(brand_name, day, videos):
    how = {s["name"]: s["setup"] for s in menu.styles()}
    out = ['<p class="part">FILM</p>', "<h1>%s<br>%s</h1>" % (_e(brand_name), _e(day)), "<h2>Setups, in this order</h2><ol>"]
    for style in _styles(videos):
        uses = []
        for i, v in enumerate(videos, 1):
            ns = [line["n"] for line in v["lines"] if line["style"] == style]
            if ns:
                uses.append("Video %d, %s" % (i, "all of it" if len(ns) == len(v["lines"]) else _numbers(ns)))
        out.append("<li><strong>%s</strong>. %s %s</li>" % (_e(_style_title(style)), _e(how.get(style, "")), _list(uses)))
    out.append("</ol>")
    have = _once([x for v in videos for x in v["have"]])
    extra = _once([x for v in videos for x in _extras(v)])
    if have:
        out += ["<h2>Have ready</h2>", _list(have, ticks=True)]
    if extra:
        out += ["<h2>Also film these</h2>", _list(extra, ticks=True)]
    return "".join(out)


def _film_page(number, video):
    box = []
    styles = list(dict.fromkeys(line["style"] for line in video["lines"]))
    if styles != [""]:
        box.append("<h3>Setup</h3>" + _list(
            _style_title(s) + ("" if len(styles) == 1 else ": " + _numbers([x["n"] for x in video["lines"] if x["style"] == s]))
            for s in styles))
    if video["have"]:
        box.append("<h3>Have ready</h3>" + _list(video["have"]))
    if _extras(video):
        box.append("<h3>Also film</h3>" + _list(_extras(video)))
    said = "".join("<li>%s%s</li>" % (_e(x["say"]), '<span class="do">%s</span>' % _e(x["do"]) if x["do"] else "")
                   for x in video["lines"])
    return '<section class="page"><p class="part">FILM</p><h2>Video %d. %s</h2>%s<ol class="say">%s</ol></section>' % (
        number, _e(video["title"]), '<div class="box"><h3>Before you film</h3>%s</div>' % "".join(box) if box else "", said)


def _edit_row(line):
    notes = [("In the shot", line["show"]), ("Editor", line["editor"]),
             ("Picture", "" if line["seen"] == line["editor"] else line["seen"]),
             ("Words on screen", line["words"] or line["on_screen"])]
    return '<div class="row"><dt>%d</dt><dd>%s</dd></div>' % (
        line["n"], "".join("<div><strong>%s:</strong> %s</div>" % (label, _e(text)) for label, text in notes if text)
        or "The speaker, nothing added.")


def page(brand_name, day, videos):
    """The whole sheet. `day` is the date as a person reads it."""
    edit = "".join("<h2>Video %d. %s</h2><dl>%s</dl>" % (i, _e(v["title"]), "".join(map(_edit_row, v["lines"])))
                   for i, v in enumerate(videos, 1))
    post = "".join("<h3>Video %d. %s</h3><p>The caption is not written yet.</p>" % (i, _e(v["title"]))
                   for i, v in enumerate(videos, 1))
    return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            "<title>Filming sheet, %s</title><style>%s</style></head><body><main>\n<section>%s</section>\n%s\n"
            '<section class="page"><p class="part">EDIT</p>%s</section>\n'
            '<section class="page"><p class="part">POST</p>%s</section>\n</main></body></html>\n'
            % (_e(day), CSS, _cover(brand_name, day, videos),
               "\n".join(_film_page(i, v) for i, v in enumerate(videos, 1)), edit, post))


def pdf(html_path, pdf_path, paper):
    """Print the page to a PDF with the page renderer. Returns "" or why it was not made."""
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                tab = browser.new_context(offline=True, java_script_enabled=False).new_page()
                with open(html_path, "r", encoding="utf-8") as f:
                    tab.set_content(f.read(), wait_until="load")
                tab.pdf(path=pdf_path, format=paper, prefer_css_page_size=False,
                        margin={s: "14mm" for s in ("top", "right", "bottom", "left")})
            finally:
                browser.close()
    except Exception as e:                                   # no renderer is normal: the page still prints
        if os.path.exists(pdf_path):
            os.unlink(pdf_path)                              # an older PDF would disagree with the new page
        return (str(e).strip().splitlines() or ["the page renderer would not start"])[0][:160]
    return ""
