"""brief.py - the script file: what is said, what is shown, and where each fact comes from.

One script is one Markdown file that a person can read top to bottom and a tool can read without
guessing. Every field is one labelled line, so nothing a person says on camera can hide in an
unlabelled paragraph and miss the checks or the teleprompter.

    # Why a loaf comes out dense

    - Brand: maple-and-main
    - Batch: october-week-1
    - Script: 03
    - Speaker: person
    - Job: trust
    - Pillar: fix-my-loaf
    - Format: talking to camera
    - Length: 40 seconds
    - Hook pattern: a belief corrected
    - Picture pattern: two things side by side
    - Hook subject: a dense loaf
    - Hook question: if it is not the flour, what is it?
    - Open loop: one loaf stays under its cloth in the opening, and the call to action lifts it
    - Last line: it names the dough the viewer just watched, and pressing it is the proof check the opening promised
    - Comes from: audience.questions_they_ask[0]

    ## The one idea
    A dense loaf is usually dough that went into the oven before it had proofed enough.

    ## Opening
    Promise: how to tell whether dough has proofed enough
    On screen: Dense loaf? Check the proof
    Show: Two loaves side by side, one cut and dense, one under a cloth.
    Say: A dense loaf is rarely the flour. It is the proof.

    ## Line 1
    Say: Our dough ferments for at least 18 hours.
    Show: The dough tub with yesterday's time written on the lid.
    On screen: 18 hours
    Source: fact:ferment-18h

    ## Call to action
    Kind: question
    Say: What does your dough do when you press it?
    Show: Ava lifts the cloth. The second loaf is cut, and open inside.

    ## To shoot this
    - Two loaves, one under-proofed, both cut in half

A script whose style was chosen from the menu also says how each part is filmed, and has a strip at
the top naming every switch:

    - Format: talk + one point
    - Styles: talk, then prop or place at line 2, then talk at the call to action

    ## Line 2
    Style: prop or place
    Say: This is the tub it sleeps in.
    Show: Ava lifts the lid and tilts the tub to the lens.
    Editor: An arrow drawn from the date on the lid to the dough.
    On screen: Yesterday's dough

So each part has three columns: what is said (`Say`), what the person does (`Show`), and what the
editor puts on screen (`On screen` for words to read, `Editor` for anything else laid over or cut
in). `strip` works the strip out from the tags, and the checker holds the header to it. A script
with no tags is read exactly as it always was.

The three parts of the opening (the words on screen, the first picture, the first spoken line)
sit together under one promise so they can be checked against each other. `Say` is what goes to
the teleprompter. `Show` is the visual direction, and every spoken line has one. `Source` says
where a fact comes from, in the same pointer style the topic planner uses ("fact:<id>",
"proof:<id>", a file inside the brand's folder, "audience.questions_they_ask[2]").

Four header lines are the writer's own answers about the opening and the ending, for a person to
agree with: `Hook subject` (the ONE thing the opening is about), `Hook question` (the ONE question
it leaves open), `Open loop` (what is seen or heard early and left unfinished, and the line that
pays it off) and `Last line` (why the last spoken line makes sense heard alone, and how it
leads back to the opening).

Anything between <!-- and --> is guidance for the writer and is ignored everywhere.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from smf.scripts import ScriptsError, menu

JOBS = ("reach", "lead_gen", "trust")
_JOB_WORDS = {"reach": "reach", "leads": "lead_gen", "lead": "lead_gen", "lead gen": "lead_gen",
              "lead-gen": "lead_gen", "lead_gen": "lead_gen", "leadgen": "lead_gen", "trust": "trust"}
JOB_NAMES = {"reach": "reach", "lead_gen": "leads", "trust": "trust"}

# How a script may end, and which jobs may use each ending. Only a leads script may point at
# something the brand sells; a reach script asks for a save, a send or a follow; a trust script
# asks a real question or asks for nothing.
CTA_KINDS = {
    "offer": ("lead_gen",), "keyword": ("lead_gen",),
    "save": ("reach",), "share": ("reach",), "follow": ("reach",),
    "question": ("trust", "lead_gen"), "none": ("trust", "lead_gen"),
}

HEADER_KEYS = ("brand", "batch", "script", "speaker", "job", "pillar", "format", "length", "hook pattern",
               "picture pattern", "styles", "hook subject", "hook question", "open loop", "last line", "platforms",
               "comes from", "proof")
_LABELS = {
    "say": "say", "says": "say", "spoken": "say",
    "show": "show", "picture": "show", "visual": "show",
    "on screen": "on_screen", "on-screen": "on_screen", "text on screen": "on_screen",
    "source": "source", "sources": "source", "style": "style", "editor": "editor",
    "promise": "promise", "kind": "kind", "offer": "offer", "keyword": "keyword",
}
_SECTION_FIELDS = {
    "opening": ("promise", "style", "on_screen", "show", "editor", "say", "source"),
    "line": ("style", "say", "show", "editor", "on_screen", "source"),
    "cta": ("kind", "style", "say", "show", "editor", "on_screen", "offer", "keyword", "source"),
}

_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_FIELD = re.compile(r"^\s*(?:[-*]\s+)?\*{0,2}([A-Za-z][A-Za-z -]{0,24}?)\*{0,2}\s*:\*{0,2}\s*(.*?)\s*$")
_BULLET = re.compile(r"^\s*(?:[-*]|\d+[.)])\s+(.*\S)\s*$")
_LENGTH = re.compile(r"(\d{1,3})")
_PLACEHOLDER = re.compile(r"\bTODO\b")


def is_filled(value):
    """A field counts once a person or a writer has replaced its placeholder."""
    return bool(value and value.strip()) and not _PLACEHOLDER.search(value)


# The lines a writer is given beside the pitch (or a long video's plan), in the order they are read.
PACKET = (("made_again", "Made again on purpose"),
          ("take", "Their take, in their own words"),
          ("questions", "What viewers will be asking, the most important first"),
          ("promise_list", "What must be true by the end"),
          ("learn_from", "Videos that did well, to learn from"),
          ("testing", "The one thing this one tests"),
          ("surprises", "Facts that beat what people expect"),
          ("proof_ids", "Proof to use"),
          ("leftovers", "Good material that did not fit"))
EMPTY = "NOT ANSWERED YET"


def packet(entry):
    """[(label, text)] for the lines of PACKET a record holds. A line nobody answered is there by name, as EMPTY.
    Nothing at all for a pitch saved before there were such lines."""
    out = []
    for key, label in PACKET if "take_ref" in entry else ():
        if key not in entry:
            continue
        value = entry[key]
        if key == "take":
            where = entry["take_ref"]
            value = '"%s" (said in %s)' % (value, where) if value else "their words are in %s" % where if where else ""
        elif not isinstance(value, str):
            value = "; ".join("%s (%s)" % (x["fact"], x["source"]) if isinstance(x, dict) else str(x) for x in value)
        out.append((label, value or EMPTY))
    return out


def as_lines(value):
    """A list of short lines, from a list or from a single line."""
    rows = value if isinstance(value, (list, tuple)) else [value]
    return [" ".join(str(x).split()) for x in rows if str(x or "").strip()]


def normalise_job(text):
    """'leads', 'lead gen' and 'lead_gen' all mean the same job. Anything else returns None."""
    return _JOB_WORDS.get(re.sub(r"\s+", " ", str(text or "").strip().lower()))


@dataclass
class Opening:
    promise: str = ""
    on_screen: str = ""
    show: str = ""
    say: str = ""
    source: str = ""
    style: str = ""
    editor: str = ""


@dataclass
class Line:
    number: int = 0
    say: str = ""
    show: str = ""
    on_screen: str = ""
    source: str = ""
    style: str = ""
    editor: str = ""


@dataclass
class CallToAction:
    kind: str = ""
    say: str = ""
    show: str = ""
    on_screen: str = ""
    offer: str = ""
    keyword: str = ""
    source: str = ""
    style: str = ""
    editor: str = ""
    present: bool = False          # was there a "Call to action" section at all


@dataclass
class Brief:
    title: str = ""
    header: dict = field(default_factory=dict)
    idea: str = ""
    opening: Opening = field(default_factory=Opening)
    lines: list = field(default_factory=list)
    cta: CallToAction = field(default_factory=CallToAction)
    shoot_notes: list = field(default_factory=list)
    problems: list = field(default_factory=list)      # trouble reading the file, in plain words

    @property
    def job(self):
        return normalise_job(self.header.get("job"))

    @property
    def speaker(self):
        return (self.header.get("speaker") or "").strip()

    @property
    def length_seconds(self):
        m = _LENGTH.search(self.header.get("length") or "")
        return int(m.group(1)) if m else None

    @property
    def platforms(self):
        return [p.strip().lower() for p in re.split(r"[,;]", self.header.get("platforms") or "") if p.strip()]

    @property
    def proof_ids(self):
        return [p.strip() for p in re.split(r"[,;]", self.header.get("proof") or "") if p.strip()]

    def spoken(self):
        """Everything said on camera, in order: [(where, text)]. A placeholder that has not been
        filled in yet is not speech, so it never reaches a word count or a teleprompter."""
        out = []
        if is_filled(self.opening.say):
            out.append(("The opening", self.opening.say))
        out += [("Line %d" % ln.number, ln.say) for ln in self.lines if is_filled(ln.say)]
        if is_filled(self.cta.say):
            out.append(("The call to action", self.cta.say))
        return out

    @property
    def unwritten(self):
        """True for a starter file nobody has filled in yet: there is nothing to check."""
        return not self.spoken()

    def spoken_words(self):
        return sum(len(text.split()) for _where, text in self.spoken())


# ----------------------------------------------------------------------------- reading
def _section_kind(heading):
    h = re.sub(r"\s+", " ", heading.strip().lower())
    if h.startswith("the one idea") or h == "one idea" or h == "idea":
        return "idea", None
    if h.startswith("opening"):
        return "opening", None
    m = re.match(r"^line\s+(\d{1,2})\b", h)
    if m:
        return "line", int(m.group(1))
    if h.startswith("call to action") or h == "cta":
        return "cta", None
    if h.startswith("to shoot this") or h.startswith("shoot notes") or h.startswith("to film this"):
        return "shoot", None
    return "other", None


def parse(text):
    """Read a script file into a Brief. Never raises on odd content: anything that could not be
    understood is described in `brief.problems`, so the person is told instead of the tool guessing."""
    brief = Brief()
    body = _COMMENT.sub("", text or "")
    kind, target = "top", None
    idea_lines = []
    seen_lines = set()

    for raw in body.splitlines():
        line = raw.rstrip()
        h = _HEADING.match(line)
        if h:
            level, heading = len(h.group(1)), h.group(2)
            if level == 1:
                if not brief.title:
                    brief.title = heading.strip()
                kind, target = "top", None
                continue
            kind, number = _section_kind(heading)
            target = None
            if kind == "opening":
                target = brief.opening
            elif kind == "cta":
                brief.cta.present = True
                target = brief.cta
            elif kind == "line":
                if number in seen_lines:
                    brief.problems.append("There are two sections called 'Line %d'. Number each line once." % number)
                seen_lines.add(number)
                target = Line(number=number)
                brief.lines.append(target)
            continue

        if not line.strip():
            continue

        if kind == "top":
            m = _FIELD.match(line)
            key = re.sub(r"\s+", " ", m.group(1).strip().lower()) if m else ""
            if m and key in HEADER_KEYS:
                brief.header[key] = m.group(2).strip()
            continue
        if kind == "idea":
            idea_lines.append(line.strip())
            continue
        if kind == "shoot":
            b = _BULLET.match(line)
            brief.shoot_notes.append(b.group(1) if b else line.strip())
            continue
        if kind == "other":
            continue

        # opening, line, cta: every line must be a labelled field
        where = {"opening": "the opening", "cta": "the call to action"}.get(kind) or "Line %d" % target.number
        m = _FIELD.match(line)
        name = _LABELS.get(re.sub(r"\s+", " ", m.group(1).strip().lower())) if m else None
        if not name or name not in _SECTION_FIELDS[kind]:
            brief.problems.append("In %s there is text with no label the tools know (\"%s\"). Start it with "
                                  "Say:, Show:, On screen:, Editor:, Style: or Source:, or it is left out of the "
                                  "checks and the teleprompter." % (where, line.strip()[:70]))
            continue
        if getattr(target, name):
            brief.problems.append("In %s, '%s' appears twice. Keep one, or start a new Line." % (where, m.group(1).strip()))
            continue
        setattr(target, name, m.group(2).strip())

    brief.idea = " ".join(idea_lines).strip()
    brief.lines.sort(key=lambda ln: ln.number)
    brief.cta.kind = brief.cta.kind.strip().lower()
    return brief


# ----------------------------------------------------------------------------- changing the words in place
EDITABLE = {"opening": ("say", "show", "editor", "on_screen", "promise"), "line": ("say", "show", "editor", "on_screen"),
            "cta": ("say", "show", "editor", "on_screen")}
_WRITTEN_LABEL = {"say": "Say", "show": "Show", "editor": "Editor", "on_screen": "On screen", "promise": "Promise"}


def sections(brief):
    """[(key, section)] for every part of a script that holds words: "opening", "line-1" ..., "cta"."""
    return ([("opening", brief.opening)] + [("line-%d" % ln.number, ln) for ln in brief.lines]
            + ([("cta", brief.cta)] if brief.cta.present else []))


def place(key):
    """Where a part is, in the words every message uses: "the opening", "line 2", "the call to action"."""
    return {"opening": "the opening", "cta": "the call to action"}.get(key) or key.replace("-", " ")


def style_of(brief, part):
    """How one part is filmed: its own tag, else what the script's type says, else ""."""
    return menu.style_name(part.style) or ("" if part.style else menu.parts(brief.header.get("format")).get("style", ""))


