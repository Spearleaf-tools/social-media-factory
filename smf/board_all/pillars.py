"""pillars.py - a brand's pillars as one table: what it wants to be known for, the topics inside each, and how to talk about them.

    factory.py pillars --brand <id>                 the table as it stands
    factory.py pillars --brand <id> --save FILE     put a table in its place, after the person said yes to it: {"rows": [...]}
    factory.py pillars --brand <id> --suggest FILE  put a first table on the page, not saved: their press on Save there is the yes

A row is {"name", "topics": [names]} and, when there is something to say, "focus" (true for the few that come first), "get", "words",
"always", "never" and "note" (for one topic only). "circle" is the person's own mark, "close" or "wide": left out of a row, the one there
stays; "" takes it off. A suggested table never carries one. A row that is there already also has its "id", so a new name stays the same pillar.

ONE LIST EACH. The pillars and their instructions are the brand's own settings (`pillars` in brand-master.json). The topics are the
Map's list (Studio/content-map.json), so what a person types here is what posts are sorted under, and nothing can drift apart.
A topic that is taken out leaves its posts unsorted, and the next sorting finds them a new place. The sorting never adds a topic
here: it suggests one (`suggested`), and the person adds it or says no. Planning, the brief a post is
written from and a script's starter all read this (`topics.pillar_says`). Posts and scripts that exist are never touched.

A suggested table (Studio/pillars-suggested.json) is only for the page, and only while the brand has no pillars. No tool may plan or
write from it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os

from smf import brands
from smf.board_all import door
from smf.board_all import map_view as MV
from smf.studio.files import StudioError, locked, read_json, write_json
from smf.studio import topics as T
from smf.studio.topics import PILLAR_SAYS

SAYS = tuple(k for k, _label in PILLAR_SAYS)
SUGGESTED = ("Studio", "pillars-suggested.json")
MOST_PILLARS, MOST_TOPICS, LONG_NAME, LONG_TEXT = 40, 40, 60, 1000


class Changed(StudioError):
    """Somebody else saved the table since it was shown."""


def _plain(name):
    """A topic as the table shows it. A comma parts two topics there, so an older name with one in it gets a slash."""
    return " ".join(str(name).replace(",", " /").split())


def read(brand):
    """What the page shows, and the mark that says which version that was."""
    kept, inside = MV.load(brand), {}
    for topic, subject in kept["topics"].items():
        inside.setdefault(subject, []).append(_plain(topic))
    rows = [dict({k: str(p.get(k) or "") for k in SAYS}, id=p["id"], name=p["name"], focus=bool(p.get("focus")), circle=T.circle(p), topics=inside.get(p["id"], []))
            for p in brand.data.get("pillars") or []]
    return {"rows": rows, "seen": hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]}


def view(brand):
    d, count = read(brand), {}
    for p in MV.build(brand)["pieces"]:
        count[p["s"]] = count.get(p["s"], 0) + 1
    want = {}
    for name, x in sorted(MV.load(brand)["suggested"].items(), key=lambda x: (-len(x[1]["pieces"]), x[0])):
        if len(x["pieces"]) > 1 and len(want.setdefault(x["pillar"], [])) < 3:       # one post is no reason for a topic
            want[x["pillar"]].append({"name": name, "posts": len(x["pieces"])})
    out = dict(d, client=brand.id, name=brand.name, posts={r["id"]: count.get(r["id"], 0) for r in d["rows"]}, suggested=want, mostly_wide=T.MOSTLY_WIDE)
    draft = [] if d["rows"] else _suggested(brand)
    return dict(out, rows=draft, draft=True) if draft else out                  # `seen` stays the saved table's, so Save works as ever


def _suggested(brand):
    """The table the AI put on the page, or []. One that is damaged, another brand's or not fit to save is not shown."""
    path = brand.path(*SUGGESTED)
    try:
        data = read_json(path, "The suggested pillars") if brands.own_file(brand.home, path) else {}
        if not isinstance(data, dict) or data.get("brand") != brand.id:
            return []
        return [dict(r, id="", circle="") for r in _checked(brand, data.get("rows"))]      # none of them is a pillar yet, and only the person marks one
    except StudioError:
        return []


