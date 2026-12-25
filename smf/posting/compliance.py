"""compliance.py - before anything goes out: what was checked, what is held, who has to sign.

    factory.py compliance --brand <id>                      everything not out yet
    factory.py compliance --brand <id> --batch week-1.json  one batch of posts
    factory.py compliance --brand <id> --scripts "week 1"   one batch of scripts
    factory.py compliance --brand <id> --recording "talk"   the clips from one recording

It has no rules of its own. It runs the checks the Factory already has and puts their answers in
one place: the copy and claim check, media and consent check and fact check on a post; the script
check; for clips, everything delivery looks at; and the claims check, which asks whether the words agree with
everything the person is on record saying. It reads only, and it approves nothing.

Every item is one of four things: passed, waiting for a person's yes, held (with the reason), or
could not check. An unreadable file is "could not check", never "passed", and a run that found
nothing to look at says so and exits 1. The list of what was NOT checked is part of the answer.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import sqlite3

from smf import brands
from smf.posting import results as R
from smf.scripts import brief as B
from smf.scripts import manifest as SM
from smf.scripts import paths as SP
from smf.scripts import validate as SV
from smf.studio import claims, claims_check
from smf.studio import posts as P
from smf.studio.files import StudioError
from smf.studio.lint import Rules
from smf.studio.review.store import ACKNOWLEDGED_NOTE, relint
from smf.video import common as VC
from smf.video import deliver as VD
from smf.video import describe as VDE
from smf.video import gate as VG
from smf.video import variants as VV

PASSED, WAITING, HELD, UNKNOWN = "passed", "waiting", "held", "could not check"
OUT = frozenset({"scheduled", "posted", "exported"})
SOMEBODY = "the person who signs off for this brand (nobody is named in its settings yet)"
NOT_ADVICE = "This is a check against the brand's own rules. It is not legal advice."
_BAD = (OSError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error, StudioError, VC.VideoError, brands.BrandError)


def _row(kind, where, item, outcome, why=(), sign_off_by="", title=""):
    return {"kind": kind, "where": where, "id": item, "title": " ".join(str(title or "").split())[:60],
            "outcome": outcome, "why": list(why), "sign_off_by": sign_off_by}


def _why(e):
    return str(e).strip() if isinstance(e, (StudioError, VC.VideoError, brands.BrandError)) and str(e).strip() \
        else "its files could not be read"


def _plain(findings):
    """The checkers' findings as sentences, each said once, with the words they caught when the sentence does not
    already hold them."""
    out = {}
    for f in findings:
        said, _dash, caught = re.sub(r"^\[(?:ERROR|WARN)\]\s+[a-z-]+:\s+", "", f).partition(' - "')
        out.setdefault(said, "" if not caught or caught.rstrip('"').lower() in said.lower() else ' ("%s)' % caught)
    return [said + caught for said, caught in out.items()]


def signer(brand):
    return ((brand.data.get("compliance") or {}).get("sign_off_by") or "").strip() or SOMEBODY


def missing_rules(brand):
    """Why this brand's claims cannot be checked at all, or "". The clip tools refuse such a brand."""
    try:
        VG.GateRules.for_brand(brand)
    except VC.VideoError:
        return ("%s works in a regulated field (%s) and has no usable claim rules in its settings, so nobody can say "
                "its claims were checked" % (brand.name, (brand.data.get("business") or {}).get("regulated")))
    return ""


# ----------------------------------------------------------------------------- the claims check
def _with_claims(brand, row, pieces, book):
    """Add where the claims check stands to one row. A problem it found holds a regulated brand's words, and is the
    person's call for any other brand. One that was not run, or is from before an edit, is shown and holds nothing."""
    found = [claims.standing(brand, p["text"], p["about"], book, own=p["own"]) for p in pieces if p["text"].strip()]
    row["claims"] = next((s for s in claims.WORST_FIRST if any(f["state"] == s for f in found)), "")
    said = ["The claims check: %s" % w for f in found if f["state"] == row["claims"] for w in f["why"]]
    if claims.regulated(brand) and row["claims"] in claims.MISSING:
        said.append(claims.MISSING[row["claims"]])
    if claims.regulated(brand) and row["claims"] == claims.BLOCKED:
        if row["outcome"] in (PASSED, WAITING):
            row["outcome"], row["why"], said = HELD, said + row["why"], []          # what holds it comes first
    elif row["claims"] == claims.BLOCKED and row["outcome"] == PASSED:
        row["outcome"] = WAITING
    row["why"] += said
    return row


