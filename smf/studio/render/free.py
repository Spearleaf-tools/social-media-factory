"""free.py - a picture designed from scratch for one brand and one post: no template.

The fixed formats draw the same layouts for every brand. A free design is a page written for
this picture, drawn by the same engine, and held to checks instead of to a template.

THE FREE PAGE CONTRACT (what the designer hands over)

    {
      "format":   "free",
      "identity": "person",
      "size":     "portrait",            optional, as for every format
      "name":     "sourdough-poster",    optional
      "pdf":      false,                 optional
      "plan": {                          write it before drawing (see THE PLAN)
        "idea":    "Cold dough is slow dough, so waiting longer is not a mistake.",
        "way":     "borrowed-scene",     how the idea is shown: one of WAYS
        "look":    "scene",              what it is drawn as: one of LOOKS
        "setting": "a bus stop at night in the snow",
        "style":   "a 1970s cookbook"    optional: how it should look, in the person's own words
      },
      "slides": [
        {"name": "cover",                optional: goes into the file name
         "html": "<div class='big'>Your dough is not late.</div><p>It is cold.</p>",
         "css":  ".big{font:800 120px/1 'smf-display';color:var(--accent)}",
         "seconds": 6,                   optional: also save it as a silent film this long (see MOVEMENT)
         "source": "fact:ferment-18h"}   optional: where a number on this picture comes from
      ]
    }

`html` is what goes INSIDE the picture; the Factory supplies the page around it. It sits in a
box the exact size of the picture (class `canvas`: positioned, the brand's background, the
brand's headline colour, overflow hidden). `css` styles it.

THE PLAN
    Four short answers, decided before anything is drawn. The ways and the looks are explained in
    playbooks/words-to-pictures.md, and the names there and here are the same. The plan covers
    the whole set and never appears on a picture. The referee reads it to say when a batch keeps
    showing its ideas one way or in one look.
    A design with NO plan is still drawn, with a note: designs and looks saved before plans
    existed have to keep working, and an old design cannot be told from a new one. A plan that is
    there but incomplete, or that uses a name nobody knows, is refused.

THE STYLE
    Free text, never a menu. A brand's own style is `visual.picture_style` in its brand-master.json
    and nowhere else. A plan that names no style takes the brand's; a plan that names one uses that
    for this design only and changes no setting. Either way the words are saved in the design, so a
    look kept from it still says what it was meant to be. No code can see whether a picture IS "a
    1970s cookbook": turning the words into choices, and judging the result, is the designer's work
    (playbooks/words-to-pictures.md, "Any style").

MOVEMENT
    A slide with "seconds" (3 to 15) and CSS animations (@keyframes) is saved as a still and as an MP4 of
    the same name. The still is the film's last frame. See motion.py for how it is filmed and what
    it must pass. Without "seconds" only the still is drawn, exactly as before.

WHAT THE PAGE IS GIVEN
    fonts     smf-display, smf-body, smf-mono, smf-poster: the brand's own files where it
              supplied them, the bundled ones otherwise. No other font can load.
    colours   var(--ground) var(--surface) var(--ink) var(--text) var(--muted) var(--rule)
              var(--accent) var(--accent2): the brand's own. They are a starting point: any
              other colour may be written out when the person asks for it.
    size      var(--w) and var(--h), in pixels.
    pictures  an image from the brand's own photos folder, named from the brand's folder with
              "brand:" in front:   <img src="brand:Brand/brand-kit/photos/loaf.jpg">
              or in the styling:   background-image:url(brand:Brand/brand-kit/photos/loaf.jpg)
              A name with a space, quote or bracket in it is written with %20 and so on, exactly
              as `visuals --images` prints it.
              The brand's own photos, stock photos filed there and generated images all work
              (see library.py). The report lists which pictures each drawing used.
    fitting   optional. Text marked data-fit="name" inside a box marked data-fitbox="name" is
              shrunk until it fits, down to data-min="px", exactly as in the fixed formats.

WHAT A PAGE MAY NOT HOLD (refused before a browser starts, each with the reason)
    scripts, event handlers, embedded pages, forms, canvases, anything that loads a file other
    than a brand: picture (href, a web address, @import, @font-face) and words written in the
    styling (content: "...").

WHY THE LIMITS ARE WHAT THEY ARE
    fonts       Licence: only files this folder may ship, or the brand supplied, are used.
                Reliability: a font named from the computer would draw differently on the next one.
    length      Reliability: MAX_HTML and MAX_CSS keep a page small enough to draw quickly and to be read
                back and changed. To repeat a shape, draw it once and use <pattern>, or <use href="#name">.
    SVG         Security: only named tags pass, so a tag nobody thought about is refused. Filters for
                grain, wobble and light are allowed: they only change pixels of the drawing they are on,
                and there is no text inside an SVG for them to spoil. feImage is not: it loads a file.

WHAT IS CHECKED ON THE DRAWN PAGE (see checks.py; a failure saves nothing)
    every word is on the picture and not cut off, is at least 24 pixels on a 1080-wide picture,
    is in one of the four fonts above, and stands out from what is really behind it, photo
    included. The words read from the drawn page are the ones checked against the brand's facts
    and its own rules. Words that are part of a photo or a generated image cannot be read, so
    look at the picture: lettering inside an image is not checked.

A NOTE, NOT A REFUSAL
    A free picture that is only words on a background is still drawn, with a note saying a fixed
    format already does that (see drawing_notes). The fixed formats are word cards by design and
    never get this note.

While it is drawn, a free page can load its own file, the font files and the brand: pictures it
named, and NOTHING else on this computer, and scripts in the page do not run.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser

from pathlib import Path

from smf.brands import BrandError
from smf.studio.render import layout as L
from smf.studio.render import library, motion
from smf.studio.render.checks import min_text_px

FORMAT = "free"
MAX_HTML = 20000
MAX_CSS = 20000
MANY_WORDS = 60                         # more words than this on one picture earns a note
WORDS_ONLY_BELOW = 0.08                 # this little drawn once the words are hidden is a rule or a box, not a picture (a simple drawing measured 0.12, a photo 0.27)
SLIDE_KEYS = {"name", "html", "css", "source", "seconds"}

# The ways of showing an idea and the looks a picture can be drawn in. Each has its own entry in
# playbooks/words-to-pictures.md; saved plans hold these names, so a name is never changed.
WAYS = ("amount-moves", "crossed-out", "before-after", "size-and-fit", "joined-up", "steps-on-a-path", "crowd",
        "real-thing", "mid-action", "show-the-sum", "cause-and-effect", "taken-literally", "next-to-something-known",
        "missing-piece", "cut-open", "borrowed-scene", "through-their-eyes", "corrected-picture", "in-the-hand",
        "same-picture-changed", "matched-pair")
LOOKS = ("scene", "hand-drawn", "flat-shapes", "close-up", "diagram", "photo", "real-page")
PLAN_KEYS = ("idea", "way", "look", "setting")
PLAN_TEXT = 200                         # characters: one sentence, not a brief
STYLE_TEXT = 600                        # a style is added to over time, so it has more room

TEXT_TAGS = {"div", "span", "p", "h1", "h2", "h3", "h4", "h5", "h6", "br", "hr", "ul", "ol", "li", "strong", "b",
             "em", "i", "u", "s", "small", "sup", "sub", "blockquote", "q", "cite", "figure", "figcaption",
             "section", "header", "footer", "main", "article", "aside", "mark", "wbr"}
SHAPE_TAGS = {"svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "defs",
              "lineargradient", "radialgradient", "stop", "clippath", "mask", "pattern", "use",
              "filter", "feturbulence", "fedisplacementmap", "fegaussianblur", "fecolormatrix", "fecomponenttransfer",
              "fefuncr", "fefuncg", "fefuncb", "fefunca", "fecomposite", "feblend", "feflood", "feoffset", "femerge",
              "femergenode", "femorphology", "fediffuselighting", "fespecularlighting", "fedistantlight", "fepointlight"}
ALLOWED_TAGS = TEXT_TAGS | SHAPE_TAGS | {"img"}
LOADING_ATTRS = {"src", "srcset", "href", "xlink:href", "action", "formaction", "background", "poster", "data"}
BRAND_REF = re.compile(r"brand:([^'\")\s>]+)")
_URL = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.S)
CSS_REFUSED = (("@import", "loads a file (@import)"),
               ("@font-face", "loads a font; only the brand's four fonts can be used"),
               ("image-set(", "loads a file (image-set)"), ("expression(", "runs code (expression)"),
               ("element(", "draws another part of the page (element)"))
_KEYFRAMES = re.compile(r"@(?:-webkit-)?keyframes[^{]*\{((?:[^{}]*\{[^{}]*\})*)", re.I)
_CONTENT = re.compile(r"(?<![\w-])content\s*:\s*([^;}]*)")     # not justify-content, align-content
_EMPTY_CONTENT = {"", "none", "normal", '""', "''"}

SHELL_CSS = """
*{margin:0;padding:0;box-sizing:border-box;}
html,body{width:var(--w);height:var(--h);overflow:hidden;background:var(--ground);}
body{-webkit-font-smoothing:antialiased;text-rendering:geometricPrecision;font-optical-sizing:auto;
  font-synthesis:none;}
