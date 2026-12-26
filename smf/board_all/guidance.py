"""guidance.py - what a page shows in full, shrinks to one line, or leaves out.

The person's choice is one entry in Mission Control's own settings file:

    "guidance": {"known": true, "closed": ["welcome", "tour", "path", "plan"], "all_tabs": true}

`decide` is the only place that turns it into an answer, for every page. A page asks about a block by name and never looks
at the choice itself (tests/test_guidance.py checks both). No entry means today's full guidance. Nothing here reads or
writes a file.
"""
from __future__ import annotations

SHOW, SHRINK, HIDE = "show", "shrink", "hide"
CLOSABLE = ("welcome", "tour", "path", "plan")              # the only four with a ×
# What "I know my way around" takes away as well as those four. Any other name is always shown.
KNOWN = CLOSABLE + ("tour-start", "mission-hint", "plan-note", "pipeline-note", "board-offer", "onboarding-lead", "summary-starters")
SHRINKS = ("path", "summary-starters")                      # one line that opens on a press, never gone
TABS = ("tab-pipeline", "tab-shoot", "tab-calendar", "tab-results", "tab-history", "tab-explore")
# A block in one of these states is shown in full, whatever it is: it needs a yes, could not be looked at, or is a problem.
ALWAYS = ("waiting", "unchecked", "wrong")

# Never closed, shrunk or hidden by any choice: each needs a yes, warns of a real problem, says what something costs, or is
# a promise about safety. It leaves only when the thing itself is settled. {name: what it is}
NEVER = {
    "bar-count": "how many things need a yes",
    "plan-example": "the line that says the example plan is made up",
    "bar-undo": "what was just done, with Undo",
    "bar-are-you-sure": "the list to say yes to before several are approved",
    "welcome-yes": "nothing goes out until you say yes",
    "home-count": "how much waits",
    "home-unreadable": "some files could not be read",
    "home-refused": "a booked post did not go out",
    "home-tasks": "each thing that needs a yes",
    "home-step-waiting": "a step that waits on the person",
    "home-step-unchecked": "a step that could not be checked",
    "home-which-files": "which files could not be read",
    "home-brands-read": "not every brand could be read",
    "home-brand-unreadable": "the brand that could not be read",
    "plan-unreadable": "the plan is not the whole picture",
    "plan-choose": "topics that wait for a choice",
    "pipeline-waits": "what waits, and its buttons",
    "pipeline-unreadable": "the pipeline is not the whole picture",
    "pipeline-cards": "cards that need a yes, with their buttons",
    "scripts-list": "the scripts to read",
    "scripts-yes": "Approve and Send back",
    "scripts-rest": "approve the rest",
    "scripts-checker": "what the checker said",
    "final-yes": "the last yes to a finished video",
    "board-waiting": "what waits, the next step and its buttons",
    "board-attention": "needs attention",
    "board-unreadable": "could not read",
    "board-work": "work that waits for a yes",
    "board-sends-nothing": "the page sends nothing anywhere",
    "calendar-unreadable": "the calendar is not the whole picture",
    "calendar-refused": "posts that did not go out",
    "history-undo": "Undo",
    "help-costs": "what a kind of content costs",
    "help-made-up": "the examples are made up",
    "settings-what-a-key-is": "what a key is, and that it is never shown",
    "settings-file": "the keys file needs a look",
    "settings-costs": "what a service costs",
    "settings-bad-key": "a key that does not work",
    "review-lost-touch": "nothing is being saved",
    "review-all-seen": "approve all that were seen",
    "review-posts": "the posts that wait",
    "review-fix": "what must be fixed first",
    "review-unverified": "facts nobody has checked, and the tick for them",
    "review-approval-gone": "an approval that no longer counts",
    "review-costs": "what posting for them needs",
    "review-posts-nothing": "nothing on the page posts anything",
    "onboarding-unread": "material that could not be read",
    "onboarding-website": "how their website is used",
    "onboarding-check": "a draft or suggestion to check",
    "onboarding-needed": "what a first post still needs",
    "onboarding-ending": "an ending that is not ready",
    "onboarding-no-password": "never asks for a password or a key",
    "summary-private": "private: do not share",
    "summary-open": "what is still open, and what is worth a look",
    "summary-costs": "what an account costs",
    "menu-costs": "what a kind of content needs, and what is not available yet",
    "guide-costs": "what the services cost",
    "guide-keys": "how keys are kept safe",
    "guide-always": "what the Factory always does",
}


def clean(said):
    """The entry with only what is known in it. Anything else, or anything of the wrong kind, counts as not chosen."""
    said = said if isinstance(said, dict) else {}
    closed = said.get("closed") if isinstance(said.get("closed"), list) else []
    return {"known": said.get("known") is True, "closed": [name for name in CLOSABLE if name in closed],
            "all_tabs": said.get("all_tabs") is True}


def decide(guidance, name, state=""):
    """SHOW, SHRINK or HIDE for one block. `guidance` is the entry as saved; `state` is what the block is about to say:
    one of ALWAYS, "done" for a finished step of the path, "empty" for a tab with nothing in it yet, or ""."""
    chosen = clean(guidance)
    if name in NEVER or state in ALWAYS:
        return SHOW
    if name in TABS:
        return HIDE if state == "empty" and not chosen["all_tabs"] else SHOW
    if name == "path-step":
        return SHRINK if state == "done" else SHOW
    if name in chosen["closed"] or (chosen["known"] and name in KNOWN):
        return SHRINK if name in SHRINKS else HIDE
    return SHOW                                             # a name nobody listed is never hidden by mistake
