# One first comment on every post

For "always put our booking link in the first comment", "add a first comment to every Facebook post" and "put
that comment on the posts that are already scheduled". One comment per platform, saved once.

It works on Facebook, Instagram, LinkedIn, TikTok and YouTube, never on stories. Any other platform is refused,
because Metricool has no first comment there. If they ask where it is worth it, suggest **Facebook and YouTube**.

## Save it

1. Ask for the words, or offer some made from their own material. Use one real link or question, not both.
2. Preview: `factory.py first-comment --brand <id> --platform facebook --text "<the words>"`
   It runs the same checks as a post. "To fix first" has to be fixed. Read out each "Worth a look" line.
3. Read them the exact words. When they say yes, the same command with `--confirm`.

On **Instagram and TikTok a link in a comment cannot be tapped**. Say so, and offer words that work without one.
The Factory warns and still saves it if they want it.

`factory.py first-comment --brand <id>` shows what is saved. To stop:
`factory.py first-comment --brand <id> --platform facebook --clear --confirm`.

## What happens then

Every **new** post for that platform starts with it: written posts, a short a day, the TikTok test and its winners,
and a new long YouTube video. They see it on the review page before they approve, and can change it for one post there.

- For one post with other words: `posts add ... --first-comment "<words>"`. With none: `--first-comment ""`.
- Posts and long videos that already exist keep what they have. Before approval, change it on the review page, or for
  a long video with `factory.py youtube set --brand <id> --video <id> --first-comment "<words>"`.

## Posts that are already scheduled

The person approved those posts without the comment, so each needs one more yes. Two runs, with the review page between:

1. `factory.py first-comment --brand <id> --booked` previews. Tell them how many, and which are left alone and why.
2. Try one first: `factory.py first-comment --brand <id> --booked --limit 1 --confirm`. This puts the new version on
   the review page. **The scheduled post is not touched**, and goes out as it is if they never answer.
3. Open the review page with the command it prints. They look and approve. Never approve for them.
4. The same command again. Now it takes the old booking off and books the approved version at the same time. Look at
   that post in Metricool together.
5. The rest: `factory.py first-comment --brand <id> --booked --confirm`, review, and the same command again.

Left alone, always: a post that goes out within two hours, has gone out, never got a clear answer, was changed in
Metricool, or has a first comment of its own; a version in a running TikTok test; and a long YouTube video. If they
turn one down on the review page, that post keeps its booking as it is.

It stops at the first post that came off and is not certainly back on. Tell them plainly which one, then:

- "NOT made" or "not booked again yet": fix the reason it gives and run the same command. Their yes still counts.
- "Nobody knows yet": wait 15 minutes, `factory.py results --brand <id> --only reconcile`, then the same command.

## What Metricool allows (looked up Dec 23, 2026)

| Platform | Where | Longest |
|---|---|---|
| Facebook | posts and Reels | 8,000 characters |
| Instagram | posts and Reels | 2,200 |
| LinkedIn | posts | 1,250 |
| TikTok | professional accounts only | 150 |
| YouTube | videos and Shorts | 10,000 |

From Metricool's help page "How to schedule a first comment on your posts". Not known: what it does when the network
refuses the comment after the post is up. So look at the first post on each platform once it is out.