.canvas{position:relative;width:var(--w);height:var(--h);overflow:hidden;background:var(--ground);
  color:var(--ink);font-family:"smf-body",sans-serif;font-size:40px;line-height:1.3;}
"""


def css_problems(css, where):
    """Why a piece of styling cannot be used, as plain sentences. Empty = fine."""
    text = re.sub(r"/\*.*?\*/", " ", str(css or ""), flags=re.S).lower()
    out = []
    if "\\" in text:
        out.append("%s: the styling uses a backslash escape, which can hide what it does. Write it plainly." % where)
    if "<" in text:
        out.append("%s: the styling holds page markup ('<'). Styling goes in 'css', the picture in 'html'." % where)
    squeezed = re.sub(r"\s+", "", text)
    if any(not target.strip().startswith("brand:") for _q, target in _URL.findall(text)) \
            or squeezed.count("url(") != len(_URL.findall(text)):
        out.append("%s: the styling loads a file (url). Only this brand's own pictures can be used, written as "
                   "url(brand:Brand/brand-kit/photos/<file>)." % where)
    for needle, why in CSS_REFUSED:
        if needle in squeezed:
            out.append("%s: the styling %s. A free design uses only this brand's fonts and colours for now." % (where, why))
    for value in _CONTENT.findall(text):
        if value.replace("!important", "").strip() not in _EMPTY_CONTENT:
            out.append("%s: the styling writes words onto the picture (content: ...). Words drawn that way cannot "
                       "be checked, so put them in the page itself." % where)
            break
    return out


class _Reader(HTMLParser):
    def __init__(self, where):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.where, self.problems, self.said = where, [], set()

    def _add(self, key, text):
        if key not in self.said:
            self.said.add(key)
            self.problems.append("%s: %s" % (self.where, text))

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag not in ALLOWED_TAGS:
            self._add(("tag", tag), "<%s> cannot be used in a free design. It is built from text, boxes and "
                                    "simple shapes: scripts, embedded pages, forms and files are not drawn." % tag)
        for name, value in attrs:
            name = (name or "").lower()
            if name.startswith("on"):
                self._add(("on", name), "'%s' runs code when something happens. A picture has nothing to run." % name)
            elif name == "src" and tag == "img" and str(value or "").strip().lower().startswith("brand:"):
                continue
            elif name == "href" and tag == "use" and re.match(r"^#[\w-]+$", str(value or "")):
                continue                                # a shape already drawn in this same page
            elif name in LOADING_ATTRS:
                self._add(("load", name), "'%s' loads a file. Only this brand's own pictures can be used, written "
                                          "as <img src=\"brand:Brand/brand-kit/photos/<file>\">." % name)
            elif name == "style":
                for p in css_problems(value, self.where):
                    self._add(("css", p), p.split(": ", 1)[1])

    handle_startendtag = handle_starttag

    def handle_pi(self, data):
        self._add(("pi", ""), "it holds a processing instruction ('<?'), which a picture does not need.")


def pictures_named(slide):
    """The brand: pictures one slide names, as written, in order and once each."""
    seen = []
    for rel in BRAND_REF.findall(str(slide.get("html") or "") + "\n" + str(slide.get("css") or "")):
        if rel not in seen:
            seen.append(rel)
    return seen


def check_plan(c, plan):
    """Add every problem with a free design's plan to the checker `c`. No plan is not a problem
    here: it earns a note once the picture is drawn (see plan_notes)."""
    if plan is None:
        return
    if not isinstance(plan, dict):
        c.add("'plan' is a group of four settings: %s." % ", ".join(PLAN_KEYS))
        return
    c.unknown(plan, "The plan", set(PLAN_KEYS) | {"style"})
    c.text(plan, "style", "The plan", STYLE_TEXT)
    c.text(plan, "idea", "The plan", PLAN_TEXT, required=True)
    c.text(plan, "setting", "The plan", PLAN_TEXT, required=True)
    for key, allowed in (("way", WAYS), ("look", LOOKS)):
        if plan.get(key) is None:
            c.add("The plan needs '%s': one of %s." % (key, ", ".join(allowed)))
        else:
            c.choice(plan, key, "The plan", allowed)


def brand_style(brand):
    """How this brand's pictures should look, in its own words, or "". Read from its settings only."""
    return str((brand.data.get("visual") or {}).get("picture_style") or "").strip()