# ----------------------------------------------------------------------------- posts
def check_posts(brand, posts):
    """[(batch name, post)] -> (rows, how many were left out because they are out, or being remade)."""
    rules, no_rules, rows, left_out = Rules.for_brand(brand), missing_rules(brand), [], 0
    book = claims.open_book(brand)
    for batch, original in posts:
        if original.status in OUT or original.status in ("rejected", "regen_queued"):
            left_out += original.status != "rejected"
            continue
        post = dataclasses.replace(original)            # looking never changes the post itself
        try:
            relint(brand, rules, post)
            P.settle_sourcing(post)
            approval = P.approval_state(post) if post.status == "approved" else "none"
        except _BAD as e:
            rows.append(_row("post", batch, post.id, UNKNOWN, [_why(e)], title=post.text))
            continue
        held = _plain(post.lint_errors)
        if post.sourcing == "blocked":
            held.append("The fact check found something that does not match the brand's own material.")
        if post.status == "blocked":
            held.append("It was held back: %s" % (" ".join((post.feedback or "").split()) or "no reason was given"))
        if post.status == "approved" and approval != "current":
            held.append("It %s." % P.APPROVAL_VOID_WORDS.get(approval, P.APPROVAL_VOID_WORDS["changed"]))
        sign = any("needs-sign-off:" in f for f in post.lint_warnings)
        approved = approval == "current"
        waiting, notes = [], []
        if sign and not approved:
            waiting.append("It says something that needs a named sign-off.")
        elif sign:
            notes.append("It needed a named sign-off. It was approved on the review page, which does not record who "
                         "approved it, so make sure that was %s." % signer(brand))
        if post.sourcing == "unverified" and ACKNOWLEDGED_NOTE not in (post.feedback or ""):
            waiting.append("Its facts have not been checked, so whoever approves it has to confirm them.")
        if held:
            outcome, why = HELD, held + waiting
        elif no_rules:
            outcome, why = UNKNOWN, [no_rules + "."]
        else:
            outcome, why = (WAITING, waiting) if waiting else (PASSED, notes)
        rows.append(_with_claims(brand, _row("post", batch, post.id, outcome, why, signer(brand) if sign else "", post.text),
                                 [claims_check.post_piece(batch, post)], book))
    return rows, left_out


# ----------------------------------------------------------------------------- scripts
def check_scripts(brand, batch):
    """(rows, how many are not written yet). Runs the script check again on the words as they are now."""
    rows, left_out, no_rules, book = [], 0, missing_rules(brand), claims.open_book(brand)
    data = SM.load(brand, batch)
    for e in data["scripts"]:
        if e["status"] in ("pitched", SM.CUT):
            continue
        try:
            text = SM.script_text(brand, batch, e)
            if text is None and e["status"] != "approved":
                raise StudioError("its script file is missing")
            if text is None or B.parse(text).unwritten:
                left_out += 1
                continue
            report = SV.check_script(text, brand, batch=batch, script_id=e["id"], stated=bool(data.get("mix")))
        except _BAD as err:
            rows.append(_row("script", batch, e["id"], UNKNOWN, [_why(err)], title=e.get("title")))
            continue
        who = (report["sign_off_by"] or SOMEBODY) if report["needs_sign_off"] else ""
        if report["errors"]:
            outcome, why = HELD, _plain(report["errors"])
        elif no_rules:
            outcome, why = UNKNOWN, [no_rules + "."]
        elif who:
            outcome, why = WAITING, ["It says something that needs the brand's disclaimer and a named sign-off."]
        else:
            outcome, why = PASSED, []
        if report["sourcing"] == "unverified":
            why.append("At least one fact in it is only a note, so it is labelled unverified.")
        rows.append(_with_claims(brand, _row("script", batch, e["id"], outcome, why, who, e.get("title")),
                                 [claims_check.script_piece(brand, batch, e)], book))
    return rows, left_out


# ----------------------------------------------------------------------------- clips
def on_hold(brand, recording):
    """[(clip id, who has to sign)] for clips on HOLD that nobody has signed. Light: no video is opened."""
    try:
        report, _folder, _kind = VV.load_report(brand, recording)
    except VC.VideoError:
        if any(os.path.isfile(VC.output_dir(brand, recording, k, "%s-cut-report.json" % k)) for k in ("fine", "rough")):
            raise
        return []                                       # nothing has been cut yet
    return [(c["id"], c.get("sign_off_by") or signer(brand)) for c in report["clips"]
            if c.get("gate") == VG.HOLD and not VV.current_sign_off(brand, recording, report, c)]


def words_sha(text):
    """How a delivery's record names the words it wrote (`text_sha256` in smf/video/deliver.py)."""
    return hashlib.sha256((text or "").strip().encode("utf-8")).hexdigest()


def _read(path):
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return None


