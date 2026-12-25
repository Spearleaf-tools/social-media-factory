"""make.py - from an approved script to a finished video.

  voices     a voice for each role, kept in the brand's settings (video.answer_voices). A copy of a
             person's voice is only saved with that person's permission: who, when, and their words
  preview    draws the pictures and works out the cost. Nothing is sent and nothing is spent
  approve    a yes to exactly these words, pictures and voices. Any change needs a new yes
  speak      makes the lines that do not have a take yet, and finds where each word falls in them.
             Says the cost and stops, unless confirmed. What it may spend is written down BEFORE
             it is spent, and a batch never goes past its cap
  render     cuts the film with `montage`, burns in captions, measures the finished file
  hand_over  copies the finished video and its words to where the posting tools look

`montage` gives a film one voice. For two people, each role's lines are voiced as a plan of their
own in the same film folder, and the takes are then joined into one recording for the final plan.
"""
from __future__ import annotations

import datetime
import difflib
import hashlib
import json
import os
import re
import shutil
import tempfile

from smf import brands, keys, services
from smf.addons.answer_video import AnswerVideoError, script as S
from smf.brands import replace_patiently, write_text_atomic
from smf.posting import shorts
from smf.posting.ledger import Lock
from smf.studio import claims, grounding, render as pictures
from smf.studio.files import StudioError, read_json, relative, write_json
from smf.studio.lint import Rules
from smf.video import deliver as VD
from smf.video import montage, overlays, transcribe
from smf.video.common import VideoError, norm_token, probe_duration, probe_shape, programs, run
from smf.video.variants import disclaimer_in_pixels, grab_frame

ROLES = ("narrator", "asker", "answerer")
STATE_FILE = "_batch.json"
DEFAULT_CAP_USD = 2.0
FPS = 30
MIN_FILM_SHOT = montage.MIN_SHOT
VOICE_LUFS, FILM_LUFS, LUFS_ROOM = -16.0, -15.0, 2.0        # montage finishes a film at -15
SILENT_BELOW = -60.0
HEARD_ENOUGH = 0.75             # below this share of matching words, the take may have said something else
AI_LINE = "The voice in this video is made with AI."
AI_LINE_PAIR = "The voices in this video are made with AI. The person asking is not a real customer."
WORDLESS = re.compile(r"<[^>]*>")
_SPACE = re.compile(r"\s")


# ----------------------------------------------------------------------------- the batch's own record
def _state_path(brand, batch):
    return os.path.join(S.batch_dir(brand, batch), STATE_FILE)


def state(brand, batch):
    path = _state_path(brand, batch)
    data = read_json(path, "The record of the batch '%s'" % batch) if os.path.isfile(path) else {}
    if not isinstance(data, dict):
        raise AnswerVideoError("The record of the batch '%s' is damaged, so nothing was made or spent." % batch)
    for key, empty in (("cap_usd", DEFAULT_CAP_USD), ("spend", []), ("shown", {}), ("previewed", {}), ("approved", {}),
                       ("made", {}), ("films", {})):
        data.setdefault(key, empty)
    return data


def change(brand, batch, edit):
    """Read, change and save the batch's record with nobody else in between."""
    os.makedirs(S.batch_dir(brand, batch), exist_ok=True)
    with Lock(os.path.join(S.batch_dir(brand, batch), "_batch.lock")):
        data = state(brand, batch)
        out = edit(data)
        write_json(_state_path(brand, batch), data)
    return out


def film_of(batch, name):
    return "answer %s %s" % (batch.strip(), name.strip())


def film_for(brand, batch, name):
    """The name of this video's film folder. "winter" + "rye loaf" and "winter rye" + "loaf" read the same once
    joined, so names with a space in them carry a short mark. One an earlier version made keeps the plain name."""
    plain = film_of(batch, name)
    if not _SPACE.search(batch.strip() + name.strip()):
        return plain
    data = state(brand, batch)
    return data["films"].get(name) or (plain if name in data["shown"] else "%s %s" % (plain, _mark(batch, name)))


def _mark(batch, name):
    return hashlib.sha256(json.dumps([batch.strip(), name.strip()]).encode("utf-8")).hexdigest()[:6]


def _settle_film(brand, batch, name):
    """Before anything is drawn: a video from an earlier version that shares its folder with another one moves to a
    folder of its own. The voice takes go along, because they were paid for."""
    film = film_for(brand, batch, name)
    if film == film_of(batch, name) and _SPACE.search(batch.strip() + name.strip()) and _shared(brand, batch, name):
        film = "%s %s" % (film, _mark(batch, name))
        takes_before = os.path.join(montage.film_dir(brand, film_of(batch, name)), montage.VOICE_DIR)
        if os.path.isdir(takes_before):
            shutil.copytree(takes_before, os.path.join(montage.film_dir(brand, film), montage.VOICE_DIR), dirs_exist_ok=True)
    if film != film_of(batch, name):
        change(brand, batch, lambda d: d["films"].update({name: film}))


