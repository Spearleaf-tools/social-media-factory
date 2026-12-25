"""deliver.py - copy finished, checked versions into the brand's video inbox, with their words.

The inbox is the folder the posting tools read (`video.inbox_folder` in the brand's settings).
Each delivery goes into a folder of its own inside it, named after the recording, so clips from
two recordings can never collide or be mistaken for each other:

    <inbox>/<recording>/rye-loaf__v1.mp4             a version (two underscores, as posting expects)
    <inbox>/<recording>/rye-loaf__v1.tiktok.txt      its words for one platform
    <inbox>/<recording>/rye-loaf__v1.txt             its words where nothing more exact was written
    <inbox>/<recording>/delivery-manifest.json       what was delivered, when, from what, on whose say

WHAT IS NEVER DELIVERED, whatever flags are passed:
  * a clip on HOLD that nobody has signed off. The sign-off is read again at this moment, from the
    cut list, not taken from a plan that may be days old;
  * a file whose own record says it needed a disclaimer and did not get one, or a HOLD clip whose
    record says nothing about a disclaimer at all;
  * a HOLD clip whose brand keeps the disclaimer off the picture (`compliance.disclaimer_on_screen:
    false`), unless it was made that way on purpose AND words for it are ready that open with the
    disclaimer. Without such words the clip would go out with no disclaimer anywhere;
  * a preview. Previews live in their own folder under their own names and are never looked at here;
  * a file that is no longer the file that was made (its fingerprint is compared), or that was made
    before its plan, its cut or its words were changed;
  * a clip the cut list marks DROP today, whatever it said when the versions were planned;
  * words that were blocked by the description check.

WHAT NEEDS A PERSON'S SAY-SO:
  * a version that has not passed the check (verify.py). A person may say they watched it
    themselves; their name goes into the manifest beside it;
  * words that are `unverified`. A person may let them through; the manifest says so.

NOTHING IS EVER OVERWRITTEN. A file that is already in the inbox is left exactly as it is. If it is
the same file, that is reported as already delivered; if it differs, it is reported and left alone.

THE MANIFEST IS WRITTEN NOW, from what is known now. A folder of bare video files says nothing
about where they came from or whether they may be posted, and working that out later from file
names is slow and sometimes wrong. Each delivery is added to the folder's manifest; earlier
deliveries in it are kept.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
import time

from smf.video import describe as D
from smf.video import gate
from smf.video import variants as V
from smf.video import verify as VF
from smf.video.common import Transcript, VideoError, as_brand, locate, own_or_outside, read_json, safe_name, write_json_atomic

MANIFEST_FILE = "delivery-manifest.json"


def inbox_for(brand, recording, make=False):
    """The folder this recording's versions are delivered into. The brand's own inbox, as the
    posting tools understand it: never a default outside the brand, never another brand's folder.
    One inside the brand's own folder that is missing is made when something is really delivered (`make`)."""
    from smf.posting import shorts as SH
    written = os.path.expanduser(str((brand.data.get("video") or {}).get("inbox_folder") or "").strip())
    parts = [p for p in re.split(r"[\\/]+", written) if p not in ("", ".")]
    if parts and ".." not in parts and not re.match(r"[\\/]|[A-Za-z]:", written):
        folder = own_or_outside(brand, brand.path(*parts))          # a link into another brand's folder is refused, untouched
        if not os.path.lexists(folder):
            if not make:
                return os.path.join(folder, safe_name(recording))
            os.makedirs(folder)
    try:
        inbox, _inside = SH.inbox_folder(brand)
    except SH.ShortsError as e:
        raise VideoError(str(e))
    return os.path.join(inbox, safe_name(recording))


def _there(source, target):
    """"already" when this very file is there, "different" when another one has its name, "" when nothing has."""
    if not os.path.exists(target):
        return ""
    same = os.path.getsize(target) == os.path.getsize(source) and V.sha256_of(target) == V.sha256_of(source)
    return "already" if same else "different"


def _copy_new(source, target):
    """Copy `source` to `target` only if nothing is there. Returns "delivered", "already" or "different".
    The copy is made under a working name and renamed, so a stopped copy never leaves half a file
    under a real name."""
    found = _there(source, target)
    if found:
        return found
    fd, working = tempfile.mkstemp(prefix=".arriving-", suffix=".part", dir=os.path.dirname(target))
    os.close(fd)
    try:
        shutil.copyfile(source, working)
        if os.path.exists(target):                                  # someone else got there first: theirs stays
            return "different"
        os.rename(working, target)
    finally:
        if os.path.exists(working):
            os.remove(working)
    return "delivered"


