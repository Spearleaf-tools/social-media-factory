"""cli.py - `factory.py shoot <step> --brand <id> ...`

    status   what is ready to film, the sheets already made, and the one next step
    make     the filming sheet for one day, from scripts whose exact words were approved
    takes    which script each stretch of a transcribed recording sounds like (a proposal only)
    filmed   mark scripts as filmed, once the person says they were
"""
from __future__ import annotations

import argparse
import datetime
import os

from smf import brands
from smf.scripts import ScriptsError
from smf.scripts import brief as B
from smf.scripts import index as I
from smf.scripts import manifest as M
from smf.scripts import paths as P
from smf.scripts import words as W
from smf.shoot import sheet as S
from smf.shoot import takes as TK
from smf.studio.files import StudioError, read_json, write_json
from smf.video import common as V

SHEET, PDF, RECORD = "filming-sheet.html", "filming-sheet.pdf", "shoot.json"


def _home(brand, *parts):
    return brand.path("Studio", "shoots", *parts)


def _load(brand, name):
    P.check_batch_name(name)                                 # the same rule: a plain folder name
    path = _home(brand, name, RECORD)
    if not os.path.isfile(path):
        raise ScriptsError("%s has no filming sheet called '%s'." % (brand.name, name))
    data = read_json(path, "The record of the filming sheet '%s'" % name)
    rows = data.get("scripts") if isinstance(data, dict) else None
    if not isinstance(rows, list) or data.get("brand") != brand.id or not all(
            isinstance(r, dict) and isinstance(r.get("batch"), str) and isinstance(r.get("id"), str) for r in rows):
        raise ScriptsError("The record of the filming sheet '%s' is not in the expected shape, or belongs to "
                           "another brand. Nothing was changed. Make the sheet again." % name)
    return data


def _names(brand):
    home = _home(brand)
    if not os.path.isdir(home):
        return []
    return sorted(n for n in os.listdir(home) if os.path.isfile(os.path.join(home, n, RECORD)))


def _refs(a):
    """--scripts as "batch/03". A bare number needs exactly one --batch."""
    out = []
    for item in a.scripts or []:
        batch, slash, sid = item.rpartition("/")
        if not slash:
            if len(a.batch or []) != 1:
                raise ScriptsError("Say which batch script %s is in: give one --batch, or write it as batch/%s."
                                   % (item, item))
            batch = a.batch[0]
        out.append(S.ref(batch, M.normalise_id(sid)))
    return out


def do_make(brand, a):
    try:
        day = datetime.date.fromisoformat(a.date)
    except ValueError:
        raise ScriptsError("Write the filming day as year-month-day, for example 2026-12-24.")
    name = P.check_batch_name(a.name or a.date)
    wanted = _refs(a) if a.scripts else None
    batches = a.batch or ([r.rpartition("/")[0] for r in wanted] if wanted else None)
    videos, out, notes = S.gather(brand, list(dict.fromkeys(batches)) if batches else None, wanted)
    print("On the sheet (%d), in filming order:" % len(videos))
    for i, v in enumerate(videos, 1):
        print("  Video %d: %s  %s" % (i, S.ref(v["batch"], v["id"]), v["title"]))
    if out:
        print("Left out (%d):" % len(out))
        for r, title, why in out:
            print("  %s  %s: %s" % (r, title, why))
    for note in notes:
        print("  note: %s" % note)
    if not videos:
        print("No sheet was made: nothing is ready to film. A script goes on it once it passes its check and the "
              "person has said yes to its exact words.")
        return 1
    if a.preview:
        print("This was a preview. Nothing was saved.")
        return 0
    path = _home(brand, name, SHEET)
    replaced = os.path.isfile(path)
    P.write_text(path, S.page(brand.name, "%s %d %s" % (day.strftime("%A"), day.day, day.strftime("%B %Y")), videos))
    why = S.pdf(path, _home(brand, name, PDF), a.paper)
    write_json(_home(brand, name, RECORD), {"schema": 1, "brand": brand.id, "name": name, "date": a.date,
                                             "scripts": [{"batch": v["batch"], "id": v["id"], "sha": v["sha"]}
                                                         for v in videos]})
    print("%s the filming sheet '%s'. Page: %s" % ("Replaced" if replaced else "Made", name, path))
    if why:
        print("No PDF was made (%s). Open the page and print it, or save it as a PDF from the print window." % why)
    else:
        print("PDF: %s" % _home(brand, name, PDF))
    return 0


def _where(brand, rows):
    """[(ref, title, "filmed" | "ready" | "changed")] for the scripts on one sheet, as they stand now."""
    out, batches = [], {}
    for row in rows:
        if row["batch"] not in batches:
            batches[row["batch"]] = {r["entry"]["id"]: r for r in I.survey(brand, row["batch"])[1]}
        now = batches[row["batch"]].get(row["id"])
        if now is None:
            out.append((S.ref(row["batch"], row["id"]), "", "changed"))
            continue
        e = now["entry"]
        same = M.file_sha(M.script_text(brand, row["batch"], e)) == row.get("sha")
        state = "filmed" if e["status"] == "recorded" else "ready" if same and now["where"] == "validated" else "changed"
        out.append((S.ref(row["batch"], row["id"]), e.get("title", ""), state))
    return out


