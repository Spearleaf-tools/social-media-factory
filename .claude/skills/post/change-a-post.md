# Take back or move a scheduled post

For "pull Thursday's post", "don't send that one", "move Friday's posts to Monday" and "I already
deleted it in Metricool". Needs the Metricool key. A post that has **already gone out** can only be
removed in the network's own app: say so, and offer nothing else.

## Start with the day, not an id

`factory.py change-post --brand <id> --day 2030-01-31` lists what the Factory booked that day: time,
network, first words, and an id in square brackets. It needs no connection and changes nothing. A post
booked directly in Metricool is not in it. Read the list to the person and ask which one, or all.

## Take back

1. Preview: `factory.py change-post --brand <id> --post <post id> --pull-back`
   (a whole day they have seen listed: `--day 2030-01-31 --pull-back`).
2. Tell them exactly which posts, and any that are left as they are and why. Get a yes for those posts.
3. The same command with `--confirm`.
4. Say in one sentence that it is off the calendar and **needs approving again** before it can go out,
   and that nothing else changed.

It is refused when the post goes out in less than 30 minutes, has gone out, or was changed in
Metricool since it was sent; and for a version in a running TikTok test. Nothing is removed then.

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
