# Where am I, and what is next

`factory.py posting --brand <id> --json` answers both for one brand. It reads only this computer:
no key, no internet, and it changes nothing. Run it yourself and read it; never show the raw answer.

## When to run it

- They ask where they are, what is next, what is going out this week, or whether anything is stuck.
- They come back after a break and do not say what they want.
- At the start of the post skill, and after a results check, to say what comes next.

## How to say it

Lead with `next_step.sentence` in your own plain words, as an offer they can say yes to. Then at
most three supporting lines, picked in this order:

1. Anything under `problems`, in its own words.
2. A stage in `flow` that is "waiting on you": approving, filming and sending are theirs to do.
3. Tomorrow: when `tomorrow.count` is 0, say plainly that nothing is scheduled for tomorrow.

If `Client/<id>/Strategy/OPEN-ITEMS.md` exists, read it: its top open item is a fourth line. Strike an item there when it is done.

`flow` is the whole order, one row per stage, from research to results. `steps` holds the smaller
steps inside each stage, for when they ask for detail.

A stage or step marked "could not check" is unknown. Say so. Never call it done.

The 7-day list is what this computer recorded, plus the calendar as the last channel check read it.
A post someone booked in the scheduling service since then is not in it, so never say "nothing else is going out".

## What to offer for each `next_step.code`

| Code | What it means | Offer |
|---|---|---|
| `record-damaged` | The posting record or the shorts plan cannot be read | Stop. Do not repair, delete or overwrite anything. Follow HELP.md |
| `batch-unreadable` | One batch file cannot be read, so the counts leave it out | Name the file. Do not touch it. Follow HELP.md |
| `settle-unclear` | A send, or taking a post back, never got a clear answer | **check-results**, which settles it |
| `fix-refused` | A send was refused and the post is still waiting | Say the reason, fix it, then a new preview in **post** |
| `link-accounts` | An account the brand writes for is not ready in the settings | The "first time only" step in **post** |
| `retime-approved` | Approved posts whose time has passed | New times with `factory.py posts schedule`, then a preview |
| `check-results` | Posts went out and have no results saved yet | **check-results** |
| `compliance` | An approved post is held by a check and would be refused | Say the reason and fix it. The new version needs their approval again. `factory.py compliance --brand <id>` lists everything held |
| `preview` | Approved posts are ready, and the brand has a scheduling service | A preview in **post**. It sends nothing |
| `export` | Approved posts are ready, and the brand posts by hand | A ready-to-post folder in **post** |
| `remake` | Posts were sent back to be remade | **review**, "remake the ones I flagged" |
| `review` | Posts are waiting to be looked over | The review page, **review** |
| `more-shorts` | The daily shorts plan runs out this week | Section C of **post** |
| `onboard` | The brand still has placeholder answers | **onboard-brand** |
| `approve-topics` | Topic ideas are waiting for a yes | **plan-content** |
| `write` | Approved topics are not written yet. When it names a run, that is the next week in line | **write-posts**, for that run |
| `approve-scripts` | Script ideas, or the exact words of written scripts, are waiting for a yes | **write-scripts**, or the board |
| `write-scripts` | Scripts are approved and not written, or need fixing or checking again | **write-scripts** |
| `record` | Scripts passed their checks and are ready to film | The teleprompter files, **write-scripts** |
| `make-clips` | A recording has not been made into finished clips | **make-clips** |
| `check-videos` | Finished clips nobody has said yes or no to | Open Mission Control's page of finished videos so they can watch them |
| `sign-off` | A clip is on hold until a named person signs it off | **make-clips**. Never sign for them |
| `read-earlier` | Drafts brought in from an earlier system wait for a yes | Open the board (`factory.py board --brand <id>`) so they can read them |
| `research` | Nothing is in hand, and there is no recent research | **research**, once. If they say skip it, treat this as `plan` and do not ask again in this conversation |
| `plan` | Nothing is coming up in the next 7 days | **plan-content** |
| `all-set` | Nothing waits on them. The sentence says what goes out next, and what you could carry on with | Say so. Make that offer, or ask what they want to make |

The command exits with 1 for the first seven codes (a problem to deal with) and 0 for the rest.
