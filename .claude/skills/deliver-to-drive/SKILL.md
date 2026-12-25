---
name: deliver-to-drive
description: Copy finished, approved work into a shared folder (Google Drive, Dropbox, OneDrive) for a client, an editor or a team, the same tidy way every time. Use when the person says "send the finished clips to my client", "put this in Google Drive", "deliver these", "give the editor the scripts", "share the ready-to-post folder", "send it for review", or "is everything still in the Drive folder". Shows exactly what would be copied, copies after a yes, never replaces or deletes anything, and never says it is online before the app does.
---

# Deliver to a shared folder

An optional extra. It copies files into an ordinary folder on this computer that an app keeps in step
with the internet. Google Drive is the example here; Dropbox and OneDrive work the same way. It needs no
key: only the app, installed and signed in by the person.

## How to run this conversation

- **You run every command.** Say "your shared folder", and name it the way they see it in Google Drive.
- **Always name the brand.** Each brand has its own folder. Never use one brand's folder for another.
- **Show, then ask, then copy.** The preview is what you show. Copy only after a clear yes to it.
- **Copied is not online.** After a delivery say: "It is copied into the shared folder, and Google Drive is
  uploading it." Never say "delivered", "sent" or "they have it" until the person has looked at the Google
  Drive menu and it says everything is up to date.
- **Report what was left out, and why,** every time. Do not work around a refusal.

## 1. The folder, once for each brand on each computer

`python factory.py deliver setup --brand ID` shows the folder in use, or the likely ones.

If none is chosen, ask which one, for example: "Which Drive folder should Maple & Main's finished work go
into? I can see these three." Suggest a folder of its own for the brand. If it does not exist yet, they
make it in Google Drive first. Never guess and never pick for them.

`python factory.py deliver setup --brand ID --folder "THE FOLDER"` shows it, with any warning. Read a
warning to them in plain words: the top of a whole drive, or a folder other brands' people can see, is
usually a mistake. After a yes, run it again with `--confirm`. If there was a warning and they still want
that folder, add `--even-so` as well.

No Google Drive app? They install it from Google and sign in themselves. Storage plans vary: have them
check Google's own pricing page before they rely on it for large videos.

## 2. What goes in

| They want to hand over | Add |
|---|---|
| Finished short videos, with the words for each | `--clips "RECORDING"` |
| Approved scripts and teleprompter files, for an editor or a speaker | `--scripts "BATCH"` |
| A finished film, or a full two-camera edit | `--long-video "NAME" --approved-by "WHO SAID YES"` |
| A ready-to-post folder | `--posts "DATE"` |

Several can go together. Run it with none of them to see the names this brand has.

`python factory.py deliver preview --brand ID --clips "RECORDING"`

Everything lands in one folder named after the shoot or batch, always in the same shape:

    What is in this folder.txt
    1 Scripts
    2 Short videos
    3 Long videos
    4 Ready to post

To put scripts and the videos made from them together, give both the same name with `--into "NAME"`.

**What counts as approved:**
- Short videos: they pass every check now and were put in the brand's video inbox (the make-clips workflow).
- Scripts: a person said yes to the exact words.
- Posts: approved on the review page, unchanged since, and not already up.
- Long videos: no yes is on record anywhere, so ask: "Have you watched it to the end, and is it ready?"
  Only then use `--approved-by` with the name of the person who said so. Never fill in a name yourself.

If something is left out, offer the step that is missing (the review, the sign-off, the check).

## 3. Copy it

After a yes: the same command with `send` in place of `preview`, and `--confirm` at the end.

`python factory.py deliver send --brand ID --clips "RECORDING" --confirm`

It is safe to run again: what is there already is not copied twice, and a stopped delivery carries on. If a
different file already has the name, the new one is saved beside it as "(version 2)"; for a post, its whole
folder is. Tell them which ones.

## 4. For review, not approved yet

Only when they ask to send something for review. Add `--for-review` to the preview and the send. It takes
only what is NOT approved, into a folder called "0 FOR REVIEW - not approved yet". Say plainly that these
are drafts. A yes that comes back from the reviewer still has to be recorded here the normal way. When the
approved versions are delivered later, the review copies stay: the person removes them if they want to.
Posts are not sent this way; they are looked over on the review page.

## 5. Is it all still there

`python factory.py deliver check --brand ID` compares every delivery made from this computer with the
folder as it is now: missing, changed, extra, or could not be looked at. "Could not be looked at" is not
"fine" and not "gone": say so. It cannot see whether the online copy is finished; the app's own menu can.

## Keep Google Drive running

Off until they ask. The Google Drive app can stop without anyone noticing, and then nothing goes online.
`python factory.py deliver watch --all --always on` shows what would be added; after a yes, the same with
`--confirm`. From then on it looks every quarter of an hour while they are logged in, opens the app when it
is not running, and shows a small notice. Say plainly that it also reopens the app when they quit it
themselves. It cannot sign in for them. `--always show` and `--always off` do what they say. It covers Google
Drive only, and only on a computer where a delivery folder was chosen.

## Who can see it

The Factory never changes who can open the folder. The person does it: on drive.google.com, right-click the
folder, choose **Share**, type the person's email, and choose **Viewer** (look and download) or **Editor**
(also change and delete). Everything put in the folder later is shared with the same people.

## When it goes wrong

- **Your tool asks for permission, or refuses to write there:** the shared folder is outside this one. Say so
  and ask for that one permission. Never work around it.
- **The app is not running, or the folder stopped answering:** quit Google Drive from its own menu (top
  right on a Mac, bottom right on Windows), open it again, wait until it says it is up to date, then send
  again.
- **The folder is not there:** the app may be signed out, or the folder was renamed. Do setup again.
- **Not enough room:** the app keeps its own copy on this computer while it uploads. They free some space
  first. Never delete anything for them.
- **"Another delivery is still running":** wait for it. If nothing is running, a stopped one lets go by
  itself after 15 minutes.
