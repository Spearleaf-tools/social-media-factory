"""common.py - the small pieces every clip tool shares.

  * where a recording's files live inside a brand folder
  * reading the one canonical transcript, whatever made it
  * timestamps in and out of text
  * word matching that survives punctuation, stutters and the way numbers get transcribed
  * running the bundled video programs without ever pasting a path into a command string

Times are always seconds as floats. Two clocks exist and they are never mixed silently:
TRANSCRIPT time (what the transcript says) and VIDEO time (the file being cut). They are related
by one number per recording:  video_time = transcript_time + offset.  It is zero when the clips
are cut from the same file that was transcribed, which is the normal case.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import tempfile
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

from smf.studio.files import as_brand          # noqa: F401  (re-exported: every tool starts with it)
from smf.brands import replace_patiently

TRANSCRIPT_FILE = "transcript.json"
CLIPPED_BEFORE = "clipped-before.txt"         # in a recording's folder: its clips were made in an earlier system
READABLE_FILE = "transcript-timestamped.txt"
ON_CAMERA_FILE = "transcript-on-camera.txt"
PLAIN_FILE = "transcript.txt"
CUT_LIST_FILE = "cut-list.md"

# A pause this long between two words of the same voice starts a new turn.
TURN_GAP = 0.75


class VideoError(Exception):
    """A problem in the clip tools, worded for the person, not the programmer."""


# ----------------------------------------------------------------------------- where things live
def safe_name(name, what="recording"):
    """A folder name that stays inside the brand folder. Spaces, apostrophes and accents are fine;
    slashes, '..' and hidden names are not."""
    if not isinstance(name, str) or not name.strip():
        raise VideoError("No %s was named. Say which %s this is for." % (what, what))
    name = name.strip()
    if name in (".", "..") or name.startswith(".") or re.search(r"[\\/:\0]", name):
        raise VideoError("'%s' cannot be used as a %s name. Use a plain folder name, for example "
                         "'2026-09-12 shop interview'." % (name, what))
    return name


def recording_dir(brand, recording):
    return brand.path("Inputs", "Recordings", safe_name(recording))


def transcriptions_dir(brand, recording):
    return os.path.join(recording_dir(brand, recording), "Transcriptions")


def output_dir(brand, recording, *parts):
    return brand.path("Output", "video", safe_name(recording), *parts)


def list_recordings(brand):
    root = brand.path("Inputs", "Recordings")
    if not os.path.isdir(root):
        return []
    return sorted(n for n in os.listdir(root)
                  if not n.startswith(".") and os.path.isdir(os.path.join(root, n)))


def locate(brand, path):
    """How a file's location is written into a report. Inside the brand folder: relative, with
    forward slashes, so the folder can move. Outside it: the full path, exactly as found.
    (Locations are recorded, never linked: links do not survive a zip file or a Windows checkout.)"""
    full = os.path.abspath(path)
    home = os.path.abspath(brand.home)
    if full == home or full.startswith(home + os.sep):
        return os.path.relpath(full, home).replace(os.sep, "/")
    return full


def resolve(brand, recording, written):
    """Turn a location written in a report or a cut list back into a real file, or None.
    Tried in order: as written (if absolute), inside the recording folder, inside the brand folder.
    A file in another brand's folder is refused in words, however it was named."""
    if not isinstance(written, str) or not written.strip():
        return None
    written = written.strip().strip('"').strip("'")
    candidates = []
    if os.path.isabs(written):
        candidates.append(written)
    else:
        parts = [p for p in re.split(r"[\\/]+", written) if p not in ("", ".")]
        if any(p == ".." for p in parts):
            return None
        candidates.append(os.path.join(recording_dir(brand, recording), *parts))
        candidates.append(brand.path(*parts))
    for c in candidates:
        if os.path.isfile(c):
            return own_or_outside(brand, c)
    return None


def own_or_outside(brand, path):
    """The same path, or a refusal when it leads into ANOTHER brand's folder. A file from anywhere else on the computer
    is the person's to bring in."""
    from smf.research.store import another_brands
    other = another_brands(brand, path)
    if other:
        raise VideoError("'%s' is in the folder of another brand (%s), so it cannot be used for %s. Nothing was changed."
                         % (os.path.basename(path), other, brand.name))
    return path


def slug(text, limit=48):
    """A file-name-safe version of a title. Accents are folded; anything else odd is dropped."""
    folded = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")
    return s[:limit].strip("-")


