---
name: edit-reel
description: Turn one video a person filmed of themselves on their phone into a finished Reel, inside Instagram's own Edits app on a Mac, or with the built-in clip tools when there is no Mac or no app. Use when they say "I just filmed this", "make this a Reel", "edit this phone video", "I AirDropped a video", "cut my mistakes and add captions", "cut that bit" about a Reel in progress, or "set up the Edits app". One person talking, one take per video. Not for podcasts, interviews or two cameras (make-clips), or long YouTube videos (youtube-video).
---

# Edit a Reel

They film themselves talking, without stopping. When they get a line wrong, they pause and say it
again. You pick the good takes and write the title; the tool does the cutting, the sound, the
captions and the export. The person ends with a finished upright video either way:

- **A Mac with Instagram's Edits app:** steps 1 to 7 below.
- **Windows, or no Edits app, or it will not answer:** "Without the app", further down.

## Which way?

Run `factory.py reels check`. It says one of these in plain words:

| It says | Do this |
|---|---|
| Ready | Step 1 |
| It only runs on a Mac | "Without the app" |
| The app is not on this Mac | Offer both: install it (free), or go without. Default: without |
| Not connected, or refused the key | "Connecting the app", once, or go without |
| Opened, but not answering | The switch is off or the address changed: "Connecting the app" |
| The app answered differently | Instagram has changed it. Go without the app, and say so. Do not try to work around it |
| Another project is open | Ask them to save and close it in Edits. Never touch it |

## Connecting the app (once)

**Instagram does not document this part of the app, and it can change without notice.** The steps come
from other people's published guides and from use, so if a screen does not match, ask for a screenshot
with no codes in it.

1. They install Edits from edits.instagram.com/desktop and sign in with Instagram. It is free. It needs a
   Mac with Apple silicon and macOS 15.1 or later. Being signed in keeps projects with their Instagram
   account, so the video goes into Instagram's app.
2. In Edits: **Settings**, then **Automation**, then turn on the automation server.
3. That screen offers a line to copy for an AI app. It holds an address (it starts with
   `http://127.0.0.1:`) and an access token (the long code after the word Bearer). Follow the setup
   workflow's "Keys and your AI tool" and "Adding a key": open the keys file for them, and they paste the
   address after `INSTAGRAM_EDITS_ADDRESS=` and the token after `INSTAGRAM_EDITS_KEY=`. **Never ask for the
   line in the chat**, and do not run it for them.
4. Run `factory.py reels check` again.

## The steps

Work on **one video at a time**: finish it before starting the next. The app can only hold one edit.

1. **Bring it in.** They send the video to the Mac (AirDrop puts it in Downloads).
   `factory.py reels new --brand <id> --video "<file>" --name <short-name>`. It works on a copy. The original
   is never changed: leave it where it is.
2. **Read the words.** `factory.py reels takes --brand <id>` prints numbered lines, such as
   `[41-56] (+1.3s) We bake every morning.` It also marks takes that look wrong and offers a starting
   point. (Another language: add `--language es`.)
3. **Choose the takes** (rules below), then cut:
   `factory.py reels cut --brand <id> --keep "14-124,141-270"`. It prints the text that is left. Read it once,
   as a viewer who has seen nothing else, and look at every join it lists.
4. **Write the title** (rules below) and offer it to them in one line. Then
   `factory.py reels finish --brand <id> --title "<title>"`. A minute of video takes a few minutes.
5. **Look at it.** Open the picture of six frames. Is the title readable, and clear of the face? Are the
   captions clear of the chin? Is anything black or frozen? If you cannot open pictures, ask them to look.
   Read the captions for misheard names. A fix is a respelling of what they said, never a change of words:
   `factory.py reels finish --brand <id> --title "<the same title>" --fix "Mapel=Maple, Eva=Ava"`.
   Use the brand's own spelling, from its settings.
