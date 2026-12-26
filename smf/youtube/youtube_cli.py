"""youtube_cli.py - `factory.py youtube <step> --brand <id> ...`

    new           start a video folder from a topic (in words, or an approved topic from the bank)
    titles        the pattern library, a score for any title, and a video's options: add, choose
    set           fill in the rest of the package: opening, structure, the ask, description, tags
    check         read the whole package against the brand's rules and facts, in plain words
    thumbnail     draw thumbnail concepts, measure them at feed size, choose one
    presenter     the presenter's own photos for thumbnails: list, add, cut out, record their yes
    deck          draw a support deck: slides as pictures, one PDF, and a sheet of all of them
    teleprompter  check the script and make the plain-words file read on camera
    questions     keyword exports -> which videos to make: build, status, apply, briefs, enrich
    approve       save the person's own yes to one step: title, opening, script, final
    publish       show exactly what would go out; schedule it after a yes, or make a folder to upload by hand
    status        where every video has got to, which yeses still stand, and the one next step

Every step needs --brand. There is no default brand and no "latest video": a step that is not
told which brand (and, where it matters, which video) stops and says so. Only `publish --confirm`
sends anything, and it goes through the same road as every other post (smf/youtube/publish.py). Research that costs money lives under `factory.py research`.
"""
from __future__ import annotations

import argparse
import json
import os

from smf import brands
from smf.scripts.brief import EMPTY
from smf.studio.files import StudioError, relative
from smf.studio.links import tag_words, untagged
from smf.studio.posts import standing_comment
from smf.youtube import YouTubeError, read_text
from smf.youtube import approvals as AP
from smf.youtube import deck as DK
from smf.youtube import describe as D
from smf.youtube import presenter as P
from smf.youtube import questions as Q
from smf.youtube import script as S
from smf.youtube import thumbnail as TH
from smf.youtube import titles as T
from smf.youtube import video as V


