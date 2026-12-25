"""claims_record.py - everything the person is on record saying, as passages that can be found and quoted.

Read fresh from the brand's own files on every run and held in memory, so it can never be out of date and nothing
new is written anywhere. Each passage says where it comes from, when, and WHOSE WORDS it holds:

  ours      the brand's own people: a named person of the brand in a recording, their writing samples, their public
            journal entries, answers they gave in their settings, facts with a source, posts and scripts they said
            yes to word for word, and files they said hold their own words (an "our-file" position)
  not ours  a host, an interviewer, a guest, a voice nobody has named, a document nobody vouched for. These are
            shown so nobody mistakes them for the brand's words. They can never back a claim.

A question put to the person is kept beside the answer, and is not quotable. A condition said a moment before or
after ("only if you are not in pain") stays with the passage it belongs to. Whatever could not be read is listed.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3

from smf.scripts import brief as B
from smf.scripts import manifest as SM
from smf.scripts import paths as SP
from smf.studio import claims, contract, grounding, journal
from smf.studio import posts as P
from smf.studio.files import StudioError, as_brand, inside, read_json, read_text, relative, text_files
from smf.video import common as VC
from smf.video import gate

WINDOW = 120                     # words in a passage, in whole sentences
INTERJECTION = 8                 # a host's "right, sure" does not end the person's answer
HITS = 60                        # passages looked at for one claim
_DATE = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)")
# "drafted" and "mixed" are an assistant's suggestion the person kept, so they are not their words.
_THEIR_ANSWERS = frozenset({"typed", "pasted", "spoken", "quoted", "drafted-from-website"})
_AGAINST_KEYS = frozenset({"against", "myths", "mistakes"})


def plain(text):
    """For comparing words: spacing, capitals and curly quotes are not differences."""
    return " ".join(claims.straight(text).lower().split())


def _date_in(text):
    found = _DATE.findall(text or "")
    return found[-1] if found else ""


def make(kind, source, place, text, who="", ours=True, date="", asked="", against=False, about="", also=()):
    text = " ".join(str(text or "").split())
    key = "|".join((source, place, text))
    return {"id": "r" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], "kind": kind, "source": source,
            "place": place, "text": text, "who": who, "ours": ours, "date": date, "asked": asked, "against": against,
            "about": about, "also": list(also)}


def _windows(items):
    """[(sentence, tag)] in windows of about WINDOW words, each with the conditions said just before and after it."""
    out, cur, n = [], [], 0
    for sentence, tag in items:
        words = len(sentence.split())
        if cur and n + words > WINDOW:
            out.append(cur)
            cur, n = [], 0
        cur.append((sentence, tag))
        n += words
    if cur:
        out.append(cur)
    for i, win in enumerate(out):
        near = [s for w in out[max(0, i - 2):i] + out[i + 1:i + 3] for s, _t in w if claims.CONDITION.search(s)]
        yield " ".join(s for s, _t in win), win[0][1], near


def _split(kind, source, place, text, **more):
    return [make(kind, source, place, body, also=near, **more)
            for body, _tag, near in _windows([(s, None) for s in claims.sentences(text)])]


# ----------------------------------------------------------------------------- recordings
def is_ours(brand, policy, speaker):
    """Is this voice one of the brand's own people? Only a name in the brand's settings says so, except in a
    recording that has one voice and nobody to confuse it with."""
    if policy.is_unnamed(speaker):
        return len(policy.present) == 1 and policy.present == [speaker]
    said = set(gate._name_tokens(speaker))
    return not policy.is_host(speaker) and any(
        names and (said <= names or names <= said)
        for names in (set(gate._name_tokens(i.get("display_name"))) for i in brand.data.get("identities") or []))


def _recording(brand, name, own_files, notes):
    path = os.path.join(VC.transcriptions_dir(brand, name), VC.TRANSCRIPT_FILE)
    if not os.path.isfile(path):
        notes.append("The recording '%s' has no transcript, so nothing said in it was looked at." % name)
        return []
    t = VC.Transcript.load(brand, name)
    policy = gate.SpeakerPolicy.for_transcript(brand, t)
    vouched = relative(brand, path) in own_files
    if not t.labelled and not vouched:
        notes.append("The transcript of '%s' does not say who is speaking, so its words count for nobody. If only the "
                     "brand's own people speak in it, save it as one of their files: %s" % (name, relative(brand, path)))
    out, answer, asked = [], [], ""

    def close():
        for body, start, near in _windows(answer):
            out.append(make("recording", name, "at %s" % VC.fmt_ts(start, 0), body, who, True, _date_in(name),
                            asked, also=near))
        del answer[:]
    who = ""
    for turn in t.turns():
        mine = vouched if not t.labelled else is_ours(brand, policy, turn["speaker"])
        if mine:
            if answer and who != turn["speaker"]:
                close()
            who = turn["speaker"]
            answer += [(s, turn["start"]) for s in claims.sentences(turn["text"])]
            continue
        if answer and len(turn["text"].split()) <= INTERJECTION and "?" not in turn["text"]:
            continue
        close()
        asked = turn["text"][-300:] if t.labelled else ""
        out += _split("recording", name, "at %s" % VC.fmt_ts(turn["start"], 0), turn["text"], ours=False,
                      who=turn["speaker"] or "a voice nobody has named", date=_date_in(name))
    close()
    if t.labelled and not any(p["ours"] for p in out):
        notes.append("Nobody in '%s' matches a person in the brand's settings (it has: %s), so none of it counts as "
                     "the brand's own words." % (name, ", ".join(policy.present)))
    return out


# ----------------------------------------------------------------------------- what they wrote and said yes to
def _settings(brand):
    out = []

    def walk(value, path):
        if isinstance(value, list):
            for v in value:
                walk(v, path)
        elif isinstance(value, dict):
            words = value.get("value") or value.get("text")
            if isinstance(words, str) and value.get("source") in _THEIR_ANSWERS:
                out.extend(_split("settings", "the brand's settings", " > ".join(path), words, who=brand.name,
                                  against=bool(_AGAINST_KEYS & set(path))))
            for k, v in value.items():
                walk(v, path + [k])
    walk(brand.data, [])
    for o in brand.data.get("offers") or []:
        if isinstance(o, dict) and o.get("name"):
            words = ". ".join(str(v).strip().rstrip(".") for k, v in o.items() if isinstance(v, str) and v.strip()
                              and k not in ("id", "link", "url", "source"))
            out.append(make("settings", "the brand's settings", "offers > %s" % o["name"], words + ".", brand.name))
    return out


def _posts(brand, blocked):
    from smf.posting import results as R            # results.py imports the sender, which imports claims.py
    out = []
    for path in R.batch_files(brand):
        name = os.path.basename(path)
        try:
            posts, _meta = P.load_batch(path, brand.id)
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise
        except ValueError:                          # another brand's batch: not this brand's record
            continue
        for post in posts:
            text = P.publishable_text(post)
            said_yes = post.approved_at and (post.approved_text_sha or "").partition(".")[0] == P._shown_sha(post)
            if post.status in ("rejected", "blocked") or not said_yes or claims.fingerprint(text) in blocked:
                continue
            out += _split("approved post", name, "post %s" % post.id, text, who=brand.name, date=post.approved_at[:10],
                          about="post:%s:%s" % (name, post.id))
    return out


def script_words(text):
    """Every word of a script a viewer would hear or read, in order."""
    brief = B.parse(text)
    return "\n".join([w for _where, w in brief.spoken()] + [s.on_screen for _k, s in B.sections(brief)
                                                            if B.is_filled(s.on_screen)])


def _scripts(brand, blocked):
    out = []
    for batch in SP.list_batches(brand):
        for e in SM.load(brand, batch)["scripts"]:
            yes = e.get("words_yes") or {}
            text = SM.script_text(brand, batch, e) if yes.get("sha") else None
            if text is None or yes["sha"] != SM.file_sha(text) or e["status"] == SM.CUT:
                continue
            words = script_words(text)
            if claims.fingerprint(words) not in blocked:
                out += _split("approved script", batch, "script %s" % e["id"], words, who=brand.name,
                              date=str(yes.get("at") or "")[:10], about="script:%s:%s" % (batch, e["id"]))
    return out


def _files(brand, own_files, notes):
    folder, out = brand.path("Inputs", "Material"), []
    inventory, skip = brand.path("_state", "inventory.json"), set()
    if os.path.isfile(inventory):
        data = read_json(inventory, "The list of %s's material" % brand.name)
        skip = {s.get("name") for s in (data.get("sources") or []) if isinstance(s, dict) and s.get("dont_use")}
    readable = text_files(folder)
    extra = [inside(brand, rel) for rel in own_files if not rel.endswith("/" + VC.TRANSCRIPT_FILE)]
    for path in readable + [p for p in extra if p and p not in readable]:
        rel = relative(brand, path)
        if os.path.basename(path) in skip:
            continue
        ours = rel in own_files
        out += _split("file", rel, "", read_text(path)[0], ours=ours, who=brand.name if ours else "nobody has said whose",
                      date=_date_in(rel))
    others = sorted({p for p in text_files(folder, ("",))} - set(readable))
    if others:
        notes.append("%d file(s) in Inputs/Material cannot be read as text here (%s), so nothing in them was looked at."
                     % (len(others), ", ".join(os.path.basename(p) for p in others[:3])))
    if any(not p["ours"] for p in out):
        notes.append("Some files in Inputs/Material are not marked as the brand's own words, so they back nothing. If one "
                     "is theirs (a page of their website, a talk they wrote), save it as one of their files.")
    return out


def build(brand):
    """(passages, notes). A file that is damaged stops the run: a record with a hole in it looks like agreement."""
    brand = as_brand(brand)
    notes, positions = [], claims.load_positions(brand)
    own_files = {p["says"].replace("\\", "/") for p in positions if p["kind"] == "our-file"}
    # Words that needed a person's decision are never evidence for the next draft.
    blocked = {r["fingerprint"] for r in claims.read_log(brand) if r["reasons"]}
    out = []
    for p in positions:
        if p["kind"] != "our-file":
            words = ". ".join(x.rstrip(".") for x in [p["says"]] + ([] if p["kind"] == "retired" else p.get("must") or []))
            out.append(make("position", "what they set", "%s, %s" % (p["id"], claims.KINDS[p["kind"]]), words + ".",
                            p["by"], date=p.get("on") or "", against=p["kind"] in ("no", "retired", "not-offered")))
            if p.get("now"):
                out.append(make("position", "what they set", "%s, what they say now" % p["id"], p["now"], p["by"],
                                date=p.get("on") or ""))
    try:
        for name in VC.list_recordings(brand):
            out += _recording(brand, name, own_files, notes)
        for chunk in contract.load_own_words(brand, budget=10 ** 9)[0]:
            if not journal.is_journal(brand, brand.path(*chunk["file"].split("/"))):
                out += _split("their writing", chunk["file"], "", chunk["text"], who=brand.name, date=_date_in(chunk["file"]))
        for e in journal.public_entries(brand):
            if e["kind"] == "owner":
                out += _split("journal", "their journal", "entry %s" % e["id"], e["text"], who=brand.name, date=e["date"],
                              asked=e["asked"])
        out += _settings(brand)
        facts, fact_notes = grounding.load_facts(brand)
        notes += fact_notes
        out += [make("fact", "their facts", "%s (%s)" % (f["id"], f["source"]), f["claim"], brand.name) for f in facts]
        out += _posts(brand, blocked)
        out += _scripts(brand, blocked)
        out += _files(brand, own_files, notes)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise StudioError("Something on record for %s could not be read (%s), so nothing can be checked against it yet."
                          % (brand.name, e))
    except VC.VideoError as e:
        raise StudioError(str(e))
    return [p for p in out if p["text"]], notes


# ----------------------------------------------------------------------------- finding what bears on a claim
class Record(object):
    def __init__(self, brand, extra=()):
        passages, self.notes = build(brand)
        self.passages = {p["id"]: p for p in list(extra) + passages}
        self.rows = list(self.passages.values())
        self.index = sqlite3.connect(":memory:")
        self.index.execute("CREATE VIRTUAL TABLE passages USING fts5(body, tokenize='porter unicode61')")
        self.index.executemany("INSERT INTO passages(rowid, body) VALUES (?,?)",
                               ((i, " ".join([p["text"], p["asked"]])) for i, p in enumerate(self.rows)))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.index.close()

    def search(self, words, limit=HITS, not_about=()):
        # shortcut: finds words, not meanings, as the source library does. "Nothing found" is said as exactly that.
        found = {w.lower() for w in re.findall(r"\w+", claims.straight(words))}
        found = [w for w in found if w not in grounding._STOP and (len(w) > 2 or w.isdigit())] or list(found)
        if not found:
            return []
        hits = self.index.execute("SELECT rowid FROM passages WHERE passages MATCH ? ORDER BY bm25(passages), rowid",
                                  (" OR ".join('"%s"' % w for w in sorted(found)),))
        rows = (self.rows[i] for (i,) in hits)
        return [p for p in rows if not p["about"] or p["about"] not in not_about][:limit]

    def for_and_against(self, claim, not_about=()):
        """{"for", "against": [(passage, why)], "others", "more"}. The two lists are found separately, so a pile of
        agreement can never push the one sentence that disagrees out of sight."""
        terms, claim_no = set(grounding.key_terms(claim)), claims.NO.search(claims.straight(claim))
        numbers = grounding.evidence_numbers(claim)
        hits = self.search(claim, not_about=not_about)
        ours, against = [p for p in hits if p["ours"]], []
        for rank, p in enumerate(ours):
            best = (0, "")
            said, before = [claims.straight(s) for s in claims.sentences(p["text"])] + p["also"], ""
            for s in said:
                near = len(terms & set(grounding.key_terms(before + " " + s)))
                before, why = s, ""
                if claims.CONDITION.search(s):
                    why = "carries a condition"
                elif claims.NO.search(s):
                    why = "says no to something"
                elif any(grounding.same_kind(a["units"], b["units"]) and a["value"] != b["value"] for a in numbers
                         for b in grounding.evidence_numbers(s)):
                    why = "has a different amount"
                elif claim_no and near > 1:
                    why = "says it without the \"no\""
                if why and near > best[0]:
                    best = (near, why)
            if p["against"]:
                best = (best[0] + 100, claims.KINDS["no"] if p["kind"] != "position" else p["place"].split(", ", 1)[-1])
            if best[0]:
                against.append((-best[0], rank, p, best[1]))
        against.sort(key=lambda x: x[:2])
        return {"for": [p for p in ours if not p["against"]][:4], "against": [(p, why) for _n, _r, p, why in against[:5]],
                "more": max(0, len(against) - 5), "others": [p for p in hits if not p["ours"]][:2]}


def where(p):
    return ", ".join(x for x in (p["kind"], p["source"], p["place"], p["who"], p["date"] or "no date") if x)
