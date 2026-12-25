# Older posts, and never posting twice

The Factory knows what it sent itself. Posts from another tool, or put up by hand, it only knows once they are
brought in. Then a new post that repeats one is held until the person decides.

## Bring them in (once, when they start; again whenever they posted elsewhere)

Ask how far back. A year is plenty for most. Every step previews first and saves only with `--confirm`.

**From Metricool.** It needs the key and linked accounts, and only reads:
`factory.py history --brand <id> --bring-in 2029-01-01 2029-12-31`
(leave out the second day for "until today"). A long period takes a few minutes.

**From a spreadsheet**, for anything Metricool does not have:
1. `factory.py history --brand <id> --template` writes an empty sheet to the brand's Output folder, under older-posts.
2. They fill in one line per post, or you do from an export they give you. Never invent a line.
   - `platform` and `date` (like 2029-01-31), always.
   - `text`, the words exactly as posted. Or `title` (YouTube). Or `file`, the video's file name; with
     its full path, and the file still on this computer, the video itself is compared too.
   - `identity`, only when the brand has two on that platform. `link`, if they have it.
3. `factory.py history --brand <id> --from-sheet "<path of the sheet>"`

Read the preview back in plain words: how many, from when to when, on which accounts, and **what was
left out and why**. If part could not be read, say which, and that posts from there could still be
repeated. Bringing the same thing in twice adds nothing. These posts are marked as brought in; never
say the Factory sent them. `factory.py history --brand <id>` shows what is on record.

## When something is held

The ready-to-post folder (`export`) holds a repeat of the same words, title or video the same way. It cannot see
the service's calendar, and it does not mark LOOKS LIKE.

`schedule` and `shorts` compare each post with everything known on **that same account**, as the scheduling service
numbers it, so linking it to another voice hides nothing: older posts, the
Factory's own, ones recorded as put up by hand, and what is on Metricool's calendar now.

| It says | What it means | What you do |
|---|---|---|
| It already went out, or is already booked | The same words, the same video file, or the same title or video name | It is held. Say when and where it went out, and ask |
| It is in another send, and nobody knows yet whether that one goes out | A send that is still going, or that never got a clear answer, has the same words or video | Run `factory.py results --brand <id> --only reconcile`, then preview again |
| The network refused that post | The same words were booked before and never went out | Give the refused post a new time (`change-a-post.md`) instead of sending this one |
| LOOKS LIKE | Very similar words, not the same | It is **not** held. Show both and ask before any `--confirm` |

- **They do not want it again:** turn it down in **review**, or take the video out of the inbox.
- **They want it out again:** `factory.py history --brand <id> --post-anyway <post id>`, read it back, and
  after their yes the same with `--confirm`. It counts for that one post, in its own batch, with exactly those words. It
  approves and sends nothing: the usual preview and yes still follow. Never do this without their yes to
  that named post, and never for a whole batch at once.
- **The calendar could not be read:** a real send stops, because nobody can say what is already
  booked. Try again in a few minutes.

It cannot notice a repeat with new words, a new title and a re-exported file. Metricool's calendar does
not give the Factory the video itself, so posts from there are compared by their words.
