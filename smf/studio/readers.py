"""readers.py - two second readers for a finished piece, and the checks that keep them honest.

    fact-checker   a verdict on every claim, each "supported" pointing at words that are really there
    cold-reader    a stranger half-watching on a phone: what is unclear on first hearing

Like feedback.py, no extra key and no second model: an AI does the reading, and this does what should
not be left to its memory. `prepare` writes one self-contained packet (packet.md): the reader's
instructions from .claude/agents/, the piece as it stands, and what that reader may know. The fact checker
gets the brand's own files. The cold reader gets who is watching and nothing else about the brand. Neither
gets the writer's notes: a script's header, its one idea and its promise are left out. `check` refuses a
reading that quotes words the piece does not have, names a source that does not say so, skips a claim, or is
about words that have changed since.

IT IS ADVICE, NOT A GATE. A reading never edits the piece, approves it or stops it. What it did not find
support for is put in front of the owner, and their own words are marked "hold and ask", never rewritten.

WHO READ IT is said on every reading, as reported by the AI that ran it: a helper, a fresh chat, or the same
AI that wrote it. The last is never called independent.

Packets and readings are kept in the brand's Studio/readings/, which git ignores. Nothing here counts as
evidence: the fact check never reads that folder.
"""
from __future__ import annotations

import csv
import os
import re
from datetime import datetime, timezone

from smf import brands
from smf.research.store import slugify
from smf.studio import feedback, grounding, journal
from smf.studio.files import StudioError, as_brand, own_lines, read_json, read_text, relative, text_files, write_json

ROLES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".claude/agents")
FACTS, COLD = "fact-checker", "cold-reader"
READERS = (FACTS, COLD)
READ_BY = {
    "helper": "Read by a separate helper that was given only its packet.",
    "fresh-chat": "Read in a fresh chat that was given only its packet.",
    "same-chat": "Read by the same AI that wrote it. This is not an independent reading.",
}
HOME = ("Studio", "readings")
VERDICTS = ("supported", "stronger than the source", "not supported", "cannot check", "not a claim")
KINDS = ("name", "pointer", "stakes", "insider", "unclear", "picture", "ending")
SEEN = "SEEN"                       # a direction for the camera: may be quoted, never a claim
FILE_CHARS, ALL_FILES_CHARS = 6000, 60000      # how much of the brand's files one packet carries
PASSAGES = 12                       # of what the owner said in recordings and the journal
_URL = re.compile(r"https?://[^\s<>\"')\]]+")


# ----------------------------------------------------------------------------- the piece
def _script_lines(text):
    """A script file as (title, [(label, words)], [sources it names]). None when it is not laid out as a script.
    Only what a viewer sees or hears comes back: the header, the idea and the promise are the writer's notes."""
    from smf.scripts import brief as B
    from smf.youtube import script as Y
    short, long = B.parse(text), Y.parse(text)
    if len(short.spoken()) >= len(long.spoken()) and short.spoken():
        parts = [([s.on_screen], [s.show], [s.say], [s.source]) for _key, s in B.sections(short)]
        title = ""                                      # a short video's title is a working name nobody sees
    elif long.spoken():
        parts, title = [(s.on_screen, s.shows, s.says, s.sources) for s in long.sections], long.title
    else:
        return None
    lines, sources = [("TITLE", title)] if title else [], []
    for on_screen, shows, says, named in parts:
        lines += [("WORDS ON SCREEN", w) for w in on_screen if B.is_filled(w)]
        lines += [(SEEN, w) for w in shows if B.is_filled(w)]
        lines += [("SAID", w) for w in says if B.is_filled(w)]
        about = " ".join(w for w in list(says) + list(on_screen) if w)
        sources += ["\"%s\" names: %s" % (about, w) for w in named if B.is_filled(w)]
    return title or short.title, lines, sources