def with_style(brand, spec):
    """(the spec with its style written into its plan, where the style came from). A plan with no
    style takes the brand's own; one that names a style keeps it, and the brand's settings are not
    touched. "request", "brand", or None when there is no style (or no plan to write it in)."""
    plan = spec.get("plan")
    if not plan:
        return spec, None
    asked, own = str(plan.get("style") or "").strip(), brand_style(brand)
    if not (asked or own):
        return spec, None
    return dict(spec, plan=dict(plan, style=asked or own)), "request" if asked and asked != own else "brand"


def plan_notes(plan):
    """A plain note for a free design drawn with no plan. Advice, never a refusal."""
    if plan:
        return []
    return ["This design has no plan (the idea, the way it is shown, the look and the setting), so nobody can say what "
            "the picture is meant to show, and the batch check cannot count it when it looks for repeats. Add one "
            "before drawing it again."]


def check_slides(c, slides, brand):
    """Add every problem with a free design's slides to the checker `c` (see spec.py)."""
    total = len(slides)
    for i, s in enumerate(slides):
        where = "Picture %d" % (i + 1) if total > 1 else "The picture"
        c.unknown(s, where, SLIDE_KEYS)
        html, css = s.get("html"), s.get("css", "")
        if not isinstance(html, str) or not html.strip():
            c.add("%s needs 'html': what goes inside the picture." % where)
            continue
        if not isinstance(css, str):
            c.add("%s: 'css' is the styling, as text." % where)
            continue
        if len(html) > MAX_HTML or len(css) > MAX_CSS:
            c.add("%s is very long for one picture (over %d characters). Split it, or simplify it." % (where, MAX_HTML))
            continue
        name = s.get("name")
        if name is not None and not (isinstance(name, str) and re.match(r"^[A-Za-z0-9][A-Za-z0-9 _-]{0,29}$", name)):
            c.add("%s: 'name' becomes part of the file name, so it is short and simple: letters, numbers, spaces "
                  "and dashes." % where)
        if s.get("source") is not None and not isinstance(s.get("source"), str):
            c.add("%s: 'source' says where a number on the picture comes from, as text (for example fact:<id>)." % where)
        seconds = s.get("seconds")
        if seconds is not None:
            if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) \
                    or not motion.MIN_SECONDS <= seconds <= motion.MAX_SECONDS:
                c.add("%s: 'seconds' is how long its film runs, from %d to %d."
                      % (where, motion.MIN_SECONDS, motion.MAX_SECONDS))
            elif "@keyframes" not in css.lower():
                c.add("%s has 'seconds', so it should move, but its 'css' holds no @keyframes." % where)
            if re.search(r"animation[\w-]*\s*:[^;}]*!\s*important", css + html, re.I):
                c.add("%s: an animation is marked !important, so it could not be stopped to be filmed. Leave that out."
                      % where)
            if any("url(" in frames.lower() for frames in _KEYFRAMES.findall(css)):
                c.add("%s: a movement swaps one picture file for another, which cannot be filmed reliably. Put both "
                      "pictures on the page and fade between them." % where)
        reader = _Reader(where)
        try:
            reader.feed(html)
            reader.close()
        except Exception:
            c.add("%s: the 'html' could not be read. Check that every tag is closed." % where)
            continue
        for p in reader.problems + css_problems(css, where):
            c.add(p)
        for rel in pictures_named(s):
            try:
                library.brand_image(brand, rel)
            except BrandError as e:
                c.add("%s: %s." % (where, str(e)[0].upper() + str(e)[1:]))


