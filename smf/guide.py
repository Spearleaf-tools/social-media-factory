"""guide.py - GUIDE.md is made from the same table as the menu and the status screen.

    python factory.py guide            write GUIDE.md, SERVICES.md, the "choose your AI" part of
                                       guides/start-here.html and the workflow pointers
    python factory.py guide --check    exit 1 if any of them is out of date (the tests run this)

The words that explain each section live in smf/features.json (sections[].about / .owner and
each feature's name, say, output, needs). This file only lays them out, so the guide cannot
promise something the Social Media Factory does not do.

The workflow pointers are .agents/skills/<name>/SKILL.md. Codex, Antigravity, Perplexity and others
look for workflows there; Claude and the Grok terminal look in .claude/skills, where the real ones
live. A pointer holds the same name and description and sends the reader to the real file, so there
is no second copy to drift.
"""
from __future__ import annotations

import json
import os

from smf import bootstrap, brands, keys, services, status

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUIDE = os.path.join(ROOT, "GUIDE.md")
SKILLS = os.path.join(ROOT, ".claude", "skills")
POINTERS = os.path.join(ROOT, ".agents", "skills")

# Which outside service each key belongs to, in a few words; from smf/services.json, the one price list.
SERVICE_FOR_KEY = {k: "%s (%s)" % (s["name"].split(" (")[0], s["short"])
                   for s in services.load()["services"] for k in s["keys"]}
# The same, for a feature that pays that service for something else than the usual (narration, not transcripts).
SERVICE_FOR_FEATURE = {(f, k): "%s (%s)" % (s["name"].split(" (")[0], short) for s in services.load()["services"]
                       for f, short in s.get("short_for", {}).items() for k in s["keys"]}

INTRO = """# Social Media Factory: the guide

This is the map of everything the Social Media Factory does, section by section. You do not need to read it
to use the Social Media Factory: open the folder in your AI assistant and say **start**. Read it when you
want to know what is possible, what each part needs, or how to split the work across a team.

Installing it is covered in [README.md](README.md). This guide is made from the same table the
Social Media Factory's own menu uses, so if it is listed here, it is in your copy.

## How it works, in one minute

1. **You talk, your AI assistant runs the tools.** You never type a command. Say what you want in your own
   words; the phrases under "You can say" are examples, not passwords.
2. **Everything starts from your brand.** The onboarding interview captures who you are, in your
   own words. Every post, script, picture and clip is made from that, for that brand only.
3. **It never invents.** No made-up facts, numbers, quotes, customers or results. It writes from
   your files and what you tell it. What it cannot trace to your material is labelled
   *unverified*, and you decide.
4. **Nothing goes out without your yes.** A preview sends nothing at all. You approve exact words
   and pictures; change them and you approve again.
5. **Your brand stays on your computer.** Your keys too.

## The order most people work in

**Set up** once → **onboard** your brand once → then, each time: **research** what people ask (offered
first, and you can skip it) → **write** → **edit the words** → **record** (or **make the pictures**) →
**edit the video** (or finish the pictures) → **check it is allowed to go out**, and approve it →
**publish** → **look at the results**, which feed the next round of research.

If you only post, there is no recording step. Ask **"where am I"** at any time to see each stage.

One person can do all of it. On a team, each section below says who usually owns it.

## What it costs

The Social Media Factory is free. Writing, scripts, visuals, review and the ready-to-post folder need **no
account at all** beyond the AI assistant you use. The outside services (Metricool, Apify, ElevenLabs, and OpenAI for
AI-made pictures) are optional, and your assistant tells you the cost before you sign up for any of them.

What each is for, what it costs (with the date the price was checked), how to limit what you spend,
and how to set it up step by step: **[SERVICES.md](SERVICES.md)**. Ask in the chat for **"my
accounts checklist"** and it lists only what your choices need, or say **"walk me through Metricool"** (or any
of the others) to set one up together.
"""