# ----------------------------------------------------------------------------- files
def write_text_atomic(path, text):
    """The old file stays whole until the new one is complete."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=os.path.dirname(path))
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    replace_patiently(tmp, path)


def write_json_atomic(path, data, compact=False):
    if compact:
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    else:
        text = json.dumps(data, ensure_ascii=False, indent=2)
    write_text_atomic(path, text + "\n")


def read_json(path, what):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except OSError:
        raise VideoError("%s could not be found." % what)
    except ValueError:
        raise VideoError("%s is damaged and cannot be read. Nothing was changed. "
                         "Ask your AI assistant to look at it before going on." % what)


# ----------------------------------------------------------------------------- timestamps
def parse_ts(value):
    """'MM:SS', 'MM:SS.s', 'H:MM:SS.s' or plain seconds -> float seconds."""
    if isinstance(value, bool):
        raise VideoError("'%s' is not a time." % value)
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", ".")
    parts = text.split(":")
    if not text or not 1 <= len(parts) <= 3:
        raise VideoError("'%s' is not a time. Write it like 02:14 or 1:02:14.5." % value)
    total = 0.0
    try:
        for p in parts:
            total = total * 60 + float(p)
    except ValueError:
        raise VideoError("'%s' is not a time. Write it like 02:14 or 1:02:14.5." % value)
    return total


def fmt_ts(seconds, decimals=1):
    seconds = max(0.0, float(seconds))
    scale = 10 ** decimals
    whole = int(round(seconds * scale))
    secs_total, frac = divmod(whole, scale)
    h, rem = divmod(secs_total, 3600)
    m, s = divmod(rem, 60)
    tail = (".%0*d" % (decimals, frac)) if decimals else ""
    if h:
        return "%d:%02d:%02d%s" % (h, m, s, tail)
    return "%02d:%02d%s" % (m, s, tail)


def minutes_words(seconds):
    seconds = max(0.0, float(seconds))
    if seconds < 90:
        return "%d seconds" % round(seconds)
    if seconds < 3600:
        return "%d minutes" % round(seconds / 60.0)
    h, rem = divmod(int(round(seconds / 60.0)), 60)
    return "%d hour%s %d minutes" % (h, "" if h == 1 else "s", rem)


# ----------------------------------------------------------------------------- word matching
_NUMBER_WORDS = frozenset("""zero one two three four five six seven eight nine ten eleven twelve thirteen
fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety
hundred thousand million billion half quarter dozen""".split())


def norm_token(token):
    """Lowercase, letters, digits and apostrophes only; a possessive 's is dropped so
    "baker's" and "bakers" still line up. Curly apostrophes are straightened first."""
    t = (token or "").lower().replace("\u2019", "'")
    t = "".join(c for c in unicodedata.normalize("NFKC", t) if c.isalnum() or c == "'")
    t = t.strip("'")
    return t[:-2] if t.endswith("'s") else t


def is_number_token(token):
    """Spoken numbers come back from a speech model in unpredictable shapes ('twenty grams',
    '20g', '20 grams'), so they are never used to decide whether two passages match."""
    return token in _NUMBER_WORDS or any(c.isdigit() for c in token)


def tokens_of(text, keep_numbers=False):
    """Normalised tokens of a phrase. [Bracketed corrections] are the editor's notes, not speech."""
    text = re.sub(r"\[[^\]]*\]", " ", text or "")
    out = []
    for raw in re.split(r"[\s\u2014\u2013-]+", text):
        t = norm_token(raw)
        if t and (keep_numbers or not is_number_token(t)):
            out.append(t)
    return out


def stream_of(texts, keep_numbers=False):
    """[(index, token), ...] for a list of written words. One written word can hold several
    tokens ("gluten-free"), and a quoted phrase is split by the same rule, so the two line up."""
    out = []
    for i, text in enumerate(texts):
        for tok in tokens_of(text, keep_numbers=keep_numbers):
            out.append((i, tok))
    return out


def lcs(a, b):
    """Length of the longest common subsequence: tolerant of a dropped or extra word either side."""
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b):
            cur.append(max(prev[j] + 1 if x == y else 0, prev[j + 1], cur[-1]))
        prev = cur
    return prev[-1]


