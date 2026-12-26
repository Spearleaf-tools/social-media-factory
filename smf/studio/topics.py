"""topics.py - what the brand will talk about, decided by a person, grounded in the brand's own material.

Code never invents a topic. It does three things:

  1. GATHERS the planning inputs from the brand itself: its pillars, the problems and questions
     its audience has, its offers, what is written under Brand/, and the question files under
     Inputs/Questions. The assistant proposes topics FROM that, and says where each one came from.
  2. STORES the decisions. Each topic is proposed, then approved, cut, or sent back for revision.
  3. CHECKS that every approved topic says where in the brand's material it comes from
     (`source_ref`). A topic with no source cannot be approved, and only approved topics get written.

Where things live, all inside the brand's folder:
    Studio/topic-bank.json            ideas kept for later, across runs
    Studio/runs/<run>/topics.json     the topics for one run of work (a week, a campaign)

A topic record:
    {"topic_id": "flat-loaf", "title": "Why a loaf comes out flat", "status": "proposed",
     "lane": "evergreen", "pillar": "sourdough-at-home",
     "source_ref": "audience.questions_they_ask[1]", "proof_ids": ["PRF-0001"],
     "platform_shapes": {"linkedin": "three-tips"}, "note": ""}

`source_ref` is free text, because good ideas also come from a phone call or a comment. When it
LOOKS like a pointer into the brand's files (a path, "pillar:<id>", "offer:<id>", "proof:<id>",
"fact:<id>", "journal:<entry id>", "step:<id>", "mistake:<id>", "audience.questions_they_ask[2]", "customer_journey") it is
checked, and a pointer to nothing is reported. A pointer to a PRIVATE journal entry is refused: private thinking is never a post.

The owner's influences (the people who inspire them) are shown to planning for two things: the
subject areas the owner cares about, and structure and format. Never their words, titles,
catchphrases, frameworks or signature ideas. A topic an influence suggested records it in
`inspired_by`, but an influence is never a topic's source: an approved topic inspired by one must
point at the owner's own view, in their own words, in their journal.
"""
from __future__ import annotations

import calendar
import os
import re
import unicodedata
from datetime import date, timedelta

from smf.research import store
from smf.scripts import audit
from smf.studio import grounding
from smf.studio import journal
from smf.studio.files import (StudioError, as_brand, inside, locked, own_text, read_json, read_text, relative,
                              text_files, write_json)

STATUSES = ("proposed", "approved", "cut", "revise")
LANES = ("evergreen", "news", "opinion")
BANK_FILE = ("Studio", "topic-bank.json")
RUNS_DIR = ("Studio", "runs")
PER_FILE_CHARS = 6000
ALL_FILES_CHARS = 40000
JOURNAL_CHARS = 20000
INFLUENCE_RULE = ("Their subject areas can suggest topics the owner cares about, and how they open, pace and lay out "
                  "a piece can guide structure: never their words. Never copy their words, titles, catchphrases, "
                  "frameworks or signature ideas, and never name them in a post unless the owner asks. A topic they "
                  "inspire needs the owner's own view, saved in their journal, as its source.")

_RUN_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,60}$")
_AUDIENCE_REF = re.compile(r"^audience\.(problems|questions_they_ask|alternatives)\[(\d+)\]$")


class TopicError(StudioError):
    """A topic, or a topics file, that cannot be used as it stands."""