def _write_new(text, target):
    if os.path.exists(target):
        with open(target, "r", encoding="utf-8-sig", errors="replace") as f:
            return "already" if f.read().strip() == text.strip() else "different"
    fd, working = tempfile.mkstemp(prefix=".arriving-", suffix=".part", dir=os.path.dirname(target))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text.strip() + "\n")
        if os.path.exists(target):
            return "different"
        os.rename(working, target)
    finally:
        if os.path.exists(working):
            os.remove(working)
    return "delivered"


def deliver(brand, recording, clip_ids=None, versions=None, watched_by="", allow_unverified_words=False,
            dry_run=False, say=None):
    """Deliver the finished versions of a recording. Returns this delivery's record.

    watched_by               a person's name. It lets through versions that have not passed the
                             check, on that person's word, and is written beside each of them. It
                             does NOT let through an unsigned HOLD clip or a missing disclaimer.
    allow_unverified_words   let `unverified` descriptions be written. `blocked` ones never are.
    dry_run                  say what would happen; copy and write nothing.
    """
    say = say or (lambda _t: None)
    brand = as_brand(brand)
    manifest = V.load_manifest(brand, recording)
    report, _folder, _kind = V.load_report(brand, recording, manifest.get("made_from") or "auto")
    made = {(e["clip"], e["version"]): e for e in V.load_log(brand, recording) if not e.get("preview")}
    checked = VF.passed(brand, recording)
    words = D.verdicts(brand, recording)
    dest = inbox_for(brand, recording, make=not dry_run)
    transcript = Transcript.load(brand, recording)
    policy = V.speaker_policy(brand, transcript, report)
    wanted = {c.upper() for c in clip_ids} if clip_ids else None
    known = {c["id"].upper() for c in manifest["clips"]}
    if wanted is not None and wanted - known:
        raise VideoError("The plan has no clip called %s. It has: %s." % (", ".join(sorted(wanted - known)),
                                                                        ", ".join(sorted(known))))
    only_versions = {v.lower() for v in versions} if versions else None
    watched_by = " ".join((watched_by or "").split())
    place_now = V.once(lambda: V.place_for_brand(brand))     # read only when a clip needs a disclaimer

    record = {"delivered_at": time.strftime("%Y-%m-%d %H:%M:%S"), "brand": brand.id, "recording": recording,
              "made_from": manifest.get("made_from"), "to": locate(brand, dest), "dry_run": bool(dry_run),
              "watched_by": watched_by,
              "videos": [], "words": [], "refused": []}

    def refuse(clip, version, why):
        record["refused"].append({"clip": clip, "version": version, "why": why})
        say("NOT delivered  %s %s: %s" % (clip, version, why))

    for clip in manifest["clips"]:
        if wanted is not None and clip["id"].upper() not in wanted:
            continue
        signed = V.current_sign_off(brand, recording, report, clip["report_entry"], keep=not dry_run)
        not_standing = V._graphics().standing(brand, recording, clip, report)
        today = V.gate_now(brand, recording, report, clip["id"])
        for v in clip["versions"]:
            if only_versions is not None and v["version"].lower() not in only_versions:
                continue
            cid, ver = clip["id"], v["version"]
            entry = made.get((cid, ver))
            if clip["gate"] not in ("SHIP", gate.HOLD):
                refuse(cid, ver, "its gate is '%s', which is not one that may be posted" % clip["gate"])
                continue
            if today == gate.DROP or (today == gate.HOLD and clip["gate"] != gate.HOLD):
                refuse(cid, ver, "the cut list now marks it %s%s" % (today, ", so it is never published" if today == gate.DROP else
                                                                     ". Plan and make it again"))
                continue
            if clip["gate"] == gate.HOLD and not signed:
                who = clip.get("sign_off_by") or "the person named in the brand's settings"
                refuse(cid, ver, "it is on HOLD and %s has not signed it off as it is now. Write their sign-off, with the date "
                                 "and time, into the cut list once they have watched it" % who)
                continue
            if not entry or entry.get("status") != "ok":
                refuse(cid, ver, "it has not been made yet" if not entry
                       else "making it failed: %s" % entry.get("why", "unknown"))
                continue
            if not_standing:
                refuse(cid, ver, not_standing.rstrip("."))
                continue
            if entry.get("design") != (clip.get("motion") or {}).get("seal"):
                refuse(cid, ver, "it was made before the graphics in the plan were settled. Make it again")
                continue
            band = entry.get("disclaimer") or {}
            if clip["gate"] == gate.HOLD and not band.get("required"):
                refuse(cid, ver, "it is on HOLD but was made without being treated as a clip that needs its disclaimer. "
                                 "Plan and make it again")
                continue
            in_words = band.get("where") == gate.IN_WORDS
            if band.get("required") and V.disclaimer_place(clip) != place_now():
                refuse(cid, ver, "%s's settings about where the disclaimer goes have changed since this clip was "
                                 "planned. Plan and make it again" % brand.name)
                continue
            if band.get("required") and in_words != (V.disclaimer_place(clip) == gate.IN_WORDS):
                refuse(cid, ver, "it was made with the disclaimer %s, and the plan now says %s. Plan and make it again"
                       % (("in the words under it" if in_words else "on screen"),
                          ("in the words under it" if not in_words else "on screen")))
                continue
            if band.get("required") and not in_words and not band.get("present"):
                refuse(cid, ver, "its own record says it needed the disclaimer on screen and did not get it")
                continue
            if band.get("required") and in_words and not _words_ready(words, cid, ver, allow_unverified_words):
                refuse(cid, ver, "%s keeps the disclaimer off the picture, so the words under this video have to carry "
                                 "it, and none are ready. Write them, starting with the disclaimer, check them, then "
                                 "deliver again" % brand.name)
                continue
            source = brand.path(*entry["file"].split("/"))
            if not os.path.isfile(source):
                refuse(cid, ver, "the file is not where the record says it is")
                continue
            if band.get("required") and in_words:
                stem = os.path.splitext(os.path.basename(source))[0]
                about_to_write = _words_to_write(words, cid, ver, stem, allow_unverified_words)
                stale = _posting_would_use_without_it(brand, dest, stem, about_to_write, band.get("text", ""))
                if stale:
                    refuse(cid, ver, "the posting tools would use words for this video that do not start with the "
                                     "disclaimer (%s), and nothing in the inbox is ever overwritten. Move those out of "
                                     "the inbox, or write words for those platforms, then deliver again"
                                     % ", ".join(stale))
                    continue
            fingerprint = V.sha256_of(source)
            if fingerprint != entry.get("sha256"):
                refuse(cid, ver, "the file has changed since it was made. Make it again")
                continue
            old = V.out_of_date(brand, recording, manifest, report, clip, v, entry, transcript, policy)
            if old:
                refuse(cid, ver, old)
                continue
            if checked.get((cid, ver)) == fingerprint:
                basis = "passed the check"
            elif watched_by:
                basis = "%s said they watched it" % watched_by
            else:
                refuse(cid, ver, "it has not passed the check. Run the check, or have a person watch it and say who did")
                continue

            name = os.path.basename(source)
            target = os.path.join(dest, name)
            if dry_run:
                outcome = _there(source, target) or "would be delivered"
            else:
                os.makedirs(dest, exist_ok=True)
                outcome = _copy_new(source, target)
            record["videos"].append({
                "clip": cid, "version": ver, "file": name, "outcome": outcome, "sha256": fingerprint,
                "from": entry["file"], "source_clip": clip["source"]["file"], "recipe": entry["recipe"]["id"],
                "gate": clip["gate"], "signed_off": signed, "disclaimer_on_screen": bool(band.get("present")),
                "disclaimer_in_words": in_words, "disclaimer": band.get("text", ""), "on_screen_text": clip["on_screen_text"],
                "seconds": entry.get("duration"), "cleared": basis})
            say("%-18s %s" % (outcome, name))
            if outcome == "different":
                say("  An older or different video with that name is in the inbox. It was left exactly as it is, and this one "
                    "was not put there. Move the old one out of the inbox first, then deliver again.")
                continue

            stem = os.path.splitext(name)[0]
            for (w_clip, w_ver, platform), verdict in sorted(words.items()):
                if (w_clip, w_ver) != (cid, ver):
                    continue
                txt = "%s%s.txt" % (stem, "." + platform if platform else "")
                row = {"clip": cid, "version": ver, "platform": platform, "file": txt, "sourcing": verdict["sourcing"],
                       "text_sha256": hashlib.sha256(verdict["text"].strip().encode("utf-8")).hexdigest()}
                if verdict["sourcing"] == "blocked":
                    row["outcome"] = "not written: " + "; ".join(verdict["problems"][:2])
                elif verdict["sourcing"] == "unverified" and not allow_unverified_words:
                    row["outcome"] = "not written: it is unverified (%s). Fix it, or let it through on purpose" \
                                     % "; ".join(verdict["unverified"][:1])
                elif dry_run:
                    row["outcome"] = "would be written"
                else:
                    row["outcome"] = _write_new(verdict["text"], os.path.join(dest, txt))
                    if verdict["sourcing"] == "unverified":
                        row["let_through_by_a_person"] = True
                record["words"].append(row)
            usable = ("delivered", "already", "would be written")
            if not any(w["clip"] == cid and w["version"] == ver and w["outcome"] in usable for w in record["words"]):
                say("  %s has no usable words yet. The posting tools leave out a video with no words." % name)

    if not record["videos"] and not record["refused"]:
        raise VideoError("Nothing matched what was asked for, so nothing was delivered.")
    if not dry_run and record["videos"]:
        path = os.path.join(dest, MANIFEST_FILE)
        history = []
        if os.path.isfile(path):
            try:
                history = list(read_json(path, "The delivery manifest").get("deliveries", []))
            except VideoError:
                shutil.copyfile(path, path + ".unreadable-%s" % time.strftime("%Y%m%d-%H%M%S"))     # keep it; never discard
        write_json_atomic(path, {"schema": 1, "brand": brand.id, "recording": recording, "deliveries": history + [record]})
        write_json_atomic(V.variants_dir(brand, recording, "deliveries.json"),
                          {"schema": 1, "brand": brand.id, "recording": recording,
                           "deliveries": _earlier(brand, recording) + [record]})
    return record


