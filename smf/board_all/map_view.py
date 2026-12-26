"""map_view.py - the Map: everything one brand has posted or booked, filed by what it is about.

    factory.py map --brand <id>                    how much is sorted, and what is left
    factory.py map --brand <id> --to-sort          the posts nobody has sorted yet, to read (--part 2 for the next ones)
    factory.py map --brand <id> --save FILE        file them: checked first, and nothing is saved if anything is wrong
    factory.py map --all --now                     the same for what is new, by the AI program on this computer (map_sort.py)

The posts are the calendar's own (calendar_view.entries), so the Map and the Calendar never disagree. The same words on
several networks are one piece. What a piece is about is kept in the brand's Studio/content-map.json:

    {"brand": "maple-and-main", "other": "The shop",
     "topics": {"Flat loaves": "sourdough-at-home", "Holidays": "other"},      topic -> one of the brand's subjects, or "other"
     "filed": {"3f2a90c1de": ["Flat loaves"]}}                                 piece -> one or two topics, the main one first

A piece nobody filed goes under the subject its post was written for, when the Factory made it, and is otherwise said to be
not sorted. The page reads and never writes; only --save and the morning sorting do. "unsure" holds the pieces the morning
sorting could not place: it does not ask about them again, and the chat still lists them. "under" holds a piece that belongs to a
pillar and to none of its topics, "suggested" the topic it would need, and "declined" the suggestions a person said no to.
"""
from __future__ import annotations

import argparse
import hashlib
import re
from collections import defaultdict
from datetime import datetime, timezone

from smf import brands
from smf.board_all import calendar_view as CV
from smf.posting import channels as CH
from smf.posting import overview as O
from smf.studio.files import StudioError, locked, read_json, write_json

FILE = ("Studio", "content-map.json")
OTHER = "other"                                             # what belongs to none of the brand's subjects: news, holidays, the team
OTHER_NAME = "Everything else"
PART = 400                                                  # how many pieces are listed at a time
SAME = 45                                                   # letters that must match for two posts to be one piece
_ENDS = tuple(".?!\"”)…")


def _piece_id(text):
    """The same id for the same opening words, whatever the network did to the spaces, capitals, emoji and links. "" for no words."""
    said = re.sub(r"[\W_]+", " ", re.sub(r"https?://\S+", " ", text.casefold())).strip()[:SAME].strip()
    return hashlib.sha256(said.encode("utf-8")).hexdigest()[:10] if said else ""


def _cut(text):
    """Records keep only the start of some posts, and stop in the middle of a word."""
    return re.sub(r"[\s….,]*\S*$", "", text) + "…"


def pieces(brand, now=None):
    """([pieces], [posts with no words], [what could not be read], how old the calendar is)."""
    rows, bad, said = CV.entries(brand, now or datetime.now(timezone.utc))
    groups, wordless = defaultdict(list), []
    for r in rows:
        key = _piece_id(r["caption"] or r["title"])
        if key:
            groups[key].append(r)
        else:
            wordless.append(r)
    out = []
    for key, same in groups.items():
        words = max((r["caption"] for r in same), key=len).strip()
        title = max((r["title"] for r in same), key=len) or " ".join(words.split())[:100]
        if words.endswith("…") and len(title) > len(words):
            words = _cut(title)
        if len(title) > 70 and (len(words) > len(title) or len(title) >= 99) and not title.endswith(_ENDS):
            title = _cut(title)
        out.append({"id": key, "title": title, "words": words, "rows": sorted(same, key=lambda r: r["day"], reverse=True)})
    out.sort(key=lambda p: (p["rows"][0]["day"], p["id"]), reverse=True)
    return out, wordless, bad, said


def load(brand):
    """What was filed. Topics under a subject the brand no longer has are left out, so their posts are sorted again."""
    path = brand.path(*FILE)
    try:
        data = read_json(path, "The Map's sorting") if brands.own_file(brand.home, path) else {}
    except StudioError:
        raise StudioError("The Map's sorting (content-map.json in this brand's Studio folder) is damaged and cannot be read. Nothing was changed.")
    if not isinstance(data, dict) or not all(isinstance(data.get(k, {}), dict) for k in ("topics", "filed")):
        raise StudioError("The Map's sorting is not in the shape the Factory writes. Nothing was changed.")
    if data.get("brand") not in (None, brand.id):
        raise StudioError("The Map's sorting belongs to %s, not to %s. Nothing was loaded." % (data.get("brand"), brand.id))
    known = {p["id"] for p in brand.data.get("pillars") or []} | {OTHER}
    topics = {str(t): s for t, s in data.get("topics", {}).items() if isinstance(s, str) and s in known}
    filed = {k: [t for t in v if isinstance(t, str) and t in topics] for k, v in data.get("filed", {}).items() if isinstance(v, list)}
    unsure = [k for k in data.get("unsure") or [] if isinstance(k, str)] if isinstance(data.get("unsure"), list) else []
    filed = {k: v for k, v in filed.items() if v}
    group = lambda k: data.get(k) if isinstance(data.get(k), dict) else {}
    under = {k: s for k, s in group("under").items() if isinstance(s, str) and s in known and k not in filed}
    declined = [str(n) for n in data.get("declined") or []] if isinstance(data.get("declined"), list) else []
    gone = {n.casefold() for n in list(topics) + declined}
    suggested = {str(n): {"pillar": x["pillar"], "pieces": [i for i in x.get("pieces") or [] if under.get(i) == x["pillar"]]}
                 for n, x in group("suggested").items() if isinstance(x, dict) and x.get("pillar") in known and str(n).casefold() not in gone}
    return {"other": str(data.get("other") or OTHER_NAME), "topics": topics, "filed": filed, "unsure": unsure, "under": under,
            "suggested": {n: x for n, x in suggested.items() if x["pieces"]}, "declined": declined}