# ----------------------------------------------------------------------------- planning inputs
def planning_inputs(brand):
    """Everything the assistant should read before proposing topics, taken ONLY from the brand.

    Returns a dict with the brand's own answers (pillars, audience, offers), its written material
    (`material`: files under Brand/ and Inputs/Questions with the blank-template lines removed),
    what it already has (`existing_topics`, `proof`), what its last batch review said to test
    (`last_review`, or None), and `gaps`: plain sentences about what is missing, so a thin brand gets
    an honest "add this first" instead of made-up subjects."""
    brand = as_brand(brand)
    data = brand.data
    audience = data.get("audience") or {}
    pillars = [{k: v for k, v in p.items() if k != "circle" or circle(p)} for p in (data.get("pillars") or []) if isinstance(p, dict)]
    offers = [o for o in (data.get("offers") or []) if isinstance(o, dict)]

    material, used = [], 0
    written = text_files(brand.path("Brand"))
    deeper = [p for p in written if os.path.dirname(p) != brand.path("Brand")]     # kit and design notes: last, if there is room
    for files in ([p for p in written if p not in deeper], text_files(brand.path("Inputs", "Questions")), deeper):
        for path in files:
            if journal.is_journal(brand, path):
                continue                                  # read below, entry by entry, so private ones stay out
            rel = relative(brand, path)
            text, cut = read_text(path, PER_FILE_CHARS)
            body = own_text(brand, rel, text)
            if not body:
                continue                                  # an untouched template says nothing about the brand
            if used + len(body) > ALL_FILES_CHARS:
                body, cut = body[:max(0, ALL_FILES_CHARS - used)], True
            if not body:
                break
            used += len(body)
            material.append({"file": rel, "text": body, "shortened": bool(cut)})

    book = journal.load(brand)
    entries, used = [], 0
    for e in reversed(book["entries"]):                   # newest first, so a long journal keeps what is fresh
        if e["private"]:
            continue
        if used + len(e["text"]) > JOURNAL_CHARS:
            break
        used += len(e["text"])
        entries.append({"id": e["id"], "date": e["date"], "kind": e["kind"], "asked": e["asked"], "text": e["text"]})
    entries.reverse()
    journal_part = {"entries": entries, "older": "\n".join(book["older"])[:max(0, JOURNAL_CHARS - used)],
                    "private_left_out": sum(1 for e in book["entries"] if e["private"]) + len(book["private_older"]),
                    "left_out_for_length": sum(1 for e in book["entries"] if not e["private"]) - len(entries)}

    gaps = []
    existing = [dict(row, run="") for row in load_bank(brand)]
    for run in list_runs(brand):
        try:
            existing += [dict(row, run=run) for row in load_run(brand, run)]
        except StudioError:
            gaps.append("The topics of '%s' could not be read, so they are missing from the list of earlier topics." % run)
    proof = [{"proof_id": p["proof_id"], "kind": p["kind"], "title": p["title"], "may_publish": p["may_publish"]}
             for p in grounding.list_proof(brand)]
    facts, fact_notes = grounding.load_facts(brand)
    last_review, review_notes = audit.newest(brand)
    gaps += fact_notes + review_notes

    if not pillars:
        gaps.append("No content pillars yet: the three to five subjects this brand could talk about for a year.")
    if not (audience.get("problems") or audience.get("questions_they_ask")):
        gaps.append("No audience problems or questions yet. The questions real customers ask are the best topics.")
    if not offers:
        gaps.append("No offers yet, so lead-gen posts have nowhere to send a reader.")
    if not material and not entries and not book["older"]:
        gaps.append("Nothing written under Brand/ or Inputs/Questions yet beyond the blank templates.")
    if not facts and not proof:
        gaps.append("No verified facts and no proof yet, so posts cannot state numbers or results.")

    return {"brand": brand.id, "name": brand.name, "goal": data.get("goal", ""),
            "business": data.get("business") or {},
            "pillars": pillars, "inside_pillars": inside_pillars(brand), "pillar_mix_note": mix_note(pillars),
            "audience": {"who": audience.get("who", ""), "problems": list(audience.get("problems") or []),
                         "questions_they_ask": list(audience.get("questions_they_ask") or []),
                         "objections": objections(brand),
                         "by_platform": dict(audience.get("by_platform") or {})},
            "teaching": teaching(brand), "buying": buying(brand), "last_review": last_review,
            "offers": offers, "material": material, "journal": journal_part,
            "influences": influences(brand), "influence_rule": INFLUENCE_RULE,
            "facts": [{"id": f["id"], "claim": f["claim"], "source": f["source"]} for f in facts],
            "proof": proof,
            "existing_topics": [{"topic_id": t.get("topic_id"), "title": t.get("title"), "status": t.get("status"),
                                 "run": t["run"]} for t in existing],
            "gaps": gaps,
            "rule": "Propose topics only from what is on this page. Every topic must carry a source_ref that says "
                    "where on this page it came from. If the page is thin, say what is missing instead of inventing."}


# How the brand talks about one pillar (smf/board_all/pillars.py is where a person writes it).
PILLAR_SAYS = (("get", "What people should get from it"), ("words", "Phrases to use"), ("always", "Always"), ("never", "Never"), ("note", "For one topic only"))


# The person's own mark on a pillar, in the words the Pillars page uses. A habit for seeing their mix, never a score.
CIRCLES = {"close": "likely buyers", "wide": "more people"}
MOSTLY_WIDE = ("Most of what you are focusing on reaches widely: some teachers say subjects next to what you sell bring more customers, "
               "others say wide subjects do, and your own results will show which.")


def circle(pillar):
    """"close", "wide", or "" when it is not set or says anything else."""
    return pillar.get("circle") if pillar.get("circle") in tuple(CIRCLES) else ""


