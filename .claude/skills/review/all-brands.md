# Every brand on one page

For "show me all my clients", "open the board for everyone", "install it on my computer", "keep it open when I close the
chat", "put it in my Dock", "uninstall the Social Media Factory page".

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
- **Calendar**: one month at a time, with how much is still to come in the others, on each brand's own clock; posts that did not
  go out first. Clicking a day opens it, and there they can give an approved post that is not booked yet that day, or change its
  time. That plans it on this computer only: booking still takes the preview and their yes.
  The scheduling service's calendar is only as the last channel check saved it, and the page says when.
- **Results**: what went out, the usual views, and videos that did three times that or better.
- **Explore**: two pictures of everything one brand has posted, one brand at a time. **Topics** groups it by what it is about and needs
  the posts sorted once: `content-map.md`. **Going out** plays every post leaving for its network, with its views, and needs nothing.
- **History**: every change, newest first, with **Undo** where it can be undone.

Only the person presses anything; never press or write one for them. Each press is saved in the brand's
`_state/mission-control.jsonl`. How a video is made and take notes are saved only there: read it if they ask.

This computer can name its assistant and show a logo: `.factory/mission-control.json` with
`{"helper": "...", "logo": "file.svg"}`, the SVG beside it. Without it the page says "Your AI".
`"hidden": ["<brand id>"]` in the same file keeps a sample brand off this page.

## Install it on their computer

One step for all of it: the page stays on by itself from the moment they log in, whatever chat or window is closed, an
icon opens it, and on a Mac that icon is put in the Dock. They can press **Install it on this Mac** themselves in Settings
(the gear). It opens in their browser, sends nothing anywhere and needs no key.

1. `factory.py boards --install` changes nothing and says what it would add. Tell them in plain words, and that anyone
   using this computer could open the page and press its buttons while it is on. On a Mac the Dock blinks once.
2. After their yes: `factory.py boards --install --confirm`. It adds only what is missing, so it is safe to repeat. If the Mac asks
   whether Python may use their files, they choose Allow.
3. On Windows the icon is in the Start menu. Only a person can put it on the taskbar: right-click it, **Pin to taskbar**.

To take it off: `factory.py boards --install off`, then with `--confirm` after their yes. It takes the icon out of the Dock too.
Several people can each install it on their own computer, also when they share a brand. The two parts can still be
added one at a time, below. The Windows side has not been tried on a real Windows computer.

After a change to the Factory in the same folder, `factory.py boards --stop` is enough: it comes back by itself, new.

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
on again (or, in the same folder, `factory.py boards --stop`) so the new version is the one running. After an update in a new folder, do this in the
new folder: it finds the old folder's job. Remove the app icon from the old folder first. When it is not always on, `factory.py boards --stop` and then
opening it again does the same. Until then, onboarding and the review page may say it is from before the update. On Windows a plain black window may stay open while it
runs; closing it stops the page. This has not been tried on a real Windows computer.

A phone cannot reach the page. It only answers on the computer it runs on.