def check_clips(brand, recording):
    """(rows, how many are not ready to be checked). Asks delivery what it would do, and does nothing."""
    waiting = dict(on_hold(brand, recording))
    if not os.path.isfile(VV.manifest_path(brand, recording)):
        rows = [_row("clip", recording, cid, WAITING, ["It is on hold until it is signed off."], who)
                for cid, who in waiting.items()]
        return rows, 1
    said, words_ok, not_kept = VD.deliver(brand, recording, dry_run=True), {}, {}
    earlier = [d for d in VD._earlier(brand, recording) if d.get("brand") == brand.id]
    watched = {(v["clip"], v["version"], v["sha256"]): v["cleared"] for d in earlier if d.get("watched_by")
               for v in d["videos"] if v["outcome"] in ("delivered", "already")}
    for d in earlier:                                   # and so do the exact words they let through, and no others
        for w in d["words"]:
            if w.get("let_through_by_a_person") and w["outcome"] in ("delivered", "already"):
                key = (w["clip"], w["version"], w["platform"])
                if w.get("text_sha256"):
                    words_ok.setdefault(key, set()).add(w["text_sha256"])
                else:                                   # an earlier version did not keep which words they were
                    not_kept[key] = os.path.join(VD.inbox_for(brand, recording), w["file"])
    if watched or words_ok or not_kept:                 # a person watched it and it was delivered: their word still counts
        again = VD.deliver(brand, recording, dry_run=True, watched_by="an earlier delivery", allow_unverified_words=True)
        have = {(v["clip"], v["version"]) for v in said["videos"]}
        more = [dict(v, cleared=watched.get((v["clip"], v["version"], v["sha256"]), v["cleared"])) for v in again["videos"]
                if ((v["clip"], v["version"], v["sha256"]) in watched or v["cleared"] == "passed the check")
                and (v["clip"], v["version"]) not in have]
        now = have | {(v["clip"], v["version"]) for v in more}
        said = dict(said, videos=said["videos"] + more, words=[w for w in again["words"] if (w["clip"], w["version"]) in now],
                    refused=[r for r in said["refused"] if (r["clip"], r["version"]) not in now])
    verdicts = VDE.verdicts(brand, recording) if said["words"] else {}
    rows, book = [], claims.open_book(brand)
    pieces = claims_check.clip_pieces(brand, recording) if said["videos"] else {}
    for r in said["refused"]:
        signing = r["clip"] in waiting and "signed it off" in r["why"]
        rows.append(_row("clip", recording, "%s %s" % (r["clip"], r["version"]), WAITING if signing else HELD,
                         ["It is on hold until it is signed off." if signing else r["why"].rstrip(".") + "."],
                         waiting[r["clip"]] if signing else ""))
    for v in said["videos"]:
        bad, ask = [], []
        for w in said["words"]:
            key = (w["clip"], w["version"], w["platform"])
            if key[:2] != (v["clip"], v["version"]):
                continue
            if w["sourcing"] == "unverified":
                now = verdicts.get(key) or {"text": "", "unverified": []}
                if words_sha(now["text"]) in words_ok.get(key, ()):
                    continue
                if key in not_kept and key not in words_ok and _read(not_kept[key]) == now["text"].strip():
                    ask.append("A person let its words through when it was delivered, and which words those were was not kept. "
                               "Read them once more before it goes out.")
                else:
                    bad.append("Its words were refused: it is unverified (%s). Fix it, or let it through on purpose."
                               % "; ".join(now["unverified"][:1]))
            elif w["outcome"].startswith("not written"):
                bad.append("Its words were refused: %s." % w["outcome"].split(": ", 1)[-1].rstrip("."))
        if v["outcome"] == "different":
            bad.append("An older video with this name is in the inbox, and posting would use that one. Move it away, then deliver this one.")
        note = ["Signed off by %s." % v["signed_off"]] if v["gate"] == VG.HOLD else []
        note += [] if v["cleared"] == "passed the check" else ["It was not checked by the Factory: %s." % v["cleared"]]
        rows.append(_with_claims(brand, _row("clip", recording, "%s %s" % (v["clip"], v["version"]),
                                             HELD if bad else WAITING if ask else PASSED, bad + ask or note),
                                 pieces.get((v["clip"], v["version"]), []), book))
    return rows, 0