def is_styled(brief):
    """Does this script say how its parts are filmed? A script from before the tags does not."""
    return is_filled(brief.header.get("styles")) or any(part.style for _key, part in sections(brief))


def strip(brief):
    """Every switch of style, in order: "talk, then screen show at line 3, then talk at the call to action"."""
    out, last = [], None
    for key, part in sections(brief):
        style = menu.style_name(part.style)
        if style and is_filled(part.say) and style != last:
            out.append("%s at %s" % (style, place(key)) if out else style)
            last = style
    return ", then ".join(out)


def setups(brief):
    """The spoken parts grouped by how they are filmed: [(style, [(key, part)])], in the order each style first
    comes up. The style is "" where the script does not say."""
    groups = {}
    for key, part in sections(brief):
        if is_filled(part.say):
            groups.setdefault(style_of(brief, part), []).append((key, part))
    return list(groups.items())


def edit(text, changes):
    """The same file with some fields changed: {"line-2": {"say": "new words"}}. Everything else in it
    stays exactly as it was, notes to the writer included. An empty value takes the field out, and a
    line with nothing left in it is taken out whole. Raises ScriptsError when the change cannot be made
    cleanly; the caller then has the file it started with."""
    before = parse(text)
    parts = dict(sections(before))
    if len(parts) != len(sections(before)):
        raise ScriptsError("Two parts of this script have the same number, so a change could land in the wrong one. "
                           "Send it back and your AI will sort it out.")
    if not isinstance(changes, dict) or not changes:
        raise ScriptsError("No changed words arrived, so nothing was saved.")
    wanted = {}
    for key, fields in changes.items():
        allowed = EDITABLE.get(str(key).split("-")[0], ())
        if key not in parts or not isinstance(fields, dict) or any(
                f not in allowed or not isinstance(v, str) for f, v in fields.items()):
            raise ScriptsError("That change does not fit this script, so nothing was saved.")
        for name, value in fields.items():
            value = " ".join(value.split())                 # a field is one line in the file
            if "<!--" in value or "-->" in value:
                raise ScriptsError("The marks <!-- and --> hide words from the checks, so they cannot be used in a "
                                   "script. Nothing was saved.")
            wanted[(key, name)] = value
    gone = {key for key, part in parts.items() if key.startswith("line-")
            and not any(wanted.get((key, f), getattr(part, f)) for f in EDITABLE["line"])}

    raw = (text or "").splitlines()
    # Notes to the writer hold sample labels. Blank them, keeping every line where it is.
    seen = _COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m.group()), "\n".join(raw)).split("\n")
    out, key, left = [], None, {}

    def close():
        """The section is over: add the fields it did not have yet, after its last written line."""
        extra = ["%s: %s" % (_WRITTEN_LABEL[f], left[f]) for f in left if left[f]]
        if extra and key not in gone:
            at = len(out)
            while at and not out[at - 1].strip():
                at -= 1
            out[at:at] = extra
        left.clear()

    for i, line in enumerate(seen):
        h = _HEADING.match(line)
        if h:
            close()
            kind, number = _section_kind(h.group(2)) if len(h.group(1)) > 1 else (None, None)
            key = {"opening": "opening", "cta": "cta", "line": "line-%s" % number}.get(kind)
            left.update({f: v for (k, f), v in wanted.items() if k == key})
        if key in gone:
            continue
        m = _FIELD.match(line) if key and not h else None
        name = _LABELS.get(re.sub(r"\s+", " ", m.group(1).strip().lower())) if m else None
        if name in left:
            value = left.pop(name)
            if value:
                out.append("%s: %s" % (m.group(1).strip(), value))
            continue
        out.append(raw[i])
    close()
    new = "\n".join(out).rstrip("\n") + "\n"
    if is_filled(before.header.get("styles")) and before.header["styles"] == strip(before):
        new = _with_strip(new)                              # a line taken out can move or remove a switch

    # Read it back: the parts asked for hold the new words, and nothing else moved.
    after = dict(sections(parse(new)))
    for k, part in parts.items():
        if k in gone:
            continue
        for f in _SECTION_FIELDS[k.split("-")[0]]:
            if k not in after or getattr(after[k], f) != wanted.get((k, f), getattr(part, f)):
                raise ScriptsError("That change could not be written into the script cleanly, so nothing was saved. Send "
                                   "it back with a note and your AI will make it.")
    return new


