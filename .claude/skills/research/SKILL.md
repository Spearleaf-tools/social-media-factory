---
name: research
description: Find out what is working and what people are asking for, so a brand's content is built on real demand instead of guesses. Use when the person says "research", "what's working", "what should I post about", "what are people asking", "study this creator", "how does this account do it", "is this topic worth a video", "find YouTube outliers", "what's on Reddit about X", "what does Google show for X", "pull the facts out of this video", "mine this video", "find studies on X", "find me videos worth commenting on", "watch these accounts", or "check my watch list". Says the cost before spending anything, saves the results inside the brand's own folder, then reads them WITH the person and turns what they choose into topics. Research is for learning structure and demand, never for copying someone's words.
---

# Research

You are helping someone find out what their audience wants and what is working, then turning
that into topics for their own brand. You run every tool. They never type a command.

## The one rule that governs all of it

**Learn the structure and the demand. Never copy the words.**

Research shows HOW a strong video is built, WHAT people are asking, and WHICH topics are alive.
It is never a source of lines, titles, jokes, stories or numbers to reuse. Anything quoted in a
research file is quoted so it can be understood, and it keeps its link.

Say this once, plainly, the first time someone uses research: **they are responsible for how
they use material collected from other people's public posts**, including the rules of the site
it came from and the law where they live. Then carry on. Do not lecture.

## 1. Work out which job they need

Ask one question: **"What do you want to find out?"** Then map it yourself.

| They want to know | Job | Costs money? |
|---|---|---|
| How a short-form creator builds their videos (Instagram, TikTok, YouTube Shorts) | `creator` | a little |
| Whether a topic is worth a YouTube video right now | `youtube --keyword` | a little |
| Which of a channel's videos beat its own normal | `youtube --channel` | a little |
| What is working across all the accounts they watch, in one list | `watch-round` (section 5) | about 80 cents for 10 accounts |
| What people say, ask and complain about, in their own words (Reddit, X) | `listen` | a little |
| A "what people are asking for" report from that listening | `demand` | free |
| One ranked list of the questions people ask, from everything saved so far | `questions` | free |
| What Google shows for a question, and the follow-up questions people ask | `serp` | a little |
| The facts, numbers and lessons inside ONE video | `video` | free |
| Published studies on a question | `papers` | free |
| TikTok and Instagram videos worth leaving a comment on | `comments` (read [comment-targets.md](comment-targets.md) and follow it instead of steps 4 to 7) | about $1 |

**Ask the library how, if there is one.** If `factory.py library list` shows sources, search it once in the words
of what they want to find out (`factory.py library search "outliers validate topic smaller channels"`). It is
free. It tells you how to look, never what is true, and its words never go into a brand's folder.

If they are vague ("I don't know what to post"), start with `listen` on two or three words their
customers would use, then `demand`. That is the shortest road from nothing to a list of topics.

Always name the brand. If more than one brand exists and you are not certain which, ask.

## 2. Check it can run

The paid jobs need one key: `APIFY_API_TOKEN`. `factory.py status` tells you whether it is
there. **Never open the keys file and never ask for the key in the chat.**

If it is missing, say: "This needs a free Apify account. Apify has a free plan with a small
monthly credit, which is enough to try all of this. Add the token to your keys file and tell me
when it's done." The `setup` skill walks them through it. Meanwhile `video`, `papers`,
`demand` and `questions` need no key at all, so offer those.

## 3. Say the cost BEFORE running. Always two steps.

Every paid job is run twice, on purpose.

**First, without `--confirm`.** It prints an estimate and stops. Nothing is spent and nothing is
fetched:

    .venv/bin/python factory.py research listen --brand <id> --term "sourdough starter" --limit 60

**Tell them the price in plain words and wait for a yes:** "Listening on Reddit and X for that
will cost about 15 cents, and can't go over 36. Shall I run it?" It is an estimate, not a quote;
say so if they ask. Most jobs cost a few cents.

**Only after an explicit yes**, run the same command again with `--confirm` added.

Never add `--confirm` on your own judgement, not even for one cent. A yes to one job is not a
yes to the next one. If they change what they asked for, show the new price first.

Keep limits small. The defaults are sensible; a first look rarely needs more. One paid extra
deserves its own warning: `creator --transcripts` (Instagram only) costs roughly eighteen times
as much as the study itself. Prefer running `video` on the two or three videos that matter.