def _post(brand, batch, post_id):
    from smf.studio import batch_cli, posts as P
    path = batch_cli._batch_path(brand, batch)
    if not os.path.isfile(path):
        raise StudioError("There is no batch called '%s' for %s." % (batch, brand.name))
    try:
        found = [p for p in P.load_batch(path, brand.id)[0] if p.id == post_id]
    except (OSError, ValueError, TypeError, AttributeError) as e:
        raise StudioError("The batch '%s' could not be read (%s)." % (batch, e))
    if not found:
        raise StudioError("The batch '%s' has no post with the id %s." % (batch, post_id))
    post, unread = found[0], []
    lines = [(label.upper(), words) for label, words in P.publishable_parts(post)]
    for n, rel in enumerate(post.media_paths, 1):
        drawn = batch_cli._picture_report(brand, rel)
        if drawn is None:
            unread.append("picture or video %d (its words are not on record here)" % n)
        else:
            lines += [("WORDS ON PICTURE %d" % n, str(t)) for t in drawn.get("texts") or [] if str(t).strip()]
    sources = ["its link: %s" % post.link] if post.link else []
    return lines, sources, unread, post.platform


def load_piece(brand, ref):
    """The piece as it stands now. `ref` is {"script": path} or {"batch": name, "post": id}."""
    unread, platform, title = [], "", ""
    if ref.get("script"):
        body = read_text(feedback._script_path(brand, ref["script"]))[0].strip()
        title, lines, sources = _script_lines(body) or ("", [("", body)], [])
    else:
        lines, sources, unread, platform = _post(brand, ref["batch"], ref["post"])
    if not any(words.strip() for _label, words in lines):
        raise StudioError("There are no words in that yet, so there is nothing to read.")
    return {"title": title, "lines": [list(x) for x in lines], "sources": sources, "unread": unread, "platform": platform,
            "text": "\n".join("%s: %s" % x if x[0] else x[1] for x in lines)}


def _ref(brand, script="", batch="", post_id=""):
    if script:
        path = os.path.realpath(feedback._script_path(brand, script))
        home = os.path.realpath(brand.home)
        inside = os.path.normcase(path).startswith(os.path.normcase(home) + os.sep)
        return {"script": os.path.relpath(path, home).replace(os.sep, "/") if inside else path}
    if not (batch and post_id):
        raise StudioError("Name the piece: a script or text file, or a batch and the id of one post in it.")
    return {"batch": batch[:-5] if batch.endswith(".json") else batch, "post": post_id}


def _fingerprint(piece, reader):
    """Of exactly what this reader was shown, so tidying a script's notes does not undo a reading."""
    return feedback._fingerprint("\n".join([piece["text"]] + (piece["sources"] + [piece["title"]] if reader == FACTS else [])))


# ----------------------------------------------------------------------------- lines that look like claims
# shortcut: English words only; a brand writing in another language still gets its numbers and names listed.
_STRONG = re.compile(r"\b(?:best|worst|most|least|only|always|never|every|everyone|everybody|nobody|no one|none|"
                     r"(?:bigg|larg|small|fast|slow|cheap|easi|hard|strong|weak|fin|fresh|great|high|low|long|short|old|"
                     r"new|saf|healthi|simpl|quick|rich|clean|pur|smart|deadli|rar)est|"
                     r"guarantee[sd]?|proven|number one|leading)\b", re.IGNORECASE)
_NOT_NAMES = frozenset("i i'm i've i'll i'd ok monday tuesday wednesday thursday friday saturday sunday january february "
                       "march april may june july august september october november december &".split())
_TOKEN = re.compile(r"[^\W\d_][\w'’-]*|&")


def _names(sentence, own):
    """Capitalised words that are not there for the grammar: a company, a person, a place. The brand's own are left out."""
    tokens = [(m.group(0), m.start(), m.end()) for m in _TOKEN.finditer(sentence)]
    capital = [t[0].isupper() or t == "&" for t, _a, _z in tokens]
    if len(tokens) >= 3 and sum(capital) >= 0.6 * len(tokens):
        return []                                       # a headline in capitals, not a row of names
    out, i = [], 0
    while i < len(tokens):
        j = i
        while j < len(tokens) and capital[j] and (j == i or not sentence[tokens[j - 1][2]:tokens[j][1]].strip()):
            j += 1
        run = tokens[i:j]
        words = [re.sub(r"['’]s$", "", t).lower().replace("’", "'") for t, _a, _z in run]
        starts = not sentence[:tokens[i][1]].strip(" \t\n\"'“‘(-*•#") or sentence[:tokens[i][1]].rstrip()[-1:] in ":\"“"
        if run and (len(run) > 1 or not starts) and not all(w in _NOT_NAMES or w in own for w in words):
            out.append((run[0][1], sentence[run[0][1]:run[-1][2]]))
        i = max(j, i + 1)
    return out