def mix_note(pillars):
    """MOSTLY_WIDE when more than half of the marked focus pillars are wide, and at least two are marked. The page shows it by the same rule (pillars.js)."""
    marks = [circle(p) for p in pillars if p.get("focus") and circle(p)]
    return MOSTLY_WIDE if len(marks) > 1 and marks.count("wide") * 2 > len(marks) else ""


def pillar_says(brand, pillar_id):
    """[(label, text)] of the instructions for one pillar. Empty when it has none, or the brand has no such pillar."""
    p = next((p for p in as_brand(brand).data.get("pillars") or [] if isinstance(p, dict) and pillar_id and p.get("id") == pillar_id), {})
    return [(label, str(p[k]).strip()) for k, label in PILLAR_SAYS if str(p.get(k) or "").strip()]


def inside_pillars(brand):
    """{pillar id: [the topics inside it]}: the list posts are sorted under. A list that cannot be read is none here; its own page says so."""
    out = {}
    try:
        kept = read_json(as_brand(brand).path("Studio", "content-map.json"), "The topics").get("topics")
    except (StudioError, AttributeError):
        return out
    for topic, pillar in (kept.items() if isinstance(kept, dict) else ()):
        if isinstance(pillar, str):
            out.setdefault(pillar, []).append(topic)
    return out


TEACHING = (("step", "steps_to_result", "The steps they take people through, in order"),
            ("mistake", "mistakes", "Mistakes people make"),
            ("myth", "myths", "Things people believe that are not so"))


OWNER_VIEW = "What is really going on, as they see it (their own view in their own words: not a myth, not a checked fact): %s"


def teaching(brand):
    """What the owner said they teach: [{"title", "items": [{"ref", "text"}]}], from the brand settings. A myth they gave
    their own view on carries it apart from its text, as "owner_view", with a label that says what it is."""
    out = []
    for kind, key, title in TEACHING:
        rows = [{"ref": "%s:%s" % (kind, x.get("id")), "text": str(x["value"]).strip(),
                 **({"owner_view": OWNER_VIEW % " / ".join(str(x["owner_view"]).strip().splitlines())}
                    if key == "myths" and str(x.get("owner_view") or "").strip() else {})}
                for x in as_brand(brand).data.get(key) or [] if isinstance(x, dict) and str(x.get("value") or "").strip()]
        if rows:
            out.append({"title": title, "items": rows})
    return out


def teaching_lines(items, with_ref=False):
    """One group's items as lines to read, each owner's view indented under the myth it answers."""
    return [line for x in items for line in
            ["- %s%s" % (x["ref"] + "  " if with_ref else "", x["text"])] + (["  " + x["owner_view"]] if x.get("owner_view") else [])]


def buying(brand):
    """How buyers buy, how big the plan is and what it is for: [{"title", "items": [{"ref", "text"}]}]. Each title says what
    the answer is for. An item with no ref aims the plan and is no topic's source. What was not answered is left out."""
    data = as_brand(brand).data
    audience, business, capacity, target = (data.get(k) or {} for k in ("audience", "business", "capacity", "goal_target"))

    def rows(values, ref=""):
        values = [values] if isinstance(values, str) else values or []      # a hand-typed answer may be one line, not a list
        said = [(i, x.get("value") if isinstance(x, dict) else x) for i, x in enumerate(values)]
        return [{"ref": ref.replace("#", str(i)), "text": " / ".join(str(x).strip().splitlines())}
                for i, x in said if str(x or "").strip()]

    week = [words % capacity[k] for words, k in (("%s hours a week", "hours_per_week"), ("%s posts a week", "posts_per_week"),
                                                 ("Who helps: %s", "helpers")) if capacity.get(k) not in (None, "")]
    number, by = (str(target.get(k) or "").strip() for k in ("number", "by"))
    groups = (
        ("How someone goes from stranger to customer. Topics can come from any step",
         rows([data.get("customer_journey")], "customer_journey")),
        ("What buyers would do instead. Topics can come from here too", rows(audience.get("alternatives"), "audience.alternatives[#]")),
        ("Whether a buyer needs it explained first. If so, leave room in the plan to explain it", rows([business.get("needs_explaining")])),
        ("How people find them now. This aims the plan", rows(audience.get("acquisition"))),
        ("Where buyers spend time. This aims the plan", rows(audience.get("hangouts"))),
        ("Who else buyers watch. This shows what holds their attention: never copy their words or use them as a source",
         rows(audience.get("watches"))),
        ("What they can keep up. This sets the size of the plan", rows(week)),
        ("The number for the next 90 days. The plan is judged by it",
         rows([number and number + (" (by: %s)" % by if by else "")])),
        ("How many new customers they can take. If that is a small number, the right few people matter more than reach",
         rows([business.get("customer_room")])))
    return [{"title": title, "items": items} for title, items in groups if items]


