# The message funnel: turning comments into subscribers and customers

Last researched: 2026-12-23. Offer to refresh after four months.

The craft behind the `dm-funnel` skill. Someone comments a word under a post ("GUIDE"), and an automatic
Instagram message gives them what the post promised, asks for their email, and offers a next step.

## The model

```
many posts, each asking "comment WORD"  ──►  one message flow  ──►  the giveaway, an email, a next step
```

- **One flow, many words.** Every word leads into the same flow. The only work per post is telling the
  automation which post to watch.
- **The giveaway is the promise.** Someone who comments gets it, with or without giving an email.
- **The email is what lasts.** Automatic messages stop 24 hours after the person's last tap or message.
- **A fresh giveaway or topic matters more than a new word.** Keep a short shelf of things that already exist.

## The flow, every branch

| What happens | What is sent |
|---|---|
| They comment the word | A public reply (3 or 4 versions taking turns), and one private message with **one button to tap and no link** |
| They do not tap | Nothing more, ever |
| They tap, and we do not have their email | The email question: why we ask, who will email them what, that they can unsubscribe, and how to get the giveaway without an email |
| They tap, and we already have their email | No question. The giveaway |
| They type a good address | It is saved, then the giveaway |
| They type something that is no address | One friendly second try. After another, the giveaway anyway, and a person is told |
| They type SKIP | The giveaway, no email saved |
| After the giveaway | If you want it, a light "follow along if you like". Then up to three next steps and "Talk to a person" |
| They tap a next step | One short message with one link |
| They ask for a person, or type a question | A named person is told and answers. The automation does not answer questions |
| They type STOP, at any point | One confirmation, then nothing automatic again |
| 24 hours after their last tap or message | Nothing automatic. The named person may still help for up to 7 days, never to sell |

The next steps are the brand's own offers: something small to buy, the main thing, the big step.

## Writing rules

- Short lines, one thought each, in the brand's own voice.
- **Messages deliver. They do not promise, advise or claim.** No results, no cures, no income, no invented
  numbers, no false hurry.
- **Never make following the price.** Ask after they have the giveaway, with nothing depending on it.
- **Say it is automatic** in the first message. In a regulated field this is not optional, and the message
  comes from the team, never from a licensed professional by name.
- In a regulated field, never ask about or assume a condition, a case, a debt or an income.
- Ask for the email with a reason and in plain words, before they type it. Only promise emails that really go out.
- Never ask for card, bank, password or ID numbers.
- The word in the post: said near the start of the caption, spoken at the end, and shown on screen. If the same video
  also goes to a network without the automation, say where the word works.

## What it records about people

Only an email, the exact consent wording they saw and its date, and plain codes (`gw01`). Never a tag or field that says something about
the person: a tag like "back-pain lead" is a health record in the wrong place. What a code means stays in the plan.

## The limits, and where each comes from

`factory.py funnel check` holds every plan to the strictest of these, so one plan can be built in either tool.
Read on **2026-12-23**. "Page opened" means the page itself was read. "Search only" means its text was read through a
search engine, so check it again before relying on it.

