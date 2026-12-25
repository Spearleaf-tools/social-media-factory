---
name: riverside
description: Turn a Riverside recording (a face video, often with a shared screen) into one edited widescreen video and several vertical shorts. Use when the person says "I just recorded on Riverside", "check Riverside", "get my Riverside recording", "edit my screen share video", or "is there anything new from Riverside". Finds the downloaded tracks, files copies, transcribes, takes out the mistakes they called out, switches between face and screen, then stops for a yes. Needs a Riverside account. For a recording made anywhere else, use make-clips.
---

# Riverside

**download → find → file → transcribe → choose and plan → render → stop for a yes.**

Everything after the download works on this computer. This tool never signs in to Riverside.

## Before you start

- It needs a Riverside account, the video tools (setup, `--tier video`) and an ElevenLabs key for the transcript.
  **Say the cost first: about 22 cents per hour of audio.**
- Riverside limits how many hours of separate tracks each plan may download. Its own pages said, in December 2026,
  2 hours on the free plan and 15 or more a month on paid ones. If a download button is greyed out, that is the
  usual reason. Do not tell them to upgrade before you know it is the reason.
- Always name the brand. If they have several and did not say, ask.

## 1. Get the tracks onto this computer

**The normal way: they press the buttons.** Tell them, in these words or close to them:

> In Riverside, open the recording and find its **Tracks**. For your own camera, and again for the screen share,
> choose **Download**, then **Aligned video**. Riverside takes a few minutes to prepare each one. Tell me when both
> are in your Downloads folder.

With guests, one Aligned video for each person as well. **Aligned** matters: those files start at the same moment, so
the picture can switch between them. The "raw" ones may not. Riverside's help pages say recordings made in its phone
or Mac app may only have raw tracks; step 2 says what to do then.

**If you can use a browser they are already signed in to,** offer to press the same buttons for them. Only with
their yes, only on their own account, and only this:

1. Open riverside.com in that browser. If it asks for a sign-in, stop and let them sign in themselves.
2. Open their recordings. Read out the newest takes, with dates and lengths. Ask which one.
3. Skip a take that is still uploading or processing; say so.
4. In that take's Tracks, press Download, then Aligned video, for each track you need. Nothing else: never delete,
   rename, share, publish or change a setting.
5. If the page looks different from this, or a button is missing, stop and ask them to do it.

Never read Riverside's hidden web addresses, never write a script that collects from the site, and never open a
file's address directly. If you have no browser, the normal way is complete by itself.

**Riverside's own connection for programs (its API)** is, by its help pages, for certain Business plans and is
switched on by their contact at Riverside. This tool does not use it. Say so if they ask.

## 2. Find it and file it

`factory.py riverside find --brand <id>` looks in the Downloads folder (add `--from "<folder>"` for another one). It
lists each new take with the tracks it believes belong together, leaves alone what is still downloading, and says what
was filed before. Read the pairing to the person: "a 14 minute video of you, and the screen share. Is that it?" If a
line says **Please check**, ask about exactly that.

Then, with a short name made of the recording date and the topic:

`factory.py riverside file --brand <id> --take <take> --name "2026-09-12 Dense loaves"`

It **copies**. The downloads stay where they are. If the pairing is wrong, name the files yourself with
`--face "<file>" --screen "<file>"` instead of `--take`.

If it says two tracks are not on one timeline: download both again as Aligned video. If Riverside does not offer that,
find something that shows in both (a click they mention out loud), work out how many seconds later the screen file
started, and add `--screen-late <seconds>`. Then check that moment in the finished video.

**Several people, each on their own camera.** Riverside puts only each person's own voice in their file, so filing also
makes `Everyone.m4a`, with all of them. The rest of this page is for one face; do this instead:

1. Transcribe `Everyone.m4a` (step 3), with `--speakers <how many>`.
2. Ask who is on camera A, B and so on. Then, instead of naming the voices by hand:
   `factory.py riverside voices --brand <id> --recording "<name>" --person "A=Ava Lindqvist" --person "B=Jonah Pell"`.
   It names each word by whose microphone was live, and says what the transcript had under the wrong person. Do not
   skip it: a long stretch under the wrong name shows the wrong face and misquotes somebody.
3. Follow "Two cameras" in `.claude/skills/make-clips/SKILL.md`. These tracks already start together, so line them up with
   `--a-offset 0 --b-offset 0 --sound Everyone.m4a`; finding it by sound cannot work, as no voice is in both files.
4. **Three or more people:** two cameras at a time. Give the two who talk to each other in the clip, and name everybody
   else with `--off-camera`. For another pair, run `sync` again with their cameras, then `multicam clips --only <clip>`.

## 3. Transcribe

`factory.py transcribe --brand <id> --recording "<name>" --media Face.mp4` shows the cost
and sends nothing. On their yes, the same with `--confirm`. If more than one voice is heard, name the voices (make-clips,
step 2). The transcript must come from the **face** file, or from `Everyone.m4a` when there are several people.