def _figures(text):
    return [n for n in grounding.extract_numbers(text) + grounding.spelled_numbers(text) + grounding.quantity_numbers(text)
            if not n["structural"]]


def claim_lines(brand, piece):
    """Sentences with a number, a name or a strong word in them: [{"line", "marks": [{"words", "kind"}]}]. A reader
    must give each one a verdict. Claims written without any of these are the reader's to find."""
    own = {w.lower() for n in [brand.name] + list(brand.data.get("own_brands") or [])
           + [i.get("display_name") or "" for i in brand.data.get("identities") or []] for w in _TOKEN.findall(n)}
    out = []
    for label, words in piece["lines"]:
        if label == SEEN:
            continue
        clean = _URL.sub(lambda m: " " * len(m.group(0)), words)
        found = [(n["start"], n["shown"], "number") for n in _figures(clean)]
        found += [(c["start"], c["phrase"], "claim") for c in grounding.wording_claims(clean) if c["value"] is None]
        found += [(m.start(), m.group(0), "strong word") for m in _STRONG.finditer(clean)]
        for a, z in grounding._pieces(clean):
            marks = [f for f in found if a <= f[0] < z] + [(a + at, name, "name") for at, name in _names(clean[a:z], own)]
            if marks:
                out.append({"line": " ".join(words[a:z].split()),
                            "marks": [{"words": w, "kind": k} for _at, w, k in sorted(marks)]})
    return out


# ----------------------------------------------------------------------------- what the brand has on file
def _leaves(value, key=""):
    if isinstance(value, dict):
        return [x for k, v in value.items() if k not in ("id", "source")
                for x in _leaves(v, (key + ", " if key else "") + k.replace("_", " "))]
    if isinstance(value, list):
        return [x for v in value for x in _leaves(v, key)]
    return ["%s: %s" % (key, value)] if isinstance(value, str) and value.strip() else []


def places(brand):
    """([{"place", "note", "text", "backs"}], [what could not be read]). Everything a claim may be traced to, except
    recordings and the journal, which are searched through phrases.py so other voices and private entries stay out.
    What the audience asks and believes is left out, and so are the myths: a wrong idea on file is not support for it.
    Proof that is not cleared for publishing is left out too."""
    facts, notes = grounding.load_facts(brand)
    out = [{"place": "fact:%s" % f["id"], "note": "source: %s" % f["source"], "text": f["claim"], "backs": True} for f in facts]
    for p in grounding.list_proof(brand):
        if p.get("may_publish") in ("anonymised", "yes"):
            out.append({"place": "proof:%s" % p["proof_id"], "note": "source: %s" % (p.get("source") or "the proof library"),
                        "text": "%s. %s" % (p.get("title") or "", p.get("detail") or ""), "backs": True})
    d = brand.data
    for name, items in (("offer", d.get("offers")), ("pillar", d.get("pillars")), ("speaker", d.get("identities"))):
        out += [{"place": "%s:%s" % (name, x.get("id")), "note": "the brand's settings", "text": "\n".join(_leaves(x)),
                 "backs": True} for x in items or [] if isinstance(x, dict)]
    for name, value in (("business", d.get("business")), ("positioning", d.get("positioning")),
                        ("disclaimer", {"disclaimer": (d.get("compliance") or {}).get("disclaimer")})):
        text = "\n".join(_leaves(value or {}))
        if text:
            out.append({"place": "settings:%s" % name, "note": "the brand's settings", "text": text, "backs": True})
    away = tuple(os.path.normcase(brand.path("Inputs", n)) + os.sep for n in ("Recordings", "Research", "Proof", "Questions"))
    for path in text_files(brand.path("Brand")) + text_files(brand.path("Inputs")):
        rel = relative(brand, path)
        if journal.is_journal(brand, path) or os.path.normcase(path).startswith(away) or rel == "Brand/audience.md":
            continue
        text = "\n".join(own_lines(brand, rel, read_text(path)[0]))
        if text:
            out.append({"place": rel, "note": "", "text": text, "backs": True})
    for path in text_files(brand.path(*grounding.RESEARCH_DIR), (".csv",)):
        rel = relative(brand, path)
        try:
            rows = grounding.research_rows(path, rel)
        except (OSError, csv.Error, ValueError):
            notes.append("%s could not be read as a table" % rel)
            continue
        for weak in (False, True):
            text = "\n".join("%s (source: %s%s)" % (r["finding"], r["source"] or "none given", ", " + r["url"] if r["url"] else "")
                             for r in rows if bool(r["weak"]) == weak)
            if text:
                out.append({"place": rel + (" (not confirmed)" if weak else ""), "text": text, "backs": not weak,
                            "note": "nobody stands behind these rows, so they support nothing" if weak else "research on file"})
    return out, notes