| Rule | Limit | Where | How |
|---|---|---|---|
| Private messages per comment | One, within 7 days of the comment | [Meta: private replies](https://developers.facebook.com/docs/instagram-platform/private-replies) | Page opened |
| More messages | Only after the person responds, within 24 hours of it | Same page | Page opened |
| Where it lands | The inbox if they follow the account, otherwise message requests | Same page | Page opened |
| Message length | 1,000 bytes (an emoji is about four) | [Meta: Instagram messages](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/messaging-api) | Page opened |
| Message with buttons | 640 characters, 1 to 3 buttons | [Meta: button template](https://developers.facebook.com/docs/messenger-platform/instagram/features/button-template) | Page opened |
| Words on a button | 20 characters | [Meta: postback button](https://developers.facebook.com/documentation/business-messaging/messenger-platform/send-messages/buttons/postback.md). Written for Messenger; the Instagram page gives no number | Page opened |
| Tap choices (quick replies) | 13, each 20 characters, then cut off. **Not shown on a computer** | [Meta: quick replies](https://developers.facebook.com/docs/messenger-platform/instagram/features/quick-replies) | Page opened |
| Saying it is automatic | Required where the law requires it: at the start, after a long gap, and when a person hands back | Instagram messages page above | Page opened |
| After 24 hours | A person may answer by hand for up to 7 days, for support | [Meta: human agent](https://developers.facebook.com/docs/features-reference/human-agent) | Page opened |
| Requiring a follow, like or share to get something | Counts as spam | [Meta: spam](https://transparency.meta.com/policies/community-standards/spam/) | Page opened |
| Asking to stop | Must be respected immediately | [Meta: developer policies](https://developers.facebook.com/devpolicy) (updated 2026-12-01) | Page opened |
| Health | These messages may not be used for conversations between people and healthcare providers | Same page | Page opened |
| Card and account numbers | Never ask for them in a message | Same page | Page opened |
| GoHighLevel: the message action | Every one has a wait step. Buttons **or** quick replies, not both. The first is "Reply to Comment via DM", later ones "Reply to DM" | [GoHighLevel: Instagram Interactive Messenger](https://help.gohighlevel.com/support/solutions/articles/155000004662-workflow-action-instagram-interactive-messenger) (2025-09-12) | Page opened |
| GoHighLevel: quick replies | 13, each 20 characters | [GoHighLevel: quick replies](https://help.gohighlevel.com/support/solutions/articles/155000004035-guide-to-quick-replies-for-facebook-instagram) (2026-12-02) | Page opened |
| GoHighLevel: which posts | One already published, or a post's link. Exact match or contains. First-level comments only, if switched on | [GoHighLevel: Instagram comment trigger](https://help.gohighlevel.com/support/solutions/articles/155000004646-workflow-trigger-instagram-comment-s-on-a-post) | Search only |
| ManyChat: first message | One text or picture with its buttons. No question block, no delay | [ManyChat: comments trigger](https://help.manychat.com/hc/en-us/articles/14281316989724-Instagram-Post-and-Reel-Comments-trigger) | Search only |
| ManyChat: repeat comments | Only a person's first comment on a post starts it. ManyChat says this is Instagram's limit, for every tool | Same page | Search only |
| ManyChat: buttons and choices | 3 buttons, or 11 quick replies, 20 characters each, not both | [ManyChat: buttons](https://help.manychat.com/hc/en-us/articles/14281157003292-Buttons), [quick replies](https://help.manychat.com/hc/en-us/articles/14281157129116-Quick-Reply-Buttons) | Search only |

**Not confirmed by any official page:**

- GoHighLevel shows at most 2 buttons on an Instagram message. Its users say so. This flow never uses more than one.
- What either tool does with a tap that comes a day late.
- How ManyChat's email question behaves on Instagram: its skip button, its second try, and whether STOP gets through while it waits.
- Whether exact match in GoHighLevel cares about capitals. The build sheet lists all three spellings.
- How Meta applies its health rule to a clinic that only sends a guide. A regulated brand checks that with whoever advises it.

Two numbers are ours, not a platform's: at most three next steps, and "too few to say" under 20 comments.

This is not legal advice. Consent and email rules differ by country.

## What it needs, and what it costs

An Instagram professional account, a second account to test from, one named person who answers, and one of:

- **ManyChat.** A paid tool. We have not confirmed its prices, or which plan includes every block used here: open ManyChat's
  own pricing page.
- **GoHighLevel.** A paid tool. We have not confirmed its prices, or whether the smallest plan includes comment automation: open
  GoHighLevel's own pricing page. Worth it when the brand already uses it for its contacts and email.

Never quote a price for either from memory. Open the pricing page together before anyone pays.