def suggest(brand, rows):
    """Put a first table on the page for the person to correct, checked as `save` checks it. How many rows it has."""
    with locked(brand.path(*MV.FILE)):
        brand = brands.load(brand.id)
        if brand.data.get("pillars"):
            raise StudioError("%s has pillars already, so nothing was put on the page. Show the change in the chat, and use --save after their yes." % brand.name)
        rows = _checked(brand, rows)
        if not rows:
            raise StudioError("There are no pillars in that file, so nothing was put on the page.")
        write_json(brand.path(*SUGGESTED), {"brand": brand.id, "rows": rows})
    return len(rows)


def _checked(brand, rows):
    """The rows, tidied, or a StudioError that names what to change."""
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise StudioError("That did not arrive as a table, so nothing was saved.")
    had, out, wrong, names, owner = {p["id"] for p in brand.data.get("pillars") or []}, [], [], set(), {}
    taken = set(had) | {MV.OTHER}
    for r in rows:
        name = " ".join(str(r.get("name") or "").split())
        topics = r.get("topics") or []
        if not name and not topics and not any(str(r.get(k) or "").strip() for k in SAYS):
            continue                                        # a row somebody added and left empty
        said = "“%s”" % name
        if not name:
            wrong.append("One pillar has no name yet.")
        elif len(name) > LONG_NAME:
            wrong.append("%s is too long for a name. Keep it under %d letters." % (said, LONG_NAME))
        elif name.casefold() in names:
            wrong.append("There are two pillars called %s." % said)
        names.add(name.casefold())
        if not isinstance(topics, list):
            topics = []
            wrong.append("The topics of %s did not arrive as a list." % said)
        tidy = []
        for t in dict.fromkeys(_plain(t) for t in topics):
            if not t or t.casefold() in (x.casefold() for x in tidy):
                continue
            if len(t) > LONG_NAME:
                wrong.append("The topic “%s…” is too long. Put a comma between two topics." % t[:40])
            elif t.casefold() in owner:
                wrong.append("The topic “%s” is in both %s and %s. Keep it in one." % (t, owner[t.casefold()], said))
            else:
                owner[t.casefold()] = said
                tidy.append(t)
        if len(tidy) > MOST_TOPICS:
            wrong.append("%s has %d topics. Split it into two pillars." % (said, len(tidy)))
        one = r.get("id") if r.get("id") in had else None
        if not one and name:
            base = one = (brands.slugify(name) or "pillar")[:40].strip("-")
            n = 2
            while one in taken:
                one, n = "%s-%d" % (base, n), n + 1
            taken.add(one)
        texts = {k: str(r.get(k) or "").strip() for k in SAYS}
        wrong += ["The instructions for %s are too long in one place. Keep each under %d letters." % (said, LONG_TEXT) for v in texts.values() if len(v) > LONG_TEXT][:1]
        if r.get("circle") not in (None, "") + tuple(T.CIRCLES):
            wrong.append("The mark on %s can only be close, wide or empty." % said)
        out.append(dict(texts, id=one, name=name, focus=r.get("focus") is True, circle=r.get("circle"), topics=tidy))
    ids = [r["id"] for r in out if r["id"]]
    if len(ids) != len(set(ids)):
        wrong.append("The same pillar is in the table twice.")
    if len(out) > MOST_PILLARS:
        wrong.append("That is %d pillars. The most is %d." % (len(out), MOST_PILLARS))
    if wrong:
        raise StudioError("Nothing was saved. " + " ".join(dict.fromkeys(wrong)))
    return out


