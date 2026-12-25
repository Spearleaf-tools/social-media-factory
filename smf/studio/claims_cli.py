"""claims_cli.py - `factory.py claims <job> --brand <id>`: is a draft consistent with everything they are on record saying?

Nothing here costs money, needs a key or uses the internet. The person's own AI writes the verdicts; code proves them.
"""
from __future__ import annotations

import argparse

from smf import brands
from smf.studio import claims
from smf.studio.files import StudioError
from smf.video.common import VideoError


def _parser():
    ap = argparse.ArgumentParser(prog="factory.py claims", description="Check each claim in a draft against everything the "
                                 "person is on record saying. A draft is never changed.")
    sub = ap.add_subparsers(dest="job", required=True, metavar="<job>")

    def job(name, about):
        p = sub.add_parser(name, help=about)
        p.add_argument("--brand", required=True, help="the brand id; there is no default brand")
        return p
    p = job("record", "what is on record, and what could not be read")
    p.add_argument("--find", metavar="WORDS", help="show the passages with these words")
    p = job("positions", "what they say no to, no longer say, offer, do not offer, and always add")
    p.add_argument("--add", choices=list(claims.KINDS), help="save one, with the person's yes")
    p.add_argument("--says", help="the statement itself (for our-file: the file's place in the brand's folder)")
    p.add_argument("--term", action="append", default=[], help="exact words to look for; repeat for more (for a service: its other names)")
    p.add_argument("--must", action="append", default=[], help="for a condition: words that have to be in the text; repeat for other wordings")
    p.add_argument("--now", default="", help="for a retired statement: what they say instead")
    p.add_argument("--source", help="where they said it: a recording and time, a date, a message")
    p.add_argument("--by", help="who said yes to saving it")
    p.add_argument("--confirm", action="store_true", help="save it (without this it is only shown)")
    p = job("prepare", "the packet your AI writes the verdicts from")
    which = p.add_mutually_exclusive_group(required=True)
    which.add_argument("--batch", help="one batch of posts")
    which.add_argument("--scripts", metavar="BATCH", help="one batch of scripts")
    which.add_argument("--recording", help="the words on and with the clips from one recording")
    which.add_argument("--file", help="one text file")
    p.add_argument("--only", action="append", default=[], metavar="ID", help="just this post, script or clip; repeat for more")
    p.add_argument("--again", action="store_true", help="also the words that were checked before (when the record has grown)")
    p = job("check", "prove the verdicts, apply the rules and write down the result")
    p.add_argument("--packet", required=True, help="the packet's name, as prepare printed it")
    p.add_argument("--verdicts", required=True, help="the verdicts your AI wrote (a JSON file)")
    p = job("decide", "write down that a person let something through, and why")
    p.add_argument("--code", required=True, help="the code beside the text, as check printed it")
    p.add_argument("--by", required=True, help="who decided")
    p.add_argument("--why", required=True, help="their reason, in their words")
    p = job("log", "every check and decision so far")
    p.add_argument("--find", metavar="WORDS", help="only entries with these words")
    return ap


def _record(brand, a):
    from smf.studio import claims_record as CR
    with CR.Record(brand) as record:
        if a.find:
            hits = record.search(a.find, limit=12)
            for p in hits:
                print("[%s] %s. %s\n  %s" % (p["id"], "OURS" if p["ours"] else "NOT OURS, never evidence", CR.where(p), p["text"]))
            print("%d shown." % len(hits) if hits else "No passage has those words. That is a word search, not proof they never said it.")
            return 0
        kinds = {}
        for p in record.rows:
            kinds.setdefault((p["kind"], p["ours"]), []).append(p)
        print("On record for %s:" % brand.name)
        for (kind, ours), rows in sorted(kinds.items()):
            print("  %s: %d passage(s)%s" % (kind, len(rows), "" if ours else ", someone else's words, never evidence"))
        if not kinds:
            print("  nothing yet")
        for n in record.notes:
            print("Not counted: %s" % n)
        return 0 if any(p["ours"] for p in record.rows) else 1


