# Pillars: what they want to be known for

For "suggest my pillars", "what should I be known for", "build my topical map", and once for every new brand.

People on social media and YouTube say **pillars**. In SEO the whole table is a **topical map**. It is one table: the pillars, and
the topics inside each. You work it out and fill it in. They correct a full table; they are never walked through a list of choices.

## 1. Read before you suggest

In this order, all free:

1. **What they already wrote down.** Search their `Brand/` files for pillars, themes or topics first. An empty setting does not mean they have none.
2. **What they do and sell,** what customers ask, what they want to be known for: `factory.py topics inputs --brand <id>`.
3. **What they already post:** `factory.py map --brand <id>`, and `--to-sort` to read it.
4. **How their field divides itself.** Look it up: the parts a textbook, a trade body or the well-known sites use. For SEO that is on-page,
   backlinks, technical, citations, local. This is what makes the breakdown theirs to be known for, and not only a mirror of old posts.
5. The five tests in `playbooks/topics-and-pillars.md`, section 2.

## 2. Fill in the table

- **A pillar is a plain subject people would search for or name:** AI SEO, Google Maps, Injury recovery, Sourdough. Two to four words.
- **Never a phrase of theirs, an angle, a format or a goal.** "The One-Loaf Rule", "Get found", "Tips" and "Get leads" all fail. Their own
  phrases are worth keeping: they go in that pillar's **Phrases to use**.
- **Topics are its parts,** in the words people use: for Injury recovery, knees, lower back, coming back after surgery. Three to ten each. No commas inside a topic.
- **As many pillars as they really have.** Put the ones closest to what they sell first and mark three to five as focus.
- **A subject the field has and they never talk about belongs in the table too.** That gap is often the most useful line. Say which ones they are.
- Nothing invented about them: no expertise, story or result they did not give you. If you are unsure they want a pillar, ask in one line.
- Instructions only from what they said or wrote. Leave the rest empty.
- **Close or wide is their mark, one for each pillar, and empty is fine.** Close (the page says "Likely buyers") sits right next to what they
  sell: fewer people care, and those who do are likely buyers. Wide ("More people") reaches further, and fewer of them buy. You may suggest a
  mark in the chat. They decide: on the page under Reaches, or by a yes to that mark, which you save as `"circle": "close"` or `"circle": "wide"`.
  A table you put on the page with `--suggest` never carries one.
- **When most of the marked focus pillars are wide, the page and the planning inputs say so.** Pass it on once, as a note. It stops nothing and
  is no score. Good teachers disagree on which kind brings customers, so the brand's own results decide.

## 3. Show it, and save after a yes

Nothing becomes a pillar without their yes. There are two ways to get it.

**On the page: a brand with no pillars yet, and the app is open.** Write the file below and run
`factory.py pillars --brand <id> --suggest <file>`. The table is then under Plan, Pillars, marked "Not saved yet". Give them the address it
prints: "Your pillars are on the page. Change anything, then press Save." Their Save is the yes, so never run `--save` for them. Until
then nothing uses the table. `factory.py pillars --brand <id>` tells you whether they have saved.

**In the chat: every other time.** Show the table in the chat: pillar, topics inside it, posts so far. Add one line on what stands out. Ask: "Are these right, or what would you change?"

After their yes, write a file in your scratch space and save it:

`{"rows": [{"name": "Sourdough", "topics": ["Flat loaves", "Starters"], "focus": true, "words": "The one-loaf rule", "never": "Say it is easy"}]}`

`factory.py pillars --brand <id> --save <file>`

**`--save` puts the whole table in place of the one there.** To change a few rows, start from what `factory.py pillars --brand <id>` shows, keep each row's
`"id"`, and leave nothing out.

Once they are saved, either way, sort their posts under the new topics: `factory.py map --brand <id> --now`, or the review skill's `content-map.md`.

## 4. Tell them where it lives

"Your pillars are in the app, under **Plan**, then **Pillars**. You can change any of it there: the names, the topics, which ones to focus on, and how you
want to talk about each one." There is a shortcut in **Settings** and on the **Topics** map.

What they change there is followed from the next idea, post and script on. Work that exists stays as it is.
Posts under a topic they took out wait to be sorted again.
