"""backup.py - a brand's own private, backed-up home, apart from the Social Media Factory's code.

    python factory.py backup                                        every brand: where its home is, when it was last saved
    python factory.py backup --brand <id> --to <address> [--confirm]     give the brand a home (an empty private repo)
    python factory.py backup --brand <id> [--confirm]                    save today's work there
    python factory.py backup --brand <id> --from <address> [--confirm]   bring the brand onto another computer
    python factory.py backup --brand _library ...                   the same three, for the private craft library

WHY IT IS A REPO OF ITS OWN
Git ignores Client/ in the Factory's own folder, so a brand folder can hold a separate repo. An update or a
release of the Factory never sees it, and saving a brand never sends any of the Factory.

WHAT IS REFUSED
An address anybody can read without signing in; a file that holds one of this computer's keys; a brand whose files
the Factory's own repo already keeps; and two computers that changed the same lines (nothing is overwritten).

WHAT STAYS BEHIND, and is always said: video and sound, any file over 50 MB, the thinking journal.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess

from smf import brands, keys
from smf.studio import craft_library

REGISTRY = "Studio/registry.db"         # the proof library and what was written: one file, so git can't join two of it
BIG = 50 * 1024 * 1024                  # GitHub warns from 50 MB and refuses at 100
MEDIA = ("mp4", "mov", "m4v", "webm", "mkv", "avi", "mts", "m2ts", "mpg", "mpeg", "wmv", "3gp", "mxf", "flv", "mp3", "wav", "m4a", "aif",
         "aiff", "aac", "flac", "ogg", "opus", "wma", "raw")
IGNORE = """# Made by the Social Media Factory. This is one brand's private home.
# Video and sound are too large for it: keep those in your own cloud storage.
%s
# Keys never belong here.
keys.env
.env
.env.*
*.pem
# The thinking journal stays on its owner's computer.
Brand/journal.md
Brand/journal.md.saving
*.lock
*.tmp
.DS_Store
Thumbs.db
__pycache__/
node_modules/
""" % "\n".join("*.%s\n*.%s" % (e, e.upper()) for e in MEDIA)


class BackupError(Exception):
    """Worded for the person."""


def _git(args, cwd=None, given=None):
    """(worked, what it said). Never stops to ask for a password."""
    quiet = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", LC_ALL="C")
    try:
        done = subprocess.run(["git"] + args, cwd=cwd, input=given, capture_output=True, env=quiet, timeout=1800)
    except FileNotFoundError:
        raise BackupError("Git is not installed on this computer, and a brand's home needs it.")
    except subprocess.TimeoutExpired:
        raise BackupError("Git took too long and was stopped. Run the same command again: it carries on where it was.")
    return done.returncode == 0, (done.stdout if done.returncode == 0 else done.stderr).decode("utf-8", "replace")


def _must(args, cwd, failed, given=None):
    ok, said = _git(args, cwd, given)
    if not ok:
        raise BackupError("%s Git said: %s" % (failed, keys.redact(said.strip()[-300:])))
    return said


def folder_of(brand_id):
    return os.path.join(brands.CLIENT_DIR, brand_id)


def has_home(folder):
    # The folder's OWN repo. Without this test, git would answer for the Factory's repo around it.
    return os.path.isdir(os.path.join(folder, ".git"))


# ----------------------------------------------------------------------------- the address
def check_address(address):
    if not re.match(r"(https://|ssh://|git@)\S+$", address or ""):
        raise BackupError("A home is a repo's web address, like https://github.com/your-name/your-brand.")
    if re.match(r"https://[^/]*@", address):
        raise BackupError("That address has a name or a password inside it. Use the plain address.")


def _open_address(address):
    """The same repo's plain web address, to try as a stranger."""
    m = re.match(r"(?:ssh://)?git@([^/:]+)(?::\d+)?[:/](.+)$", address)
    return "https://%s/%s" % m.groups() if m else address