# ----------------------------------------------------------------------------- the transcript
class Transcript(object):
    """The one canonical transcript of a recording.

    words     [{"word", "start", "end", "speaker"}]   empty when the transcript came from subtitles
    segments  [{"start", "end", "text", "speaker"}]   sentence-sized, always present
    """

    def __init__(self, data, path=""):
        if not isinstance(data, dict):
            raise VideoError("The transcript file does not look like a transcript.")
        self.path = path
        self.source = data.get("source") if isinstance(data.get("source"), dict) else {}
        self.language = data.get("language") or ""
        self.words = []
        for w in data.get("words") or []:
            try:
                word = {"word": str(w["word"]).strip(), "start": float(w["start"]), "end": float(w["end"]),
                        "speaker": (w.get("speaker") or "")}
            except (KeyError, TypeError, ValueError):
                continue                      # one malformed entry is skipped, not fatal
            if word["word"]:
                self.words.append(word)
        self.words.sort(key=lambda w: w["start"])
        self.segments = []
        for s in data.get("segments") or []:
            try:
                seg = {"start": float(s["start"]), "end": float(s["end"]),
                       "text": str(s.get("text", "")).strip(), "speaker": (s.get("speaker") or "")}
            except (KeyError, TypeError, ValueError):
                continue
            if seg["text"]:
                self.segments.append(seg)
        if not self.segments and not self.words:
            raise VideoError("The transcript is empty: no words and no sentences were found in it.")
        if not self.segments:
            self.segments = sentences_from_words(self.words)
        last = max([w["end"] for w in self.words] + [s["end"] for s in self.segments])
        self.duration = float(data.get("duration") or last)

    @property
    def word_level(self):
        return bool(self.words)

    @property
    def speakers(self):
        pool = self.words if self.words else self.segments
        return sorted({x["speaker"] for x in pool if x["speaker"]})

    @property
    def labelled(self):
        return bool(self.speakers)

    def turns(self):
        """Stretches of one voice. From words when there are words, otherwise from the sentences."""
        if not self.words:
            return [dict(s) for s in self.segments]
        return turns_from_words(self.words)

    @classmethod
    def load(cls, brand, recording):
        path = os.path.join(transcriptions_dir(brand, recording), TRANSCRIPT_FILE)
        if not os.path.isfile(path):
            raise VideoError("'%s' has no transcript yet. Transcribe the recording first "
                             "(it needs an ElevenLabs key), or bring in a subtitle file the editor made."
                             % recording)
        return cls(read_json(path, "The transcript for '%s'" % recording), path)


def turns_from_words(words, max_gap=TURN_GAP):
    turns = []
    for w in words:
        if turns and w["speaker"] == turns[-1]["speaker"] and w["start"] - turns[-1]["end"] <= max_gap:
            turns[-1]["end"] = w["end"]
            turns[-1]["_toks"].append(w["word"])
        else:
            turns.append({"start": w["start"], "end": w["end"], "speaker": w["speaker"], "_toks": [w["word"]]})
    for t in turns:
        t["text"] = " ".join(t.pop("_toks"))
    return turns


def sentences_from_words(words, max_gap=TURN_GAP, max_words=60):
    """Sentence-sized pieces: a new one starts when the voice changes, after a real pause, after
    sentence punctuation, or when a run-on has gone on long enough."""
    out, cur = [], None
    for w in words:
        new = (cur is None or w["speaker"] != cur["speaker"] or w["start"] - cur["end"] > max_gap
               or cur["_closed"] or len(cur["_toks"]) >= max_words)
        if new:
            if cur:
                out.append(cur)
            cur = {"start": w["start"], "end": w["end"], "speaker": w["speaker"], "_toks": [], "_closed": False}
        cur["end"] = w["end"]
        cur["_toks"].append(w["word"])
        cur["_closed"] = w["word"][-1:] in ".?!"
    if cur:
        out.append(cur)
    for s in out:
        s["text"] = " ".join(s.pop("_toks"))
        s.pop("_closed")
    return out


def words_in_clip(pieces, words, offset=0.0):
    """The transcript's words as they fall inside a finished clip, timed from the clip's start.

    `pieces` are the [start, end] ranges (VIDEO time) that were joined to make the clip, in order.
    This is how a later step (captions, for one) gets clip-accurate word times without listening
    to the clip again: the recording was transcribed once, by the good transcriber, and everything
    after that is arithmetic. A word counts when its middle falls inside a piece."""
    out, elapsed = [], 0.0
    for start, end in pieces:
        for w in words:
            mid = (w["start"] + w["end"]) / 2.0 + offset
            if start <= mid < end:
                out.append({"word": w["word"], "speaker": w.get("speaker", ""),
                            "start": round(max(w["start"] + offset, start) - start + elapsed, 3),
                            "end": round(min(w["end"] + offset, end) - start + elapsed, 3)})
        elapsed += end - start
    return out


