---
name: post
description: Get approved posts and finished videos out. Use when the person says "schedule these", "post the approved ones", "send them to my accounts", "save them so I can post by hand", "make me a ready-to-post folder", "link my accounts", "I have new shorts to schedule", "one short a day", or asks about the TikTok test-and-promote loop. Also "where am I with posting", "what's going out this week", "is anything stuck", "what's next". Also "bring in my old posts", "I used another tool before", "don't post anything twice", "post it anyway". Also "take that post back", "don't send Thursday's post", "move it to Monday", "I already deleted it in Metricool". Also "add a first comment to every post", "put our link in the first comment". Always shows exactly what would go out and sends nothing until the person says yes. Works with no account at all by saving a ready-to-post folder.
---

# Post

Two ways out. Both only ever take posts the person has **approved**, exactly as approved.

| | Needs | Good for |
|---|---|---|
| **A ready-to-post folder** | nothing | Posting by hand, or handing to someone who does |
| **Scheduling through Metricool** | Metricool's Advanced plan or higher, and its two key values | Set it and leave it |

If they have no Metricool key, do not send them to buy a plan. Offer the folder. If they want
scheduling, **say the cost first**, then use **setup** to add the key.

## The rule of this skill

**Preview, then an explicit yes, then send.** Every command here previews unless you add
`--confirm`. A preview makes no changes anywhere: nothing is uploaded, nothing is drafted,
nothing is scheduled. You never add `--confirm` until the person has seen the preview in plain
words and said yes to it. "Schedule them" at the start of the conversation is not that yes.

## A. The ready-to-post folder

`factory.py export --brand <id>` (add `--check` to see what would be written without writing).

It writes a dated folder inside the brand's Output, under ready-to-post: one subfolder per
post in posting order, with the exact words, the pictures numbered in order, alt text and first
comment when there are any, a schedule sheet, and a plain read-me that says where to paste what
on each network. Running it twice never duplicates anything. Tell them where the folder is, the
way they would find it, and offer to open it. Then say: "Once they're up, tell me which ones and
send me their links, and I'll keep track of how they do" (see check-results, `by-hand.md`).

### A finished video, posted by hand

For a finished clip or any other video, when they have no scheduling service. Costs nothing.

1. For each video, and each network they want it on (one the brand posts on), add it as a post. `--draft` is the text
   file with its words; a clip that was delivered has one beside it, in the brand's video inbox:
   `factory.py posts add --brand <id> --batch <batch> --identity <identity> --platform instagram --draft "<words file>" --media "<video file>" --media-type reel`
   Use `--media-type reel` for Instagram and Facebook. Leave it out for the other networks. Fix what it says is wrong.
2. `factory.py posts schedule --brand <id> --batch <batch> --start <YYYY-MM-DD>` gives each one a day.
3. They look at them and say yes in **review**. An OK on the page of finished videos is not that yes: this one
   covers the words too.
4. `factory.py export --brand <id>` puts each approved one in the ready-to-post folder, the video and its words together.

## B. Scheduling

**First time only: switch scheduling on, then link the accounts.** Every new brand starts with no scheduling
service, and adding the Metricool key does not change that. Once they have agreed to the cost, save
`{"accounts": {"provider": "metricool"}}` in a small file under `.factory/tmp/` and run
`factory.py update-brand --brand <id> --answers <that file>`. It needs no key and sends nothing. Then link:
`factory.py accounts --brand <id>` lists the brands in their Metricool account and which
networks each has connected. Ask which one is **this** brand. Then ask which voice posts where,
and save it: `factory.py accounts --brand <id> --provider-brand-id <id from the list> --map person=instagram,linkedin --map company=facebook --confirm`.
**Never guess a match from a similar name.** If a network is not connected in Metricool, they
connect it there; the Factory cannot. An account that is not linked is simply not posted to.
Saving the link also fetches the numbers and bookings that are there already, and switches on the morning pull. Tell
them so in one sentence, with whatever it printed about it (**check-results**, `channels.md`, "The morning pull").

**Also the first time:** ask whether they posted before the Factory, from another tool or by hand. If
so, bring those posts in first, so nothing goes out twice: `older-posts.md` in this folder.

**Then, each time:**
1. `factory.py schedule --brand <id> --batch <batch>` previews each post in full: its words, its pictures or
   video, the account, the time and any first comment. Show them those words, and tell them,
   plainly: how many posts, to which accounts, on which days and times, and **anything held back
   and why**. The gates, each with its own plain reason: not approved; changed since it was
   approved; a rule broken; the time is in the past; facts unverified and not acknowledged; a
   picture missing or not cleared for publishing; an account not linked or not connected; **it
   already went out, or is already booked, on that account**, with the day and the place. That last one
   is the person's decision, and so is every line marked LOOKS LIKE: ask about each one before
   you go on (`older-posts.md`). Read out every line that says WILL NOT BE SENT too: the preview names
   what they approved that scheduling cannot pass on. SAME TIME means another post is booked on that account at that
   very minute: ask whether that is meant, or give one of them another time.
2. Fix what they want fixed (an expired time means re-planning the days with
   `factory.py posts schedule`; a changed post means another look in **review**).
3. When they say yes to what you described: the same command with `--confirm`. For a first run
   with a new account, suggest `--limit 2`, check those two appear in Metricool, then send the rest.
