---
name: grow-x
description: Optional add-on for growing one X (Twitter) account with a daily routine. Use when the person says "save this for X", "today's X posts", "grow my X account", "who should I reply to on X", "draft a reply for X" or "review my X". Keeps an idea log, writes the day's posts from real material through the ordinary writing and approval steps, checks X's own format traps, drafts replies the person posts themselves, and compares results each week. Never posts through a browser and automates nothing on X.
---

# Grow one X account

`<id>` is the brand. How X works, and what a good post looks like there: `playbooks/x.md`. Say
nothing about X's ranking that is not written there.

## "Save this for X"

`factory.py x save --brand <id> --text "<their words, unchanged>"`

For long or quoted text, save it to a file under `.factory/tmp/` and use `--file <path>`. If they have
proof (a screenshot, a result), file it first with `factory.py proof add --brand <id> ...` and add
`--proof <proof id>`. Saving an idea writes nothing public. It goes into their journal too.

## Today's posts

1. `factory.py x today --brand <id>` shows the rhythm, what is already planned, and unused ideas.
   The start is 2 posts a day with no video required. Change it only when they ask:
   `factory.py x set --brand <id> --posts 3 --video 1`
2. Write only from those ideas and recorded proof. Too little real material means **fewer posts**.
   Ask what happened lately; never pad. A thread only when the idea is a true sequence.
3. Take each idea through **the ordinary route**: plan-content, then write-posts. Use a run named for
   the day (`x-YYYY-MM-DD`), source `journal:<entry id>`, the idea's proof id, and `--platform twitter`.
   Their yes on each topic still counts. Keep `--run` and `--topic` on `posts add`, or the idea will
   show as unused. Give each topic a title no earlier one has: the title is how a post is traced to its idea.
4. Put a blank line between short paragraphs. No link in the post; a link goes in the first reply.
5. `factory.py x check --brand <id> --batch <batch>` catches X's traps: its own character count,
   a full stop glued to the next word, links, odd line breaks. `--allow-link` only when they chose a
   link in the post. Fix, then check again.
6. **review**, then **post**. Nothing goes out without their approval.

## Getting it onto X

- **By hand (works for everyone):** the **post** skill's ready-to-post folder has each approved post
  and its media. A link goes in as the first reply. After posting they send you the link, and you
  record it (check-results, `by-hand.md`). Ask them to glance at the live post: paragraphs still
  separate, no surprise link.
- **Scheduled:** only if X is connected in their Metricool account. When checked on 2026-12-23,
  Metricool sold X as an extra on paid plans at $10 a month for each X account, on top of the plan
  the Factory already needs (https://metricool.com/pricing/). Say the cost before they add it.
- **Never** post through their browser, and never automate anything on X.

**Video.** If the first frame of a clip shows in their feed as a still, look at it before posting: it
should make sense with no sound. There is no tool here that changes it.

## Replies

Their list: `factory.py x accounts --brand <id>`. Add or remove only people they name:
`factory.py x accounts --brand <id> --add @name --why "<why them>"` or `--drop @name`.

You cannot read X from here. They paste the post they want to answer. Draft two or three short
replies in their voice that add one real thing (an example, a number they have on file, a question).
No pitch, no flattery, no invented experience. Check a draft with
`factory.py x check --brand <id> --file <path>`. **They** post it.

## Weekly review

1. If they schedule, `factory.py results --brand <id>` first. If they post by hand, ask for the numbers
   of posts about a week old and save them (check-results, `by-hand.md`).
2. `factory.py x review --brand <id>` compares posts read at the same age with the middle one of the
   same kind. `--days 3` compares at three days instead.
3. Give back **one** thing to repeat, **one** to drop, and **one** test that changes a single thing.
   These are guesses from a few posts, so say so. If it says too few posts to say, say exactly that
   and stop. Ask who engaged: reach from people who would never be customers is not a win.
