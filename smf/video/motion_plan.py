"""motion_plan.py - the beat file: which graphics a clip carries, tied to the words that are said.

A clip's design is `Output/video/<recording>/motion/<clip>.json`:

    {"clip": "A1", "style": "optional", "beats": [
      {"from": "cold dough is slow dough", "to": "not late", "layout": "screen",
       "cues": {"clock": "slow"}, "screen_words": "Cold, not late", "html": "...", "css": "..."}]}

For a brand whose clips get a full edit (edit_rules.py) the design covers the whole clip, `_full_problems`
holds it to that brand's rules, and beside its beats it says what the clip is about and where to go closer:

    {"clip": "A1", "idea": "...", "signature": "...", "punch": [{"from": "...", "to": "...", "zoom": 1.2}], "beats": [...]}

A ranking or tier board is a beat with "board" and "rows" and no page: smf/studio/render/boards.py
builds it, and `page_parts` gives the page of either kind.

NO TIME IS EVER WRITTEN IN THAT FILE. `from`, `to` and each cue quote words the speaker says, and
the times are worked out here from the clip report as it is now, so a re-cut moves the graphics
with no edit. `on_version` then moves them onto one version's clock.

Nothing is drawn or rendered here, and no browser is needed. `check` reads words only; what the
drawn page really looks like is checked where it is drawn.

`<clip>.check.json` beside a design remembers which beats were last found, and in which cut. It is
how a beat whose words a re-cut took away (reported and left out) is told apart from a beat that
quotes words the clip never had (refused).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
from html.parser import HTMLParser

from smf.studio import grounding
from smf.studio.render import RenderError, _brand_rules_on, boards, free, library, motion, referee
from smf.video import edit_rules, gate, overlays, sounds
from smf.video import variants as V
from smf.video.common import (Transcript, VideoError, as_brand, output_dir, read_json, safe_name, sentences_from_words,
                              stream_of, tokens_of, write_json_atomic, write_text_atomic)
from smf.video.describe import spoken_numbers

LAYOUTS = ("screen", "split", "over", "rect")
BEAT_KEYS = ("from", "to", "layout", "cues", "screen_words", "way", "look", "html", "css", "sound", "source",
             "board", "rows", "window")
LEAD = 0.1                     # a change is finished this long before its word, never after
SHORTEST, LONGEST = 1.5, 8.0
MOST_BEATS, MOST_IN_A_FULL_EDIT = 12, 20       # more than this and the command is too long for Windows
FLASH = 0.7                    # full edit: a glimpse of the speaker shorter than this is closed, not shown
FACE_MOST = 4.5                # full edit: seconds of the speaker with nothing new, before the close
PUNCHES_MOST, PUNCH_ZOOM = 3, (1.10, 1.30)
SHARE = 1.0 / 3                # no one way of showing an idea on more than about a third of the pictures
MOST_WORDS = 8
_CUE_NAME = re.compile(r"^[a-z][a-z0-9-]*$")
_TAKEN = ("w", "h", "ground", "surface", "ink", "text", "muted", "rule", "accent", "accent2",
          "stage-top", "stage-left", "stage-right", "stage-bottom", "window-top", "window-left", "window-right", "window-bottom")
_CSS_CONTENT = re.compile(r"""content\s*:\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')""", re.IGNORECASE)


class MotionError(VideoError):
    """The clip's graphics could not be prepared or checked. Worded for the person."""


# ----------------------------------------------------------------------------- where things live
def motion_dir(brand, recording, *parts):
    return output_dir(brand, recording, "motion", *parts)


def design_path(brand, recording, clip_id):
    return motion_dir(brand, recording, "%s.json" % safe_name(clip_id, "clip"))


def designed_clips(brand, recording):
    folder = motion_dir(brand, recording)
    if not os.path.isdir(folder):
        return []
    return sorted(n[:-5] for n in os.listdir(folder)
                  if n.endswith(".json") and not n.endswith(".check.json") and not n.startswith("."))


# ----------------------------------------------------------------------------- the clip as it is now
class _Recording(object):
    def __init__(self, brand, recording):
        self.brand, self.recording = as_brand(brand), recording
        self.report, _folder, self.kind = V.load_report(self.brand, recording)
        self.transcript = Transcript.load(self.brand, recording)
        if not self.transcript.word_level:
            raise MotionError("This recording's transcript has sentence times only, so graphics cannot be placed on "
                              "the words. Transcribe the recording again to get a time for every word.")
        self.policy = V.speaker_policy(self.brand, self.transcript, self.report)
        self.rules = gate.GateRules.for_brand(self.brand)

    def clip(self, clip_id):
        clips = self.report.get("clips", [])
        for c in clips:
            if str(c.get("id", "")).upper() == str(clip_id).upper():
                words, _kept_out = V.clip_words(c, self.transcript, float(self.report.get("offset") or 0.0),
                                                self.policy)
                if c.get("status") != "ok" or not words:
                    raise MotionError("Clip %s has no finished cut with words in it yet." % c.get("id"))
                return c, words
        raise MotionError("There is no clip called %s. The clips are: %s."
                          % (clip_id, ", ".join(str(c.get("id")) for c in clips) or "none"))


