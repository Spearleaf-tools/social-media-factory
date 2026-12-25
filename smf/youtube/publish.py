"""publish.py - an approved long video, out through the same road as every other post, or in a folder to upload by hand.

A video becomes ONE post in a batch of its own (`Output/batches/youtube-<video>.json`) and goes through
`posting.send.schedule_batch`: the same checks, posting record and double-post protection as everything
else. There is no other route to the scheduling service here.

The approval on that post is the person's yes to the final video, carried over with the fingerprints saved
when they said it. If the file on disk is not the one they approved, the send refuses it.

    preview(...)       reads, checks, prints exactly what would be sent. Writes nothing.
    schedule(...)      after --confirm
    ready_folder(...)  a folder to upload from by hand, for any size of file
"""
from __future__ import annotations

import os
import re
import shutil
import tempfile
from datetime import datetime

from smf.brands import replace_patiently
from smf.posting import accounts as ACC
from smf.posting import compliance as CO
from smf.posting import finished
from smf.posting import hand_posted as H
from smf.posting import send as SEND
from smf.posting.ledger import Ledger, standing
from smf.studio import posts as P
from smf.studio.export import MediaChanged, _copy_verified
from smf.studio.files import relative
from smf.studio.review.store import ACKNOWLEDGED_NOTE, batch_lock
from smf.youtube import YouTubeError, write_text
from smf.youtube import approvals as AP
from smf.youtube import describe as D
from smf.youtube import video as V

READY = "ready-to-upload"
BY_HAND = "To upload it yourself instead, add --by-hand: it makes a folder with everything in it."
IN_STUDIO = ("The Factory does not send these, so set them in YouTube Studio: subtitles, end screens and cards, and the "
             "answer to YouTube's question about altered or AI-made content.")
LOOK_AFTER = ("Look at it in the scheduling service's planner now: check the thumbnail and who can see it. After it goes "
              "up, look once more on YouTube itself.")


def batch_path(brand, brief):
    return brand.path("Output", "batches", "youtube-%s.json" % brief["video_id"])


def saved_post(brand, brief):
    path = batch_path(brand, brief)
    if not os.path.isfile(path):
        return None
    try:
        posts, _meta = P.load_batch(path, brand.id)
    except (OSError, ValueError, TypeError):
        posts = []
    if not posts:
        raise YouTubeError("The record of whether this video already went out could not be read, so nothing was done. "
                           "It is %s." % relative(brand, path))
    if [(p.id, p.platform) for p in posts] != [("youtube-" + brief["video_id"], "youtube")]:
        raise YouTubeError("Other posts are saved under the name this video's own batch needs (%s), so nothing was done and "
                           "they were left as they are. Rename that batch first." % relative(brand, path))
    return posts[0]


def already_out(brand, brief):
    """("", "") when nothing has gone out, else (code, sentence). Codes: scheduled, uploaded, folder."""
    post = saved_post(brand, brief)
    marks, bad = H.read_marks(brand)
    name = os.path.basename(batch_path(brand, brief))
    mark = marks.get((name, "youtube-" + brief["video_id"]))
    if mark:
        return "uploaded", "It is already on YouTube, uploaded by hand: %s." % mark["url"]
    if bad:
        raise YouTubeError("The record of posts put up by hand could not be read in full, so nobody can say whether this "
                           "video is already up. Nothing was done.")
    if post and post.status in ("scheduled", "posted"):
        return "scheduled", "It is already %s through the scheduling service, for %s." % (post.status, SEND.local_time(post, brand))
    if post and post.status == "exported":
        return "folder", ("A folder was already made to upload it by hand. If it is up, record its link: python factory.py "
                          "results --brand %s --by-hand %s --url <link> --when \"YYYY-MM-DD HH:MM\"" % (brand.id, post.id))
    return "", ""


def _refuse_if_unsettled(brand, brief, post):
    code, _op = standing(Ledger(brand).all(), post, os.path.basename(batch_path(brand, brief)))
    if code:
        raise YouTubeError({"sent": "The posting record says it was already scheduled.",
                            "sent-before": "The posting record says an earlier version of it already went out, so this would "
                                           "put it up twice.",
                            "sending": "It is being sent right now."}.get(
            code, "An earlier send of it never got a clear answer. Run `python factory.py results --brand %s` first."
                  % brand.id) + " Nothing was done.")


