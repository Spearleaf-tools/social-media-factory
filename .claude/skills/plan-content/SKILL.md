---
name: plan-content
description: Decide what a brand should post about. Use when the person says "Plan my next 30 days of content", "plan my month", "plan my week", "what should I post about", "give me topic ideas", "I don't know what to talk about", "plan content for ...", or before writing when no topics have been approved. Also the owner's thinking journal ("save this", "add that to my journal", "keep this private", or whenever they think out loud about their subject), their influences ("who inspires me", "who should I learn from"), and the daily spark ("daily spark", "give me today's question", "keep me in flow", "prompt me every day"). Proposes topics from the brand's OWN pillars, audience questions, offers, facts and proof, gets the person's approval topic by topic, then plans which platform gets which angle, with which visual and which ending.
---

# Plan content

Topics are decided **before** anything is written, and the person decides them. You propose;
they approve, cut or ask for a change. Nothing is written from a topic they have not approved.

## The rule

Every topic comes from the brand's own material and carries a pointer to where (`source_ref`).
You do not invent topics from general knowledge of their industry, and you never invent a
customer, a number or a story to make a topic work. If the material is thin, say what is missing
("you have no audience questions recorded yet; tell me three things customers ask you") and get
it from them. That is the fastest way to better topics.

## 1. Read the brand

`factory.py topics inputs --brand <id>` prints one page: the business, pillars, audience
problems and real questions, what they teach, how buyers buy, how much they can keep up, offers, verified
facts, proof, and every topic they already had, week by week. Read it yourself. It labels every line a topic
can come from with the pointer to use as `source_ref`. Never propose a topic from that last list again, unless
they ask for it.

**They ask to make a winner again?** Ask two things first, one at a time: did it bring the right people, and do they
want to be known for it? Two yeses, and you add it in step 3 with `--repeats "<the earlier one>"`: a topic's id from that
list, or a script as `<batch>/<number>`. Keep the topic and the shape and find a new example in their own material. If
one made again wins too, change the topic or the shape, never both. It needs their yes like any other topic: tell them it is
made again on purpose, and from what. Somebody else's winner is never a repeat: take its topic only.

If the page opens with what the last review said to test (`last_review`), start there: tell them the test and which
batch it came from, and ask whether this plan should carry it. It is their choice, and never a topic's source.

**No pillars yet?** Do [pillars.md](pillars.md) first: you suggest one table, they correct it. If they would rather go on, go on.
Pillars marked FOCUS come first, and what stands under a pillar (phrases to use, always, never) holds for every topic in it.

If they bring their own topic ("write about our new class"), skip to step 3 with that topic.
You still look in the inputs for the facts and proof that back it up.

## 2. Propose

**Ask how before you propose what.** Read `playbooks/topics-and-pillars.md`. If `factory.py library list` shows
sources, also run the search it gives for the step you are on, plus one in the words of this brand's own
problem. Both are free. They tell you how to choose, never what to choose: a library is not a topic's source,
and its words never go into a title or a brand's folder.

Offer about ten topics as a short plain list: a working title, one line on why this audience
cares, and which pillar it sits under. Spread them across the pillars. Favour real questions
the audience asks: each one is a topic that already has demand. Put each one through the last check in
the playbook (section 6) first, and leave out what fails. For a video, offer the idea (topic, format and
angle), not only the topic, and say if nobody has checked the demand.

If they have no pillars yet, say so and offer to find them first, with section 2 of the playbook and their
own answers. They pick. Never save a pillar they have not said yes to.

**Research comes first, and they can skip it.** Before proposing, read the `research` stage in
`factory.py posting --brand <id> --json`. If it is not "done", offer it once, in one line: "Shall I
look at what people are asking first? Free: your saved files and a web search. Paid: a Google or
Reddit search, and I show the price first. Or skip it." "Skip it" is a full answer: carry on, and do
not ask again in this conversation.
- Free: `factory.py research questions --brand <id>` ranks the questions already saved, and the
  **talking-points** skill does web research with named sources. Neither needs a key.