# ----------------------------------------------------------------------------- anchors
class _Anchor(Exception):
    def __init__(self, text, missing=False):
        Exception.__init__(self, text)
        self.missing = missing


def _find(anchor, stream, what):
    """(first word, last word) of the quoted words inside `stream`, a piece of stream_of()."""
    nth, text = None, anchor
    if isinstance(anchor, dict):
        text, nth = anchor.get("words"), anchor.get("nth")
    want = tokens_of(text, keep_numbers=True) if isinstance(text, str) else []
    if not want:
        raise _Anchor("\"%s\" has no words in it. Quote words the speaker says." % what)
    have = [t for _i, t in stream]
    hits = [(stream[i][0], stream[i + len(want) - 1][0])
            for i in range(len(have) - len(want) + 1) if have[i:i + len(want)] == want]
    if not hits:
        raise _Anchor("the words \"%s\" (\"%s\") are not said there. Quote them exactly as they are said."
                      % (text, what), missing=True)
    if nth is None:
        if len(hits) > 1:
            raise _Anchor("the words \"%s\" (\"%s\") are said %d times. Say which one, for example "
                          "{\"words\": \"%s\", \"nth\": 2}." % (text, what, len(hits), text))
        return hits[0]
    if not isinstance(nth, int) or isinstance(nth, bool) or not 1 <= nth <= len(hits):
        raise _Anchor("\"nth\" for \"%s\" has to be a number from 1 to %d." % (text, len(hits)))
    return hits[nth - 1]


def _items_said(beat, stream):
    heard = " %s " % " ".join(t for _i, t in stream)
    for row in beat["rows"]:
        if " %s " % " ".join(tokens_of(row["item"], keep_numbers=True)) not in heard:
            raise _Anchor("\"%s\" is on the board but is not said in the clip. Write each item in words that are said."
                          % row["item"], missing=True)


def _place(beat, words, stream):
    """(first word, last word, {cue: word}). `to` is looked for from `from` onward and a cue
    between the two, so "said twice" means twice where it could be meant."""
    first, first_end = _find(beat.get("from"), stream, "from")
    last = _find(beat.get("to"), [s for s in stream if s[0] >= first], "to")[1]
    last = max(last, first_end)
    inside = [s for s in stream if first <= s[0] <= last]
    cues = beat.get("cues") or {}
    if not isinstance(cues, dict):
        raise _Anchor("\"cues\" has to be a list of names, each with a word, like {\"clock\": \"slow\"}.")
    placed = {}
    for name, anchor in cues.items():
        if not _CUE_NAME.match(name) or name in _TAKEN:
            raise _Anchor("\"%s\" cannot be a cue name. Use a short new word in small letters." % name)
        placed[name] = _find(anchor, inside, name)[0]
    return first, last, placed


# ----------------------------------------------------------------------------- the words on screen
class _Shown(HTMLParser):
    BREAKS = frozenset(("br", "div", "p", "li", "ul", "ol", "tr", "td", "th", "h1", "h2", "h3", "h4", "section",
                        "text", "svg"))

    def __init__(self):
        HTMLParser.__init__(self)
        self.out, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        self.hidden += tag in ("style", "script", "title")
        if tag in self.BREAKS:
            self.out.append(" ")

    def handle_endtag(self, tag):
        self.hidden -= tag in ("style", "script", "title")
        if tag in self.BREAKS:
            self.out.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.out.append(data)


def shown_texts(beat):
    """The words the beat puts on screen: what `screen_words` says, and what its page really holds."""
    if "board" in beat:
        return boards.texts(beat)
    # shortcut: read from the markup, so CSS escapes and hidden elements are not understood; the
    # drawn page's own words are what the drawing step checks.
    parser = _Shown()
    parser.feed(str(beat.get("html") or ""))
    parser.close()
    css = str(beat.get("css") or "") + str(beat.get("html") or "")
    page = "".join(parser.out) + " " + " ".join(m.group(1)[1:-1] for m in _CSS_CONTENT.finditer(css))
    return [" ".join(t.split()) for t in (str(beat.get("screen_words") or ""), page) if t.split()]


def page_parts(kit, beat):
    """(html, css) of one beat that passed the check: a board's are built here, any other's are its own."""
    return boards.build(kit, beat) if "board" in beat else (str(beat.get("html") or ""), str(beat.get("css") or ""))