def objections(brand):
    """Why people hesitate, and the brand's answer when it gave one: ["I have no time. (Their answer: ...)"]."""
    rows = [x for x in (as_brand(brand).data.get("audience") or {}).get("objections") or []
            if isinstance(x, dict) and str(x.get("value") or "").strip()]
    return [str(x["value"]).strip() + (" (Their answer: %s)" % str(x["reply"]).strip() if str(x.get("reply") or "").strip()
                                       else "") for x in rows]


def planning_brief(brand):
    """The same inputs as a page the assistant (or a person) can read top to bottom."""
    p = planning_inputs(brand)
    out = ["# Planning inputs for %s" % p["name"], "", p["rule"], ""]
    if p["last_review"]:
        r = p["last_review"]
        out += ["## What the last review said to test",
                "The batch '%s', reviewed %s: %s" % (r["batch"], r["made_at"][:10], r["test"] or "no test was proposed."),
                "Why: %s" % r["why"],
                "The Social Media Factory worked this out from their numbers. It is not their words and not a topic's source. "
                "The person decides whether this plan carries it.", ""]
    business = p["business"]
    if business.get("what_we_do"):
        out += ["## The business", business["what_we_do"], ""]
    out.append("## Pillars")
    if any(x.get("focus") for x in p["pillars"]):
        out.append("The ones marked FOCUS come first: most of what you propose sits under those.")
    for x in p["pillars"]:
        out.append("- pillar:%s  %s%s%s" % (x.get("id"), x.get("name"), "  FOCUS" if x.get("focus") else "", (": " + x["about"]) if x.get("about") else ""))
        if circle(x):
            out.append("  Reaches: %s (%s)" % (CIRCLES[x["circle"]], x["circle"]))
        if p["inside_pillars"].get(x.get("id")):
            out.append("  Topics inside it: " + ", ".join(p["inside_pillars"][x["id"]]))
        out += ["  %s: %s" % (label, " / ".join(text.splitlines())) for label, text in pillar_says(brand, x.get("id"))]
    if not p["pillars"]:
        out.append("- (none yet)")
    if p["pillar_mix_note"]:
        out.append("A note for the person, never a stop: " + p["pillar_mix_note"])
    out += ["", "## Audience", p["audience"]["who"] or "(not described yet)", "", "Problems:"]
    out += ["- audience.problems[%d]  %s" % (i, t) for i, t in enumerate(p["audience"]["problems"])] or ["- (none yet)"]
    out.append("Questions they ask:")
    out += ["- audience.questions_they_ask[%d]  %s" % (i, t)
            for i, t in enumerate(p["audience"]["questions_they_ask"])] or ["- (none yet)"]
    if p["audience"]["objections"]:
        out += ["Why they hesitate:"] + ["- " + x for x in p["audience"]["objections"]]
    if p["teaching"]:
        out += ["", "## What they teach"]
        for group in p["teaching"]:
            out += [group["title"] + ":"] + teaching_lines(group["items"], with_ref=True)
    if p["buying"]:
        out += ["", "## How buyers buy, and what this plan is for", "Only a line with a pointer can be a topic's source."]
        for group in p["buying"]:
            out += [group["title"] + ":"] + ["- %s%s" % (x["ref"] and x["ref"] + "  ", x["text"]) for x in group["items"]]
    out += ["", "## Offers"]
    out += ["- offer:%s  %s%s" % (o.get("id"), o.get("name"), (": " + o["what"]) if o.get("what") else "")
            for o in p["offers"]] or ["- (none yet)"]
    out += ["", "## Verified facts"]
    out += ["- fact:%s  %s (source: %s)" % (f["id"], f["claim"], f["source"]) for f in p["facts"]] or ["- (none yet)"]
    out += ["", "## Proof library"]
    out += ["- proof:%s  [%s, may publish: %s] %s" % (x["proof_id"], x["kind"], x["may_publish"], x["title"])
            for x in p["proof"]] or ["- (none yet)"]
    out += ["", "## In their own files"]
    for m in p["material"]:
        out += ["### %s%s" % (m["file"], " (shortened)" if m["shortened"] else ""), m["text"], ""]
    if not p["material"]:
        out += ["(nothing beyond the blank templates yet)", ""]
    j = p["journal"]
    if j["entries"] or j["older"] or j["private_left_out"]:
        out += ["## Their thinking journal",
                "Their own thinking, word for word. Cite an entry as journal:<id>. Only \"their words\" are theirs: "
                "a note from your AI is context, never their voice and never a quote.", ""]
        for e in j["entries"]:
            who = "their words" if e["kind"] == "owner" else "note from your AI, not their words"
            out.append("- journal:%s  (%s, %s)" % (e["id"], e["date"], who))
            if e["asked"]:
                out.append("  Your AI asked: %s" % e["asked"])
            out += ["  " + line for line in e["text"].splitlines()]
        if j["older"]:
            out += ["", "Older notes (written before entries were labelled; cite as Brand/journal.md. They may mix "
                    "their words with summaries, so quote only what is in quotation marks):", j["older"]]
        if j["left_out_for_length"]:
            out.append("(%d older entries left out to keep this page a readable length.)" % j["left_out_for_length"])
        if j["private_left_out"]:
            out.append("(%d private entries or lines left out on purpose. Never ask to see them for a post.)"
                       % j["private_left_out"])
        out.append("")
    if p["influences"]:
        out += ["## Who inspires them (subject areas and structure; never their words)", p["influence_rule"]]
        out += ["- %s%s" % (i["name"], (": " + i["why"]) if i["why"] else "") for i in p["influences"]]
        out.append("")
    if p["existing_topics"]:
        out += ["## Topics they already have: used, waiting or turned down (do not propose these again, unless "
                "the person asks to make one again)"]
        out += ["- %s  [%s, %s] %s" % (t["topic_id"], t["run"] or "kept for later", t["status"], t["title"])
                for t in p["existing_topics"]]
        out.append("")
    if p["gaps"]:
        out += ["## What is missing"] + ["- " + g for g in p["gaps"]] + [""]
    return "\n".join(out)