- Paid: the **research** skill. It shows the price and waits for a yes every time.

When research is there, use it: `topic_candidates.json` in the newest question list or demand report
has each `source_ref` filled in. Use it as it is with `topics add`.

## 3. Get a decision on each

Pick a short run name. A week is named for the date it starts on: the year, the month, then `week1` for
a start on the 1st to 7th, `week2` for the 8th to 14th, `week3` for the 15th to 21st, `week4` for the
22nd to 28th and `week5` for the 29th on. A week starting October 5, 2026 is `2026-10-week1`. Keep
exactly that form, so the weeks stay in order. For each topic they like:
`factory.py topics add --brand <id> --run <run> --title "<title>" --source-ref "<pointer>" --pillar <pillar>`
Add `--lane news` for anything timely (it skips the drip and goes out at once) or `--lane opinion`
for a stance that needs no receipt. Add `--proof PRF-0003` to tie it to proof items.

`topics list --brand <id> --run <run>` shows each topic with its id. Then record their decision, one of:
- `factory.py topics approve --brand <id> --run <run> --id <topic id>`
- `factory.py topics cut --brand <id> --run <run> --id <topic id>`
- `factory.py topics revise --brand <id> --run <run> --id <topic id> --note "<what to change>"`

After a `revise`, rework only that topic and show it again. Save the new version in its place, never as
a second topic: `factory.py topics add --brand <id> --run <run> --replaces <topic id> --title "<new title>"`
(add `--source-ref` or `--pillar` only when they change too). Then record their decision on it. Finish with
`factory.py topics check --brand <id> --run <run>`: it refuses any approved topic with no
source, and names each pointer that leads nowhere. Fix those before you plan.

Three approved topics is a good week for one person. More is fine.

## 4. Plan the week

`factory.py plan --brand <id> --identity <identity> --run <run>` gives every approved topic:

- a **different angle (shape) on each platform**, so LinkedIn, Instagram and Facebook each get a
  real post, not one post copied three times;
- a **job** for each slot (reach, trust or lead-gen), mixed so it never asks for the sale three
  times running;
- a **visual kind** that rotates from polished to raw so the feed does not look the same every
  day. A brand with no photos of its own is only given visuals the Factory can draw;
- an **ending** that fits the job: reach asks for a save or a share, trust asks for nothing,
  lead-gen points at one of the brand's real offers.

Show them the plan as a small table in plain words and ask if it looks right. Change what they
want changed. If the brand has two identities (a person and the company), plan each.

If `plan` warns that the platform rules are old, tell them once: "My platform rulebooks were
last checked in <month>. Want me to refresh them first?" Refreshing means re-checking each
platform's current rules with web research and updating the files in `playbooks/`.

## 5. Hand off

"Your week is planned. Shall I write the posts?" Then use **write-posts**.

## The next 30 days

"Plan my next 30 days of content", "plan my month" and "a month of content" all mean **four weekly
runs**, made one after another with the steps above. There is no separate month plan.

1. **Set the four weeks.** The first starts next Monday unless they name another day; each one after
   starts seven days later. Name every run from its own start date (step 3), so a month or a year can
   change part way: starting December 28, 2026 they are `2026-12-week4`, `2027-01-week1`,
   `2027-01-week2` and `2027-01-week3`. Tell them the four start dates in one line and carry on.
2. **Look for weeks already started:** `factory.py topics list --brand <id> --run <run>` for each of the
   four. A week that has topics counts as one of the four: keep them, finish only what is missing, and
   never add a second set.
3. **Read the brand and offer research once** (steps 1 and 2), not once a week.
4. **Then take one week at a time through steps 2, 3 and 4:** about five topics offered, their decision on
   each, the check, the plan for every identity, and their yes to it. Only then start the next week.
   Spread the pillars across the month, and never use a topic in two weeks.