def lock_for(kit, size, pictures=()):
    """What the engine needs to draw a free page safely: the only files it may open besides the
    page itself (the fonts, and the brand's pictures this design named), and the smallest text
    allowed at this size."""
    return {"allow": [str(p) for p in kit.font_files()] + [str(p) for p in pictures], "min_px": min_text_px(size)}


def images_used(brand, spec):
    """For each slide, the brand's pictures it uses and where each came from:
    [[{image, source, shows_person, file}], ...]."""
    out = []
    for s in spec["slides"]:
        rows = []
        for rel in pictures_named(s):
            path = library.brand_image(brand, rel)
            record = library.read_record(path)
            rows.append({"image": rel, "source": record["source"], "shows_person": record.get("shows_person"),
                         "file": str(path)})
        out.append(rows)
    return out


def page(kit, size, inner, css=""):
    """The complete page around one free design."""
    c = kit.colours
    root = "--w:%dpx;--h:%dpx;" % (size[0], size[1])
    root += "".join("--%s:%s;" % (name, c[name]) for name in
                    ("ground", "surface", "ink", "text", "muted", "rule", "accent", "accent2") if c.get(name))
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>picture</title>'
            '<style>%s\n:root{%s}\n%s\n%s</style></head><body><div class="canvas">%s</div></body></html>'
            % (kit.font_face_css(), root, SHELL_CSS, css, inner))


