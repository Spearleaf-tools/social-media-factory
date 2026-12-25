# Which posts bring visits and leads

Views say who saw a post. This says who came to the website because of it, and who got in touch. Free, and it
works with any website analytics that can export a CSV. The Factory never signs in to their analytics.

## How a post is recognised

When a post is made, every full link in it to the brand's own website gets a tag at the end
(`utm_source`, `utm_medium`, `utm_campaign`, `utm_content`). The last value is that post's id. Their analytics
counts visits by that tag. What is tagged, and how to switch it off: the post skill, "Links to their website".

Posts made before this existed, or approved without a tag, stay as they are and cannot be counted.

## Bring in the numbers

Ask: "Do you use something that counts visits to your website, like Google Analytics?" Then one of these.

**An export.** They make a report of visits **by utm_content**, one line per value, starting on or before
the day their first tagged post went up and ending today, and save it as CSV. Google Analytics calls that
column "Session manual ad content" and visits "Sessions". Then:

`factory.py results --brand <id> --visits-file "<path of the file>"`

- It reads columns called utm_content, visits or sessions, and leads. For any other heading, ask the person
  what it means, then name it: `--visits-column "Total users"`, `--leads-column "Key events"`,
  `--tag-column "Content"`. **Never call a column leads because it looks like it.** A "key event" can be a
  page scroll. It is a lead only if they say it counts forms, bookings or calls.
- An export has one line per tag. If a tag is on several lines the file is refused, because adding them could
  count people twice. Ask for the export again without the second breakdown.

**Just telling you.** `factory.py results --brand <id> --visits <post id> visits=40 leads=3`. Give only what
they said. Leads often come this way: "two people said they saw the rye post."

Both show a preview. Read it back: what was found for which post, and **every line that matched no post**.
Do not match those yourself, even when one looks obvious. After a yes, the same command with `--confirm`.
The newest visits and the newest leads count, and nothing saved earlier is deleted. If the preview says a post
now has fewer than before, the export probably covers a shorter time: get a longer one instead of saving.

## Read it

`factory.py results --brand <id> --only summary` lists the posts with website numbers, most leads first, with
visits and views beside them. Say "visits" and "leads" as two things. "Not known" means nobody gave the number;
never say none, or zero. Do not turn a handful of leads into a rule about what works.

## What this cannot see: say it the first time you report numbers

- People who saw the post and came later by searching, or by typing the address.
- Phone calls, walk-ins and messages, unless they tell you about them.
- Visits where the network, the phone or the visitor's privacy settings drop the tag, or they refused cookies.
- The link in a bio. On Instagram and TikTok it is usually the only link people can tap, and a visit from it
  can never be tied to one post.
- A link somebody copied: a visit from the copy still counts for the first post.

So the real number is usually higher. Use it to compare posts, not as the full count of what social media brought.
