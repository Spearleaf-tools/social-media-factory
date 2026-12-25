---
name: answer-video
description: Make a short vertical video that answers one question people really ask, spoken by a voice made with AI over designed pictures with captions, with nobody filmed. Use when the person says "make an answer video", "answer this question in a video", "a video without filming me", "faceless video", "use an AI voice", "two voices, one asks and one answers", or "turn our customers' questions into videos". One narrator or two people. Needs ElevenLabs, and shows the cost before anything is made.
---

# Answer videos

One question, one honest answer, about a minute or less. Every step stops for the person. A batch is
a group of videos made together, and shares one spending limit. Speak plainly: say "the voice", "the
pictures", "the cost", never file names or settings.

**Left out on purpose:** no talking faces, no lip sync, no paid video service. If they want a face on
screen, film them (`make-clips`), or use a still photo of them in a picture.

## 1. Choose the question

Use one people really ask. Look in this order:
1. The ranked question list, if there is one (`research questions`; the `research` skill makes it).
2. The brand's own list of what customers ask.
3. A question the person gives you in the chat.

Offer three, recommend one, and say why. Skip a question the brand can't answer from its own knowledge.

`python factory.py answer-video new --brand <id> --batch <batch> --name <video> --from "audience.questions_they_ask[0]"`

From a question list, `--from` is `"<the list's folder>#q03"`. From the chat, it is `person`, with
`--question "<their words>"`. Add `--two-people` for one voice asking and another answering.

## 2. Write the script

Open the file it made. Work out what the person asking is worried about, then write for that.

| Part | What it does |
|---|---|
| question | The exact question, whole, first. No greeting. |
| answer | The complete answer, out within about 15 seconds. Somebody who stops here has what they came for. Its `source` names the fact it rests on. |
| detail | What makes the answer useful: the exception, the how, the mistake to avoid. Only what helps. |
| next | One small thing they can do now, about this question. Mention the brand only when it is the honest next step. |

- Write for the ear: short sentences, everyday words, one idea in each line.
- "It depends" is an answer only when you say on what, and what to do in each case.
- Every number needs a recorded fact. Ask the person for it, open where it comes from, and record it
  with that source (`write-posts` shows how). Never fill in a number from memory.
- Never make up a customer, a story or a result. In a two-person video the asker is a voice and
  nothing more: no name, no history, no "I bought this last week".
- The asker speaks like somebody who wants to know, never like somebody praising the brand.
- `description` is one or two plain sentences. The sources and the AI line are added for you.

In a batch, don't let two videos open the same way or lean on the same sentence.

`python factory.py answer-video check --brand <id> --batch <batch>` reads the whole batch. Fix
everything it stops on, and show the person what it only points out.

A fact nobody has looked at for six months is flagged. Open its source. If it still says so:
`python factory.py answer-video recheck --brand <id> --fact <fact>`. If you could not open it, say so
and don't mark it.

Then read the script once as a stranger: does the answer match the question, is anything stronger than
its source, does the last line still help? Fix it before the person sees it. For the first video of a
batch, or any strong claim, offer the two second readers: save the spoken lines as a text file and follow
`.claude/skills/script-feedback/second-readers.md`.

## 3. Choose the voices

A voice for each role, saved once: `narrator`, or `asker` and `answerer`. They pick in their own
ElevenLabs account and give you the voice's id. For two people, choose voices that are easy to tell
apart.

- One of ElevenLabs' own voices: `python factory.py answer-video voices --brand <id> --role narrator --voice-id <voice> --kind library`
- A copy of a real person's voice, theirs included: only with that person's permission. Ask who it is,
  what they said, the day they said it, and whether they are a public figure. Then the same command with
  `--kind copy --person "<name>" --permission "<their words>" --date <day> --public-figure no`

Never write the permission for them, and never guess any of it. A public figure's voice is refused. If
a "library" voice sounds like somebody famous, choose another.

## 4. Draw the pictures