def build(kit, brand, spec, size):
    """One Slide per picture. The spec has already passed validate_spec, so every brand:
    picture exists and is inside the brand's own photos folder."""
    slides, total = spec["slides"], len(spec["slides"])

    def address(match):
        return Path(library.brand_image(brand, match.group(1))).resolve().as_uri()

    out = []
    for i, s in enumerate(slides):
        label = "Picture %d of %d" % (i + 1, total) if total > 1 else "The picture"
        name = re.sub(r"[^a-z0-9]+", "-", str(s.get("name") or "picture").lower()).strip("-") or "picture"
        html, css = BRAND_REF.sub(address, s["html"]), BRAND_REF.sub(address, s.get("css", ""))
        if s.get("seconds"):
            css += "\n" + motion.PAUSED_CSS
        out.append(L.Slide(name, page(kit, size, html, css), size, label))
    return out


def picture_notes(brand, labels, used, claims, drawn):
    """What the person should be told about the pictures inside these pictures: which are stock
    or generated, and when one that shows a person sits beside a claim or a quotation."""
    notes = []
    for i, rows in enumerate(used):
        for row in rows:
            if row["source"] == "own":
                continue
            what = library.SPOKEN[row["source"]]
            notes.append("%s uses %s (%s), not one of %s's own photos."
                         % (labels[i], what, Path(row["image"]).name, brand.name))
            words = " ".join(drawn[i]) if i < len(drawn) else ""
            says = bool(claims[i]["checked"]) if i < len(claims) else False
            quotes = any(mark in words for mark in ('"', "\u201c", "\u201d"))
            if row["shows_person"] is not False and (says or quotes):
                notes.append("%s puts %s that may show a person beside a claim or a quotation. A reader could take "
                             "that person for a real customer. Say so to the person and ask before using it."
                             % (labels[i], what))
    return notes


def word_notes(labels, drawn):
    """A plain note for each picture that carries a lot of words. Advice, never a refusal."""
    notes = []
    for label, texts in zip(labels, drawn):
        words = sum(len(str(t).split()) for t in texts)
        if words > MANY_WORDS:
            notes.append("%s has %d words on it. That is a lot for one picture; consider moving some to the caption."
                         % (label, words))
    return notes


def drawing_notes(labels, shares):
    """A plain note for each free picture that is little more than words on a background. `shares` is, per
    picture, how much of it has anything drawn once its words are hidden (checks.drawing_share),
    or None when that could not be measured, which is said and never passed over."""
    notes = []
    for label, share in zip(labels, shares):
        if share is None:
            notes.append("%s: what this picture shows apart from its words could not be measured. Look at it "
                         "yourself: a free design should carry the idea in the picture, not only in the words." % label)
        elif share < WORDS_ONLY_BELOW:
            notes.append("%s is little more than words on a background: with the words hidden, %d%% of it has anything drawn. "
                         "A fixed format (headline, bold-text, notes) already does that well. A free design should "
                         "carry the idea in the picture: draw the thing itself, use a photo, or switch to a fixed "
                         "format." % (label, round(share * 100)))
    return notes