Use plain commands only: no pipes, no `&&`. Quote anything with a space in it.

## 4. The jobs

    research creator  --brand <id> --platform instagram --handle <name> [--limit 30]
    research youtube  --brand <id> --keyword "<topic>" [--keyword "<another>"] [--limit 40]
    research youtube  --brand <id> --channel @<handle> [--limit 40]
    research watch-list  --brand <id>
    research watch-round --brand <id> [--each 30]
    research listen   --brand <id> --term "<words>" [--source reddit] [--community <name>] [--since year]
    research demand   --brand <id> [--latest 3]
    research questions --brand <id> [--keywords "<export.csv>"]
    research serp     --brand <id> --query "<question>" [--query "<another>"] [--country us]
    research video    --brand <id> --source "<link or file>" [--opening-seconds 5] [--keep-every-change]
    research papers   --brand <id> --query "<question>" [--since-year 2020] [--contact-email <theirs>]

**Before `video`, ask one thing:** "Is it mostly slides or a screen, or mostly a person
talking?" For slides where numbers matter, add `--keep-every-change`: it looks twice a second and
keeps every change, so a figure is caught when it stays on screen for half a second or more. For a person talking, leave it off, or the folder fills with near-identical stills.
A long video takes a while to transcribe; tell them it will be a few minutes.

**`questions` is the place to end up.** It puts the questions from saved Google searches, saved
listening and the brand's own customers into one ranked list, and says what it dropped and why. Run
it after `serp` or `listen`, or on its own. If they have an export from a keyword tool, add it with
`--keywords` to get searches a month. **Without one the list says NO SEARCH COUNTS. Say that out
loud**: the order then shows how many places raised a question, not how many people search for it.

**`papers` and the email.** The wider search for free copies needs a contact email, and it must
be THEIR OWN, given by them. Never make one up and never reuse one from somewhere else. Without
it the search still works.

## 5. The watch list

A saved list of accounts for this brand, and one command that pulls them all and ranks every video together.

**Build it once, one yes at a time.**

1. Ask: **"Which accounts do the people who buy from you already watch?"** Start with about 10. Small and
   middle-sized accounts teach more than famous ones: a famous face pulls views whatever the topic.
2. `factory.py research watch-list --brand <id>` shows the list, and names already in the brand's own file
   that could join it. Suggest those, and others you know of. Say why for each, and never say an account
   exists, or how big it is, unless you know. Instagram gives no follower count, so ask them for the size.
3. **Each account needs its own yes.** Only then add it, one command per account:
   `factory.py research watch-add --brand <id> --handle <name> --platform instagram --same buyer --why "<why>"`
   Use `--same buyer` when the same people would buy from this brand, `--same style` when only the way the
   videos are made is close. Add `--size "<what they said>"` if they gave one. For YouTube, add
   `--videos shorts` or `--videos long`; a channel with both can be added twice.
4. To take one off: `factory.py research watch-remove --brand <id> --handle <name>`.

LinkedIn and X accounts cannot go on it. The tool says why; tell them, and offer `listen` for X.

**Pull a round. Price first, as always.** `factory.py research watch-round --brand <id>` shows the accounts, the
videos for each, the number of runs, and the estimated and highest price, and stops. Tell them, wait for
the yes, then run the same command with `--confirm`. It can take several minutes a run, so start it the way
your tool keeps a program running, and let it finish. Ten accounts at 30 videos is about 80 cents; twenty is
about $1.60. Once a month is plenty; twenty accounts every week can go past Apify's free monthly credit.

If it says accounts are **missing**, what did arrive is saved. Do not run the whole round again, which pays
twice: offer `creator` or `youtube --channel` for only the missing ones, with that price first.

**Then do two things with the round's `summary.md`, and show them the second:**

1. **Screen and name.** Go down the list. Leave out what is not one of the brand's own subjects. Give each video
   that stays a topic of three to five words, in your words, with its score and its link. A video marked too new
   to judge stays, with that mark. For same-style accounts keep how it was made, not what it was about.
2. **Group and rank.** Put the topics into 8 to 15 groups, fewer if there is not enough to fill them, strongest
   first. Beside each, say **how many different accounts** are in it. About four is proof. Mark any group that
   rests on **one account only**: it may be that account's audience, not the topic.

