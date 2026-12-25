"""motion.py - the same free design as a short silent film, checked before it is kept.

A slide of a free design that names its length ("seconds": 6) is drawn twice from one page: a still
picture, and an MP4 of the page's own CSS animations (@keyframes). There is still no script in the page.

HOW IT IS FILMED
    Nothing plays. Every animation is stopped, moved to the exact time of each frame, and
    photographed; the frames go straight to ffmpeg. The same design therefore gives the same frames
    on every run, however busy the computer is. The LAST frame is the still picture, so the two can
    never disagree.

WHAT A FILM MUST PASS (each failure saves nothing, the still included)
    movement    something on the picture really changes
    words       every word is in its final place, whole, and no longer changing, for long enough to
                read all of them (hold_needed), and nothing slides over them or takes away the
                contrast behind them meanwhile. A word shown earlier and gone by the end is refused:
                the fact check reads the last frame, so it would never have been checked.
    flashing    no part of the picture flashes more than three times in one second
    the file    H.264, yuv420p, no sound, the exact size, length and frame rate, and it decodes

A BEAT (a see-through graphic laid over a talking clip; Renderer.beat in engine.py)
    The same filming, with the background left see-through and saved lossless with its transparency
    (qtrle in a .mov), 1.5 to 8 seconds (a board up to 60), words still for at least 1 second. Every
    visible word stays inside the stage on every frame and has something solid behind it (the footage
    is unknown, so nothing else can be measured). A "screen" beat fills the whole frame. A board
    (boards.py) fills in row by row, so its words are held to read_by instead of all together.
"""
from __future__ import annotations

import base64
import io
import os
import re
import subprocess
import tempfile

from smf.studio.render import checks

FPS = 30
MIN_SECONDS, MAX_SECONDS = 3, 15
HOLD_LEAST = 2.0            # seconds the finished words stay still, at the very least
BEAT_SIZE = (1080, 1920)
BEAT_MIN, BEAT_MAX, BOARD_MAX = 1.5, 8, 60
BEAT_HOLD_LEAST = 1.0       # the voice is saying the words too
LAYOUTS = ("screen", "split", "over", "rect")
SPOKEN_MIN = 1.0            # a "spoken" beat, one picture of a clip that is edited from end to end, may be this short:
SPOKEN_HOLD = 0.3           # its words are heard while they are read, so they need less rest after the last one
SPOKEN_WORDS = 5.0          # and are taken in faster
AT_ONCE = 0.3               # words on screen by this second are there "at once"
STAGE_NAMES = ("stage-left", "stage-top", "stage-right", "stage-bottom")
WORDS_A_SECOND = 3.0        # an unhurried reader, glancing at a phone
HOLD_CHECK_EVERY = 0.5      # shortcut: what is behind the words is measured twice a second, not on every frame
STILL_ENOUGH = 1.5          # pixels a word may differ from its final place and still count as settled
BLANK = 0.1                 # of a line's height that is empty above and below its letters in any font
INK_LEFT = 0.6              # of a word's final ink that must show the whole time it is being read
GRID = 24                   # pixels: frames are compared as squares this size
MOVED = 12                  # of 255: a square changed by more than this has moved
LEAST_MOVED = 0.005         # of the picture that must change at some point
FLASH_STEP = 0.10           # how big a swing in brightness counts towards a flash (the web accessibility rule)
FLASHES_ALLOWED = 3         # in any one second
FLASH_AREA = 0.03           # of the picture: about the smallest area that rule applies to
STRIP_FRAMES = 6

# Goes last in a filmed page's styling, so nothing ever plays. Stopping movements that had already
# begun is not enough: now and then the browser went on drawing one of them where it had been.
PAUSED_CSS = "*,*::before,*::after{animation-play-state:paused !important}"

# Finds every movement in the page. Returns how many there are.
START_SCRIPT = """
() => { window.smfMoves = document.getAnimations();
  window.smfChanges = window.smfMoves.map(a => [a.effect.target, a.effect.pseudoElement, [...new Set(
    a.effect.getKeyframes().flatMap(Object.keys))].filter(k => !['offset', 'computedOffset', 'easing', 'composite'].includes(k))]);
  return window.smfMoves.length; }
"""

