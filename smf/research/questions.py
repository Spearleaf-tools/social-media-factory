"""questions.py - one ranked list of the questions people ask, built from what is already saved.

Free, and nothing is fetched. It reads, for ONE brand:

    the questions its own customers ask (its settings, and anything in Inputs/Questions)
    the follow-up questions and related searches in its saved search-results runs
    the questions inside its saved listening runs, and any demand report made from them
    a keyword export the person hands over (optional; the only source of search counts)

HOW IT RANKS, in this order, and the list says so:
    1. searches a month, when a keyword export gives a count
    2. how many separate places raised the question
    3. the brand's own customers' questions before anyone else's

A question with no search count is never given one. When nothing on the list has a count, the list
says NO SEARCH COUNTS at the top: the order then shows what was seen, not how many people search.

WHAT IT DROPS is kept in questions.json with the reason: not a question, off topic, a duplicate, or
one of the flags the YouTube question slate already uses. "Off topic" only means it shares no word
with how the brand describes itself, or with what was searched for. The brand's own questions are
never off topic.

The chosen questions go to the topic bank the way a demand report's themes do: each entry in
topic_candidates.json carries a `source_ref` back to this list. A question is a reason to talk
about something. It is never evidence for the answer.
"""
from __future__ import annotations

import os
import re

from smf import brands
from smf.research import store
from smf.research.demand_report import _pillar_hints
from smf.scripts.validate import subject_words
from smf.studio import grounding
from smf.studio.files import own_lines, read_text, relative, text_files
from smf.youtube import YouTubeError
from smf.youtube import questions as YQ

JOB = "questions"
SHOWN = 40                          # how many are printed and handed on; questions.json holds them all
NO_COUNTS = "NO SEARCH COUNTS"
OWN, SEARCH, LISTENING, KEYWORDS = "your own customers", "Google", "listening", "keyword file"

_SENTENCE = re.compile(r"(?<=[.!?\u061f])\s+|(?<=[\u3002\uff01\uff1f])|\n+")
ASKS = ("?", "\uff1f", "\u061f", "\u037e")         # the question mark in Latin, Chinese and Japanese, Arabic, and Greek letters


def _asked_in(text):
    """The question sentences in one post, as written."""
    found = [s.strip() for s in _SENTENCE.split(str(text or "")) if s.strip().endswith(ASKS)]
    return [s for s in found if 3 <= len(s.split()) <= 30 or (grounding.UNSPACED.search(s) and 5 <= len(s) <= 120)]


def _other_alphabet(text):
    """The YouTube question rules know Latin letters only. A question in other letters is judged without them."""
    return bool(grounding.OTHER_ALPHABET.search(grounding.fold(text)))


def _group(text, settings):
    if _other_alphabet(text):
        return "other letters:" + " ".join(re.findall(r"[^\W_]+", grounding.fold(text)))
    return YQ.group_key(text, settings)


def _row(question, source, place, volume=None, estimated=False):
    return {"question": " ".join(str(question).split()), "source": source, "place": place, "volume": volume,
            "estimated": estimated}


def _own(brand):
    asked = (brand.data.get("audience") or {}).get("questions_they_ask") or []
    rows = [_row(q, OWN, "audience.questions_they_ask[%d]" % i) for i, q in enumerate(asked)
            if str(q).strip() and not brands.TODO.search(str(q))]
    for path in text_files(brand.path("Inputs", "Questions")):
        rel = relative(brand, path)
        text, _cut = read_text(path)
        rows += [_row(line.lstrip("-*• ").strip(), OWN, rel) for line in own_lines(brand, rel, text) if line.endswith(ASKS)]
    return rows


def _saved(brand):
    """(rows, the words that were searched for, runs read, warnings) from this brand's saved research."""
    rows, searched, read, warnings = [], [], [], []

    def serp(folder, record):
        for q in store.read_json(brand, folder, "pages.json")["queries"]:
            searched.append(q["query"])
            rows.extend(_row(text, SEARCH, "Google: " + q["query"])
                        for text in list(q.get("people_also_ask") or []) + list(q.get("related") or []))

    def listen(folder, record):
        searched.extend((record.get("asked") or {}).get("terms") or [])
        for p in store.read_json(brand, folder, "posts.json"):
            rows.extend(_row(text, LISTENING, p.get("url") or p["id"]) for text in _asked_in(p.get("text")))

    def demand(folder, record):                     # usually the same posts again: the same link counts once
        searched.extend((record.get("asked") or {}).get("terms") or [])
        for p in store.read_json(brand, folder, "report.json")["questions"]:
            rows.extend(_row(text, LISTENING, p.get("url") or p["text"]) for text in _asked_in(p.get("text")))

    for job, reader in (("serp", serp), ("listen", listen), ("demand-report", demand)):
        for folder in store.list_runs(brand, job):
            try:
                reader(folder, store.read_run(brand, folder, job))
                read.append(store.rel(brand, folder))
            except (store.ResearchError, KeyError, TypeError, AttributeError) as e:
                why = str(e) if isinstance(e, store.ResearchError) else "It is not in the shape the Factory writes."
                warnings.append("One saved run was left out (%s): %s" % (os.path.basename(folder), why))
    return rows, searched, read, warnings


