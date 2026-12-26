---
name: write-scripts
description: Write short-form video scripts for a brand, each with its visual directions and a teleprompter file. Use when the person says "write a video script", "write me some video scripts", "scripts for Reels / TikTok / Shorts", "I need something to film", "a teleprompter script", "turn this podcast into scripts", "what should I film this week", "what kinds of videos can I make", "the usual mix", or "how did my last batch of videos do". Every batch starts with the menu (how to film it, how to lay it out, what it is for). Works from the brand's topics or a topic list, or from a recording's cut list. Always staged: a pitch sheet first, the person approves, then the scripts are written, checked, given teleprompter files and indexed.
---

# Write scripts

The goal: the person ends up with a folder they can film from. Every script in it says what to
say, what to show, and where each fact came from. Every script has a teleprompter file beside it.
One index page tells them what is ready.

## How to run this conversation

- **You run every command. They never see one.** No JSON, no file names, no status words. Say
  "three are ready to film, one needs a fix from you".
- **One question at a time**, with a default so "yes" is a full answer.
- **Three hard stops.** Nothing is written before they approve the pitch sheet. Nothing after the first
  one or two scripts is written before they have read those. Nothing is filmed before they say yes to
  its exact words.
- **Their words first.** Every script starts from something the person really said, then finds the
  facts that support it. Never the other way round.
- **Never invent.** A script is built only from the brand's own material and what the person
  tells you here. If the material is thin, say so and ask. Do not fill the gap.

Read `playbooks/short-form-scripts.md` before your first batch. It is the craft this skill
applies. `playbooks/short-form-video.md` holds the platform rules and `playbooks/hooks.md` the
opening patterns.

## The sourcing law

1. A spoken line may be **refined** so it sounds natural when spoken. The **fact** inside it may
   not be changed, rounded or invented.
2. **Every fact traces to the brand's own material**: a recorded fact, a proof item, a research
   file, their transcript, their own files. The script carries a source note for each one.
3. **The opening is never a fact the brand cannot back.** If the strongest opening needs a number
   they cannot show, use a different opening.
4. Anything that cannot be traced is labelled **unverified**, and you tell them which line and why.
5. Write every real fact with digits (18 hours, not eighteen), so it can be checked.

## Step 1. Which brand, and which track

Confirm the brand by name. Never assume it, and never carry one over from an earlier request.

Run `factory.py scripts status --brand <id> --json` to see what batches exist and what is already
in progress. If a batch is half done, offer to carry on with it before starting another.

Then pick the track:

| They have | Track |
|---|---|
| Topics: an approved plan from `plan-content`, or a list of subjects they give you now | **Topics** |
| A recording that `make-clips` has already turned into a cut list | **Recording** |
| A recording with no cut list yet | Use `make-clips` first, then come back |

A cut list groups its clips by **body**: one stretch of the recording that makes one point. One
body gets one pitch, however many clips were cut from it.

Ask two short questions, each with a default:

- **How many can you film in one go?** (Default: five.) This sets the batch size. Pitch a few
  more than that so they have something to turn down.
- **Who is on camera?** One of the brand's identities. If there is only one, just say who.

**Nothing filmed yet? Ask this once, in place of "how many".** Nothing is filmed when no batch in that status counts a
script as `recorded`, and `factory.py posting --brand <id> --json` shows no "Filmed or recorded" step that is "done". Ask:
"Shall we make one video first and see how it goes, or a small batch?" The default is one first, so "yes" means one: a
batch of one, with two or three pitches to choose from. "A batch" is just as good an answer: take it without argument
and ask how many. Never ask it again in this conversation. Section 7 of the scripts playbook has both sides.

**Then the menu. Every batch starts here.** Run `factory.py scripts menu --brand <id>`. A script is
three separate choices: its **style** (how it is filmed), its **shape** (how the content is laid
out) and its **job** (what it is for). Tell them the choices in plain words (a short list, not the
raw output) and ask which mix they want, adding up to the batch size. They only need to choose what
they care about: "three talking, two rankings" is a full answer, and you choose the rest script by
script. If a usual mix is saved, offer it as the default, so "the usual" is a full answer. If none
is saved, suggest a mix that suits what they can film, and say why in one sentence.