# Moves everything to one moment. Returns `strays`, how many animations began by themselves on the
# way (one started by another: those have no exact time, so a film with any is refused), and `now`,
# every value the animations set: while it stays the same so does the picture, and it is not taken again.
SEEK_SCRIPT = """
(ms) => { window.smfMoves.forEach(a => { a.currentTime = ms; });
  const now = window.smfChanges.map(([el, pseudo, names]) => { const cs = getComputedStyle(el, pseudo);
    return names.map(n => n.startsWith('--') ? cs.getPropertyValue(n) : cs[n]).join('|'); }).join('/');
  return {now, strays: document.getAnimations().filter(a => !window.smfMoves.includes(a)).length}; }
"""

# Sets CSS values on the page: a beat's stage and cue times.
VALUES_SCRIPT = "(v) => { for (const k in v) document.documentElement.style.setProperty('--' + k, v[k]); }"

# Where every run of words is and how it is drawn, at this moment.
WORDS_SCRIPT = r"""
() => { const out = [], walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    const words = node.nodeValue.replace(/\s+/g, ' ').trim();
    if (!words) continue;
    const range = document.createRange(); range.selectNodeContents(node);
    const rects = [...range.getClientRects()].filter(r => r.width > 0 && r.height > 0);
    const own = getComputedStyle(node.parentElement);
    let opacity = 1, how = own.color + own.webkitTextFillColor;
    for (let e = node.parentElement; e; e = e.parentElement) {
      const cs = getComputedStyle(e);
      opacity *= parseFloat(cs.opacity);
      how += [cs.filter, cs.clipPath, cs.maskSize, cs.maskPosition].join();
    }
    out.push({words, opacity, how, seen: rects.length > 0 && own.visibility === 'visible' && opacity >= 0.02,
              rects: rects.map(r => [r.left, r.top, r.right, r.bottom])});
  }
  return out; }
"""


def hold_needed(texts, least=HOLD_LEAST):
    """Seconds the finished words must stay still, from how many there are to read."""
    return max(least, sum(len(str(t).split()) for t in texts) / WORDS_A_SECOND)


def read_by(arrivals, least=BEAT_HOLD_LEAST, rate=WORDS_A_SECOND):
    """The second by which a board has been read. `arrivals` is [(seconds, words that arrive then)]."""
    # A row can be read from the moment it rests, while later ones are still to come, but nobody reads
    # two at once: each waits for the reader to finish those before it. With one arrival this is hold_needed.
    done = last = 0.0
    for at, words in sorted(arrivals):
        done, last = max(done, at) + words / rate, at
    return max(done, last + least)


def settled(now, final):
    """Whether every run of words is already where, and as, it is in the final frame."""
    for a, b in zip(now, final):
        if a["seen"] != b["seen"]:
            return False
        if not b["seen"]:
            continue
        if a["how"] != b["how"] or abs(a["opacity"] - b["opacity"]) > 0.02 or len(a["rects"]) != len(b["rects"]):
            return False
        if any(abs(x - y) > STILL_ENOUGH for r, q in zip(a["rects"], b["rects"]) for x, y in zip(r, q)):
            return False
    return True


# ----------------------------------------------------------------------------- a beat
def beat_problems(page_html, layout, stage, cues, seconds, board, spoken=False):
    """Why a beat cannot be filmed as asked, as plain sentences. Empty = fine."""
    out = []
    if layout not in LAYOUTS:
        out.append("a beat's layout is one of %s, not '%s'" % (", ".join(LAYOUTS), layout))
    least, most = SPOKEN_MIN if spoken else BEAT_MIN, BOARD_MAX if board else BEAT_MAX
    if not least <= seconds <= most:
        out.append("it lasts %g seconds, and it can last from %g to %g" % (seconds, least, most))
    left, top, right, bottom = stage
    if not (0 <= left < right <= BEAT_SIZE[0] and 0 <= top < bottom <= BEAT_SIZE[1]):
        out.append("the room left for words is not inside the picture")
    for name, at in cues.items():
        if not re.match(r"^[a-z][a-z0-9-]*$", name) or name in STAGE_NAMES:
            out.append("'%s' cannot be the name of a cue" % name)
        elif not 0 <= at <= seconds:
            out.append("the cue '%s' is at %g seconds, outside the beat" % (name, at))
    if re.search(r"animation[\w-]*\s*:[^;}]*!\s*important", page_html.replace(PAUSED_CSS, ""), re.I):
        out.append("an animation is marked !important, so it could not be stopped to be filmed. Leave that out")
    return out