OUTRO = """## Words used in this guide

| Word | Meaning |
|---|---|
| **Brand** | One business or person the Social Media Factory makes content for. Each has its own folder, voice, colours, accounts and records. There is no default brand |
| **Identity** | Who is speaking inside a brand: a person (says "I") or the company (says "you" and "we") |
| **Brand kit** | The brand's colours, name stamp, fonts, logo and photos |
| **Pillar** | A subject the brand could talk about for a year |
| **Topic** | One thing to talk about this week, always pointing at where in the brand's material it came from |
| **Shape** | The structure of a post (three tips, a myth against reality, five lessons). A topic gets a different shape on each platform |
| **Job** | What a post is for: reach, trust or leads. It decides how the post may end |
| **Contract** | The brief for one post: who is speaking, to whom, the platform's rules, the shape, and every fact that may be used |
| **Sourcing** | Whether a post's facts were checked against the brand's own material: passed, unverified or blocked |
| **Batch** | A set of posts reviewed and scheduled together |
| **Drip** | The schedule rule: one subject, one account per day, rotating, so feeds never all say the same thing at once |
| **Proof** | Results, testimonials, screenshots, photos and facts, each with a source and a "may we publish this" answer |
| **Cut list** | The clips chosen from a recording: each body with its hooks, the exact words the cuts start and end on |
| **Hook** | The opening of a clip or post. In clips it is always a line the person really said |
| **Version (variant)** | One of several different-looking renders of the same clip |
| **Preview (dry run)** | Showing exactly what would be sent while sending nothing at all |

## When something goes wrong

Say **"check my setup"**. Your assistant runs a self-test that actually uses each piece, and fixes what
it finds. If a posting record, a brand file or a batch is reported as damaged, the Social Media Factory stops
on purpose so nothing goes out twice; say so in the chat and your assistant will repair it from the scheduler's own
calendar. It will never delete something to make an error go away.

## Keeping it current

Platform rules change every few months. Each rulebook in `playbooks/` carries the date it was
last researched. Ask in the chat to **"refresh the playbooks"** and your assistant re-checks each platform's
current rules with web research and updates them.

"""


def _attribution():
    """The credit line lives in LICENSE and nowhere else in the code; the guide quotes it."""
    try:
        with open(os.path.join(ROOT, "LICENSE"), "r", encoding="utf-8") as f:
            for line in f:
                if line.strip().lower().startswith("built by"):
                    return line.strip().split(". http")[0].rstrip(".") + "."
    except OSError:
        pass
    return ""


def _needs_line(feature):
    needs = feature.get("needs", {})
    parts = []
    services = []
    for k in needs.get("keys", []):
        s = SERVICE_FOR_FEATURE.get((feature.get("id"), k)) or SERVICE_FOR_KEY.get(k, k)
        if s not in services:
            services.append(s)
    if services:
        parts.append("an account: " + "; ".join(services))
    if "video" in needs.get("tiers", []):
        parts.append("the video tools (a second download; your assistant installs them when you first ask for video)")
    if needs.get("brand"):
        parts.append("an onboarded brand")
    for k, what in (needs.get("optional_keys") or {}).items():
        parts.append("%s only for %s" % (SERVICE_FOR_KEY.get(k, k).split(" (")[0], what))
    parts.extend(needs.get("extras", []))
    return ", ".join(parts) if parts else "nothing"


def build():
    data = status.load_features()
    out = [INTRO]
    n = 0
    for section in data["sections"]:
        features = [f for f in data["features"] if f["section"] == section["id"] and f.get("built")]
        if not features:
            continue
        out.append("---\n\n## %d. %s\n\n%s\n\n**Who usually owns it:** %s\n" % (n, section["name"], section["about"], section["owner"]))
        n += 1
        for f in features:
            out.append("### %s\n" % f["name"])
            out.append("- **You can say:** %s" % ", ".join('"%s"' % s for s in f.get("say", [])))
            out.append("- **You get:** %s" % f["output"])
            out.append("- **It needs:** %s" % _needs_line(f))
            tools = "skill `%s`" % f["skill"]
            if f.get("verbs"):
                tools += "; commands " + ", ".join("`%s`" % v for v in f["verbs"])
            out.append("- **Behind it:** %s\n" % tools)
    unbuilt = [f["name"] for f in data["features"] if not f.get("built")]
    if unbuilt:
        out.append("---\n\n## Not in this copy yet\n\n" + "\n".join("- %s" % u for u in unbuilt) + "\n")
    out.append("---\n\n" + OUTRO)
    credit = _attribution()
    if credit:
        out.append("---\n\n" + credit)
    return "\n".join(out).rstrip() + "\n"