def _shared(brand, batch, name):
    """Another video, in any batch, also has its pictures in the folder with this plain name."""
    root = os.path.dirname(S.batch_dir(brand, batch))
    for other in os.listdir(root):
        if other.startswith(".") or not os.path.isfile(os.path.join(root, other, STATE_FILE)):
            continue
        try:
            data = state(brand, other)
        except (AnswerVideoError, StudioError):
            return True                                         # nobody can say, and moving away is always safe
        if any(film_of(other, n) == film_of(batch, name) and n not in data["films"] and (other, n) != (batch.strip(), name)
               for n in data["shown"]):
            return True
    return False


# ----------------------------------------------------------------------------- voices
def save_voice(brand, role, voice_id, model, kind, person="", permission="", date="", public_figure=None):
    if role not in ROLES:
        raise AnswerVideoError("A voice is for one of: %s." % ", ".join(ROLES))
    entry = {"elevenlabs": {"voice_id": (voice_id or "").strip(), "model": model}, "kind": kind}
    if kind == "copy":
        entry["permission"] = {"person": person.strip(), "words": permission.strip(), "date": date.strip(),
                               "public_figure": public_figure}
    wrong = voice_problem(entry)
    if wrong:
        raise AnswerVideoError("That voice was not saved. " + wrong)
    return brands.update(brand.id, {"video": {"answer_voices": {role: entry}}})


def voice_problem(entry):
    """Why this voice may not be used, or "" when it may."""
    eleven = (entry or {}).get("elevenlabs") or {}
    if not eleven.get("voice_id"):
        return "It has no ElevenLabs voice id."
    if eleven.get("model") not in _speech()["models"]:
        return "No price is known for the voice model '%s'. Use one of: %s." % (eleven.get("model"),
                                                                            ", ".join(sorted(_speech()["models"])))
    if entry.get("kind") == "library":
        return ""
    if entry.get("kind") != "copy":
        return "Say whether it is a voice from ElevenLabs' own library, or a copy of a real person's voice."
    given = entry.get("permission") or {}
    if given.get("public_figure") != "no":
        return "A copied voice is never a public figure's. Ask, and record the answer."
    if not (given.get("person") and given.get("words")):
        return "A copy of a voice needs that person's permission: their name and the words they gave it in."
    try:
        day = datetime.date.fromisoformat(given.get("date") or "")
    except ValueError:
        day = None
    if day is None or day > datetime.date.today():
        return "The permission needs the date it was given, like 2026-12-01."
    return ""


def voices_for(brand, script):
    saved = (brand.data.get("video") or {}).get("answer_voices") or {}
    out = {}
    for role in sorted({line["who"] for line in script["lines"]}):
        entry = saved.get(role)
        if not entry:
            raise AnswerVideoError("%s has no voice saved for the %s yet. The voices come from an ElevenLabs account, "
                                   "a paid service, and the cost is shown before anything is made. Set up ElevenLabs, "
                                   "pick a voice there, and save its id with answer-video voices." % (brand.name, role))
        wrong = voice_problem(entry)
        if wrong:
            raise AnswerVideoError("The voice saved for the %s can't be used. %s" % (role, wrong))
        out[role] = entry
    return out


# ----------------------------------------------------------------------------- cost
def _speech():
    return services.by_id("elevenlabs")["speech"]


def price_words():
    s = _speech()
    if services.is_stale(s):
        return "Prices were last checked on %s, so look here before saying yes: %s" % (services.checked_words(s), s["source"])
    return "Prices checked %s (%s)." % (services.checked_words(s), s["source"])


def _voice_plan(brand, script, role, entry):
    """The lines one role says, as a montage plan, with each line's number in the script."""
    numbers = [i for i, line in enumerate(script["lines"]) if line["who"] == role]
    own = montage.brand_voice(brand) or {}
    return {"title": script["title"], "voice": {"elevenlabs": entry["elevenlabs"]}, "say_as": own.get("say_as", {}),
            "sources": {}, "lines": [{"say": script["lines"][i]["say"].strip(), "shots": []} for i in numbers]}, numbers


def takes(brand, batch, name, script):
    """One row per line of the script: its take, its word times, and what is still to be paid for."""
    folder = os.path.join(montage.film_dir(brand, film_for(brand, batch, name)), montage.VOICE_DIR)
    rows = [None] * len(script["lines"])
    for role, entry in voices_for(brand, script).items():
        plan, numbers = _voice_plan(brand, script, role, entry)
        price = _speech()["models"][entry["elevenlabs"]["model"]]
        for k, i in enumerate(numbers):
            take = os.path.join(folder, montage.voice_key(plan, k) + ".mp3")
            words = take[:-4] + ".words.json"
            voiced, heard = os.path.isfile(take), os.path.isfile(words)
            characters = 0 if voiced else len(montage.spoken(plan, k))
            seconds = S.estimated_seconds(script)[i]
            rows[i] = {"role": role, "take": take, "words": words, "voiced": voiced, "heard": heard, "characters": characters,
                       "credits": characters * price["credits_per_character"],
                       "usd": characters / 1000.0 * price["usd_per_1000_characters"]
                       + (0 if heard else transcribe.estimate_cost(seconds))}
    return rows


