"""path.py - the seven steps on Home: where one brand stands, and the one next step.

Nothing is worked out here that the overview (smf/posting/overview.py) has not already said. Its small steps are put
under the seven names a person sees, and its one next step gets the screen it is done on, or the sentence to say.
"""
from __future__ import annotations

import re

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

ASK = "What's next?"
TOPICS_NEXT = "Your brand is set up. Next, you choose what to talk about."      # said instead of the AI's own question about research
PLAN = "Plan my next 30 days of content."
# next step's code -> (which of the seven, the screen it is done on, the words on its button, what to say to the AI)
NEXT = {"onboard": (0, "setup", "Carry on with setup", "Set up my brand."),
        "research": (1, "", "", PLAN), "plan": (1, "", "", PLAN),
        "approve-topics": (1, "plan", "See the topics", "Show me the topics that need my yes."),
        "write": (2, "", "", "Write this week's content from the plan."),
        "write-scripts": (2, "", "", ASK), "approve-scripts": (2, "scripts", "Read the scripts", "Let me review."),
        "record": (3, "shoot", "Plan the shoot", "I'm filming tomorrow, what do I need?"), "make-clips": (3, "", "", ASK),
        "remake": (4, "", "", ASK), "compliance": (4, "", "", ASK), "sign-off": (4, "", "", ASK),
        "review": (4, "review", "Review the posts", "Let me review."),
        "read-earlier": (4, "details", "Read the drafts", "Let me review."),
        "export": (5, "", "", "Post the approved ones."), "preview": (5, "", "", "Post the approved ones."),
        "retime-approved": (5, "", "", ASK), "fix-refused": (5, "", "", ASK), "link-accounts": (5, "", "", "Help me link my accounts."),
        "settle-unclear": (5, "", "", ASK), "more-shorts": (5, "", "", ASK),
        "all-set": (5, "calendar", "See the calendar", ASK), "check-results": (6, "", "", "How did last week do?"),
        "check-videos": (4, "final", "Check the videos", "Let me review.")}       # this one is Home's own: no overview gives it
_TASK = {"Film": "record", "Approve": "approve-scripts", "Look over": "review", "Check": "check-videos"}
_NO_TASK = ("onboard", "plan", "write", "make-clips", "compliance", "preview", "check-results")       # one for each of the seven


def names():
    return [{"name": name, "what": what} for name, what, _steps in STEPS]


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


def next_step(code, sentence):
    """The overview's one next step for the page. Its offer ("Shall I ...?") is the AI's to make, so the page leaves it out.
    A step nobody could read has no place on the path."""
    step, go, button, say = NEXT.get(code, (None, "", "", ASK))
    sentence = TOPICS_NEXT if code == "research" else sentence
    unlinked = re.match(r"Your (.+?) account\b", sentence) if code == "link-accounts" else None
    say = "Help me link my %s account." % unlinked[1] if unlinked else say
    return {"step": step, "sentence": re.sub(r"\s*\bShall (I|we)\b.*$", "", sentence, flags=re.S) or sentence,
            "go": go, "button": button, "say": say}


def step_of(verb):
    return NEXT[_TASK[verb]][0]


def first_task(tasks, path):
    """The next step when the overview's own can wait: the first task in its own words, or else the first step with
    something left in it."""
    if tasks:
        t = tasks[0]
        code = "read-earlier" if t.get("review") == "board-details" else _TASK[t["verb"]]
        return next_step(code, "%s %d %s." % (t["verb"], t["n"], t["what"].split(" · ")[0]))
    yours = [i for i, r in enumerate(path) if r["state"] == YOURS]              # the furthest along: work in hand before new topics
    at = yours[-1] if yours else next((i for i, r in enumerate(path) if r["state"] == NOT_YET), None)
    if at is None:
        return next_step("all-set", "All set.")
    said = path[at]["detail"] or STEPS[at][1]
    return next_step("approve-topics" if at == 1 and yours else _NO_TASK[at], said[:1].upper() + said[1:] + ".")