def approved_post(brand, brief, when="", privacy="private"):
    """The post, stamped with the person's approval of the final video. Raises when any approval is missing or old."""
    rows = AP.states(brand, brief)
    stale = [line for line, r in zip(AP.status_lines(rows), rows) if r["state"] != AP.APPROVED]
    if stale:
        raise YouTubeError("It cannot go out yet:\n  - %s" % "\n  - ".join(stale))
    record = rows[-1]["record"]
    rep, facts_ok, sign = AP.check_step(brand, brief, "final")          # the brand's rules may have changed since
    said = V.Report()                                                   # and so may the ones for what is said aloud
    needs = {"script": AP._script_sign_off(brand, brief, said), "final": sign}
    if not (rep.ok and said.ok):
        raise YouTubeError("It was approved, and a check now finds:\n  - %s" % "\n  - ".join(said.problems + rep.problems))
    unsigned = [r["step"] for r in rows if needs.get(r["step"]) and not AP.signed_for(brand, r["record"].get("signed_by"))]
    if unsigned:
        raise YouTubeError("The brand's rules now ask for a named sign-off from %s, and it was approved without one: %s. When "
                           "they have given it, approve that again with --signed-by and their name."
                           % (CO.signer(brand), " and ".join(AP.NAMES[s].lower() for s in unsigned)))
    if not facts_ok and record["facts"] == "passed":
        raise YouTubeError("%s's recorded facts changed after this was approved, and some of what it says is no longer in "
                           "them. The final video needs a new yes." % brand.name)
    post = AP.as_post(brand, brief, when, privacy)
    post.status, post.approved_at = "approved", record["at"]
    if facts_ok:
        post.sourcing = "passed"
        post.facts_check = {"words": "passed", "words_sha": P.publishable_sha(post)}
    else:
        post.feedback = "%s (%s)." % (ACKNOWLEDGED_NOTE, record["at"])
    sha = record["sha"]
    post.approved_text_sha = P.approval_sha(post, [sha["the video file"], sha["the thumbnail picture"]])
    return post


def _utc(brand, when):
    try:
        datetime.strptime(when or "", "%Y-%m-%d %H:%M")
    except ValueError:
        raise YouTubeError("Say when it goes up with --when \"YYYY-MM-DD HH:MM\", in %s's own time (%s)."
                           % (brand.name, brand.timezone))
    return P._local_to_utc_iso(when[:10], when[11:], brand.timezone)


def what_goes_out(brand, brief, post):
    film, own = AP.video_facts(brand, brief), post.youtube
    picture = post.media_paths[1]
    out = ["Title (%d characters): %s" % (len(own["title"]), own["title"]),
           "Video: %s, %.0f MB, %s" % (os.path.basename(film["path"]), film["bytes"] / 1048576.0,
                                       D.stamp(film["seconds"]) if film.get("seconds") else "length could not be read"),
           "Thumbnail: %s" % picture,
           "Tags: %s" % (", ".join(own["tags"]) or "none"),
           "Category: %s" % (own["category"] or "not chosen, so none is sent (YouTube Studio can set it)"),
           "Made for kids: %s" % ("yes" if own["made_for_kids"] else "no"),
           "First comment: %s" % (post.first_comment or "none"), "Description:"]
    return out + ["    " + line for line in post.text.rstrip().splitlines()]


def _trial(brand, brief, post, provider):
    """The real road's own answer, on a copy outside the brand's folder, so a preview leaves nothing behind."""
    with tempfile.TemporaryDirectory(prefix="smf-youtube-") as tmp:
        path = os.path.join(tmp, os.path.basename(batch_path(brand, brief)))
        return SEND.schedule_batch(brand, P.save_batch([post], path), provider)


def schedule(brand, brief, when, privacy, confirm=False, not_uploaded=False, provider=None):
    """(exit code, lines). Without `confirm` nothing is written and nothing is sent."""
    if privacy not in P.YOUTUBE_PRIVACY:
        raise YouTubeError("Say who can see it with --privacy: private, unlisted or public. The Factory never assumes. "
                           "For a first video, private is sensible: look at it on YouTube, then make it public there.")

    def not_out():
        code, why = already_out(brand, brief)
        if code == "folder" and not_uploaded:
            return
        if code:
            raise YouTubeError(why + (" If it was never uploaded, add --not-uploaded." if code == "folder" else "")
                               + " Nothing was sent.")
    not_out()
    post = approved_post(brand, brief, _utc(brand, when), privacy)
    _refuse_if_unsettled(brand, brief, post)
    lines = what_goes_out(brand, brief, post) + ["When: %s (%s)" % (when, brand.timezone), "Who can see it: %s" % privacy]
    try:
        provider = provider or ACC.open_provider(brand, allow_writes=confirm)
        if not confirm:
            report = _trial(brand, brief, post, provider)
        else:
            path = batch_path(brand, brief)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with batch_lock(path):
                not_out()                               # another window may have got here first
                _refuse_if_unsettled(brand, brief, post)
                old = saved_post(brand, brief)
                post.rev = old.rev + 1 if old else post.rev
                P.save_batch([post], path)
            report = SEND.schedule_batch(brand, path, provider, confirm=True)
    except (SEND.SendError, ACC.AccountsError) as e:
        return 1, lines + ["", str(e), BY_HAND]
    row = report["posts"][0]
    lines += [""] + report["notes"]
    if row["outcome"] == "would-send":
        lines += ["This is a preview. Nothing was sent or saved. It passes every check.", IN_STUDIO]
        if privacy == "public":
            lines.append("It would be public straight away. Private or unlisted first lets you look at it on YouTube.")
        return 0, lines + ["When the person says yes to exactly this, run it again with --confirm. A large file takes a while."]
    if row["outcome"] in ("sent", "already-sent"):
        V._note(brief, brief["status"], "scheduled for %s as %s" % (when, privacy))
        V.save(brand, brief)
        return 0, lines + ["Scheduled for %s, %s." % (when, privacy)] + row["reasons"] + [LOOK_AFTER, IN_STUDIO]
    return 1, lines + ["It was NOT sent:" if confirm else "It would NOT be sent:"] + ["  - " + r for r in row["reasons"]] \
        + ([] if row["outcome"] == "unknown" else [BY_HAND])


