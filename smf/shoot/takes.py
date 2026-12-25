"""takes.py - which script is each stretch of a recording? A proposal by shared words, never a decision."""
from __future__ import annotations

import difflib

from smf.video.common import tokens_of

ENOUGH = 0.5        # under half the words of a sentence shared with a script is no match
SURE = 0.8          # read nearly word for word


def _match(said, script):
    """(share of the sentence found in the script, the line numbers it was found in). Only runs of two or more
    words count, so "the" and "and" alone match nothing."""
    words, at = [t for t, _n in script], [n for _t, n in script]
    blocks = difflib.SequenceMatcher(None, said, words, autojunk=False).get_matching_blocks()
    runs = [b for b in blocks if b.size >= 2]
    return (sum(b.size for b in runs) / float(len(said)),
            {at[i] for b in runs for i in range(b.b, b.b + b.size)})


def propose(segments, videos):
    """[{"start", "end", "video", "lines", "share"}], in recording order. `video` is None where nothing on the
    sheet is said, or two scripts fit equally well. A script started again is a new stretch."""
    scripts = [[(t, line["n"]) for line in v["lines"] for t in tokens_of(line["say"], keep_numbers=True)] for v in videos]
    out = []
    for seg in segments:
        said = tokens_of(seg["text"], keep_numbers=True)
        if len(said) < 4:                                    # "okay", "again": too short to say anything
            continue
        found = sorted(((_match(said, s), i) for i, s in enumerate(scripts)), key=lambda x: -x[0][0])
        best, lines, which = 0.0, set(), None
        if found and found[0][0][0] >= ENOUGH and not (len(found) > 1 and found[1][0][0] >= found[0][0][0]):
            (best, lines), which = found[0]
        last = out[-1] if out else None
        again = last and which is not None and last["which"] == which and min(lines) < max(last["lines"])
        if last and last["which"] == which and not again:
            last.update(end=seg["end"], words=last["words"] + len(said), shared=last["shared"] + best * len(said))
            last["lines"] |= lines
        else:
            out.append({"start": seg["start"], "end": seg["end"], "which": which, "lines": set(lines),
                        "words": len(said), "shared": best * len(said)})
    return [{"start": s["start"], "end": s["end"], "video": None if s["which"] is None else videos[s["which"]],
             "lines": sorted(s["lines"]), "share": s["shared"] / s["words"]} for s in out]
