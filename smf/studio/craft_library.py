"""craft_library.py - the person's own shelf of sources they learn their craft from.

Transcripts, notes and guides about HOW to make good content. Other people's work, kept private:

    Client/_library/
        Sources/*.txt     one plain text file per source, with Title / By / Link lines on top
        settings.json     where an outside library is, when one is connected
        Feedback/<brand>/ reviews made with it (smf/studio/feedback.py)

WHY IT LIVES THERE. Everything under Client/ stays on this computer (git ignores it, a release
never includes it) and moves along when the person updates. But `_library` is not a brand: it has
no brand-master.json, so nothing lists it as one, and one library can serve several brands.

IT GIVES CRAFT, NEVER FACTS. The fact check reads evidence only from inside one brand's folder, and
the library is outside all of them, so nothing here can ever back a claim. Keep it that way: never
save a source, or a passage from one, into a brand's folder.

AN OUTSIDE LIBRARY is a SQLite file the person already has: a `videos` table with one row per
source (creator, caption, url, transcript). It is opened read-only, read where it is, and never
copied. The search index is built in memory each time and thrown away, so a changed source is never
stale. The only words that stay behind are the few passages in a feedback packet, under Feedback/.
"""
from __future__ import annotations

import html
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from smf import brands
from smf.research.store import slugify
from smf.studio.files import StudioError, read_json, read_text, text_files, write_json

FOLDER = "_library"
FILE_TYPES = (".txt", ".md", ".srt", ".vtt")
OUTSIDE_COLUMNS = ("creator", "caption", "url", "transcript")
WINDOW, STEP = 200, 160          # words in a passage, and between passage starts: neighbours share 40
PER_SOURCE = 2                   # so one long source cannot fill the answer
_HEADER = re.compile(r"^(Title|By|Link):[ \t]*(.*)$")
_HOOK = re.compile(r"^hooks?\s*:\s*(.+)$", re.IGNORECASE)
_SMALL_WORDS = frozenset("""a an and are as at be but by can did do does for from has have how i if in into is it its
me my of on or our should so that the their them then there these they this to was we were what when where which who
why will with would you your""".split())


class LibraryError(StudioError):
    """A problem with the library, worded for the person."""


def home(*parts):
    return os.path.join(brands.CLIENT_DIR, FOLDER, *parts)


# ----------------------------------------------------------------------------- the person's own sources
def _one_line(text):
    return " ".join(str(text or "").split())


def _read_source(path):
    lines, head = read_text(path)[0].splitlines(), {}
    while lines and len(head) < 3 and _HEADER.match(lines[0]):
        name, value = _HEADER.match(lines.pop(0)).groups()
        head[name] = value.strip()
    return {"title": head.get("Title") or os.path.splitext(os.path.basename(path))[0], "by": head.get("By", ""),
            "link": head.get("Link", ""), "text": "\n".join(lines).strip()}


def own_sources():
    return [_read_source(p) for p in text_files(home("Sources"), (".txt", ".md"))]


def hooks():
    """First lines the person saved as examples, each {"shape", "line", "by", "link"}: a source titled
    "Hook: <the shape>", with one first line on each line of its text."""
    return [{"shape": m.group(1), "line": line.strip(), "by": s["by"], "link": s["link"]}
            for s in own_sources() for m in [_HOOK.match(s["title"])] if m
            for line in s["text"].splitlines() if line.strip()]


def add_text(title, text, by="", link=""):
    """Keep one source. The same words twice would only crowd a search, so they are refused."""
    text = str(text or "").strip()
    if not text:
        raise LibraryError("There are no words in \"%s\", so nothing was added." % _one_line(title))
    if any(s["text"].split() == text.split() for s in own_sources()):
        raise LibraryError("\"%s\" is already in the library." % _one_line(title))
    folder, stem, n = home("Sources"), slugify(title), 1
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, stem + ".txt")
    while os.path.exists(path):
        n += 1
        path = os.path.join(folder, "%s-%d.txt" % (stem, n))
    brands.write_text_atomic(path, "Title: %s\nBy: %s\nLink: %s\n\n%s\n"
                             % (_one_line(title), _one_line(by), _one_line(link), text))
    return _read_source(path)


def _subtitle_text(raw):
    """The words of a subtitle file. Automatic captions roll: each cue repeats the end of the one
    before, and a repeat left in would break up every sentence a review might quote."""
    from smf.video.transcribe import parse_srt
    words = []
    for cue in parse_srt(raw):
        new = html.unescape(cue["text"]).split()
        same = next((n for n in range(min(len(new), len(words)), 0, -1)
                     if words[-n:] == new[:n] and (n >= 3 or n == len(new))), 0)
        words += new[same:]
    return " ".join(words)


def add_file(path, title="", by=""):
    name = os.path.basename(path)
    if not path.lower().endswith(FILE_TYPES):
        raise LibraryError("\"%s\" is not a kind of file the library can read. Use %s."
                           % (name, ", ".join(FILE_TYPES)))
    try:
        raw = read_text(path)[0]
    except OSError:
        raise LibraryError("\"%s\" could not be found or opened." % name)
    if "\x00" in raw:
        raise LibraryError("\"%s\" is not saved as plain text. Save it again as UTF-8 text." % name)
    text = _subtitle_text(raw) if path.lower().endswith((".srt", ".vtt")) else raw
    return add_text(title or os.path.splitext(name)[0], text, by)


