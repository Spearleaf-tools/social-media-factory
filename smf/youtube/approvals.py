"""approvals.py - four yeses, in order, that lock what a long video says before it goes out.

    title     the chosen title and the thumbnail idea
    opening   the first spoken lines
    script    every spoken word, what is shown, and what is written on screen
    final     the finished file, its thumbnail, description, tags and YouTube's own questions

Each yes is the person's. It is saved with their exact words and a fingerprint of every part they
approved. Nothing here can say yes for them: `approve` refuses without their words.

A LATER CHANGE UNLOCKS. A step's record also holds the fingerprints of the steps before it, so
changing an approved title unlocks the title, the opening, the script and the final video together,
and each one says what changed. Putting the old words back locks them again: a yes is to what was
seen, not to a date.

BEFORE A YES each step is checked, with the rules the Factory already has (`video.check`,
`script.check`, the brand's claim rules, `posting.compliance`) and a few that only make sense here:
the opening gives its promise, a reason to believe it, the plan and who it is for; what the title counts, what the
plan says and the script's sections agree; every part the plan promises is in the script; proof
points at something the brand has on record.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time

from smf.scripts.teleprompter import strip_markings
from smf.studio import grounding, journal, posts as P, topics as topic_bank
from smf.studio.files import as_brand, relative
from smf.studio.lint import Rules, straight_quotes
from smf.youtube import YouTubeError
from smf.youtube import describe as D
from smf.youtube import script as S
from smf.youtube import titles as T
from smf.youtube import video as V

STEPS = ("title", "opening", "script", "final")
NAMES = {"title": "The title and thumbnail idea", "opening": "The opening", "script": "The full script",
         "final": "The final video and its description"}
APPROVED, CHANGED, WAITING = "approved", "changed since", "waiting"
MISSING = "missing"
PROOF_KINDS = ("fact", "proof", "journal", "file")      # places a brand records what is true; a loose note is not one
THIN_PART_WORDS = 60
VALUE_BY_WORDS = 200                                    # spoken words before the viewer has something to use
GIVES_EARLY = ("the short answer", "where it started")  # sections before the counted parts that already teach
DEGREES = re.compile(r"\b(?:ph\.?d|dnp|msn|mba|mph|fnp|aprn|(?:doctor|master|bachelor)(?:'s)? of \w+)\b", re.IGNORECASE)
COMMENT_KEYWORD = re.compile(r"\b[Cc]omment (?:the word )?(?:[\"\u201c']\w+[\"\u201d']|[A-Z]{3,}\b)")
CAVEAT = re.compile(r"\b(?:not (?:medical|legal|financial|individual) advice|general information|results (?:may |can |will )?vary|"
                    r"no guarantees?|(?:check with|talk to|ask) your (?:own )?(?:doctor|lawyer|accountant|provider))\b", re.IGNORECASE)
POINTS_BACK = re.compile(r"\b(?:that (?:result|number|story|example)|(?:as|like) i (?:just )?(?:said|mentioned)|keep that in mind)\b",
                         re.IGNORECASE)
BIG_THUMBNAIL = 2 * 1024 * 1024                         # YouTube's own upload page says 2 MB; warned about, never refused
SENTENCE = re.compile(r"(?<=[.!?])\s+")


# ----------------------------------------------------------------------------- what is approved
def _sha(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _file_sha(brand, raw):
    from smf.studio.review.store import resolve_media
    real, problem = resolve_media(brand, raw)
    try:
        return MISSING if problem else P.file_sha256(real)
    except OSError:
        return MISSING


def concept(brief):
    """The chosen thumbnail concept, or {}."""
    return next((c for c in brief.get("thumbnails") or [] if str(c.get("name")) == str(brief.get("chosen_thumbnail"))), {})


def thumbnail_path(brand, brief):
    """The picture that goes up with the video: the file the person gave, or the drawing of the chosen concept."""
    given = brief["release"].get("thumbnail")
    if given or not concept(brief):
        return given or ""
    from smf.youtube import thumbnail as TH                    # late: it pulls in the picture tools
    return relative(brand, os.path.join(V.video_dir(brand, brief["video_id"]), "thumbnails", TH.file_names(concept(brief))[0]))


def _picture_problem(brand, brief):
    """[why the drawing of the chosen concept is not one to approve], or []. A picture the person gave is their own."""
    from smf.youtube import thumbnail as TH
    if brief["release"].get("thumbnail") or not concept(brief):
        return []
    why = TH.why_not_choose(os.path.join(V.video_dir(brand, brief["video_id"]), "thumbnails"), concept(brief))
    return ["'%s' cannot be used: %s" % (brief["chosen_thumbnail"], why)] if why else []


def _script(brand, brief):
    folder = V.video_dir(brand, brief["video_id"])
    return S.load(folder) if os.path.isfile(S.path_for(folder)) else S.Script()


def parts(brand, brief, step):
    """{what a person would call it: fingerprint} for this step and every step before it."""
    brand, out = as_brand(brand), {}
    wanted = STEPS[:STEPS.index(step) + 1]
    out["the title"] = _sha(brief.get("chosen_title") or "")
    out["the thumbnail idea"] = _sha(concept(brief))
    if "opening" in wanted:
        out["the opening"] = _sha({k: brief["hook"].get(k) or "" for k in V.HOOK_FIELDS
                                   if k != "persona" or brief["hook"].get(k)})      # a yes from before it existed holds
    if "script" in wanted:
        script = _script(brand, brief)
        out["the spoken words"] = _sha([say for s in script.sections for say in s.says])
        out["what is shown or written on screen"] = _sha([[s.shows, s.on_screen] for s in script.sections])
        out["the sections or their sources"] = _sha([[s.name, s.sources] for s in script.sections])
    if "final" in wanted:
        release = brief["release"]
        out["the video file"] = _file_sha(brand, release.get("video"))
        out["the thumbnail picture"] = _file_sha(brand, thumbnail_path(brand, brief))
        out["the description"] = _sha(V.description(brand, brief))
        out["the tags"] = _sha(brief.get("tags") or [])
        out["the category"] = _sha(release.get("category") or "")
        out["the first comment"] = _sha(release.get("first_comment") or "")
        out["whether it is made for kids"] = _sha(release.get("made_for_kids"))
    return out


def states(brand, brief):
    """[{"step", "state", "changed", "record"}] in order. Reads only. The video file is read in full, but only
    once the final video has been approved."""
    out = []
    for step in STEPS:
        record = (brief.get("approvals") or {}).get(step)
        state, changed = WAITING, []
        if record:
            now, then = parts(brand, brief, step), record.get("sha") or {}
            changed = [label for label in now if now[label] == MISSING or now[label] != then.get(label)]
            state = CHANGED if changed else APPROVED
        out.append({"step": step, "state": state, "changed": changed, "record": record or {}})
    return out


def status_lines(rows):
    out = []
    for r in rows:
        line = "%s: %s" % (NAMES[r["step"]], r["state"])
        if r["state"] == APPROVED:
            line += ", %s. Their words: \"%s\"" % (r["record"].get("at", "")[:10], r["record"].get("quote", ""))
        elif r["state"] == CHANGED:
            line += " it was approved (%s), so it needs a new yes" % ", ".join(r["changed"])
        out.append(line)
    return out


def next_step(brand, brief, rows):
    """The one thing to do next, as (sentence, command or "")."""
    row = next((r for r in rows if r["state"] != APPROVED), None)
    video = "--brand %s --video %s" % (as_brand(brand).id, brief["video_id"])
    if row is None:
        return "Everything is approved. See exactly what would go out:", \
            "python factory.py youtube publish %s --when \"YYYY-MM-DD HH:MM\" --privacy private" % video
    rep, _facts, _sign = check_step(brand, brief, row["step"])
    if not rep.ok:
        return "%s is not ready to approve. First: %s" % (NAMES[row["step"]], rep.problems[0]), ""
    return "%s is ready for the person to look at:" % NAMES[row["step"]], \
        "python factory.py youtube approve %s --step %s" % (video, row["step"])


# ----------------------------------------------------------------------------- the checks before a yes
def _said_in(words, text):
    return bool(T._plain(words)) and (" %s " % T._plain(words)) in (" %s " % T._plain(text))


def _source_problem(brand, ref):
    """Why this pointer cannot back up a claim, or ""."""
    found = topic_bank.resolve_source_ref(brand, ref)
    if found["kind"] not in PROOF_KINDS:
        return "\"%s\" is not somewhere %s records what is true. Point at a fact (fact:<id>), a proof item " \
               "(proof:<id>), a journal entry or a file in the brand's folder" % (ref, brand.name)
    if not found["ok"]:
        return "\"%s\": %s" % (ref, found["detail"])
    if found["kind"] == "proof":
        item = grounding.load_proof(brand, [ref.split(":", 1)[1].strip()])[0][0]
        if item.get("may_publish") not in ("anonymised", "yes"):
            return "\"%s\" is marked as not for publishing" % ref
    return ""


def _private(brand, text):
    return ["it repeats words from a private journal entry (%s). Take them out" % e
            for e in journal.private_overlap(brand, text)]


def _from_package(brand, brief, prefixes):
    rep, out = V.check(brand, brief, final=True), V.Report()
    out.problems = [p for p in rep.problems if p.startswith(prefixes)]
    out.warnings = [w for w in rep.warnings if w.startswith(prefixes)]
    return out


def _check_title(brand, brief):
    options = [o.get("text") for o in brief.get("titles") or []]
    chosen = brief.get("chosen_title")
    own = ("Title %d:" % (options.index(chosen) + 1),) if chosen in options else ()
    rep = _from_package(brand, brief, own + ("Titles:", "Chosen title:", "Thumbnail:",
                                             "Thumbnail %s:" % brief.get("chosen_thumbnail")))
    rep.add("Thumbnail", _picture_problem(brand, brief))
    return rep


def _check_opening(brand, brief):
    rep, hook = _from_package(brand, brief, ("Opening:", "Structure:")), brief["hook"]
    say = hook.get("say") or ""
    if not hook.get("promise"):
        rep.add("Opening", ["it does not record what it promises the viewer"])
    elif say:
        wanted = grounding.key_terms(hook["promise"])
        if wanted and not set(wanted) & set(grounding.key_terms(say)):
            rep.add("Opening", [], ["none of the promise (\"%s\") can be heard in the first lines" % hook["promise"]])
        elif wanted and _said_in(hook.get("proof"), say) and not set(wanted) & set(grounding.key_terms(
                T._plain(say).split(T._plain(hook["proof"]))[0])):
            rep.add("Opening", [], ["the reason to believe comes before the promise. Promise first, then proof"])
    for part, what in (("proof", "a reason to believe the promise"), ("plan", "the plan: what the video goes through"),
                       ("persona", "who the video is for")):
        if not hook.get(part):
            rep.add("Opening", ["it does not mark %s. Copy those words out of the opening lines" % what])
        elif not _said_in(hook[part], say):
            rep.add("Opening", ["\"%s\" is given as %s, and the opening lines do not say it" % (hook[part], what)])
    at = [T._plain(say).find(T._plain(hook[k])) for k in ("proof", "plan", "persona") if _said_in(hook.get(k), say)]
    if at != sorted(at):
        rep.add("Opening", ["its parts are out of order. After the promise: the reason to believe, the plan, who it is for"])
    who = brand.identity(brief["identity"])
    if who.get("kind") == "person" and not set(T._plain(who.get("display_name")).split()) & set(T._plain(say).split()):
        rep.add("Opening", [], ["the presenter's name is not heard. One line can carry the name and the reason to believe"])
    if len(DEGREES.findall(say)) > 1:
        rep.add("Opening", [], ["it lists degrees. Say what the person has done, and leave the letters for the screen"])
    if hook.get("proof"):
        why = _source_problem(brand, hook["proof_source"]) if hook.get("proof_source") else \
            "the reason to believe it does not say where it is recorded"
        rep.add("Opening", [why] if why else [])
    told, planned = T.promised_parts(hook.get("plan")), V.counted_parts(brief)
    if told is not None and planned is not None and told != planned:
        rep.add("Opening", ["the plan says %d and the structure has %d counted parts" % (told, planned)])
    rep.add("Opening", _private(brand, say), grounding.check_wording(say, brand, brief["proof_ids"])["unconfirmed"])
    return rep


def _drift(brief, script):
    """(problems, notes): the ways long scripts have drifted before. All but the comment word are for a person to weigh."""
    problems, notes = [], []
    says = [" ".join(strip_markings(x) for x in s.says) for s in script.sections]
    said = " ".join(says)
    if COMMENT_KEYWORD.search(said):
        problems.append("it asks for a comment word. That belongs in a short: a long video points at the link or the next video")
    early = set(GIVES_EARLY) | {T._plain(seg["title"]) for seg in (brief.get("structure") or {}).get("segments") or []
                                if seg.get("counts")}
    first = next((i for i, s in enumerate(script.sections) if T._plain(s.name) in early), 0)
    before = sum(len(x.split()) for x in says[:first])
    if before > VALUE_BY_WORDS:
        notes.append("%d words are spoken before the first useful part. What there is really needed first?" % before)
    openings = [" ".join([w for w in T._plain(x).split() if not w.isdigit() and w not in T._NUMBER_WORDS][:3]) for x in says]
    if any(a and a == b == c for a, b, c in zip(openings, openings[1:], openings[2:])):
        notes.append("three parts in a row start with the same words")
    if len(says) > 1 and POINTS_BACK.search(" ".join(says[1].split()[:60])):
        notes.append("the second part points back at the opening. If the opening changed, check that line still makes sense")
    last = [x for x in SENTENCE.split(said) if x.strip()][-1:]
    if last and CAVEAT.search(last[0]):
        notes.append("it ends on a caveat. Say it where it applies, and end on the result and the next step")
    return problems, notes


def _check_script(brand, brief):
    rep, script = V.Report(), _script(brand, brief)
    rep.add("Script", *S.check(brand, script, brief))
    if not script.spoken():
        return rep
    said = " ".join(strip_markings(say) for _n, say in script.spoken())
    if not (" %s " % T._plain(said)).startswith(" %s " % T._plain(strip_markings(brief["hook"].get("say") or ""))):
        rep.add("Script", ["it does not begin with the opening that was approved, word for word"])
    rep.add("Script", *_drift(brief, script))

    names = [T._plain(s.name) for s in script.sections]
    found = []
    for seg in (brief.get("structure") or {}).get("segments") or []:
        if not seg.get("counts"):
            continue
        if T._plain(seg["title"]) not in names:
            rep.add("Script", ["the plan promises \"%s\" and no section has that name, so that promise is not paid off"
                               % seg["title"]])
            continue
        at = names.index(T._plain(seg["title"]))
        found.append(at)
        words = sum(len(strip_markings(x).split()) for x in script.sections[at].says)
        if not words:
            rep.add("Script", ["\"%s\" is promised and nothing is said in it" % seg["title"]])
        elif words < THIN_PART_WORDS:
            rep.add("Script", [], ["\"%s\" is only %d words. Is that promise really paid off?" % (seg["title"], words)])
    if found != sorted(found):
        rep.add("Script", [], ["the parts come in a different order from the plan"])

    for s in script.sections:
        for ref in [r.strip() for line in s.sources for r in re.split(r"[,;]\s*", line) if r.strip()]:
            why = _source_problem(brand, ref)
            rep.add("Script", ["the source in \"%s\" cannot be used: %s" % (s.name, why)] if why else [])

    most = int(brand.style["max_sentence_words"])
    long_ones = [x for x in SENTENCE.split(said) if len(x.split()) > most]
    for x in long_ones[:5]:
        rep.add("Script", [], ["%d words is a lot for one breath: \"%s...\"" % (len(x.split()), " ".join(x.split()[:9]))])
    if len(long_ones) > 5:
        rep.add("Script", [], ["%d more sentences are over %d words" % (len(long_ones) - 5, most)])
    rep.add("Script", _private(brand, said), grounding.check_wording(said, brand, brief["proof_ids"])["unconfirmed"])
    return rep


def _script_sign_off(brand, brief, rep):
    """The brand's own claim rules over everything said or written on screen. True when it needs a named sign-off."""
    script = _script(brand, brief)
    words = "\n".join([strip_markings(say) for _n, say in script.spoken()] + [x for s in script.sections for x in s.on_screen])
    rules = Rules.for_brand(brand)
    sign = any(t and t in straight_quotes(words.lower()) for t in rules.hold_terms)
    for f in P.claim_findings(P.Post(id="script", brand=brand.id, identity=brief["identity"], platform="youtube",
                                     text=words), rules):
        if f.rule == "disclaimer-missing" and rules.disclaimer:
            continue                                    # it is carried by the description, which `final` insists on
        sign = sign or f.rule == "needs-sign-off"
        rep.add("Script", [f.detail] if f.severity == "ERROR" else [], [f.detail] if f.severity != "ERROR" else [])
    return sign


