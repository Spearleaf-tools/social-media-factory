"""watch_list.py - the accounts one brand watches, and one command that pulls them all.

The list is `Studio/watch-list.json` in the brand's folder. An account gets on it one way: `add`, run
after the person said yes to that account. Names in the brand's own file are only ever suggested.

A round (`pull`) takes the whole list in as many runs as the research tools' own limits need, says
the whole price first, and scores every video against its own account's normal (see numbers.py).
Everything lands in one ranked list. It is saved again after every run, because each run is paid
for: a round that is stopped half-way keeps what it has and says which accounts are missing.
"""
from __future__ import annotations

import os
import re
from datetime import date, timedelta

from smf.research import creator_study, numbers, store
from smf.research.apify import Apify, ApifyError, money
from smf.studio import topics
from smf.studio.files import StudioError, locked, read_json, write_json

JOB = "watch-round"
EACH = 30
PULLS = (("instagram", "shorts"), ("tiktok", "shorts"), ("youtube", "shorts"), ("youtube", "long"))
NAMES = {"instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube"}
SINCE_FIELDS = ("onlyPostsNewerThan", "publishedAfter")     # TikTok's date filter is a paid extra, so it has none
NO_POINT_GOING_ON = ("not-configured", "unauthorized", "out-of-credit")
REFUSED = {
    "linkedin": "LinkedIn accounts cannot go on the watch list: the Social Media Factory has no tool that collects one "
                "account's LinkedIn posts. Nothing was added.",
    "x": "X accounts cannot go on the watch list: on X the research tools can only search for words, not collect one "
         "account's posts. Nothing was added."}
REFUSED["twitter"] = REFUSED["x"]


# ----------------------------------------------------------------------------- the list
def _path(brand):
    return brand.path("Studio", "watch-list.json")


def _key(a):
    return a["platform"], a["videos"], a["handle"].lower()


def label(a):
    return "@%s (%s%s)" % (a["handle"], NAMES[a["platform"]],
                           {"shorts": " Shorts", "long": " long videos"}[a["videos"]] if a["platform"] == "youtube" else "")


def load(brand):
    """The saved accounts, [] when there is no list yet. A damaged list is an error and is left as it is."""
    path = _path(store.as_brand(brand))
    if not os.path.exists(path):
        return []
    data = read_json(path, "The watch list (watch-list.json in the brand's Studio folder)")
    accounts = data.get("accounts") if isinstance(data, dict) else None
    if not isinstance(accounts, list) or not all(
            isinstance(a, dict) and isinstance(a.get("handle"), str) and a["handle"]
            and (a.get("platform"), a.get("videos")) in PULLS for a in accounts):
        raise store.ResearchError("The watch list (watch-list.json in the brand's Studio folder) is damaged and cannot be "
                                  "read. Nothing was changed. Ask your AI assistant to repair it.")
    return accounts


def add(brand, handle, platform, why, same, videos=None, size=None, today=None):
    """Save ONE account the person said yes to."""
    brand = store.as_brand(brand)
    platform, name, why = str(platform or "").strip().lower(), str(handle or "").strip().lstrip("@"), str(why or "").strip()
    if platform in REFUSED:
        raise store.ResearchError(REFUSED[platform])
    if platform not in NAMES:
        raise store.ResearchError("The watch list takes accounts on Instagram, TikTok and YouTube, not '%s'. Nothing was "
                                  "added." % platform)
    if not re.fullmatch(r"[^\s/@:?#]+", name):
        raise store.ResearchError("Give one account's name the way it shows after the @, not a link. Nothing was added.")
    if not why or same not in ("buyer", "style"):
        raise store.ResearchError("Say why this account is worth watching, and whether it has the same buyer or only the "
                                  "same style. Nothing was added.")
    if platform != "youtube":
        videos = videos or "shorts"
    if (platform, videos) not in PULLS:
        raise store.ResearchError("Say which videos to watch on YouTube: shorts or long. Nothing was added."
                                  if platform == "youtube" else
                                  "Long videos can only be watched on YouTube. Nothing was added.")
    new = {"handle": name, "platform": platform, "videos": videos, "why": why, "same": same,
           "size": str(size or "").strip(), "added": (today or date.today()).isoformat(), "last_checked": ""}
    with locked(_path(brand)):
        accounts = load(brand)
        if _key(new) in map(_key, accounts):
            raise store.ResearchError("%s is already on the watch list. Nothing was changed." % label(new))
        write_json(_path(brand), {"accounts": accounts + [new]})
    return new


