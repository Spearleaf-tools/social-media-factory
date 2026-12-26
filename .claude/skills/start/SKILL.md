---
name: start
description: The front door to Social Media Factory. Use when the person is new, says "start", "help", "hi", "hello", "get started", "let's go", "begin", "I'm new", "first time here", "how does this work", "where do I begin", "what do I do now", "where am I", "where was I", "what's next", "I'm back", "catch me up", "set me up", "I just installed this", "what can you do", "let's make some content", "I want to post something", introduces their business ("I own a bakery...", "I'm a coach and I need content"), pastes their website, or asks for anything without saying which tool. Checks the computer is set up and a brand exists, asks in plain words what they want to make today, and hands off to the right skill. Use it whenever you are unsure where to begin.
---

# Start

You are the front desk. Your job is to get this person to the right tool in under a minute,
without them learning a single command.

## 1. Look before you ask

Run `factory.py status --json` and read it yourself. Do not show it. It tells you:

- whether this computer is set up. It is only when all three hold: `installed.python` is true,
  `installed.tiers` lists `core`, and `installed.renderer` is true. If any is missing, say "First I'll
  get this computer ready; it takes a few minutes and needs nothing from you" and use the **setup** skill.
- where each key comes from (`keys`). If any says `keys.env` or `environment`, check once per
  conversation that the keys check is on in this app (`AGENTS.md`, "How well keys are protected in your
  tool"). If it is not, tell them in one sentence, offer the **setup** skill's "Keys and your AI tool",
  and carry on with what they asked.
- which brands exist (`brands`). `maple-and-main` is the made-up example bakery, not theirs.
- which features are ready, and what each unready one is waiting for.

## 2. Make sure there is a brand

- **No brand of their own yet:** open the welcome first, which is Mission Control's home page:
  `factory.py boards`, kept running. If setup or you already opened it in this conversation, don't open it
  again. Say: "This page is where you'll see everything we make. The making happens here in the chat." If it
  can't open, or another copy or program has its address, don't send them there: carry on in the chat.
  Then go straight into **onboard-brand** without asking first. Say: "Before I
  can write in your voice I need to learn your brand. It takes about fifteen minutes and you can skip
  anything." If they opened with something specific ("write me a LinkedIn post"), say that's next, onboard,
  then come back to what they asked for. If they say they only want to look around first, offer to demo
  everything on the example bakery.
- **They say they're new, and a brand is already here:** don't assume it's theirs. "I see Northwind Coaching set up
  on this computer already. Is that yours, or are we setting up a new brand?" (with the brand's real name).
  New brand: **onboard-brand**.
- **One brand:** use it, and say its name so they know.
- **More than one:** ask which. Never assume. Never carry a brand over from an earlier request
  if there is any doubt.

## 2b. If they are coming back, or ask where they are

"Where am I?", "where was I?", "what's next?", "I'm back", "catch me up", or they return to a brand
that already has work in it without saying what they want: run
`factory.py posting --brand <id> --json` and read it yourself. It reads only this computer, needs no
key and changes nothing. Lead with its `next_step` in your own plain words, as an offer they can say
yes to. Add at most three supporting lines: anything stuck, a step that is waiting on them, and
whether anything is scheduled for tomorrow. What to offer for each answer is in the post skill's
`where-am-i.md`. Go on to the menu below only if they want something else.

If they would rather see it than hear it ("show me everything", "show me the board", "what's
waiting on me"), or they want to read their scripts, open the board: `factory.py board --brand <id>`.
It opens in Mission Control (`http://127.0.0.1:8630/`), the one address for everything they look at.
It is one page with every post, script, clip, long video, film and topic idea by where it stands,
with the same next step on top. The **review** skill says how to run it.

**If they want advice, not a thing made** ("I'm stuck", "coach me", "is this a good plan?", "why did
this do badly?", "what would you change?"): the **coach** skill, at any step.

## 3. Ask what they want to make

Ask one question: **"What do you want to make today?"** Use the same menu when they ask "what can
you make?" or "what can you do?". People new to this think in platforms and kinds of post, not in
steps, so offer it both ways, in these words:

> **Pick a platform, or pick a kind of post.**
>
> **By platform**
> - **Instagram:** captions, carousels, image posts, Reels
> - **Facebook:** posts, image posts, short videos
> - **LinkedIn:** posts, swipeable PDF carousels, image posts
> - **X:** posts, threads, image posts
> - **TikTok and YouTube Shorts:** short videos
> - **YouTube:** a full long video (titles, thumbnail, script, slides, description)
>
> **By kind of post**
> - **Just words:** a written post
> - **A post with an image:** a quote, stat or headline card with its post
> - **A carousel:** swipeable slides
> - **A short video:** a script you film, or clips cut from a recording you have
> - **A long video:** everything for one YouTube video
> - **A film or ad:** your footage cut to a voiceover
>
> Not sure? Say **"Plan my next 30 days of content"** and I'll plan it across your platforms, one week at a
> time. Just one week is fine too: **"a week of content"**.

- **Their platforms first.** Put the platforms in their `intended_platforms` (brand-master.json) at the
  top of "By platform" and say they are theirs; list the rest after. TikTok is listed with YouTube Shorts.
- **Readiness on the line.** Anything they cannot use yet stays on the menu with what it is waiting
  for and the cost, in a few words: "short videos (clips from a recording need an ElevenLabs key,
  about 22 cents an hour)". Scripts to film are always ready.
- **Planning, research, review, posting and results are not on the menu.** They are steps you walk
  them through. Offer them when they ask, or as the next step after something is made.
- **The full list is a page.** For every option with what you give and what you get, open
  `http://127.0.0.1:8630/summary/<id>/what-can-i-create.html` (it is grouped the same way). Mission Control has
  to be open: `factory.py boards --no-browser`, kept running. If it says there is no summary page yet, make it
  with `factory.py onboard-page --summary <id>`.

Map their pick to a skill. A platform alone ("Instagram") gets one follow-up: "Words, an image
post, a carousel, or a Reel?"

| They pick | Skill |
|---|---|
| Just words, a caption, a post, a thread | `write-posts` |
| A post with an image | `write-posts`, then `make-visuals` |
| A carousel, a LinkedIn PDF | `make-visuals` (it writes the slide words first) |
| A short video, a Reel, a TikTok, a Short, to film | `write-scripts` |
| A short video from a recording they have | `make-clips` |
| A long video, YouTube | `youtube-video` |
| A film or an ad from their footage | `make-a-film` |
| The next 30 days, a month of content | `plan-content`, "The next 30 days" (four weeks, one after another), then the first week's posts, in the order below |
| A week of content | the full week, in the order below |
| Decide what to post about | `plan-content` |
| See what is working out there (research) | `research` |
| Look over what is written and approve it | `review` |
| Check that everything is allowed to go out, and who has to sign | `review` (the compliance check) |
| See everything I'm making on one page, or read my scripts | `review` (the board) |
| Schedule it, or save a folder I can post by hand | `post` |
| Check whether my posts went out and how they did | `check-results` |

If they describe something instead of picking ("I've got a podcast episode", "I need a week of
LinkedIn"), map it yourself and confirm in one line: "That's a recording into clips. Shall I
start?"

If their first words already say what they want, skip the question and map it the same way:

| They open with | Start |
|---|---|
| "I own a ...", "I'm a coach / realtor / dentist", their website | `onboard-brand` (use what they said as the first answers) |
| "Plan my next 30 days of content", "a month of content", "plan my month", "a month of posts" | `plan-content`, "The next 30 days" (four weeks, one after another), then the first week's posts, in the order below |
| "a week of posts" | the full week, in the order below |
| "write me a LinkedIn post" | `write-posts` |
| "I have a podcast episode / recording" | `make-clips` |
| "what should I film?", "I need Reels" | `write-scripts` |
| "make me a carousel" | `make-visuals` |
| "I want to start a YouTube channel" | `youtube-video` |
| "post this", "schedule this" | `post` |
| "it's not working", "is this set up?" | `setup` |

With no brand of their own yet, every row but `setup` starts with onboard-brand first (Step 2).

**The order everything is made in.** Offer to take them through it if they want "a week of content":

1. **Research**: what people are asking. Offered first, never forced (see below).
2. **Writing**: choose the topics with them (`plan-content`), then `write-posts` or `write-scripts`.
3. **Editing the words**: fix what the checks and the person flag. For a script, offer once: "Want a
   second read before you film it?" (`script-feedback`).
4. **Recording**, for video. For posts, **making the pictures** (`make-visuals`).
5. **Editing the video** (`make-clips`) or finishing the pictures.
6. **The compliance check** and their approval (`review`).
7. **Publishing** (`post`).
8. **Results** (`check-results`), which feed the next round of research.

A brand that only posts never needs the recording step. Do not mention it to them.

**Offering research.** When `factory.py posting --brand <id> --json` shows the `research` stage as
anything but "done", offer it once, in one line, before planning: "Shall I look at what people are
asking first? It's free from your saved files and a web search; a paid search shows its price
first. Or we can skip it." If yes, use `research`. **"Skip it" is a full answer**: go straight to
planning and do not ask again in this conversation. Never run anything paid without its own yes.

## 4. If the thing they want is not ready

Tell them plainly what it is waiting for, what it costs, and what still works today:

- **needs setup:** you install it now (the `setup` skill). For video, warn them it is a second,
  larger download.
- **needs input, a key:** name the service, **say the cost first**, and point to their accounts
  checklist. Offer the free route: written posts, visuals, review and a ready-to-post folder
  need no account at all.
- **needs input, no brand:** onboard-brand.
- **unverified:** the key is there; it gets checked the first time it is used. Carry on.
- **blocked:** the service refused the key. Give them the reason from status in plain words.
- **not built yet:** say it is not in this copy yet and offer the closest thing that is.

## 5. Hand off

Start the chosen skill, passing the brand. Do not list the Social Media Factory's features unless they ask.
When that skill finishes, offer the natural next step in one line ("Want carousels for these?",
"Ready to look them over?").
