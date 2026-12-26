# Take back or move a scheduled post

For "pull Thursday's post", "don't send that one", "move Friday's posts to Monday" and "I already
deleted it in Metricool". Needs the Metricool key. A post that has **already gone out** can only be
removed in the network's own app: say so, and offer nothing else.

## Start with the day, not an id

`factory.py change-post --brand <id> --day 2030-01-31` lists what the Factory booked that day: time,
network, first words, and an id in square brackets. It needs no connection and changes nothing. Posts saved to
put up by hand are listed too, marked "for you to post by hand". A post booked directly in Metricool is not in it. Read the list to the person and ask which one, or all.

## Take back

1. Preview: `factory.py change-post --brand <id> --post <post id> --pull-back`
   (a whole day they have seen listed: `--day 2030-01-31 --pull-back`).
2. Tell them exactly which posts, and any that are left as they are and why. Get a yes for those posts.
3. The same command with `--confirm`.
4. Say in one sentence that it is off the calendar and **needs approving again** before it can go out,
   and that nothing else changed.

It is refused when the post goes out in less than 30 minutes, has gone out, or was changed in
Metricool since it was sent; and for a version in a running TikTok test. Nothing is removed then.

## The network refused it

A refused post did not go out, but it is still on Metricool's calendar, so `schedule` will not send it again. Fix the
cause first, for example connect the account again in Metricool. Then use the same commands as for a booked post, on
**that** post: `--move-to` with a new time books it again, `--pull-back` takes it off so it can be edited and approved
again. Read out the "Check:" line: they look on the network itself that the post really is not there. Preview, yes,
`--confirm`.

## Move

`factory.py change-post --brand <id> --post <post id> --move-to "2030-02-03 09:00"`, or for a whole day
`--day 2030-01-31 --move-to 2030-02-03`. Times are on the brand's own clock. A date alone keeps each
post's time of day. Preview, yes, `--confirm`, as above.

- Read out every line that starts with "Check:". A post that says "see you Friday" may be wrong on Monday.
- Their approval of the words still stands. To **change the words**: take it back, edit, approve, send again.
- A move first makes sure the new booking would be accepted, then removes the old one, then books the
  new one. If it says the new one was not made, tell them plainly: the old booking is gone, the new one
  is not there, and why.
- A day is moved one post at a time and stops at the first unclear one.
- A move never changes the account. If the brand's accounts were linked again since, it says so and leaves the
  booking alone. To send it to the account linked now: take it back, approve, schedule.

**A post saved to put up by hand** moves with the same commands, and needs no key. Only its planned day changes: their
yes stays, and the ready-to-post folder on disk keeps the old day in its name. There is nothing to take back: if it
should not go out, they do not post it.

## Give one approved post a day of its own

For "put this one on Friday" or "post that on the 14th", when the post is approved and booked nowhere yet. The person can do it
themselves: in the app, Calendar, click the day, "Put it on this day". Or do it for them, with the same commands as a
move, and no key: `factory.py change-post --brand <id> --post <post id> --move-to 2030-02-14` (their yes to the words stays).
With a date alone it finds a free time that day; add a time, `"2030-02-14 09:00"`, when they name one. Preview, yes, `--confirm`.
`factory.py posts list --brand <id> --batch <batch>` shows the ids. **It only plans the day.** Say so, then offer to book it, or to
save it for them to post by hand, the usual way (the **post** workflow). Planning the batch again leaves that post where they put it.

## They already deleted it in Metricool

`factory.py change-post --brand <id> --post <post id> --already-removed`, then `--confirm`. The Factory
looks at Metricool's calendar first and refuses if the post, or one with the same words, is still there.
If its time has passed, ask the person to look **on the network itself**. Only when they say it is not
there, add `--not-on-network`. Never answer that for them.

## When the answer is unclear

Say: "Metricool didn't give a clear answer. I'll check its calendar in about 15 minutes; until then
nothing else happens to this post." Then run `factory.py results --brand <id> --only reconcile`.

If the results check says a person has to look: they look on the network and in Metricool, then
`factory.py results --brand <id> --settle <post id> --arrived no --confirm` when it is in neither, or
`--arrived yes` when they see it in either. If it is in Metricool under another number, add
`--provider-post-id <number>`. **Never** guess, never give the post a new id, and never edit the
posting record by hand: each of those is how one post goes out twice.

## What Metricool allows (looked up Dec 23, 2026)

"Documented" is Metricool's public API description, `https://app.metricool.com/api/swagger.json`.
"Seen" is live use of the same API between August and December 2026. The rest is not known, and the
Factory then takes the careful way.

| Question | Answer | How we know |
|---|---|---|
| Can a scheduled post be deleted? | Yes, by its number: `DELETE /v2/scheduler/posts/{id}`. The answer is `true` or `false` | Documented, and seen working |
| What does it answer for a post that is gone, going out or published? | Not known. Everything except `true` or a refused key counts as unclear | Not documented, not tested |
| Does deleting the first post of an X thread remove the thread? | Yes | Documented |
| Can the time be changed in place? | Yes, but the post comes back under a **new number**. The Factory does not use it, and it is why "that number is gone" does not prove the post is | Seen, Sep 2026 |
| Does a deleted post leave the calendar, and how soon? | There is a separate list of deleted posts. How soon is not known, so nothing is decided in the first 15 minutes | Documented; timing not tested |
| Do published posts stay on the calendar? | Many do, marked `PUBLISHED`, days and weeks later. That **every** one does is not proven, so a missing post whose time has passed is never freed by the Factory | Seen; not proven for all |
| Which statuses exist? | `PENDING`, `PUBLISHING`, `PUBLISHED`, `AWAITING_CONFIRMATION`, `ERROR`, `DRAFT` | Documented |

The first real pull-back and the first real move should be on a post that does not matter much.