def _sound_problems(brand, sound, cues):
    """Why a beat's "sound" cannot be used: {cue: the name or the kind of an effect}."""
    if sound is None:
        return []
    if not isinstance(sound, dict):
        return ["\"sound\" has to be a cue and an effect, like {\"clock\": \"paper\"}."]
    out = ["the sound on \"%s\" has no cue of that name to land on." % cue for cue in sound if cue not in cues]
    for wanted in sound.values():
        if not isinstance(wanted, str) or not sounds.effect(brand, wanted):
            out.append("there is no effect called \"%s\". Use a name or a kind from the list of sounds, not music." % wanted)
    return out


def _word_problems(brand, texts, said, source):
    """Numbers and claims on screen that neither the clip nor the named brand fact states."""
    problems = []
    pointer = grounding.resolve_source_pointer(brand, source)
    if pointer["pointer"] and not pointer["ok"]:
        problems.append("its source \"%s\" does not point at anything in %s's files." % (source, brand.name))
    traced = spoken_numbers(said) | {e.value for e in pointer["numbers"] if not e.weak}
    heard = " %s " % " ".join(tokens_of(said, keep_numbers=True))
    joined = "\n".join(texts)
    loose = sorted(spoken_numbers(joined) - traced)
    for value in loose:
        problems.append("the number %g on screen is not said in the clip and does not come from a fact you named. "
                        "Add \"source\": \"fact:<id>\" for a fact that states it, or take it out." % value)
    for claim in grounding.check_drawn_text(brand, texts, source):
        values = spoken_numbers(claim["phrase"])
        if claim["confirmed"] or (values and (values <= traced or values & set(loose))):
            continue
        if " %s " % " ".join(tokens_of(claim["phrase"], keep_numbers=True)) not in heard:
            problems.append("\"%s\" on screen is %s, and %s." % (claim["phrase"], claim["what"], claim["why"]))
    return problems


# ----------------------------------------------------------------------------- the check
def _key(beat):
    quoted = [beat.get("from"), beat.get("to"), beat.get("cues")] + ([beat["rows"]] if "board" in beat else [])
    return json.dumps(quoted, sort_keys=True, ensure_ascii=False)


def _load_design(path, clip_id, most=MOST_BEATS):
    if not os.path.isfile(path):
        raise MotionError("Clip %s has no graphics written yet, so there was nothing to check. That is not a pass." % clip_id)
    design = read_json(path, "The graphics file for clip %s" % clip_id)
    beats = design.get("beats") if isinstance(design, dict) else None
    if not isinstance(beats, list) or not beats or not all(isinstance(b, dict) for b in beats):
        raise MotionError("The graphics file for clip %s has no beats in it, so there was nothing to check. That is "
                          "not a pass." % clip_id)
    if str(design.get("clip") or "").upper() != clip_id.upper():
        raise MotionError("The graphics file for clip %s says it is for clip '%s'." % (clip_id, design.get("clip")))
    if len(beats) > most:
        raise MotionError("Clip %s has %d beats. The most one clip can carry is %d." % (clip_id, len(beats), most))
    return design


