# Every brand on one page

For "show me all my clients", "open the board for everyone", "keep the board always on".

## Open it

`factory.py boards` opens Mission Control, on this computer only, at `http://127.0.0.1:8630/`. Leave it
running while they look. If it says it is already open, give them that address. `factory.py boards --stop` closes it.
Everything else they look at opens inside it: onboarding, the review page (`factory.py review`), one brand's
board (`factory.py board`) and a brand's summary (`/summary/<brand id>/`). None of them starts a second page.
A switch at the top shows all brands or one.

- **Home**: what is waiting on them, alerts, where everything is, how many days in a row each account has
  something booked, winners, the files it read, and script folders that are not on the board yet.
- **Pipeline**: the **Board** (one row for each way a video is made), **Script review** (read, edit, approve,
  send back) and **Final check** (watch finished videos, then **OK to post** or send back with a reason).
  Sent back is held: it is not sent, and not put into a ready-to-post or upload folder, until the video is
  made again or they undo it. It does not take back a post already booked. OK sends nothing and replaces no
  sign-off. A video an editor dropped straight into the inbox is not listed. Posts are approved on the
  brand's review page, or on its own board when they were brought in from before; the page links to the right one.
- **Shoot day**: one brand at a time; it names the others with scripts to film. Pick approved scripts, set the order, read them in large text, count takes, mark filmed.
- **Calendar**: one week back and two ahead, on each brand's own clock; posts that did not go out first.
  The scheduling service's calendar is only as the last channel check saved it, and the page says when.
- **Results**: what went out, the usual views, and videos that did three times that or better.
- **History**: every change, newest first, with **Undo** where it can be undone.

Only the person presses anything; never press or write one for them. Each press is saved in the brand's
`_state/mission-control.jsonl`. How a video is made and take notes are saved only there: read it if they ask.

This computer can name its assistant and show a logo: `.factory/mission-control.json` with
`{"helper": "...", "logo": "file.svg"}`, the SVG beside it. Without it the page says "Your AI".
`"hidden": ["<brand id>"]` in the same file keeps a sample brand off this page.

## A thing to double-click

`factory.py boards --app` says what it would add (Mac: an app in their own Applications folder, which can
go in the Dock; Windows: a Start menu shortcut). After their yes: `factory.py boards --app --confirm`.
`factory.py boards --app off --confirm` removes only what it made. The Windows one has not been tried on a
real Windows computer.

- **"Could not read"** is not "nothing to do". Say which brand and why, run `factory.py doctor`, and
  never delete the file.
- **The channel check** is only as new as the time beside it. For a fresh one, use **check-results**.
- The booked date comes from this computer's own records and the last channel check. A post booked
  directly in the scheduling service since that check is not in it.

## Keep it always on

Off unless they ask. It runs on one computer, from the moment they log in, needs no key, opens no
browser by itself, and is started again if it stops.

1. `factory.py boards --always on` changes nothing. Tell them in plain words what it would add, and
   that anyone using this computer's account, or another account on it, could open the page and press
   its buttons while it is on.
2. Only after their yes: `factory.py boards --always on --confirm`.
3. Give them the address to bookmark. `factory.py boards --always show` says whether it is on.

To turn it off: `factory.py boards --always off --confirm`. After updating the Factory, turn it off and
on again so the new version is the one running. After an update in a new folder, do this in the
new folder: it finds the old folder's job. Remove the app icon from the old folder first. When it is not always on, `factory.py boards --stop` and then
opening it again does the same. Until then, onboarding and the review page may say it is from before the update. On Windows a plain black window may stay open while it
runs; closing it stops the page. This has not been tried on a real Windows computer.

A phone cannot reach the page. It only answers on the computer it runs on.