def save(brand, rows, seen=None, declined=()):
    """Put this table in place of the one there. `seen` is the version the person was looking at; None skips that check (the chat has just read it).
    `declined`: suggested topics they said no to."""
    path = brand.path(*MV.FILE)
    with locked(path):
        brand = brands.load(brand.id)
        if seen is not None and seen != read(brand)["seen"]:
            raise Changed("Your pillars were changed somewhere else after this page showed them, so nothing was saved. What you typed is still here. Reload the page to see the newer ones.")
        rows, kept = _checked(brand, rows), MV.load(brand)
        was = {p["id"]: p for p in brand.data.get("pillars") or []}
        pillars = []
        for r in rows:
            p = {k: v for k, v in was.get(r["id"], {}).items() if k not in SAYS + ("name", "focus")}      # what else a pillar holds stays (its "about")
            if r["circle"]:
                p["circle"] = r["circle"]
            elif r["circle"] == "" and T.circle(p):
                del p["circle"]
            pillars.append(dict(p, id=r["id"], name=r["name"], **({"focus": True} if r["focus"] else {}), **{k: r[k] for k in SAYS if r[k]}))
        # the same topic in other capitals, or with its comma gone, keeps its posts
        now = {t.casefold(): t for r in rows for t in r["topics"]}
        topics = {t: r["id"] for r in rows for t in r["topics"]}
        topics.update({t: s for t, s in kept["topics"].items() if s == MV.OTHER and _plain(t).casefold() not in now})
        named = {t: now.get(_plain(t).casefold(), t) for t in kept["topics"]}
        filed = {piece: [named[t] for t in ts if named[t] in topics] for piece, ts in kept["filed"].items()}
        filed = {k: v for k, v in filed.items() if v}
        for name, x in kept["suggested"].items():           # a suggestion they took: the posts it was made for come along
            topic = now.get(name.casefold())
            if topic and topics.get(topic) == x["pillar"]:
                filed.update({i: [topic] for i in x["pieces"]})
        no = [str(n)[:LONG_NAME] for n in declined if str(n).casefold() not in now] if isinstance(declined, (list, tuple)) else []
        brand = brands.update(brand.id, {"pillars": pillars})                    # checks the whole brand first
        MV.write(brand, dict(kept, topics=topics, filed=filed, under={k: s for k, s in kept["under"].items() if k not in filed}, declined=sorted(set(kept["declined"]) | set(no))))
        if os.path.lexists(brand.path(*SUGGESTED)):
            os.remove(brand.path(*SUGGESTED))                                    # answered: the saved table is the one now
    return brand


def _show(brand):
    d = view(brand)
    if d.get("draft") or not d["rows"]:
        print("%s has no pillars yet." % brand.name)
        if d["rows"]:
            print("%d suggested ones are on the page. Nothing is saved until the person presses Save there." % len(d["rows"]))
        return 0
    for r in d["rows"]:
        print("%s%s  [%s]  %d different posts" % ("* " if r["focus"] else "  ", r["name"], r["id"], d["posts"][r["id"]]))
        print("    topics: %s" % (", ".join(r["topics"]) or "(none yet)"))
        if r["circle"]:
            print("    reaches: %s (%s)" % (T.CIRCLES[r["circle"]], r["circle"]))
        for k, label in PILLAR_SAYS:
            if r[k]:
                print("    %s: %s" % (label, " / ".join(r[k].splitlines())))
    if any(r["focus"] for r in d["rows"]):
        print("* comes first when the next posts are planned.")
    if T.mix_note(d["rows"]):
        print("A note, never a stop: " + T.mix_note(d["rows"]))
    return 0


def cli_pillars(args):
    ap = argparse.ArgumentParser(prog="factory.py pillars", description="A brand's pillars: what it wants to be known for, and the topics inside each.", allow_abbrev=False)
    ap.add_argument("--brand", required=True, help="the brand id; there is no default brand")
    what = ap.add_mutually_exclusive_group()
    what.add_argument("--save", metavar="FILE", help="put the table in this JSON file in place of the one there, after the person said yes to it")
    what.add_argument("--suggest", metavar="FILE", help="for a brand with no pillars yet: put this table on the page, where only the person's Save makes it theirs")
    a = ap.parse_args(args)
    try:
        brand = brands.load(a.brand)
        if a.save or a.suggest:
            data = read_json(a.save or a.suggest, "The file with the pillars")
            rows = data.get("rows") if isinstance(data, dict) else None
        if a.suggest:
            print("Put %d suggested pillars on the page for %s. Nothing is saved until they press Save there: http://127.0.0.1:%d/?client=%s#pillars"
                  % (suggest(brand, rows), brand.name, door.PORT, brand.id))
            return 0
        if a.save:
            brand = save(brand, rows)
            print("Saved %d pillars for %s." % (len(brand.data["pillars"]), brand.name))
        return _show(brand)
    except (brands.BrandError, StudioError) as e:
        print(str(e))
        return 1