5. **If the material runs out, stop there.** Say which weeks are planned and what you need from them for
   the rest. Never repeat or invent a topic to fill a week.

Finish with one line for each week, then: "Your next 30 days are planned. Shall I write the first week's
posts?" Write one week at a time with **write-posts**, giving it that week's run.

## The thinking journal

Owners think out loud in the chat. That thinking is the best topic material there is, so keep it.

**When to offer.** When the owner says something about their subject in their own words (a view,
a story, a half-formed idea, a "what I really believe is..."), ask once, briefly: "Want me to save
that to your journal?" Don't ask after every message, and never about something you wrote. If they
say "save this", save it without asking again.

**How to save.** Their words exactly as they said them: same spelling, same rough edges, same
lowercase. Never tidy, summarise, join sentences or fix typos. If you aren't sure which words they
mean, show them what you'd save and ask.
- Short: `factory.py journal add --brand <id> --text "<their words>"`
- Long, or more than one line: write their words to a file under `.factory/tmp/` and use
  `--text-file <file>` instead of `--text`.
- Their answer to a question you asked: add `--asked "<your question>"`. The question is kept apart
  from their words.
- Anything they say is private, or anything personal about other people, money, health or plans
  not yet announced: add `--private`, and ask if you're not sure. Private entries never reach
  planning or a post. `factory.py journal private --brand <id> --id <entry id>` (or `public`)
  changes it later.

**Never save your own words as theirs.** A summary, a suggestion or a question of yours is not
their words. If something of yours is worth keeping (a list of influences to explore, today's
question), save it with `--note-from-claude`, which labels it as yours. Paraphrasing them and
saving the paraphrase as theirs is the one thing this journal must never do.

Tell them in one line what was saved: "Saved to your journal (Oct 23, entry 2)."

**In planning.** `topics inputs` shows each public entry with its date and a pointer such as
`journal:2026-10-23-2`. Use that pointer as the topic's `source_ref`. Older, hand-written journal
pages show as "older notes": cite them as `Brand/journal.md` and quote only what is in quotation
marks. A topic can't come from a private entry; the tools refuse it.

`factory.py journal list --brand <id>` shows them their whole journal, private entries included.

## Influences

If the brand has influences (the people who inspire the owner), `topics inputs` lists them. They
are good for two things:

- **Subject areas.** What they talk about hints at what the owner cares about. Look up what each one
  actually covers (their own sites and shows, with links; never from memory), match those subjects
  to the owner's pillars and audience questions, and propose topic areas from the overlap.
- **Structure and format.** How they open, pace and lay out a piece.

Never their words, titles, catchphrases, frameworks or signature ideas. "Flow at work" is a subject;
someone's named framework for it is theirs. Never present their ideas as the owner's, and never
name them in a post unless the owner asks.

**An influence is never a topic's source.** For each topic area, ask the owner one question about
where **they** stand, save their answer to the journal (`--asked "<question>"`), then add the topic
with that entry as its source and the influence noted:
`factory.py topics add --brand <id> --run <run> --title "<title>" --source-ref journal:<entry id> --inspired-by "<name>"`
A topic with `--inspired-by` can be proposed before they answer, but it can't be approved until it
points at their own words in the journal. Save your list of topic areas with `--note-from-claude`.

**Suggesting more.** If the owner wants people to explore, offer three to five, each with one line
on what to look at (a format, a structure, a way of opening). Label them every time as
**suggestions from their AI assistant**. Don't add them to the brand settings or present them as the owner's
influences. If the owner wants the list kept, save it with `--note-from-claude`. Only the owner
adds someone to their own influences, during onboarding or by telling you. A change to the
settings goes through the **onboard-brand** skill.

## Daily spark

One fresh thing and one good question a day, so the owner always has new material. Read
[daily-spark.md](daily-spark.md) and follow it.