class _Usage(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    """Says what is missing in a sentence instead of printing a usage dump and exiting."""

    def error(self, message):
        if "--brand" in message:
            message = ("say which brand this is for with --brand. Brands here: %s"
                       % (", ".join(brands.list_brands()) or "none yet"))
        raise _Usage("That could not be run: %s." % message.rstrip("."))


def _json(path, what):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except OSError:
        raise YouTubeError("%s could not be found or opened." % what)
    except ValueError as e:
        raise YouTubeError("%s could not be read as JSON (%s). Nothing was saved." % (what, e))


def _say(lines):
    for line in lines if isinstance(lines, (list, tuple)) else [lines]:
        print(line)


def _where(brand, video_id):
    return "%s's Output folder, under youtube/%s" % (brand.name, video_id)


# ----------------------------------------------------------------------------- the steps
def do_new(brand, a):
    brief = V.new_video(brand, topic=a.topic, source_ref=a.source_ref or "", keyword=a.keyword or "",
                        identity=a.identity, stage=a.stage, topic_id=a.topic_id, run=a.run,
                        packet=_json(a.packet, "The writer's file") if a.packet else None)
    _say(["Started the video '%s'." % brief["video_id"], "It is in %s." % _where(brand, brief["video_id"])])
    if not brief["source_ref"]:
        _say("It does not yet say where in the brand's own material this topic comes from. Add that before it is packaged.")
    if brief["keyword"]:
        _say("Search phrase, never to be reworded: \"%s\"." % brief["keyword"])
    _say_empty(brief)
    _say("Demand has not been checked. With the research key, `factory.py research youtube --brand %s --keyword ...` "
         "says whether recent videos on this are being watched; without it, this step is skipped." % brand.id)
    return 0


def _say_empty(brief):
    empty = [label for label, text in V.packet_lines(brief) if text == EMPTY]
    if empty:
        _say("What the writer gets is still empty here: %s." % "; ".join(empty))


def do_titles(brand, a):
    if a.patterns:
        for p in T.patterns_for(a.job):
            _say(["", "%s  [%s]  (%s)" % (p["name"], p["id"], p["job"]), "  shape:    %s" % p["template"],
                  "  use when: %s" % p["when"], "  not when: %s" % p["avoid_when"],
                  "  needs:    %s" % (", ".join(p["needs"]) or "nothing special"),
                  "  invented examples: %s  /  %s" % (p["examples"]["bakery"], p["examples"]["clinic"])])
        _say(["", "Additions in brackets after a search phrase:"] +
             ["  %-14s %s   e.g. (%s)" % (t["id"], t["template"], t["example"]) for t in T.TAILS])
        return 0
    if a.score:
        problems, warnings = T.check_title(brand, a.score, keyword=a.keyword)
        _say(T.explain(T.signals(a.score, a.keyword, own_names=brand.data.get("own_brands") or [])))
        _say(["  problem: " + p for p in problems] + ["  advice: " + w for w in warnings])
        return 1 if problems else 0
    if not a.video:
        raise YouTubeError("Say which video with --video, or use --patterns or --score.")
    brief = V.load(brand, a.video)
    if a.add or a.from_keyword:
        text = a.add
        pattern = a.pattern or "own"
        if a.from_keyword:
            if not brief.get("keyword"):
                raise YouTubeError("This video has no search phrase to build a title from.")
            text, pattern = T.with_keyword(brief["keyword"], a.tail), a.pattern or "question-as-typed"
        warnings = V.add_title(brand, brief, text, pattern)
        V.save(brand, brief)
        _say(["Added: %s" % text] + ["  advice: " + w for w in warnings])
    if a.drop is not None:
        gone = V.drop_title(brief, a.drop)
        V.save(brand, brief)
        _say("Dropped: %s" % gone["text"])
    if a.choose:
        picked = V.choose_title(brief, a.choose)
        V.save(brand, brief)
        _say("Chosen: %s" % picked["text"])
    _say("Title options for %s:" % a.video)
    for i, o in enumerate(brief["titles"], 1):
        _say("  %d. %s   (%s, %s characters, score %s)%s"
             % (i, o["text"], o.get("pattern"), o.get("chars"), o.get("score"),
                "   <- chosen" if o["text"] == brief.get("chosen_title") else ""))
    if not brief["titles"]:
        _say("  none yet. Write three to five from different patterns (`--patterns` lists them).")
    return 0


def do_set(brand, a):
    try:
        return _set(brand, a)
    except (brands.BrandError, StudioError) as e:
        raise YouTubeError("%s\nNothing was saved." % e)


def _set(brand, a):
    brief = V.load(brand, a.video)
    done = []
    if a.source_ref:
        brief["source_ref"] = a.source_ref.strip()
        done.append("where the topic comes from")
    if a.packet:
        V.set_packet(brand, brief, _json(a.packet, "The writer's file"))
        done.append("what the writer gets")
    if a.hook:
        hook = _json(a.hook, "The opening file")
        brief["hook"] = {k: str(hook.get(k) or "").strip() for k in V.HOOK_FIELDS}
        done.append("the opening")
    if a.structure:
        parts = [p.strip() for p in (a.parts or "").split("|") if p.strip()]
        V.set_structure(brief, a.structure, a.minutes, part_titles=parts or None, parts=a.count)
        done.append("the structure")
    if a.stage or a.offer or a.ask:                              # an offer given alone was silently dropped
        stage = a.stage or (brief.get("call_to_action") or {}).get("stage")
        V.set_call_to_action(brand, brief, stage, "" if a.offer == "none" else a.offer or None, a.ask or None)
        done.append("the ask")
    if a.description:
        desc = _json(a.description, "The description file")
        for key in ("opening", "answer", "text"):
            if key in desc:
                brief["description"][key] = str(desc[key] or "").strip()
        for key in ("also_answers", "hashtags"):
            if key in desc:
                brief["description"][key] = [str(x).strip() for x in (desc[key] or []) if str(x).strip()]
        done.append("the description")
    if a.chapters:
        brief["chapters"], left = D.read_chapters(read_text(a.chapters, "The chapters file"))
        done.append("%d real chapters" % len(brief["chapters"]))
        _say(["Not read as a chapter: \"%s\". A chapter is a time and a name, like 04:30 The poke test." % ln[:80] for ln in left])
    if a.tags is not None:
        brief["tags"] = [t.strip() for t in a.tags.split(",") if t.strip()]
        done.append("the tags")
    if a.demand_run:
        found = V.attach_demand(brand, brief, a.demand_run)
        done.append("the demand check (%s)" % found["verdict"])
    release = brief["release"]
    for key, given, kind in (("video", a.final_video, "video"), ("thumbnail", a.thumbnail_file, "image")):
        if given is not None:
            release[key] = _brand_file(brand, given, kind)
            done.append("the finished %s" % ("video" if kind == "video" else "thumbnail"))
    if a.made_for_kids:
        release["made_for_kids"] = a.made_for_kids == "yes"
        done.append("the made-for-kids answer")
        if a.made_for_kids == "yes" and a.first_comment is None and release.get("first_comment") \
                and untagged(release["first_comment"]) == standing_comment(brand, "youtube"):
            release["first_comment"] = ""
            done.append("no first comment, because YouTube turns comments off on videos made for kids")
    if a.category is not None:
        release["category"] = "" if a.category == "none" else a.category
        done.append("the category")
    if a.first_comment is not None:
        release["first_comment"] = a.first_comment.strip()
        done.append("the first comment")
    if not done:
        raise YouTubeError("Nothing was given to set. Options: --packet, --hook, --structure, --stage, --description, "
                           "--chapters, --tags, --source-ref, --demand-run, --final-video, --thumbnail-file, "
                           "--made-for-kids, --category, --first-comment.")
    _tag_links(brand, brief, a)
    V.save(brand, brief)
    _say("Saved %s." % ", ".join(done))
    if a.packet:
        _say_empty(brief)
    _say(V.check(brand, brief).lines())
    return 0


def _tag_links(brand, brief, a):
    """Links to the brand's website in what was just given say which video they are under (studio/links.py). Done as
    the words are saved, so the person approves them as they go out and an earlier approval is never changed."""
    def tag(group, key):
        if group.get(key):
            group[key], too_long = tag_words(brand, group[key], "youtube", "youtube-" + brief["video_id"])
            if too_long:
                _say("A link to the website was left without its tag, because the words would be too long for YouTube.")
    if a.stage or a.offer:
        tag(brief["call_to_action"], "link")
    if a.description:
        for key in ("opening", "answer", "text"):
            tag(brief["description"], key)
    if a.first_comment is not None:
        tag(brief["release"], "first_comment")


def _brand_file(brand, given, kind):
    """A finished file as a path inside the brand's folder, or a plain refusal."""
    from smf.studio.review.store import MEDIA_KINDS, resolve_media
    real, problem = resolve_media(brand, given)
    if not problem and MEDIA_KINDS[os.path.splitext(real)[1].lower()] == kind:
        return relative(brand, real)
    raise YouTubeError("'%s' %s." % (os.path.basename(given), {
        "outside": "is outside %s's folder. Copy it into the brand's Output folder first" % brand.name,
        "missing": "could not be found"}.get(problem, "is not %s the Factory can use"
                                             % ("a video" if kind == "video" else "a picture"))))


def do_check(brand, a):
    brief = V.load(brand, a.video)
    rep = V.check(brand, brief, final=True if a.final else None)
    V.save(brand, brief)                                  # refreshes the readable page
    _say(["%s: %s" % (a.video, brief.get("chosen_title") or brief.get("topic"))] + rep.lines())
    return 0 if rep.ok else 1


def _specs_from(data):
    if isinstance(data, dict) and isinstance(data.get("thumbnails"), list):
        return data["thumbnails"]
    return data if isinstance(data, list) else [data]


def _make_scene(brand, a, brief):
    from smf.studio.render import imagegen
    try:
        if a.person_scene is not None:
            if not a.photo:
                raise YouTubeError("Say which of the presenter's photos to work from, with --photo.")
            rel = P.made_scene(brand, brief.get("identity"), a.photo, a.person_scene, confirm=a.confirm)
        else:
            rel = TH.make_scene(brand, a.scene, confirm=a.confirm, beside_person=a.beside_person)
    except imagegen.NotConfirmed as e:
        _say(str(e))
        return 0
    if a.person_scene is not None or a.beside_person:
        _say(["Made and saved for %s as a generated image. Use it in a thumbnail as:" % brand.name,
              '  "layout": "presenter-scene", "photo": "%s"' % rel if a.person_scene is not None else
              '  "layout": "presenter", "background": "%s"' % rel,
              "Look at it on its own first. %s Another try is another charge."
              % ("Is it really their face, with the same clothes and nobody else, and is the left side empty? Show it to them: "
                 "if they do not like it, it is not used." if a.person_scene is not None else
                 "Nobody in it, the left side empty, the object just right of the middle?")])
        return 0
    _say(["Made and saved for %s as a generated image. Use it in a thumbnail as:" % brand.name,
          '  "layout": "scene", "photo": "%s"' % rel,
          "Look at it on its own first: nobody in it, and the left side empty. Another try is another charge."])
    return 0


def do_presenter(brand, a):
    if a.made_scenes:
        P.record_answer(brand, a.who, a.made_scenes, a.said, a.adult == "yes")
        _say("Recorded: %s said %s to made pictures." % (P.people(brand)[a.who], a.made_scenes))
        return 0
    if a.add:
        rel = P.add_photo(brand, a.add, a.who, a.expression, a.facing, a.may_use)
        _say(["On the list: %s" % rel, "To take the person out of the background: --cut-out \"%s\"" % rel])
        return 0
    if a.cut_out:
        rel, ours = P.cut_out(brand, a.cut_out)
        _say(["The cut-out is saved as: %s" % rel])
        if ours:
            _say(["Look at it before using it: the whole head, the hair, both shoulders, nothing of the room.",
                  "If an edge is wrong: %s." % P.BY_HAND])
        return 0
    data = P.read(brand)
    _say("Presenter photos for %s:" % brand.name)
    for rel, row in data["photos"].items():
        _say("  %s: %s, %s, faces %s, may be used for: %s%s" % (rel, row.get("who"), row.get("expression"), row.get("facing"),
                                                             P.allowed(data, row), ", cut out" if row.get("cut_from") else ""))
    if not data["photos"]:
        _say("  none yet.")
    for who, name in P.people(brand).items():
        row = data["made_scenes"].get(who)
        _say("  %s (%s), made pictures: %s" % (name, who, "said %s on %s: \"%s\"" % (row.get("answer"), row.get("on"), row.get("said"))
                                               if row else "not asked"))
    return 0


def do_thumbnail(brand, a):
    brief = V.load(brand, a.video)
    if a.scene is not None or a.person_scene is not None:
        if a.spec or a.choose or a.check or (a.scene is not None and a.person_scene is not None):
            raise YouTubeError("Make the scene on its own first, then draw the thumbnails with --spec.")
        return _make_scene(brand, a, brief)
    if a.spec:
        specs = _specs_from(_json(a.spec, "The thumbnail file"))
        for i, spec in enumerate(specs, 1):
            if isinstance(spec, dict):
                spec.setdefault("name", chr(96 + i) if i <= 26 else str(i))
        brief["thumbnails"] = specs
    specs = brief.get("thumbnails") or []
    if a.choose:
        if a.choose not in [str(s.get("name")) for s in specs]:
            raise YouTubeError("'%s' is not one of this video's thumbnail concepts (%s)."
                               % (a.choose, ", ".join(str(s.get("name")) for s in specs) or "none yet"))
        why = TH.why_not_choose(os.path.join(V.video_dir(brand, a.video), "thumbnails"),
                                next(s for s in specs if str(s.get("name")) == a.choose))
        if why:
            raise YouTubeError("'%s' cannot be chosen: %s." % (a.choose, why.rstrip(".")))
        brief["chosen_thumbnail"] = a.choose
        V.save(brand, brief)
        _say("Chosen thumbnail: %s" % a.choose)
        return 0
    if not specs:
        raise YouTubeError("This video has no thumbnail concepts yet. Give some with --spec.")
    problems = ["Thumbnail '%s': %s" % (s.get("name"), p) for s in specs
                for p in TH.validate_spec(brand, s, proof_ids=brief.get("proof_ids"))]
    if not problems:
        problems = ["Thumbnail '%s': that photo shows someone who is not presenting this video." % s.get("name") for s in specs
                    if s.get("photo") and P.shows_someone_else(brand, brief.get("identity"), s["photo"])]
    if problems:
        _say(["These thumbnails cannot be drawn yet:"] + ["  - " + p for p in problems])
        return 1
    if a.check:
        _say("These %d concepts can be drawn. Nothing was drawn or saved." % len(specs))
        return 0
    out = os.path.join(V.video_dir(brand, a.video), "thumbnails")
    _files, report = TH.render(brand, specs, out, proof_ids=brief.get("proof_ids"), title=brief.get("chosen_title") or "")
    failed = [str(row["name"]) for row in report["thumbnails"] if not TH._passed(row)]
    unpicked = brief.get("chosen_thumbnail") if str(brief.get("chosen_thumbnail")) in failed else ""
    if unpicked:
        brief["chosen_thumbnail"] = ""
    V.save(brand, brief)
    _say("Drew %d thumbnails into %s, in the thumbnails folder." % (len(report["thumbnails"]), _where(brand, a.video)))
    for row in report["thumbnails"]:
        _say("  %s (%s): %s%s" % (row["name"], row["layout"],
                                  "reads at feed size" if row["legible"] else "DOES NOT READ at feed size: " + row["why"],
                                  "".join("; note: " + n for n in row["notes"])))
        if row["words"]:
            _say("    The words cover %d%% of the picture." % round(row["words_share"] * 100))
        if row["pictures"]:
            _say("    Picture: %s." % ", ".join(row["pictures"]))
        _say(["    FIX THIS: %s." % p for p in row["word_problems"]])
        if row["please_look"]:
            _say("    LOOK: %s." % row["please_look"])
    if unpicked:
        _say("'%s' was the chosen one. As it is now it does not pass, so no thumbnail is chosen until one does." % unpicked)
    if any(row["layout"] in TH.PRESENTER for row in report["thumbnails"]):
        _say("To mark the face and the prop, open the copies ending -grid.png: the lines are 80 apart.")
    if report["side_by_side"]:
        _say("The ones that passed are side by side, large and small, in %s. Show the person that sheet." % report["side_by_side"])
    _say("Now open the small copies (the files ending -small.png) and look. The measurement catches faint and "
         "tiny; only eyes catch confusing.")
    return 0 if report["all_legible"] and report["words_pass"] else 1


def do_deck(brand, a):
    if a.types:
        for key, arch in DK.ARCHETYPES.items():
            limits = ", ".join("%s%s" % (f, (" (%d words)" % r["words"]) if "words" in r and "items" not in r else
                                         (" (%d to %d entries)" % r["items"]) if "items" in r else "")
                               for f, r in arch["fields"].items())
            _say(["", "%s  [%s]" % (arch["name"], key), "  use when: %s" % arch["use_when"], "  holds:    %s" % limits])
        return 0
    if not a.video or not a.spec:
        raise YouTubeError("Say which video with --video and give the deck with --spec (or use --types).")
    brief = V.load(brand, a.video)
    spec = _json(a.spec, "The deck file")
    folder = V.video_dir(brand, a.video)
    script = None
    if os.path.isfile(S.path_for(folder)):
        script = S.load(folder)
    problems, unverified = DK.validate(brand, spec, script=script, proof_ids=brief.get("proof_ids"))
    if problems or a.check:
        _say((["This deck cannot be drawn yet:"] + ["  - " + p for p in problems]) if problems
             else "This deck of %d slides can be drawn." % len(spec.get("slides") or []))
        _say(["  unverified: " + u for u in unverified])
        return 1 if problems else 0
    _files, report = DK.render(brand, spec, os.path.join(folder, "deck"), script=script, proof_ids=brief.get("proof_ids"))
    _say(["Drew %d slides, one PDF and a contact sheet into %s, in the deck folder."
          % (len(report["files"]), _where(brand, a.video)), "The slide headings, in order:"]
         + ["  %d. %s" % (i, h or "(a picture)") for i, h in enumerate(report["headings_in_order"], 1)]
         + ["  UNVERIFIED: " + u for u in report["unverified"]]
         + ["Open the contact sheet and read those headings top to bottom: the argument should hold with nobody "
            "talking. Then open any slide that looks crowded or empty."])
    return 0


def do_teleprompter(brand, a):
    brief = V.load(brand, a.video)
    folder = V.video_dir(brand, a.video)
    if a.starter:
        path = S.path_for(folder)
        if os.path.isfile(path):
            raise YouTubeError("This video already has a script. It was left alone.")
        from smf.youtube import write_text
        write_text(path, S.starter(brand, brief))
        _say("A starter script is in %s. Every spoken line in it is a TODO: the words come from the person."
             % _where(brand, a.video))
        return 0
    script = S.load(folder)
    problems, warnings = S.check(brand, script, brief)
    _say(["  problem: " + p for p in problems] + ["  advice: " + w for w in warnings])
    if a.check:
        state, why = S.teleprompter_state(folder, brief.get("teleprompter"), script)
        _say("Teleprompter: %s. %s" % (state, why))
        return 1 if problems or state != "current" else 0
    if problems:
        _say("The teleprompter was not made. Fix the script first.")
        return 1
    brief["teleprompter"] = S.write_teleprompter(folder, script)
    V.save(brand, brief)
    _say("Made the teleprompter: %d lines, about %.1f minutes at a talking pace. It holds only what is said."
         % (brief["teleprompter"]["lines"], brief["teleprompter"]["minutes"]))
    return 0


def _slate_lines(brand, summary):
    t = summary["tiers"]
    lines = ["%d phrases grouped into %d possible videos for %s." % (summary["keywords"], summary["groups"], brand.name),
             "  film %d, batch %d, text (written answers only) %d, parked %d. %d decided so far."
             % (t["film"], t["batch"], t["text"], t["parked"], summary["decided"])]
    if not summary["results_page_known"]:
        lines.append("  These exports do not say what the results page shows, so tiers are based on demand alone.")
    return lines


def do_questions(brand, a):
    if a.action == "build":
        if not a.file:
            raise YouTubeError("Give at least one keyword export with --file (a CSV saved from any keyword tool).")
        corpus = Q.build(brand, a.file)
        _say(_slate_lines(brand, corpus["summary"]) +
             ["  '%s' has no column of monthly searches the Factory could find, so its phrases count as having none."
              % f["file"] for f in corpus["files"] if not f.get("volume_known", True)] +
             (["  %d of the phrases are not in these files. They stay because of what was already decided about them."
               % corpus["kept_from_before"]] if corpus["kept_from_before"] else []) +
             ["The review sheet is in %s's Strategy folder, under youtube-questions (review.html). Open it in a "
              "browser, make the decisions, save the file it gives you, then hand that file back." % brand.name])
        return 0
    if a.action == "status":
        corpus = Q.load(brand)
        _say(_slate_lines(brand, Q.summarise(corpus["groups"])))
        for g in corpus["groups"][:a.top]:
            _say("  %3d. %-6s %7s  %s%s" % (g["rank"], g["tier"], "{:,}".format(g["volume"]), g["head"],
                                          ("   [%s]" % g["decision"]) if g.get("decision") else ""))
        return 0
    if a.action == "apply":
        if not a.decisions:
            raise YouTubeError("Give the decisions file the review sheet saved, with --decisions.")
        n = Q.apply_decisions(brand, a.decisions)
        _say("Applied: %d approved, %d to edit, %d parked, %d given a video of their own. %d still undecided.%s"
             % (n["approve"], n["edit"], n["park"], n["split"], n["undecided"],
                (" %d decisions were about groups that are not in this slate and were ignored." % n["unknown"]) if n["unknown"] else ""))
        return 0
    if a.action == "briefs":
        made, skipped = Q.make_briefs(brand, a.tier, identity=a.identity, approved_only=not a.all, limit=a.limit)
        _say(["Started %d video%s from the '%s' tier." % (len(made), "" if len(made) == 1 else "s", a.tier)]
             + ["  %s  ->  %s" % (m["head"], m["video_id"]) for m in made]
             + ["  skipped \"%s\": %s" % (s["head"], s["why"]) for s in skipped])
        if not made and not skipped:
            _say("Nothing to start: no approved group in that tier is waiting for a video.")
        return 0
    if a.action == "enrich":
        if not a.run:
            raise YouTubeError("Say which saved results-page check to read, with --run (a folder under the brand's "
                               "Inputs/Research/serp).")
        n = Q.enrich_from_results_pages(brand, a.run)
        _say("Read %d checked phrases and updated %d groups. The review sheet was rebuilt." % (n["queries_read"], n["groups_touched"]))
        return 0
    raise YouTubeError("The question steps are: build, status, apply, briefs, enrich.")


def _what_they_would_approve(brand, brief, step):
    """The thing itself, so nobody is asked to say yes to a label."""
    if step == "title":
        return ["Title: %s" % (brief["chosen_title"] or "not chosen"),
                "Thumbnail idea: %s" % (json.dumps(AP.concept(brief), ensure_ascii=False) if AP.concept(brief) else "not chosen"),
                "Show them the drawing too, if there is one."]
    if step == "opening":
        return ["%s: %s" % (k.replace("_", " ").capitalize(), brief["hook"].get(k) or "missing") for k in V.HOOK_FIELDS]
    if step == "script":
        return ["The whole of script.md in %s. They read all of it, not a summary." % _where(brand, brief["video_id"]),
                "The promise it has to keep: %s" % (brief["hook"].get("promise") or "none recorded")]
    film = AP.video_facts(brand, brief)
    if film["why"]:
        return []
    from smf.youtube import publish as PB
    post = AP.as_post(brand, brief)
    return PB.what_goes_out(brand, brief, post) + ["Open the thumbnail picture and look at it with them: it goes up as it is."] \
        if len(post.media_paths) == 2 else []


def do_approve(brand, a):
    brief = V.load(brand, a.video)
    if a.quote is None:
        early = AP.ready_problem(brand, brief, a.step_name)
        rep, facts_ok, sign = AP.check_step(brand, brief, a.step_name)
        _say(["%s of %s:" % (AP.NAMES[a.step_name], a.video)] + _what_they_would_approve(brand, brief, a.step_name))
        _say(([early] if early else []) + rep.lines())
        if not facts_ok:
            _say("Some of it is not in the brand's own files. The person checks those, then add --facts-checked.")
        if sign:
            from smf.posting import compliance as C
            _say("It needs a named sign-off from %s: add --signed-by with their name." % C.signer(brand))
        _say("Nothing was approved. When the person says yes, run this again with --quote and their exact words.")
        return 0 if rep.ok and not early else 1
    rep = AP.approve(brand, brief, a.step_name, a.quote, a.signed_by, a.facts_checked)
    V.save(brand, brief)
    _say("Approved and locked: %s. Saved with their words: \"%s\"" % (AP.NAMES[a.step_name], brief["approvals"][a.step_name]["quote"]))
    _say(["  worth a look: " + w for w in rep.warnings])
    _say_next(brand, brief, AP.states(brand, brief))
    return 0


def do_publish(brand, a):
    from smf.posting.posting_cli import _run
    from smf.youtube import publish as PB                       # late: the posting tools are only needed here

    def work():
        try:
            brief = V.load(brand, a.video)
            if a.by_hand:
                _folder, lines = PB.ready_folder(brand, brief)
                rc = 0
            else:
                rc, lines = PB.schedule(brand, brief, a.when, a.privacy, a.confirm, a.not_uploaded)
        except StudioError as e:
            print(str(e))
            return 1
        _say(lines)
        return rc
    return _run(work)


def _say_next(brand, brief, rows):
    sentence, command = AP.next_step(brand, brief, rows)
    _say(["Next: " + sentence] + (["  " + command] if command else []))


def _say_approvals(brand, video_id):
    """The four yeses and the one next step. A video that is out is not read again."""
    from smf.posting.hand_posted import HandPostedError
    from smf.posting.state import StateError
    from smf.youtube import publish as PB
    try:
        brief = V.load(brand, video_id)
        code, why = PB.already_out(brand, brief)
        if code:
            _say("      " + why)
            return
        rows = AP.states(brand, brief)
        _say(["      " + line for line in AP.status_lines(rows)])
        _say_next(brand, brief, rows)
    except (StudioError, StateError, HandPostedError) as e:
        _say("      Could not be checked: %s" % e)


def do_status(brand, a):
    if a.video and a.set:
        brief = V.load(brand, a.video)
        V.set_status(brand, brief, a.set, a.note or "")
        V.save(brand, brief)
        _say("%s is now '%s'." % (a.video, brief["status"]))
        return 0
    rows = [r for r in V.summary(brand) if not a.video or r["video_id"] == a.video]
    if not rows:
        _say("%s has no long-form videos yet." % brand.name if not a.video else "%s has no video called '%s'." % (brand.name, a.video))
        return 0 if not a.video else 1
    for r in rows:
        _say("  %-10s %s   %s%s" % (r["status"], r["video_id"], r["title"],
                                  ("   (%d to fix)" % r["problems"]) if r.get("problems") else ""))
        if r["status"] != "unreadable":
            _say_approvals(brand, r["video_id"])
    return 0


# ----------------------------------------------------------------------------- the parser
def _parser():
    ap = _Parser(prog="factory.py youtube", description="Long-form YouTube packaging, one brand at a time.")
    sub = ap.add_subparsers(dest="step", parser_class=_Parser)

    def step(name, about):
        p = sub.add_parser(name, help=about)
        p.add_argument("--brand", required=True)
        return p

    p = step("new", "start a video")
    p.add_argument("--topic")
    p.add_argument("--topic-id", dest="topic_id")
    p.add_argument("--run")
    p.add_argument("--keyword")
    p.add_argument("--source-ref", dest="source_ref")
    p.add_argument("--identity")
    p.add_argument("--stage", default="learning", choices=sorted(V.STAGES))
    p.add_argument("--packet", metavar="FILE", help="a JSON file of what the writer gets: %s" % ", ".join(V.PACKET_FIELDS))

    p = step("titles", "patterns, scores and a video's title options")
    p.add_argument("--video")
    p.add_argument("--patterns", action="store_true")
    p.add_argument("--job", choices=T.JOBS)
    p.add_argument("--score")
    p.add_argument("--keyword")
    p.add_argument("--add")
    p.add_argument("--pattern")
    p.add_argument("--from-keyword", dest="from_keyword", action="store_true")
    p.add_argument("--tail")
    p.add_argument("--drop", type=int, metavar="NUMBER", help="take one option off the list")
    p.add_argument("--choose")

    p = step("set", "fill in the opening, structure, ask, description, tags")
    p.add_argument("--video", required=True)
    p.add_argument("--source-ref", dest="source_ref")
    p.add_argument("--packet", metavar="FILE", help="a JSON file of what the writer gets: %s" % ", ".join(V.PACKET_FIELDS))
    p.add_argument("--hook")
    p.add_argument("--structure", choices=sorted(V.STRUCTURES))
    p.add_argument("--minutes", type=float)
    p.add_argument("--parts", help="the names of the counted parts, separated by |")
    p.add_argument("--count", type=int, help="how many counted parts, when they are not named yet")
    p.add_argument("--stage", choices=sorted(V.STAGES))
    p.add_argument("--offer", help="the id of one of the brand's offers, or none to take the saved one off")
    p.add_argument("--ask", help="the words of the ask; without it the saved ones stay")
    p.add_argument("--description")
    p.add_argument("--chapters")
    p.add_argument("--tags")
    p.add_argument("--demand-run", dest="demand_run")
    p.add_argument("--final-video", dest="final_video", metavar="FILE", help="the finished edit, inside the brand's folder")
    p.add_argument("--thumbnail-file", dest="thumbnail_file", metavar="FILE",
                   help="a finished thumbnail to use instead of the one the Factory drew")
    p.add_argument("--made-for-kids", dest="made_for_kids", choices=("yes", "no"), help="the person's own answer")
    p.add_argument("--category", choices=D.CATEGORIES + ("none",), metavar="CATEGORY",
                   help="one of: %s, none" % ", ".join(D.CATEGORIES))
    p.add_argument("--first-comment", dest="first_comment")

    p = step("check", "read the package against the brand's rules and facts")
    p.add_argument("--video", required=True)
    p.add_argument("--final", action="store_true", help="treat every gap as a problem, as packaging does")

    p = step("thumbnail", "draw, measure and choose thumbnails")
    p.add_argument("--video", required=True)
    p.add_argument("--spec")
    p.add_argument("--check", action="store_true")
    p.add_argument("--choose")
    p.add_argument("--scene", metavar="DESCRIPTION", help="make a background scene with the person's own OpenAI key; "
                                                          "shows the price and stops unless --confirm is given")
    p.add_argument("--beside-person", dest="beside_person", action="store_true",
                   help="with --scene: leave room for the presenter's cut-out as well")
    p.add_argument("--person-scene", dest="person_scene", metavar="DESCRIPTION",
                   help="make a picture that shows the presenter, from --photo; only with their recorded yes, price first")
    p.add_argument("--photo", help="with --person-scene: which of the presenter's listed photos to work from")
    p.add_argument("--confirm", action="store_true", help="when making a picture: the person has seen the price and said yes")

    p = step("presenter", "the presenter's own photos for thumbnails; with no option, the list")
    one = p.add_mutually_exclusive_group()
    one.add_argument("--add", metavar="FILE", help="put a real photo of the presenter on the list, or change what it says")
    one.add_argument("--cut-out", dest="cut_out", metavar="PHOTO", help="take the person out of the background of a listed photo")
    one.add_argument("--made-scenes", dest="made_scenes", choices=["yes", "no"],
                     help="what they answered to: %s" % P.THE_QUESTION)
    p.add_argument("--who", help="the identity id of the person")
    p.add_argument("--expression", help="with --add: what the face is doing, in plain physical words")
    p.add_argument("--facing", choices=P.FACING, help="with --add: which way they look, as you look at the photo")
    p.add_argument("--may-use", dest="may_use", choices=P.MAY_USE)
    p.add_argument("--said", help="with --made-scenes: their own words")
    p.add_argument("--adult", choices=["yes", "no"], help="with --made-scenes yes: they are 18 or over")

    p = step("deck", "draw a support deck")
    p.add_argument("--video")
    p.add_argument("--spec")
    p.add_argument("--check", action="store_true")
    p.add_argument("--types", action="store_true")

    p = step("teleprompter", "check the script and make the file read on camera")
    p.add_argument("--video", required=True)
    p.add_argument("--starter", action="store_true")
    p.add_argument("--check", action="store_true")

    p = step("questions", "keyword exports -> which videos to make")
    p.add_argument("action", choices=["build", "status", "apply", "briefs", "enrich"])
    p.add_argument("--file", action="append")
    p.add_argument("--decisions")
    p.add_argument("--tier", default="film", choices=["film", "batch"])
    p.add_argument("--identity")
    p.add_argument("--limit", type=int)
    p.add_argument("--all", action="store_true", help="include groups nobody has approved yet")
    p.add_argument("--run")
    p.add_argument("--top", type=int, default=15)

    p = step("approve", "save the person's own yes to one step (without --quote it only shows what they would approve)")
    p.add_argument("--video", required=True)
    p.add_argument("--step", dest="step_name", required=True, choices=AP.STEPS)
    p.add_argument("--quote", metavar="WORDS", help="exactly what the person said")
    p.add_argument("--signed-by", dest="signed_by", default="", metavar="NAME",
                   help="who gave the named sign-off, when the brand's rules ask for one")
    p.add_argument("--facts-checked", dest="facts_checked", action="store_true",
                   help="the person says they checked the facts the Factory could not find in the brand's files")

    p = step("publish", "show exactly what would go out; with --confirm, schedule it")
    p.add_argument("--video", required=True)
    p.add_argument("--when", metavar="\"YYYY-MM-DD HH:MM\"", help="in the brand's own time")
    p.add_argument("--privacy", choices=("private", "unlisted", "public"))
    p.add_argument("--by-hand", dest="by_hand", action="store_true", help="make a folder to upload from instead of sending")
    p.add_argument("--not-uploaded", dest="not_uploaded", action="store_true",
                   help="a folder was made earlier and never used, so scheduling it is safe")
    p.add_argument("--confirm", action="store_true", help="the person saw the preview and said yes")

    p = step("status", "where every video has got to, and the one next step")
    p.add_argument("--video")
    p.add_argument("--set", choices=V.STATUSES)
    p.add_argument("--note")
    return ap


_STEPS = {"new": do_new, "titles": do_titles, "set": do_set, "check": do_check, "thumbnail": do_thumbnail,
          "presenter": do_presenter, "deck": do_deck, "teleprompter": do_teleprompter, "questions": do_questions,
          "approve": do_approve, "publish": do_publish, "status": do_status}


def cli_youtube(args):
    """The `youtube` verb. Returns 0 when the step did what was asked, 1 when something needs
    fixing, 2 when the step could not be understood."""
    try:
        a = _parser().parse_args(list(args))
    except _Usage as e:
        print(str(e))
        return 2
    if not a.step:
        print("Say which step: %s. Every step needs --brand." % ", ".join(_STEPS))
        return 2
    try:
        brand = brands.load(a.brand)
        return _STEPS[a.step](brand, a)
    except (brands.BrandError, StudioError) as e:
        print(str(e))
        return 1
