"""script.py - the script of one answer video, and what can be checked before anything is made.

One file per video:  Client/<brand>/Studio/answer-videos/<batch>/<name>.json

    {
      "question": "Can you freeze sourdough bread?",          exactly as it was chosen
      "chosen_from": "audience.questions_they_ask[0]",        or "<questions research folder>#q03", or
                                                              "person" when they gave it in the chat
      "title": "Can you freeze sourdough bread?",
      "description": "One or two plain sentences for under the video.",
      "lines": [
        {"who": "narrator", "part": "question", "say": "Can you freeze sourdough bread?", "picture": "ask"},
        {"who": "narrator", "part": "answer", "say": "Yes, for up to three months.", "source": "fact:freeze",
         "picture": "freezer"},
        {"who": "narrator", "part": "detail", "say": "Slice it first, so you can take out what you need."},
        {"who": "narrator", "part": "next", "say": "Next loaf you buy, freeze half of it.", "picture": "half"}
      ],
      "pictures": {"ask": {"html": "...", "css": "...", "backdrop": "...", "seconds": 4, "source": "fact:freeze"}}
    }

"who" is "narrator" on every line, or "asker" and "answerer" for two people. A line with no
"picture" keeps the one before it on screen. A picture is a free design (smf/studio/render/free.py):
its "html" goes in the area that captions never cover, and an optional "backdrop" (no words) fills the
whole frame behind it. "seconds" makes it a short movement. An optional "plan" beside "pictures" says
what they are meant to show, as for any free design. "source" is fact:<id> or proof:<id>, and
may name two, separated by a comma.
"""
from __future__ import annotations

import datetime
import os
import re

from smf.addons.answer_video import AnswerVideoError
from smf.research import store
from smf.scripts.validate import subject_words
from smf.studio import grounding, journal, topics
from smf.studio.files import as_brand, inside, read_json, write_json
from smf.studio.lint import Rules, lint_caption
from smf.video.common import norm_token, safe_name
from smf.video.montage import WORDS_PER_SECOND

FOLDER = ("Studio", "answer-videos")
PARTS = ("question", "answer", "detail", "next")
SOLO, PAIR = {"narrator"}, {"asker", "answerer"}
GAP = 0.25                      # seconds of breath after each line
ANSWER_BY = 15.0                # the full answer should be out by here
ANSWER_LATEST = 18.0            # and must be out by here
MAX_SECONDS = 180               # past this the posting tools no longer treat it as a short
RECHECK_DAYS = 180              # a fact nobody has looked at for this long is flagged
SAME_OPENING_WORDS = 4
REPEAT_WORDS = 5                # a sentence this long, said twice, is a repeat; shorter ones are just talk

_SENTENCES = re.compile(r"(?<=[.!?])\s+")
_NOT_SPEECH = {"paragraph-words", "paragraph-sentences", "char-limit", "no-tags"}
_PERSON = r"(?:customers?|clients?|patients?|guests?|students?|members?|regulars?|homeowners?|callers?)"
# A story about somebody the brand served. Said by a made voice, it has to be somebody real.
_CUSTOMER_STORY = re.compile(
    r"\b(?:a|one|another|my|our|this)\s+(?:\w+\s+){0,2}?(?:customer|client|patient|guest|student|member|regular|"
    r"homeowner|caller)\b(?=[^.?!]*\b(?:told|said|asked|came|called|wrote|had|was|got|went|tried|bought|saved|paid)\b)"
    r"|\bone\s+of\s+(?:my|our)\s+(?:\w+\s+)?%s\b"
    r"|\b(?:my|our)\s+%s\s+(?:told|said|asked|called|wrote|saved|love|loved)\b" % (_PERSON, _PERSON), re.IGNORECASE)
_NAMES_ITSELF = re.compile(r"\b(?:my name is|my name's)\s+\w+", re.IGNORECASE)


def batch_dir(brand, batch):
    return as_brand(brand).path(*FOLDER, safe_name(batch, "batch"))


def names(brand, batch):
    folder = batch_dir(brand, batch)
    if not os.path.isdir(folder):
        raise AnswerVideoError("There is no batch called '%s' yet. Start a video in it first." % batch)
    return sorted(os.path.splitext(n)[0] for n in os.listdir(folder) if n.endswith(".json") and n[0] not in "._")


def path_of(brand, batch, name):
    if safe_name(name, "video").startswith("_"):
        raise AnswerVideoError("A video's name cannot start with an underscore.")
    return os.path.join(batch_dir(brand, batch), name.strip() + ".json")


def load(brand, batch, name):
    data = read_json(path_of(brand, batch, name), "The script '%s'" % name)
    wrong = _shape(data)
    if wrong:
        raise AnswerVideoError("The script '%s' is not in the shape an answer video needs." % name, wrong)
    return data