def _inspired_problems(brand, t, label):
    """An approved topic an influence inspired must rest on the owner's own view, in their journal."""
    if t.get("status") != "approved":
        return []
    found = resolve_source_ref(brand, t.get("source_ref"))
    entry = found.get("entry") if found.get("kind") == "journal" and found.get("ok") else None
    if entry and entry["kind"] == "owner":
        return []
    return ["%s was inspired by %s, so it needs the owner's own view before it is approved. Ask where they stand, "
            "save their words to the journal, and use that entry (journal:<id>) as its source."
            % (label, ", ".join(t["inspired_by"]))]


def influences(brand):
    """The people who inspire the owner, from the brand settings: [{"name", "why"}]. A name alone is fine."""
    out = []
    for item in as_brand(brand).data.get("influences") or []:
        if isinstance(item, dict):
            name, why = str(item.get("name") or "").strip(), str(item.get("why") or "").strip()
        else:
            name, why = str(item or "").strip(), ""
        if name:
            out.append({"name": name, "why": why})
    return out


# ----------------------------------------------------------------------------- one topic
def slug(text):
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")
    return s[:48].strip("-") or "topic"


def new_topic(title, source_ref="", lane="evergreen", pillar="", proof_ids=(), platform_shapes=None, note="",
              topic_id=None, status="proposed", inspired_by=()):
    """Build a clean topic record. It is a plain dict so it round-trips through JSON untouched."""
    if not str(title or "").strip():
        raise TopicError("A topic needs a title: the subject in a few words.")
    topic = {"topic_id": topic_id or slug(title), "title": str(title).strip(), "status": status, "lane": lane,
             "pillar": pillar or "", "source_ref": str(source_ref or "").strip(),
             "proof_ids": [str(p) for p in (proof_ids or [])], "platform_shapes": dict(platform_shapes or {}),
             "note": note or ""}
    names = [str(n).strip() for n in (inspired_by or []) if str(n).strip()]
    if names:
        topic["inspired_by"] = names
    return topic


