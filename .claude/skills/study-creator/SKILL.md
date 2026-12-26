---
name: study-creator
description: Study one creator's page and turn how their best short videos are built and filmed into filming scripts for the brand's OWN material - what to say, what to do at that moment, where the camera points. Use when the person shares a creator's Instagram, TikTok or YouTube Shorts page and says "study how they film these", "break down their best videos", "make me scripts built like theirs", "I want to do what this creator does", or "what is their formula". An optional add-on; it needs an Apify account and the video tools. The shape is borrowed, the words never are. For the numbers alone, with no scripts, use research. For the facts inside one video, use research too.
---

# Study a creator, then film your own version

You find out how one creator's strongest short videos are built, and use that shape for this brand's
own subjects in its own words. You run every command. They never see one.

## The rule that governs all of it

**Structure is borrowed. Words, claims, numbers and stories are not.** There is no "just change a few
words" version. If they ask for one, say no kindly and why: it is somebody else's work, viewers notice,
and it would put claims in their mouth that are not theirs. Offer the shape with their own material.

Say this once, at the start: everything collected is other people's work. It stays in the private
research folder on their computer, is for study only, and is never quoted in anything published unless
they decide to. They are responsible for how they use it, including the rules of the site it came from.

## 1. Which creator, which brand

Confirm the brand by name. Ask for the link to the creator's page. Instagram, TikTok and YouTube
Shorts work. For any other site, say it is not supported.

**Look at what is already here.** `factory.py study cards --brand <id>` reads every video taken apart for this
brand, in every study, and counts which layouts, story shapes and openings the winners share. It is free.
Add `--topic "<words>"` or `--layout "<layout>"` to narrow it. Give the counts with how many videos were
looked at and how many won. When it says there are too few to see a pattern, say that too.

**Ask the library.** Read `playbooks/topics-and-pillars.md`. If `factory.py library list` shows sources, also
run the search it gives for making a topic an idea. It is free. It tells you what to look for in a video,
never what to say: a library is not a source, and its words never go into a script or a brand's folder.

No creator in mind? Find one with the `research` skill: search their subject, and one or two
neighbouring subjects, on YouTube, and look for channels whose videos beat their own normal.

`factory.py status` says whether the Apify key and the video tools are here. If not, the `setup` skill
adds them. Never open the keys file.

## 2. Pull and rank. The price first, always

`factory.py study start --brand <id> --page "<link>"`