def _with_strip(text):
    """The same file with its header strip saying what its tags say now."""
    lines, now = text.split("\n"), strip(parse(text))
    for i, line in enumerate(lines):
        m = _FIELD.match(line)
        if m and m.group(1).strip().lower() == "styles":
            lines[i] = "- Styles: %s" % now
            break
    text = "\n".join(lines)
    if parse(text).header.get("styles", "") != now:
        raise ScriptsError("That change could not be written into the script cleanly, so nothing was saved. Send "
                           "it back with a note and your AI will make it.")
    return text


# ----------------------------------------------------------------------------- writing
def _field_line(label, value):
    return "%s: %s" % (label, value) if value else None


def render(brief):
    """The file for a Brief. parse(render(b)) gives the same script back."""
    out = ["# %s" % (brief.title or "Untitled script"), ""]
    for key in HEADER_KEYS:
        if brief.header.get(key):
            out.append("- %s: %s" % (key[0].upper() + key[1:], brief.header[key]))
    out += ["", "## The one idea", "", brief.idea or "", "", "## Opening", ""]
    o = brief.opening
    out += [x for x in (_field_line("Promise", o.promise), _field_line("Style", o.style),
                        _field_line("On screen", o.on_screen), _field_line("Show", o.show),
                        _field_line("Editor", o.editor), _field_line("Say", o.say), _field_line("Source", o.source)) if x]
    for ln in brief.lines:
        out += ["", "## Line %d" % ln.number, ""]
        out += [x for x in (_field_line("Style", ln.style), _field_line("Say", ln.say), _field_line("Show", ln.show),
                            _field_line("Editor", ln.editor),
                            _field_line("On screen", ln.on_screen), _field_line("Source", ln.source)) if x]
    c = brief.cta
    out += ["", "## Call to action", ""]
    out += [x for x in (_field_line("Kind", c.kind), _field_line("Offer", c.offer), _field_line("Keyword", c.keyword),
                        _field_line("Style", c.style), _field_line("Say", c.say), _field_line("Show", c.show),
                        _field_line("Editor", c.editor),
                        _field_line("On screen", c.on_screen), _field_line("Source", c.source)) if x]
    out += ["", "## To shoot this", ""]
    out += ["- %s" % n for n in brief.shoot_notes]
    return "\n".join(out).rstrip() + "\n"


