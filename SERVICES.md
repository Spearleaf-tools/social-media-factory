# Your AI and the outside services: what they're for, what they cost, how to set them up

**You need one AI assistant, and nothing else to start.** Writing posts, making carousels and cards, reviewing them
and saving a ready-to-post folder need no other account and cost nothing more. (Posting by hand still
needs your own social accounts.) The services below are only for the features that use them, so set up
a service only when you want one of its features.

This page is made from `smf/services.json`, the one place the prices live, so it always says the same as
your AI. Every price shows the date it was checked: prices change, so follow the link before you pay.

## Choosing your AI

Your AI assistant does the work: you talk to it, and it runs the Social Media Factory on your computer.
Use the one you already have if it is here. They are in A to Z order, not ranked.

| Your AI | What to install | Plan and cost | Say this first | Key protection | Have we tried it? |
| --- | --- | --- | --- | --- | --- |
| **ChatGPT (Codex)** | The ChatGPT desktop app. Codex is the part of it that works with folders: open your Social Media Factory folder there. | Every plan includes some Codex use, the free one too, with limits. Check today's plans on their page. *(Checked 23 December 2026: [their page](https://learn.chatgpt.com/docs/pricing).)* | `set this up` | On once you approve it. Type /hooks in Codex and approve the Social Media Factory's checks. It asks again when a check changes. | Yes, on a Mac, in its terminal version: writing, reviewing, and a practice send. |
| **Claude** | The Claude desktop app, from claude.ai/download. Open the Code tab, then Open folder. (Claude Code in a terminal works too.) | A paid plan: Claude Pro, about $20 a month before tax. The free plan can't run the Social Media Factory. *(Checked 15 October 2026: [their page](https://claude.com/pricing).)* | `set this up` | On. Say yes when Claude asks whether you trust the folder. | Yes: we use it every day. |
| **GitHub Copilot** | Visual Studio Code with GitHub Copilot. Open the folder and choose agent mode. | There is a free plan. Paid plans for one person are $10, $39 or $100 a month. *(Checked 23 December 2026: [their page](https://docs.github.com/en/copilot/get-started/plans).)* | `set this up` | On once you approve it (not confirmed by us yet). Say yes when it asks whether you trust the folder. | Not tried. It should work. |
| **Google Antigravity (Gemini)** | The Antigravity app, from antigravity.google (macOS 13 or later, Windows 10 or 11). Open the folder in it. | There is a free plan with a weekly limit. Check the paid plans on their page. *(Checked 23 December 2026: [their page](https://antigravity.google/docs/plans.md).)* | `set this up` | On once you approve it (not confirmed by us yet). Say yes when Antigravity asks whether you trust the folder. | Yes, on a Mac, in its terminal version: writing, reviewing, and a practice send. |
| **Grok Build** | The Grok Build desktop app (it used to be called Cursor), from docs.grok.com/build. Open the folder in it. | There is a free plan with limited use. Paid plans start at $8 a month. *(Checked 23 December 2026: [their page](https://docs.grok.com/build/agents-window/help/account-and-billing/pricing).)* | `set this up` | On once you approve it (not confirmed by us yet). Say yes when it asks whether you trust the folder. In the terminal version, type /hooks-trust. | Yes, on a Mac, in its terminal version: writing, reviewing, and a practice send. |
| **Perplexity Computer** | The Perplexity desktop app. Choose Run on, then This Mac or This PC, then the folder. On Windows, first turn on its sandbox and Desktop tools. | A paid plan that includes Computer. Check which ones do on their page. *(Checked 23 December 2026: [their page](https://www.perplexity.ai/help-center/en/articles/19800001-about-the-app).)* | `Read AGENTS.md in this folder and follow it. Then set this up.` | None. Perplexity has no way to check a command before it runs, so use it without keys in the folder. On a Mac it can also change files outside the folder without asking. | Not tried. It should work. |

- **Say this first** is for the first time. After that, open the folder and say **start**. If yours begins
  with "Read AGENTS.md", begin every new chat with that sentence, then say **start**.
- **Key protection** is a check that runs before each command and stops the ones that would show a key.
  *On* means it runs once you trust the folder. *On once you approve it* means your AI asks you first, and
  until you say yes there is no check. *Not confirmed* means it should work there, but we haven't watched it
  stop a command in that tool. *None* means the tool has no such check. Every AI is also told in writing
  never to read your keys.
- **With no protection, or if you're not sure:** use it without keys. Writing, pictures, review and the
  ready-to-post folder need none. For the rest, see
  [Keep your keys out of the folder](HELP.md#keep-your-keys-out-of-the-folder).
- **Changing to another AI later?** Check its key protection before you open the folder in it: your keys
  are already there. See [HELP.md](HELP.md#check-your-key-protection).
- A paid AI plan is a subscription: it renews until you cancel it in that company's own settings.

**What can't run it:** an ordinary chat website (ChatGPT, Claude, Gemini, Grok or Perplexity in your
browser), because it can't open the folder or run anything on your computer. Claude Cowork can't either
when its tasks run in the cloud: use the Code tab instead.

## What leaves your computer, and what costs money

The Social Media Factory has no AI of its own. Your files, your keys and your records stay in the folder.
These are the things that go out:

| What | Who gets it | When | Costs money? |
|---|---|---|---|
| What your AI reads: your messages, the brand files and transcripts it opens, the pictures it looks at | The company that runs your AI | All the time you work | Your plan with them |
| The words describing a picture | OpenAI | Only when you ask for an AI-made picture, after your yes | Yes, per picture |
| The sound of a recording, or of an answer you speak on the onboarding page | ElevenLabs | Only when you ask for a transcript or choose to talk | Yes, by length |
| The words of a narration, or a description of the music you want | ElevenLabs | Only when you ask for them, after your yes | Yes, from your plan's credits |
| What to search for: words, accounts or links | Apify | Only when you ask for research | Yes, past the free monthly credit |
| Approved posts, pictures and videos, with their times | Metricool | Only after a preview and your yes | Your plan with them |
| A video you edit in Instagram's Edits app, if you use that extra | Instagram, whose app it is | When you ask for a Reel to be made there | No |

The first of these you can't avoid: it is how an AI assistant works. So keep private files out of the
folder. OpenAI and ElevenLabs are the only outside AI services the Social Media Factory itself calls, and
both are optional. Looking up published studies sends only your search words, and is free.

## Words, explained once

- **Account and plan:** your login with a company, and what you pay them.
- **API key** (or token): a long password that lets the Social Media Factory use a service as you. Whoever
  has it can spend your money there, so it lives only in your keys file. You can delete it and make a new
  one any time.
- **Keys file:** a plain text file in your Social Media Factory folder (`keys.env`) that only your
  computer reads. It is never uploaded.
- **Subscription, free plan, credit:** a subscription charges on a set date whatever you use. A free
  plan is never charged; paid plans of the same service are subscriptions. Prepaid credit runs out
  (sometimes slightly over). A reminder or an alert is never a limit.

## Always

- Keys go in your keys file, never in the chat, an email or a screenshot. Your AI assistant opens the file; you paste the key in yourself.
- If a key ever lands somewhere it shouldn't (a chat, an email, a screenshot, a recording): make a new key, delete the old one, and put the new one in your keys file.
- Screens on these websites change. If what you see doesn't match a step, take a screenshot with nothing private showing (no keys, passwords, codes or customer details) and ask in the chat.

## At a glance

| Service | What it's for | Cost | How spending is limited |
|---|---|---|---|
| Metricool | Scheduling posts and videos to your accounts, and reading how they did | The Advanced plan or higher: about $53 a month paid yearly ($636 a year) or $67 paid monthly, before tax. | Subscription |
| Apify | Research: what's working on YouTube, Instagram and TikTok, and what people ask on Reddit and X | A free plan with $5 of credit every month, no card needed. | Free plan; paid plans renew monthly |
| ElevenLabs | Turning speech into exact words, and telling speakers apart. If you ask, also reading a film's narration aloud and making its music | About 22 cents per hour of audio. | Free plan; paid plans renew monthly |
| OpenAI (AI-made pictures) | AI-made pictures, only when you ask for one. Carousels and cards don't need it | An estimate of roughly 2 to 5 cents a picture, by size and quality, shown before each one. | Prepaid credit |
| Instagram Edits (Mac app) | An optional extra: turning one filmed take into a finished Reel inside Instagram's own Edits app on your Mac | Free. | Free |

## Posting: four ways, in the order we suggest

1. **Post by hand from the ready-to-post folder.** No extra account or cost. Where everyone starts.
2. **Metricool,** when posting by hand becomes the bottleneck. Then build trust a step at a time: two
   scheduled posts first, check them the next day ("did my posts go out?"), then full scheduling.
3. **Direct apps with Meta, TikTok and YouTube: not offered yet.** Each platform wants weeks of paperwork,
   so don't start it for nothing.
4. **An AI posting through your browser: never.** It breaks every platform's rules, and the account can
   be banned without warning.

## Someone helping you set it up

Your business should own its own accounts, with a recovery email and phone it controls. A helper gets
their own login through the service's team or member invite where there is one, never your password. If
a helper pays for an account you use, they paste the key in with you there, and you don't change its
billing or plan.

## Metricool

**What it does for you:** scheduling posts and videos to your accounts, and reading how they did.

**Do you need it?** For scheduling, one short a day, the TikTok test-and-promote loop, and checking results. If you didn't pick any of those, skip it.

**What it costs:** The Advanced plan or higher: about $53 a month paid yearly ($636 a year) or $67 paid monthly, before tax. The cheaper plans can't connect to the Social Media Factory. Posting to X costs extra: $10 a month for each X account when checked on 23 December 2026. *(Checked 15 October 2026: [price page](https://metricool.com/pricing/).)*

**Limiting what you spend:** It's a subscription: it charges on the renewal date whether you post twice or two hundred times. Start monthly, the lower-risk choice, and set a calendar reminder a few days before it renews.

**Before you start:**

- Instagram: a Business or Creator account (in the Instagram app: Settings, then Account type and tools). Linking it to your Facebook Page gives Metricool fuller features.
- Facebook: you're an admin of the business's Page, not only of your personal profile.
- LinkedIn: for a company page, you're one of its admins. A personal profile works too.
- TikTok: your account name, or none yet.
- YouTube: which Google account owns the channel. It's often not the one you use every day.
- Your phone nearby for security codes, and two-step login turned on for each account.
- An email address your business controls.
- Your phone, for security codes.
- A card, if you choose a paid plan.

**Step by step:**

1. Check your social accounts are ready (the list above), so you don't pay before they can connect.
2. Go to metricool.com and sign up with an email your business controls. Turn on two-step login.
3. Choose the Advanced plan and pay by card. Monthly billing is the lower-risk start.
4. Create a brand in Metricool for your business: one Metricool brand for each brand in your Social Media Factory.
5. Connect each social account inside that brand. You log in to each platform yourself; your passwords never go to your AI assistant or the Social Media Factory.
6. Find your key: in Metricool, Account settings, then API. Copy the token, and the user id shown on the same page.

**Add it.** Say *add my keys*. Your keys file opens in your own editor. Paste the API token after `METRICOOL_USER_TOKEN=` and the user id after `METRICOOL_USER_ID=`, with no spaces, then save, close the file and say *done*. Your AI is told never to read it.

**Check it.** Say *check my setup*. Each feature says **ready** (checked with the service), **unverified** (the key is there and gets checked the first time it's used, or now if you say *check my keys online*), **needs a key**, or **key not working** with the reason in plain words.

**If something goes wrong.** The usual causes: a space pasted with the key, the wrong key copied, or no credit left on the account. Take a screenshot with nothing private showing, and ask in the chat.

**Removing access:** In Metricool: Account settings, then API. Make a new token and the old one stops working. To stop paying, cancel in Billing.

## Apify

**What it does for you:** research: what's working on YouTube, Instagram and TikTok, and what people ask on Reddit and X.

**Do you need it?** For research. If you didn't pick any of those, skip it.

**What it costs:** A free plan with $5 of credit every month, no card needed. The credit doesn't carry over. Every research run shows its estimated cost before it starts. *(Checked 15 October 2026: [price page](https://apify.com/pricing).)*

**Limiting what you spend:** On the free plan, research simply stops when the month's $5 is used up, and you're never charged. Paid plans are monthly subscriptions: they renew whatever you use. On a paid plan, also set a monthly usage limit in Settings, then Billing, so usage can't go past it.

**Before you start:**

- An email address your business controls.
- Your phone, for security codes.
- A card, if you choose a paid plan.

**Step by step:**

1. Go to apify.com and sign up. No card is needed for the free plan.
2. Find your key: in the Apify console, Settings, then API and Integrations. Copy the personal API token.

**Add it.** Say *add my keys*. Your keys file opens in your own editor. Paste the key after `APIFY_API_TOKEN=`, with no spaces, then save, close the file and say *done*. Your AI is told never to read it.

**Check it.** Say *check my setup*. Each feature says **ready** (checked with the service), **unverified** (the key is there and gets checked the first time it's used, or now if you say *check my keys online*), **needs a key**, or **key not working** with the reason in plain words.

**If something goes wrong.** The usual causes: a space pasted with the key, the wrong key copied, or no credit left on the account. Take a screenshot with nothing private showing, and ask in the chat.

**Removing access:** In the Apify console: Settings, then API and Integrations. Delete the token, or make a new one.

## ElevenLabs

**What it does for you:** turning speech into exact words, and telling speakers apart. If you ask, also reading a film's narration aloud and making its music.

**Do you need it?** For answering the onboarding page by voice, clips from your recordings, and narration or music made for a film. If you didn't pick any of those, skip it.

**What it costs:** About 22 cents per hour of audio. The free plan includes about 30 minutes of transcription a month, enough to answer the onboarding page by voice. For clips and regular business use, choose the cheapest paid plan (about $6 a month when checked): the free plan may not include commercial use. Narration and music use credits from the same plan. *(Checked 15 October 2026: [price page](https://elevenlabs.io/pricing/api).)*

**Limiting what you spend:** The free plan is never charged: when its credit runs out, transcription stops until next month. Paid plans are monthly subscriptions that renew whatever you use; leave extra usage (usage-based billing) turned off so nothing is charged beyond the plan.

**Before you start:**

- An email address your business controls.
- Your phone, for security codes.
- A card, if you choose a paid plan.

**Step by step:**

1. Go to elevenlabs.io and sign up. Start on the free plan; you can move up later.
2. Leave extra usage (usage-based billing) off, so you can't be charged past your plan.
3. Find your key: your profile, then API keys, then Create. If it asks which permissions to give, allow speech to text (add text to speech and music only if you want those made). Copy the key.

**Add it.** Say *add my keys*. Your keys file opens in your own editor. Paste the key after `ELEVENLABS_API_KEY=`, with no spaces, then save, close the file and say *done*. Your AI is told never to read it.

**Check it.** Say *check my setup*. Each feature says **ready** (checked with the service), **unverified** (the key is there and gets checked the first time it's used, or now if you say *check my keys online*), **needs a key**, or **key not working** with the reason in plain words.

**If something goes wrong.** The usual causes: a space pasted with the key, the wrong key copied, or no credit left on the account. Take a screenshot with nothing private showing, and ask in the chat.

**Removing access:** In ElevenLabs: your profile, then API keys. Delete the key.

## OpenAI (AI-made pictures)

**What it does for you:** AI-made pictures, only when you ask for one. Carousels and cards don't need it.

**Do you need it?** For AI-made pictures. If you didn't pick any of those, skip it.

**What it costs:** An estimate of roughly 2 to 5 cents a picture, by size and quality, shown before each one. A picture made from your own photo costs a few cents more. It's a separate OpenAI developer account with its own billing, not a ChatGPT subscription. *(Checked 23 December 2026: [price page](https://developers.openai.com/api/docs/guides/image-generation).)*

**Limiting what you spend:** Add prepaid credit (for example $5) with automatic top-up turned off. When it runs out, pictures stop, though OpenAI may let it run slightly over first. A project budget and email alert only warn you; they don't stop spending.

**Before you start:**

- An email address your business controls.
- Your phone, for security codes.
- A card, if you choose a paid plan.

**Step by step:**

1. Go to platform.openai.com and sign up. This is separate from ChatGPT, even if you already have ChatGPT.
2. In Billing, add a small prepaid credit and turn automatic top-up off.
3. Find your key: API keys, then Create new secret key. Copy it straight away; it's only shown once.

**Add it.** Say *add my keys*. Your keys file opens in your own editor. Paste the key after `OPENAI_API_KEY=`, with no spaces, then save, close the file and say *done*. Your AI is told never to read it.

**Check it.** Say *check my setup*. Each feature says **ready** (checked with the service), **unverified** (the key is there and gets checked the first time it's used, or now if you say *check my keys online*), **needs a key**, or **key not working** with the reason in plain words. There's no free way to check this key, so “check my setup” shows it as unverified. That's expected.

**If something goes wrong.** The usual causes: a space pasted with the key, the wrong key copied, or no credit left on the account. Take a screenshot with nothing private showing, and ask in the chat.

**Removing access:** In the OpenAI platform: API keys. Revoke the key.

## Instagram Edits (Mac app)

**What it does for you:** an optional extra: turning one filmed take into a finished Reel inside Instagram's own Edits app on your Mac.

**Do you need it?** For editing Reels in Instagram's Edits app. The same video can be finished without it. If you didn't pick any of those, skip it.

**What it costs:** Free. It needs a Mac with Apple silicon (M1 or later) and macOS 15.1 or later. *(Checked 23 December 2026: [price page](https://edits.instagram.com/desktop/).)*

**Limiting what you spend:** Nothing to limit: the app is free and there is no card.

**Before you start:**

- An email address your business controls.
- Your phone, for security codes.

**Step by step:**

1. Install Edits from edits.instagram.com/desktop and sign in with your Instagram account.
2. In Edits, open Settings, then Automation, and turn on the automation server. Instagram does not document this part, so the words on your screen may differ.
3. Find your key: the same screen offers a line to copy for an AI app. That line holds both the address (it starts with http://127.0.0.1:) and the access token (the long code after the word Bearer). Treat the whole line like a password: paste it into a blank note, not the chat, and take the two pieces from there.

**Add it.** Say *add my keys*. Your keys file opens in your own editor. Paste the address after `INSTAGRAM_EDITS_ADDRESS=` and the access token after `INSTAGRAM_EDITS_KEY=`, with no spaces, then save, close the file and say *done*. Your AI is told never to read it.

**Check it.** Say *check my setup*. Each feature says **ready** (checked with the service), **unverified** (the key is there and gets checked the first time it's used, or now if you say *check my keys online*), **needs a key**, or **key not working** with the reason in plain words. It is checked by using it: say “check the Edits app”. Until then “check my setup” shows it as unverified.

**If something goes wrong.** The usual causes: a space pasted with the key, the wrong key copied, or no credit left on the account. Take a screenshot with nothing private showing, and ask in the chat.

**Removing access:** In Edits: Settings, then Automation. Turn the automation server off, and nothing can use the key.
