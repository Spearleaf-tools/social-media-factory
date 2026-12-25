"""path.py - the seven steps on Home: where one brand stands, and the one next step.

Nothing is worked out here that the overview (smf/posting/overview.py) or Home's tasks (mission.py) have not already said.
The overview's small steps are put under the seven names a person sees, and its one next step gets the screen it is done on,
or the sentence to say. What waits on the person comes from the tasks, so the steps and Home's count are one number.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter

from smf.posting.flow import DONE, NOT_YET, UNKNOWN, YOURS

# (name, what happens in it, the overview's steps that belong to it). "Research on file" has no box: it can be skipped.
STEPS = (("Set up your brand", "Your AI learns your business from you", ("Brand set up",)),
         ("Plan the next 30 days", "You choose what to talk about", ("Topics approved",)),
         ("Write", "Your AI writes, in your words", ("Posts written", "Scripts written", "Posts checked", "Scripts checked",
                                                     "Script words approved")),
         ("Film, or make pictures", "You film; your AI makes the pictures and cuts the clips",
          ("Pictures attached", "Filmed or recorded", "Pictures finished", "Clips from recordings")),
         ("Check and say yes", "You read everything before it goes out", ("Compliance checked", "Reviewed and approved")),
         ("Post", "Booked for you, or saved to post by hand", ("Scheduled, or saved to post by hand",)),
         ("Results", "See what worked, and plan from it", ("Results in",)))
WORDS = {DONE: "Done", NOT_YET: "Not yet", YOURS: "Waiting on you", UNKNOWN: "Could not check"}
ASK_FIRST = "You say when"             # approved posts go out when the person says so: not in the count of what waits on them

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "asks.json"), encoding="utf-8") as _f:
    ASKS = {k: v for k, v in json.load(_f).items() if k != "_about"}          # {name: the sentence to say to the AI}
TOPICS_NEXT = "Your brand is set up. Next, you choose what to talk about."      # said instead of the AI's own question about research
# next step's code -> (which of the seven, the screen it is done on, the words on its button, the name of what to say to the AI)
NEXT = {"onboard": (0, "setup", "Carry on with setup", "finish_setup"),
        "research": (1, "", "", "plan"), "plan": (1, "", "", "plan"),
        "approve-topics": (1, "plan", "See the topics", "choose"),
        "write": (2, "", "", "write"),
        "write-scripts": (2, "", "", "next"), "approve-scripts": (2, "scripts", "Read the scripts", "read_scripts"),
        "record": (3, "shoot", "Plan the shoot", "film"), "make-clips": (3, "", "", "next"),
        "remake": (4, "", "", "next"), "compliance": (4, "", "", "next"), "sign-off": (4, "", "", "next"),
        "review": (4, "review", "Review the posts", "review"),
        "read-earlier": (4, "details", "Read the drafts", "review"),
        "export": (5, "", "", "post"), "preview": (5, "", "", "post"),
        "retime-approved": (5, "", "", "next"), "fix-refused": (5, "", "", "stuck"), "link-accounts": (5, "", "", "link"),
        "settle-unclear": (5, "", "", "stuck"), "more-shorts": (5, "", "", "next"),
        "all-set": (5, "calendar", "See the calendar", "next"), "check-results": (6, "", "", "results"),
        "check-videos": (4, "final", "Check the videos", "watch")}       # the overview's, with Home's number (mission._one_number)
_TASK = {"Film": "record", "Approve": "approve-scripts", "Look over": "review", "Check": "check-videos"}
# The overview's steps that Home has tasks for -> (its stage, [(the task's verb, one, many)])
_COUNTED = {"Scripts written": ("writing", (("Approve", "script idea waiting for your yes", "script ideas waiting for your yes"),)),
            "Script words approved": ("words", (("Approve", "script to read and say yes to", "scripts to read and say yes to"),)),
            "Filmed or recorded": ("make", (("Film", "script ready to film", "scripts ready to film"),)),
            "Reviewed and approved": ("compliance", (("Look over", "post to look over", "posts to look over"),
                                                     ("Check", "finished video to check", "finished videos to check")))}
_NO_TASK = ("onboard", "plan", "write", "make-clips", "compliance", "preview", "check-results")       # one for each of the seven


def names():
    return [{"name": name, "what": what} for name, what, _steps in STEPS]


def with_tasks(steps, tasks):
    """The overview's steps, with what waits on the person taken from Home's tasks (mission._tasks), and only from there: the
    overview's steps do not count finished videos to check (it names delivered clips as what comes next), work from before,
    or a script that is no longer theirs to film."""
    if not steps:
        return steps
    count = Counter()
    for t in tasks:
        idea = t["verb"] == "Approve" and t["what"].startswith("script idea")
        count["Scripts written" if idea else "Script words approved" if t["verb"] == "Approve" else t["verb"]] += t["n"]
    now = {s["step"]: s for s in steps}                       # in the overview's own order
    for name, (stage, kinds) in _COUNTED.items():
        was = now.get(name)
        mine = [(count[name if verb == "Approve" else verb], one, many) for verb, one, many in kinds]
        says = ["%d %s" % (n, one if n == 1 else many) for n, one, many in mine if n]
        if says:
            left = [was["detail"]] if was and was["detail"] and was["state"] in (NOT_YET, UNKNOWN) else []
            now[name] = {"step": name, "stage": stage, "state": UNKNOWN if was and was["state"] == UNKNOWN else YOURS,
                         "detail": "; ".join(left + says)}
        elif was and was["state"] == YOURS:
            now[name] = dict(was, state=NOT_YET, detail="")
    return list(now.values())


def rows(steps):
    """[{"state", "says", "detail"}], one for each of the seven; [] when the overview could not read the brand. The least
    certain answer wins, as in the overview's own roll-up, and the detail names what is not done. Posting and results come
    round again every week, so they are never "Done": the detail says what is booked or saved."""
    out = []
    for name, _what, wanted in STEPS if steps else ():
        mine = [s for s in steps if s["step"] in wanted]
        states = [s["state"] for s in mine]
        state = next((x for x in (UNKNOWN, YOURS, NOT_YET) if x in states), DONE if mine else NOT_YET)
        says = "" if state == DONE and name in ("Post", "Results") else ASK_FIRST if state == YOURS and name == "Post" else WORDS[state]
        out.append({"state": state, "says": says,
                    "detail": "; ".join(s["detail"] for s in mine if s["detail"] and (s["state"] != DONE or state == DONE))})
    return out


def ask(name, brand):
    """One sentence to say to the AI, for the brand by its name."""
    return ASKS[name].replace("[brand]", brand)


def next_step(code, sentence, brand):
    """The overview's one next step for the page. Its offer ("Shall I ...?") is the AI's to make, so the page leaves it out.
    A step nobody could read has no place on the path."""
    step, go, button, say = NEXT.get(code, (None, "", "", "next"))
    sentence = TOPICS_NEXT if code == "research" else sentence
    unlinked = re.match(r"Your (.+?) account\b", sentence) if code == "link-accounts" else None
    say = ask("link_one", brand).replace("[network]", unlinked[1]) if unlinked else ask(say, brand)
    return {"step": step, "sentence": re.sub(r"\s*\bShall (I|we)\b.*$", "", sentence, flags=re.S) or sentence,
            "go": go, "button": button, "say": say}


def step_of(verb):
    return NEXT[_TASK[verb]][0]


def first_task(tasks, path, brand):
    """The next step when the overview's own can wait: the first task in its own words, or else the first step with
    something left in it."""
    if tasks:
        t = tasks[0]
        code = "read-earlier" if t.get("review") == "board-details" else _TASK[t["verb"]]
        return next_step(code, "%s %d %s." % (t["verb"], t["n"], t["what"].split(" · ")[0]), brand)
    yours = [i for i, r in enumerate(path) if r["state"] == YOURS]              # the furthest along: work in hand before new topics
    at = yours[-1] if yours else next((i for i, r in enumerate(path) if r["state"] == NOT_YET), None)
    if at is None:
        return next_step("all-set", "All set.", brand)
    said = path[at]["detail"] or STEPS[at][1]
    return next_step("approve-topics" if at == 1 and yours else _NO_TASK[at], said[:1].upper() + said[1:] + ".", brand)