USAGE = """
python factory.py guide            write GUIDE.md, SERVICES.md and the workflow pointers in .agents/skills
python factory.py guide --check    only check they are current (exit 1 if one is out of date)
"""


# In every pointer this file has ever written. A file without it is the person's own workflow.
MADE_HERE = "Made by `factory.py guide`."
KEPT = "SKILL.yours.md"


def pointers():
    """{pointer file: what it should say}, one for every workflow in .claude/skills."""
    out = {}
    for name in sorted(os.listdir(SKILLS)):
        text = _current(os.path.join(SKILLS, name, "SKILL.md"))
        found = [line for line in text.split("\n---", 1)[0].splitlines() if line.startswith("description: ")]
        if not found:
            continue
        # Quoted, because a description with ": " in it is not valid in a stricter reader's header.
        about = json.dumps(found[0][len("description: "):].strip(), ensure_ascii=False)
        out[os.path.join(POINTERS, name, "SKILL.md")] = (
            "---\nname: %s\ndescription: %s\n---\n\n"
            "Open `.claude/skills/%s/SKILL.md` (from the top of this project folder), read all of it, and follow it\n"
            "step by step. Files it mentions without a folder are beside it. The rules in `AGENTS.md` always apply.\n\n"
            "%s Do not edit this file; edit the one it points to.\n" % (name, about, name, MADE_HERE))
    return out


def _left_over(wanted):
    """Pointer files made here whose workflow is gone. A workflow somebody wrote themselves is never one."""
    if not os.path.isdir(POINTERS):
        return []
    there = [os.path.join(POINTERS, name, "SKILL.md") for name in sorted(os.listdir(POINTERS))]
    return [p for p in there if p not in wanted and MADE_HERE in _current(p)]


def _current(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def main(args):
    opts, _words, rc = bootstrap.read_options(args, "guide", USAGE, flags=("--check",))
    if rc is not None:
        return rc
    text = build()
    services_text = services.markdown()           # SERVICES.md: the outside services, from smf/services.json
    page = _current(services.START_HERE)
    start_page = services.start_here(page)        # its "choose your AI" part, from the same file
    wanted = pointers()
    if opts.get("--check"):
        stale = [name for name, path, want in (("GUIDE.md", GUIDE, text), ("SERVICES.md", services.MARKDOWN, services_text),
                                                 ("guides/start-here.html", services.START_HERE, start_page))
                 if _current(path) != want]
        if _left_over(wanted) or any(_current(path) != want for path, want in wanted.items()):
            stale.append("the workflow pointers (.agents/skills)")
        if stale:
            print("%s out of date. Run: python factory.py guide" % (" and ".join(stale) + (" are" if len(stale) > 1 or "pointers" in stale[0] else " is")))
            return 1
        print("GUIDE.md, SERVICES.md, the Start Here page and the workflow pointers are up to date.")
        return 0
    brands.write_text_atomic(GUIDE, text, newline="\n")
    brands.write_text_atomic(services.MARKDOWN, services_text, newline="\n")
    brands.write_text_atomic(services.START_HERE, start_page, newline="\n")
    for path, want in wanted.items():
        theirs = _current(path)
        if theirs and MADE_HERE not in theirs:
            kept, n = os.path.join(os.path.dirname(path), KEPT), 1
            while os.path.exists(kept):                         # an earlier one is never written over
                n += 1
                kept = os.path.join(os.path.dirname(path), KEPT.replace(".md", "-%d.md" % n))
            brands.write_text_atomic(kept, theirs, newline="\n")
            print("There was a workflow of your own under the name '%s', which the Factory uses itself. Yours is kept beside "
                  "it as %s." % (os.path.basename(os.path.dirname(path)), os.path.basename(kept)))
        brands.write_text_atomic(path, want, newline="\n")
    for path in _left_over(wanted):
        os.remove(path)
    print("Wrote GUIDE.md (%d lines), SERVICES.md (%d lines), the Start Here page and %d workflow pointers."
          % (text.count("\n"), services_text.count("\n"), len(wanted)))
    return 0