STARTER_GUIDE = """<!--
HOW TO FILL THIS IN (this note is ignored by the tools; you can leave it or delete it)

One script, one idea. Every field is ONE line and starts with its label.
  Say:        the words spoken on camera, one thought. One to three sentences that lead into
              each other, each short enough to say in one breath.
  Show:       what the viewer sees while that is said. Every Say needs a Show.
  On screen:  a few words of text on screen (optional, except in the Opening).
  Source:     where a fact comes from: fact:<id>, proof:<id>, a file in the brand's folder,
              or audience.questions_they_ask[0]. Any line that states a number needs one.
              Write facts with digits (18 hours, not eighteen hours) so they can be checked.

The Opening's three parts (On screen, Show, Say) must all make the SAME promise, and each must
name the subject of that promise. The opening never states a fact the brand cannot back.

Four lines in the header are your own answers, and a person reads them:
  Hook subject:   the ONE thing the opening is about. If it takes two, rewrite the opening.
  Hook question:  the ONE question the opening leaves the viewer asking.
  Open loop:      what is seen or heard early and left unfinished, and which line pays it off
                  ("line 4", or "the call to action"). If it is something seen, the last shot
                  shows it finished.
  Last line:      why the last spoken line makes sense heard on its own, and how it leads
                  back to the opening when the video plays again.
Add "## Line 2", "## Line 3" and so on as you need them. Replace every TODO.
-->"""