def resolve_source_ref(brand, ref):
    """Does a source_ref that looks like a pointer actually point at something?
    Returns {"kind", "ok", "detail"}. Free text is kind "note" and always ok."""
    brand = as_brand(brand)
    ref = str(ref or "").strip()
    if not ref:
        return {"kind": "missing", "ok": False, "detail": "no source given"}
    m = _AUDIENCE_REF.match(ref)
    if m:
        items = (brand.data.get("audience") or {}).get(m.group(1)) or []
        ok = int(m.group(2)) < len(items) and (m.group(1) != "alternatives" or bool(str(items[int(m.group(2))]).strip()))
        return {"kind": "audience", "ok": ok,
                "detail": items[int(m.group(2))] if ok else "the brand settings have no such entry"}
    if ref == "customer_journey":
        text = str(brand.data.get(ref) or "").strip()
        return {"kind": "audience", "ok": bool(text), "detail": text or "the brand settings have no such entry"}
    for prefix, group, words in [("pillar:", "pillars", "name"), ("offer:", "offers", "name")] + [
            (kind + ":", key, "value") for kind, key, _title in TEACHING]:
        if ref.lower().startswith(prefix):
            wanted = ref[len(prefix):].strip()
            hit = [g for g in brand.data.get(group) or [] if isinstance(g, dict) and str(g.get("id")) == wanted]
            return {"kind": prefix[:-1], "ok": bool(hit),
                    "detail": hit[0].get(words, "") if hit else "the brand settings have no %s called '%s'"
                    % (prefix[:-1], wanted)}
    if ref.lower().startswith("proof:"):
        found, _missing = grounding.load_proof(brand, [ref[6:].strip()])
        return {"kind": "proof", "ok": bool(found),
                "detail": found[0]["title"] if found else "the proof library has no item with that id"}
    if ref.lower().startswith("influence:"):
        return {"kind": "influence", "ok": False, "private": False,
                "detail": "an influence can inspire a topic but is never the source of one. Ask the owner where they "
                          "stand, save their words to the journal, and point at that entry"}
    if ref.lower().startswith("journal:"):
        entry = journal.get(brand, ref[8:].strip())
        if entry is None:
            return {"kind": "journal", "ok": False, "private": False, "detail": "the journal has no entry with that id"}
        if entry["private"]:
            return {"kind": "journal", "ok": False, "private": True,
                    "detail": "that journal entry is private, so it cannot be the source of a post"}
        return {"kind": "journal", "ok": True, "private": False, "detail": entry["text"][:200], "entry": entry}
    if ref.lower().startswith("fact:"):
        facts, _notes = grounding.load_facts(brand)
        hit = [f for f in facts if f["id"] == ref[5:].strip()]
        return {"kind": "fact", "ok": bool(hit), "detail": hit[0]["claim"] if hit else "the facts file has no such fact"}
    head = re.split(r"#|(?<!^[A-Za-z]):", ref, maxsplit=1)[0].strip()  # the colon in C:\\ is part of the path
    looks_like_path = "/" in head or "\\" in head or head.lower().endswith((".md", ".txt", ".csv", ".json", ".srt"))
    if looks_like_path:
        path = inside(brand, head)
        if path is None:
            return {"kind": "file", "ok": False, "detail": "that path is outside the brand's folder"}
        # A finished research run is a folder with a record in it, and that folder is the pointer it hands out.
        ok = os.path.isfile(path)
        run = path if os.path.isdir(path) else os.path.dirname(path)
        if os.path.isfile(os.path.join(run, store.RECORD)):
            try:
                store.read_run(brand, run)                # a run that names another brand is never this one's source
            except store.ResearchError as e:
                why = str(e).rstrip(".")
                return {"kind": "file", "ok": False, "detail": why[:1].lower() + why[1:]}
        if os.path.isfile(os.path.join(path, store.RECORD)):
            entries, wanted = research_entries(brand, path), ref.partition("#")[2].split()
            if entries and wanted and wanted[0] not in entries:
                return {"kind": "file", "ok": False, "detail": "that research has no entry '%s'" % wanted[0]}
            return {"kind": "file", "ok": True, "detail": relative(brand, path),
                    "research": entries.get(wanted[0]) if wanted else None}
        return {"kind": "file", "ok": ok, "detail": relative(brand, path) if ok else "there is no such file in the brand's folder"}
    return {"kind": "note", "ok": True, "detail": ref}


def research_entries(brand, folder):
    """{"q01": {...}}: the questions or themes one finished research run hands out, by the name after the "#"."""
    out = {}
    for name, rows in (("questions.json", lambda d: {q["id"]: q for q in d["questions"]}),
                       ("topic_candidates.json", lambda d: {c["source_ref"].rpartition("#")[2]: c for c in d})):
        try:
            out.update(rows(store.read_json(brand, folder, name)))
        except (store.ResearchError, KeyError, TypeError, AttributeError):
            continue                                      # no list, or a damaged one, is no reason to refuse its run
    return out