def _positions(brand, a):
    if not a.add:
        rows = claims.load_positions(brand)
        for p in rows:
            print(claims.position_line(p))
        if not rows:
            print("%s has not set any yet." % brand.name)
        return 0
    row = claims.add_position(brand, a.add, a.says, a.source, a.by, a.term, a.must, a.now, a.confirm)
    print(claims.position_line(row))
    print("Saved." if a.confirm else "NOT saved. Read it back to them. With their yes, run the same again with --confirm.")
    return 0


def _prepare(brand, a):
    from smf.studio import claims_check as CC
    packet = CC.prepare(brand, a.only, a.again, batch=a.batch, scripts=a.scripts, recording=a.recording, file=a.file)
    if packet["no_words"]:
        print("Nothing written yet, so not checked: %s." % ", ".join(packet["no_words"]))
    if packet["already"]:
        print("%d already have a check on exactly these words." % packet["already"])
    if not packet["pieces"]:
        print("Nothing here needs a check.")
        return 0 if packet["already"] else 1
    path = brand.path("_state", "claims", packet["name"] + ".md")
    brands.write_text_atomic(path, CC.packet_text(packet) + "\n")
    print("Packet %s: %d claim(s) in %d text(s), against %d passage(s) of their own words."
          % (packet["name"], len(packet["claims"]), len(packet["pieces"]), packet["size"]))
    print("Read all of it, then write the verdicts: %s" % path)
    return 0


def show(results):
    lines = []
    for r in results:
        lines.append("%s: %s  [code %s]" % (r["label"], {claims.OVERRIDDEN: "let through by a person, not passed"}.get(
            r["state"], r["state"]), r["code"][:12]))
        lines += ["    " + w for w in r["why"]]
        lines += ["    Judged to state nothing: \"%s\"" % s for s in r["no_claim"]]
    return "\n".join(lines)


def _check(brand, a):
    from smf.studio import claims_check as CC
    problems, results = CC.check(brand, a.packet, a.verdicts)
    if problems:
        print("The verdicts cannot be used yet. Nothing was recorded. Fix these and check again:")
        for p in problems:
            print("- %s" % p)
        return 1
    print(show(results))
    if any(r["why"] for r in results):
        print("Show these to them in plain words. They change the draft, or decide. Never reword their own recorded sentence.")
    return 1 if any(r["state"] == claims.BLOCKED for r in results) else 0


def _log(brand, a):
    rows = [r for r in claims.read_log(brand) if not a.find or a.find.lower() in str(r).lower()]
    for r in rows:
        head = {claims.CHECK: "checked", claims.YES: "%s said yes" % r.get("by"),
                claims.OVERRIDE: "LET THROUGH by %s, not a pass" % r.get("by")}[r["kind"]]
        print("%s  %s  %s  [code %s]" % (r["at"][:16].replace("T", " "), r["about"], head, r["fingerprint"][:12]))
        if r["kind"] != claims.CHECK:
            print("    Reason given: %s" % r["why"])
        for x in r["reasons"]:
            print("    %s" % (x["text"] if isinstance(x, dict) else x))
        for c in r.get("claims") or []:
            print("    %s: \"%s\"" % (c["verdict"], c["claim"]))
            for q in c["quotes"]:
                print("        %s: \"%s\" (%s)" % (q["side"], q["words"], q["where"]))
    print("%d entries." % len(rows))
    return 0


def cli_claims(args):
    a = _parser().parse_args(args)
    try:
        brand = brands.load(a.brand)
        if a.job == "decide":
            row = claims.decide(brand, a.code, a.by, a.why)
            print("Written down as %s by %s: \"%s\"" % ("let through, not as a pass," if row["kind"] == claims.OVERRIDE
                                                       else "a yes", row["by"], row["why"]))
            return 0
        return {"record": _record, "positions": _positions, "prepare": _prepare, "check": _check, "log": _log}[a.job](brand, a)
    except (StudioError, VideoError, brands.BrandError) as e:
        print(str(e))
        return 1
