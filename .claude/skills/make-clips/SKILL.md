---
name: make-clips
description: Turn a recording (a podcast, an interview, a talk, a filmed Q&A) into finished short clips. Use when the person says "clip this podcast", "pull shorts from this recording", "turn this interview into clips", "find the hooks in this", "make rough cuts", "fine cut these", "cut out my mistakes", "add captions", "make versions for my other accounts", "add graphics to this clip", or "I have two cameras". Transcribes with who-said-what, flags compliance, helps the person choose clips from the real transcript, cuts them on the actual words, tightens them, makes captioned versions, checks every file, and hands them to posting. Every hook is a line the person really said.
---

# Make clips

One recording in, finished clips out, in steps you can run together or one at a time:

**transcribe** (costs a little) → **choose** (the person decides) → **rough cut** → **fine cut**
→ **check** → **versions with captions** → **descriptions** → hand to **post**.

## The laws

1. **Every hook is a line from the transcript, word for word.** You never write a hook, and you
   never invent a number. If the recording does not contain a good opening, say so.
2. **The tool flags; a person chooses.** Nothing is ranked. `playbooks/clip-rubric.md` is the
   method: two gates, then six questions. Read it before your first recording.
3. **Off-camera voices stay off.** If a host, coach or interviewer is heard but not the brand's
   on-camera person, nothing they say is a hook or a body. Naming the voices (below) is what
   makes that enforceable.
4. **Regulated claims travel with their disclaimer**, and a clip marked HOLD does not go out
   until the named person has signed it off.
5. **Never delete or move an original recording.** Everything the Factory makes goes in the
   brand's Output folder.

## Needs

The video tools (a second, larger download: use **setup**, `--tier video`) and an ElevenLabs key
for transcription. **Say the cost first: about 22 cents per hour of audio.** Everything after
the transcript is free and runs on this computer. If an editor already made a subtitle file for
the video, that can be used instead of paying for a transcript (`--srt`), with less precision.
**Say what they lose before they choose it:** no fine cut, no captions on the videos, and
`variants verify` cannot check the words, so a person watches each version and delivery takes
`--watched-by "Their Name"`. Subtitles never replace a paid transcript unless they ask for that (`--again`).

## 1. Get the recording in

Each recording gets its own folder inside the brand's Inputs, under Recordings. Put the video
there (copy it; leave the original where it is). `factory.py recordings --brand <id>` lists them.

## 2. Transcribe

`factory.py transcribe --brand <id> --recording <folder> --media <file>` shows the length and
the estimated cost and **sends nothing**. Tell them the cost. On their yes, the same command with
`--confirm`.

Then read the start of the transcript and **name the voices**: ask who each speaker is, and
record it: `factory.py transcribe --brand <id> --recording <folder> --name speaker_0="Ava Lindqvist" --name speaker_1="Jonah Pell"`.
Naming is free. Anyone listed as a host in the brand's settings, and any voice left unnamed in a
recording with several voices, is kept out of clips.

## 3. Find and choose

`factory.py find-clips --brand <id> --recording <folder>` does two things: it flags passages
that break the brand's rules (DROP never ships; HOLD needs the disclaimer and a sign-off), and
it lists stretches worth reading first. It does not score them.

Read the on-camera transcript yourself. Propose clips to the person the way the rubric says:
for each **body** (one idea, complete by itself), two or three candidate **hooks**, each a verbatim
line, often from later in the same answer (the buried lead). Give the person the words and the
times, and let them choose. Then write the cut list in the format `smf/video/cutlist.py`
documents: a reference block (which recording, which exact file, where the times came from),
each body with its hooks, 3 to 7 words of on-screen text (no claims), the credit line, the
gate, and the **boundary words** each cut starts and ends on.

`factory.py check-cut-list --brand <id> --recording <folder>` proves it: every hook and boundary
really is in the transcript, near the time given, said by an on-camera voice. Fix what it finds.
It tells you when a moment sits too close to the host's voice to cut cleanly, and by how much.

## 4. Rough cut, fine cut, check

1. `factory.py rough-cut --brand <id> --recording <folder> --dry-run` shows where every cut would
   land. Then without `--dry-run`. Cuts snap to the boundary **words**, because timestamps drift
   and words do not. If it warns that the cuts are not landing on the words, the video file or
   its offset is wrong: stop and find out, do not pass `--anyway` to silence it.