6. **Show them.** Open the finished video, and say in one sentence what you cut.
7. **Their notes.** "Cut that bit": find its word numbers in the lines from step 2, then
   `factory.py reels drop --brand <id> --words "317-320"`, then finish again. The captions are made
   afresh and your corrections are kept. For anything else (move the title, trim a frame), change it in the
   app with them, or change the brand's settings below and finish again. If a note cannot work in the
   picture, make the closest sensible change, show it, and ask.

`factory.py reels status --brand <id>` shows every video in progress. With several, add `--name <name>` to
each step. To choose takes again from the beginning: `factory.py reels remove --brand <id> --name <name>`
shows what would go; with `--confirm`, on their yes, it deletes only the project and the copy this tool made.
Then start at step 1. A finished video from before stays, and the new one is saved beside it as `<name>-2`.

## Choosing takes

- **The last complete attempt of a line wins.** Take out every earlier one, from where it starts to
  where the good one begins. Sometimes a whole paragraph is said again, not just a sentence.
- **A restart does not always start a new line.** The end of one line can be the failed start of the next.
- **Check every join.** After a cut, does the next sentence still make sense? Take out an opening that
  points at nothing now: "like I said" when they no longer say it, an "and" or "so" left hanging.
- **Two calls to action: keep the later, complete one.** Keep the goodbye too, unless it is said again.
- Keep the original order. Never build a sentence they did not say.
- **When in doubt, keep.** Something extra is one small note to fix. A lost sentence means starting again.

The tool's own suggestion only finds repeats that open with the same words. Read the lines yourself.

## The title

- 8 words or fewer, and true to what they really say in this video. Name what the viewer gets.
- No number unless they say it in the video **and** it is one of the brand's recorded facts. The tool refuses
  it otherwise. If the number is true, add it with `factory.py facts` and its source. If not, leave it out.
- It shows for the first three seconds.

## The look belongs to the brand

Ask once per brand: "Would you like to choose the caption and title style, or shall I use the app's
standard one?" `factory.py reels looks` lists the names. Save their choice with `update-brand` (the same way
as other settings) as `{"video": {"reels": {"caption_style": "<name>", "title_style": "<name>"}}}`. They can also
set `title_colour` (one of the brand's colours), `title_box` (true or false) and `title_height` (percent
from the top). Show a frame before saying the colour works.

## Music, and posting it

- Music from Instagram's library inside the app is licensed for posting **from Instagram itself** only. For
  a video that will be scheduled, or goes on TikTok or YouTube, use none, or their own licensed track.
- The finished file is in the brand's Output folder, under reels. Nothing has been posted. Once they have
  watched it and said yes, either they post it by hand, or copy it into the brand's video inbox and
  follow **post** (section C).
- If the tool says a video needs a disclaimer or a sign-off, it stops on purpose. Make that video with
  **make-clips**, which puts the disclaimer on the picture and records who signed.

## Without the app

The Social Media Factory's own tools make the same Reel, on Mac or Windows, following `.claude/skills/make-clips/SKILL.md`:

1. Put the video in its own folder in the brand's Inputs, under Recordings. Transcribe it (this costs
   about 22 cents per hour of audio: say so, and get a yes).
2. Make one clip of the whole take: one body, from the first good word to the last.
3. `factory.py rough-cut`, then `factory.py fine-cut` with `--retakes`: it lists the wrong takes, and cuts them on
   their yes. The rules for choosing takes above apply here too.
4. `factory.py variants plan` (add `--versions 1` when they want just one), then `render` and `verify`, for the
   captions, the on-screen title and the final check.

**Tell them what differs:** transcribing costs a little instead of nothing; captions and title are drawn in
the brand's own fonts and colours instead of Instagram's styles; background noise is not cleaned up; there is
no project to open in Edits afterwards, so songs from Instagram's library are added when posting, in
the Instagram app. It comes out upright and at the same loudness, ready to post.