def beat_page(page_html, layout):
    """The page with every movement stopped, and for "over" nothing painted behind it."""
    css = PAUSED_CSS
    if layout == "over":
        css += "\nhtml,body,.canvas{background:transparent !important}"
    style = "<style>%s</style>" % css
    head, end, tail = page_html.rpartition("</body>")
    return head + style + end + tail if end else page_html + style


def beat_values(stage, cues):
    out = {name: "%dpx" % round(v) for name, v in zip(STAGE_NAMES, stage)}
    out.update((name, "%.3fs" % at) for name, at in cues.items())
    return out


def outside(words, stage):
    """The first visible run of words that is not wholly inside the stage, or None."""
    left, top, right, bottom = stage
    for w in words:
        if w["seen"] and any(a < left - STILL_ENOUGH or b < top - STILL_ENOUGH - BLANK * (d - b) or c > right + STILL_ENOUGH
                             or d > bottom + STILL_ENOUGH + BLANK * (d - b) for a, b, c, d in w["rects"]):
            return w["words"]
    return None


# ----------------------------------------------------------------------------- the frames, measured
def _squares(png, under=None):
    """A frame as a small grid of colours, for comparing. `under` (0 to 255) is laid behind a
    see-through frame first."""
    import numpy as np
    from PIL import Image
    with Image.open(io.BytesIO(png)) as im:
        size = (max(1, im.width // GRID), max(1, im.height // GRID))
        if under is not None:
            im = Image.alpha_composite(Image.new("RGBA", im.size, (under, under, under, 255)), im.convert("RGBA"))
        return np.asarray(im.convert("RGB").resize(size, Image.BOX), dtype=np.float32)


def see_through(png):
    """Whether any pixel of a frame lets the footage show."""
    from PIL import Image
    with Image.open(io.BytesIO(png)) as im:
        return im.convert("RGBA").getchannel("A").getextrema()[0] < 255


def moved_share(frames, leave_out=()):
    """How much of the picture changes at some point, 0 to 1. `leave_out` are boxes in pixels (the
    words), so what is left is how much the DRAWING moves."""
    import numpy as np
    stack = np.stack(frames)
    changed = ((stack.max(axis=0) - stack.min(axis=0)).max(axis=2) > MOVED)
    for left, top, right, bottom in leave_out:
        changed[max(0, int(top // GRID)):int(bottom // GRID) + 1, max(0, int(left // GRID)):int(right // GRID) + 1] = False
    return float(changed.mean())


def _swings(values, step, counts):
    """For each frame, the squares where the value has just turned round and moved by `step` or more."""
    import numpy as np
    out = np.zeros(values.shape, dtype=bool)
    turned = values[0].copy()                       # the last high or low point of each square
    going = np.zeros(values[0].shape, dtype=np.int8)
    for i in range(1, len(values)):
        change = values[i] - turned
        along = (going == 0) | (np.sign(change) == going)
        far = (np.abs(change) >= step) & counts(values[i], turned)
        out[i] = far & (np.sign(change) != going)
        going = np.where(out[i], np.sign(change), going).astype(np.int8)
        turned = np.where(out[i] | (along & (going != 0)), values[i], turned)
    return out


def flash_share(frames, fps=FPS):
    """The largest share of the picture that flashes more than FLASHES_ALLOWED times inside any one
    second. A flash is two opposite swings, in brightness or in strong red."""
    import numpy as np
    stack = np.stack(frames)
    c = stack / 255.0
    linear = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    bright = linear @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    red = np.where(linear[..., 0] >= 0.8 * linear.sum(axis=3), linear[..., 0], 0.0)
    worst = 0.0
    for swings in (_swings(bright, FLASH_STEP, lambda a, b: np.minimum(a, b) < 0.80),
                   _swings(red, 0.25, lambda a, b: True)):
        run = np.cumsum(np.concatenate([np.zeros((1,) + swings.shape[1:], int), swings.astype(int)]), axis=0)
        for i in range(1, len(run)):
            worst = max(worst, float((run[i] - run[max(0, i - int(fps))] > 2 * FLASHES_ALLOWED).mean()))
    return worst


def _ink(shown_png, hidden_png, spots):
    """For each run of words, how much of its box is ink, from the picture with and without its letters."""
    from PIL import Image, ImageChops
    with Image.open(io.BytesIO(shown_png)) as a, Image.open(io.BytesIO(hidden_png)) as b:
        diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).convert("L").point(lambda v: 255 if v > 24 else 0)
    out = []
    for spot in spots:
        hit = area = 0
        for left, top, right, bottom in spot["rects"]:
            box = diff.crop((int(left), int(top), max(int(left) + 1, int(right)), max(int(top) + 1, int(bottom))))
            hit, area = hit + box.histogram()[255], area + box.width * box.height
        out.append(hit / float(area or 1))
    return out


# ----------------------------------------------------------------------------- the file
def encoder(alpha=False):
    """(ffmpeg, ffprobe), or a RuntimeError in plain words. Asked for before anything is drawn.
    `alpha` also asks that it can save see-through video."""
    from smf import media
    found = media.ensure_ffmpeg()
    if alpha:
        r = subprocess.run([found[0], "-hide_banner", "-h", "encoder=qtrle"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if "Encoder qtrle" not in r.stdout:
            raise RuntimeError("The video program on this computer cannot save see-through graphics, so none were "
                               "made. Clips still work without them; running setup again may repair it.")
    return found


class _Encoder(object):
    """ffmpeg, taking PNG frames one at a time."""

    def __init__(self, out_path, alpha=False):
        if alpha:                                       # lossless, transparency kept
            coding = ["-an", "-c:v", "qtrle", "-pix_fmt", "argb", "-r", str(FPS)]
        else:
            coding = ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-an", "-c:v", "libx264",
                      "-profile:v", "high", "-preset", "medium", "-crf", "17", "-r", str(FPS), "-colorspace", "bt709",
                      "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart"]
        self.log = tempfile.TemporaryFile()             # a file, so a talkative ffmpeg cannot block on a full pipe
        try:
            self.process = subprocess.Popen(
                [encoder()[0], "-y", "-v", "error", "-f", "image2pipe", "-c:v", "png", "-framerate", str(FPS), "-i", "-"]
                + coding + [str(out_path)],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=self.log)
        except BaseException:
            self.log.close()
            raise

    def add(self, png):
        self.process.stdin.write(png)

    def finish(self):
        """"" when the file was written, else what ffmpeg said."""
        try:
            self.process.stdin.close()
        except OSError:
            pass
        code = self.process.wait()
        self.log.seek(0)
        said = self.log.read().decode("utf-8", "replace").strip().splitlines()
        return "" if code == 0 else (said or ["it stopped"])[-1][:200]

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait()
        try:
            self.process.stdin.close()
        except OSError:
            pass
        self.log.close()


def file_problems(path, size, frames, alpha=False):
    """Why this file is not the film that was asked for, as plain sentences. Every frame is decoded."""
    import json
    try:
        r = subprocess.run([encoder()[1], "-v", "error", "-count_frames", "-show_streams", "-of", "json", str(path)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        streams = json.loads(r.stdout or "{}").get("streams") or []
    except (OSError, ValueError) as e:
        return ["the finished file could not be read back (%s)" % e]
    if r.returncode or r.stderr.strip():
        return ["the finished file is damaged (%s)" % (r.stderr.strip().splitlines() or ["it would not open"])[-1][:160]]
    if len(streams) != 1 or streams[0].get("codec_type") != "video":
        return ["the finished file should hold one silent video and nothing else"]
    s, out = streams[0], []
    for what, got, wanted in (("kind of video", s.get("codec_name"), "qtrle" if alpha else "h264"),
                              ("colour format", s.get("pix_fmt"), "argb" if alpha else "yuv420p"),
                              ("size", (s.get("width"), s.get("height")), (int(size[0]), int(size[1]))),
                              ("frame rate", s.get("avg_frame_rate"), "%d/1" % FPS),
                              ("number of frames", str(s.get("nb_read_frames")), str(frames)),
                              ("length", round(float(s.get("duration") or 0), 2), round(frames / float(FPS), 2))):
        if got != wanted:
            out.append("its %s is %s and should be %s" % (what, got, wanted))
    return out


# ----------------------------------------------------------------------------- filming one page
def camera(page, size, clear=False):
    """A function that photographs the page as it stands, as PNG bytes. The same pixels as an ordinary
    screenshot in half the time, because the PNG is packed quickly instead of tightly."""
    session = page.context.new_cdp_session(page)
    if clear:                                           # leave the unpainted parts see-through
        session.send("Emulation.setDefaultBackgroundColorOverride", {"color": {"r": 0, "g": 0, "b": 0, "a": 0}})
    clip = {"x": 0, "y": 0, "width": int(size[0]), "height": int(size[1]), "scale": 1}
    return lambda: base64.b64decode(session.send("Page.captureScreenshot", {
        "format": "png", "optimizeForSpeed": True, "clip": clip})["data"])


def last_moment(seconds):
    """The time of the last frame, in milliseconds: the still picture is the page at this moment."""
    return (int(round(seconds * FPS)) - 1) * 1000.0 / FPS


def film(page, out_path, size, seconds, seen, hide, show, beat=None):
    """Film a page whose final frame has already passed every check for a still. `seen` is what checks.CHECK_SCRIPT read from the final frame, `hide` and `show` hide the words and bring them back. Returns
    ({seconds, fps, words_still_for, drawing_moves, strip}, []) or (None, problems).
    `beat` ({layout, stage, ...}) films a see-through beat instead (see the top of this file)."""
    count, step = int(round(seconds * FPS)), 1000.0 / FPS
    take = camera(page, size, clear=bool(beat))
    unders = (0, 255) if beat else (None,)              # a see-through frame is judged over black and over white
    page.evaluate(SEEK_SCRIPT, last_moment(seconds))
    final = page.evaluate(WORDS_SCRIPT)
    needed = hold_needed(seen["texts"], BEAT_HOLD_LEAST if beat else HOLD_LEAST) if seen["spots"] else 0.0
    strayed, holes, spoken = None, False, bool(beat and beat.get("spoken"))
    board = spoken or bool(beat and beat.get("board"))  # its words arrive one after another, each read as it comes
    grids, strip, gone, png, before = [], [], [], None, None
    rests_from = [0] * len(final)                       # the frame from which each run of words is in place for good
    at_once = [False] * len(final)
    sample, wanted = {}, {int(round(i * (count - 1) / float(STRIP_FRAMES - 1))) for i in range(STRIP_FRAMES)}
    encoding = _Encoder(out_path, alpha=bool(beat))
    try:
        for i in range(count):
            moment = page.evaluate(SEEK_SCRIPT, i * step)
            if png is None or moment["now"] != before:
                before = moment["now"]
                if moment["strays"]:
                    return None, ["one movement sets off another by itself, so it has no exact time. Give every movement "
                                  "its own animation, with a delay"]
                words = page.evaluate(WORDS_SCRIPT)
                png = take()
                grids.append([_squares(png, under) for under in unders])
                if beat:
                    strayed = strayed or outside(words, beat["stage"])
                    holes = holes or (beat["layout"] == "screen" and see_through(png))
                gone += [a["words"] for a, b in zip(words, final) if a["seen"] and not b["seen"]]
            else:
                grids.append(grids[-1])
            for n, (a, b) in enumerate(zip(words, final)):      # an unchanged frame too: words not there yet are still not there
                if not settled([a], [b]):
                    rests_from[n] = i + 1
                at_once[n] = at_once[n] or (a["seen"] and a["opacity"] >= 0.9 and i <= AT_ONCE * FPS)
            encoding.add(png)
            if i in wanted:
                strip.append(png)
            if i % int(HOLD_CHECK_EVERY * FPS) == 0 or i == count - 1:
                sample[i] = (png, words)
        failed = encoding.finish()
    except OSError:                                     # ffmpeg stopped taking frames
        failed = encoding.finish() or "it stopped early"
    finally:
        encoding.close()
    if failed:
        return None, ["the video program could not write the file (%s)" % failed]

    held_from = max(rests_from, default=0)
    rests_from = [at for at, b in zip(rests_from, final) if b["seen"]]          # in step with seen["spots"]
    problems, held = [], (count - held_from) / float(FPS)
    read = read_by([(at / float(FPS), len(b["words"].split())) for at, b in
                    zip(rests_from, [b for b in final if b["seen"]])],
                   *((SPOKEN_HOLD, SPOKEN_WORDS) if spoken else ())) if board else 0.0
    stacks, noun = list(zip(*grids)), "beat" if beat else "film"
    if strayed:
        problems.append('these words leave the room kept for them, where a face, the captions or an app\'s buttons '
                        'are: "%s"' % checks._short(strayed))
    if holes:
        problems.append("a full-screen beat has to fill the whole frame, and parts of this one are see-through")
    if gone:
        problems.append('these words are gone before the end: "%s". Every word has to be on the last frame, which is the '
                        'one that is checked' % checks._short(gone[0]))
    elif read > count / float(FPS) + 0.001:
        problems.append("the %s gone before %s can be read: that takes until %.1f seconds, and it lasts %.1f. Let %s arrive "
                        "sooner, or end the %s on later words"
                        % (("picture is", "its words", read, count / float(FPS), "them", "picture") if spoken else
                           ("board is", "its rows", read, count / float(FPS), "the rows", "board")))
    elif held < needed and not board:
        problems.append("the words hold still for only %.1f seconds at the end, and they take about %.1f to read. Let them "
                        "arrive sooner, or make the %s longer" % (held, needed, noun))
    elif seen["spots"]:
        hide()
        whole = None
        for i in sorted(sample, reverse=True):              # the final frame first
            ready = [i >= (at if board else held_from) for at in rests_from]
            if not any(ready) and not beat:
                break
            page.evaluate(SEEK_SCRIPT, i * step)
            behind = take()
            shown, words = sample[i]
            if beat:                                        # also words already resting before the others arrive
                resting = seen["spots"] if i >= held_from else [
                    {"text": a["words"], "rects": a["rects"]} for a, b in zip(words, final)
                    if a["seen"] and settled([a], [b])]
                bare = checks.see_through_problems(resting, behind)
                if bare:
                    problems.append('at %.1f seconds the footage shows through behind these words: "%s". Put a solid '
                                    'panel behind them' % (i / float(FPS), checks._short(bare[0]["text"])))
                    break
            if not any(ready):
                continue
            ink = _ink(shown, behind, seen["spots"])
            whole = whole or ink
            covered = [s["text"] for s, now, best, there in zip(seen["spots"], ink, whole, ready)
                       if there and (best < 0.03 or now < best * INK_LEFT)]
            faint = checks.contrast_problems([s for s, there in zip(seen["spots"], ready) if there], behind, size)
            if covered or faint:
                problems.append('at %.1f seconds something %s these words: "%s"'
                                % (i / float(FPS), "covers" if covered else "behind them makes it hard to read",
                                   checks._short(covered[0] if covered else faint[0]["text"])))
                break
        show()
    if max(moved_share(s) for s in stacks) < LEAST_MOVED:
        problems.append("almost nothing moves. " + ("Make the picture change as the words are said" if beat else
                        "If the idea does not need movement, leave out 'seconds' and keep the still"))
    if max(flash_share(s) for s in stacks) > FLASH_AREA:
        problems.append("part of the picture flashes more than %d times in a second, which can make people ill. Slow it "
                        "down or make it gentler" % FLASHES_ALLOWED)
    if not problems:
        problems = file_problems(out_path, size, count, alpha=bool(beat))
    if problems:
        return None, problems
    boxes = [r for s in seen["spots"] for r in s["rects"]]
    return {"seconds": count / float(FPS), "fps": FPS, "words_still_for": round(held, 1),
            "drawing_moves": round(max(moved_share(s, boxes) for s in stacks), 3), "words_at": boxes,
            "strip": strip,
            "at_once": [b["words"] for now, b in zip(at_once, final) if now and b["seen"]]}, []


def notes(label, info, size):
    """What the person should be told about a film that passed. Advice, never a refusal."""
    out = []
    if info["drawing_moves"] < 0.02:
        out.append("%s: apart from the words, hardly anything moves. Movement should show the idea happening (the cold "
                   "creeping up, the dough slowing down), not only bring the words in." % label)
    from smf.studio.render.layout import geometry
    if tuple(size) == (1080, 1920):
        g = geometry(size)
        if any(top < g["pad_top"] - 40 or bottom > size[1] - g["pad_bottom"] or right > size[0] - g["pad_right"] + 40
               for _left, top, right, bottom in info["words_at"]):
            out.append("%s: some words sit where TikTok, Reels and Shorts draw their own buttons and caption. Keep them "
                       "between %d and %d pixels from the top, and clear of the right edge."
                       % (label, g["pad_top"], size[1] - g["pad_bottom"]))
    return out