def _subject(brand, searched):
    """The words this brand is about, from its own settings and from what was searched for."""
    d = brand.data
    parts = [(d.get("business") or {}).get("what_we_do"), (d.get("business") or {}).get("industry"),
             (d.get("audience") or {}).get("who")]
    parts += list((d.get("audience") or {}).get("problems") or []) + list((d.get("audience") or {}).get("questions_they_ask") or [])
    for p in d.get("pillars") or []:
        parts += [p.get("name"), p.get("about")]
    for o in d.get("offers") or []:
        parts += [o.get("name"), o.get("what")]
    words = set()
    for text in parts + list(searched):
        if text and not brands.TODO.search(str(text)):
            words |= subject_words(str(text))
    return words


def build(brand, rows, subject, settings=None):
    """Pure: rows in, (kept and ranked, dropped with reasons) out. The same rows give the same list."""
    dropped, groups = [], {}
    for r in rows:
        text, own = r["question"], r["source"] == OWN
        flags, notes = YQ.triage(text, brand, settings)
        if r["source"] != KEYWORDS:                 # a person's or Google's whole sentence is not a broken phrase
            flags = [f for f in flags if f != "cut_off"]
        if _other_alphabet(text):
            flags = [f for f in flags if f != "too_thin"]
        if not text.endswith(ASKS) and YQ.family_of(text) == "other":
            why = "not a question"
        elif flags:
            why = "; ".join(YQ.FLAG_WORDS[f] for f in flags)
        elif not own and subject and not subject_words(text) & subject:
            why = "off topic: it shares no word with how this brand describes itself or with what was searched for"
        else:
            groups.setdefault(_group(text, settings), []).append(dict(r, notes=notes))
            continue
        dropped.append({"question": text, "source": r["source"], "why": why})

    kept = []
    for members in groups.values():
        members.sort(key=lambda r: (r["source"] != OWN, -(r["volume"] or 0), len(r["question"]), r["question"]))
        head = members[0]
        counted = [m for m in members if m["volume"] is not None]
        top = max(counted, key=lambda m: m["volume"]) if counted else {"volume": None, "estimated": False}
        for text in sorted({m["question"] for m in members} - {head["question"]}):
            dropped.append({"question": text, "source": next(m["source"] for m in members if m["question"] == text),
                            "why": "the same question as \"%s\"" % head["question"]})
        kept.append({"question": head["question"], "searches_a_month": top["volume"], "count_is_a_range": top["estimated"],
                     "places": len({m["place"] for m in members}), "sources": sorted({m["source"] for m in members}),
                     "seen_at": sorted({m["place"] for m in members})[:10], "own": head["source"] == OWN,
                     "needs_sign_off": any("needs_sign_off" in m["notes"] for m in members)})
    kept.sort(key=lambda q: (q["searches_a_month"] is None, -(q["searches_a_month"] or 0), -q["places"], not q["own"],
                             q["question"].lower()))
    for n, q in enumerate(kept, 1):
        q["id"] = "q%02d" % n
    return kept, sorted(dropped, key=lambda d: (d["why"], d["question"].lower()))


def counts_note(kept):
    known = sum(1 for q in kept if q["searches_a_month"] is not None)
    if not known:
        return ("%s. Nobody has said how many people search for any of these. The order shows how many places raised "
                "each one, not demand. A keyword export from any keyword tool adds the counts." % NO_COUNTS)
    if known < len(kept):
        return ("Search counts are known for %d of %d. The rest are listed after them with no count, which does not mean "
                "nobody searches for them." % (known, len(kept)))
    return "Search counts come from the keyword file you gave."


def candidates(brand, kept, run_dir):
    ref = store.rel(brand, run_dir)
    return [{"source_ref": "%s#%s" % (ref, q["id"]), "source_kind": "research:questions", "question": q["question"],
             "searches_a_month": q["searches_a_month"], "places": q["places"],
             "pillar_hints": [h["pillar"] for h in _pillar_hints(brand, {"label": q["question"]})],
             "needs_sign_off": q["needs_sign_off"], "status": "candidate",
             "note": "A question people asked, not a fact. The brand's answer comes from its own files and its owner."}
            for q in kept[:SHOWN]]