def check_clip(brand, recording, clip_id, data=None):
    """One clip's design against the clip as it is cut now.

    {"clip", "gate", "sign_off_by", "beats": [{n, start, end, cues, layout}] on the CLIP's clock,
     "problems", "dropped", "not_said", "placements", "ok"}. A board's beat also has "board": its kind.
    `placements` is where each board puts each item, which only a person can agree to."""
    data = data or _Recording(brand, recording)
    brand = data.brand
    clip, words = data.clip(clip_id)
    cid = str(clip["id"])
    path = design_path(brand, recording, cid)
    E = edit_rules.rules(brand)
    full = E["style"] == edit_rules.FULL
    design = _load_design(path, cid, MOST_IN_A_FULL_EDIT if full else MOST_BEATS)

    record_path = path[:-len(".json")] + ".check.json"
    try:
        record = read_json(record_path, "The last check")["beats"] if os.path.isfile(record_path) else {}
    except (VideoError, KeyError, TypeError):
        record = {}                                        # no memory only makes the check stricter

    said = " ".join(w["word"] for w in words)
    cut = hashlib.sha256(json.dumps([said, clip.get("pieces")]).encode("utf-8")).hexdigest()[:16]
    stream = stream_of([w["word"] for w in words], keep_numbers=True)
    heard = {t for _i, t in stream}
    problems, dropped, placed, not_said, placements = [], [], [], [], []
    status, gate_reasons = V._gate_of(clip, data.rules, brand)
    if status == gate.DROP:
        problems.append("Clip %s cannot be used: %s." % (cid, "; ".join(gate_reasons) or "it is marked DROP"))
    previous_end, previous_word, found = 0.0, -1, {}

    for n, beat in enumerate(design["beats"], start=1):
        name = "Beat %d" % n
        unknown = sorted(k for k in beat if k not in BEAT_KEYS)
        if unknown:
            problems.append("%s: %s is not something a beat can have." % (name, ", ".join("\"%s\"" % k for k in unknown)))
        board = "board" in beat
        wrong = boards.problems(beat) if board else ["\"rows\" belong to a \"board\": say which kind."] if "rows" in beat else []
        if wrong:
            problems += ["%s: %s" % (name, w) for w in wrong]
            continue
        if beat.get("layout") not in LAYOUTS:
            problems.append("%s: \"layout\" has to be one of %s." % (name, ", ".join(LAYOUTS)))
        elif beat["layout"] in ("split", "rect") and data.report.get("made_with") == V.FACE_AND_SCREEN:
            problems.append("%s: this clip already shows a screen and a face, and \"%s\" would crop it to the face. Use "
                            "\"screen\", or \"over\"." % (name, beat["layout"]))
        if "window" in beat:
            problems += ["%s: %s" % (name, p) for p in _window_problems(beat)]

        texts = shown_texts(beat)
        most = max([len([w for w in t.split() if any(c.isalnum() for c in w)]) for t in texts] or [0])
        if most > MOST_WORDS:
            problems.append("%s: it puts %d words on screen. The most is %d." % (name, most, MOST_WORDS))
        if texts:
            problems += ["%s: %s" % (name, p) for p in _word_problems(brand, texts, said, beat.get("source"))]
            verdict = gate.check("\n".join(texts), data.rules)
            if verdict.status == gate.DROP:
                problems.append("%s: the words on screen make a claim %s never publishes (%s)."
                                % (name, brand.name, "; ".join(verdict.reasons)))
            elif verdict.status == gate.HOLD:
                status = status if status == gate.DROP else gate.HOLD
                gate_reasons.append("%s needs the disclaimer and a sign-off (%s)" % (name, "; ".join(verdict.reasons)))
            try:
                _brand_rules_on(brand, name, texts)
            except RenderError as e:
                problems.append(str(e))
            for raw in " ".join(texts).split():
                if any(t not in heard for t in tokens_of(raw, keep_numbers=True)) and raw not in not_said:
                    not_said.append(raw)

        try:
            if board:
                _items_said(beat, stream)
            first, last, cues = _place(dict(beat, cues=boards.cues(beat)) if board else beat, words, stream)
        except _Anchor as e:
            before = record.get(_key(beat))
            if e.missing and before and before.get("cut") != cut:
                dropped.append("%s (\"%s\") is left out: its words are no longer in the clip since it was cut again.%s"
                               % (name, beat.get("from") if isinstance(beat.get("from"), str)
                                  else beat["from"].get("words"),
                                  " It was the opening, so the clip now opens differently." if before.get("opens") else ""))
                found[_key(beat)] = before
            else:
                problems.append("%s: %s" % (name, e))
            continue
        start = max(0.0, words[first]["start"] - LEAD, previous_end)
        if full and n == 1 and start < motion.AT_ONCE:
            start = 0.0
        end = words[last]["end"]
        if first <= previous_word:
            problems.append("%s starts on words the beat before it is still using, or comes before it. Beats go in "
                            "the order they are said and may not overlap." % name)
        previous_word, previous_end = max(previous_word, last), max(previous_end, end)
        longest = motion.BOARD_MAX if board else LONGEST
        if full and not board:
            longest = E["picture_most"]
        shortest = motion.SPOKEN_MIN if full else SHORTEST
        if not shortest <= end - start <= longest:
            problems.append("%s lasts %.1f seconds. A %s lasts from %g to %g seconds."
                            % (name, end - start, "board" if board else "beat", shortest, longest))
        at = {k: round(max(0.0, words[i]["start"] - LEAD - start), 3) for k, i in cues.items()}
        problems += ["%s: %s" % (name, p) for p in _sound_problems(brand, beat.get("sound"), at)]
        placed.append({"n": n, "layout": beat.get("layout"), "start": round(start, 3), "end": round(end, 3), "cues": at})
        if board:
            placed[-1]["board"] = beat["board"]
            placements += ["%s: %s" % (name, p) for p in boards.placements(beat)]
            read = motion.read_by(boards.arrivals(beat, at)) + 2.0 / motion.FPS       # filmed in whole frames
            if read > end - start:
                problems.append("%s: the board is gone before its rows can be read. That takes %.1f seconds and it lasts "
                                "%.1f. End it on later words, or use fewer rows." % (name, read, end - start))
        found[_key(beat)] = {"cut": cut, "opens": start < overlays.GRAPHICS_HOOK_HOLD}

    if status == gate.HOLD and not ((clip.get("disclaimer") or "").strip() or data.rules.disclaimer):
        problems.append("Clip %s is on HOLD and %s has no disclaimer written. Add it in the brand's settings."
                        % (cid, brand.name))
    if not placed and not problems:
        problems.append("None of the beats are in clip %s any more, so there was nothing to check. That is not a pass."
                        % cid)
    punches = []
    if design.get("punch") and data.report.get("made_with") == V.FACE_AND_SCREEN:
        problems.append("This clip already shows a screen and a face, so going closer would cut one of them. Leave \"punch\" out.")
    elif design.get("punch"):
        punches, wrong = _punches(design["punch"], placed, words, stream)
        problems += wrong
    if full and placed:
        close_gaps(placed)
        if not problems:
            problems += _full_problems(design, placed, punches, V.planned_length(clip), E, dropped)
            if not_said and not any(b.get("source") for b in design["beats"]):
                problems.append("These words are on screen and are not said in the clip: %s. A full edit shows the speaker's "
                                "own words." % ", ".join(not_said))
    if not problems:
        write_json_atomic(record_path, {"schema": 1, "beats": found})
    return {"clip": cid, "full": full, "punches": punches, "gate": status, "gate_reasons": gate_reasons,
            "sign_off_by": (clip.get("sign_off_by") or "").strip() or data.rules.sign_off_by,
            "beats": placed, "problems": problems, "dropped": dropped, "not_said": not_said,
            "placements": placements, "ok": not problems}