One picture for each idea, in `pictures`. A line with no `picture` keeps the one before it. Each is a
free design in the brand's look; `make-visuals` has the drawing rules and they all apply here.

- `html` goes in the clear area above the captions, about 800 wide. Captions can never cover it.
- `backdrop` fills the whole frame behind it, and has no words.
- `seconds` (3 to 15) makes it a short movement; leave it out for a still.
- `plan`, beside `pictures`, says the idea and how it is shown, the same as for any free design.
- `source` names the fact when a picture shows a number.
- Show the idea, don't repeat the caption. Something should change every few seconds.
- A still of a presenter only from a photo the brand may use. Never a made or stock person who could be
  taken for the speaker.

`python factory.py answer-video preview --brand <id> --batch <batch> --name <video>`

It costs nothing and sends nothing, but it refuses until a voice id is saved for each role (section 3), and that
needs an ElevenLabs account. Look at every picture yourself first and fix what is weak.

## 5. Get the yes

Show the person the pictures, every word that will be spoken, the text under the video, and the cost.
Only after they say yes:

`python factory.py answer-video approve --brand <id> --batch <batch> --name <video> --by "<their name>"`

Never record a yes they did not give. Change a word, a picture or a voice and it needs a new preview
and a new yes. In a regulated business the yes has to come from the person named for sign-off.

## 6. Make the voice

Run `python factory.py answer-video speak --brand <id> --batch <batch> --name <video>`. It says the
cost and sends nothing. Tell them the amount, and add `--confirm` once they agree.

Lines already made are kept, so changing one line pays for one line. A batch stops at $2 in all. Raise
it only when they say so, with `--cap 5`. The amount is an estimate at list price; what leaves their
plan shows in their ElevenLabs account.

Listen to every line. If a name comes out wrong, add how to say it to the brand's voice settings
(`say_as`, explained in `make-a-film`), show the preview again, and make that line again.

## 7. Make the video

`python factory.py answer-video render --brand <id> --batch <batch> --name <video>`

It puts voice, pictures and captions together, and refuses to keep a video whose sound and picture
don't match, whose sound is too quiet or loud, or whose answer comes too late. Look at the contact
sheet. Then the person watches it all, with the sound on.

## 8. Post it, and say it is AI

Run `python factory.py answer-video deliver --brand <id> --batch <batch> --name <video>`, then again
with `--confirm`. It copies the video and its words into the brand's finished-videos folder and posts
nothing. From there it goes out like any other short, with its own yes (the `post` skill).

The text under the video always says the voice is made with AI. Don't take that line out. Each app also
has its own label, which the person turns on when it is posted. Checked 23 December 2026:

| App | What to do |
|---|---|
| YouTube | In YouTube Studio, under Attributes, answer "AI use". It is required for realistic content made with AI. Copying your own voice for a voice-over is listed as a small change that doesn't need it, and other made voices aren't mentioned, so choose Yes when unsure. [YouTube's page](https://support.google.com/youtube/answer/14328491) |
| TikTok | Before posting: More options, then turn on "AI-generated content" (See more, on a computer). Required for realistic sound made with AI. It can't be taken off afterwards. [TikTok's page](https://www.tiktok.com/support/faq_detail?id=7636670084747893268) |
| Instagram and Facebook | When sharing the reel, turn on the label for content made with AI. Meta asks for it on realistic made voices. The exact place on Facebook wasn't confirmed, so look for it on the last screen. [Meta's page](https://www.meta.com/help/artificial-intelligence/1783222608822690/) |
| LinkedIn | No setting to turn on was found, so the line in the text does the job. [LinkedIn's page](https://www.linkedin.com/help/linkedin/answer/a6282984) |

The Factory can't confirm that a video scheduled through Metricool carries these labels. When one is
needed, post that video by hand in the app, or turn the label on in the app right after it goes up
where the app allows it. These pages change: open the link before the first video of a batch.
