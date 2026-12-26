---
name: review
description: Open the review page to read every post and picture, then approve, edit, turn down or ask for a remake. Use when the person says "let me review", "show me the posts", "I want to approve these", "open the review page", "what did you write", or after write-posts and make-visuals. Runs only on this computer; nothing is sent anywhere. Handles "remake the ones I flagged", and opens the board, one page with everything the brand is making: "show me the board", "show me everything", "what's waiting on me", "let me read the scripts". Also the compliance check: "is this OK to post", "who has to sign this off". Every brand on one page: "show me all my clients", "what is booked", "watch the finished videos", "keep the board always on" (all-brands.md). And "show me my content map", "sort my posts" (content-map.md). And the claims check, whether a draft agrees with what the person says elsewhere: "does this contradict anything I've said", "I don't say that any more", "we don't offer that", "I always say only if with that".
---

# Review

Nothing the Factory writes goes anywhere until a person has read it and said yes. The review
page is where that happens. It runs on this computer only, in their browser, and sends nothing.

## Open it

`factory.py review --brand <id>` opens every batch with a post that still needs them. Name batches after the command to open
particular ones; several batches open as one session. Only the batches you named are on the page. When it opens
all of them and one cannot be opened with the rest, a note at the top names it and says why. It opens
inside Mission Control, prints the address (it starts with `http://127.0.0.1:8630/`) and opens the browser.

If Mission Control was already open, the command ends at once and the page is there: nothing more is
running. If it was closed, this command is now Mission Control: leave it running. When they are done,
`factory.py boards --stop` closes it, but not while onboarding or anything else of theirs is open in it.

Tell them, in plain words, what they will see:

- The posts that need a yes, any with a problem first. The rest (approved, booked, out, turned down, being
  remade) wait behind one button, **Show the ...**. When nothing needs a yes it says **All looked over**.
- One card per post: the words as they will appear, where the platform cuts the text off
  ("see more"), the character count, the pictures in order, the day and time planned.
- **Must fix** items in red. A post with these cannot be approved until they are fixed; they can
  press Edit and fix the words right there, and the check re-runs as they type.
- A yellow **unverified** note when the facts in a post could not be checked against their own
  material. They can still approve it, one at a time, by ticking that they have checked it
  themselves. A post whose facts **failed** the check cannot be approved until it is edited.
- Buttons: **Approve**, **Edit**, **Ask for a remake** (with a note saying what to change),
  **Turn down**, **Undo**. "Approve all I have seen" only takes posts they have actually
  scrolled through, never unverified ones.
- Keyboard shortcuts are listed under the button at the top. It opens on this computer only, so a
  phone cannot reach it. To read a script on a phone, send them its teleprompter text.

## What approval means

They approve **exact words and exact pictures**. If anything changes afterwards (an edit, a
different picture, a new first comment), the approval is cancelled and the post needs another
look. Tell them this once; it is why they can trust what goes out.

## After they review

`factory.py posts list --brand <id> --batch <batch>` shows where every post stands.

- **Asked for a remake:** the list shows their note on each. The new version goes in the old one's place, so
  the post comes back to the page for their yes:
  - **New words:** rewrite it from its contract with the note in mind (**write-posts**), then the same
    `factory.py posts add ...` as before with `--replaces <post id>`. It keeps its day, and its pictures unless
    you give new ones. For a thread, give `--thread` again.
  - **A new picture:** redraw it (**make-visuals**), then
    `factory.py posts attach --brand <id> --batch <batch> --id <post id> --replace --media <all its pictures>`.
  - Never change a post's words inside the batch file: nobody would have checked the new ones. And never change an
    approved post behind their back; `--replaces` refuses one.
- **Turned down:** leave it. Ask whether the topic should be dropped or tried another way.
- **Approved:** offer the next step in one line: "Schedule these to your accounts, or save a
  folder you can post by hand?" (**post**).

## The compliance check: is it allowed to go out?

`factory.py compliance --brand <id>` answers for everything not out yet. Add `--batch <name>` for one
batch of posts, `--scripts <batch>` for scripts, or `--recording <name>` for clips. It is free, reads
only this computer, changes nothing and approves nothing. Run it before they approve a batch, and
whenever they ask who has to sign.

Tell them, in this order: what is **held** and why, what is **waiting for a person** (name them),
then how many passed. **Always say what was not checked**; the answer ends with that list. "Could not
check" is never a pass. It exits with 1 when something is held or could not be checked, or when
there was nothing to look at.

It uses the brand's own rules and is **not legal advice**: say so to a brand in a regulated field.
Never sign off for the named person, and never reword a claim just to get it past the check: say
what is held and let them choose. The review page does not record who approved a post, so when a
sign-off is needed, ask them to confirm it was that person.

## The claims check: does it agree with what they say elsewhere?

A caption can carry only true numbers and still say the opposite of what the person says in their own
talks, drop the "only if" they always add, or offer something they do not sell. `factory.py claims`
finds that. Read `claims-check.md` beside this file before you use it.