def _window_problems(beat):
    """Why the place a "rect" beat gives the speaker cannot be used: [left, top, width, height] in pixels."""
    w = beat["window"]
    if beat.get("layout") != "rect":
        return ["\"window\" is only for the \"rect\" layout."]
    if not (isinstance(w, list) and len(w) == 4 and all(isinstance(v, int) and not isinstance(v, bool) for v in w)
            and w[0] >= 0 and w[1] >= SPLIT_LEAST and w[2] >= 400 and w[3] >= 400
            and w[0] + w[2] <= overlays.CANVAS_W and w[1] + w[3] <= overlays.CANVAS_H and not (w[2] % 2 or w[3] % 2)):
        return ["\"window\" is where the speaker is: [left, top, width, height] in even whole pixels, at least 400 each way, "
                "inside the frame and no higher than %d." % SPLIT_LEAST]
    return []


SPLIT_LEAST = 560              # above this there is no room left for a drawing with words


def _punches(wanted, placed, words, stream):
    """(the close-ups on the clip's clock, problems). A close-up is of the speaker, so it may not touch a graphic."""
    if not isinstance(wanted, list) or len(wanted) > PUNCHES_MOST or not all(isinstance(p, dict) for p in wanted):
        return [], ["\"punch\" is a list of up to %d close-ups, like [{\"from\": \"...\", \"to\": \"...\", \"zoom\": 1.2}]." % PUNCHES_MOST]
    out, problems = [], []
    for n, p in enumerate(wanted, start=1):
        zoom = p.get("zoom", 1.2)
        if set(p) - {"from", "to", "zoom"} or isinstance(zoom, bool) or not isinstance(zoom, (int, float)) \
                or not PUNCH_ZOOM[0] <= zoom <= PUNCH_ZOOM[1]:
            problems.append("Close-up %d has \"from\", \"to\" and a \"zoom\" from %g to %g." % (n, PUNCH_ZOOM[0], PUNCH_ZOOM[1]))
            continue
        try:
            first, last, _cues = _place(p, words, stream)
        except _Anchor as e:
            problems.append("Close-up %d: %s" % (n, e))
            continue
        start, end = words[first]["start"], words[last]["end"]
        end = min([b["start"] for b in placed if 0 <= end - b["start"] <= 2 * LEAD] + [end])  # a graphic may begin a breath early
        if any(b["start"] < end and start < b["end"] for b in placed) or any(q["start"] < end and start < q["end"] for q in out):
            problems.append("Close-up %d is on words that a graphic or another close-up already covers." % n)
            continue
        following = min([b["start"] for b in placed if b["start"] >= end - 0.001] or [end])
        out.append({"start": round(start, 3), "end": round(following if following - end < FLASH else end, 3), "zoom": zoom})
    return out, problems


def close_gaps(beats):
    """In a full edit, a glimpse of the speaker between two graphics is a flicker: the first one stays until the next."""
    for b, after in zip(beats, beats[1:]):
        if after["start"] - b["end"] < FLASH:
            b["end"] = after["start"]
    return beats


def too_often(used, what):
    """One plain sentence for each way (or look) that carries more than its share of the pictures."""
    return ["%d of the %d pictures use the same %s (%s). Show one of the ideas differently."
            % (used.count(value), len(used), what, value)
            for value in sorted({u for u in used if u}) if len(used) >= 3 and used.count(value) > math.ceil(len(used) * SHARE)]