# ----------------------------------------------------------------------------- the video programs
_programs = {}


def programs():
    """(ffmpeg, ffprobe) from the Factory's own copies. A plain message if they are not installed."""
    if not _programs:
        from smf import media
        try:
            ff, fp = media.ensure_ffmpeg()
        except RuntimeError as e:
            raise VideoError(str(e))
        _programs["ffmpeg"], _programs["ffprobe"] = ff, fp
    return _programs["ffmpeg"], _programs["ffprobe"]


def run(cmd, what, binary=False):
    """Run one of the video programs. `cmd` is always a list: paths are handed over as separate
    arguments and never pasted into a string, so spaces, apostrophes and accents need no quoting."""
    kwargs = {"capture_output": True}
    if not binary:
        kwargs.update({"text": True, "encoding": "utf-8", "errors": "replace"})
    try:
        r = subprocess.run(cmd, **kwargs)
    except OSError as e:
        raise VideoError("Could not %s: the video program would not start (%s)." % (what, e))
    if r.returncode != 0:
        err = r.stderr if isinstance(r.stderr, str) else r.stderr.decode("utf-8", "replace")
        last = [ln for ln in err.strip().splitlines() if ln.strip()][-2:]
        raise VideoError("Could not %s. The video program said: %s" % (what, " / ".join(last) or "nothing"))
    return r