def cost(rows):
    return {"lines": sum(not r["voiced"] for r in rows), "characters": sum(r["characters"] for r in rows),
            "credits": int(round(sum(r["credits"] for r in rows))), "usd": sum(r["usd"] for r in rows),
            "to_hear": sum(not r["heard"] for r in rows)}


def spent(data):
    return sum(float(row["usd"]) for row in data["spend"])


# ----------------------------------------------------------------------------- the words under the video
def words_under(brand, script):
    """What goes under the video: the title, the description, where the facts come from, and that the
    voice is made with AI. That last line is always there."""
    said = []
    for line in script["lines"]:
        for p in S.pointers(line.get("source")):
            if p.lower().startswith("fact:"):               # a proof item's source can be private
                shown = grounding.resolve_source_pointer(brand, p)["shown"]
                if shown and shown not in said:
                    said.append(shown)
    parts = [script["title"].strip(), script["description"].strip()]
    if said:
        parts.append("Sources: " + "; ".join(said))
    disclaimer = Rules.for_brand(brand).disclaimer if S.needs_disclaimer(brand, script) else ""
    parts += [disclaimer] if disclaimer else []
    parts.append(AI_LINE_PAIR if script["lines"][0]["who"] == "asker" else AI_LINE)
    return "\n\n".join(parts) + "\n"


# ----------------------------------------------------------------------------- the preview
def _overlays(brand, scratch, script, words, length, joins=()):
    """The captions, and the disclaimer when these words need one, drawn for a frame this size."""
    look = overlays.look_for(brand)
    hold = S.needs_disclaimer(brand, script)
    return overlays.compose(look, "fullbleed", scratch, disclaimer=Rules.for_brand(brand).disclaimer if hold else "",
                            need_disclaimer=hold, duration=length, joins=joins,
                            lines=overlays.caption_lines(words, fits=overlays.caption_fits(look)))


def _picture_area(brand, script):
    """(left, top, right, bottom) that no app button, caption or disclaimer ever covers."""
    with tempfile.TemporaryDirectory(prefix="answer-") as scratch:
        drawn = _overlays(brand, scratch, script, [{"word": "Sample", "start": 0.0, "end": 0.9, "piece": 0},
                                                   {"word": "words", "start": 0.9, "end": 1.8, "piece": 0}], 2.0)
    left, right = overlays.text_column()
    return left, overlays.design_box()[1], right, min(layer.y for layer in drawn.layers) - overlays.GAP


def picture_spec(brand, script, name):
    """Every picture of the script as one set of free designs, each kept inside the clear area."""
    left, top, right, bottom = _picture_area(brand, script)
    slides, wrong = [], []
    used = [p for p in script["pictures"] if any(line.get("picture") == p for line in script["lines"])]
    for key in used:
        p = script["pictures"][key]
        html, css, backdrop = (str(p.get(k) or "") for k in ("html", "css", "backdrop"))
        if WORDLESS.sub("", backdrop).strip():
            wrong.append("The picture '%s' has words in its backdrop, where captions can cover them." % key)
        if re.search(r"position\s*:\s*fixed", css + html, re.IGNORECASE):
            wrong.append("The picture '%s' uses a fixed position, which can leave the clear area." % key)
        slide = {"name": key, "html": "<div class=\"behind\">%s</div><div class=\"clear\">%s</div>" % (backdrop, html),
                 "css": css + "\n.behind{position:absolute;inset:0;overflow:hidden}\n.clear{position:absolute;overflow:hidden;"
                              "left:%dpx;top:%dpx;width:%dpx;height:%dpx}" % (left, top, right - left, bottom - top)}
        slide.update({k: p[k] for k in ("seconds", "source") if p.get(k)})
        slides.append(slide)
        if not html.strip():
            wrong.append("The picture '%s' is empty." % key)
    if wrong:
        raise AnswerVideoError("Nothing was drawn. Fix these pictures first.", wrong)
    spec = {"format": "free", "identity": brand.identities[0], "size": "story", "name": name, "slides": slides}
    if script.get("plan"):
        spec["plan"] = script["plan"]
    return used, spec