def _full_problems(design, placed, punches, length, E, dropped):
    """What keeps this design from being a full edit by the brand's own rules (edit_rules.py), in plain sentences."""
    out = ["Say what this clip has of its own: \"%s\" is missing (%s)." % (key, what) for key, what in
           (("idea", "the one thing it says"), ("signature", "the picture made only for this clip")) if not str(design.get(key) or "").strip()]
    if dropped:
        out.append("A full edit has no holes. Design the part where a graphic was left out again.")
    if placed[0]["start"] > 0:
        out.append("The first graphic starts at %.1f seconds. A full edit opens on frame one, with the title." % placed[0]["start"])
    ends = [0.0] + [b["end"] for b in placed]
    gaps = [(a, b) for a, b in zip(ends, [b["start"] for b in placed] + [length]) if b - a > 0.001]
    close = length - placed[-1]["end"]
    low, high = E["close_seconds"]
    if not low - 0.1 <= close <= high + 0.1:
        out.append("The speaker is alone for the last %.1f seconds. This brand's clips end with %g to %g." % (close, low, high))
    share, (low, high) = sum(b - a for a, b in gaps) / length, E["face_share"]
    if not low - 0.01 <= share <= high + 0.01:
        out.append("The speaker alone is %.0f%% of the clip. This brand's clips keep it from %.0f%% to %.0f%%."
                   % (share * 100, low * 100, high * 100))
    lead = sum(b["end"] - b["start"] for b in placed if b["layout"] in ("screen", "rect")) / length
    if lead < E["picture_share"] - 0.01:
        out.append("The picture leads (\"screen\" or \"rect\") for %.0f%% of the clip, and this brand wants at least %.0f%%."
                   % (lead * 100, E["picture_share"] * 100))
    for a, b in gaps:
        if b < length - 0.001 and b - a > FACE_MOST:
            out.append("The speaker is on screen for %.1f seconds from %.1f. That is too long before the close." % (b - a, a))
    for b, after in zip(placed, placed[1:]):
        if b["layout"] == after["layout"] and after["start"] - b["end"] < 0.001:
            out.append("Beats %d and %d follow each other in the same layout (%s). Change one, so the eye resets."
                       % (b["n"], after["n"], b["layout"]))
    news = sorted({0.0, length - close} | {t for b in placed for t in [b["start"], b["end"]] + [b["start"] + c for c in b["cues"].values()]}
                  | {t for p in punches for t in (p["start"], p["end"])})
    for a, b in zip(news, news[1:]):
        if b - a > E["change_every"] + 0.05:
            out.append("Nothing new happens for %.1f seconds from %.1f. This brand changes something at least every %g."
                       % (b - a, a, E["change_every"]))
    drawn = [design["beats"][b["n"] - 1] for b in placed if not b.get("board")]
    unnamed = [b["n"] for b in placed if not b.get("board") and design["beats"][b["n"] - 1].get("way") not in free.WAYS]
    if unnamed:
        out.append("Beats %s need a \"way\": how the idea is shown, by a name from playbooks/words-to-pictures.md."
                   % ", ".join(map(str, unnamed)))
    out += too_often([b.get("way") for b in drawn], "way")
    effects, (low, high) = sum(len(b.get("sound") or {}) for b in design["beats"]), E["effects"]
    if not low <= effects <= high:
        out.append("It has %d sound effects. This brand's clips have %d to %d." % (effects, low, high))
    return out


def check(brand, recording, clip_ids=None):
    """check_clip for each clip named, or for every clip that has a graphics file."""
    data = _Recording(brand, recording)
    ids = clip_ids or designed_clips(data.brand, recording)
    if not ids:
        raise MotionError("No graphics have been written for '%s' yet, so there was nothing to check. That is not a "
                          "pass." % recording)
    out = []
    for cid in ids:
        try:
            out.append(check_clip(data.brand, recording, cid, data))
        except VideoError as e:
            out.append({"clip": cid, "gate": "", "beats": [], "problems": [str(e)], "dropped": [], "not_said": [],
                        "placements": [], "ok": False})
    return out


def on_version(beats, recipe, length):
    """Placed beats moved onto ONE version's clock (its trimmed head and faster pace), by the same
    function the captions use. `length` is the clip's own length in seconds."""
    head = recipe["trim_seconds"] if recipe["trim"] == "head" else 0.0
    tail = recipe["trim_seconds"] if recipe["trim"] == "tail" else 0.0
    length_out = max(0.5, length - head - tail) / recipe["speed"]
    out = []
    for beat in V.retimed(beats, head, recipe["speed"], length_out):
        source = next(b for b in beats if b["n"] == beat["n"])
        cues = {k: round(max(0.0, (source["start"] + t - head) / recipe["speed"] - beat["start"]), 3)
                for k, t in source["cues"].items()}
        out.append(dict(beat, cues=cues))
    return out


# ----------------------------------------------------------------------------- lookalikes
def main_beat(placed):
    """The beat whose picture stands for the clip: the one seen longest, the earlier one on a tie."""
    return max(placed, key=lambda b: b["end"] - b["start"])