def do_status(brand, a):
    videos, out, _notes = S.gather(brand)
    print("%s: %d script(s) ready to film." % (brand.name, len(videos)))
    for v in videos:
        print("  %s  %s" % (S.ref(v["batch"], v["id"]), v["title"]))
    waiting = [x for x in out if x[2] != S.NOT_READY["recorded"]]
    if waiting:
        print("Not ready yet:")
        for r, title, why in waiting:
            print("  %s  %s: %s" % (r, title, why))
    step = ""
    for name in _names(brand):
        data = _load(brand, name)
        rows = _where(brand, data["scripts"])
        left = [r for r, _t, state in rows if state != "filmed"]
        changed = [r for r, _t, state in rows if state == "changed"]
        print("Filming sheet '%s' for %s: %d of %d filmed." % (name, data.get("date", "?"), len(rows) - len(left), len(rows)))
        if changed:
            print("  Changed since the sheet was made, so do not film from it: %s." % ", ".join(changed))
            step = "Get those scripts approved again, then make the sheet '%s' again." % name
        elif left:
            step = "Film from the sheet '%s', then say which scripts were filmed (%s)." % (name, ", ".join(left))
    if not step:
        step = ("Make a filming sheet for the day they are filming." if videos
                else "Get a script written, checked and approved first.")
    print("Next: %s" % step)
    return 0


def do_takes(brand, a):
    if a.name:
        rows = _load(brand, a.name)["scripts"]
    else:
        rows = [{"batch": b, "id": e["id"]} for b in P.list_batches(brand) for e in M.load(brand, b)["scripts"]]
    videos = []
    for row in rows:
        entry = M.find(M.load(brand, row["batch"]), row["id"])
        text = M.script_text(brand, row["batch"], entry)
        if entry["status"] in ("pitched", M.CUT) or text is None:
            continue
        videos.append(S.video(brand, row["batch"], entry, B.parse(text), []))
    videos = [v for v in videos if v["lines"]]
    if not videos:
        raise ScriptsError("There is no written script to compare the recording with.")
    found = TK.propose(V.Transcript.load(brand, a.recording).segments, videos)
    print("What '%s' sounds like. A proposal by shared words: check each one before relying on it." % a.recording)
    for s in found:
        at = "%s to %s" % (V.fmt_ts(s["start"]), V.fmt_ts(s["end"]))
        if s["video"] is None:
            print("  %s: no script matched" % at)
            continue
        v = s["video"]
        print("  %s: probably %s  %s (%s; %d of its %d lines heard)" % (
            at, S.ref(v["batch"], v["id"]), v["title"],
            "read nearly word for word" if s["share"] >= TK.SURE else "loosely, so listen to it",
            len(s["lines"]), len(v["lines"])))
    if not any(s["video"] for s in found):
        print("Nothing in this recording matched a script.")
    print("Nothing was marked as filmed.")
    return 0


def do_filmed(brand, a):
    wanted = _refs(a)
    batches = {}
    for r in wanted:
        batch, _slash, sid = r.rpartition("/")
        batches.setdefault(batch, []).append(sid)
    for batch in batches:
        I.survey(brand, batch)                               # an edited script is a draft again first
    for batch, ids in batches.items():
        W.filmed(brand, batch, ids)                          # what the board and `scripts status --recorded` use
        print("Marked as filmed: %s." % ", ".join(S.ref(batch, i) for i in ids))
    return 0


def cli_shoot(args):
    ap = argparse.ArgumentParser(prog="factory.py shoot", description="The filming sheet for one filming day.")
    sub = ap.add_subparsers(dest="step", required=True)

    def step(name, about):
        p = sub.add_parser(name, help=about)
        p.add_argument("--brand", required=True, help="the brand's id. There is no default brand")
        return p

    step("status", "what is ready to film, the sheets made, and the next step")
    p = step("make", "make the filming sheet for one day")
    p.add_argument("--date", required=True, help="the filming day, as 2026-12-24")
    p.add_argument("--batch", action="append", help="only this batch (can be given more than once)")
    p.add_argument("--scripts", nargs="+", help="only these scripts: 03 with one --batch, or batch/03")
    p.add_argument("--name", default="", help="a name for the sheet; the date when left out")
    p.add_argument("--paper", choices=("Letter", "A4"), default="Letter", help="the PDF's paper size")
    p.add_argument("--preview", action="store_true", help="say what would be on it and save nothing")
    p = step("takes", "which script each stretch of a recording sounds like")
    p.add_argument("--recording", required=True, help="the recording's folder name. It needs a transcript")
    p.add_argument("--name", default="", help="compare only with the scripts on this filming sheet")
    p = step("filmed", "mark scripts as filmed, only when the person says so")
    p.add_argument("--batch", action="append")
    p.add_argument("--scripts", nargs="+", required=True, help="03 with one --batch, or batch/03")

    a = ap.parse_args(args)
    run = {"status": do_status, "make": do_make, "takes": do_takes, "filmed": do_filmed}[a.step]
    try:
        return run(brands.load(a.brand), a)
    except (brands.BrandError, StudioError, V.VideoError) as e:
        print(str(e))
        return 1