STYLE_GUIDE = """<!--
HOW EACH PART IS FILMED
  Style:      one per part, spelled as the menu spells it. It starts as the style chosen in the
              pitch. Change it only where the script really switches to another way of filming.
  Show:       here, what the PERSON does while the words are said.
  Editor:     what the EDITOR puts on screen besides words to read: a drawing, a clip cut in, an
              arrow (optional). Leave it out when the picture is only the person. Small counts as
              words ("two arrows"); a figure in digits needs a Source, as it does anywhere.
The Styles line in the header names every switch. When a tag changes, change it to match. The
check gives you the exact line.
-->"""


def starter(title, brand_id, batch, script_id, speaker, job, pillar="", comes_from="", hook="", angle="",
            length=45, cta=None, platforms="", script_type="", opening_picture="", style="", pillar_says=(),
            packet=(), proof_ids=()):
    """A script file with the header filled in from an approved pitch and every section waiting to
    be written. The labels are already in place, so a writer fills blanks instead of inventing a layout."""
    cta = cta or {}
    head = ["# %s" % title, "",
            "- Brand: %s" % brand_id, "- Batch: %s" % batch, "- Script: %s" % script_id,
            "- Speaker: %s" % speaker, "- Job: %s" % JOB_NAMES.get(job, job)]
    if pillar:
        head.append("- Pillar: %s" % pillar)
    head += ["- Format: %s" % (script_type or "TODO (%s)" % ", ".join(menu.names())),
             "- Length: %d seconds" % length,
             "- Hook pattern: TODO (the opening pattern you chose, in a few words)",
             "- Picture pattern: TODO (the kind of first picture, by its name in playbooks/hooks.md)",
             "- Hook subject: TODO (the one thing the opening is about, in a few words)",
             "- Hook question: TODO (the one question the opening leaves the viewer asking)",
             "- Open loop: TODO (what is seen or heard early and left unfinished, and which line pays it off)",
             "- Last line: TODO (why the last spoken line makes sense heard alone, and how it leads back to the opening)"]
    if style:
        head.append("- Styles: %s" % style)
    if platforms:
        head.append("- Platforms: %s" % platforms)
    if comes_from:
        head.append("- Comes from: %s" % comes_from)
    if proof_ids:
        head.append("- Proof: %s" % ", ".join(proof_ids))
    tag = ["Style: %s" % style] if style else []
    says = ["<!--", "HOW THEY TALK ABOUT THIS PILLAR. Follow it, except where it is about another topic."] + [
        "  %s: %s" % (label, " / ".join(text.replace("--", "-").splitlines())) for label, text in pillar_says] + ["-->", ""] if pillar_says else []
    if packet:                                                  # "-->" in somebody's words would end the note early
        says += ["<!--", "WHAT YOU WRITE FROM. A line that says %s is reported, never guessed." % EMPTY] + [
            "  %s: %s" % (label, re.sub(r"-{2,}>", "->", " / ".join(text.splitlines()))) for label, text in packet] + ["-->", ""]
    out = head + ["", STARTER_GUIDE, ""] + says + ([STYLE_GUIDE, ""] if style else []) + ["## The one idea", ""]
    out.append("TODO: the single point this video makes, in one sentence.%s" % ((" Angle agreed in the pitch: " + angle) if angle else ""))
    out += ["", "## Opening", "", "Promise: TODO what the viewer will get, in a few plain words"] + tag
    out += ["On screen: %s" % (hook or "TODO"),
            "Show: %s" % (opening_picture or "TODO the first picture. It shows the subject of the promise."),
            "Say: TODO the first spoken line. It makes the same promise.",
            "", "## Line 1", ""] + tag + ["Say: TODO", "Show: TODO",
            "", "## Line 2", ""] + tag + ["Say: TODO", "Show: TODO",
            "", "## Call to action", ""]
    if cta.get("instruction"):
        out.append("<!-- Chosen for this script's job: %s%s -->"
                   % (cta["instruction"], (" The brand's own wording: \"%s\"" % cta["text"]) if cta.get("text") else ""))
    out.append("Kind: %s" % (cta.get("kind") or "TODO"))
    if cta.get("offer"):
        out.append("Offer: %s" % cta["offer"])
    if cta.get("keyword"):
        out.append("Keyword: %s" % cta["keyword"])
    if (cta.get("kind") or "") != "none":
        out += tag + ["Say: TODO", "Show: TODO"]
    out += ["", "## To shoot this", "", "- TODO what to have to hand when filming"]
    return "\n".join(out) + "\n"


# ----------------------------------------------------------------------------- fingerprints
def spoken_sha(brief):
    """A fingerprint of exactly what is said, in order. The teleprompter is made from this and
    nothing else, so a teleprompter is out of date when (and only when) this changes."""
    joined = "\n".join(re.sub(r"\s+", " ", text).strip() for _where, text in brief.spoken())
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:20]


def text_sha(text):
    """A fingerprint of a whole file, ignoring how its lines end (Windows and Mac differ)."""
    return hashlib.sha256((text or "").replace("\r\n", "\n").encode("utf-8")).hexdigest()[:20]