def remove(brand, handle, platform=None, videos=None):
    brand = store.as_brand(brand)
    name = str(handle or "").strip().lstrip("@").lower()
    with locked(_path(brand)):
        accounts = load(brand)
        hits = [a for a in accounts if a["handle"].lower() == name and platform in (None, a["platform"])
                and videos in (None, a["videos"])]
        if len(hits) != 1:
            raise store.ResearchError(("That name is on the list more than once: %s. Say which one. Nothing was changed."
                                       % ", ".join(map(label, hits))) if hits else
                                      "@%s is not on the watch list. Nothing was changed." % name)
        write_json(_path(brand), {"accounts": [a for a in accounts if a is not hits[0]]})
    return hits[0]


def suggestions(brand):
    """Names already in the brand's own file. Each still needs its own yes: nothing here adds one."""
    watched = (brand.data.get("audience") or {}).get("watches") or []
    return [("their buyer watches", str(w)) for w in watched if w] + \
           [("inspires them", "%s%s" % (i["name"], ": " + i["why"] if i["why"] else "")) for i in topics.influences(brand)]


def show(brand):
    brand = store.as_brand(brand)
    accounts = load(brand)
    out = ["%s's watch list: %d account%s." % (brand.name, len(accounts), "" if len(accounts) == 1 else "s")]
    for a in accounts:
        out.append("- %s: same %s. %s%s Added %s, last checked %s." % (
            label(a), a.get("same") or "(not said)", str(a.get("why") or "No reason saved").rstrip(".") + ".",
            " Size: %s." % a["size"] if a.get("size") else "", a.get("added") or "on an unknown date",
            a.get("last_checked") or "never"))
    ideas = suggestions(brand)
    if ideas:
        out.append("Named in the brand's own file. Ask about each one; none is added without its own yes:")
        out += ["- %s (%s)" % (name, where) for where, name in ideas]
    return "\n".join(out)