def as_post(brand, brief, when="", privacy="private"):
    """The video as the one post the sending road understands. The description is the post's words."""
    release = brief["release"]
    media = [release.get("video") or "", thumbnail_path(brand, brief)]
    own = {"title": brief.get("chosen_title") or "", "tags": list(brief.get("tags") or []), "privacy": privacy,
           "category": release.get("category") or "", "made_for_kids": release.get("made_for_kids")}
    return P.Post(id="youtube-" + brief["video_id"], brand=brand.id, identity=brief["identity"], platform="youtube",
                  text=V.description(brand, brief), scheduled_time_iso=when, media_paths=[m for m in media if m],
                  media_type="video", proof_ids=list(brief["proof_ids"]), status="lint_pass", youtube=own,
                  first_comment=release.get("first_comment") or "")


def video_facts(brand, brief):
    """{"path", "seconds", "bytes", ...} of the finished file; `why` says in words when it cannot be used."""
    from smf.posting.shorts import probe_video
    from smf.studio.review.store import MEDIA_KINDS, resolve_media
    raw = brief["release"].get("video")
    if not raw:
        return {"why": "there is no finished video yet. Give it with `youtube set --final-video`"}
    real, problem = resolve_media(brand, raw)
    if problem or MEDIA_KINDS[os.path.splitext(real)[1].lower()] != "video":
        return {"why": "'%s' is not a video file inside %s's folder" % (raw, brand.name)}
    return dict(probe_video(real) or {"seconds": None}, path=real, bytes=os.path.getsize(real), why="")


