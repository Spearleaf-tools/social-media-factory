# Explore: everything a brand has posted

For "show me my content map", "sort my posts for the Map", "what have I not talked about", "watch my posts go out".

**Explore** is a page of the Social Media Factory (`factory.py boards`, then **Explore**) with two tabs, and a Full screen button to show
somebody. **Going out** needs nothing from you: every post leaves for its network and stays where it lands, bigger the more views
it got. "No view count saved" is exactly that, never zero. Its numbers are as fresh as the last morning pull (**check-results**).

**Topics** is the Map, and the rest of this page is about it. It draws every post that went out or is
booked as a light, grouped under the brand's own subjects. They click a subject, a topic, a network or one post.

## New posts are sorted by themselves

Every morning, right after the channel check has fetched what is new, an AI program on this computer reads the new posts of each
brand and files them (`smf/board_all/map_sort.py`). It gets the words of one brand's new posts and that brand's subjects and nothing else,
and every answer is checked before it is saved. It never moves what is filed already.

**It is off until they say yes, once for each computer,** because it uses the AI plan they are signed in with. `factory.py map --by-itself show`
says whether they have been asked, and names the program and whether it is there. If nobody has been asked, ask once, the cost first: "New posts
can be sorted by themselves every morning. It uses a little of the AI plan you are signed in with on this computer, and sends the words of
your posts to that AI and nowhere else. Shall I turn it on?" A yes: `factory.py map --by-itself on`. A no: `factory.py map --by-itself off`,
and never ask again. Until then, sort new posts in the chat as below.

**It never adds a topic to a brand that has some.** That list is theirs. A post that fits a pillar and none of its topics goes under the pillar,
and when two or more need the same new topic, their **Pillars** page offers it: Add or No. A no is remembered.

- **A long history** takes a few mornings (450 pieces a day for each brand). Do it now with `factory.py map --brand <id> --now`, or `--all --now`.
- **"Stop sorting my posts by itself":** `factory.py map --by-itself off`. `on` starts it again.
- **It leaves some to you:** a brand with no pillars, posts too vague to place, and everything when that program is not there or not
  signed in. Then sort them as below. `factory.py map --brand <id>` says how many are left.
- **Check on it now and then.** When they look at the page, name two or three it filed lately and ask whether they are right.

## Sort the posts yourself

For a brand's first sorting, and for what the morning left. `--to-sort` prints the same rules the morning uses, so every brand is sorted the same way.

1. **Pillars first.** With none there is nothing to file under. Do `.claude/skills/plan-content/pillars.md`, and stop here until they said yes to
   them. The topics in that table and the topics here are one list.
2. **Fresh records.** If they say posts are missing, look for older ones: `factory.py history --brand <id> --bring-in
   <first day> <last day>` is a preview. It takes `--confirm` to save, after their yes. The check for repeats then knows those posts too.
3. **Read, do not match words.** `factory.py map --brand <id> --to-sort` lists each piece and how it opens, 400 at a
   time (`--part 2` for the next). Read every line and decide what it is about.
4. **Write one file** outside the brand's folder, in your scratch space:

   `{"other": "The shop", "topics": {"Flat loaves": "sourdough-at-home", "Holidays": "other"}, "filed": {"3f2a90c1de": ["Flat loaves"]}}`

   - A **topic** is two to four plain words a customer would use, under one subject. Aim for three to eight for each subject.
     Use the topics that are there. Once a brand has topics, add one only after they said yes to it.
   - A piece gets **one or two topics**, the main one first. Two only when it is really about both: that is what ties the map together.
   - **other** is for what belongs to no subject: opening hours, holidays, the team, a launch. Give it a name that fits the brand.
   - A piece too vague to place is left out. Never guess: say how many there were.
5. `factory.py map --brand <id> --save <file>` checks everything and saves nothing if one thing is wrong.
6. Show them five to check, one or two you were unsure about among them. Change what they correct, and save again.

Posts written by the Factory already sit under their subject.

## Say what it shows

One thing they can use: the subject with the fewest pieces, or a topic with none in the last month. Give the two numbers.
A count is how often they posted about something, never how well it did; for that, use **check-results**.

Posts saved with no words are counted and not drawn. The page does not mention them: `factory.py map --brand <id>` says how many, if they ask.
