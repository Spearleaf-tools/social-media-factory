---
name: check-results
description: Find out whether scheduled posts really went out and how they performed. Use when the person says "did my posts go out", "check my posts", "how did last week do", "what's working", "show me my numbers", "why didn't that post", "how did my last videos do", "is that good for me", or a day or two after scheduling. Also "is every channel all right", "is anything running out", "check my channels every morning". Also when they posted by hand from a ready-to-post folder: "I posted these", "here are my numbers". Also "which posts bring leads", "did anyone visit my website from that post", "here is my analytics export". Only ever reads from the scheduling service. Also settles any send whose outcome was unclear, so nothing is ever posted twice.
---

# Check results

A scheduler saying "accepted" is not a network saying "published". Accounts get disconnected,
videos get refused, a login expires. This skill looks, and tells the person what it found in
plain numbers. It only ever **reads** from the scheduling service.

Checking what went out and fetching numbers needs the Metricool key. **People who post by hand
from a ready-to-post folder need no key:** they tell the Factory which posts went up and type in
their numbers. Read `by-hand.md` in this folder for that.

## Run it

`factory.py results --brand <id>` does four things (`--days 30` by default; `--only` runs one):

1. **Settles unclear sends.** Any post whose send never got a clear answer is looked up on
   Metricool's own calendar: there means it is marked as scheduled, not there means it is freed
   to send again. Until this runs, those posts stay parked, which is how a double post is avoided. A post being taken back is settled here too: "not booked
   any more" (it needs approving again) or "NOT taken back" (say so, and why).
2. **Did it go out?** Posts whose time has passed but which the network refused, each with the
   network's reason. "Could not look" is reported as exactly that, never as "all fine". An account that was connected
   to another page or profile since it was linked is left out of all of this and named: ask whether that change is right.
3. **Saves the numbers on this computer.** Schedulers only keep a short window of post results.
   Each run adds to a permanent local record inside the brand's folder. Nothing is ever rewritten.
   It does this every morning by itself once an account is connected: `channels.md`, "The morning pull".
4. **The summary.** Plain numbers per account: what went out, views, saves, shares, comments,
   the three most viewed and the three least viewed. Posts up less than two days when measured,
   and posts with no view count, are left out of the least viewed, and the summary says how many.
   When there are video posts with numbers, it ends with the last ten scored against the brand's own usual (next section).

## How to report it

Lead with what it means, not with a table.

- "All 12 went out. Two did clearly better than the rest, both about fixing a dense loaf."
- "Nine went out. Three Instagram posts were refused because the Instagram account is
  disconnected in Metricool. Reconnect it there and I will reschedule them."

Then one or two numbers they can act on, and what you suggest doing next. Never pad with
telemetry. If a number is missing for a platform (some networks do not report saves through the
scheduler), say it is missing; do not estimate it.

## How the last videos did against their own normal

The end of the summary (`--only summary` shows it without fetching anything) gives each of the last
ten videos a score: 1.0x is their usual, 2.0x is twice it, 0.5x is half.

- **Usual** is the middle view count of all their saved videos on that account, never another
  brand's and never another platform's. Say "your usual", and give the real views beside the score.
- **One video on several platforms counts once.** Its score is the average of its platforms' scores.
- **Standout** means at least 5 times their usual. **Weakest** is the lowest of those shown. If
  nothing stood out, say so.
- **Judged** means up at least 7 days when its numbers were taken, with a view count, on an account
  that has at least 5 such videos. Photos, carousels and stories are not scored.
- **"Not enough yet" is the answer, not a problem to work around.** Say how many of the 5 videos
  needed there are and what is missing. Never work out a score yourself from the other numbers.
- If videos were left out (too new, no view count, no usual yet, or not made through the Factory),
  say so in one sentence.

Say it like this: "Your dense loaf video did about six times your usual on Instagram: 7,200 views
where you normally get 1,200. The oven tour was the weakest, at about half." Then stop: one good or
bad video does not prove why it happened, so do not give a reason or a change to make as if the
scores showed it.

To say what comes next, run `factory.py posting --brand <id> --json` and offer its one next step
(the post skill's `where-am-i.md` says what to offer for each answer).

## Which posts bring business?

The summary also lists website visits and leads per post, once the person has brought them in from their own
website analytics or told you them. When there are none it says so in one line: offer it once, in plain words.
How to bring them in, how to report them, and what they cannot see: `website-visits.md` in this folder. A visit
is not a lead, and a number nobody gave is not zero.

## Is every channel all right?

`factory.py channels --brand <id>` (or `--all` for every brand) looks at **every** post on each linked
account, whoever booked it: refused, stuck, waiting for a confirmation in the app, nothing booked
tomorrow, and how far ahead each channel is booked. Use it for "is anything wrong" and "am I running
out". How to read the answer, and how to run it every morning: `channels.md` in this folder.

## If something was refused

Tell them the network's reason in plain words and what fixes it. The results name each refused post by its id.
Once the cause is fixed (for example the account is connected again) and they have looked on the network that the
post really is not there, give that same post a new time: post skill, `change-a-post.md`, "The network refused it".
Never make a second post with the same words for it. It is always a preview and a new yes. Never resend automatically.

## If a send cannot be settled

Very rarely the calendar cannot tell two posts apart. The post stays parked. Ask the person to
look in Metricool and tell you whether it is there, then record their answer:
`factory.py results --brand <id> --settle <post id> --arrived yes --confirm`
or the same with `--arrived no`. This changes only this computer's record. For a post that was being taken back, read "When the answer is
unclear" in the post skill's `change-a-post.md` first: they must look on the network itself too.

## Turning results into better content

After a few weeks there is enough to learn from. Look for what the best posts share (the
subject, the shape, the first line, the kind of picture) and say it as **one** thing to try more
of next week. Feed that into **plan-content**. For short-form video, the **write-scripts**
skill's audit does this properly, one variable at a time, and the test it proposes reaches the next plan by itself.

This runs when they ask. The Factory does two things every morning by itself once an account is connected: save the
numbers, and the channel check (both in `channels.md`). Neither writes a report. If they want one every morning, and
the app you run in can schedule a task, offer one that says "check my results for <brand>". If it can't, say so.