def _shape(data):
    """What is missing or the wrong kind, so nothing later has to guess."""
    if not isinstance(data, dict):
        return ["It should be one group of settings: question, chosen_from, title, description, lines, pictures."]
    out = ["\"%s\" is missing." % k for k in ("question", "chosen_from", "title", "description")
           if not (isinstance(data.get(k), str) and data[k].strip())]
    lines, pictures = data.get("lines"), data.get("pictures")
    if not isinstance(lines, list) or not lines:
        return out + ["\"lines\" is missing."]
    if not isinstance(pictures, dict) or not all(isinstance(p, dict) for p in pictures.values()):
        return out + ["\"pictures\" should hold each picture under its own name."]
    for i, line in enumerate(lines, 1):
        if not isinstance(line, dict) or not (isinstance(line.get("say"), str) and line["say"].strip()):
            out.append("Line %d has no words to say." % i)
            continue
        if line.get("part") not in PARTS:
            out.append("Line %d needs \"part\": one of %s." % (i, ", ".join(PARTS)))
        if any(line.get(k) is not None and not isinstance(line[k], str) for k in ("source", "picture", "who")):
            out.append("Line %d: \"who\", \"source\" and \"picture\" are plain words." % i)
        elif line.get("picture") and line["picture"] not in pictures:
            out.append("Line %d shows the picture '%s', which the script does not have." % (i, line["picture"]))
    if out:
        return out
    who = {line.get("who") for line in lines}
    if who not in (SOLO, PAIR):
        out.append("\"who\" is \"narrator\" on every line, or \"asker\" and \"answerer\" for two people.")
    order = [PARTS.index(line["part"]) for line in lines]
    if order != sorted(order) or order.count(0) != 1 or order.count(3) != 1 or 1 not in order:
        out.append("The parts run in this order: one question, the answer, the useful detail, one next step.")
    if not lines[0].get("picture"):
        out.append("Line 1 needs a picture: the video opens on it.")
    if who == PAIR and lines[0]["who"] != "asker":
        out.append("With two people, the asker asks the question.")
    if who == PAIR and any(line["who"] != "answerer" for line in lines if line["part"] in ("answer", "next")):
        out.append("With two people, the answerer gives the answer and the next step.")
    return out


def start(brand, batch, name, chosen_from, question=None, pair=False):
    """A new script with its question filled in exactly as it was chosen. Never overwrites one."""
    path = path_of(brand, batch, name)
    if not re.match(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,59}$", name.strip()):      # its pictures' files are named after it
        raise AnswerVideoError("'%s' can't be used as a video's name. Use plain letters, numbers, spaces and dashes, up to "
                               "60 in all. The question itself can be in any language." % name)
    if os.path.exists(path):
        raise AnswerVideoError("There is already a script called '%s' in that batch. Nothing was changed." % name)
    if chosen_from != "person":
        question = chosen_question(brand, chosen_from)
    elif not (question or "").strip():
        raise AnswerVideoError("Give the question in the person's own words.")
    asks, answers = ("asker", "answerer") if pair else ("narrator", "narrator")
    write_json(path, {
        "question": question.strip(), "chosen_from": chosen_from, "title": question.strip(), "description": "",
        "lines": [{"who": asks, "part": "question", "say": question.strip(), "picture": "question"},
                  {"who": answers, "part": "answer", "say": "", "source": "", "picture": "answer"},
                  {"who": answers, "part": "detail", "say": "", "source": "", "picture": "detail"},
                  {"who": answers, "part": "next", "say": "", "picture": "next"}],
        "pictures": {k: {"html": "", "css": ""} for k in ("question", "answer", "detail", "next")}})
    return path


# ----------------------------------------------------------------------------- the question
def chosen_question(brand, ref):
    """The words of the question a pointer names: a row in a ranked question list, or one of the
    questions the brand's own customers ask."""
    brand, ref = as_brand(brand), str(ref or "").strip()
    folder, mark, row = ref.partition("#")
    if mark:
        path = inside(brand, folder)
        if path is None:
            raise AnswerVideoError("'%s' is not a question list inside this brand's folder." % ref)
        listed = store.read_json(brand, path, "questions.json")
        rows = listed.get("questions") if isinstance(listed, dict) else None
        for q in rows if isinstance(rows, list) else []:
            if isinstance(q, dict) and q.get("id") == row and q.get("question"):
                return q["question"]
        raise AnswerVideoError("The question list has no question '%s'." % row)
    found = topics.resolve_source_ref(brand, ref)
    if found["kind"] == "audience" and found["ok"] and ref.startswith("audience.questions_they_ask"):
        return found["detail"]
    raise AnswerVideoError("'%s' does not point at a question. Use one from the ranked question list, one of the "
                           "brand's own (audience.questions_they_ask[0]), or \"person\" for one they gave you." % ref)