def write(brand, kept):
    """Save what `load` gives, whole. The caller holds the lock."""
    write_json(brand.path(*FILE), dict({k: kept[k] for k in ("other", "topics", "filed", "unsure", "under", "suggested", "declined")}, brand=brand.id))


def build(brand, now=None):
    """What the page draws."""
    now = now or datetime.now(timezone.utc)
    found, wordless, bad, said = pieces(brand, now)
    try:
        kept = load(brand)
    except StudioError as e:                                # the posts are still shown, and the page says why they are not sorted
        kept, bad = {"other": OTHER_NAME, "topics": {}, "filed": {}, "unsure": [], "under": {}}, bad + [str(e)]
    subjects = {p["id"]: p["name"] for p in brand.data.get("pillars") or []}
    written_for = {p.topic_id: p.pillar for _batch, p in O._batches(brand)[0] if p.topic_id and p.pillar in subjects}
    out = []
    for p in found:
        topics = kept["filed"].get(p["id"], [])[:2]
        subject = kept["topics"][topics[0]] if topics else kept["under"].get(p["id"]) or next((written_for[r["piece"]] for r in p["rows"] if r["piece"] in written_for), "")
        out.append({"t": p["title"], "w": p["words"], "k": topics, "s": subject,
                    "r": [[r["platform"], r["page"], r["day"], r["state"], CV.SAYS[r["state"]]] for r in p["rows"]],
                    "next": sorted({r["platform"] for r in p["rows"] if r["state"] == "booked"})})
    used = {p["s"] for p in out}
    rows = [r for p in found for r in p["rows"]] + wordless    # every post is counted, drawn or not
    return {"name": brand.name, "updated": (CH.last_result(brand) or {}).get("checked_at") or "", "today": now.astimezone(timezone.utc).date().isoformat(),
            "subjects": [{"id": i, "name": n} for i, n in subjects.items()] + ([{"id": OTHER, "name": kept["other"]}] if OTHER in used else []),
            "topics": [{"name": t, "subject": s} for t, s in kept["topics"].items()], "pieces": out,
            "networks": sorted({r["platform"] for r in rows if r["platform"]}),
            "out": sum(r["state"] == "out" for r in rows), "booked": sum(r["state"] == "booked" for r in rows),
            "wordless": len(wordless), "unsorted": sum(not p["s"] for p in out), "said": said, "could_not_read": bad}


def save(brand, new, only_new=False):
    """File pieces and add topics. Everything is checked first; {"filed", "left"} of what is now sorted and what is not.
    `only_new`: what somebody filed in the meantime is left as it is."""
    if not isinstance(new, dict) or not all(isinstance(new.get(k, {}), dict) for k in ("topics", "filed")):
        raise StudioError('That file is not in the shape the Map reads: {"topics": {topic: subject}, "filed": {piece: [topics]}}. Nothing was saved.')
    path, found = brand.path(*FILE), {p["id"] for p in pieces(brand)[0]}
    subjects = [p["id"] for p in brand.data.get("pillars") or []] + [OTHER]
    with locked(path):
        kept = load(brand)
        topics, filed, wrong = dict(kept["topics"], **new.get("topics", {})), new.get("filed", {}), []
        wrong += ["The topic '%s' is under '%s', which is not one of this brand's subjects (%s)." % (t, s, ", ".join(subjects))
                  for t, s in new.get("topics", {}).items() if s not in subjects]
        for key, names in filed.items():
            if key not in found:
                wrong.append("There is no piece %s in this brand's posts." % key)
            elif not isinstance(names, list) or not 1 <= len(names) <= 2 or len(set(map(str, names))) != len(names):
                wrong.append("Piece %s needs one or two different topics." % key)
            else:
                wrong += ["Piece %s is filed under '%s', which is not in the list of topics." % (key, t) for t in names if t not in topics]
        if wrong:
            raise StudioError("Nothing was saved:\n  - " + "\n  - ".join(wrong[:20]) + ("\n  and %d more" % (len(wrong) - 20) if len(wrong) > 20 else ""))
        everything = dict(filed, **kept["filed"]) if only_new else dict(kept["filed"], **filed)
        under = {k: s for k, s in dict(kept["under"], **new.get("under") or {}).items() if k in found and k not in everything and s in subjects}
        unsure = sorted((set(kept["unsure"]) | {str(i) for i in new.get("unsure") or []}) & found - set(everything) - set(under))
        suggested = dict(kept["suggested"])
        for name, x in (new.get("suggested") or {}).items():
            same = next((n for n in suggested if n.casefold() == name.casefold()), name)
            suggested[same] = {"pillar": x["pillar"], "pieces": sorted(set(suggested.get(same, {}).get("pieces", [])) | set(x["pieces"]))}
        write(brand, dict(kept, other=str(new.get("other") or kept["other"]), topics=topics, filed=everything, unsure=unsure, under=under, suggested=suggested))
    return {"filed": len(filed), "left": len(found - set(everything) - set(under))}


