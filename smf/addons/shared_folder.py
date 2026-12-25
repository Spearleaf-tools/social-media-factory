"""shared_folder.py - every touch of a shared folder, done in a helper program that can be given up on.

A folder kept by Google Drive, Dropbox or OneDrive looks like any other, but when its app has stalled a
simple read can block for ever, and a blocked read cannot be cancelled from inside the same program. So the
work runs in a small second program (`python -m smf.addons.shared_folder`): it is given a list of jobs, says
one line when each is done and one line a second while it is busy, and is dropped when it goes quiet.

Only `place` and `probe` write. `place` never overwrites a different file, never moves and never deletes
anything but its own unfinished copy. A job that names its `root` never reads or writes outside it, not even
through a link inside it (`leads_out`).
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import queue
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time

from smf.brands import replace_patiently

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PATIENCE = 120                      # seconds without a word before the folder counts as not answering
WORKING = ".arriving-"
BLOCK = 1 << 20
HELPER = [sys.executable, "-m", "smf.addons.shared_folder"]


class Stalled(Exception):
    """The folder stopped answering. Nothing can be said about what was not reached."""


# ----------------------------------------------------------------------------- the side that asks
def run(jobs, beat=None, patience=None):
    """Yield (job, result) for each job, in order. A result with "error" is a job that failed; the rest
    still run. Raises Stalled when the helper goes quiet or stops early. `beat` is called at each sign of life."""
    patience = PATIENCE if patience is None else patience
    p = subprocess.Popen(HELPER, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    heard = queue.Queue()

    def listen():
        for line in p.stdout:
            heard.put(line)
        heard.put(None)
    listener = threading.Thread(target=listen, daemon=True)
    listener.start()
    try:
        try:
            p.stdin.write(json.dumps(jobs).encode("ascii"))
            p.stdin.close()
        except OSError:
            pass                                        # it stopped at once; the loop below says so
        for job in jobs:
            while True:
                try:
                    line = heard.get(timeout=patience)
                except queue.Empty:
                    raise Stalled("It gave no answer for %d seconds." % patience)
                if line is None:
                    raise Stalled("The helper that works in it stopped early.")
                if beat:
                    beat()
                said = json.loads(line)
                if "busy" not in said:
                    break
            yield job, said
    finally:
        p.kill()
        try:
            p.wait(timeout=2)                           # a program stuck in a dead folder may not go; leave it
            listener.join(timeout=2)
            p.stdout.close()
        except subprocess.TimeoutExpired:
            pass


def ask(job):
    """The answer to one job."""
    return list(run([job]))[0][1]


# ----------------------------------------------------------------------------- the helper's side
_last = [0.0]


def _say(row):
    sys.stdout.write(json.dumps(row) + "\n")
    sys.stdout.flush()
    _last[0] = time.time()


def _busy():
    if time.time() - _last[0] > 1:
        _say({"busy": True})


def _sha(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for piece in iter(lambda: f.read(BLOCK), b""):
            digest.update(piece)
            _busy()
    return digest.hexdigest()


def _online_only(st):
    """The file is listed here but its contents are not on this computer: reading it would download it."""
    return bool(getattr(st, "st_flags", 0) & 0x40000000             # macOS: SF_DATALESS
                or getattr(st, "st_file_attributes", 0) & 0x401000)  # Windows: offline, or recall on read


def versioned(rel, n):
    if n == 1:
        return rel
    folder, _slash, name = rel.rpartition("/")
    stem, ext = os.path.splitext(name)
    return "%s%s%s (version %d)%s" % (folder, _slash, stem, n, ext)


def _under(root, rel):
    return os.path.join(root, *rel.split("/"))


def leads_out(root, rel, whole):
    """A folder on the way there is a link to somewhere outside `root`. `whole`: the last name counts too."""
    path = _under(root, rel)
    here, top = (os.path.normcase(os.path.realpath(p)) for p in (path if whole else os.path.dirname(path), root))
    return here != top and not here.startswith(top.rstrip(os.sep) + os.sep)


def _state_of(path, size, sha):
    """missing | same | same-size (its contents are online only, so they were not read) | different"""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return "missing"
    if not stat.S_ISREG(st.st_mode) or st.st_size != size:
        return "different"
    if _online_only(st):
        return "same-size"
    return "same" if _sha(path) == sha else "different"


def place(job):
    """Put one file in the folder under its name, or under the next free version name when a different file
    has it. outcome: already | copied | version. With "dry", say which it would be and write nothing."""
    root, size, sha = job["root"], job["size"], job["sha256"]
    replaces, over = job.get("replaces"), False
    for n in range(1, 100):
        rel = versioned(job["rel"], n)
        target = _under(root, rel)
        found = _state_of(target, size, sha)
        if found == "same-size":                        # trust the size only where a receipt says it is this file
            found = "same" if rel in job.get("known", ()) or _sha(target) == sha else "different"
        if found == "same":
            return {"outcome": "already", "rel": rel}
        if found == "missing":
            break
        if replaces and os.path.isfile(target) and not os.path.islink(target) and _sha(target) == replaces:
            over = True                                 # the Factory's own list, untouched since it wrote it
            break
    else:
        return {"error": "there are already 99 versions of it"}
    done = {"outcome": "copied" if n == 1 else "version", "rel": rel}
    if job.get("dry"):
        return done
    os.makedirs(os.path.dirname(target), exist_ok=True)
    working = os.path.join(os.path.dirname(target), "%s%s.part" % (WORKING, sha[:12]))
    try:
        digest = hashlib.sha256()
        with open(job["source"], "rb") as src, open(working, "wb") as out:
            for piece in iter(lambda: src.read(BLOCK), b""):
                digest.update(piece)
                out.write(piece)
                _busy()
            out.flush()
            os.fsync(out.fileno())
        if digest.hexdigest() != sha:
            return {"error": "the original changed while it was being copied"}
        if os.path.getsize(working) != size or _sha(working) != sha:
            return {"error": "the copy did not match the original, so it was taken away again"}
        # shortcut: a file of this name arriving in this very instant would be replaced on a Mac; use a
        # rename that refuses an existing name if Python ever offers one there.
        if not over and os.path.lexists(target):
            return {"error": "another file with its name arrived at the same moment. Send again"}
        replace_patiently(working, target)
    finally:
        if os.path.lexists(working):
            os.remove(working)
    return done


def probe(job):
    """Can a file be written here? A tiny one is written, read back and removed."""
    fd, path = tempfile.mkstemp(prefix=".factory-test-", dir=job["path"])
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(b"test")
        with open(path, "rb") as f:
            return {"ok": f.read() == b"test"}
    finally:
        os.remove(path)


def folders(job):
    """The folders inside this one, and for a drive app's folder the ones inside those."""
    out = []

    def names(path):
        with os.scandir(path) as rows:
            return sorted(r.name for r in rows if not r.name.startswith((".", "$")) and r.is_dir())
    if not os.path.isdir(job["path"]):
        return {"folders": None}
    for name in names(job["path"]):
        path = os.path.join(job["path"], name)
        out.append(path)
        if job.get("deeper"):
            try:
                out += [os.path.join(path, n) for n in names(path)]
            except OSError:
                pass                                    # it is still listed itself; the person can name a folder in it
        _busy()
    return {"folders": out}