# ----------------------------------------------------------------------------- a round
def _plans(client, accounts, each, now):
    """[(accounts, plan, extra)] for every run, each inside its tool's own limit."""
    out = []
    for platform, videos in PULLS:
        group = [a for a in accounts if (a["platform"], a["videos"]) == (platform, videos)]
        job = "youtube_channel" if videos == "long" else creator_study.JOBS[platform]
        entry = client.job(job)
        since = (now - timedelta(days=numbers.LOOK_BACK_DAYS[videos])).date().isoformat()
        extra = {f: since for f in SINCE_FIELDS if f in (entry.get("allowed_inputs") or [])}
        fit = max(1, int(entry["max_cap"]) // each)
        for i in range(0, len(group), fit):
            part = group[i:i + fit]
            names = [("@" if platform == "youtube" else "") + a["handle"] for a in part]
            out.append((part, client.plan(job, names, each * len(part), extra=extra), extra))
    return out


def _tidy(item, part):
    """One video with the same field names whichever tool it came from, and the listed account it belongs to."""
    name = str(item.get("creator") or item.get("channel") or "unknown").lstrip("@")
    a = next((a for a in part if a["handle"].lower() == name.lower()), None)
    who = a or dict(part[0], handle=name, same="")
    return dict(item, account=label(who), listed=bool(a), platform=who["platform"], videos=who["videos"], same=who["same"],
                title=item.get("title") or numbers.first_line(item.get("caption")),
                posted_at=item.get("posted_at") or item.get("published_at"),
                posted_text=item.get("posted_text") or item.get("published_text"))


def rank(rows, now=None):
    """(every video, best first and unscored last; the accounts). Pure. Shorts and long videos settle differently."""
    scored, accounts = [], {}
    for videos, rules in (("shorts", {}), ("long", numbers.LONG)):
        got, groups = numbers.score_against_own_normal([r for r in rows if r["videos"] == videos], "account", now=now,
                                                       when_text_key="posted_text", **rules)
        scored += got
        accounts.update(groups)
    scored.sort(key=lambda v: (v["outlier_score"] is None, -(v["outlier_score"] or 0), str(v.get("url") or "")))
    return scored, accounts


def render(brand, ranked, accounts, notes):
    look = [v for v in ranked if v["standing"] == "outlier"]
    lines = ["# Watch list round", "", "For **%s**. %d videos from %d accounts." % (brand.name, len(ranked), len(accounts)),
             "", store.RULES_OF_USE, "",
             "A score is a video's views divided by its own account's normal, so big and small accounts compare fairly. "
             "%gx is worth a look. Strong is %gx for shorts and %gx for long videos. A video under %d days old (%d for a long "
             "one) is too new to judge: it is still collecting views." % (
                 numbers.OUTLIER_AT, numbers.STRONG_AT, numbers.LONG["strong_at"], numbers.SETTLE_DAYS,
                 numbers.LONG["settle_days"]), ""]
    if notes:
        lines += ["## Read this first", ""] + ["- %s" % n for n in notes] + [""]
    lines += ["## Everything worth a look, in one list", ""]
    if look:
        lines.append(store.md_table(
            ["#", "Score", "Mark", "Views", "Days old", "Account", "Same", "Title or first line", "Link"],
            [[n, "%sx" % v["outlier_score"], ("strong" if v["strong"] else "worth a look")
              + (", too new to judge" if v["provisional"] else ""), store.fmt_int(v["views"]), v["age_days"], v["account"],
              v["same"], v["title"], v.get("url")] for n, v in enumerate(look, 1)]))
    else:
        lines.append("No video reached %gx its account's normal. That is a real answer." % numbers.OUTLIER_AT)
    lines += ["", "All %d videos are in `videos.json`, best first." % len(ranked), "",
              "## The accounts", ""]
    lines += ["- **%s**: %s" % (name, "normal is **%s views** (the median of %d settled videos)." % (
        store.fmt_int(g["baseline_median"]), g["in_baseline"]) if g["scored"] else "not scored, because %s." % g["why_not"])
        for name, g in sorted(accounts.items())]
    lines += ["", "A popular video shows that people care about the subject. It is never evidence that a claim is true.", ""]
    return "\n".join(lines)


def _checked(brand, keys, today):
    """Write "last checked" on the accounts that were pulled. The list is read again: it may have changed meanwhile."""
    with locked(_path(brand)):
        accounts = load(brand)
        for a in accounts:
            if _key(a) in keys:
                a["last_checked"] = today.isoformat()
        write_json(_path(brand), {"accounts": accounts})


def pull(brand, each=None, confirm=False, client=None, today=None, now=None):
    """One round over the whole list. Without confirm=True it says the price and fetches and saves nothing."""
    brand = store.as_brand(brand)
    today, now, each = today or date.today(), now or numbers.utc_now(), EACH if each is None else each
    accounts = load(brand)                              # asked before any money is spent
    if not accounts:
        raise store.ResearchError("%s has no accounts on its watch list yet, so there is nothing to pull. Add the first one "
                                  "after the person says yes to it." % brand.name)
    if each < 1:
        raise store.ResearchError("A round needs at least 1 video per account.")
    client = client or Apify(allow_runs=confirm)
    runs = _plans(client, accounts, each, now)
    total = sum(p["estimate"]["usd"] for _part, p, _extra in runs)
    ceiling = sum(p["estimate"]["ceiling_usd"] for _part, p, _extra in runs)
    client.out("Watch list round: %d account%s, up to %d videos each, in %d run%s." % (
        len(accounts), "" if len(accounts) == 1 else "s", each, len(runs), "" if len(runs) == 1 else "s"))
    for n, (part, _plan, _extra) in enumerate(runs, 1):
        client.out("Run %d: %s." % (n, ", ".join(map(label, part))))
    if each < numbers.MIN_SAMPLE:
        client.out("With fewer than %d videos each, no account can be scored." % numbers.MIN_SAMPLE)
    client.out("Estimated cost in total: %s (an estimate, not a quote). The most it can be charged is $%.2f."
               % (money(total), ceiling))
    if confirm is not True:
        return {"ran": False, "estimate": {"usd": round(total, 4), "ceiling_usd": round(ceiling, 2)}}

    run_dir, rows, results, troubles, done, failed, out = None, {}, [], [], set(), [], None

    def save():
        ranked, groups = rank(list(rows.values()), now)
        missing = [label(a) for a in accounts if _key(a) not in done]
        notes = list(troubles)
        if missing:
            notes.append("Missing from this round: %s. Everything else was kept." % ", ".join(missing))
        for a in accounts:
            if _key(a) in done and label(a) not in groups:
                notes.append("%s: nothing came back. It may be private or renamed, or have posted nothing lately." % label(a))
        others = sorted({v["account"] for v in ranked if not v["listed"]})
        if others:
            notes.append("Some videos came back under names that are not on the list, often a shared post: %s."
                         % ", ".join(others))
        notes += ["%s could not be scored: %s." % (name, g["why_not"]) for name, g in sorted(groups.items())
                  if not g["scored"] and name not in others]
        partial = bool(missing) or any(r["partial"] for r in results)
        store.write_json(brand, os.path.join(run_dir, "videos.json"), ranked)
        store.write_text(brand, os.path.join(run_dir, "summary.md"), render(brand, ranked, groups, notes))
        store.write_record(brand, run_dir, JOB, {"accounts": [label(a) for a in accounts], "each": each}, {
            "count": len(ranked), "warnings": notes, "partial": partial, "estimated_usd": round(total, 4),
            "ceiling_usd": round(ceiling, 2), "actor": ", ".join(sorted({r["actor"] for r in results})),
            "their_fields_seen": sorted({f for r in results for f in r["their_fields_seen"]})},
            {"missing": missing, "accounts": groups})
        try:
            _checked(brand, done, today)
        except (StudioError, store.ResearchError) as e:      # the videos are paid for and saved: say it, carry on
            notes = notes + ["The videos are saved, but \"last checked\" could not be written on the list. %s" % e]
        return {"ran": True, "folder": store.rel(brand, run_dir), "count": len(ranked), "warnings": notes,
                "partial": partial, "missing": missing}

    for n, (part, plan, extra) in enumerate(runs, 1):
        try:
            res = client.run(plan["job"], plan["inputs"], max_items=plan["max_items"], extra=extra, confirm=True)
        except ApifyError as e:                              # earlier runs may already be paid for: keep them
            failed.append(e)
            troubles.append("Run %d of %d: %s" % (n, len(runs), e))
        else:
            results.append(res)
            troubles += ["Run %d of %d: %s" % (n, len(runs), w) for w in res["warnings"]]
            got = [_tidy(item, part) for item in res["items"]]
            for v in got:
                rows.setdefault(str(v.get("url") or v.get("id")), v)
            came = {v["account"] for v in got}
            done |= {_key(a) for a in part if not res["partial"] or label(a) in came}
            run_dir = run_dir or store.new_run_dir(brand, JOB, "%d-accounts" % len(accounts), today)
        if results:
            out = save()
        if failed and failed[-1].kind in NO_POINT_GOING_ON:
            break
    if not results:
        raise failed[0]
    return out