def _check_final(brand, brief):
    """(Report, facts are confirmed by the brand's own files, needs a named sign-off)."""
    from smf.posting import compliance as C
    from smf.studio.review.store import MEDIA_KINDS, resolve_media
    film, release = video_facts(brand, brief), brief["release"]
    seconds = film.get("seconds")
    finished = V.deep_copy(brief)                       # the same package, judged by the file's real length
    finished["final_seconds"] = seconds or float("inf")
    if seconds:
        finished["structure"]["length_minutes"] = int(seconds // 60)
    rep = V.check(brand, finished, final=True)
    passed_over = tuple("Title %d:" % i for i, o in enumerate(brief["titles"], 1) if o.get("text") != brief["chosen_title"])
    rep.warnings = [w for w in rep.warnings if not w.startswith(passed_over)]
    rep.problems = [p for p in rep.problems if not p.startswith(passed_over)]       # only the chosen one goes out
    rep.add("Video", [film["why"]] if film["why"] else [])
    if not film["why"] and not seconds:
        rep.add("Video", [], ["its length could not be read, so the chapter times were NOT checked against it"])
    elif seconds and seconds <= 180 and film["height"] >= film["width"]:
        rep.add("Video", [], ["it is upright and three minutes or less, so YouTube will probably show it as a Short"])
    if not brief.get("chapters") and not (brief["description"].get("text") or "").strip():
        rep.add("Description", ["the chapter times are still the planned ones. Give the real ones from the edit with "
                                "`youtube set --chapters`"])
    picture = thumbnail_path(brand, brief)
    real, problem = resolve_media(brand, picture)
    if problem or MEDIA_KINDS[os.path.splitext(real)[1].lower()] != "image":
        rep.add("Thumbnail", ["there is no finished picture for it yet. Draw it, or give one with `youtube set "
                              "--thumbnail-file`"])
    elif os.path.getsize(real) > BIG_THUMBNAIL:
        rep.add("Thumbnail", [], ["the picture is over 2 MB, which YouTube has not always accepted"])
    rep.add("Thumbnail", _picture_problem(brand, brief))
    if not isinstance(release.get("made_for_kids"), bool):
        rep.add("YouTube's questions", ["is it made for kids? YouTube requires the person's own answer. Save it with "
                                        "`youtube set --made-for-kids yes` or `no`"])
    elif release["made_for_kids"] and release.get("first_comment"):
        rep.add("First comment", ["YouTube turns comments off on videos made for kids, so there can be no first comment"])

    post = as_post(brand, brief)
    words = P.publishable_text(post)
    rep.add("Description", _private(brand, words))
    rows, _left = C.check_posts(brand, [("this video", post)])
    sign = any(r["sign_off_by"] for r in rows)
    for r in rows:
        rep.add("What goes out", r["why"] if r["outcome"] in (C.HELD, C.UNKNOWN) else [])
    unsure = grounding.ground_draft(T.claims_only(D.prose_only(words)), brand, proof_ids=brief["proof_ids"])["unconfirmed"]
    unsure = list(unsure) + grounding.check_wording(words, brand, brief["proof_ids"])["unconfirmed"]
    rep.add("Facts", [], unsure)
    rep.problems = list(dict.fromkeys(rep.problems))
    return rep, not unsure, sign


def check_step(brand, brief, step):
    """(Report, facts confirmed, needs a named sign-off) for one step as the video stands now."""
    brand = as_brand(brand)
    if step == "final":
        return _check_final(brand, brief)
    rep = {"title": _check_title, "opening": _check_opening, "script": _check_script}[step](brand, brief)
    return rep, True, _script_sign_off(brand, brief, rep) if step == "script" else False


def signed_for(brand, signed_by):
    """True when this is the name the brand's rules ask for (any name, when they name nobody)."""
    named = ((brand.data.get("compliance") or {}).get("sign_off_by") or "").strip()
    return bool(signed_by) and (not named or signed_by.casefold() == named.casefold())


# ----------------------------------------------------------------------------- the yes
def ready_problem(brand, brief, step):
    """Why this step's turn has not come, or ""."""
    for row in states(brand, brief)[:STEPS.index(step)]:
        if row["state"] != APPROVED:
            return "%s comes first: it is %s%s." % (NAMES[row["step"]], row["state"],
                                                   " it was approved" if row["state"] == CHANGED else "")
    return ""


def approve(brand, brief, step, quote, signed_by="", facts_checked=False):
    """Save the person's yes to one step. Raises, saving nothing, when it cannot be given yet. The caller saves."""
    from smf.posting import compliance as C
    brand = as_brand(brand)
    quote = " ".join(str(quote or "").split())
    if not re.search(r"\w", quote) or re.fullmatch(r"<.*>", quote):
        raise YouTubeError("An approval is saved with the person's own words. Ask them, then give exactly what they said "
                           "with --quote. Nothing was approved.")
    early = ready_problem(brand, brief, step)
    if early:
        raise YouTubeError(early + " Nothing was approved.")
    before = parts(brand, brief, step)                  # taken before the checks, so what was checked is what is locked
    rep, facts_ok, sign = check_step(brand, brief, step)
    if not rep.ok:
        raise YouTubeError("%s cannot be approved yet:\n  - %s" % (NAMES[step], "\n  - ".join(rep.problems)))
    if not facts_ok and not facts_checked:
        raise YouTubeError("Some of what it says is not in %s's own files:\n  - %s\nAsk the person to check those. When "
                           "they say they have, add --facts-checked. Nothing was approved."
                           % (brand.name, "\n  - ".join(w for w in rep.warnings if w.startswith("Facts: "))))
    signed_by = " ".join(str(signed_by or "").split())
    if sign and not signed_for(brand, signed_by):
        raise YouTubeError("It says something that needs a named sign-off, from %s. When they have given it, add "
                           "their name with --signed-by. Nothing was approved." % C.signer(brand))
    if parts(brand, brief, step) != before:
        raise YouTubeError("Something changed while it was being checked. Look at it again. Nothing was approved.")
    brief.setdefault("approvals", {})[step] = {
        "quote": quote, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "signed_by": signed_by,
        "facts": "passed" if facts_ok else "checked by the person", "sha": before}
    V._note(brief, brief["status"], "%s approved: \"%s\"" % (NAMES[step], quote))
    return rep