def _words(text):
    return [t for t in (norm_token(w) for w in str(text).replace("-", " ").split()) if t]


def _has_run(words, run):
    return any(words[i:i + len(run)] == run for i in range(len(words) - len(run) + 1))


# ----------------------------------------------------------------------------- facts
def pointers(source):
    return [p.strip() for p in str(source or "").split(",") if p.strip()]


def figures(text):
    """Every number a viewer could check. Small numbers written in words count when they measure
    something ("three months"), and not when they only describe ("the two loaves")."""
    spoken = [n for n in grounding.spelled_numbers(text, every_size=True)
              if n["value"] >= grounding.SPELLED_CLAIM_FROM or set(n["units"]) - {grounding.COUNT}]
    return [n for n in grounding.extract_numbers(text) if not n["structural"]] + spoken + grounding.quantity_numbers(text)


def unbacked(brand, text, sources):
    """The figures in `text` that none of the named facts or proof items states."""
    held = [e for p in sources for e in grounding.resolve_source_pointer(brand, p)["numbers"] if not e.weak]
    return [n["shown"] for n in figures(text)
            if not any(e.value == n["value"] and grounding.same_kind(n["units"], e.units) for e in held)]


def _fact_rows(brand):
    path = grounding.facts_path(brand)
    data = read_json(path, "The brand's facts file") if os.path.isfile(path) else {"facts": []}
    rows = data.get("facts") if isinstance(data, dict) else data
    return data, [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _day(text):
    try:
        return datetime.date.fromisoformat(str(text or ""))
    except ValueError:
        return None


def stale_facts(brand, script, today=None):
    """Facts this script leans on that nobody has looked at lately, as sentences."""
    today, out = today or datetime.date.today(), []
    used = {p[5:].strip() for line in script["lines"] for p in pointers(line.get("source")) if p.lower().startswith("fact:")}
    for row in _fact_rows(brand)[1]:
        if str(row.get("id")) not in used:
            continue
        checked = _day(row.get("checked"))
        if checked is None or (today - checked).days > RECHECK_DAYS:
            out.append("The fact '%s' (\"%s\") %s. Open its source, see that it still says so, then mark it checked."
                       % (row["id"], str(row.get("claim"))[:80],
                          "was last checked on %s" % checked.isoformat() if checked else "has no date it was checked on"))
    return out


def mark_checked(brand, fact_id, today=None):
    """Somebody opened this fact's source today and it still says so."""
    brand = as_brand(brand)
    data, rows = _fact_rows(brand)
    row = next((r for r in rows if str(r.get("id")) == fact_id), None)
    if row is None:
        raise AnswerVideoError("%s has no fact called '%s'." % (brand.name, fact_id))
    row["checked"] = (today or datetime.date.today()).isoformat()
    write_json(grounding.facts_path(brand), data)
    return row


# ----------------------------------------------------------------------------- the check
def answer_ends(script, seconds):
    """When the last word of the answer is out. `seconds` is the length of each line's voice."""
    last = max(i for i, line in enumerate(script["lines"]) if line["part"] == "answer")
    return sum(seconds[:last + 1]) + GAP * last


def estimated_seconds(script):
    return [max(1.0, len(line["say"].split()) / WORDS_PER_SECOND) for line in script["lines"]]


def timing(script, seconds):
    """(errors, warnings) about how soon the answer is out and how long the video runs."""
    errors, warnings = [], []
    done, total = answer_ends(script, seconds), sum(seconds) + GAP * len(seconds)
    if done > ANSWER_LATEST:
        errors.append("The answer is only complete after about %d seconds. Give the whole answer in the first %d, and "
                      "move the rest into the detail." % (round(done), ANSWER_BY))
    elif done > ANSWER_BY:
        warnings.append("The answer is complete after about %d seconds; %d is better." % (round(done), ANSWER_BY))
    if total > MAX_SECONDS:
        errors.append("It runs about %d seconds. Keep it under %d." % (round(total), MAX_SECONDS))
    return errors, warnings


def needs_disclaimer(brand, script):
    rules = Rules.for_brand(brand)
    said = " ".join([line["say"] for line in script["lines"]] + [script["description"], script["title"]])
    return any(f.rule == "needs-sign-off" for f in lint_caption(said, "", rules))


def check(brand, script, today=None):
    """(errors, warnings) for one script. An error stops everything after it; a warning is for the person."""
    brand = as_brand(brand)
    rules, errors, warnings = Rules.for_brand(brand), [], []
    lines, question = script["lines"], script["question"]

    if script["chosen_from"] == "person":
        warnings.append("The question came from the chat, so nothing shows how many people ask it.")
    else:
        chosen = chosen_question(brand, script["chosen_from"])
        if _words(chosen) != _words(question):
            errors.append("The chosen question was \"%s\", and this script answers \"%s\"." % (chosen, question))
    first = _SENTENCES.split(lines[0]["say"].strip())[0]
    if not _has_run(_words(first), _words(question)):
        errors.append("Line 1 has to ask the question itself, whole, in its first sentence: \"%s\"" % question)

    every = [p for line in lines for p in pointers(line.get("source"))]
    said = {}
    texts = [("Line %d" % i, line["say"], pointers(line.get("source"))) for i, line in enumerate(lines, 1)]
    texts += [("The title", script["title"], every), ("The description", script["description"], every)]
    for where, text, sources in texts:
        for f in lint_caption(text, "", rules):
            if f.rule not in _NOT_SPEECH:
                stops = f.severity == "ERROR" or (f.rule == "sentence-words" and where.startswith("Line"))
                (errors if stops else warnings).append("%s: %s" % (where, f.detail))
        for p in sources if where.startswith("Line") else []:
            found = grounding.resolve_source_pointer(brand, p)
            if not found["pointer"] or not found["ok"]:
                errors.append("%s names '%s' as its source, and that is not a recorded fact or a proof item that may "
                              "be published." % (where, p))
        for figure in unbacked(brand, text, sources):
            errors.append("%s says \"%s\", and no fact or proof it names says that. Record the fact with its source, "
                          "or take the number out." % (where, figure))
        for claim in grounding.check_wording(text, brand, [p[6:].strip() for p in sources if p.lower().startswith("proof:")])["claims"]:
            if not claim["confirmed"] and claim["value"] is None:
                warnings.append("%s says \"%s\", and nothing in the brand's own files says so." % (where, claim["phrase"]))
        if _CUSTOMER_STORY.search(text) and not any(p.lower().startswith("proof:") for p in sources):
            errors.append("%s tells a story about a customer with no proof item behind it. A made voice never makes "
                          "up a customer: link the real one, or say it another way." % where)

    for i, line in enumerate(lines, 1):
        if "[" in line["say"] or "<" in line["say"]:
            errors.append("Line %d has brackets in its words, which could be read aloud. How a voice should sound "
                          "is set on the voice." % i)
        if line["who"] == "asker" and _NAMES_ITSELF.search(line["say"]):
            errors.append("Line %d gives the asker a name. The asker is a made voice, not a person." % i)
        for sentence in _SENTENCES.split(line["say"].strip()):
            key = " ".join(_words(sentence))
            if len(key.split()) >= REPEAT_WORDS and key in said:
                errors.append("Lines %d and %d say the same thing: \"%s\"" % (said[key], i, sentence))
            said.setdefault(key, i)
        if [x["say"].strip() for x in lines].index(line["say"].strip()) != i - 1:
            errors.append("Line %d repeats an earlier line word for word." % i)

    if not any(pointers(line.get("source")) for line in lines if line["part"] == "answer"):
        errors.append("The answer names no source. Record what it rests on as a fact, and point the answer at it.")
    topic = subject_words(" ".join([question] + [line["say"] for line in lines if line["part"] == "answer"]))
    if not subject_words(lines[-1]["say"]) & topic:
        warnings.append("The next step shares no word with the question or its answer. Is it still about what they asked, "
                        "or has it turned into selling?")
    for leaked in journal.private_overlap(brand, "\n".join(text for _w, text, _s in texts)):
        errors.append("It repeats words from a private journal entry (%s). Those never go into a video." % leaked)
    if any(f.rule == "needs-sign-off" for f in lint_caption(" ".join(t for _w, t, _s in texts), "", rules)) \
            and not rules.disclaimer:
        errors.append("These words need the brand's disclaimer on screen, and the brand has none in its settings.")
    late, notes = timing(script, estimated_seconds(script))
    return errors + late, warnings + notes + stale_facts(brand, script, today)


def check_batch(scripts):
    """Warnings about scripts that sound like each other. `scripts` is {name: script}."""
    openings, sentences, out = {}, {}, []
    for name, script in scripts.items():
        answer = next(line["say"] for line in script["lines"] if line["part"] == "answer")
        openings.setdefault(" ".join(_words(answer)[:SAME_OPENING_WORDS]), []).append(name)
        for line in script["lines"]:
            for sentence in _SENTENCES.split(line["say"].strip()):
                key = " ".join(_words(sentence))
                if len(key.split()) >= REPEAT_WORDS:
                    sentences.setdefault(key, {"say": sentence, "in": set()})["in"].add(name)
    for start_words, where in openings.items():
        if len(where) > 1:
            out.append("%s open their answers the same way (\"%s...\")." % (", ".join(sorted(where)), start_words))
    for row in sentences.values():
        if len(row["in"]) > 1:
            out.append("%s share a sentence: \"%s\"" % (", ".join(sorted(row["in"])), row["say"]))
    return out
