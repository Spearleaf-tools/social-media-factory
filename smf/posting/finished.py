"""finished.py - a person's look at a finished video: "OK to post", or "send back" with a note.

Client/<brand>/_state/finished-checks.jsonl, lines only ever added. Each line is tied to the video file's
fingerprint, so a video that was made again has no answer until someone looks again. The newest line for a
fingerprint is the one that counts; "undo" clears it.

"Sent back" holds the video: the send check (send.py), the ready-to-post folder and the YouTube upload
folder all refuse it. "OK" sends nothing, approves nothing and replaces no sign-off.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

from smf.posting import state as S
from smf.studio import posts as P

LOG = "finished-checks.jsonl"
OK, BACK, UNDO = "ok", "sent-back", "undo"
VIDEO_EXTENSIONS = (".mp4", ".mov", ".m4v", ".webm")
CANNOT = "the record of finished videos you checked could not be read, so nobody can say this video was not sent back"


def read(brand):
    """(rows oldest first, unreadable lines). OSError when the record cannot be opened."""
    rows, bad = S.read_lines(os.path.join(brand.state_dir, LOG))
    return [r for r in rows if r.get("brand") == brand.id], bad


def latest(rows):
    """{fingerprint: the line that counts}. An undone one is gone."""
    out = {}
    for r in rows:
        if r.get("action") == UNDO:
            out.pop(r.get("sha256"), None)
        elif r.get("action") in (OK, BACK):
            out[r.get("sha256")] = r
    return out


def add(brand, file, sha256, action, note="", title="", now=None):
    now = now or datetime.now(timezone.utc)
    S.append_lines(os.path.join(brand.state_dir, LOG), [
        {"brand": brand.id, "at": now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "file": file,
         "sha256": sha256, "action": action, "note": note, "title": title}])


def hold(brand, paths, digests):
    """Why these attached files must not go out, or "". `digests` are their fingerprints, in order. Only
    videos are asked about, so a damaged record holds no picture or words-only post."""
    videos = [d for p, d in zip(paths, digests) if os.path.splitext(str(p))[1].lower() in VIDEO_EXTENSIONS]
    if not videos:
        return ""
    try:
        rows, bad = read(brand)
    except OSError:
        return CANNOT
    if bad:
        return CANNOT
    now = latest(rows)
    for d in videos:
        row = now.get(d)
        if row and row["action"] == BACK:
            return "its video was sent back on the page of finished videos%s. Make the video again, or undo that there" \
                % (": \"%s\"" % row["note"] if row.get("note") else "")
    return ""


def hold_post(brand, post):
    return hold(brand, post.media_paths, P.media_digests(post))