def _near(text, terms):
    """The lines of a long file that share the most words with the piece, in the order they stand."""
    lines = [x for line in text.splitlines() for x in ([line] if len(line) <= 600 else [line[a:z] for a, z in grounding._pieces(line)])]
    ranked = sorted(range(len(lines)), key=lambda i: (-len(terms & set(grounding.key_terms(lines[i]))), i))
    keep, used = [], 0
    for i in ranked:
        if not terms & set(grounding.key_terms(lines[i])) or used + len(lines[i]) > FILE_CHARS:
            break
        keep.append(i)
        used += len(lines[i]) + 1
    return "\n".join(lines[i] for i in sorted(keep))


def evidence_for(brand, piece):
    """What goes in the fact checker's packet: (items, [what it does not hold])."""
    from smf.scripts import ScriptsError, phrases
    found, notes = places(brand)
    terms = set(grounding.key_terms(piece["text"]))
    files = sorted((p for p in found if "/" in p["place"]), key=lambda p: -len(terms & set(grounding.key_terms(p["text"]))))
    items, used = [p for p in found if "/" not in p["place"]], 0
    for p in files:
        item = dict(p)
        if len(p["text"]) > FILE_CHARS:
            item["text"] = _near(p["text"], terms)
            item["note"] = (p["note"] + "; " if p["note"] else "") + "a long file: only the lines nearest to this piece"
        if not item["text"] or used + len(item["text"]) > ALL_FILES_CHARS:
            notes.append("%s was left out: %s" % (p["place"], "the packet is full" if item["text"] else "nothing in it is near this piece"))
            continue
        used += len(item["text"])
        items.append(item)
    try:
        said = phrases.find(brand, about=piece["text"])
    except ScriptsError:                                # the piece has no words that could be a subject
        said = {"passages": [], "notes": []}
    spoken = [p for p in said["passages"] if p["source"] != "/".join(phrases.SAMPLES)]
    items += [{"place": p["source"], "note": "the owner's own words, %s" % p["where"], "text": p["text"], "backs": True}
              for p in spoken[:PASSAGES]]
    if len(spoken) > PASSAGES:
        notes.append("%d more passages of what the owner has said were left out" % (len(spoken) - PASSAGES))
    return items, notes + [n.rstrip(".") for n in said["notes"]]


def _found_there(brand, known, where, words):
    """"" when the brand's file at `where` really says `words` today, else what is wrong."""
    from smf.scripts import phrases
    if where.startswith(("journal:", "Inputs/Recordings/")):
        hits = phrases.find(brand, exact=words)["passages"] if re.search(r"\w", words) else []
        return "" if any(p["source"] == where for p in hits) else "%s does not say \"%s\"" % (where, words)
    place = next((p for p in known if p["place"] == where), None)
    if place is None:
        return "There is no \"%s\" in %s's files" % (where, brand.name)
    if not place["backs"]:
        return "%s supports nothing: nobody stands behind those rows" % where
    return "" if feedback._holds(place["text"], words) else "%s does not say \"%s\"" % (where, words)


def _addresses(texts):
    return {u.rstrip(".,;:") for t in texts for u in _URL.findall(t)}


# ----------------------------------------------------------------------------- prepare
def _role(reader):
    path = os.path.join(ROLES, reader + ".md")
    if not os.path.isfile(path):
        raise StudioError("The instructions for the %s are missing from this copy of the Social Media Factory." % reader)
    return re.sub(r"\A---\n.*?\n---\n", "", read_text(path)[0], flags=re.DOTALL).strip()