def lookalikes(pictures, earlier=()):
    """Whether any clip's main picture is one the viewer has as good as seen before.

    Both are lists of {"clip": the name a person knows it by, "body": anything that is the same for
    clips of one recording that share a body, "file": the still of its main_beat}. `pictures` is this
    batch, each compared with the rest and with `earlier`, the clips already approved. Clips of ONE
    body share their graphics on purpose and are never compared, which also leaves out a clip's own
    earlier approval.
    Returns {"must_fix", "notes", "not_compared": plain sentences, "compared": pairs, "ok"}."""
    out = {"must_fix": [], "notes": [], "not_compared": [], "compared": 0}
    marked = []
    for new, rows in ((True, pictures), (False, earlier)):
        for row in rows:
            try:
                marked.append((new, row, referee.fingerprint(row["file"])))
            except Exception:                               # missing, damaged, or the imaging library is not there
                out["not_compared"].append("The main picture of %s could not be opened, so it was not compared with the "
                                           "others." % row["clip"])
    for i, (new, a, mark_a) in enumerate(marked):
        for _new, b, mark_b in marked[i + 1:] if new else ():
            if a["body"] == b["body"]:
                continue
            out["compared"] += 1
            if referee.difference(mark_a, mark_b) <= referee.NEAR_DUPLICATE:
                out["must_fix"].append("%s and %s have almost the same main picture. Someone who sees both would take them "
                                       "for one video repeated. Design another picture for one of them."
                                       % (a["clip"], b["clip"]))
            elif referee.look_distance(mark_a, mark_b) <= referee.ALIKE and referee.same_layout(mark_a, mark_b):
                out["notes"].append("%s and %s have different pictures in the same layout and colours. Fine if that is on "
                                    "purpose." % (a["clip"], b["clip"]))
    if not out["compared"]:
        out["not_compared"].append("There were no two clips to compare, so nobody has checked whether this looks like "
                                   "another one. That is not a pass.")
    out["ok"] = not out["must_fix"] and not out["not_compared"]
    return out


# ----------------------------------------------------------------------------- the contract
def stage_for(brand, clip, rules, status):
    """(left, top, right, bottom) words must stay inside, on a full-frame version: clear of every
    app's buttons, and above the caption strip, which sits higher when there is a disclaimer."""
    held = status == gate.HOLD and rules.disclaimer_on_screen
    text = ((clip.get("disclaimer") or "").strip() or rules.disclaimer) if held else ""
    return overlays.stage(overlays.look_for(brand) if text else None, text)


def _full_edit_rules(E, clip, brand_book):
    """The part of the contract only a brand with a full edit gets: its numbers, then its own page."""
    percent = tuple(round(v * 100) for v in E["face_share"])
    return ["", "## The full edit",
            "- Beat 1 starts on the first word and carries the title, \"%s\", whole, from the first frame." % (
                " ".join(str(clip.get("on_screen_text") or "").split()) or "none yet: write it in the cut list"),
            "- Beats follow each other with no hole: where no beat is, the speaker is seen alone. That is %d%% to %d%% of the "
            "clip, and the last %g to %g seconds." % (percent + tuple(E["close_seconds"])),
            "- The picture leads (screen or rect) for at least %d%%. Two beats in a row never share a layout." % round(E["picture_share"] * 100),
            "- Something new at least every %g seconds: a beat, a cue or a close-up. Nothing stands still for %g."
            % (E["change_every"], E["still_most"]),
            "- Every word on screen is one the speaker says in this clip. The captions rest while a graphic with words is up, so its "
            "words are what a silent viewer reads: put the ones that carry the sentence on it.",
            "- Each beat names its \"way\" from playbooks/words-to-pictures.md, and no way carries over a third of them.",
            "- Beside \"beats\": \"idea\" (the one thing the clip says), \"signature\" (the picture made only for it) and \"punch\", "
            "one or two close-ups where the speaker is alone: [{\"from\": \"...\", \"to\": \"...\", \"zoom\": 1.2}]."
            ] + (["", "## This brand's own page about its videos", "", brand_book] if brand_book else [])