def _words_ready(words, cid, ver, allow_unverified_words):
    """True when at least one set of words for this version would be written now. The check that
    produced them (describe.check_descriptions) blocks any words for a HOLD clip that do not carry
    the disclaimer, and, when the brand keeps it off the picture, any that do not OPEN with it. So
    words that are ready are words that carry it."""
    for (w_clip, w_ver, _platform), verdict in words.items():
        if (w_clip, w_ver) != (cid, ver):
            continue
        if verdict["sourcing"] == "passed" or (verdict["sourcing"] == "unverified" and allow_unverified_words):
            return True
    return False


def _words_to_write(words, cid, ver, stem, allow_unverified_words):
    """{file name: text} of the words this delivery will write for one version, as named below."""
    out = {}
    for (w_clip, w_ver, platform), verdict in words.items():
        if (w_clip, w_ver) != (cid, ver):
            continue
        if verdict["sourcing"] == "passed" or (verdict["sourcing"] == "unverified" and allow_unverified_words):
            out["%s%s.txt" % (stem, "." + platform if platform else "")] = verdict["text"]
    return out


def _posting_would_use_without_it(brand, dest, stem, about_to_write, disclaimer):
    """For every platform the brand posts to, the words the posting tools would pick for this video
    once it is in the inbox (shorts.description_for: its own lookup order and file kinds), counting
    the words this delivery is about to write where nothing is there yet. Returns "<platform>:
    <file>" for each pick that does not open with the disclaimer. A platform with no words at all
    is fine: the posting tools leave a video with no words out."""
    from smf.posting import shorts as SH
    try:
        platforms = sorted({str(t.get("platform") or "").lower() for t in brand.targets()} - {""})
    except Exception:
        platforms = []
    platforms = platforms or ["facebook", "instagram", "tiktok", "youtube"]      # not knowing means checking all
    clip_stem = stem.rsplit(V.VERSION_MARK, 1)[0]
    bad = []
    for platform in platforms:
        names = [stem + "." + platform, stem] + ([clip_stem + "." + platform, clip_stem] if clip_stem != stem else [])
        for name in names:
            found = None
            for ext in SH.DESCRIPTION_EXTENSIONS:
                path = os.path.join(dest, name + ext)
                if os.path.isfile(path):
                    text = SH._read_words(path)
                    if text:
                        found = (name + ext, text)
                        break
                elif ext == ".txt" and name + ext in about_to_write and about_to_write[name + ext].strip():
                    found = (name + ext, about_to_write[name + ext])
                    break
            if found:
                if not D.opens_with(found[1], disclaimer, platform):
                    bad.append("%s: %s" % (platform, found[0]))
                break
    return bad


def _earlier(brand, recording):
    path = V.variants_dir(brand, recording, "deliveries.json")
    if not os.path.isfile(path):
        return []
    try:
        return list(read_json(path, "The record of earlier deliveries").get("deliveries", []))
    except VideoError:
        return []