2. `factory.py fine-cut --brand <id> --recording <folder>` takes out fillers and dead air.
   Smooth, not surgical: it leaves breathing room on purpose.

   **Offer to take out wrong takes** when someone filmed themselves, or a talk has stumbles in it:
   "I can also look for lines you got wrong and said again. You see the list before anything goes."
   - Add `--retakes`. It makes nothing. It lists mistakes they called out ("scratch that", "let me
     start over") and lines they began, dropped and began again (the last try stays), with the
     words that would go, the words either side and the seconds saved.
   - Read that list to the person in plain words, and ask about any that could be a repeat for
     effect. **They approve the list; you never do.** On their yes, run it with `--retakes --confirm`.
     For any they want to keep, add `--leave-in <number>`. If the list has changed since they saw
     it, it refuses: show the new one.
   - Tell them about the "not certain" ones too. Those are never cut. If one has to go, end or
     start the clip somewhere else in the cut list.
   - It only knows the phrases built into it, it works on one voice at a time, and it misses a
     stutter of a word or two, or a new try that opens with different words. Watch the clip.
   - Running the fine cut later without `--retakes` puts the wrong takes back.
3. `factory.py validate-cuts --brand <id> --recording <folder>` listens to every finished clip
   with a second, independent speech model and checks the first words, the joins and the last
   words, and that no words from a wrong take you cut are still heard. A clip that fails is fixed and cut again, not shipped. A clip it could not check is not a pass either: watch that one yourself before it goes anywhere.

**When something changes later** (a new video file, another cut, a misheard word put right in the transcript), run the steps
after it again: rough cut, fine cut, plan, render, verify. Only what changed is made again, and an old version is never
delivered as the new one.

Show the person the clips, and say what they are: **trimmed, not edited yet**. Rough and fine cuts are deliberately
plain: full frame, no text. A brand whose settings say `"video": {"edit": {"style": "full"}}` gets every clip edited
from end to end in step 6, so never offer its fine cuts as finished.

## 5. Two cameras (optional)

If the conversation was filmed on two cameras, the Factory can make one video that shows whoever
is talking, and cut the clips from both cameras. Put both camera files in the recording's folder.
The transcript and the cut list are made the same way as for one camera (steps 2 and 3).

1. **Line the cameras up.**
   `factory.py sync --brand <id> --recording <folder> --camera-a <file> --camera-b <file>` listens
   to both files and measures how far apart they are, and which way. Add `--sound A`, `--sound B`
   or `--sound <file>` to say whose sound the finished video uses (a separate recorder is usually
   the best one). The answer is saved with the recording. If one person's lips run ahead of their
   voice, `--nudge B=0.08` delays that camera's picture; the sound never moves.
2. **Say who is on which camera. Ask the person; never work it out from a name.**
   `factory.py multicam plan --brand <id> --recording <folder> --speaker "Ava Lindqvist=A" --speaker "Jonah Pell=B"`
   prints the list of shots and makes nothing. A voice that is on neither camera is named with
   `--off-camera "Their Name"` and is never cut to. Read the shots with the person.
3. **Make the full video:** `factory.py multicam render` with the same options (`--dry-run` first
   if you want to see the shots again). This is the long-form edit.
4. **Make the clips:** `factory.py multicam clips --brand <id> --recording <folder>` with the same
   `--speaker` options. It uses the same cut list and the same rules as step 4, and the picture
   follows the speaker inside each clip.
5. **Check:** `factory.py multicam verify --brand <id> --recording <folder>` for the full video,
   and again with `--clips` for the clips. It opens what was made and checks pictures, sound and
   length. Then `factory.py validate-cuts` listens to the clips, exactly as for one camera.

Two-camera clips **skip the fine cut**: that step works from one video file and says so if you
try. They go straight to versions and captions.

## 6. Versions, captions, descriptions

One finished clip becomes several versions that look and sound different (framing, caption
style, pace, colour), so the same clip can go on more than one account without being an identical
upload. All text on screen is drawn from the clip's own record: the on-screen words, the credit
line, word-by-word captions in the brand's accent, and the disclaimer band on any HOLD clip for
its full length. A brand whose settings say `compliance.disclaimer_on_screen: false` gets no band:
its HOLD clips stay clean, and their descriptions must START with the disclaimer instead (the
check blocks any that don't, and delivery holds the video back until such words are ready). The
clip is still held for its sign-off either way. Only change that setting when the owner asks.
Every finished version is levelled to the same loudness, so none plays quieter than the next.
Every command here takes `--brand <id> --recording <folder>`.

1. **Plan.** `factory.py variants plan` decides each clip's versions and makes no video. Three
   versions each unless you say `--versions <n>`. A wide video is cropped tall around the
   speaker's face, which it finds by itself; if it says it could not find one, look at a frame
   and tell it where the person is, left (0) to right (1): `--centre-on A1=0.3`.
   Flipped versions are off unless the brand allows them in its settings **and** the person
   confirms nothing readable is in this recording's picture (`--no-text-in-picture`). Ask; never
   assume.
   **Music, asked once per brand.** `factory.py sounds --brand <id>` lists the music they can use and
   ends with what their clips do for music today. Only if it says nobody has asked yet: "Would you
   like quiet background music under some versions? The moods are calm, hopeful, serious, forward,
   uplifting and light-drive. Pick any, or none." Save the answer with `update-brand` as
   `{"video": {"starter_music": ["calm", "hopeful"]}}` (`[]` for none) and don't ask again. Never
   turn it on without a yes. Once a brand has music of its own, only that is used.
   **Their own track:** ask where it came from, what the licence allows, and whether they have the
   right to use it in videos they publish. Then `factory.py sounds add --brand <id> --file <file>
   --source "..." --licence "..." --may-use`. It copies and levels the track, never touches the
   original, and turns their own music on. How to use sound well: `playbooks/sound.md`.
   **A brand with a full edit** (`video.edit.style` is `full`): every clip is designed whole. Read
   `playbooks/full-edit.md`, then follow the same steps below. Do **one clip first** and let the person compare it with
   something they like before you make the next. If they want every clip edited like that and the settings do not say
   so, ask how their videos should look and move, write it to `Brand/video-look.md`, and save both with
   `update-brand`.
   **Designed graphics, if they want them.** For any other brand. Pictures that move as the words are said. Offer them once, for the
   three clips they like best: "I can design moving graphics for these three. It is a large piece of work for me, so I
   would start there. Shall I?" Without a yes, skip this. `playbooks/motion-clips.md` says how to design them and
   what they may cost (an estimate). For each clip:
   - `factory.py motion contract --clip A1` writes the one page to design from. Write all its graphics in one
     pass into the file it names, then `factory.py motion check --clip A1` and fix what it refuses.
   - `factory.py variants plan`, then `factory.py motion preview`. It makes a stamped video, one sheet with every
     graphic, and a list of every word on screen. Look at the sheet yourself first, redraw once at most, then ask.
   - Show the person the video. Read them the words marked "new" and where a board puts each item, and ask whether
     every drawn amount is true. Two clips with almost the same picture are refused: redesign one.
   - Only on their yes: `factory.py motion approve --clip A1 --by "Their Name"`. **They approve; you never do.** On a
     HOLD clip it must be the person named to sign off. Any later change ends the yes, so preview and ask again.
   - A clip whose graphics are not approved waits. If they decide they want it without them, and only then, plan it
     again with `--plain`.
2. **Make them.** `factory.py variants render`. A HOLD clip with no sign-off is made only as a
   stamped preview for the named person to watch: add `--preview`. On their yes, write it into the cut list with the
   date and time: `- **Signed off:** Ava Lindqvist, 20 December, 14:10`. **They sign off; you never do.** It is a yes to
   that preview. If its cut, its words or its text changes, it waits again: plan it, make a new preview, and write a new
   line once they have watched that one. A sign-off written before the new cut was made does not count for it.
3. **Look.** Open a few versions with the person. Captions should match the words; text should
   sit clear of the face.
4. **Check.** `factory.py variants verify` opens every finished file and checks what is in it. A
   check that looked at nothing counts as a failure, on purpose.
5. **Write the words under each video.** `factory.py describe contract` writes a page per clip:
   the clip's exact words, the brand's voice, each platform's rules, the facts allowed, and where
   to save what you write. You write each version its own words from that page. (A brand that wants one caption
   per clip says so in its settings, `video.one_caption_per_clip`, and the page then asks for one.) Then
   `factory.py describe check` reads them against the clip's own transcript and the brand's facts:
   passed, unverified (the person decides) or blocked (fix it).
6. **Deliver.** `factory.py variants deliver --dry-run` says what would happen; without it, the
   checked versions and their words are copied into the brand's video inbox, named so posting
   understands them. A version that has not passed its check goes only if a person watched it
   (`--watched-by "Their Name"`). `factory.py variants status` shows where every clip stands.
   **"The inbox still holds a different video":** an earlier version is there, nothing in the inbox is ever overwritten, and
   posting would use the old one. If it is already scheduled, take that back first (**post**, `change-a-post.md`). Then move
   the old video and the words files beside it into a folder called `replaced` in this recording's folder under
   Output/video, and deliver again. Never delete it.

## 7. Hand off

"Your clips are in the inbox. Shall I plan one a day?" Then **post** (section C). A brand with no scheduling service
posts them by hand instead: "Shall I put them in a ready-to-post folder?" Then **post** (section A, "A finished
video, posted by hand").

## Reporting

Say what came out in two or three sentences: how many clips, which were held and why, what
needs their sign-off. Never describe a clip as checked if its check did not run.