# ----------------------------------------------------------------------------- by hand
READ_ME = """How to put this video on YouTube

1. Open YouTube Studio, signed in to the right channel, and choose Create, then Upload videos.
2. Drop in %(video)s.
3. Paste title.txt and description.txt into their boxes. The description has the chapters in it already.
4. Upload the thumbnail: %(picture)s.
5. Made for kids: %(kids)s.
6. Under Show more, paste tags.txt.%(category)s
7. Answer YouTube's question about altered or AI-made content yourself. Add subtitles and end screens if you want them.
8. Choose Private or Unlisted first, look at it, then make it Public.%(comment)s

Then tell your AI the link, so its results are counted. The command is:
python factory.py results --brand %(brand)s --by-hand %(post)s --url <link> --when "YYYY-MM-DD HH:MM"
"""


def ready_folder(brand, brief):
    """(folder, lines). Everything needed to upload by hand. The copies are checked against what was approved, and an
    earlier folder is never touched."""
    code, why = already_out(brand, brief)
    if code in ("scheduled", "uploaded"):
        raise YouTubeError(why + " Nothing was made.")
    post = approved_post(brand, brief)
    _refuse_if_unsettled(brand, brief, post)
    back = finished.hold_post(brand, post)
    if back:
        raise YouTubeError("No folder was made, because %s." % back)
    film, home = AP.video_facts(brand, brief), V.video_dir(brand, brief["video_id"])
    if shutil.disk_usage(home).free < film["bytes"] + 200 * 1024 * 1024:
        raise YouTubeError("There is not enough room on this disk for a copy of the video. Free some space, then try again.")
    sha = brief["approvals"]["final"]["sha"]
    picture = brand.path(*re.split(r"[\\/]+", post.media_paths[1]))
    names = {"video": brief["video_id"] + os.path.splitext(film["path"])[1].lower(),
             "picture": "thumbnail" + os.path.splitext(picture)[1].lower()}
    path, own = batch_path(brand, brief), post.youtube
    tmp = tempfile.mkdtemp(prefix=".making-", dir=home)
    try:
        os.chmod(tmp, 0o755)
        _copy_verified(film["path"], os.path.join(tmp, names["video"]), sha["the video file"])
        _copy_verified(picture, os.path.join(tmp, names["picture"]), sha["the thumbnail picture"])
        for name, words in (("title.txt", own["title"]), ("description.txt", post.text), ("tags.txt", ", ".join(own["tags"])),
                            ("first-comment.txt", post.first_comment)):
            if words:
                write_text(os.path.join(tmp, name), words)
        write_text(os.path.join(tmp, "READ ME.txt"), READ_ME % dict(
            names, brand=brand.id, post=post.id, kids="yes" if own["made_for_kids"] else "no",
            category=(" Category: %s." % own["category"].replace("_", " ").lower()) if own["category"] else "",
            comment="\n9. When it is up, post first-comment.txt as a comment and pin it." if post.first_comment else ""))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with batch_lock(path):
            code, why = already_out(brand, brief)
            if code in ("scheduled", "uploaded"):
                raise YouTubeError(why + " Nothing was made.")
            _refuse_if_unsettled(brand, brief, post)
            folder, n = os.path.join(home, READY), 1
            while os.path.exists(folder):
                n += 1
                folder = os.path.join(home, "%s-%d" % (READY, n))
            replace_patiently(tmp, folder)
            old = saved_post(brand, brief)
            post.status, post.rev = "exported", old.rev + 1 if old else post.rev
            P.save_batch([post], path)
    except MediaChanged as e:
        raise YouTubeError("%s. No folder was made." % e)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    V._note(brief, brief["status"], "a folder was made to upload it by hand")
    V.save(brand, brief)
    return folder, ["Everything to upload it by hand is in %s. Start with READ ME.txt." % relative(brand, folder),
                    "Nothing was sent. When it is up, tell your AI the link so its results are counted."]