It prints the estimate and stops. Tell them whose page it is and the price, in plain words ("about 16
cents, and it can't go over 29"), and wait for a yes. Only then run it again with `--confirm`. A pull of the same creator from the last
30 days is used again for nothing. It prints the study's name: use it as `<study>` below.

Read `list.md` in the study's folder. Videos are called v01, v02 and so on, ranked by how far each beat
**this creator's own normal**, not by views. If the page says they could not be ranked that way, tell
the person: big numbers may then only mean a big audience.

## 3. Set aside what is no use to them

Go through the top of the list with the person's situation in mind and set aside, with a reason:

- videos marked **likely paid reach**: they were probably adverts, so their views prove little;
- anything one person cannot film alone: a cast, event footage, licensed or famous clips. Often you
  only see this once you have looked, so come back to this step.

`factory.py study aside --brand <id> --study <study> --video v03 v07 --why "needs three actors"`

(`--back` undoes it.) The reason stays on the page. If little is left, say plainly that this creator is
a poor model for them. Do not force it.

## 4. Look at them

`factory.py study look --brand <id> --study <study> --top 12 --weak 3`

This is free and runs on their computer; tell them it takes a while. Each video gets its words with
times, an `opening.jpg` (the first 3 seconds, half a second apart) and sheets of stills with the time
under each. The weak ones are there to compare with: a pattern both sides share explains nothing.

If a site refuses, do not keep trying. The person can save that video themselves; then run
`factory.py study look --brand <id> --study <study> --video v04 --file "<the file>"`.

**Then open every picture and fill in each video's `breakdown.json`.** The file says what each part
wants. What matters most:

- **Look before you write.** Read the stills in order beside the words. What the person physically does
  and where the camera points is the reason for this study, and the words cannot tell you.
- **Each `does` and `camera` is concrete enough to follow without seeing the video.** "Holds the bowl a
  hand's width from the lens, then tilts it to the window", not "shows the bowl".
- **Times come from the sheets and the words,** in seconds. A still is right to within half its gap.
- **The words were heard by a machine.** Trust what is written on screen over what was heard for a name.
- **`theirs` lists every claim, number, story, result, product and name that is this creator's.** The
  check on the new scripts depends on it, so be complete.
- **`why_it_probably_worked` is your opinion,** and the page says so.
- **Fill `topic`, `angle`, `sound` and `missed` for every video, in your own words.** They make it a card you
  can find again from any study. `topic` is three to five words: "bread" is a category, "why sourdough comes
  out flat" is a topic. `angle` is why this one and not the ten others. `sound` is what the sound does. You
  cannot hear it from stills and words, so write only what they show and say what was not heard, or ask the person.
- **Ask what each video missed.** What did it leave out? What would a viewer still be wondering? Put that in
  `missed`. It is the question the person's own version can answer, and the answer comes from their material.

**A card teaches the topic and the shape, never the words, the title or the examples.**

If you have helper agents, give each a few videos, this section, and the paths of those videos'
folders. If not, do them one at a time yourself.

**If you cannot see pictures,** tell the person now: "I can only study the words, not how it is
filmed." If they still want it, set `words_only` to true and write "not seen" for every part about the
picture. Every page then says so. Never guess what a picture shows.

`factory.py study check --brand <id> --study <study>`

Fix what it lists until it is clean. A video that needs more people than they have goes back to step 3,
and `look` brings in the next best.

## 5. What repeats

`factory.py study formula --brand <id> --study <study>`

This counts what repeats and leaves a `shape.json` to fill: the steps that recur, each naming the videos
you saw it in. Write what KIND of thing is said, never their line. Then run it again: the page now shows
the shape with a count beside each step.

Tell the person the shape in three or four sentences, **with the counts** ("7 of the 12 open on the
result; 1 of the 3 weak ones does"). Never say "always". It is what one creator does, not proof of what
works. Say what was set aside and why. Ask: "Is this a shape you would be comfortable filming?" **Stop
and wait.**

## 6. Their own scripts, through the normal flow

Choose the types from the script menu that fit the shape, and start the batch:

`factory.py study batch --brand <id> --study <study> --name <name> --mix "hands in frame=3"`

(or `--usual`). From here follow the `write-scripts` skill from its step 2, with nothing skipped: their
own phrases first, the pitch sheet, their yes, the first script or two, the checks, their yes to the
exact words. The study adds three things:

- **Each pitch comes from the brand's own material.** The study is never a source for a pitch or a fact.
- **Use the formula page for the order of the beats and the filming.** Every `Show:` says what the person
  does at that moment and where the camera points or moves.
- **Before they see any script,** run the check below and fix what it finds.

`factory.py study compare --brand <id> --batch <name>`

It reads each script against every word, caption and note collected from this creator, and refuses copied
runs of words, a light rewrite, their numbers, and their claims and stories. Rewrite from the brand's own
material; never shuffle words until it passes. If a number is true for the brand too, record it as a
fact with its source. It cannot see a story retold in new words, so read each script beside the notes
yourself, and say you did. Run it again after every change to the words.

## 7. Clear up

When the scripts are done, offer to delete the downloaded videos and stills:

`factory.py study clear --brand <id> --study <study>`

The words and notes stay, because the check needs them. A file the person saved themselves is not touched.

## Done means

- Every video studied was looked at, or the page says it was words only.
- What repeats is given with counts, and what was set aside is named with its reason.
- Every script passed the normal checks **and** `compare`, and comes from the brand's own material.
- Nothing of the creator's was published, quoted or credited without the person deciding to.