def _sha(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for piece in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(piece)
    return digest.hexdigest()


def _checked(brand, script, name):
    errors, warnings = S.check(brand, script)
    if errors:
        raise AnswerVideoError("The script '%s' has %d thing%s to fix first."
                               % (name, len(errors), "" if len(errors) == 1 else "s"), errors)
    return warnings


def preview(brand, batch, name):
    """Draw the pictures and lay everything out to be read. Nothing is sent and nothing is spent."""
    script = S.load(brand, batch, name)
    warnings = _checked(brand, script, name)
    _settle_film(brand, batch, name)
    rows = takes(brand, batch, name, script)                    # and that every voice may be used
    used, spec = picture_spec(brand, script, name)
    folder = os.path.join(montage.film_dir(brand, film_for(brand, batch, name)), "pictures")
    _files, report = pictures.render_with_report(brand, spec, folder)
    wrong = ["The picture '%s' says \"%s\": %s." % (key, claim["phrase"], claim["why"])
             for key, row in zip(used, report["picture_claims"]) for claim in row["checked"]
             if not claim["confirmed"]]
    for row in report["images"]:
        for use in row["uses"]:
            if use["source"] != "own" and use["shows_person"] is not False:
                wrong.append("%s may show a person and is not the brand's own photo. A viewer would take them for the "
                             "speaker. Use a photo the brand has the right to use." % os.path.basename(use["image"]))
    if wrong:
        raise AnswerVideoError("The pictures were drawn, and can't be used as they are.", wrong)
    films = {f["still"]: f for f in report["films"]}
    shown = {key: {"still": still, "film": films[still]["file"] if still in films else None,
                   "seconds": films[still]["seconds"] if still in films else None}
             for key, still in zip(used, report["files"])}

    def edit(data):
        data["shown"][name] = shown
        data["previewed"][name] = fingerprint(brand, batch, name, script, data)      # what a yes may be given to
    change(brand, batch, edit)
    return {"script": script, "warnings": warnings + report["warnings"] + report["notes"], "cost": cost(rows),
            "overview": report["overview"], "folder": folder, "under": words_under(brand, script)}


# ----------------------------------------------------------------------------- the yes
def fingerprint(brand, batch, name, script, data):
    """Everything a yes covers: the words, who says them in which voice, what goes under the video, and
    the pictures as they were drawn."""
    shown = data["shown"].get(name)
    if not shown:
        raise AnswerVideoError("Make the preview of '%s' first: there is nothing to say yes to yet." % name)
    folder = os.path.join(montage.film_dir(brand, film_for(brand, batch, name)), "pictures")
    seen = {}
    for key, row in shown.items():
        for file in (row["still"], row["film"]):
            if file:
                path = os.path.join(folder, file)
                if not os.path.isfile(path):
                    raise AnswerVideoError("A picture from the preview is gone. Make the preview again.")
                seen["%s:%s" % (key, file)] = _sha(path)
    covered = {"script": script, "voices": voices_for(brand, script), "under": words_under(brand, script), "pictures": seen}
    return hashlib.sha256(json.dumps(covered, sort_keys=True).encode("utf-8")).hexdigest()


def _needs_another(brand, by, always):
    """Who has to say yes instead of `by`, as a sentence, or "". In a regulated business it is always the person named
    for sign-off; in any other (`always`), only when the words need the disclaimer."""
    who = " ".join(((brand.data.get("compliance") or {}).get("sign_off_by") or "").split())
    if claims.regulated(brand) and not who:
        return "%s works in a regulated field, and its settings name nobody who signs off. Add that name first." % brand.name
    if (always or claims.regulated(brand)) and who and " ".join(by.split()).casefold() != who.casefold():
        return "These words need a yes from %s, the person this brand named for sign-off." % who
    return ""


def approve(brand, batch, name, by):
    """Record a person's yes to exactly what the preview showed."""
    script = S.load(brand, batch, name)
    _checked(brand, script, name)
    if not by.strip():
        raise AnswerVideoError("Say who said yes.")
    wrong = _needs_another(brand, by, S.needs_disclaimer(brand, script))
    if wrong:
        raise AnswerVideoError(wrong)

    def edit(data):
        sha = fingerprint(brand, batch, name, script, data)
        if data["previewed"].get(name) != sha:
            raise AnswerVideoError("The words, the pictures or a voice may have changed since the preview of '%s', so a yes "
                                   "to it was not recorded. Make the preview again, show it, then record the yes." % name)
        data["approved"][name] = {"by": by.strip(), "at": _now(), "sha": sha}
    change(brand, batch, edit)


def _approved(brand, batch, name, script):
    data = state(brand, batch)
    yes = data["approved"].get(name)
    if not yes:
        raise AnswerVideoError("Nobody has said yes to '%s' yet. Show the preview, and record the yes first." % name)
    if yes["sha"] != fingerprint(brand, batch, name, script, data):
        raise AnswerVideoError("The words, the pictures or a voice changed after %s said yes to '%s'. Show the new "
                               "preview and ask again." % (yes["by"], name))
    wrong = _needs_another(brand, yes["by"], False)
    if wrong:
        raise AnswerVideoError("The yes to '%s' came from %s. %s" % (name, yes["by"], wrong))
    return data


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


# ----------------------------------------------------------------------------- the voice
def speak(brand, batch, name, confirm=False):
    """Make the missing takes and find their word times. Without `confirm`, only says what it costs."""
    script = S.load(brand, batch, name)
    _checked(brand, script, name)
    data = _approved(brand, batch, name, script)
    rows = takes(brand, batch, name, script)
    bill = dict(cost(rows), spent=spent(data), cap=float(data["cap_usd"]), sent=False)
    if not bill["lines"] and not bill["to_hear"]:
        return bill
    over = "This would take the batch to about $%.2f, over its cap of $%.2f. Nothing was sent. Raise the cap only if " \
           "the person says so."
    if bill["spent"] + bill["usd"] > bill["cap"]:
        raise AnswerVideoError(over % (bill["spent"] + bill["usd"], bill["cap"]))
    keys.load()
    if not confirm:
        bill["no_key"] = not keys.has(montage.KEY_NAME)
        return bill
    key = os.environ.get(montage.KEY_NAME) or ""
    if not key:
        raise AnswerVideoError("Making the voice needs an ElevenLabs key, and %s is missing from the keys file." % montage.KEY_NAME)
    broken = keys.damaged(key, montage.KEY_NAME)
    if broken:
        raise AnswerVideoError(broken + " Nothing was sent.")

    def book(d):                                                # looked at again inside the lock, then written first
        if spent(d) + bill["usd"] > float(d["cap_usd"]):
            raise AnswerVideoError(over % (spent(d) + bill["usd"], float(d["cap_usd"])))
        d["spend"].append({"at": _now(), "video": name, "characters": bill["characters"], "usd": round(bill["usd"], 4)})
    change(brand, batch, book)

    film = film_for(brand, batch, name)
    plan_path = os.path.join(montage.film_dir(brand, film), montage.PLAN_FILE)
    try:
        for role, entry in voices_for(brand, script).items():
            plan, _numbers = _voice_plan(brand, script, role, entry)
            write_json(plan_path, plan)
            montage.make_voice(brand, film, confirm=True)
            for n in range(1, len(plan["lines"]) + 1):
                montage.line_words(brand, film, n, confirm=True)
    except VideoError as e:
        raise AnswerVideoError("%s The takes that were made are kept. The whole amount stays counted against the "
                               "batch's cap, to be safe." % e)
    finally:
        if os.path.isfile(plan_path):
            os.remove(plan_path)                                # one role's lines are not a film anybody should render
    bill["sent"] = True
    return bill


def line_words(say, heard, seconds):
    """The script's own words with the times they were really said at. (words, share that matched).
    The service's spelling is never shown: it only lends its times. A word it heard differently
    takes its share of the time between its neighbours."""
    shown = say.split()
    match = difflib.SequenceMatcher(None, [norm_token(w) for w in shown], [norm_token(h["word"]) for h in heard],
                                    autojunk=False)
    times = [None] * len(shown)
    for a, b, size in match.get_matching_blocks():
        for k in range(size):
            times[a + k] = (float(heard[b + k]["start"]), float(heard[b + k]["end"]))
    matched = sum(t is not None for t in times)
    i = 0
    while i < len(times):
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < len(times) and times[j] is None:
            j += 1
        start = times[i - 1][1] if i else (float(heard[0]["start"]) if heard else 0.0)
        end = max(start, times[j][0] if j < len(times) else (float(heard[-1]["end"]) if heard else seconds))
        if j == len(times) and end <= start:                    # the last words were not heard at all
            end = max(start, seconds)
        step = (end - start) / (j - i)
        for k in range(i, j):
            times[k] = (start + step * (k - i), start + step * (k - i + 1))
        i = j
    return ([{"word": w, "start": min(a, seconds), "end": min(max(a, b), seconds)} for w, (a, b) in zip(shown, times)],
            matched / float(len(shown)))


# ----------------------------------------------------------------------------- the finished video
def loudness(path):
    """How loud a file is, in LUFS."""
    ff, _fp = programs()
    done = run([ff, "-hide_banner", "-nostats", "-i", path, "-vn", "-af", "loudnorm=print_format=json", "-f", "null", "-"],
               "measure how loud the video is")
    found = re.findall(r'"input_i"\s*:\s*"(-?(?:inf|[0-9.]+))"', done.stderr)
    if not found:
        raise AnswerVideoError("How loud the video is could not be measured, so it was not finished.")
    return float(found[-1])


def _join_sound(parts, out):
    """Join sound files of one kind. `parts` sit beside `out` and have plain names."""
    ff, _fp = programs()
    listing = out + ".txt"
    write_text_atomic(listing, "".join("file '%s'\n" % os.path.basename(p) for p in parts), newline="\n")
    run([ff, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", out], "join the voice")


def one_recording(rows, scratch, out):
    """Join every line's take into one recording, with the voices brought to one level. Returns where
    each line runs in it: [(from, to)]."""
    ff, _fp = programs()
    raw, level = [], {}
    for i, row in enumerate(rows):
        raw.append(os.path.join(scratch, "raw%03d.wav" % i))
        run([ff, "-y", "-v", "error", "-i", row["take"], "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", raw[i]], "read a take")
    for role in {row["role"] for row in rows}:
        whole = os.path.join(scratch, role + ".wav")
        _join_sound([raw[i] for i, row in enumerate(rows) if row["role"] == role], whole)
        heard = loudness(whole)
        if heard < SILENT_BELOW:
            raise AnswerVideoError("The takes for the %s are silent, so the video was not made." % role)
        level[role] = VOICE_LUFS - heard
    parts, places, clock = [], [], 0.0
    for i, row in enumerate(rows):
        parts.append(os.path.join(scratch, "line%03d.wav" % i))
        run([ff, "-y", "-v", "error", "-i", raw[i], "-af", "volume=%.2fdB,alimiter=limit=0.95:level=false" % level[row["role"]],
             "-ar", "48000", "-c:a", "pcm_s16le", parts[i]], "level a take")
        seconds = probe_duration(parts[i])
        places.append((round(clock, 4), round(clock + seconds, 4)))
        clock += seconds
    _join_sound(parts, out)
    return places


def shots_for(script, spans, shown):
    """The shots under each line. A still holds. A movement plays once across the lines it sits
    under, a little faster if they are shorter than it is, and then holds on its last frame."""
    keys_on, now = [], None
    for line in script["lines"]:
        now = line.get("picture") or now
        keys_on.append(now)
    out, i = [], 0
    while i < len(keys_on):
        j = i
        while j < len(keys_on) and keys_on[j] == keys_on[i]:
            j += 1
        key, still = keys_on[i], {"source": keys_on[i], "at": 0, "move": "none"}
        length = float(shown[key]["seconds"] or 0) - 1.0 / FPS          # never ask for the very last frame
        speed, clock = max(1.0, length / sum(spans[i:j])), 0.0
        for span in spans[i:j]:
            left = length / speed - clock
            film = {"source": key + " moving", "at": round(clock * speed, 3)}
            if shown[key]["film"] and span <= left + 0.01:
                out.append([dict(film, speed=round(speed, 4))])
            elif not shown[key]["film"] or left < MIN_FILM_SHOT:         # its last moments are at rest anyway
                out.append([still])
            elif span - left >= MIN_FILM_SHOT:
                out.append([dict(film, speed=round(speed, 4), seconds=round(left, 3)), still])
            else:                                                        # too short a rest for a shot of its own
                out.append([dict(film, speed=round(left * speed / span, 4))])
            clock += span
        i = j
    return out


def _seconds_of(path, stream):
    _ff, fp = programs()
    r = run([fp, "-v", "error", "-select_streams", stream, "-show_entries", "stream=duration", "-of", "csv=p=0", path],
            "measure the finished video")
    try:
        return float(r.stdout.strip().splitlines()[0])
    except (ValueError, IndexError):
        raise AnswerVideoError("The finished video has no readable %s." % ("picture" if stream[0] == "v" else "sound"))


_NO_LABEL = "setparams=colorspace=unknown:color_primaries=unknown:color_trc=unknown:range=unknown"


def _plain_colour(film, out):
    """A movement with its colours stored the way montage stores a still's. A drawn movement is labelled
    bt709 and a still is not, and a film cut from both changes colour at the join, and ffmpeg starts
    its filters again there, which loses every caption after it."""
    ff, _fp = programs()
    run([ff, "-y", "-v", "error", "-i", film, "-an", "-vf", "format=gbrp,%s,scale=out_color_matrix=bt601:"
         "out_range=tv,format=yuv420p,%s" % (_NO_LABEL, _NO_LABEL), "-c:v", "libx264", "-preset", "medium",
         "-crf", "12", "-threads", str(montage.THREADS), "-pix_fmt", "yuv420p", out], "prepare a moving picture")


def _burn(film, drawn, out):
    """Lay the captions over the film, and store its colours the way phones and players expect."""
    ff, _fp = programs()
    cmd, label = [ff, "-y", "-v", "error", "-i", film], "[film]"
    graph = ["[0:v]format=gbrp[film]"]                                   # laid over in full colour, then stored once
    for n, layer in enumerate(drawn.layers, 1):
        cmd += (["-f", "concat", "-safe", "0", "-i", layer.path] if layer.kind == "captions"
                else ["-f", "image2", "-pattern_type", "none", "-i", layer.path])
        graph.append("%s[%d:v]overlay=%d:%d:format=gbrp[v%d]" % (label, n, layer.x, layer.y, n))
        label = "[v%d]" % n
    graph.append("%sscale=out_color_matrix=bt709:out_range=tv,format=yuv420p[done]" % label)
    run(cmd + ["-filter_complex", ";".join(graph), "-map", "[done]", "-map", "0:a", "-c:v", "libx264", "-preset", "medium",
               "-crf", "18", "-threads", str(montage.THREADS), "-pix_fmt", "yuv420p", "-colorspace", "bt709",
               "-color_primaries", "bt709", "-color_trc", "bt709", "-c:a", "copy",
               "-t", "%.4f" % _seconds_of(film, "v:0"), "-movflags", "+faststart", out], "put the captions on")


def _contact_sheet(film, moments, out):
    from PIL import Image
    shape = probe_shape(film)
    frames = [f for f in (grab_frame(film, t, shape) for t in moments) if f is not None]
    if len(frames) != len(moments):
        raise AnswerVideoError("Some frames of the finished video could not be read, so it was not kept.")
    w, h, across = 270, 480, min(6, len(frames))
    sheet = Image.new("RGB", (across * (w + 6), ((len(frames) + across - 1) // across) * (h + 6)), "white")
    for i, frame in enumerate(frames):
        sheet.paste(frame.resize((w, h)), ((i % across) * (w + 6), (i // across) * (h + 6)))
    sheet.save(out, quality=88)


def render(brand, batch, name, say=print):
    """The finished video, its contact sheet and the words that go under it."""
    script = S.load(brand, batch, name)
    _checked(brand, script, name)
    data = _approved(brand, batch, name, script)
    rows = takes(brand, batch, name, script)
    if not all(r["voiced"] and r["heard"] for r in rows):
        raise AnswerVideoError("Some lines have no voice yet. Make the voice first.")
    film, shown = film_for(brand, batch, name), data["shown"][name]
    home = montage.film_dir(brand, film)
    final = os.path.join(home, montage.FILM_FILE)
    # Everything is made in a folder of its own and moved over at the very end, so a failure costs nothing that was
    # there, and a film with no captions never has the finished film's name.
    stage = tempfile.mkdtemp(prefix=film + " making-", dir=os.path.dirname(home))       # new, so nobody else's
    making = os.path.basename(stage)
    working = os.path.join(stage, "captions.working.mp4")
    scratch = tempfile.mkdtemp(prefix="answer-")
    try:
        places = one_recording(rows, scratch, os.path.join(scratch, "voice.wav"))
        shutil.copyfile(os.path.join(scratch, "voice.wav"), os.path.join(stage, "voice.wav"))
        lengths = [b - a for a, b in places]
        late, notes = S.timing(script, lengths)
        if late:
            raise AnswerVideoError("Spoken aloud, the timing is off, so the video was not made.", late)
        shots = shots_for(script, [s + S.GAP for s in lengths], shown)
        sources = {}
        for key, row in shown.items():
            sources[key] = {"file": relative(brand, os.path.join(home, "pictures", row["still"])),
                            "credit": montage.TITLE_CREDIT}
            if row["film"]:
                moving = "moving-%d.mp4" % len(sources)
                _plain_colour(os.path.join(home, "pictures", row["film"]), os.path.join(stage, moving))
                sources[key + " moving"] = {"file": moving, "credit": montage.TITLE_CREDIT}
        write_json(os.path.join(stage, montage.PLAN_FILE), {
            "title": script["title"], "size": [overlays.CANVAS_W, overlays.CANVAS_H], "fps": FPS, "gap": S.GAP,
            "background": brand.colours["ground"], "voice": {"recording": "voice.wav"}, "sources": sources,
            "lines": [{"say": line["say"], "from": a, "to": b, "shots": s, "fact_source": line.get("source") or ""}
                      for line, (a, b), s in zip(script["lines"], places, shots)]})
        report = montage.render(brand, making, say=lambda *_: None)

        words, starts = [], [line["start"] for line in report["timeline"]["lines"]]
        for i, (line, row) in enumerate(zip(script["lines"], rows)):
            found, matched = line_words(line["say"], read_json(row["words"], "The word times for line %d" % (i + 1)), lengths[i])
            if matched < HEARD_ENOUGH:
                notes.append("Line %d may not have been said as written. Listen to it before anyone else does." % (i + 1))
            words += [dict(w, start=w["start"] + starts[i], end=w["end"] + starts[i], piece=i) for w in found]
        length = report["timeline"]["seconds"]
        drawn = _overlays(brand, scratch, script, words, length, joins=starts[1:])
        say("Putting the captions on...")
        _burn(os.path.join(stage, montage.FILM_FILE), drawn, working)

        picture, sound, loud = _seconds_of(working, "v:0"), _seconds_of(working, "a:0"), loudness(working)
        shape = probe_shape(working)
        wrong = []
        if abs(picture - sound) > 2.0 / FPS + 0.03:
            wrong.append("Its picture runs %.2f seconds and its sound %.2f." % (picture, sound))
        if (shape["width"], shape["height"]) != (overlays.CANVAS_W, overlays.CANVAS_H):
            wrong.append("It is %d by %d pixels." % (shape["width"], shape["height"]))
        if abs(loud - FILM_LUFS) > LUFS_ROOM:
            wrong.append("Its sound is at %.1f LUFS, and it should be near %d." % (loud, FILM_LUFS))
        if drawn.disclaimer:
            looked, missing = disclaimer_in_pixels(working, drawn.disclaimer, picture, shape)
            wrong += missing if looked else ["The disclaimer could not be looked for."]
        if wrong:
            raise AnswerVideoError("The finished video did not pass its checks, so it was not kept.", wrong)
        moments = [start + min(1.0, span / 2.0) for start, span in zip(starts, lengths)]
        _contact_sheet(working, moments, os.path.join(stage, montage.SHEET_FILE))
        write_text_atomic(os.path.join(stage, "description.txt"), words_under(brand, script), newline="\n")
        replace_patiently(working, os.path.join(stage, montage.FILM_FILE))
        for file in sorted(os.listdir(stage), key=lambda n: n == montage.FILM_FILE):           # the film itself last
            if os.path.isfile(os.path.join(stage, file)):
                replace_patiently(os.path.join(stage, file), os.path.join(home, file))
        os.utime(os.path.join(home, montage.REPORT_FILE))       # these checks came after montage's: `deliver` goes by it
    except VideoError as e:
        raise AnswerVideoError("The video was not finished. %s" % e, getattr(e, "findings", None) or [])
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
        shutil.rmtree(stage, ignore_errors=True)
    change(brand, batch, lambda d: d["made"].update({name: {"sha": _sha(final), "yes": d["approved"][name]["sha"], "at": _now()}}))
    return {"film": final, "sheet": os.path.join(home, montage.SHEET_FILE), "seconds": picture, "sound": sound,
            "lufs": loud, "answer_by": S.answer_ends(script, lengths), "notes": notes, "captions": drawn.caption_lines}


# ----------------------------------------------------------------------------- on to posting
def _posting_name(batch, name):
    """The name in the finished-videos folder, without its ending. When shortening or joining the two names could
    make it read like another video's, it carries a short mark."""
    stem = "%s-%s" % (brands.slugify(batch), brands.slugify(name))
    plain = "-" not in batch and stem == "%s-%s" % (batch.strip(), name.strip())
    return stem if plain else "%s-%s" % (stem, _mark(batch, name))


def _handed_before(folder, batch, name, script, sha):
    """The unmarked name an earlier version gave this video there, when that is what lies there now, or ""."""
    stem = "%s-%s" % (brands.slugify(batch), brands.slugify(name))
    video, words = (os.path.join(folder, stem + ending) for ending in (".mp4", ".txt"))
    if not os.path.isfile(video):
        return ""
    if _sha(video) == sha:
        return stem
    try:
        with open(words, "r", encoding="utf-8-sig", errors="replace") as f:
            return stem if f.readline().strip() == script["title"].strip() else ""       # else another video's
    except OSError:
        return stem                                             # nobody can say whose it is, so it is not passed by


def _there(path, same):
    return "none" if not os.path.lexists(path) else "same" if os.path.isfile(path) and same(path) else "different"


def _reads(path, words):
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        return f.read().strip() == words.strip()


def hand_over(brand, batch, name, confirm=False):
    """Copy the finished video and its words to the brand's finished-videos folder. Posts nothing, and never
    replaces a video or words that are there: both are looked at before either is written."""
    script = S.load(brand, batch, name)
    data = _approved(brand, batch, name, script)
    home = montage.film_dir(brand, film_for(brand, batch, name))
    final, made = os.path.join(home, montage.FILM_FILE), data["made"].get(name)
    if not made or not os.path.isfile(final) or made["sha"] != _sha(final) or made["yes"] != data["approved"][name]["sha"]:
        raise AnswerVideoError("There is no finished video of '%s' for the words that were approved. Make it first." % name)
    folder, _inside = shorts.inbox_folder(brand)
    words = words_under(brand, script)
    stem = _handed_before(folder, batch, name, script, made["sha"]) or _posting_name(batch, name)
    target, beside = os.path.join(folder, stem + ".mp4"), os.path.join(folder, stem + ".txt")
    out = {"copied": False, "already": False, "folder": folder, "file": stem + ".mp4"}
    video, text = _there(target, lambda p: _sha(p) == made["sha"]), _there(beside, lambda p: _reads(p, words))
    if video == "different":
        raise AnswerVideoError("A different video called %s is already there, and it may have been posted. Nothing was "
                               "changed. Move it away first if this one should take its place." % (stem + ".mp4"))
    if text == "different":
        raise AnswerVideoError("%s is already there, and its words are not the ones that were approved for this video. "
                               "Nothing was changed. Look at it, and move it away first if the approved words should "
                               "take its place." % (stem + ".txt"))
    if video == text == "same":
        return dict(out, already=True)
    if confirm and "different" in (VD._write_new(words, beside), VD._copy_new(final, target)):
        raise AnswerVideoError("Another file with the name %s arrived there at the same moment. It was left as it is. Do "
                               "this again." % stem)
    return dict(out, copied=bool(confirm))


def where(brand, path):
    """A path as the person would find it."""
    try:
        return relative(brand, path)
    except ValueError:                                                   # another drive, on Windows
        return path