# How many videos to save, and how many clips to listen to, at the same time. One video program does not keep a computer with many
# cores busy, but each one holds pictures in memory, so a small computer still does one at a time.
CORES = os.cpu_count() or 2
SAVING_AT_ONCE = max(1, min(3, CORES // 3))
LISTENING_AT_ONCE = max(1, min(4, CORES // 2))


def one_by_one(work, items, at_once):
    """Each work(item), in the order of `items`, as soon as it and the ones before it are done; a few run at a time. The first one
    that fails is raised, and what has not begun by then is left."""
    items = list(items)
    if at_once < 2 or len(items) < 2:
        yield from map(work, items)
        return
    broken = []

    def begin(item):                                        # they begin in order, so whatever is skipped comes after the one that failed
        if broken:
            return None
        try:
            return work(item)
        except BaseException:
            broken.append(True)
            raise

    with ThreadPoolExecutor(at_once) as pool:
        jobs = [pool.submit(begin, item) for item in items]
        try:
            for job in jobs:
                yield job.result()
        finally:
            broken.append(True)


def several(work, items, at_once):
    return list(one_by_one(work, items, at_once))


_measured = {}


def probe_duration(path):
    _ff, fp = programs()
    what = "measure '%s'" % os.path.basename(path)
    r = run([fp, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path], what)
    try:
        return float(r.stdout.strip())
    except ValueError:
        pass
    # A recording made in a web browser does not say how long it is. Then it is as long as its last picture or sound.
    stamp = (os.path.abspath(path), file_stamp(path))
    if stamp not in _measured:
        r = run([fp, "-v", "error", "-show_entries", "packet=pts_time,duration_time", "-of", "csv=p=0", path], what)
        ends = [0.0]
        for line in r.stdout.splitlines():
            try:
                ends.append(sum(float(n) for n in line.strip().strip(",").split(",") if n != "N/A"))
            except ValueError:
                continue
        _measured[stamp] = max(ends)
    if _measured[stamp] < 0.1:                                      # one picture, or nothing that plays
        raise VideoError("'%s' does not look like a video or audio file." % os.path.basename(path))
    return _measured[stamp]


def has_audio(path):
    _ff, fp = programs()
    r = run([fp, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", path],
            "look inside '%s'" % os.path.basename(path))
    return bool(r.stdout.strip())


def probe_shape(path):
    """{"orientation": vertical|horizontal|square|unknown, "width", "height"} as the video is SHOWN.

    Phones very often store a sideways frame plus a 'rotate me' flag. Comparing the stored width
    and height would call every upright phone video horizontal, so the flag is applied first."""
    _ff, fp = programs()
    r = run([fp, "-v", "error", "-select_streams", "V:0", "-show_entries",      # V: a picture on a podcast's cover is no video
             "stream=width,height:stream_side_data=rotation", "-of", "default=noprint_wrappers=1", path],
            "look inside '%s'" % os.path.basename(path))
    w = h = rot = 0
    for line in r.stdout.splitlines():
        k, _, v = line.partition("=")
        try:
            if k == "width":
                w = int(v)
            elif k == "height":
                h = int(v)
            elif k == "rotation":
                rot = int(float(v))
        except ValueError:
            pass
    if abs(rot) % 180 == 90:
        w, h = h, w
    if not w or not h:
        return {"orientation": "unknown", "width": w, "height": h}
    return {"orientation": "vertical" if h > w else "horizontal" if w > h else "square", "width": w, "height": h}


# Camcorders store narrow pixels that a player widens, and a screen recording can be an odd number of pixels wide, which no
# app takes. Both are put right once, here.
SQUARE_PIXELS = "scale=trunc(iw*sar/2)*2:trunc(ih/2)*2,setsar=1"
# A sound track can begin later than its picture. The silence before it is kept, so every time measured in the sound is a
# time in the video.
SOUND_FROM_ZERO = "aresample=async=1:first_pts=0"
FPS_USED = (24000 / 1001.0, 24.0, 25.0, 30000 / 1001.0, 30.0, 50.0, 60000 / 1001.0, 60.0)


def probe_fps(path):
    """The rate to make a video at: the recording's own, exactly. Slow motion filmed at 120 or 240 is halved until every
    app takes it. A recording with uneven frames (screen and call recorders, some phones) has no rate of its own; its
    average says nothing about how smooth it is where it moves, so it gets 30, or 60 when even the average is higher.
    A slow one (slides, a time lapse) keeps its pictures and shows each a whole number of times, so a cut can still land
    within a frame of where it was asked for."""
    _ff, fp = programs()
    r = run([fp, "-v", "error", "-select_streams", "V:0", "-show_entries", "stream=avg_frame_rate,r_frame_rate",
             "-of", "default=noprint_wrappers=1", path], "read the frame rate")
    said = {}
    for line in r.stdout.splitlines():
        key, _, value = line.partition("=")
        num, _, den = value.partition("/")
        try:
            said[key] = float(num) / float(den or 1)
        except (ValueError, ZeroDivisionError):
            pass
    fps = said.get("avg_frame_rate", 0.0)
    if not 1.0 <= fps <= 240.0:
        return 30.0
    while fps > 60.5:
        fps /= 2.0
    near = min(FPS_USED, key=lambda f: abs(f - fps))
    if abs(near - fps) <= 0.004 * near:
        return near
    even = said.get("r_frame_rate", 0.0)
    if abs(even - fps) <= 0.01 * fps:
        return fps * max(1, math.ceil(23.9 / fps))
    return 60.0 if fps > 31.0 else 30.0


def to_ordinary_colour(path):
    """The filters, each ending in a comma, that turn HDR video (what recent iPhones film by default) into the ordinary
    colours every app and all text drawn later expect, or "" for ordinary video. 203 is how bright HDR puts plain white,
    so skin and cloth keep their place and only what is brighter than white is rolled off."""
    ff, fp = programs()
    kind = run([fp, "-v", "error", "-select_streams", "V:0", "-show_entries", "stream=color_transfer", "-of",
                "default=noprint_wrappers=1:nokey=1", path], "read the colours of the video").stdout.strip()
    if kind not in ("arib-std-b67", "smpte2084"):
        return ""
    if "filters" not in _programs:
        _programs["filters"] = run([ff, "-hide_banner", "-filters"], "ask the video program what it can do").stdout
    if " zscale " not in _programs["filters"]:                      # left as it is, as it always was
        return ""
    return ("zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=mobius:param=0.5:desat=0,"
            "zscale=t=bt709:m=bt709:r=tv,format=yuv420p,")


def fps_text(fps):
    """A frame rate as the video program takes it without rounding: 29.97 is really 30000/1001."""
    exact = Fraction(fps).limit_denominator(1001)
    return "%d/%d" % (exact.numerator, exact.denominator)


CHANGED_MEANWHILE = "it was changed while it was being checked. Check it again"


def decodes_cleanly(path):
    """Play the whole file to nowhere. A render that was interrupted can keep its name, a sensible
    size and a readable header while the pictures inside are broken; only a full decode shows it."""
    ff, _fp = programs()
    try:
        r = subprocess.run([ff, "-v", "error", "-i", path, "-f", "null", "-"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
    except OSError:
        return False
    return r.returncode == 0 and not r.stderr.strip()


def concat_line(path):
    """One line of a join list. The list format wraps the path in single quotes, so an apostrophe
    inside the path has to close the quote, add an escaped apostrophe, and open it again."""
    return "file '%s'\n" % os.path.abspath(path).replace(os.sep, "/").replace("'", "'\\''")


def join_parts(parts, out_path, what, sound=("-c:a", "copy")):
    """Join identically-encoded parts without re-encoding them. `sound` packs the sound once, over the whole length,
    for parts that hold it unpacked: packed sound comes in blocks, so every join of it adds a few hundredths."""
    ff, _fp = programs()
    fd, listing = tempfile.mkstemp(prefix=".join-", suffix=".txt", dir=os.path.dirname(out_path))
    working = os.path.splitext(out_path)[0] + ".working" + os.path.splitext(out_path)[1]
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            for p in parts:
                f.write(concat_line(p))
        run([ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", listing,
             "-c", "copy"] + list(sound) + ["-movflags", "+faststart", working], what)
        replace_patiently(working, out_path)                       # only a finished file ever gets the real name
    finally:
        for leftover in (listing, working):
            try:
                os.remove(leftover)
            except OSError:
                pass


# The end of a saved part's name says how its picture was packed. Parts are joined as they are, so parts packed in two ways must
# never meet in one clip: change how rough_cut.encode_part packs them, and change this.
PACKED = "-p2.mov"


def cut_mark(clip):
    """Changes whenever a rough cut is made differently: its stretches, or the footage they came from, and not when only the packing
    of its parts did. The rough cut writes it, and the fine cut keeps the one it was made from."""
    made = json.dumps([[s.get("cut"), s["part"].replace(PACKED, ".mov") if s.get("part") else s.get("part")]
                       for s in clip.get("segments") or []], sort_keys=True)
    return hashlib.sha1(made.encode("utf-8")).hexdigest()[:16]


def outrun(brand, recording, fine):
    """The ids of the fine cuts in this report whose rough cut was made again afterwards, from one camera or two. They
    show the old footage or the old cut, so nothing may be made from them."""
    path = output_dir(brand, recording, "rough", "rough-cut-report.json")
    if fine.get("made_with") or not os.path.isfile(path):
        return set()
    rough = read_json(path, "The rough-cut report for '%s'" % recording)
    if rough.get("made_with"):                      # two cameras: the fine cut works from one file and cannot follow
        return {c["id"] for c in fine.get("clips", [])}
    now, old = {c["id"]: c for c in rough.get("clips", []) if c.get("status") == "ok"}, set()
    for clip in fine.get("clips", []):
        cut = now.get(clip["id"])
        if not cut:
            continue
        if cut.get("mark"):
            newer = clip.get("rough_mark") != cut["mark"]
        else:                                       # both made before the marks: compare what those reports do say
            length = sum(float(s["cut"][1]) - float(s["cut"][0]) for s in cut.get("segments") or [])
            newer = rough.get("source") != fine.get("source") or abs(length - float(clip.get("rough_duration") or length)) > 0.02
        if newer:
            old.add(clip["id"])
    return old


def merge_report(path, report, partial):
    """When only some clips were re-made (`partial`), the clips that were left alone keep their
    entries from the last full report. Otherwise re-cutting one clip would make every other
    finished clip invisible to the steps that read this report."""
    if not partial or not os.path.isfile(path):
        return report
    try:
        old = read_json(path, "The earlier report")
    except VideoError:
        return report
    if old.get("source") != report.get("source") or old.get("offset") != report.get("offset"):
        return report
    fresh = {c["id"]: c for c in report["clips"]}
    kept = [fresh.pop(c["id"], c) for c in old.get("clips", [])]
    return dict(report, clips=kept + list(fresh.values()))       # a new dict: the run's own report is untouched


def file_stamp(path):
    """Changes whenever a file is replaced, even by one with the same name and length. Part of a saved part's
    name, so footage from the old file is never used for the new one."""
    seen = os.stat(path)
    return "%s|%d|%d" % (os.path.basename(path), seen.st_size, seen.st_mtime_ns)


def usable_part(path, want_seconds, tolerance=0.30):
    """Is this saved part complete? A run that was stopped half way leaves a short but perfectly
    well-formed file behind, and a cache that only asks 'does the file exist' would adopt it and
    quietly lose footage. So a saved part is trusted only if it is as long as it was meant to be."""
    try:
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            return False
        return abs(probe_duration(path) - want_seconds) <= tolerance
    except VideoError:
        return False

