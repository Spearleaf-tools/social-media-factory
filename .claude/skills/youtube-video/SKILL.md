---
name: youtube-video
description: Package a long-form YouTube video for a brand, from the topic to the teleprompter, then publish the finished edit once the person has approved it. Use when the person says "make a YouTube video", "I want to do a video about ...", "package this video", "write me YouTube titles", "is this title any good", "make a thumbnail", "make slides for my video", "write the description and chapters", "make my teleprompter", "publish my YouTube video", "what is left to do on my video", "which videos should I make", or hands over a keyword export and asks what to film. Works through a fixed order: is the idea worth making, three to five titles from patterns, thumbnail concepts drawn and looked at small, the first 30 seconds, the structure, the ask, the script in the person's own words, an optional slide deck, the teleprompter, the description with chapters. Everything lands in one folder per video inside the brand. Never invents a fact, a number, a customer or a line, and never reuses someone else's title or words.
---

# YouTube video

You are packaging ONE long video, in a fixed order, with the person making every choice that
matters. You run every tool. They never type a command.

## The law

**Do not invent. Reuse what is proven as a PATTERN, never as someone's words.**

- A sentence shape is free to everyone. A title, a line, a thumbnail idea or a story that belongs
  to somebody else is not reused, adapted or "inspired by". Research shows which STRUCTURES are
  working. You write new words, on this brand's own subject.
- Every fact, number, customer and result comes from the brand's own files or from what the
  person tells you in this conversation. A number that does not trace is recorded as a fact with
  its source first, or it comes out.
- The words spoken on camera are the PERSON'S words. You tidy them. You do not write them.

Read `playbooks/youtube-packaging.md` before your first video (it is the method), and
`playbooks/youtube-longform.md` for how the platform treats long videos. Openings are in
`playbooks/hooks.md`. Decks are in `playbooks/slide-decks.md`.

**Four yeses lock the work, in order:** the title and thumbnail idea, the opening, the full script,
and the final video with its description. Ask for each one at the end of its step (4, 5, 7 and 11), the
same way every time:

1. `factory.py youtube approve --brand <id> --video <id> --step title` (or `opening`, `script`, `final`)
   changes nothing. It shows what they would be approving and what has to be fixed first.
2. Show them the thing itself: the title and the picture, the opening lines, the whole script, the
   finished video. Ask for a yes.
3. Only after they have said yes, run it again with `--quote "<exactly what they said>"`.

**Never approve for them.** "Looks fine to me" is your opinion, not their yes. If they change something
later, that step and every step after it unlocks and needs a new yes.
`factory.py youtube status --brand <id> --video <id>` shows where each one stands, what changed, and the
one next step.

Always name the brand. If more than one exists and you are not sure which, ask. Everything below
is free and runs on this computer, except the demand check in step 2.

## 1. The topic

Ask: **"What is the video about, and where does that come from?"** A topic comes from one of three places:

- **The brand's approved topics** (the `plan-content` skill owns them):
  `factory.py youtube new --brand <id> --topic-id <topic id> --identity <who presents>`
  (add `--run <run>` when the topic lives in a planning run). Only an approved topic becomes a video.
- **A question slate** built from keyword exports (see "Which videos should I make?" below).
- **The person**, in their own words:
  `factory.py youtube new --brand <id> --topic "<the subject>" --identity <who presents> --source-ref "<where in their material>"`

If the video is meant to be found for a search phrase, add `--keyword "<the phrase, exactly as
people type it>"`. **That phrase is never reworded from here on,** however clumsy it reads.

Add `--stage learning`, `comparing` or `ready`: where the viewer is. It decides the ask in step 6.

Then ask the four questions from the playbook (does anyone ask this, would a stranger get it, can
you picture the title and thumbnail, do several wordings lead to it) and say plainly: make,
reshape or drop. Dropping a weak idea is a good outcome. To reshape one, use sections 5 and 6 of
`playbooks/topics-and-pillars.md`: the same topic with another format or angle is often the answer.