def add_link(url, title="", by=""):
    """A video link: fetched to a scratch folder, written down by the speech model on this computer
    (free, no key), then the video is thrown away. The same road `research video` uses."""
    from smf.research import video_miner
    from smf.research.store import ResearchError
    if not re.match(r"^https?://", url, re.IGNORECASE):
        raise LibraryError("That is not a web link.")
    try:
        with tempfile.TemporaryDirectory(prefix="smf-library-", ignore_cleanup_errors=True) as scratch:
            video, about = video_miner.download(url, scratch)
            if not video_miner.probe(video)["has_audio"]:
                raise LibraryError("That video has no sound, so there are no words to keep.")
            spoken = video_miner.transcribe(video)
    except ResearchError as e:
        raise LibraryError(str(e))
    return add_text(title or about.get("title") or url, " ".join(s["text"] for s in spoken["segments"]),
                    by or about.get("channel") or about.get("uploader") or "", about.get("webpage_url") or url)


# ----------------------------------------------------------------------------- an outside library
def _open_outside(path):
    """Read-only, whatever happens: SQLite itself refuses to write, and never creates the file."""
    if not os.path.isfile(path):
        raise LibraryError("The connected library is not where it was. If it moved, connect it again at its new "
                           "place. If it is gone, disconnect it and the Social Media Factory's own shelf still works.")
    try:
        con = sqlite3.connect(Path(path).absolute().as_uri() + "?mode=ro", uri=True)
    except sqlite3.Error as e:
        raise LibraryError("The connected library could not be opened (%s)." % e)
    try:
        columns = {row[1] for row in con.execute("PRAGMA table_info(videos)")}
    except sqlite3.Error:
        columns = set()
    if not columns.issuperset(OUTSIDE_COLUMNS):
        con.close()
        raise LibraryError("That file is not a library this can read. It needs a table called videos with the columns "
                           "%s." % ", ".join(OUTSIDE_COLUMNS))
    return con


def outside_sources(path):
    with closing(_open_outside(path)) as con:
        try:
            for by, caption, url, text in con.execute("SELECT creator, caption, url, transcript FROM videos "
                                                      "WHERE length(trim(transcript)) > 0 ORDER BY rowid"):
                first = next((ln.strip() for ln in (caption or "").splitlines() if ln.strip()), "")
                yield {"title": first[:100] or "untitled", "by": by or "", "link": url or "", "text": text}
        except sqlite3.Error as e:
            raise LibraryError("The connected library could not be read (%s)." % e)


def connected():
    """The outside library's path, or "" when none is connected."""
    path = home("settings.json")
    if not os.path.isfile(path):
        return ""
    data = read_json(path, "The library's settings file")
    path = str(data.get("connected") or "") if isinstance(data, dict) else ""
    return os.path.join(home(), path) if path else ""      # an absolute path stays as it is


def connect(path):
    """Remember where an outside library is. Returns how many sources in it have words."""
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(path):
        raise LibraryError("There is no library file at that place.")
    found = sum(1 for _ in outside_sources(path))
    if not found:
        raise LibraryError("That library has no sources with words in them, so it was not connected.")
    inside = path.startswith(home() + os.sep)        # kept relative, so it still works on another computer
    write_json(home("settings.json"), {"connected": os.path.relpath(path, home()) if inside else path})
    return found


def disconnect():
    write_json(home("settings.json"), {"connected": ""})


# ----------------------------------------------------------------------------- searching
def sources(by=""):
    """Every source, own shelf first. `by` keeps only those whose author's name contains it."""
    path = connected()
    for source in own_sources():
        if by.casefold() in source["by"].casefold():
            yield source
    for source in outside_sources(path) if path else ():
        if by.casefold() in source["by"].casefold():
            yield source


def _passages(text):
    words = text.split()
    for start in range(0, max(len(words) - WINDOW + STEP, 1), STEP):
        yield " ".join(words[start:start + WINDOW])


def build_index(by=""):
    """Every passage, in memory. About two seconds for a thousand long sources."""
    # shortcut: finds words, not meanings, so "too slow" misses "drags"; a small local meaning model is the
    # upgrade, once people report searches that should have found something.
    con = sqlite3.connect(":memory:")
    con.execute("CREATE VIRTUAL TABLE passages USING fts5(title, author UNINDEXED, link UNINDEXED, source UNINDEXED, "
                "body, tokenize='porter unicode61')")
    found = 0
    for found, s in enumerate(sources(by), 1):
        con.executemany("INSERT INTO passages VALUES (?,?,?,?,?)",
                        ((s["title"], s["by"], s["link"], found, p) for p in _passages(s["text"])))
    if by and not found:
        con.close()
        raise LibraryError("Nothing in the library is by \"%s\"." % by)
    return con


def find(index, words, limit=6):
    """The best passages: those with every word first, then those with any of them."""
    terms = re.findall(r"\w+", words.lower())
    terms = ['"%s"' % t for t in terms if t not in _SMALL_WORDS] or ['"%s"' % t for t in terms]
    if not terms:
        raise LibraryError("Say what to look for, in a word or two.")
    hits, seen, per_source = [], set(), {}
    for joiner in (" AND ", " OR "):
        for title, by, link, source, body in index.execute(
                "SELECT title, author, link, source, body FROM passages WHERE passages MATCH ? "
                "ORDER BY bm25(passages, 4.0, 0, 0, 0, 1.0)", (joiner.join(terms),)):
            if len(hits) == limit:
                return hits
            if body in seen or per_source.get(source, 0) >= PER_SOURCE:
                continue
            seen.add(body)
            per_source[source] = per_source.get(source, 0) + 1
            hits.append({"title": title, "by": by, "link": link, "text": body})
    return hits


def search(words, limit=6, by=""):
    with closing(build_index(by)) as index:
        return find(index, words, limit)


def credit(passage):
    return ", ".join(x for x in ("\"%s\"" % passage["title"], passage["by"], passage["link"]) if x)
