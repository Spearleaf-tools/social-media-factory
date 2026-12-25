"""flow.py - the one order content is made in. Defined here and nowhere else.

    research -> writing -> editing the words -> recording, or making the pictures
             -> editing the video or the pictures -> the compliance check -> publishing -> results

Setting the brand up is the gate before it, and results feed the next round of research. A post and
a video go through the same stages; only what is made in the middle differs. The overview reads
each stage from the brand's files and the board shows the overview's answer, so neither can tell a
different story. The words in the start skill, AGENTS.md and the guide describe this same order.
"""
from __future__ import annotations

DONE, NOT_YET, YOURS, UNKNOWN = "done", "not yet", "waiting on you", "could not check"

# (key, name when nothing is made yet or both kinds are, name for posts only, name for video only)
STAGES = (("setup", "Brand set up", None, None),
          ("research", "Research", None, None),
          ("writing", "Writing", None, None),
          ("words", "Editing the words", None, None),
          ("make", "Recording, or making the pictures", "Making the pictures", "Recording"),
          ("edit", "Editing the video or the pictures", "Finishing the pictures", "Editing the video"),
          ("compliance", "Compliance check", None, None),
          ("publish", "Publishing", None, None),
          ("results", "Results", None, None))
ORDER = tuple(s[0] for s in STAGES)


def roll_up(steps, has_posts, has_video):
    """[{"stage", "name", "state", "detail"}] in flow order, from the overview's smaller steps. The
    least certain answer wins: one step nobody could read makes its stage "could not check", and a
    stage is done only when every step in it is. The detail names everything that is not done."""
    out = []
    for key, name, for_posts, for_video in STAGES:
        mine = [s for s in steps if s["stage"] == key]
        states = [s["state"] for s in mine]
        state = next((x for x in (UNKNOWN, YOURS, NOT_YET) if x in states), DONE if mine else NOT_YET)
        name = (for_posts if has_posts and not has_video else for_video if has_video and not has_posts else None) or name
        out.append({"stage": key, "name": name, "state": state,
                    "detail": "; ".join(s["detail"] for s in mine if s["detail"] and (s["state"] != DONE or state == DONE))})
    return out