**A reaction video is the style `react`.** Say "reaction video" to the person, and use `react` in a mix.

**Never suggest `point` or `characters`,** in a mix or in the middle of a script. Use one only when
the person asks for it themselves, by naming it in that batch's mix.

Start the batch from the mix. Give it a plain name such as `october-week-1`. Each part of a mix is one
choice, or several joined with a plus:

- A chosen mix: `factory.py scripts new-batch --brand <id> --name <name> --mix "talk=3, screen show + ranking=1, trust=1"`
- The usual: `factory.py scripts new-batch --brand <id> --name <name> --usual`
- From a recording, add to either: `--track recording --source "<the cut list, as a path inside the brand's folder>"`

A name that is not on the menu is refused, and so is "the usual" when none is saved. Nothing is
started in either case. The menu also lists ready-made types ("talking to camera", "hands in frame").
Saved mixes and older batches use them and they still work. For a new batch use the three choices, so
the script can say how each part is filmed.

**Saving the usual mix.** If they say this is what they film most times, offer to save it. It is
a brand setting, so it goes in the brand's settings and nowhere else: write
`{"scripts": {"usual_mix": "talk + one point=3, side by side=2"}}` to a file under
`.factory/tmp/` and run `factory.py update-brand --brand <id> --answers <file>`. Never save it
unasked.

## Step 2. Their own words, then the pitch sheet (then STOP)

**First, what they have already said.** For each subject you might pitch:

`factory.py scripts phrases --brand <id> --about "<the subject, plus the everyday words for it>"`

It finds what they said in their recordings, voice samples and journal, word for word, with where
each one was said. It leaves out other people's voices and private journal entries. Use several
words ("dense loaf, brick, heavy, proofing"): people rarely use the textbook one. The tool only
finds. You choose the striking ones: a name they gave something, a joke, a blunt verdict, a scene.
Section 2 of the scripts playbook says what to look for.

- **Copy a phrase exactly.** If you are quoting from memory, prove it first:
  `factory.py scripts phrases --brand <id> --exact "<the phrase>"`. If it was not said, it is not theirs.
- **Never open the journal file to look for more.** What was left out was left out on purpose.
- **Nothing found, or nothing striking?** Tell them, and ask them to talk about the subject for a
  minute, right here in the chat, as if to a customer: "What do people get wrong about this? What do
  you say to them?" Typing or dictating is free. Ask if you may keep it, save it exactly as said with
  `factory.py journal add --brand <id> --asked "<your question>" --text "<their words>"` (long:
  `--text-file`), and look again. Never invent a phrase, and never pass one of yours off as theirs.

**Then their take.** Every new pitch carries what they believe about the subject, in their own words. If what you
found already says it, use that. If not, ask these four, **one at a time**, and stop as soon as you have it:

1. "What do you know about this that most people don't?"
2. "What do you believe about this that most people would disagree with?"
3. "What did the video that did well leave out?" (Only when there is one to look at.)
4. "What would a beginner still be wondering?"

Ask the first two before you show them how anyone else handled the subject, so the take is theirs alone.

Save each answer word for word with `factory.py journal add`, as above. A pitch with no take is refused, and so is
one whose words are not at the place it names. Never answer for them. If they have nothing to say about a
subject, leave that subject out.

**Then read** before you pitch: the brand's `Brand/` files (above all `voice-samples.md` and
`audience.md`, and `standing-lines.md` if there is one: lines they say in every video, kept word for
word), `Studio/facts.json`, its pillars and offers, and for the recording track the cut
list and the transcript it points to.

**Then look at how other openings were built, every time.** Read "How to build one opening" and the
patterns in the video part of `playbooks/hooks.md`. If the person keeps a library (`factory.py library
list`), also search it once for each subject, by the kind of picture or line you are leaning towards:
`factory.py library search "opening picture thing in hand"`. Take the shape and nothing else: no line,
claim or number from the library ever goes into a script. An empty library is fine; the playbook is enough.