def _viewer(brand, platform):
    """Who is watching, without saying who made it: a stranger does not know the brand's name."""
    audience = brand.data.get("audience") or {}
    who = (audience.get("by_platform") or {}).get(platform) or audience.get("who") or \
        "Nobody has described the viewer yet. Read as an ordinary person who has this problem and no training in it."
    for name in sorted([brand.name] + list(brand.data.get("own_brands") or []), key=len, reverse=True):
        who = re.sub(r"(?<!\w)%s(?!\w)" % re.escape(name), "this business", who, flags=re.IGNORECASE) if name else who
    return who + (" Watching on %s." % {"twitter": "X"}.get(platform, platform.capitalize()) if platform else "")


def packet_text(packet):
    piece = packet["piece"]
    out = [_role(packet["reader"]), "", "---", "", "# Your packet", ""]
    if packet["reader"] == COLD:
        out += ["## Who you are", packet["viewer"], ""]
    out += ["## The piece, exactly as it stands"]
    if packet["reader"] == FACTS and piece["title"]:
        out += ["(Its title: %s)" % piece["title"]]
    out += ["", piece["text"], ""]
    if piece["unread"]:
        out += ["Not in this packet, so not read: %s." % "; ".join(piece["unread"]), ""]
    if packet["reader"] == FACTS:
        out += ["## The sources it names"] + (["- " + s for s in piece["sources"]] or ["None."])
        out += ["", "## Lines that must have a verdict"]
        out += ["- \"%s\" (%s)" % (c["line"], ", ".join(m["words"] for m in c["marks"])) for c in packet["claims"]] or \
               ["None were picked out by their numbers, names or strong words. Look for the ones that were not."]
        out += ["", "## What the brand has on file", ""]
        for p in packet["evidence"]:
            out += ["[%s]%s" % (p["place"], " (%s)" % p["note"] if p["note"] else ""), p["text"], ""]
        if not packet["evidence"]:
            out += ["Nothing. So nothing here can be `supported` from the brand's files.", ""]
        if packet["not_shown"]:
            out += ["Not shown: %s. If a claim may rest on one of these, the verdict is `cannot check`, and say so."
                    % "; ".join(packet["not_shown"]), ""]
    return "\n".join(out)


def prepare(brand, reader, script="", batch="", post_id=""):
    """Write the packet for one reader. Returns (packet, the path of the page to give them)."""
    brand = as_brand(brand)
    if reader not in READERS:
        raise StudioError("Choose a reader: %s." % " or ".join(READERS))
    ref = _ref(brand, script, batch, post_id)
    piece = load_piece(brand, ref)
    root = brand.path(*HOME)
    stem = "%s-%s-%s" % (datetime.now().strftime("%Y-%m-%d"), slugify(post_id or os.path.splitext(os.path.basename(ref["script"]))[0]), reader)
    name, n = stem, 1
    while os.path.exists(os.path.join(root, name)):
        n += 1
        name = "%s-%d" % (stem, n)
    packet = {"name": name, "brand": brand.id, "reader": reader, "ref": ref, "fingerprint": _fingerprint(piece, reader), "piece": piece}
    if reader == FACTS:
        packet["claims"] = claim_lines(brand, piece)
        packet["evidence"], packet["not_shown"] = evidence_for(brand, piece)
    else:
        packet["viewer"] = _viewer(brand, piece["platform"])
    page = packet_text(packet)
    write_json(os.path.join(root, name, "packet.json"), packet)
    path = os.path.join(root, name, "packet.md")
    brands.write_text_atomic(path, page)
    return packet, path


# ----------------------------------------------------------------------------- check
def _rows_ok(rows, needs):
    return isinstance(rows, list) and all(
        isinstance(r, dict) and all(isinstance(v, str) for v in r.values()) and all(k in r for k in needs) for r in rows)


def _settled(row, key, what):
    """A finding ends in the exact line to use, or in a question for the owner."""
    return [] if row.get(key, "").strip() or row.get("ask", "").strip() else \
        ["\"%s\" is %s, so give the exact line to use in `%s`, or one question for the owner in `ask`." % (row["line"], what, key)]


