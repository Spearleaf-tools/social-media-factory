"""voices.py - when everybody has a track of their own, the tracks know who spoke. The transcript only guesses.

Riverside records each person's microphone into that person's file and nobody else's. Two things follow:

  * no single file holds the whole conversation, so `mix` puts the voices together for the transcript and for the
    sound of the finished video;
  * a word belongs to whoever's own microphone it is loud on. A speech model tells voices apart by how they sound and
    can hand minutes of one person's words to another, which puts the wrong face on screen and the wrong name on a
    quote. `name` settles it by measuring.
"""
from __future__ import annotations

import os
import shutil
from collections import Counter

from smf.video import transcribe
from smf.video.common import (Transcript, VideoError, as_brand, programs, recording_dir, run, transcriptions_dir)

EVERYONE = "Everyone.m4a"
AS_HEARD = "transcript-as-heard.json"      # what the speech model said, kept the first time names are settled
RATE = 8000
CLEARLY_LOUDER = 10.0                      # dB over the next microphone: closer than that, two people are talking
SILENT = -60.0                             # dB: a quiet room. A soft word at the end of a line can be -50


def mix(paths, dst):
    """Every person's sound in one file, on the tracks' shared clock, without turning anybody down."""
    ff, _fp = programs()
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error"]
    for p in paths:
        cmd += ["-i", p]
    run(cmd + ["-filter_complex", "%samix=inputs=%d:duration=longest:normalize=0,alimiter=limit=0.95[a]"
               % ("".join("[%d:a:0]" % i for i in range(len(paths))), len(paths)),
               "-map", "[a]", "-ar", "48000", "-c:a", "aac", "-b:a", "192k", dst], "put everybody's sound together")
    return dst


def _levels(path, words):
    """How loud this microphone is during each word, in dB."""
    import numpy as np
    ff, _fp = programs()
    raw = run([ff, "-hide_banner", "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(RATE), "-f", "s16le",
               "-"], "listen to '%s'" % os.path.basename(path), binary=True).stdout
    power = np.concatenate(([0.0], np.cumsum((np.frombuffer(raw, dtype="<i2") / 32768.0) ** 2)))
    last = len(power) - 1
    a = np.clip([int(w["start"] * RATE) for w in words], 0, max(0, last - 1))
    b = np.clip(np.maximum([int(w["end"] * RATE) for w in words], a + RATE // 20), 0, last)
    return 10.0 * np.log10(np.maximum((power[b] - power[a]) / np.maximum(b - a, 1), 1e-10))


def settle(words, levels):
    """(names, moved): who says each word, and the places where that is not who the transcript said.

    levels  {person: loudness of their microphone during each word}. Where nobody is clearly louder (two people at
    once), a word inside somebody's sentence stays theirs if their microphone heard it too. Otherwise the transcript's
    own voice stands, under the name of the person whose microphone that voice is mostly heard on."""
    people = list(levels)
    clear, loudest = [], []
    for i in range(len(words)):
        order = sorted(people, key=lambda p: -levels[p][i])
        top, second = float(levels[order[0]][i]), float(levels[order[1]][i])
        loudest.append(order[0])
        clear.append(order[0] if top > SILENT and top - second >= CLEARLY_LOUDER else None)
    votes = {}
    for w, who in zip(words, clear):
        if who:
            votes.setdefault(w["speaker"], Counter())[who] += 1
    before, after, last = [], [None] * len(words), None
    for who in clear:
        last = who or last
        before.append(last)
    last = None
    for i in range(len(words) - 1, -1, -1):
        last = clear[i] or last
        after[i] = last
    for i, w in enumerate(words):
        who = before[i]
        if clear[i] is None and who and who == after[i]:
            if float(levels[who][i]) > float(levels[loudest[i]][i]) - CLEARLY_LOUDER:
                clear[i] = who
    usual = {voice: c.most_common(1)[0][0] for voice, c in votes.items()}
    names, moved = [], []
    for i, w in enumerate(words):
        said = usual.get(w["speaker"], loudest[i])
        names.append(clear[i] or said)
        if names[-1] != said:
            near = moved and moved[-1]["last"] == i - 1 and (moved[-1]["was"], moved[-1]["now"]) == (said, names[-1])
            if not near:
                moved.append({"start": w["start"], "was": said, "now": names[-1], "words": []})
            moved[-1]["last"] = i
            moved[-1]["words"].append(w["word"])
    return names, moved


def name(brand, recording, people, say=None):
    """Name every voice from the microphones. people: {"A": "Their Name", ...}, one for every camera of the take."""
    from smf.addons.riverside import takes
    say = say or (lambda _t: None)
    brand = as_brand(brand)
    take = takes.load(brand, recording)
    files = {os.path.splitext(t["file"])[0].split()[-1].upper(): t["file"] for t in take["tracks"] if t["role"] == "face"}
    people = {str(k).strip().upper().split()[-1] if str(k).strip() else "": str(v).strip() for k, v in people.items()}
    if len(files) < 2:
        raise VideoError("Only one person was filed with a camera in '%s', so there is nothing to compare. Name the voice "
                         "with transcribe --name." % recording)
    if set(people) != set(files) or not all(people.values()) or len(set(people.values())) != len(people):
        raise VideoError("Say who is on every camera, each with their own name: %s."
                         % " ".join('--person "%s=Their Name"' % c for c in sorted(files)))
    transcript = Transcript.load(brand, recording)
    if not transcript.word_level:
        raise VideoError("This transcript has no time for each word, so the microphones cannot be compared with it.")
    made_from = os.path.basename(str((transcript.source or {}).get("media_name") or (transcript.source or {}).get("media") or ""))
    if made_from != take.get("sound"):
        raise VideoError("The transcript has to come from '%s', which holds everybody's voice. This one came from '%s'."
                         % (take.get("sound") or EVERYONE, made_from or "somewhere else"))
    levels = {}
    for camera, file in sorted(files.items()):
        say("Listening to %s's own microphone..." % people[camera])
        levels[people[camera]] = _levels(os.path.join(recording_dir(brand, recording), file), transcript.words)
    names, moved = settle(transcript.words, levels)
    folder = transcriptions_dir(brand, recording)
    kept = os.path.join(folder, AS_HEARD)
    if not os.path.exists(kept):
        shutil.copy2(os.path.join(folder, transcribe.TRANSCRIPT_FILE), kept)
    words = [dict(w, speaker=n) for w, n in zip(transcript.words, names)]
    source = dict(transcript.source, voices_by_microphone={c: people[c] for c in sorted(people)})
    transcribe.write_transcript(brand, recording, words=words, source=source, language=transcript.language)
    return {"moved": moved, "words": len(words), "said": Counter(names), "people": [people[c] for c in sorted(people)]}