def scan(job):
    """Every file under a folder, as names relative to it, and how many places could not be read."""
    files, unreadable, top = [], [], _under(job["root"], job["rel"])
    for here, _dirs, names in os.walk(top, onerror=lambda e: unreadable.append(1)):
        files += [os.path.relpath(os.path.join(here, n), top).replace(os.sep, "/") for n in names]
        _busy()
    return {"files": files, "unreadable": len(unreadable)}


def read_start(job):
    try:
        with open(_under(job["root"], job["rel"]), "r", encoding="utf-8-sig", errors="replace") as f:
            return {"text": f.read(2000)}
    except FileNotFoundError:
        return {"text": None}


JOBS = {"place": place, "probe": probe, "folders": folders, "scan": scan, "read": read_start,
        "look": lambda j: {"ok": os.path.isdir(j["path"]), "real": os.path.realpath(j["path"])},
        "free": lambda j: {"free": min(shutil.disk_usage(p).free for p in j["paths"])},
        "compare": lambda j: {"state": _state_of(_under(j["root"], j["rel"]), j["size"], j["sha256"])}}


def main():
    for job in json.loads(sys.stdin.buffer.read().decode("ascii")):
        try:
            if "root" in job and leads_out(job["root"], job["rel"], whole=job["do"] in ("read", "scan")):
                said = {"error": "a folder there is a link that leads outside the chosen shared folder"}
            else:
                said = JOBS[job["do"]](job)
        except OSError as e:
            said = {"error": "the disk or the online storage is full" if e.errno == errno.ENOSPC
                    else (e.strerror or type(e).__name__).lower()}
        _say(said)
    return 0


if __name__ == "__main__":
    sys.exit(main())