def anyone_can_read(address):
    """Asks as somebody who is not signed in: no saved sign-ins, and none of this person's git settings."""
    stranger = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", GIT_CONFIG_NOSYSTEM="1",
                    GIT_CONFIG_GLOBAL=os.devnull, GIT_ASKPASS="echo")
    stranger.pop("GIT_CONFIG_COUNT", None)
    try:
        done = subprocess.run(["git", "-c", "credential.helper=", "ls-remote", _open_address(address)],
                              cwd=os.path.expanduser("~"), stdin=subprocess.DEVNULL, capture_output=True, env=stranger, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        raise BackupError("Could not check that the address is private, so nothing was sent.")
    return done.returncode == 0


def _check_private(address, public):
    """What the home holds now, once it is proven to be ours and closed to strangers."""
    held = _must(["ls-remote", address], None, "That address could not be opened with your sign-in, so nothing was sent.")
    if public(address):
        raise BackupError("Anybody can read that address without signing in. A brand's home must be private. Make the "
                          "repo private first. Nothing was sent.")
    return held.strip()


# ----------------------------------------------------------------------------- what would be saved
def _kept_by_the_factory(brand_id):
    ok, said = _git(["ls-files", "--", "Client/%s" % brand_id], keys.ROOT)
    return ok and bool(said.strip())


def _ignore_now(folder):
    """What the home's list should say when that differs from what it says, else None. One made by an earlier version keeps
    its lines, and whatever its owner added, with what that version did not have yet. It left every Keynote file out
    (*.key): that line goes. Changes nothing itself: only a confirmed save writes it."""
    path = os.path.join(folder, ".gitignore")
    try:
        with open(path, "r", encoding="utf-8") as f:
            had = f.read()
    except (OSError, ValueError):
        return None
    if not had.startswith(IGNORE.split("\n", 1)[0]):              # somebody's own list
        return None
    lines = had.replace("*.pem\n*.key\n", "*.pem\n").splitlines()
    missing = [x for x in IGNORE.splitlines() if x not in lines and not x.startswith("#")]
    now = "\n".join(lines + missing) + "\n"
    return now if now != had else None


def _a_key_file(path):
    """A file ending in .key that is not a Keynote presentation (which is a zip file, or a folder)."""
    if not path.lower().endswith(".key"):
        return False
    try:
        with open(path, "rb") as f:
            return f.read(2) != b"PK"
    except OSError:                                     # locked just now: left for the next save rather than sent unseen
        return True


def _changes(folder):
    """(files to save, files too big, files taken away), by path inside the folder. Video and sound are in none of them."""
    said = _must(["status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all"], folder,
                 "The brand's home could not be read.")
    rows = [row[3:] for row in said.split("\0") if row]
    if _ignore_now(folder):                             # Keynote files the older list hides, which the next save takes
        rows += [p for p in _git(["ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--", "*.key", "*.key/*"],
                                 folder)[1].split("\0") if p]
    save, big, gone = [], [], []
    for path in rows:
        full = os.path.join(folder, path)
        if not os.path.lexists(full):
            gone.append(path)
        elif os.path.splitext(path)[1][1:].lower() in MEDIA:
            continue
        elif os.path.isfile(full) and _a_key_file(full):
            print("Left out, because its name says it holds a key: %s." % path)
        elif os.path.isfile(full) and os.path.getsize(full) > BIG:
            big.append(path)
        else:
            save.append(path)
    return save, big, gone


def _files_with_a_key(folder, paths):
    """Files that hold one of this computer's key values. The value itself is never said."""
    keys.load()
    values = [v.encode("utf-8") for v in (os.environ.get(n) or "" for n in keys.KNOWN_KEYS) if len(v) >= 12]
    found = []
    for path in paths:
        full = os.path.join(folder, path)
        if values and os.path.isfile(full) and not os.path.islink(full):
            with open(full, "rb") as f:
                data = f.read()
            if any(v in data for v in values):
                found.append(path)
    return found


def _repo(folder):
    """Make the folder a repo of its own, with nothing sent anywhere yet."""
    _must(["init", "-q"], folder, "The brand's home could not be started.")
    _must(["symbolic-ref", "HEAD", "refs/heads/main"], folder, "The brand's home could not be started.")
    for name, value in (("core.autocrlf", "false"), ("core.longpaths", "true"), ("core.quotepath", "false")):
        _git(["config", name, value], folder)
    ignore = os.path.join(folder, ".gitignore")
    if not os.path.exists(ignore):
        brands.write_text_atomic(ignore, IGNORE)


def _commit(folder, save, gone, words):
    given = "\0".join(save + gone).encode("utf-8")
    _must(["add", "-A", "--pathspec-from-file=-", "--pathspec-file-nul"], folder, "The files could not be gathered.", given)
    who = [] if _git(["config", "user.email"], folder)[0] else ["-c", "user.name=Social Media Factory",
                                                               "-c", "user.email=factory@localhost"]
    _must(who + ["commit", "-q", "-m", words], folder, "The work could not be saved.")


# ----------------------------------------------------------------------------- the three jobs
def _say_left(big):
    if big:
        print("Too large for the home, so only on this computer: %d (%s)." % (len(big), ", ".join(sorted(big)[:5])))
    print("Video, sound and the thinking journal are never in the home. Keep those in your own cloud storage.")


def give_home(brand_id, address, confirm=False, public=anyone_can_read):
    folder = folder_of(brand_id)
    check_address(address)
    if has_home(folder):
        raise BackupError("This brand already has a home. Run backup without --to to save to it.")
    if _kept_by_the_factory(brand_id):
        raise BackupError("The Factory's own repo keeps this brand's files, so they are shared with everybody who has that "
                          "repo. Take them out of it first. Nothing was changed.")
    if _check_private(address, public):
        raise BackupError("That repo already has something in it. A new home starts empty. To bring a brand from it onto "
                          "this computer, use --from.")
    if not confirm:
        print("%s would get its own private home at %s. Nothing was sent. Run it again with --confirm." % (brand_id, address))
        return 0
    try:
        _repo(folder)
        _must(["remote", "add", "origin", address], folder, "The home could not be linked.")
        return save(brand_id, True, public)
    except BackupError:
        if not _git(["rev-parse", "HEAD"], folder)[0]:            # nothing was ever saved in it: leave no half-made home
            shutil.rmtree(os.path.join(folder, ".git"), ignore_errors=True)
        raise


def save(brand_id, confirm=False, public=anyone_can_read):
    folder = folder_of(brand_id)
    if not has_home(folder):
        raise BackupError("This brand has no private home yet, so its work is only on this computer.")
    if confirm and _ignore_now(folder):
        try:
            brands.write_text_atomic(os.path.join(folder, ".gitignore"), _ignore_now(folder), newline="\n")
        except OSError as e:
            raise BackupError("The brand's list of what stays behind could not be brought up to date, so nothing was sent. %s"
                              % (e.strerror or e))
    files, big, gone = _changes(folder)
    leaking = _files_with_a_key(folder, files)
    if leaking:
        raise BackupError("One of your keys is written inside: %s. Take it out first. Nothing was saved." % ", ".join(leaking[:5]))
    print("%s: %d new or changed, %d removed." % (brand_id, len(files), len(gone)))
    if not confirm:
        _say_left(big)
        print("Nothing was sent. Run it again with --confirm.")
        return 0
    address = _must(["remote", "get-url", "origin"], folder, "The home has no address.").strip()
    held = _check_private(address, public)
    if files or gone:
        _commit(folder, files, gone, "Saved from the Social Media Factory")
    if held:
        _must(["fetch", "-q", "origin", "main"], folder, "The home could not be read.")
        who = ["-c", "user.name=Social Media Factory", "-c", "user.email=factory@localhost"]
        if not _git(who + ["merge", "-q", "--no-edit", "origin/main"], folder)[0]:
            both = _git(["diff", "--name-only", "--diff-filter=U"], folder)[1].split("\n")
            _git(["merge", "--abort"], folder)
            if REGISTRY in both:
                raise BackupError("Another computer added proof or posts to this brand too, and that list (%s) can't be joined by "
                                  "itself. Nothing is lost: this computer has its own list and the home has the other one, but "
                                  "today's work is not in the home yet. The steps to join them are in the save-brand skill, under "
                                  "\"Two computers, one list\". Until then, add proof and posts on one computer only." % REGISTRY)
            raise BackupError("Another computer changed the same lines of the same files. Your work is saved on this computer "
                              "and nothing was overwritten, but it is not in the home yet. The two versions need joining by hand.")
    _must(["push", "-q", "-u", "origin", "main"], folder, "Saved on this computer, but it did not reach the home.")
    _say_left(big)
    print("Saved. %s's home is up to date." % brand_id)
    return 0


def bring(brand_id, address, confirm=False, public=anyone_can_read):
    folder = folder_of(brand_id)
    check_address(address)
    if os.path.lexists(folder):
        raise BackupError("This computer already has a folder for %s. Nothing was changed." % brand_id)
    if not _check_private(address, public):
        raise BackupError("That home is empty.")
    if not confirm:
        print("%s would be copied here from its home. Nothing was changed. Run it again with --confirm." % brand_id)
        return 0
    _must(["-c", "core.autocrlf=false", "-c", "core.longpaths=true", "clone", "-q", "-b", "main", address, folder], None,
          "The brand could not be copied here.")
    for name, value in (("core.autocrlf", "false"), ("core.longpaths", "true"), ("core.quotepath", "false")):
        _git(["config", name, value], folder)
    try:
        if brand_id != craft_library.FOLDER:
            brands.load(brand_id, allow_invalid=True)
    except brands.BrandError as e:
        raise BackupError("The files are here, but they are not the brand '%s': %s" % (brand_id, e))
    print("%s is on this computer. Video and sound are not in its home, so copy those from your cloud storage." % brand_id)
    return 0


def show():
    library = [craft_library.FOLDER] if os.path.isdir(craft_library.home()) else []
    for brand_id in brands.list_brands() + library:
        folder = folder_of(brand_id)
        if not has_home(folder):
            print("%s: %s" % (brand_id, "kept in the Factory's own repo" if _kept_by_the_factory(brand_id)
                              else "NO HOME YET. Its work is only on this computer."))
            continue
        try:
            files, big, gone = _changes(folder)
        except BackupError as e:
            print("%s: could not be read. %s" % (brand_id, e))
            continue
        ok, last = _git(["log", "-1", "--format=%cd", "--date=format:%Y-%m-%d %H:%M", "origin/main"], folder)
        ahead = _git(["log", "--format=%h", "origin/main..HEAD"], folder)[1].strip() if ok else ""
        waiting = len(files) + len(gone)
        print("%s: %s, %s%s" % (brand_id, "last saved " + last.strip() if ok else "never reached its home",
                                "%d change(s) not saved yet" % waiting if waiting else
                                "saved here but not sent yet" if ahead else "nothing waiting",
                                ", %d too large" % len(big) if big else ""))
    return 0


def main(argv):
    ap = argparse.ArgumentParser(prog="factory.py backup", description="A brand's own private, backed-up home.")
    ap.add_argument("--brand", help="the brand id; there is no default brand")
    where = ap.add_mutually_exclusive_group()
    where.add_argument("--to", metavar="ADDRESS", help="give this brand a home: an empty private repo")
    where.add_argument("--from", dest="source", metavar="ADDRESS", help="bring this brand onto this computer from its home")
    ap.add_argument("--confirm", action="store_true", help="do it; without this, everything is a preview")
    a = ap.parse_args(argv)
    if not a.brand:
        if a.to or a.source or a.confirm:
            ap.error("name the brand with --brand")
        return show()
    try:
        library = a.brand == craft_library.FOLDER           # not a brand, but it needs a home the same way
        if not library and not brands.BRAND_ID.match(a.brand):
            raise BackupError("'%s' is not a brand id." % a.brand)
        if a.source:
            return bring(a.brand, a.source, a.confirm)
        if not (os.path.isdir(folder_of(a.brand)) if library else a.brand in brands.list_brands()):
            raise BackupError("There is no brand called '%s' here." % a.brand)
        return give_home(a.brand, a.to, a.confirm) if a.to else save(a.brand, a.confirm)
    except BackupError as e:
        print(e)
        return 1