def _stray_quotes(rows, allowed):
    """Words in quote marks inside a reason that nobody wrote. The same rule feedback.py holds a review to."""
    return ["\"%s\" is in quote marks, but it is in neither the piece nor the words you quoted." % said
            for r in rows for said in feedback._IN_QUOTES.findall(r.get("why", "").translate(feedback._CURLY))
            if len(said.split()) >= feedback.SHORTEST_QUOTE and not any(feedback._holds(t, said) for t in allowed)]


def _fact_problems(brand, packet, answer):
    title = answer.get("answers_title")
    if not (isinstance(answer.get("summary"), str) and answer["summary"].strip()
            and isinstance(title, dict) and all(isinstance(title.get(k), str) and title[k].strip() for k in ("question", "answer", "why"))
            and title["answer"] in ("yes", "partly", "no")
            and _rows_ok(answer.get("claims"), ("line", "verdict")) and _rows_ok(answer.get("misleading"), ("line", "why"))):
        return ["The answer is not laid out as the packet asks: summary, answers_title (yes, partly or no), claims, misleading."]
    out, text, claims = [], packet["piece"]["text"], answer["claims"]
    known, _notes = places(brand)
    named = _addresses([packet["piece"]["text"]] + packet["piece"]["sources"] + [p["text"] + " " + p["note"] for p in known if p["backs"]])
    for r in claims + answer["misleading"]:
        if not feedback._holds(text, r["line"]):
            out.append("The piece does not say \"%s\"." % r["line"])
    for r in claims:
        verdict, where, words = r["verdict"], r.get("where", "").strip(), r.get("words", "").strip()
        if verdict not in VERDICTS:
            out.append("\"%s\" is not a verdict. Choose from: %s." % (verdict, ", ".join(VERDICTS)))
            continue
        if verdict != "supported" and not r.get("why", "").strip():
            out.append("Say why \"%s\" is %s." % (r["line"], verdict))
        if verdict in ("supported", "stronger than the source") or words:    # words that say otherwise are checked too
            if len(words.split()) < feedback.SHORTEST_QUOTE and not re.search(r"\d", words):
                out.append("For \"%s\", copy at least %d words of what the source says into `words`."
                           % (r["line"], feedback.SHORTEST_QUOTE))
            elif where.startswith(("http://", "https://")):
                if where not in named:
                    out.append("%s is not a page this piece or %s's files name as a source." % (where, brand.name))
            else:
                wrong = _found_there(brand, known, where, words)
                if wrong:
                    out.append("%s. Copy the words exactly from a place in the packet, or change the verdict." % wrong)
        if verdict == "supported":
            there = grounding.evidence_numbers(words)
            lost = [n["shown"] for n in _figures(r["line"])
                    if not any(n["value"] == t["value"] and grounding.same_kind(n["units"], t["units"]) for t in there)]
            if lost:
                out.append("\"%s\" says %s, and the words you quoted do not. Quote the words that do, or change the verdict."
                           % (r["line"], ", ".join(lost)))
        if verdict in ("not supported", "stronger than the source"):
            out += _settled(r, "fix", verdict)
        if verdict == "not a claim" and _figures(r["line"]):
            out.append("\"%s\" states a figure, so it needs a real verdict." % r["line"])
    for r in answer["misleading"]:
        out += _settled(r, "fix", "misleading")
    for c in packet["claims"]:
        for m in c["marks"]:
            if not any(feedback._holds(r["line"], c["line"]) or (feedback._holds(c["line"], r["line"]) and feedback._holds(r["line"], m["words"]))
                       for r in claims):
                out.append("\"%s\" has no verdict on \"%s\"." % (c["line"], m["words"]))
    # A fix may use figures the reading itself found support for. The figure being corrected is not one of them.
    held = "\n".join([r["line"] for r in claims if r["verdict"] == "supported"] + [r.get("words", "") for r in claims])   # checked above
    new = feedback.new_numbers(held, [r.get("fix", "") for r in claims + answer["misleading"]], brand)
    if new:
        out.append("A fix states %s, which nothing here supports. Take it out, or ask the owner." % ", ".join(new))
    allowed = [text] + [r.get(k, "") for r in claims for k in ("words", "fix")] + [p["text"] for p in packet["evidence"]]
    return out + _stray_quotes(claims + answer["misleading"] + [title], allowed)


