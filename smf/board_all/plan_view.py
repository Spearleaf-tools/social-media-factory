"""plan_view.py - the Plan screen: the topics planning has already saved, week by week. It reads and never writes.

A week is read from a run's name only when the name has the form the plan-content workflow gives it (2026-10-week1). Any
other run is shown under its own name. Where a topic stands comes from the posts and scripts that carry its id; when two
runs use the same id nobody can say which one a post came from, so the page says nothing about it.
"""
from __future__ import annotations

import os
import re
from collections import Counter

from smf.studio import plan as P
from smf.studio import topics as T
from smf.studio.files import StudioError
from smf.studio.review import board as B

week_of = T.week_of                                        # Home's path counts by the same weeks
FOR = {"reach": "New people", "trust": "Trust", "lead_gen": "Enquiries"}
# (kind, stage on the board) -> (one, many, the screen it is on), what waits on the person first
STANDS = ((("post", "yours"), ("post to look over", "posts to look over", "review")),
          (("script", "pitched"), ("script idea to approve", "script ideas to approve", "scripts")),
          (("script", "needs_yes"), ("script to read", "scripts to read", "scripts")),
          (("script", "ready"), ("script ready to film", "scripts ready to film", "shoot")),
          (("post", "making"), ("post being remade", "posts being remade", "")),
          (("script", "making"), ("script being written", "scripts being written", "")),
          (("post", "ready"), ("post approved", "posts approved", "pipeline")),
          (("script", "made"), ("script filmed", "scripts filmed", "pipeline")),
          (("post", "scheduled"), ("post scheduled", "posts scheduled", "calendar")),
          (("post", "out"), ("post out", "posts out", "results")))
_UNREADABLE = (OSError, ValueError, KeyError, TypeError, AttributeError, StudioError)


def made_from(data):
    """{topic id: [[kind, where it stands], ...]} from the board's own items."""
    out = {}
    for stage in data["stages"]:
        for i in stage["items"]:
            if i.get("topic_id"):
                where = i["script"]["where"] if i["kind"] == "script" and stage["key"] == "yours" else stage["key"]
                out.setdefault(i["topic_id"], []).append([i["kind"], where])
    return out


def _came_from(source):
    source = str(source or "").strip()
    if source.startswith(("journal:", "Brand/journal")):
        return "something in your journal"
    if re.fullmatch(r"[^ ]+/.+\.\w{2,4}", source):
        return "your file %s" % os.path.basename(source)
    return B._source_words(source)


def _stands(made):
    said = Counter(tuple(x) for x in made)
    found = [("%d %s" % (said[key], one if said[key] == 1 else many), go) for key, (one, many, go) in STANDS if said[key]]
    return {"words": " · ".join(w for w, _go in found), "go": found[0][1]} if found else None


def _topic(brand, t, shapes, made, sure):
    """One topic as the page shows it. `made` is None when nobody can say what came of it; `sure` is False when some of
    the brand's work could not be read."""
    plans = [(i, p) for i, p in (t.get("plans") or {}).items() if isinstance(p, dict)]
    who = {i["id"]: i.get("display_name") or i["id"] for i in brand.data.get("identities") or []}
    where = [{"who": who.get(identity, identity) if len(plans) > 1 else "", "platform": platform,
              "as": shapes.get((one or {}).get("shape"), "")}
             for identity, p in plans for platform, one in (p.get("platform_shapes") or {}).items()]
    status = t.get("status")
    stand = _stands(made) if made else None
    if not stand and status == "approved" and made is not None and sure:
        stand = {"words": "Ready to write", "go": ""}
    return {"title": str(t.get("title") or t.get("topic_id") or "(no title)"), "status": status, "from": _came_from(t.get("source_ref")),
            "for": list(dict.fromkeys(FOR[p["job"]] for _i, p in plans if p.get("job") in FOR)),
            "looks": list(dict.fromkeys(p["visual_format"].get("name", "") for _i, p in plans if p.get("visual_format"))),
            "where": where, "note": str(t.get("note") or "") if status == "revise" else "", "stand": stand}


def build(brand, made, today):
    """{"runs", "later", "turned_down", "could_not_read"}. `made` is made_from's answer, or None when some of the
    brand's work could not be read: then no topic is called unwritten."""
    found, bad = [], []
    for run in T.list_runs(brand):
        try:
            found.append((run, T.load_run(brand, run)))
        except _UNREADABLE:
            bad.append("The plan \"%s\" could not be read, so its topics are missing here." % run)
    try:
        bank = T.load_bank(brand)
    except _UNREADABLE:
        bank = []
        bad.append("The ideas kept for later could not be read.")
    used = Counter(t.get("topic_id") for _run, ts in found for t in ts)
    shapes = {s["id"]: s["name"] for s in P.load_shapes()[0]}
    runs, down = [], []
    for run, ts in found:
        rows = []
        for t in ts:
            if t.get("status") == "cut":
                down.append(str(t.get("title") or t.get("topic_id")))
                continue
            one = t.get("topic_id")
            try:
                rows.append(_topic(brand, t, shapes, (made or {}).get(one, []) if used[one] == 1 else None, made is not None))
            except _UNREADABLE:
                bad.append("A topic in \"%s\" is not in the shape planning writes, so it is missing here." % run)
        runs.append({"run": run, "week": week_of(run, today), "topics": rows})
    runs.sort(key=lambda r: (r["week"] is None, r["run"]))          # the weekly form sorts by date as it is
    return {"runs": runs, "later": [str(t.get("title") or t.get("topic_id")) for t in bank
                                    if t.get("status") != "cut" and t.get("topic_id") not in used],
            "turned_down": down, "could_not_read": bad}