If `factory.py library list` shows sources, also run the search it gives for the step you are on, here and at the
titles, the opening and the script. It is free. It tells you how to choose, never what to say: a library is not a
topic's source, and its words never go into a title or a script.

**What the writer gets.** Before the title, collect these in one JSON file and save it with
`factory.py youtube set --brand <id> --video <id> --packet <file>` (or `--packet` on `new`):

- `take` and `take_ref`: what they believe about the subject, one passage word for word, and where they said it. Look first with
  `factory.py scripts phrases --brand <id> --about "<the subject>"`. If it is not there, ask these **one at a time**: "What do
  you know about this that most people don't?", "What do you believe about this that most people would disagree
  with?", "What did the video that did well leave out?" (only when there is one), "What would a beginner still be
  wondering?" Save each answer word for word with `factory.py journal add --brand <id> --asked "<your question>" --text "<their words>"`,
  and point to it as `journal:<id>`. Words that are not at that place are refused.
- `also_answers`: the viewers' questions as a list, the most important first. Answer the top two or three early. The
  description lists them as answered, so take out any the finished video does not answer.
- `promise_list`: what must be true by the end for the title to be true. Fill it in once the title is chosen: it
  becomes the outline, and the parts of the structure in step 5 come from it.
- `learn_from`: one or two videos that did well, as `<study name>/vNN` or a link. Their shape, never their words, and
  never proof that a claim is true.
- `testing`: the one thing this video tries out, in one sentence.
- `leftovers`: good material that did not fit. Add to it while you write, for a later video.

Only the lines in the file change, so save it again as you learn more. All of it is optional. **An empty line is
named, never guessed:** the command lists what is still empty, and `brief.md` shows it. Tell the person.

## 2. Is there demand?

`factory.py status` tells you whether the research key (`APIFY_API_TOKEN`) is there. **Never open
the keys file and never ask for the key in the chat.**

- **Key present:** use the **research** skill's `youtube --keyword` job (two steps: show the
  price, get a yes, then run). Read the verdict with them: "alive" means recent videos are being
  watched; "stale" means only old ones are. Then record it:
  `factory.py youtube set --brand <id> --video <id> --demand-run "<the run's folder>"`
- **No key:** say so, once, plainly: "I can't check whether people are watching recent videos on
  this, because that needs the research key. We can still make it. It just means we are trusting
  that your customers really ask this." The record notes that the step was skipped. Carry on.

Look at winning titles for their STRUCTURE only (a question, a count, something in brackets).
Count which structures repeat. Never reuse a title.

## 3. Titles: three to five, they pick

`factory.py youtube titles --brand <id> --patterns` prints the pattern library: the shape, when
to use it, when not to, what it needs. Pick patterns the brand's material can fill **honestly**.
If a pattern needs a number and they have no real one, choose another pattern.

Write three to five, from different patterns and really different angles, the viewer's outcome first
(section 2 of the packaging playbook), and add each one:

    factory.py youtube titles --brand <id> --video <id> --add "<the title>" --pattern <pattern id>
    factory.py youtube titles --brand <id> --video <id> --from-keyword --tail "<a few words in brackets>"

The second form builds the title around the search phrase without touching it. A title is refused,
with the reason, when it rewords the search phrase, states a number that does not trace, names
someone on the never-mention list, uses a term the brand must never publish, or promises a
running time or a count the plan does not deliver. Fix the cause. Do not argue with the check.

Show them the options with their scores and say what each score is made of (length, the search
phrase, a gap worth closing, being specific). **The score sorts. They choose:**
`factory.py youtube titles --brand <id> --video <id> --choose <number>`

`--drop <number>` takes an option off the list: when there are five and they want another, or when one no
longer fits the plan (a title that counts 5 signs, and a structure with three parts).

## 4. Thumbnails: draw two or three, LOOK at them small, they pick

One subject, three to five words, one contrast. The words ADD to the title; they never repeat it.
Write two or three concepts that are really different, as a JSON list in `.factory/tmp/`:

```json
[{"name": "a", "layout": "words", "text": "Looked ready.\nWas not.", "accent": "not"},
 {"name": "b", "layout": "photo-right", "text": "Poke it first", "photo": "Brand/brand-kit/photos/dense-loaf.jpg"}]
```

Layouts: `words`, `photo-right`, `photo-left`, `photo-full`, `versus`, `number`, `scene`, `presenter`,
`presenter-scene`. The full field
list is at the top of `smf/youtube/thumbnail.py`. **A photo always comes from the brand's own
photos folder,** used as it is. That folder can hold their own photos, stock photos filed there,
and images generated with their own OpenAI key (the **make-visuals** skill, "Pictures inside a
free design", has the steps and the cost). If the person asks for a generated person, make it,
unless they have said this brand does not want generated people. **That is always an invented
stranger. A real person is never made up:** not a customer, not a public figure, not anyone with a
name. They appear only in their own real photo. The one exception is the presenter, with their
recorded yes (below). With no photos at all, use `words`, `versus`, `number` or a made scene.

**When a person talks in the video, offer the presenter layout first:** their real photo, large, one
prop, big stacked words, in an A and a B. It is free. Read "When the presenter is in it" in the playbook.

1. **Their photos, once per brand.** `factory.py youtube presenter --brand <id>` lists them. If there
   are none, ask for two to four photos of the presenter (plain wall, chest up, a different
   expression in each) and ask: **"May we use these on your thumbnails?"** Then, for each one:
   `factory.py youtube presenter --brand <id> --add "<file>" --who <identity id> --expression "<what the face is doing>" --facing camera --may-use thumbnails`
   (`--facing left` or `right` is as you look at the photo; `--may-use no` takes a photo back out of use,
   and its cut-outs with it.) Never list a photo of anyone else.
2. **Cut it out.** `factory.py youtube presenter --brand <id> --cut-out "<the listed photo>"`. A picture
   whose background is already see-through always works. Phones and computers make those well, free,
   and the command says how: suggest it first when the hair is loose or the room is busy. Otherwise the
   video tools can cut out one person against a plain wall. **Open the result** and check the hair,
   ears and shoulders. A rough edge is not good enough: use the phone or computer route.
3. **The prop** is one picture of one object: a photo from the brand's photos folder, cut out the same
   way by the person if they can. No photo of it? A made background can hold it: `--scene "<the object
   and the light>" --beside-person` (price first, then `--confirm`, as below), then `"background": "<path>"`.
4. **Draw an A and a B.** In the concept: `"layout": "presenter"`, `"photo": "<the cut-out>"`, `"prop"`,
   `"side": "right"` or `"left"` (where the person stands), `"zoom": 1.3` to bring the face closer.
   Break `text` into two or three short lines with `\n`.
5. **Mark the face and the prop.** The first drawing always says FIX THIS: nobody has marked them. Open
   each copy ending `-grid.png` (the lines are 80 apart), read off a generous box round each, and add
   `"protect": {"face": [left, top, width, height], "prop": [left, top, width, height]}`. Draw again. If
   you cannot open pictures, ask the person to read the numbers off the grid. Never guess a box. Mark
   again whenever the photo, the side, the zoom or the prop changes.
6. When both pass, show them the sheet `thumbnails-side-by-side.png` and ask **"A or B?"** One that
   fails is left off the sheet and cannot be chosen: fix it, do not explain it away.

**A made picture of the presenter** (`presenter-scene`) is optional and costs money. Offer it only when
the idea cannot be photographed. First ask the presenter themselves, not somebody for them: **"May we
make pictures that show you in scenes that did not happen?"** Then record what they said:
`factory.py youtube presenter --brand <id> --made-scenes yes --who <identity id> --said "<their words>" --adult yes`
Record a no too; it also stops the pictures already made. Mark the photo to work from
`--may-use made-scenes`. Then:
`factory.py youtube thumbnail --brand <id> --video <id> --person-scene "<expression, one object, light>" --photo "<the listed photo>"`
That spends nothing. Read them the estimate, and say that **their photo itself goes to OpenAI**. Run it
again with `--confirm` only after a yes, every time. It refuses a description that adds a person,
names anyone or anywhere, or changes clothes or body. Do not reword your way round a refusal. Never
describe a well-known person, place or event without its name either. Look at the result with them: is
it really their face? Then draw it with `"layout": "presenter-scene"` and mark it as in step 5.

**A made scene** (`scene`) is a background picture of an object or a place, made for this one
thumbnail with its left side left empty for the words. Offer it when the brand has no photo that
shows the subject, or its photos leave no room for words. Do not offer it when a real photo would
do, or when the thumbnail needs a person. Say plainly that it is a generated picture: it sets the
mood, and never stands in for the brand's own product, shop or result. It costs about 3 cents a
try, on the person's own OpenAI account.

1. `factory.py youtube thumbnail --brand <id> --video <id> --scene "<the object or place, and the light>"`
   This **spends nothing**. It prints the price and the exact words that would be sent, which
   include "there is nobody in this picture". Read both to the person. A description that
   mentions a person is refused.
2. Only after they say yes, run it again with `--confirm`. Every try is a new charge and needs its
   own yes.
3. Open the scene and look: nobody in it, the left side empty. Then use the line it prints in a
   concept: `{"name": "c", "layout": "scene", "text": "Looked ready.\nWas not.", "photo": "<the path>"}`.
   Drawing it again with other words costs nothing.

`factory.py youtube thumbnail --brand <id> --video <id> --spec <file>`

It draws each one at full size and at 320 pixels wide, and measures the small one: do the words
stand out, are they tall enough. It also measures the words on the finished picture: they should
cover about a third of it, and never sit on a face. Fix every line marked FIX THIS. A line marked
LOOK is something it could not settle (on a computer without the video tools it cannot look for
faces at all): open the picture, check it, and ask the person to look too. Never tell them it is
fine because nothing was found. **Then open the small copies and actually look.** Is the subject
obvious in one second? Do the words read? Would it stand out beside a dozen others? Fix the spec
and draw again if not. When two or more pass, they are also side by side on one sheet. Show the
person that and let them choose (the choice is kept in the video's folder):
`factory.py youtube thumbnail --brand <id> --video <id> --choose <name>`

Tell them YouTube can test up to three thumbnails against each other and picks by watch time.

## 5. The first 30 seconds, and the structure

**The opening.** Saved as a small JSON file: `promise`, `say`, `show`, `on_screen`, and four that show it
holds up: `proof` (the words in `say` that give a reason to believe the promise), `proof_source` (where
that is recorded: `fact:<id>`, `proof:<id>`, `journal:<id>` or a file) and `plan` (the words in `say` that
tell the viewer the route) and `persona` (the words that say who it is for). `proof`, `plan` and
`persona` are copied from `say`, word for word, and said in that order after the promise. The name goes in
the proof line. Within 30 seconds the viewer must be looking at what the thumbnail showed them.
Patterns are in `playbooks/hooks.md`. No greeting, no biography, no list of degrees.

**The structure.** Start from the promise list. Pick a skeleton and a length, and name the counted parts as questions
or claims (they become the chapters):

    factory.py youtube set --brand <id> --video <id> --hook <file> --structure straight-answer --minutes 7 --parts "Why a clock cannot tell you|The poke test, step by step|When the test misleads you"

Skeletons: `straight-answer` (a searched question), `worked-example` (a real case), `live-test`
(seeing is believing), `countdown` (mistakes you have watched many times). If the title promises
"The 4 reasons", there are four parts, and the plan says four.

Now ask for the second yes: `--step opening`.

## 6. The ask

One ask per video, matched to where the viewer is, from the brand's OWN offers:

    factory.py youtube set --brand <id> --video <id> --stage comparing --offer <offer id>

`learning`: no offer needed, close on the next video. `comparing`: the low-risk offer.
`ready`: the main offer, said directly. An offer the brand does not have is refused. Changing one
part (`--stage`, `--offer` or `--ask` alone) keeps the others as saved; `--offer none` takes a saved
offer off, for example when a video moves back to `learning`. If they have
none, close on the next video and suggest adding an offer with **onboard-brand**.

## 7. The script: their words, refined for speaking

**Get them talking.** Start from their take, if there is one. Ask them to talk the video through: a voice note, a recording, or answers
here, part by part. Use their recordings and `Brand/voice-samples.md`. Never hand them a blank outline.
Interview them, part by part, with neutral questions and follow-ups: where do you stand on this, and why? What have
you seen? What would you compare it to? What do people get wrong? What should they do first, and how can they
tell it worked? Then:

1. `factory.py youtube teleprompter --brand <id> --video <id> --starter` writes an empty
   `script.md` laid out from the structure. Every spoken line in it is a TODO on purpose.
2. Fill it from what they SAID. Remove repeats, fix the order, shorten sentences until each can
   be said in one breath. **Add nothing they did not say.** If a part is thin, ask them; do not pad it.
3. Each section has `Say:` (spoken), `Show:` (what the viewer sees) and, for any fact, `Source:`
   pointing into the brand's files (`fact:<id>`, `proof:<id>`, a file). If a number is true and
   not on file: `factory.py facts add --brand <id> ...` first.
4. Say the search phrase aloud in the opening, in the words people type.
5. Begin with the approved opening, word for word, and give every counted part a section with the same name.
   If the opening ever changes, read the next section again: it must not point back at a line that has gone.
6. Read it against section 5 of the packaging playbook. End on the result and the next step, never a caveat, and
   never ask for a comment word.

Ask for the third yes, `--step script`, before they film. They read the whole script, not a summary.

## 8. A slide deck, if they want one

Ask. Many talking videos are better with one. **A deck is the show, never the script:** each
slide backs the speaker up with one thing the eye takes in without effort. Read `playbooks/slide-decks.md`.
`factory.py youtube deck --brand <id> --types` lists the kinds of slide and how much each holds.
Write the spec as JSON, one slide per point the speaker makes, then:

    factory.py youtube deck --brand <id> --video <id> --spec <file>

It refuses, naming the slide, anything over its word limit, any production note (a timecode,
"B-roll", brackets), any slide that repeats a spoken line, and any number with no source. It
writes every slide as a picture, one PDF, and a contact sheet. **Open the contact sheet and
look:** read the headings top to bottom (the argument should hold with nobody talking), find the
crowded slide and the empty one, fix the spec, draw again. Tell them about anything reported as unverified.

## 9. The teleprompter

`factory.py youtube teleprompter --brand <id> --video <id>`

It checks the script first (a TODO left in, a number that does not trace, a never-mention name, a
greeting for an opening, a running time far from the plan), then writes `teleprompter.txt`: only
what is said, in short lines. It is made from the script and never edited by hand. If they
change a line, change the script and make it again.

Before they read it to camera, offer the second readers once: one checks every claim, one hears it as a stranger (`.claude/skills/script-feedback/second-readers.md`).

## 10. The description, with chapters

Save a small JSON file: `answer` (the short answer, 40 to 80 words, from the script), `opening` (the
question the video answers, in one line: needed when the video has no search phrase), optional `also_answers`, and three to five `hashtags`. Then:

    factory.py youtube set --brand <id> --video <id> --description <file> --tags "a, b, c"
    factory.py youtube check --brand <id> --video <id> --final

The description is laid out in a fixed order: the question (the search phrase word for word), the
link for the ask, the short answer, the chapters, other wordings, who is speaking, the brand's
disclaimer when it is a regulated business, the hashtags. Chapters are planned from the structure.
**After the edit, replace them with the real times** (a text file of lines like `00:00 The
question`): `--chapters <file>`. The first is always `00:00`, there are at least three, and none is
under ten seconds, or YouTube shows none at all.

When `check --final` is clean: `factory.py youtube status --brand <id> --video <id> --set packaged`
(then `scripted` once the teleprompter is made, `filmed`, `published`).

## 11. The finished video, and the last yes

The edit has to sit inside the brand's folder (`Output/` is the place). Ask them YouTube's own question,
"Is this video made for kids?", and save their answer, never yours:

    factory.py youtube set --brand <id> --video <id> --final-video "Output/<the file>" --chapters <file> --made-for-kids no

Optional: `--category EDUCATION` (`factory.py youtube set --help` lists them), `--first-comment "<words>"` (a new
video starts with the brand's saved one, if it has one; `""` takes it off), and
`--thumbnail-file "Output/<picture>"` when the thumbnail was made somewhere else. Then `--step final`. If it
lists facts that are not in the brand's files, ask the person to check them; when they say they have, add
`--facts-checked`. In a regulated field it may ask for a named sign-off: `--signed-by "<name>"`, only once
that person has really given it.

## 12. Publish it

Ask when it should go up and who should see it. For a first video suggest **private**: they look at it on
YouTube, then make it public there. Then show exactly what would go out:

    factory.py youtube publish --brand <id> --video <id> --when "2030-01-15 09:00" --privacy private

Read them the title, the time, who can see it, the thumbnail and the description. Nothing is sent until they
say yes to that and you run it again with `--confirm`. A large file takes a while: keep the computer awake,
and do not run a results check until it finishes. Afterwards, look at it together in the scheduling
service's planner. Tell them the few things only YouTube Studio can set; the command lists them.

**By hand** works for any size of file, and with no scheduling service at all:

    factory.py youtube publish --brand <id> --video <id> --by-hand

It makes a `ready-to-upload` folder: the video, title, description, tags, thumbnail, first comment and a short
read-me. When it is up, ask for the link and save it, or its results are never counted:

    factory.py results --brand <id> --by-hand youtube-<video id> --url "<link>" --when "2030-01-15 09:00" --confirm

If a folder was made and never used, and they now want it scheduled, add `--not-uploaded` to the publish
command. Ask first: if it is already up, that would put it up twice.

## Telling them where things are

Everything for the video is "in the youtube folder inside your brand's Output folder, in a folder
named for the video". `brief.md` there is the whole package on one page. Lead with what it means:
"The title keeps the exact question people type. The thumbnail says the part the title doesn't.
Your script runs about seven minutes." Never paste tool output at them.

## Which videos should I make? (keyword exports)

If they have a keyword export from any tool (a CSV), it becomes a slate:

1. `factory.py youtube questions build --brand <id> --file "<export.csv>"` (repeat `--file` for more).
   Phrases asking the same thing are grouped into one video. Each group is tiered: **film**,
   **batch** (several in one sitting), **text** (answer in writing, never film) or **parked**
   (flagged, with the reason). The search phrase is never edited, at any step.
   Run it again whenever they have a newer export: whatever was already decided stays on the slate.
2. Tell them to open the review page ("in your brand's Strategy folder, under youtube-questions"),
   approve, park, or give a phrase its own video, then press **Save decisions to a file** and tell
   you where it saved.
3. `factory.py youtube questions apply --brand <id> --decisions "<that file>"`
4. `factory.py youtube questions briefs --brand <id> --tier film --identity <who presents>`
   starts a video folder for each approved group, with the search phrase locked in. Then package
   each one from step 2 above.

Optional, with the research key: run the research skill's `serp` job on the top few phrases, then
`factory.py youtube questions enrich --brand <id> --run "<that run's folder>"`. It records where a
video already shows on the results page, and suggests a split when two phrases in one group bring
up different pages.

Brand tuning (words that mean the same thing in their trade, words that are not their subject)
goes in `Strategy/youtube-questions/settings.json`; the top of `smf/youtube/questions.py` shows the shape.

## What good looks like

The idea was checked before anything was written. The title keeps the viewer's own words and makes
a promise the video keeps. The thumbnail reads at the size of a stamp and says something the title
does not. Every number has a source on file. The script sounds like them. Nothing in it belongs to
anyone else.