def check_topics(brand, topics):
    """(problems, warnings) for a list of topic records. Problems stop a save; warnings do not."""
    brand = as_brand(brand)
    problems, warnings, seen = [], [], set()
    pillar_ids = {str(p.get("id")) for p in (brand.data.get("pillars") or [])}
    for t in topics:
        label = "'%s'" % (t.get("title") or t.get("topic_id") or "untitled")
        tid = t.get("topic_id")
        if not tid or not str(t.get("title") or "").strip():
            problems.append("A topic is missing its id or its title.")
            continue
        if tid in seen:
            problems.append("Two topics share the id '%s'." % tid)
        seen.add(tid)
        if t.get("status") not in STATUSES:
            problems.append("%s has the status '%s'. A topic is one of: %s." % (label, t.get("status"), ", ".join(STATUSES)))
        if (t.get("lane") or "evergreen") not in LANES:
            problems.append("%s has the lane '%s'. A lane is one of: %s." % (label, t.get("lane"), ", ".join(LANES)))
        if t.get("status") == "approved" and not str(t.get("source_ref") or "").strip():
            problems.append("%s is approved but does not say where in %s's own material it comes from. "
                            "Add a source_ref, or it cannot be written." % (label, brand.name))
        elif str(t.get("source_ref") or "").strip():
            found = resolve_source_ref(brand, t["source_ref"])
            if found.get("private") and t.get("status") == "approved":
                problems.append("%s comes from a private journal entry. Private thinking is never written into a "
                                "post. Make the entry public first, only if the owner says so." % label)
            elif not found["ok"]:
                warnings.append("%s points to '%s', but %s." % (label, t["source_ref"], found["detail"]))
        if t.get("inspired_by"):
            problems.extend(_inspired_problems(brand, t, label))
            known = {i["name"].lower() for i in influences(brand)}
            for name in t["inspired_by"]:
                if name.lower() not in known:
                    warnings.append("%s says it was inspired by %s, who is not one of %s's influences."
                                    % (label, name, brand.name))
        if t.get("pillar") and pillar_ids and t["pillar"] not in pillar_ids:
            warnings.append("%s is filed under the pillar '%s', which this brand does not have." % (label, t["pillar"]))
        if t.get("proof_ids"):
            _found, missing = grounding.load_proof(brand, t["proof_ids"])
            if missing:
                warnings.append("%s links proof that is not in the proof library: %s." % (label, ", ".join(missing)))
    return problems, warnings


# ----------------------------------------------------------------------------- files
def _load(brand, path, what):
    if not os.path.isfile(path):
        return []
    data = read_json(path, what)
    if not isinstance(data, dict) or not isinstance(data.get("topics", []), list):
        raise TopicError("%s is not in the expected shape. Ask your AI assistant to repair it." % what)
    if data.get("brand") not in (None, brand.id):
        raise TopicError("These topics belong to %s, not to %s. Nothing was loaded." % (data.get("brand"), brand.id))
    return [t for t in data.get("topics", []) if isinstance(t, dict)]


def _save(brand, path, topics, extra=None):
    problems, warnings = check_topics(brand, topics)
    if problems:
        raise TopicError("The topics were not saved:\n  - " + "\n  - ".join(problems))
    payload = {"brand": brand.id}
    payload.update(extra or {})
    payload["topics"] = topics
    write_json(path, payload)
    return warnings


def bank_path(brand):
    return brand.path(*BANK_FILE)


def load_bank(brand):
    brand = as_brand(brand)
    return _load(brand, bank_path(brand), "%s's topic bank (Studio/topic-bank.json)" % brand.name)


def save_bank(brand, topics):
    brand = as_brand(brand)
    return _save(brand, bank_path(brand), topics)


def run_path(brand, run):
    """The folder for one run. The name becomes a folder, so it may not contain a path."""
    if not isinstance(run, str) or not _RUN_NAME.match(run) or ".." in run:
        raise TopicError("A run name is short and simple, like 'week-of-june-9': letters, numbers, spaces, dots "
                         "and dashes, starting with a letter or number.")
    return brand.path(*(RUNS_DIR + (run, "topics.json")))


WEEK = re.compile(r"(\d{4})-(0[1-9]|1[0-2])-week([1-5])")


def week_of(run, today):
    """{"title", "over", "soon"} for a run named as a week, else None. Soon: some of it is in the next 30 days."""
    m = WEEK.fullmatch(run)
    if not m or m.group(1) == "0000":
        return None
    year, month, week = (int(x) for x in m.groups())
    end = calendar.monthrange(year, month)[1]              # the week is named after the day it starts on
    first, last = (date(year, month, min(day, end)) for day in (week * 7 - 6, week * 7))
    over = last + timedelta(days=6) < today
    return {"title": "%s %d, week %d" % (calendar.month_name[month], year, week), "over": over,
            "soon": not over and first <= today + timedelta(days=30)}


