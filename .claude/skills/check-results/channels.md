# Is every channel all right?

`factory.py channels --brand <id>` checks one brand, `factory.py channels --all` every brand here. It
needs the Metricool key, and it only reads. It covers posts from 45 days ago to 120 days ahead.

## How to say it

- **Trouble first.** What did not go out, on which channel, and the network's own reason in plain
  words with what fixes it. Lines marked NEW were not there last time. The older ones still count: say
  the total too ("nine are still stuck, one of them new").
- **"Not booked by the Factory"** means someone booked it in Metricool or another tool. It gets fixed there.
- **Waiting for a confirmation** means someone opens the network's own app and confirms.
- **Nothing tomorrow** is only a problem if that channel posts every day. Ask once, then stop
  raising it for a channel that posts now and then.
- **Booked ahead:** "in a row" is how many days run on without a gap. Say that number, not the last date.
- **UNKNOWN is never "fine".** Name the account that could not be read and say you will look again.
  The command exits with 3 when that happens, 1 when something needs a look, 0 when all is well.

Never resend a refused post by yourself: a new preview and a new yes, in **post**.

## The morning pull: on by itself

The first time an account is connected (**post**, "First time only"), the Factory fetches what is there and switches on
two daily jobs for every brand on this computer: the numbers at 07:45 and this check at 08:00. Nobody has to ask. Setup
does the same for a copy that already has a connected account. Tell them in one sentence that it is on, that it only
looks, and that "turn the morning pull off" stops it.

- **New posts are then sorted for the Topics map** by an AI program on this computer, when there is one that can (**review**, `content-map.md`).
- **"The morning pull is not on yet"** comes with the reason. Usually the key is not in the keys file (**setup**). After
  fixing it: `factory.py results --all --daily auto`.
- **"Turn the morning pull off":** `factory.py results --all --daily off` and `factory.py channels --all --daily off`,
  each with `--confirm` after a yes. Once off, nothing turns it on again but them.
- **People who post by hand** have no service to fetch from: their numbers are typed in (`by-hand.md`).

## Another time, or only one of the two

A Mac or a Windows computer can run this check once a day. Say first, in
your own words: it only looks; it works only on this computer, while they are logged in; and it sends
nothing to anyone. When something is new (a refused or stuck post, a channel with nothing tomorrow) or it
could not look, a small notice appears on this computer's screen. The same trouble is not shown twice, so
the full list is what you tell them when they ask.

1. `factory.py channels --all --daily 08:30` shows exactly what would be added and adds nothing. Tell
   them what, when and for which brands, and pass on any warning it prints:
   - *The key is not in the keys file.* A job that starts by itself cannot use a key kept in a
     terminal's settings or a password program. It has to be in the keys file (**setup**).
   - *The folder is in a protected place.* The Mac may ask for permission or block the job.
2. After their yes: the same with `--confirm`.
3. The next day, look whether it really ran: `factory.py posting --brand <id>` shows the time of the
   last check, and `factory.py channels --all --daily show` says whether the job is there.

**No notice was seen?** The computer may be hiding notices (Focus or Do Not Disturb, or the setting for
notices from Script Editor on a Mac or PowerShell on Windows). The result is saved either way.

**Turn it off:** `factory.py channels --all --daily off`, then `--confirm` after a yes.

**Another computer already does it.** When brands sit in a shared folder, one computer holds the job and
the others refuse. That is right. Only if that computer is gone for good:
`factory.py channels --all --daily off --other-computer-is-gone`, then `--confirm`, then add it here.

## Saving the numbers every day

A scheduling service keeps post numbers for a while only, so a day nobody asked is a gap in the record. That is why it
comes on by itself (above). `factory.py results --all --daily 07:30` changes the time, like the morning check: a preview, then
`--confirm` after a yes, `show` and `off`. It only reads and saves; a notice appears only when the numbers
of a connected account could not be fetched. Without `--daily`, `factory.py results --all` saves them now.
Running it twice in a day adds nothing the second time.

It also keeps the double-post check up to date: every post in the saved numbers counts as already posted,
whoever sent it. Networks the service gives no post numbers for are not in it; for those, bring the past
month in once in a while with `history` (**post**).