4. Report what was scheduled and what was not, in one short list.

**If a send comes back unclear** (the connection dropped at the wrong moment), that post is
parked and will not be retried by guesswork. Run `factory.py results --brand <id> --only reconcile`:
it looks at Metricool's own calendar, marks the ones that arrived, and frees the ones that did
not. Then preview and send again. This is what makes a double post impossible.

## C. One short a day, from a folder of finished videos

Finished videos go in the brand's video inbox (by default the Edited folder inside the brand's
Inputs; any folder can be set in the brand's settings, including one inside a synced drive).
This part needs a scheduling service. Without one, use "A finished video, posted by hand" above.
**List that folder as it is now, every time you plan.** Editors add and replace files, so never plan from
an earlier list or from memory.
A description sits next to each video as a text file with the same name; add the platform to the
name for a platform-specific one (`my clip.tiktok.txt`). A video with no description is listed
as needing one. **Look for one that already exists first** (beside the video, or in the brand's folder of
scripts and captions, under the video's name) and use it as it is. Only when there is none, write it from the
video's transcript, in the brand's voice, with the same no-inventing rule, and save it beside the video.

`factory.py shorts --brand <id>` previews a plan: one short per day per account, carrying on
after whatever is already booked, never the same video on two accounts on the same day. Long
horizontal videos are routed as YouTube videos, never as shorts. `--per-day tiktok=3` raises one
platform; when a day has more shorts than posting times, they go out at least an hour apart. `--save` writes the plan as a batch, which goes through **review** like everything
else, then `factory.py shorts --brand <id> --send <batch>` previews the send and `--confirm`
sends it.

With a scheduling service, always add `--check-calendar`. It also counts what was booked outside
the Factory: each such post takes one of that day's places. A video that already went out on an account
is listed as HELD with the day, and one that only resembles an earlier post as LOOKS LIKE.
A network can have a weekly limit in the brand's settings (`video.shorts_per_week`, for
example `{"linkedin": 2}`), Monday to Sunday. 0 keeps shorts off that network. There is none unless they ask for one.
A brand whose accounts must not mirror each other lists those networks in `accounts.one_account_per_clip`
(for example `["instagram"]`): there, a clip goes to one of its accounts only, and every send checks it.
For LinkedIn, suggest one or two a week and set it if they agree: without a limit it gets a short a day, and
`playbooks/linkedin.md` advises three to five posts a week in all.

## D. Test on TikTok, promote the winner (advanced, off by default)

Only if the brand's settings turn it on (`video.test_and_promote`). It posts **every version of
a clip** to one TikTok account, staggered, waits a day for results, picks the winner by a rule
it shows you (a minimum number of views, then views per hour, then saves and shares), and
schedules the winner to the brand's other accounts. Each step previews first and needs its own
yes: `factory.py promote --brand <id> --step test`, later `--step results`, `--step decide`,
`--step winners`. When the setting is switched off, batches it saved earlier are held, whichever command sends them.

Say this plainly before they turn it on: **it posts the same clip several times on purpose.**
That is the point, and it is not for everyone. Each version needs its own description so results
can be matched exactly. It never guesses which result belongs to which version.

Versions of one clip share a name, then two underscores and the version: `rye-loaf__a.mp4` and `rye-loaf__b.mp4`,
each with its own description beside it (`rye-loaf__a.txt`, `rye-loaf__b.txt`).

## Links to their website

A full link (starting with https://) to the brand's own website gets a tag when the post is made, so their website
analytics can say which post a visit came from. It is there when they review the post, and approval covers it.

- **On by default,** because without it nobody can tell which posts bring business. The cost is a longer address.
  X and LinkedIn shorten what a reader sees; on others, such as Facebook, all of it can show.
- **Where:** the caption, thread and first comment on Facebook, LinkedIn, X, Threads, Bluesky and long YouTube
  videos, and the separate link field everywhere. Not in the words on Instagram, TikTok or YouTube Shorts,
  where nobody can tap a link.
- **Never:** another site's link, a link the person tagged themselves, or a post that is already approved.
- **Left out when it would not fit** (mostly X): adding the post says so.
- **The website is the one in the brand's settings.** If that is empty, nothing is tagged. An address typed without
  https:// is left alone.
- **They do not want it:** set `accounts.tag_website_links` to `false` in the brand's settings. Posts already made
  keep their tags.
- **A scheduled post does not send the separate link field, or the alt text of a picture.** They only go into a
  ready-to-post folder. For scheduling, put the link in the words or the first comment, and add the alt text on the
  network once the post is out.
- **Stories are scheduled on Instagram only.** A story for another network is held: post it by hand.

What the tags show: check-results, `website-visits.md`.

## Afterwards

Offer **check-results** a day later: a scheduler accepting a post does not mean the network
published it.

## When you need more

- They ask where they are, what is going out this week, or whether anything is stuck: read `where-am-i.md`.
- They posted before the Factory, or something is held because it already went out: read `older-posts.md`.
- They want a scheduled post taken back or moved, a post saved to put up by hand moved to another day, or already
  deleted one in Metricool: read `change-a-post.md`.
- They want the same first comment on every post, or on posts already scheduled: read `first-comment.md`.
- TikTok is involved (a send, a preview, test-and-promote or its results): read `tiktok-findings.md`.