They choose. What they keep goes to section 7. A popular video shows people care; it never proves a claim.

## 6. Read the results WITH them

Every run lands in its own dated folder inside the brand's folder, under Inputs, then Research,
then the job's name. Tell them it is "in the Research folder inside your brand's Inputs folder"
only if they ask. **Read `summary.md` first** (for a mined video, `index.md`). Then:

- **Lead with what it means**, in two or three sentences. Not the table. "The thing people ask
  most is why their loaf is dense. Three different posts, all stuck on the same point."
- Every summary ends with a **worksheet**. Go through it with them, one question at a time. You
  do the reading; they make the calls.
- **Count, don't vibe.** For every pattern you claim, give the count on each side ("6 of the 8
  strong videos open with a question, 1 of the 8 weak ones"). If you cannot count it, do not
  claim it.
- A score or a verdict is a starting point. "Too thin to say" and "not scored" are real answers;
  never fill that gap with a guess.
- If a note says a tool **needs attention**, tell them that part of the research is unreliable
  today and why, and carry on with the rest.

### Reading a mined video

This is where exactness matters most. **A number is quoted exactly, with its time, or it is left
out.**

1. Open `index.md`. It pairs every kept still with what was being said around it.
2. **Open the stills and read them yourself.** The on-screen text is not written out anywhere,
   on purpose: a machine reading of small type gets numbers wrong. Start with rows marked as
   having a number spoken, then every new scene.
3. Fill in `FACTS.md`. Never round a number, never rebuild one from memory, never combine two
   into a new one.
4. A number that was only SPOKEN is marked "heard, check the audio at [time]". The speech model
   can hear "fifteen" as "fifty".
5. If the video gives a figure without saying where it comes from, write **source not stated**.
   That is the speaker's claim, not a fact, and it stays `unverified`.

## 7. Turn what they choose into topics

`playbooks/topics-and-pillars.md`, section 4, says how much proof is enough: how far above its channel's usual
a video has to be, and how many from different channels make a pattern. One strong video is not a pattern.

Research is only useful once it becomes something to talk about. For each idea they keep, add a
topic to the brand's topic bank (the `plan-content` skill owns the bank) and **give it a
`source_ref`** so anyone can see where it came from:

- From a demand report: `topic_candidates.json` in the report's folder already has one entry
  per theme with its `source_ref` filled in (for example
  `Inputs/Research/demand-report/2030-06-01-sourdough#t01`). Use it as it is.
- From a question list: the same file, one entry per question (`...#q01`).
- From anything else: the run's folder, as written inside the brand's folder.

A topic from research carries **the question or the structure, never the wording.** Their word
for the problem is useful in a title ("dense crumb"). Their sentences are not yours to use. The
brand's ANSWER comes from the brand's own files and what the person tells you, never from the
posts.

## 8. What never happens

- **Nothing is invented.** No made-up statistic, quote, result or source. Thin research is
  reported as thin.
- **What people say online is not evidence.** A popular complaint is a topic, not a fact.
- **A regulated brand** (health, finance, legal) gets a warning at the top of its reports. Nothing
  found in research is permission to make a claim. It goes through that brand's sign-off like
  everything else.
- **One brand's research is never used for another.** The tools refuse it. Do not work around
  that by copying folders.
- **Research stays on their computer.** It is never committed, uploaded or shared unless they ask.

## When something goes wrong

Say what happened and what you are doing about it, in a sentence or two.

| What the tool says | What it means | What you do |
|---|---|---|
| Research is not set up yet | No Apify key | Step 2 |
| Did not accept the key | The token was pasted wrong | Ask them to re-copy the whole token |
| Out of credit | The monthly credit is used up | Tell them; offer the free jobs meanwhile |
| Needs attention | A tool was renamed, repriced or changed | Run `research actors --brand <id>` and tell them which job is affected. The fix is one entry in the actor list; offer to make it |
| Took too long | The run was stopped at its time limit | Try again with a smaller limit |
| It is unclear whether a run started | The connection dropped at the wrong moment | Have them check their Apify console BEFORE you retry, so they do not pay twice |

`research actors --brand <id>` is free, needs no key, and checks every tool against its live
price. Run it if research has not been used for a few months.