def _cold_problems(brand, packet, answer):
    ending = answer.get("ending")
    if not (all(isinstance(answer.get(k), str) and answer[k].strip() for k in ("heard", "subject", "question"))
            and isinstance(ending, dict) and ending.get("pays_off") in ("yes", "partly", "no") and isinstance(ending.get("why"), str)
            and _rows_ok(answer.get("unclear"), ("line", "kind", "why"))):
        return ["The answer is not laid out as the packet asks: heard, subject, question, unclear, ending (yes, partly or no)."]
    out, text, rows = [], packet["piece"]["text"], answer["unclear"]
    for r in rows:
        if r["kind"] not in KINDS:
            out.append("\"%s\" is not a kind of problem. Choose from: %s." % (r["kind"], ", ".join(KINDS)))
        if not (feedback._holds(text, r["line"]) or (r["kind"] == "stakes" and not r["line"].strip())):
            out.append("The piece does not say \"%s\"." % r["line"])
        if not r["why"].strip():
            out.append("Say what went wrong at \"%s\"." % r["line"])
        out += _settled(r, "rewrite", "unclear")
    if ending["pays_off"] != "yes" and not any(r["kind"] == "ending" for r in rows):
        out.append("The ending does not fully pay off, so `unclear` needs a row of the kind `ending` with the rewrite.")
    rewrites = [r.get("rewrite", "") for r in rows]
    new = feedback.new_numbers(text, rewrites, brand)
    if new:
        out.append("A rewrite states %s, which the piece does not. A first-time viewer has no facts to add." % ", ".join(new))
    return out + _stray_quotes(rows + [ending], [text] + rewrites)


def _own_words(brand, lines):
    """Which flagged lines hold a sentence the owner really said or wrote. Those are held and asked about."""
    from smf.scripts import phrases
    out = []
    for line in dict.fromkeys(lines):
        sentences = [line[a:z] for a, z in grounding._pieces(line)]
        if any(phrases.find(brand, exact=s)["passages"] for s in sentences if len(re.findall(r"\w+", s)) >= feedback.SHORTEST_QUOTE):
            out.append(line)
    return out


def is_packet(brand, name):
    return slugify(name, 120) == name and os.path.isfile(as_brand(brand).path(*HOME, name, "packet.json"))


def check(brand, packet_name, answer_path, read_by):
    """Returns (problems, the reading as a page). The reading is saved only when there are no problems."""
    brand = as_brand(brand)
    if read_by not in READ_BY:
        raise StudioError("Say who did the reading: %s." % ", ".join(READ_BY))
    if not is_packet(brand, packet_name):
        raise StudioError("There is no packet called that for %s." % brand.name)
    folder = brand.path(*HOME, packet_name)
    packet = read_json(os.path.join(folder, "packet.json"), "That packet")
    answer = read_json(answer_path, "The reader's answer")
    if _fingerprint(load_piece(brand, packet["ref"]), packet["reader"]) != packet["fingerprint"]:
        raise StudioError("The words have changed since this packet was made, so this reading is about words that are no "
                          "longer there. Prepare it again.")
    if not isinstance(answer, dict):
        return ["The answer is not laid out as the packet asks."], ""
    found = (_fact_problems if packet["reader"] == FACTS else _cold_problems)(brand, packet, answer)
    if found:
        return list(dict.fromkeys(found)), ""
    flagged = [r["line"] for r in answer["claims"] if r["verdict"] in ("not supported", "stronger than the source")] + \
              [r["line"] for r in answer["misleading"]] if packet["reader"] == FACTS else [r["line"] for r in answer["unclear"]]
    reading = {"reader": packet["reader"], "ref": packet["ref"], "fingerprint": packet["fingerprint"], "read_by": read_by,
               "at": datetime.now(timezone.utc).isoformat(timespec="microseconds"), "unread": packet["piece"]["unread"],
               "own_words": _own_words(brand, flagged), "answer": answer}
    text = reading_text(reading)
    write_json(os.path.join(folder, "reading.json"), reading)
    brands.write_text_atomic(os.path.join(folder, "reading.md"), text)
    return [], text


