# Two second readers, before the owner looks

Whoever wrote a piece cannot see what is missing from it. So before the owner reads a finished script, post
or set of carousel words, two readers who did not write it each take one look:

- **The fact checker** gives every claim a verdict, against the brand's own files and any page the
  piece names as its source.
- **The first-time reader** is the viewer: never heard of the brand, half-watching on a phone. It flags what
  is unclear the first time.

It is free, it changes nothing, and it is advice, not a gate.

## When

After the piece has passed its own checks (`scripts validate`, `posts add`, `youtube teleprompter`) and
before the owner reviews it. Offer it once, in one line: "Want two fresh readers on this before you look?
One checks the facts, one checks it makes sense to a stranger." For a big batch, offer the first one or two
pieces and anything that makes strong claims. "No thanks" is a full answer.

## 1. Prepare a packet for each reader

- A script or any text file: `factory.py feedback prepare --brand <id> --script "<file>" --reader fact-checker`
- A post in a batch: `factory.py feedback prepare --brand <id> --batch <batch> --id <post id> --reader cold-reader`

One command per reader. Each prints the packet's name and one file, `packet.md`. That file holds everything:
the reader's instructions, the piece as it stands and what that reader may know. It leaves the writer's notes out.

Carousel words are read from the pictures attached to the post, when the Social Media Factory drew them. Before
that, save the words of every card, in order, as one text file. It prints anything that is **not in the
packet** (a picture made elsewhere, a file left out for length). Pass that on: it was not read.

## 2. Have it read

The reader gets `packet.md` and nothing else. Do not tell it what you meant, what you are unsure of, or
what you hope it says. Use the first of these your tool can do:

1. **Helpers.** Start one helper per reader, both in the same message. Tell each only: "Read this file, do what it says, save your
   answer to `<file>`, and open nothing else", with a new file name in `.factory/tmp/`. Read by: `helper`.
2. **A fresh chat.** Ask the person to open a new chat in this folder and paste that same sentence. Come
   back when it is done. Read by: `fresh-chat`.
3. **This chat.** Put the writing aside, open `packet.md`, and work from it alone. Read by: `same-chat`.
   You wrote the piece, so you will miss things a stranger would not. Tell the person that.

If somebody else wrote the piece (the owner, or a helper you started) and you know why it says what it
says, you still are not a fresh reader: that is `same-chat`.

## 3. Check the answer

`factory.py feedback check --brand <id> --packet <name> --review "<file>" --read-by helper`

It refuses a quote that is not in the piece, a source that does not say it, a listed claim with no verdict,
and a fix with a figure nothing supports. **Send the list back to the same reader to correct.** Do not
correct a reader's answer yourself: then it is your reading, not theirs. If the piece changed in the meantime
it says so: prepare again.

What it cannot check: whether the reader judged well, and what an outside page says. It never opens the page.
The reading says so.

## 4. One round, then done

- **Fix what is plainly wrong** in the words you wrote, through the skill that wrote them, and run that
  skill's own check again. A reader's line is a suggestion: keep the owner's voice.
- **The owner's own words are never rewritten to satisfy a reader.** The reading marks lines it can find in
  what they have said or written. Treat words they changed themselves, or told you in this chat, the same
  way. Leave them as they are, and ask.
- **Not worth changing?** Say why in one line. Not every finding is right.
- **Do not send it round again.** One look each, one set of fixes. A new reading is only for a piece that was
  really rewritten, or when they ask.

## 5. Put it beside the piece

`factory.py feedback readings --brand <id> --script "<file>"` (or `--batch` and `--id`) shows the newest
reading by each reader, whether the words have changed since, and which flagged lines are still in it.

When you show the owner the piece, tell them in your own short words:

- **Every line marked not supported that is still there**, word for word, and why. Always, even if you
  disagree. Then their choice: back it up (record the fact with where it comes from), change it, or cut it.
- What could not be checked, and what was not read.
- What was fixed, in a line, and that the new words have not been read again.
- **Who read it.** If it was `same-chat`, say "I checked my own work here, so nobody independent has read it".
  Never call that a second opinion.

The readings are kept in the brand's `Studio` folder, under `readings`. They stay on this computer.