# ----------------------------------------------------------------------------- put together
def look(brand, batch=None, scripts=None, recording=None):
    """The whole answer for one brand: {"rows", "counts", "not_checked", "ok"}. Reads only."""
    everything = not (batch or scripts or recording)
    rows, not_checked = [], []

    def add(kind, where, work, left):
        try:
            found, n = work()
        except _BAD as e:
            rows.append(_row(kind, where, where, UNKNOWN, [_why(e)]))
            return
        rows.extend(found)
        if n:
            not_checked.append(left.format(n=n, where=where))

    if everything or batch:
        paths = R.batch_files(brand)
        if batch:
            paths = [p for p in paths if batch in (os.path.basename(p), os.path.splitext(os.path.basename(p))[0])]
            if not paths:
                raise StudioError("%s has no batch of posts called '%s'." % (brand.name, batch))
        for path in paths:
            name = os.path.basename(path)

            def one(path=path, name=name):
                try:
                    posts, _meta = P.load_batch(path, brand.id)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    raise
                except ValueError as e:                 # another brand's batch: not ours to check
                    if batch:
                        raise StudioError(str(e))
                    return [], 0
                return check_posts(brand, [(name, p) for p in posts])
            add("post", name, one, "{n} post(s) in {where} that are already out or being remade.")
    if everything or scripts:
        for name in [scripts] if scripts else SP.list_batches(brand):
            add("script", name, lambda name=name: check_scripts(brand, name), "{n} script(s) in '{where}' that are not written yet.")
    if everything or recording:
        for name in [recording] if recording else VC.list_recordings(brand):
            add("clip", name, lambda name=name: check_clips(brand, name),
                "The recording '{where}': no finished versions of its clips have been planned yet.")

    kinds = {r["kind"] for r in rows}
    if "post" in kinds:
        not_checked.append("What a picture shows, or what is said in a video attached to a post. Only the words with it, "
                           "whether the file may be used, and who cleared it.")
        not_checked.append("The pages any links lead to.")
    if "clip" in kinds:
        not_checked.append("Anything said or shown in a clip beyond the words in its transcript and on its screen.")
    if rows:
        not_checked.append("Whether a fact is true in the world. Facts are matched to the brand's own files only.")
        not_checked.append("The law and each network's own policies, beyond the rules in the brand's settings.")
        not_checked.extend('Whether anything breaks this rule: "%s"' % r for r in Rules.for_brand(brand).to_read)
    counts = {k: sum(1 for r in rows if r["outcome"] == k) for k in (PASSED, WAITING, HELD, UNKNOWN)}
    against = {s: n for s in claims.WORST_FIRST for n in [sum(1 for r in rows if r.get("claims") == s)] if n}
    if against.get(claims.NOT_RUN) or against.get(claims.STALE):
        not_checked.append("Whether every claim agrees with what the person says elsewhere: %d have no current claims check."
                           % (against.get(claims.NOT_RUN, 0) + against.get(claims.STALE, 0)))
    return {"brand": brand.id, "name": brand.name, "rows": rows, "counts": counts, "claims": against, "not_checked": not_checked,
            "ok": bool(rows) and not counts[HELD] and not counts[UNKNOWN], "note": NOT_ADVICE}


def describe(o):
    lines = ["%s: the check before anything goes out" % o["name"], ""]
    if not o["rows"]:
        lines.append("NOTHING WAS CHECKED. There is no written post, script or finished clip here that is not out already.")
    c = o["counts"]
    if o["rows"]:
        lines.append("%d checked: %d passed, %d waiting for a person, %d held, %d could not be checked."
                     % (len(o["rows"]), c[PASSED], c[WAITING], c[HELD], c[UNKNOWN]))
        if o["claims"]:
            lines.append("The claims check (do the words agree with what they say elsewhere): %s."
                         % ", ".join("%d %s" % (n, s) for s, n in o["claims"].items()))
    for outcome, head in ((HELD, "Held. These do not go out until they are fixed:"),
                          (UNKNOWN, "Could not check. Treat these as not passed:"),
                          (WAITING, "Waiting for a person:"), (PASSED, "Passed:")):
        mine = [r for r in o["rows"] if r["outcome"] == outcome]
        if mine:
            lines += ["", head]
        for r in mine:
            lines.append("  %s %s%s" % (r["kind"], r["id"], ", \"%s\"" % r["title"] if r["title"] else ""))
            lines += ["      " + w for w in r["why"][:4]]
            if r["sign_off_by"] and outcome != PASSED:
                lines.append("      Sign-off needed from: %s." % r["sign_off_by"])
    if o["not_checked"]:
        lines += ["", "NOT checked:"] + ["  " + n for n in o["not_checked"]]
    return lines + ["", o["note"]]


def cli_compliance(args):
    from smf.posting.posting_cli import _parser, _run
    ap = _parser("compliance", "What was checked before publishing, what is held, and who has to sign off. Reads only "
                               "this computer, changes nothing and approves nothing.")
    which = ap.add_mutually_exclusive_group()
    which.add_argument("--batch", help="one batch of posts")
    which.add_argument("--scripts", metavar="BATCH", help="one batch of scripts")
    which.add_argument("--recording", help="the clips from one recording")
    ap.add_argument("--json", action="store_true", help="the same answer as data")
    a = ap.parse_args(args)

    def work():
        try:
            o = look(brands.load(a.brand), a.batch, a.scripts, a.recording)
        except (StudioError, VC.VideoError) as e:
            print(str(e))
            return 1
        print(json.dumps(o, indent=2, ensure_ascii=False) if a.json else "\n".join(describe(o)))
        return 0 if o["ok"] else 1
    return _run(work)