# ----------------------------------------------------------------------------- the reading, for the owner
def _finding(reading, row, key):
    out = ["- \"%s\"" % row["line"] if row["line"].strip() else "- (nowhere in the piece)", "  %s" % row["why"]]
    if row.get("verdict") and row.get("words", "").strip():
        out.append("  %s says: \"%s\"" % (row["where"], row["words"]))
    if row["line"] in reading["own_words"]:
        out.append("  These are the owner's own words. Do not change them: hold this and ask.")
    if row.get(key, "").strip():
        out.append("  %s: %s" % ("Only if they say so" if row["line"] in reading["own_words"] else "Use instead", row[key]))
    if row.get("ask", "").strip():
        out.append("  Ask: %s" % row["ask"])
    return out


def reading_text(reading):
    a, out = reading["answer"], []
    if reading["reader"] == FACTS:
        by = {v: [r for r in a["claims"] if r["verdict"] == v] for v in VERDICTS}
        out += ["# Fact check", "", READ_BY[reading["read_by"]], "", a["summary"], "",
                "Does it answer \"%s\"? %s. %s" % (a["answers_title"]["question"], a["answers_title"]["answer"].capitalize(),
                                                   a["answers_title"]["why"]), ""]
        for heading, rows in (("## Not supported: show these to the owner beside the piece", by["not supported"]),
                              ("## Says more than its source", by["stronger than the source"]),
                              ("## True alone, misleading here", a["misleading"]), ("## Could not be checked", by["cannot check"])):
            if rows:
                out += [heading] + [x for r in rows for x in _finding(reading, r, "fix")] + [""]
        pages = [r for r in by["supported"] if r["where"].startswith("http")]
        files = [r for r in by["supported"] if r not in pages]
        if files:
            out += ["## Supported by the brand's own files"] + ["- \"%s\" (%s: \"%s\")" % (r["line"], r["where"], r["words"]) for r in files] + [""]
        if pages:
            out += ["## Supported by an outside page, as the reader reports it (the page itself was not opened by this check)"]
            out += ["- \"%s\" (%s: \"%s\")" % (r["line"], r["where"], r["words"]) for r in pages] + [""]
        if by["not a claim"]:
            out += ["## Read as making no claim"] + ["- \"%s\" %s" % (r["line"], r["why"]) for r in by["not a claim"]] + [""]
    else:
        out += ["# First-time reader", "", READ_BY[reading["read_by"]], "", "What they took from it: %s" % a["heard"],
                "The opening was about: %s. It made them ask: %s" % (a["subject"].rstrip("."), a["question"]),
                "Does the ending pay it off? %s. %s" % (a["ending"]["pays_off"].capitalize(), a["ending"]["why"]), ""]
        if a["unclear"]:
            out += ["## Unclear on first hearing"] + [x for r in a["unclear"] for x in _finding(reading, r, "rewrite")] + [""]
        else:
            out += ["Nothing tripped them.", ""]
    if reading["unread"]:
        out += ["Not read: %s." % "; ".join(reading["unread"]), ""]
    return "\n".join(out)


def readings(brand, script="", batch="", post_id=""):
    """The newest reading of this piece by each reader, with whether its words still stand and, when they
    do not, which flagged lines are still in it: [{"reading", "current", "still_there"}]."""
    brand = as_brand(brand)
    ref = _ref(brand, script, batch, post_id)
    piece, root, newest = load_piece(brand, ref), brand.path(*HOME), {}
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        path = os.path.join(root, name, "reading.json")
        if os.path.isfile(path):
            r = read_json(path, "A saved reading (%s)" % name)
            if r["ref"] == ref and r["at"] > newest.get(r["reader"], {"at": ""})["at"]:
                newest[r["reader"]] = r
    out = []
    for reader in READERS:
        if reader in newest:
            r, a = newest[reader], newest[reader]["answer"]
            rows = [x for x in a["claims"] if x["verdict"] not in ("supported", "not a claim")] + a["misleading"] if reader == FACTS else a["unclear"]
            out.append({"reading": r, "current": r["fingerprint"] == _fingerprint(piece, reader),
                        "still_there": [x["line"] for x in rows if feedback._holds(piece["text"], x["line"])]})
    return out