## 4. Read it, then choose

Read the whole transcript yourself.

**Mistakes.** Look for what they called out ("that was a mistake", "let me say that again") and where the good
version begins. In the wide video these are the gaps between the stretches you keep: from the end of the last good
sentence to the start of the new try, with the call-out itself gone too. When you are not sure, keep it and ask.

**Shorts.** Propose about five, each one idea that makes sense to somebody who has seen nothing else. Follow
`playbooks/clip-rubric.md`; hooks are their own words. **The person chooses.** Then do what make-clips does, steps 3 and 4:
write the cut list with `Cut from: Face.mp4` and `Offset: 0`, then `check-cut-list`, `rough-cut` and `fine-cut`. Add
`--retakes` to the fine cut if they stumble inside a short: they see that list and say yes to it.

A number they say that is not on their screen or in their brand's facts is unverified. Tell them, or leave it out.

## 5. The edit plan

Save it as `edit-plan.json` in the brand's Output folder, under video, the recording's name, riverside:

```json
{
  "brand": "maple-and-main",
  "recording": "2026-09-12 Dense loaves",
  "wide": {
    "title": "Why loaves come out dense",
    "keep": [["00:00", "05:12.4"], ["05:31", "14:02"]],
    "layouts": [
      {"from": "00:00", "show": "face"},
      {"from": "00:41", "show": "side"},
      {"from": "02:10", "show": "face"}
    ]
  },
  "shorts": [
    {"clip": "A1", "layouts": [{"from": "02:14", "show": "both"}, {"from": "02:31", "show": "face"}]}
  ]
}
```

All times are the transcript's. A layout holds until the next one starts, and starts at the beginning of a sentence.

A short that opens in the middle of a sentence is refused: move its start in the cut list. Only when the person has heard
that opening and wants it, write what they said on that short, for example `"start_agreed": "Ava, 3 May: yes, open there"`.
Never write it for them. Nothing allows an end in the middle of a sentence.

| Wide | Short | Good for |
|---|---|---|
| `face` | `face` | Opinions, stories, the first and last lines |
| `side` | `both` (screen above, face below) | Talking about something on the screen |
| `corner` (covers the bottom right of the screen) | | Working through something on the screen |
| `screen` | `screen` | Small details. Use it briefly |

Show the screen when what they say needs it, and go back to the face when it does not. **Look at the screen video**
before choosing: open a few frames if you can, or ask what is on it. If much of the shared screen is empty or
shows browser tabs, add `"screen_area": [left, top, width, height]` as shares from 0 to 1, for example `[0, 0.08, 1, 0.92]` to leave
out the top strip. Check too that nothing private is on it (messages, customer names, keys); if there is, do
not show the screen there, and tell them.

`factory.py riverside plan-check --brand <id> --recording "<name>"` proves the plan: changes on sentence starts, at
least 2 seconds per layout, the face not cut off, the screen really being shared at that moment, shorts that are not
cut off mid-sentence, and the brand's rules on the wide video. It prints every word that would be cut, and anything
that still sounds like a mistake (**STILL IN**). Fix what it finds. It cannot tell whether an idea makes sense by
itself: you read each short for that.

`factory.py riverside render --brand <id> --recording "<name>" --dry-run` prints the list of shots.

## 6. Make them

`factory.py riverside render --brand <id> --recording "<name>"`. One at a time: `--only wide` or `--only A1`. A long
recording can take as long as it lasts, or longer on an older computer. If it is stopped, run it again; finished
shots are kept.

It keeps nothing whose picture and sound differ in length. For each video it also saves a page of stills: look at it
(face whole, screen readable, right thing at the right time) before you show anybody.

Then `factory.py validate-cuts --brand <id> --recording "<name>"` listens to the shorts, as for any clip.

## 7. Stop

Tell them, in a few lines: how long the wide video is, **what was cut, in their words**, which shorts were made and
what each says, and anything held or unverified. Then wait. The shorts are **trimmed, not
edited**: no title, no graphics, no captions. Say that, and say editing is the next step. Nothing goes out.

- **Changes:** edit the plan and render again. Only what changed is made again.
- **Yes to the shorts:** make-clips, step 6 (graphics or a full edit, versions, captions, descriptions), then **post**. Every version keeps
  the whole picture, so a screen-and-face short is never cropped or mirrored.
- **Yes to the wide video:** **youtube-video** for the title, thumbnail and description. A wide video on HOLD needs the
  brand's disclaimer and a sign-off first.
- If the fine cut is run again afterwards, the plain clips come back. Render again before making versions.

## "Is there anything new?"

`factory.py riverside find --brand <id>` answers that, as often as they like, and
`factory.py riverside status --brand <id>` says where every filed take stands. It only looks in the folder: a recording
nobody has downloaded cannot be seen, so never say "you have not recorded anything". Nothing runs by itself.