def list_runs(brand):
    brand = as_brand(brand)
    folder = brand.path(*RUNS_DIR)
    if not os.path.isdir(folder):
        return []
    return sorted(n for n in os.listdir(folder) if os.path.isfile(os.path.join(folder, n, "topics.json")))


def load_run(brand, run):
    brand = as_brand(brand)
    return _load(brand, run_path(brand, run), "The topics for the run '%s'" % run)


def save_run(brand, run, topics):
    brand = as_brand(brand)
    return _save(brand, run_path(brand, run), topics, {"run": run})


def _unique_id(wanted, taken):
    if wanted not in taken:
        return wanted
    n = 2
    while "%s-%d" % (wanted, n) in taken:
        n += 1
    return "%s-%d" % (wanted, n)


def _ids_in_use(brand):
    """Every topic id in any run of this brand. A post remembers its topic by id alone, so two weeks never share one."""
    out = set()
    for run in list_runs(brand):
        try:
            out |= {t.get("topic_id") for t in load_run(brand, run)}
        except StudioError:
            continue                                      # a damaged old run is no reason to stop this one
    return out


def rework_topic(brand, run, topic_id, changes):
    """Put a reworked topic in the place of the one that was sent back: the same id, proposed again, and planned again
    once it is approved. What `changes` leaves out stays as it was, except the note asking for the change."""
    brand = as_brand(brand)
    get_topic(brand, run, topic_id)                       # a wrong name is refused before anything is made on disk
    with locked(run_path(brand, run)):
        rows = load_run(brand, run)
        old = next(t for t in rows if t.get("topic_id") == topic_id)
        old.update({k: v for k, v in changes.items() if v}, topic_id=topic_id, status="proposed", note=changes.get("note") or "")
        old.pop("plans", None)
        return old, save_run(brand, run, rows)


def add_topics(brand, run, new):
    """Add proposed topics to a run. Ids are made unique across the brand's runs; nothing already there is changed."""
    brand = as_brand(brand)
    with locked(run_path(brand, run)):
        topics = load_run(brand, run)
        taken = _ids_in_use(brand)
        added = []
        for t in new:
            t = dict(t)
            t["topic_id"] = _unique_id(t.get("topic_id") or slug(t.get("title", "")), taken)
            taken.add(t["topic_id"])
            topics.append(t)
            added.append(t["topic_id"])
        warnings = save_run(brand, run, topics)
    return added, warnings


def set_status(brand, run, topic_id, status, note=None, source_ref=None):
    """Record a decision on one topic. Approving a topic that has no source_ref is refused."""
    brand = as_brand(brand)
    if status not in STATUSES:
        raise TopicError("A topic is one of: %s." % ", ".join(STATUSES))
    get_topic(brand, run, topic_id)                       # a wrong name is refused before anything is made on disk
    with locked(run_path(brand, run)):
        topics = load_run(brand, run)
        t = next(t for t in topics if t.get("topic_id") == topic_id)
        if source_ref is not None:
            t["source_ref"] = str(source_ref).strip()
        if note is not None:
            t["note"] = note
        t["status"] = status
        return t, save_run(brand, run, topics)


def get_topic(brand, run, topic_id):
    brand = as_brand(brand)
    topics = load_run(brand, run)
    for t in topics:
        if t.get("topic_id") == topic_id:
            return t
    raise TopicError("The run '%s' has no topic with the id '%s'. It has: %s."
                     % (run, topic_id, ", ".join(t.get("topic_id", "?") for t in topics) or "none yet"))


def approved_topics(brand, run):
    """The topics that may be written. Checked again on the way out, because a topics file can be
    edited by hand between the decision and the writing."""
    brand = as_brand(brand)
    topics = load_run(brand, run)
    problems, _warnings = check_topics(brand, topics)
    if problems:
        raise TopicError("The topics for '%s' need fixing before anything is written:\n  - %s"
                         % (run, "\n  - ".join(problems)))
    return [t for t in topics if t.get("status") == "approved"]


def keep_in_bank(brand, topics):
    """Copy topics into the long-term bank (new ids only), so a cut idea is not lost."""
    brand = as_brand(brand)
    with locked(bank_path(brand)):
        bank = load_bank(brand)
        have = {t.get("topic_id") for t in bank}
        fresh = [dict(t) for t in topics if t.get("topic_id") not in have]
        for t in fresh:
            if t.get("status") == "approved" and not str(t.get("source_ref") or "").strip():
                t["status"] = "proposed"
        if fresh:
            save_bank(brand, bank + fresh)
    return [t["topic_id"] for t in fresh]
