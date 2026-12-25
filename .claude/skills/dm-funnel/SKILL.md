---
name: dm-funnel
description: Plan, approve, build and look after an Instagram comment-to-message funnel for a brand. Use when the person says "set up comment to DM", "when someone comments a word, send them a message", "DM automation", "ManyChat-style funnel", "comment GUIDE and I'll send it", "grow my email list from Instagram comments", "add this post to my DM funnel", "I just published a post with the word", "how are my comment words doing", or "stop using that word". One flow behind every word, with every branch written and approved, a build sheet for GoHighLevel or ManyChat, a test script, a routine per post and weekly numbers. Optional add-on; needs one of those two paid tools.
---

# Comment a word, get a message

An optional add-on. The craft, the limits and their sources are in `playbooks/dm-funnel.md`: read it before the first build.
The Social Media Factory plans, checks and writes the instructions. **It never signs in to the outside tool, sends nothing and
turns nothing on.** Instagram only for now.

## How to run this conversation

- **Plain words.** "The part that answers comments is ready", never "workflow published".
- **One question at a time**, with a default.
- **Nothing is built before a yes to every message,** and every live change needs its own yes on top.
- **Never invent.** Giveaways, offers, links, email promises and names are real and already exist. If one is missing, ask.
- **Always name the brand.** One brand's messages never reach another brand's account.
- **Say it costs money before any sign-up** (playbook, "What it needs"). Both tools are paid and we have not confirmed
  their prices: never quote a number, open the tool's own pricing page with them.

## 1. The plan

Ask which tool they have. If neither, say what each does and that both are paid. They can still plan, check and approve every
message without one: leave `--tool` out. Building (section 3) stops until they choose.

    factory.py funnel new --brand <id> --tool gohighlevel

(or `--tool manychat`). It starts `Studio/dm-funnel/plan.json` from the brand's own offers and lists what is missing. Fill the gaps by
asking, one at a time:

1. **Which Instagram account?**
2. **What do you give away?** Something that exists: a link that opens for a stranger, or a file inside the brand's folder. Open it and
   look at it yourself, and have them do the same. The check cannot tell whether a link works.
3. **Who reads the replies, and how soon do they answer?** Get a name. Without one this does not go live.
4. **What will you email people, and how often?** That becomes the reason and the consent line. Do not promise a copy or a newsletter that
   nobody sends.
5. **Which word?** 3 to 10 letters, theirs, not something people type anyway ("BREAD" is a bad word for a bakery). One row per word; the same word can be on many
   posts.

Then put the messages in their voice, from `Brand/voice-samples.md`. The starting words are only a skeleton. Change words, never
steps: the plan has no room for a reminder or an extra message, because the platform does not allow one without a tap.

An offer missing from the next steps, or with the wrong link, is fixed in the brand's settings, not in the plan.

    factory.py funnel check --brand <id>

Fix everything under "Fix first". Tell them what is under "Worth knowing". Never argue with a refusal by rewording around it: if it says
a line is a claim, take the claim out.

## 2. The yes

    factory.py funnel review --brand <id>

Show them **every message in full**, in the chat or by opening `messages-to-approve.md` in the brand's `Studio/dm-funnel` folder. Walk
through it as if they were the customer: "You comment. You see this. You tap. You see this." Then ask for the yes. In a regulated
field, only the person named in the brand's settings can give it.

    factory.py funnel approve --brand <id> --code <page code> --by "<their name>"

Use `--only opener,stop` for a yes to some of them. A yes belongs to those exact words, buttons, links and files. If anything
changes, that piece needs a new yes, and the code changes. Never record a yes they did not give.

## 3. Build it

    factory.py funnel build --brand <id>

It writes a build sheet with the approved words at each step, a test script, and a results sheet.

- **If you can use their own signed-in browser** and they want you to: follow the sheet one step at a time. They sign in themselves. Stop at every LIVE CHANGE,
  say what will change, and wait for a yes to that one. Copy the words exactly. If a screen looks different from the sheet, stop and describe it.
- **If you cannot:** take them through it, one step per message, and ask what they see.

Build everything switched off. The first thing switched on is one quiet post nobody is being sent to.

## 4. Test it, then the gates

Follow `test-script.md` with them, from a second account. Fill in the results sheet: `pass` or `fail`, and only what somebody really
saw. A test nobody ran stays empty.

    factory.py funnel ready --brand <id>

It lists what is still open: tests, a named person who really gets the notification, emails that really arrive, a way to switch it off. When
it is clear and they say yes, let new posts use the word:

    factory.py funnel ready --brand <id> --word STARTER --confirm

Before that, no post should ask anyone to comment the word. Any change to the messages means a new yes and testing again. After
every edit to the plan, run `funnel check` straight away: it stops new posts from asking for the word until the new flow has passed. If it
says so, tell them, and hold any drafted post that asks for that word.

## 5. Every new post with a word

Do this within minutes of publishing. The automation answers only comments made after it starts watching a post.

    factory.py funnel post --brand <id> --word STARTER --post <link> --published "2027-01-04 09:00"

1. It says what to add in the tool. That is a live change: ask, then do it.
2. Record it with the time it started: the same command plus `--watching-from "2027-01-04 09:12" --confirm`.
3. **Catch up.** Look at the post with them for comments with the word from between those two times. Each gets a public reply and one private
   message by hand, within 7 days. Then add `--caught-up --confirm`.

Times are in the brand's own time zone. Without `--confirm` nothing is saved.

## 6. Once a week

Ask for three numbers per word, read off the tool's own screen: comments with the word, taps on the first button, emails collected.

    factory.py funnel numbers --brand <id> --word STARTER --week 2027-01-04 --comments 40 --taps 22 --emails 15 --confirm
    factory.py funnel numbers --brand <id>

A number they do not have stays out; it is not zero. The second command says how each word does. "Too few to say" means exactly that: do not guess
past it. Also ask whether anyone is still waiting for an answer from the named person.

To stop using a word, after a yes:

    factory.py funnel retire --brand <id> --word STARTER --confirm

Then take its posts out of the automation (a live change), and remind them that old captions still ask for the word.

## If something goes wrong

- **Wrong or strange messages going out:** the sheet's "To pause everything" comes first, with a yes, then find out why.
- **Someone asked to stop and still got a message:** pause, tell the person plainly, fix it, and run every test again.
- **The record of approvals or numbers is damaged:** stop and say so. Never delete it to make the message go away.