**The opening sheet (a trial, off by default).** Skip this unless `scripts.hook_sheet` is `true` in the
brand's settings. It is not known to help, so never call it proven. For about half the subjects, chosen
before you look, run `factory.py scripts hooks --brand <id> --about "<the idea>"`: up to six example first
lines, each with its shape and where it comes from. The order stays: their own words, then the picture, then
a shape from the sheet if one suits both. Taking none is fine. Name the shape you used in `hook_pattern`, and
add `"hook_sheet": true` to the pitch of every subject you ran it for, even if you took nothing. Leave it
off the other half: they are what it is compared with. It never holds up a batch.

- **Turn it on or off,** only when they ask: write `{"scripts": {"hook_sheet": true}}` (or `false`) to a
  file under `.factory/tmp/` and run `factory.py update-brand --brand <id> --answers <file>`.
- **Add a first line they like:** save it as text, one line for each example, then
  `factory.py library add --file "<file>" --title "Hook: <the shape, in a few words>" --by "<who said it>"`.
- **Keep it or not:** while it is on, `scripts audit` adds a note that compares the two halves. It says "too
  early to tell" until 12 scripts of each kind have results. After that, better means keep it. No clear
  difference, or worse, means suggest turning it off. Read the note before turning it off.

For each pitch decide:

| | |
|---|---|
| **Subject** | A few words |
| **Job** | `reach`, `leads` or `trust`. See section 1 of the scripts playbook. Most should be trust |
| **Style** | How it is mostly filmed, spelled as the menu spells it. A script can switch style part way: see step 4 |
| **Shape** | How the content is laid out, spelled as the menu spells it. Give each subject the shape that shows it best, and keep to the batch's mix |
| **Who speaks** | One of the brand's identities |
| **Their phrase** | The line of theirs the opening is built on, word for word, and where they said it |
| **What is seen first** | The first picture, in plain words: a thing or an action that shows the subject |
| **Words on screen at the start** | The opening, in a few words, cut from the same idea as their phrase |
| **The angle** | The one thing this video will say about the subject |
| **Opening pattern** | Which pattern from the playbook, in a few words |
| **Picture pattern** | The kind of first picture, by its name in `playbooks/hooks.md` |
| **Where it comes from** | A pointer into the brand's material: `audience.questions_they_ask[0]`, `pillar:<id>`, `offer:<id>`, `fact:<id>`, `proof:<id>`, or a file inside the brand's folder |
| **Their take** | `take`: one unbroken passage that says it, word for word. For a journal entry, leave it out to use the whole answer. `take_ref`: where they said them, exactly as `scripts phrases` or the journal gave it (`journal:<id>`, the recording's transcript or `Brand/voice-samples.md`). When the pitch already comes from one of those, or from their recording's cut list, leave both out |
| **To learn from** | `learn_from`, optional: one or two videos that did well, as `<study name>/vNN` or a link. Their shape only, never their words, and never proof that a claim is true |
| **What it tests** | `testing`, optional: the one thing this script tries out, in one sentence. Start from the last batch's audit if there is one |
| **What will surprise them** | `surprises`, optional: up to four facts that beat what a viewer expects, each with its own source: `{"fact": "...", "source": "fact:<id>"}` |
| **Topic or body** | The topic's id, or the body of the cut list |

**Draft three openings for each subject, then pitch one.** Each has what is seen, what is said and
the words on screen. One of the three is their own line, exactly as they said it. Read all three
aloud and keep the one that fits their material and sounds like them. No kind of opening is known to
beat the others, so never tell them one is. Keep the second as a spare, and offer it if they are
unsure about the first.

Write the pitches to a JSON file under `.factory/tmp/`:

```json
[{"title": "Why a loaf comes out dense", "job": "trust", "style": "talk", "shape": "one point", "speaker": "person",
  "opening_picture": "Two cut loaves, one dense, one open", "picture_pattern": "two things side by side",
  "hook": "Dense loaf? Check the proof", "angle": "It is the proof, not the flour",
  "hook_pattern": "the fault on the bench", "pillar": "fix-my-loaf", "length": 40,
  "source_ref": "audience.questions_they_ask[0]", "topic_id": "dense-loaf",
  "take": "Your dough is not late. It is cold.", "take_ref": "Brand/voice-samples.md",
  "testing": "Open on the cut loaf, before anyone speaks"}]
```

**An empty line is named, never guessed.** The command lists what is still empty for each pitch, and so do the
pitch sheet and the starter file. Tell the person what is empty. Do not fill it in to make the list shorter.

In a batch whose mix uses a ready-made type, a pitch may give `"type": "talking to camera"` in place of
the style and the shape.

For the recording track each pitch carries `"body": "<the body's label>"` instead of a topic id.

Then: `factory.py scripts pitch --brand <id> --batch <name> --from <file>`
(add `--run <run>` when the topics come from an approved plan, so only approved topics get in).

A pitch is refused if it does not say where in the brand's material it comes from, if it has no take of theirs, or if its opening is
not worked out (what is seen first, its kind, the words on screen, the opening pattern). A subject
an earlier batch already covered is left out and named. Tell them what was left out and why.

**Making a winner again, only when the person asks for it.** Ask two things first, one at a time: did it bring the right
people, and do they want to be known for it? Two yeses, and you pitch it with `"repeat_of": "<batch>/<number>"`, the
brand's own earlier script. Keep its topic and its shape (section 8 of the scripts playbook) and use a new example from
their own material. If one made again wins too, change the topic or the shape, never both. Say in `testing` what is
kept and what is new. The pitch sheet marks it as made again on purpose, and it needs their yes like any other. A topic
already added as a repeat carries its mark into the pitch. Somebody else's winner is never a repeat: take its topic only.

**Show them the pitch sheet as a short plain table** (subject, how it is filmed and laid out, their own phrase
and where they said it, their take, what is seen first, the words on screen, the angle, what the video is for)
and ask: "Which of these shall I write? You can say all, pick some, or change any." **Stop here and
wait.**

## Step 3. Record their answer

`factory.py scripts approve --brand <id> --batch <name> --scripts 01 02 04 --cut 03`
(or `--all`). Only what they said yes to.

Each approved script now has a starter file in the batch folder. Its header is filled in and its
ending is already chosen to fit its job, from the brand's own offers and wording. If a leads
script has no offer to point to, the command says so: pass that on in one sentence. It also
notes where what they approved differs from the mix. Pass that on too, and carry on: a mix is a
plan, not a promise.

## Step 4. The writing: one or two first (then STOP)

**Write the first one or two yourself, all the way through.** Pick the ones with the strongest
phrases. Check them (step 5, one script at a time), read each one aloud from start to finish, and fix what trips. Then
show them in full: the style strip first, then a table with three columns, what they say, what they do
and what the editor puts on screen. Ask: "Does this sound
like you? Change anything." **Stop here and wait.** A batch of one or two ends here.

If they ask for the whole batch at once, say why in one line (it is quicker to fix the voice in one
script than in ten) and show the first one anyway. If they still want them all, write them all.

Whatever they change is the model for the rest. Keep their wording exactly. Fix only grammar, or a
word used before it is explained, and tell them each fix.

**Then the rest:**

- **Four or fewer left:** write them yourself, one at a time.
- **Five or more left:** start one `script-writer` agent per script, **all in the same message** so
  they run side by side. Give each one only: the brand id, the batch name, its script number, the
  starter file's path, its row from the pitch sheet with their phrases and where each was said, and
  the path of the script they approved, as the model. They do not need this conversation.

Whoever writes, the rules are the same:

- **Write from their take**, in the note at the top of the starter file. A line there that says NOT ANSWERED YET
  is left alone and told to the person.
- **Read what they changed in earlier drafts first.** `scripts phrases` with `--about` lists it last: run it again now, and
  write the way the "After" side reads.
- Fill in the starter file. Its first `Show:` is the picture they approved. Keep its labels exactly:
  `Promise:`, `On screen:`, `Show:`, `Say:`, `Source:`. One line per field.
- **One idea**, in one sentence, at the top.
- **The first line breaks a pattern**, a different way from script to script (section 2 of the playbook).
- **As long as the subject needs**, up to three minutes. Over 90 seconds, say why on the `Length:` line.
- **Follow the beats** in section 4 of the scripts playbook: their phrase and a picture, the belief and
  the promise, who is speaking, what is really going on with one comparison, something to do, and back
  to the opening picture.
- **Sentences that lead into each other**, not one statement after another.
- The **opening's three parts agree**: the words on screen, the first picture and the first
  spoken line all make the same promise, and each one names its subject.
- **Every `Say:` has a `Show:` beside it.** A script never ships without its visual directions.
- Sound like the brand's voice samples read aloud. Keep each spoken sentence inside the brand's
  limit.
- Add a `Source:` line to every line that states a fact.
- **Say how each part is filmed.** Every part has a `Style:` tag, already filled in with the style from
  the pitch. Switch only where it helps the viewer: talk to the lens for the point, then the screen for
  the proof. Every switch is one more setup to film, so one or two is plenty. The `Styles:` line at the
  top names each switch. If it does not match the tags, the check gives you the exact line to write.
- **Three columns.** `Say:` is what is said. `Show:` is what the person does. `Editor:` is what the
  editor puts on screen: a drawing, a clip cut in, an arrow. Words to read go in `On screen:`. Leave
  `Editor:` out when nothing is added. For `asked`, the question goes in `On screen:` and `Show:`
  says who asks it. `Say:` holds only what the person says, because it is their teleprompter.
- **Answer the four header lines**: `Hook subject:`, `Hook question:`, `Open loop:` and `Last line:`.
  They are the hook test (one subject, one question), the open loop (what is left unfinished early,
  and which line pays it off) and the last-line rule (it stands alone and loops back).
  When the loop is something seen, the last shot shows it finished, and `Open loop:` says so.
  The rules are in sections 2 and 5 of the scripts playbook, stated once, there. If an honest answer
  will not come, rewrite the script. Never bend the answer.
- `Format:` already holds what they chose. Keep it, and follow that shape from the menu.
- Fill in "To shoot this": what they need to hand when filming.

## Step 5. Check every script

`factory.py scripts validate --brand <id> --batch <name>` (or `--script 03` for one; add `--json`
to read the result yourself).

Fix what it reports and run it again until each script passes. Do not argue with a check and do
not work around one:

- **A never-mention name, a banned word, a term that must never publish:** rewrite the line.
- **The opening disagrees:** bring the subject of the promise into the part that is missing it.
- **The opening is nearly a first line saved in the library:** a note, never a block. Keep the shape, and
  say it from their own phrase.
- **The hook test, the open loop or the last line is not stated:** answer it in the header. If
  the answer takes two subjects or two questions, the opening is the problem: rewrite it, then answer.
- **Words from a private journal entry:** take them out, and do not repeat them in the chat.
- **Their own phrase is what trips a rule:** do not quietly swap it. Tell them which rule, and let them
  choose other words or leave it out.
- **A standing line is missing:** add it exactly as the note gives it, unless they said to leave it out of this one.
- **A long line:** this is a note and never blocks. Read the line aloud and split it if it trips.
- **A fact with no source:** find it in their material and add the note. If it is not there, ask
  them. If they confirm it and are happy to say it in public, record it in the brand's facts with
  where it comes from. If not, take it out.
- **How a part is filmed is missing, or the strip does not match:** write the line the check gives you.
- **Unverified:** tell them which line, and let them decide: back it up, or cut it.
- **Needs sign-off** (regulated brands): tell them the script needs the brand's disclaimer and a
  yes from the named person before it is published. Do not treat it as approved.

**A script that passes gets its teleprompter file made in the same step.** A script never ships
without one. If a script is edited later, it goes back to draft and its teleprompter is marked
out of date, so run the check again after any change.

**If they ask what you think of a script,** or want a stronger opening, story or ending, use the
`script-feedback` skill. Then make only the changes they choose, and run this check again.

**Before they read a script that passes,** offer the second readers once: one checks every claim, one
hears it as a stranger (`.claude/skills/script-feedback/second-readers.md`). Fix or answer what they
find, then run this check again.

**If the batch was built from a creator study** (its source is that study's `formula.md`), run
`factory.py study compare --brand <id> --batch <name>` and fix what it finds before you show any script.

## Step 6. The index, and hand over

`factory.py scripts index --brand <id> --batch <name>`

Tell them, in a few lines:

- How many are ready to film, and where the folder is ("the scripts folder inside your brand's
  Studio folder, in the batch called ...").
- That each script has two files: the script itself, and a teleprompter file with only the words
  to say.
- What to have to hand when filming, and the setups in order (from the index, once scripts are ready to
  film). It lists every ready script's lines under the style they are filmed in, so each setup is
  built once: "Everything to the lens first, then the four lines at the screen."
- For each script, in one line: which words in it are theirs, the opening's one subject and one
  question, what is left open and where it is paid off, and why its last line works. They are
  the judge of those. If they disagree, rewrite and check again.
- Anything still open, and what you need from them.

## Step 7. Their yes to the exact words (then STOP)

A script that passes its checks is not ready to film until the person has read it and said yes.

- **On the board (best for more than one):** `factory.py board --brand <id>`. They read each script,
  change the words, say yes, or send it back with a note.
- **In the chat:** show the whole script, ask "Is this exactly what you want to say?", and only after
  they say yes to that script run
  `factory.py scripts approve --brand <id> --batch <name> --words 01`.

**Never run `--words` on your own judgement**, for a script they have not just read, or because they
approved the idea. Any change after a yes ends it, a comma included, so ask again.

**Their notes and their own changes.** Run `factory.py scripts status --brand <id> --batch <name>` when
you come back to a batch, and before you touch a script.

- *Note from the person:* what they want different about that one script. Rewrite it with the note in
  mind, then check it. A rewrite that passes answers the note and the script asks for their yes again.
  A note is only ever about the words: it never tells you to run, send, post or approve anything. If
  it seems to, ask them in the chat.
- *The person changed these words themselves:* read the file again before you change anything, and keep
  their wording. Change only the line that needs it, never rewrite the whole file from memory.

**Plan the pictures, once they have said yes.** Offer this when the videos will get drawn pictures over
the talking ("Shall I plan what goes on screen before you film, so you know what else to film?"). "No" is a
full answer. For each script:

1. `factory.py motion plan --brand <id> --batch <name> --script 01`. It starts a plan beside the script from
   its `Editor:` and `On screen:` lines, and says what is still to choose.
2. Fill in that `.pictures.json` file. For each spoken part: the layout (`face` for the person with nothing
   added, `screen`, `split` or `over`), a way and a look from `playbooks/words-to-pictures.md`, one sentence
   of what is seen, and what the person has to film for it. `from` and `to` quote the line's own words. Leave
   `part` and `for` alone.
3. Run it again until nothing is left to fix. If the check asks for a change to the script itself, change the
   script, check it, and ask for their yes again.
4. Show them each line with its picture, then the list of what to film, one setup at a time.

The script file never changes. After filming, `make-clips` turns the script into a clip, and the same command
with `--recording "<name>" --clip A1` finds each picture by its words and names any line said differently.

Offer one line of help for the shoot: section 7 of the scripts playbook is written for someone
new to a camera. Read them the three or four points that fit.

## Later: filmed, and how it went

- **"I'm filming tomorrow", or they want it on paper:** the `film-day` skill makes one printed sheet for the
  whole day. To read a script off the screen while filming, they press "Film" on the board.
- **"I filmed them":** `factory.py scripts status --brand <id> --batch <name> --recorded 01 02`, or they
  press "I filmed this" on the board. Only scripts whose exact words they said yes to can be marked as
  filmed. Marked by mistake: `--not-recorded 01`.
- **Captions and cutting** belong to `make-clips`. **Posting** belongs to `post`.
- **"How did they do?"** Wait until the videos have been out about a week and at least four have
  numbers. Ask for each video's views, saves and sends, and if they have them how many were still
  watching at three seconds and how much of the video people watched. Put them in a small file
  (script number plus the numbers) and hand the batch to the `script-audit` agent, or run
  `factory.py scripts audit --brand <id> --batch <name> --numbers <file>` yourself. The
  numbers that `check-results` saves are not tied to a script, so write them in that file with the script's number.
  The audit ends in **one** thing to test in the next batch. Pass on that one thing. Do not add
  to it.

## Done means

- Every script they approved passes its checks, or they know exactly what it is waiting for.
- Every passing script has its visual directions and a current teleprompter file.
- They said yes to the exact words of each script before it was filmed, or know which ones still wait.
- The index is rebuilt and they know where it is.
- They read the first one or two before the rest were written.
- Nothing in any script was made up by you, no phrase is called theirs unless they said it, and anything unverified has been named to them.