def write_contract(brand, recording, clip_id, data=None):
    """The one page the graphics for a clip are written from. Returns its path."""
    data = data or _Recording(brand, recording)
    brand = data.brand
    clip, words = data.clip(clip_id)
    cid = str(clip["id"])
    status, _reasons = V._gate_of(clip, data.rules, brand)
    if status == gate.DROP:
        raise MotionError("Clip %s is marked DROP, so it gets no graphics." % cid)
    E, brand_book = edit_rules.rules(brand), edit_rules.rulebook(brand)
    full, dressed = E["style"] == edit_rules.FULL, edit_rules.dressed(brand)
    visual = dressed.data.get("visual") or {}
    style = str(visual.get("picture_style") or "").strip()
    fonts = visual.get("fonts") or {}
    left, top, right, bottom = stage_for(brand, clip, data.rules, status)
    looks = ["- %s: %s" % (row["name"], row["about"]) for row in library.list_looks(brand)]
    looks += ["- recently drawn: %s" % row["name"] for row in library.recent_designs(brand) if row["name"]]
    facts, _notes = grounding.load_facts(brand)
    out = ["# Graphics for clip %s, %s" % (cid, brand.name), "",
           ("This brand's clips get a full edit: design the whole clip, from the first frame to the last. Read "
            "playbooks/full-edit.md first." if full else
            "Design only the moments that need a picture. Everywhere else the speaker is seen.")
           + " The Factory places the video, the captions and any disclaimer.", "",
           "## What is said, word for word", ""]
    out += ["    " + s["text"] for s in sentences_from_words(words)]
    out += ["", "## The stage",
            "The frame is 1080 by 1920. All words stay between left %d, top %d, right %d and bottom %d, given to "
            "your page as --stage-left, --stage-top, --stage-right and --stage-bottom." % (left, top, right, bottom),
            "", "## The look",
            "Style: %s" % (style or "none written. Use the brand's fonts and colours, and ask the person once what "
                                    "style they like, offering a default."),
            "Colours: " + ", ".join("--%s %s" % (k, v) for k, v in sorted(dressed.colours.items()) if v),
            "Fonts: " + (", ".join("%s %s" % (k, v) for k, v in sorted(fonts.items()) if v) or "the built-in ones"),
            "Saved looks:"] + (looks or ["- none yet"])
    out += ["", "## Facts you may name", ""]
    out += ["- fact:%s  %s" % (f["id"], f["claim"]) for f in facts] or ["- none on file"]
    out += ["", "## Rules",
            "- A picture of the idea, not a card repeating the caption. Cover the words: does it still say it?",
            "- One object that keeps changing is better than a new picture each time.",
            "- Show the first state as the idea begins and change it on the word.",
            "- The face comes back for the reassurance, the point and the ask.",
            "- %d words or fewer on screen. No number or claim that is not said in the clip or in a fact above."
            % MOST_WORDS,
            "- A drawn amount is a claim too: twelve loaves on a shelf says twelve.",
            "- %d beats at most, each %g to %g seconds, in the order they are said, never overlapping."
            % ((MOST_IN_A_FULL_EDIT, motion.SPOKEN_MIN, E["picture_most"]) if full else (MOST_BEATS, SHORTEST, LONGEST)),
            "- %s: \"sound\": {\"clock\": \"paper\"} puts one effect on a cue. Never two within %g seconds."
            % (("%d to %d sounds in the clip, on new sections and the signature moment" % tuple(E["effects"]), 1.5) if full else
               ("No sound unless it marks the moment the meaning changes", 4)),
            "- Never write a time. The page gets each cue as a CSS time, unit included (1.2s): animation-delay:var(--clock), or calc(var(--clock) - .3s).",
            ] + (_full_edit_rules(E, clip, brand_book) if full else []) + ["", "## Layouts",
            "- screen: the graphic fills the frame and the voice goes on.",
            "- split: the graphic above, the speaker below. The page ends at --window-top (%d pixels down): draw nothing "
            "below that. Its words end a little higher, and --stage-bottom says where." % overlays.SPLIT_TOP,
            "- over: a see-through graphic on the footage, words only above the head or below the chin.",
            "- rect: the graphic fills the frame round the speaker, who is in a window with round corners. Words go above it. "
            "\"window\": [left, top, width, height] moves it; the page gets --window-left, -top, -right and -bottom.",
            "", "## A ranking or a tier list",
            "When the speaker ranks or grades things, do not design a page. Write a board and the Factory draws it. Each "
            "row appears on its \"cue\" and stays, so end the board at least a second after the last one. Every \"item\" is "
            "words that are said. A \"rank\" board counts from the top row down, whatever order they are said in. A \"tier\" "
            "board's rows also have a \"tier\": %s. \"screen_words\" is its heading. From %d rows to %d on a screen board or "
            "%d on a split one, and up to %d seconds."
            % (", ".join(boards.TIERS), boards.LEAST_ROWS, boards.MOST_ROWS["screen"], boards.MOST_ROWS["split"],
               motion.BOARD_MAX), "",
            "    %s" % json.dumps({"from": "first words", "to": "last words", "layout": "screen", "board": "tier",
                                   "screen_words": "few words", "rows": [{"item": "words said", "tier": "A",
                                                                         "cue": "one word"}]}),
            "", "## Save it as `%s`" % os.path.basename(design_path(brand, recording, cid)),
            "In the recording's motion folder, in this shape. \"from\", \"to\" and each cue quote words from above. "
            "Words said more than once are written {\"words\": \"...\", \"nth\": 2}.", "",
            "    %s" % json.dumps({"clip": cid, "beats": [{
                "from": "first words of the moment", "to": "its last words", "layout": "screen",
                "cues": {"clock": "one word"}, "screen_words": "few words", "way": "borrowed-scene",
                "look": "scene", "html": "...", "css": "..."}]}),
            "", "Then run the motion check and fix what it refuses.", ""]
    path = motion_dir(brand, recording, "contracts", "%s.md" % safe_name(cid, "clip"))
    write_text_atomic(path, "\n".join(out))
    return path