- **A brand in a regulated field** (health, finance, law): offer it on every batch before they approve.
  Sending and the ready-to-post folder refuse a post it found a problem in, until they change it or decide.
  A post that was never checked still goes out, and the compliance check says it was not checked.
- **Any other brand:** offer it for anything that gives advice or makes a promise. It is shown, never required.
- **When they say** "I don't say that any more", "we don't offer that" or "I always add ...", offer to save
  it, so it is caught from then on.

## The board: everything the brand is making

For every brand at once, or a page that stays on, follow [all-brands.md](all-brands.md).

`factory.py board --brand <id>` opens Mission Control for that one brand, with all of its work, not only
its posts: scripts, clips from recordings, long YouTube videos, films, finished videos and topic ideas.
The screens are listed in [all-brands.md](all-brands.md). It opens and closes like the review page, in the
same Mission Control, on this computer only. It works for a brand that has no posts yet. The older plain
board, with every part of every piece of work, is at `http://127.0.0.1:8630/b/<id>/board-details`.

Open it when they want to see everything ("show me the board", "what's waiting on me", "where
is everything"), when scripts or script ideas are waiting for their yes, or when they are about to film. To approve posts, use the review page; each post on the board links to it.

- **Reading a script.** **Script review** lists a batch on the left and shows the script's words and
  opening shot. "Every part of this script" opens `/board-details`: what they say, what people see, the
  words on screen and anything to fix.
- **Yes to the words.** A script that passes its checks waits for one yes to its exact words before
  it can be filmed. Any later change, theirs or yours, ends that yes. Scripts already marked as
  filmed are left alone.
- **Changing the words.** They edit in Script review (one paragraph for each part) or part by part at
  `/board-details`. The same check runs and the teleprompter is made again. If something needs fixing,
  their words are still saved and `/board-details` says what to fix.
- **Sending one back.** They tap a reason. You find it with `factory.py scripts status --brand <id>
  --batch <name>`; see **write-scripts** for what to do with it.
- **Filming.** **Shoot day** shows one script at a time in large words; "Good take, next script" marks it
  filmed.
- **Script ideas.** An idea that is waiting has two buttons: **Approve** (yes, write it) and **Not this
  one** (drop it). It writes the same record as `factory.py scripts approve`. After a yes, write the
  script (**write-scripts**).
- **Undo** is on the message after each press and in **History**.
- **The decision is theirs to click.** Never send a decision to the board yourself, and never
  say something is approved because the board is open. If they say yes in the chat instead,
  record it with `factory.py scripts approve`: `--scripts 01` for an idea, `--words 01` for the exact
  words of a finished script they have just read. Silence, "looks good so far" about another script,
  or a yes to the idea is not a yes to the words.
- **Finished videos** are OK'd or sent back in **Final check**. Topics, and long videos, clips and films
  that are not finished yet, are decided in the chat as before.
- **"Could not read"** means a file is damaged, not that there is nothing there. Run
  `factory.py doctor`, tell them plainly, and never delete the file.

## Work brought in from another system

`factory.py bring-in --brand <id> --work FILE [--history FILE]` takes in scripts, ideas, clips and posts
made somewhere else, with their exact words and status. It is a preview until `--confirm`. Tell them the
counts, what would change and what is refused, then ask before you confirm.

The work file is JSON Lines, UTF-8, one item per line: `id` (unique), `kind` (script, youtube, clips,
post or topic), `title`, `batch`, `stage` (idea, draft, approved, recorded, finished, scheduled or
posted), `words` (exact, may be ""), and if known `opening`, `notes`, `made`, `updated`, `approved_at`,
`sent_back`, `from`. The history file, one event per line: `id`, `at`, `what` (approve, send_back,
filmed, undo, edit, note or other), `items` (a list of ids), `who`, `note`. Build these files from
their export; never retype or tidy their words. Mark `approved` only where their record says so.
Only words and dates come across. Pictures and videos do not: tell them those stay where they are.

- **Older recordings they already clipped elsewhere:** put an empty `clipped-before.txt` in that recording's folder, so
  it is not offered as unfinished. Its transcript is still used for their real words.
- One bad line refuses the whole file. A later file adds and refreshes, but never overwrites an item
  they have decided on or edited on the board, and never removes one.
- At `/board-details` these are marked **from before**, with a search box and a batch list. Saying yes,
  changing words, sending back, filmed, taking one off and undo are theirs to click; there is no
  command for it. The Factory's checks have not been run on these words.
- "Scheduled" means the earlier system scheduled it. The Factory will not send it. Before anything is
  scheduled here, see **post** so nothing goes out twice.

## If the page will not open

Run `factory.py doctor`. If the core packages are missing, use **setup**. If the page says the
batch belongs to another brand, you named the wrong brand; never work around that message. If it says
another copy or another program has the address, say so and close that one. Only if it can't be closed, add
`--port 8642`: the page then opens at an address of its own, outside Mission Control. If it says Mission
Control is from before an update, see "Keep it always on" in [all-brands.md](all-brands.md).