def _status(brand):
    d = build(brand)
    print("%s: %d posts went out and %d are booked, as %d different pieces." % (brand.name, d["out"], d["booked"], len(d["pieces"])))
    for why in d["could_not_read"]:
        print("  Could not read: %s" % why)
    print("  %s" % d["said"])
    if not brand.data.get("pillars"):
        print("  This brand has no pillars yet, so there is nothing to file its posts under. Set them up first (pillars.md in the plan-content skill).")
    elif d["unsorted"]:
        print("  %d are not sorted yet. To read them: --to-sort" % d["unsorted"])
    elif d["pieces"]:
        print("  Every piece is sorted.")
    if d["wordless"]:
        print("  %d posts were saved with no words, so nobody can say what they are about. They are counted, and not drawn." % d["wordless"])
    return 0


def _to_sort(brand, part):
    from smf.board_all import map_sort
    kept = load(brand)
    left = [p for p in pieces(brand)[0] if p["id"] not in kept["filed"] and p["id"] not in kept["under"]]
    parts = max(1, -(-len(left) // PART))
    if not left:
        print("Every piece is sorted.")
        return 0
    if not 1 <= part <= parts:
        print("There are %d parts. Ask for one from 1 to %d." % (parts, parts))
        return 1
    print(map_sort.RULES + "\n")
    print("Pillars: %s" % ", ".join("%s (%s)" % (p["id"], p["name"]) for p in brand.data.get("pillars") or []) + ", other (%s)" % kept["other"])
    print("Topics so far: %s" % (", ".join("%s [%s]" % x for x in sorted(kept["topics"].items(), key=lambda x: (x[1], x[0]))) or "none"))
    print("Part %d of %d. %d pieces to sort: piece, then how it opens." % (part, parts, len(left)))
    for p in left[(part - 1) * PART:part * PART]:
        print("%s  %s" % (p["id"], " ".join(p["words"].split())[:130]))
    return 0


def cli_map(args):
    ap = argparse.ArgumentParser(prog="factory.py map", description="Sort a brand's posts by what they are about, for the Topics map on the Explore page.",
                                 allow_abbrev=False)
    who = ap.add_mutually_exclusive_group(required=True)
    who.add_argument("--brand", help="the brand id; there is no default brand")
    who.add_argument("--all", action="store_true", help="every brand on this computer, with --now")
    who.add_argument("--by-itself", choices=("on", "off", "show"), help="the sorting of new posts every morning, on this computer")
    what = ap.add_mutually_exclusive_group()
    what.add_argument("--now", action="store_true", help="have the AI program on this computer sort what is new, as it does every morning")
    what.add_argument("--to-sort", action="store_true", help="list the pieces nobody has sorted yet")
    what.add_argument("--save", metavar="FILE", help="file pieces under topics, from a JSON file")
    ap.add_argument("--part", type=int, default=1, help="with --to-sort: which part of a long list")
    a = ap.parse_args(args)
    from smf.board_all import map_sort
    if a.by_itself:
        if a.by_itself != "show":
            map_sort.turn(a.by_itself == "on")
        if not map_sort.answered():
            print("New posts are not sorted for the Map by themselves yet: nobody on this computer has been asked. It uses the AI plan "
                  "they are signed in with, so ask them once, then run this with on or off.")
            return 0
        print("New posts are%s sorted for the Map every morning, after the channel check.%s" % (
            "" if map_sort.is_on() else " not", "" if map_sort.program() or not map_sort.is_on() else " %s is not on this computer, so your AI does it in the chat." % map_sort.NAME))
        if map_sort.is_on() and map_sort.program():
            print("It is done by %s, on the plan you are signed in with." % map_sort.NAME)
        return 0
    if a.all:
        if not a.now:
            print("Say what to do for every brand: --now sorts what is new.")
            return 2
        return 3 if map_sort.every_brand() else 0
    try:
        brand = brands.load(a.brand)
        if a.now:
            got = map_sort.sort_new(brand)
            print("%s: %d pieces sorted, %d too vague to place, %d not looked at%s." % (brand.name, got["filed"], got["unsure"], got["left"], ": " + got["why"] if got["why"] else ""))
            return 3 if got["left"] else 0
        if a.save:
            got = save(brand, read_json(a.save, "The file with the sorting"))
            print("Filed %d pieces for %s. %s" % (got["filed"], brand.name, "%d are not sorted yet." % got["left"] if got["left"] else "Every piece is sorted."))
            return 0
        return _to_sort(brand, a.part) if a.to_sort else _status(brand)
    except (brands.BrandError, StudioError) as e:
        print(str(e))
        return 1