def render(brand, kept, dropped, subject):
    regulated = (brand.data.get("business") or {}).get("regulated", "none")
    lines = ["# Questions people ask", "", "For **%s**. %d question%s kept, %d dropped." % (
        brand.name, len(kept), "" if len(kept) == 1 else "s", len(dropped)), "", "**%s**" % counts_note(kept), ""]
    if regulated and regulated != "none":
        lines += ["> **%s works in a regulated field (%s).** People asking a question is not evidence for any answer. "
                  "Anything that touches a result, a treatment, a return or advice goes through the brand's sign-off."
                  % (brand.name, regulated), ""]
    lines += [store.RULES_OF_USE, "",
              "How it is ranked: searches a month first (when known), then how many separate places raised it, then your "
              "own customers' questions before other people's.", "",
              store.md_table(["#", "Question", "Searches a month", "Places", "Seen in", "Note"],
                             [[q["id"], q["question"],
                               "not known" if q["searches_a_month"] is None else
                               store.fmt_int(q["searches_a_month"]) + (" (low end of a range)" if q["count_is_a_range"] else ""),
                               q["places"], ", ".join(q["sources"]), "needs the sign-off" if q["needs_sign_off"] else ""]
                              for q in kept[:SHOWN]]), ""]
    if len(kept) > SHOWN:
        lines += ["Showing the first %d of %d. questions.json has them all." % (SHOWN, len(kept)), ""]
    if not subject:
        lines += ["Nothing was dropped as off topic, because this brand has not said what it does yet.", ""]
    if dropped:
        tally = {}
        for d in dropped:
            why = "a duplicate of one on the list" if d["why"].startswith("the same question") else d["why"].split(":")[0]
            tally[why] = tally.get(why, 0) + 1
        lines += ["## Dropped", "", "Each one is in questions.json with its reason.", ""]
        lines += ["- %d: %s" % (n, why) for why, n in sorted(tally.items(), key=lambda kv: (-kv[1], kv[0]))] + [""]
    lines += ["## Worksheet (your AI assistant fills this in with you)", "",
              "1. Which of these can %s answer from its own experience?" % brand.name,
              "2. Each one kept becomes a topic. `topic_candidates.json` beside this file has its `source_ref` filled in.",
              "3. Was anything dropped that belongs? Say so and add it by hand.", ""]
    return "\n".join(lines)


def make(brand, keyword_files=None, today=None):
    """Build the list and save it as a research run. Raises ResearchError, saving nothing, when no
    usable question was found."""
    brand = store.as_brand(brand)
    files = [str(p) for p in keyword_files or []]
    for path in files:
        store.refuse_another_brands(brand, path)
    try:
        settings = YQ.load_settings(brand)
        keywords, _per_file = YQ.ingest(files) if files else ([], [])
        has_counts = {f: any(r["volume"] for r in YQ.read_keywords(f)) for f in files}
    except YouTubeError as e:
        raise store.ResearchError(str(e))
    counted = {os.path.basename(f) for f, yes in has_counts.items() if yes}
    rows, searched, read, warnings = _saved(brand)
    warnings += ["%s has no search counts in it, so none are shown for its questions." % os.path.basename(f)
                 for f, yes in has_counts.items() if not yes]
    rows = _own(brand) + rows + [_row(k["keyword"], KEYWORDS, "keyword file " + k["source"],
                                      k["volume"] if k["source"] in counted else None, k["volume_estimated"])
                                 for k in keywords]
    subject = _subject(brand, searched)
    kept, dropped = build(brand, rows, subject, settings)
    if not kept:
        raise store.ResearchError("There are no questions to list for %s yet%s. Add a few questions customers really "
                                  "ask, run a search-results or listening job, or give me a keyword export.%s"
                                  % (brand.name, " (%d were read and dropped)" % len(dropped) if dropped else "",
                                     " " + " ".join(warnings) if warnings else ""))
    names = [os.path.basename(f) for f in files]
    run_dir = store.new_run_dir(brand, JOB, "questions-people-ask", today)
    store.write_json(brand, os.path.join(run_dir, "questions.json"),
                     {"counts": counts_note(kept), "questions": kept, "dropped": dropped})
    store.write_json(brand, os.path.join(run_dir, "topic_candidates.json"), candidates(brand, kept, run_dir))
    store.write_text(brand, os.path.join(run_dir, "summary.md"), render(brand, kept, dropped, subject))
    store.write_record(brand, run_dir, JOB, {"from_runs": read, "keyword_files": names},
                       extra={"returned": len(kept), "dropped": len(dropped), "warnings": warnings,
                              "cost": {"estimated_usd": 0, "note": "No cost: this only re-reads what is already saved."}})
    return {"ran": True, "folder": store.rel(brand, run_dir), "count": len(kept), "dropped": len(dropped),
            "warnings": [counts_note(kept)] + warnings}
